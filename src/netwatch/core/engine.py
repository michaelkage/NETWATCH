"""Concurrent, UI-independent monitoring sessions."""
from __future__ import annotations

import threading
import time
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from enum import StrEnum
import logging
from urllib.parse import urlsplit
from typing import Self

from netwatch.core.models import ProbeSample
from netwatch.network.probe import probe_once


logger = logging.getLogger(__name__)


class ProbeKind(StrEnum):
    ICMP = "icmp"
    DNS = "dns"
    TCP = "tcp"
    HTTP = "http"


@dataclass(frozen=True, slots=True)
class MonitorTarget:
    target_id: str
    address: str
    kind: ProbeKind = ProbeKind.ICMP
    interval: float = 1.0
    timeout: float = 2.0
    port: int | None = None
    path: str = "/"
    enabled: bool = True

    @classmethod
    def create(
        cls,
        address: str,
        *,
        kind: ProbeKind | str = ProbeKind.ICMP,
        interval: float = 1.0,
        timeout: float = 2.0,
        port: int | None = None,
        path: str = "/",
        enabled: bool = True,
    ) -> MonitorTarget:
        value = address.strip()
        if not value:
            raise ValueError("A monitoring target is required.")
        try:
            probe_kind = ProbeKind(kind)
        except ValueError as exc:
            raise ValueError(f"Unsupported probe type: {kind}") from exc
        interval = float(interval)
        timeout = float(timeout)
        if not 0.2 <= interval <= 3600:
            raise ValueError("Probe interval must be between 0.2 and 3600 seconds.")
        if not 0.1 <= timeout <= 60:
            raise ValueError("Probe timeout must be between 0.1 and 60 seconds.")
        if port is not None:
            port = int(port)
            if not 1 <= port <= 65535:
                raise ValueError("Port must be between 1 and 65535.")
        if not isinstance(path, str) or not path.startswith("/"):
            raise ValueError("HTTP path must start with '/'.")
        return cls(uuid.uuid4().hex, value, probe_kind, interval, timeout, port, path, bool(enabled))


@dataclass(frozen=True, slots=True)
class ProbeResult:
    target_id: str
    target: str
    kind: ProbeKind
    timestamp: datetime
    success: bool
    latency_ms: float | None
    error: str | None = None
    details: dict[str, str | int | float | bool] = field(default_factory=dict)


def _http_url(target: MonitorTarget) -> str:
    raw = target.address
    supplied = urlsplit(raw)
    if supplied.scheme and supplied.scheme.lower() not in {"http", "https"}:
        raise ValueError("HTTP targets only support http:// and https:// URLs.")
    address = raw if supplied.scheme else "https://" + raw
    parsed = urlsplit(address)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.fragment
    ):
        raise ValueError("HTTP targets must be valid http:// or https:// URLs without credentials or fragments.")
    # Accessing .port validates malformed and out-of-range port values.
    _ = parsed.port
    hostname = parsed.hostname or ""
    if not hostname:
        raise ValueError("HTTP target must include a hostname.")
    try:
        import ipaddress
        ipaddress.ip_address(hostname)
    except ValueError:
        labels = hostname.rstrip(".").split(".")
        if (
            len(hostname) > 253
            or any(
                not label
                or len(label) > 63
                or label.startswith("-")
                or label.endswith("-")
                or not all(ch.isalnum() or ch == "-" for ch in label)
                for label in labels
            )
        ):
            raise ValueError("HTTP target contains an invalid hostname.")
    if target.path != "/":
        address = address.rstrip("/") + "/" + target.path.lstrip("/")
    return address


def execute_probe(target: MonitorTarget) -> ProbeResult:
    """Execute one provider without leaking provider exceptions to the scheduler."""
    started = time.perf_counter()
    now = datetime.now(UTC)
    try:
        if target.kind is ProbeKind.ICMP:
            sample: ProbeSample = probe_once(target.address, timeout=target.timeout)
            return ProbeResult(
                target.target_id, target.address, target.kind, sample.timestamp,
                sample.reachable, sample.latency_ms, sample.error,
            )

        if target.kind is ProbeKind.DNS:
            import socket
            socket.getaddrinfo(target.address, target.port or 443, type=socket.SOCK_STREAM)
            details = {"resolved": True}
        elif target.kind is ProbeKind.TCP:
            import socket
            port = target.port or 443
            with socket.create_connection((target.address, port), timeout=target.timeout):
                pass
            details = {"port": port}
        elif target.kind is ProbeKind.HTTP:
            import urllib.error
            import urllib.request
            url = _http_url(target)
            request = urllib.request.Request(
                url, method="HEAD", headers={"User-Agent": "NETWATCH/0.2"}
            )
            try:
                with urllib.request.urlopen(request, timeout=target.timeout) as response:
                    status = int(response.status)
            except urllib.error.HTTPError as exc:
                # A 4xx response still proves the server is reachable.
                status = int(exc.code)
            details = {"http_status": status, "url": url}
            if status >= 500:
                raise RuntimeError(f"HTTP server returned {status}")
        else:
            raise ValueError(f"Unsupported probe type: {target.kind}")

        return ProbeResult(
            target.target_id, target.address, target.kind, now, True,
            (time.perf_counter() - started) * 1000, None, details,
        )
    except Exception as exc:  # noqa: BLE001 - convert provider failures into failed samples
        return ProbeResult(
            target.target_id, target.address, target.kind, now, False, None,
            f"{type(exc).__name__}: {exc}",
        )


class MonitoringEngine:
    """Schedules independent sessions and prevents overlapping probes per target."""

    def __init__(self, callback, max_workers: int = 8) -> None:
        if max_workers < 1:
            raise ValueError("max_workers must be positive")
        self._callback = callback
        self._executor = ThreadPoolExecutor(
            max_workers=max_workers, thread_name_prefix="netwatch-probe"
        )
        self._targets: dict[str, MonitorTarget] = {}
        self._next_due: dict[str, float] = {}
        self._active: set[str] = set()
        self._lock = threading.RLock()
        self._wake = threading.Event()
        self._closed = False
        self._thread = threading.Thread(
            target=self._schedule, name="netwatch-scheduler", daemon=True
        )
        self._thread.start()

    def add(self, target: MonitorTarget) -> None:
        with self._lock:
            self._ensure_open()
            if target.target_id in self._targets:
                raise ValueError("Target ID already exists.")
            self._targets[target.target_id] = target
            self._next_due[target.target_id] = time.monotonic()
        self._wake.set()

    def remove(self, target_id: str) -> None:
        with self._lock:
            self._targets.pop(target_id, None)
            self._next_due.pop(target_id, None)
        self._wake.set()

    def set_enabled(self, target_id: str, enabled: bool) -> None:
        with self._lock:
            self._ensure_open()
            target = self._targets[target_id]
            self._targets[target_id] = replace(target, enabled=bool(enabled))
            self._next_due[target_id] = time.monotonic()
        self._wake.set()

    def targets(self) -> tuple[MonitorTarget, ...]:
        with self._lock:
            return tuple(self._targets.values())

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("Monitoring engine is closed.")

    def _completed(self, target_id: str, future: Future[ProbeResult]) -> None:
        with self._lock:
            self._active.discard(target_id)
            target = self._targets.get(target_id)
            if target is not None and not self._closed:
                self._next_due[target_id] = time.monotonic() + target.interval
        try:
            result = future.result()
            self._callback(result)
        except Exception:  # noqa: BLE001 - isolate consumer failures from scheduler lifecycle
            logger.exception("Monitoring result callback failed for target %s", target_id)
        self._wake.set()

    def _schedule(self) -> None:
        while True:
            with self._lock:
                if self._closed:
                    return
                now = time.monotonic()
                due: list[MonitorTarget] = []
                next_wait = 1.0
                for target_id, target in self._targets.items():
                    if not target.enabled or target_id in self._active:
                        continue
                    deadline = self._next_due.get(target_id, now)
                    if deadline <= now:
                        self._active.add(target_id)
                        due.append(target)
                    else:
                        next_wait = min(next_wait, deadline - now)
            for target in due:
                try:
                    future = self._executor.submit(execute_probe, target)
                except RuntimeError:
                    with self._lock:
                        self._active.discard(target.target_id)
                    continue
                future.add_done_callback(
                    lambda completed, tid=target.target_id: self._completed(tid, completed)
                )
            self._wake.wait(max(0.02, next_wait))
            self._wake.clear()

    def close(self, wait: bool = True) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
        self._wake.set()
        if wait:
            self._thread.join(timeout=3)
        self._executor.shutdown(wait=wait, cancel_futures=True)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

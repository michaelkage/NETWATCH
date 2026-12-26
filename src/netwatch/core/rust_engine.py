"""Optional process bridge to the shared Rust probe engine.

Packaged desktop builds include the native CLI. Source checkouts without a built
binary retain the Python engine as a compatibility fallback.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
import threading
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from netwatch.core.engine import (
    MonitoringEngine,
    MonitorTarget,
    ProbeKind,
    ProbeResult,
)

logger = logging.getLogger(__name__)


def find_rust_engine_binary() -> Path | None:
    configured = os.environ.get("NETWATCH_RUST_ENGINE")
    candidates = [Path(configured)] if configured else []
    bundle_dir = getattr(sys, "_MEIPASS", None)
    if bundle_dir:
        candidates.append(Path(bundle_dir) / ("netwatch-rs.exe" if os.name == "nt" else "netwatch-rs"))
    root = Path(__file__).resolve().parents[3]
    candidates.append(root / "target" / "release" / ("netwatch-rs.exe" if os.name == "nt" else "netwatch-rs"))
    located = shutil.which("netwatch-rs")
    if located:
        candidates.append(Path(located))
    return next((path for path in candidates if path.is_file()), None)


def rust_target_argument(target: MonitorTarget) -> str:
    if target.kind is ProbeKind.ICMP:
        return f"icmp://{target.address}"
    if target.kind is ProbeKind.DNS:
        return f"dns://{target.address}"
    if target.kind is ProbeKind.TCP:
        host = target.address.strip("[]")
        if ":" in host:
            host = f"[{host}]"
        return f"tcp://{host}:{target.port or 443}"
    if target.kind is ProbeKind.HTTP:
        url = target.address if "://" in target.address else f"https://{target.address}"
        parsed = urlsplit(url)
        if parsed.scheme.lower() != "https" or not parsed.hostname:
            raise ValueError("The Rust engine supports HTTPS checks only; use the Python fallback for HTTP URLs.")
        return url
    raise ValueError(f"Unsupported monitoring type: {target.kind}")


def rust_result_key(target: MonitorTarget) -> str:
    """Return the canonical target string emitted by the Rust CLI."""
    argument = rust_target_argument(target)
    return argument.removeprefix("tcp://") if target.kind is ProbeKind.TCP else argument


class RustProcessEngine:
    """Run the Rust CLI as a cancellable JSON-lines monitoring process."""

    def __init__(
        self,
        callback: Callable[[ProbeResult], None],
        binary: Path,
        max_workers: int = 4,
    ) -> None:
        if max_workers < 1:
            raise ValueError("max_workers must be positive")
        self._callback = callback
        self._binary = binary
        self._max_workers = max_workers
        self._targets: dict[str, MonitorTarget] = {}
        self._lock = threading.RLock()
        self._process: subprocess.Popen[str] | None = None
        self._reader: threading.Thread | None = None
        self._restart_timer: threading.Timer | None = None
        self._closed = False

    def add(self, target: MonitorTarget) -> None:
        with self._lock:
            self._ensure_open()
            if target.target_id in self._targets:
                raise ValueError("Target ID already exists.")
            self._targets[target.target_id] = target
            self._schedule_restart()

    def remove(self, target_id: str) -> None:
        with self._lock:
            self._targets.pop(target_id, None)
            self._schedule_restart()

    def set_enabled(self, target_id: str, enabled: bool) -> None:
        with self._lock:
            self._ensure_open()
            target = self._targets[target_id]
            self._targets[target_id] = replace(target, enabled=bool(enabled))
            self._schedule_restart()

    def targets(self) -> tuple[MonitorTarget, ...]:
        with self._lock:
            return tuple(self._targets.values())

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("Monitoring engine is closed.")

    def _schedule_restart(self) -> None:
        if self._restart_timer is not None:
            self._restart_timer.cancel()
        self._restart_timer = threading.Timer(0.05, self._restart)
        self._restart_timer.daemon = True
        self._restart_timer.start()

    def _stop_process(self) -> None:
        process = self._process
        self._process = None
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=1.5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=1.0)

    def _restart(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._stop_process()
            enabled = [target for target in self._targets.values() if target.enabled]
            if not enabled:
                return
            intervals = {round(target.interval) for target in enabled}
            if len(intervals) != 1:
                logger.error("Rust engine requires a shared interval across targets; current profile has %s", intervals)
                return
            target_arguments = [(rust_target_argument(target), target) for target in enabled]
            wire_targets = {rust_result_key(target): target for target in enabled}
            timeout_ms = max(100, int(max(target.timeout for target in enabled) * 1000))
            command = [
                str(self._binary),
                "--count", "0",
                "--output", "json",
                "--interval-seconds", str(max(1, intervals.pop())),
                "--timeout-ms", str(timeout_ms),
                "--concurrency", str(self._max_workers),
            ]
            for target_argument, _target in target_arguments:
                command.extend(["--target", target_argument])
            try:
                process = subprocess.Popen(
                    command,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    bufsize=1,
                )
            except OSError:
                logger.exception("Could not start the bundled Rust monitoring engine.")
                return
            self._process = process
            reader = threading.Thread(
                target=self._read_results,
                args=(process, wire_targets),
                name="netwatch-rust-reader",
                daemon=True,
            )
            self._reader = reader
            reader.start()

    def _read_results(
        self,
        process: subprocess.Popen[str],
        wire_targets: dict[str, MonitorTarget],
    ) -> None:
        if process.stdout is None:
            return
        for line in process.stdout:
            self._read_results_from_line(line, wire_targets)
        exit_code = process.poll()
        with self._lock:
            still_current = process is self._process and not self._closed
        if still_current and exit_code not in (None, 0):
            logger.error("Rust monitoring process exited unexpectedly with code %s.", exit_code)

    def _read_results_from_line(
        self,
        line: str,
        wire_targets: dict[str, MonitorTarget],
    ) -> None:
        try:
            payload = json.loads(line)
            wire_target = str(payload["target"])
            target = wire_targets.get(wire_target)
            if target is None:
                logger.warning("Rust engine returned an unknown target: %s", wire_target)
                return
            protocol = str(payload["protocol"])
            expected_protocol = {
                ProbeKind.ICMP: "icmp",
                ProbeKind.DNS: "dns",
                ProbeKind.TCP: "tcp",
                ProbeKind.HTTP: "https",
            }[target.kind]
            if protocol != expected_protocol:
                logger.warning("Rust engine protocol mismatch for %s", wire_target)
                return
            timestamp = datetime.fromtimestamp(int(payload["timestamp_ms"]) / 1000, UTC)
            result = ProbeResult(
                target_id=target.target_id,
                target=target.address,
                kind=target.kind,
                timestamp=timestamp,
                success=bool(payload["success"]),
                latency_ms=(
                    float(payload["latency_ms"])
                    if payload.get("latency_ms") is not None else None
                ),
                error=str(payload["error"]) if payload.get("error") else None,
                details={"engine": "rust"},
            )
            self._callback(result)
        except (KeyError, TypeError, ValueError, json.JSONDecodeError):
            logger.exception("Could not decode a Rust monitoring result.")

    def close(self, wait: bool = True) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            if self._restart_timer is not None:
                self._restart_timer.cancel()
            self._stop_process()
            reader = self._reader
        if wait and reader is not None and reader is not threading.current_thread():
            reader.join(timeout=2.0)


def create_monitoring_engine(
    callback: Callable[[ProbeResult], None],
    max_workers: int = 8,
):
    binary = find_rust_engine_binary()
    if binary is not None:
        return RustProcessEngine(callback, binary, max_workers=max_workers), "Rust engine"
    return MonitoringEngine(callback, max_workers=max_workers), "Python compatibility engine"

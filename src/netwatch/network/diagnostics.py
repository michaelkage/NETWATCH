"""Cross-platform network diagnostics using bounded, argument-safe OS commands."""
from __future__ import annotations

import math
import platform
import queue
import shutil
import socket
import subprocess
import threading
import time
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class DiagnosticResult:
    operation: str
    success: bool
    summary: str
    output: str = ""
    elapsed_ms: float | None = None


def resolve_dns(hostname: str, timeout: float = 3.0) -> DiagnosticResult:
    if not isinstance(hostname, str) or not hostname.strip() or any(ch.isspace() for ch in hostname):
        raise ValueError("Enter a valid hostname.")
    if isinstance(timeout, bool):
        raise ValueError("DNS timeout must be a finite positive number.")
    try:
        timeout = float(timeout)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("DNS timeout must be a finite positive number.") from exc
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("DNS timeout must be a finite positive number.")

    started = time.perf_counter()
    completed: queue.Queue[tuple[list[str] | None, OSError | None]] = queue.Queue(maxsize=1)

    def lookup() -> None:
        try:
            addresses = sorted({item[4][0] for item in socket.getaddrinfo(hostname, None)})
            completed.put((addresses, None))
        except OSError as exc:
            completed.put((None, exc))

    # getaddrinfo has no portable per-call timeout. A daemon worker bounds the
    # caller's wait without mutating socket's process-global default timeout.
    threading.Thread(target=lookup, name="netwatch-dns-lookup", daemon=True).start()
    try:
        addresses, error = completed.get(timeout=timeout)
        if error is not None:
            raise error
        return DiagnosticResult(
            "dns", bool(addresses), f"Resolved {hostname}", "\n".join(addresses or []),
            (time.perf_counter() - started) * 1000,
        )
    except queue.Empty:
        return DiagnosticResult(
            "dns", False, f"DNS lookup timed out after {timeout:g} seconds",
            elapsed_ms=(time.perf_counter() - started) * 1000,
        )
    except OSError as exc:
        return DiagnosticResult(
            "dns", False, str(exc), elapsed_ms=(time.perf_counter() - started) * 1000
        )


def default_gateway() -> DiagnosticResult:
    system = platform.system()
    if system == "Windows":
        command = ["route", "print", "-4"]
    elif system == "Darwin":
        command = ["route", "-n", "get", "default"]
    else:
        executable = shutil.which("ip")
        if not executable:
            return DiagnosticResult("gateway", False, "The 'ip' command is unavailable.")
        command = [executable, "route", "show", "default"]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=4, check=False)
        output = (result.stdout + result.stderr).strip()[:12000]
        return DiagnosticResult(
            "gateway",
            result.returncode == 0,
            "Default route inspected" if result.returncode == 0 else "Route lookup failed",
            output,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return DiagnosticResult("gateway", False, str(exc))


def trace_route(target: str, max_hops: int = 16, timeout: float = 25.0) -> DiagnosticResult:
    if not isinstance(target, str) or not target.strip() or any(ch.isspace() for ch in target):
        raise ValueError("Enter a valid hostname or IP address.")
    max_hops = min(30, max(1, int(max_hops)))
    system = platform.system()
    if system == "Windows":
        command = ["tracert", "-d", "-h", str(max_hops), "-w", "1000", target]
    elif system == "Darwin":
        command = ["traceroute", "-n", "-m", str(max_hops), "-w", "1", target]
    else:
        executable = shutil.which("tracepath") or shutil.which("traceroute")
        if not executable:
            return DiagnosticResult("route", False, "Install tracepath or traceroute to inspect hops.")
        command = [executable, "-n", "-m", str(max_hops), target]
    started = time.perf_counter()
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
        output = (result.stdout + result.stderr).strip()[:30000]
        return DiagnosticResult(
            "route",
            result.returncode == 0,
            "Route trace completed" if result.returncode == 0 else "Route trace returned an error",
            output,
            (time.perf_counter() - started) * 1000,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return DiagnosticResult(
            "route", False, str(exc), elapsed_ms=(time.perf_counter() - started) * 1000
        )

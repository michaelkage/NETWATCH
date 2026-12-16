"""Cross-platform network diagnostics using bounded, argument-safe OS commands."""
from __future__ import annotations

import platform
import shutil
import socket
import subprocess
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
    if not hostname.strip() or any(ch.isspace() for ch in hostname):
        raise ValueError("Enter a valid hostname.")
    started = time.perf_counter()
    previous = socket.getdefaulttimeout()
    try:
        socket.setdefaulttimeout(timeout)
        addresses = sorted({item[4][0] for item in socket.getaddrinfo(hostname, None)})
        return DiagnosticResult("dns", bool(addresses), f"Resolved {hostname}", "\n".join(addresses),
                                (time.perf_counter() - started) * 1000)
    except OSError as exc:
        return DiagnosticResult("dns", False, str(exc), elapsed_ms=(time.perf_counter() - started) * 1000)
    finally:
        socket.setdefaulttimeout(previous)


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
        return DiagnosticResult("gateway", result.returncode == 0,
                                "Default route inspected" if result.returncode == 0 else "Route lookup failed",
                                output)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return DiagnosticResult("gateway", False, str(exc))


def trace_route(target: str, max_hops: int = 16, timeout: float = 25.0) -> DiagnosticResult:
    if not target.strip() or any(ch.isspace() for ch in target):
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
        return DiagnosticResult("route", result.returncode == 0,
                                "Route trace completed" if result.returncode == 0 else "Route trace returned an error",
                                output, (time.perf_counter() - started) * 1000)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return DiagnosticResult("route", False, str(exc),
                                elapsed_ms=(time.perf_counter() - started) * 1000)

"""Cross-platform network diagnostics using bounded, argument-safe OS commands."""
from __future__ import annotations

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
    if timeout <= 0:
        raise ValueError("DNS timeout must be positive.")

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
            "dns", bool(addresses), f"Resolved {hostname}", "\\n".join(addresses or []),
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

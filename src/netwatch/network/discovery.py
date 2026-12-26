"""Read-only discovery from the operating system's neighbour cache.

This intentionally does not sweep addresses, ping devices, or log into routers.
The cache is incomplete by nature and a cached entry is not proof a device is
currently online.
"""
from __future__ import annotations

import platform
import re
import subprocess
from dataclasses import dataclass



_MAC = re.compile(r"(?i)(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}")
_IPV4 = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")


@dataclass(frozen=True, slots=True)
class DiscoveredDevice:
    address: str
    hardware_address: str
    state: str
    interface: str | None = None


def _run(command: list[str]) -> str:
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, timeout=2.0, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return result.stdout if result.returncode == 0 else ""


def discover_neighbours() -> list[DiscoveredDevice]:
    """Return devices currently present in the local OS neighbour cache."""
    system = platform.system()
    if system == "Windows":
        output = _run(["arp", "-a"])
    elif system == "Darwin":
        output = _run(["arp", "-an"])
    elif system == "Linux":
        output = _run(["ip", "neigh", "show"])
    else:
        return []

    found: dict[tuple[str, str], DiscoveredDevice] = {}
    for line in output.splitlines():
        ip = _IPV4.search(line)
        mac = _MAC.search(line)
        if not ip or not mac:
            continue
        lowered = line.lower()
        if "incomplete" in lowered or "failed" in lowered:
            state = "Unconfirmed"
        elif "reachable" in lowered or "delay" in lowered or "probe" in lowered:
            state = "Recently reachable"
        elif "stale" in lowered or "permanent" in lowered or "static" in lowered:
            state = "Cached"
        else:
            state = "Cached"
        interface_match = re.search(r"\bdev\s+(\S+)", line)
        interface = interface_match.group(1) if interface_match else None
        device = DiscoveredDevice(ip.group(0), mac.group(0).upper(), state, interface)
        found[(device.address, device.hardware_address)] = device
    return sorted(found.values(), key=lambda item: tuple(
        int(part) for part in item.address.split(".")
    ))

import socket

import psutil


def default_interface_name() -> str | None:
    """Find the interface owning the OS-selected route to a public resolver."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("1.1.1.1", 53))
            local_ip = sock.getsockname()[0]
        for name, addresses in psutil.net_if_addrs().items():
            if any(address.address == local_ip for address in addresses):
                return name
    except OSError:
        pass
    stats = psutil.net_if_stats()
    return next((n for n, s in stats.items() if s.isup and n.lower() not in {"lo", "lo0"}), None)


def interface_counters(name: str | None = None) -> tuple[int, int]:
    counters = psutil.net_io_counters(pernic=True)
    item = counters.get(name) if name else None
    item = item or psutil.net_io_counters()
    return item.bytes_recv, item.bytes_sent

from netwatch.core import __name__ as _core_name  # noqa: F401
from netwatch.network import discovery


def test_linux_neighbour_parser(monkeypatch):
    monkeypatch.setattr(discovery.platform, "system", lambda: "Linux")
    monkeypatch.setattr(
        discovery, "_run",
        lambda command: "192.168.1.10 dev wlan0 lladdr aa:bb:cc:dd:ee:ff REACHABLE\n"
                        "192.168.1.11 dev wlan0 lladdr 11:22:33:44:55:66 STALE\n"
                        "192.168.1.12 dev wlan0 INCOMPLETE\n",
    )
    devices = discovery.discover_neighbours()
    assert len(devices) == 2
    assert devices[0].address == "192.168.1.10"
    assert devices[0].state == "Recently reachable"
    assert devices[1].state == "Cached"


def test_unknown_platform_returns_empty(monkeypatch):
    monkeypatch.setattr(discovery.platform, "system", lambda: "Plan9")
    assert discovery.discover_neighbours() == []


def test_command_failure_is_safe(monkeypatch):
    monkeypatch.setattr(discovery.platform, "system", lambda: "Linux")
    monkeypatch.setattr(discovery, "_run", lambda command: "")
    assert discovery.discover_neighbours() == []

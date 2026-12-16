from unittest.mock import patch

from netwatch.network.probe import probe_once


class FakeHost:
    def __init__(self, is_alive, avg_rtt=0.0):
        self.is_alive = is_alive
        self.avg_rtt = avg_rtt


@patch("netwatch.network.probe.ping", return_value=FakeHost(True, 12.5))
def test_probe_returns_latency(_ping):
    sample = probe_once("example.com")

    assert sample.target == "example.com"
    assert sample.latency_ms == 12.5
    assert sample.reachable
    assert sample.error is None


@patch("netwatch.network.probe.ping", return_value=FakeHost(False))
def test_probe_records_timeout(_ping):
    sample = probe_once("example.com")

    assert sample.latency_ms is None
    assert not sample.reachable
    assert sample.error == "No ICMP response"


@patch("netwatch.network.probe.ping", side_effect=OSError("network unavailable"))
def test_probe_converts_os_error_to_sample(_ping):
    sample = probe_once("example.com")

    assert sample.latency_ms is None
    assert sample.error == "network unavailable"

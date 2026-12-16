from datetime import datetime, timezone

import psutil

from netwatch.core.models import ProbeSample
from netwatch.ui.window import MonitorWorker


def sample(target):
    return ProbeSample(
        target=target,
        timestamp=datetime.now(timezone.utc),
        latency_ms=12.0,
    )


def test_worker_keeps_probing_when_interface_metrics_fail(monkeypatch):
    worker = MonitorWorker("example.com", interval=0)
    samples = []
    traffic = []

    def stop_after_probe(target):
        worker.stop()
        return sample(target)

    def unavailable_interface(*_args):
        raise psutil.AccessDenied()

    monkeypatch.setattr("netwatch.ui.window.default_interface_name", unavailable_interface)
    monkeypatch.setattr("netwatch.ui.window.interface_counters", unavailable_interface)
    monkeypatch.setattr("netwatch.ui.window.probe_once", stop_after_probe)
    worker.sample_ready.connect(samples.append)
    worker.traffic_ready.connect(lambda down, up: traffic.append((down, up)))

    worker.run()

    assert len(samples) == 1
    assert samples[0].reachable
    assert traffic == []


def test_worker_recovers_interface_discovery_after_initial_failure(monkeypatch):
    worker = MonitorWorker("example.com", interval=0)
    samples = []
    traffic = []
    discovery_calls = 0
    counter_calls = 0

    def discover():
        nonlocal discovery_calls
        discovery_calls += 1
        if discovery_calls == 1:
            raise psutil.AccessDenied()
        return "eth0"

    def counters(_interface):
        nonlocal counter_calls
        counter_calls += 1
        if counter_calls == 1:
            return (1000, 2000)
        worker.stop()
        return (1100, 2200)

    monkeypatch.setattr("netwatch.ui.window.default_interface_name", discover)
    monkeypatch.setattr("netwatch.ui.window.interface_counters", counters)
    monkeypatch.setattr("netwatch.ui.window.probe_once", lambda target: sample(target))
    worker.sample_ready.connect(samples.append)
    worker.traffic_ready.connect(lambda down, up: traffic.append((down, up)))

    worker.run()

    assert len(samples) == 2
    assert discovery_calls == 2
    assert len(traffic) == 1
    assert traffic[0][0] >= 0
    assert traffic[0][1] >= 0

import pytest

from netwatch.core.engine import MonitorTarget, ProbeKind, execute_probe


def test_target_validation_and_kind_normalization():
    target = MonitorTarget.create("example.com", kind="dns", interval=2.0)
    assert target.kind is ProbeKind.DNS
    assert target.interval == 2.0


def test_reject_invalid_target_configuration():
    with pytest.raises(ValueError):
        MonitorTarget.create("example.com", interval=0.01)
    with pytest.raises(ValueError):
        MonitorTarget.create("example.com", port=70000)
    with pytest.raises(ValueError):
        MonitorTarget.create("example.com", path="relative")


@pytest.mark.parametrize("address", ["file:///etc/passwd", "ftp://example.com", "https://user:pass@example.com", "***example.com"])
def test_http_probe_rejects_non_http_or_credential_urls(address):
    target = MonitorTarget.create(address, kind=ProbeKind.HTTP)
    result = execute_probe(target)
    assert not result.success
    assert "ValueError" in result.error


import threading
import time
from datetime import UTC, datetime

from netwatch.core.engine import MonitoringEngine, ProbeResult


def test_engine_never_overlaps_probes_for_one_target(monkeypatch):
    import netwatch.core.engine as engine_module

    running = 0
    maximum_running = 0
    calls = 0
    lock = threading.Lock()
    two_completed = threading.Event()

    def slow_probe(target):
        nonlocal running, maximum_running, calls
        with lock:
            running += 1
            calls += 1
            maximum_running = max(maximum_running, running)
        time.sleep(0.35)
        with lock:
            running -= 1
            if calls >= 2:
                two_completed.set()
        return ProbeResult(
            target.target_id, target.address, target.kind, datetime.now(UTC), True, 1.0
        )

    monkeypatch.setattr(engine_module, "execute_probe", slow_probe)
    target = MonitorTarget.create("example.com", interval=0.2)
    engine = MonitoringEngine(lambda _result: None, max_workers=2)
    try:
        engine.add(target)
        assert two_completed.wait(2)
        with lock:
            assert maximum_running == 1
    finally:
        engine.close()


def test_engine_pause_resume_and_remove(monkeypatch):
    import netwatch.core.engine as engine_module

    completed = threading.Event()
    count = 0
    lock = threading.Lock()

    def quick_probe(target):
        return ProbeResult(
            target.target_id, target.address, target.kind, datetime.now(UTC), True, 1.0
        )

    def on_result(_result):
        nonlocal count
        with lock:
            count += 1
            if count >= 2:
                completed.set()

    monkeypatch.setattr(engine_module, "execute_probe", quick_probe)
    target = MonitorTarget.create("example.com", interval=0.2)
    engine = MonitoringEngine(on_result, max_workers=1)
    try:
        engine.add(target)
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            with lock:
                if count >= 1:
                    break
            time.sleep(0.01)
        else:
            pytest.fail("Initial probe did not complete")

        engine.set_enabled(target.target_id, False)
        time.sleep(0.3)
        with lock:
            assert count == 1

        engine.set_enabled(target.target_id, True)
        assert completed.wait(2)
        engine.remove(target.target_id)
        time.sleep(0.3)
        with lock:
            assert count == 2
        assert target.target_id not in {item.target_id for item in engine.targets()}
    finally:
        engine.close()

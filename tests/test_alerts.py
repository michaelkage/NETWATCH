from datetime import UTC, datetime

from netwatch.core.alerts import AlertManager
from netwatch.core.engine import ProbeKind, ProbeResult


def make_result(success, latency):
    return ProbeResult("id", "example.com", ProbeKind.ICMP, datetime.now(UTC),
                       success, latency, None if success else "No response")


def test_alert_transitions_and_recovery():
    manager = AlertManager()
    assert manager.evaluate(make_result(True, 10)) == []
    outage = manager.evaluate(make_result(False, None))
    assert outage[0].category == "outage"
    assert manager.evaluate(make_result(False, None)) == []
    recovery = manager.evaluate(make_result(True, 10))
    assert recovery[0].category == "recovery"

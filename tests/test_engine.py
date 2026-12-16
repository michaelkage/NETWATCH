from netwatch.core.engine import MonitorTarget, ProbeKind, execute_probe


def test_target_validation():
    target = MonitorTarget.create("example.com", interval=2.0, timeout=3.0)
    assert target.address == "example.com"
    assert target.interval == 2.0


def test_reject_invalid_target_configuration():
    import pytest
    with pytest.raises(ValueError):
        MonitorTarget.create("example.com", interval=0.01)
    with pytest.raises(ValueError):
        MonitorTarget.create("example.com", port=70000)


def test_dns_probe_reports_resolved_addresses():
    target = MonitorTarget.create("localhost", kind=ProbeKind.DNS, timeout=1.0)
    result = execute_probe(target)
    assert result.target_id == target.target_id
    assert result.kind is ProbeKind.DNS
    assert result.success
    assert result.details["resolved"] is True


def test_invalid_dns_probe_is_a_result_not_an_exception():
    target = MonitorTarget.create("invalid host name", kind=ProbeKind.DNS)
    result = execute_probe(target)
    assert not result.success
    assert result.error

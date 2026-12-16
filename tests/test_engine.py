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

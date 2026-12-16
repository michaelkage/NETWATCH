import pytest

from netwatch.network.diagnostics import resolve_dns


def test_dns_diagnostics_rejects_whitespace():
    with pytest.raises(ValueError):
        resolve_dns("not a hostname")


def test_dns_diagnostics_resolves_localhost():
    result = resolve_dns("localhost")
    assert result.success
    assert result.output
    assert result.elapsed_ms is not None

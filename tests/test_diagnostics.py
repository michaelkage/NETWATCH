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



def test_dns_diagnostics_does_not_change_global_socket_timeout():
    import socket

    previous = socket.getdefaulttimeout()
    result = resolve_dns("localhost")
    assert result.success
    assert socket.getdefaulttimeout() == previous


@pytest.mark.parametrize("timeout", [0, -1, float("nan"), float("inf"), float("-inf"), True, None])
def test_dns_diagnostics_rejects_non_finite_or_non_positive_timeout(timeout):
    with pytest.raises((TypeError, ValueError), match="finite positive"):
        resolve_dns("localhost", timeout=timeout)

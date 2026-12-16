from unittest.mock import patch

import pytest

from netwatch.network.native_ping import _validated_target, open_native_ping


@pytest.mark.parametrize("target", ["4.2.2.2", "example.com", "2001:4860:4860::8888"])
def test_valid_targets(target):
    assert _validated_target(target) == target


@pytest.mark.parametrize("target", ["", "bad host", "example.com;shutdown", "-t 4.2.2.2"])
def test_rejects_invalid_targets(target):
    with pytest.raises(ValueError):
        _validated_target(target)


@patch("netwatch.network.native_ping.subprocess.Popen")
@patch("netwatch.network.native_ping.platform.system", return_value="Windows")
def test_windows_opens_native_continuous_ping(_system, popen):
    open_native_ping("4.2.2.2")
    args, kwargs = popen.call_args
    assert args[0][:4] == ["cmd.exe", "/k", "ping", "-t"]
    assert args[0][4] == "4.2.2.2"
    assert "creationflags" in kwargs

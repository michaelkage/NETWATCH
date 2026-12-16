import json
from io import BytesIO
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from netwatch.core.updater import LATEST_RELEASE_API, check_for_update


class FakeResponse(BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def release(tag="v0.2.0"):
    return {
        "tag_name": tag,
        "html_url": "https://github.com/michaelkage/NETWATCH/releases/tag/" + tag,
        "draft": False,
        "prerelease": False,
    }


def test_update_available():
    payload = json.dumps(release()).encode()
    with patch("netwatch.core.updater.urlopen", return_value=FakeResponse(payload)) as request:
        result = check_for_update("0.1.0")
    assert request.call_args.args[0].full_url == LATEST_RELEASE_API
    assert request.call_args.kwargs["timeout"] == 5.0
    assert result.status == "available"
    assert result.latest_version == "0.2.0"
    assert result.release_url.endswith("/v0.2.0")


def test_current_version_is_not_reported_as_update():
    payload = json.dumps(release("v0.1.0")).encode()
    with patch("netwatch.core.updater.urlopen", return_value=FakeResponse(payload)):
        result = check_for_update("0.1.0")
    assert result.status == "current"


def test_no_release_yet_is_a_non_error_state():
    error = HTTPError(LATEST_RELEASE_API, 404, "Not Found", {}, None)
    with patch("netwatch.core.updater.urlopen", side_effect=error):
        result = check_for_update("0.1.0")
    assert result.status == "unreleased"


def test_network_failure_is_reported_without_raising():
    with patch("netwatch.core.updater.urlopen", side_effect=URLError("offline")):
        result = check_for_update("0.1.0")
    assert result.status == "error"
    assert "offline" in result.message


def test_invalid_version_is_rejected():
    payload = json.dumps(release("nightly")).encode()
    with patch("netwatch.core.updater.urlopen", return_value=FakeResponse(payload)):
        result = check_for_update("0.1.0")
    assert result.status == "error"

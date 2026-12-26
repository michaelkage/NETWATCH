import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from netwatch.core.config import Settings
from netwatch.ui import observatory


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


def test_signal_observatory_builds_all_product_pages(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(observatory, "Settings", lambda: Settings(tmp_path / "settings.json"))
    monkeypatch.setattr(observatory, "discover_neighbours", list)
    monkeypatch.setattr(observatory, "default_interface_name", lambda: None)
    monkeypatch.setattr(observatory, "_active_wifi_info", lambda: (None, None))

    window = observatory.ObservatoryWindow()
    assert window.pages.count() == 7
    assert window.page_title.text() == "Home"

    window.show_page("Devices")
    assert window.page_title.text() == "Devices"
    assert window.pages.currentIndex() == window.page_index["Devices"]
    window.close()



def test_linux_wifi_info_preserves_ssid_with_spaces(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(observatory.platform, "system", lambda: "Linux")
    monkeypatch.setattr(
        observatory.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=0,
            stdout="IN-USE  SSID  BSSID\n*  My Home WiFi  AA:BB:CC:DD:EE:FF\n",
        ),
    )

    assert observatory._active_wifi_info() == ("My Home WiFi", "AA:BB:CC:DD:EE:FF")


def test_windows_wifi_info_reads_ssid_and_bssid(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(observatory.platform, "system", lambda: "Windows")
    monkeypatch.setattr(
        observatory.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=0,
            stdout="Name : Wi-Fi\nSSID : Home Network\nBSSID 1 : aa:bb:cc:dd:ee:ff\n",
        ),
    )

    assert observatory._active_wifi_info() == ("Home Network", "AA:BB:CC:DD:EE:FF")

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
    monkeypatch.setattr(observatory, "discover_neighbours", lambda: [])
    monkeypatch.setattr(observatory, "default_interface_name", lambda: None)
    monkeypatch.setattr(observatory, "_active_wifi_name", lambda: None)

    window = observatory.ObservatoryWindow()
    assert window.pages.count() == 7
    assert window.page_title.text() == "Home"

    window.show_page("Devices")
    assert window.page_title.text() == "Devices"
    assert window.pages.currentIndex() == window.page_index["Devices"]
    window.close()

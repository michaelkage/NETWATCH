import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from netwatch.ui.window import MainWindow


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


def test_native_ping_button_uses_current_target(qapp, monkeypatch):
    calls = []
    monkeypatch.setattr("netwatch.ui.window.open_native_ping", calls.append)
    window = MainWindow()
    window.target_input.setText("example.com")

    window.native_ping_button.click()

    assert calls == ["example.com"]
    assert "continuous ping" in window.status_detail.text()
    window.close()


def test_native_ping_failure_is_shown(qapp, monkeypatch):
    def fail(_target):
        raise RuntimeError("No supported terminal emulator was found.")

    monkeypatch.setattr("netwatch.ui.window.open_native_ping", fail)
    window = MainWindow()

    window.native_ping_button.click()

    assert "No supported terminal emulator" in window.status_detail.text()
    window.close()


def test_empty_target_uses_default_provider(qapp, monkeypatch):
    monkeypatch.setattr("netwatch.ui.window.MonitorWorker.start", lambda _self: None)
    window = MainWindow()
    window.target_input.clear()

    window.start_button.click()

    assert window.worker is not None
    assert window.worker.target == "4.2.2.2"
    assert window.orbit.running
    window.close()


def test_orbit_provider_selection_updates_default_target(qapp, monkeypatch):
    window = MainWindow()
    monkeypatch.setattr(window.settings, "set", lambda key, value: window.settings.values.__setitem__(key, value))
    window._select_provider("1.1.1.1")
    assert window.target_input.text() == "1.1.1.1"
    assert window.orbit.selected == "1.1.1.1"
    assert "Cloudflare" in window.hero_target.text()
    window.close()


def test_orbit_animation_only_runs_while_monitoring(qapp):
    window = MainWindow()
    assert not window.orbit.timer.isActive()

    window.orbit.set_running(True)
    assert window.orbit.timer.isActive()

    window.orbit.set_running(False)
    assert not window.orbit.timer.isActive()
    window.close()


def test_multi_target_result_has_initialized_statistics(qapp, monkeypatch):
    from datetime import UTC, datetime

    from netwatch.core.engine import ProbeKind, ProbeResult

    window = MainWindow()
    monkeypatch.setattr(window.engine, "add", lambda _target: None)
    window.multi_target_input.setText("example.com")
    window.multi_kind.setCurrentText("DNS")
    window.add_multi_target()

    target_id = next(iter(window.multi_targets))
    assert target_id in window.multi_stats

    window.update_multi_result(
        ProbeResult(
            target_id=target_id,
            target="example.com",
            kind=ProbeKind.DNS,
            timestamp=datetime.now(UTC),
            success=True,
            latency_ms=12.5,
        )
    )

    assert window.multi_stats[target_id].snapshot().received == 1
    assert window.cards["latency"].value.text() == "12.5 ms"
    window.close()


def test_selecting_target_restores_saved_latency_graph(qapp, monkeypatch):
    window = MainWindow()
    monkeypatch.setattr(window.engine, "add", lambda _target: None)
    monkeypatch.setattr(
        window.history_store,
        "history",
        lambda _target_id, limit=1000: [
            {"latency_ms": 14.5},
            {"latency_ms": None},
            {"latency_ms": 21.0},
        ],
    )
    window.multi_target_input.setText("history.example")
    window.multi_kind.setCurrentText("DNS")
    window.add_multi_target()

    assert list(window.graph.values) == [14.5, None, 21.0]
    assert window.cards["latency"].value.text() == "21.0 ms"
    window.close()


def test_main_window_uses_vertical_scrolling_and_responsive_metric_grid(qapp):
    from PySide6.QtWidgets import QScrollArea

    window = MainWindow()
    assert isinstance(window.centralWidget(), QScrollArea)
    assert window.centralWidget().widgetResizable()

    window.resize(800, 650)
    window._relayout_metric_cards()
    assert window._metric_columns == 2
    assert window.cards_grid.count() == 6

    window.resize(1100, 800)
    window._relayout_metric_cards()
    assert window._metric_columns == 3
    assert window.cards_grid.count() == 6
    window.close()



def test_traffic_graph_records_download_and_upload_samples(qapp):
    window = MainWindow()

    window.update_traffic(2048.0, 1024.0)

    assert list(window.traffic_graph.download) == [2048.0]
    assert list(window.traffic_graph.upload) == [1024.0]
    assert window.cards["download"].value.text() == "2.0 KiB/s"
    assert window.cards["upload"].value.text() == "1.0 KiB/s"
    window.close()



def test_latency_graph_exposes_millisecond_scale_and_probe_context(qapp):
    from netwatch.ui.window import LatencyGraph

    graph = LatencyGraph()
    assert graph.minimumHeight() >= 180
    assert "milliseconds" in graph.toolTip()
    graph.add_sample(18.5)
    graph.add_sample(None)
    graph.add_sample(24.0)
    assert list(graph.values) == [18.5, None, 24.0]


def test_traffic_graph_formats_byte_rates_with_explicit_units(qapp):
    from netwatch.ui.window import TrafficGraph

    assert TrafficGraph.format_rate(512) == "512 B/s"
    assert TrafficGraph.format_rate(2048) == "2.0 KiB/s"
    assert TrafficGraph.format_rate(2 * 1024 * 1024) == "2.0 MiB/s"

    graph = TrafficGraph()
    graph.add_sample(2048, 1024)
    assert list(graph.download) == [2048]
    assert list(graph.upload) == [1024]


def test_dashboard_sections_stack_on_narrow_windows_and_split_on_wide(qapp):
    from PySide6.QtWidgets import QBoxLayout

    window = MainWindow()
    window.resize(800, 650)
    window._relayout_dashboard_sections()
    assert window.hero_row.direction() == QBoxLayout.Direction.TopToBottom
    assert window.graph_row.direction() == QBoxLayout.Direction.TopToBottom

    window.resize(1180, 820)
    window._relayout_dashboard_sections()
    assert window.hero_row.direction() == QBoxLayout.Direction.LeftToRight
    assert window.graph_row.direction() == QBoxLayout.Direction.LeftToRight
    window.close()

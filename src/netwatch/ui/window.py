import platform
import sqlite3
import threading
import time
import uuid
from collections import deque
from dataclasses import replace

import psutil
from PySide6.QtCore import QObject, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPen
from PySide6.QtWidgets import (
    QBoxLayout,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from netwatch import __version__
from netwatch.core.alerts import AlertManager
from netwatch.core.config import Settings
from netwatch.core.engine import MonitoringEngine, MonitorTarget, ProbeKind, ProbeResult
from netwatch.core.export import export_history
from netwatch.core.models import ProbeSample
from netwatch.core.statistics import TargetStatistics
from netwatch.core.storage import HistoryStore
from netwatch.core.updater import check_for_update
from netwatch.network.interfaces import default_interface_name, interface_counters
from netwatch.network.native_ping import open_native_ping
from netwatch.network.probe import probe_once
from netwatch.ui.command_center import OrbitControl


class MonitorBridge(QObject):
    result_ready = Signal(object)


class MonitorWorker(QThread):
    sample_ready = Signal(object)
    traffic_ready = Signal(float, float)

    def __init__(self, target: str, interval: float = 1.0) -> None:
        super().__init__()
        self.target, self.interval = target, interval
        self._stop_event = threading.Event()

    def stop(self) -> None:
        self._stop_event.set()

    def run(self) -> None:
        # Interface discovery and counters are best-effort telemetry. They must
        # never prevent ICMP probes from running when an adapter is unavailable.
        interface = None
        previous = None
        previous_time = time.monotonic()
        try:
            interface = default_interface_name()
            previous = interface_counters(interface)
        except (OSError, psutil.Error):
            pass

        while not self._stop_event.is_set():
            started = time.monotonic()
            self.sample_ready.emit(probe_once(self.target))

            try:
                if interface is None:
                    interface = default_interface_name()
                current = interface_counters(interface)
                now = time.monotonic()
                if previous is not None:
                    elapsed = max(now - previous_time, 0.001)
                    download = max(0, current[0] - previous[0]) / elapsed
                    upload = max(0, current[1] - previous[1]) / elapsed
                    self.traffic_ready.emit(download, upload)
                previous, previous_time = current, now
            except (OSError, psutil.Error):
                # Retry discovery/counter collection on the next interval.
                interface = None
                previous = None

            self._stop_event.wait(max(0.0, self.interval - (time.monotonic() - started)))


class UpdateCheckWorker(QThread):
    result_ready = Signal(object)

    def run(self) -> None:
        self.result_ready.emit(check_for_update(__version__))


class MetricCard(QFrame):
    def __init__(self, title: str, value: str, subtitle: str) -> None:
        super().__init__()
        self.setObjectName("metricCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(17, 14, 17, 15)
        caption = QLabel(title.upper())
        caption.setObjectName("eyebrow")
        self.value = QLabel(value)
        self.value.setObjectName("metricValue")
        self.subtitle = QLabel(subtitle)
        self.subtitle.setObjectName("muted")
        layout.addWidget(caption)
        layout.addWidget(self.value)
        layout.addWidget(self.subtitle)

    def set_value(self, value: str, subtitle: str) -> None:
        self.value.setText(value)
        self.subtitle.setText(subtitle)


class LatencyGraph(QWidget):
    """Latency history with an explicit millisecond scale and sample direction."""

    def __init__(self) -> None:
        super().__init__()
        self.values: deque[float | None] = deque(maxlen=90)
        self.setMinimumHeight(190)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAccessibleName("Latency history chart")
        self.setToolTip("Probe round-trip latency in milliseconds. Gaps indicate probes with no response.")

    def add_sample(self, value: float | None) -> None:
        self.values.append(value)
        self.update()

    def paintEvent(self, event) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = self.rect().adjusted(54, 12, -12, -28)
        valid = [value for value in self.values if value is not None]
        ceiling = max(20.0, max(valid) * 1.25) if valid else 20.0

        painter.setPen(QPen(QColor(48, 64, 55), 1, Qt.PenStyle.DotLine))
        for fraction in (0.0, 0.5, 1.0):
            y = int(area.bottom() - fraction * area.height())
            painter.drawLine(int(area.left()), y, int(area.right()), y)
            painter.setPen(QColor(153, 174, 160))
            painter.drawText(
                0, y - 9, 45, 18,
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                f"{ceiling * fraction:.0f} ms",
            )
            painter.setPen(QPen(QColor(48, 64, 55), 1, Qt.PenStyle.DotLine))

        painter.setPen(QColor(153, 174, 160))
        painter.drawText(int(area.left()), self.height() - 22, 100, 16,
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "OLDEST")
        painter.drawText(int(area.right()) - 100, self.height() - 22, 100, 16,
                         Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, "LATEST")

        if not valid:
            painter.setPen(QColor(135, 153, 142))
            painter.drawText(area, Qt.AlignmentFlag.AlignCenter, "Waiting for the first probe…")
            return

        painter.setPen(QPen(QColor(0, 220, 145), 2))
        previous = None
        count = len(self.values)
        for index, value in enumerate(self.values):
            if value is None:
                previous = None
                continue
            point = (
                int(area.left() + area.width() * index / max(1, count - 1)),
                int(area.bottom() - min(value, ceiling) / ceiling * area.height()),
            )
            if previous is not None:
                painter.drawLine(previous[0], previous[1], point[0], point[1])
            previous = point


class TrafficGraph(QWidget):
    """Rolling interface throughput chart; values are measured in bytes per second."""

    def __init__(self) -> None:
        super().__init__()
        self.download: deque[float] = deque(maxlen=60)
        self.upload: deque[float] = deque(maxlen=60)
        self.setMinimumHeight(150)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAccessibleName("Network interface throughput chart")
        self.setToolTip("Download and upload rates from interface byte counters. This is not an internet speed test.")

    @staticmethod
    def format_rate(value: float) -> str:
        if value >= 1024 * 1024:
            return f"{value / (1024 * 1024):.1f} MiB/s"
        if value >= 1024:
            return f"{value / 1024:.1f} KiB/s"
        return f"{value:.0f} B/s"

    def add_sample(self, download: float, upload: float) -> None:
        self.download.append(max(0.0, download))
        self.upload.append(max(0.0, upload))
        self.update()

    def paintEvent(self, event) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = self.rect().adjusted(74, 10, -12, -28)
        peak = max((*self.download, *self.upload), default=0.0)
        ceiling = max(1024.0, peak * 1.2)

        painter.setPen(QPen(QColor(48, 64, 55), 1, Qt.PenStyle.DotLine))
        for fraction in (0.0, 0.5, 1.0):
            y = int(area.bottom() - fraction * area.height())
            painter.drawLine(int(area.left()), y, int(area.right()), y)
            painter.setPen(QColor(153, 174, 160))
            painter.drawText(
                0, y - 9, 66, 18,
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                self.format_rate(ceiling * fraction),
            )
            painter.setPen(QPen(QColor(48, 64, 55), 1, Qt.PenStyle.DotLine))

        painter.setPen(QColor(153, 174, 160))
        painter.drawText(int(area.left()), self.height() - 22, 100, 16,
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "OLDER")
        painter.drawText(int(area.right()) - 100, self.height() - 22, 100, 16,
                         Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, "NOW")

        if not self.download:
            painter.setPen(QColor(135, 153, 142))
            painter.drawText(area, Qt.AlignmentFlag.AlignCenter, "Traffic activity will appear here.")
            return

        for values, color in (
            (self.download, QColor("#00dc91")),
            (self.upload, QColor("#62a8ff")),
        ):
            painter.setPen(QPen(color, 2))
            previous = None
            count = len(values)
            for index, value in enumerate(values):
                point = (
                    int(area.left() + area.width() * index / max(1, count - 1)),
                    int(area.bottom() - min(value, ceiling) / ceiling * area.height()),
                )
                if previous is not None:
                    painter.drawLine(previous[0], previous[1], point[0], point[1])
                previous = point


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("NETWATCH")
        self.setMinimumSize(720, 560)
        self.resize(1180, 820)
        self.setStyleSheet("""
            QMainWindow, QWidget { background:#0b100e; color:#edf4ef; font-family:'Segoe UI'; font-size:10pt; }
            QScrollArea { border:0; background:#0b100e; }
            QFrame#panel, QFrame#metricCard { background:#121b17; border:1px solid #2d4035; border-radius:12px; }
            QFrame#metricCard { min-height:112px; }
            QLabel { background:transparent; }
            QLabel#muted { color:#b4c4ba; font-size:9.5pt; }
            QLabel#eyebrow { color:#a9c0b2; font-size:9pt; font-weight:700; letter-spacing:1px; }
            QLabel#metricValue { color:#f3faf5; font-size:24px; font-weight:700; }
            QLabel#brand { color:#f3faf5; font-size:22px; font-weight:800; letter-spacing:2px; }
            QLabel#heroValue { color:#f3faf5; font-size:25px; font-weight:700; }
            QLineEdit, QComboBox, QListWidget { background:#0b100e; border:1px solid #40564a; border-radius:8px; padding:9px 11px; color:#f0f6f2; selection-background-color:#176b4d; min-height:22px; }
            QLineEdit:focus, QComboBox:focus, QListWidget:focus { border:1px solid #00dc91; }
            QListWidget { padding:5px; }
            QListWidget::item { padding:7px 8px; border-radius:5px; }
            QListWidget::item:selected { background:#1d4936; color:#ffffff; }
            QPushButton { background:#00dc91; color:#07130e; border:0; border-radius:8px; padding:9px 13px; min-height:22px; font-weight:700; }
            QPushButton:hover { background:#35edac; }
            QPushButton:pressed { background:#00b879; }
            QPushButton:disabled { background:#26372e; color:#84968b; }
            QCheckBox { color:#edf4ef; spacing:8px; }
            QCheckBox::indicator { width:17px; height:17px; }
        """)
        self.stats = TargetStatistics()
        self.worker: MonitorWorker | None = None
        self.update_worker: UpdateCheckWorker | None = None
        self.latest_release_url: str | None = None
        self._closing = False
        self.bridge = MonitorBridge()
        self.bridge.result_ready.connect(self.update_multi_result)
        self.multi_targets: dict[str, MonitorTarget] = {}
        self.multi_stats: dict[str, TargetStatistics] = {}
        self.settings = Settings()
        self.history_store: HistoryStore | None = None
        try:
            self.history_store = HistoryStore(self.settings.path.parent / "history.sqlite3")
        except (OSError, sqlite3.Error):
            pass
        self.alerts = AlertManager()
        self.current_target_id: str | None = None
        self.engine = MonitoringEngine(self.bridge.result_ready.emit, max_workers=int(self.settings.get("max_concurrent_probes")))
        self.history_count = 0
        self._build_ui()
        if self.history_store is None:
            self.history_status.setText("Local history is unavailable; live monitoring remains usable.")
            self.status_detail.setText("Could not open the local history database.")
        else:
            try:
                self.history_store.prune(int(self.settings.get("history_retention_days")))
            except (OSError, sqlite3.Error, ValueError):
                self.status_detail.setText("History retention cleanup could not be completed.")
        self._maybe_check_for_updates()

    def panel(self, title: str) -> tuple[QFrame, QVBoxLayout]:
        frame = QFrame()
        frame.setObjectName("panel")
        box = QVBoxLayout(frame)
        box.setContentsMargins(18, 15, 18, 16)
        heading = QLabel(title.upper())
        heading.setObjectName("eyebrow")
        box.addWidget(heading)
        return frame, box

    def _build_ui(self) -> None:
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(20, 18, 20, 22)
        layout.setSpacing(16)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(content)
        self.setCentralWidget(scroll)

        header = QHBoxLayout()
        brand = QLabel("NETWATCH")
        brand.setObjectName("brand")
        tagline = QLabel("NETWORK INTELLIGENCE")
        tagline.setObjectName("muted")
        os_name = QLabel(platform.system().upper())
        os_name.setObjectName("muted")
        header.addWidget(brand)
        header.addSpacing(10)
        header.addWidget(tagline)
        header.addStretch()
        header.addWidget(os_name)
        layout.addLayout(header)

        controls, control_box = self.panel("Probe target")
        primary_grid = QGridLayout()
        primary_grid.setHorizontalSpacing(10)
        primary_grid.setVerticalSpacing(10)
        primary_grid.setColumnStretch(0, 1)
        primary_grid.setColumnStretch(1, 1)
        primary_grid.setColumnStretch(2, 1)
        self.target_input = QLineEdit(str(self.settings.get("default_target")))
        self.target_input.setPlaceholderText("Hostname or IP address")
        self.target_input.returnPressed.connect(self.toggle_monitoring)
        self.start_button = QPushButton("Start monitoring")
        self.start_button.clicked.connect(self.toggle_monitoring)
        self.native_ping_button = QPushButton("Open native ping ↗")
        self.native_ping_button.setStyleSheet(
            "background:#24342c;color:#dce9e0;border:1px solid #405448;"
        )
        self.native_ping_button.clicked.connect(self.open_native_ping_terminal)
        self.export_button = QPushButton("Export history")
        self.export_button.setStyleSheet(
            "background:#24342c;color:#dce9e0;border:1px solid #405448;"
        )
        self.export_button.setEnabled(False)
        self.export_button.clicked.connect(self.export_current_history)
        primary_grid.addWidget(self.target_input, 0, 0, 1, 3)
        primary_grid.addWidget(self.start_button, 1, 0)
        primary_grid.addWidget(self.native_ping_button, 1, 1)
        primary_grid.addWidget(self.export_button, 1, 2)
        control_box.addLayout(primary_grid)

        multi_grid = QGridLayout()
        multi_grid.setHorizontalSpacing(10)
        multi_grid.setVerticalSpacing(9)
        multi_grid.setColumnStretch(0, 2)
        multi_grid.setColumnStretch(1, 1)
        multi_grid.setColumnStretch(2, 1)
        self.multi_target_input = QLineEdit()
        self.multi_target_input.setPlaceholderText("Additional target (hostname, IP or URL)")
        self.multi_kind = QComboBox()
        self.multi_kind.addItems([kind.value.upper() for kind in ProbeKind])
        self.multi_port = QLineEdit()
        self.multi_port.setPlaceholderText("Port")
        self.multi_port.setMaximumWidth(150)
        self.add_multi_button = QPushButton("Add target")
        self.add_multi_button.clicked.connect(self.add_multi_target)
        multi_grid.addWidget(self.multi_target_input, 0, 0, 1, 2)
        multi_grid.addWidget(self.multi_kind, 0, 2)
        multi_grid.addWidget(self.multi_port, 1, 0)
        multi_grid.addWidget(self.add_multi_button, 1, 1)
        control_box.addLayout(multi_grid)
        self.multi_target_list = QListWidget()
        self.multi_target_list.setMinimumHeight(76)
        self.multi_target_list.setMaximumHeight(132)
        self.multi_target_list.currentItemChanged.connect(self.select_multi_target)
        control_box.addWidget(self.multi_target_list)
        multi_actions = QHBoxLayout()
        self.multi_pause_button = QPushButton("Pause selected")
        self.multi_pause_button.clicked.connect(self.toggle_multi_target)
        self.multi_remove_button = QPushButton("Remove selected")
        self.multi_remove_button.clicked.connect(self.remove_multi_target)
        multi_actions.addWidget(self.multi_pause_button)
        multi_actions.addWidget(self.multi_remove_button)
        multi_actions.addStretch()
        control_box.addLayout(multi_actions)
        self.advanced_toggle = QCheckBox("Show advanced tools and settings")
        controls.setVisible(False)
        self.advanced_toggle.toggled.connect(controls.setVisible)

        hero = QFrame()
        hero.setObjectName("panel")
        self.hero_row = QBoxLayout(QBoxLayout.Direction.LeftToRight, hero)
        self.hero_row.setContentsMargins(19, 15, 19, 15)
        left = QVBoxLayout()
        self.status = QLabel("●  READY")
        self.status.setObjectName("eyebrow")
        self.hero_target = QLabel("4.2.2.2")
        self.hero_target.setObjectName("heroValue")
        self.status_detail = QLabel("Start monitoring to collect live measurements.")
        self.status_detail.setObjectName("muted")
        self.status_detail.setWordWrap(True)
        self.hero_target.setWordWrap(True)
        left.addWidget(self.status)
        left.addWidget(self.hero_target)
        left.addWidget(self.status_detail)
        self.hero_row.addLayout(left, 1)
        self.orbit = OrbitControl()
        self.orbit.set_provider(str(self.settings.get("default_target")))
        self.orbit.power_clicked.connect(self.toggle_monitoring)
        self.orbit.provider_selected.connect(self._select_provider)
        self.hero_row.addWidget(self.orbit, 2)
        self.live = QLabel("STANDBY")
        self.live.setStyleSheet("border:1px solid #34483c;border-radius:7px;padding:7px 10px;color:#8fa398;font-weight:700;")
        self.hero_row.addWidget(self.live, 0, Qt.AlignmentFlag.AlignTop)
        layout.addWidget(hero)

        self.cards_grid = QGridLayout()
        self.cards_grid.setSpacing(12)
        self.cards_grid.setContentsMargins(0, 0, 0, 0)
        self.cards = {
            "latency": MetricCard("Latency", "—", "Round-trip time"),
            "jitter": MetricCard("Jitter", "—", "Smoothed RTT variation"),
            "loss": MetricCard("Packet loss", "—", "Rolling sample window"),
            "received": MetricCard("Responses", "0 / 0", "Received / sent"),
            "download": MetricCard("Download", "0 KB/s", "Interface traffic"),
            "upload": MetricCard("Upload", "0 KB/s", "Interface traffic"),
        }
        self._relayout_metric_cards()
        layout.addLayout(self.cards_grid)

        graph_panel, graph_box = self.panel("Probe latency · milliseconds · last 90 probes")
        self.graph = LatencyGraph()
        graph_box.addWidget(self.graph)

        traffic_panel, traffic_box = self.panel("Interface throughput · bytes per second · last 60 samples")
        traffic_legend = QLabel("● DOWNLOAD     ● UPLOAD")
        traffic_legend.setObjectName("muted")
        traffic_box.addWidget(traffic_legend)
        self.traffic_graph = TrafficGraph()
        traffic_box.addWidget(self.traffic_graph)

        self.graph_row = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.graph_row.setSpacing(12)
        self.graph_row.addWidget(graph_panel, 1)
        self.graph_row.addWidget(traffic_panel, 1)
        layout.addLayout(self.graph_row, 1)

        self.history_status = QLabel("History is saved locally on this device.")
        self.history_status.setObjectName("muted")
        layout.addWidget(self.history_status)

        # Keep target management out of the primary monitoring view.
        layout.addWidget(self.advanced_toggle)
        layout.addWidget(controls)

        update_panel, update_box = self.panel("Software updates")
        update_pref_row = QHBoxLayout()
        self.auto_update_checkbox = QCheckBox("Check for updates automatically")
        self.auto_update_checkbox.setChecked(bool(self.settings.get("check_for_updates")))
        self.auto_update_checkbox.toggled.connect(self.set_auto_update_checks)
        self.update_status = QLabel("Update checks use GitHub Releases.")
        self.update_status.setObjectName("muted")
        self.check_updates_button = QPushButton("Check for updates")
        self.check_updates_button.clicked.connect(self.check_for_updates)
        self.view_update_button = QPushButton("View release")
        self.view_update_button.setEnabled(False)
        self.view_update_button.clicked.connect(self.open_update_release)
        self.update_status.setWordWrap(True)
        update_pref_row.addWidget(self.auto_update_checkbox)
        update_pref_row.addWidget(self.update_status, 1)
        update_actions = QHBoxLayout()
        update_actions.addStretch()
        update_actions.addWidget(self.check_updates_button)
        update_actions.addWidget(self.view_update_button)
        update_box.addLayout(update_pref_row)
        update_box.addLayout(update_actions)
        update_panel.setVisible(False)
        self.advanced_toggle.toggled.connect(update_panel.setVisible)
        layout.addWidget(update_panel)

        footer = QLabel("ICMP reachability and interface traffic are measured independently. Some networks block ICMP; traffic rates are not a speed test.")
        footer.setObjectName("muted")
        footer.setWordWrap(True)
        footer.setVisible(False)
        self.advanced_toggle.toggled.connect(footer.setVisible)
        layout.addWidget(footer)
    def _relayout_dashboard_sections(self) -> None:
        direction = (
            QBoxLayout.Direction.TopToBottom
            if self.width() < 940
            else QBoxLayout.Direction.LeftToRight
        )
        self.hero_row.setDirection(direction)
        self.graph_row.setDirection(direction)

    def _relayout_metric_cards(self) -> None:
        columns = 2 if self.width() < 940 else 3
        while self.cards_grid.count():
            self.cards_grid.takeAt(0)
        for index, card in enumerate(self.cards.values()):
            self.cards_grid.addWidget(card, index // columns, index % columns)
        self._metric_columns = columns

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "cards_grid"):
            self._relayout_metric_cards()
            self._relayout_dashboard_sections()

    def _select_provider(self, address: str) -> None:
        names = {server: name for name, server in OrbitControl.PROVIDERS}
        if self.worker and self.worker.isRunning():
            self.toggle_monitoring()
        self.target_input.setText(address)
        try:
            self.settings.set("default_target", address)
        except (OSError, ValueError):
            pass
        self.hero_target.setText(f"{names.get(address, 'Custom')} · {address}")
        self.status_detail.setText(f"Ready to check your connection using {names.get(address, 'the selected provider')}.")
        self.orbit.set_provider(address)

    def set_auto_update_checks(self, enabled: bool) -> None:
        try:
            self.settings.set("check_for_updates", enabled)
            self.update_status.setText(
                "Automatic update checks are enabled."
                if enabled
                else "Automatic update checks are disabled."
            )
        except (OSError, TypeError, ValueError) as exc:
            self.update_status.setText(f"Could not save update preference: {exc}")

    def _maybe_check_for_updates(self) -> None:
        if not self.settings.get("check_for_updates"):
            return
        last_check = float(self.settings.get("last_update_check"))
        if time.time() - last_check >= 24 * 60 * 60:
            self.check_for_updates()

    def check_for_updates(self) -> None:
        if self.update_worker is not None and self.update_worker.isRunning():
            return
        self.check_updates_button.setEnabled(False)
        self.update_status.setText("Checking GitHub Releases…")
        try:
            self.settings.set("last_update_check", time.time())
        except (OSError, TypeError, ValueError):
            pass
        worker = UpdateCheckWorker(self)
        worker.result_ready.connect(self._handle_update_check)
        worker.finished.connect(self._update_worker_finished)
        self.update_worker = worker
        worker.start()

    def _handle_update_check(self, result) -> None:
        if self._closing:
            return
        self.latest_release_url = result.release_url
        self.view_update_button.setEnabled(
            result.status == "available" and bool(result.release_url)
        )
        if result.status == "available":
            self.update_status.setText(
                f"NETWATCH {result.latest_version} is available "
                f"(installed: {result.current_version})."
            )
        elif result.status == "current":
            self.update_status.setText(f"You're up to date (v{result.current_version}).")
        else:
            self.update_status.setText(result.message)

    def _update_worker_finished(self) -> None:
        self.update_worker = None
        self.check_updates_button.setEnabled(True)

    def open_update_release(self) -> None:
        if self.latest_release_url:
            QDesktopServices.openUrl(QUrl(self.latest_release_url))

    def open_native_ping_terminal(self) -> None:
        try:
            open_native_ping(self.target_input.text())
            self.status_detail.setText(
                "Opened the operating system terminal with a continuous ping."
            )
        except (OSError, ValueError, RuntimeError) as exc:
            self.status_detail.setText(str(exc))

    def toggle_monitoring(self) -> None:
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            if not self.worker.wait(3000):
                self.status_detail.setText("Waiting for the current probe to finish…")
                return
            self.worker = None
            self.target_input.setDisabled(False)
            self.start_button.setText("Start monitoring")
            self.orbit.set_running(False)
            self.status.setText("●  PAUSED")
            self.live.setText("PAUSED")
            return
        if self.multi_targets:
            self.status_detail.setText(
                "Pause or remove multi-target sessions before starting the quick ICMP monitor."
            )
            return
        target = self.target_input.text().strip()
        if not target:
            target = "4.2.2.2"
            self.target_input.setText(target)
        self.stats = TargetStatistics()
        self.alerts = AlertManager()
        self.current_target_id = uuid.uuid5(
            uuid.NAMESPACE_URL, f"netwatch:icmp:{target.casefold()}"
        ).hex
        self.history_count = 0
        self.export_button.setEnabled(self.history_store is not None)
        try:
            self.settings.set("default_target", target)
        except (OSError, ValueError):
            self.status_detail.setText("Could not save the default target; monitoring will continue.")
        if self.history_store is not None:
            try:
                self.history_count = len(
                    self.history_store.history(self.current_target_id, limit=100_000)
                )
                self.history_status.setText(
                    f"{self.history_count:,} saved samples for {target} · stored locally"
                )
            except (OSError, sqlite3.Error, ValueError):
                self.history_status.setText("Could not read saved history; live monitoring continues.")
        else:
            self.history_status.setText("Local history is unavailable; live monitoring continues.")
        self.graph.values.clear()
        self.graph.update()
        self.hero_target.setText(target)
        self.worker = MonitorWorker(target)
        self.worker.sample_ready.connect(self.update_sample)
        self.worker.traffic_ready.connect(self.update_traffic)
        self.worker.start()
        self.target_input.setDisabled(True)
        self.start_button.setText("Stop monitoring")
        self.orbit.set_running(True)
        self.status.setText("●  MONITORING")
        self.live.setText("LIVE")

    def update_sample(self, sample) -> None:
        if self._closing:
            return
        self.stats.add(sample)
        result = self.stats.snapshot()
        alert_message: str | None = None
        if self.current_target_id is not None and self.history_store is not None:
            persisted = ProbeResult(
                self.current_target_id,
                sample.target,
                ProbeKind.ICMP,
                sample.timestamp,
                sample.reachable,
                sample.latency_ms,
                sample.error,
            )
            try:
                self.history_store.add_sample(persisted)
                self.history_count += 1
                self.history_status.setText(
                    f"{self.history_count:,} saved samples for {sample.target} · stored locally"
                )
                events = self.alerts.evaluate(persisted, result.loss_percent)
                for alert in events:
                    self.history_store.add_event(
                        alert.severity, alert.category, alert.message, alert.target_id
                    )
                    alert_message = alert.message
            except (OSError, sqlite3.Error, ValueError) as exc:
                self.history_status.setText(f"Local history unavailable: {exc}")
        self.cards["latency"].set_value(f"{sample.latency_ms:.1f} ms" if sample.latency_ms is not None else "TIMEOUT",
                                        "round-trip time" if sample.reachable else "No ICMP response")
        self.cards["jitter"].set_value(f"{result.jitter_ms:.1f} ms" if result.jitter_ms is not None else "—",
                                       "smoothed RTT variation")
        self.cards["loss"].set_value(f"{result.loss_percent:.1f}%", "rolling sample window")
        self.cards["received"].set_value(f"{result.received} / {result.sent}", "received / sent")
        self.graph.add_sample(sample.latency_ms)
        self.status.setText("●  CONNECTION LOOKS GOOD" if sample.reachable else "●  NO REPLY YET")
        self.status_detail.setText(
            alert_message or sample.error or "Latest probe received successfully."
        )
        self.live.setText("CONNECTED" if sample.reachable else "CHECKING")

    def add_multi_target(self) -> None:
        if self.worker and self.worker.isRunning():
            self.status_detail.setText(
                "Stop the quick ICMP monitor before adding multi-target sessions."
            )
            return
        address = self.multi_target_input.text().strip()
        if not address:
            self.status_detail.setText('Enter an additional target first.')
            return
        kind = ProbeKind(self.multi_kind.currentText().lower())
        try:
            port_value = self.multi_port.text().strip()
            target = MonitorTarget.create(address, kind=kind, port=int(port_value) if port_value else None,
                                          interval=float(self.settings.get('probe_interval')),
                                          timeout=float(self.settings.get('probe_timeout')))
            target_id = uuid.uuid5(uuid.NAMESPACE_URL,
                f'netwatch:{kind.value}:{address.casefold()}:{target.port or ""}').hex
            target = replace(target, target_id=target_id)
            if target_id in self.multi_targets:
                self.status_detail.setText('That target is already in the multi-target list.')
                return
            self.engine.add(target)
        except (TypeError, ValueError, RuntimeError) as exc:
            self.status_detail.setText(str(exc))
            return
        self.multi_targets[target_id] = target
        self.multi_stats[target_id] = TargetStatistics()
        self.current_target_id = target_id
        self.hero_target.setText(address)
        self.export_button.setEnabled(self.history_store is not None)
        item = QListWidgetItem(f'{kind.value.upper()} · {address} · ACTIVE')
        item.setData(Qt.ItemDataRole.UserRole, target_id)
        self.multi_target_list.addItem(item)
        self.multi_target_list.setCurrentItem(item)
        self.status_detail.setText(f'Added {kind.value.upper()} target: {address}')

    def select_multi_target(self, current, previous=None) -> None:
        del previous
        if current is None:
            return
        target_id = current.data(Qt.ItemDataRole.UserRole)
        target = self.multi_targets.get(target_id)
        if target is None:
            return
        self.current_target_id = target_id
        self.hero_target.setText(target.address)
        self.export_button.setEnabled(self.history_store is not None)
        self.multi_pause_button.setText('Pause selected' if target.enabled else 'Resume selected')
        if self.history_store is not None:
            try:
                count = len(self.history_store.history(target_id, limit=100_000))
                self.history_status.setText(f'{count:,} saved samples for {target.address} · stored locally')
            except (OSError, sqlite3.Error, ValueError):
                self.history_status.setText('Could not read saved history.')
        self.graph.values.clear()
        if self.history_store is not None:
            try:
                saved = self.history_store.history(target_id, limit=90)
                for sample in saved:
                    latency = sample.get("latency_ms")
                    self.graph.values.append(float(latency) if latency is not None else None)
                if saved:
                    latest = saved[-1]
                    latency = latest.get("latency_ms")
                    self.cards["latency"].set_value(
                        f"{float(latency):.1f} ms" if latency is not None else "TIMEOUT",
                        f'{target.kind.value.upper()} · saved latest sample',
                    )
            except (OSError, sqlite3.Error, TypeError, ValueError):
                self.history_status.setText("Could not load saved chart history.")
        self.graph.update()
        self._refresh_multi_metrics(target_id)

    def _refresh_multi_metrics(self, target_id: str) -> None:
        stats = self.multi_stats.get(target_id)
        if stats is None:
            return
        snapshot = stats.snapshot()
        self.cards['loss'].set_value(f'{snapshot.loss_percent:.1f}%', 'rolling sample window')
        self.cards['received'].set_value(f'{snapshot.received} / {snapshot.sent}', 'successful / total probes')
        self.cards['jitter'].set_value(f'{snapshot.jitter_ms:.1f} ms' if snapshot.jitter_ms is not None else '—', 'smoothed RTT variation')
    def toggle_multi_target(self) -> None:
        item = self.multi_target_list.currentItem()
        if item is None:
            return
        target_id = item.data(Qt.ItemDataRole.UserRole)
        target = self.multi_targets.get(target_id)
        if target is None:
            return
        enabled = not target.enabled
        try:
            self.engine.set_enabled(target_id, enabled)
        except (KeyError, RuntimeError) as exc:
            self.status_detail.setText(str(exc))
            return
        self.multi_targets[target_id] = replace(target, enabled=enabled)
        item.setText(f'{target.kind.value.upper()} · {target.address} · {"ACTIVE" if enabled else "PAUSED"}')
        self.multi_pause_button.setText('Pause selected' if enabled else 'Resume selected')

    def remove_multi_target(self) -> None:
        item = self.multi_target_list.currentItem()
        if item is None:
            return
        target_id = item.data(Qt.ItemDataRole.UserRole)
        self.engine.remove(target_id)
        self.multi_targets.pop(target_id, None)
        self.multi_stats.pop(target_id, None)
        self.multi_target_list.takeItem(self.multi_target_list.row(item))
        if self.multi_target_list.count() == 0:
            self.current_target_id = None
            self.export_button.setEnabled(False)
            self.hero_target.setText('—')
        self.status_detail.setText('Target removed; its previously saved history is retained.')

    def update_multi_result(self, result: ProbeResult) -> None:
        if self._closing:
            return
        if result.target_id not in self.multi_targets:
            return
        stats = self.multi_stats.get(result.target_id)
        if stats is None:
            return
        stats.add(ProbeSample(result.target, result.timestamp, result.latency_ms if result.success else None, result.error))
        snapshot = stats.snapshot()
        alert_message = None
        try:
            if self.history_store is not None:
                self.history_store.add_sample(result)
                for alert in self.alerts.evaluate(result, snapshot.loss_percent):
                    self.history_store.add_event(alert.severity, alert.category, alert.message, alert.target_id)
                    alert_message = alert.message
        except (OSError, sqlite3.Error, ValueError) as exc:
            self.history_status.setText(f'Local history unavailable: {exc}')
        for index in range(self.multi_target_list.count()):
            item = self.multi_target_list.item(index)
            if item.data(Qt.ItemDataRole.UserRole) == result.target_id:
                target = self.multi_targets[result.target_id]
                state = 'UP' if result.success else 'DOWN'
                item.setText(f'{target.kind.value.upper()} · {target.address} · {state}')
                break
        if result.target_id == self.current_target_id:
            self.cards['latency'].set_value(f'{result.latency_ms:.1f} ms' if result.latency_ms is not None else 'TIMEOUT', f'{result.kind.value.upper()} response' if result.success else 'No response')
            self._refresh_multi_metrics(result.target_id)
            self.graph.add_sample(result.latency_ms if result.success else None)
            self.status.setText('●  TARGET RESPONDING' if result.success else '●  NO RESPONSE')
            self.live.setText('LIVE' if result.success else 'CHECK')
        if result.target_id == self.current_target_id:
            if alert_message:
                self.status_detail.setText(alert_message)
            elif result.success:
                self.status_detail.setText(
                    f'{result.target} responded in {result.latency_ms:.1f} ms'
                )
            else:
                self.status_detail.setText(
                    f'{result.target}: {result.error or "No response"}'
                )

    def update_traffic(self, download: float, upload: float) -> None:
        if self._closing:
            return
        self.cards["download"].set_value(TrafficGraph.format_rate(download), "all-interface download rate")
        self.cards["upload"].set_value(TrafficGraph.format_rate(upload), "all-interface upload rate")
        self.traffic_graph.add_sample(download, upload)

    def export_current_history(self) -> None:
        if not self.current_target_id or self.history_store is None:
            self.status_detail.setText("History is unavailable or no target has been monitored.")
            return
        destination, selected_filter = QFileDialog.getSaveFileName(
            self,
            "Export NETWATCH history",
            f"NETWATCH-{self.target_input.text().strip()}.csv",
            "CSV files (*.csv);;JSON files (*.json)",
        )
        if not destination:
            return
        if not destination.lower().endswith((".csv", ".json")):
            destination += ".json" if selected_filter.startswith("JSON") else ".csv"
        try:
            output = export_history(
                self.history_store, self.current_target_id, destination
            )
            self.status_detail.setText(f"History exported to {output}")
        except (OSError, sqlite3.Error, ValueError) as exc:
            self.status_detail.setText(f"History export failed: {exc}")

    def closeEvent(self, event) -> None:
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            if not self.worker.wait(3000):
                self.status_detail.setText("Waiting for the active ICMP probe to finish…")
                event.ignore()
                return
        if (
            self.update_worker is not None
            and self.update_worker.isRunning()
            and not self.update_worker.wait(6000)
        ):
            self.status_detail.setText("Waiting for the update check to finish…")
            event.ignore()
            return
        self._closing = True
        self.engine.close(wait=False)
        if self.history_store is not None:
            self.history_store.close()
            self.history_store = None
        event.accept()

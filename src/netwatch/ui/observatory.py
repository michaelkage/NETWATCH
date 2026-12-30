"""Signal Observatory desktop experience.

This first production slice keeps monitoring, history and system counters local.
Platform-specific capabilities are shown only when the OS exposes them.
"""
from __future__ import annotations

import platform
import re
import sqlite3
import subprocess
import time
import uuid
from collections import defaultdict
from dataclasses import replace

import psutil
from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPalette, QPen
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from netwatch.core.config import Settings
from netwatch.core.engine import MonitorTarget, ProbeKind, ProbeResult
from netwatch.core.health import ConnectionMetrics, HealthBand, score_connection
from netwatch.core.rust_engine import create_monitoring_engine
from netwatch.core.statistics import TargetStatistics
from netwatch.core.storage import HistoryStore
from netwatch.network.discovery import discover_neighbours
from netwatch.network.interfaces import default_interface_name, interface_counters

DARK = {
    "background": "#0B1016", "panel": "#121B24", "panel_alt": "#17232E",
    "border": "#293B49", "text": "#EDF4F8", "muted": "#91A3B2",
    "accent": "#55C4EE", "accent_dim": "#17394A", "warning": "#E6AD68",
    "danger": "#E47777", "success": "#72C7AE",
}
LIGHT = {
    "background": "#F1F4F6", "panel": "#FFFFFF", "panel_alt": "#E7EDF1",
    "border": "#D5DEE5", "text": "#17232E", "muted": "#617383",
    "accent": "#087FAE", "accent_dim": "#DCEFF6", "warning": "#A96517",
    "danger": "#B54444", "success": "#237D65",
}
NAV_ITEMS = ("Home", "Devices", "Wi-Fi", "History", "Speed", "Data", "Settings")
_MAC = re.compile(r"(?i)(?:[0-9a-f]{2}:){5}[0-9a-f]{2}")


def _resolve_palette(theme: str) -> dict[str, str]:
    if theme == "light":
        return LIGHT
    if theme == "dark":
        return DARK
    app = QApplication.instance()
    if app and app.palette().color(QPalette.ColorRole.Window).lightness() > 128:
        return LIGHT
    return DARK


class ResultBridge(QObject):
    result_ready = Signal(object)


class HealthOrb(QWidget):
    def __init__(self, palette: dict[str, str]) -> None:
        super().__init__()
        self.palette = palette
        self.score: int | None = None
        self.band = HealthBand.UNKNOWN
        self.setMinimumSize(220, 220)
        self.setMaximumSize(280, 280)

    def set_health(self, score: int | None, band: HealthBand) -> None:
        self.score, self.band = score, band
        self.update()

    def paintEvent(self, event) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        side = min(self.width(), self.height())
        center = self.rect().center()
        radius = side * 0.38
        rect = self.rect().adjusted(
            int((self.width() - radius * 2) / 2),
            int((self.height() - radius * 2) / 2),
            -int((self.width() - radius * 2) / 2),
            -int((self.height() - radius * 2) / 2),
        )
        painter.setPen(QPen(QColor(self.palette["border"]), 9))
        painter.drawArc(rect, 0, 360 * 16)
        if self.score is not None:
            color = self.palette["success"] if self.score >= 75 else (
                self.palette["warning"] if self.score >= 50 else self.palette["danger"]
            )
            painter.setPen(QPen(QColor(color), 9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawArc(rect, 90 * 16, -int(360 * 16 * self.score / 100))
        painter.setPen(QColor(self.palette["accent"]))
        painter.setBrush(QColor(self.palette["accent_dim"]))
        painter.drawEllipse(center, radius * 0.57, radius * 0.57)
        painter.setPen(QColor(self.palette["text"]))
        painter.setFont(self.font())
        score_text = "—" if self.score is None else str(self.score)
        painter.drawText(self.rect().adjusted(0, -8, 0, -8), Qt.AlignmentFlag.AlignCenter, score_text)
        painter.setPen(QColor(self.palette["muted"]))
        painter.drawText(self.rect().adjusted(0, 54, 0, 0), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, "CONNECTION HEALTH")


def _active_wifi_info() -> tuple[str | None, str | None]:
    """Return the active Wi-Fi SSID and BSSID when the operating system exposes them."""
    system = platform.system()
    commands = {
        "Windows": ["netsh", "wlan", "show", "interfaces"],
        "Darwin": ["/System/Library/PrivateFrameworks/Apple80211.framework/Versions/Current/Resources/airport", "-I"],
        "Linux": ["nmcli", "--mode", "tabular", "--fields", "IN-USE,SSID,BSSID", "device", "wifi"],
    }
    command = commands.get(system)
    if not command:
        return None, None
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=2.0, check=False)
    except (OSError, subprocess.TimeoutExpired):
        result = None
    name: str | None = None
    bssid: str | None = None
    if result is not None and result.returncode == 0:
        if system == "Windows":
            for line in result.stdout.splitlines():
                key, separator, value = line.strip().partition(":")
                if not separator:
                    continue
                if key.strip().lower() == "ssid":
                    name = value.strip() or name
                elif key.lower().startswith("bssid"):
                    match = _MAC.search(value)
                    bssid = match.group(0).upper() if match else bssid
        elif system == "Darwin":
            for line in result.stdout.splitlines():
                key, separator, value = line.partition(":")
                if not separator:
                    continue
                if key.strip().lower() == "ssid":
                    name = value.strip() or name
                elif key.strip().lower() == "bssid":
                    match = _MAC.search(value)
                    bssid = match.group(0).upper() if match else bssid
        else:
            for line in result.stdout.splitlines():
                match = _MAC.search(line)
                if not match or not (line.lstrip().startswith("*") or line.lstrip().startswith("yes")):
                    continue
                prefix = line[:match.start()].strip().lstrip("*").strip()
                name = prefix or None
                bssid = match.group(0).upper()
                if name:
                    break
    if system == "Darwin" and not name:
        try:
            fallback = subprocess.run(["networksetup", "-getairportnetwork", "en0"], capture_output=True, text=True, timeout=2.0, check=False)
            prefix = "Current Wi-Fi Network:"
            for line in fallback.stdout.splitlines():
                if line.startswith(prefix):
                    name = line[len(prefix):].strip() or None
                    break
        except (OSError, subprocess.TimeoutExpired):
            pass
    return name, bssid


def _format_bytes(value: int) -> str:
    amount = float(max(0, value))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if amount < 1024 or unit == "TB":
            return f"{amount:.1f} {unit}"
        amount /= 1024
    return f"{amount:.1f} TB"


class ObservatoryWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.settings = Settings()
        self.palette = _resolve_palette(str(self.settings.get("theme")))
        self.setWindowTitle("NETWATCH — Signal Observatory")
        self.setMinimumSize(900, 650)
        self.resize(1280, 850)
        self.store = HistoryStore(self.settings.path.parent / "history.sqlite3")
        self.previous_http_success: bool | None = None
        self.stats: dict[str, TargetStatistics] = defaultdict(lambda: TargetStatistics(window=30))
        self.targets: dict[str, MonitorTarget] = {}
        self.bridge = ResultBridge()
        self.bridge.result_ready.connect(self._handle_result)
        self.engine, self.engine_name = create_monitoring_engine(
            self.bridge.result_ready.emit, max_workers=2
        )
        self.running = False
        self.latest_health = None
        self.latest_http_result: ProbeResult | None = None
        self.latest_icmp_result: ProbeResult | None = None
        self.previous_counters: tuple[int, int] | None = None
        self.previous_counter_time = time.monotonic()
        self.last_network_refresh = 0.0
        self.active_interface: str | None = None
        self.current_network_id: str | None = None
        self.active_network_initialized = False
        self.download_rate = 0.0
        self.upload_rate = 0.0
        self._build()
        self._apply_theme()
        self._refresh_system_data()
        self.refresh_devices()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._refresh_system_data)
        self.timer.start(3000)

    def _panel(self, title: str | None = None) -> tuple[QFrame, QVBoxLayout]:
        frame = QFrame()
        frame.setObjectName("panel")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(18, 16, 18, 17)
        layout.setSpacing(10)
        if title:
            heading = QLabel(title.upper())
            heading.setObjectName("eyebrow")
            layout.addWidget(heading)
        return frame, layout

    def _label(self, value: str, name: str = "body") -> QLabel:
        label = QLabel(value)
        label.setObjectName(name)
        label.setWordWrap(True)
        return label

    def _build(self) -> None:
        root = QWidget()
        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(196)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(16, 22, 14, 18)
        side.setSpacing(8)
        brand = QLabel("NETWATCH")
        brand.setObjectName("brand")
        side.addWidget(brand)
        side.addWidget(self._label("SIGNAL OBSERVATORY", "eyebrow"))
        side.addSpacing(24)
        self.nav_buttons: dict[str, QPushButton] = {}
        for name in NAV_ITEMS:
            button = QPushButton(name)
            button.setObjectName("navButton")
            button.setCheckable(True)
            button.clicked.connect(lambda checked=False, page=name: self.show_page(page))
            side.addWidget(button)
            self.nav_buttons[name] = button
        side.addStretch()
        self.monitor_button = QPushButton("Start monitoring")
        self.monitor_button.setObjectName("primary")
        self.monitor_button.clicked.connect(self.toggle_monitoring)
        side.addWidget(self.monitor_button)
        self.profile_label = self._label("BALANCED PROFILE", "eyebrow")
        side.addWidget(self.profile_label)
        outer.addWidget(sidebar)

        main = QWidget()
        main_layout = QVBoxLayout(main)
        main_layout.setContentsMargins(26, 22, 26, 24)
        main_layout.setSpacing(18)
        header = QHBoxLayout()
        self.page_title = QLabel("Home")
        self.page_title.setObjectName("pageTitle")
        header.addWidget(self.page_title)
        header.addStretch()
        self.connection_label = self._label(f"Monitoring is off · {self.engine_name}", "muted")
        header.addWidget(self.connection_label)
        main_layout.addLayout(header)
        self.pages = QStackedWidget()
        self.page_index: dict[str, int] = {}
        for name, builder in (
            ("Home", self._home_page), ("Devices", self._devices_page),
            ("Wi-Fi", self._wifi_page), ("History", self._history_page),
            ("Speed", self._speed_page), ("Data", self._data_page),
            ("Settings", self._settings_page),
        ):
            page = builder()
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            scroll.setWidget(page)
            self.page_index[name] = self.pages.addWidget(scroll)
        main_layout.addWidget(self.pages, 1)
        outer.addWidget(main, 1)
        self.setCentralWidget(root)
        self.show_page("Home")

    def _home_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)
        hero, hero_layout = self._panel()
        row = QHBoxLayout()
        text_col = QVBoxLayout()
        self.home_status = self._label("Your connection is waiting.", "heroTitle")
        self.home_explanation = self._label(
            "Start monitoring to check whether your internet is available and how stable it is.",
            "muted",
        )
        text_col.addWidget(self._label("CONNECTION STATUS", "eyebrow"))
        text_col.addWidget(self.home_status)
        text_col.addWidget(self.home_explanation)
        text_col.addStretch()
        self.orb = HealthOrb(self.palette)
        row.addLayout(text_col, 1)
        row.addWidget(self.orb, 0, Qt.AlignmentFlag.AlignCenter)
        hero_layout.addLayout(row)
        layout.addWidget(hero)
        metrics = QGridLayout()
        self.metric_values: dict[str, QLabel] = {}
        for index, (key, title, unit) in enumerate((
            ("latency", "Response", "ms"), ("loss", "Lost checks", "%"),
            ("jitter", "Stability", "ms"),
        )):
            card, card_layout = self._panel(title)
            value = self._label("—", "metricValue")
            detail = self._label(f"Measured {unit}", "muted")
            card_layout.addWidget(value)
            card_layout.addWidget(detail)
            self.metric_values[key] = value
            metrics.addWidget(card, 0, index)
        layout.addLayout(metrics)
        network, network_layout = self._panel("Network overview")
        self.network_summary = self._label("No active monitoring session.", "body")
        network_layout.addWidget(self.network_summary)
        actions = QHBoxLayout()
        for label, target in (("Devices", "Devices"), ("Wi-Fi details", "Wi-Fi"), ("History", "History")):
            button = QPushButton(label)
            button.clicked.connect(lambda checked=False, page_name=target: self.show_page(page_name))
            actions.addWidget(button)
        network_layout.addLayout(actions)
        layout.addWidget(network)
        layout.addStretch()
        return page

    def _devices_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        card, box = self._panel("Devices found in this computer's neighbour cache")
        note = self._label(
            "NETWATCH remembers devices separately for each Wi-Fi network. "
            "A fresh neighbour-cache entry means recently seen, not guaranteed online. "
            "Older entries remain visible as previously seen. Saved profiles currently use the Wi-Fi name; "
            "separate networks with identical names are not yet distinguished.",
            "muted",
        )
        box.addWidget(note)
        self.device_summary = self._label("No network selected.", "body")
        box.addWidget(self.device_summary)
        self.device_list = QListWidget()
        self.device_list.setMinimumHeight(260)
        self.device_list.itemDoubleClicked.connect(lambda _item: self.rename_selected_device())
        box.addWidget(self.device_list)
        actions = QHBoxLayout()
        refresh = QPushButton("Refresh devices")
        refresh.clicked.connect(self.refresh_devices)
        rename = QPushButton("Rename selected")
        rename.clicked.connect(self.rename_selected_device)
        actions.addWidget(refresh)
        actions.addWidget(rename)
        box.addLayout(actions)
        layout.addWidget(card)
        layout.addStretch()
        return page

    def _wifi_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        card, box = self._panel("Current network")
        self.wifi_name = self._label("Checking Wi-Fi…", "heroTitle")
        self.wifi_interface = self._label("Active interface: detecting", "body")
        self.wifi_internet = self._label("Internet availability: not measured", "muted")
        box.addWidget(self.wifi_name)
        box.addWidget(self.wifi_interface)
        box.addWidget(self.wifi_internet)
        box.addWidget(self._label(
            "NETWATCH remembers the current Wi-Fi network locally and keeps its device history separate. "
            "Discovery uses the operating system's neighbour cache only; no active LAN sweep or router login.",
            "muted",
        ))
        layout.addWidget(card)
        layout.addStretch()
        return page

    def _history_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        card, box = self._panel("Recent connection events")
        self.history_list = QListWidget()
        self.history_list.setMinimumHeight(300)
        box.addWidget(self.history_list)
        refresh = QPushButton("Refresh history")
        refresh.clicked.connect(self.refresh_history)
        box.addWidget(refresh)
        layout.addWidget(card)
        layout.addStretch()
        self.refresh_history()
        return page

    def _speed_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        card, box = self._panel("Manual speed test")
        box.addWidget(self._label("No speed-test result yet", "heroTitle"))
        box.addWidget(self._label(
            "The current desktop engine measures live interface traffic and connection response. "
            "It does not yet run a download/upload speed test. This control will remain unavailable "
            "until a cancellable test backend can report the data it transfers.",
            "muted",
        ))
        unavailable = QPushButton("Speed test not available yet")
        unavailable.setEnabled(False)
        box.addWidget(unavailable)
        layout.addWidget(card)
        layout.addStretch()
        return page

    def _data_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        card, box = self._panel("Network traffic since system start")
        grid = QGridLayout()
        self.data_download = self._label("—", "metricValue")
        self.data_upload = self._label("—", "metricValue")
        self.data_rate = self._label("Current rates unavailable", "muted")
        grid.addWidget(self._label("RECEIVED", "eyebrow"), 0, 0)
        grid.addWidget(self._label("SENT", "eyebrow"), 0, 1)
        grid.addWidget(self.data_download, 1, 0)
        grid.addWidget(self.data_upload, 1, 1)
        box.addLayout(grid)
        box.addWidget(self.data_rate)
        box.addWidget(self._label(
            "These are operating-system interface counters since the computer started, not a monthly bill. "
            "This build cannot reliably separate Wi-Fi from mobile data on every platform.",
            "muted",
        ))
        layout.addWidget(card)
        layout.addStretch()
        return page

    def _settings_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        appearance, appearance_box = self._panel("Appearance")
        self.theme_select = QComboBox()
        self.theme_select.addItems(["System", "Dark", "Light"])
        current = str(self.settings.get("theme")).title()
        self.theme_select.setCurrentText(current if current in {"System", "Dark", "Light"} else "System")
        self.theme_select.currentTextChanged.connect(self.change_theme)
        appearance_box.addWidget(self._label("Colour theme", "body"))
        appearance_box.addWidget(self.theme_select)
        layout.addWidget(appearance)
        monitoring, monitoring_box = self._panel("Monitoring profile")
        self.profile_select = QComboBox()
        self.profile_select.addItems(["Battery Saver", "Balanced", "Live"])
        profile_name = str(self.settings.get("monitoring_profile"))
        self.profile_select.setCurrentText({"battery_saver": "Battery Saver", "balanced": "Balanced", "live": "Live"}.get(profile_name, "Balanced"))
        self.profile_select.currentTextChanged.connect(self.change_profile)
        monitoring_box.addWidget(self._label("Check frequency", "body"))
        monitoring_box.addWidget(self.profile_select)
        monitoring_box.addWidget(self._label(
            "Battery Saver: 60 seconds · Balanced: 15 seconds · Live: 5 seconds. "
            "Live mode uses more battery and network activity.",
            "muted",
        ))
        layout.addWidget(monitoring)
        privacy, privacy_box = self._panel("Privacy")
        privacy_box.addWidget(self._label(
            "Local-only monitoring. History stays in the local NETWATCH database. "
            "No account or cloud connection is required.",
            "body",
        ))
        layout.addWidget(privacy)
        layout.addStretch()
        return page

    def show_page(self, name: str) -> None:
        if name not in self.page_index:
            return
        self.pages.setCurrentIndex(self.page_index[name])
        self.page_title.setText(name)
        for key, button in self.nav_buttons.items():
            button.setChecked(key == name)
        if name == "History":
            self.refresh_history()
        elif name == "Devices":
            self.refresh_devices()

    def _apply_theme(self) -> None:
        p = self.palette
        self.setStyleSheet(f"""
            QMainWindow, QWidget {{ background:{p['background']}; color:{p['text']}; font-family:'Segoe UI'; font-size:10pt; }}
            QWidget#sidebar {{ background:{p['panel']}; border-right:1px solid {p['border']}; }}
            QFrame#panel {{ background:{p['panel']}; border:1px solid {p['border']}; border-radius:13px; }}
            QLabel {{ background:transparent; }}
            QLabel#brand {{ font-size:19px; font-weight:800; letter-spacing:1.5px; }}
            QLabel#pageTitle {{ font-size:25px; font-weight:700; }}
            QLabel#heroTitle {{ font-size:25px; font-weight:700; }}
            QLabel#metricValue {{ font-size:24px; font-weight:700; }}
            QLabel#eyebrow {{ color:{p['muted']}; font-size:8pt; font-weight:700; letter-spacing:1.1px; }}
            QLabel#muted {{ color:{p['muted']}; }}
            QPushButton {{ background:{p['panel_alt']}; color:{p['text']}; border:1px solid {p['border']}; border-radius:8px; padding:9px 12px; text-align:left; }}
            QPushButton:hover {{ border-color:{p['accent']}; }}
            QPushButton#navButton {{ border:0; padding:11px 13px; }}
            QPushButton#navButton:checked {{ background:{p['accent_dim']}; color:{p['accent']}; font-weight:700; }}
            QPushButton#primary {{ background:{p['accent']}; color:#07131A; border:0; font-weight:700; text-align:center; }}
            QComboBox, QListWidget {{ background:{p['background']}; border:1px solid {p['border']}; border-radius:8px; padding:8px; }}
            QListWidget::item {{ padding:8px; }}
        """)

    def toggle_monitoring(self) -> None:
        if self.running:
            for target_id in tuple(self.targets):
                self.engine.remove(target_id)
            self.targets.clear()
            self.running = False
            self.monitor_button.setText("Start monitoring")
            self.connection_label.setText("Monitoring is off")
            self.home_status.setText("Monitoring is paused.")
            self.home_explanation.setText("No new measurements are being collected.")
            return

        profile = self.profile_select.currentText() if hasattr(self, "profile_select") else "Balanced"
        interval = {"Battery Saver": 60.0, "Balanced": 15.0, "Live": 5.0}.get(profile, 15.0)
        definitions = (
            ("https://www.cloudflare.com/cdn-cgi/trace", ProbeKind.HTTP),
            ("4.2.2.2", ProbeKind.ICMP),
        )
        try:
            for address, kind in definitions:
                target = MonitorTarget.create(address, kind=kind, interval=interval, timeout=3.0)
                stable_id = uuid.uuid5(uuid.NAMESPACE_URL, f"netwatch:{kind.value}:{address}").hex
                target = MonitorTarget(
                    stable_id, target.address, target.kind, target.interval,
                    target.timeout, target.port, target.path, target.enabled,
                )
                self.targets[stable_id] = target
                self.stats[stable_id] = TargetStatistics(window=30)
                self.engine.add(target)
        except (ValueError, RuntimeError) as exc:
            self.home_explanation.setText(f"Could not start monitoring: {exc}")
            return
        self.running = True
        self.monitor_button.setText("Stop monitoring")
        self.connection_label.setText(f"Monitoring · {profile}")
        self.profile_label.setText(f"{profile.upper()} PROFILE")
        self.home_status.setText("Checking your connection…")
        self.home_explanation.setText("NETWATCH is collecting its first measurements.")

    def _handle_result(self, result: ProbeResult) -> None:
        if result.target_id not in self.targets:
            return
        stats = self.stats.get(result.target_id)
        if stats is None:
            return
        from netwatch.core.models import ProbeSample
        stats.add(ProbeSample(
            result.target, result.timestamp,
            result.latency_ms if result.success else None, result.error,
        ))
        try:
            self.store.add_sample(result)
            if result.kind is ProbeKind.HTTP:
                if self.previous_http_success is not None and self.previous_http_success != result.success:
                    if result.success:
                        message = "The HTTPS connection check responded again."
                        severity = "info"
                    else:
                        message = "The HTTPS check endpoint stopped responding; a full internet outage is not confirmed."
                        severity = "warning"
                    self.store.add_event(severity, "internet_check", message, result.target_id)
                self.previous_http_success = result.success
        except (OSError, sqlite3.Error, ValueError):
            pass
        if result.kind is ProbeKind.HTTP:
            self.latest_http_result = result
            snapshot = stats.snapshot()
            self.latest_health = score_connection(ConnectionMetrics(
                availability=(snapshot.received / snapshot.sent) if snapshot.sent else None,
                latency_ms=snapshot.average_ms,
                jitter_ms=snapshot.jitter_ms,
                # HTTPS availability is not an independent packet-loss measurement.
                packet_loss=None,
                sample_count=snapshot.sent,
            ))
        else:
            self.latest_icmp_result = result
        # Probe callbacks run on worker threads; queue the UI refresh safely.
        QTimer.singleShot(0, self._render_health)

    def _render_health(self) -> None:
        if self.latest_health is None:
            return
        health = self.latest_health
        self.orb.set_health(health.score, health.band)
        if health.score is None:
            self.home_status.setText("Still learning your connection.")
            self.home_explanation.setText(health.explanation)
        elif self.latest_http_result is not None and not self.latest_http_result.success:
            self.home_status.setText("Connection check needs attention.")
            self.home_explanation.setText(
                "The check endpoint did not respond. This alone does not prove your whole internet is offline."
            )
        else:
            self.home_status.setText(f"Your connection is {health.band.value.lower()}.")
            self.home_explanation.setText(health.explanation)
        http_target_id = next(
            (key for key, target in self.targets.items() if target.kind is ProbeKind.HTTP),
            None,
        )
        if http_target_id is None:
            return
        snapshot = self.stats[http_target_id].snapshot()
        self.metric_values["latency"].setText(
            f"{snapshot.average_ms:.0f}" if snapshot.average_ms is not None else "—"
        )
        self.metric_values["loss"].setText(f"{snapshot.loss_percent:.1f}")
        self.metric_values["jitter"].setText(
            f"{snapshot.jitter_ms:.1f}" if snapshot.jitter_ms is not None else "—"
        )
        self.network_summary.setText(
            f"HTTPS internet check: {'Available' if self.latest_http_result and self.latest_http_result.success else 'No successful response yet'}. "
            f"ICMP diagnostic: {'Responding' if self.latest_icmp_result and self.latest_icmp_result.success else 'No response / may be blocked'}. "
            f"Health score confidence: {health.confidence:.0%}."
        )
        if self.latest_http_result and self.latest_http_result.success:
            self.wifi_internet.setText("Internet availability: confirmed by HTTPS check")
        elif self.latest_http_result:
            self.wifi_internet.setText("Internet availability: HTTPS check failed; cause not yet confirmed")

    def refresh_devices(self) -> None:
        if not hasattr(self, "device_list"):
            return
        self.device_list.clear()
        observed = discover_neighbours()
        network_name, network_bssid = _active_wifi_info()
        network_id = self.store.upsert_network_profile(network_name, network_bssid) if network_name else None
        self.current_network_id = network_id
        self.active_network_initialized = True
        self.store.set_active_network(network_id)
        observed_by_key: dict[str, object] = {}
        if network_id:
            for device in observed:
                key = self.store.upsert_device(
                    network_id,
                    device.address,
                    device.hardware_address,
                    device.state,
                    device.interface,
                )
                observed_by_key[key] = device
            remembered = self.store.devices_for_network(network_id)
            self.device_summary.setText(
                f"{network_name} · {len(remembered)} remembered device(s) · "
                f"{len(observed)} currently in the system cache"
            )
            for saved in remembered:
                key = str(saved["device_key"])
                current = observed_by_key.get(key)
                state = str(current.state) if current else "Not currently seen"
                address = str(saved["address"])
                label = str(saved["display_name"] or f"Device at {address}")
                interface = saved["interface"] or "interface unknown"
                item = QListWidgetItem(
                    f"{label}    {address}    {state}    {interface}"
                )
                item.setData(Qt.ItemDataRole.UserRole, key)
                item.setToolTip(
                    f"Hardware address: {saved['hardware_address']}\n"
                    f"First seen: {saved['first_seen']}\nLast seen: {saved['last_seen']}"
                )
                self.device_list.addItem(item)
        else:
            self.device_summary.setText(
                "Wi-Fi name unavailable · showing temporary neighbour-cache results only. "
                "Connect to Wi-Fi with an exposed network name to remember devices per network."
            )
            for device in observed:
                interface = f" · {device.interface}" if device.interface else ""
                self.device_list.addItem(
                    f"{device.address}    {device.hardware_address}    {device.state}{interface}"
                )
        if not self.device_list.count():
            self.device_list.addItem("No devices are currently present in this network's saved cache.")

    def rename_selected_device(self) -> None:
        item = self.device_list.currentItem() if hasattr(self, "device_list") else None
        if item is None:
            return
        device_key = item.data(Qt.ItemDataRole.UserRole)
        if not device_key:
            self.device_summary.setText(
                "This temporary cache entry cannot be renamed until NETWATCH can identify its Wi-Fi network."
            )
            return
        current_name = item.text().split("    ", 1)[0]
        name, accepted = QInputDialog.getText(
            self, "Rename device", "Name this device:", text=current_name
        )
        if not accepted:
            return
        try:
            self.store.rename_device(str(device_key), name)
        except (KeyError, ValueError) as exc:
            self.device_summary.setText(f"Could not rename device: {exc}")
            return
        self.refresh_devices()

    def refresh_history(self) -> None:
        if not hasattr(self, "history_list"):
            return
        self.history_list.clear()
        try:
            active_network = self.store.get_setting("active_network_id")
            events = self.store.events(
                limit=100,
                network_id=active_network if isinstance(active_network, str) else None,
            )
        except (OSError, ValueError):
            events = []
        if not events:
            self.history_list.addItem("No connection events recorded yet.")
            return
        for event in events:
            timestamp = str(event["timestamp"]).replace("T", " ")[:19]
            self.history_list.addItem(
                f"{timestamp}  ·  {str(event['severity']).upper()}  ·  {event['message']}"
            )

    def _refresh_system_data(self) -> None:
        try:
            counters = psutil.net_io_counters()
            if hasattr(self, "data_download"):
                self.data_download.setText(_format_bytes(counters.bytes_recv))
                self.data_upload.setText(_format_bytes(counters.bytes_sent))
            now = time.monotonic()
            if now - self.last_network_refresh >= 30.0:
                self.active_interface = default_interface_name()
                self.last_network_refresh = now
                network_name, network_bssid = _active_wifi_info()
                network_id = self.store.upsert_network_profile(network_name, network_bssid) if network_name else None
                if network_id != self.current_network_id or not self.active_network_initialized:
                    self.current_network_id = network_id
                    self.active_network_initialized = True
                    self.store.set_active_network(network_id)
                    if (
                        hasattr(self, "pages")
                        and self.pages.currentIndex() == self.page_index.get("Devices")
                    ):
                        self.refresh_devices()
                if hasattr(self, "wifi_name"):
                    self.wifi_name.setText(network_name or "Wi-Fi name unavailable")
            interface = self.active_interface
            if interface:
                current = interface_counters(interface)
                now = time.monotonic()
                if self.previous_counters is not None:
                    elapsed = max(0.001, now - self.previous_counter_time)
                    self.download_rate = max(0, current[0] - self.previous_counters[0]) / elapsed
                    self.upload_rate = max(0, current[1] - self.previous_counters[1]) / elapsed
                self.previous_counters, self.previous_counter_time = current, now
                if hasattr(self, "data_rate"):
                    self.data_rate.setText(
                        f"Current interface rates: ↓ {_format_bytes(int(self.download_rate))}/s  "
                        f"↑ {_format_bytes(int(self.upload_rate))}/s · {interface}"
                    )
                if hasattr(self, "wifi_interface"):
                    self.wifi_interface.setText(f"Active interface: {interface} · Access point: {network_bssid or 'not identified'}")
        except (OSError, psutil.Error, sqlite3.Error, ValueError):
            if hasattr(self, "data_rate"):
                self.data_rate.setText("Operating-system network counters are unavailable.")

    def change_theme(self, name: str) -> None:
        selected = name.lower()
        self.settings.set("theme", selected)
        self.palette = _resolve_palette(selected)
        self._apply_theme()
        if hasattr(self, "orb"):
            self.orb.palette = self.palette
            self.orb.update()

    def change_profile(self, name: str) -> None:
        profile = name.lower().replace(" ", "_")
        self.profile_label.setText(f"{name.upper()} PROFILE")
        self.settings.set("monitoring_profile", profile)
        if self.running:
            interval = {"battery_saver": 60.0, "balanced": 15.0, "live": 5.0}[profile]
            for target_id, target in tuple(self.targets.items()):
                self.engine.remove(target_id)
                updated = replace(target, interval=interval)
                self.targets[target_id] = updated
                self.engine.add(updated)
            self.connection_label.setText(f"Monitoring · {name}")

    def closeEvent(self, event) -> None:
        self.timer.stop()
        self.engine.close(wait=True)
        self.store.close()
        event.accept()

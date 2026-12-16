import platform
import threading
import time

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QPushButton, QVBoxLayout, QWidget

from netwatch.core.statistics import TargetStatistics
from netwatch.network.interfaces import default_interface_name, interface_counters
from netwatch.network.probe import probe_once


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
        interface = default_interface_name()
        previous = interface_counters(interface)
        previous_time = time.monotonic()
        while not self._stop_event.is_set():
            started = time.monotonic()
            self.sample_ready.emit(probe_once(self.target))
            current, now = interface_counters(interface), time.monotonic()
            elapsed = max(now - previous_time, 0.001)
            self.traffic_ready.emit(max(0, current[0] - previous[0]) / elapsed, max(0, current[1] - previous[1]) / elapsed)
            previous, previous_time = current, now
            self._stop_event.wait(max(0.0, self.interval - (time.monotonic() - started)))


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Netwatch")
        self.setMinimumSize(760, 520)
        self.setStyleSheet("""
            QMainWindow, QWidget { background: #101513; color: #e8eee9; }
            QLabel#muted { color: #91a198; }
            QLabel#metric { font-size: 27px; font-weight: 600; }
            QLabel#heading { font-size: 19px; font-weight: 650; }
            QLineEdit, QPushButton { background: #1a2420; border: 1px solid #304139; border-radius: 8px; padding: 10px; color: #e8eee9; }
            QPushButton { background: #b8f28b; color: #142015; font-weight: 600; }
        """)
        self.stats = TargetStatistics()
        self.worker: MonitorWorker | None = None
        self._build_ui()

    def _build_ui(self) -> None:
        root, layout = QWidget(), QVBoxLayout()
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(20)
        header = QHBoxLayout()
        brand = QLabel("NETWATCH")
        brand.setObjectName("heading")
        os_label = QLabel(platform.system().upper())
        os_label.setObjectName("muted")
        header.addWidget(brand)
        header.addStretch()
        header.addWidget(os_label)
        layout.addLayout(header)
        self.status = QLabel("NOT MONITORING")
        self.status.setObjectName("muted")
        layout.addWidget(self.status)
        target_row = QHBoxLayout()
        self.target_input = QLineEdit("4.2.2.2")
        self.target_input.setPlaceholderText("Hostname or IP address")
        self.start_button = QPushButton("Start monitoring")
        self.start_button.clicked.connect(self.toggle_monitoring)
        target_row.addWidget(self.target_input, 1)
        target_row.addWidget(self.start_button)
        layout.addLayout(target_row)
        grid = QGridLayout()
        self.metrics = {}
        for index, (key, title) in enumerate([("latency", "LATENCY"), ("jitter", "RTT VARIATION"), ("loss", "PACKET LOSS"), ("received", "RESPONSES"), ("download", "DOWNLOAD"), ("upload", "UPLOAD")]):
            cell = QVBoxLayout()
            caption, value = QLabel(title), QLabel("—")
            caption.setObjectName("muted")
            value.setObjectName("metric")
            cell.addWidget(caption)
            cell.addWidget(value)
            grid.addLayout(cell, index // 3, index % 3)
            self.metrics[key] = value
        layout.addLayout(grid)
        layout.addStretch()
        self.detail = QLabel("ICMP reachability and interface traffic are measured independently.")
        self.detail.setObjectName("muted")
        self.detail.setWordWrap(True)
        layout.addWidget(self.detail)
        root.setLayout(layout)
        self.setCentralWidget(root)

    def toggle_monitoring(self) -> None:
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self.worker.wait(3000)
            self.worker = None
            self.target_input.setDisabled(False)
            self.start_button.setText("Start monitoring")
            self.status.setText("PAUSED")
            return
        target = self.target_input.text().strip()
        if not target:
            self.detail.setText("Enter a hostname or IP address first.")
            return
        self.stats = TargetStatistics()
        self.worker = MonitorWorker(target)
        self.worker.sample_ready.connect(self.update_sample)
        self.worker.traffic_ready.connect(self.update_traffic)
        self.worker.start()
        self.target_input.setDisabled(True)
        self.start_button.setText("Stop monitoring")
        self.status.setText(f"MONITORING · {target}")

    def update_sample(self, sample) -> None:
        self.stats.add(sample)
        result = self.stats.snapshot()
        self.metrics["latency"].setText(f"{sample.latency_ms:.1f} ms" if sample.latency_ms is not None else "TIMEOUT")
        self.metrics["jitter"].setText(f"{result.jitter_ms:.1f} ms" if result.jitter_ms is not None else "—")
        self.metrics["loss"].setText(f"{result.loss_percent:.1f}%")
        self.metrics["received"].setText(f"{result.received}/{result.sent}")
        self.detail.setText(sample.error or "Latest probe received.")
        self.status.setText("PROBE RESPONDING" if sample.reachable else "NO ICMP RESPONSE")

    def update_traffic(self, download: float, upload: float) -> None:
        self.metrics["download"].setText(f"{download / 1024:.1f} KB/s")
        self.metrics["upload"].setText(f"{upload / 1024:.1f} KB/s")

    def closeEvent(self, event) -> None:
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self.worker.wait(3000)
        event.accept()

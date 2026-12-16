import math

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget


class OrbitControl(QWidget):
    """Animated provider selector and central monitoring power control."""

    power_clicked = Signal()
    provider_selected = Signal(str)
    PROVIDERS = (
        ("Level 3", "4.2.2.2"),
        ("Cloudflare", "1.1.1.1"),
        ("Google", "8.8.8.8"),
        ("Quad9", "9.9.9.9"),
    )

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(300, 300)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.running = False
        self.selected = "4.2.2.2"
        self.angle = -90.0
        self.timer = QTimer(self)
        self.timer.setInterval(45)
        self.timer.timeout.connect(self._tick)
        self.timer.start()

    def _tick(self):
        self.angle = (self.angle + (0.35 if self.running else 0.12)) % 360
        self.update()

    def set_running(self, running):
        self.running = bool(running)
        self.update()

    def set_provider(self, address):
        self.selected = address
        self.update()

    def paintEvent(self, event):
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        center = self.rect().center()
        radius = min(self.width() * 0.36, self.height() * 0.36, 138)
        glow = QColor("#00e69a" if self.running else "#60776b")
        painter.setPen(QPen(QColor("#294638"), 1, Qt.PenStyle.DashLine))
        painter.drawEllipse(center, int(radius), int(radius))
        painter.setPen(QPen(QColor("#1c4937"), 3))
        painter.drawEllipse(center, int(radius - 15), int(radius - 15))
        painter.save()
        painter.translate(center)
        painter.rotate(self.angle)
        painter.setPen(QPen(glow, 3))
        painter.drawArc(int(-radius + 7), int(-radius + 7), int(2 * (radius - 7)),
                        int(2 * (radius - 7)), 0, 100 * 16)
        painter.restore()
        for index, (name, address) in enumerate(self.PROVIDERS):
            angle = math.radians(self.angle + index * 90)
            x = center.x() + math.cos(angle) * radius
            y = center.y() + math.sin(angle) * radius
            active = address == self.selected
            painter.setPen(QPen(QColor("#00e69a" if active else "#49685a"), 2))
            painter.setBrush(QColor("#123c2c" if active else "#111d17"))
            painter.drawEllipse(int(x - 9), int(y - 9), 18, 18)
            painter.setPen(QColor("#f1fff7" if active else "#a9beb1"))
            painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold if active else QFont.Weight.Normal))
            painter.drawText(int(x + (13 if x >= center.x() else -78)), int(y - 5),
                             70, 18, Qt.AlignmentFlag.AlignLeft, name)
        button_radius = max(54, min(70, int(radius * 0.48)))
        painter.setPen(QPen(glow, 2))
        painter.setBrush(QColor("#123c2c" if self.running else "#17231c"))
        painter.drawEllipse(center, button_radius, button_radius)
        painter.setPen(QColor("#f4fff8"))
        painter.setFont(QFont("Segoe UI", 15, QFont.Weight.Bold))
        painter.drawText(center.x() - 55, center.y() - 5, 110, 28,
                         Qt.AlignmentFlag.AlignCenter, "ONLINE" if self.running else "START")
        painter.setPen(QColor("#a9beb1"))
        painter.setFont(QFont("Segoe UI", 8))
        painter.drawText(center.x() - 65, center.y() + 19, 130, 18,
                         Qt.AlignmentFlag.AlignCenter,
                         "TAP TO STOP" if self.running else "TAP TO CONNECT")

    def mousePressEvent(self, event):
        point = event.position()
        center = self.rect().center()
        dx, dy = point.x() - center.x(), point.y() - center.y()
        radius = min(self.width() * 0.36, self.height() * 0.36, 138)
        if math.hypot(dx, dy) < max(54, min(70, int(radius * 0.48))):
            self.power_clicked.emit()
            return
        for index, (_name, address) in enumerate(self.PROVIDERS):
            angle = math.radians(self.angle + index * 90)
            x = center.x() + math.cos(angle) * radius
            y = center.y() + math.sin(angle) * radius
            if math.hypot(point.x() - x, point.y() - y) < 34:
                self.selected = address
                self.provider_selected.emit(address)
                self.update()
                return
        super().mousePressEvent(event)

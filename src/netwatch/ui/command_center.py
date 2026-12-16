import math

from PySide6.QtCore import Qt, QRectF, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget


class OrbitControl(QWidget):
    """Radar-style monitoring control with fixed, readable provider selectors."""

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
        self.setMinimumSize(320, 320)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAccessibleName("Network monitoring control")
        self.running = False
        self.selected = "4.2.2.2"
        self.angle = -90.0
        self.timer = QTimer(self)
        self.timer.setInterval(40)
        self.timer.timeout.connect(self._tick)
        self.setToolTip("Select a probe destination or press the centre to start monitoring.")

    def _tick(self):
        self.angle = (self.angle + 1.0) % 360
        self.update()

    def set_running(self, running):
        running = bool(running)
        if self.running == running:
            return
        self.running = running
        if running:
            self.timer.start()
        else:
            self.timer.stop()
            self.angle = -90.0
        self.update()

    def set_provider(self, address):
        if self.selected != address:
            self.selected = address
            self.update()

    def _geometry(self):
        center = self.rect().center()
        radius = min(self.width(), self.height()) * 0.34
        pill_width, pill_height = 96.0, 34.0
        positions = (
            QRectF(center.x() - pill_width / 2, center.y() - radius - pill_height / 2,
                   pill_width, pill_height),
            QRectF(center.x() + radius - pill_width / 2, center.y() - pill_height / 2,
                   pill_width, pill_height),
            QRectF(center.x() - pill_width / 2, center.y() + radius - pill_height / 2,
                   pill_width, pill_height),
            QRectF(center.x() - radius - pill_width / 2, center.y() - pill_height / 2,
                   pill_width, pill_height),
        )
        return center, radius, positions

    def paintEvent(self, event):
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        center, radius, positions = self._geometry()
        cx, cy = center.x(), center.y()
        active = QColor("#00e69a")
        muted = QColor("#526b5d")

        # Quiet instrument-panel rings; the moving sweep is the only idle-free animation.
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#20382c"), 1))
        painter.drawEllipse(center, radius + 17, radius + 17)
        painter.setPen(QPen(QColor("#294638"), 1, Qt.PenStyle.DotLine))
        painter.drawEllipse(center, radius, radius)
        painter.setPen(QPen(QColor("#1b3025"), 1))
        painter.drawEllipse(center, radius - 18, radius - 18)

        if self.running:
            painter.save()
            painter.translate(center)
            painter.rotate(self.angle)
            painter.setPen(QPen(active, 2.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawArc(QRectF(-radius - 7, -radius - 7,
                                   2 * (radius + 7), 2 * (radius + 7)), 0, 76 * 16)
            painter.setPen(QPen(QColor(0, 230, 154, 45), 9))
            painter.drawArc(QRectF(-radius - 7, -radius - 7,
                                   2 * (radius + 7), 2 * (radius + 7)), 0, 35 * 16)
            painter.restore()
        else:
            painter.setPen(QPen(QColor("#385244"), 1.5))
            painter.drawArc(QRectF(cx - radius - 7, cy - radius - 7,
                                   2 * (radius + 7), 2 * (radius + 7)), 35 * 16, 55 * 16)

        # Fixed selector positions prevent labels from orbiting into awkward angles.
        for (name, address), rect in zip(self.PROVIDERS, positions):
            selected = address == self.selected
            painter.setPen(QPen(active if selected else QColor("#354c3f"),
                                1.4 if selected else 1))
            painter.setBrush(QColor("#123c2c") if selected else QColor("#111b16"))
            painter.drawRoundedRect(rect, 9, 9)
            painter.setPen(QColor("#f1fff7") if selected else QColor("#b5c7bb"))
            painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold if selected else QFont.Weight.DemiBold))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, name)

        # Central control.
        core_radius = 46
        painter.setPen(QPen(active if self.running else QColor("#496657"), 2))
        painter.setBrush(QColor("#103a29") if self.running else QColor("#14231a"))
        painter.drawEllipse(center, core_radius, core_radius)
        painter.setPen(QPen(QColor("#00e69a" if self.running else "#385d47"), 1))
        painter.drawEllipse(center, core_radius - 7, core_radius - 7)
        painter.setPen(QColor("#f4fff8"))
        painter.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))
        painter.drawText(int(cx - 50), int(cy - 7), 100, 22,
                         Qt.AlignmentFlag.AlignCenter, "ONLINE" if self.running else "START")
        painter.setPen(QColor("#a9beb1"))
        painter.setFont(QFont("Segoe UI", 7, QFont.Weight.DemiBold))
        painter.drawText(int(cx - 50), int(cy + 13), 100, 16,
                         Qt.AlignmentFlag.AlignCenter,
                         "TAP TO STOP" if self.running else "TAP TO CONNECT")

    def mousePressEvent(self, event):
        point = event.position()
        center, _radius, positions = self._geometry()
        if math.hypot(point.x() - center.x(), point.y() - center.y()) <= 48:
            self.power_clicked.emit()
            return
        for (_name, address), rect in zip(self.PROVIDERS, positions):
            if rect.contains(point):
                self.selected = address
                self.provider_selected.emit(address)
                self.update()
                return
        super().mousePressEvent(event)

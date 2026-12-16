"""Original NOVA Aura hologram widget for the native PySide6 desktop app."""
import math

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QPainterPath, QRadialGradient
from PySide6.QtWidgets import QWidget


class NovaAuraWidget(QWidget):
    """Compact animated 2D holographic portrait; independent of the desktop robot pet."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._phase = 0
        self._state = "idle"
        self.setFixedSize(116, 132)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setToolTip("NOVA Aura · holografinė asistentė")
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(45)

    def set_state(self, state):
        state = str(state or "idle").casefold()
        self._state = state if state in {"idle", "thinking", "speaking", "listening"} else "idle"
        self.update()

    def _tick(self):
        self._phase = (self._phase + 1) % 360
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pulse = 0.5 + 0.5 * math.sin(self._phase / (7 if self._state == "thinking" else 18))
        cx = 58
        p.save()
        p.translate(0, 3 * math.sin(self._phase / 24))

        # Soft holographic aura and rotating orbital arcs.
        glow = QRadialGradient(cx, 59, 52)
        glow.setColorAt(0.0, QColor(38, 190, 255, 58))
        glow.setColorAt(0.62, QColor(30, 130, 255, 24))
        glow.setColorAt(1.0, QColor(15, 70, 180, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawEllipse(7, 7, 102, 102)

        orbit_pen = QPen(QColor(84, 220, 255, 145), 1.2)
        p.setPen(orbit_pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawArc(11, 17, 94, 94, (self._phase * 16) % 5760, 245 * 16)
        p.setPen(QPen(QColor(75, 157, 255, 105), 1))
        p.drawArc(18, 10, 80, 108, (-self._phase * 11) % 5760, 210 * 16)

        # Shoulders and neck.
        p.setPen(QPen(QColor(100, 226, 255, 210), 1.5))
        p.setBrush(QColor(28, 124, 190, 62))
        shoulders = QPainterPath()
        shoulders.moveTo(20, 121)
        shoulders.quadTo(24, 91, 48, 88)
        shoulders.lineTo(68, 88)
        shoulders.quadTo(93, 93, 97, 121)
        shoulders.closeSubpath()
        p.drawPath(shoulders)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(93, 213, 255, 90))
        p.drawRoundedRect(51, 77, 14, 19, 5, 5)

        # Face silhouette.
        p.setPen(QPen(QColor(137, 239, 255, 230), 1.4))
        p.setBrush(QColor(46, 155, 214, 74))
        face = QPainterPath()
        face.moveTo(35, 40)
        face.quadTo(36, 16, 58, 15)
        face.quadTo(81, 16, 82, 40)
        face.lineTo(77, 68)
        face.quadTo(72, 83, 58, 86)
        face.quadTo(43, 82, 39, 68)
        face.closeSubpath()
        p.drawPath(face)

        # Flowing hair contour.
        p.setPen(QPen(QColor(72, 202, 255, 225), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.setBrush(Qt.BrushStyle.NoBrush)
        hair = QPainterPath()
        hair.moveTo(35, 55)
        hair.quadTo(23, 8, 58, 9)
        hair.quadTo(91, 9, 83, 56)
        hair.quadTo(75, 39, 72, 31)
        hair.quadTo(58, 45, 37, 43)
        p.drawPath(hair)
        p.setPen(QPen(QColor(120, 230, 255, 150), 1.2))
        p.drawLine(37, 44, 31, 72)
        p.drawLine(79, 42, 87, 67)

        # Eyes glow brighter while listening.
        eye_alpha = 210 if self._state == "listening" else 175
        p.setPen(QPen(QColor(114, 239, 255, eye_alpha), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(43, 53, 52, 53)
        p.drawLine(64, 53, 73, 53)

        # Mouth animation follows actual TTS playback state.
        mouth_h = 2 + (5 * pulse if self._state == "speaking" else 0)
        p.setPen(QPen(QColor(154, 244, 255, 220), 1.6))
        p.setBrush(QColor(90, 220, 255, 80 if self._state == "speaking" else 0))
        p.drawEllipse(53, 66, 10, max(2, int(mouth_h)))

        # Chest energy core.
        core_alpha = int(125 + (120 * pulse if self._state == "thinking" else 45 * pulse))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(93, 232, 255, core_alpha))
        p.drawEllipse(54, 99, 8 + int(3 * pulse), 8 + int(3 * pulse))
        p.setPen(QPen(QColor(102, 224, 255, 170), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawArc(43, 91, 31, 27, 15 * 16, 150 * 16)

        p.restore()

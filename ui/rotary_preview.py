from __future__ import annotations

from PySide6.QtCore import Property, QEasingCurve, QPropertyAnimation, QRect, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ui import theme

KNOB_SIZE = 76
TURN_DEGREES = 18
CLICK_ROW = 2
_KNOB_COLORS = {1: "#BEB0D6", 2: "#EBB7C4"}
_ROW_TITLES = ("Left", "Right", "Click")
_GLOW_COLOR = QColor(123, 92, 255)


class RotaryPreview(QWidget):
    """Painted knob beside its three actions; lights up when the real knob moves."""

    clicked = Signal(int)  # 0 = left, 1 = right, 2 = click

    def __init__(self, number: int, parent=None):
        super().__init__(parent)
        self._number = number
        self._labels = ("", "", "")
        self._angle = 0
        self._active_row = CLICK_ROW
        self._glow = 0.0
        self._glow_anim = QPropertyAnimation(self, b"glow", self)
        self._glow_anim.setEasingCurve(QEasingCurve.OutCubic)
        self.setFixedSize(300, 100)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(f"Click to edit rotary {number}")

    def get_glow(self):
        return self._glow

    def set_glow(self, value):
        self._glow = float(value)
        self.update()

    glow = Property(float, get_glow, set_glow)

    def set_labels(self, labels):
        self._labels = tuple(labels)
        self.update()

    def turn(self, right: bool):
        self._angle = (self._angle + (TURN_DEGREES if right else -TURN_DEGREES)) % 360
        self._active_row = int(right)
        self._glow = 1.0
        self._fade()

    def set_pressed(self, pressed: bool):
        self._active_row = CLICK_ROW
        if pressed:
            self._glow_anim.stop()
            self.set_glow(1.0)
        else:
            self._fade()

    def flash(self):
        self.set_pressed(True)
        self._fade()

    def _fade(self):
        self._glow_anim.stop()
        if not self.isVisible():
            self.set_glow(0.0)
            return
        self._glow_anim.setDuration(450)
        self._glow_anim.setStartValue(self._glow)
        self._glow_anim.setEndValue(0.0)
        self._glow_anim.start()

    def _knob_rect(self) -> QRect:
        return QRect(12, (self.height() - KNOB_SIZE) // 2, KNOB_SIZE, KNOB_SIZE)

    def _row_rect(self, row: int) -> QRect:
        left = self._knob_rect().right() + 14
        height = (self.height() - 16) // 3
        return QRect(left, 8 + row * height, self.width() - left - 8, height)

    def mouseReleaseEvent(self, event):
        position = event.position().toPoint()
        if event.button() == Qt.LeftButton and self.rect().contains(position):
            row = next((i for i in range(3) if self._row_rect(i).contains(position)), CLICK_ROW)
            self.clicked.emit(row)

    def paintEvent(self, event):
        del event
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(QPen(theme.color("border"), 1))
            painter.setBrush(theme.color("panel"))
            painter.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 12, 12)
            self._paint_knob(painter)
            self._paint_rows(painter)
        finally:
            painter.end()

    def _paint_knob(self, painter):
        knob = self._knob_rect()
        painter.setPen(Qt.NoPen)
        if self._glow > 0:
            glow = QColor(_GLOW_COLOR)
            glow.setAlpha(int(130 * self._glow))
            painter.setBrush(glow)
            painter.drawEllipse(knob.adjusted(-5, -5, 5, 5))
        painter.setBrush(QColor(_KNOB_COLORS[self._number]))
        painter.drawEllipse(knob)
        painter.setPen(QPen(QColor(255, 255, 255, 150), 1.2))
        painter.drawEllipse(knob.adjusted(8, 8, -8, -8))

        painter.save()
        painter.translate(knob.center())
        painter.rotate(self._angle)
        painter.setPen(QPen(QColor(255, 255, 255, 230), 4, Qt.SolidLine, Qt.RoundCap))
        painter.drawLine(0, -KNOB_SIZE // 2 + 6, 0, -KNOB_SIZE // 2 + 15)
        painter.restore()

        painter.setPen(QColor(43, 37, 69))
        painter.setFont(QFont("Segoe UI", 15, QFont.Bold))
        painter.drawText(knob, Qt.AlignCenter, str(self._number))

    def _paint_rows(self, painter):
        title_font = QFont("Segoe UI", 8)
        label_font = QFont("Segoe UI", 9, QFont.Bold)
        metrics = QFontMetrics(label_font)
        for row, title in enumerate(_ROW_TITLES):
            rect = self._row_rect(row)
            if self._glow > 0 and row == self._active_row:
                glow = QColor(_GLOW_COLOR)
                glow.setAlpha(int(90 * self._glow))
                painter.setPen(Qt.NoPen)
                painter.setBrush(glow)
                painter.drawRoundedRect(rect.adjusted(0, 1, 0, -1), 6, 6)
            painter.setFont(title_font)
            painter.setPen(theme.color("muted"))
            painter.drawText(rect.adjusted(6, 0, 0, 0), Qt.AlignVCenter | Qt.AlignLeft, title)
            label_rect = rect.adjusted(42, 0, -4, 0)
            label = self._labels[row]
            painter.setFont(label_font)
            painter.setPen(theme.color("text" if label else "disabled"))
            text = metrics.elidedText(label or "Not set", Qt.ElideRight, label_rect.width())
            painter.drawText(label_rect, Qt.AlignVCenter | Qt.AlignLeft, text)

from __future__ import annotations

from PySide6.QtCore import Property, QEasingCurve, QPropertyAnimation, QSequentialAnimationGroup, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

UNSET_MODE = "unset"
APP_MODE = "application"
KEYBOARD_MODE = "keyboard"
DEFAULT_SLOT_BODY_COLORS = {
    1: "#BEB0D6",
    2: "#EBB7C4",
    3: "#BEB0D6",
    4: "#EBB7C4",
    5: "#BEB0D6",
    6: "#EBB7C4",
}
DEFAULT_SLOT_TEXT_COLOR = "#111111"

MODE_TITLES = {
    UNSET_MODE: "Unassigned",
    APP_MODE: "Application",
    KEYBOARD_MODE: "Keyboard Shortcut",
}

_LEGEND_COLOR = QColor(255, 255, 255, 205)
_SHADOW_COLOR = QColor(40, 44, 60, 28)
_ACCENT_COLOR = QColor(255, 255, 255, 32)
_LIGHT_COLOR = QColor(123, 92, 255)
_OUTER_RIM_PEN = QPen(QColor(255, 255, 255, 185), 1.2)
_INNER_RIM_PEN = QPen(QColor(255, 255, 255, 90), 1.0)
_TITLE_FONT = QFont("Segoe UI", 18, QFont.Bold)


class TransparentKeycapPreview(QWidget):
    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self._title = title
        self._legend = title.split()[-1][-1] if title else ""
        self._mode = UNSET_MODE
        self._press_depth = 0.0
        self._glow_strength = 0.15

        slot_number = int(title) if title.isdigit() else 0
        self._body_color = QColor(DEFAULT_SLOT_BODY_COLORS.get(slot_number, "#FFFFFF"))
        self._surface_color = QColor(self._body_color)
        self._surface_color.setAlpha(min(255, self._body_color.alpha() + 18))
        self._glow_color = QColor(self._body_color)

        self._press_anim = None
        self._glow_anim = None

        self.setMinimumSize(115, 130)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_TranslucentBackground, True)

    def _ensure_press_anim(self):
        if self._press_anim is None:
            press_down = QPropertyAnimation(self, b"pressDepth", self)
            press_down.setDuration(90)
            press_down.setStartValue(0.0)
            press_down.setEndValue(1.0)
            press_down.setEasingCurve(QEasingCurve.OutCubic)

            press_up = QPropertyAnimation(self, b"pressDepth", self)
            press_up.setDuration(150)
            press_up.setStartValue(1.0)
            press_up.setEndValue(0.0)
            press_up.setEasingCurve(QEasingCurve.OutBack)

            group = QSequentialAnimationGroup(self)
            group.addAnimation(press_down)
            group.addAnimation(press_up)
            self._press_anim = group
        return self._press_anim

    def _ensure_glow_anim(self):
        if self._glow_anim is None:
            anim = QPropertyAnimation(self, b"glowStrength", self)
            anim.setDuration(220)
            anim.setEasingCurve(QEasingCurve.OutCubic)
            self._glow_anim = anim
        return self._glow_anim

    def get_press_depth(self):
        return self._press_depth

    def set_press_depth(self, value):
        self._press_depth = float(value)
        self.update()

    pressDepth = Property(float, get_press_depth, set_press_depth)

    def get_glow_strength(self):
        return self._glow_strength

    def set_glow_strength(self, value):
        self._glow_strength = float(value)
        self.update()

    glowStrength = Property(float, get_glow_strength, set_glow_strength)

    def set_mode(self, mode: str):
        if self._mode == mode:
            return
        self._mode = mode
        target = 0.15 if mode == UNSET_MODE else 1.0
        # Avoid allocating or running animations for off-screen widgets.
        if self.isVisible():
            anim = self._ensure_glow_anim()
            anim.stop()
            anim.setStartValue(self._glow_strength)
            anim.setEndValue(target)
            anim.start()
        else:
            if self._glow_anim is not None:
                self._glow_anim.stop()
            self._glow_strength = target
            self.update()

    def set_held(self, held: bool):
        """Mirror the physical key: down and lit while it is held."""
        if self._press_anim is not None:
            self._press_anim.stop()
        self.set_press_depth(1.0 if held else 0.0)

    def flash(self):
        if self.isVisible():
            anim = self._ensure_press_anim()
            anim.stop()
            anim.start()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            anim = self._ensure_press_anim()
            anim.stop()
            anim.start()
        super().mousePressEvent(event)

    def paintEvent(self, event):
        del event
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(Qt.NoPen)

            outer_rect = self.rect().adjusted(6, 6, -6, -6)
            key_rect = outer_rect.adjusted(10, 10, -10, -18)
            press_offset = 2 * self._press_depth
            if press_offset:
                key_rect = key_rect.translated(0, press_offset)

            glow_rect = key_rect.adjusted(-10, -10, 10, 10)
            glow = self._glow_color
            glow.setAlpha(int(22 + 80 * self._glow_strength))
            if self._press_depth > 0:
                glow = QColor(_LIGHT_COLOR)
                glow.setAlpha(int(200 * min(1.0, self._press_depth)))
            painter.setBrush(glow)
            painter.drawRoundedRect(glow_rect, 24, 24)

            painter.setBrush(_SHADOW_COLOR)
            painter.drawRoundedRect(key_rect.translated(0, 4), 18, 18)

            painter.setBrush(self._body_color)
            painter.drawRoundedRect(key_rect, 16, 16)

            inner_surface = key_rect.adjusted(6, 6, -6, -6)
            painter.setBrush(self._surface_color)
            painter.drawRoundedRect(inner_surface, 12, 12)

            accent_rect = inner_surface.adjusted(8, 8, -8, -42)
            accent_path = QPainterPath()
            accent_path.addRoundedRect(accent_rect, 8, 8)
            painter.fillPath(accent_path, _ACCENT_COLOR)

            painter.setPen(_OUTER_RIM_PEN)
            painter.drawRoundedRect(key_rect.adjusted(1, 1, -1, -1), 15, 15)

            painter.setPen(_INNER_RIM_PEN)
            painter.drawRoundedRect(inner_surface.adjusted(1, 1, -1, -1), 11, 11)

            legend_rect = key_rect.adjusted(12, 8, -12, -18)
            painter.setPen(_LEGEND_COLOR)
            painter.setFont(_TITLE_FONT)
            painter.drawText(legend_rect, Qt.AlignCenter, self._legend)
        finally:
            painter.end()

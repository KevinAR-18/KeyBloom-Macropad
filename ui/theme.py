"""Stylesheet shared by KeyBloom's dialogs and menus."""
from string import Template

from PySide6.QtCore import Qt

from config.settings_manager import asset_path

_COLORS = {
    "window": "#f2effc", "card": "#ffffff", "bar": "#d3caf0", "soft": "#e6e1f4",
    "border": "#b9aedc", "text": "#2b2545", "muted": "#635878", "field": "#faf8ff",
    "disabled": "#8d84a0", "accent": "#65518f", "accent_hover": "#7660a3", "danger": "#a14e65",
}

_STYLESHEET = Template("""
QWidget { font-family: "Segoe UI"; color: $text; }
QDialog, QMessageBox { background: $window; }
QDialog QWidget { font-size: 13px; }
QLabel { background: transparent; border: none; }
QLabel#heading { font-size: 23px; font-weight: 700; }
QLabel#sectionTitle { font-size: 17px; font-weight: 600; }
QLabel#muted { color: $muted; }
QLabel#status { background: $soft; padding: 12px; border: 1px solid $border;
    border-radius: 8px; font-weight: 600; }
QFrame#card { background: $card; border: 1px solid $border; border-radius: 14px; }

QLineEdit, QPlainTextEdit, QComboBox, QSpinBox { background: $field; color: $text;
    border: 1px solid $border; border-radius: 7px; padding: 6px;
    selection-background-color: $accent; selection-color: white; }
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus { border-color: $accent_hover; }
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled { color: $disabled; background: $soft; }
QComboBox QAbstractItemView { background: $card; color: $text;
    selection-background-color: $soft; selection-color: $text; }

QCheckBox { background: transparent; spacing: 8px; }
QCheckBox:disabled { color: $disabled; }
QCheckBox::indicator { width: 16px; height: 16px; border-radius: 4px;
    border: 2px solid $border; background: $field; }
QCheckBox::indicator:checked { background: $accent; border-color: $accent_hover;
    image: url("$icons/icon_check.png"); }

QComboBox::drop-down { border: none; width: 26px; }
QComboBox::down-arrow { image: url("$icons/icon_arrow_down.png"); width: 12px; height: 12px; }
QSpinBox::up-button, QSpinBox::down-button { border: none; background: transparent; width: 24px; }
QSpinBox::up-arrow { image: url("$icons/icon_arrow_up.png"); width: 10px; height: 10px; }
QSpinBox::down-arrow { image: url("$icons/icon_arrow_down.png"); width: 10px; height: 10px; }

QPushButton { background: $soft; color: $text; border: 1px solid $border;
    border-radius: 7px; padding: 7px 12px; font-weight: 600; }
QPushButton:hover, QPushButton:focus { border-color: $accent_hover; }
QPushButton:pressed { background: $bar; }
QPushButton:disabled { color: $disabled; background: $window; }
QPushButton#primary { background: $accent; color: white;
    border-color: $accent_hover; }
QPushButton#primary:hover { background: $accent_hover; }
QPushButton#primary:disabled { background: $soft; color: $disabled; }
QPushButton#danger { color: $danger; }

QListWidget { background: transparent; border: none; outline: none; }
QListWidget::item { padding: 10px; margin: 3px 0; border-radius: 8px; color: $text; }
QListWidget::item:hover { background: $window; }
QListWidget::item:selected { background: $soft; color: $text; }
QTabWidget::pane { border: none; }
QTabBar::tab { background: $window; color: $muted; padding: 8px 10px; margin: 2px; border-radius: 6px; }
QTabBar::tab:selected { background: $accent; color: white; }
QMenu { background: $card; color: $text; border: 1px solid $border; padding: 4px; }
QMenu::item { padding: 6px 22px; border-radius: 4px; }
QMenu::item:selected { background: $soft; }
QMenu::item:disabled { color: $disabled; }
QMenu::separator { height: 1px; background: $border; margin: 4px 8px; }
QToolTip { background: $card; color: $text; border: 1px solid $border; padding: 3px 6px; }
""")


def apply(app):
    if app.styleSheet():
        return
    # Keep native parts readable when Windows itself uses dark mode.
    app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    icons = asset_path("images").as_posix()
    app.setStyleSheet(_STYLESHEET.substitute(_COLORS, icons=icons))

"""One light/dark stylesheet shared by every KeyBloom window."""
from string import Template

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication

from config.settings_manager import asset_path

THEMES = {"Follow Windows": "system", "Light": "light", "Dark": "dark"}

PALETTES = {
    "light": {
        "window": "#f2effc", "card": "#ffffff", "bar": "#d3caf0", "soft": "#e6e1f4",
        "border": "#b9aedc", "text": "#2b2545", "muted": "#635878", "field": "#faf8ff",
        "disabled": "#8d84a0", "accent": "#65518f", "accent_hover": "#7660a3",
        "danger": "#a14e65", "overlay": "#00000000", "panel": "#c8ffffff", "ok": "#2f7d43",
    },
    "dark": {
        "window": "#1e1b2b", "card": "#282439", "bar": "#2c2742", "soft": "#373152",
        "border": "#4d4570", "text": "#ece8f8", "muted": "#aaa1c4", "field": "#211d31",
        "disabled": "#777090", "accent": "#7f68b8", "accent_hover": "#937cce",
        "danger": "#f09ab0", "overlay": "#d61a1726", "panel": "#c8282439", "ok": "#6fd38a",
    },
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
QLineEdit[slotField="true"] { font-weight: 700; padding: 2px 4px; }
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
QPushButton#primary, QPushButton[navRole="true"]:checked { background: $accent; color: white;
    border-color: $accent_hover; }
QPushButton#primary:hover { background: $accent_hover; }
QPushButton#primary:disabled { background: $soft; color: $disabled; }
QPushButton#danger { color: $danger; }
QPushButton[navRole="true"] { padding: 5px 6px; }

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

#bgApp { background: $window; border: 1px solid $border; border-radius: 12px; }
#titleFrame { background: $bar; border-top-left-radius: 12px; border-top-right-radius: 12px;
    border-bottom: 1px solid $border; }
#titleRightInfo { font-size: 12pt; font-weight: bold; }
#profileTitleLabel { background: $panel; border: 1px solid $border; border-radius: 12px;
    padding: 6px 8px; }
#clockInfo { color: $muted; font-size: 9pt; }
#bottomBar { background: $bar; border-bottom-left-radius: 12px; border-bottom-right-radius: 12px;
    border-top: 1px solid $border; }
#bottomBar QLabel { font-size: 8pt; color: $muted; }
QPushButton#connectionStatus { background: transparent; border: none; padding: 0 4px;
    font-size: 8pt; color: $muted; text-align: left; }
QPushButton#connectionStatus:hover { color: $text; }
QPushButton#connectionStatus[connected="true"] { color: $ok; }
QPushButton#minimizeAppBtn { background: #9b8fdc; border: none; border-radius: 6px; padding: 0; }
QPushButton#minimizeAppBtn:hover { background: #afa5eb; }
QPushButton#closeAppBtn { background: #e07a7a; border: none; border-radius: 6px; padding: 0; }
QPushButton#closeAppBtn:hover { background: #eb8c8c; }
""")

_active = "light"


def resolve(name: str) -> str:
    if name in PALETTES:
        return name
    scheme = QGuiApplication.styleHints().colorScheme()
    return "dark" if scheme == Qt.ColorScheme.Dark else "light"


def color(name: str) -> QColor:
    return QColor(PALETTES[_active][name])


def apply(app, name: str):
    """Restyle the whole application; does nothing when the look is unchanged."""
    global _active
    resolved = resolve(name)
    if resolved == _active and app.styleSheet():
        return
    _active = resolved
    icons = asset_path("images").as_posix()
    app.setStyleSheet(_STYLESHEET.substitute(PALETTES[resolved], icons=icons))

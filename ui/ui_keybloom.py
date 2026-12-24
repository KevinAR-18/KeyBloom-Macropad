"""Lightweight pure-Python main window UI with a single shared profile view."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from config.settings_manager import asset_path
from ui import theme
from ui.preview_button import TransparentKeycapPreview
from ui.rotary_preview import RotaryPreview

WINDOW_WIDTH = 820
WINDOW_HEIGHT = 530
SLOT_COUNT = 6
SLOT_COLUMNS = 3
PROFILE_COUNT = 5


class _BackgroundFrame(QFrame):
    """Paints bg2.png lazily on first visible paint and releases it when hidden."""

    def __init__(self, image_rel_path: str, parent=None):
        super().__init__(parent)
        self._bg_path = asset_path(image_rel_path)
        self._pixmap: QPixmap | None = None

    def release_background(self):
        self._pixmap = None

    def paintEvent(self, event):
        if self._pixmap is None and self._bg_path.is_file():
            loaded = QPixmap(str(self._bg_path))
            if not loaded.isNull():
                self._pixmap = loaded
        if self._pixmap is not None:
            painter = QPainter(self)
            try:
                painter.drawPixmap(self.rect(), self._pixmap)
                painter.fillRect(self.rect(), theme.color("overlay"))
            finally:
                painter.end()
            return
        super().paintEvent(event)


def _icon_from_asset(relative_path: str) -> QIcon:
    path = asset_path(relative_path)
    return QIcon(str(path)) if path.is_file() else QIcon()


class Ui_MainWindow:
    """Main window laid out like the physical macropad."""

    def setupUi(self, MainWindow):
        if not MainWindow.objectName():
            MainWindow.setObjectName("MainWindow")
        MainWindow.setFixedSize(WINDOW_WIDTH, WINDOW_HEIGHT)

        self.bgApp = QFrame(MainWindow)
        self.bgApp.setObjectName("bgApp")

        root_layout = QVBoxLayout(self.bgApp)
        root_layout.setSpacing(0)
        root_layout.setContentsMargins(0, 0, 0, 0)

        self._build_title_bar(root_layout)
        self._build_content_area(root_layout)
        self._build_bottom_bar(root_layout)

        MainWindow.setCentralWidget(self.bgApp)

    def _title_button(self, name: str, tooltip: str, icon: str) -> QPushButton:
        button = QPushButton(self.titleFrame)
        button.setObjectName(name)
        button.setFixedSize(26, 26)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setToolTip(tooltip)
        button.setAccessibleName(tooltip)
        button.setIcon(_icon_from_asset(icon))
        button.setIconSize(QSize(20, 20))
        return button

    def _build_title_bar(self, parent_layout: QVBoxLayout):
        self.titleFrame = QFrame(self.bgApp)
        self.titleFrame.setObjectName("titleFrame")
        self.titleFrame.setFixedHeight(42)

        title_layout = QHBoxLayout(self.titleFrame)
        title_layout.setSpacing(6)
        title_layout.setContentsMargins(12, 6, 9, 6)

        self.clockInfo = QLabel(self.titleFrame)
        self.clockInfo.setObjectName("clockInfo")
        title_layout.addWidget(self.clockInfo, 1)

        self.titleRightInfo = QLabel("KeyBloom", self.titleFrame)
        self.titleRightInfo.setObjectName("titleRightInfo")
        self.titleRightInfo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_layout.addWidget(self.titleRightInfo, 1)
        title_layout.addStretch(1)

        self.minimizeAppBtn = self._title_button(
            "minimizeAppBtn", "Minimize to tray", "images/icon_minimize.png"
        )
        title_layout.addWidget(self.minimizeAppBtn)
        self.closeAppBtn = self._title_button(
            "closeAppBtn", "Exit KeyBloom", "images/icon_close.png"
        )
        title_layout.addWidget(self.closeAppBtn)
        parent_layout.addWidget(self.titleFrame)

    def _build_content_area(self, parent_layout: QVBoxLayout):
        self.contentFrame = _BackgroundFrame("images/bg2.png", self.bgApp)
        self.contentFrame.setObjectName("contentFrame")

        content_layout = QVBoxLayout(self.contentFrame)
        content_layout.setSpacing(0)
        content_layout.setContentsMargins(0, 0, 0, 0)
        self._build_profile_nav(content_layout)

        self.stackedWidget = QStackedWidget(self.contentFrame)
        self.stackedWidget.setObjectName("stackedWidget")
        self._build_shared_profile_page()
        self._build_settings_page()
        self.stackedWidget.addWidget(self.pageProfile)
        self.stackedWidget.addWidget(self.pageSettings)
        self.stackedWidget.setCurrentWidget(self.pageProfile)

        content_layout.addWidget(self.stackedWidget, 1)
        parent_layout.addWidget(self.contentFrame, 1)

    def _nav_button(self, text: str, name: str) -> QPushButton:
        button = QPushButton(text, self.contentFrame)
        button.setObjectName(name)
        button.setFixedSize(126, 34)
        button.setCheckable(True)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setProperty("navRole", True)
        return button

    def _build_profile_nav(self, parent_layout: QVBoxLayout):
        nav_layout = QHBoxLayout()
        nav_layout.setSpacing(8)
        nav_layout.setContentsMargins(12, 10, 12, 6)

        self.profile_buttons = {}
        for index in range(1, PROFILE_COUNT + 1):
            button = self._nav_button(f"Profile {index}", f"btn_profile{index}")
            self.profile_buttons[str(index)] = button
            nav_layout.addWidget(button)

        self.btn_setting = self._nav_button("Settings", "btn_setting")
        nav_layout.addWidget(self.btn_setting)
        parent_layout.addLayout(nav_layout)

    def _build_shared_profile_page(self):
        self.pageProfile = QWidget()
        self.pageProfile.setObjectName("pageProfile")

        page_layout = QVBoxLayout(self.pageProfile)
        page_layout.setSpacing(8)
        page_layout.setContentsMargins(12, 4, 12, 8)

        rotary_row = QHBoxLayout()
        self.rotary_previews = [
            RotaryPreview(1, self.pageProfile), RotaryPreview(2, self.pageProfile)
        ]
        self.profileTitleLabel = QLabel(self.pageProfile)
        self.profileTitleLabel.setObjectName("profileTitleLabel")
        self.profileTitleLabel.setFont(QFont("Segoe UI", 12, QFont.Weight.DemiBold))
        self.profileTitleLabel.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.profileTitleLabel.setWordWrap(True)
        rotary_row.addWidget(self.rotary_previews[0])
        rotary_row.addWidget(self.profileTitleLabel, 1)
        rotary_row.addWidget(self.rotary_previews[1])
        page_layout.addLayout(rotary_row)

        slot_font = QFont("Segoe UI", 10, QFont.Weight.Bold)
        self.slot_previews: list[TransparentKeycapPreview] = []
        self.slot_line_edits: list[QLineEdit] = []
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(6)
        for index in range(SLOT_COUNT):
            preview = TransparentKeycapPreview(str(index + 1), self.pageProfile)
            preview.setFixedSize(128, 96)
            line_edit = QLineEdit(self.pageProfile)
            line_edit.setObjectName(f"slotLine_{index + 1}")
            line_edit.setProperty("slotField", True)
            line_edit.setFixedSize(230, 28)
            line_edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
            line_edit.setFont(slot_font)
            line_edit.setReadOnly(True)

            row, column = divmod(index, SLOT_COLUMNS)
            center = Qt.AlignmentFlag.AlignHCenter
            grid.addWidget(preview, row * 2, column, center)
            grid.addWidget(line_edit, row * 2 + 1, column, center)
            self.slot_previews.append(preview)
            self.slot_line_edits.append(line_edit)
        page_layout.addLayout(grid)
        page_layout.addStretch(1)

    def _build_settings_page(self):
        self.pageSettings = QWidget()
        self.pageSettings.setObjectName("pageSettings")
        page_layout = QHBoxLayout(self.pageSettings)
        page_layout.setSpacing(12)
        page_layout.setContentsMargins(12, 4, 12, 10)

        self._build_profile_settings(page_layout)
        self._build_app_settings(page_layout)

    def _settings_card(self, title: str, parent_layout: QHBoxLayout, stretch: int):
        card = QFrame(self.pageSettings)
        card.setObjectName("card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(8)
        heading = QLabel(title, card)
        heading.setObjectName("sectionTitle")
        layout.addWidget(heading)
        parent_layout.addWidget(card, stretch)
        return card, layout

    def _build_profile_settings(self, parent_layout: QHBoxLayout):
        card, layout = self._settings_card("Profiles", parent_layout, 3)
        grid = QGridLayout()
        grid.setSpacing(8)
        grid.addWidget(QLabel("Name", card), 0, 1)
        grid.addWidget(QLabel("Switch when using", card), 0, 2)
        self.profile_name_inputs: list[QLineEdit] = []
        self.profile_app_inputs: list[QLineEdit] = []
        for index in range(1, PROFILE_COUNT + 1):
            name = QLineEdit(card)
            name.setObjectName(f"customName{index}")
            name.setMaxLength(40)
            name.setAccessibleName(f"Profile {index} name")
            apps = QLineEdit(card)
            apps.setObjectName(f"profileApps{index}")
            apps.setPlaceholderText("e.g. photoshop, figma")
            apps.setToolTip("Program names separated by commas. Leave empty to skip.")
            apps.setAccessibleName(f"Programs for profile {index}")
            grid.addWidget(QLabel(str(index), card), index, 0)
            grid.addWidget(name, index, 1)
            grid.addWidget(apps, index, 2)
            self.profile_name_inputs.append(name)
            self.profile_app_inputs.append(apps)
        layout.addLayout(grid)

        self.cbAutoProfile = QCheckBox("Switch profile automatically by active program", card)
        self.cbAutoProfile.setObjectName("cbAutoProfile")
        layout.addWidget(self.cbAutoProfile)
        note = QLabel("Other programs keep the current profile.", card)
        note.setObjectName("muted")
        layout.addWidget(note)
        layout.addStretch(1)

    def _build_app_settings(self, parent_layout: QHBoxLayout):
        card, layout = self._settings_card("Application", parent_layout, 2)

        theme_row = QHBoxLayout()
        theme_row.addWidget(QLabel("Theme", card))
        self.themeChoice = QComboBox(card)
        self.themeChoice.setObjectName("themeChoice")
        for title, key in theme.THEMES.items():
            self.themeChoice.addItem(title, key)
        theme_row.addWidget(self.themeChoice, 1)
        layout.addLayout(theme_row)

        self.cbAutostartup = QCheckBox("Start with Windows", card)
        self.cbAutostartup.setObjectName("cbAutostartup")
        layout.addWidget(self.cbAutostartup)

        self.cbAutodetect = QCheckBox("Find the USB port automatically", card)
        self.cbAutodetect.setObjectName("cbAutodetect")
        layout.addWidget(self.cbAutodetect)

        com_row = QHBoxLayout()
        com_row.addWidget(QLabel("USB port", card))
        self.inputCOM = QLineEdit(card)
        self.inputCOM.setObjectName("inputCOM")
        self.inputCOM.setPlaceholderText("e.g. COM6")
        self.inputCOM.setToolTip("Used when automatic detection is off.")
        com_row.addWidget(self.inputCOM, 1)
        layout.addLayout(com_row)

        self.connectionButton = QPushButton("Connection and power…", card)
        self.connectionButton.setObjectName("connectionButton")
        self.connectionButton.setCursor(Qt.CursorShape.PointingHandCursor)
        layout.addWidget(self.connectionButton)
        layout.addStretch(1)
        note = QLabel("Changes are saved automatically.", card)
        note.setObjectName("muted")
        layout.addWidget(note)

    def _build_bottom_bar(self, parent_layout: QVBoxLayout):
        self.bottomBar = QFrame(self.bgApp)
        self.bottomBar.setObjectName("bottomBar")
        self.bottomBar.setFixedHeight(26)

        bottom_layout = QHBoxLayout(self.bottomBar)
        bottom_layout.setSpacing(12)
        bottom_layout.setContentsMargins(9, 0, 12, 0)

        self.connectionStatus = QPushButton(self.bottomBar)
        self.connectionStatus.setObjectName("connectionStatus")
        self.connectionStatus.setCursor(Qt.CursorShape.PointingHandCursor)
        self.connectionStatus.setToolTip("Open connection settings")
        bottom_layout.addWidget(self.connectionStatus)
        bottom_layout.addStretch(1)

        self.creditsLabel = QLabel("By: SKAR - 2026", self.bottomBar)
        self.creditsLabel.setObjectName("creditsLabel")
        bottom_layout.addWidget(self.creditsLabel)
        self.version = QLabel(self.bottomBar)
        self.version.setObjectName("version")
        bottom_layout.addWidget(self.version)
        parent_layout.addWidget(self.bottomBar)

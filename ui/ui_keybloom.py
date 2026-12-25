"""Lightweight pure-Python main window UI with a single shared profile view."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QCursor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from config.settings_manager import asset_path
from ui.preview_button import TransparentKeycapPreview

WINDOW_WIDTH = 800
WINDOW_HEIGHT = 420
SLOT_COUNT = 6

ROOT_STYLESHEET = """
QMainWindow {
    background-color: #f2effc;
    color: #2b2545;
    font-family: "Segoe UI";
    font-size: 10pt;
}
#bgApp {
    background-color: #e6e1f4;
    border: 1px solid #b9aedc;
    border-radius: 12px;
}
#titleFrame {
    background-color: #d3caf0;
    border-top-left-radius: 12px;
    border-top-right-radius: 12px;
    border-bottom: 1px solid #b9aedc;
}
#titleFrame QLabel {
    color: #2b2545;
    font-weight: 600;
}
#clockInfo {
    color: #4b3f8f;
    font-size: 9pt;
    font-weight: 500;
}
#titleRightInfo {
    color: white;
    font-size: 12pt;
    font-weight: bold;
    background-color: #8E7AB5;
    border-radius: 6px;
}
QPushButton#minimizeAppBtn {
    padding: 0;
    background-color: #9b8fdc;
    border: none;
    border-radius: 6px;
    min-width: 22px;
    min-height: 22px;
    color: white;
    font: bold 10pt "Segoe UI";
}
QPushButton#minimizeAppBtn:hover { background-color: #afa5eb; }
QPushButton#minimizeAppBtn:pressed { background-color: #877ac9; }
QPushButton#closeAppBtn {
    padding: 0;
    background-color: #e07a7a;
    border: none;
    border-radius: 6px;
    min-width: 22px;
    min-height: 22px;
    color: white;
    font: bold 10pt "Segoe UI";
}
QPushButton#closeAppBtn:hover { background-color: #eb8c8c; }
QPushButton#closeAppBtn:pressed { background-color: #c96666; }
QPushButton#closeAppBtn QToolTip {
    background-color: #d94a4a;
    color: #ffffff;
    border: 1px solid #b83838;
    border-radius: 4px;
    padding: 3px 6px;
    font-family: "Segoe UI";
    font-size: 8pt;
}
QToolTip {
    background-color: #3a3361;
    color: #f4f1fb;
    border: 1px solid #5b53a4;
    border-radius: 4px;
    padding: 3px 6px;
    font-family: "Segoe UI";
    font-size: 8pt;
}
#contentFrame {
    background-color: #e6e1f4;
}
QPushButton[navRole="odd"] {
    background-color: #A888B5;
    border: 2px solid #8f6fa0;
    border-radius: 8px;
    color: white;
    font: bold 12pt "Segoe UI";
    padding: 5px 12px;
}
QPushButton[navRole="odd"]:hover {
    background-color: #B296C1;
    border-color: #7f5f90;
}
QPushButton[navRole="odd"]:pressed {
    background-color: #9675A5;
    border-color: #6e4f7f;
}
QPushButton[navRole="even"] {
    background-color: #BA94D1;
    border: 2px solid #9e78b8;
    border-radius: 8px;
    color: white;
    font: bold 12pt "Segoe UI";
    padding: 5px 12px;
}
QPushButton[navRole="even"]:hover { background-color: #C7A6DB; }
QPushButton[navRole="even"]:pressed { background-color: #A983C0; }
QPushButton[navRole="settings"] {
    background-color: #B2A4FF;
    border: 2px solid #9386e6;
    border-radius: 8px;
    color: white;
    font: bold 12pt "Segoe UI";
    padding: 5px 12px;
}
QPushButton[navRole="settings"]:hover { background-color: #C1B6FF; }
QPushButton[navRole="settings"]:pressed { background-color: #9B8CF0; }
QLabel[pageTitle="true"] {
    color: white;
    font-size: 11pt;
    font-weight: bold;
    background-color: #435663;
    border-radius: 6px;
}
QFrame[slotPreview="true"] {
    background-color: rgba(255, 255, 255, 0.22);
    border: 1px dashed rgba(185, 174, 220, 0.95);
    border-radius: 12px;
}
QLineEdit[slotField="true"] {
    background-color: rgba(255, 255, 255, 0.9);
    color: #2e2a44;
    font-family: "Segoe UI";
    font-weight: 700;
    border: 2px solid #9b8acb;
    border-radius: 8px;
    padding: 2px 4px;
}
QLineEdit[slotField="true"]:hover {
    border: 2px solid #6f5fa8;
    background-color: rgba(255, 255, 255, 1);
}
QLineEdit[slotField="true"]:focus {
    border: 2px solid #584c90;
    background-color: rgba(255, 255, 255, 1);
}
QLineEdit[slotField="true"]:disabled {
    background-color: rgba(235, 231, 246, 0.8);
    color: #9a95b3;
    border: 2px solid #c7bddf;
}
QLineEdit[settingsField="true"] {
    background-color: rgba(255, 255, 255, 0.9);
    color: #2e2a44;
    font-family: "Segoe UI";
    font-size: 10pt;
    font-weight: 700;
    border: 2px solid #9b8acb;
    border-radius: 8px;
    padding: 2px 4px;
}
QLineEdit[settingsField="true"]:disabled {
    background-color: rgba(235, 231, 246, 0.8);
    color: #9a95b3;
    border: 2px solid #c7bddf;
}
QLabel[settingsBadge="true"] {
    color: white;
    font-size: 11pt;
    font-weight: bold;
    background-color: #424874;
    border-radius: 6px;
}
QLabel[toggleBadge="true"] {
    color: #4e049b;
    font-size: 11pt;
    font-weight: bold;
    background-color: #dfd7f4;
    border-radius: 6px;
}
QCheckBox {
    color: #2e2a44;
    font: 10pt "Segoe UI";
    spacing: 8px;
}
QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 2px solid #9b8acb;
    background-color: #ffffff;
}
QCheckBox::indicator:hover { border-color: #7b5cff; }
QCheckBox::indicator:checked {
    background-color: #7b5cff;
    border-color: #6a55d9;
}
QCheckBox::indicator:checked:hover { background-color: #8b78ff; }
QCheckBox::indicator:disabled {
    background-color: #e3ddf5;
    border-color: #c7bddf;
}
QCheckBox:disabled { color: #9a95b3; }
QPushButton[saveRole="true"] {
    background-color: #58B368;
    border: 1.5px solid #4A9A59;
    border-radius: 8px;
    color: white;
    font: bold 10pt "Segoe UI";
    padding: 4px 10px;
}
QPushButton[saveRole="true"]:hover {
    background-color: #68C179;
    border: 1.5px solid #3E874D;
}
QPushButton[saveRole="true"]:pressed {
    background-color: #4C9957;
    border: 1.5px solid #3A7A44;
}
QPushButton[saveRole="true"]:disabled {
    background-color: #A7D9B0;
    color: #EAF6EC;
    border: 1.5px solid #8BC59A;
}
QPushButton[actionRole="true"] {
    background-color: #65518F;
    color: #FFFFFF;
    border: 2px solid #554278;
    border-radius: 8px;
    font: bold 10pt "Segoe UI";
    padding: 6px 14px;
}
QPushButton[actionRole="true"]:hover { background-color: #7660A3; border-color: #65518F; }
QPushButton[actionRole="true"]:pressed { background-color: #4F3D73; border-color: #423260; }
QPushButton[actionRole="true"]:focus { border-color: #D9C9FF; }
QPushButton[actionRole="true"]:disabled {
    background-color: #DDD6E8;
    color: #62596F;
    border-color: #BEB3CE;
}
#bottomBar {
    background-color: #d3caf0;
    border-bottom-left-radius: 12px;
    border-bottom-right-radius: 12px;
    border-top: 1px solid #b9aedc;
}
#bottomBar QLabel {
    font-size: 8pt;
    color: #4f4870;
}
QPushButton#connectionStatus {
    background: transparent;
    border: none;
    padding: 0;
    font-size: 8pt;
    font-weight: 400;
    color: #4f4870;
}
QPushButton#connectionStatus:hover { color: #2b2545; }
QPushButton#connectionStatus[connected="true"] { color: #2f7d43; }
"""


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
            finally:
                painter.end()
            return
        super().paintEvent(event)


def _icon_from_asset(relative_path: str) -> QIcon:
    path = asset_path(relative_path)
    return QIcon(str(path)) if path.is_file() else QIcon()


class Ui_MainWindow:
    """Compact programmatic UI matching KeyBloom's original visual design."""

    def setupUi(self, MainWindow):
        if not MainWindow.objectName():
            MainWindow.setObjectName("MainWindow")
        MainWindow.setFixedSize(WINDOW_WIDTH, WINDOW_HEIGHT)

        self.styleSheet = QWidget(MainWindow)
        self.styleSheet.setObjectName("styleSheet")
        self.styleSheet.setFixedSize(WINDOW_WIDTH, WINDOW_HEIGHT)
        self.styleSheet.setStyleSheet(ROOT_STYLESHEET)

        self.bgApp = QFrame(self.styleSheet)
        self.bgApp.setObjectName("bgApp")
        self.bgApp.setFixedSize(WINDOW_WIDTH, WINDOW_HEIGHT)
        self.bgApp.setFrameShape(QFrame.Shape.NoFrame)

        root_layout = QVBoxLayout(self.bgApp)
        root_layout.setSpacing(0)
        root_layout.setContentsMargins(0, 0, 0, 0)

        self._build_title_bar(root_layout)
        self._build_content_area(root_layout)
        self._build_bottom_bar(root_layout)

        MainWindow.setCentralWidget(self.styleSheet)

    def _build_title_bar(self, parent_layout: QVBoxLayout):
        self.titleFrame = QFrame(self.bgApp)
        self.titleFrame.setObjectName("titleFrame")
        self.titleFrame.setFixedHeight(45)
        self.titleFrame.setFrameShape(QFrame.Shape.NoFrame)

        title_layout = QHBoxLayout(self.titleFrame)
        title_layout.setSpacing(0)
        title_layout.setContentsMargins(9, 6, 9, 6)

        self.clockInfo = QLabel(self.titleFrame)
        self.clockInfo.setObjectName("clockInfo")
        self.clockInfo.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.clockInfo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        title_layout.addWidget(self.clockInfo, 1)

        self.titleRightInfo = QLabel("KeyBloom", self.titleFrame)
        self.titleRightInfo.setObjectName("titleRightInfo")
        self.titleRightInfo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.titleRightInfo.setMinimumWidth(140)
        self.titleRightInfo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        title_layout.addWidget(self.titleRightInfo, 1)

        title_layout.addStretch(1)

        self.minimizeAppBtn = QPushButton(self.titleFrame)
        self.minimizeAppBtn.setObjectName("minimizeAppBtn")
        self.minimizeAppBtn.setMinimumSize(22, 22)
        self.minimizeAppBtn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.minimizeAppBtn.setToolTip("Minimize to tray")
        self.minimizeAppBtn.setIcon(_icon_from_asset("images/icon_minimize.png"))
        self.minimizeAppBtn.setIconSize(QSize(20, 20))
        title_layout.addWidget(self.minimizeAppBtn)

        title_layout.addSpacing(6)

        self.closeAppBtn = QPushButton(self.titleFrame)
        self.closeAppBtn.setObjectName("closeAppBtn")
        self.closeAppBtn.setMinimumSize(22, 22)
        self.closeAppBtn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.closeAppBtn.setToolTip("Exit KeyBloom")
        self.closeAppBtn.setIcon(_icon_from_asset("images/icon_close.png"))
        self.closeAppBtn.setIconSize(QSize(20, 20))
        title_layout.addWidget(self.closeAppBtn)

        parent_layout.addWidget(self.titleFrame)

    def _build_content_area(self, parent_layout: QVBoxLayout):
        self.contentFrame = _BackgroundFrame("images/bg2.png", self.bgApp)
        self.contentFrame.setObjectName("contentFrame")
        self.contentFrame.setFrameShape(QFrame.Shape.NoFrame)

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

        content_layout.addWidget(self.stackedWidget)
        parent_layout.addWidget(self.contentFrame)

    def _build_profile_nav(self, parent_layout: QVBoxLayout):
        self.profileFrame = QFrame(self.contentFrame)
        self.profileFrame.setObjectName("profileFrame")
        self.profileFrame.setFixedHeight(60)
        self.profileFrame.setFrameShape(QFrame.Shape.NoFrame)

        nav_layout = QHBoxLayout(self.profileFrame)
        nav_layout.setSpacing(0)
        nav_layout.setContentsMargins(0, 0, 0, 0)

        self.profile_buttons = {}
        for index in range(1, 6):
            pid = str(index)
            button = QPushButton(f"Profile {index}", self.profileFrame)
            button.setObjectName(f"btn_profile{index}")
            button.setFixedSize(110, 35)
            button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            button.setProperty("navRole", "odd" if index % 2 == 1 else "even")
            setattr(self, f"btn_profile{index}", button)
            self.profile_buttons[pid] = button
            nav_layout.addWidget(button)

        self.btn_setting = QPushButton("Settings", self.profileFrame)
        self.btn_setting.setObjectName("btn_setting")
        self.btn_setting.setFixedSize(110, 35)
        self.btn_setting.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_setting.setProperty("navRole", "settings")
        nav_layout.addWidget(self.btn_setting)

        parent_layout.addWidget(self.profileFrame)

    def _build_shared_profile_page(self):
        self.pageProfile = QWidget()
        self.pageProfile.setObjectName("pageProfile")

        page_layout = QVBoxLayout(self.pageProfile)
        page_layout.setSpacing(6)
        page_layout.setContentsMargins(0, 0, 0, 10)

        title_row = QHBoxLayout()
        title_row.addStretch(1)
        self.profileTitleLabel = QLabel("Custom Title #1", self.pageProfile)
        self.profileTitleLabel.setObjectName("profileTitleLabel")
        self.profileTitleLabel.setProperty("pageTitle", True)
        self.profileTitleLabel.setMinimumSize(260, 28)
        self.profileTitleLabel.setMaximumSize(400, 30)
        self.profileTitleLabel.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_row.addWidget(self.profileTitleLabel)
        title_row.addStretch(1)
        page_layout.addLayout(title_row)

        slots_row = QHBoxLayout()
        slots_row.setContentsMargins(8, 0, 8, 0)
        slots_row.setSpacing(6)

        slot_font = QFont("Segoe UI", 10, QFont.Weight.Bold)
        self.slot_previews: list[TransparentKeycapPreview] = []
        self.slot_line_edits: list[QLineEdit] = []

        for slot_number in range(1, SLOT_COUNT + 1):
            col_layout = QVBoxLayout()
            col_layout.setContentsMargins(4, 4, 4, 4)
            col_layout.setSpacing(6)
            col_layout.setAlignment(Qt.AlignmentFlag.AlignHCenter)

            preview_box = QFrame(self.pageProfile)
            preview_box.setObjectName(f"slotPreview_{slot_number}")
            preview_box.setProperty("slotPreview", True)
            preview_box.setFixedSize(115, 130)
            preview_layout = QVBoxLayout(preview_box)
            preview_layout.setContentsMargins(0, 0, 0, 0)
            preview_layout.setSpacing(0)

            preview = TransparentKeycapPreview(str(slot_number), preview_box)
            preview.setFixedSize(115, 130)
            preview_layout.addWidget(preview)
            col_layout.addWidget(preview_box, 0, Qt.AlignmentFlag.AlignHCenter)

            line_edit = QLineEdit(self.pageProfile)
            line_edit.setObjectName(f"slotLine_{slot_number}")
            line_edit.setProperty("slotField", True)
            line_edit.setFixedSize(115, 30)
            line_edit.setFont(slot_font)
            line_edit.setReadOnly(True)
            col_layout.addWidget(line_edit, 0, Qt.AlignmentFlag.AlignHCenter)

            self.slot_previews.append(preview)
            self.slot_line_edits.append(line_edit)
            slots_row.addLayout(col_layout)

        page_layout.addLayout(slots_row)

        self.btn_saveload = QPushButton("Save and Load", self.pageProfile)
        self.btn_saveload.setObjectName("btn_saveload")
        self.btn_saveload.setProperty("saveRole", True)
        self.btn_saveload.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        page_layout.addWidget(self.btn_saveload, 0, Qt.AlignmentFlag.AlignHCenter)

        self.editActionsButton = QPushButton("Edit Rotary Actions…", self.pageProfile)
        self.editActionsButton.setObjectName("editActionsButton")
        self.editActionsButton.setProperty("actionRole", True)
        self.editActionsButton.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.editActionsButton.setToolTip("Customize both rotary encoders for this profile")
        page_layout.addWidget(self.editActionsButton, 0, Qt.AlignmentFlag.AlignHCenter)

    def _build_settings_page(self):
        self.pageSettings = QWidget()
        self.pageSettings.setObjectName("pageSettings")

        page_layout = QVBoxLayout(self.pageSettings)
        page_layout.setSpacing(6)
        page_layout.setContentsMargins(16, 0, 16, 10)

        title_row = QHBoxLayout()
        title_row.addStretch(1)
        self.titlepage6 = QLabel("All Settings", self.pageSettings)
        self.titlepage6.setObjectName("titlepage6")
        self.titlepage6.setProperty("pageTitle", True)
        self.titlepage6.setMinimumSize(260, 28)
        self.titlepage6.setMaximumSize(400, 30)
        self.titlepage6.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_row.addWidget(self.titlepage6)
        title_row.addStretch(1)
        page_layout.addLayout(title_row)

        columns = QHBoxLayout()
        columns.setSpacing(18)

        left_col = QVBoxLayout()
        left_col.setSpacing(6)
        self.profile_name_inputs: list[QLineEdit] = []
        self.profile_app_inputs: list[QLineEdit] = []
        for idx in range(1, 6):
            row = QHBoxLayout()
            row.setSpacing(6)
            badge = QLabel(f"Profile Name {idx}", self.pageSettings)
            badge.setProperty("settingsBadge", True)
            badge.setFixedSize(116, 30)
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            row.addWidget(badge)

            edit = QLineEdit(self.pageSettings)
            edit.setObjectName(f"customName{idx}")
            edit.setProperty("settingsField", True)
            edit.setFixedSize(130, 30)
            edit.setMaxLength(40)
            setattr(self, f"customName{idx}", edit)
            self.profile_name_inputs.append(edit)
            row.addWidget(edit)

            apps = QLineEdit(self.pageSettings)
            apps.setObjectName(f"profileApps{idx}")
            apps.setProperty("settingsField", True)
            apps.setFixedSize(130, 30)
            apps.setPlaceholderText("Programs (auto)")
            apps.setToolTip(
                "Switch to this profile when one of these programs is active.\n"
                "Separate names with commas, for example: photoshop, figma"
            )
            self.profile_app_inputs.append(apps)
            row.addWidget(apps)
            left_col.addLayout(row)

        columns.addLayout(left_col)

        right_col = QVBoxLayout()
        right_col.setSpacing(8)

        com_row = QHBoxLayout()
        com_row.setSpacing(6)
        com_badge = QLabel("Input COM (Optional)", self.pageSettings)
        com_badge.setProperty("settingsBadge", True)
        com_badge.setFixedSize(160, 30)
        com_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        com_row.addWidget(com_badge)

        self.inputCOM = QLineEdit(self.pageSettings)
        self.inputCOM.setObjectName("inputCOM")
        self.inputCOM.setProperty("settingsField", True)
        self.inputCOM.setFixedSize(190, 30)
        self.inputCOM.setPlaceholderText("e.g. COM6")
        self.inputCOM.setToolTip("Used when Auto Detect is off.")
        com_row.addWidget(self.inputCOM)
        right_col.addLayout(com_row)

        autostart_row = QHBoxLayout()
        autostart_row.setSpacing(6)
        self.cbAutostartup = QCheckBox(self.pageSettings)
        self.cbAutostartup.setObjectName("cbAutostartup")
        self.cbAutostartup.setFixedSize(25, 25)
        autostart_row.addWidget(self.cbAutostartup)
        autostart_label = QLabel("Auto Start Up KeyBloom (Recommended)", self.pageSettings)
        autostart_label.setProperty("toggleBadge", True)
        autostart_label.setFixedHeight(30)
        autostart_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        autostart_row.addWidget(autostart_label, 1)
        right_col.addLayout(autostart_row)

        autodetect_row = QHBoxLayout()
        autodetect_row.setSpacing(6)
        self.cbAutodetect = QCheckBox(self.pageSettings)
        self.cbAutodetect.setObjectName("cbAutodetect")
        self.cbAutodetect.setFixedSize(25, 25)
        autodetect_row.addWidget(self.cbAutodetect)
        autodetect_label = QLabel("Auto Detect KeyBloom (Recommended)", self.pageSettings)
        autodetect_label.setProperty("toggleBadge", True)
        autodetect_label.setFixedHeight(30)
        autodetect_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        autodetect_row.addWidget(autodetect_label, 1)
        right_col.addLayout(autodetect_row)

        autoprofile_row = QHBoxLayout()
        autoprofile_row.setSpacing(6)
        self.cbAutoProfile = QCheckBox(self.pageSettings)
        self.cbAutoProfile.setObjectName("cbAutoProfile")
        self.cbAutoProfile.setFixedSize(25, 25)
        autoprofile_row.addWidget(self.cbAutoProfile)
        autoprofile_label = QLabel("Auto Switch Profile by Program", self.pageSettings)
        autoprofile_label.setProperty("toggleBadge", True)
        autoprofile_label.setFixedHeight(30)
        autoprofile_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        autoprofile_label.setToolTip("Other programs keep the current profile.")
        autoprofile_row.addWidget(autoprofile_label, 1)
        right_col.addLayout(autoprofile_row)

        self.btn_savesettings = QPushButton("Save Settings", self.pageSettings)
        self.btn_savesettings.setObjectName("btn_savesettings")
        self.btn_savesettings.setProperty("saveRole", True)
        self.btn_savesettings.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        right_col.addWidget(self.btn_savesettings)
        right_col.addStretch(1)

        columns.addLayout(right_col)
        page_layout.addLayout(columns)

        self.connectionButton = QPushButton("USB / Bluetooth Connection…", self.pageSettings)
        self.connectionButton.setObjectName("connectionButton")
        self.connectionButton.setProperty("actionRole", True)
        self.connectionButton.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.connectionButton.setToolTip("Manage USB, Bluetooth devices, and power settings")
        page_layout.addWidget(self.connectionButton, 0, Qt.AlignmentFlag.AlignHCenter)

    def _build_bottom_bar(self, parent_layout: QVBoxLayout):
        self.bottomBar = QFrame(self.bgApp)
        self.bottomBar.setObjectName("bottomBar")
        self.bottomBar.setFixedHeight(15)
        self.bottomBar.setFrameShape(QFrame.Shape.NoFrame)

        bottom_layout = QHBoxLayout(self.bottomBar)
        bottom_layout.setSpacing(0)
        bottom_layout.setContentsMargins(9, 0, 20, 3)

        self.creditsLabel = QLabel("By: SKAR - 2026", self.bottomBar)
        self.creditsLabel.setObjectName("creditsLabel")
        bottom_layout.addWidget(self.creditsLabel, 1)

        self.connectionStatus = QPushButton(self.bottomBar)
        self.connectionStatus.setObjectName("connectionStatus")
        self.connectionStatus.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.connectionStatus.setToolTip("Open connection settings")
        bottom_layout.addWidget(self.connectionStatus)

        self.version = QLabel(self.bottomBar)
        self.version.setObjectName("version")
        self.version.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        bottom_layout.addWidget(self.version, 1)

        parent_layout.addWidget(self.bottomBar)

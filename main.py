import gc
import os
import subprocess
import sys
import time
from functools import partial
from importlib import import_module
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QDesktopServices, QFontMetrics, QIcon, QPixmapCache
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QMainWindow,
    QMenu,
    QSystemTrayIcon,
    QWidget,
)

from config.settings_manager import (
    APPLICATION_MODE,
    DEFAULT_PROFILE_TITLES,
    SHORTCUT_MODE,
    apply_profile_mappings,
    asset_path,
    collect_profile_mappings,
    collect_profile_names,
    load_settings,
    save_settings,
    set_autostart,
    settings_path,
)
from connection.manager import ConnectionManager
from input.actions import (
    ACTION_TYPES,
    ACTIVE_APP,
    BUTTON_COUNT,
    GESTURES,
    default_rotary,
    describe_action,
    is_assigned,
    normalize_action,
    parse_event,
)
from input.gestures import ButtonGestures
from input.hid_map import encode_keymap
from input.macro import MacroRunner, parse_macro
from input.shortcut_utils import (
    format_shortcut_display,
    global_event_to_shortcut_text,
    normalize_shortcut,
)
from utils.foreground import foreground_process, parse_app_names
from utils.single_instance import SingleInstance

APP_NAME = "KeyBloom"
APP_VERSION = "2.1.0"
APP_ICON_FILE = "icon.ico"
START_MINIMIZED_ARG = "--start-minimized"
PROFILE_IDS = tuple(str(index) for index in range(1, 6))
PROFILE_LINE_COUNT = 6
SETTINGS_SAVE_DEBOUNCE_MS = 250
SPOTIFY_MODE_SESSION = "session"
SPOTIFY_APP = "spotify.exe"
VOLUME_CACHE_SECONDS = 5.0
VOLUME_MISS_CACHE_SECONDS = 2.0
FOREGROUND_POLL_MS = 1000
CAPTURE_WINDOW_MS = 5000

SHORTCUT_PRESETS = [
    ("Alt+Tab", "Alt+Tab"),
    ("Win+Left", "Win+Left"),
    ("Win+Right", "Win+Right"),
    ("Win+Up", "Win+Up"),
    ("Win+Down", "Win+Down"),
    ("Ctrl+Win+Left", "Ctrl+Win+Left"),
    ("Ctrl+Win+Right", "Ctrl+Win+Right"),
]


def app_icon() -> QIcon:
    icon_path = asset_path(APP_ICON_FILE)
    if icon_path.is_file():
        return QIcon(str(icon_path))
    fallback = asset_path("images/icon_minimize.png")
    if fallback.is_file():
        return QIcon(str(fallback))
    return QIcon()


def _default_profile_slots():
    return {
        pid: [
            {
                "slot_label": str(line_number),
                "mode": SHORTCUT_MODE,
                "stored_value": "",
                "label": "",
                "step": 3,
            }
            for line_number in range(1, PROFILE_LINE_COUNT + 1)
        ]
        for pid in PROFILE_IDS
    }


def _show_connection_toast(tray, transport: str, device: str, kind: str):
    connection = "Bluetooth" if transport == "BLE" else "USB"
    if kind == "reconnect":
        title = f"{APP_NAME} — Reconnected"
        message = f"Successfully reconnected via {connection} to {device}."
    elif kind == "auto":
        title = f"{APP_NAME} — Connected"
        message = f"Automatically connected via {connection} to {device}."
    else:
        title = f"{APP_NAME} — Connected"
        message = f"Successfully connected via {connection} to {device}."
    tray.showMessage(title, message, QSystemTrayIcon.Information, 3000)


def _show_disconnection_toast(tray, transport: str, device: str, reason: str):
    connection = "Bluetooth" if transport == "BLE" else "USB"
    if reason == "sleep":
        title = f"{APP_NAME} — Sleeping"
        message = (
            f"{connection} device {device} entered deep sleep. "
            "Click encoder 1 to wake."
        )
        icon = QSystemTrayIcon.Information
    elif reason == "manual":
        title = f"{APP_NAME} — Disconnected"
        message = f"Manually disconnected from {connection} ({device})."
        icon = QSystemTrayIcon.Information
    else:
        title = f"{APP_NAME} — Disconnected"
        message = f"Disconnected from {connection} ({device})."
        icon = QSystemTrayIcon.Warning
    tray.showMessage(title, message, icon, 3000)


class _PreviewClickFilter(QObject):
    def __init__(self, callback, parent=None):
        super().__init__(parent)
        self._callback = callback

    def eventFilter(self, obj, event):
        if isinstance(obj, QWidget) and event.type() == QEvent.MouseButtonRelease:
            if event.button() == Qt.LeftButton:
                self._callback(obj)
                return True
        return super().eventFilter(obj, event)


class KeyBloomRuntime(QObject):
    """Lightweight tray-first background controller that runs with zero QWidgets."""

    profile_changed = Signal(str)
    settings_reloaded = Signal()
    input_seen = Signal(int, str)  # index into INPUT_LABELS, event phase
    open_requested = Signal(str)  # macros run off-thread; targets open on the GUI thread

    def __init__(self, parent=None):
        super().__init__(parent)
        self._loading_settings = False
        self._connections_stopped = False
        self._profile_names = list(DEFAULT_PROFILE_TITLES)
        self._autostart = False
        self._serial_settings = {"auto_detect": True, "port": ""}
        self._connection_settings = {}
        self._current_profile_id = "1"
        self._profile_slots = _default_profile_slots()
        self._rotary_mappings = {pid: default_rotary() for pid in PROFILE_IDS}

        self._theme = "system"
        self._auto_profile = False
        self._profile_apps = [""] * len(PROFILE_IDS)
        self._last_foreground = ""

        self._app_volumes = {}  # program -> (volume interfaces, cache expiry)
        self._keyboard = None
        self._pycaw_interfaces = None

        self._window: MainWindow | None = None
        self._connection_dialog = None

        self._settings_save_timer = QTimer(self)
        self._settings_save_timer.setSingleShot(True)
        self._settings_save_timer.timeout.connect(self._save_settings)

        self._gestures = ButtonGestures(self._execute_action, self)
        self._macros = MacroRunner({
            "key": self._send_shortcut,
            "text": self._type_text,
            "open": self.open_requested.emit,
        })
        self.open_requested.connect(self._open_target)
        self._foreground_timer = QTimer(self)
        self._foreground_timer.setInterval(FOREGROUND_POLL_MS)
        self._foreground_timer.timeout.connect(self._check_foreground)
        QApplication.styleHints().colorSchemeChanged.connect(self._on_color_scheme_changed)

        self._setup_tray()
        self._load_settings()
        self._start_connections()

    def _setup_tray(self):
        self.tray = QSystemTrayIcon(app_icon(), self)
        self.tray.setToolTip(APP_NAME)

        tray_menu = QMenu()
        show_action = QAction("Show", tray_menu)
        connection_action = QAction("Connection…", tray_menu)
        version_action = QAction(f"{APP_NAME} v{APP_VERSION}", tray_menu)
        version_action.setEnabled(False)
        exit_action = QAction("Exit", tray_menu)

        show_action.triggered.connect(self.show_window)
        connection_action.triggered.connect(self.open_connection_dialog)
        exit_action.triggered.connect(QApplication.quit)

        tray_menu.addAction(show_action)
        tray_menu.addAction(connection_action)
        tray_menu.addSeparator()
        tray_menu.addAction(version_action)
        tray_menu.addAction(exit_action)
        self._tray_menu = tray_menu
        self.tray.setContextMenu(tray_menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.Trigger:
            self.show_window()

    def show_window(self):
        if self._window is None:
            self._window = MainWindow(runtime=self)
        self._window.show_normal_from_tray()
        return self._window

    def attach_window(self, window: "MainWindow"):
        self._window = window

    def open_connection_dialog(self):
        if self._connection_dialog is None:
            from connection.dialog import ConnectionDialog

            self.apply_theme()
            dialog = ConnectionDialog(
                self.connections, self._window, collect_profile_names(self._profile_names)
            )
            dialog.setAttribute(Qt.WA_DeleteOnClose, True)
            dialog.destroyed.connect(self._on_connection_dialog_destroyed)
            self._connection_dialog = dialog
        self._connection_dialog.show()
        self._connection_dialog.raise_()
        self._connection_dialog.activateWindow()
        return self._connection_dialog

    def _on_connection_dialog_destroyed(self, *_args):
        self._connection_dialog = None

    def profile_title(self, profile_id: str) -> str:
        index = int(profile_id) - 1
        if 0 <= index < len(self._profile_names):
            name = self._profile_names[index].strip()
            return name or DEFAULT_PROFILE_TITLES[index]
        return DEFAULT_PROFILE_TITLES[0]

    def set_profile_names(self, names: list[str]):
        self._profile_names = [
            (str(name).strip() if idx < len(names) else "") or DEFAULT_PROFILE_TITLES[idx]
            for idx in range(len(PROFILE_IDS))
            for name in (names[idx] if idx < len(names) else "",)
        ]

    def set_theme(self, name: str):
        self._theme = name
        self.apply_theme()

    def apply_theme(self):
        from ui import theme

        theme.apply(QApplication.instance(), self._theme)

    def _on_color_scheme_changed(self, *_args):
        if "ui.theme" in sys.modules:
            self.apply_theme()

    def set_auto_profile(self, enabled: bool, apps: list[str]):
        self._auto_profile = bool(enabled)
        self._profile_apps = [str(text).strip() for text in apps]
        self._last_foreground = ""
        if self._auto_profile and any(self._profile_apps):
            self._foreground_timer.start()
        else:
            self._foreground_timer.stop()

    def _check_foreground(self):
        program = foreground_process()
        # Act once per program change, so a manual profile choice is not undone.
        if not program or program == self._last_foreground:
            return
        self._last_foreground = program
        for pid, text in zip(PROFILE_IDS, self._profile_apps):
            if program in parse_app_names(text):
                self.set_current_profile(pid)
                return

    def set_serial_settings(self, auto_detect: bool, port: str):
        self._serial_settings = {"auto_detect": bool(auto_detect), "port": port.strip()}
        if hasattr(self, "connections"):
            self.connections.worker.commands.put(("serial", dict(self._serial_settings)))

    def set_autostart_enabled(self, enabled: bool):
        self._autostart = bool(enabled)
        self._apply_autostart(self._autostart)

    def _apply_autostart(self, enabled: bool):
        if getattr(sys, "frozen", False):
            app_path = f'"{sys.executable}" {START_MINIMIZED_ARG}'
        else:
            app_path = (
                f'"{sys.executable}" "{os.path.abspath(sys.argv[0])}" {START_MINIMIZED_ARG}'
            )
        set_autostart(enabled, APP_NAME, app_path)

    def set_current_profile(self, profile_id: str):
        if profile_id not in self._profile_slots:
            return
        if self._current_profile_id != profile_id:
            self._current_profile_id = profile_id
            self.profile_changed.emit(profile_id)

    def _load_settings(self):
        data = load_settings(settings_path())
        self._connection_settings = data.get("connection", {}) if data else {}
        self._rotary_mappings = {pid: default_rotary() for pid in PROFILE_IDS}
        self._profile_slots = _default_profile_slots()
        self._current_profile_id = "1"

        if not data:
            self._profile_names = list(DEFAULT_PROFILE_TITLES)
            self._autostart = False
            self._serial_settings = {"auto_detect": True, "port": ""}
            self._theme = "system"
            self.set_auto_profile(False, [""] * len(PROFILE_IDS))
            self.settings_reloaded.emit()
            return

        self._loading_settings = True
        try:
            rotary = data.get("rotary_profiles", {})
            for pid in PROFILE_IDS:
                entries = rotary.get(pid)
                if isinstance(entries, list) and len(entries) == PROFILE_LINE_COUNT:
                    self._rotary_mappings[pid] = [normalize_action(a) for a in entries]

            raw_names = data.get("profile_names", [])
            self._profile_names = [
                (str(raw_names[idx]).strip() if idx < len(raw_names) else "")
                or DEFAULT_PROFILE_TITLES[idx]
                for idx in range(len(PROFILE_IDS))
            ]
            self._autostart = bool(data.get("autostart", False))
            serial_settings = data.get("serial", {})
            self._serial_settings = {
                "auto_detect": bool(serial_settings.get("auto_detect", True)),
                "port": str(serial_settings.get("port", "")).strip(),
            }
            apply_profile_mappings(self._profile_slots, data.get("profiles", {}))
            self._theme = str(data.get("theme", "system"))
            auto_profile = data.get("auto_profile", {})
            apps = [str(text) for text in auto_profile.get("apps", [])][:len(PROFILE_IDS)]
            self.set_auto_profile(
                auto_profile.get("enabled", False), apps + [""] * (len(PROFILE_IDS) - len(apps))
            )
            self._apply_autostart(self._autostart)
        finally:
            self._loading_settings = False

        self.settings_reloaded.emit()

    def _save_settings(self):
        self._settings_save_timer.stop()
        if self._loading_settings:
            return
        names = collect_profile_names(self._profile_names)
        settings_data = {
            "profile_names": names,
            "autostart": self._autostart,
            "active_profile": "1",
            "serial": dict(self._serial_settings),
            "connection": (
                dict(self.connections.settings)
                if hasattr(self, "connections")
                else dict(self._connection_settings)
            ),
            "spotify": {"mode": SPOTIFY_MODE_SESSION},
            "profiles": collect_profile_mappings(self._profile_slots),
            "rotary_profiles": self._rotary_mappings,
            "theme": self._theme,
            "auto_profile": {"enabled": self._auto_profile, "apps": list(self._profile_apps)},
        }
        try:
            save_settings(settings_path(), settings_data)
        except OSError as error:
            self.tray.showMessage(
                f"{APP_NAME} — Settings not saved", str(error), QSystemTrayIcon.Warning, 5000
            )
        self._sync_keymap()

    def _sync_keymap(self):
        """Keep the device's standalone keyboard mapping equal to the chosen profile."""
        if not hasattr(self, "connections"):
            return
        pid = self.connections.settings["hid_profile"]
        buttons = collect_profile_mappings(self._profile_slots)[pid]
        self.connections.set_keymap(encode_keymap([*buttons, *self._rotary_mappings[pid]]))

    def _schedule_save_settings(self):
        if self._loading_settings:
            return
        self._settings_save_timer.start(SETTINGS_SAVE_DEBOUNCE_MS)

    def _start_connections(self):
        self.connections = ConnectionManager(
            self._connection_settings, dict(self._serial_settings), self
        )
        self.connections.event.connect(self._handle_device_event)
        self.connections.changed.connect(self._save_settings)
        self.connections.connected.connect(self._show_connection_notification)
        self.connections.disconnected.connect(self._show_disconnection_notification)
        self.connections.status.connect(
            lambda text: self.tray.setToolTip(f"{APP_NAME}: {text}"[:127])
        )
        self._sync_keymap()
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._stop_connections)
        self.connections.worker.start()

    def _stop_connections(self):
        if self._connections_stopped:
            return
        self._connections_stopped = True
        self._settings_save_timer.stop()
        self._foreground_timer.stop()
        self._gestures.reset()
        self._macros.stop()
        if hasattr(self, "connections"):
            self.connections.stop()
        self._save_settings()
        if hasattr(self, "tray"):
            self.tray.hide()

    def _show_connection_notification(self, transport, device, kind):
        self._gestures.reset()
        _show_connection_toast(self.tray, transport, device, kind)

    def _show_disconnection_notification(self, transport, device, reason):
        self._gestures.reset()
        _show_disconnection_toast(self.tray, transport, device, reason)

    def _handle_device_event(self, event_text: str, host=None):
        parsed = parse_event(event_text)
        if parsed is None:
            return
        index, phase = parsed
        self.input_seen.emit(index, phase)
        if phase == "up":
            self._gestures.up(index)
        elif phase == "down":
            self._gestures.down(index, self._input_action(index))
        else:
            self._execute_action(self._input_action(index), host=host)

    def _input_action(self, index: int) -> dict:
        if index >= BUTTON_COUNT:
            return self._rotary_mappings[self._current_profile_id][index - BUTTON_COUNT]
        slot = self._profile_slots[self._current_profile_id][index]
        return {**slot, "value": slot.get("stored_value", "")}

    def _execute_action(self, action, host=None):
        target = host if host is not None else self
        action = normalize_action(action)
        mode, value = action["mode"], action["value"]
        if mode == "none" or not value:
            return
        if mode == APPLICATION_MODE:
            target._launch_application(value.strip())
        elif mode == "url":
            QDesktopServices.openUrl(QUrl.fromUserInput(value.strip()))
        elif mode == "text":
            self._type_text(value)
        elif mode == "macro":
            try:
                self._macros.run(parse_macro(value))
            except ValueError as error:
                print(f"[MACRO] {error}")
        elif mode == "app_volume":
            self._control_app_volume(action)
        elif mode == "profile":
            pid = (
                str(int(self._current_profile_id) % len(PROFILE_IDS) + 1)
                if value == "next"
                else value
            )
            self.set_current_profile(pid)
        elif mode == "audio" and value in ("spotify_up", "spotify_down"):
            target._adjust_spotify_volume(
                action["step"] / 100 * (1 if value == "spotify_up" else -1)
            )
        elif mode in ("media", "audio"):
            target._send_media_key(value)
        elif mode == SHORTCUT_MODE:
            target._send_shortcut(value)

    def _type_text(self, text: str):
        keyboard_module = self._get_keyboard_module()
        if keyboard_module is None:
            return
        try:
            keyboard_module.write(text)
        except Exception as error:
            print(f"[TEXT] Unable to type text: {error}")

    def _open_target(self, target: str):
        if "://" in target:
            QDesktopServices.openUrl(QUrl(target))
        else:
            self._launch_application(target)

    def _launch_application(self, target_path: str):
        if not target_path:
            return
        try:
            os.startfile(target_path)
        except AttributeError:
            subprocess.Popen([target_path])
        except OSError as error:
            print(f"[APP] Failed to open {target_path}: {error}")

    def _send_shortcut(self, shortcut_text: str):
        normalized = normalize_shortcut(shortcut_text)
        if not normalized:
            return
        keyboard_module = self._get_keyboard_module()
        if keyboard_module is None:
            return
        try:
            keyboard_module.press_and_release(normalized)
        except ValueError as error:
            print(f"[SHORTCUT] Invalid shortcut '{shortcut_text}': {error}")

    def _send_media_key(self, key_name: str):
        keyboard_module = self._get_keyboard_module()
        if keyboard_module is None:
            return
        try:
            keyboard_module.send(normalize_shortcut(key_name))
        except ValueError as error:
            print(f"[SHORTCUT] Invalid media key '{key_name}': {error}")

    def _adjust_spotify_volume(self, delta: float):
        self._change_app_volume(SPOTIFY_APP, delta)

    def _control_app_volume(self, action: dict):
        app = action["app"]
        if app == ACTIVE_APP:
            program = foreground_process()
        else:
            program = next(iter(parse_app_names(app)), "")
        if not program:
            return
        if action["value"] == "mute":
            self._change_app_volume(program, None)
        else:
            sign = 1 if action["value"] == "up" else -1
            self._change_app_volume(program, sign * action["step"] / 100)

    def _change_app_volume(self, program: str, delta: float | None):
        """Shift a program's volume by delta, or toggle its mute when delta is None."""
        volumes = self._get_app_volumes(program)
        try:
            if not volumes:
                return
            if delta is None:
                muted = not volumes[0].GetMute()
                for volume in volumes:
                    volume.SetMute(muted, None)
                return
            level = min(max(volumes[0].GetMasterVolume() + delta, 0.0), 1.0)
            for volume in volumes:
                volume.SetMasterVolume(level, None)
        except Exception:
            self._app_volumes.pop(program, None)

    def _get_app_volumes(self, program: str) -> list:
        now = time.monotonic()
        cached = self._app_volumes.get(program)
        if cached is not None and now < cached[1]:
            return cached[0]

        pycaw_interfaces = self._get_pycaw_interfaces()
        if pycaw_interfaces is None:
            return []
        audio_utilities, simple_audio_volume = pycaw_interfaces
        volumes = []
        try:
            for session in audio_utilities.GetAllSessions():
                try:
                    if session.Process and session.Process.name().lower() == program:
                        volumes.append(session._ctl.QueryInterface(simple_audio_volume))
                except Exception:
                    continue  # The program closed, or its name is not readable.
        except Exception as error:
            print(f"[AUDIO] Unable to list audio sessions: {error}")

        lifetime = VOLUME_CACHE_SECONDS if volumes else VOLUME_MISS_CACHE_SECONDS
        self._app_volumes[program] = (volumes, now + lifetime)
        return volumes

    def _get_keyboard_module(self):
        if self._keyboard is None:
            try:
                self._keyboard = import_module("keyboard")
            except ImportError as error:
                print(f"[SHORTCUT] Keyboard module unavailable: {error}")
                return None
        return self._keyboard

    def _get_pycaw_interfaces(self):
        if self._pycaw_interfaces is None:
            try:
                pycaw_module = import_module("pycaw.pycaw")
            except ImportError as error:
                print(f"[AUDIO] Pycaw module unavailable: {error}")
                return None
            self._pycaw_interfaces = (
                pycaw_module.AudioUtilities,
                pycaw_module.ISimpleAudioVolume,
            )
        return self._pycaw_interfaces


class MainWindow(QMainWindow):
    global_shortcut_captured = Signal(str)

    def __init__(self, start_minimized: bool = False, runtime: KeyBloomRuntime | None = None):
        super().__init__()
        from input.key_capture import KeyCaptureFilter
        from ui.preview_button import APP_MODE, KEYBOARD_MODE, UNSET_MODE
        from ui.ui_functions import UIFunctions
        from ui.ui_keybloom import Ui_MainWindow
        from utils.date_utils import Date

        self._preview_modes = (UNSET_MODE, APP_MODE, KEYBOARD_MODE)
        self._start_minimized = start_minimized
        if self._start_minimized:
            self.setAttribute(Qt.WA_DontShowOnScreen, True)

        self.runtime = runtime if runtime is not None else KeyBloomRuntime()
        self.runtime.attach_window(self)
        self.tray = self.runtime.tray
        self.connections = self.runtime.connections

        self.runtime.apply_theme()
        self.ui = Ui_MainWindow()
        self.ui.setupUi(self)
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(app_icon())
        self.ui.version.setText(f"v{APP_VERSION}")

        self._syncing_ui = False
        self._date_helper = Date()
        self._key_filter = KeyCaptureFilter(self)
        self._preview_filter = _PreviewClickFilter(self._on_preview_clicked, self)
        self._active_capture_index: int | None = None
        self._keyboard_capture_hook = None
        self._slot_fit_cache: dict[int, tuple[str, int, float]] = {}

        self._shortcut_capture_timer = QTimer(self)
        self._shortcut_capture_timer.setSingleShot(True)
        self._shortcut_capture_timer.timeout.connect(self._stop_shortcut_capture)

        self.clock_timer = QTimer(self)
        self.clock_timer.setSingleShot(True)
        self.clock_timer.timeout.connect(self._update_clock)

        self.global_shortcut_captured.connect(self._apply_global_shortcut_capture)

        UIFunctions.set_borderless(self)
        UIFunctions.enable_drag(self, self.ui.titleFrame)

        self._setup_slot_widgets()
        self._connect_signals()
        self._sync_from_runtime()
        self._show_profile_page(self.runtime._current_profile_id)
        self._update_clock()

        if self._start_minimized:
            self.start_in_tray()

    @property
    def _profile_slots(self):
        return self.runtime._profile_slots

    @property
    def _rotary_mappings(self):
        return self.runtime._rotary_mappings

    @property
    def _current_profile_id(self):
        return self.runtime._current_profile_id

    @_current_profile_id.setter
    def _current_profile_id(self, value: str):
        self.runtime.set_current_profile(value)

    @property
    def _keyboard(self):
        return self.runtime._keyboard

    @_keyboard.setter
    def _keyboard(self, value):
        self.runtime._keyboard = value

    def _setup_slot_widgets(self):
        for idx, (line, preview) in enumerate(
            zip(self.ui.slot_line_edits, self.ui.slot_previews)
        ):
            line.setProperty("capture_shortcut", False)
            line.installEventFilter(self._key_filter)
            line.textChanged.connect(partial(self._on_slot_text_changed, idx))
            preview.installEventFilter(self._preview_filter)

    def _connect_signals(self):
        self.ui.minimizeAppBtn.clicked.connect(self.minimize_to_tray)
        self.ui.closeAppBtn.clicked.connect(QApplication.quit)
        self.ui.btn_setting.clicked.connect(self._show_settings_page)
        for number, preview in enumerate(self.ui.rotary_previews):
            preview.clicked.connect(partial(self._edit_rotary, number))
        self.ui.connectionButton.clicked.connect(self.open_connection_dialog)
        self.ui.connectionStatus.clicked.connect(self.open_connection_dialog)
        self.ui.themeChoice.currentIndexChanged.connect(self._on_theme_changed)
        self.ui.cbAutoProfile.toggled.connect(self._on_auto_profile_changed)
        for line_edit in self.ui.profile_app_inputs:
            line_edit.textChanged.connect(self._on_auto_profile_changed)
        self.ui.cbAutostartup.toggled.connect(self._on_autostart_toggled)
        self.ui.cbAutodetect.toggled.connect(self._on_serial_settings_changed)
        self.ui.inputCOM.textChanged.connect(self._on_serial_settings_changed)

        for profile_id, button in self.ui.profile_buttons.items():
            button.clicked.connect(partial(self._show_profile_page, profile_id))

        for line_edit in self.ui.profile_name_inputs:
            line_edit.textChanged.connect(self._on_profile_name_changed)

        self.runtime.profile_changed.connect(self._on_runtime_profile_changed)
        self.runtime.settings_reloaded.connect(self._sync_from_runtime)
        self.runtime.input_seen.connect(self._show_input)
        self.connections.status.connect(self._show_connection_status)
        self.connections.disconnected.connect(self._release_inputs)

    def _sync_from_runtime(self):
        self._syncing_ui = True
        try:
            for line_edit, name in zip(
                self.ui.profile_name_inputs, self.runtime._profile_names
            ):
                if line_edit.text() != name:
                    line_edit.setText(name)
            for line_edit, apps in zip(
                self.ui.profile_app_inputs, self.runtime._profile_apps
            ):
                line_edit.setText(apps)
            self.ui.cbAutoProfile.setChecked(self.runtime._auto_profile)
            self.ui.themeChoice.setCurrentIndex(
                max(0, self.ui.themeChoice.findData(self.runtime._theme))
            )
            self.runtime.apply_theme()
            self._show_connection_status(self.connections.last_status)
            self.ui.cbAutostartup.setChecked(self.runtime._autostart)
            self.ui.cbAutodetect.setChecked(
                bool(self.runtime._serial_settings.get("auto_detect", True))
            )
            self.ui.inputCOM.setText(self.runtime._serial_settings.get("port", ""))
            self._apply_settings_ui_state()
            self._bind_active_profile(self.runtime._current_profile_id)
        finally:
            self._syncing_ui = False

    def _apply_settings_ui_state(self):
        self.ui.inputCOM.setEnabled(not self.ui.cbAutodetect.isChecked())

    def _on_profile_name_changed(self, *_args):
        if self._syncing_ui:
            return
        self.runtime.set_profile_names(
            [edit.text() for edit in self.ui.profile_name_inputs]
        )
        self._refresh_navigation()
        self.runtime._schedule_save_settings()

    def _on_theme_changed(self, *_args):
        if self._syncing_ui:
            return
        self.runtime.set_theme(self.ui.themeChoice.currentData())
        self.runtime._schedule_save_settings()

    def _on_auto_profile_changed(self, *_args):
        if self._syncing_ui:
            return
        self.runtime.set_auto_profile(
            self.ui.cbAutoProfile.isChecked(),
            [edit.text() for edit in self.ui.profile_app_inputs],
        )
        self.runtime._schedule_save_settings()

    def _show_connection_status(self, text: str):
        button = self.ui.connectionStatus
        button.setText(f"● {text}")
        connected = self.connections.is_connected
        if button.property("connected") != connected:
            button.setProperty("connected", connected)
            button.style().unpolish(button)
            button.style().polish(button)

    def _show_input(self, index: int, phase: str):
        """Mirror the physical control on screen."""
        if index < BUTTON_COUNT:
            preview = self.ui.slot_previews[index]
            if phase == "pressed":
                preview.flash()
            else:
                preview.set_held(phase == "down")
            return
        number, row = divmod(index - BUTTON_COUNT, 3)
        rotary = self.ui.rotary_previews[number]
        if phase == "turn":
            rotary.turn(row == 1)
        elif phase == "pressed":
            rotary.flash()
        else:
            rotary.set_pressed(phase == "down")

    def _release_inputs(self, *_args):
        for preview in self.ui.slot_previews:
            preview.set_held(False)
        for rotary in self.ui.rotary_previews:
            rotary.set_pressed(False)

    def _refresh_navigation(self):
        on_settings = self.ui.stackedWidget.currentWidget() is self.ui.pageSettings
        self.ui.btn_setting.setChecked(on_settings)
        for pid, button in self.ui.profile_buttons.items():
            title = self.runtime.profile_title(pid)
            text = button.fontMetrics().elidedText(title, Qt.ElideRight, button.width() - 20)
            button.setText(text.replace("&", "&&"))
            button.setToolTip(title)
            button.setChecked(pid == self._current_profile_id and not on_settings)
        self.ui.profileTitleLabel.setText(self.runtime.profile_title(self._current_profile_id))

    def _on_autostart_toggled(self, checked: bool):
        if self._syncing_ui:
            return
        self.runtime.set_autostart_enabled(checked)
        self.runtime._schedule_save_settings()

    def _on_serial_settings_changed(self, *_args):
        self._apply_settings_ui_state()
        if self._syncing_ui:
            return
        self.runtime.set_serial_settings(
            self.ui.cbAutodetect.isChecked(), self.ui.inputCOM.text()
        )
        self.runtime._schedule_save_settings()

    def _on_runtime_profile_changed(self, profile_id: str):
        # A capture belongs to the profile it started in.
        self._stop_shortcut_capture()
        self._bind_active_profile(profile_id)

    def _show_profile_page(self, profile_id: str):
        self._stop_shortcut_capture()
        if self.runtime._current_profile_id != profile_id:
            self.runtime._current_profile_id = profile_id
        self.ui.stackedWidget.setCurrentWidget(self.ui.pageProfile)
        self._bind_active_profile(profile_id)

    def _show_settings_page(self):
        self._stop_shortcut_capture()
        self.ui.stackedWidget.setCurrentWidget(self.ui.pageSettings)
        self._refresh_navigation()

    def _bind_active_profile(self, profile_id: str):
        self._refresh_navigation()
        names = self.runtime._profile_names
        rotary = self.runtime._rotary_mappings[profile_id]
        labels = [describe_action(normalize_action(action), names) for action in rotary]
        for number, preview in enumerate(self.ui.rotary_previews):
            preview.set_labels(labels[number * 3:number * 3 + 3])
        slots = self.runtime._profile_slots.get(profile_id, [])
        self._syncing_ui = True
        try:
            for idx, slot in enumerate(slots):
                self._apply_slot_ui(idx, slot)
        finally:
            self._syncing_ui = False

    def _active_slot(self, slot_index: int) -> dict:
        return self.runtime._profile_slots[self._current_profile_id][slot_index]

    def _apply_slot_ui(self, slot_index: int, slot: dict):
        unset_mode, app_mode, keyboard_mode = self._preview_modes
        capturing = self._active_capture_index == slot_index
        if capturing and slot.get("mode", SHORTCUT_MODE) != SHORTCUT_MODE:
            # Show an empty field while recording; the real slot changes only on input.
            slot = {}
        action = normalize_action({**slot, "value": slot.get("stored_value", "")})
        line = self.ui.slot_line_edits[slot_index]
        preview = self.ui.slot_previews[slot_index]

        if capturing:
            text = format_shortcut_display(action["value"]) if action["value"] else ""
            tooltip = "Recording for 5 seconds. Press the shortcut now."
        else:
            text = describe_action(action, self.runtime._profile_names)
            details = [f"{ACTION_TYPES[action['mode']]}: {action['value']}"] if text else []
            for gesture, title in GESTURES.items():
                if gesture in action:
                    summary = describe_action(action[gesture], self.runtime._profile_names)
                    details.append(f"{title}: {summary}")
            tooltip = "\n".join([*details, "Click the key to edit."])

        line.setProperty("capture_shortcut", capturing)
        line.setPlaceholderText("Press a shortcut…" if capturing else "Not set")
        line.setToolTip(tooltip)
        preview.setToolTip(tooltip)
        self._set_line_text_silently(line, text)
        if not is_assigned(action):
            preview.set_mode(unset_mode)
        else:
            preview.set_mode(app_mode if action["mode"] == APPLICATION_MODE else keyboard_mode)
        self._fit_line_edit_text(slot_index)

    @staticmethod
    def _set_line_text_silently(line, text: str):
        if line.text() == text:
            return
        line.blockSignals(True)
        try:
            line.setText(text)
        finally:
            line.blockSignals(False)

    def _fit_line_edit_text(self, slot_index: int):
        line = self.ui.slot_line_edits[slot_index]
        text = line.text().strip()
        base_size = 10.0
        min_size = 5.0
        available_width = max(20, line.width() - 10)

        cached = self._slot_fit_cache.get(slot_index)
        if cached is not None and cached[0] == text and cached[1] == available_width:
            return

        previous_size = cached[2] if cached is not None else None
        if not text:
            size = base_size
        else:
            size = base_size
            font = line.font()
            font.setPointSizeF(size)
            metrics = QFontMetrics(font)
            while size > min_size and metrics.horizontalAdvance(text) > available_width:
                size -= 0.5
                font.setPointSizeF(size)
                metrics = QFontMetrics(font)

        self._slot_fit_cache[slot_index] = (text, available_width, size)
        if previous_size != size:
            font = line.font()
            font.setPointSizeF(size)
            line.setFont(font)

    def _on_preview_clicked(self, preview_widget):
        try:
            slot_index = self.ui.slot_previews.index(preview_widget)
        except ValueError:
            return
        self._show_slot_menu(slot_index)

    def _show_slot_menu(self, slot_index: int):
        menu = QMenu(self)
        edit_action = menu.addAction("Edit action…")
        keyboard_action = menu.addAction("Record keyboard shortcut")
        app_action = menu.addAction("Choose application…")
        preset_menu = menu.addMenu("Shortcut presets")
        preset_actions = {
            preset_menu.addAction(label): value for label, value in SHORTCUT_PRESETS
        }
        menu.addSeparator()
        clear_action = menu.addAction("Clear")

        preview = self.ui.slot_previews[slot_index]
        chosen_action = menu.exec(preview.mapToGlobal(preview.rect().center()))
        if chosen_action is edit_action:
            self._edit_actions(self._current_profile_id, slot_index, rotary_only=False)
        elif chosen_action is keyboard_action:
            self._start_shortcut_capture(slot_index)
        elif chosen_action is app_action:
            self._browse_application(slot_index)
        elif chosen_action in preset_actions:
            self._apply_shortcut_preset(slot_index, preset_actions[chosen_action])
        elif chosen_action is clear_action:
            self._clear_slot(slot_index)

    @staticmethod
    def _assign_slot(slot: dict, mode: str, value: str):
        if slot.get("mode", SHORTCUT_MODE) != mode:
            slot["label"] = ""
        slot["mode"] = mode
        slot["stored_value"] = value

    def _clear_slot(self, slot_index: int):
        if self._active_capture_index == slot_index:
            self._stop_shortcut_capture()
        slot = self._active_slot(slot_index)
        slot["mode"] = SHORTCUT_MODE
        slot["stored_value"] = ""
        slot["label"] = ""
        for gesture in GESTURES:
            slot.pop(gesture, None)
        self._apply_slot_ui(slot_index, slot)
        self.runtime._schedule_save_settings()

    def _browse_application(self, slot_index: int):
        slot = self._active_slot(slot_index)
        current_value = slot.get("stored_value", "").strip()
        start_dir = os.path.dirname(current_value) if os.path.isfile(current_value) else ""
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Choose Application",
            start_dir,
            "Applications (*.exe *.bat *.cmd *.lnk);;All Files (*)",
        )
        if file_path:
            self._assign_slot(slot, APPLICATION_MODE, file_path)
            self._apply_slot_ui(slot_index, slot)
            self.runtime._schedule_save_settings()

    def _apply_shortcut_preset(self, slot_index: int, shortcut_text: str):
        if self._active_capture_index == slot_index:
            self._stop_shortcut_capture()
        slot = self._active_slot(slot_index)
        self._assign_slot(slot, SHORTCUT_MODE, shortcut_text)
        self._apply_slot_ui(slot_index, slot)
        self.runtime._schedule_save_settings()

    def _start_shortcut_capture(self, slot_index: int):
        self._stop_shortcut_capture()
        self._active_capture_index = slot_index
        self._key_filter.reset()
        self._start_global_shortcut_capture()
        self._apply_slot_ui(slot_index, self._active_slot(slot_index))
        line = self.ui.slot_line_edits[slot_index]
        line.setFocus()
        line.selectAll()
        self._shortcut_capture_timer.start(CAPTURE_WINDOW_MS)

    def _stop_shortcut_capture(self):
        if self._active_capture_index is None:
            return
        slot_index = self._active_capture_index
        self._active_capture_index = None
        self._shortcut_capture_timer.stop()
        self._key_filter.reset()
        self._stop_global_shortcut_capture()
        self._apply_slot_ui(slot_index, self._active_slot(slot_index))

    def _start_global_shortcut_capture(self):
        keyboard_module = self.runtime._get_keyboard_module()
        if keyboard_module is None or self._keyboard_capture_hook is not None:
            return
        try:
            self._keyboard_capture_hook = keyboard_module.hook(
                self._on_global_shortcut_event,
                suppress=False,
            )
        except Exception as error:
            print(f"[SHORTCUT] Global capture unavailable: {error}")
            self._keyboard_capture_hook = None

    def _stop_global_shortcut_capture(self):
        keyboard_module = self.runtime._get_keyboard_module()
        if keyboard_module is None or self._keyboard_capture_hook is None:
            self._keyboard_capture_hook = None
            return
        try:
            keyboard_module.unhook(self._keyboard_capture_hook)
        except Exception:
            pass
        self._keyboard_capture_hook = None

    def _on_global_shortcut_event(self, event):
        if self._active_capture_index is None:
            return
        if getattr(event, "event_type", "") != "down":
            return
        shortcut_text = global_event_to_shortcut_text(getattr(event, "name", None))
        if shortcut_text:
            self.global_shortcut_captured.emit(shortcut_text)

    def _apply_global_shortcut_capture(self, shortcut_text: str):
        if self._active_capture_index is None:
            return
        slot_index = self._active_capture_index
        slot = self._active_slot(slot_index)
        self._assign_slot(slot, SHORTCUT_MODE, shortcut_text)
        self._stop_shortcut_capture()
        self.runtime._schedule_save_settings()

    def _on_slot_text_changed(self, slot_index: int, *_args):
        if self._syncing_ui or self.runtime._loading_settings:
            return
        slot = self._active_slot(slot_index)
        if self._active_capture_index == slot_index:
            text = self.ui.slot_line_edits[slot_index].text().strip()
            self._assign_slot(slot, SHORTCUT_MODE, text)
        self._apply_slot_ui(slot_index, slot)
        self.runtime._schedule_save_settings()

    def _edit_rotary(self, number: int, row: int):
        self._edit_actions(self._current_profile_id, number * 3 + row, rotary_only=True)

    def _edit_actions(self, pid: str, selected: int = 0, rotary_only: bool = True):
        from ui.action_editor import ActionEditor

        self._stop_shortcut_capture()
        actions = (
            self.runtime._rotary_mappings[pid]
            if rotary_only
            else collect_profile_mappings(self.runtime._profile_slots)[pid]
        )
        names = collect_profile_names(self.runtime._profile_names)
        editor = ActionEditor(actions, names, self, rotary_only=rotary_only)
        try:
            copy_source = QComboBox(editor)
            copy_source.addItem("Copy mappings from another profile…", None)
            editor.profile_caption.setText(f"Profile {pid} · {names[int(pid) - 1]}")
            for other in PROFILE_IDS:
                if other != pid:
                    copy_source.addItem(f"{other}: {names[int(other) - 1]}", other)

            def copy_profile(index):
                source = copy_source.itemData(index)
                if source:
                    entries = (
                        self.runtime._rotary_mappings[source]
                        if rotary_only
                        else collect_profile_mappings(self.runtime._profile_slots)[source]
                    )
                    editor.set_actions(entries)

            copy_source.activated.connect(copy_profile)
            editor.profile_tools.insertWidget(0, copy_source, 1)
            editor.show_input(selected)
            if editor.exec() != QDialog.Accepted:
                return
            if rotary_only:
                self.runtime._rotary_mappings[pid] = editor.actions
            else:
                apply_profile_mappings(self.runtime._profile_slots, {pid: editor.actions})
            self._refresh_slot_modes()
            self._save_settings()
        finally:
            editor.deleteLater()

    def _refresh_slot_modes(self):
        self._bind_active_profile(self._current_profile_id)

    def _update_clock(self):
        ms_until_next = self._date_helper.update_time(self.ui.clockInfo)
        if self.isVisible():
            self.clock_timer.start(ms_until_next)

    def open_connection_dialog(self):
        return self.runtime.open_connection_dialog()

    def _load_settings(self):
        self.runtime._load_settings()

    def _save_settings(self):
        self.runtime._save_settings()

    def _stop_connections(self):
        self.runtime._stop_connections()

    def _handle_device_event(self, event_text: str):
        self.runtime._handle_device_event(event_text, host=self)

    def _execute_action(self, action):
        self.runtime._execute_action(action, host=self)

    def _launch_application(self, target_path: str):
        self.runtime._launch_application(target_path)

    def _send_shortcut(self, shortcut_text: str):
        self.runtime._send_shortcut(shortcut_text)

    def _send_media_key(self, key_name: str):
        self.runtime._send_media_key(key_name)

    def _adjust_spotify_volume(self, delta: float):
        self.runtime._adjust_spotify_volume(delta)

    def _get_keyboard_module(self):
        return self.runtime._get_keyboard_module()

    def _show_connection_notification(self, transport, device, kind):
        _show_connection_toast(self.tray, transport, device, kind)

    def _show_disconnection_notification(self, transport, device, reason):
        _show_disconnection_toast(self.tray, transport, device, reason)

    def minimize_to_tray(self):
        self._hide_to_tray(show_message=True)

    def start_in_tray(self):
        self.hide()
        self.setAttribute(Qt.WA_DontShowOnScreen, False)

    def _hide_to_tray(self, show_message: bool):
        self.hide()
        if show_message:
            self.tray.showMessage(
                APP_NAME,
                "Application minimized to tray.",
                QSystemTrayIcon.Information,
                2000,
            )

    def show_normal_from_tray(self):
        self.show()
        self.raise_()
        self.activateWindow()

    def hideEvent(self, event):
        self._stop_shortcut_capture()
        self.clock_timer.stop()
        self.ui.contentFrame.release_background()
        QPixmapCache.clear()
        gc.collect()
        super().hideEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        self._update_clock()


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setWindowIcon(app_icon())
    start_minimized = START_MINIMIZED_ARG in sys.argv
    instance = SingleInstance(parent=app)
    if not instance.acquire(notify_existing=not start_minimized):
        sys.exit(0)
    runtime = KeyBloomRuntime(app)
    instance.show_requested.connect(runtime.show_window)
    if not start_minimized:
        runtime.show_window()
    exit_code = app.exec()
    instance.release()
    sys.exit(exit_code)


if __name__ == "__main__":
    main()

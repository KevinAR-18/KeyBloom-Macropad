import json
import os
import shutil
import sys
from pathlib import Path

from input.actions import ACTION_TYPES, GESTURES, normalize_action
from input.shortcut_utils import format_shortcut_display, normalize_shortcut

DEFAULT_PROFILE_TITLES = [
    "Custom Title #1",
    "Custom Title #2",
    "Custom Title #3",
    "Custom Title #4",
    "Custom Title #5",
]
OPTIONAL_FIELDS = ("app", *GESTURES)
SHORTCUT_MODE = "shortcut"
APPLICATION_MODE = "application"
APP_NAME = "KeyBloom"
_PROJECT_ROOT = Path(__file__).resolve().parents[1]


def asset_path(relative_path: str) -> Path:
    """Resolve bundled runtime assets in frozen builds or source checkouts."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / relative_path
    return _PROJECT_ROOT / relative_path


def legacy_app_config_path(filename: str) -> str:
    if getattr(sys, "frozen", False):
        base_dir = os.path.dirname(sys.executable)
    else:
        base_dir = os.path.dirname(os.path.abspath(sys.argv[0]))
    return os.path.join(base_dir, filename)


def app_config_dir() -> str:
    # Roaming AppData is safer for packaged Windows apps because Program Files
    # or other install folders may not be writable.
    roaming_appdata = os.getenv("APPDATA")
    if roaming_appdata:
        return os.path.join(roaming_appdata, APP_NAME)

    local_appdata = os.getenv("LOCALAPPDATA")
    if local_appdata:
        return os.path.join(local_appdata, APP_NAME)

    return os.path.join(os.path.expanduser("~"), f".{APP_NAME.lower()}")


def app_config_path(filename: str) -> str:
    return os.path.join(app_config_dir(), filename)


def settings_path() -> str:
    return app_config_path("settings.json")


def legacy_settings_path() -> str:
    return legacy_app_config_path("settings.json")


def load_settings(path: str):
    # Prefer the AppData file, but still accept a legacy settings file placed
    # next to the script or executable.
    candidate_paths = [path, backup_settings_path(path)]
    legacy_path = legacy_settings_path()
    if legacy_path not in candidate_paths:
        candidate_paths.append(legacy_path)

    for candidate in candidate_paths:
        data = _read_settings(candidate)
        if data is not None:
            return data
    return None


def backup_settings_path(path: str) -> str:
    return f"{path}.bak"


def _read_settings(path: str):
    try:
        with open(path, "r", encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def save_settings(path: str, data: dict):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temp_path = f"{path}.tmp"
    with open(temp_path, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
        file.flush()
        os.fsync(file.fileno())
    # Never replace a good backup with a damaged settings file.
    if _read_settings(path) is not None:
        try:
            shutil.copyfile(path, backup_settings_path(path))
        except OSError as error:
            print(f"[SETTINGS] Backup failed: {error}")
    os.replace(temp_path, path)


def collect_profile_names(profile_inputs, defaults=DEFAULT_PROFILE_TITLES):
    names = []
    for idx, item in enumerate(profile_inputs):
        text = item.text().strip() if hasattr(item, "text") else str(item or "").strip()
        names.append(text if text else defaults[idx])
    return names


def apply_profile_titles(title_labels, names):
    for idx, label in enumerate(title_labels):
        label.setText(names[idx])


def normalize_profile_entry(entry):
    if isinstance(entry, dict):
        mode = entry.get("mode", SHORTCUT_MODE)
        value = str(entry.get("value", ""))
        if mode not in ACTION_TYPES:
            mode = SHORTCUT_MODE
        if mode == SHORTCUT_MODE:
            value = _normalize_loaded_shortcut(value)
        return normalize_action({**entry, "mode": mode, "value": value})

    return normalize_action({"mode": SHORTCUT_MODE, "value": _normalize_loaded_shortcut(str(entry or ""))})


def _normalize_loaded_shortcut(value: str) -> str:
    # Keep application targets and empty values untouched; only normalize
    # shortcut text so legacy/raw values stored in settings become valid
    # tokens understood by the keyboard module.
    if not value:
        return value
    normalized = normalize_shortcut(value)
    return normalized or value


def _format_loaded_display(value: str) -> str:
    if not value:
        return value
    return format_shortcut_display(value)


def _slot_value(slot) -> str:
    mode = slot.get("mode", SHORTCUT_MODE)
    if mode != SHORTCUT_MODE:
        return slot.get("stored_value", "")
    line_edit = slot.get("line_edit")
    if line_edit is not None:
        return line_edit.text().strip()
    return slot.get("stored_value", "").strip()


def collect_profile_mappings(profile_slots):
    mappings = {}
    for profile, slots in profile_slots.items():
        mappings[profile] = [
            {
                "mode": slot.get("mode", SHORTCUT_MODE),
                "label": slot.get("label", ""),
                "step": slot.get("step", 3),
                "value": _slot_value(slot),
                **{key: slot[key] for key in OPTIONAL_FIELDS if key in slot},
            }
            for slot in slots
        ]
    return mappings


def apply_profile_mappings(profile_slots, mappings):
    for profile, slots in profile_slots.items():
        values = mappings.get(profile, [])
        for idx, slot in enumerate(slots):
            if idx < len(values):
                entry = normalize_profile_entry(values[idx])
                slot["mode"] = entry["mode"]
                slot["stored_value"] = entry["value"]
                slot["label"] = entry.get("label", "")
                slot["step"] = entry.get("step", 3)
                for key in OPTIONAL_FIELDS:
                    slot.pop(key, None)
                    if key in entry:
                        slot[key] = entry[key]
                line_edit = slot.get("line_edit")
                if line_edit is not None:
                    display_value = entry["value"]
                    if entry["mode"] == SHORTCUT_MODE:
                        display_value = _format_loaded_display(entry["value"])
                    line_edit.setText(display_value)


def set_autostart(enabled: bool, app_name: str, app_path: str):
    try:
        import winreg
    except ImportError:
        return

    run_key = r"Software\Microsoft\Windows\CurrentVersion\Run"

    try:
        access = winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, run_key, 0, access) as key:
            try:
                current_value, _ = winreg.QueryValueEx(key, app_name)
            except FileNotFoundError:
                current_value = None

            if enabled:
                if current_value != app_path:
                    winreg.SetValueEx(key, app_name, 0, winreg.REG_SZ, app_path)
            elif current_value is not None:
                try:
                    winreg.DeleteValue(key, app_name)
                except FileNotFoundError:
                    pass
    except OSError:
        pass

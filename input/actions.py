"""Action definitions shared by the editor and desktop event dispatcher."""
import re
from pathlib import Path

from input.shortcut_utils import format_shortcut_display, normalize_shortcut

ACTION_TYPES = {
    "none": "None", "shortcut": "Keyboard Shortcut",
    "media": "Media", "audio": "Audio", "app_volume": "App Volume",
    "application": "Open App / File / Folder",
    "url": "Open URL", "text": "Text", "macro": "Multi-step Macro",
    "profile": "Switch Profile",
}
MEDIA = {"Play / Pause": "play/pause media", "Next Track": "next track",
         "Previous Track": "previous track", "Stop": "stop media"}
AUDIO = {"Volume Up": "volume up", "Volume Down": "volume down",
         "Mute": "volume mute", "Spotify Volume Up": "spotify_up",
         "Spotify Volume Down": "spotify_down"}
APP_VOLUME = {"Volume Up": "up", "Volume Down": "down", "Mute / Unmute": "mute"}
ACTIVE_APP = "active"  # app_volume target: whichever program has focus
ROTARY_EVENTS = ("ENC1 LEFT", "ENC1 RIGHT", "ENC1 BUTTON PRESSED",
                 "ENC2 LEFT", "ENC2 RIGHT", "ENC2 BUTTON PRESSED")
INPUT_LABELS = tuple(f"Button {i}" for i in range(1, 7)) + (
    "Rotary 1 — Left", "Rotary 1 — Right", "Rotary 1 — Click",
    "Rotary 2 — Left", "Rotary 2 — Right", "Rotary 2 — Click")
BUTTON_COUNT = 6
TURN_INPUTS = frozenset((6, 7, 9, 10))  # encoder rotation has no press gestures
GESTURES = {"long": "Long press", "double": "Double press"}

_EVENT_RE = re.compile(r"(?:BUTTON\s+([1-6])|ENC([12])\s+BUTTON)\s+(PRESSED|DOWN|UP)")
_TURN_RE = re.compile(r"ENC([12])\s+(LEFT|RIGHT)")
_SINGLE_SHOT_KEYS = frozenset((*MEDIA.values(), "volume mute"))


def parse_event(text):
    """Return (index into INPUT_LABELS, phase), or None for anything else."""
    match = _EVENT_RE.fullmatch(text)
    if match:
        button, encoder, phase = match.groups()
        index = int(button) - 1 if button else 5 + int(encoder) * 3
        return index, phase.lower()
    match = _TURN_RE.fullmatch(text)
    if match:
        return 3 + int(match.group(1)) * 3 + (match.group(2) == "RIGHT"), "turn"
    return None


def default_rotary():
    return [{"mode": mode, "value": value, "label": "", "step": 3} for mode, value in (
        ("audio", "volume down"), ("audio", "volume up"), ("audio", "volume mute"),
        ("audio", "spotify_down"), ("audio", "spotify_up"), ("media", "play/pause media"))]


def normalize_action(entry, gestures=True):
    entry = entry if isinstance(entry, dict) else {"value": str(entry or "")}
    mode = entry.get("mode", "shortcut")
    if mode not in ACTION_TYPES:
        mode = "shortcut"
    try:
        step = max(1, min(100, int(entry.get("step", 3))))
    except (ValueError, TypeError):
        step = 3
    action = {"mode": mode, "value": str(entry.get("value", "")),
              "label": str(entry.get("label", "")), "step": step}
    if mode == "app_volume":
        action["app"] = str(entry.get("app", "")).strip() or ACTIVE_APP
    if gestures:
        for gesture in GESTURES:
            if isinstance(entry.get(gesture), dict):
                nested = normalize_action(entry[gesture], gestures=False)
                if is_assigned(nested):
                    action[gesture] = nested
    return action


def is_assigned(action):
    return action["mode"] != "none" and bool(action["value"].strip())


def repeats_while_held(action):
    mode, value = action["mode"], action["value"]
    if mode == "shortcut":
        return normalize_shortcut(value) not in _SINGLE_SHOT_KEYS
    if mode == "audio":
        return value != "volume mute"
    return mode == "app_volume" and value != "mute"


def describe_action(action, profile_names=()):
    """Short text for a control: its custom label, or what it does."""
    mode, value = action["mode"], action["value"]
    if action.get("label"):
        return action["label"]
    if not is_assigned(action):
        return ""
    if mode == "shortcut":
        return format_shortcut_display(value)
    if mode == "application":
        return Path(value).stem or value
    if mode in ("media", "audio"):
        choices = MEDIA if mode == "media" else AUDIO
        return next((title for title, key in choices.items() if key == value), value)
    if mode == "app_volume":
        app = action.get("app", ACTIVE_APP)
        title = next((title for title, key in APP_VOLUME.items() if key == value), value)
        return f"{'Active app' if app == ACTIVE_APP else Path(app).stem} {title}"
    if mode == "macro":
        steps = sum(bool(line.strip()) for line in value.splitlines())
        return f"Macro ({steps} step{'s' if steps != 1 else ''})"
    if mode == "profile":
        if value == "next":
            return "Next Profile"
        index = int(value) - 1 if value.isdigit() else -1
        return profile_names[index] if 0 <= index < len(profile_names) else f"Profile {value}"
    return value.strip().splitlines()[0]

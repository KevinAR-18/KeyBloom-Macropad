"""Encodes actions as USB HID usages for the firmware's standalone keyboard mode."""
from input.actions import normalize_action
from input.shortcut_utils import normalize_shortcut

NO_KEY, KEYBOARD, CONSUMER = 0, 1, 2
FIELD_LENGTH = 5
MODIFIERS = {"ctrl": 1, "shift": 2, "alt": 4, "windows": 8}
CONSUMER_USAGES = {
    "next track": 0xB5, "previous track": 0xB6, "stop media": 0xB7,
    "play/pause media": 0xCD, "volume mute": 0xE2, "volume up": 0xE9, "volume down": 0xEA,
}
KEY_USAGES = {
    **{chr(ord("a") + i): 0x04 + i for i in range(26)},
    **{str(i): 0x1D + i for i in range(1, 10)}, "0": 0x27,
    "enter": 0x28, "esc": 0x29, "backspace": 0x2A, "tab": 0x2B, "space": 0x2C,
    "-": 0x2D, "=": 0x2E, "[": 0x2F, "]": 0x30, "\\": 0x31, ";": 0x33, "'": 0x34,
    "`": 0x35, ",": 0x36, ".": 0x37, "/": 0x38, "caps lock": 0x39,
    **{f"f{i}": 0x39 + i for i in range(1, 13)},
    "print screen": 0x46, "scroll lock": 0x47, "pause": 0x48, "insert": 0x49,
    "home": 0x4A, "page up": 0x4B, "delete": 0x4C, "end": 0x4D, "page down": 0x4E,
    "right": 0x4F, "left": 0x50, "down": 0x51, "up": 0x52, "num lock": 0x53, "menu": 0x65,
    **{f"f{i}": 0x5B + i for i in range(13, 25)},
}


def encode_action(action):
    """Return (type, code); actions only the desktop app can perform become (0, 0)."""
    action = normalize_action(action)
    if action["mode"] not in ("shortcut", "media", "audio"):
        return NO_KEY, 0
    shortcut = normalize_shortcut(action["value"])
    if shortcut in CONSUMER_USAGES:
        return CONSUMER, CONSUMER_USAGES[shortcut]
    if action["mode"] != "shortcut" or not shortcut:
        return NO_KEY, 0
    modifiers = usage = 0
    for token in shortcut.split("+"):
        if token in MODIFIERS:
            modifiers |= MODIFIERS[token]
        elif token in KEY_USAGES and not usage:
            usage = KEY_USAGES[token]
        else:
            return NO_KEY, 0
    return KEYBOARD, modifiers << 8 | usage


def encode_keymap(actions):
    return "".join("{:X}{:04X}".format(*encode_action(action)) for action in actions)


def count_keys(keymap):
    return sum(keymap[i] != "0" for i in range(0, len(keymap), FIELD_LENGTH))

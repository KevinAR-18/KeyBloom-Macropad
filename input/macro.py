"""Multi-step macros, stored as one `kind: value` step per line."""
import re
import threading

MAX_WAIT_MS = 60000
STEP_TEMPLATES = {"Shortcut": "key: Ctrl+C", "Text": "text: Hello", "Delay (ms)": "wait: 500",
                  "Open app / URL": "open: https://example.com"}
_KINDS = ("key", "text", "wait", "open")
_ESCAPES = {"n": "\n", "t": "\t", "\\": "\\"}


def parse_macro(source):
    """Return [(kind, value)]; raise ValueError naming the first bad line."""
    steps = []
    for number, line in enumerate(source.splitlines(), 1):
        if not line.strip():
            continue
        kind, separator, value = line.partition(":")
        kind = kind.strip().lower()
        if not separator or kind not in _KINDS:
            raise ValueError(f"Line {number}: start with key:, text:, wait: or open:")
        if kind == "text":
            value = value[1:] if value.startswith(" ") else value
            value = re.sub(r"\\([nt\\])", lambda match: _ESCAPES[match.group(1)], value)
        else:
            value = value.strip()
        if not value:
            raise ValueError(f"Line {number}: {kind}: needs a value")
        if kind == "wait":
            if not value.isdecimal() or int(value) > MAX_WAIT_MS:
                raise ValueError(f"Line {number}: wait: takes 0 to {MAX_WAIT_MS} milliseconds")
            value = int(value)
        steps.append((kind, value))
    return steps


class MacroRunner:
    """Runs one macro at a time off the GUI thread, so delays never freeze the app."""

    def __init__(self, handlers):
        self._handlers = handlers  # kind -> callable(value)
        self._stop = threading.Event()
        self._thread = None

    @property
    def running(self):
        return self._thread is not None and self._thread.is_alive()

    def run(self, steps):
        if self.running or not steps:
            return False
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._work, args=(steps,), name="KeyBloomMacro", daemon=True
        )
        self._thread.start()
        return True

    def stop(self):
        self._stop.set()

    def _work(self, steps):
        for kind, value in steps:
            if self._stop.is_set():
                return
            if kind == "wait":
                self._stop.wait(value / 1000)
                continue
            try:
                self._handlers[kind](value)
            except Exception as error:
                print(f"[MACRO] Stopped at {kind}: {error}")
                return

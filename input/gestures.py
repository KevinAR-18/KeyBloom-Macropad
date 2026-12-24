"""Turns button DOWN/UP events into tap, hold-repeat, long-press and double-press actions."""
from functools import partial

from PySide6.QtCore import QObject, QTimer

from input.actions import normalize_action, repeats_while_held

REPEAT_DELAY_MS = 400
REPEAT_RATE_MS = 80
LONG_PRESS_MS = 500
DOUBLE_PRESS_MS = 250


class _Press:
    def __init__(self, action):
        self.action = action
        self.waiting_second = False
        self.done = False


class ButtonGestures(QObject):
    def __init__(self, execute, parent=None):
        super().__init__(parent)
        self._execute = execute
        self._presses = {}
        self._timers = {}

    def down(self, index, action):
        previous = self._presses.get(index)
        if previous is not None and previous.waiting_second:
            self._timers[index].stop()
            previous.waiting_second = False
            previous.done = True
            self._execute(previous.action["double"])
            return

        press = _Press(normalize_action(action))
        self._presses[index] = press
        if "long" in press.action:
            self._start(index, LONG_PRESS_MS, self._long_press)
        elif "double" not in press.action:
            press.done = True
            # Start first: the action may block briefly or switch profiles.
            if repeats_while_held(press.action):
                self._start(index, REPEAT_DELAY_MS, self._repeat)
            self._execute(press.action)

    def up(self, index):
        press = self._presses.get(index)
        if press is None or press.waiting_second:
            return
        if index in self._timers:
            self._timers[index].stop()
        if press.done:
            del self._presses[index]
        elif "double" in press.action:
            press.waiting_second = True
            self._start(index, DOUBLE_PRESS_MS, self._single_press)
        else:
            del self._presses[index]
            self._execute(press.action)

    def reset(self):
        """Forget held buttons; a lost connection never delivers their UP event."""
        for timer in self._timers.values():
            timer.stop()
        self._presses.clear()

    def _start(self, index, delay, callback):
        timer = self._timers.get(index)
        if timer is None:
            timer = self._timers[index] = QTimer(self)
            timer.setSingleShot(True)
        else:
            timer.timeout.disconnect()
        timer.timeout.connect(partial(callback, index))
        timer.start(delay)

    def _repeat(self, index):
        self._timers[index].start(REPEAT_RATE_MS)
        self._execute(self._presses[index].action)

    def _long_press(self, index):
        press = self._presses[index]
        press.done = True
        self._execute(press.action["long"])

    def _single_press(self, index):
        self._execute(self._presses.pop(index).action)

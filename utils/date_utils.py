from PySide6.QtCore import QDateTime
from PySide6.QtWidgets import QLabel


class Date:
    def __init__(self):
        self._last_text = ""

    def update_time(self, label: QLabel) -> int:
        """Update label only when the minute changes and return ms until the next minute."""
        current_time = QDateTime.currentDateTime()
        formatted = (
            f"{current_time.toString('HH:mm')} - "
            f"{current_time.toString('dddd, dd MMMM yyyy')}"
        )
        if formatted != self._last_text or label.text() != formatted:
            self._last_text = formatted
            label.setText(formatted)

        t = current_time.time()
        ms_remaining = (60 - t.second()) * 1000 - t.msec() + 50
        return max(250, ms_remaining)

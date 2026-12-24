"""Settings durability, slot editing, and single-instance checks."""
import json
import os
import sys
import tempfile
import time
import unittest
import uuid
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtWidgets import QApplication

import main
from config.settings_manager import backup_settings_path, load_settings, save_settings
from utils.single_instance import SingleInstance

APP = QApplication.instance() or QApplication([])


class SettingsDurabilityTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "KeyBloom", "settings.json")
        legacy = patch(
            "config.settings_manager.legacy_settings_path",
            return_value=os.path.join(folder.name, "missing.json"),
        )
        legacy.start()
        self.addCleanup(legacy.stop)

    def test_damaged_file_falls_back_to_previous_save(self):
        save_settings(self.path, {"version": 1})
        save_settings(self.path, {"version": 2})
        self.assertEqual(load_settings(self.path), {"version": 2})
        Path(self.path).write_text('{"version": ', encoding="utf-8")
        self.assertEqual(load_settings(self.path), {"version": 1})

        # Saving over a damaged file must keep the last good backup.
        save_settings(self.path, {"version": 3})
        backup = json.loads(Path(backup_settings_path(self.path)).read_text(encoding="utf-8"))
        self.assertEqual(backup, {"version": 1})

    def test_interrupted_write_keeps_current_settings(self):
        save_settings(self.path, {"version": 1})
        with patch("config.settings_manager.json.dump", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                save_settings(self.path, {"version": 2})
        self.assertEqual(load_settings(self.path), {"version": 1})


class SlotEditingTests(unittest.TestCase):
    def setUp(self):
        for patcher in (
            patch("main.load_settings", return_value={}),
            patch("main.save_settings"),
            patch("connection.manager.list_ports.comports", return_value=[]),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.window = main.MainWindow()
        self.window._keyboard = Mock()
        self.addCleanup(self.window.close)
        self.addCleanup(self.window._stop_connections)

    def test_cancelled_browse_keeps_shortcut(self):
        self.window._apply_shortcut_preset(0, "Alt+Tab")
        with patch("main.QFileDialog.getOpenFileName", return_value=("", "")):
            self.window._browse_application(0)
        slot = self.window._active_slot(0)
        self.assertEqual((slot["mode"], slot["stored_value"]), ("shortcut", "Alt+Tab"))

    def test_capture_timeout_keeps_media_action(self):
        slot = self.window._active_slot(0)
        slot.update(mode="media", stored_value="next track", label="Skip")
        self.window._start_shortcut_capture(0)
        self.assertEqual(self.window.ui.slot_line_edits[0].text(), "")
        self.window._stop_shortcut_capture()
        self.assertEqual(
            (slot["mode"], slot["stored_value"], slot["label"]),
            ("media", "next track", "Skip"),
        )

    def test_captured_shortcut_replaces_media_action_and_label(self):
        slot = self.window._active_slot(0)
        slot.update(mode="media", stored_value="next track", label="Skip")
        self.window._start_shortcut_capture(0)
        self.window.ui.slot_line_edits[0].setText("Ctrl+C")
        self.window._stop_shortcut_capture()
        self.assertEqual(
            (slot["mode"], slot["label"]), ("shortcut", "")
        )
        self.assertEqual(slot["stored_value"], "Ctrl+C")


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class SingleInstanceTests(unittest.TestCase):
    def test_second_copy_is_rejected_and_asks_first_to_show(self):
        name = f"Local\\KeyBloom.Test.{uuid.uuid4()}"
        first, second = SingleInstance(name), SingleInstance(name)
        shown = []
        first.show_requested.connect(lambda: shown.append(True))
        try:
            self.assertTrue(first.acquire())
            self.assertFalse(second.acquire(notify_existing=False))
            self.assertFalse(second.acquire())
            deadline = time.monotonic() + 2
            while not shown and time.monotonic() < deadline:
                APP.processEvents()
                time.sleep(0.01)
            self.assertEqual(shown, [True])
        finally:
            first.release()
        self.assertTrue(second.acquire())
        second.release()


if __name__ == "__main__":
    unittest.main()

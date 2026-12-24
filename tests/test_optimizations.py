"""Regression and optimization checks modeled after Lyricfy's optimization suite."""
import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication, QWidget

import main
from connection.manager import ConnectionWorker, normalize_settings

APP = QApplication.instance() or QApplication([])


class OptimizationTests(unittest.TestCase):
    def test_tray_only_startup_defers_ui_dialogs_and_hardware_modules(self):
        code = """
import json, os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
import main
app = QApplication([])
with patch("main.load_settings", return_value={}), patch("main.save_settings"), \\
     patch("connection.manager.list_ports.comports", return_value=[]):
    runtime = main.KeyBloomRuntime(app)
    loaded = {
        "resources_rc": "resources_rc" in sys.modules,
        "ui_keybloom": "ui.ui_keybloom" in sys.modules,
        "preview_button": "ui.preview_button" in sys.modules,
        "action_editor": "ui.action_editor" in sys.modules,
        "connection_dialog": "connection.dialog" in sys.modules,
        "key_capture": "input.key_capture" in sys.modules,
        "bleak": "bleak" in sys.modules,
        "keyboard": "keyboard" in sys.modules,
        "pycaw": "pycaw" in sys.modules,
        "psutil": "psutil" in sys.modules,
    }
    runtime._stop_connections()
print(json.dumps(loaded))
"""
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        output = subprocess.check_output(
            [sys.executable, "-c", code], env=env, text=True, timeout=30
        )
        loaded = json.loads(output.strip().splitlines()[-1])
        self.assertEqual(loaded, {key: False for key in loaded})

    def test_lightweight_main_window_widget_count_and_single_profile_page(self):
        with patch("main.load_settings", return_value={}), patch("main.save_settings"), \
             patch("connection.manager.list_ports.comports", return_value=[]):
            window = main.MainWindow()
            try:
                widget_count = len(window.findChildren(QWidget))
                self.assertLess(widget_count, 90)
                self.assertNotIn("resources_rc", sys.modules)
                self.assertEqual(window.ui.stackedWidget.count(), 2)

                # Switching profiles rebinds the shared page without creating widgets.
                for pid in ("2", "3", "4", "5", "1"):
                    window._show_profile_page(pid)
                self.assertEqual(len(window.findChildren(QWidget)), widget_count)
            finally:
                window._stop_connections()
                window.close()

    def test_adaptive_clock_timer_and_hide_cleanup(self):
        with patch("main.load_settings", return_value={}), patch("main.save_settings"), \
             patch("connection.manager.list_ports.comports", return_value=[]):
            window = main.MainWindow()
            try:
                self.assertTrue(window.clock_timer.isSingleShot())
                window.show()
                APP.processEvents()
                self.assertTrue(window.clock_timer.isActive())
                self.assertGreaterEqual(window.clock_timer.interval(), 250)

                window.hide()
                APP.processEvents()
                self.assertFalse(window.clock_timer.isActive())
                self.assertIsNone(window.ui.contentFrame._pixmap)
            finally:
                window._stop_connections()
                window.close()

    def test_slot_font_fitting_caches_and_never_calls_set_stylesheet(self):
        with patch("main.load_settings", return_value={}), patch("main.save_settings"), \
             patch("connection.manager.list_ports.comports", return_value=[]):
            window = main.MainWindow()
            try:
                line = window.ui.slot_line_edits[0]
                line.setStyleSheet = Mock(side_effect=AssertionError("must not reparse QSS"))
                window._apply_shortcut_preset(0, "Ctrl+Shift+Win+Right")
                cache_entry = window._slot_fit_cache[0]
                window._fit_line_edit_text(0)
                self.assertEqual(window._slot_fit_cache[0], cache_entry)
                self.assertLessEqual(line.font().pointSizeF(), 10.0)
            finally:
                window._stop_connections()
                window.close()

    def test_lazy_connection_dialog_inherits_status_and_cleans_up_on_close(self):
        with patch("main.load_settings", return_value={}), patch("main.save_settings"), \
             patch("connection.manager.list_ports.comports", return_value=[]):
            runtime = main.KeyBloomRuntime()
            try:
                self.assertIsNone(runtime._connection_dialog)
                runtime.connections._on_status("USB Connected — COM6")
                dialog = runtime.open_connection_dialog()
                self.assertEqual(dialog.status.text(), "USB Connected — COM6")
                dialog.close()
                APP.processEvents()
                self.assertIsNone(runtime._connection_dialog)
            finally:
                runtime._stop_connections()

    def test_wakeup_queue_stops_idle_worker_immediately(self):
        worker = ConnectionWorker(normalize_settings({}), {"auto_detect": False, "port": ""})
        worker.start()
        try:
            time.sleep(0.05)
            started = time.monotonic()
            worker.commands.put(("stop", None))
            self.assertTrue(worker.wait(1000))
            elapsed = time.monotonic() - started
            self.assertLess(elapsed, 0.3)
        finally:
            if worker.isRunning():
                worker.commands.put(("stop", None))
                worker.wait(1000)

    def test_spotify_volume_uses_cached_session_and_negative_cache(self):
        with patch("main.load_settings", return_value={}), patch("main.save_settings"), \
             patch("connection.manager.list_ports.comports", return_value=[]):
            runtime = main.KeyBloomRuntime()
            try:
                # Cached session fast path does not query GetAllSessions at all.
                fake_vol = Mock()
                fake_vol.GetMasterVolume.return_value = 0.5
                runtime._app_volumes["spotify.exe"] = ([fake_vol], time.monotonic() + 60)
                runtime._get_pycaw_interfaces = Mock(
                    side_effect=AssertionError("should use cached COM volume directly")
                )
                runtime._adjust_spotify_volume(0.05)
                fake_vol.SetMasterVolume.assert_called_once()

                # Missing Spotify triggers negative caching so repeated turns skip COM enumeration.
                runtime._app_volumes.clear()
                fake_audio = Mock()
                fake_audio.GetAllSessions.return_value = [
                    SimpleNamespace(Process=SimpleNamespace(name=lambda: "chrome.exe"))
                ]
                runtime._get_pycaw_interfaces = Mock(return_value=(fake_audio, object()))
                runtime._adjust_spotify_volume(0.05)
                runtime._adjust_spotify_volume(0.05)
                runtime._adjust_spotify_volume(0.05)
                self.assertEqual(fake_audio.GetAllSessions.call_count, 1)
            finally:
                runtime._stop_connections()


if __name__ == "__main__":
    unittest.main()

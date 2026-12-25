"""Gestures, macros, standalone keyboard mapping, app volume, and automatic profiles."""
import asyncio
import os
import sys
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import main
from connection.manager import ConnectionManager, ConnectionWorker, normalize_settings
from input import gestures
from input.actions import INPUT_LABELS, normalize_action, parse_event
from input.gestures import ButtonGestures
from input.hid_map import count_keys, encode_action, encode_keymap
from input.macro import MacroRunner, parse_macro
from ui.action_editor import ActionEditor
from utils.foreground import parse_app_names

APP = QApplication.instance() or QApplication([])


def action(mode, value, **extra):
    return {"mode": mode, "value": value, **extra}


class EventTests(unittest.TestCase):
    def test_every_control_maps_to_its_label(self):
        cases = {
            "BUTTON 1 DOWN": (0, "down"), "BUTTON 6 UP": (5, "up"),
            "BUTTON 2 PRESSED": (1, "pressed"),
            "ENC1 LEFT": (6, "turn"), "ENC1 RIGHT": (7, "turn"), "ENC1 BUTTON DOWN": (8, "down"),
            "ENC2 LEFT": (9, "turn"), "ENC2 RIGHT": (10, "turn"), "ENC2 BUTTON UP": (11, "up"),
            "BUTTON 7 DOWN": None, "START": None, "KB INFO 2.1.0 0": None,
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(parse_event(text), expected)


class GestureTests(unittest.TestCase):
    def setUp(self):
        for name, value in (("REPEAT_DELAY_MS", 40), ("REPEAT_RATE_MS", 15),
                            ("LONG_PRESS_MS", 60), ("DOUBLE_PRESS_MS", 60)):
            patcher = patch.object(gestures, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.ran = []
        self.gestures = ButtonGestures(lambda item: self.ran.append(item["value"]))
        self.addCleanup(self.gestures.reset)

    def tap(self, item):
        self.gestures.down(0, item)
        self.gestures.up(0)

    def test_plain_button_runs_on_press_without_waiting(self):
        self.gestures.down(0, action("media", "next track"))
        self.assertEqual(self.ran, ["next track"])
        QTest.qWait(120)
        self.gestures.up(0)
        self.assertEqual(self.ran, ["next track"])

    def test_shortcut_repeats_until_released(self):
        self.gestures.down(0, action("shortcut", "Ctrl+Z"))
        QTest.qWait(150)
        self.gestures.up(0)
        count = len(self.ran)
        self.assertGreater(count, 2)
        QTest.qWait(80)
        self.assertEqual(len(self.ran), count)

    def test_long_press_replaces_the_normal_press(self):
        item = action("shortcut", "short", long=action("text", "long"))
        self.tap(item)
        self.assertEqual(self.ran, ["short"])
        self.gestures.down(0, item)
        QTest.qWait(150)
        self.gestures.up(0)
        self.assertEqual(self.ran, ["short", "long"])

    def test_double_press_replaces_the_normal_press(self):
        item = action("shortcut", "single", double=action("text", "double"))
        self.tap(item)
        self.tap(item)
        QTest.qWait(120)
        self.assertEqual(self.ran, ["double"])
        self.tap(item)
        self.assertEqual(self.ran, ["double"])
        QTest.qWait(120)
        self.assertEqual(self.ran, ["double", "single"])

    def test_reset_stops_a_button_whose_release_was_lost(self):
        self.gestures.down(0, action("shortcut", "Ctrl+Z"))
        self.gestures.reset()
        QTest.qWait(100)
        self.gestures.up(0)
        self.assertEqual(self.ran, ["Ctrl+Z"])


class MacroTests(unittest.TestCase):
    def test_parsing(self):
        self.assertEqual(
            parse_macro("key: Ctrl+C\n\nwait: 50\ntext:  a:b\\n\nopen: https://example.com"),
            [("key", "Ctrl+C"), ("wait", 50), ("text", " a:b\n"), ("open", "https://example.com")],
        )
        for bad in ("Ctrl+C", "jump: 1", "wait: soon", "wait: 999999", "key:"):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "Line 1"):
                parse_macro(bad)

    def test_runs_in_order_one_at_a_time_and_stops(self):
        done, ran = threading.Event(), []
        runner = MacroRunner({"key": ran.append, "text": lambda value: (ran.append(value), done.set())})
        self.assertTrue(runner.run([("key", "a"), ("wait", 50), ("text", "b")]))
        self.assertFalse(runner.run([("key", "ignored")]))
        self.assertTrue(done.wait(2))
        self.assertEqual(ran, ["a", "b"])

        runner._thread.join(1)
        runner.run([("wait", 60000), ("key", "never")])
        runner.stop()
        runner._thread.join(1)
        self.assertFalse(runner.running)
        self.assertEqual(ran, ["a", "b"])


class StandaloneKeyboardTests(unittest.TestCase):
    def test_encoding(self):
        cases = [
            (action("shortcut", "Ctrl+C"), (1, 0x0106)),
            (action("shortcut", "Ctrl+Shift+Win+Right"), (1, 0x0B4F)),
            (action("shortcut", "F13"), (1, 0x68)),
            (action("shortcut", "Volume Up"), (2, 0xE9)),
            (action("audio", "volume mute"), (2, 0xE2)),
            (action("media", "play/pause media"), (2, 0xCD)),
            (action("audio", "spotify_up"), (0, 0)),
            (action("text", "a"), (0, 0)),
            (action("shortcut", "a+b"), (0, 0)),
            (action("none", ""), (0, 0)),
        ]
        for item, expected in cases:
            with self.subTest(item=item):
                self.assertEqual(encode_action(item), expected)

    def test_keymap_length_matches_the_firmware_command(self):
        keymap = encode_keymap([action("shortcut", "a")] * 2 + [action("none", "")] * 10)
        self.assertEqual(len(keymap), 60)
        self.assertEqual(keymap[:10], "1000410004")
        self.assertEqual(count_keys(keymap), 2)

    def test_settings_default_off(self):
        self.assertFalse(normalize_settings({})["hid"])
        self.assertEqual(normalize_settings({"hid_profile": "9"})["hid_profile"], "5")

    def test_device_info_updates_saved_state(self):
        manager = ConnectionManager({}, {"auto_detect": False, "port": ""})
        changed = Mock()
        manager.changed.connect(changed)
        manager.worker.read_info("KB INFO 2.1.0 1")
        self.assertEqual((manager.firmware, manager.settings["hid"]), ("2.1.0", True))
        changed.assert_called_once()


class BleClaimTests(unittest.IsolatedAsyncioTestCase):
    async def count_renewals(self, hid):
        worker = ConnectionWorker(normalize_settings({"hid": hid}), {})
        client = Mock(write_gatt_char=AsyncMock())
        with patch("connection.manager.MODE_RENEW_SECONDS", 0.01):
            task = asyncio.create_task(worker.hold_ble(client, asyncio.Event()))
            await asyncio.sleep(0.1)
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        return [call.args[1] for call in client.write_gatt_char.call_args_list]

    async def test_claim_is_renewed_only_in_keyboard_mode(self):
        self.assertEqual(await self.count_renewals(False), [b"KB MODE 1"])
        writes = await self.count_renewals(True)
        self.assertGreater(writes.count(b"KB MODE 1"), 2)
        self.assertEqual(writes[-1], b"KB BYE")


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        for patcher in (
            patch("main.load_settings", return_value={}),
            patch("main.save_settings"),
            patch("connection.manager.list_ports.comports", return_value=[]),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.window = main.MainWindow()
        self.runtime = self.window.runtime
        self.runtime._keyboard = Mock()
        self.addCleanup(self.window.close)
        self.addCleanup(self.window._stop_connections)

    def test_gestures_and_app_survive_save_and_load(self):
        slot = self.window._active_slot(0)
        slot.update(mode="app_volume", stored_value="up", app="chrome.exe",
                    long=normalize_action(action("text", "hi"), gestures=False))
        self.window._save_settings()
        data = main.save_settings.call_args.args[1]
        with patch("main.load_settings", return_value=data):
            self.window._load_settings()
        restored = normalize_action(self.runtime._input_action(0))
        self.assertEqual((restored["app"], restored["long"]["value"]), ("chrome.exe", "hi"))
        self.window._clear_slot(0)
        self.assertNotIn("long", self.window._active_slot(0))

    def test_automatic_profile_acts_once_per_program(self):
        self.runtime.set_auto_profile(True, ["", "Photoshop, figma.exe", "", "", ""])
        with patch("main.foreground_process", return_value="photoshop.exe"):
            self.runtime._check_foreground()
            self.assertEqual(self.runtime._current_profile_id, "2")
            self.runtime.set_current_profile("4")
            self.runtime._check_foreground()
            self.assertEqual(self.runtime._current_profile_id, "4")
        self.assertEqual(parse_app_names('Code; "C:\\x\\Figma.exe",'), {"code.exe", "figma.exe"})

    def test_app_volume_changes_every_session_of_one_program(self):
        volumes = [Mock(), Mock(), Mock()]
        names = ("chrome.exe", "Chrome.exe", "other.exe")
        for volume in volumes:
            volume.GetMasterVolume.return_value = 0.98
            volume.GetMute.return_value = 0
        sessions = [
            SimpleNamespace(Process=SimpleNamespace(name=lambda name=name: name),
                            _ctl=SimpleNamespace(QueryInterface=lambda _type, volume=volume: volume))
            for name, volume in zip(names, volumes)
        ]
        audio = Mock()
        audio.GetAllSessions.return_value = sessions
        self.runtime._get_pycaw_interfaces = Mock(return_value=(audio, object()))
        self.runtime._execute_action(action("app_volume", "up", app="chrome", step=5))
        self.runtime._execute_action(action("app_volume", "mute", app="chrome", step=5))
        for volume in volumes[:2]:
            volume.SetMasterVolume.assert_called_once_with(1.0, None)
            volume.SetMute.assert_called_once_with(True, None)
        volumes[2].SetMasterVolume.assert_not_called()

    def test_profile_change_during_capture_keeps_both_profiles(self):
        self.window._start_shortcut_capture(0)
        self.runtime.set_current_profile("2")
        self.assertIsNone(self.window._active_capture_index)
        self.window.ui.slot_line_edits[0].setText("Ctrl+C")
        self.assertEqual(self.window._active_slot(0)["stored_value"], "")

    def test_custom_name_is_the_page_title(self):
        self.window.ui.profile_name_inputs[1].setText("R&D")
        self.runtime.set_current_profile("2")
        self.assertEqual(self.window.ui.profileTitleLabel.text(), "R&D")
        self.assertEqual(self.window.ui.profile_buttons["2"].text(), "Profile 2")

    def test_only_buttons_light_up_on_screen(self):
        preview = self.window.ui.slot_previews[0]
        self.runtime.input_seen.emit(0, "down")
        self.assertEqual(preview.pressDepth, 1.0)
        for index in range(6, 12):
            self.runtime.input_seen.emit(index, "turn")
        self.window._release_inputs()
        self.assertEqual(preview.pressDepth, 0.0)

    def test_save_buttons_save_immediately(self):
        for button in (self.window.ui.btn_saveload, self.window.ui.btn_savesettings):
            main.save_settings.reset_mock()
            button.click()
            main.save_settings.assert_called_once()

    def test_saved_theme_from_an_earlier_build_is_ignored(self):
        with patch("main.load_settings", return_value={"theme": "dark"}):
            self.window._load_settings()
        self.window._save_settings()
        self.assertNotIn("theme", main.save_settings.call_args.args[1])


class EditorTests(unittest.TestCase):
    def setUp(self):
        self.editor = ActionEditor([action("shortcut", "Ctrl+C")] + [action("none", "")] * 5, ["One"])
        self.addCleanup(self.editor.close)

    def fill(self, mode, value):
        self.editor.kind.setCurrentIndex(self.editor.kind.findData(mode))
        self.editor.value.setPlainText(value)

    def test_gesture_tabs_edit_separate_actions(self):
        self.editor.gestures.setCurrentIndex(1)
        self.fill("text", "held")
        self.editor.gestures.setCurrentIndex(0)
        self.assertEqual(self.editor.value.toPlainText(), "Ctrl+C")
        self.editor.accept()
        self.assertEqual(self.editor.actions[0]["value"], "Ctrl+C")
        self.assertEqual(self.editor.actions[0]["long"]["value"], "held")
        self.assertNotIn("double", self.editor.actions[0])

    def test_invalid_macro_blocks_saving(self):
        self.fill("macro", "nonsense")
        self.editor.inputs.setCurrentRow(2)
        with patch("ui.action_editor.QMessageBox.warning") as warning:
            self.editor.accept()
        warning.assert_called_once()
        self.assertEqual(self.editor.current, 0)
        self.assertNotEqual(self.editor.result(), ActionEditor.Accepted)

    def test_rotation_has_no_press_gestures(self):
        editor = ActionEditor([action("none", "")] * 6, ["One"], rotary_only=True)
        self.addCleanup(editor.close)
        editor.show_input(5)
        self.assertEqual((editor.current, editor.gestures.isHidden()), (5, False))
        editor.show_input(3)
        self.assertTrue(editor.gestures.isHidden())
        self.assertEqual(editor.input_title.text(), INPUT_LABELS[9])


if __name__ == "__main__":
    unittest.main()

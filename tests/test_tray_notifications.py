"""Tray checks without displaying notifications or connecting to hardware."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from PySide6.QtWidgets import QSystemTrayIcon
from main import APP_VERSION, MainWindow


class TrayNotificationTests(unittest.TestCase):
    def test_version(self):
        self.assertEqual(APP_VERSION, "2.1.0")

    def test_connection_messages(self):
        window = SimpleNamespace(tray=Mock())
        cases = [
            ("USB", "COM3", "auto", "Connected", "Automatically connected via USB to COM3."),
            ("BLE", "KeyBloom-C3", "reconnect", "Reconnected", "Successfully reconnected via Bluetooth to KeyBloom-C3."),
            ("BLE", "KeyBloom-C3", "manual", "Connected", "Successfully connected via Bluetooth to KeyBloom-C3."),
        ]
        for transport, device, kind, title, message in cases:
            with self.subTest(kind=kind):
                MainWindow._show_connection_notification(window, transport, device, kind)
                window.tray.showMessage.assert_called_with(
                    f"KeyBloom — {title}", message, QSystemTrayIcon.Information, 3000
                )

    def test_disconnection_messages(self):
        window = SimpleNamespace(tray=Mock())
        cases = [
            (
                "USB",
                "COM3",
                "unexpected",
                "Disconnected",
                "Disconnected from USB (COM3).",
                QSystemTrayIcon.Warning,
            ),
            (
                "BLE",
                "KeyBloom-C3",
                "unexpected",
                "Disconnected",
                "Disconnected from Bluetooth (KeyBloom-C3).",
                QSystemTrayIcon.Warning,
            ),
            (
                "BLE",
                "KeyBloom-C3",
                "sleep",
                "Sleeping",
                "Bluetooth device KeyBloom-C3 entered deep sleep. Click encoder 1 to wake.",
                QSystemTrayIcon.Information,
            ),
            (
                "BLE",
                "KeyBloom-C3",
                "manual",
                "Disconnected",
                "Manually disconnected from Bluetooth (KeyBloom-C3).",
                QSystemTrayIcon.Information,
            ),
            (
                "USB",
                "COM3",
                "manual",
                "Disconnected",
                "Manually disconnected from USB (COM3).",
                QSystemTrayIcon.Information,
            ),
        ]
        for transport, device, reason, title, message, icon in cases:
            with self.subTest(transport=transport, reason=reason):
                MainWindow._show_disconnection_notification(window, transport, device, reason)
                window.tray.showMessage.assert_called_with(
                    f"KeyBloom — {title}", message, icon, 3000
                )

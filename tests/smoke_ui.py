"""Offscreen startup/shutdown smoke check, without touching user settings/hardware."""
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from unittest.mock import patch
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
import main

app = QApplication([])
with patch("main.load_settings", return_value={}), patch("main.save_settings") as save, \
     patch("connection.manager.list_ports.comports", return_value=[]):
    runtime = main.KeyBloomRuntime(app)
    actions = runtime.tray.contextMenu().actions()
    assert [action.text() for action in actions] == ["Show", "Connection…", "", "KeyBloom v2.0.0", "Exit"]
    assert actions[2].isSeparator()
    assert not actions[3].isEnabled()
    assert runtime._window is None
    assert runtime._connection_dialog is None

    window = runtime.show_window()
    dialog = runtime.open_connection_dialog()
    assert dialog is not None
    dialog.close()
    QTimer.singleShot(250, app.quit)
    app.exec()
    assert not runtime.connections.worker.isRunning()
    assert save.called
    assert "connection" in save.call_args.args[1]
    window.close()
print("UI startup, lazy window/dialog, settings save, and worker shutdown passed")

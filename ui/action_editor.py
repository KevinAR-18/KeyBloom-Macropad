import json
from pathlib import Path
from PySide6.QtWidgets import (QDialog, QComboBox, QLineEdit, QPlainTextEdit,
    QSpinBox, QListWidget, QFormLayout, QVBoxLayout, QHBoxLayout, QPushButton,
    QDialogButtonBox, QFileDialog, QLabel, QMessageBox, QFrame, QTabBar)
from PySide6.QtCore import QSize
from PySide6.QtGui import QTextCursor
from input.actions import (ACTION_TYPES, ACTIVE_APP, APP_VOLUME, AUDIO, BUTTON_COUNT, GESTURES,
    INPUT_LABELS, MEDIA, TURN_INPUTS, describe_action, is_assigned, normalize_action)
from input.macro import STEP_TEMPLATES, parse_macro

GESTURE_KEYS = (None, *GESTURES)  # tab order; None is the normal press
CHOICE_MODES = ("media", "audio", "app_volume", "profile")


class ActionEditor(QDialog):
    """Edit a snapshot; Cancel never mutates live mappings."""
    def __init__(self, actions, profile_names, parent=None, rotary_only=False):
        super().__init__(parent)
        self.rotary_only = rotary_only
        self.input_labels = INPUT_LABELS[6:] if rotary_only else INPUT_LABELS[:len(actions)]
        self.setWindowTitle("KeyBloom — Rotary Actions" if rotary_only else "KeyBloom — Action Mapping")
        self.resize(980, 760)
        self.setMinimumSize(860, 740)
        self.setObjectName("actionEditor")
        self.actions = [normalize_action(a) for a in actions]
        self.current = -1
        self.gesture = None
        self.clipboard = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(16)
        heading = QLabel("Rotary Actions" if rotary_only else "Button Actions" if len(actions) == 6 else "Button & Rotary Actions")
        heading.setObjectName("heading")
        layout.addWidget(heading)
        self.profile_caption = QLabel("Customize the controls for your profile")
        self.profile_caption.setObjectName("muted")
        layout.addWidget(self.profile_caption)
        toolbar = QHBoxLayout()
        self.profile_tools = toolbar
        toolbar.addStretch()
        for title, callback in (("Import profile", self.import_profile), ("Export profile", self.export_profile)):
            button = QPushButton(title)
            button.setAutoDefault(False)
            button.clicked.connect(callback)
            toolbar.addWidget(button)
        layout.addLayout(toolbar)
        body = QHBoxLayout()
        body.setSpacing(18)
        layout.addLayout(body, 1)
        navigation = QFrame()
        navigation.setObjectName("card")
        navigation.setFixedWidth(330)
        navigation_layout = QVBoxLayout(navigation)
        navigation_layout.setContentsMargins(12, 16, 12, 12)
        title = QLabel("Controls")
        title.setObjectName("sectionTitle")
        navigation_layout.addWidget(title)
        self.groups = QTabBar()
        group_titles = ("Rotary 1", "Rotary 2") if rotary_only else ("All", "Buttons", "Rotary 1", "Rotary 2")
        for title in group_titles:
            self.groups.addTab(title)
        self.groups.setExpanding(False)
        navigation_layout.addWidget(self.groups)
        self.inputs = QListWidget()
        self.inputs.addItems(self.input_labels)
        self.inputs.setWordWrap(True)
        navigation_layout.addWidget(self.inputs, 1)
        body.addWidget(navigation)
        panel = QFrame()
        panel.setObjectName("card")
        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(22, 20, 22, 20)
        panel_layout.setSpacing(14)
        self.input_title = QLabel()
        self.input_title.setObjectName("sectionTitle")
        panel_layout.addWidget(self.input_title)
        self.input_hint = QLabel()
        self.input_hint.setObjectName("muted")
        self.input_hint.setWordWrap(True)
        panel_layout.addWidget(self.input_hint)
        self.gestures = QTabBar()
        self.gestures.setExpanding(False)
        for title in ("Press", *GESTURES.values()):
            self.gestures.addTab(title)
        panel_layout.addWidget(self.gestures)
        form = QFormLayout()
        self.form = form
        form.setSpacing(12)
        self.label = QLineEdit()
        self.label.setPlaceholderText("Optional name, e.g. Volume or Next track")
        self.kind = QComboBox()
        for key, title in ACTION_TYPES.items():
            self.kind.addItem(title, key)
        self.choice = QComboBox()
        self.value = QPlainTextEdit()
        self.value.setFrameShape(QFrame.StyledPanel)
        self.value.setMinimumHeight(100)
        self.value.setMaximumHeight(170)
        self.app = QLineEdit()
        self.app.setPlaceholderText("Active program, or e.g. chrome.exe")
        self.add_step = QComboBox()
        self.add_step.addItem("Add a step…", None)
        for title, template in STEP_TEMPLATES.items():
            self.add_step.addItem(title, template)
        self.value.setPlaceholderText("Shortcut: Ctrl+Shift+S; path, URL, or text")
        self.step = QSpinBox()
        self.step.setRange(1, 100)
        self.step.setSuffix(" %")
        form.addRow("Display name", self.label)
        form.addRow("Action type", self.kind)
        form.addRow("Action", self.choice)
        form.addRow("Program", self.app)
        form.addRow("Value", self.value)
        form.addRow("Macro step", self.add_step)
        form.addRow("Volume step", self.step)
        panel_layout.addLayout(form)
        self.action_help = QLabel()
        self.action_help.setObjectName("muted")
        self.action_help.setWordWrap(True)
        panel_layout.addWidget(self.action_help)
        self.profile_names = profile_names
        self.browse_tools = QFrame()
        browse_row = QHBoxLayout(self.browse_tools)
        browse_row.setContentsMargins(0, 0, 0, 0)
        for title, callback in (("Browse file…", self.browse), ("Browse folder…", self.browse_folder)):
            button = QPushButton(title)
            button.setAutoDefault(False)
            button.clicked.connect(callback)
            browse_row.addWidget(button)
        panel_layout.addWidget(self.browse_tools)
        panel_layout.addStretch()
        row = QHBoxLayout()
        for title, callback in (("Copy action", self.copy), ("Paste action", self.paste), ("Clear", self.clear)):
            button = QPushButton(title)
            button.setAutoDefault(False)
            button.clicked.connect(callback)
            row.addWidget(button)
            if callback == self.paste:
                self.paste_button = button
                button.setEnabled(False)
        panel_layout.addLayout(row)
        body.addWidget(panel, 1)
        note = QLabel("Shortcuts and volume repeat while a button is held, unless it has a long or double press.\n"
                      "A double press delays the normal press by a quarter second on that button only.")
        note.setWordWrap(True)
        note.setObjectName("muted")
        layout.addWidget(note)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText("Save Changes")
        buttons.button(QDialogButtonBox.Save).setObjectName("primary")
        buttons.button(QDialogButtonBox.Save).setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.kind.currentIndexChanged.connect(self.configure_kind)
        self.choice.currentIndexChanged.connect(self.configure_step)
        self.add_step.activated.connect(self.insert_step)
        self.gestures.currentChanged.connect(self.select_gesture)
        self.inputs.currentRowChanged.connect(self.select)
        self.groups.currentChanged.connect(self.filter_inputs)
        self.inputs.setCurrentRow(0)
        if rotary_only:
            self.filter_inputs(0)
        elif len(actions) == 6:
            self.groups.hide()

    def show_input(self, index):
        if self.rotary_only:
            self.groups.setCurrentIndex(index // 3)
        self.inputs.setCurrentRow(index)

    def filter_inputs(self, group):
        ranges = (range(3), range(3, 6)) if self.rotary_only else (range(12), range(6), range(6, 9), range(9, 12))
        visible = ranges[group]
        for index in range(self.inputs.count()):
            self.inputs.item(index).setHidden(index not in visible)
        if self.current not in visible:
            self.inputs.setCurrentRow(visible.start)

    def configure_step(self):
        visible = (self.kind.currentData(), self.choice.currentData()) in (
            ("audio", "spotify_up"), ("audio", "spotify_down"),
            ("app_volume", "up"), ("app_volume", "down"))
        self.form.setRowVisible(self.step, visible)

    def configure_kind(self):
        mode = self.kind.currentData()
        self.choice.clear()
        choices = {"media": MEDIA, "audio": AUDIO, "app_volume": APP_VOLUME}.get(mode, {})
        if mode == "profile":
            choices = {"Next profile": "next", **{f"{i}: {name}": str(i)
                       for i, name in enumerate(self.profile_names, 1)}}
        for title, value in choices.items():
            self.choice.addItem(title, value)
        self.form.setRowVisible(self.choice, bool(choices))
        self.form.setRowVisible(self.value, mode in ("shortcut", "application", "url", "text", "macro"))
        self.form.setRowVisible(self.app, mode == "app_volume")
        self.form.setRowVisible(self.add_step, mode == "macro")
        hints = {
            "none": ("", "This control is disabled. Choose an action type to assign it."),
            "shortcut": ("Ctrl+Shift+S", "Enter a keyboard combination, e.g. Ctrl+C or Ctrl+Shift+S."),
            "application": ("C:\\path\\to\\application.exe", "Choose an application, file, or folder to open."),
            "url": ("https://example.com", "Open a website in your default browser."),
            "text": ("Enter the text to type…", "Text is typed exactly as entered, including spaces and line breaks."),
            "media": ("", "Control playback using the Windows media session."),
            "audio": ("", "Adjust system audio or Spotify volume. Spotify step is applied per turn or press."),
            "app_volume": ("", "Adjust one program in the Windows volume mixer. "
                           "Leave Program empty to follow whichever program is active."),
            "macro": ("key: Ctrl+C\nwait: 500\ntext: Hello\nopen: https://example.com",
                      "One step per line, run from top to bottom. In text steps, \\n is a new line."),
            "profile": ("", "Switch to a specific profile or cycle to the next profile."),
        }
        placeholder, help_text = hints.get(mode, ("", ""))
        self.value.setPlaceholderText(placeholder)
        self.action_help.setText(help_text)
        self.browse_tools.setVisible(mode == "application")
        self.configure_step()

    def store(self):
        if self.current < 0:
            return
        mode = self.kind.currentData()
        value = self.choice.currentData() if mode in CHOICE_MODES else self.value.toPlainText()
        self.put_action({"mode": mode, "value": value or "", "label": self.label.text(),
                         "step": self.step.value(), "app": self.app.text()})
        self.refresh_list()

    def shown_action(self):
        action = self.actions[self.current]
        if self.gesture:
            action = action.get(self.gesture, {"mode": "none"})
        return normalize_action(action, gestures=False)

    def put_action(self, action):
        """Replace the action on the visible tab, keeping the control's other gestures."""
        action = normalize_action(action, gestures=False)
        control = self.actions[self.current]
        if self.gesture is None:
            kept = {key: control[key] for key in GESTURES if key in control}
            self.actions[self.current] = {**action, **kept}
        elif is_assigned(action):
            control[self.gesture] = action
        else:
            control.pop(self.gesture, None)

    def insert_step(self, index):
        template = self.add_step.itemData(index)
        self.add_step.setCurrentIndex(0)
        if template:
            text = self.value.toPlainText().rstrip("\n")
            self.value.setPlainText(f"{text}\n{template}" if text else template)
            self.value.setFocus()
            self.value.moveCursor(QTextCursor.End)

    def refresh_list(self):
        for index, action in enumerate(self.actions):
            summary = describe_action(action, self.profile_names)[:42] or "Not set"
            extras = "".join(f" · {title}" for key, title in GESTURES.items() if key in action)
            self.inputs.item(index).setText(f"{self.input_labels[index]}{extras}\n{summary}")
            self.inputs.item(index).setSizeHint(QSize(280, 62))
            self.inputs.item(index).setToolTip(f"{ACTION_TYPES[action['mode']]}: {action['value']}")

    def select(self, index):
        if index < 0:
            return
        self.store()
        self.current = index
        self.set_gesture(None)
        self.load()

    def set_gesture(self, gesture):
        self.gesture = gesture
        self.gestures.blockSignals(True)
        self.gestures.setCurrentIndex(GESTURE_KEYS.index(gesture))
        self.gestures.blockSignals(False)

    def select_gesture(self, index):
        self.store()
        self.gesture = GESTURE_KEYS[index]
        self.load()

    def load(self):
        self.refresh_list()
        action = self.shown_action()
        control = self.current + (BUTTON_COUNT if self.rotary_only else 0)
        self.input_title.setText(self.input_labels[self.current])
        self.gestures.setVisible(control not in TURN_INPUTS)
        if control in TURN_INPUTS:
            hint = "Choose what happens on each step of the rotary encoder."
        elif self.gesture == "long":
            hint = "Runs once when the control is held for half a second."
        elif self.gesture == "double":
            hint = "Runs when the control is pressed twice quickly."
        else:
            hint = "Choose what happens when you press this control."
        self.input_hint.setText(hint)
        self.label.setText(action["label"])
        self.kind.setCurrentIndex(self.kind.findData(action["mode"]))
        self.configure_kind()
        index = self.choice.findData(action["value"])
        if index >= 0:
            self.choice.setCurrentIndex(index)
        self.value.setPlainText(action["value"])
        self.step.setValue(action["step"])
        app = action.get("app", ACTIVE_APP)
        self.app.setText("" if app == ACTIVE_APP else app)
        self.refresh_list()

    def browse(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose application or file")
        if path:
            self.kind.setCurrentIndex(self.kind.findData("application"))
            self.value.setPlainText(path)

    def browse_folder(self):
        path = QFileDialog.getExistingDirectory(self, "Choose folder")
        if path:
            self.kind.setCurrentIndex(self.kind.findData("application"))
            self.value.setPlainText(path)

    def copy(self):
        self.store()
        self.clipboard = self.shown_action()
        self.paste_button.setEnabled(True)

    def paste(self):
        if self.clipboard:
            self.put_action(self.clipboard)
            self.load()

    def clear(self):
        self.put_action({"mode": "none"})
        self.load()

    def export_profile(self):
        self.store()
        path, _ = QFileDialog.getSaveFileName(self, "Export action profile", "keybloom-profile.json", "JSON (*.json)")
        if not path:
            return
        try:
            Path(path).write_text(json.dumps({"format": "keybloom-rotary-actions-v1" if self.rotary_only else "keybloom-actions-v1", "actions": self.actions},
                                            ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError as error:
            QMessageBox.warning(self, "Export failed", str(error))

    def import_profile(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import action profile", "", "JSON (*.json)")
        if not path:
            return
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            expected_format = "keybloom-rotary-actions-v1" if self.rotary_only else "keybloom-actions-v1"
            if not isinstance(data, dict) or data.get("format") != expected_format:
                raise ValueError("Not a KeyBloom action profile")
            actions = data.get("actions")
            if not isinstance(actions, list) or len(actions) != len(self.input_labels) or not all(isinstance(a, dict) for a in actions):
                raise ValueError(f"Profile must contain {len(self.input_labels)} actions")
            self.set_actions(actions)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Import failed", str(error))

    def set_actions(self, actions):
        self.actions = [normalize_action(a) for a in actions]
        self.set_gesture(None)
        self.load()

    def find_macro_error(self):
        for index, control in enumerate(self.actions):
            for gesture in GESTURE_KEYS:
                action = control.get(gesture, {}) if gesture else control
                if action.get("mode") == "macro":
                    try:
                        parse_macro(action["value"])
                    except ValueError as error:
                        return index, gesture, str(error)
        return None

    def accept(self):
        self.store()
        problem = self.find_macro_error()
        if problem:
            index, gesture, message = problem
            if not self.rotary_only:
                self.groups.setCurrentIndex(0)
            self.show_input(index)
            self.gestures.setCurrentIndex(GESTURE_KEYS.index(gesture))
            QMessageBox.warning(self, "Check the macro", message)
            return
        super().accept()

from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel,
    QPushButton, QSpinBox, QVBoxLayout, QFrame, QMessageBox, QTabWidget,
)

from input.actions import INPUT_LABELS
from input.hid_map import count_keys


class ConnectionDialog(QDialog):
    def __init__(self, manager, parent=None, profile_names=()):
        super().__init__(parent)
        self.manager = manager
        self.setWindowTitle("KeyBloom — Connection")
        self.setMinimumWidth(560)
        self.setObjectName("connectionDialog")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(16)
        heading = QLabel("Connection")
        heading.setObjectName("heading")
        layout.addWidget(heading)
        subtitle = QLabel("Bluetooth, power saving, and use without the desktop app.")
        subtitle.setObjectName("muted")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)
        self.status = QLabel(getattr(manager, "last_status", "Searching…"))
        self.status.setObjectName("status")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)
        device_card = QFrame()
        device_card.setObjectName("card")
        device_layout = QVBoxLayout(device_card)
        device_layout.setContentsMargins(20, 18, 20, 18)
        device_layout.setSpacing(12)
        device_title = QLabel("Device")
        device_title.setObjectName("sectionTitle")
        device_layout.addWidget(device_title)
        self.saved = QLabel()
        self.saved.setObjectName("muted")
        self.saved.setWordWrap(True)
        device_layout.addWidget(self.saved)
        device_layout.addWidget(QLabel("Available Bluetooth devices"))
        self.devices = QComboBox()
        self.devices.setPlaceholderText("Scan to find your KeyBloom…")
        device_layout.addWidget(self.devices)
        actions = QHBoxLayout()
        for title, callback in (
            ("Scan devices", lambda: manager.worker.commands.put(("scan", None))),
            ("Connect", self.connect_selected),
        ):
            button = QPushButton(title)
            button.setAutoDefault(False)
            if title == "Connect":
                button.setObjectName("primary")
                self.connect_button = button
            button.clicked.connect(callback)
            actions.addWidget(button)
        device_layout.addLayout(actions)
        secondary = QHBoxLayout()
        secondary.addStretch()
        for title, callback in (
            ("Disconnect", lambda: manager.disconnect_device()),
            ("Forget device", lambda: manager.disconnect_device(forget=True)),
        ):
            button = QPushButton(title)
            button.setAutoDefault(False)
            if title == "Forget device":
                button.setObjectName("danger")
            button.clicked.connect(callback)
            secondary.addWidget(button)
        device_layout.addLayout(secondary)
        device_layout.addStretch()
        self.tabs.addTab(device_card, "Bluetooth")
        power_card = QFrame()
        power_card.setObjectName("card")
        power_layout = QVBoxLayout(power_card)
        power_layout.setContentsMargins(20, 18, 20, 18)
        power_layout.setSpacing(12)
        power_title = QLabel("Power Settings")
        power_title.setObjectName("sectionTitle")
        power_layout.addWidget(power_title)
        form = QFormLayout()
        form.setSpacing(12)
        self.auto_sleep = QCheckBox("Enable deep sleep")
        self.auto_sleep.setChecked(manager.settings["auto_sleep"])
        self.idle = QSpinBox()
        self.idle.setRange(10, 3600)
        self.idle.setSuffix(" seconds")
        self.idle.setValue(manager.settings["idle_seconds"])
        self.sleep = QSpinBox()
        self.sleep.setRange(self.idle.value() + 1, 86400)
        self.sleep.setSuffix(" seconds")
        self.sleep.setValue(manager.settings["sleep_seconds"])
        self.sleep.setEnabled(self.auto_sleep.isChecked())
        self.auto_sleep.toggled.connect(self.sleep.setEnabled)
        self.idle.valueChanged.connect(lambda value: self.sleep.setMinimum(value + 1))
        form.addRow(self.auto_sleep)
        form.addRow("Connected low-power idle", self.idle)
        form.addRow("Deep sleep after", self.sleep)
        power_layout.addLayout(form)
        note = QLabel("Deep sleep disconnects BLE. Click encoder 1 to wake.\n"
                      "The wake click does not execute a macro. USB takes priority.")
        note.setWordWrap(True)
        note.setObjectName("muted")
        power_layout.addWidget(note)
        apply = QPushButton("Save power settings")
        apply.setObjectName("primary")
        apply.setAutoDefault(False)
        apply.clicked.connect(self.save_power)
        power_layout.addWidget(apply)
        power_layout.addStretch()
        self.tabs.addTab(power_card, "Power")
        self.build_standalone(profile_names)
        footer = QHBoxLayout()
        footer.addStretch()
        close = QPushButton("Close")
        close.setAutoDefault(False)
        close.clicked.connect(self.reject)
        footer.addWidget(close)
        layout.addLayout(footer)
        self._signals_connected = True
        self.devices.currentIndexChanged.connect(self.update_connect_button)
        manager.status.connect(self.status.setText)
        manager.devices.connect(self.show_devices)
        manager.changed.connect(self.refresh_saved)
        manager.changed.connect(self.refresh_standalone)
        manager.firmware_changed.connect(self.refresh_standalone)
        self.refresh_saved()
        self.refresh_standalone()

    def build_standalone(self, profile_names):
        card = QFrame()
        card.setObjectName("card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)
        title = QLabel("Standalone Keyboard")
        title.setObjectName("sectionTitle")
        layout.addWidget(title)
        note = QLabel("Lets KeyBloom work as a normal Bluetooth keyboard when this app is not connected "
                      "to it, including on phones and other computers. Turn it on over USB, then pair "
                      "KeyBloom in that device's Bluetooth settings.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.hid_enabled = QCheckBox("Use as a Bluetooth keyboard")
        self.hid_enabled.clicked.connect(self.manager.set_hid)
        layout.addWidget(self.hid_enabled)
        form = QFormLayout()
        self.hid_profile = QComboBox()
        for number, name in enumerate(profile_names, 1):
            self.hid_profile.addItem(f"{number}: {name}", str(number))
        self.hid_profile.setCurrentIndex(
            self.hid_profile.findData(self.manager.settings["hid_profile"]))
        self.hid_profile.activated.connect(self.save_hid_profile)
        form.addRow("Profile on the device", self.hid_profile)
        layout.addLayout(form)
        self.hid_summary = QLabel()
        self.hid_summary.setObjectName("muted")
        self.hid_summary.setWordWrap(True)
        layout.addWidget(self.hid_summary)
        self.unpair = QPushButton("Remove all pairings…")
        self.unpair.setObjectName("danger")
        self.unpair.setAutoDefault(False)
        self.unpair.clicked.connect(self.confirm_unpair)
        layout.addWidget(self.unpair)
        layout.addStretch()
        self.tabs.addTab(card, "Standalone keyboard")

    def refresh_standalone(self):
        manager = self.manager
        available = manager.usb_connected and bool(manager.firmware)
        self.hid_enabled.setEnabled(available)
        self.hid_enabled.setChecked(manager.settings["hid"])
        self.unpair.setEnabled(available)
        if available:
            state = f"Firmware {manager.firmware}. Changes are sent over USB; KeyBloom restarts when switched."
        elif manager.usb_connected:
            state = "This needs firmware 2.1.0 or newer on the device."
        else:
            state = "Connect the USB cable to change these settings."
        self.hid_summary.setText(
            f"{count_keys(manager.keymap)} of {len(INPUT_LABELS)} controls in this profile work without the app: "
            f"shortcuts, media keys and system volume.\n{state}")

    def save_hid_profile(self):
        self.manager.settings["hid_profile"] = self.hid_profile.currentData()
        self.manager.changed.emit()

    def confirm_unpair(self):
        answer = QMessageBox.question(
            self, "Remove all pairings",
            "Every paired computer and phone must be paired again. Also remove KeyBloom "
            "from their Bluetooth settings. Continue?")
        if answer == QMessageBox.Yes:
            self.manager.unpair_all()

    def _disconnect_manager_signals(self):
        if not self._signals_connected:
            return
        self._signals_connected = False
        for signal, slot in (
            (self.manager.status, self.status.setText),
            (self.manager.devices, self.show_devices),
            (self.manager.changed, self.refresh_saved),
            (self.manager.changed, self.refresh_standalone),
            (self.manager.firmware_changed, self.refresh_standalone),
        ):
            try:
                signal.disconnect(slot)
            except (RuntimeError, TypeError):
                pass

    def done(self, result):
        self._disconnect_manager_signals()
        super().done(result)

    def closeEvent(self, event):
        self._disconnect_manager_signals()
        super().closeEvent(event)

    def refresh_saved(self):
        s = self.manager.settings
        self.saved.setText(f"Saved: {s['name']} — {s['address']}" if s["address"] else "No saved BLE device")
        if self.devices.count() == 0 and s["address"]:
            self.devices.addItem(f"{s['name']} ({s['address']})", s["address"])
            self.devices.setCurrentIndex(0)
        self.update_connect_button()

    def update_connect_button(self):
        self.connect_button.setEnabled(bool(self.devices.currentData() or self.manager.settings["address"]))

    def show_devices(self, devices):
        self.devices.clear()
        for address, name in devices:
            self.devices.addItem(f"{name} ({address})", address)
        if self.devices.count():
            saved_index = self.devices.findData(self.manager.settings["address"])
            self.devices.setCurrentIndex(saved_index if saved_index >= 0 else 0)
        self.refresh_saved()

    def connect_selected(self):
        self.manager.connect_device(self.devices.currentData() or self.manager.settings["address"])

    def save_power(self):
        self.manager.settings.update(auto_sleep=self.auto_sleep.isChecked(),
                                     idle_seconds=self.idle.value(), sleep_seconds=self.sleep.value())
        self.manager.send_settings()
        self.manager.changed.emit()

# KeyBloom

KeyBloom is a Windows desktop companion for a custom ESP32-C3 macro pad. It provides a PySide6-based interface to configure multiple profiles, map each hardware button to a keyboard shortcut or application launcher, and keep the app running in the system tray while listening to serial events from the device.

<p align="center">
  <img src="docs/hardware/assembled.png" alt="3D render of the assembled KeyBloom macro pad" width="720">
</p>

## Demo

<p align="center">
  <img src="docs/screenshots/keybloom-demo.gif" alt="KeyBloom app: keys lighting up, switching profiles, and opening Settings" width="720">
</p>

## Screenshots

| Profile | Settings |
| :---: | :---: |
| ![Profile page](docs/screenshots/profile-productivity.png) | ![Settings page](docs/screenshots/settings.png) |

| Button actions | Rotary actions |
| :---: | :---: |
| ![Button action editor](docs/screenshots/editor-buttons.png) | ![Rotary action editor](docs/screenshots/editor-rotary.png) |

<p align="center">
  <img src="docs/screenshots/connection.png" alt="Connection window" width="420">
</p>

The app screenshots use sample profiles.

## Hardware

A 75 × 75 mm PCB with an ESP32-C3 SuperMini, six mechanical switches, and two rotary encoders. The images below are 3D renders.

| Top view | Side view |
| :---: | :---: |
| ![Top view](docs/hardware/top.png) | ![Side view showing the spacers and base plate](docs/hardware/side.png) |

| Exploded view | Battery and charger |
| :---: | :---: |
| ![Exploded view](docs/hardware/exploded.png) | ![Battery, TP4056 charger, power switch, and wiring on the base plate](docs/hardware/inside.png) |

<p align="center">
  <img src="docs/hardware/pcb-back.png" alt="Artwork on the back of the PCB" width="480">
</p>

The battery setup (3.7 V 450 mAh Li-Po, TP4056 charger, and power switch) is a hand-wired modification and is not part of the PCB design. If you copy it, keep the power switch off while the ESP32-C3 is plugged into USB, because USB 5 V can otherwise reach the battery through the 5V pin.

## Features

- 5 profiles, each with 6 buttons and 2 rotary encoders (left, right, click)
- Automatic profile switching by active program
- Separate long-press and double-press actions for buttons and encoder clicks
- Actions: keyboard shortcut, media, system audio, per-program volume, open app/file/folder, URL, text, multi-step macro, switch profile
- On-screen keys that light up when the physical buttons are pressed
- Shortcut recording with presets, including `Fn`-based media keys
- USB auto-detection with verified handshake, heartbeat, and priority over Bluetooth
- BLE scan/connect/disconnect/forget inside KeyBloom, with saved-device reconnect
- Optional standalone Bluetooth keyboard mode that works without the desktop app
- BLE idle power reduction and encoder-1-only deep-sleep wake
- System tray mode, Windows startup integration, and a single running copy
- Automatic saving to `%APPDATA%\KeyBloom\settings.json`, with a backup of the previous save
- KiCad PCB files and ESP32-C3 firmware source included

## Project Structure

- [main.py](./main.py): application entry point and main runtime logic
- [ui/ui_keybloom.py](./ui/ui_keybloom.py): main window layout
- [ui/theme.py](./ui/theme.py): stylesheet shared by dialogs and menus
- [ui/action_editor.py](./ui/action_editor.py): action mapping editor
- [ui/preview_button.py](./ui/preview_button.py): custom keycap preview widget
- [ui/ui_functions.py](./ui/ui_functions.py): borderless window and drag helpers
- [config/settings_manager.py](./config/settings_manager.py): settings load/save and profile serialization
- [input/actions.py](./input/actions.py): action types and device event parsing
- [input/gestures.py](./input/gestures.py): hold-repeat, long press, and double press
- [input/macro.py](./input/macro.py): multi-step macros
- [input/hid_map.py](./input/hid_map.py): mapping sent to the device for standalone keyboard mode
- [input/key_capture.py](./input/key_capture.py): shortcut capture event filter
- [input/shortcut_utils.py](./input/shortcut_utils.py): shortcut normalization helpers
- [serial_tools/port_detector.py](./serial_tools/port_detector.py): serial port auto-detection helpers
- [connection/manager.py](./connection/manager.py): background USB/BLE transport and connection policy
- [connection/dialog.py](./connection/dialog.py): connection and power settings dialog
- [utils/foreground.py](./utils/foreground.py): active program detection
- [utils/single_instance.py](./utils/single_instance.py): prevents a second running copy
- [utils/date_utils.py](./utils/date_utils.py): clock/date formatting helper
- [build.bat](./build.bat): main PyInstaller build script
- [KeyBloom.spec](./KeyBloom.spec): PyInstaller spec file
- [PCB_Macropad/Macropad_PCB](./PCB_Macropad/Macropad_PCB): KiCad project for the macro pad PCB
- [ProgramESP32C3_Macropad/ProgramESP32C3_Macropad.ino](./ProgramESP32C3_Macropad/ProgramESP32C3_Macropad.ino): ESP32-C3 firmware source
- [bluetooth_test](./bluetooth_test): isolated ESP32-C3 BLE communication prototype for Windows 11

## Requirements

- Windows
- Python 3.12+ recommended
- A virtual environment in `.venv`
- ESP32-C3 macro pad firmware that sends serial messages compatible with the app

Install dependencies:

```powershell
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Running From Source

```powershell
.venv\Scripts\python.exe main.py
```

## Runtime Behavior

- When Auto Startup is enabled, Windows launches KeyBloom with a start-minimized flag so the app goes directly to the system tray.
- When the main window is opened manually, the app always starts on Profile 1.
- Shortcut capture uses the Qt event path first and temporarily enables a global keyboard hook while recording, which improves capture for media keys such as `Media Next` and `Media Previous`.
- Serial auto-detect keeps retrying with a reconnect backoff when the ESP32-C3 disconnects or re-enumerates.

## Settings Location

At runtime, the app saves settings to:

```text
%APPDATA%\KeyBloom\settings.json
```

Legacy settings next to the executable or project folder are still readable as fallback.

## Build EXE

Install PyInstaller first:

```powershell
.venv\Scripts\python.exe -m pip install pyinstaller
```

Then run:

```powershell
build.bat
```

Expected output:

```text
dist\KeyBloom.exe
dist\icon.ico
```

`build.bat` also copies `icon.ico` into `dist\` after a successful build.

## Hardware Files

The repository also includes the hardware design files for the macro pad PCB.

- The KiCad project is located in [PCB_Macropad/Macropad_PCB](./PCB_Macropad/Macropad_PCB).
- The PCB design files are already prepared for production and intended for JLCPCB workflow.
- The project includes the schematic, PCB layout, and backup archives generated during board iteration.

## ESP32-C3 Firmware

### Dual USB/BLE setup

Upload `ProgramESP32C3_Macropad/ProgramESP32C3_Macropad.ino` with
**NimBLE-Arduino 2.x** installed. Compilation has been checked with Arduino-ESP32
**3.3.10**, target `esp32:esp32:esp32c3:CDCOnBoot=cdc` (native USB CDC enabled).
Choose the board/USB settings matching your actual hardware. Close Serial Monitor
before connecting KeyBloom. Firmware from v1.1.0 onward works with this app; older serial
firmware and the BLE test firmware do not implement the handshake/control protocol.

Click the connection status in the main window, **Settings → USB / Bluetooth Connection…**, or
**Connection…** in the tray menu.

1. For USB, enable Auto Detect (or enter the COM port manually). KeyBloom verifies
   the device before selecting USB. An open COM port alone is not sufficient.
2. For BLE, click **Scan**, select `KeyBloom-C3`, then **Connect**. Use the KeyBloom
   dialog rather than Windows Bluetooth pairing. The device is saved only after
   the BLE service, control write, and event subscription succeed.
3. Saved devices reconnect on app startup and after an unexpected disconnection.
4. **Disconnect** keeps the device saved and disables reconnect, including after
   an app restart. **Connect** enables it again. **Forget device** removes the saved device.
5. USB takes priority. Removing USB permits BLE reconnect unless manually disconnected.
   A charging cable without an active KeyBloom data connection does not select USB.

The board needs battery/another power source to keep running when USB is removed.
The prototype BLE client must be closed before connecting the desktop app.

### Custom button and rotary actions

- Click a key for its menu (edit, record a shortcut, choose an application, presets, clear),
  or **Edit Rotary Actions…** to edit the left, right, and click actions of both encoders.
- **Press**, **Long press** (held for 0.5 seconds), and **Double press** each have their own
  action. A double press delays the normal press by 0.25 seconds, on that control only.
- Shortcuts and volume repeat while a button is held, unless it has a long or double press.
  Other actions run once per press.
- **App volume** changes one program in the Windows volume mixer. Leave Program empty to
  follow the active program. The program must already have an audio session.
- **Text** preserves whitespace and is typed into the focused application.
- **Media** uses the Windows media session; it is not Spotify-specific.
- **Copy/Paste** copies one action. The profile selector copies the same group of controls
  from another profile. **Export/Import profile** uses a JSON file. Changes made in the
  editor take effect only after **Save Changes**.

A multi-step macro has one step per line and runs from top to bottom, one macro at a time:

```text
key: Ctrl+C
wait: 500
text: Hello\n
open: https://example.com
```

`wait` takes 0 to 60000 milliseconds. In `text`, `\n` is a new line, `\t` a tab, and `\\` a backslash.

### Automatic profiles

In **Settings**, enter program names beside a profile (for example `photoshop, figma`) and
enable **Auto Switch Profile by Program**. The profile changes when one of those programs becomes active.
Other programs keep the current profile, and a manual choice stays until the active program changes.

### Standalone Bluetooth keyboard

This is off by default and needs firmware 2.1.0. It lets KeyBloom type as a normal Bluetooth
keyboard whenever the desktop app is not in control of it.

1. Connect USB and open **USB / Bluetooth Connection… > Standalone keyboard**.
2. Choose the profile to store on the device, then enable **Use as a Bluetooth keyboard**.
   The device restarts.
3. Pair `KeyBloom-C3` in the Bluetooth settings of the computer or phone.

Only shortcuts, media keys, and system volume work in this mode. Text, macros, applications,
long press, double press, and profile switching need the desktop app. The stored mapping is
updated whenever the app is connected over USB.

Pairing uses no PIN because the device has no display. The mode switch, the stored mapping,
and **Remove all pairings** are accepted over USB only.

### Power and wake-up behavior

- Default: after **60 seconds** of physical inactivity, request longer BLE connection
  intervals/slave latency and slower advertising when disconnected. The central
  (Windows) can negotiate different connection parameters.
- Stock Arduino-ESP32 3.3.10 in this environment has `CONFIG_PM_ENABLE` and
  `CONFIG_BT_CTRL_MODEM_SLEEP` disabled. This build reduces CPU speed to **80 MHz**
  while idle and restores **160 MHz** on activity/USB. It does **not** claim connected
  automatic light-sleep. Custom cores with compatible PM/modem-sleep/tickless-idle
  support can use the guarded PM configuration in the sketch.
- Default: after **600 seconds**, enter deep sleep and disconnect BLE. This also
  applies when advertising without a connected client. Active USB heartbeat prevents sleep.
- **Only clicking encoder 1 (GPIO 5) wakes from deep sleep.** Rotation and other
  buttons do not wake it. The complete wake click, including hold/repeat, is consumed;
  release it before using encoder 1 again.
- KeyBloom reconnects to a waking saved device unless Disconnect was selected.
  A sleeping board cannot be woken by the app's Connect button. Click encoder 1 first.
- USB plug-in wake depends on the board's power/reset wiring; do not assume it wakes
  an already battery-powered sleeping board. Use encoder 1 if needed.
- Change timings or disable deep sleep with **Save power settings**. Settings are saved
  in AppData and sent on connection; firmware persists changed power settings in NVS.
- Sleep status is shown when the firmware's notification reaches the app. A silent
  disconnect cannot reliably be identified as sleep. Reconnect scanning backs off to 30 seconds.

Hardware verification is still required: measure board current in active/idle/deep-sleep
states, confirm GPIO 5 remains pulled high when released, exercise wake/reconnect and
USB hot-plug, and check that LED/regulator consumption meets your battery-life needs.
Do not infer battery life from firmware sleep mode alone.

### Protocol and validation

BLE name/service/event UUID remain compatible with the prototype. Production adds
the writable control characteristic `7c3a0003-8f6e-4d4b-a8f3-6f8f9c1b0001`.

- USB: `KB HELLO <session>` → `KB READY <session>`.
- Heartbeat every second: `KB PING <session>` → `KB PONG <session>`; 3-second lease.
- Graceful release: `KB BYE <session>`.
- Power configuration: `KB POWER <0|1> <idle_seconds> <sleep_seconds>` over USB or BLE.
- Before deep sleep: BLE notification `KB SLEEP` (best effort).
- Press/release events: `KB MODE 1` over USB or BLE; the reply is `KB INFO <version> <keyboard mode 0|1>`.
  In keyboard mode the app repeats it over BLE every 20 seconds and sends `KB BYE` when it lets go.
- USB only: `KB HID <0|1>`, `KB KEYS <60 hex digits>`, and `KB UNPAIR`.

Run desktop policy tests and the isolated UI smoke check:

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
.venv\Scripts\python.exe tests\smoke_ui.py
```

The ESP32-C3 firmware is already included in the repository:

- Firmware source: [ProgramESP32C3_Macropad/ProgramESP32C3_Macropad.ino](./ProgramESP32C3_Macropad/ProgramESP32C3_Macropad.ino)
- The desktop app expects the board firmware to send serial messages that match the event format documented below.

## Serial Event Format

Firmware 2.1.0 sends press and release events after the app requests them with `KB MODE 1`:

```text
BUTTON 1 DOWN
BUTTON 1 UP
ENC1 RIGHT
ENC1 LEFT
ENC1 BUTTON DOWN
ENC1 BUTTON UP
```

Without that request, and in older firmware, buttons send `BUTTON 1 PRESSED` and
`ENC1 BUTTON PRESSED`, repeated while held. The app accepts both formats, but long press,
double press, and standalone keyboard mode need firmware 2.1.0.

## Notes

- The app stays light while in the tray: windows, dialogs, and heavy modules load only when needed.
- `requirements.txt` is kept intentionally small to match the runtime dependencies.

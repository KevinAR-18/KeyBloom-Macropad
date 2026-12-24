# KeyBloom v2.1.0

## Highlights

KeyBloom v2.1.0 adds long press, double press, macros, per-program volume, automatic profiles, and an optional standalone Bluetooth keyboard mode. The main window now follows the physical layout of the device, and new firmware makes buttons and encoders more responsive and reliable.

## New Features

- **Long press and double press:** Each button and encoder click can have separate actions for a press, a long press (0.5 seconds), and a double press.
- **Multi-step macros:** Combine shortcuts, text, delays, and opening apps or links in one action.
- **Per-program volume:** Change or mute one program in the Windows volume mixer, or whichever program is active.
- **Automatic profiles:** Switch profile when a chosen program becomes active.
- **Standalone Bluetooth keyboard:** KeyBloom can type shortcuts, media keys, and system volume without the desktop app, including on phones and other computers. This is off by default and is configured over USB.

## Interface

- The main window matches the device: encoders at the top, buttons 1-2-3 above 4-5-6. Controls light up when used on the device.
- Both encoders and their actions are visible on the profile page. Click one to edit it.
- Profile buttons show your custom names and highlight the active profile.
- Connection status is always visible in the main window.
- Light and dark themes across all windows, with an option to follow Windows.
- Changes save automatically. The Save and Load button has been removed.
- All interface text is now in English.

## Fixes

- Settings are written safely with a backup, so an interrupted save no longer loses the configuration.
- Cancelling the application picker keeps the existing shortcut.
- Letting shortcut recording time out keeps the existing action.
- Starting KeyBloom again shows the running window instead of opening a second copy.

## Firmware 2.1.0

- Buttons register a press sooner and wait out contact bounce only on release.
- Encoders are read by interrupts, so fast turns are not missed while the device is busy.
- Bluetooth events that cannot be sent immediately are retried instead of lost.
- Press and release are reported separately, which makes long press and double press possible.

## Updating

1. Install the KeyBloom v2.1.0 desktop app. Existing settings are kept.
2. Upload `ProgramESP32C3_Macropad/ProgramESP32C3_Macropad.ino` (NimBLE-Arduino 2.x, Arduino-ESP32 3.3.10, target `esp32:esp32:esp32c3:CDCOnBoot=cdc`).

The app still works with firmware from v1.1.0 to v2.0.0, but long press, double press, and standalone keyboard mode need firmware 2.1.0. Firmware 2.1.0 also works with older app versions.

## Known Limits

- In standalone keyboard mode, only shortcuts, media keys, and system volume work.
- Bluetooth keyboard pairing uses no PIN because the device has no display.
- A double press delays the normal press by 0.25 seconds on that control.
- This release has been checked with automated tests and a firmware build. It has not yet been verified on hardware.

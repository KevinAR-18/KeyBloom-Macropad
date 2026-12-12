# KeyBloom v2.0.0

## Highlights

KeyBloom v2.0.0 introduces complete system tray disconnect notifications alongside a major Lyricfy-inspired architecture, memory, CPU, and packaging optimization pass.

## New Features

- **USB & Bluetooth Disconnect Notifications:** Native tray notifications when an active USB or Bluetooth Low Energy (BLE) connection drops unexpectedly.
- **Dedicated BLE Deep Sleep Notification:** Displays a clear **KeyBloom — Sleeping** tray notification when the ESP32-C3 enters deep sleep (`KB SLEEP`), reminding you to click encoder 1 to wake.
- **Manual Disconnect Confirmation:** Clicking **Disconnect** or **Forget device** while connected shows a clean manual disconnect notification (with no spurious notifications if already disconnected).
- **Smart Notification Hygiene:** Switching from BLE to USB suppresses redundant BLE disconnect toasts so only the USB **Connected** notification appears, and normal app shutdown never emits disconnect notifications.

## Performance, Memory & Packaging Optimizations

- **Tray-First Lazy Architecture:** Starting with `--start-minimized` (Windows autostart) now runs a headless `KeyBloomRuntime` with zero `MainWindow` widgets and defers UI, dialog, and hardware-action imports until actually needed.
- **Removed `resources_rc.py` (2.26 MB):** Replaced compiled Qt resource blobs (which embedded unused `bg.png` and `bg3.png`) with direct on-demand loading of `images/bg2.png` and title icons; the decoded background pixmap is released whenever the window is minimized to the tray.
- **Lightweight Pure-Python Main UI:** Replaced the 3,950-line generated `ui/ui_keybloom.py` (264 `QWidget`s, 108 per-widget stylesheets, 5 duplicate profile pages) with a compact single-template profile view (~55 `QWidget`s, 1 consolidated stylesheet) while keeping the exact same visual look and layout.
- **Lazy Dialogs & Cached Rendering:** `ConnectionDialog` and `ActionEditor` are created only when opened and destroyed on close; `TransparentKeycapPreview` caches static paints and allocates animations lazily; slot font fitting uses `QFont` + `(text, width)` caching instead of reparsing QSS.
- **Lower Idle CPU Usage:**
  - `ConnectionWorker` uses an event-driven `_WakeupQueue` and deadline-based waiting instead of 10 Hz busy polling while idle/on BLE, plus adaptive USB polling and single-pass COM port scoring.
  - Title bar clock uses an adaptive single-shot timer aligned to minute boundaries instead of waking every second.
  - Spotify volume rotary ticks reuse the cached COM session directly without enumerating Windows processes via `psutil.process_iter`, and negatively cache misses briefly when Spotify is closed.
- **Leaner Single-File Executable:** `build.bat` now builds from `KeyBloom.spec` with `optimize=1`, `upx=False`, and strips >45 MB of unused Qt modules (`opengl32sw`, `Qt6Quick`, `Qt6Qml`, `Qt6Pdf`, `Qt6Network`, `Qt6Svg`, `qdirect2d`, unused image plugins, and translations).

## Measured Results

- **Autostart (`--start-minimized`, Python benchmark):** **26.34 MB Private / 51.30 MB RSS** (down from 42.65 MB Private / 73.20 MB RSS — **-38.2% Private RAM**).
- **Main Window Opened (Python benchmark):** **36.32 MB Private / 71.34 MB RSS** with **61 `QWidget`s** (down from 51.02 MB Private / 89.18 MB RSS and **264 `QWidget`s** — **-28.8% Private RAM, -76.9% widgets**).
- **Packaged Executable (`dist/KeyBloom.exe`):** **27.08 MB** (down from **49.4 MB** — **-45.2% size**), running at **28.59 MB Private** in tray-only mode and **36.94 MB Private** with the main window open.

## Compatibility

- Existing `%APPDATA%\KeyBloom\settings.json` files, autostart registry entries, and ESP32-C3 firmware remain 100% compatible without migration or reflashing.

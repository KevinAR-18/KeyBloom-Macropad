"""One background event loop owns both transports; Qt only receives ordered events."""
import asyncio
import queue
import re
import secrets
import time
from types import SimpleNamespace

import serial
from serial.tools import list_ports
from PySide6.QtCore import QObject, QThread, Signal

from serial_tools.port_detector import _score_port

SERVICE_UUID = "7c3a0001-8f6e-4d4b-a8f3-6f8f9c1b0001"
EVENT_UUID = "7c3a0002-8f6e-4d4b-a8f3-6f8f9c1b0001"
CONTROL_UUID = "7c3a0003-8f6e-4d4b-a8f3-6f8f9c1b0001"
MODE_COMMAND = "KB MODE 1"  # asks for DOWN/UP events; firmware before 2.1 ignores it
MODE_RENEW_SECONDS = 20
_INFO_RE = re.compile(r"KB INFO (\S+) ([01])")


def normalize_settings(value):
    value = value if isinstance(value, dict) else {}
    def bounded(key, default, minimum, maximum):
        try:
            return max(minimum, min(maximum, int(value.get(key, default))))
        except (ValueError, TypeError):
            return default
    idle = bounded("idle_seconds", 60, 10, 3600)
    return {
        "address": str(value.get("address", "")),
        "name": str(value.get("name", "KeyBloom-C3")),
        "reconnect": bool(value.get("reconnect", False)),
        "auto_sleep": bool(value.get("auto_sleep", True)),
        "idle_seconds": idle,
        "sleep_seconds": max(idle + 1, bounded("sleep_seconds", 600, 11, 86400)),
        "hid": bool(value.get("hid", False)),
        "hid_profile": str(bounded("hid_profile", 1, 1, 5)),
    }


class _WakeupQueue(queue.Queue):
    """Thread-safe command queue that wakes the worker asyncio loop immediately."""

    def __init__(self):
        super().__init__()
        self._loop = None
        self._event = None

    def bind(self, loop, event):
        self._loop = loop
        self._event = event
        if not self.empty():
            event.set()

    def unbind(self):
        self._loop = None
        self._event = None

    def put(self, item, block=True, timeout=None):
        super().put(item, block=block, timeout=timeout)
        loop = self._loop
        event = self._event
        if loop is not None and event is not None and not loop.is_closed():
            try:
                loop.call_soon_threadsafe(event.set)
            except RuntimeError:
                pass


class ConnectionWorker(QThread):
    event = Signal(str, str, int)  # transport, payload, user selection generation
    connected = Signal(str, str, bool, int)
    disconnected = Signal(str, str, str, int)  # transport, label, reason, generation
    status = Signal(str)
    devices = Signal(object)
    remembered = Signal(str, str, int)
    device_info = Signal(str, bool)  # firmware version, standalone keyboard mode

    def __init__(self, settings, serial_settings, parent=None):
        super().__init__(parent)
        self.commands = _WakeupQueue()
        self.settings = dict(settings)
        self.serial_settings = dict(serial_settings)
        self.stopping = False
        self.port = None
        self.usb_ready = False
        self.buffer = b""
        self.session = ""
        self.opened = self.pong = self.ping = 0
        self.next_usb = 0
        self.failed_ports = {}
        self.ble_task = self.scan_task = None
        self.client = None
        self.ble_epoch = 0
        self._ble_cancel_reason = None
        self._last_usb_activity = 0.0
        self.next_ble = 0
        self.retry = 2
        self.sleeping = False
        self.last_status = ""
        self.generation = 0
        self.successful_connections = set()
        self.keymap = ""

    def report_connected(self, transport, identity, label):
        key = (transport, identity)
        reconnected = key in self.successful_connections
        self.successful_connections.add(key)
        self.connected.emit(transport, label, reconnected, self.generation)

    def report(self, text):
        if text != self.last_status:
            self.last_status = text
            self.status.emit(text)

    def run(self):
        asyncio.run(self.monitor())

    def power_command(self):
        s = self.settings
        return f"KB POWER {int(s['auto_sleep'])} {s['idle_seconds']} {s['sleep_seconds']}"

    def read_info(self, text):
        match = _INFO_RE.fullmatch(text)
        if match:
            self.settings["hid"] = match.group(2) == "1"
            self.device_info.emit(match.group(1), self.settings["hid"])

    def send_usb_command(self, text):
        if not self.usb_ready:
            return
        try:
            self.write_serial(text)
        except (serial.SerialException, OSError) as error:
            self.report(f"USB command failed: {error}")

    def write_serial(self, text):
        self.port.write((text + "\n").encode("ascii"))

    def close_serial(self):
        if self.port:
            try:
                if self.usb_ready:
                    self.write_serial("KB BYE " + self.session)
                self.port.close()
            except (serial.SerialException, OSError):
                pass
        self.port = None
        self.usb_ready = False
        self.buffer = b""

    async def cancel_ble(self, reason=None):
        self.ble_epoch += 1
        self._ble_cancel_reason = reason
        if self.ble_task:
            self.ble_task.cancel()
            await asyncio.gather(self.ble_task, return_exceptions=True)
            self.ble_task = None
        self._ble_cancel_reason = None
        self.client = None

    async def scan(self):
        try:
            from bleak import BleakScanner
            results = await BleakScanner.discover(timeout=5, return_adv=True)
            devices = []
            for device, adv in results.values():
                if SERVICE_UUID in [u.lower() for u in adv.service_uuids]:
                    devices.append((device.address, adv.local_name or device.name or "KeyBloom-C3"))
            self.devices.emit(devices)
            if not self.usb_ready and not self.client:
                self.report(f"Scan complete — {len(devices)} device(s)")
        except Exception as error:
            self.devices.emit([])
            if not self.usb_ready:
                self.report(f"Bluetooth scan unavailable: {error}")

    async def hold_ble(self, client, disconnected):
        """Wait for the link to drop; in keyboard mode, keep renewing the app's claim."""
        try:
            while not disconnected.is_set():
                await client.write_gatt_char(CONTROL_UUID, MODE_COMMAND.encode(), response=True)
                try:
                    await asyncio.wait_for(disconnected.wait(), MODE_RENEW_SECONDS)
                except asyncio.TimeoutError:
                    if not self.settings["hid"]:
                        await disconnected.wait()
        except asyncio.CancelledError:
            if self.settings["hid"]:
                # Windows keeps a paired link open, so hand the keys back explicitly.
                try:
                    await asyncio.wait_for(
                        client.write_gatt_char(CONTROL_UUID, b"KB BYE", response=True), 1
                    )
                except Exception:
                    pass
            raise

    async def find_ble(self, address):
        from bleak import BleakScanner
        from bleak.backends.device import BLEDevice

        device = await BleakScanner.find_device_by_address(address, timeout=5)
        if device is None and self.settings["hid"]:
            # Windows may hide advertisements from a keyboard it is already connected to.
            advertisement = SimpleNamespace(bluetooth_address=int(address.replace(":", ""), 16))
            details = SimpleNamespace(adv=advertisement, scan=None)
            device = BLEDevice(address, self.settings["name"], details)
        return device

    async def connect_ble(self, address, epoch):
        connected_name = ""
        try:
            from bleak import BleakClient
            if not self.sleeping:
                self.report("BLE searching / reconnecting…")
            device = await self.find_ble(address)
            if device is None:
                raise RuntimeError("Saved device not found; click encoder 1 if sleeping")
            disconnected = asyncio.Event()
            async with BleakClient(device, disconnected_callback=lambda _: disconnected.set()) as client:
                if client.services.get_service(SERVICE_UUID) is None:
                    raise RuntimeError("Device is not a KeyBloom service")
                # Production firmware includes control characteristic; reject old test firmware.
                await client.write_gatt_char(CONTROL_UUID, self.power_command().encode(), response=True)
                def notification(_, data):
                    if epoch != self.ble_epoch or self.usb_ready or not self.client:
                        return
                    text = bytes(data).decode("utf-8", errors="replace").strip()
                    if text == "KB SLEEP":
                        self.sleeping = True
                        self.report("Sleeping — click encoder 1 to wake")
                    elif text.startswith("KB "):
                        self.read_info(text)
                    elif len(text) <= 80:
                        self.event.emit("BLE", text, self.generation)
                await client.start_notify(EVENT_UUID, notification)
                if epoch != self.ble_epoch or self.usb_ready:
                    return
                self.client = client
                self.sleeping = False
                self.retry = 2
                name = device.name or self.settings["name"]
                connected_name = name
                self.report_connected("BLE", address, name)
                self.remembered.emit(address, name, self.generation)
                self.report(f"BLE Connected — {name}")
                await self.hold_ble(client, disconnected)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            if not self.usb_ready and not self.sleeping:
                self.report(f"BLE unavailable / reconnecting: {error}")
        finally:
            cancel_reason = self._ble_cancel_reason
            was_connected = bool(connected_name)
            self.client = None
            self.next_ble = time.monotonic() + self.retry
            self.retry = min(30, self.retry * 2)
            if was_connected and not self.stopping:
                if self.sleeping:
                    self.disconnected.emit("BLE", connected_name, "sleep", self.generation)
                elif cancel_reason == "manual":
                    self.disconnected.emit("BLE", connected_name, "manual", self.generation)
                elif cancel_reason in ("usb_handoff", "switch", "stop") or self.usb_ready:
                    pass
                else:
                    self.disconnected.emit("BLE", connected_name, "unexpected", self.generation)
            if not self.stopping and not self.usb_ready and self.sleeping:
                self.report("Sleeping — click encoder 1 to wake")

    async def check_serial(self):
        now = time.monotonic()
        try:
            if self.port is None and now >= self.next_usb:
                self.next_usb = now + 2
                auto_detect = self.serial_settings.get("auto_detect", True)
                preferred = self.serial_settings.get("port", "")
                if not auto_detect and not preferred:
                    return
                if self.failed_ports:
                    self.failed_ports = {
                        dev: until for dev, until in self.failed_ports.items() if until > now
                    }
                candidates = list(list_ports.comports())
                if auto_detect:
                    scored = [
                        (score, p)
                        for p in candidates
                        if (score := _score_port(p, preferred, None)) > 0
                    ]
                    scored.sort(key=lambda item: item[0], reverse=True)
                    candidates = [p for _, p in scored]
                else:
                    candidates = [p for p in candidates if p.device == preferred]
                for candidate in candidates:
                    if self.failed_ports.get(candidate.device, 0) > now:
                        continue
                    self.failed_ports[candidate.device] = now + 15
                    try:
                        port = serial.Serial()
                        port.port = candidate.device
                        port.baudrate = 115200
                        port.timeout = 0
                        port.write_timeout = 0.2
                        port.dtr = True  # Native USB CDC must see a listening host.
                        port.rts = False
                        port.open()
                        self.port = port
                        self.session = secrets.token_hex(8)
                        self.opened = now
                        self._last_usb_activity = now
                        self.ping = 0
                        break
                    except (serial.SerialException, OSError):
                        continue
            if self.port is None:
                return
            if now - self.ping >= 1:
                self.write_serial(("KB PING " if self.usb_ready else "KB HELLO ") + self.session)
                self.ping = now
            chunk = self.port.read(min(self.port.in_waiting, 4096))
            if chunk:
                self._last_usb_activity = now
                self.buffer += chunk
            if len(self.buffer) > 8192:
                raise RuntimeError("Serial buffer exceeded")
            while b"\n" in self.buffer:
                line, self.buffer = self.buffer.split(b"\n", 1)
                text = line.decode("utf-8", errors="replace").strip()
                if text == "KB READY " + self.session and not self.usb_ready:
                    self.usb_ready = True
                    self.pong = now
                    self.failed_ports.pop(self.port.port, None)
                    self.write_serial(self.power_command())
                    self.write_serial(MODE_COMMAND)
                    if self.keymap:
                        self.write_serial("KB KEYS " + self.keymap)
                    await self.cancel_ble(reason="usb_handoff")
                    self.report(f"USB Connected — {self.port.port}")
                    self.report_connected("USB", self.port.port, self.port.port)
                elif text == "KB PONG " + self.session:
                    self.pong = now
                elif self.usb_ready and text.startswith("KB INFO "):
                    self.read_info(text)
                elif self.usb_ready and not text.startswith("KB "):
                    self.event.emit("USB", text, self.generation)
            if (not self.usb_ready and now - self.opened > 4) or (self.usb_ready and now - self.pong > 3):
                raise RuntimeError("USB handshake/heartbeat timeout")
        except (serial.SerialException, OSError, RuntimeError) as error:
            was_ready = self.usb_ready
            port_name = self.port.port if self.port else ""
            self.close_serial()
            if was_ready:
                self.next_ble = 0
                self.report(f"USB disconnected — {error}")
                if not self.stopping:
                    self.disconnected.emit("USB", port_name, "unexpected", self.generation)

    async def monitor(self):
        self.report("Searching for USB / saved BLE device…")
        wakeup = asyncio.Event()
        self.commands.bind(asyncio.get_running_loop(), wakeup)
        try:
            while not self.stopping:
                while not self.commands.empty():
                    command, payload = self.commands.get_nowait()
                    if command == "stop":
                        self.stopping = True
                        break
                    if command == "scan":
                        if self.scan_task is None or self.scan_task.done():
                            if not self.client:
                                await self.cancel_ble()
                            self.scan_task = asyncio.create_task(self.scan())
                    elif command == "serial":
                        was_ready = self.usb_ready
                        port_name = self.port.port if self.port else ""
                        self.close_serial()
                        if was_ready and not self.stopping:
                            self.disconnected.emit("USB", port_name, "manual", self.generation)
                        self.serial_settings = payload
                        self.next_usb = 0
                        self.failed_ports.clear()
                    elif command == "keymap":
                        self.keymap = payload
                        self.send_usb_command("KB KEYS " + payload)
                    elif command == "usb":
                        self.send_usb_command(payload)
                    elif command == "settings":
                        payload, generation = payload
                        self.settings = payload
                        if generation != self.generation:
                            cancel_reason = "manual" if not payload["reconnect"] else "switch"
                            self.generation = generation
                            await self.cancel_ble(reason=cancel_reason)
                            self.sleeping = False
                            self.next_ble = 0
                            self.retry = 2
                        try:
                            if self.usb_ready:
                                self.write_serial(self.power_command())
                            elif self.client:
                                await self.client.write_gatt_char(CONTROL_UUID, self.power_command().encode(), response=True)
                        except Exception as error:
                            self.report(f"Power settings pending reconnect: {error}")
                        if not payload["reconnect"] and not self.usb_ready:
                            self.report("BLE disconnected manually" if payload["address"] else "No saved BLE device — Scan to connect")
                if self.stopping:
                    break
                await self.check_serial()
                if (not self.usb_ready and self.settings["reconnect"] and self.settings["address"]
                        and time.monotonic() >= self.next_ble
                        and (self.scan_task is None or self.scan_task.done())
                        and (self.ble_task is None or self.ble_task.done())):
                    self.ble_task = asyncio.create_task(self.connect_ble(self.settings["address"], self.ble_epoch))
                wakeup.clear()
                if not self.commands.empty():
                    continue
                if self.port is not None:
                    active = (not self.usb_ready) or (time.monotonic() - self._last_usb_activity < 2.0)
                    delay = 0.01 if active else 0.025
                else:
                    now = time.monotonic()
                    deadlines = []
                    if self.serial_settings.get("auto_detect", True) or self.serial_settings.get("port", ""):
                        deadlines.append(max(0.05, self.next_usb - now))
                    if (not self.usb_ready and self.settings["reconnect"] and self.settings["address"]
                            and (self.scan_task is None or self.scan_task.done())
                            and (self.ble_task is None or self.ble_task.done())):
                        deadlines.append(max(0.05, self.next_ble - now))
                    delay = min(min(deadlines), 2.0) if deadlines else 2.0
                try:
                    await asyncio.wait_for(wakeup.wait(), timeout=delay)
                except asyncio.TimeoutError:
                    pass
        finally:
            self.stopping = True
            self.commands.unbind()
            self.close_serial()
            await self.cancel_ble(reason="stop")
            if self.scan_task:
                self.scan_task.cancel()
                await asyncio.gather(self.scan_task, return_exceptions=True)


class ConnectionManager(QObject):
    event = Signal(str)
    connected = Signal(str, str, str)  # transport, device label, connection kind
    disconnected = Signal(str, str, str)  # transport, device label, disconnect reason
    status = Signal(str)
    devices = Signal(object)
    changed = Signal()
    firmware_changed = Signal()

    def __init__(self, settings, serial_settings, parent=None):
        super().__init__(parent)
        self.firmware = ""
        self.usb_connected = False
        self.keymap = ""
        self.settings = normalize_settings(settings)
        self.pending_address = ""
        self.generation = 0
        self.last_status = "Searching…"
        self.worker = ConnectionWorker(self.settings, serial_settings, self)
        self.worker.event.connect(self._event)
        self.worker.connected.connect(self._connected)
        self.worker.disconnected.connect(self._disconnected)
        self.worker.status.connect(self._on_status)
        self.worker.devices.connect(self.devices)
        self.worker.remembered.connect(self._remember)
        self.worker.device_info.connect(self._on_device_info)

    @property
    def is_connected(self):
        return self.last_status.startswith(("USB Connected", "BLE Connected"))

    def _on_device_info(self, firmware, hid):
        self.firmware = firmware
        if self.settings["hid"] != hid:
            self.settings["hid"] = hid
            self.changed.emit()
        self.firmware_changed.emit()

    def set_keymap(self, keymap):
        if keymap != self.keymap:
            self.keymap = keymap
            self.worker.commands.put(("keymap", keymap))

    def set_hid(self, enabled):
        self.worker.commands.put(("usb", f"KB HID {int(enabled)}"))

    def unpair_all(self):
        self.worker.commands.put(("usb", "KB UNPAIR"))

    def _on_status(self, text):
        self.last_status = text
        self.status.emit(text)

    def _event(self, transport, text, generation):
        if transport == "USB" or (generation == self.generation and (self.settings["reconnect"] or self.pending_address)):
            self.event.emit(text)

    def _remember(self, address, name, generation):
        if generation != self.generation:
            return
        if address != self.pending_address and not (address == self.settings["address"] and self.settings["reconnect"]):
            return
        self.settings.update(address=address, name=name, reconnect=True)
        self.pending_address = ""
        self.changed.emit()

    def _connected(self, transport, label, reconnected, generation):
        if transport == "USB":
            self.usb_connected = True
            self.firmware_changed.emit()
        if transport == "BLE":
            if generation != self.generation or not (self.settings["reconnect"] or self.pending_address):
                return
            if self.pending_address:
                self.connected.emit(transport, label, "manual")
                return
        self.connected.emit(transport, label, "reconnect" if reconnected else "auto")

    def _disconnected(self, transport, label, reason, generation):
        if transport == "USB":
            self.usb_connected = False
            self.firmware = ""
            self.firmware_changed.emit()
        if transport == "BLE" and generation != self.generation:
            return
        self.disconnected.emit(transport, label, reason)

    def send_settings(self):
        settings = dict(self.settings)
        if self.pending_address:
            settings.update(address=self.pending_address, reconnect=True)
        self.worker.commands.put(("settings", (settings, self.generation)))

    def connect_device(self, address):
        if address:
            self.generation += 1
            self.pending_address = address
            self.send_settings()

    def disconnect_device(self, forget=False):
        self.generation += 1
        self.pending_address = ""
        self.settings["reconnect"] = False
        if forget:
            self.settings.update(address="", name="KeyBloom-C3")
        self.send_settings()
        self.changed.emit()

    def stop(self):
        self.worker.commands.put(("stop", None))
        self.worker.wait()

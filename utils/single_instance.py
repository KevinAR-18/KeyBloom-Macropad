import sys
import threading

from PySide6.QtCore import QObject, Signal

EVENT_NAME = "Local\\KeyBloom.ShowWindow"
ERROR_ACCESS_DENIED = 5
ERROR_ALREADY_EXISTS = 183
ASFW_ANY = 0xFFFFFFFF
INFINITE = 0xFFFFFFFF
WAIT_OBJECT_0 = 0


class SingleInstance(QObject):
    """Named Windows event that detects a running copy and asks it to show itself."""

    show_requested = Signal()

    def __init__(self, name: str = EVENT_NAME, parent=None):
        super().__init__(parent)
        self._name = name
        self._handle = None
        self._kernel32 = None
        self._thread = None
        self._stopping = False

    def acquire(self, notify_existing: bool = True) -> bool:
        if sys.platform != "win32":
            return True

        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateEventW.argtypes = (
            wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR
        )
        kernel32.CreateEventW.restype = wintypes.HANDLE
        kernel32.SetEvent.argtypes = (wintypes.HANDLE,)
        kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
        kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        kernel32.WaitForSingleObject.restype = wintypes.DWORD
        self._kernel32 = kernel32

        ctypes.set_last_error(0)
        handle = kernel32.CreateEventW(None, False, False, self._name)
        error = ctypes.get_last_error()
        if not handle:
            return error != ERROR_ACCESS_DENIED

        if error == ERROR_ALREADY_EXISTS:
            if notify_existing:
                # Without this Windows only flashes the existing window's taskbar entry.
                ctypes.WinDLL("user32").AllowSetForegroundWindow(wintypes.DWORD(ASFW_ANY))
                kernel32.SetEvent(handle)
            kernel32.CloseHandle(handle)
            return False

        self._handle = handle
        self._stopping = False
        self._thread = threading.Thread(
            target=self._wait_for_requests, name="KeyBloomSingleInstance", daemon=True
        )
        self._thread.start()
        return True

    def _wait_for_requests(self):
        while self._kernel32.WaitForSingleObject(self._handle, INFINITE) == WAIT_OBJECT_0:
            if self._stopping:
                return
            self.show_requested.emit()

    def release(self):
        if self._handle is None:
            return
        self._stopping = True
        self._kernel32.SetEvent(self._handle)
        self._thread.join()
        self._thread = None
        self._kernel32.CloseHandle(self._handle)
        self._handle = None

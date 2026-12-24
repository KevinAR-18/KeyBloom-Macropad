"""Finds which program has focus, for automatic profiles and active-app volume."""
import os
import re
import sys

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def foreground_process() -> str:
    """Return the focused program's lowercase file name, or "" if unknown or KeyBloom."""
    if sys.platform != "win32":
        return ""

    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32")
    kernel32 = ctypes.WinDLL("kernel32")
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel32.QueryFullProcessImageNameW.argtypes = (
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)
    )

    window = user32.GetForegroundWindow()
    if not window:
        return ""
    process_id = wintypes.DWORD()
    user32.GetWindowThreadProcessId(window, ctypes.byref(process_id))
    if not process_id.value or process_id.value == os.getpid():
        return ""
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, process_id.value)
    if not handle:
        return ""
    try:
        path = ctypes.create_unicode_buffer(32768)
        size = wintypes.DWORD(len(path))
        if not kernel32.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size)):
            return ""
        return os.path.basename(path.value).lower()
    finally:
        kernel32.CloseHandle(handle)


def parse_app_names(text: str) -> set[str]:
    """Split "Photoshop, figma.exe" into lowercase executable names."""
    names = (os.path.basename(name.strip().strip('"')).lower() for name in re.split(r"[,;]", text))
    return {name if name.endswith(".exe") else f"{name}.exe" for name in names if name}

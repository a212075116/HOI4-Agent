import ctypes
from ctypes import wintypes
import subprocess
import time

_TH32CS_SNAPPROCESS = 0x00000002
_WM_CLOSE = 0x0010


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", ctypes.c_wchar * 260),
    ]


def pids(image_name: str) -> list[int]:
    """Return sorted active PIDs whose executable filename matches image_name."""
    kernel32 = ctypes.windll.kernel32
    snap = kernel32.CreateToolhelp32Snapshot(_TH32CS_SNAPPROCESS, 0)
    if snap in (-1, 0, wintypes.HANDLE(-1).value):
        return []
    found = []
    target = image_name.casefold()
    entry = _PROCESSENTRY32W()
    entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
    try:
        ok = kernel32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            if entry.szExeFile.casefold() == target:
                found.append(int(entry.th32ProcessID))
            ok = kernel32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snap)
    return sorted(found)


def close(process: subprocess.Popen, timeout: float = 60.0) -> bool:
    """Request graceful shutdown via WM_CLOSE on top-level windows without force-killing."""
    if process.poll() is not None:
        return True
    user32 = ctypes.windll.user32
    target_pid = int(process.pid)
    enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _post_close(hwnd, _lparam):
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if int(pid.value) == target_pid and not user32.GetWindow(hwnd, 4):
            user32.PostMessageW(hwnd, _WM_CLOSE, 0, 0)
        return True

    deadline = time.monotonic() + max(0.0, float(timeout))
    callback = enum_proc(_post_close)
    while process.poll() is None:
        user32.EnumWindows(callback, 0)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        try:
            process.wait(timeout=min(1.0, remaining))
            return True
        except subprocess.TimeoutExpired:
            continue
    return process.poll() is not None

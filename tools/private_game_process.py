"""Launch an optional private desktop without ever activating it."""
import ctypes
from ctypes import wintypes
import subprocess
import uuid

DESKTOP_ALL_ACCESS = 0x01FF
STARTF_USESHOWWINDOW = 0x00000001
SW_HIDE = 0
CREATE_UNICODE_ENVIRONMENT = 0x00000400
WAIT_OBJECT_0 = 0x00000000
WAIT_TIMEOUT = 0x00000102
WAIT_FAILED = 0xFFFFFFFF
INFINITE = 0xFFFFFFFF


class STARTUPINFOW(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("lpReserved", wintypes.LPWSTR),
        ("lpDesktop", wintypes.LPWSTR),
        ("lpTitle", wintypes.LPWSTR),
        ("dwX", wintypes.DWORD),
        ("dwY", wintypes.DWORD),
        ("dwXSize", wintypes.DWORD),
        ("dwYSize", wintypes.DWORD),
        ("dwXCountChars", wintypes.DWORD),
        ("dwYCountChars", wintypes.DWORD),
        ("dwFillAttribute", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("wShowWindow", wintypes.WORD),
        ("cbReserved2", wintypes.WORD),
        ("lpReserved2", ctypes.POINTER(wintypes.BYTE)),
        ("hStdInput", wintypes.HANDLE),
        ("hStdOutput", wintypes.HANDLE),
        ("hStdError", wintypes.HANDLE),
    ]


class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("hProcess", wintypes.HANDLE),
        ("hThread", wintypes.HANDLE),
        ("dwProcessId", wintypes.DWORD),
        ("dwThreadId", wintypes.DWORD),
    ]


def _build_unicode_environment_block(env):
    """Build a sorted, double-NUL-terminated UTF-16LE environment block."""
    if env is None:
        return None
    items = sorted(((str(k), str(v)) for k, v in env.items()), key=lambda kv: kv[0].upper())
    for key, value in items:
        if not key or "\0" in key or "\0" in value or "=" in key[1:]:
            raise ValueError(f"INVALID_ENVIRONMENT_ENTRY:{key!r}")
    block = ("\0".join(f"{key}={value}" for key, value in items) + "\0\0") if items else "\0\0"
    raw = block.encode("utf-16-le")
    return ctypes.create_string_buffer(raw, len(raw))


def _bind_win32_apis():
    """Bind user32 and kernel32 functions with explicit prototypes."""
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.CreateDesktopW.argtypes = (
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
    )
    user.CreateDesktopW.restype = wintypes.HANDLE
    user.CloseDesktop.argtypes = (wintypes.HANDLE,)
    user.CloseDesktop.restype = wintypes.BOOL

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateProcessW.argtypes = (
        wintypes.LPCWSTR,
        wintypes.LPWSTR,
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.BOOL,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.LPCWSTR,
        ctypes.POINTER(STARTUPINFOW),
        ctypes.POINTER(PROCESS_INFORMATION),
    )
    kernel.CreateProcessW.restype = wintypes.BOOL
    kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    kernel.GetExitCodeProcess.restype = wintypes.BOOL
    kernel.TerminateProcess.argtypes = (wintypes.HANDLE, wintypes.UINT)
    kernel.TerminateProcess.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.CloseHandle.restype = wintypes.BOOL
    return user, kernel


class HiddenGame:
    """Manage a private process running on an isolated non-interactive desktop."""

    def __init__(self, argv, cwd, env):
        self.handle = None
        self.desktop = None
        self.pid = None
        self.thread_id = None
        self.returncode = None

        user, kernel = _bind_win32_apis()
        self._close_desktop = user.CloseDesktop
        self._wait_for_single_object = kernel.WaitForSingleObject
        self._get_exit_code_process = kernel.GetExitCodeProcess
        self._terminate_process = kernel.TerminateProcess
        self._close_handle = kernel.CloseHandle

        self.desktop_name = "HOI4Private_" + uuid.uuid4().hex
        self.desktop = user.CreateDesktopW(self.desktop_name, None, None, 0, DESKTOP_ALL_ACCESS, None)
        if not self.desktop:
            raise ctypes.WinError(ctypes.get_last_error())

        thread_handle = None
        try:
            argv_list = [str(part) for part in argv]
            if not argv_list:
                raise ValueError("ARGV_REQUIRED")
            env_block = _build_unicode_environment_block(env)
            cmdline_buf = ctypes.create_unicode_buffer(subprocess.list2cmdline(argv_list))
            desktop_ref = f"WinSta0\\{self.desktop_name}"

            startup = STARTUPINFOW()
            startup.cb = ctypes.sizeof(STARTUPINFOW)
            startup.lpDesktop = desktop_ref
            startup.dwFlags = STARTF_USESHOWWINDOW
            startup.wShowWindow = SW_HIDE

            proc_info = PROCESS_INFORMATION()
            ok = kernel.CreateProcessW(
                argv_list[0],
                cmdline_buf,
                None,
                None,
                False,
                CREATE_UNICODE_ENVIRONMENT,
                env_block,
                str(cwd) if cwd is not None else None,
                ctypes.byref(startup),
                ctypes.byref(proc_info),
            )
            if not ok:
                raise ctypes.WinError(ctypes.get_last_error())

            self.handle = proc_info.hProcess
            thread_handle = proc_info.hThread
            self.pid = int(proc_info.dwProcessId)
            self.thread_id = int(proc_info.dwThreadId)
        except BaseException:
            if thread_handle:
                self._close_handle(thread_handle)
            self._close_handles()
            raise
        if thread_handle:
            self._close_handle(thread_handle)

    def _close_handles(self):
        handle = self.handle
        self.handle = None
        if handle:
            self._close_handle(handle)
        desktop = self.desktop
        self.desktop = None
        if desktop:
            self._close_desktop(desktop)

    def poll(self):
        if self.returncode is not None or not self.handle:
            return self.returncode
        wait_res = self._wait_for_single_object(self.handle, 0)
        if wait_res == WAIT_OBJECT_0:
            exit_code = wintypes.DWORD()
            if not self._get_exit_code_process(self.handle, ctypes.byref(exit_code)):
                err = ctypes.get_last_error()
                self._close_handles()
                raise ctypes.WinError(err)
            self.returncode = int(exit_code.value)
            self._close_handles()
        elif wait_res == WAIT_FAILED:
            err = ctypes.get_last_error()
            self._close_handles()
            raise ctypes.WinError(err)
        return self.returncode

    def wait(self, timeout=None):
        if self.poll() is not None:
            return self.returncode
        ms = INFINITE if timeout is None else max(0, int(timeout * 1000))
        wait_res = self._wait_for_single_object(self.handle, ms)
        if wait_res == WAIT_TIMEOUT:
            raise subprocess.TimeoutExpired("private hoi4.exe", timeout)
        if wait_res == WAIT_FAILED:
            err = ctypes.get_last_error()
            self._close_handles()
            raise ctypes.WinError(err)
        return self.poll()

    def terminate(self):
        if self.poll() is None and self.handle:
            if not self._terminate_process(self.handle, 0):
                err = ctypes.get_last_error()
                if self.poll() is not None:
                    return
                raise ctypes.WinError(err)


def launch_private_game(argv, cwd, env, *, hidden_desktop=False, nosound=False):
    if nosound:
        argv = [*argv, "-nosound"]
    if hidden_desktop:
        return HiddenGame(argv, cwd, env)
    return subprocess.Popen(argv, cwd=cwd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

"""Developer-only read reference for active local-country notifications, no calls."""
import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import struct
from read_live_reference import inspect


def events_reference(pid, host, country):
    host = Path(host).resolve()
    ref = inspect(pid, host)
    base = next(v for p, v in ref["modules"].items() if Path(p).resolve() == host / "hoi4.exe")
    k = c.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.argtypes = (w.DWORD, w.BOOL, w.DWORD)
    k.OpenProcess.restype = w.HANDLE
    k.CloseHandle.argtypes = (w.HANDLE,)
    k.ReadProcessMemory.argtypes = (w.HANDLE, c.c_void_p, c.c_void_p, c.c_size_t, c.POINTER(c.c_size_t))
    handle = k.OpenProcess(0x410, False, pid)
    if not handle:
        raise OSError("REFERENCE_OPEN_FAILED")
    try:
        def read(at, size):
            b = c.create_string_buffer(size)
            used = c.c_size_t()
            if not k.ReadProcessMemory(handle, at, b, size, c.byref(used)) or used.value != size:
                raise OSError("REFERENCE_READ_FAILED")
            return b.raw

        def q(at): return struct.unpack("<Q", read(at, 8))[0]
        def i(at): return struct.unpack("<I", read(at, 4))[0]

        def text(at):
            b = read(at, 32)
            size, cap = struct.unpack_from("<QQ", b, 16)
            if not 0 <= size <= 65536 or cap < size:
                raise ValueError("REFERENCE_TEXT_RANGE")
            return (b[:size] if cap <= 15 else read(struct.unpack_from("<Q", b)[0], size)).decode("utf-8")

        game = q(base + 0x332f260)
        count, data = i(game + 0x56c), q(game + 0x560)
        if count > 1024:
            raise ValueError("REFERENCE_COUNT_RANGE")
        rows = []
        for n in range(count):
            entry = data + n * 0x38
            event, scope = q(entry + 8), q(entry + 0x10)
            if i(scope + 8) != country:
                continue
            if q(event) - base != 0x2999be8:
                raise ValueError("REFERENCE_EVENT_TYPE")
            size, options = i(event + 0x374), q(event + 0x368)
            if not 1 <= size <= 128:
                raise ValueError("REFERENCE_OPTION_COUNT")
            values = []
            for x in range(size):
                option = q(options + x * 8)
                if q(option) - base != 0x2999b48:
                    raise ValueError("REFERENCE_OPTION_TYPE")
                values.append(dict(index=i(option + 0x1f0), localization_key=text(option + 0x178)))
            rows.append(dict(id=i(entry), country=i(scope + 8), event_identifier=text(event + 0x40), options=values))
        return dict(events=rows, pending_count=len(rows), raw=ref["date_window"]["0x468"],
                    scope="independent native rows/IDs/keys only; no game getter or trigger calls")
    finally:
        k.CloseHandle(handle)

"""Developer-only read reference. No game calls or writes; not an Agent API."""
import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import struct
from read_live_reference import inspect


def focus_cost_reference(pid, host, country, ids):
    host = Path(host).resolve()
    ref = inspect(pid, host)
    base = next(v for p, v in ref["modules"].items() if Path(p).resolve() == host / "hoi4.exe")
    k = c.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.argtypes = (w.DWORD, w.BOOL, w.DWORD)
    k.OpenProcess.restype = w.HANDLE
    k.CloseHandle.argtypes = (w.HANDLE,)
    k.ReadProcessMemory.argtypes = (w.HANDLE, c.c_void_p, c.c_void_p, c.c_size_t, c.POINTER(c.c_size_t))
    process = k.OpenProcess(0x410, False, pid)
    if not process:
        raise OSError("REFERENCE_OPEN_FAILED")
    try:
        def read(at, size):
            data = c.create_string_buffer(size)
            used = c.c_size_t()
            if not k.ReadProcessMemory(process, at, data, size, c.byref(used)) or used.value != size:
                raise OSError("REFERENCE_READ_FAILED")
            return data.raw

        def q(at): return struct.unpack("<Q", read(at, 8))[0]
        def i(at): return struct.unpack("<i", read(at, 4))[0]
        def fixed(at): return struct.unpack("<q", read(at, 8))[0]

        def text(at):
            raw = read(at, 32)
            size, cap = struct.unpack_from("<QQ", raw, 16)
            if not 0 < size <= 240 or cap < size:
                raise ValueError("REFERENCE_TEXT_RANGE")
            return (raw[:size] if cap <= 15 else read(struct.unpack_from("<Q", raw)[0], size)).decode("utf-8")

        game = q(base + 0x332f260)
        index = i(q(game + 0x340) + country * 4)
        owner = q(q(game + 0x310) + index * 8)
        manager = q(owner + 0x1380)
        reductions = owner + 0x1390
        mask = i(reductions + 0x14)
        spill = read(reductions + 0x18, 1)[0]
        if not 0 <= mask <= 65535:
            raise ValueError("REFERENCE_REDUCTION_TABLE_RANGE")
        table = q(reductions + 8)
        discounts = {}
        if table:
            for n in range(mask + spill + 2):
                entry = table + n * 48
                if read(entry + 4, 1)[0] == 0 or q(entry + 0x18) == 0:
                    continue
                discounts[text(entry + 8)] = i(entry + 0x28)
        db = q(base + 0x332ef70)
        items, count = q(db + 0x58), i(db + 0x64)
        if len(ids) > 129 or len(set(ids)) != len(ids):
            raise ValueError("REFERENCE_ID_LIMIT")
        durations = {}
        for item_id in ids:
            if type(item_id) is not int or not 0 <= item_id < count:
                raise ValueError("REFERENCE_ID_RANGE")
            item = q(items + item_id * 8)
            if q(item) - base != 0x2739c08:
                raise ValueError("REFERENCE_FOCUS_TYPE")
            name = text(item + 0x18)
            raw = fixed(item + 0x568)
            reduction = discounts.get(name, 0)
            durations[str(item_id)] = dict(name=name, base_days_raw=raw,
                                          reduction_days=reduction, required_days_raw=raw - reduction * 100000)
        return dict(stored_raw=fixed(manager + 0x38), bank_limit_raw=fixed(base + 0x3335368),
                    current_active=bool(q(manager + 0x10)), shared_active=bool(q(manager + 0x18)),
                    political_power_raw=fixed(q(owner + 0xf90) + 0xe0),
                    peace_rate_raw=fixed(base + 0x3335230), war_rate_raw=fixed(base + 0x33352d8),
                    durations=durations)
    finally:
        k.CloseHandle(process)

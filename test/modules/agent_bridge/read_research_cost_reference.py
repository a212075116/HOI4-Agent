"""Read-only independent year/work/parent reference; no native getter calls."""
import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import struct
from read_live_reference import inspect


def research_cost_reference(pid, host, country, ids):
    host = Path(host).resolve(); ref = inspect(pid, host)
    base = next(v for p, v in ref["modules"].items() if Path(p).resolve() == host / "hoi4.exe")
    k = c.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.argtypes = (w.DWORD, w.BOOL, w.DWORD); k.OpenProcess.restype = w.HANDLE
    k.CloseHandle.argtypes = (w.HANDLE,)
    k.ReadProcessMemory.argtypes = (w.HANDLE, c.c_void_p, c.c_void_p, c.c_size_t, c.POINTER(c.c_size_t))
    handle = k.OpenProcess(0x410, False, pid)
    if not handle: raise OSError("REFERENCE_OPEN_FAILED")
    try:
        def read(at, size):
            b = c.create_string_buffer(size); used = c.c_size_t()
            if not k.ReadProcessMemory(handle, at, b, size, c.byref(used)) or used.value != size: raise OSError("REFERENCE_READ_FAILED")
            return b.raw
        def q(at): return struct.unpack("<Q", read(at, 8))[0]
        def i(at): return struct.unpack("<i", read(at, 4))[0]
        def fixed(at): return struct.unpack("<q", read(at, 8))[0]
        def text(at):
            b = read(at, 32); n, cap = struct.unpack_from("<QQ", b, 16)
            if not 0 < n <= 240 or cap < n: raise ValueError("REFERENCE_TEXT_RANGE")
            return (b[:n] if cap <= 15 else read(struct.unpack_from("<Q", b)[0], n)).decode("utf-8")
        game = q(base + 0x332f260); raw = i(game + 0x468)
        owner = q(q(game + 0x310) + i(q(game + 0x340) + country * 4) * 8); status = q(owner + 0xf60)
        count, items = i(status + 0x94), q(status + 0x88)
        if not 1 <= count <= 4096 or len(ids) > 272: raise ValueError("REFERENCE_COUNT_RANGE")
        names = {}
        for n in range(count):
            tech = q(items + n * 8); definition = q(tech + 0x160)
            if q(tech) - base != 0x2974ee0 or q(definition) - base != 0x293c2e0: raise ValueError("REFERENCE_TYPE")
            if read(definition + 0x40, 1)[0]: names[text(definition + 0x10)] = (tech, definition)
        factor = fixed(base + 0x3332ba0); rows = {}
        def parent(definition, required):
            name = text(definition + 0x10); tech, _ = names[name]
            return dict(id=i(definition + 0x38), name=name, completed_level=i(tech + 0x174), required_level=required, satisfied=i(tech + 0x174) >= required)
        for identity in ids:
            if type(identity) is not int or not 1 <= identity <= count: raise ValueError("REFERENCE_ID")
            tech = q(items + (identity - 1) * 8); definition = q(tech + 0x160)
            year, level, maximum = i(definition + 0x3d8), i(tech + 0x174), i(definition + 0x3dc)
            cost, progress = fixed(definition + 0x3e0), fixed(tech + 0x198); required = cost * factor // 100000
            previous = q(tech + 0x168); previous_value = None
            if previous:
                p = q(previous + 0x160); previous_value = parent(p, i(p + 0x3dc))
            paths = []; data, length = q(definition + 0x308), i(definition + 0x314)
            if not 0 <= length <= 128: raise ValueError("REFERENCE_PARENT_COUNT")
            for n in range(length):
                path = q(data + n * 8)
                if q(path) - base != 0x2944068: raise ValueError("REFERENCE_PATH_TYPE")
                _, p = names[text(path + 0x38)]; paths.append(parent(p, i(p + 0x3dc)))
            dependencies = []; data, length = q(definition + 0x320), i(definition + 0x32c)
            if not 0 <= length <= 128: raise ValueError("REFERENCE_DEPENDENCY_COUNT")
            for n in range(length):
                at = data + n * 48; _, p = names[text(at)]; dependencies.append(parent(p, i(at + 0x28)))
            rows[str(identity)] = dict(template_start_year=year, current_level=level, max_level=maximum,
                calendar_days_ahead=max(0, (year + level) * 365 - (raw - 43800000) // 24),
                base_research_cost_raw=str(cost), base_work_factor_raw=str(factor), required_work_raw=str(required),
                stored_work_raw=str(progress), remaining_work_raw=str(max(0, required - progress)),
                work_fraction_raw=str(min(progress, required) * 100000 // required) if required else None,
                requirements=dict(previous_in_runtime_chain=previous_value, any_completed_path_parent=paths, all_explicit_dependencies=dependencies))
        return dict(raw=raw, values=rows, scope="Independent approved native fields and365-day calendar arithmetic; not actual penalty/speed/bonus ETA")
    finally:
        k.CloseHandle(handle)

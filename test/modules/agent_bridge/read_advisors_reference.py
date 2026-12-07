"""Independent read-only catalog/installed/base cost/template reference, no getters."""
import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import struct
from read_live_reference import inspect


def advisors_reference(pid, host, country, ids):
    host = Path(host).resolve()
    ref = inspect(pid, host)
    base = next(v for p, v in ref["modules"].items() if Path(p).resolve() == host / "hoi4.exe")
    k = c.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.argtypes = (w.DWORD, w.BOOL, w.DWORD); k.OpenProcess.restype = w.HANDLE
    k.CloseHandle.argtypes = (w.HANDLE,)
    k.ReadProcessMemory.argtypes = (w.HANDLE, c.c_void_p, c.c_void_p, c.c_size_t, c.POINTER(c.c_size_t))
    handle = k.OpenProcess(0x410, False, pid)
    if not handle:
        raise OSError("REFERENCE_OPEN_FAILED")
    try:
        def read(at, size):
            data = c.create_string_buffer(size); used = c.c_size_t()
            if not k.ReadProcessMemory(handle, at, data, size, c.byref(used)) or used.value != size:
                raise OSError("REFERENCE_READ_FAILED")
            return data.raw
        def q(at): return struct.unpack("<Q", read(at, 8))[0]
        def u(at): return struct.unpack("<I", read(at, 4))[0]
        def fixed(at): return struct.unpack("<q", read(at, 8))[0]
        def text(at):
            b = read(at, 32); n, cap = struct.unpack_from("<QQ", b, 16)
            if not 0 <= n <= 240 or cap < n: raise ValueError("REFERENCE_TEXT_RANGE")
            return (b[:n] if cap <= 15 else read(struct.unpack_from("<Q", b)[0], n)).decode("utf-8")
        game = q(base + 0x332f260); index = u(q(game + 0x340) + country * 4)
        owner = q(q(game + 0x310) + index * 8); manager = q(owner + 0xff0)
        if q(manager) - base != 0x298ae18 or q(manager + 8) != owner: raise ValueError("REFERENCE_MANAGER")
        catalog, count = q(manager + 0x40), u(manager + 0x4c)
        hired, hired_count = q(manager + 0x58), u(manager + 0x64)
        if count > 4096 or hired_count > 4096 or len(ids) > 4096: raise ValueError("REFERENCE_COUNT_RANGE")
        installed = {q(hired + n * 8) for n in range(hired_count)}
        registry, types = q(base + 0x332ed90), u(base + 0x332ed9c)
        tokens = {}
        for n in range(10765):
            row = read(base + 0x338d170 + n * 72, 24)
            token, pointer, cap, size = struct.unpack("<I4xQII", row)
            if not 1 < size <= 241 or cap < size: raise ValueError("REFERENCE_TOKEN_RANGE")
            tokens[token] = read(pointer, size - 1).decode("ascii")
        rows = []
        for identity in ids:
            if type(identity) is not int or not 1 <= identity <= count: raise ValueError("REFERENCE_ID_RANGE")
            role = q(catalog + (identity - 1) * 8); character = q(role + 0x10)
            if q(role) - base != 0x29a7d60 or q(character) - base != 0x297ea60 or u(character + 0x68) != country: raise ValueError("REFERENCE_ROLE_OWNER")
            traits = []; data, size = q(role + 0xc8), u(role + 0xd4)
            if size > 128: raise ValueError("REFERENCE_TRAITS_RANGE")
            for n in range(size):
                trait = q(data + n * 8); modifier = trait + 0x98
                if q(modifier) - base != 0x27185f0: raise ValueError("REFERENCE_MODIFIER_TYPE")
                values = []; pairs, amount = q(modifier + 0x10), u(modifier + 0x1c)
                if amount > 4096: raise ValueError("REFERENCE_MODIFIER_RANGE")
                for j in range(amount):
                    kind, raw = u(pairs + j * 16), fixed(pairs + j * 16 + 8)
                    if kind >= types: raise ValueError("REFERENCE_MODIFIER_ID")
                    token = u(registry + kind * 0x78 + 0x70)
                    values.append(dict(modifier_id=kind, raw=str(raw), key=tokens.get(token)))
                traits.append(dict(trait=text(trait + 0x18), values=values))
            rows.append(dict(id=identity, character_ref=format(q(character + 8), "016x"), name=text(character + 0x28), character_key=text(character + 0x48), role=text(role + 0x30), category=text(role + 0x80), installed=role in installed, base_pp_raw=fixed(role + 0xa8), trait_effects=traits))
        return dict(rows=rows, installed_count=hired_count, political_power_raw=fixed(q(owner + 0xf90) + 0xe0),
                    command_power_raw=fixed(owner + 0x1f0), raw=ref["date_window"]["0x468"],
                    scope="native rows/base costs/trait values only; does not independently evaluate dynamic hire-price factors or native conditions")
    finally:
        k.CloseHandle(handle)

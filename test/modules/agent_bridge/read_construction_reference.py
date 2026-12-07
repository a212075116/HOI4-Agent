import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import struct
from read_live_reference import inspect

def construction_reference(pid,host):
    ref=inspect(pid,Path(host).resolve());base=next(v for p,v in ref["modules"].items() if Path(p).resolve()==(Path(host)/"hoi4.exe").resolve())
    k=c.WinDLL("kernel32",use_last_error=True);k.OpenProcess.argtypes=(w.DWORD,w.BOOL,w.DWORD);k.OpenProcess.restype=w.HANDLE
    k.CloseHandle.argtypes=(w.HANDLE,);k.ReadProcessMemory.argtypes=(w.HANDLE,c.c_void_p,c.c_void_p,c.c_size_t,c.POINTER(c.c_size_t))
    h=k.OpenProcess(0x410,False,pid)
    if not h:raise OSError("REFERENCE_PROCESS_UNAVAILABLE")
    try:
        def read(at,n):
            data=c.create_string_buffer(n);used=c.c_size_t()
            if not k.ReadProcessMemory(h,at,data,n,c.byref(used)) or used.value!=n:raise OSError("REFERENCE_READ_FAILED")
            return data.raw
        def q(at):return struct.unpack("<Q",read(at,8))[0]
        def i(at):return struct.unpack("<i",read(at,4))[0]
        def fixed(at):return struct.unpack("<q",read(at,8))[0]
        state=q(base+0x332f260);country=ref["country_id"];raw=i(state+0x468)
        index=i(q(state+0x340)+country*4);owner=q(q(state+0x310)+index*8);production=q(owner+0xf68)
        if q(production)!=base+0x2970708:raise ValueError("REFERENCE_PRODUCTION_TYPE_CHANGED")
        civ=fixed(production+0x378)//100000;mil=fixed(production+0x2b8)//100000
        result=dict(country_id=country,country_tag=ref["country_tag"],raw=raw,civilian_factories=civ-i(production+0x3c0)-i(production+0x3b8),military_factories=mil-i(production+0x300)-i(production+0x2f8),available_civilian_factories=civ-i(production+0x3b0)-i(production+0x398),queue=[],scope="Independent verified-build memory read of native factory getters and production serialization; developer-only")
        count=i(production+0x7c)
        if not 0<=count<=2048:raise ValueError("REFERENCE_QUEUE_SIZE")
        for n in range(count):
            line=q(q(production+0x70)+n*8)
            if q(line)!=base+0x297b958:continue
            building=q(line+0x70)
            if q(building)!=base+0x298a7b8:raise ValueError("REFERENCE_BUILDING_TYPE")
            status=q(building+0x1d8);definition=q(building+0x1e0)
            result["queue"].append(dict(index=n,location=i(status+0x6c),type=i(definition+8),progress_raw=fixed(line+0x38),to_repair=i(line+0x78),assigned_factories=i(line+0x18),speed_raw=fixed(line+0x30),cost_raw=fixed(line+0x28)))
        if state!=q(base+0x332f260) or raw!=i(state+0x468):raise ValueError("REFERENCE_STATE_CHANGED")
        return result
    finally:k.CloseHandle(h)

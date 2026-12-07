import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import struct
from read_live_reference import inspect

def focus_reference(pid,host):
    ref=inspect(pid,Path(host).resolve());base=next(v for p,v in ref["modules"].items() if Path(p).resolve()==(Path(host)/"hoi4.exe").resolve())
    k=c.WinDLL("kernel32",use_last_error=True);k.OpenProcess.argtypes=(w.DWORD,w.BOOL,w.DWORD);k.OpenProcess.restype=w.HANDLE;k.CloseHandle.argtypes=(w.HANDLE,)
    k.ReadProcessMemory.argtypes=(w.HANDLE,c.c_void_p,c.c_void_p,c.c_size_t,c.POINTER(c.c_size_t));h=k.OpenProcess(0x410,False,pid)
    if not h:raise OSError("REFERENCE_PROCESS_UNAVAILABLE")
    try:
        def read(at,n):
            data=c.create_string_buffer(n);used=c.c_size_t()
            if not k.ReadProcessMemory(h,at,data,n,c.byref(used)) or used.value!=n:raise OSError("REFERENCE_READ_FAILED")
            return data.raw
        def q(at):return struct.unpack("<Q",read(at,8))[0]
        def i(at):return struct.unpack("<i",read(at,4))[0]
        def text(at):
            data=read(at,32);size,cap=struct.unpack_from("<QQ",data,16)
            if size>240 or cap<size:raise ValueError("REFERENCE_STRING_INVALID")
            return(data[:size]if cap<=15 else read(struct.unpack_from("<Q",data)[0],size)).decode("utf-8")
        state=q(base+0x332f260);raw=i(state+0x468);country=ref["country_id"];index=i(q(state+0x340)+country*4);owner=q(q(state+0x310)+index*8)
        manager=q(owner+0x1380)
        if q(manager)!=base+0x2739d50:raise ValueError("REFERENCE_FOCUS_MANAGER_TYPE")
        current=q(manager+0x10);name=""
        if current:
            if q(current)!=base+0x2739c08 or q(current+0x160)!=q(owner+0x1370):raise ValueError("REFERENCE_FOCUS_TREE_MISMATCH")
            name=text(current+0x18)
        progress=struct.unpack("<q",read(manager+0x38,8))[0]
        if state!=q(base+0x332f260) or raw!=i(state+0x468):raise ValueError("REFERENCE_CHANGED")
        return dict(country_tag=ref["country_tag"],country_id=country,raw=raw,current_name=name,progress_raw=progress,scope="Independent approved-build focus selection/serialization read; developer-only")
    finally:k.CloseHandle(h)

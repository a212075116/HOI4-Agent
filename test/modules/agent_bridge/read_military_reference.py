import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import struct
from read_live_reference import inspect

def military_reference(pid,host):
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
        units=[];count=i(owner+0x29c)
        if not 0<=count<=4096:raise ValueError("REFERENCE_UNIT_COUNT")
        for n in range(count):
            unit=q(q(owner+0x290)+n*8)
            if q(unit)!=base+0x295a2b0:raise ValueError("REFERENCE_UNIT_TYPE")
            if i(unit+0x1d8)!=country or i(unit+0x1e0)!=country:continue
            place=q(unit+0x1f0)
            if q(place)!=base+0x2971b18:raise ValueError("REFERENCE_PROVINCE_TYPE")
            province=i(place+0xa4)
            # Independent reverse province membership, not only a repeated unit location read.
            members=i(place+0xec)
            if not 0<=members<=4096 or unit not in [q(q(place+0xe0)+j*8) for j in range(members)]:raise ValueError("REFERENCE_PROVINCE_MEMBERSHIP")
            pathcount=i(unit+0x20c)
            if not 0<=pathcount<=4096:raise ValueError("REFERENCE_PATH_COUNT")
            destination=i(q(unit+0x200)+(pathcount-1)*4) if pathcount else 0
            units.append(dict(id=format(q(unit+0x18),"016x"),province=province,destination=destination))
        if state!=q(base+0x332f260) or raw!=i(state+0x468):raise ValueError("REFERENCE_CHANGED")
        return dict(country_id=country,country_tag=ref["country_tag"],raw=raw,units=units,reverse_province_membership_verified=True,scope="Independent approved-build developer-only current-country and reverse-province read")
    finally:k.CloseHandle(h)

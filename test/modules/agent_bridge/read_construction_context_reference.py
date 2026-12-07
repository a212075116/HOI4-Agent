"""Developer-only read-only building serialization reference; no native calls."""
import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import struct
from read_live_reference import inspect

def construction_context_reference(pid,host,ids):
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
        def native_text(at):
            b=read(at,32);length,cap=struct.unpack_from("<QQ",b,16)
            if not 0<length<=4096 or cap<length or cap>1048576:raise ValueError("REFERENCE_STATE_NAME_RANGE")
            return (b[:length]if cap<=15 else read(struct.unpack_from("<Q",b)[0],length)).decode("utf-8")
        def pending_levels(building):
            maximum=0;addition=0
            for offset,count_offset,group in [(0x10,0x1c,False),(0x28,0x34,True)]:
                count=i(building+count_offset)
                if not 0<=count<=2048:raise ValueError("REFERENCE_PENDING_LEVEL_COUNT")
                for index in range(count):
                    line=q(q(building+offset)+index*8)
                    if read(line+0x8c,1)[0]:continue
                    level=struct.unpack("<h",read(line+0x48,2))[0]
                    if level<0:raise ValueError("REFERENCE_NEGATIVE_PENDING_LEVEL")
                    if group:addition+=level
                    else:maximum=max(maximum,level)
            return maximum+addition
        result["locations"]={};result["states"]={}
        for identity in ids:
            node=q(q(state+0x2c8)+identity*8)
            if q(node)-base!=0x2936cc0 or i(node+0xc8)!=country or i(node+0xcc)!=country:raise ValueError("REFERENCE_STATE_OWNER_OR_TYPE")
            status=node+0x120
            if q(status)-base!=0x2999050:raise ValueError("REFERENCE_BUILDING_STATUS_TYPE")
            count=i(status+0x44)
            if not 0<=count<=256:raise ValueError("REFERENCE_BUILDING_COUNT")
            name_address=node+0x38 if q(node+0x48) else node+0xe8 if q(node+0xf8) else q(node+0x30)+0x20
            name=native_text(name_address);used=0
            levels=[]
            for n in range(count):
                b=q(q(status+0x38)+n*8)
                if q(b)-base!=0x298a7b8:raise ValueError("REFERENCE_BUILDING_TYPE")
                level=struct.unpack("<h",read(b+0x40,2))[0]
                levels.append(dict(type=i(b+8),level=level))
                if read(q(b+0x1e0)+0x2c0,1)[0]:used+=level+pending_levels(b)
            result["locations"][str(identity)]=levels
            result["states"][str(identity)]=dict(state_name=name,shared_used_and_reserved=used)
        if state!=q(base+0x332f260) or raw!=i(state+0x468):raise ValueError("REFERENCE_STATE_CHANGED")
        return result
    finally:k.CloseHandle(h)

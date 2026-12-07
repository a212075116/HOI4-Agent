import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import struct
from read_live_reference import inspect

def context_reference(pid,host):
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
        app=q(base+0x332f698);network=q(app+0x6b8)
        def byte(at):return read(at,1)[0]
        values=dict(country_id=country,raw=raw,game_a39=byte(state+0xa39),state_5e4_raw=byte(state+0x5e4),app_save_check_flag=byte(app+0x5e4))
        first=q(network+0x180);second=q(network+0x218);third=q(network+0x248)
        values.update(first_type=hex(q(first)-base),first_8f0=byte(first+0x8f0),first_7b0=hex(q(first+0x7b0)),second_type=hex(q(second)-base),second_32c8=hex(q(second+0x32c8)),second_32b0=hex(q(second+0x32b0)))
        if third:
            values.update(third_type=hex(q(third)-base),third_40=hex(q(third+0x40)),third_48=hex(q(third+0x48)))
            for off in [0x40,0x48]:
                item=q(third+off)
                if item:values["third_"+hex(off)+"_a5"]=byte(item+0xa5)
        return values
    finally:k.CloseHandle(h)

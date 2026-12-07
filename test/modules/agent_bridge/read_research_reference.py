import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import struct
from read_live_reference import inspect


def research_reference(pid, host):
    reference=inspect(pid,Path(host).resolve())
    base=next(value for path,value in reference["modules"].items() if Path(path).resolve()==(Path(host)/"hoi4.exe").resolve())
    kernel=ctypes.WinDLL("kernel32",use_last_error=True)
    kernel.OpenProcess.argtypes=(wintypes.DWORD,wintypes.BOOL,wintypes.DWORD);kernel.OpenProcess.restype=wintypes.HANDLE
    kernel.CloseHandle.argtypes=(wintypes.HANDLE,)
    kernel.ReadProcessMemory.argtypes=(wintypes.HANDLE,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_size_t,ctypes.POINTER(ctypes.c_size_t))
    process=kernel.OpenProcess(0x410,False,pid)
    if not process:raise OSError("REFERENCE_PROCESS_UNAVAILABLE")
    try:
        def read(address,size):
            data=ctypes.create_string_buffer(size);used=ctypes.c_size_t()
            if not kernel.ReadProcessMemory(process,address,data,size,ctypes.byref(used)) or used.value!=size:raise OSError("REFERENCE_READ_FAILED")
            return data.raw
        def q(at):return struct.unpack("<Q",read(at,8))[0]
        def i(at):return struct.unpack("<i",read(at,4))[0]
        def fixed(at):return struct.unpack("<q",read(at,8))[0]
        def typed(at,rva):
            if q(at)!=base+rva:raise ValueError("REFERENCE_TYPE_MISMATCH")
        def text(at):
            data=read(at,32);size,cap=struct.unpack_from("<QQ",data,16)
            if size>240 or cap<size:raise ValueError("REFERENCE_NAME_INVALID")
            return (data[:size] if cap<=15 else read(struct.unpack_from("<Q",data)[0],size)).decode("utf-8")
        state=q(base+0x332f260);raw=i(state+0x468);country=reference["country_id"]
        index=i(q(state+0x340)+country*4)
        if not 0<=index<i(state+0x31c):raise ValueError("REFERENCE_COUNTRY_INDEX_INVALID")
        owner=q(q(state+0x310)+index*8);manager=q(owner+0xf60);typed(manager,0x2974fa0)
        count=i(manager+0xac)
        if not 0<=count<=16:raise ValueError("REFERENCE_SLOT_COUNT_INVALID")
        slots=[]
        for n in range(count):
            slot=q(q(manager+0xa0)+n*8);typed(slot,0x2974f50);active=q(slot+0x18)
            row=dict(slot=n,technology_id=0,technology="",progress_raw=0,bank_raw=fixed(slot+0x20))
            if active:
                typed(active,0x2974ee0);definition=q(active+0x160);typed(definition,0x293c2e0)
                row.update(technology_id=i(definition+0x38),technology=text(definition+0x10),progress_raw=fixed(active+0x198))
            slots.append(row)
        if q(base+0x332f260)!=state or i(state+0x468)!=raw:raise ValueError("REFERENCE_CHANGED_DURING_READ")
        return dict(pid=pid,country_id=country,country_tag=reference["country_tag"],raw=raw,slots=slots,scope="Independent external read of verified command/serialization fields; developer-only, not an Agent memory API")
    finally:kernel.CloseHandle(process)

if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser();p.add_argument("--pid",type=int,required=True);p.add_argument("--host",type=Path,required=True);a=p.parse_args()
    print(json.dumps(research_reference(a.pid,a.host),sort_keys=True))

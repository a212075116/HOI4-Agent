import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import struct
from read_live_reference import inspect

def inventory_reference(pid,host):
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
        from decimal import Decimal
        production=q(owner+0xf68);pool=production+0x200
        if q(production)!=base+0x2970708 or q(pool)!=base+0x2749270:raise ValueError("REFERENCE_INVENTORY_TYPE")
        n=i(pool+0x2c);items=q(pool+0x20)
        if not 0<=n<=4096:raise ValueError("REFERENCE_INVENTORY_COUNT")
        rows=[]
        for j in range(n):
            variant=q(items+j*16)
            if q(variant)!=base+0x2951608:raise ValueError("REFERENCE_VARIANT_TYPE")
            name=text(variant+0x28)
            if not name:name=text(q(variant+0x3f0)+0x18)
            raw_amount=struct.unpack("<q",read(items+j*16+8,8))[0]
            rows.append(dict(equipment_id=format(q(variant+8),"016x"),equipment=name,amount_raw=str(raw_amount),quantity=format(Decimal(raw_amount)/Decimal(100000),".5f")))
        if state!=q(base+0x332f260) or raw!=i(state+0x468):raise ValueError("REFERENCE_CHANGED")
        return dict(country_id=country,country_tag=ref["country_tag"],raw=raw,entries=rows,raw_per_equipment_unit=100000,scope="Independent approved-build own CProductionStatus equipments pool; excludes special pools and deployed equipment")
    finally:k.CloseHandle(h)

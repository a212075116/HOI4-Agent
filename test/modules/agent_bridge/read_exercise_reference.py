import ctypes as c
from ctypes import wintypes as w
import struct
from pathlib import Path
from read_live_reference import inspect
from read_military_reference import military_reference

def exercise_reference(pid,host):
    ref=inspect(pid,Path(host).resolve());base=next(v for p,v in ref['modules'].items()if Path(p).resolve()==(Path(host)/'hoi4.exe').resolve())
    k=c.WinDLL('kernel32',use_last_error=True);k.OpenProcess.argtypes=(w.DWORD,w.BOOL,w.DWORD);k.OpenProcess.restype=w.HANDLE;k.ReadProcessMemory.argtypes=(w.HANDLE,c.c_void_p,c.c_void_p,c.c_size_t,c.POINTER(c.c_size_t));k.CloseHandle.argtypes=(w.HANDLE,);h=k.OpenProcess(0x410,False,pid)
    if not h:raise OSError('REFERENCE_EXERCISE_PROCESS')
    try:
        def read(at,n):
            data=c.create_string_buffer(n);used=c.c_size_t()
            if not k.ReadProcessMemory(h,at,data,n,c.byref(used))or used.value!=n:raise OSError('REFERENCE_EXERCISE_READ')
            return data.raw
        def q(at):return struct.unpack('<Q',read(at,8))[0]
        def i(at):return struct.unpack('<i',read(at,4))[0]
        def fixed(at):return struct.unpack('<q',read(at,8))[0]
        state=q(base+0x332f260);raw=i(state+0x468);country=ref['country_id'];index=i(q(state+0x340)+country*4);owner=q(q(state+0x310)+index*8)
        levels_count=i(base+0x333950c)
        if not 0<levels_count<=32:raise ValueError('REFERENCE_XP_LEVEL_COUNT')
        thresholds=[fixed(q(base+0x3339500)+n*8)for n in range(levels_count)]
        count=i(owner+0x29c)
        if not 0<=count<=4096:raise ValueError('REFERENCE_EXERCISE_UNIT_COUNT')
        rows=[]
        for n in range(count):
            unit=q(q(owner+0x290)+n*8)
            if q(unit)-base!=0x295a2b0:raise ValueError('REFERENCE_EXERCISE_UNIT_TYPE')
            if i(unit+0x1d8)!=country or i(unit+0x1e0)!=country:continue
            number=i(unit+0x3ec)
            if not 0<=number<=4096:raise ValueError('REFERENCE_XP_MANPOWER_COUNT')
            manpower=sum(i(q(unit+0x3e0)+j*8+4)for j in range(number));pool=fixed(unit+0x430);mean=pool//manpower if manpower else None
            group=q(unit+0xc0);army=None
            if group:
                if q(group)-base!=0x29522b0 or i(group+0x3c)!=country:raise ValueError('REFERENCE_EXERCISE_ARMY')
                members=i(group+0x5c)
                if not 0<=members<=4096:raise ValueError('REFERENCE_EXERCISE_MEMBERS')
                ids=[format(q(q(q(group+0x50)+j*8)-0xb8+0x18),'016x')for j in range(members)]
                army=dict(id=format(q(group+8),'016x'),member_count=members,member_ids=ids,enabled=bool(read(group+0x19d,1)[0]),until_trained=bool(read(group+0x1a0,1)[0]))
            rows.append(dict(id=format(q(unit+0x18),'016x'),experience=dict(scale=100000,pool_raw=str(pool),manpower=manpower,level_index=sum(t<=(mean or 0)for t in thresholds),per_manpower_raw=str(mean)if mean is not None else None),army=army))
        if state!=q(base+0x332f260)or raw!=i(state+0x468):raise ValueError('REFERENCE_EXERCISE_CHANGED')
        return dict(raw=raw,country_id=country,thresholds=thresholds,units=rows,military=military_reference(pid,host))
    finally:k.CloseHandle(h)

import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import struct
from read_live_reference import inspect

def training_reference(pid,host):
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
        def text(at):
            b=read(at,32);n,cap=struct.unpack_from('<QQ',b,16)
            if not 0<=n<=240 or cap<n:raise ValueError('REFERENCE_TRAINING_NAME')
            return(b[:n]if cap<=15 else read(struct.unpack_from('<Q',b)[0],n)).decode('utf-8')
        def manpower(at):
            count=i(at+0x14)
            if not 0<=count<=4096:raise ValueError('REFERENCE_MP_COUNT')
            return sum(i(q(at+8)+j*8+4)for j in range(count))
        def equipment(at,archetype):
            off=8 if archetype else 0x20;count=i(at+(0x14 if archetype else 0x2c))
            if not 0<=count<=256:raise ValueError('REFERENCE_EQUIPMENT_COUNT')
            rows=[]
            for j in range(count):
                data=q(at+off)+j*16;item=q(data)
                name=text(item+0x18)if archetype else text(item+0x28)or text(q(item+0x3f0)+0x18)
                rows.append(dict(equipment=name,amount_raw=str(fixed(data+8))))
            return rows
        status=q(owner+0xf70)
        if q(status)-base!=0x295fc38:raise ValueError('REFERENCE_DEPLOYMENT_TYPE')
        stateCount=i(owner+0x46c);free=i(owner+0x334)+sum(i(q(q(owner+0x460)+j*8)+0x848)for j in range(stateCount))
        templates=[]
        for j in range(i(owner+0x1c4)):
            item=q(q(owner+0x1b8)+j*8)
            if q(item)-base!=0x294f5b0 or i(item+0x1ec)!=country:raise ValueError('REFERENCE_OWN_TEMPLATE')
            templates.append(dict(index=j,id=format(q(item+8),'016x'),name=text(item+0x20),required_manpower=i(item+0x190),equipment_requirements=equipment(item+0x120,True)))
        groups=[]
        for j in range(i(status+0x54)):
            group=q(q(status+0x48)+j*8)
            if q(group)-base!=0x295e100:raise ValueError('REFERENCE_TRAIN_GROUP')
            row=dict(index=j,id=format(q(group+8),'016x'),template_id=format(q(q(group+0x20)+8),'016x'),province=i(group+0x4c),series=i(group+0x48),lines=[])
            for n in range(i(group+0x84)):
                line=q(q(group+0x78)+n*8);deployment=q(line+0x30)
                if q(line)-base!=0x295e0a8 or q(deployment)-base!=0x295e020:raise ValueError('REFERENCE_TRAIN_LINE')
                row['lines'].append(dict(index=n,id=format(q(line+8),'016x'),training_raw=str(fixed(deployment+0x60)),max_training_raw=str(fixed(deployment+0x68)),manpower_allocated=manpower(deployment+0x70),manpower_need=manpower(deployment+0x90),equipment_allocated=equipment(deployment+0x20,False)))
            groups.append(row)
        result['training']=dict(free_manpower=free,queued_manpower=i(status+0xb8),queue_manpower_limit=i(status+0xbc),templates=templates,queue=groups)
        if state!=q(base+0x332f260) or raw!=i(state+0x468):raise ValueError('REFERENCE_STATE_CHANGED')
        return result
    finally:k.CloseHandle(h)

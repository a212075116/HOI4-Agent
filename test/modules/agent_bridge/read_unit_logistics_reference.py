import ctypes as c
from ctypes import wintypes as w
import struct
from pathlib import Path
from read_live_reference import inspect

def unit_logistics_reference(pid,host):
    ref=inspect(pid,Path(host).resolve());base=next(v for p,v in ref['modules'].items()if Path(p).resolve()==(Path(host)/'hoi4.exe').resolve())
    k=c.WinDLL('kernel32');k.OpenProcess.argtypes=(w.DWORD,w.BOOL,w.DWORD);k.OpenProcess.restype=w.HANDLE;k.ReadProcessMemory.argtypes=(w.HANDLE,c.c_void_p,c.c_void_p,c.c_size_t,c.POINTER(c.c_size_t));k.CloseHandle.argtypes=(w.HANDLE,);h=k.OpenProcess(0x410,False,pid)
    if not h:raise OSError('REFERENCE_LOGISTICS_PROCESS')
    try:
        def read(at,n):
            b=c.create_string_buffer(n);used=c.c_size_t()
            if not k.ReadProcessMemory(h,at,b,n,c.byref(used))or used.value!=n:raise OSError('REFERENCE_LOGISTICS_READ')
            return b.raw
        def q(at):return struct.unpack('<Q',read(at,8))[0]
        def i(at):return struct.unpack('<i',read(at,4))[0]
        def fixed(at):return struct.unpack('<q',read(at,8))[0]
        def text(at):
            b=read(at,32);n,cap=struct.unpack_from('<QQ',b,16)
            if not 0<=n<=256 or cap<n:raise ValueError('REFERENCE_LOGISTICS_STRING')
            return(b[:n]if cap<=15 else read(struct.unpack_from('<Q',b)[0],n)).decode('utf-8')
        state=q(base+0x332f260);raw=i(state+0x468);country=ref['country_id'];owner=q(q(state+0x310)+i(q(state+0x340)+country*4)*8)
        window=i(base+0x3331604)
        if not 0<window<=100000:raise ValueError('REFERENCE_SUPPLY_WINDOW')
        lex=q(base+0x35e1ae0);tokens={hex(t):text(lex+t*32)for t in [0x3a43,0x4ced,0x4cec,0x2ee3]};rows=[]
        count=i(owner+0x29c)
        if not 0<=count<=4096:raise ValueError('REFERENCE_UNIT_COUNT')
        for j in range(count):
            unit=q(q(owner+0x290)+j*8)
            if i(unit+0x1d8)!=country or i(unit+0x1e0)!=country:continue
            if q(unit)-base!=0x295a2b0 or q(unit+0x348)-base!=0x2749270:raise ValueError('REFERENCE_UNIT_GEAR_TYPE')
            template=q(unit+0x3b8);pool=unit+0x348
            if not template or q(template)-base!=0x294f5b0:raise ValueError('REFERENCE_TEMPLATE')
            gear=[];aggregate={};requirements=[]
            for n in range(i(pool+0x2c)):
                at=q(pool+0x20)+n*16;item=q(at);name=text(item+0x28)or text(q(item+0x3f0)+0x18);gear.append(dict(equipment=name,amount_raw=str(fixed(at+8))))
            for n in range(i(pool+0x14)):
                at=q(pool+8)+n*24;aggregate[i(q(at)+0x418)]=fixed(at+16)
            target=template+0x120
            for n in range(i(target+0x14)):
                at=q(target+8)+n*16;item=q(at);required=fixed(at+8);equipped=aggregate.get(i(q(item+0x4d8)+0x418),0)
                requirements.append(dict(equipment=text(item+0x18),required_raw=str(required),equipped_raw=str(equipped),shortfall_raw=str(max(0,required-equipped)),surplus_raw=str(max(0,equipped-required)),fulfillment_ratio_raw=min(100000,equipped*100000//required)if required else 100000))
            maximum=fixed(unit+0x600);stored=fixed(unit+0x610);delivery=fixed(unit+0x40);status=min(100000,max(0,max(delivery,stored//window)))if maximum>0 else 0
            rows.append(dict(id=format(q(unit+0x18),'016x'),template_id=format(q(template+8),'016x'),template_change_in_progress=bool(q(unit+0x3c0)),variants=gear,requirements=requirements,supply=dict(native_status_ratio_raw=status,native_current_factor_raw=str(delivery),native_ratio_accumulator_raw=str(stored),native_max_supply_raw=str(maximum),native_average_divisor=window,has_supply_requirement=maximum>0)))
        if state!=q(base+0x332f260)or raw!=i(state+0x468):raise ValueError('REFERENCE_LOGISTICS_CHANGED')
        return dict(raw=raw,country_id=country,tokens=tokens,units=rows)
    finally:k.CloseHandle(h)

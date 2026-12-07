import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import struct
from read_live_reference import inspect

def production_reference(pid,host):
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
        def fp(at):return struct.unpack("<q",read(at,8))[0]
        def text(at):
            b=read(at,32);n,cap=struct.unpack_from("<QQ",b,16)
            if n>240 or cap<n:raise ValueError("REFERENCE_NAME_INVALID")
            return(b[:n]if cap<=15 else read(struct.unpack_from("<Q",b)[0],n)).decode("utf-8")
        state=q(base+0x332f260);raw=i(state+0x468);country=ref["country_id"];index=i(q(state+0x340)+country*4);owner=q(q(state+0x310)+index*8);production=q(owner+0xf68)
        if q(production)!=base+0x2970708:raise ValueError("REFERENCE_PRODUCTION_TYPE")
        total=fp(production+0x2b8)//100000
        result=dict(country_id=country,country_tag=ref["country_tag"],raw=raw,military_factories=total-i(production+0x300)-i(production+0x2f8),available_military_factories=total-i(production+0x2f0)-i(production+0x2d8),lines=[],scope="Independent approved-build production serializer/command fields; developer-only, not raw model memory API")
        count=i(production+0x64)
        if not 0<=count<=2048:raise ValueError("REFERENCE_LINE_COUNT")
        for n in range(count):
            line=q(q(production+0x58)+n*8)
            if q(line)!=base+0x297bc80:continue
            variant=q(line+0x88)
            if q(variant)!=base+0x2951608:raise ValueError("REFERENCE_VARIANT_TYPE")
            name=text(variant+0x28)
            if not name:name=text(q(variant+0x3f0)+0x18)
            result["lines"].append(dict(line=n,line_id=format(q(line+8),"016x"),equipment_id=format(q(variant+8),"016x"),equipment=name,requested_factories=i(line+0xe8),active_factories=i(line+0x18),produced_raw=fp(line+0x38),speed_raw=fp(line+0x30),cost_raw=fp(line+0x28)))
            count_eff=i(line+0xcc);active=result['lines'][-1]['active_factories']
            if not 0<=active<=count_eff<=150:raise ValueError("REFERENCE_ACTIVE_EFFICIENCY_COUNT")
            values=[fp(q(line+0xc0)+j*8)for j in range(active)]
            if any(not 0<=v<=3276800000 for v in values):raise ValueError("REFERENCE_ACTIVE_EFFICIENCY_RANGE")
            mean=sum(values)//active if active else None
            result['lines'][-1]['speed_semantics']='native_cached_work_rate_not_reload_stable'
            result['lines'][-1]['efficiency']=dict(available=True,active_factory_count=active,scope='active_factories_only',q15_per_percentage_point=32768,ratio_scale=100000,mean_percent_q15_raw=str(mean)if active else None,ratio_raw=mean*100000//3276800 if active else None,inactive_history_included=False)
            resources=[];rn=i(line+0x64)
            if not 0<=rn<=32:raise ValueError("REFERENCE_RESOURCE_COUNT")
            for j in range(rn):
                at=q(line+0x58)+j*32;definition=q(at+8);supplied=fp(at+0x10);missing=fp(at+0x18)
                if q(definition)-base==0x2943b48:
                    if supplied or missing:raise ValueError("REFERENCE_NULL_RESOURCE_AMOUNT")
                    continue
                if q(definition)-base!=0x2951508 or supplied<0 or missing<0:raise ValueError("REFERENCE_LINE_RESOURCE")
                token=i(definition+8);name=text(q(base+0x35e1ae0)+token*32)
                resources.append(dict(type=token,name=name,supplied_raw=str(supplied),shortfall_raw=str(missing),required_raw=str(supplied+missing)))
            result['lines'][-1]['resource_allocation']=dict(available=True,fixed_scale=100000,output_factor_adjustment_raw=fp(line+0xd8),entries=resources)
        if state!=q(base+0x332f260) or raw!=i(state+0x468):raise ValueError("REFERENCE_STATE_CHANGED")
        return result
    finally:k.CloseHandle(h)

import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import struct
from read_live_reference import inspect

def trade_reference(pid,host):
    from observe import observe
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
        consumers=[i(production+offset+0x10)for offset in [0x430,0x448,0x460,0x478,0x490]]
        result['factory_allocation']=dict(available=True,effective_total=result['civilian_factories'],construction=i(production+0x398),unallocated=result['available_civilian_factories'],consumer_goods=consumers[0],special_projects=consumers[1],licensed_production=consumers[2],trade_imports=consumers[3],contract_payments=consumers[4],consumer_goods_modifier_breakdown_complete=False)
        def text(at):
            data=read(at,32);n,cap=struct.unpack_from('<QQ',data,16)
            if not 0<=n<=240 or cap<n:raise ValueError('REFERENCE_LEX_NAME_RANGE')
            return (data[:n]if cap<=15 else read(struct.unpack_from('<Q',data)[0],n)).decode('utf-8')
        resources=q(owner+0x11f8)
        if q(resources)-base!=0x295c4b0:raise ValueError('REFERENCE_COUNTRY_RESOURCE_TYPE')
        merged={};names=['produced_raw','imported_raw','reserved_for_export_raw','exported_raw']
        for column,offset in enumerate([0x28,0x188,0x450,0x5b0]):
            pool=resources+offset
            if q(pool)-base!=0x29515a0:raise ValueError('REFERENCE_POOL_TYPE')
            count=i(pool+0x14)
            if not 0<=count<=32:raise ValueError('REFERENCE_POOL_COUNT')
            for j in range(count):
                at=q(pool+8)+j*16;amount=fixed(at);token=i(at+8);name=text(q(base+0x35e1ae0)+token*32)
                if name=='none':continue
                row=merged.setdefault(token,dict(type=token,name=name));row[names[column]]=str(amount)
        result['resources']=dict(available=True,fixed_scale=100000,scope='current_country_native_pools',balance_complete=False,pool_semantics="native_cached_totals_not_reload_stable",trade_actions_available=observe(pid).get("capabilities",{}).get("trade",{}).get("import_available",False),entries=[merged[t]for t in sorted(merged)])
        count=i(resources+0x74c)
        if not 0<=count<=512:raise ValueError('REFERENCE_IMPORT_COUNT')
        result['contracts']=[]
        for j in range(count):
            contract=q(q(resources+0x740)+j*8)
            if q(contract)-base!=0x295c410:raise ValueError('REFERENCE_IMPORT_TYPE')
            source=q(contract+0x80);definition=q(contract+0x90)
            if q(source)-base!=0x295c4b0 or q(definition)-base!=0x2951508:raise ValueError('REFERENCE_IMPORT_OWNER_RESOURCE')
            result['contracts'].append(dict(seller_id=i(source+0x20),buyer_id=i(contract+0x88),resource_type=i(definition+8),requested_factories=i(contract+0xe0),allocated_factories=i(contract+0xe4)))
        if state!=q(base+0x332f260) or raw!=i(state+0x468):raise ValueError("REFERENCE_STATE_CHANGED")
        return result
    finally:k.CloseHandle(h)

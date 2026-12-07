import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import struct
from read_live_reference import inspect

def ordinary_reference(pid,host,options):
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
        from read_military_reference import military_reference
        own_places={u["province"] for u in military_reference(pid,host)["units"]}
        count=i(state+0x2bc);items=q(state+0x2b0)
        if not 0<count<100000:raise ValueError("REFERENCE_PROVINCE_COUNT")
        def province(identity):
            if not 0<identity<count:raise ValueError("REFERENCE_PROVINCE_ID")
            obj=q(items+identity*8)
            if q(obj)!=base+0x2971b18 or i(obj+0xa4)!=identity:raise ValueError("REFERENCE_PROVINCE_TYPE_OR_ID")
            return obj
        def edges(obj):
            geometry=q(obj+0xb8);n=i(geometry+0x7c);array=q(geometry+0x70)
            if not 0<=n<=128:raise ValueError("REFERENCE_EDGE_COUNT")
            return [(i(array+j*0x30+8),read(array+j*0x30+0x10,1)[0]) for j in range(n)]
        rows=[]
        for option in options:
            src=province(option["from"]);dst=province(option["target"])
            if (option["target"],option["edge_kind"]) not in edges(src):raise ValueError("REFERENCE_EDGE_MISSING")
            local=q(dst+0xc0);owner_id=0
            if local:
                if q(local)!=base+0x2936cc0:raise ValueError("REFERENCE_STATE_TYPE")
                owner_id=i(local+0xc8)
            row=dict(unit=option["unit"],**{"from":option["from"]},target=option["target"],edge_kind=option["edge_kind"],owner=owner_id,controller=i(dst+0x188),occupied_by_own_unit=option["target"] in own_places)
            known=False;enemy=False;controller=row["controller"]
            if controller==country:known=True
            elif 0<controller<=4096:
                target_index=i(q(state+0x340)+controller*4);diplomacy=q(owner+0xf88)
                if 0<=target_index<i(diplomacy+0x14):
                    relation=q(q(diplomacy+8)+target_index*8)
                    if q(relation)==base+0x2960b10:
                        war=q(relation+0x2e8);known=True;enemy=bool(war) and read(war+0x49,1)[0]==0
            row.update(relationship_known=known,at_war_with_controller=enemy)
            if option["legal_attack"] and not(known and enemy and row["edge_kind"]==0):raise ValueError("REFERENCE_ATTACK_CONTEXT_INVALID")
            if option["legal_move"] and not(row["owner"]==country and controller==country and row["edge_kind"]==0):raise ValueError("REFERENCE_FRIENDLY_CONTEXT_INVALID")
            if any(option[k]!=v for k,v in row.items() if k in option):raise ValueError("REFERENCE_CONTEXT_MISMATCH")
            row["reverse_edge_present"]=any(identity==option["from"] for identity,kind in edges(dst));rows.append(row)
        if state!=q(base+0x332f260) or raw!=i(state+0x468):raise ValueError("REFERENCE_CHANGED")
        return dict(country_id=country,raw=raw,options=rows,scope="Independent approved-build public map adjacency/ownership and reverse-edge read; native legality not reimplemented")
    finally:k.CloseHandle(h)

import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import struct
from read_live_reference import inspect

def cancel_reference(pid,host):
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
        def fixed(at):return struct.unpack("<q",read(at,8))[0]
        def text(at):
            data=read(at,32);size,cap=struct.unpack_from("<QQ",data,16)
            if size>240 or cap<size:raise ValueError("REFERENCE_STRING_INVALID")
            return(data[:size]if cap<=15 else read(struct.unpack_from("<Q",data)[0],size)).decode("utf-8")
        state=q(base+0x332f260);raw=i(state+0x468);country=ref["country_id"];index=i(q(state+0x340)+country*4);owner=q(q(state+0x310)+index*8)
        units=[];inputs=[];count=i(owner+0x29c)
        if not 0<=count<=4096:raise ValueError("REFERENCE_UNIT_COUNT")
        for n in range(count):
            unit=q(q(owner+0x290)+n*8)
            if q(unit)!=base+0x295a2b0:raise ValueError("REFERENCE_UNIT_TYPE")
            if i(unit+0x1d8)!=country or i(unit+0x1e0)!=country:continue
            place=q(unit+0x1f0)
            if q(place)!=base+0x2971b18:raise ValueError("REFERENCE_PROVINCE_TYPE")
            province=i(place+0xa4)
            # Independent reverse province membership, not only a repeated unit location read.
            members=i(place+0xec)
            if not 0<=members<=4096 or unit not in [q(q(place+0xe0)+j*8) for j in range(members)]:raise ValueError("REFERENCE_PROVINCE_MEMBERSHIP")
            pathcount=i(unit+0x20c)
            if not 0<=pathcount<=4096:raise ValueError("REFERENCE_PATH_COUNT")
            destination=i(q(unit+0x200)+(pathcount-1)*4) if pathcount else 0
            cache=q(unit+0x138);strength=fixed(unit+0x420);organization=fixed(unit+0x428);strength_max=max(100,fixed(cache+0x288));organization_max=max(100,fixed(cache+0x280))
            if any(abs(v)>10**12 for v in [strength,organization,strength_max,organization_max]):raise ValueError("REFERENCE_RATIO_RANGE")
            ready=dict(available=True,strength_ratio_raw=max(0,min(100000,strength*100000//strength_max)),organization_ratio_raw=max(0,min(100000,organization*100000//organization_max)))
            combats=i(unit+0x1b4)
            if not 0<=combats<=128:raise ValueError("REFERENCE_COMBAT_COUNT")
            can=read(unit+0x24c,1)[0]==0 and read(unit+0x2ae,1)[0]==0
            transport=q(unit+0x2f8)
            if transport and i(transport+0x24)!=0:can=False
            memberships=[]
            for j in range(combats):
                battle=q(q(unit+0x1a8)+j*8);table=q(battle)-base
                if table not in [0x29a83d8,0x29bc5f0]:raise ValueError("REFERENCE_COMBAT_TYPE")
                side=q(battle+0x28);n=i(side+0x2c)
                if not 0<=n<=4096:raise ValueError("REFERENCE_SIDE_COUNT")
                belongs=unit in [q(q(side+0x20)+z*8) for z in range(n)]
                elapsed=i(battle+0x44);minimum=i(base+0x33349a4)
                if belongs and elapsed<minimum:can=False
                province_object=q(battle+0x38)
                other_side=q(battle+0x30);other_n=i(other_side+0x2c)
                if not 0<=other_n<=4096:raise ValueError("REFERENCE_OTHER_SIDE_COUNT")
                other_belongs=unit in [q(q(other_side+0x20)+z*8) for z in range(other_n)]
                memberships.append(dict(province=i(province_object+0xa4),controller=i(province_object+0x188),in_other_side=other_belongs,type="CLandCombat" if table==0x29a83d8 else "CLandBorderWarCombat",in_cancel_checked_side=belongs,native_elapsed=elapsed,native_minimum=minimum))
            cancellation=dict(available=True,legal=bool(can and (destination or combats)),combat_memberships=combats)
            # Mirror both native modifier profiles; when both yield the same
            # predicate, no DLC-dependent profile selector needs to be guessed.
            try:
                context=q(unit+0xc0);context=q(context+0x88) if context else 0
                results=[]
                for offset in [0x408,0x4c8]:
                    if not context:results.append(bool(combats and any(v["native_elapsed"]>=v["native_minimum"] for v in memberships)));continue
                    values={};vector=context+offset+0x10;n=i(vector+0xc)
                    if not 0<=n<=4096:raise ValueError("REFERENCE_MODIFIER_COUNT")
                    for z in range(n):
                        entry=q(vector)+z*16;key=i(entry)
                        if key in [0x297,0x298]:values[key]=fixed(entry+8)
                    blocked=any(values.get(0x297,0)>0 and v["in_other_side"] or values.get(0x298,0)>0 and v["in_cancel_checked_side"] for v in memberships)
                    results.append(bool(combats and not blocked and any(v["native_elapsed"]>=v["native_minimum"] for v in memberships)))
                if results[0]==results[1]:cancellation["combat_retreat_allowed"]=results[0]
            except (OSError,ValueError):pass
            required=None;expected_action=None;first=0
            if pathcount:
                first=i(q(unit+0x200));geometry=q(place+0xb8);edge_count=i(geometry+0x7c)
                if not 0<=edge_count<=128:raise ValueError("REFERENCE_TACTICAL_EDGE_COUNT")
                for edge in range(edge_count):
                    at=q(geometry+0x70)+edge*0x30
                    if i(at+8)==first and read(at+0x10,1)[0]==0:required=str(fixed(at+0x18));break
                if q(unit+0x1e8):expected_action=3
                elif read(unit+0x24c,1)[0]:expected_action=10
                elif not q(unit+0x2f8) and not read(unit+0x2af,1)[0] and pathcount==1:
                    target=q(q(state+0x2b0)+first*8)
                    if i(target+0x188)==country:expected_action=2 if combats else 4
            elif not combats:expected_action=1
            identity=format(q(unit+0x18),"016x");units.append(dict(id=identity,province=province,destination=destination,readiness=ready,cancel=cancellation));inputs.append(dict(id=identity,strength_raw=str(strength),strength_max_raw=str(strength_max),organization_raw=str(organization),organization_max_raw=str(organization_max),ordered_goal=i(unit+0x2b4),movement_progress_raw=str(fixed(unit+0x240)),movement_required_raw=required,expected_action_code=expected_action,path_provinces=[i(q(unit+0x200)+z*4) for z in range(pathcount)],native_move_flags={hex(off):read(unit+off,1)[0]for off in [0x24c,0x24d]},combat_memberships=memberships))
        diplomacy=q(owner+0xf88)
        if q(diplomacy)!=base+0x2961ce8:raise ValueError("REFERENCE_DIPLOMACY_TYPE")
        wars=i(diplomacy+0xa4);relations=i(diplomacy+0x2c)
        if not 0<=wars<=4096 or not 0<=relations<=4096:raise ValueError("REFERENCE_DIPLOMACY_COUNT")
        at_war=bool(wars) or any(i(q(q(diplomacy+0x20)+j*8)+8)==0x380a for j in range(relations))
        if state!=q(base+0x332f260) or raw!=i(state+0x468):raise ValueError("REFERENCE_CHANGED")
        return dict(country_id=country,country_tag=ref["country_tag"],raw=raw,units=units,native_ratio_inputs=inputs,war_context=dict(available=True,at_war=at_war,opponents_available=False,attack_orders_available=False),reverse_province_membership_verified=True,scope="Independent approved-build developer-only current-country and reverse-province read")
    finally:k.CloseHandle(h)

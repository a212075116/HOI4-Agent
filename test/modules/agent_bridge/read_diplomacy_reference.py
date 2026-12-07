"""Developer-only independent paused diplomacy read. Never an Agent memory API."""
import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import struct
from read_live_reference import inspect

def diplomacy_reference(pid,host):
    host=Path(host).resolve();ref=inspect(pid,host)
    base=next(v for p,v in ref['modules'].items()if Path(p).resolve()==host/'hoi4.exe')
    k=c.WinDLL('kernel32',use_last_error=True);k.OpenProcess.argtypes=(w.DWORD,w.BOOL,w.DWORD);k.OpenProcess.restype=w.HANDLE;k.CloseHandle.argtypes=(w.HANDLE,)
    k.ReadProcessMemory.argtypes=(w.HANDLE,c.c_void_p,c.c_void_p,c.c_size_t,c.POINTER(c.c_size_t));handle=k.OpenProcess(0x410,False,pid)
    if not handle:raise OSError('REFERENCE_PROCESS_UNAVAILABLE')
    try:
        def read(at,n):
            data=c.create_string_buffer(n);used=c.c_size_t()
            if not k.ReadProcessMemory(handle,at,data,n,c.byref(used))or used.value!=n:raise OSError('REFERENCE_READ_FAILED')
            return data.raw
        q=lambda at:struct.unpack('<Q',read(at,8))[0]
        i=lambda at:struct.unpack('<i',read(at,4))[0]
        state=q(base+0x332f260);count=i(state+0x31c);items=q(state+0x310);indices=q(state+0x340);tags=q(state+0x358);own_id=ref['country_id']
        if not 0<count<=512:raise ValueError('REFERENCE_COUNTRY_COUNT')
        def country(identity):
            index=i(indices+identity*4)
            if not 0<=index<count:raise ValueError('REFERENCE_COUNTRY_INDEX')
            obj=q(items+index*8)
            if i(obj+8)!=identity or q(obj)!=base+0x27e7360:raise ValueError('REFERENCE_COUNTRY_TYPE_OR_ID')
            return obj
        own=country(own_id);status=q(own+0xf88)
        if q(status)!=base+0x2961ce8:raise ValueError('REFERENCE_DIPLOMACY_TYPE')
        n=i(status+0x2c);relations=q(status+0x20)
        if not 0<=n<=4096:raise ValueError('REFERENCE_RELATION_COUNT')
        outgoing=[]
        for j in range(n):
            obj=q(relations+j*8)
            if q(obj)==base+0x2960588:
                source,target=i(obj+0x10),i(obj+0x14)
                if source==own_id:outgoing.append(target)
        def opinion(source,target):
            status=q(source+0xf88)
            if q(status)!=base+0x2961ce8:raise ValueError('REFERENCE_DIPLOMACY_TYPE')
            index=i(indices+target*4);entry=q(q(status+8)+index*8);return i(entry+0x300)
        def active(target):
            index=i(indices+target*4);entry=q(q(status+8)+index*8);obj=q(entry+0x1f8)
            if not obj:return False
            if q(obj)!=base+0x2960588 or i(obj+0x10)!=own_id or i(obj+0x14)!=target:raise ValueError('REFERENCE_IMPROVE_ACTIVE_SCOPE')
            return True
        def access(target):
            index=i(indices+target*4);entry=q(q(status+8)+index*8);obj=q(entry+0x2a0)
            if not obj:return False
            if q(obj)not in (base+0x2960408,base+0x29604c8):raise ValueError('REFERENCE_ACCESS_TYPE')
            if {i(obj+0x10),i(obj+0x14)}!={own_id,target}:raise ValueError('REFERENCE_ACCESS_SCOPE')
            return True
        rows=[]
        for j in range(count):
            obj=q(items+j*8)
            if not obj:continue
            identity=i(obj+8)
            if identity==0 or identity==own_id or i(obj+0x484)<=0:continue
            if country(identity)!=obj:raise ValueError('REFERENCE_COUNTRY_MAPPING')
            text=read(tags+identity*32,32);size,cap=struct.unpack_from('<QQ',text,16)
            if size!=3 or cap<size:raise ValueError('REFERENCE_COUNTRY_TAG')
            tag=(text[:3]if cap<=15 else read(struct.unpack_from('<Q',text)[0],3)).decode('ascii')
            rows.append(dict(country_id=identity,tag=tag,our_opinion_of_target=opinion(own,identity),target_opinion_of_us=opinion(obj,own_id),outgoing_improve_relation_present=identity in outgoing,outgoing_improve_active=active(identity),explicit_military_access=access(identity)))
        return dict(country_id=own_id,raw=i(state+0x468),political_power_raw=str(struct.unpack('<q',read(q(own+0xf90)+0xe0,8))[0]),targets=rows,outgoing_targets=outgoing,active_outgoing_targets=[v['country_id']for v in rows if v['outgoing_improve_active']],scope='Independent field decoder; no game function invocation or target write')
    finally:k.CloseHandle(handle)
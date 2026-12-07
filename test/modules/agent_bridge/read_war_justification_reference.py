"""Developer-only own justification flags and public target-state decoder; no writes."""
import ctypes as c,struct
from ctypes import wintypes as w
from pathlib import Path
from read_live_reference import inspect

def war_reference(pid,host,target):
 host=Path(host).resolve();ref=inspect(pid,host);base=next(v for p,v in ref['modules'].items()if Path(p).resolve()==host/'hoi4.exe')
 k=c.WinDLL('kernel32',use_last_error=True);k.OpenProcess.argtypes=(w.DWORD,w.BOOL,w.DWORD);k.OpenProcess.restype=w.HANDLE;k.ReadProcessMemory.argtypes=(w.HANDLE,c.c_void_p,c.c_void_p,c.c_size_t,c.POINTER(c.c_size_t));k.CloseHandle.argtypes=(w.HANDLE,);ph=k.OpenProcess(0x410,False,pid)
 if not ph:raise OSError('REFERENCE_PROCESS_UNAVAILABLE')
 try:
  def rd(at,n):
   b=c.create_string_buffer(n);used=c.c_size_t()
   if not k.ReadProcessMemory(ph,at,b,n,c.byref(used))or used.value!=n:raise OSError('REFERENCE_READ_FAILED')
   return b.raw
  q=lambda at:struct.unpack('<Q',rd(at,8))[0]
  u=lambda at:struct.unpack('<I',rd(at,4))[0]
  def text(at):
   b=rd(at,32);n,cap=struct.unpack_from('<QQ',b,16);assert n<=4096 and n<=cap<=1048576
   return (b[:n]if cap<=15 else rd(struct.unpack_from('<Q',b)[0],n)).decode('utf-8')
  state=q(base+0x332f260);count=u(state+0x31c);assert count<=512
  def country(identity):
   i=u(q(state+0x340)+identity*4);assert i<count;obj=q(q(state+0x310)+i*8);assert q(obj)==base+0x27e7360 and u(obj+8)==identity;return obj
  own=country(ref['country_id']);other=country(target);pp=q(own+0xf90);assert q(pp)==base+0x294fda8;status=q(own+0xf88);assert q(status)==base+0x2961ce8;nc=u(status+0xec);assert nc<=512;progress=[u(q(status+0xe0)+i*4)for i in range(nc)]
  n=u(other+0x46c);assert n<=1024;rows=[]
  for i in range(n):
   st=q(q(other+0x460)+i*8);assert q(st)==base+0x2936cc0 and u(st+0xc8)==target
   at=st+0x38 if q(st+0x48)else st+0xe8 if q(st+0xf8)else q(st+0x30)+0x20
   rows.append(dict(state_id=u(st+0x58),state_name=text(at)))
  return dict(country_id=ref['country_id'],target_country_id=target,raw=u(state+0x468),political_power_raw=str(struct.unpack('<q',rd(pp+0xe0,8))[0]),already_justifying=target in progress,own_in_progress_targets=progress,public_states=rows,cost_and_full_legality_independent=False,scope='Independent public ownership/names and own PP/in-progress flags only; no hidden enemy units')
 finally:k.CloseHandle(ph)

"""Independent own status/identity/PP decoder; does not evaluate script visibility."""
import ctypes as c,struct
from ctypes import wintypes as w
from pathlib import Path
from read_live_reference import inspect

def decisions_reference(pid,host,ids):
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
  fp=lambda at:struct.unpack('<q',rd(at,8))[0]
  def text(at):
   b=rd(at,32);n,cap=struct.unpack_from('<QQ',b,16);assert n<=4096 and n<=cap<=1048576
   return (b[:n]if cap<=15 else rd(struct.unpack_from('<Q',b)[0],n)).decode('utf-8')
  state=q(base+0x332f260);idx=u(q(state+0x340)+ref['country_id']*4);assert idx<u(state+0x31c)<=512;owner=q(q(state+0x310)+idx*8);status=q(owner+0xfa0);assert q(status)==base+0x27eb5c0 and q(status+8)==owner;count=u(status+0x1c);assert count<=32768;rows=[]
  active_count=u(status+0x4c);assert active_count<=32768;active=[q(q(status+0x40)+j*8)for j in range(active_count)]
  for identity in ids:
   assert type(identity)is int and 1<=identity<=count;obj=q(q(status+0x10)+(identity-1)*8);assert q(obj)==base+0x27eb3d0 and q(obj+8)==base+0x27eb3e8;cat=q(obj+0x170);assert q(cat)==base+0x27eb330
   rows.append(dict(id=identity,key=text(obj+0x120),category_key=text(cat+0x18),active=obj in active))
  pp=q(owner+0xf90);assert q(pp)==base+0x294fda8
  return dict(country_id=ref['country_id'],raw=u(state+0x468),political_power_raw=str(fp(pp+0xe0)),rows=rows,scope='Independent requested identities and active status/PP only; script visibility/eligibility and tooltip not independently reproduced')
 finally:k.CloseHandle(ph)

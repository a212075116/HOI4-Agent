import ctypes as c,struct
from ctypes import wintypes as w
from pathlib import Path
from read_live_reference import inspect

def politics_reference(pid,host):
 host=Path(host).resolve();ref=inspect(pid,host);base=next(v for p,v in ref['modules'].items()if Path(p).resolve()==host/'hoi4.exe')
 k=c.WinDLL('kernel32',use_last_error=True);k.OpenProcess.argtypes=(w.DWORD,w.BOOL,w.DWORD);k.OpenProcess.restype=w.HANDLE;k.CloseHandle.argtypes=(w.HANDLE,);k.ReadProcessMemory.argtypes=(w.HANDLE,c.c_void_p,c.c_void_p,c.c_size_t,c.POINTER(c.c_size_t));h=k.OpenProcess(0x410,False,pid)
 if not h:raise OSError('REFERENCE_PROCESS_UNAVAILABLE')
 try:
  def read(at,n):
   b=c.create_string_buffer(n);used=c.c_size_t()
   if not k.ReadProcessMemory(h,at,b,n,c.byref(used))or used.value!=n:raise OSError('REFERENCE_READ_FAILED')
   return b.raw
  def q(at):return struct.unpack('<Q',read(at,8))[0]
  def i(at):return struct.unpack('<i',read(at,4))[0]
  def fixed(at):return struct.unpack('<q',read(at,8))[0]
  def text(at):
   b=read(at,32);n,cap=struct.unpack_from('<QQ',b,16)
   if not 0<n<=240 or cap<n:raise ValueError('REFERENCE_INVALID_NAME')
   return(b[:n]if cap<=15 else read(struct.unpack_from('<Q',b)[0],n)).decode('utf-8')
  state=q(base+0x332f260);index=i(q(state+0x340)+ref['country_id']*4);owner=q(q(state+0x310)+index*8);status=q(owner+0xf90);count=i(status+0x8c);slots=q(status+0x80)
  if not 0<count<=128 or q(status)-base!=0x294fda8:raise ValueError('REFERENCE_POLITICAL_STATUS_CHANGED')
  laws={}
  for n in range(count):
   entry=q(slots+n*8);idea=q(entry)
   if q(idea)-base!=0x29815e0:continue
   group=q(idea+0xaa0);name=text(group+0x38)
   if name in ['economy','trade_laws','mobilization_laws']:laws[name]=text(idea+0x18)
  return dict(pid=pid,country=ref['country_tag'],country_id=ref['country_id'],raw=i(state+0x468),political_power_raw=str(fixed(status+0xe0)),base_stability_raw=str(fixed(owner+0x10d0)),base_war_support_raw=str(fixed(owner+0x10d8)),laws=laws,scope='Independent read-only developer reference; base ratios are not the fully modified getters or an Agent memory API')
 finally:k.CloseHandle(h)

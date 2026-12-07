"""Independent developer-only air field decoder; never an Agent memory API."""
import ctypes as c,struct
from ctypes import wintypes as w
from pathlib import Path
from read_live_reference import inspect

def air_reference(pid,host):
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
  state=q(base+0x332f260);manager=q(state+0x690);assert q(manager)==base+0x29588f8
  index=u(q(state+0x340)+ref['country_id']*4);assert index<u(manager+0x3c)<=512
  air=q(q(manager+0x30)+index*8);assert q(air)==base+0x29587d8 and u(air+0x90)==ref['country_id']
  assert u(air+0x1c)<=4096 and u(air+0x64)<=4096
  bases={}
  for j in range(u(air+0x1c)):
   b=q(q(air+0x10)+j*8);assert q(b)==base+0x2958780;bases[q(b+8)]=b
  rows=[]
  for j in range(u(air+0x64)):
   pool=q(q(air+0x58)+j*8);assert q(pool)==base+0x297ae38 and q(pool+0x40)==air and u(pool+0x34)<=8192
   bid=q(pool+0x18);b=bases.get(bid);loc=q(b+0x68)if b else 0
   if loc:assert q(loc)==base+0x2936cc0
   for n in range(u(pool+0x34)):
    wing=q(q(pool+0x28)+n*8);assert q(wing)==base+0x297ada8 and q(wing+0x10)==base+0x297ade0 and q(wing+0x38)==pool
    assert q(wing+0x90)==base+0x297c8d0 and q(wing+0xb8)==wing
    region=q(wing+0xc0)
    if region:assert q(region)==base+0x296d558
    rows.append(dict(id=format(q(wing+0x18),'016x'),base_id=format(bid,'016x'),base_state=u(loc+0x58)if loc else 0,aircraft_count=u(wing+0x7c),mission_mask=u(wing+0xa0),training=bool(u(wing+0xa0)&0x800),supported_mission_mask=u(wing+0x30),assigned_region=u(region+0x58)if region else 0))
  return dict(country_id=ref['country_id'],raw=u(state+0x468),wings=rows,scope='Independent field decoder; no native invocation or target writes')
 finally:k.CloseHandle(ph)


def air_regions_reference(pid,host,base_state):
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
  state=q(base+0x332f260);count=u(state+0x2ec);assert 0<count<=4096;rows=[]
  for i in range(1,count):
   region=q(q(state+0x2e0)+i*8)
   if not region:continue
   assert q(region)==base+0x296d558 and u(region+0x58)==i
   name=text(region+0x38)or text(q(region+0x30)+0x20);home=False;n=u(region+0x24);assert n<=100000
   for j in range(n):
    province=q(q(region+0x18)+j*8);assert q(province)==base+0x2971b18;st=q(province+0xc0)
    if st:
     assert q(st)==base+0x2936cc0
     if u(st+0x58)==base_state:home=True;break
   rows.append(dict(id=i,name=name,contains_base_state=home))
  return dict(regions=rows,scope='Independent public-map identity/name/state-membership decoder; no native legality invocation')
 finally:k.CloseHandle(ph)

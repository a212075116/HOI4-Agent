"""Developer-only independent own-navy field decoder; not an Agent memory interface."""
import ctypes as c,struct
from ctypes import wintypes as w
from pathlib import Path
from read_live_reference import inspect

def navy_reference(pid,host,include_condition=False,include_home=False):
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
  state=q(base+0x332f260);index=u(q(state+0x340)+ref['country_id']*4);assert index<u(state+0x31c)<=512;country=q(q(state+0x310)+index*8);assert q(country)==base+0x27e7360
  count=u(country+0x284);assert count<=4096;fleets=[]
  for i in range(count):
   f=q(q(country+0x278)+i*8);assert q(f)==base+0x2962a18;row=dict(id=format(q(f+8),'016x'),name=text(f+0xe0),regions=[],task_forces=[])
   if include_home:
    home=q(f+0xd8)
    if home:
     assert q(home)==base+0x2971b18;st=q(home+0xc0);assert q(st)==base+0x2936cc0
     row['home_reference']=dict(province=u(home+0xa4),state=u(st+0x58),controller=u(home+0x188),native_port_predicate_independent=False)
    else:row['home_reference']=None
   n=u(f+0x54);assert n<=4096
   for j in range(n):
    region=q(q(f+0x48)+j*8);assert q(region)==base+0x296d558;row['regions'].append(u(region+0x58))
   n=u(f+0xc4);assert n<=4096
   for j in range(n):
    tf=q(q(f+0xb8)+j*8);assert q(tf)==base+0x2962f70 and q(tf+0x340)==f
    assert u(tf+0x1d8)==ref['country_id'] and u(tf+0x1e0)==ref['country_id']
    assert q(tf+0x360)==base+0x297f038 and q(tf+0x368)==tf
    place=q(tf+0x1f0);assert q(place)==base+0x2971b18;npath=u(tf+0x20c);assert npath<=4096
    t=dict(id=format(q(tf+0x18),'016x'),province=u(place+0xa4),destination=u(q(tf+0x200)+(npath-1)*4)if npath else 0,mission_type=u(tf+0x374),ships=[])
    ns=u(tf+0x354);assert ns<=8192
    for z in range(ns):
     ship=q(q(tf+0x348)+z*8);assert q(ship)==base+0x2957f28;entry=dict(id=format(q(ship+8),'016x'),type_key=text(ship+0x98))
     if include_condition:
      strength=struct.unpack('<q',rd(ship+0x6f8,8))[0];maximum=struct.unpack('<q',rd(ship+0x308,8))[0];org=struct.unpack('<q',rd(ship+0x700,8))[0]
      entry['condition_reference']=dict(strength_raw=str(strength),max_strength_raw=str(maximum),strength_ratio_raw=strength*100000//max(100,maximum),organization_raw=str(org),max_organization_independent=False)
     t['ships'].append(entry)
    row['task_forces'].append(t)
   fleets.append(row)
  return dict(country_id=ref['country_id'],raw=u(state+0x468),fleets=fleets,scope='Independent own fleet/taskforce/member ship decoder; no native calls or writes')
 finally:k.CloseHandle(ph)


def navy_public_regions_reference(pid,host):
 host=Path(host).resolve();ref=inspect(pid,host);own=navy_reference(pid,host);base=next(v for p,v in ref['modules'].items()if Path(p).resolve()==host/'hoi4.exe')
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
  state=q(base+0x332f260);count=u(state+0x2ec);assert count<=4096;rows=[]
  for i in range(1,count):
   r=q(q(state+0x2e0)+i*8)
   if not r:continue
   assert q(r)==base+0x296d558 and u(r+0x58)==i
   rows.append(dict(id=i,name=text(r+0x38)or text(q(r+0x30)+0x20),has_sea_area=struct.unpack('<q',rd(r+0xa0,8))[0]>0))
  positions=[]
  for f in own['fleets']:
   for t in f['task_forces']:
    assert 0<t['province']<u(state+0x2bc);place=q(q(state+0x2b0)+t['province']*8);assert q(place)==base+0x2971b18;region=q(place+0xc8);assert q(region)==base+0x296d558
    positions.append(dict(task_force=t['id'],province=t['province'],region=u(region+0x58),province_has_state=bool(q(place+0xc0))))
  return dict(regions=rows,own_positions=positions,scope='Independent public map/own unit links only; no hidden enemy data')
 finally:k.CloseHandle(ph)

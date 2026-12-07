import ctypes as c,struct
from ctypes import wintypes as w
from pathlib import Path
from read_live_reference import inspect
from read_exercise_reference import exercise_reference

def army_leaders_reference(pid,host):
 host=Path(host).resolve();ref=inspect(pid,host);base=next(v for p,v in ref['modules'].items()if Path(p).resolve()==host/'hoi4.exe');mil=exercise_reference(pid,host)
 k=c.WinDLL('kernel32',use_last_error=True);k.OpenProcess.argtypes=(w.DWORD,w.BOOL,w.DWORD);k.OpenProcess.restype=w.HANDLE;k.ReadProcessMemory.argtypes=(w.HANDLE,c.c_void_p,c.c_void_p,c.c_size_t,c.POINTER(c.c_size_t));k.CloseHandle.argtypes=(w.HANDLE,);p=k.OpenProcess(0x410,False,pid)
 if not p:raise OSError('REFERENCE_LEADER_PROCESS')
 try:
  def read(a,n):
   d=c.create_string_buffer(n);z=c.c_size_t()
   if not k.ReadProcessMemory(p,a,d,n,c.byref(z))or z.value!=n:raise OSError('REFERENCE_LEADER_READ')
   return d.raw
  def q(a):return struct.unpack('<Q',read(a,8))[0]
  def u(a):return struct.unpack('<I',read(a,4))[0]
  def text(a):
   d=read(a,32);n,cap=struct.unpack_from('<QQ',d,16)
   if n>240 or cap<n:raise ValueError('REFERENCE_LEADER_TEXT')
   return (d[:n]if cap<=15 else read(struct.unpack_from('<Q',d)[0],n)).decode('utf-8')
  state=q(base+0x332f260);raw=u(state+0x468);country=ref['country_id'];owner=q(q(state+0x310)+u(q(state+0x340)+country*4)*8);manager=q(owner+0xff0)
  if q(manager)!=base+0x298ae18 or q(manager+8)!=owner:raise ValueError('REFERENCE_LEADER_MANAGER')
  count=u(manager+0x7c)
  if count>4096:raise ValueError('REFERENCE_LEADER_COUNT')
  rows=[];byobject={}
  for i in range(count):
   obj=q(q(manager+0x70)+i*8)
   if q(obj)!=base+0x2955ca8 or u(obj+0x120)!=country:raise ValueError('REFERENCE_LEADER_TYPE_OWNER')
   row=dict(id=format(q(obj+8),'016x'),name=text(obj+0x40)or text(obj+0x20),rank_code=u(obj+0xe7c),assigned_army_ref=format(q(obj+0x1048),'016x'),attributes={key:u(obj+off)for key,off in [('attack_skill',0xf58),('defense_skill',0xf68),('planning_skill',0xf78),('logistics_skill',0xf88)]},cooldown_reason_token=u(obj+0xe84));rows.append(row);byobject[obj]=row
  army_rows={}
  for i in range(u(owner+0x29c)):
   unit=q(q(owner+0x290)+i*8)
   if u(unit+0x1d8)!=country or u(unit+0x1e0)!=country:continue
   group=q(unit+0xc0)
   if not group:continue
   id=format(q(group+8),'016x');leader=q(group+0x88)
   if leader and leader not in byobject:raise ValueError('REFERENCE_LEADER_NOT_OWN_ROSTER')
   army_rows[id]=dict(id=id,leader_ref=byobject[leader]['id']if leader else'0000000000000000',leader_name=byobject[leader]['name']if leader else None)
  if state!=q(base+0x332f260)or raw!=u(state+0x468)or raw!=mil['raw']:raise ValueError('REFERENCE_LEADER_CHANGED')
  return dict(pid=pid,country_id=country,raw=raw,leaders=rows,armies=list(army_rows.values()),scope='Independent approved-build developer-only own roster and bidirectional group fields; not an Agent arbitrary memory API')
 finally:k.CloseHandle(p)

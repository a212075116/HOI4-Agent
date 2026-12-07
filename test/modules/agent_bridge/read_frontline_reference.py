import ctypes as c,struct
from ctypes import wintypes as w
from pathlib import Path
from read_live_reference import inspect

def frontline_reference(pid,host):
 host=Path(host).resolve();info=inspect(pid,host);base=next(v for p,v in info['modules'].items()if Path(p).resolve()==host/'hoi4.exe');k=c.WinDLL('kernel32',use_last_error=True);k.OpenProcess.argtypes=(w.DWORD,w.BOOL,w.DWORD);k.OpenProcess.restype=w.HANDLE;k.ReadProcessMemory.argtypes=(w.HANDLE,c.c_void_p,c.c_void_p,c.c_size_t,c.POINTER(c.c_size_t));k.CloseHandle.argtypes=(w.HANDLE,);p=k.OpenProcess(0x410,False,pid)
 if not p:raise OSError('REFERENCE_FRONTLINE_PROCESS')
 try:
  def read(a,n):
   d=c.create_string_buffer(n);z=c.c_size_t()
   if not k.ReadProcessMemory(p,a,d,n,c.byref(z))or z.value!=n:raise OSError('REFERENCE_FRONTLINE_READ')
   return d.raw
  def q(a):return struct.unpack('<Q',read(a,8))[0]
  def u(a):return struct.unpack('<I',read(a,4))[0]
  def fixed(a):return struct.unpack('<q',read(a,8))[0]
  state=q(base+0x332f260);raw=u(state+0x468);country=info['country_id'];owner=q(q(state+0x310)+u(q(state+0x340)+country*4)*8);units=[];groups={}
  n=u(owner+0x29c)
  if n>4096:raise ValueError('REFERENCE_FRONTLINE_UNIT_COUNT')
  for i in range(n):
   unit=q(q(owner+0x290)+i*8)
   if u(unit+0x1d8)!=country or u(unit+0x1e0)!=country:continue
   group=q(unit+0xc0);path=q(unit+0x200);count=u(unit+0x20c)
   if count>4096:raise ValueError('REFERENCE_FRONTLINE_PATH_COUNT')
   units.append(dict(id=format(q(unit+0x18),'016x'),province=u(q(unit+0x1f0)+0xa4),destination=u(path+(count-1)*4)if count else 0,army_id=format(q(group+8),'016x')if group else None))
   if not group or group in groups:continue
   if q(group)!=base+0x29522b0 or u(group+0x3c)!=country:raise ValueError('REFERENCE_FRONTLINE_ARMY_OWNER')
   row=dict(id=format(q(group+8),'016x'),roots=[]);groups[group]=row;count=u(group+0xa4)
   if count>4096:raise ValueError('REFERENCE_FRONTLINE_ROOT_COUNT')
   for j in range(count):
    root=q(q(group+0x98)+j*8)
    if q(root)!=base+0x2986718 or q(root+0x38)!=group:raise ValueError('REFERENCE_FRONTLINE_ROOT_TYPE_OWNER')
    kind=u(root+0x30);active=read(root+0x248,1)[0]
    if active>1:raise ValueError('REFERENCE_PLAN_EXECUTION_FLAG')
    o=dict(id=u(root+0x244),type=kind,execution_enabled=bool(active))
    if kind==2:o.update(front_ref=format(q(root+0x258),'016x'),section=u(root+0x260),start=fixed(root+0x268),end=fixed(root+0x270),mode=read(root+0x370,1)[0])
    row['roots'].append(o)
  for group,row in groups.items():
   pending=[];seen=set();graph=[]
   for off in [0x98,0xb0]:
    count=u(group+off+12)
    if count>512:raise ValueError('REFERENCE_GRAPH_ROOT_COUNT')
    pending.extend(q(q(group+off)+i*8)for i in range(count))
   while pending:
    obj=pending.pop()
    if obj in seen:continue
    seen.add(obj)
    if len(seen)>512 or len(pending)>8192 or q(obj)!=base+0x2986718 or q(obj+0x38)!=group:raise ValueError('REFERENCE_GRAPH_OWNER_TYPE')
    count=u(obj+0x7c)
    if count>4096:raise ValueError('REFERENCE_GRAPH_PROVINCE_COUNT')
    provinces=[]
    for i in range(count):
     ident=u(q(obj+0x70)+i*4)
     if not 0<ident<u(state+0x2bc):raise ValueError('REFERENCE_GRAPH_PROVINCE_ID')
     place=q(q(state+0x2b0)+ident*8);provinces.append({'id':ident,'controller':u(place+0x188)})
    node={'id':u(obj+0x244),'native_group_flag':bool(read(obj+0x298,1)[0]),'native_type':u(obj+0x30),'auxiliary':bool(read(obj+0x299,1)[0]),'execution_enabled':bool(read(obj+0x248,1)[0]),'provinces':provinces}
    for off,name in [(0x1f8,'children'),(0x2d0,'secondary_children')]:
     n=u(obj+off+12)
     if n>512:raise ValueError('REFERENCE_GRAPH_CHILD_COUNT')
     children=[q(q(obj+off)+i*8)for i in range(n)];node[name]=[u(x+0x244)for x in children];pending.extend(children)
    graph.append(node)
   row['order_graph']=sorted(graph,key=lambda x:x['id'])
  if q(base+0x332f260)!=state or u(state+0x468)!=raw:raise ValueError('REFERENCE_FRONTLINE_CHANGED')
  return dict(raw=raw,country_id=country,units=units,armies=list(groups.values()),scope='Independent developer-only own root/province/path fields; no enemy unit data')
 finally:k.CloseHandle(p)

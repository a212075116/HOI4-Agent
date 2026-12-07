"""Independent developer-only own timed-war-goal work fields. Never writes or calls game code."""
import ctypes as c,struct
from ctypes import wintypes as w
from pathlib import Path
from read_live_reference import inspect

def wargoal_progress_reference(pid,host):
 host=Path(host).resolve();ref=inspect(pid,host);base=next(v for p,v in ref['modules'].items()if Path(p).resolve()==host/'hoi4.exe');k=c.WinDLL('kernel32',use_last_error=True);k.OpenProcess.argtypes=(w.DWORD,w.BOOL,w.DWORD);k.OpenProcess.restype=w.HANDLE;k.ReadProcessMemory.argtypes=(w.HANDLE,c.c_void_p,c.c_void_p,c.c_size_t,c.POINTER(c.c_size_t));k.CloseHandle.argtypes=(w.HANDLE,);ph=k.OpenProcess(0x410,False,pid)
 if not ph:raise OSError('REFERENCE_PROCESS_UNAVAILABLE')
 try:
  def rd(a,n):
   b=c.create_string_buffer(n);used=c.c_size_t()
   if not k.ReadProcessMemory(ph,a,b,n,c.byref(used))or used.value!=n:raise OSError('REFERENCE_WARGOAL_READ')
   return b.raw
  q=lambda a:struct.unpack('<Q',rd(a,8))[0];u=lambda a:struct.unpack('<I',rd(a,4))[0];i=lambda a:struct.unpack('<i',rd(a,4))[0];l=lambda a:struct.unpack('<q',rd(a,8))[0]
  state=q(base+0x332f260);raw=u(state+0x468);country=ref['country_id'];owner=q(q(state+0x310)+u(q(state+0x340)+country*4)*8);politics=q(owner+0xf90);dip=q(owner+0xf88)
  if q(politics)!=base+0x294fda8 or q(dip)!=base+0x2961ce8:raise ValueError('REFERENCE_OWN_STATUS_TYPE')
  count=u(politics+0x14)
  if count>512 or count>u(politics+0x10):raise ValueError('REFERENCE_ACTIVITY_BOUND')
  invalid=i(base+0x3086b08);rows=[]
  for n in range(count):
   obj=q(q(politics+8)+n*8)
   if q(obj)!=base+0x2944ab0:continue
   actor=u(obj+0x10);target=u(obj+0x14)
   if actor!=country:raise ValueError('REFERENCE_ACTIVITY_OWNER')
   required=l(obj+0x18);rate=l(obj+0x20);done=l(obj+0x28);start=i(obj+0x38);end=i(obj+0x50);num=u(obj+0x74)
   if not 0<required<=1000000000000 or not 0<rate<=1000000000000 or not 0<=done<=1000000000000 or num>1024 or num>u(obj+0x70):raise ValueError('REFERENCE_WORK_BOUND')
   row={'actor':actor,'target':target,'required_work_raw':required,'rate_raw':rate,'done_work_raw':done,'states':[u(q(obj+0x68)+j*4)for j in range(num)],'stored_start_is_invalid':start==invalid,'stored_end_is_invalid':end==invalid}
   if end==invalid:row.update(work_branch_progress_raw=done*100000//required,work_branch_remaining_days=(required-done+rate-1)//rate)
   rows.append(row)
  if q(base+0x332f260)!=state or u(state+0x468)!=raw:raise ValueError('REFERENCE_WORLD_CHANGED')
  return {'pid':pid,'raw':raw,'country_id':country,'own_wargoal_activities':rows,'own_finished_instance_count':u(dip+0x74),'scope':'Independent own raw work and public selected-state IDs; formula checked only for native work-only branch, no native getter call or writes'}
 finally:k.CloseHandle(ph)

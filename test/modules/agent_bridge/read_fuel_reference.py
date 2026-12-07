"""Independent developer-only own-country fuel fields. No function calls or writes."""
import ctypes as c,struct
from ctypes import wintypes as w
from pathlib import Path
from read_live_reference import inspect

def fuel_reference(pid,host):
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
  fixed=lambda at:struct.unpack('<q',rd(at,8))[0]
  state=q(base+0x332f260);idx=u(q(state+0x340)+ref['country_id']*4);assert idx<u(state+0x31c)<=512;owner=q(q(state+0x310)+idx*8);status=q(owner+0x1580);assert q(status)==base+0x298b3a8 and q(status+0xe0)==owner
  stock=fixed(status+8);capacity=fixed(status+0x10);assert 0<=stock<=capacity<=9000000000000
  fields=dict(stock_q15_raw=str(stock),capacity_q15_raw=str(capacity),capacity_ratio_raw=stock*100000//capacity if capacity else 0)
  offsets=dict(base_hour_fixed_raw=0x18,states_hour_fixed_raw=0x20,lend_lease_gain_hour_q15_raw=0x28,lend_lease_cost_daily_q15_raw=0x30,foreign_cost_fixed_raw=0x38,hour_per_oil_fixed_raw=0x40)
  components={name:str(fixed(status+off))for name,off in offsets.items()}
  return dict(country_id=ref['country_id'],raw=u(state+0x468),fields=fields,components=components,scope='Independent stock/capacity and status component fields; air getter dynamic aggregation not independently reproduced')
 finally:k.CloseHandle(ph)

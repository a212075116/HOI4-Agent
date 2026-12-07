import ctypes as c,struct
from ctypes import wintypes as w
from pathlib import Path
from read_live_reference import inspect

def law_effects_reference(pid,host,ids):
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
  if len(ids)>128 or len(set(ids))!=len(ids):raise ValueError('REFERENCE_ID_LIMIT')
  tokenBytes=read(base+0x338d170,10765*72);tokens={struct.unpack_from('<I',tokenBytes,n*72)[0]:tokenBytes[n*72:(n+1)*72]for n in range(10765)}
  registry=q(base+0x332ed90);types=i(base+0x332ed9c);database=q(base+0x332ef30);data=q(database+0x68);count=i(database+0x74);rows={}
  for index in ids:
   if type(index)is not int or not 0<=index<count:raise ValueError('REFERENCE_ID_RANGE')
   item=q(data+index*8)
   if q(item)-base!=0x29815e0 or q(item+0x68)-base!=0x2718640:raise ValueError('REFERENCE_STATIC_MODIFIER_TYPE')
   size=i(item+0x84);values=q(item+0x78)
   if not 0<=size<=4096:raise ValueError('REFERENCE_VALUE_COUNT')
   result=[]
   for n in range(size):
    key=i(values+n*16);value=fixed(values+n*16+8)
    if not 0<=key<types:raise ValueError('REFERENCE_MODIFIER_ID')
    entry=registry+key*0x78;token=i(entry+0x70);tokenRow=tokens.get(token);name=None
    if tokenRow is not None:
     pointer=struct.unpack_from('<Q',tokenRow,8)[0];length=struct.unpack_from('<I',tokenRow,20)[0]
     if not 1<length<=241:raise ValueError('REFERENCE_TOKEN_LENGTH')
     rawName=read(pointer,length);assert rawName[-1]==0;name=rawName[:-1].decode('ascii')
    result.append(dict(modifier_id=key,key=name,localization_key=text(entry),raw=str(value)))
   rows[str(index)]=result
  return dict(pid=pid,values=rows,scope='Independent developer read-only flat native static modifiers and registry/token resolution; not conditional effects or country aggregate')
 finally:k.CloseHandle(h)

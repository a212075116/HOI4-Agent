import sys,json,queue,hashlib,ctypes,frida
from ctypes import wintypes
from pathlib import Path
pid=int(sys.argv[1]);host=Path(sys.argv[2]).resolve();tools=Path(__file__).resolve().parent;script_path=Path(__file__).with_suffix('.js');sys.path.insert(0,str(tools));from observe import observe
root=next((p for p in tools.parents if (p/'bridge_project.json').is_file()),None)
if root is None or not host.is_relative_to(root/'test/reports'):raise RuntimeError('PRIVATE_HOST_REQUIRED')
userdir=Path((host/'userdir.txt').read_text(encoding='ascii').strip()).resolve()
if not userdir.is_relative_to(root/'test/reports'):raise RuntimeError('PRIVATE_USERDIR_REQUIRED')
expected='bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037'
k=ctypes.WinDLL('kernel32',use_last_error=True);k.OpenProcess.argtypes=(wintypes.DWORD,wintypes.BOOL,wintypes.DWORD);k.OpenProcess.restype=wintypes.HANDLE;k.QueryFullProcessImageNameW.argtypes=(wintypes.HANDLE,wintypes.DWORD,wintypes.LPWSTR,ctypes.POINTER(wintypes.DWORD));k.CloseHandle.argtypes=(wintypes.HANDLE,);k.GetTickCount64.restype=ctypes.c_ulonglong
h=k.OpenProcess(0x1000,False,pid)
if not h:raise RuntimeError('PROCESS_UNAVAILABLE')
try:
 text=ctypes.create_unicode_buffer(32768);n=wintypes.DWORD(len(text))
 if not k.QueryFullProcessImageNameW(h,0,text,ctypes.byref(n)) or Path(text.value).resolve()!=(host/'hoi4.exe').resolve():raise RuntimeError('PRIVATE_IMAGE_MISMATCH')
finally:k.CloseHandle(h)
if hashlib.sha256((host/'hoi4.exe').read_bytes()).hexdigest()!=expected:raise RuntimeError('IMAGE_HASH_MISMATCH')
initial=observe(pid);instance=initial['session']['id'].split('-')[1];messages=queue.Queue();session=frida.attach(pid);script=session.create_script(script_path.read_text(encoding='utf8'))
def on_message(message,data):messages.put(message)
script.on('message',on_message);script.load()
try:
 first=messages.get(timeout=10)
 if first.get('type')!='send' or first.get('payload',{}).get('kind')!='ready':raise RuntimeError('BROKER_INITIALIZATION_FAILED:'+str(first))
 print(json.dumps({'status':'ready','pid':pid,'session':initial['session']['id'],'scope':'typed_event_operations_only'}),flush=True)
 counter=0
 for line in sys.stdin:
  try:
   incoming=json.loads(line);op=incoming.get('operation')
   if op not in ('events.observe','events.choose'):raise ValueError('OPERATION_NOT_ALLOWED')
   if set(incoming)!=( {'operation'} if op=='events.observe' else {'operation','event_id','option_index'} ):raise ValueError('UNEXPECTED_REQUEST_FIELDS')
   if op=='events.choose' and (type(incoming.get('event_id')) is not int or type(incoming.get('option_index')) is not int):raise ValueError('EVENT_REQUEST_INVALID')
   snap=observe(pid)
   if snap['session']['id'].split('-')[1]!=instance or not snap.get('world') or snap.get('mode')!='singleplayer' or snap.get('time',{}).get('paused') is not True:raise ValueError('SESSION_OR_PAUSED_CONTEXT_CHANGED')
   counter+=1;req={'request':counter,'operation':op,'instance':str(int(instance,16)),'world':str(snap['world']['incarnation']),'revision':str(snap['action_revision']),'thread':snap['capture_thread'],'deadline':k.GetTickCount64()+8000}
   if op=='events.choose':req.update(event_id=incoming['event_id'],option_index=incoming['option_index'])
   script.post({'type':'request','payload':req});msg=messages.get(timeout=10)
   if msg.get('type')!='send' or msg.get('payload',{}).get('request')!=counter:raise RuntimeError('BROKER_RESPONSE_MISMATCH:'+str(msg))
   result=msg['payload'];print(json.dumps(result,ensure_ascii=True),flush=True)
  except Exception as e:print(json.dumps({'kind':'result','ok':False,'error':str(e)}),flush=True)
finally:
 session.detach()

"""Exercise the real session main with a fake session and GBK streams; no game calls."""
import json,os,subprocess,sys
from pathlib import Path
source=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else Path(__file__).resolve().parents[1]/'tools'/'player_session.py'
child=r'''
import json,sys,tempfile,time
from pathlib import Path
source=Path(sys.argv[1]);mode=sys.argv[2];sys.path.insert(0,str(source.parent))
ns={'__name__':'encoding_fixture','__file__':str(source)}
exec(compile(source.read_bytes(),str(source),'exec'),ns)
class FakeSession:
 def __init__(self,host,pid,output,max_actions,max_hours,max_seconds,allow_campaign_load=False):
  self.output=output;self.output.mkdir(parents=True);self.deadline=time.monotonic()+600;self.record={'actions':0,'paused_confirmed':True};self.state={'title':'G\u00f6ring \U0001f3ae'}
 def event(self):return {'protocol':'fixture','event':'observation','turn':1}
 def step(self,msg):
  if msg.get('stop')!='\u4e2d\u6587\u6d4b\u8bd5':raise ValueError('INPUT_UTF8_MISMATCH:'+ascii(msg.get('stop')))
  return 'MODEL_STOP'
 def finish(self,reason):return {'event':'stopped','reason':reason,'paused_confirmed':True}
ns['PlayerSession']=FakeSession
with tempfile.TemporaryDirectory() as tmp:
 sys.argv=[str(source),'--host',tmp,'--pid','1','--output',str(Path(tmp)/'out'),'--emit',mode]
 raise SystemExit(ns['main']())
'''
env=dict(os.environ,PYTHONIOENCODING='gbk');input_bytes=(json.dumps({'turn':1,'stop':'\u4e2d\u6587\u6d4b\u8bd5'},ensure_ascii=False)+'\n').encode('utf8');ok=True
for mode in ('reference','full'):
 r=subprocess.run([sys.executable,'-c',child,str(source),mode],input=input_bytes,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
 try:
  lines=[json.loads(x) for x in r.stdout.decode('ascii').splitlines() if x.strip()]
  passed=r.returncode==0 and any(x.get('event')=='stopped' and x.get('reason')=='MODEL_STOP' for x in lines)
 except (ValueError,UnicodeError):passed=False
 if passed:print('PASS player_session_gbk_'+mode)
 else:print('FAIL player_session_gbk_'+mode+' exit='+str(r.returncode)+' stdout='+repr(r.stdout[-400:])+' stderr='+repr(r.stderr[-400:]));ok=False
print('PLAYER_SESSION_UNICODE '+('PASS' if ok else 'FAIL')+' cases=2')
raise SystemExit(0 if ok else 1)

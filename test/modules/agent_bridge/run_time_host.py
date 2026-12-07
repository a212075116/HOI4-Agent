import argparse, hashlib, json, os, re, shutil, subprocess, sys, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'tools'));from observe import observe
from host_process import close,pids
from read_live_reference import inspect
def shutdown_requested(owner_seconds,elapsed,stop_requested):
 return bool(stop_requested or (owner_seconds>0 and elapsed>=owner_seconds))
def retain_sample(ledger,snapshot,limit=256):
 if limit<1:raise ValueError('POSITIVE_SAMPLE_LIMIT_REQUIRED')
 ledger['sample_count']=ledger.get('sample_count',0)+1
 ledger['sample_limit']=limit
 ledger['samples'].append(snapshot)
 if len(ledger['samples'])>limit:del ledger['samples'][:-limit]
 ledger['dropped_samples']=ledger['sample_count']-len(ledger['samples'])
p=argparse.ArgumentParser();p.add_argument('--host',type=Path,required=True);p.add_argument('--report',type=Path,required=True);p.add_argument('--with-lifecycle',action='store_true');p.add_argument('--tag',default='CHI');p.add_argument('--owner-seconds',type=int,default=1200);a=p.parse_args()
if not 0<=a.owner_seconds<=86400:raise SystemExit('INVALID_OWNER_LIFETIME')
if not re.fullmatch(r'[A-Z][A-Z0-9]{2}',a.tag):raise SystemExit('VALID_COUNTRY_TAG_REQUIRED')
host,report=a.host.resolve(),a.report.resolve()
if not host.is_relative_to(ROOT/'test/reports') or report.exists() or pids('hoi4.exe'):raise SystemExit('PRIVATE_FRESH_HOST_NO_EXISTING_GAME_REQUIRED')
user=Path((host/'userdir.txt').read_text(encoding='ascii').strip()).resolve()
if not user.is_relative_to(ROOT/'test/reports') or (host/'hoi4.exe').resolve().parent!=host:raise SystemExit('PRIVATE_EXE_USERDIR_REQUIRED')
report.mkdir(parents=True)
for n in ['version.dll','hoi4mcpagent.dll']:shutil.copy2(ROOT/'build/Release'/n,host/n)
command=[str(host/'hoi4.exe'),'-gdpr-compliant','-nolauncher','-start_tag='+a.tag,'-no-plugin-console']
environment=dict(os.environ,HOI4_AGENT_BRIDGE_READONLY='1',HOI4_AGENT_BRIDGE_ACTION_ROOT=str(ROOT),SteamAppId='394360',SteamGameId='394360')
if a.with_lifecycle:environment['HOI4_AGENT_BRIDGE_DIAGNOSTIC_ROOT']=str(ROOT)
process=subprocess.Popen(command,cwd=host,env=environment,creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
ledger=dict(pid=process.pid,host=str(host),command=command,owner_seconds=a.owner_seconds,shutdown_scope='explicit_stop_only' if not a.owner_seconds else 'bounded_self_test',binary_hashes={n:hashlib.sha256((host/n).read_bytes()).hexdigest() for n in ['hoi4.exe','version.dll','hoi4mcpagent.dll']},samples=[],errors=[])
print('STARTED',process.pid,flush=True)
def flush():(report/'live.json').write_text(json.dumps(ledger,indent=2),encoding='utf-8')
flush();started=time.monotonic();last=None
try:
 while (not a.owner_seconds or time.monotonic()-started<a.owner_seconds) and not (report/'stop.request').exists():
  if process.poll() is not None:raise RuntimeError('GAME_EXITED:'+str(process.returncode))
  try:
   s=observe(process.pid)
   if not last or s['state_revision']!=last['state_revision']:
    retain_sample(ledger,s);last=s
   if s['capabilities']['time_control']['available'] and 'reference' not in ledger:
    ledger['reference']=inspect(process.pid,host);print('TIME_ENDPOINT_READY',json.dumps(s),flush=True)
   ledger['latest']=s
  except (ValueError,OSError) as error:ledger['observation_error']=str(error)
  flush();time.sleep(.1)
except (Exception,KeyboardInterrupt) as error:
 ledger['errors'].append(str(error));ledger['monitor_exception']={'type':type(error).__name__,'message':str(error)}
finally:
 ledger['alive_before_close']=process.poll() is None
 ledger['shutdown_requested']=shutdown_requested(a.owner_seconds,time.monotonic()-started,(report/'stop.request').exists())
 ledger['graceful_close']=close(process,60) if ledger['shutdown_requested'] else False;ledger['exit']=process.poll()
 ledger['game_left_running']=ledger['exit'] is None
 if ledger['exit'] is not None:
  try:observe(process.pid);ledger['errors'].append('EXITED_PROCESS_ACCEPTED')
  except (ValueError,OSError) as error:ledger['post_exit']=str(error)
 if ledger['exit'] not in (None,0):ledger['errors'].append('NONZERO_EXIT_NO_KILL')
 (report/'function_log.log').write_text((host/'hoi4mcpagent_function_log.log').read_text(encoding='utf-8',errors='replace'),encoding='utf-8')
 flush();print('GAME_LEFT_RUNNING' if ledger['game_left_running'] else 'CLOSED',json.dumps({k:ledger.get(k) for k in ['pid','exit','errors','monitor_exception','shutdown_requested']}),flush=True)

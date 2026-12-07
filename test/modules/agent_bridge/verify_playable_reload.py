import argparse,json,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
sys.path[:0]=[str(ROOT/'tools'),str(Path(__file__).resolve().parent)]
from act import act
from observe import observe
from read_campaign_context_reference import context_reference
from read_research_reference import research_reference

p=argparse.ArgumentParser(description='Private diagnostic playable reload test; not a public save/load API')
p.add_argument('--host',type=Path,required=True);p.add_argument('--pid',type=int,required=True);p.add_argument('--output',type=Path,required=True)
a=p.parse_args();host=a.host.resolve();out=a.output.resolve()
if not host.is_relative_to(ROOT/'test/reports') or not out.is_relative_to(ROOT/'test/reports') or out.exists():raise SystemExit('FRESH_PRIVATE_OUTPUT_REQUIRED')
user=Path((host/'userdir.txt').read_text(encoding='ascii').strip()).resolve()
if not user.is_relative_to(ROOT/'test/reports') or any((user/'save games'/n).exists() for n in ['Test_01.hoi4','Test_02.hoi4']):raise SystemExit('FRESH_PRIVATE_SAVE_SLOTS_REQUIRED')
out.mkdir(parents=True);ledger={'pid':a.pid,'host':str(host),'steps':[],'errors':[],'accepted':False,'scope':'Private same-process diagnostic savecheck/load plus original StartGame command queue. Not model save/load API or menu unload acceptance.'}
def flush():(out/'result.json').write_text(json.dumps(ledger,indent=2),encoding='utf-8')
def record(name,value):
 ledger['steps'].append({'name':name,'value':value});flush();print(name,json.dumps(value),flush=True);return value

def wait(predicate,seconds=90):
 deadline=time.monotonic()+seconds;failures=[]
 while True:
  try:
   s=observe(a.pid)
   if predicate(s):return s
  except (ValueError,OSError) as error:
   if str(error) not in failures:failures.append(str(error));record('transient_observation',str(error))
  if time.monotonic()>deadline:raise TimeoutError('EXPECTED_NATIVE_STATE_NOT_OBSERVED')
  time.sleep(.15)

def request(value,world):
 path=host/f'reports/lifecycle-{a.pid}.request'
 if path.exists():raise ValueError('DIAGNOSTIC_REQUEST_ALREADY_PENDING')
 path.write_bytes(value.encode('ascii'));record('diagnostic_request',value)
 return wait(lambda s:s['world'] and s['world']['incarnation']==world and (s['capabilities']['time_control']['available'] if value=='s' else not s['capabilities']['time_control']['available']))

def action(name,*args,**kwargs):
 result=act(host,a.pid,name,*args,on_request=lambda v:record('native_request',v),**kwargs);record(name,result)
 if result['code']!='OK' or result['status']!='completed':raise ValueError('SEMANTIC_ACTION_FAILED')
 return result
try:
 initial=wait(lambda s:s['capabilities']['time_control']['available']);record('initial',initial)
 q=action('research.observe')['research'];choice=next(x for x in q['candidates']if x['name']=='basic_machine_tools');assert q['slots'][0]['technology_id']==0
 action('research.start',0,technology=choice['id'])
 saved=record('saved_reference',research_reference(a.pid,host));world=initial['world']['incarnation']
 loaded=request('1',world+1);record('first_loaded',loaded);record('first_loaded_context',context_reference(a.pid,host))
 restored=request('s',world+1);record('first_started',restored)
 action('time.advance',24);changed=record('changed_reference',research_reference(a.pid,host));old=observe(a.pid)
 assert changed['raw']==saved['raw']+24 and changed['slots'][0]['progress_raw']>saved['slots'][0]['progress_raw']
 loaded=request('2',world+2);record('second_loaded',loaded)
 record('second_loaded_context',context_reference(a.pid,host));restored=request('s',world+2);record('second_started',restored)
 stale=act(host,a.pid,'time.pause',snapshot=old,on_request=lambda v:record('stale_request',v));record('stale_response',stale);assert stale['code']=='WORLD_MISMATCH'
 actual=record('restored_reference',research_reference(a.pid,host))
 assert actual['raw']==saved['raw'] and actual['slots']==saved['slots']
 q=action('research.observe')['research'];assert q['slots']==actual['slots']
 action('time.advance',1);final=record('final_reference',research_reference(a.pid,host));assert final['raw']==saved['raw']+1 and final['slots'][0]['progress_raw']>=saved['slots'][0]['progress_raw']
 final_snapshot=record('final_snapshot',observe(a.pid));assert final_snapshot['time']['paused'] and final_snapshot['world']['incarnation']==world+2
 ledger['accepted']=True
except Exception as error:
 ledger['errors'].append(type(error).__name__+':'+str(error));print('FAILED',ledger['errors'],flush=True)
finally:flush()
raise SystemExit(0 if ledger['accepted']else 1)

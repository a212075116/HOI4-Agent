import argparse,json,sys,time,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path[:0]=[str(ROOT/'tools'),str(Path(__file__).resolve().parent)]
from act import act
from episode import capture
from observe import observe
from read_cancel_reference import cancel_reference
p=argparse.ArgumentParser(description='Fixed replay of recorded model timing plan with independent raw state checks; not a policy')
p.add_argument('--host',type=Path,required=True);p.add_argument('--pid',type=int,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--owner-report',type=Path,required=True);a=p.parse_args();out=a.output.resolve();host=a.host.resolve();owner=a.owner_report.resolve()
if out.exists() or any(not v.is_relative_to(ROOT/'test/reports') for v in [out,host,owner]):raise SystemExit('FRESH_PRIVATE_OUTPUT_REQUIRED')
out.mkdir(parents=True);ledger=dict(scope='Fixed recorded move/time plan, independent own-unit raw memory and reverse membership checks before explicit stop. No strategy inference or visual input.',steps=[],states=[],errors=[],accepted=False)
def save():(out/'result.json').write_text(json.dumps(ledger,indent=2),encoding='utf-8')
def operation(op,n=0,**kwargs):
 requests=[];reply=act(host,a.pid,op,n,on_request=requests.append,**kwargs);ledger['steps'].append(dict(operation=op,value=n,parameters=kwargs,requests=requests,receipt=reply));save();print(op,n,reply['code'],flush=True)
 if reply['status']!='completed' or reply['code']!='OK':raise ValueError('ACTION_FAILED')
 return reply

def state():
 x=capture(host,a.pid);ref=cancel_reference(a.pid,host);core=[{k:v for k,v in u.items()if k not in ['action','movement']}for u in x['military']['units']];assert core==ref['units']
 for u,raw in zip(x['military']['units'],ref['native_ratio_inputs']):
  if raw['expected_action_code'] is not None:assert u['action']['code']==raw['expected_action_code']
  if u['movement']['available'] and raw['movement_required_raw']is not None:
   assert u['movement']['required_raw']==raw['movement_required_raw'] and u['movement']['progress_raw']==raw['movement_progress_raw'] and u['movement']['next_province']==raw['path_provinces'][0]
 ledger['states'].append(dict(state=x,reference=ref));save();return next(u for u in x['military']['units']if u['id']=='0000071700000033')
try:
 end=time.monotonic()+90
 while True:
  try:
   if observe(a.pid)['capabilities']['time_control']['available']:break
  except (OSError,ValueError):pass
  if time.monotonic()>end:raise TimeoutError('CONTEXT_TIMEOUT')
  time.sleep(.1)
 operation('campaign.load',4);idle=state();assert idle['action']['code']==1
 operation('military.move',unit='0000071700000033',technology=13253);before=state();rate=int(before['movement']['nominal_rate_raw']);assert before['action']['code']==4 and before['movement']['required_raw']=='770000'
 for hours in [1,1,24,24,1]:
  operation('time.advance',hours);after=state();assert after['action']['code']==4
  assert int(after['movement']['progress_raw'])-int(before['movement']['progress_raw'])==rate*hours
  before=after
 operation('time.advance',1);arrived=state();assert arrived['province']==13253 and arrived['destination']==0 and arrived['action']['code']==1
 operation('campaign.save',5);path=Path((host/'userdir.txt').read_text(encoding='ascii').strip())/'save games/Bridge_5.hoi4';ledger['saved']=dict(path=str(path.resolve()),sha256=hashlib.sha256(path.read_bytes()).hexdigest(),bytes=path.stat().st_size);ledger['accepted']=True
except Exception as error:ledger['errors'].append(type(error).__name__+':'+str(error));print(ledger['errors'],flush=True)
finally:save();(owner/'stop.request').write_text('Independent tactical verification complete; explicit self-test close, no forced kill.',encoding='ascii')
raise SystemExit(0 if ledger['accepted']else 1)

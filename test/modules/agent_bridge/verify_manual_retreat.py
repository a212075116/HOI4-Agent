import argparse,json,sys,time,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path[:0]=[str(ROOT/'tools'),str(Path(__file__).resolve().parent)]
from act import act
from observe import observe
from episode import capture
from read_cancel_reference import cancel_reference
p=argparse.ArgumentParser(description='Deterministic verification replay of recorded model withdrawal; not an embedded game policy')
p.add_argument('--host',type=Path,required=True);p.add_argument('--pid',type=int,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--owner-report',type=Path);a=p.parse_args();out=a.output.resolve();host=a.host.resolve()
if out.exists() or not out.is_relative_to(ROOT/'test/reports'):raise SystemExit('FRESH_PRIVATE_OUTPUT_REQUIRED')
if a.owner_report and not a.owner_report.resolve().is_relative_to(ROOT/'test/reports'):raise SystemExit('PRIVATE_OWNER_REPORT_REQUIRED')
out.mkdir(parents=True);ledger=dict(scope='Deterministic replay of actual model-selected stop/move and timely withdrawal, with independent after-state reads before normal process close; no strategy inference or visual input.',pid=a.pid,steps=[],errors=[],accepted=False)
def save():(out/'result.json').write_text(json.dumps(ledger,indent=2),encoding='utf-8')
def operation(op,value=0,**kwargs):
 requests=[];receipt=act(host,a.pid,op,value,on_request=requests.append,**kwargs);ledger['steps'].append(dict(operation=op,value=value,parameters=kwargs,native_requests=requests,receipt=receipt));save();print(op,receipt['code'],flush=True)
 if receipt['code']!='OK' or receipt['status']!='completed':raise ValueError('REPLAY_ACTION_FAILED')
 return receipt
try:
 end=time.monotonic()+90
 while True:
  try:
   if observe(a.pid)['capabilities']['time_control']['available']:break
  except (ValueError,OSError):pass
  if time.monotonic()>end:raise TimeoutError('INITIAL_CONTEXT_TIMEOUT')
  time.sleep(.2)
 operation('campaign.load',2);operation('military.cancel',unit='0000071000000033');operation('military.move',unit='0000071000000033',technology=2072);operation('time.advance',24)
 before=capture(host,a.pid);ledger['before_timely']=before
 u=next(u for u in before['military']['units']if u['id']=='0000071700000033');assert u['province']==12812 and u['cancel']['combat_memberships']>0 and u['readiness']['organization_ratio_raw']>0
 assert any(e['unit']==u['id'] and e['target']==12757 and e['legal_move'] for e in before['military']['ordinary_movement_options'])
 operation('military.move',unit=u['id'],technology=12757)
 for day in range(1,4):
  operation('time.advance',24);state=capture(host,a.pid);reference=cancel_reference(a.pid,host);assert reference['units']==state['military']['units'];unit=next(v for v in reference['units']if v['id']==u['id']);ledger.setdefault('days',[]).append(dict(day=day,unit=unit,reference=reference));save()
  if unit['province']==12757 and not unit['destination'] and not unit['cancel']['combat_memberships']:
   assert unit['readiness']['organization_ratio_raw']>0;ledger['final_state']=state;ledger['final_reference']=reference;ledger['arrival_day']=day;break
 else:raise AssertionError('WITHDRAWAL_NOT_OBSERVED_WITHIN72H')
 operation('campaign.save',4);path=Path((host/'userdir.txt').read_text(encoding='ascii').strip())/'save games/Bridge_4.hoi4';ledger['saved_success']=dict(path=str(path.resolve()),sha256=hashlib.sha256(path.read_bytes()).hexdigest(),bytes=path.stat().st_size);ledger['accepted']=True
except Exception as error:ledger['errors'].append(type(error).__name__+':'+str(error));print(ledger['errors'],flush=True)
finally:
 save()
 if a.owner_report:(a.owner_report.resolve()/'stop.request').write_text('Independent verification finished; agent-only test normal close, never forced kill.',encoding='ascii')
raise SystemExit(0 if ledger['accepted']else 1)

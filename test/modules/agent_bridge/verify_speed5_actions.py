import argparse,json,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path[:0]=[str(ROOT/'tools'),str(Path(__file__).resolve().parent)]
from act import act
from observe import observe
from read_live_reference import inspect
p=argparse.ArgumentParser(description='Fixed clock-contract checks, not a player strategy or model inference')
p.add_argument('--pid',type=int,required=True);p.add_argument('--host',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();out=a.output.resolve();host=a.host.resolve()
if out.exists()or not out.is_relative_to(ROOT/'test/reports'):raise SystemExit('FRESH_PRIVATE_OUTPUT_REQUIRED')
out.mkdir(parents=True);L=dict(scope='Original native five-speed setter and hourly pause alarm; independent date reads; fixed regression matrix, not model play',pid=a.pid,rows=[],accepted=False,errors=[])
def save():(out/'result.json').write_text(json.dumps(L,indent=2),encoding='utf-8')
try:
 for hours in [13,1,24,1,13,24,1]:
  before=observe(a.pid);requests=[];started=time.monotonic();receipt=act(host,a.pid,'time.advance',hours,on_request=requests.append);after=observe(a.pid);ref=inspect(a.pid,host)
  row=dict(hours=hours,before=before,receipt=receipt,after=after,reference=ref,wall_seconds=time.monotonic()-started,requests=requests);L['rows'].append(row);save()
  assert receipt['status']=='completed'and receipt['code']=='OK'and receipt['paused']
  assert receipt['after_raw']-receipt['before_raw']==hours
  assert after['time']['paused']and after['state']['date']['raw']==receipt['after_raw']==ref['date_window']['0x468']
  time.sleep(.6);stable=observe(a.pid);row['paused_after_wait']=stable;assert stable['state']['date']==after['state']['date']and stable['time']['paused'];save()
  print('advance',hours,'delta',receipt['after_raw']-receipt['before_raw'],'paused',after['time']['paused'],'independent_match=1',flush=True)
 L['accepted']=True
except Exception as e:L['errors'].append(type(e).__name__+':'+str(e));print(L['errors'],flush=True)
finally:save()
raise SystemExit(0 if L['accepted']else 1)

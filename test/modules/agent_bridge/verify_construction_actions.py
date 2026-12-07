import argparse,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/"tools"))
from act import act
from observe import observe
from read_construction_reference import construction_reference
p=argparse.ArgumentParser();p.add_argument("--host",type=Path,required=True);p.add_argument("--pid",type=int,required=True);p.add_argument("--report",type=Path,required=True);p.add_argument("--resume",type=Path);a=p.parse_args()
r=a.report.resolve()
if not r.is_relative_to(ROOT/"test/reports") or r.exists():raise SystemExit("FRESH_PRIVATE_REPORT_REQUIRED")
r.mkdir(parents=True);ledger=dict(pid=a.pid,host=str(a.host.resolve()),steps=[],errors=[])
def record(name,value):
    ledger["steps"].append(dict(name=name,result=value));print(name,value["status"],value["code"],flush=True);return value
try:
    data=record("observe",act(a.host,a.pid,"construction.observe"))["construction"]
    previous=json.loads(a.resume.read_text(encoding="utf-8")) if a.resume else None
    if previous:
        assert previous["pid"]==a.pid and previous["host"]==str(a.host.resolve())
        ledger["resumed_from"]=str(a.resume.resolve())
    ledger["before"]=previous["before"] if previous else construction_reference(a.pid,a.host)
    if not previous:
        for key in ["civilian_factories","military_factories","available_civilian_factories"]:assert data[key]==ledger["before"][key]
    choices=[x for x in data["locations"] if x["can_queue_civilian"]];assert choices and (previous or not data["queue"])
    location=choices[0]["id"];kind=data["civilian_type"];ledger["selection"]=dict(location=location,type=kind,count=1)
    if previous:
        assert previous["selection"]["location"]==location and previous["selection"]["type"]==kind
        result=record("queue-already-confirmed",next(x["result"] for x in previous["steps"] if x["name"]=="queue"))
    else:result=record("queue",act(a.host,a.pid,"construction.queue",location,technology=kind))
    assert result["status"]=="completed" and result["code"]=="OK"
    queued=record("queued-observe",act(a.host,a.pid,"construction.observe"))["construction"]
    before=construction_reference(a.pid,a.host);ledger["queued_reference"]=before
    assert len(queued["queue"])==1 and len(before["queue"])==1
    assert before["queue"][0]["location"]==location and before["queue"][0]["type"]==kind
    assert before["queue"][0]["progress_raw"]==queued["queue"][0]["progress_raw"]
    for name,place,building in [("duplicate",location,kind),("foreign-state",1,kind),("invalid-building",location,65535)]:
        denial=record(name,act(a.host,a.pid,"construction.queue",place,technology=building));assert denial["status"]=="rejected",denial
    assert construction_reference(a.pid,a.host)["queue"]==before["queue"]
    step=record("natural-day",act(a.host,a.pid,"time.advance",24));assert step["code"]=="OK"
    after=record("after-day",act(a.host,a.pid,"construction.observe"))["construction"]
    reference=construction_reference(a.pid,a.host);ledger["after_reference"]=reference
    assert reference["raw"]-before["raw"]==24
    assert reference["queue"][0]["progress_raw"]>before["queue"][0]["progress_raw"]
    assert after["queue"][0]["progress_raw"]==reference["queue"][0]["progress_raw"]
    assert reference["civilian_factories"]==ledger["before"]["civilian_factories"]
    assert reference["queue"][0]["assigned_factories"]>0 and observe(a.pid)["time"]["paused"]
except (Exception,KeyboardInterrupt) as error:ledger["errors"].append(type(error).__name__+":"+str(error))
finally:
    ledger["accepted"]=not ledger["errors"];(r/"result.json").write_text(json.dumps(ledger,indent=2),encoding="utf-8");print(json.dumps(dict(accepted=ledger["accepted"],errors=ledger["errors"])),flush=True)
raise SystemExit(0 if ledger["accepted"] else 1)

import argparse,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/"tools"))
from act import act
from observe import observe
from read_production_reference import production_reference
p=argparse.ArgumentParser();p.add_argument("--host",type=Path,required=True);p.add_argument("--pid",type=int,required=True);p.add_argument("--report",type=Path,required=True);a=p.parse_args()
r=a.report.resolve()
if not r.is_relative_to(ROOT/"test/reports") or r.exists():raise SystemExit("FRESH_PRIVATE_REPORT_REQUIRED")
r.mkdir(parents=True);ledger=dict(pid=a.pid,host=str(a.host.resolve()),steps=[],errors=[])
def record(name,value,ok=True):
    ledger["steps"].append(dict(name=name,result=value));print(name,value["status"],value["code"],flush=True)
    if ok:assert value["status"]=="completed" and value["code"]=="OK",value
    return value
try:
    data=record("observe",act(a.host,a.pid,"production.observe"))["production"];ledger["before"]=production_reference(a.pid,a.host)
    assert data["lines"]==ledger["before"]["lines"]
    infantry=next(x for x in data["lines"] if x["equipment"]=="infantry_equipment_0")
    record("assign-infantry",act(a.host,a.pid,"production.assign",infantry["line"],technology=infantry["requested_factories"]+1))
    choices=data["equipment_choices"];equipment=next(x["equipment"] for x in choices if x["name"]=="artillery_equipment_1" and x["military_line_supported"])
    record("create-artillery",act(a.host,a.pid,"production.create",equipment))
    current=record("created-observe",act(a.host,a.pid,"production.observe"))["production"]
    artillery=next(x for x in current["lines"] if x["equipment"]=="artillery_equipment_1")
    record("assign-artillery",act(a.host,a.pid,"production.assign",artillery["line"],technology=2))
    before=production_reference(a.pid,a.host);ledger["assigned_reference"]=before
    assert next(x for x in before["lines"] if x["equipment"]=="artillery_equipment_1")["active_factories"]==2
    for name,op,index,amount in [("invalid-line","production.assign",2047,1),("duplicate-design","production.create",equipment,0),("naval-unsupported","production.create",0,0)]:
        reply=record(name,act(a.host,a.pid,op,index,technology=amount),False);assert reply["status"]=="rejected",reply
    assert production_reference(a.pid,a.host)["lines"]==before["lines"]
    record("natural-day",act(a.host,a.pid,"time.advance",24))
    after=record("after-day",act(a.host,a.pid,"production.observe"))["production"];reference=production_reference(a.pid,a.host);ledger["after_reference"]=reference
    assert after["lines"]==reference["lines"] and reference["raw"]-before["raw"]==24
    old=next(x for x in before["lines"] if x["equipment"]=="artillery_equipment_1");new=next(x for x in reference["lines"] if x["equipment"]=="artillery_equipment_1")
    assert new["produced_raw"]>old["produced_raw"] and new["active_factories"]==2
    assert observe(a.pid)["time"]["paused"]
except (Exception,KeyboardInterrupt) as error:ledger["errors"].append(type(error).__name__+":"+str(error))
finally:
    ledger["accepted"]=not ledger["errors"];(r/"result.json").write_text(json.dumps(ledger,indent=2),encoding="utf-8");print(json.dumps(dict(accepted=ledger["accepted"],errors=ledger["errors"])),flush=True)
raise SystemExit(0 if ledger["accepted"] else 1)

import argparse
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/"tools"))
from act import act
from observe import observe
from read_research_reference import research_reference

p=argparse.ArgumentParser(description="Normal research selection and natural progress; no visual or cheat path")
p.add_argument("--host",type=Path,required=True);p.add_argument("--pid",type=int,required=True);p.add_argument("--report",type=Path,required=True)
a=p.parse_args();report=a.report.resolve()
if not report.is_relative_to(ROOT/"test/reports") or report.exists():raise SystemExit("FRESH_PRIVATE_REPORT_REQUIRED")
report.mkdir(parents=True)
ledger=dict(pid=a.pid,host=str(a.host.resolve()),steps=[],errors=[])
def record(name,receipt):
    ledger["steps"].append(dict(name=name,receipt=receipt));print(name,receipt["status"],receipt["code"],flush=True)
    assert receipt["status"]=="completed" and receipt["code"]=="OK",receipt
try:
    ledger["before"]=research_reference(a.pid,a.host)
    current=act(a.host,a.pid,"research.observe");record("observe",current)
    data=current["research"];assert data["country"]["tag"]=="CHI" and len(data["slots"])>=2
    choices={item["name"]:item["id"] for item in data["candidates"]}
    selected=[]
    for slot,name in [(0,"basic_machine_tools"),(1,"construction1")]:
        assert data["slots"][slot]["technology_id"]==0 and name in choices
        receipt=act(a.host,a.pid,"research.start",slot,technology=choices[name]);record(name,receipt)
        selected.append(dict(slot=slot,name=name,id=choices[name]))
    assigned=act(a.host,a.pid,"research.observe");record("assigned",assigned)
    ledger["assigned_reference"]=research_reference(a.pid,a.host)
    assert assigned["research"]["slots"]==ledger["assigned_reference"]["slots"]
    before=ledger["assigned_reference"]
    for name,slot,tech in [("occupied",0,choices["construction1"]),("unknown-id",15,4096)]:
        receipt=act(a.host,a.pid,"research.start",slot,technology=tech)
        ledger["steps"].append(dict(name=name,receipt=receipt));assert receipt["status"]=="rejected",receipt
    assert research_reference(a.pid,a.host)["slots"]==before["slots"]
    record("natural-day",act(a.host,a.pid,"time.advance",24))
    after=act(a.host,a.pid,"research.observe");record("after-day",after)
    ledger["after_reference"]=research_reference(a.pid,a.host)
    assert after["research"]["slots"]==ledger["after_reference"]["slots"]
    assert ledger["after_reference"]["raw"]-before["raw"]==24
    for selection in selected:
        old=before["slots"][selection["slot"]];new=ledger["after_reference"]["slots"][selection["slot"]]
        assert new["technology_id"]==selection["id"] and new["technology"]==selection["name"]
        assert new["progress_raw"]>old["progress_raw"],(old,new)
    ledger["selected"]=selected;ledger["final_snapshot"]=observe(a.pid)
    assert ledger["final_snapshot"]["time"]["paused"]
except (Exception,KeyboardInterrupt) as error:
    ledger["errors"].append(type(error).__name__+":"+str(error))
finally:
    ledger["accepted"]=not ledger["errors"]
    (report/"result.json").write_text(json.dumps(ledger,indent=2),encoding="utf-8")
    print(json.dumps(dict(accepted=ledger["accepted"],errors=ledger["errors"])),flush=True)
raise SystemExit(0 if ledger["accepted"] else 1)

import argparse,json,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/"tools"))
from episode import capture,apply_decision
from act import act
from read_cancel_reference import cancel_reference as military_reference
from read_neighbor_reference import neighbor_reference
p=argparse.ArgumentParser(description="Actual singleplayer native redeployment verification; never visual or cheat control")
p.add_argument("--host",type=Path,required=True);p.add_argument("--pid",type=int,required=True);p.add_argument("--output",type=Path,required=True);p.add_argument("--unoccupied-neighbor",action="store_true");a=p.parse_args()
r=a.output.resolve()
if r.exists():raise SystemExit("FRESH_REPORT_REQUIRED")
r.mkdir(parents=True);ledger=dict(accepted=False,steps=[])
def save(): (r/"result.json").write_text(json.dumps(ledger,indent=2),encoding="utf-8")
def decide(state,operation,parameter,secondary,reason,unit=None):
 s=state["snapshot"];d=dict(operation=operation,parameter=parameter,secondary=secondary,world=s["world"]["incarnation"],action_revision=s["action_revision"],reason=reason)
 if unit is not None:d["unit"]=unit
 started=time.monotonic();v=apply_decision(a.host,a.pid,state,d);v["elapsed_ms"]=round((time.monotonic()-started)*1000);ledger["steps"].append(v);save()
 if v["receipt"]["code"]!="OK":raise ValueError("ACTION_NOT_CONFIRMED:"+v["receipt"]["code"])
 return v["after"]
try:
 state=capture(a.host,a.pid);ledger["before"]=state;units=state["military"]["units"]
 if a.unoccupied_neighbor:
  option=next(x for x in state["military"]["movement_options"] if x["legal_redeploy"] and not x["occupied_by_own_unit"])
  chosen=next(x for x in units if x["id"]==option["unit"]);target=option["target"];ledger["neighbor_selection"]=option;ledger["neighbor_reference"]=neighbor_reference(a.pid,a.host,state["military"]["movement_options"]);assert state["military"]["military_context_version"]==2
 else:
  chosen=next(x for x in units if not x["destination"]);target=next(x["province"] for x in units if x["province"]!=chosen["province"])
 identity=chosen["id"];ledger.update(unit=identity,origin=chosen["province"],target=target);save()
 state=decide(state,"military.redeploy",0,target,"Move one idle own division to the selected structured legal destination, using the original normal strategic redeployment; no position writes.",identity)
 ref=military_reference(a.pid,a.host);ledger["queued_reference"]=ref;assert ref["units"]==[{k:v for k,v in row.items()if k not in ("action","movement")}for row in state["military"]["units"]]
 selected=next(x for x in ref["units"] if x["id"]==identity);assert selected["destination"]==target
 ledger["repeat_refusal"]=act(a.host,a.pid,"military.redeploy",technology=target,unit=identity);assert ledger["repeat_refusal"]["status"]=="rejected";save()
 for turn in range(16):
  current=next(x for x in state["military"]["units"] if x["id"]==identity)
  if current["province"]==target and not current["destination"]:break
  state=decide(state,"time.advance",6,0,"Allow six natural hours of the already queued normal movement, then re-observe; total verification budget96h.")
  ref=military_reference(a.pid,a.host);assert ref["units"]==[{k:v for k,v in row.items()if k not in ("action","movement")}for row in state["military"]["units"]];ledger["last_reference"]=ref;save()
 final=next(x for x in ref["units"] if x["id"]==identity)
 assert final["province"]==target and final["destination"]==0 and state["snapshot"]["time"]["paused"]
 ledger.update(accepted=True,final_unit=final,final_reference=ref);save();print(json.dumps(dict(accepted=True,unit=identity,origin=chosen["province"],final=final,steps=len(ledger["steps"]))))
except Exception as e:
 ledger["error"]=str(e);save();print(json.dumps(dict(accepted=False,error=str(e))));raise SystemExit(1)

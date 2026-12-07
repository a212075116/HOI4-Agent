"""Contract checks for an explicit current-snapshot research replacement."""
import copy,sys
from pathlib import Path
root=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/"tools"))
import episode
if "research.replace" not in episode.ALLOWED:
 print("RESEARCH_REPLACE_UNAVAILABLE fixture_only=1");raise SystemExit(1)
snapshot={"world":{"incarnation":2},"action_revision":9,"mode":"singleplayer","time":{"paused":True},"capabilities":{"research":{"available":True,"start_available":True}}}
state={"snapshot":snapshot,"research":{"replacement_available":True,"slots":[{"slot":0,"technology_id":11},{"slot":1,"technology_id":12},{"slot":2,"technology_id":0}],"candidates":[{"id":13,"native_start_check_passed":True},{"id":14,"native_start_check_passed":False}]}}
decision={"operation":"research.replace","parameter":0,"secondary":13,"world":2,"action_revision":9}
assert episode.validate_decision(state,decision)==("research.replace",0,13)
def reject(s,d):
 try:episode.validate_decision(s,d)
 except ValueError:return
 raise AssertionError("ACCEPTED_INVALID_REPLACEMENT")
s=copy.deepcopy(state);s["research"]["replacement_available"]=False;reject(s,decision)
s=copy.deepcopy(state);s["snapshot"]["mode"]="multiplayer";reject(s,decision)
s=copy.deepcopy(state);s["snapshot"]["time"]["paused"]=False;reject(s,decision)
s=copy.deepcopy(state);s["snapshot"]["capabilities"]["research"]["start_available"]=False;reject(s,decision)
d=dict(decision,world=3);reject(state,d)
d=dict(decision,action_revision=8);reject(state,d)
d=dict(decision,parameter=2);reject(state,d)
d=dict(decision,parameter=3);reject(state,d)
d=dict(decision,secondary=11);reject(state,d)
d=dict(decision,secondary=12);reject(state,d)
d=dict(decision,secondary=14);reject(state,d)
d=dict(decision,secondary=15);reject(state,d)
s=copy.deepcopy(state);s["research"]["slots"].append({"slot":0,"technology_id":11});reject(s,decision)
s=copy.deepcopy(state);s["research"]["candidates"].append({"id":13,"native_start_check_passed":True});reject(s,decision)
d=dict(decision,secondary=True);reject(state,d)
d=dict(decision);del d["parameter"];reject(state,d)
d=dict(decision);del d["secondary"];reject(state,d)
s=copy.deepcopy(state);s["research"]["slots"].append({"slot":1,"technology_id":99});reject(s,decision)
s=copy.deepcopy(state);s["research"]["slots"][1]["slot"]=-1;reject(s,decision)
print("RESEARCH_REPLACE_CONTRACT_OK cases=20 fixture_only=1")

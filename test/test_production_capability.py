"""Production create capability: explicit current owned variant or fail closed."""
import copy,importlib.util,sys
from pathlib import Path
root=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else Path(__file__).resolve().parents[1];p=root/"tools/production_observation.py"
if not p.is_file():print("PRODUCTION_NEW_CAPABILITY_UNAVAILABLE fixture_only=1");raise SystemExit(1)
spec=importlib.util.spec_from_file_location("prod_cap_fixture",p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
s={"snapshot":{"mode":"singleplayer","time":{"paused":True},"capabilities":{"production":{"available":True,"assign_available":True,"create_available":False},"actions":{"allowed":["production.assign"]}}},"production":{"create_capability_version":1,"equipment_choices_available":True,"equipment_choices":[{"equipment":4,"equipment_id":"0000000100000046","military_line_supported":True,"already_producing":False},{"equipment":5,"equipment_id":"0000000200000046","military_line_supported":False,"already_producing":False},{"equipment":6,"equipment_id":"0000000300000046","military_line_supported":True,"already_producing":True}]}}
m.integrate_production_capability(s);assert s["snapshot"]["capabilities"]["production"]["create_available"] and "production.create" in s["snapshot"]["capabilities"]["actions"]["allowed"];m.validate_production_create(s,4,0)
def reject(state,index=4,secondary=0):
 try:m.validate_production_create(state,index,secondary)
 except ValueError:return
 raise AssertionError("INVALID_CREATE_ACCEPTED")
x=copy.deepcopy(s);x["snapshot"]["mode"]="multiplayer";reject(x)
x=copy.deepcopy(s);x["snapshot"]["time"]["paused"]=False;reject(x)
x=copy.deepcopy(s);x["production"]["equipment_choices_available"]=False;reject(x)
x=copy.deepcopy(s);x["snapshot"]["capabilities"]["production"]["create_available"]=False;reject(x)
reject(s,5);reject(s,6);reject(s,7);reject(s,4,1);reject(s,True);reject(s,-1);reject(s,4096)
x=copy.deepcopy(s);x["production"]["equipment_choices"].append(copy.deepcopy(x["production"]["equipment_choices"][0]));reject(x)
x=copy.deepcopy(s);x["production"]["equipment_choices"][0]["equipment_id"]="bad";reject(x)
x=copy.deepcopy(s);x["production"]["equipment_choices"][0]["already_producing"]=None;reject(x)
x=copy.deepcopy(s);x["production"]["equipment_choices"][0]["military_line_supported"]=1;reject(x)
x=copy.deepcopy(s);x["production"]["create_capability_version"]=2;reject(x)
x=copy.deepcopy(s);x["production"]["create_capability_version"]=True;reject(x)
x=copy.deepcopy(s);x["snapshot"]["time"]=None;reject(x);m.integrate_production_capability(x)
x=copy.deepcopy(s);x["snapshot"]["capabilities"]=None;reject(x);m.integrate_production_capability(x)
x=copy.deepcopy(s);x["production"]=None;reject(x);m.integrate_production_capability(x)
x=copy.deepcopy(s);x["production"]["equipment_choices"]=None;reject(x)
x=copy.deepcopy(s);x["production"]["create_capability_version"]=2;x["snapshot"]["capabilities"]["production"]["create_available"]=False;m.integrate_production_capability(x);assert not x["snapshot"]["capabilities"]["production"]["create_available"]
# Verify that the real episode capture exposes the capability and validates current choices.
from unittest.mock import patch
sys.path.insert(0,str(root/"tools"));import episode
snapshot=copy.deepcopy(s["snapshot"]);snapshot.update(session={"id":"1-0000000000000001"},world={"incarnation":1},action_revision=7)
with patch.object(episode,"observe",side_effect=[copy.deepcopy(snapshot),copy.deepcopy(snapshot)]),patch.object(episode,"act",return_value={"code":"OK","production":copy.deepcopy(s["production"])}):
 captured=episode._capture_once("host",1,queries=("production.observe",))
assert captured["snapshot"]["capabilities"]["production"]["create_available"] and "production.create" in captured["snapshot"]["capabilities"]["actions"]["allowed"]
decision={"operation":"production.create","parameter":4,"secondary":0,"world":1,"action_revision":7};assert episode.validate_decision(captured,decision)==("production.create",4,0)
bad=dict(decision);del bad["parameter"]
try:episode.validate_decision(captured,bad)
except ValueError:pass
else:raise AssertionError("MISSING_EXPLICIT_INDEX_ACCEPTED")
print("PRODUCTION_NEW_CAPABILITY_OK cases=26 fixture_only=1")

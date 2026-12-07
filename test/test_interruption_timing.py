"""Fixture for model-visible interruption timing; counters are not event-onset proof."""
from pathlib import Path
import importlib.util,sys
path=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else Path(__file__).resolve().parents[1]/"tools/player_session.py"
sys.path.insert(0,str(path.parent));spec=importlib.util.spec_from_file_location("timing_fixture",path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
f=getattr(m,"interruption_timing",None)
if not callable(f):print("INTERRUPTION_TIMING_UNAVAILABLE fixture_only=1");raise SystemExit(1)
def check(receipt,hours,raw,checks,gap,post):
 x=f(receipt,hours,raw);assert x["hour_checks"]==checks and x["observed_minus_hour_checks"]==gap and x["post_receipt_additional_hours"]==post and x["scope"]=="counter_difference_not_event_onset"
check({"wait":{"hour_checks":47},"after_raw":148},48,148,47,1,0)
check({"wait":{"hour_checks":12},"after_raw":113},13,113,12,1,0)
check({"wait":{"hour_checks":216},"after_raw":316},216,316,216,0,0)
check({"wait":{"hour_checks":47},"after_raw":147},48,148,47,1,1)
check({"wait":{"hour_checks":0},"after_raw":100},0,100,0,0,0)
check({"after_raw":148},48,148,None,None,0)
check({"wait":{"hour_checks":True},"after_raw":148},48,148,None,None,0)
check({"wait":{"hour_checks":49},"after_raw":148},48,148,None,None,0)
check({"wait":{"hour_checks":-1},"after_raw":148},48,148,None,None,0)
check({"wait":{"hour_checks":47},"after_raw":146},48,148,47,1,None)
check({"wait":{"hour_checks":47},"after_raw":149},48,148,47,1,None)
check({},48,148,None,None,None)
check(None,48,148,None,None,None)
check({"wait":{"hour_checks":0},"after_raw":100},True,100,None,None,None)
# Exercise the full PlayerSession interruption handoff, not just the helper.
import copy,tempfile
from unittest.mock import patch
before={"snapshot":{"session":{"id":"123-0000000000000001"},"world":{"incarnation":1},"mode":"singleplayer","time":{"paused":True},"action_revision":2,"state":{"date":{"raw":100}},"capabilities":{"events":{"choose_available":True}}}}
after=copy.deepcopy(before);after["snapshot"]["state"]["date"]["raw"]=113;after["snapshot"]["action_revision"]=3;after["events"]={"available":True,"complete":True,"pending_count":1,"events":[{"id":7}]}
receipt={"request_id":"1","status":"completed","code":"EVENT_REQUIRED","paused":True,"before_raw":100,"after_raw":113,"world":1,"wait":{"hour_checks":12,"reason_mask":0,"unit":"0000000000000000"}}
with tempfile.TemporaryDirectory() as tmp, patch.object(m,"capture",side_effect=[copy.deepcopy(before),copy.deepcopy(after)]), patch.object(m,"observe",return_value=before["snapshot"]), patch.object(m,"act",return_value=receipt):
 s=m.PlayerSession(Path(tmp),123,Path(tmp)/"out",max_actions=5,max_hours=48,max_seconds=600)
 msg={"turn":1,"decision":{"operation":"time.advance","parameter":24,"secondary":0,"world":1,"action_revision":2,"reason":"fixture"}}
 assert s.step(msg) is None and s.record["observed_hours"]==13 and s.record["charged_hours"]==13
 assert s.state["interruption"]["timing"]["observed_minus_hour_checks"]==1 and s.state["interruption"]["timing"]["scope"]=="counter_difference_not_event_onset"
print("INTERRUPTION_TIMING_OK cases=15 fixture_only=1")

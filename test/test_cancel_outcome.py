"""Cancellation outcome never equates a cleared order with combat exit."""
import importlib.util,sys,copy
from pathlib import Path
path=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else Path(__file__).resolve().parents[1]/"tools/player_session.py";sys.path.insert(0,str(path.parent));spec=importlib.util.spec_from_file_location("cancel_fixture",path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);f=getattr(m,"cancel_outcome",None)
if not callable(f):print("CANCEL_OUTCOME_UNAVAILABLE fixture_only=1");raise SystemExit(1)
u="0000000200000033"
def state(combat):return {"military":{"units":[{"id":u,"combat":combat}]}}
a=f(state({"available":True,"memberships":1}),u);assert a["combat_exit_observed"] is False and a["completion_scope"]=="goal_current_no_destination_observed_not_combat_exit"
a=f(state({"available":True,"memberships":0}),u);assert a["combat_exit_observed"] is True
a=f(state({"available":False}),u);assert a["combat_exit_observed"] is None
a=f(state({"available":True,"memberships":True}),u);assert a["combat_exit_observed"] is None
a=f(state({"available":True,"memberships":-1}),u);assert a["combat_exit_observed"] is None
a=f({"military":{"units":[]}},u);assert a["combat_exit_observed"] is None
x=state({"available":True,"memberships":0});x["military"]["units"].append(copy.deepcopy(x["military"]["units"][0]));assert f(x,u)["combat_exit_observed"] is None
# Exercise a completed stop receipt whose next snapshot still has combat membership.
import tempfile
from unittest.mock import patch
snap={"session":{"id":"123-0000000000000001"},"world":{"incarnation":1},"mode":"singleplayer","time":{"paused":True},"action_revision":2,"state":{"date":{"raw":100}}}
before={"snapshot":snap,"military":{"units":[{"id":u,"combat":{"available":True,"memberships":1}}]}}
after=copy.deepcopy(before);receipt={"request_id":"1","status":"completed","code":"OK","before_raw":100,"after_raw":100,"world":1,"paused":True}
with tempfile.TemporaryDirectory() as tmp,patch.object(m,"capture",side_effect=[copy.deepcopy(before),copy.deepcopy(after)]),patch.object(m,"observe",return_value=snap),patch.object(m,"act",return_value=receipt):
 session=m.PlayerSession(Path(tmp),123,Path(tmp)/"out",max_actions=5,max_hours=24,max_seconds=600)
 msg={"turn":1,"decision":{"operation":"military.cancel","parameter":0,"secondary":0,"unit":u,"world":1,"action_revision":2,"reason":"fixture"}}
 session.step(msg);assert session.state["action_outcome"]["combat_exit_observed"] is False
# The transport receipt must not promise combat exit either.
import act as transport
snap2={"session":{"id":"123-0000000000000001"},"world":{"incarnation":1},"action_revision":2,"capabilities":{"military":{"cancel_available":True,"full_unit_id_actions":True}}}
with patch.object(transport,"exchange",return_value={"status":"completed","code":"OK"}):
 reply=transport.act("unused",123,"military.cancel",snapshot=snap2,unit=u)
 assert reply["completion_scope"]=="goal_current_no_destination_observed_not_combat_exit"
with patch.object(transport,"exchange",return_value={"status":"rejected","code":"CONTEXT_UNAVAILABLE"}):
 reply=transport.act("unused",123,"military.cancel",snapshot=snap2,unit=u)
 assert "completion_scope" not in reply
print("CANCEL_OUTCOME_OK cases=10 fixture_only=1")

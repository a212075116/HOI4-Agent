import argparse,copy,io,json,queue,sys,tempfile,threading,unittest
from pathlib import Path
from unittest.mock import patch
p=argparse.ArgumentParser(add_help=False);p.add_argument("--source-root",type=Path,default=Path(__file__).resolve().parents[3]);a,rest=p.parse_known_args()
if not (a.source_root/"tools/player_session.py").is_file():
 print("player_session available=0 PLAYER_SESSION_MISSING synthetic_only=1");raise SystemExit(1)
sys.path.insert(0,str(a.source_root/"tools"));import player_session as ps
class SessionTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.state={"snapshot":dict(session={"id":"123-0000000000000001"},world={"incarnation":1},mode="singleplayer",time={"paused":True},action_revision=2,state={"date":{"raw":100}})};self.calls=[]
  self.patches=[patch.object(ps,"capture",side_effect=lambda *args:copy.deepcopy(self.state)),patch.object(ps,"observe",side_effect=lambda pid:copy.deepcopy(self.state["snapshot"])),patch.object(ps,"act",side_effect=self.act)]
  for p in self.patches:p.start()
 def tearDown(self):
  for p in reversed(self.patches):p.stop()
  self.temp.cleanup()
 def act(self,host,pid,op,param=0,**kw):
  self.calls.append((op,param));callback=kw.get("on_request")
  if callback:callback(dict(request_id=str(len(self.calls)),request_hex="00"*64,phase="prepared_before_exchange"))
  self.state["snapshot"]["state"]["date"]["raw"]+=param if op in ("time.advance","time.wait") else 0;self.state["snapshot"]["action_revision"]+=1
  return dict(request_id=str(len(self.calls)),status="completed",code="OK")
 def session(self,**kw):return ps.PlayerSession(Path(self.temp.name),123,Path(self.temp.name)/("case"+str(len(list(Path(self.temp.name).iterdir())))),**kw)
 def message(self,s,op="time.advance",param=2):
  snap=s.state["snapshot"];return dict(turn=s.record["actions"]+1,decision=dict(operation=op,parameter=param,secondary=0,world=1,action_revision=snap["action_revision"],reason="Model test decision"))
 def test_advance_uses_guarded_native_wait(self):
  s=self.session();s.step(self.message(s));self.assertEqual(self.calls,[("time.wait",2)]);self.assertEqual(s.record["steps"][0]["native_operation"],"time.wait")
 def test_valid_and_trace(self):
  s=self.session();s.step(self.message(s));self.assertEqual(s.record["observed_hours"],2);self.assertEqual(s.record["charged_hours"],2);self.assertEqual(s.record["steps"][0]["native_request"]["request_id"],"1");self.assertTrue((s.output/"receipt-0001.json").exists())
 def test_campaign_save_zero_hour_action(self):
  s=self.session(max_actions=1);self.assertEqual(s.step(self.message(s,"campaign.save",1)),"ACTION_BUDGET_EXHAUSTED");self.assertEqual(s.record["actions"],1);self.assertEqual(s.record["observed_hours"],0);self.assertEqual(s.record["charged_hours"],0);self.assertTrue((s.output/"receipt-0001.json").exists())
 def test_default_load_policy_blocks_before_dispatch(self):
  s=self.session()
  with self.assertRaisesRegex(ValueError,"CAMPAIGN_LOAD_DISABLED_IN_PLAY_SESSION"):s.step(self.message(s,"campaign.load",1))
  self.assertFalse(self.calls);self.assertEqual(s.record["actions"],0);self.assertEqual(s.record["observed_hours"],0)
  self.assertFalse(s.record["host_policy"]["allow_campaign_load"])
 def test_load_policy_cannot_be_set_by_model(self):
  s=self.session();m=self.message(s,"campaign.load",1);m["allow_campaign_load"]=True
  with self.assertRaisesRegex(ValueError,"UNKNOWN_MESSAGE_FIELD"):s.step(m)
  self.assertFalse(self.calls)
 def test_load_policy_requires_bool(self):
  with self.assertRaisesRegex(ValueError,"BOOLEAN_LOAD_POLICY_REQUIRED"):self.session(allow_campaign_load="yes")
 def test_load_rebind_and_no_hour_refund(self):
  s=self.session(allow_campaign_load=True);s.step(self.message(s));old_hours=s.record["charged_hours"]
  def load(*args,**kwargs):
   before=self.state["snapshot"]["state"]["date"]["raw"];self.state["snapshot"]["world"]={"incarnation":2};self.state["snapshot"]["state"]["date"]["raw"]=40;self.state["snapshot"]["action_revision"]+=1
   return dict(request_id="load1",status="completed",code="OK",world=2,paused=True,before_raw=before,after_raw=40,action_revision=self.state["snapshot"]["action_revision"])
  with patch.object(ps,"act",side_effect=load):s.step(self.message(s,"campaign.load",1))
  self.assertEqual(s.identity["world"]["incarnation"],2);self.assertEqual(s.record["initial_identity"]["world"]["incarnation"],1);self.assertEqual(s.record["charged_hours"],old_hours);self.assertEqual(s.record["observed_hours"],old_hours);self.assertEqual(len(s.record["world_transitions"]),1)
  m=self.message(s);m["decision"]["world"]=2;s.step(m);self.assertEqual(s.record["charged_hours"],old_hours+2)
 def test_load_receipt_cannot_authorize_other_world(self):
  s=self.session(allow_campaign_load=True)
  def load(*args,**kwargs):
   self.state["snapshot"]["world"]={"incarnation":2}
   return dict(request_id="bad",status="completed",code="OK",world=3,paused=True,before_raw=100,after_raw=100,action_revision=2)
  with patch.object(ps,"act",side_effect=load),self.assertRaisesRegex(ValueError,"LOAD_TRANSITION_NOT_CONFIRMED"):s.step(self.message(s,"campaign.load",1))
  self.assertEqual(s.identity["world"]["incarnation"],1);self.assertFalse(s.record["world_transitions"])
 def test_normal_military_unit_forwarding(self):
  s=self.session();m=self.message(s,"military.attack",0);m["decision"]["unit"]="0000071000000033";m["decision"]["secondary"]=13250;seen=[]
  def dispatch(*args,**kwargs):seen.append(kwargs);return self.act(*args,**kwargs)
  with patch.object(ps,"act",side_effect=dispatch):s.step(m)
  self.assertEqual(seen[0]["unit"],"0000071000000033");self.assertEqual(s.record["charged_hours"],0)
 def test_cancel_zero_hour_and_unit_forwarding(self):
  s=self.session();m=self.message(s,"military.cancel",0);m["decision"]["unit"]="0000071000000033";seen=[]
  def dispatch(*args,**kwargs):seen.append(kwargs);return self.act(*args,**kwargs)
  with patch.object(ps,"act",side_effect=dispatch):s.step(m)
  self.assertEqual(seen[0]["unit"],"0000071000000033");self.assertEqual(s.record["charged_hours"],0)
 def test_hour_budget(self):
  s=self.session(max_hours=3);s.step(self.message(s));
  with self.assertRaisesRegex(ValueError,"HOUR_BUDGET"):s.step(self.message(s))
  self.assertEqual(len(self.calls),1)
 def test_action_budget(self):
  s=self.session(max_actions=1);self.assertEqual(s.step(self.message(s)),"ACTION_BUDGET_EXHAUSTED")
  with self.assertRaisesRegex(ValueError,"ACTION_BUDGET"):s.step(self.message(s))
 def test_turn_mismatch(self):
  s=self.session();m=self.message(s);m["turn"]=2
  with self.assertRaisesRegex(ValueError,"TURN"):s.step(m)
  self.assertFalse(self.calls)
 def test_foreign_world(self):
  s=self.session();self.state["snapshot"]["world"]={"incarnation":2}
  with self.assertRaisesRegex(ValueError,"WORLD_CHANGED"):s.step(self.message(s))
  self.assertFalse(self.calls)
 def test_stale(self):
  s=self.session();self.state["snapshot"]["action_revision"]+=1
  with self.assertRaisesRegex(ValueError,"STALE_NO_RESEND"):s.step(self.message(s))
 def test_unpause(self):
  s=self.session();self.state["snapshot"]["time"]["paused"]=False
  with self.assertRaisesRegex(ValueError,"EXTERNAL_UNPAUSE"):s.step(self.message(s))
 def test_forbidden(self):
  s=self.session()
  with self.assertRaisesRegex(ValueError,"UNSUPPORTED"):s.step(self.message(s,"console",0))
  self.assertFalse(self.calls)
 def test_unknown_field(self):
  s=self.session();m=self.message(s);m["shell"]="anything"
  with self.assertRaisesRegex(ValueError,"UNKNOWN_MESSAGE"):s.step(m)
 def test_reason(self):
  s=self.session();m=self.message(s);m["decision"].pop("reason")
  with self.assertRaisesRegex(ValueError,"REASON"):s.step(m)
 def test_bool_context(self):
  s=self.session();m=self.message(s);m["decision"]["world"]=True
  with self.assertRaisesRegex(ValueError,"INTEGER_CONTEXT"):s.step(m)
 def test_wall_reserve(self):
  s=self.session(max_seconds=129)
  with self.assertRaisesRegex(ValueError,"INSUFFICIENT_WALL"):s.step(self.message(s))
 def test_stop(self):
  s=self.session();self.assertEqual(s.step(dict(turn=1,stop="Done")),"MODEL_STOP");self.assertTrue(s.finish("MODEL_STOP")["paused_confirmed"]);self.assertFalse(self.calls)
 def test_rejected_no_retry(self):
  s=self.session()
  with patch.object(ps,"act",return_value=dict(status="rejected",code="CONTEXT_UNAVAILABLE",request_id="x")) as call:
   with self.assertRaisesRegex(ValueError,"NATIVE_ACTION_NOT_CONFIRMED"):s.step(self.message(s))
   self.assertEqual(call.call_count,1)
  self.assertEqual(s.record["charged_hours"],2);self.assertTrue((s.output/"receipt-0001.json").exists())
 def test_capture_fail_retains_receipt(self):
  s=self.session()
  with patch.object(ps,"capture",side_effect=ValueError("OBSERVATION_CONTEXT_CHANGED")):
   with self.assertRaises(ValueError):s.step(self.message(s))
  self.assertEqual(len(self.calls),1);self.assertIn("receipt",s.record["steps"][0]);self.assertEqual(s.record["steps"][0]["status"],"failed_no_resend")
 def test_finish_changed_world_does_not_pause(self):
  s=self.session();self.state["snapshot"]["world"]={"incarnation":2};self.state["snapshot"]["time"]["paused"]=False
  self.assertFalse(s.finish("ERROR")["paused_confirmed"]);self.assertFalse(self.calls)
 def test_json_guards(self):
  for raw in ['{"turn":1,"turn":2}','{"turn":NaN}','[]','x'*16385,r'{"turn":1,"reason":"\ud800"}']:
   with self.assertRaises(ValueError):ps.parse_message(raw)
 def test_eof_reader(self):
  inbox=queue.Queue()
  ps.stdin_reader(inbox,io.StringIO(""),threading.Event())
  self.assertEqual(inbox.get_nowait(),"")
 def test_native_request_precedes_exchange(self):
  import act as client
  state=copy.deepcopy(self.state["snapshot"]);state["capabilities"]={"focus":{"available":True,"select_available":True}};events=[]
  with patch.object(client,"ticks",return_value=0),patch.object(client,"exchange",side_effect=lambda *args:events.append("exchange") or dict(code="OK")):
   client.act(Path(self.temp.name),123,"focus.select",1,snapshot=state,on_request=lambda r:events.append(("prepared",len(r["request_hex"]))))
  self.assertEqual(events,[("prepared",128),"exchange"])
if __name__=="__main__":unittest.main(argv=[sys.argv[0]]+rest)

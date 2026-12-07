from pathlib import Path
import sys,unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/"tools"))
import act as client
from episode import validate_decision
METHOD="diplomacy.request_military_access"
class Tests(unittest.TestCase):
 def snapshot(self):return dict(session=dict(id="1-0000000000000001"),world=dict(incarnation=2),action_revision=3,capabilities=dict(actions=dict(available=True),diplomacy=dict(available=True),politics=dict(available=True)))
 def catalog(self):return dict(available=True,catalog_complete=True,capability_catalog_version=1,supported_actions=[METHOD],military_access=dict(targets=[dict(country_id=4,available=True,can_request=True)]))
 def state(self):return dict(snapshot=self.snapshot(),politics=dict(diplomacy=self.catalog()))
 def decision(self):return dict(operation=METHOD,parameter=4,secondary=0,world=2,action_revision=3)
 def test_eligible(self):self.assertEqual(validate_decision(self.state(),self.decision()),(METHOD,4,0))
 def test_catalog_fail_closed(self):
  for key,val in [("capability_catalog_version",None),("capability_catalog_version",2),("supported_actions",[]),("catalog_complete",False)]:
   s=self.state();s['politics']['diplomacy'][key]=val
   with self.subTest(key=key,val=val),self.assertRaises(ValueError):validate_decision(s,self.decision())
 def test_target_rejected(self):
  for value in [0,32768,True,5]:
   d=self.decision();d['parameter']=value
   with self.subTest(value=value),self.assertRaises(ValueError):validate_decision(self.state(),d)
 def test_unavailable_target(self):
  for field in ['available','can_request']:
   s=self.state();s['politics']['diplomacy']['military_access']['targets'][0][field]=False
   with self.assertRaises(ValueError):validate_decision(s,self.decision())
 def test_wire_and_receipt_scope(self):
  with patch('act.require_native_method'),patch('act.ticks',return_value=0),patch('act.exchange',return_value=dict(code='OK'))as exchange:
   r=client.act(Path('unused'),1,METHOD,4,snapshot=self.snapshot());v=client.REQUEST.unpack(exchange.call_args.args[2]);self.assertEqual((v[1],v[2],v[3],v[9],v[10]),(1,64,35,4,0));self.assertEqual(r['completion_scope'],'original_request_processed_not_permission_granted')
 def test_invalid_input_no_exchange(self):
  for kwargs in [dict(hours=True),dict(hours=0),dict(hours=32768),dict(technology=1),dict(technology=False),dict(unit='0000000100000033')]:
   args=dict(hours=4);args.update(kwargs)
   with patch('act.exchange')as exchange,self.assertRaises(ValueError):client.act(Path('unused'),1,METHOD,snapshot=self.snapshot(),**args)
   exchange.assert_not_called()
 def test_current_catalog(self):
  with patch('act.act',return_value=dict(code='OK',politics=dict(diplomacy=self.catalog()))),patch('act.observe',return_value=self.snapshot()):self.assertEqual(client.require_native_method(None,1,self.snapshot(),METHOD),self.catalog())
 def test_old_dll_missing_catalog(self):
  with patch('act.act',return_value=dict(code='OK',politics={})),patch('act.observe',return_value=self.snapshot()),self.assertRaisesRegex(ValueError,'NATIVE_METHOD_UNAVAILABLE'):client.require_native_method(None,1,self.snapshot(),METHOD)
 def test_stale_query_context(self):
  for key,val in [('action_revision',4),('world',dict(incarnation=3)),('session',dict(id='other'))]:
   changed=self.snapshot();changed[key]=val
   with patch('act.act',return_value=dict(code='OK',politics=dict(diplomacy=self.catalog()))),patch('act.observe',return_value=changed),self.assertRaisesRegex(ValueError,'CONTEXT_CHANGED'):client.require_native_method(None,1,self.snapshot(),METHOD)
if __name__=='__main__':unittest.main()

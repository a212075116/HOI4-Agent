from pathlib import Path
import sys,unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/"tools"))
from act import act,REQUEST
from episode import validate_decision
class Tests(unittest.TestCase):
 def snapshot(self):return dict(session=dict(id='1-0000000000000001'),world=dict(incarnation=2),action_revision=3,capabilities=dict(actions=dict(available=True),diplomacy=dict(available=True)))
 def state(self):
  s=self.snapshot();return dict(snapshot=s,politics=dict(diplomacy=dict(available=True,catalog_complete=True,capability_catalog_version=1,supported_actions=['diplomacy.justification_options','diplomacy.justify_state'],targets=[dict(country_id=10)])),war_justification_options=dict(available=True,complete=True,target_country_id=10,goal_type='take_state',context={k:s[k]for k in ('session','world','action_revision')},options=[dict(state_id=85,can_start=True)]))
 def decision(self,op='diplomacy.justify_state',state=85):return dict(operation=op,parameter=10,secondary=state,world=2,action_revision=3)
 def test_start(self):self.assertEqual(validate_decision(self.state(),self.decision()),('diplomacy.justify_state',10,85))
 def test_query(self):self.assertEqual(validate_decision(self.state(),self.decision('diplomacy.justification_options',0)),('diplomacy.justification_options',10,0))
 def test_stale_quote(self):
  for k,v in [('action_revision',4),('world',dict(incarnation=3)),('session',dict(id='other'))]:
   s=self.state();s['war_justification_options']['context'][k]=v
   with self.assertRaises(ValueError):validate_decision(s,self.decision())
 def test_invalid_quote(self):
  for k,v in [('available',False),('complete',False),('target_country_id',5),('goal_type','annex_everything'),('options',[])]:
   s=self.state();s['war_justification_options'][k]=v
   with self.assertRaises(ValueError):validate_decision(s,self.decision())
 def test_unaffordable_or_illegal(self):
  s=self.state();s['war_justification_options']['options'][0]['can_start']=False
  with self.assertRaises(ValueError):validate_decision(s,self.decision())
 def test_old_dll(self):
  s=self.state();s['politics']['diplomacy']['supported_actions']=[]
  with self.assertRaises(ValueError):validate_decision(s,self.decision())
 def test_wire(self):
  with patch('act.require_native_method'),patch('act.ticks',return_value=0),patch('act.exchange',return_value=dict(code='OK'))as exchange:
   r=act(Path('unused'),1,'diplomacy.justify_state',10,technology=85,snapshot=self.snapshot());v=REQUEST.unpack(exchange.call_args.args[2]);self.assertEqual((v[1],v[2],v[3],v[9],v[10]),(1,64,48,10,85));self.assertEqual(r['completion_scope'],'native_justification_started_not_finished_goal_or_war_declaration')
 def test_bad_input(self):
  for op,t,st in [('diplomacy.justify_state',0,85),('diplomacy.justify_state',True,85),('diplomacy.justify_state',10,True),('diplomacy.justify_state',10,100001),('diplomacy.justification_options',10,85)]:
   with self.assertRaises(ValueError):act(Path('unused'),1,op,t,technology=st,snapshot=self.snapshot())
if __name__=='__main__':unittest.main()

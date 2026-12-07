from pathlib import Path
import sys,unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/"tools"))
from act import act,REQUEST
from episode import validate_decision
class Tests(unittest.TestCase):
 def snapshot(self):return dict(session=dict(id='1-0000000000000001'),world=dict(incarnation=2),action_revision=3,capabilities=dict(actions=dict(available=True),politics=dict(available=True)))
 def state(self):
  s=self.snapshot();return dict(snapshot=s,politics=dict(decisions=dict(available=True,catalog_complete=True,capability_catalog_version=1,supported_actions=['decisions.describe','decisions.select'],decisions=[dict(id=8,key='normal_decision',normal_select_supported=True,can_select=True)])),decision_details=dict(available=True,decision_id=8,key='normal_decision',context={k:s[k]for k in ('session','world','action_revision')}))
 def decision(self,op='decisions.select'):return dict(operation=op,parameter=8,secondary=0,world=2,action_revision=3)
 def test_selection(self):self.assertEqual(validate_decision(self.state(),self.decision()),('decisions.select',8,0))
 def test_describe_does_not_need_previous_details(self):
  s=self.state();s.pop('decision_details');self.assertEqual(validate_decision(s,self.decision('decisions.describe')),('decisions.describe',8,0))
 def test_select_requires_current_details(self):
  for key,val in [('decision_id',9),('key','other'),('available',False),('context',{})]:
   s=self.state();s['decision_details'][key]=val
   with self.assertRaises(ValueError):validate_decision(s,self.decision())
 def test_hidden_or_unsupported(self):
  for key,val in [('decisions',[]),('available',False),('catalog_complete',False),('capability_catalog_version',2),('supported_actions',[])]:
   s=self.state();s['politics']['decisions'][key]=val
   with self.assertRaises(ValueError):validate_decision(s,self.decision())
 def test_not_normal_or_ineligible(self):
  for key in ['normal_select_supported','can_select']:
   s=self.state();s['politics']['decisions']['decisions'][0][key]=False
   with self.assertRaises(ValueError):validate_decision(s,self.decision())
 def test_wire(self):
  with patch('act.require_native_method')as gate,patch('act.ticks',return_value=0),patch('act.exchange',return_value=dict(code='OK'))as exchange:
   r=act(Path('unused'),1,'decisions.select',8,snapshot=self.snapshot());v=REQUEST.unpack(exchange.call_args.args[2]);self.assertEqual((v[1],v[2],v[3],v[9],v[10]),(1,64,46,8,0));self.assertEqual(gate.call_args.kwargs,dict(query='politics.observe',domain='decisions'));self.assertEqual(r['completion_scope'],'original_command_executed_not_all_script_effects_verified')
 def test_invalid_input(self):
  for kwargs in [dict(hours=0),dict(hours=32769),dict(hours=True),dict(technology=True),dict(technology=1),dict(unit='0000000100000033')]:
   args=dict(hours=8);args.update(kwargs)
   with patch('act.exchange')as exchange,self.assertRaises(ValueError):act(Path('unused'),1,'decisions.select',snapshot=self.snapshot(),**args)
   exchange.assert_not_called()
if __name__=='__main__':unittest.main()

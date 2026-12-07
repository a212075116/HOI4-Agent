import sys,unittest,copy
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'tools'))
from episode import validate_decision
import act as client
class Tests(unittest.TestCase):
 def state(self):
  snap=dict(session={'id':'1-0000000000000001'},world={'incarnation':2},action_revision=3)
  return dict(snapshot=snap,military=dict(armies=dict(capability_catalog_version=1,catalog_complete=True,supported_actions=['military.army_leader_options','military.army_leader_assign'],targets=[dict(index=1,id='0000024500000035',eligible=True)])),army_leader_options=dict(army_id='0000024500000035',army_index=1,context=copy.deepcopy(snap),can_remove=False,candidates=[dict(index=1,leader={'id':'0000000100000036'})]))
 def decision(self,op='military.army_leader_assign'):return dict(operation=op,parameter=1,secondary=0 if op.endswith('options')else 1,world=2,action_revision=3,reason='Choose current native general')
 def test_options_and_assign(self):
  self.assertEqual(validate_decision(self.state(),self.decision()),('military.army_leader_assign',1,1));validate_decision(self.state(),self.decision('military.army_leader_options'))
 def test_stale_context(self):
  for key,value in [('world',{'incarnation':3}),('action_revision',4),('session',{'id':'other'})]:
   s=self.state();s['army_leader_options']['context'][key]=value
   with self.assertRaises(ValueError):validate_decision(s,self.decision())
 def test_quote_army_identity(self):
  s=self.state();s['army_leader_options']['army_id']='0000024600000035'
  with self.assertRaises(ValueError):validate_decision(s,self.decision())
 def test_no_quote_or_unknown_choice(self):
  s=self.state();s.pop('army_leader_options')
  with self.assertRaises(ValueError):validate_decision(s,self.decision())
  d=self.decision();d['secondary']=2
  with self.assertRaises(ValueError):validate_decision(self.state(),d)
 def test_remove_needs_native_can_remove(self):
  d=self.decision();d['secondary']=0
  with self.assertRaises(ValueError):validate_decision(self.state(),d)
  s=self.state();s['army_leader_options']['can_remove']=True;validate_decision(s,d)
 def test_no_unit_alias(self):
  d=self.decision();d['unit']='0000000100000033'
  with self.assertRaises(ValueError):validate_decision(self.state(),d)
 def test_options_cannot_take_choice(self):
  d=self.decision('military.army_leader_options');d['secondary']=1
  with self.assertRaises(ValueError):validate_decision(self.state(),d)
 def test_wire_and_catalog(self):
  snap=dict(session={'id':'1-0000000000000001'},world={'incarnation':2},action_revision=3,capabilities={});seen=[]
  def exchange(h,p,payload):seen.append(client.REQUEST.unpack(payload));return {'code':'CONTEXT_UNAVAILABLE'}
  with patch.object(client,'require_native_method',return_value={})as c,patch.object(client,'exchange',side_effect=exchange),patch.object(client,'ticks',return_value=0):client.act(Path('unused'),1,'military.army_leader_assign',1,snapshot=snap,technology=2)
  self.assertEqual(seen[0][1:4],(1,64,53));self.assertEqual(seen[0][-2:],(1,2));c.assert_called_once()
if __name__=='__main__':unittest.main()

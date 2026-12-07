import unittest,sys,copy,json,subprocess
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'tools'))
from episode import validate_decision
import act as client
class Tests(unittest.TestCase):
 def state(self):
  unit='000040c200001269';army='0000024500000035'
  return dict(snapshot=dict(world={'incarnation':2},action_revision=3),military=dict(units=[dict(id=unit,destination=0,action={'code':1},exercise={'army':{'id':army}})],armies=dict(capability_catalog_version=1,catalog_complete=True,supported_actions=['military.plan_assign'],targets=[dict(id=army,can_receive_unit=True,battle_plan_tree=dict(available=True,orders=[dict(id=1,native_type=2,auxiliary=False,assigned_units=[])]))])))
 def decision(self):return dict(operation='military.plan_assign',parameter=0,secondary=1,unit='000040c200001269',world=2,action_revision=3,reason='Assign the observed reinforcement to its own original frontline')
 def test_valid(self):self.assertEqual(validate_decision(self.state(),self.decision()),('military.plan_assign',0,1))
 def test_unknown_or_other_army_unit(self):
  for field,value in [('unit','000040c300001269'),('parameter',1),('secondary',0),('secondary',2147483648)]:
   d=self.decision();d[field]=value
   with self.assertRaises(ValueError):validate_decision(self.state(),d)
 def test_own_group_and_current_membership_required(self):
  s=self.state();s['military']['units'][0]['exercise']['army']=None
  with self.assertRaises(ValueError):validate_decision(s,self.decision())
 def test_target_shape_and_duplicate(self):
  for field,value in [('native_type',1),('auxiliary',True),('assigned_units',None),('assigned_units',['000040c200001269']),('id',7)]:
   s=self.state();s['military']['armies']['targets'][0]['battle_plan_tree']['orders'][0][field]=value
   with self.assertRaises(ValueError):validate_decision(s,self.decision())
 def test_old_capability_closed(self):
  s=self.state();s['military']['armies']['supported_actions']=[]
  with self.assertRaises(ValueError):validate_decision(s,self.decision())
 def test_moving_and_training_denied(self):
  s=self.state();s['military']['units'][0]['destination']=317
  with self.assertRaises(ValueError):validate_decision(s,self.decision())
  s=self.state();s['military']['armies']['targets'][0]['can_receive_unit']=False
  with self.assertRaises(ValueError):validate_decision(s,self.decision())
 def test_full_wire_and_catalog_first(self):
  snap=dict(session={'id':'1-0000000000000001'},world={'incarnation':2},action_revision=3,capabilities={'military':{'full_unit_id_actions':True}});seen=[]
  def exchange(h,p,payload):seen.append(client.UNIT_REQUEST.unpack(payload));return dict(code='CONTEXT_UNAVAILABLE')
  with patch.object(client,'require_native_method',return_value={})as gate,patch.object(client,'exchange',side_effect=exchange),patch.object(client,'ticks',return_value=0):client.act(Path('unused'),1,'military.plan_assign',0,snapshot=snap,technology=1,unit='000040c200001269')
  self.assertEqual(seen[0][1:4],(2,72,63));self.assertEqual(seen[0][-3:],(0,1,0x40c200001269));gate.assert_called_once()
 def test_invalid_cli_input(self):
  for hours,plan,unit in [(1,1,'000040c200001269'),(0,0,'000040c200001269'),(0,2147483648,'000040c200001269'),(0,1,'1269')]:
   with self.assertRaisesRegex(ValueError,'PLAN_ASSIGN_INPUT'):client.act(Path('unused'),1,'military.plan_assign',hours,snapshot={'world':{'incarnation':2},'capabilities':{'military':{'full_unit_id_actions':True}}},technology=plan,unit=unit)
 def test_cli_requires_plan_before_observing(self):
  v=subprocess.run([sys.executable,str(Path(client.__file__)),'--host','unused','--pid','1','military.plan_assign','--unit','000040c200001269'],capture_output=True,text=True)
  self.assertEqual(v.returncode,1);self.assertEqual(json.loads(v.stdout)['code'],'PLAN_ASSIGN_PLAN_ID_REQUIRED')
if __name__=='__main__':unittest.main()

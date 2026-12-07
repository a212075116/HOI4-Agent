import sys,unittest,copy,tempfile
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'tools'))
from episode import validate_decision
import act as client
class Tests(unittest.TestCase):
 def state(self):return dict(snapshot=dict(world={'incarnation':2},action_revision=3),military=dict(armies=dict(capability_catalog_version=1,catalog_complete=True,supported_actions=['military.army_assign'],targets=[dict(index=1,id='0000024500000035',eligible=True)]),units=[dict(id='0000000100000033',exercise=dict(army=None))]))
 def decision(self):return dict(operation='military.army_assign',parameter=0,secondary=1,unit='0000000100000033',world=2,action_revision=3,reason='Group own divisions normally')
 def test_current(self):self.assertEqual(validate_decision(self.state(),self.decision()),('military.army_assign',0,1))
 def test_existing_plan_receive_is_action_specific(self):
  s=self.state();t=s['military']['armies']['targets'][0];t.update(eligible=False,can_receive_unit=True,orders_count=1)
  self.assertEqual(validate_decision(s,self.decision()),('military.army_assign',0,1))
 def test_receive_false_overrides_legacy_eligibility(self):
  for value in [False,1,'true',None]:
   s=self.state();s['military']['armies']['targets'][0]['can_receive_unit']=value
   with self.assertRaises(ValueError):validate_decision(s,self.decision())
 def test_no_foreign_unit(self):
  d=self.decision();d['unit']='0000000100000034'
  with self.assertRaisesRegex(ValueError,'CURRENT_TARGET'):validate_decision(self.state(),d)
 def test_same_group(self):
  s=self.state();s['military']['units'][0]['exercise']['army']={'id':'0000024500000035'}
  with self.assertRaises(ValueError):validate_decision(s,self.decision())
 def test_ineligible_target(self):
  s=self.state();s['military']['armies']['targets'][0]['eligible']=False
  with self.assertRaises(ValueError):validate_decision(s,self.decision())
 def test_target_missing_or_version_or_incomplete(self):
  for k,v in [('targets',[]),('capability_catalog_version',2),('catalog_complete',False)]:
   s=self.state();s['military']['armies'][k]=v
   with self.assertRaises(ValueError):validate_decision(s,self.decision())
 def test_stale(self):
  d=self.decision();d['action_revision']=2
  with self.assertRaisesRegex(ValueError,'CONTEXT'):validate_decision(self.state(),d)
 def test_wire_full_unit_and_catalog_first(self):
  snap=dict(session={'id':'1-0000000000000001'},world={'incarnation':2},action_revision=3,capabilities={'military':{'full_unit_id_actions':True}});seen=[]
  def exchange(h,p,payload):seen.append(client.UNIT_REQUEST.unpack(payload));return {'code':'CONTEXT_UNAVAILABLE'}
  with patch.object(client,'require_native_method',return_value={})as catalog,patch.object(client,'exchange',side_effect=exchange),patch.object(client,'ticks',return_value=0):client.act(Path('unused'),1,'military.army_assign',0,snapshot=snap,technology=1,unit='0000000100000033')
  self.assertEqual(seen[0][1:4],(2,72,50));self.assertEqual(seen[0][-3:],(0,1,0x100000033));catalog.assert_called_once()
 def test_zero_target_and_legacy_index_denied(self):
  for target,unit in [(0,'0000000100000033'),(4097,'0000000100000033'),(1,'1')]:
   with self.assertRaises(ValueError):client.act(Path('unused'),1,'military.army_assign',0,snapshot=dict(world={'incarnation':2},capabilities={'military':{'full_unit_id_actions':True}}),technology=target,unit=unit)
if __name__=='__main__':unittest.main()

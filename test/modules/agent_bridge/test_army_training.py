import sys,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'tools'))
from episode import validate_decision
import act as client
class Tests(unittest.TestCase):
 def state(self):return dict(snapshot=dict(world={'incarnation':2},action_revision=3),military=dict(armies=dict(capability_catalog_version=1,catalog_complete=True,supported_actions=['military.army_training'],targets=[dict(index=1,training=dict(can_request_start=True,can_request_stop=False))])))
 def decision(self):return dict(operation='military.army_training',parameter=1,secondary=1,world=2,action_revision=3,reason='Explicit whole-army scope')
 def test_start(self):self.assertEqual(validate_decision(self.state(),self.decision()),('military.army_training',1,1))
 def test_stop_needs_active(self):
  d=self.decision();d['secondary']=0
  with self.assertRaises(ValueError):validate_decision(self.state(),d)
  s=self.state();s['military']['armies']['targets'][0]['training']['can_request_stop']=True;validate_decision(s,d)
 def test_no_unit_scope_alias(self):
  d=self.decision();d['unit']='0000000100000033'
  with self.assertRaises(ValueError):validate_decision(self.state(),d)
 def test_unknown_and_disabled(self):
  for k,v in [('targets',[]),('capability_catalog_version',2),('catalog_complete',False)]:
   s=self.state();s['military']['armies'][k]=v
   with self.assertRaises(ValueError):validate_decision(s,self.decision())
 def test_invalid_mode(self):
  for enabled in [2,True,-1]:
   d=self.decision();d['secondary']=enabled
   with self.assertRaises(ValueError):validate_decision(self.state(),d)
 def test_wire_is_group_index_not_unit(self):
  snap=dict(session={'id':'1-0000000000000001'},world={'incarnation':2},action_revision=3,capabilities={});seen=[]
  def exchange(h,p,payload):seen.append(client.REQUEST.unpack(payload));return {'code':'CONTEXT_UNAVAILABLE'}
  with patch.object(client,'require_native_method',return_value={})as catalog,patch.object(client,'exchange',side_effect=exchange),patch.object(client,'ticks',return_value=0):client.act(Path('unused'),1,'military.army_training',1,snapshot=snap,technology=1)
  self.assertEqual(seen[0][1:4],(1,64,51));self.assertEqual(seen[0][-2:],(1,1));catalog.assert_called_once()
 def test_invalid_inputs_before_catalog(self):
  for army,mode,unit in [(0,1,None),(4097,1,None),(1,2,None),(1,True,None),(1,1,'0000000100000033')]:
   with self.assertRaises(ValueError),patch.object(client,'require_native_method')as c:client.act(Path('unused'),1,'military.army_training',army,snapshot=dict(world={'incarnation':2},capabilities={}),technology=mode,unit=unit)
if __name__=='__main__':unittest.main()

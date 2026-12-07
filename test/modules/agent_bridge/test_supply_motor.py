import sys,unittest,copy
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'tools'))
from episode import validate_decision
from act import act,REQUEST
class Tests(unittest.TestCase):
 def state(self):return dict(snapshot=dict(session={'id':'7-0000000000000001'},world={'incarnation':2},action_revision=3,capabilities={}),military=dict(supply_nodes=dict(available=True,complete=True,capability_catalog_version=1,supported_actions=['supply.set_motorization'],nodes=[dict(province=11366,motorization_level=0,can_set_motorization=True)])))
 def decision(self):return dict(operation='supply.set_motorization',parameter=11366,secondary=1,world=2,action_revision=3,reason='normal node setting')
 def test_valid(self):self.assertEqual(validate_decision(self.state(),self.decision()),('supply.set_motorization',11366,1))
 def test_distinct_level_transitions(self):
  for before,after in [(0,1),(1,2),(2,0),(2,1),(1,0),(0,2)]:
   with self.subTest(before=before,after=after):
    s=self.state();s['military']['supply_nodes']['nodes'][0]['motorization_level']=before
    d=self.decision();d['secondary']=after
    self.assertEqual(validate_decision(s,d),('supply.set_motorization',11366,after))
 def test_missing_foreign_unsupported_or_same(self):
  for change in ['missing','denied','same','method','version','complete']:
   s=self.state();c=s['military']['supply_nodes']
   if change=='missing':c['nodes']=[]
   elif change=='denied':c['nodes'][0]['can_set_motorization']=False
   elif change=='same':c['nodes'][0]['motorization_level']=1
   elif change=='method':c['supported_actions']=[]
   elif change=='version':c['capability_catalog_version']=2
   else:c['complete']=False
   with self.subTest(change=change),self.assertRaises(ValueError):validate_decision(s,self.decision())
 def test_bad_inputs(self):
  for key,value in [('secondary',-1),('secondary',3),('secondary',True),('unit','0000000100000033'),('world',3),('action_revision',4),('parameter',True)]:
   d=self.decision();d[key]=value
   with self.subTest(key=key,value=value),self.assertRaises(ValueError):validate_decision(self.state(),d)
 def test_wire(self):
  s=self.state();catalog=s['military']['supply_nodes']
  with patch('act.require_native_method',return_value=catalog),patch('act.ticks',return_value=100),patch('act.exchange',return_value=dict(code='OK'))as e:
   act(Path('unused'),7,'supply.set_motorization',11366,snapshot=s['snapshot'],technology=1)
  b=REQUEST.unpack(e.call_args.args[2]);self.assertEqual((b[1:4],b[9:]),((1,64,68),(11366,1)))
 def test_no_send_invalid(self):
  for province,level in [(0,1),(100001,1),(11366,-1),(11366,3),(11366,True)]:
   with self.subTest(province=province,level=level),patch('act.exchange')as e,self.assertRaises(ValueError):act(Path('unused'),7,'supply.set_motorization',province,snapshot=self.state()['snapshot'],technology=level)
   e.assert_not_called()
if __name__=='__main__':unittest.main()

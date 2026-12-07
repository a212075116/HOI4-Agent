from pathlib import Path
import sys,unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/"tools"))
from act import act,UNIT_REQUEST
from episode import validate_decision
METHODS=['air.assign_region','air.mission_enable','air.mission_disable','air.region_options']
class Tests(unittest.TestCase):
 def snapshot(self):return dict(session=dict(id='1-0000000000000001'),world=dict(incarnation=2),action_revision=3,capabilities=dict(actions=dict(available=True),military=dict(full_unit_id_actions=True)))
 def state(self):
  s=self.snapshot();return dict(snapshot=s,military=dict(air=dict(available=True,capability_catalog_version=1,supported_actions=METHODS,wings=[dict(id='0000000100000045',air_superiority=dict(can_enable=True,can_disable=False),interception=dict(can_enable=True,can_disable=False))])),air_region_options=dict(complete=True,wing_id='0000000100000045',context={k:s[k]for k in ('session','world','action_revision')},regions=[dict(id=12,can_assign=True)],can_unassign=False))
 def decision(self,operation='air.assign_region',secondary=12):return dict(operation=operation,parameter=0,secondary=secondary,unit='0000000100000045',world=2,action_revision=3)
 def test_region(self):self.assertEqual(validate_decision(self.state(),self.decision()),('air.assign_region',0,12))
 def test_stale_options(self):
  for key,val in [('action_revision',4),('world',dict(incarnation=3)),('session',dict(id='other'))]:
   s=self.state();s['air_region_options']['context'][key]=val
   with self.assertRaisesRegex(ValueError,'OPTIONS'):validate_decision(s,self.decision())
 def test_options_fail_closed(self):
  for key,val in [('wing_id','wrong'),('complete',False),('regions',[])]:
   s=self.state();s['air_region_options'][key]=val
   with self.assertRaises(ValueError):validate_decision(s,self.decision())
 def test_missions(self):
  for mask in [1,4]:self.assertEqual(validate_decision(self.state(),self.decision('air.mission_enable',mask)),('air.mission_enable',0,mask))
  for mask in [0,2,2048,True]:
   with self.assertRaises(ValueError):validate_decision(self.state(),self.decision('air.mission_enable',mask))
 def test_disable_requires_active(self):
  with self.assertRaises(ValueError):validate_decision(self.state(),self.decision('air.mission_disable',1))
 def test_query_target(self):self.assertEqual(validate_decision(self.state(),self.decision('air.region_options',0)),('air.region_options',0,0))
 def test_wire(self):
  for op,code,value in [('air.assign_region',37,12),('air.mission_enable',38,1),('air.mission_disable',39,4)]:
   with patch('act.require_native_method'),patch('act.ticks',return_value=0),patch('act.exchange',return_value=dict(code='OK'))as exchange:
    act(Path('unused'),1,op,snapshot=self.snapshot(),technology=value,unit='0000000100000045');v=UNIT_REQUEST.unpack(exchange.call_args.args[2]);self.assertEqual((v[1],v[2],v[3],v[9],v[10],v[11]),(2,72,code,0,value,0x100000045))
 def test_query_secondary_rejected(self):
  with self.assertRaises(ValueError):act(Path('unused'),1,'air.region_options',snapshot=self.snapshot(),technology=1,unit='0000000100000045')
if __name__=='__main__':unittest.main()

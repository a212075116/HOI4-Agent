from pathlib import Path
import sys,unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/"tools"))
from act import act,UNIT_REQUEST
from episode import validate_decision
METHODS=['navy.set_mission','navy.add_fleet_region','navy.fleet_region_options']
class Tests(unittest.TestCase):
 def snapshot(self):return dict(session=dict(id='1-0000000000000001'),world=dict(incarnation=2),action_revision=3,capabilities=dict(actions=dict(available=True),military=dict(full_unit_id_actions=True)))
 def state(self):
  s=self.snapshot();return dict(snapshot=s,military=dict(navy=dict(available=True,capability_catalog_version=1,supported_actions=METHODS,fleets=[dict(id='000000010000003d',task_forces=[dict(id='0000003900000033',can_request_patrol=True,can_request_hold=False)])])),navy_region_options=dict(complete=True,fleet_id='000000010000003d',context={k:s[k]for k in ('session','world','action_revision')},regions=[dict(id=173,can_add=True)]))
 def decision(self,operation='navy.add_fleet_region',unit='000000010000003d',secondary=173):return dict(operation=operation,parameter=0,secondary=secondary,unit=unit,world=2,action_revision=3)
 def test_region(self):self.assertEqual(validate_decision(self.state(),self.decision()),('navy.add_fleet_region',0,173))
 def test_wrong_identity_kind(self):
  for d in [self.decision(unit='0000003900000033'),self.decision('navy.set_mission',secondary=1)]:
   with self.assertRaises(ValueError):validate_decision(self.state(),d)
 def test_stale_context(self):
  for k,v in [('action_revision',4),('world',dict(incarnation=3)),('session',dict(id='other'))]:
   s=self.state();s['navy_region_options']['context'][k]=v
   with self.assertRaisesRegex(ValueError,'OPTIONS'):validate_decision(s,self.decision())
 def test_old_catalog(self):
  for k,v in [('available',False),('capability_catalog_version',2),('supported_actions',[])]:
   s=self.state();s['military']['navy'][k]=v
   with self.assertRaises(ValueError):validate_decision(s,self.decision())
 def test_patrol(self):self.assertEqual(validate_decision(self.state(),self.decision('navy.set_mission','0000003900000033',1)),('navy.set_mission',0,1))
 def test_hold_requires_eligible(self):
  with self.assertRaises(ValueError):validate_decision(self.state(),self.decision('navy.set_mission','0000003900000033',0))
 def test_wire(self):
  for op,code,val,unit in [('navy.set_mission',42,1,'0000003900000033'),('navy.add_fleet_region',41,173,'000000010000003d')]:
   with patch('act.require_native_method')as gate,patch('act.ticks',return_value=0),patch('act.exchange',return_value=dict(code='OK'))as exchange:
    r=act(Path('unused'),1,op,snapshot=self.snapshot(),technology=val,unit=unit);v=UNIT_REQUEST.unpack(exchange.call_args.args[2]);self.assertEqual((v[1],v[2],v[3],v[9],v[10],v[11]),(2,72,code,0,val,int(unit,16)));self.assertEqual(gate.call_args.kwargs,dict(query='military.observe',domain='navy'))
    if op=='navy.set_mission':self.assertEqual(r['completion_scope'],'mission_type_observed_not_patrol_success')
 def test_invalid(self):
  for op,val in [('navy.set_mission',8),('navy.set_mission',True),('navy.add_fleet_region',0),('navy.add_fleet_region',4096),('navy.fleet_region_options',1)]:
   with self.assertRaises(ValueError):act(Path('unused'),1,op,snapshot=self.snapshot(),technology=val,unit='000000010000003d')
if __name__=='__main__':unittest.main()

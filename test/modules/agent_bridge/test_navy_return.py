from pathlib import Path
import sys,unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/"tools"))
from act import act,UNIT_REQUEST
from episode import validate_decision
class Tests(unittest.TestCase):
 def snapshot(self):return dict(session=dict(id='1-0000000000000001'),world=dict(incarnation=2),action_revision=3,capabilities=dict(actions=dict(available=True),military=dict(full_unit_id_actions=True)))
 def state(self):return dict(snapshot=self.snapshot(),military=dict(navy=dict(available=True,capability_catalog_version=1,supported_actions=['navy.return_home'],fleets=[dict(id='000000010000003d',task_forces=[dict(id='0000003900000033',can_return_home=True)])])))
 def decision(self):return dict(operation='navy.return_home',parameter=0,secondary=0,unit='0000003900000033',world=2,action_revision=3)
 def test_valid(self):self.assertEqual(validate_decision(self.state(),self.decision()),('navy.return_home',0,0))
 def test_closed(self):
  for k,v in [('available',False),('supported_actions',[]),('capability_catalog_version',2)]:
   s=self.state();s['military']['navy'][k]=v
   with self.assertRaises(ValueError):validate_decision(s,self.decision())
 def test_identity(self):
  for identity in ['000000010000003d','ffffffffffffffff',None]:
   d=self.decision();d['unit']=identity
   with self.assertRaises(ValueError):validate_decision(self.state(),d)
 def test_not_eligible(self):
  s=self.state();s['military']['navy']['fleets'][0]['task_forces'][0]['can_return_home']=False
  with self.assertRaises(ValueError):validate_decision(s,self.decision())
 def test_no_arbitrary_port(self):
  for value in [241,1,True]:
   with self.assertRaises(ValueError):act(Path('unused'),1,'navy.return_home',snapshot=self.snapshot(),technology=value,unit='0000003900000033')
 def test_wire(self):
  with patch('act.require_native_method'),patch('act.ticks',return_value=0),patch('act.exchange',return_value=dict(code='OK'))as exchange:
   r=act(Path('unused'),1,'navy.return_home',snapshot=self.snapshot(),unit='0000003900000033');v=UNIT_REQUEST.unpack(exchange.call_args.args[2]);self.assertEqual((v[1],v[2],v[3],v[9],v[10],v[11]),(2,72,44,0,0,0x3900000033));self.assertEqual(r['completion_scope'],'original_home_route_observed_not_arrival')
if __name__=='__main__':unittest.main()

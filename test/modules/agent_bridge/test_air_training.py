from pathlib import Path
import sys,unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/"tools"))
from act import act,UNIT_REQUEST
from episode import validate_decision
class Tests(unittest.TestCase):
 def snapshot(self):return dict(session=dict(id='1-0000000000000001'),world=dict(incarnation=2),action_revision=3,capabilities=dict(actions=dict(available=True),military=dict(full_unit_id_actions=True)))
 def state(self):return dict(snapshot=self.snapshot(),military=dict(air=dict(available=True,capability_catalog_version=1,supported_actions=['air.training'],wings=[dict(id='0000000100000045',can_start_training=True,can_stop_training=False)])))
 def decision(self):return dict(operation='air.training',parameter=0,secondary=1,unit='0000000100000045',world=2,action_revision=3)
 def test_eligible(self):self.assertEqual(validate_decision(self.state(),self.decision()),('air.training',0,1))
 def test_invalid_wing(self):
  for value in ['0000000200000045','0000000100000033',None]:
   d=self.decision();d['unit']=value
   with self.assertRaises(ValueError):validate_decision(self.state(),d)
 def test_catalog_fail_closed(self):
  for key,val in [('available',False),('capability_catalog_version',2),('supported_actions',[])]:
   s=self.state();s['military']['air'][key]=val
   with self.assertRaises(ValueError):validate_decision(s,self.decision())
 def test_v2_wire(self):
  with patch('act.require_native_method')as gate,patch('act.ticks',return_value=0),patch('act.exchange',return_value=dict(code='OK'))as exchange:
   act(Path('unused'),1,'air.training',snapshot=self.snapshot(),technology=1,unit='0000000100000045');v=UNIT_REQUEST.unpack(exchange.call_args.args[2]);self.assertEqual((v[1],v[2],v[3],v[9],v[10],v[11]),(2,72,36,0,1,0x100000045));self.assertEqual(gate.call_args.kwargs,dict(query='military.observe',domain='air'))
 def test_reject_shape(self):
  for kwargs in [dict(hours=1),dict(hours=True),dict(technology=2),dict(technology=True),dict(unit='0000000000000000')]:
   args=dict(hours=0,technology=1,unit='0000000100000045');args.update(kwargs)
   with patch('act.exchange')as exchange,self.assertRaises(ValueError):act(Path('unused'),1,'air.training',snapshot=self.snapshot(),**args)
   exchange.assert_not_called()
if __name__=='__main__':unittest.main()

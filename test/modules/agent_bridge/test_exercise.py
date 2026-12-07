from pathlib import Path
import sys,unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/"tools"))
from episode import validate_decision
from act import act,UNIT_REQUEST
U='0000202c00001269'
class Tests(unittest.TestCase):
    def state(self,create=True,start=False,stop=False):return dict(snapshot=dict(world=dict(incarnation=2),action_revision=3),military=dict(units=[dict(id=U,exercise=dict(available=True,can_create_army=create,can_request_start=start,can_request_stop=stop))]))
    def decision(self,op='military.army_create',secondary=0):return dict(operation=op,parameter=0,secondary=secondary,unit=U,world=2,action_revision=3,reason='Normal own single-unit army exercise')
    def test_create_unassigned(self):self.assertEqual(validate_decision(self.state(),self.decision()),('military.army_create',0,0))
    def test_shared_or_assigned_army_not_created(self):
        with self.assertRaises(ValueError):validate_decision(self.state(False),self.decision())
    def test_start_stop_state(self):
        self.assertEqual(validate_decision(self.state(False,True),self.decision('military.exercise',1)),('military.exercise',0,1))
        self.assertEqual(validate_decision(self.state(False,False,True),self.decision('military.exercise',0)),('military.exercise',0,0))
    def test_invalid_scope_or_state(self):
        for d in [self.decision('military.exercise',1),self.decision('military.exercise',2),dict(self.decision(),unit='ffffffffffffffff')]:
            with self.subTest(d=d),self.assertRaises(ValueError):validate_decision(self.state(),d)
    def test_boolean_not_integer(self):
        with self.assertRaises(ValueError):validate_decision(self.state(False,True),self.decision('military.exercise',True))
    def test_new_actions_require_new_capability(self):
        with self.assertRaisesRegex(ValueError,'EXERCISE_UNAVAILABLE'):act(Path('unused'),1,'military.exercise',unit=U,snapshot=dict(world=dict(incarnation=1),capabilities={}))
    def test_v2_full_id_payload(self):
        s=dict(world=dict(incarnation=2),session=dict(id='1-0000000000000001'),action_revision=3,capabilities=dict(military=dict(exercise_available=True,full_unit_id_actions=True)))
        for op,arg,code in [('military.army_create',0,31),('military.exercise',1,32),('military.exercise',0,32)]:
            with self.subTest(op=op,arg=arg),patch('act.ticks',return_value=0),patch('act.exchange',return_value=dict(code='OK'))as exchange:
                act(Path('unused'),1,op,0,unit=U,technology=arg,snapshot=s);b=UNIT_REQUEST.unpack(exchange.call_args.args[2]);self.assertEqual((b[1],b[2],b[3],b[10],b[11]),(2,72,code,arg,int(U,16)))
if __name__=='__main__':unittest.main()

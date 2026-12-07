from pathlib import Path
import sys,unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/"tools"))
from episode import validate_decision
from act import act
class Tests(unittest.TestCase):
    def state(self,allowed=True):
        return dict(snapshot=dict(world=dict(incarnation=2),action_revision=3),military=dict(training=dict(available=True,queue=[dict(index=0,lines=[dict(index=0,deploy_check_available=True,native_deploy_allowed=allowed)])])))
    def decision(self,group=0,line=0):
        return dict(operation="military.deploy",parameter=group,secondary=line,world=2,action_revision=3,reason="Normal legal deployment")
    def test_first_group_line_zero(self):self.assertEqual(validate_decision(self.state(),self.decision()),("military.deploy",0,0))
    def test_native_gate_false(self):
        with self.assertRaisesRegex(ValueError,"NATIVE_ELIGIBLE"):validate_decision(self.state(False),self.decision())
    def test_unknown_group_or_line(self):
        for g,l in [(1,0),(0,1),(1024,0),(0,1024),(-1,0)]:
            with self.subTest(g=g,l=l),self.assertRaises(ValueError):validate_decision(self.state(),self.decision(g,l))
    def test_boolean_is_not_index(self):
        for g,l in [(False,0),(0,False)]:
            with self.assertRaises(ValueError):validate_decision(self.state(),self.decision(g,l))
    def test_missing_check_is_not_allowed(self):
        s=self.state();del s['military']['training']['queue'][0]['lines'][0]['deploy_check_available']
        with self.assertRaises(ValueError):validate_decision(s,self.decision())
    def test_unavailable_training(self):
        s=self.state();s['military']['training']['available']=False
        with self.assertRaises(ValueError):validate_decision(s,self.decision())
    def test_old_dll_client(self):
        with self.assertRaisesRegex(ValueError,'DEPLOYMENT_UNAVAILABLE'):
            act(Path('unused'),1,'military.deploy',0,technology=0,snapshot=dict(world=dict(incarnation=1),capabilities={}))
if __name__=='__main__':unittest.main()

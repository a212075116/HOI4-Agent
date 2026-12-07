from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/"tools"))
from episode import validate_decision
from act import act


class Tests(unittest.TestCase):
    def state(self):
        return dict(snapshot=dict(world=dict(incarnation=2),action_revision=3),military=dict(training=dict(available=True,templates=[dict(index=0,native_queue_condition=True)])))

    def decision(self,index=0,province=6521):
        return dict(operation="military.train",parameter=index,secondary=province,world=2,action_revision=3,reason="One normal own infantry training")

    def test_owned_catalog(self):
        self.assertEqual(validate_decision(self.state(),self.decision()),("military.train",0,6521))

    def test_missing_template(self):
        with self.assertRaises(ValueError):validate_decision(self.state(),self.decision(1))

    def test_native_condition(self):
        s=self.state();s["military"]["training"]["templates"][0]["native_queue_condition"]=False
        with self.assertRaises(ValueError):validate_decision(s,self.decision())

    def test_invalid_typed_args(self):
        for d in [self.decision(True),self.decision(province=False),self.decision(province=0),self.decision(province=100001)]:
            with self.subTest(d=d),self.assertRaises(ValueError):validate_decision(self.state(),d)

    def test_unavailable(self):
        s=self.state();s["military"]["training"]["available"]=False
        with self.assertRaises(ValueError):validate_decision(s,self.decision())

    def test_old_dll_client(self):
        snapshot=dict(world=dict(incarnation=2),capabilities={})
        with self.assertRaisesRegex(ValueError,"TRAINING_UNAVAILABLE"):
            act(Path("unused"),1,"military.train",0,technology=6521,snapshot=snapshot)

    def test_template_update_act_validation(self):
        snap=dict(world=dict(incarnation=2),capabilities=dict(actions=dict(available=True),training=dict(available=True)))
        with self.assertRaisesRegex(ValueError,"TEMPLATE_UPDATE_UNAVAILABLE_OR_INVALID_INPUT"):
            act(Path("unused"),1,"military.template_update",(1<<12)|(1<<4)|0,technology=5,snapshot=snap)
        with self.assertRaisesRegex(ValueError,"TEMPLATE_UPDATE_UNAVAILABLE_OR_INVALID_INPUT"):
            act(Path("unused"),1,"military.template_update",(0<<16)|(5<<4)|0,technology=5,snapshot=snap)


if __name__=="__main__":unittest.main()

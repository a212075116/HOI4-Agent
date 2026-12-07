from copy import deepcopy
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/"tools"))
from episode import validate_decision
from act import act


class ManageTests(unittest.TestCase):
    def state(self):
        return dict(snapshot=dict(world=dict(incarnation=2),action_revision=3),production=dict(trade=dict(available=True,contracts_complete=True,contracts=[dict(id=146949,cancel_available=True,modify_available=True,unit_step=8,maximum_units=16)])))

    def decision(self,operation="trade.modify",units=16):
        return dict(operation=operation,parameter=146949,secondary=units,world=2,action_revision=3,reason="Use current owned contract")

    def test_modify(self):
        self.assertEqual(validate_decision(self.state(),self.decision()),("trade.modify",146949,16))

    def test_cancel_without_sale_eligibility(self):
        s=self.state();s["production"]["trade"]["contracts"][0].update(modify_available=False,unit_step=0,maximum_units=0)
        self.assertEqual(validate_decision(s,self.decision("trade.cancel",0)),("trade.cancel",146949,0))

    def test_reject_non_owned(self):
        d=self.decision();d["parameter"]=2
        with self.assertRaises(ValueError):validate_decision(self.state(),d)

    def test_quota_and_step(self):
        for amount in (0,7,24,True):
            with self.subTest(amount=amount),self.assertRaises(ValueError):validate_decision(self.state(),self.decision(units=amount))

    def test_cancel_amount(self):
        with self.assertRaises(ValueError):validate_decision(self.state(),self.decision("trade.cancel",8))

    def test_incomplete_contracts(self):
        s=self.state();s["production"]["trade"]["contracts_complete"]=False
        with self.assertRaises(ValueError):validate_decision(s,self.decision())

    def test_modify_not_available(self):
        s=self.state();s["production"]["trade"]["contracts"][0]["modify_available"]=False
        with self.assertRaises(ValueError):validate_decision(s,self.decision())

    def test_old_dll_cannot_advertise_management(self):
        snapshot=dict(world=dict(incarnation=2),capabilities=dict(trade=dict(import_available=True)))
        for op,amount in (("trade.modify",8),("trade.cancel",0)):
            with self.subTest(op=op),self.assertRaisesRegex(ValueError,"TRADE_MANAGE_UNAVAILABLE"):
                act(Path("unused"),1,op,146949,technology=amount,snapshot=deepcopy(snapshot))


if __name__=="__main__":unittest.main()

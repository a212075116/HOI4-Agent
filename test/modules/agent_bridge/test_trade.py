from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/"tools"))
from episode import validate_decision


class TradeTests(unittest.TestCase):
    def state(self):
        return dict(snapshot=dict(world=dict(incarnation=2),action_revision=3),production=dict(trade=dict(available=True,offers=[dict(id=146949,unit_step=8,maximum_units=16)])))

    def decision(self,units=8):
        return dict(operation="trade.import",parameter=146949,secondary=units,world=2,action_revision=3,reason="Use an observed native quote")

    def test_current_quote(self):
        self.assertEqual(validate_decision(self.state(),self.decision()),("trade.import",146949,8))

    def test_unknown_quote(self):
        d=self.decision();d["parameter"]=1
        with self.assertRaises(ValueError):validate_decision(self.state(),d)

    def test_bad_amounts(self):
        for units in (0,7,24,True):
            with self.subTest(units=units),self.assertRaises(ValueError):validate_decision(self.state(),self.decision(units))

    def test_partial_last_bundle(self):
        s=self.state();s["production"]["trade"]["offers"][0]["maximum_units"]=5
        self.assertEqual(validate_decision(s,self.decision(5))[2],5)

    def test_unavailable_and_bad_step(self):
        for value in (0,False,None):
            s=self.state();s["production"]["trade"]["offers"][0]["unit_step"]=value
            with self.assertRaises(ValueError):validate_decision(s,self.decision())

    def test_stale_world(self):
        d=self.decision();d["world"]=1
        with self.assertRaises(ValueError):validate_decision(self.state(),d)


if __name__=="__main__":unittest.main()

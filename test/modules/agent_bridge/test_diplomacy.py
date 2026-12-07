from pathlib import Path
import sys,unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/"tools"))
from observe import decode,WIRE
from act import act,REQUEST
from episode import validate_decision
class Tests(unittest.TestCase):
    def values(self):return [0x314F4148,3,112,123,456,1,10000,88,255|524288|1073741824,0,15,1000,1936,1,1,12,42,0,0,1,1,0,5]
    def snapshot(self):return decode(WIRE.pack(*self.values()),123,456,10100)
    def state(self):return dict(snapshot=dict(world=dict(incarnation=2),action_revision=3),politics=dict(diplomacy=dict(available=True,catalog_complete=True,targets=[dict(country_id=4,tag='SWE',can_start_improving=True)])))
    def decision(self):return dict(operation='diplomacy.improve_relations',parameter=4,secondary=0,world=2,action_revision=3)
    def test_capability_and_discovery(self):
        s=self.snapshot();self.assertTrue(s['capabilities']['diplomacy']['improve_available']);self.assertIn('diplomacy.improve_relations',s['capabilities']['actions']['allowed'])
    def test_requires_politics(self):
        v=self.values();v[8]&=~524288
        with self.assertRaisesRegex(ValueError,'DIPLOMACY'):decode(WIRE.pack(*v),123,456,10100)
    def test_old_dll(self):
        v=self.values();v[8]&=~1073741824;self.assertFalse(decode(WIRE.pack(*v),123,456,10100)['capabilities']['diplomacy']['available'])
    def test_readonly_does_not_grant_action(self):
        v=self.values();v[8]&=~64;s=decode(WIRE.pack(*v),123,456,10100);self.assertTrue(s['capabilities']['diplomacy']['available']);self.assertFalse(s['capabilities']['diplomacy']['improve_available'])
    def test_target_from_current_catalog(self):self.assertEqual(validate_decision(self.state(),self.decision()),('diplomacy.improve_relations',4,0))
    def test_invalid_or_disabled_catalog(self):
        for field,val in [('available',False),('catalog_complete',False),('targets',[])]:
            s=self.state();s['politics']['diplomacy'][field]=val
            with self.subTest(field=field),self.assertRaises(ValueError):validate_decision(s,self.decision())
    def test_forbidden_target_or_parameters(self):
        for value in [0,1,32767,True]:
            d=self.decision();d['parameter']=value
            with self.subTest(value=value),self.assertRaises(ValueError):validate_decision(self.state(),d)
        d=self.decision();d['secondary']=1
        with self.assertRaises(ValueError):validate_decision(self.state(),d)
    def test_v1_wire_target(self):
        s=dict(world=dict(incarnation=2),session=dict(id='1-0000000000000001'),action_revision=3,capabilities=dict(diplomacy=dict(improve_available=True)))
        with patch('act.ticks',return_value=0),patch('act.exchange',return_value=dict(code='OK'))as exchange:
            act(Path('unused'),1,'diplomacy.improve_relations',4,snapshot=s);v=REQUEST.unpack(exchange.call_args.args[2]);self.assertEqual((v[1],v[2],v[3],v[9],v[10]),(1,64,33,4,0))
    def test_client_rejects_secondary_and_unit(self):
        s=dict(world=dict(incarnation=1),capabilities=dict(diplomacy=dict(improve_available=True)))
        for kw in [dict(technology=1),dict(technology=False),dict(unit='0000000100000033')]:
            with self.subTest(kw=kw),self.assertRaises(ValueError):act(Path('unused'),1,'diplomacy.improve_relations',4,snapshot=s,**kw)
    def test_stop_capability_and_readonly(self):
        v=self.values();v[8]|=2147483648;s=decode(WIRE.pack(*v),123,456,10100);self.assertTrue(s['capabilities']['diplomacy']['stop_available']);self.assertIn('diplomacy.stop_improving',s['capabilities']['actions']['allowed'])
        v[8]&=~64;s=decode(WIRE.pack(*v),123,456,10100);self.assertFalse(s['capabilities']['diplomacy']['stop_available'])
    def test_stop_requires_parent_and_new_dll(self):
        v=self.values();self.assertFalse(self.snapshot()['capabilities']['diplomacy']['stop_available']);v[8]|=2147483648;v[8]&=~1073741824
        with self.assertRaisesRegex(ValueError,'DIPLOMACY_STOP'):decode(WIRE.pack(*v),123,456,10100)
    def test_stop_catalog_state(self):
        s=self.state();d=self.decision();d['operation']='diplomacy.stop_improving'
        with self.assertRaises(ValueError):validate_decision(s,d)
        s['politics']['diplomacy']['targets'][0]['can_stop_improving']=True
        self.assertEqual(validate_decision(s,d),('diplomacy.stop_improving',4,0))
    def test_stop_wire_target(self):
        s=dict(world=dict(incarnation=2),session=dict(id='1-0000000000000001'),action_revision=3,capabilities=dict(diplomacy=dict(stop_available=True)))
        with patch('act.ticks',return_value=0),patch('act.exchange',return_value=dict(code='OK'))as exchange:
            act(Path('unused'),1,'diplomacy.stop_improving',4,snapshot=s);v=REQUEST.unpack(exchange.call_args.args[2]);self.assertEqual((v[1],v[2],v[3],v[9],v[10]),(1,64,34,4,0))
    def test_client_rejects_missing_capability(self):
        with self.assertRaisesRegex(ValueError,'DIPLOMACY'):act(Path('unused'),1,'diplomacy.improve_relations',4,snapshot=dict(world=dict(incarnation=1),capabilities={}))
if __name__=='__main__':unittest.main()
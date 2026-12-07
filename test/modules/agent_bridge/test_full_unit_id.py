from pathlib import Path
import sys,unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/"tools"))
from act import act,REQUEST,UNIT_REQUEST
class Tests(unittest.TestCase):
    def snapshot(self,full=True):
        return dict(world=dict(incarnation=2),session=dict(id='7-0000000000000001'),action_revision=3,capabilities=dict(actions=dict(allowed=['military.attack']),military=dict(full_unit_id_actions=full,cancel_available=True,orders_available=True,ordinary_orders_available=True)))
    def send(self,op,unit,full=True):
        with patch('act.ticks',return_value=100),patch('act.exchange',return_value=dict(code='OK'))as exchange:
            act(Path('unused'),7,op,0,snapshot=self.snapshot(full),technology=0 if op=='military.cancel'else 6521,unit=unit)
            return exchange.call_args.args[2]
    def test_every_military_operation_preserves_full_id(self):
        for op in ['military.move','military.attack','military.cancel','military.redeploy']:
            with self.subTest(op=op):
                b=self.send(op,'0000202c00001269');v=UNIT_REQUEST.unpack(b);self.assertEqual((len(b),v[1],v[2],v[9],v[11]),(72,2,72,0,0x202c00001269))
    def test_high_bits_not_truncated(self):
        self.assertEqual(UNIT_REQUEST.unpack(self.send('military.move','fffffffffffffffe'))[11],0xfffffffffffffffe)
    def test_legacy_id_still_uses_v2_when_available(self):self.assertEqual(UNIT_REQUEST.unpack(self.send('military.cancel','0000000100000033'))[11],0x100000033)
    def test_legacy_dll_fallback_preserved(self):
        v=REQUEST.unpack(self.send('military.cancel','0000000100000033',False));self.assertEqual((v[1],v[2],v[9]),(1,64,1))
    def test_new_id_old_dll_fails_closed(self):
        with self.assertRaisesRegex(ValueError,'FULL_UNIT_ID_ACTIONS_UNAVAILABLE'):self.send('military.move','0000202c00001269',False)
    def test_invalid_canonical_ids(self):
        for value in ['0'*16,'1','0x00000000000001','FFFFFFFFFFFFFFFF','00000000000000 g',None]:
            with self.subTest(value=value),self.assertRaises(ValueError):self.send('military.move',value)
    def test_no_legacy_suffix_substitution(self):
        self.assertNotEqual(UNIT_REQUEST.unpack(self.send('military.move','0000202c00001269'))[11],0x202c00000033)
if __name__=='__main__':unittest.main()

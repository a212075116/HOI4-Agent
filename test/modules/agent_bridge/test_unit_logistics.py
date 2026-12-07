from pathlib import Path
import sys,unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/"tools"))
from observe import decode,WIRE
class Tests(unittest.TestCase):
    def values(self):return [0x314F4148,3,112,123,456,1,10000,88,255|4096|536870912,0,15,1000,1936,1,1,12,42,0,0,1,1,0,5]
    def test_readonly_capability(self):self.assertTrue(decode(WIRE.pack(*self.values()),123,456,10100)['capabilities']['military']['unit_logistics_available'])
    def test_old_dll_reports_unavailable(self):
        v=self.values();v[8]&=~536870912;self.assertFalse(decode(WIRE.pack(*v),123,456,10100)['capabilities']['military']['unit_logistics_available'])
    def test_requires_military_context(self):
        v=self.values();v[8]&=~4096
        with self.assertRaisesRegex(ValueError,'UNIT_LOGISTICS'):decode(WIRE.pack(*v),123,456,10100)
    def test_requires_world(self):
        v=self.values();v[8]&=~16;v[19]=0
        with self.assertRaises(ValueError):decode(WIRE.pack(*v),123,456,10100)
    def test_not_a_new_write_action(self):
        x=decode(WIRE.pack(*self.values()),123,456,10100);self.assertNotIn('military.logistics',x['capabilities']['actions']['allowed'])
    def test_readonly_not_dependent_on_write_grant(self):
        v=self.values();v[8]&=~64;x=decode(WIRE.pack(*v),123,456,10100);self.assertTrue(x['capabilities']['military']['unit_logistics_available']);self.assertFalse(x['capabilities']['actions']['available'])
if __name__=='__main__':unittest.main()

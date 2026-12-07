import sys,re,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'tools'))
import act,observe,episode,campaign_slots
class StorageTests(unittest.TestCase):
 def snapshot(self,catalog=True):return dict(session={'id':'1-0000000000000001'},world={'incarnation':1},action_revision=3,capabilities={'campaign':dict(catalog_available=catalog,save_available=True,load_available=True)})
 def wire(self,flags):return observe.decode(observe.WIRE.pack(*[0x314F4148,3,112,123,456,1,10000,88,flags,0,15,1000,1936,1,1,12,42,0,0,1,1,0,5]),123,456,10100)
 def test_header_and_client_bounds_agree(self):
  text=(ROOT/'src/plugin/agent_bridge/campaign_slots.h').read_text();self.assertEqual(int(re.search(r'AA_CAMPAIGN_MAX_SLOT (\d+)u',text)[1]),campaign_slots.MAX_SLOT)
 def test_new_capability_and_old_fallback(self):
  s=self.wire(255|32768|65536|1048576);self.assertEqual(s['capabilities']['campaign']['slot_range']['max'],99999999);self.assertIn('campaign.observe',s['capabilities']['actions']['queries'])
  old=self.wire(255|32768|65536);self.assertEqual(old['capabilities']['campaign']['slot_range']['max'],8);self.assertNotIn('campaign.observe',old['capabilities']['actions']['queries'])
 def test_catalog_requires_save_capability(self):
  with self.assertRaises(ValueError):self.wire(255|1048576)
 def test_extended_save_and_load_packet(self):
  for op,opcode in [('campaign.save',15),('campaign.load',16)]:
   with patch.object(act,'exchange',return_value={'code':'CONTEXT_UNAVAILABLE'})as send:
    act.act(None,1,op,99999999,snapshot=self.snapshot());fields=act.REQUEST.unpack(send.call_args.args[2]);self.assertEqual(fields[3],opcode);self.assertEqual(fields[9:],(99999999,0))
 def test_invalid_and_legacy_slots_never_send(self):
  for slot,catalog in [(0,True),(100000000,True),(-1,True),(True,True),(9,False)]:
   with patch.object(act,'exchange')as send:
    with self.assertRaises(ValueError):act.act(None,1,'campaign.save',slot,snapshot=self.snapshot(catalog))
    send.assert_not_called()
 def test_catalog_packet_no_action_unit(self):
  with patch.object(act,'exchange',return_value={'code':'CONTEXT_UNAVAILABLE'})as send:
   act.act(None,1,'campaign.observe',snapshot=self.snapshot());fields=act.REQUEST.unpack(send.call_args.args[2]);self.assertEqual(fields[3],22);self.assertEqual(fields[9:],(0,0))
 def test_episode_respects_capability(self):
  d=dict(operation='campaign.save',parameter=9,secondary=0,world=1,action_revision=3)
  self.assertEqual(episode.validate_decision({'snapshot':self.snapshot()},d),('campaign.save',9,0))
  with self.assertRaises(ValueError):episode.validate_decision({'snapshot':self.snapshot(False)},d)
if __name__=='__main__':unittest.main()

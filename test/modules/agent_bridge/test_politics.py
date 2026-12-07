import sys,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'tools'))
import act,observe,episode
class PoliticsTests(unittest.TestCase):
 def snapshot(self):return dict(session={'id':'1-0000000000000001'},world={'incarnation':1},action_revision=7,capabilities={'politics':{'available':True}},time={'paused':True})
 def wire(self,flags):
  v=[0x314F4148,3,112,123,456,1,10000,88,flags,0,15,1000,1936,1,1,12,42,0,0,1,1,0,5]
  return observe.decode(observe.WIRE.pack(*v),123,456,10100)
 def test_independent_capability_bit(self):
  s=self.wire(255|524288);self.assertTrue(s['capabilities']['politics']['available']);self.assertIn('politics.observe',s['capabilities']['actions']['queries']);self.assertIn('politics.select_law',s['capabilities']['actions']['allowed'])
 def test_other_capabilities_do_not_advertise_politics(self):
  s=self.wire(255|4096|16384|262144);self.assertFalse(s['capabilities']['politics']['available']);self.assertNotIn('politics.observe',s['capabilities']['actions']['queries']);self.assertNotIn('politics.select_law',s['capabilities']['actions']['allowed'])
 def test_law_packet_not_a_military_action(self):
  with patch.object(act,'exchange',return_value={'code':'CONTEXT_UNAVAILABLE'})as send:
   act.act(None,1,'politics.select_law',646,snapshot=self.snapshot());fields=act.REQUEST.unpack(send.call_args.args[2]);self.assertEqual(fields[3],21);self.assertEqual(fields[9:],(646,0))
 def test_query_packet(self):
  with patch.object(act,'exchange',return_value={'code':'CONTEXT_UNAVAILABLE'})as send:
   act.act(None,1,'politics.observe',snapshot=self.snapshot());fields=act.REQUEST.unpack(send.call_args.args[2]);self.assertEqual(fields[3],20);self.assertEqual(fields[9:],(0,0))
 def test_invalid_inputs_never_send(self):
  for op,h,t in [('politics.select_law',True,0),('politics.select_law',32768,0),('politics.select_law',-1,0),('politics.select_law',1,1),('politics.observe',1,0)]:
   with self.subTest(op=op,h=h,t=t),patch.object(act,'exchange')as send:
    with self.assertRaises(ValueError):act.act(None,1,op,h,technology=t,snapshot=self.snapshot())
    send.assert_not_called()
 def test_unavailable_never_sends(self):
  s=self.snapshot();s['capabilities']['politics']['available']=False
  with patch.object(act,'exchange')as send:
   with self.assertRaises(ValueError):act.act(None,1,'politics.observe',snapshot=s)
   send.assert_not_called()
 def test_episode_law_validation(self):
  s={'snapshot':self.snapshot()};d=dict(operation='politics.select_law',parameter=646,secondary=0,world=1,action_revision=7)
  self.assertEqual(episode.validate_decision(s,d),('politics.select_law',646,0))
  for key,value in [('parameter',32768),('parameter',False),('secondary',1)]:
   with self.assertRaises(ValueError):episode.validate_decision(s,dict(d,**{key:value}))
 def test_select_idea_and_doctrine_packets(self):
  snap=self.snapshot();snap['capabilities']['actions']={'available':True,'allowed':['politics.select_idea','officer_corps.unlock_grand_doctrine','officer_corps.unlock_sub_doctrine']}
  with patch.object(act,'exchange',return_value={'code':'OK'})as send:
   act.act(None,1,'politics.select_idea',191,snapshot=snap)
   fields=act.REQUEST.unpack(send.call_args.args[2]);self.assertEqual(fields[3],76);self.assertEqual(fields[9:],(191,0))
  with patch.object(act,'exchange',return_value={'code':'OK'})as send:
   act.act(None,1,'officer_corps.unlock_grand_doctrine',3,snapshot=snap)
   fields=act.REQUEST.unpack(send.call_args.args[2]);self.assertEqual(fields[3],78);self.assertEqual(fields[9:],(3,0))
  with patch.object(act,'exchange',return_value={'code':'OK'})as send:
   act.act(None,1,'officer_corps.unlock_sub_doctrine',48,snapshot=snap)
   fields=act.REQUEST.unpack(send.call_args.args[2]);self.assertEqual(fields[3],79);self.assertEqual(fields[9:],(48,0))
if __name__=='__main__':unittest.main()

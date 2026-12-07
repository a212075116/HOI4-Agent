import sys,unittest,copy
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'tools'))
import act
class PostTimeFrameTests(unittest.TestCase):
 def setUp(self):
  self.before={'session':1,'world':2};self.receipt={'request_id':'x','done_ms':100,'after_raw':42,'receipt_path':'native.response'}
  self.after=dict(session=1,world=2,published_ms=101,state_revision=9,time={'paused':True},state={'date':{'raw':42}})
 def test_waits_strictly_new_publication_without_action(self):
  values=[dict(self.after,published_ms=99),dict(self.after,published_ms=100),self.after]
  with patch.object(act,'observe',side_effect=values)as read,patch.object(act.time,'sleep')as sleep,patch.object(act,'exchange')as send:
   result=act.wait_post_time_frame(1,self.before,self.receipt);self.assertEqual(result['published_ms'],101);self.assertEqual(read.call_count,3);self.assertEqual(sleep.call_count,2);send.assert_not_called()
 def test_world_change_fails_no_resend(self):
  with patch.object(act,'observe',return_value=dict(self.after,world=3)),patch.object(act,'exchange')as send:
   with self.assertRaisesRegex(ValueError,'NATIVE_COMPLETED_WORLD_CHANGED_DO_NOT_RETRY'):act.wait_post_time_frame(1,self.before,self.receipt)
   send.assert_not_called()
 def test_transient_stale_repolled(self):
  with patch.object(act,'observe',side_effect=[ValueError('SNAPSHOT_STALE'),self.after]),patch.object(act.time,'sleep'):
   self.assertEqual(act.wait_post_time_frame(1,self.before,self.receipt)['state_revision'],9)
 def test_timeout_keeps_native_receipt_identity(self):
  with patch.object(act,'observe',return_value=dict(self.after,published_ms=100)),patch.object(act.time,'monotonic',side_effect=[0,1,6]),patch.object(act.time,'sleep'),patch.object(act,'exchange')as send:
   with self.assertRaisesRegex(TimeoutError,'NATIVE_COMPLETED_POST_FRAME_TIMEOUT_DO_NOT_RETRY id=x receipt=native.response'):act.wait_post_time_frame(1,self.before,self.receipt)
   send.assert_not_called()
 def test_bounded_interruption_hour_has_explicit_proof(self):
  before=dict(self.before,state={'date':{'raw':40}});receipt=dict(self.receipt,code='EVENT_REQUIRED',status='completed',before_raw=40);after=copy.deepcopy(self.after);after['state']['date']['raw']=43
  with patch.object(act,'observe',return_value=after):
   proof=act.wait_post_time_frame(1,before,receipt,max_hours=5)
  receipt['post_time_frame']=proof
  self.assertEqual(proof['scope'],'bounded_interruption_post_receipt_hour');self.assertEqual(receipt['after_raw'],42)
  self.assertTrue(act.interruption_receipt_matches(receipt,40,43,5))
  self.assertFalse(act.interruption_receipt_matches(receipt,40,43,2))
  for key,value in [('code','OK'),('status','rejected')]:
   bad=dict(receipt);bad[key]=value;self.assertFalse(act.interruption_receipt_matches(bad,40,43,5))
 def test_no_proof_or_more_than_one_hour_is_rejected(self):
  receipt=dict(self.receipt,code='EVENT_REQUIRED',status='completed',before_raw=40)
  self.assertFalse(act.interruption_receipt_matches(receipt,40,43,5))
  self.assertFalse(act.bounded_interruption_hour(receipt,40,44,5))
if __name__=='__main__':unittest.main()

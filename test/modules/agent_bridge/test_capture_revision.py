from pathlib import Path
import sys,unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/"tools"))
from episode import capture,QUERIES
class Tests(unittest.TestCase):
    def snapshot(self):return dict(time=dict(paused=True),session=dict(id='test'),world=dict(incarnation=1),action_revision=4,capabilities={k:dict(available=True,catalog_available=True)for k in ['politics','inventory','events','campaign']})
    def test_readonly_revision_race_restarts_whole_capture(self):
        calls=[];failed=False
        def query(host,pid,op):
            nonlocal failed
            calls.append(op)
            if op=='politics.observe'and not failed:failed=True;return dict(code='REVISION_MISMATCH')
            return dict(code='OK',**{op.split('.')[0]:{}})
        with patch('episode.observe',side_effect=lambda _:self.snapshot()),patch('episode.act',side_effect=query),patch('episode.time.sleep'):
            s=capture(Path('unused'),1)
        self.assertEqual(s['capture_attempts'],2);self.assertEqual(calls.count('research.observe'),2);self.assertTrue(all(v in QUERIES for v in calls))
    def test_other_error_not_retried(self):
        with patch('episode.observe',return_value=self.snapshot()),patch('episode.act',return_value=dict(code='NATIVE_FAILED'))as act:
            with self.assertRaisesRegex(ValueError,'OBSERVATION_UNAVAILABLE'):capture(Path('unused'),1)
        self.assertEqual(act.call_count,1)
    def test_revision_retries_are_bounded(self):
        with patch('episode.observe',return_value=self.snapshot()),patch('episode.act',return_value=dict(code='REVISION_MISMATCH'))as act,patch('episode.time.sleep'):
            with self.assertRaisesRegex(ValueError,'OBSERVATION_CONTEXT_CHANGED'):capture(Path('unused'),1)
        self.assertEqual(act.call_count,5)
if __name__=='__main__':unittest.main()

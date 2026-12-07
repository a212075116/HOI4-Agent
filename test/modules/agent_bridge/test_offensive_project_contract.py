import sys,json,unittest,copy
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'tools'));import check_project
class Tests(unittest.TestCase):
 def setUp(self):self.data=json.loads((ROOT/'bridge_project.json').read_text(encoding='utf-8'))
 def verdict(self,d):
  with patch.object(check_project.json,'loads',return_value=d):return check_project.check(ROOT)['ok']
 def test_current_contract(self):self.assertTrue(self.verdict(self.data))
 def test_unknown_milestone_rejected(self):
  self.data['implementation_status']='anything_unverified';self.assertFalse(self.verdict(self.data))
 def test_milestone_requires_implemented_flag(self):
  self.data['native_backend']['offensive_planning_implemented']=False;self.assertFalse(self.verdict(self.data))
 def test_explicit_scope_required(self):
  self.data['native_backend']['offensive_planning_scope']='all_war_won';self.assertFalse(self.verdict(self.data))
 def test_paid_start_evidence_contract(self):
  self.data['native_backend']['war_justification_start_paid_live_verified']=False;self.assertFalse(self.verdict(self.data))
 def test_started_flag_evidence_contract(self):
  self.data['native_backend']['war_justification_started_flag_live_verified']=False;self.assertFalse(self.verdict(self.data))
 def test_start_not_completed_goal_contract(self):
  self.data['native_backend']['war_justification_start_consequence_scope']='all_goals_granted';self.assertFalse(self.verdict(self.data))
 def test_required_actions_and_query(self):
  for field,name in [('action_scope','military.offensive_create'),('query_scope','military.offensive_options')]:
   d=copy.deepcopy(self.data);d['native_backend'][field].remove(name);self.assertFalse(self.verdict(d))
if __name__=='__main__':unittest.main()

import sys,json,copy,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'tools'));import check_project
class Tests(unittest.TestCase):
 def setUp(self):self.data=json.loads((ROOT/'bridge_project.json').read_text(encoding='utf-8'))
 def verdict(self,data):
  with patch.object(check_project.json,'loads',return_value=data):return check_project.check(ROOT)['ok']
 def test_current_contract(self):self.assertTrue(self.verdict(self.data))
 def test_progress_version_required(self):
  self.data['native_backend']['wargoal_progress_catalog_version']=2;self.assertFalse(self.verdict(self.data))
 def test_scope_not_declaration_eligibility(self):
  self.data['native_backend']['finished_war_goals_observation_scope']='all_targets_can_declare';self.assertFalse(self.verdict(self.data))
 def test_positive_verification_flag_is_boolean(self):
  self.data['native_backend']['finished_war_goals_positive_live_verified']='yes';self.assertFalse(self.verdict(self.data))
if __name__=='__main__':unittest.main()

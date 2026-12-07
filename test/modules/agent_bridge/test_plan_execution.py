import sys,unittest,copy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'tools'));from episode import validate_decision
class Tests(unittest.TestCase):
 def state(self):return {'snapshot':{'world':{'incarnation':1},'action_revision':3},'military':{'armies':{'capability_catalog_version':1,'catalog_complete':True,'supported_actions':['military.plan_enable','military.plan_disable'],'targets':[{'index':1,'id':'0000024500000035','training':{'all_members_owned_flat':True,'enabled':False},'frontline_roots':{'orders':[{'id':1,'execution_enabled':False}]}}]}}}
 def decision(self,op='military.plan_enable',id=1):return dict(operation=op,parameter=1,secondary=id,world=1,action_revision=3,reason='Plan execution test')
 def test_observed_root_enable(self):self.assertEqual(validate_decision(self.state(),self.decision())[:3],('military.plan_enable',1,1))
 def test_already_enabled_denied(self):
  s=self.state();s['military']['armies']['targets'][0]['frontline_roots']['orders'][0]['execution_enabled']=True
  with self.assertRaisesRegex(ValueError,'PLAN_CURRENT'):validate_decision(s,self.decision())
  validate_decision(s,self.decision('military.plan_disable'))
 def test_unknown_root_and_all_orders_zero_denied(self):
  for i in [0,2,2147483647]:
   with self.assertRaisesRegex(ValueError,'PLAN_CURRENT'):validate_decision(self.state(),self.decision(id=i))
 def test_training_and_mixed_scope_denied(self):
  for key,value in [('enabled',True),('all_members_owned_flat',False)]:
   s=self.state();s['military']['armies']['targets'][0]['training'][key]=value
   with self.assertRaisesRegex(ValueError,'PLAN_CURRENT'):validate_decision(s,self.decision())
 def test_missing_enabled_field_denied(self):
  s=self.state();del s['military']['armies']['targets'][0]['frontline_roots']['orders'][0]['execution_enabled']
  with self.assertRaisesRegex(ValueError,'PLAN_CURRENT'):validate_decision(s,self.decision())
 def test_unsupported_old_catalog_denied(self):
  s=self.state();s['military']['armies']['supported_actions']=[]
  with self.assertRaisesRegex(ValueError,'FRONTLINE_CURRENT'):validate_decision(s,self.decision())
if __name__=='__main__':unittest.main()

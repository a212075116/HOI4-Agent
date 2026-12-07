import sys,unittest,copy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'tools'));from episode import validate_decision
class Tests(unittest.TestCase):
 def state(self):return {'snapshot':{'world':{'incarnation':1},'action_revision':3},'military':{'armies':{'capability_catalog_version':1,'catalog_complete':True,'supported_actions':['military.plan_enable','military.plan_disable','military.offensive_delete'],'targets':[{'index':1,'id':'0000024500000035','training':{'all_members_owned_flat':True,'enabled':False},'frontline_roots':{'orders':[{'id':1,'execution_enabled':False}]},'battle_plan_tree':{'available':True,'orders':[{'id':1,'native_type':2,'auxiliary':False,'execution_enabled':False,'provinces':[317]},{'id':2,'native_type':2,'auxiliary':True,'execution_enabled':False,'provinces':[332]},{'id':3,'native_type':2,'auxiliary':False,'execution_enabled':False,'provinces':[332]}]}}]}}}
 def msg(self,op,id):return {'operation':op,'parameter':1,'secondary':id,'world':1,'action_revision':3,'reason':'Specific original plan management'}
 def test_child_execute_allowed(self):validate_decision(self.state(),self.msg('military.plan_enable',3))
 def test_auxiliary_not_execute_target(self):
  with self.assertRaisesRegex(ValueError,'PLAN_CURRENT'):validate_decision(self.state(),self.msg('military.plan_enable',2))
 def test_delete_auxiliary(self):validate_decision(self.state(),self.msg('military.offensive_delete',2))
 def test_root_or_line_not_group_delete(self):
  for id in [0,1,3,999]:
   with self.assertRaisesRegex(ValueError,'DELETE_STOPPED_GROUP'):validate_decision(self.state(),self.msg('military.offensive_delete',id))
 def test_active_plan_denies_group_deletion(self):
  s=self.state();s['military']['armies']['targets'][0]['battle_plan_tree']['orders'][2]['execution_enabled']=True
  with self.assertRaisesRegex(ValueError,'DELETE_STOPPED_GROUP'):validate_decision(s,self.msg('military.offensive_delete',2))
 def test_unavailable_graph_denied(self):
  s=self.state();s['military']['armies']['targets'][0]['battle_plan_tree']['available']=False
  with self.assertRaisesRegex(ValueError,'DELETE_STOPPED_GROUP'):validate_decision(s,self.msg('military.offensive_delete',2))
if __name__=='__main__':unittest.main()

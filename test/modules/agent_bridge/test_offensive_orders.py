import sys,unittest,copy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'tools'));from episode import validate_decision
class Tests(unittest.TestCase):
 def state(self):
  snap={'world':{'incarnation':1},'action_revision':3,'session':{'id':'test'}}
  return {'snapshot':snap,'military':{'armies':{'capability_catalog_version':1,'catalog_complete':True,'supported_actions':['military.offensive_options','military.offensive_create'],'targets':[{'index':1,'id':'0000024500000035'}]}},'offensive_options':{'context':copy.deepcopy(snap),'army_index':1,'army_id':'0000024500000035','options':[{'index':1,'parent_id':1,'province':123,'controller':25}]}}
 def decision(self,op='military.offensive_create',choice=1):return dict(operation=op,parameter=1,secondary=choice,world=1,action_revision=3,reason='Plan public neighboring province')
 def test_fresh_quote(self):self.assertEqual(validate_decision(self.state(),self.decision())[:3],('military.offensive_create',1,1))
 def test_missing_or_stale_quote(self):
  for what in ['missing','revision','army','world','session']:
   s=self.state()
   if what=='missing':del s['offensive_options']
   elif what=='army':s['offensive_options']['army_id']='other'
   else:s['offensive_options']['context'][{'revision':'action_revision'}.get(what,what)]='changed'
   with self.assertRaisesRegex(ValueError,'OFFENSIVE_OPTIONS'):validate_decision(s,self.decision())
 def test_unknown_choice(self):
  with self.assertRaisesRegex(ValueError,'OFFENSIVE_OPTIONS'):validate_decision(self.state(),self.decision(choice=999))
 def test_query_has_no_choice(self):
  validate_decision(self.state(),self.decision('military.offensive_options',0))
  with self.assertRaisesRegex(ValueError,'NO_CHOICE'):validate_decision(self.state(),self.decision('military.offensive_options',1))
 def test_old_catalog(self):
  s=self.state();s['military']['armies']['supported_actions']=[]
  with self.assertRaisesRegex(ValueError,'CURRENT_ARMY'):validate_decision(s,self.decision())
if __name__=='__main__':unittest.main()

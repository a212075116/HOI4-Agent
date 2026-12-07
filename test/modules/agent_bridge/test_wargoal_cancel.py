import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'tools'));from episode import validate_decision
class Tests(unittest.TestCase):
 def state(self):return {'snapshot':{'world':{'incarnation':1},'action_revision':3},'politics':{'diplomacy':{'available':True,'catalog_complete':True,'capability_catalog_version':1,'supported_actions':['diplomacy.cancel_justification'],'targets':[{'country_id':25}],'war_justification':{'progress_observation':{'available':True,'catalog_version':1,'active':[{'target_country_id':25,'goal_type':'take_state','states':[912],'completion_threshold_reached':False}]}}}}}
 def decision(self):return {'operation':'diplomacy.cancel_justification','parameter':25,'secondary':0,'world':1,'action_revision':3,'reason':'Cancel observed own preparation'}
 def test_valid(self):self.assertEqual(validate_decision(self.state(),self.decision())[:3],('diplomacy.cancel_justification',25,0))
 def test_missing_activity(self):
  s=self.state();s['politics']['diplomacy']['war_justification']['progress_observation']['active']=[]
  with self.assertRaisesRegex(ValueError,'CURRENT_OWN_PREPARATION'):validate_decision(s,self.decision())
 def test_ready_not_cancelled_as_finished(self):
  s=self.state();s['politics']['diplomacy']['war_justification']['progress_observation']['active'][0]['completion_threshold_reached']=True
  with self.assertRaisesRegex(ValueError,'CURRENT_OWN_PREPARATION'):validate_decision(s,self.decision())
 def test_ambiguous_or_wrong_scope(self):
  for mode in ['duplicate','other_type','multi_state','unavailable']:
   s=self.state();p=s['politics']['diplomacy']['war_justification']['progress_observation']
   if mode=='duplicate':p['active'].append(p['active'][0].copy())
   if mode=='other_type':p['active'][0]['goal_type']='puppet'
   if mode=='multi_state':p['active'][0]['states']=[912,99]
   if mode=='unavailable':p['available']=False
   with self.assertRaisesRegex(ValueError,'CURRENT_OWN_PREPARATION'):validate_decision(s,self.decision())
 def test_secondary_and_unit_forbidden(self):
  for extra in [{'secondary':912},{'unit':'0000000100000033'}]:
   d=self.decision();d.update(extra)
   with self.assertRaisesRegex(ValueError,'CURRENT_OWN_PREPARATION'):validate_decision(self.state(),d)
 def test_rejection_not_reported_as_cancelled(self):
  import act as client
  from unittest.mock import patch
  snapshot={'session':{'id':'1-0000000000000001'},'world':{'incarnation':1},'action_revision':3,'capabilities':{'actions':{'available':True},'diplomacy':{'available':True}}}
  with patch.object(client,'require_native_method',return_value={}),patch.object(client,'ticks',return_value=0),patch.object(client,'exchange',return_value={'code':'CONTEXT_UNAVAILABLE','status':'rejected'}):
   result=client.act(Path('unused'),1,'diplomacy.cancel_justification',25,snapshot=snapshot)
  self.assertNotIn('completion_scope',result)
 def test_old_catalog(self):
  s=self.state();s['politics']['diplomacy']['supported_actions']=[]
  with self.assertRaisesRegex(ValueError,'CURRENT_PUBLIC_CATALOG'):validate_decision(s,self.decision())
if __name__=='__main__':unittest.main()

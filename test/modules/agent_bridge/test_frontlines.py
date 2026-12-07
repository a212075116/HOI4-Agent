import sys,unittest,copy
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'tools'))
from episode import validate_decision
import act as client
class Tests(unittest.TestCase):
 def state(self):
  snap=dict(session={'id':'1-0000000000000001'},world={'incarnation':2},action_revision=3)
  return dict(snapshot=snap,military=dict(armies=dict(capability_catalog_version=1,catalog_complete=True,supported_actions=['military.frontline_options','military.frontline_create','military.frontline_delete'],targets=[dict(index=1,id='0000024500000035',frontline_roots={'orders':[{'id':7}]})])),frontline_options=dict(context=copy.deepcopy(snap),army_id='0000024500000035',army_index=1,can_create=True,options=[{'index':1}]))
 def decision(self,op='military.frontline_create'):return dict(operation=op,parameter=1,secondary=0 if op.endswith('options')else 7 if op.endswith('delete')else 1,world=2,action_revision=3,reason='Native own public border section')
 def test_create_query_delete(self):
  for op in ['military.frontline_create','military.frontline_options','military.frontline_delete']:validate_decision(self.state(),self.decision(op))
 def test_stale_quote(self):
  s=self.state();s['frontline_options']['context']['world']={'incarnation':3}
  with self.assertRaises(ValueError):validate_decision(s,self.decision())
 def test_wrong_army_quote(self):
  s=self.state();s['frontline_options']['army_id']='other'
  with self.assertRaises(ValueError):validate_decision(s,self.decision())
 def test_no_quote_or_no_creation(self):
  import decision_feedback
  s=self.state();s['frontline_options']['can_create']=False
  with self.assertRaisesRegex(ValueError,'FRONTLINE_CREATE_NOT_ALLOWED'):validate_decision(s,self.decision())
  fb=decision_feedback.build_rejection_feedback(s,self.decision(),'FRONTLINE_CREATE_NOT_ALLOWED')
  self.assertIn('frontline_delete',fb['hint'])
  self.assertEqual(fb['legal_alternatives'][0]['existing_frontline_roots'],[7])
  s=self.state();s.pop('frontline_options')
  with self.assertRaisesRegex(ValueError,'FRONTLINE_OPTIONS_REQUIRED_OR_STALE'):validate_decision(s,self.decision())
 def test_unknown_option_and_root(self):
  for op in ['military.frontline_create','military.frontline_delete']:
   d=self.decision(op);d['secondary']=99
   with self.assertRaises(ValueError):validate_decision(self.state(),d)
 def test_no_unit_or_query_choice(self):
  d=self.decision();d['unit']='0000000100000033'
  with self.assertRaises(ValueError):validate_decision(self.state(),d)
  d=self.decision('military.frontline_options');d['secondary']=1
  with self.assertRaises(ValueError):validate_decision(self.state(),d)
 def test_versioned_capability(self):
  s=self.state();s['military']['armies']['capability_catalog_version']=2
  with self.assertRaises(ValueError):validate_decision(s,self.decision())
 def test_wire(self):
  snap=dict(session={'id':'1-0000000000000001'},world={'incarnation':2},action_revision=3,capabilities={});seen=[]
  def exchange(h,p,payload):seen.append(client.REQUEST.unpack(payload));return {'code':'CONTEXT_UNAVAILABLE'}
  with patch.object(client,'require_native_method',return_value={})as c,patch.object(client,'exchange',side_effect=exchange),patch.object(client,'ticks',return_value=0):client.act(Path('unused'),1,'military.frontline_create',1,snapshot=snap,technology=1)
  self.assertEqual(seen[0][1:4],(1,64,55));self.assertEqual(seen[0][-2:],(1,1));c.assert_called_once()
if __name__=='__main__':unittest.main()

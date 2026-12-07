import sys,unittest,copy,tempfile,json,subprocess
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'tools'))
from episode import validate_decision
import act as client
class Tests(unittest.TestCase):
 def state(self):
  context=dict(session={'id':'1-0000000000000001'},world={'incarnation':2},action_revision=3)
  return dict(snapshot=context,politics=dict(diplomacy=dict(supported_actions=['diplomacy.declaration_options','diplomacy.declare_war'],declaration={'available':True},targets=[{'country_id':25}])),declaration_options=dict(available=True,complete=True,target_country_id=25,at_war=False,context=copy.deepcopy(context),options=[{'index':1,'can_declare':True}]))
 def decision(self,op='diplomacy.declare_war'):return dict(operation=op,parameter=25,secondary=1 if op.endswith('declare_war')else 0,world=2,action_revision=3,reason='Use the current own finished goal through original native eligibility')
 def test_valid(self):self.assertEqual(validate_decision(self.state(),self.decision()),('diplomacy.declare_war',25,1))
 def test_query(self):self.assertEqual(validate_decision(self.state(),self.decision('diplomacy.declaration_options')),('diplomacy.declaration_options',25,0))
 def test_absent_or_ineligible_goal(self):
  for rows in [[],[{'index':1,'can_declare':False}],[{'index':2,'can_declare':True}]]:
   s=self.state();s['declaration_options']['options']=rows
   with self.assertRaises(ValueError):validate_decision(s,self.decision())
 def test_stale_or_wrong_target(self):
  for key,value in [('target_country_id',26),('at_war',True),('available',False),('complete',False)]:
   s=self.state();s['declaration_options'][key]=value
   with self.assertRaises(ValueError):validate_decision(s,self.decision())
  s=self.state();s['declaration_options']['context']['action_revision']=2
  with self.assertRaises(ValueError):validate_decision(s,self.decision())
 def test_old_catalog_closed(self):
  s=self.state();s['politics']['diplomacy']['supported_actions']=[]
  with self.assertRaises(ValueError):validate_decision(s,self.decision())
 def test_bad_inputs(self):
  for key,value in [('parameter',0),('parameter',32768),('secondary',0),('secondary',1025),('unit','0000000100000033')]:
   d=self.decision();d[key]=value
   with self.assertRaises(ValueError):validate_decision(self.state(),d)
 def test_wire_v1_target_and_index(self):
  snap=dict(session={'id':'1-0000000000000001'},world={'incarnation':2},action_revision=3,capabilities={"actions":{"available":True},"diplomacy":{"available":True}});seen=[]
  def exchange(h,p,payload):seen.append(client.REQUEST.unpack(payload));return {'code':'CONTEXT_UNAVAILABLE'}
  with patch.object(client,'require_native_method',return_value={})as gate,patch.object(client,'exchange',side_effect=exchange),patch.object(client,'ticks',return_value=0):
   client.act(Path('unused'),1,'diplomacy.declare_war',25,snapshot=snap,technology=1)
  self.assertEqual(seen[0][1:4],(1,64,65));self.assertEqual(seen[0][-2:],(25,1));gate.assert_called_once()
 def test_query_json_and_context(self):
  snap=dict(session={'id':'1-0000000000000001'},world={'incarnation':2},action_revision=3,capabilities={"actions":{"available":True},"diplomacy":{"available":True}})
  with tempfile.TemporaryDirectory()as folder:
   folder=Path(folder)
   def exchange(h,p,payload):
    req=client.REQUEST.unpack(payload);rid=req[4]
    (folder/('diplomacy-1-'+format(rid,'016x')+'.json')).write_text(json.dumps(dict(available=True,options=[])))
    return dict(code='OK',status='completed',receipt_path=str(folder/'any.response'))
   with patch.object(client,'require_native_method',return_value={}),patch.object(client,'exchange',side_effect=exchange),patch.object(client,'ticks',return_value=0):
    result=client.act(folder,1,'diplomacy.declaration_options',25,snapshot=snap)
   self.assertEqual(result['diplomacy']['context'],{k:snap[k]for k in ['session','world','action_revision']})
 def test_no_raw_reference_or_query_secondary(self):
  for op,target,index,unit in [('diplomacy.declare_war',25,1025,None),('diplomacy.declare_war',25,1,'0000000100000033'),('diplomacy.declaration_options',25,1,None)]:
   with self.assertRaisesRegex(ValueError,'DECLARATION_INPUT'):client.act(Path('unused'),1,op,target,snapshot={'world':{'incarnation':2},'capabilities':{}},technology=index,unit=unit)
 def test_cli_requires_explicit_goal_index_before_observing(self):
  v=subprocess.run([sys.executable,str(Path(client.__file__)),'--host','unused','--pid','1','diplomacy.declare_war','--target','25'],capture_output=True,text=True)
  self.assertEqual(v.returncode,1);self.assertEqual(json.loads(v.stdout)['code'],'DECLARATION_GOAL_INDEX_REQUIRED')
 def test_cli_declares_named_plan_and_goal_options(self):
  v=subprocess.run([sys.executable,str(Path(client.__file__)),'--help'],capture_output=True,text=True)
  self.assertEqual(v.returncode,0);self.assertIn('--goal-index',v.stdout);self.assertIn('--plan',v.stdout)
if __name__=='__main__':unittest.main()

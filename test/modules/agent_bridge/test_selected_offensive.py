import unittest,sys,copy,tempfile,struct,json,subprocess
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'tools'))
import act as client
from episode import validate_decision
class Tests(unittest.TestCase):
 def state(self):
  ctx=dict(session={'id':'1-0000000000000001'},world={'incarnation':2},action_revision=3)
  members=[f'{i:016x}'for i in range(1,7)]
  return dict(snapshot=ctx,military=dict(armies=dict(capability_catalog_version=1,catalog_complete=True,supported_actions=['military.offensive_create_selected','military.offensive_create'],targets=[dict(index=1,id='0000024500000035',members=members)])),offensive_options=dict(context=copy.deepcopy(ctx),army_id='0000024500000035',army_index=1,options=[dict(index=2)]))
 def decision(self):return dict(operation='military.offensive_create_selected',parameter=1,secondary=2,selected_units=[f'{i:016x}'for i in range(3,7)],world=2,action_revision=3,reason='Only the four northern divisions participate; preserve the southern defenders')
 def test_valid_subset(self):self.assertEqual(validate_decision(self.state(),self.decision()),('military.offensive_create_selected',1,2))
 def test_bad_or_missing_list(self):
  for value in [None,[],['0'*16],['0000000000000003']*2,['short'],['ffffffffffffffff']]:
   d=self.decision();d['selected_units']=value
   with self.assertRaises(ValueError):validate_decision(self.state(),d)
 def test_stale_or_old_catalog(self):
  s=self.state();s['offensive_options']['context']['action_revision']=2
  with self.assertRaises(ValueError):validate_decision(s,self.decision())
  s=self.state();s['military']['armies']['supported_actions']=['military.offensive_create']
  with self.assertRaises(ValueError):validate_decision(s,self.decision())
 def test_old_action_cannot_silently_take_selection(self):
  d=self.decision();d['operation']='military.offensive_create'
  with self.assertRaisesRegex(ValueError,'ONLY_FOR_SELECTED'):validate_decision(self.state(),d)
 def test_binary_context_and_full_refs(self):
  units=['0000000100000033','0000459400001269'];b=client.encode_offensive_selection(units,100,200,2,3,1,2)
  self.assertEqual(len(b),72);self.assertEqual(struct.unpack('<IIIIQQQQII',b[:56]),(0x31534f48,1,72,2,100,200,2,3,1,2));self.assertEqual(struct.unpack('<QQ',b[56:]),(0x100000033,0x459400001269))
 def test_wire_sidecar_exists_before_exchange(self):
  with tempfile.TemporaryDirectory()as folder:
   folder=Path(folder);(folder/'reports').mkdir();seen=[];d=self.decision();snap=self.state()['snapshot'];catalog=self.state()['military']['armies']
   def exchange(h,p,payload):
    wire=client.REQUEST.unpack(payload);path=folder/'reports'/('offensive-1-'+format(wire[4],'016x')+'.selection');b=path.read_bytes();seen.append((wire,b));return dict(code='CONTEXT_UNAVAILABLE')
   with patch.object(client,'require_native_method',return_value=catalog),patch.object(client,'exchange',side_effect=exchange),patch.object(client,'ticks',return_value=0):
    client.act(folder,1,d['operation'],1,snapshot=snap,technology=2,selected_units=d['selected_units'])
   self.assertEqual(seen[0][0][1:4],(1,64,66));self.assertEqual(seen[0][0][-2:],(1,2));self.assertEqual(struct.unpack('<I',seen[0][1][12:16])[0],4)
 def test_count_limit(self):
  with self.assertRaises(ValueError):client.encode_offensive_selection([f'{i+1:016x}'for i in range(4097)],1,1,1,1,1,1)
 def test_cli_requires_explicit_file(self):
  p=subprocess.run([sys.executable,str(Path(client.__file__)),'--host','unused','--pid','1','military.offensive_create_selected','--hours','1','--technology','2'],capture_output=True,text=True)
  self.assertEqual(p.returncode,1);self.assertEqual(json.loads(p.stdout)['code'],'OFFENSIVE_SELECTED_UNITS_REQUIRED')
if __name__=='__main__':unittest.main()

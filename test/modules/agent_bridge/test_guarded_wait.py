import unittest,sys,struct,json,tempfile,copy
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'tools'))
from act import encode_wait_config
from episode import validate_decision
class Tests(unittest.TestCase):
 def cfg(self):return dict(research_idle=True,focus_idle=True,required_events=True,units=[])
 def test_default_header(self):self.assertEqual(struct.unpack('<IIIIQQ',encode_wait_config(None,11,2)),(0x31575448,1,0,7,11,2))
 def test_watch_wire(self):
  c=self.cfg();c['units']=[dict(unit='0000000100000033',combat=True,organization_below_raw=30000)];v=encode_wait_config(c,1,2);self.assertEqual(len(v),48);self.assertEqual(struct.unpack('<QII',v[32:]),(0x100000033,30000,1))
 def test_disabled_org(self):
  c=self.cfg();c['units']=[dict(unit='0000000100000033',combat=False,organization_below_raw=None)];self.assertEqual(struct.unpack('<QII',encode_wait_config(c,1,2)[32:])[1],0xffffffff)
 def test_flags_strict(self):
  for k in ['research_idle','focus_idle','required_events']:
   c=self.cfg();c[k]=1
   with self.assertRaises(ValueError):encode_wait_config(c,1,2)
 def test_no_unknown_fields(self):
  c=self.cfg();c['foo']=True
  with self.assertRaises(ValueError):encode_wait_config(c,1,2)
 def test_invalid_watch_shapes(self):
  for u in ['1','0000000000000000','FFFFFFFFFFFFFFFF']:
   c=self.cfg();c['units']=[dict(unit=u,combat=True,organization_below_raw=None)]
   with self.assertRaises(ValueError):encode_wait_config(c,1,2)
 def test_threshold_strict(self):
  for org in [True,-1,100001]:
   c=self.cfg();c['units']=[dict(unit='0000000100000033',combat=True,organization_below_raw=org)]
   with self.assertRaises(ValueError):encode_wait_config(c,1,2)
 def test_duplicates(self):
  c=self.cfg();u=dict(unit='0000000100000033',combat=True,organization_below_raw=0);c['units']=[u,u]
  with self.assertRaises(ValueError):encode_wait_config(c,1,2)
 def test_watch_limit(self):
  c=self.cfg();c['units']=[dict(unit='%016x'%(i+1),combat=False,organization_below_raw=None) for i in range(128)];self.assertEqual(len(encode_wait_config(c,1,2)),2080);c['units'].append(dict(unit='0000000000000081',combat=False,organization_below_raw=None))
  with self.assertRaises(ValueError):encode_wait_config(c,1,2)
 def state(self):return dict(snapshot=dict(world={'incarnation':2},action_revision=3),research=dict(time_wait=dict(capability_catalog_version=1,supported_actions=['time.wait'])),military=dict(units=[dict(id='0000000100000033')]))
 def decision(self):return dict(operation='time.wait',parameter=13,secondary=0,world=2,action_revision=3,reason='test',attention=self.cfg())
 def test_versioned_catalog(self):
  s=self.state();validate_decision(s,self.decision());s['research']['time_wait']['capability_catalog_version']=2
  with self.assertRaisesRegex(ValueError,'NATIVE_WAIT_UNAVAILABLE'):validate_decision(s,self.decision())
 def test_model_interval_over_one_day(self):
  s=self.state();s['research']['time_wait']['max_hours']=720;d=self.decision();d['parameter']=72;self.assertEqual(validate_decision(s,d)[:2],('time.wait',72))
  d['parameter']=720;validate_decision(s,d)
  d['parameter']=721
  with self.assertRaises(ValueError):validate_decision(s,d)
 def test_old_native_catalog_rejects_long_interval(self):
  d=self.decision();d['parameter']=72
  with self.assertRaisesRegex(ValueError,'INTERVAL_UNSUPPORTED'):validate_decision(self.state(),d)
 def test_foreign_unit(self):
  d=self.decision();d['attention']['units']=[dict(unit='0000000100000034',combat=True,organization_below_raw=None)]
  with self.assertRaisesRegex(ValueError,'OWN_CATALOG'):validate_decision(self.state(),d)
 def test_no_attention_on_legacy(self):
  d=self.decision();d['operation']='time.advance'
  with self.assertRaisesRegex(ValueError,'ATTENTION_ONLY'):validate_decision(self.state(),d)
 def test_unknown_message_no_silent_drop(self):
  d=self.decision();d['whitelist']=[]
  with self.assertRaises(ValueError):validate_decision(self.state(),d)
 def test_null_attention_means_defaults(self):
  d=self.decision();d['attention']=None;self.assertEqual(validate_decision(self.state(),d)[:2],('time.wait',13))
 def test_secondary_rejected(self):
  d=self.decision();d['secondary']=1
  with self.assertRaisesRegex(ValueError,'WAIT_NO_SECONDARY'):validate_decision(self.state(),d)
 def test_catalog_precedes_id_and_config_logged(self):
  import act as client
  with tempfile.TemporaryDirectory()as t:
   h=Path(t);(h/'reports').mkdir();snap=dict(world={'incarnation':2},session={'id':'1-0000000000000001'},action_revision=3,capabilities={'time_control':{'available':True}});events=[];prepared=[]
   def exchange(host,pid,payload):
    events.append('exchange');self.assertEqual(client.REQUEST.unpack(payload)[3],49);self.assertEqual(struct.unpack('<IIIIQQ',(h/'reports/wait-1-0000000000000063.config').read_bytes()),(0x31575448,1,0,7,99,2));return {'code':'CONTEXT_UNAVAILABLE'}
   with patch.object(client,'require_native_method',side_effect=lambda *a,**k:events.append('catalog') or dict(config_version=1,max_watches=128)),patch.object(client.time,'time_ns',side_effect=lambda:events.append('id') or 99),patch.object(client,'ticks',return_value=0),patch.object(client,'exchange',side_effect=exchange):client.act(h,1,'time.wait',13,snapshot=snap,on_request=prepared.append)
   self.assertEqual(events,['catalog','id','exchange']);self.assertEqual(bytes.fromhex(prepared[0]['wait_config_hex']),encode_wait_config(None,99,2))
 def test_old_dll_does_not_send_request(self):
  import act as client
  snap=dict(world={'incarnation':2},session={'id':'1-0000000000000001'},action_revision=3,capabilities={'time_control':{'available':True}})
  with patch.object(client,'require_native_method',side_effect=ValueError('NATIVE_METHOD_UNAVAILABLE')),patch.object(client,'exchange')as send:
   with self.assertRaisesRegex(ValueError,'NATIVE_METHOD_UNAVAILABLE'):client.act(Path('unused'),1,'time.wait',13,snapshot=snap)
   send.assert_not_called()
 def test_stdio_attention_is_successful_handoff(self):
  import player_session as ps,io,time
  with tempfile.TemporaryDirectory()as t:
   class Fake:
    def __init__(self,*args,allow_campaign_load=False):self.output=Path(t);self.deadline=time.monotonic()+600;self.record={'actions':0,'paused_confirmed':True};self.state={}
    def event(self):return {'event':'observation'}
    def step(self,message):return 'ATTENTION_REQUIRED'
    def finish(self,reason):return {'event':'stopped','reason':reason}
   with patch.object(ps,'PlayerSession',Fake),patch.object(ps.sys,'argv',['player_session','--host','unused','--pid','1','--output',t]),patch.object(ps.sys,'stdin',io.StringIO('{"turn":1,"decision":{}}\n')),patch.object(ps.sys,'stdout',io.StringIO()):self.assertEqual(ps.main(),0)
if __name__=='__main__':unittest.main()


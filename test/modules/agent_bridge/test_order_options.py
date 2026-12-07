import sys,unittest,copy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'tools'))
from episode import validate_decision
UNIT='0000459400001269'
def state():
 s=dict(session=dict(id='7-1'),world=dict(incarnation=2),action_revision=3)
 return dict(snapshot=s,military=dict(units=[dict(id=UNIT,province=6235,destination=0)],ordinary_orders=dict(available=True,capability_catalog_version=1,supported_actions=['military.order_options'])))
def decision(op='military.order_options',target=0):return dict(operation=op,parameter=0,secondary=target,unit=UNIT,world=2,action_revision=3,reason='explicit own-unit query')
class Tests(unittest.TestCase):
 def test_query_full_owned_unit(self):self.assertEqual(validate_decision(state(),decision()),('military.order_options',0,0))

 def quoted(self):
  s=state();s['ordinary_order_options']=dict(available=True,complete=True,capability_catalog_version=1,unit=UNIT,**{'from':6235},context=copy.deepcopy(s['snapshot']),options=[dict(unit=UNIT,**{'from':6235},target=6364,legal_move=False,legal_attack=True)])
  return s
 def test_current_target_quote_usable(self):self.assertEqual(validate_decision(self.quoted(),decision('military.attack',6364)),('military.attack',0,6364))
 def test_stale_context_rejected(self):
  for key,value in [('action_revision',4),('world',{'incarnation':3}),('session',{'id':'other'})]:
   s=self.quoted();s['ordinary_order_options']['context'][key]=value
   with self.subTest(key=key),self.assertRaises(ValueError):validate_decision(s,decision('military.attack',6364))
 def test_wrong_unit_origin_and_incomplete_rejected(self):
  for key,value in [('unit','0000000100000033'),('from',6234),('complete',False),('capability_catalog_version',2)]:
   s=self.quoted();s['ordinary_order_options'][key]=value
   with self.subTest(key=key),self.assertRaises(ValueError):validate_decision(s,decision('military.attack',6364))
 def test_bad_rows_rejected(self):
  for key,value in [('unit','0000000100000033'),('from',6234),('target',True),('legal_attack',1)]:
   s=self.quoted();s['ordinary_order_options']['options'][0][key]=value
   with self.subTest(key=key),self.assertRaises(ValueError):validate_decision(s,decision('military.attack',6364))
 def test_duplicate_or_overflow_rows_rejected(self):
  for count in [2,129]:
   s=self.quoted();s['ordinary_order_options']['options']*=count
   with self.subTest(count=count),self.assertRaises(ValueError):validate_decision(s,decision('military.attack',6364))
 def test_nonquoted_or_denied_target_rejected(self):
  for op,target in [('military.attack',6234),('military.move',6364)]:
   with self.subTest(op=op),self.assertRaises(ValueError):validate_decision(self.quoted(),decision(op,target))
 def test_query_own_unit_and_method_required(self):
  for change in ['unit','method','parameter','secondary']:
   s=state();d=decision()
   if change=='unit':d['unit']='0000000100000033'
   elif change=='method':s['military']['ordinary_orders']['supported_actions']=[]
   else:d[change]=1
   with self.subTest(change=change),self.assertRaises(ValueError):validate_decision(s,d)
 def test_wire_full_identity_and_read_response(self):
  import tempfile,json
  from unittest.mock import patch
  import act as client
  snap=state()['snapshot'];snap['capabilities']={'military':{'full_unit_id_actions':True}}
  with tempfile.TemporaryDirectory()as tmp:
   def exchange(host,pid,payload):
    fields=client.UNIT_REQUEST.unpack(payload);self.assertEqual((len(payload),fields[1:4],fields[9:]),(72,(2,72,67),(0,0,int(UNIT,16))))
    q=self.quoted()['ordinary_order_options'];q.pop('context')
    (Path(tmp)/('military-7-'+format(fields[4],'016x')+'.json')).write_text(json.dumps(q),encoding='utf-8')
    return dict(code='OK',receipt_path=str(Path(tmp)/'action.response'))
   with patch.object(client,'require_native_method',return_value=dict(available=True))as method,patch.object(client,'ticks',return_value=100),patch.object(client,'exchange',side_effect=exchange):
    r=client.act(Path(tmp),7,'military.order_options',snapshot=snap,unit=UNIT)
   self.assertEqual(r['military']['context'],{k:snap[k]for k in ('session','world','action_revision')});self.assertEqual(method.call_args.kwargs['domain'],'ordinary_orders')
 def test_malformed_context_and_boolean_version_rejected(self):
  for key,value in [('context',[]),('context',None),('capability_catalog_version',True)]:
   s=self.quoted();s['ordinary_order_options'][key]=value
   with self.subTest(key=key,value=value),self.assertRaises(ValueError):validate_decision(s,decision('military.attack',6364))
 def test_query_input_fails_closed(self):
  import act as client
  from unittest.mock import patch
  snap=state()['snapshot'];snap['capabilities']={'military':{'full_unit_id_actions':True}}
  for unit,param,target in [('0'*16,0,0),(UNIT.upper(),0,0),(UNIT,1,0),(UNIT,0,1)]:
   with self.subTest(unit=unit,param=param,target=target),patch.object(client,'exchange')as exchange,self.assertRaises(ValueError):
    client.act(Path('unused'),7,'military.order_options',param,snapshot=snap,unit=unit,technology=target)
   exchange.assert_not_called()
 def test_player_session_carries_and_consumes_quote(self):
  import player_session as ps,tempfile
  from unittest.mock import patch
  s=state();s['snapshot'].update(mode='singleplayer',time={'paused':True},state={'date':{'raw':100}})
  q=self.quoted()['ordinary_order_options'];calls=[]
  def act(*args,**kwargs):
   calls.append((args[2],kwargs.get('unit')))
   return dict(status='completed',code='OK',military=copy.deepcopy(q))
  with tempfile.TemporaryDirectory()as tmp,patch.object(ps,'capture',side_effect=lambda *args:copy.deepcopy(s)),patch.object(ps,'observe',side_effect=lambda pid:copy.deepcopy(s['snapshot'])),patch.object(ps,'act',side_effect=act):
   p=ps.PlayerSession(Path(tmp),7,Path(tmp)/'session')
   p.step(dict(turn=1,decision=decision()));self.assertEqual(p.state['ordinary_order_options'],q)
   p.step(dict(turn=2,decision=decision('military.attack',6364)));self.assertNotIn('ordinary_order_options',p.state)
   self.assertEqual(calls,[('military.order_options',UNIT),('military.attack',UNIT)])
if __name__=='__main__':unittest.main()

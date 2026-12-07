"""Real Python checkpoint capture/session code; fixtures are not game evidence."""
import argparse,copy,inspect,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
p=argparse.ArgumentParser();p.add_argument('--source-root',type=Path,default=Path(__file__).resolve().parents[3]);a,rest=p.parse_known_args();sys.path[:0]=[str(a.source_root/'tools'),str(Path(__file__).resolve().parents[3]/'tools')]
from attention_wait import wait_with_attention
if 'lean' not in inspect.signature(wait_with_attention).parameters:
 print('LEAN_ATTENTION_UNAVAILABLE');raise SystemExit(1)
import episode as ep,player_session as ps
from test_attention_policy import state,watch
class Tests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.s=state();self.s['snapshot'].update(mode='singleplayer',action_revision=1,state={'date':{'raw':100}},time={'paused':True});self.s['events']={'available':True,'complete':True,'pending_count':0,'events':[]};self.calls=0;self.trigger=None
  self.patches=[patch.object(ps,'capture',side_effect=lambda *x:copy.deepcopy(self.s)),patch.object(ps,'capture_attention',side_effect=self.partial),patch.object(ps,'observe',side_effect=lambda *x:copy.deepcopy(self.s['snapshot'])),patch.object(ps,'act',side_effect=self.act)]
  self.mocks=[x.start() for x in self.patches]
 def tearDown(self):
  for p in reversed(self.patches):p.stop()
  self.temp.cleanup()
 def partial(self,h,p,q):
  return dict(snapshot=copy.deepcopy(self.s['snapshot']),capture_scope='attention_checkpoint',**{x.split('.')[0]:copy.deepcopy(self.s[x.split('.')[0]]) for x in q})
 def act(self,h,p,op,param,**kw):
  self.calls+=1;self.s['snapshot']['state']['date']['raw']+=param;self.s['snapshot']['action_revision']+=1
  if self.trigger:self.trigger(self.calls)
  return {'code':'OK','status':'completed'}
 def session(self):return ps.PlayerSession(Path(self.temp.name),1,Path(self.temp.name)/'run',max_actions=20,max_hours=24,max_seconds=600)
 def test_lean_full_refresh_no_stale_domains(self):
  s=self.session();r=wait_with_attention(s,3,required_events=True,lean=True);self.assertEqual(r['advanced_hours'],3);self.assertEqual(self.mocks[0].call_count,2);self.assertEqual(self.mocks[1].call_count,3);self.assertNotIn('capture_scope',s.state)
  self.assertEqual(r['checkpoint_queries'],['research.observe','focus.observe','events.observe']);q=json.loads((s.output/'state-0001.json').read_text());self.assertNotIn('military',q);self.assertNotIn('politics',q);self.assertEqual(q['capture_scope'],'attention_checkpoint')
 def test_watch_requires_military_and_ignores_other_unit(self):
  s=self.session()
  def trigger(n):self.s['military']['units'][1 if n==1 else 0]['cancel']['combat_memberships']=1
  self.trigger=trigger;r=wait_with_attention(s,5,[watch()],lean=True);self.assertEqual(r['advanced_hours'],2);self.assertIn('military.observe',r['checkpoint_queries']);self.assertEqual(r['checks'][-1]['raised'][0]['code'],'WATCHED_UNIT_IN_COMBAT')
 def test_research_idle_stops(self):
  s=self.session();self.trigger=lambda n:self.s['research']['slots'][0].update(technology_id=0) if n==2 else None
  r=wait_with_attention(s,5,lean=True);self.assertEqual(r['advanced_hours'],2);self.assertEqual(r['checks'][-1]['raised'][0]['code'],'RESEARCH_IDLE')
 def test_focus_idle_stops(self):
  s=self.session();self.trigger=lambda n:self.s['focus'].update(current=None)
  r=wait_with_attention(s,5,lean=True);self.assertEqual(r['advanced_hours'],1);self.assertEqual(r['checks'][-1]['raised'][0]['code'],'FOCUS_IDLE')
 def test_required_event_stops(self):
  s=self.session();self.trigger=lambda n:self.s['events'].update(pending_count=1,events=[dict(id=1,requires_choice=True)])
  r=wait_with_attention(s,5,lean=True,required_events=True);self.assertEqual(r['advanced_hours'],1);self.assertEqual(r['checks'][-1]['raised'][0]['code'],'EVENT_CHOICE_REQUIRED')
 def test_partial_denies_normal_dispatch(self):
  s=self.session();s.state['capture_scope']='attention_checkpoint'
  with self.assertRaisesRegex(ValueError,'FULL_OBSERVATION_REQUIRED'):s.step({})
  self.assertEqual(self.calls,0)
 def test_checkpoint_cannot_dispatch_other_actions(self):
  s=self.session()
  for op,param in [('research.start',1),('time.advance',2)]:
   with self.assertRaisesRegex(ValueError,'REQUIRES_ONE_HOUR'):s.step({'decision':{'operation':op,'parameter':param}},_checkpoint_queries=())
  self.assertEqual(self.calls,0)
 def test_refresh_world_change_rejected(self):
  s=self.session();self.s['snapshot']['world']={'incarnation':999}
  with self.assertRaisesRegex(ValueError,'WORLD_CHANGED_DURING_FULL_REFRESH'):s.refresh_full()
 def test_refresh_failure_no_resend(self):
  s=self.session()
  with patch.object(ps,'capture',side_effect=ValueError('REFRESH_FAILED')):
   with self.assertRaisesRegex(ValueError,'REFRESH_FAILED'):wait_with_attention(s,1,lean=True)
  self.assertEqual(self.calls,1);self.assertEqual(s.state['capture_scope'],'attention_checkpoint')
 def test_partial_capture_query_whitelist(self):
  for q in [('politics.observe',),('research.observe','research.observe'),['research.observe']]:
   with self.assertRaisesRegex(ValueError,'INVALID_ATTENTION_QUERIES'):ep.capture_attention('h',1,q)
 def test_actual_query_subset_no_carried_fields(self):
  snap=copy.deepcopy(self.s['snapshot']);snap['capabilities']={'events':{'available':True}};calls=[]
  def act(h,p,q):calls.append(q);return {'code':'OK',q.split('.')[0]:copy.deepcopy(self.s[q.split('.')[0]])}
  with patch.object(ep,'observe',return_value=snap),patch.object(ep,'act',side_effect=act):v=ep.capture_attention('h',1,('research.observe','events.observe'))
  self.assertEqual(calls,['research.observe','events.observe']);self.assertEqual(set(v),{'research','events','snapshot','capture_scope','captured_queries','capture_attempts'})
 def test_context_race_retries_reads_only(self):
  with patch.object(ep,'_capture_once',side_effect=ValueError('OBSERVATION_CONTEXT_CHANGED')) as m,patch.object(ep.time,'sleep'):
   with self.assertRaisesRegex(ValueError,'OBSERVATION_CONTEXT_CHANGED'):ep.capture_attention('h',1,())
  self.assertEqual(m.call_count,5)
 def test_native_event_partial_completion_not_replayed(self):
  s=self.session()
  def interrupted(*args,**kw):
   self.calls+=1;self.s['events'].update(pending_count=1,events=[dict(id=1,requires_choice=True)])
   return dict(code='EVENT_REQUIRED',status='completed',paused=True,before_raw=100,after_raw=100,world=self.s['snapshot']['world']['incarnation'])
  with patch.object(ps,'act',side_effect=interrupted):r=wait_with_attention(s,4,lean=True,required_events=True)
  self.assertEqual(self.calls,1);self.assertEqual(r['advanced_hours'],0);self.assertEqual(s.record['charged_hours'],0);self.assertEqual(s.record['steps'][0]['released_unused_hours'],1);self.assertEqual(r['reason'],'ATTENTION_REQUIRED')
 def test_missing_watched_domain_stops_conservatively(self):
  s=self.session()
  def partial(h,p,q):
   x=self.partial(h,p,q);x.pop('military',None);return x
  with patch.object(ps,'capture_attention',side_effect=partial):r=wait_with_attention(s,4,[watch()],lean=True)
  self.assertEqual(r['advanced_hours'],1);self.assertEqual(r['reason'],'ATTENTION_REQUIRED')
 def test_actual_capture_checks_revision_after_queries(self):
  a=copy.deepcopy(self.s['snapshot']);b=copy.deepcopy(a);b['action_revision']+=1
  with patch.object(ep,'observe',side_effect=[a,b]*5),patch.object(ep.time,'sleep'):
   with self.assertRaisesRegex(ValueError,'OBSERVATION_CONTEXT_CHANGED'):ep.capture_attention('h',1,())
 def test_nonboolean_lean_rejected_before_dispatch(self):
  s=self.session()
  with self.assertRaisesRegex(ValueError,'BOOLEAN_LEAN_REQUIRED'):wait_with_attention(s,4,lean=1)
  self.assertEqual(self.calls,0)
if __name__=='__main__':unittest.main(argv=[sys.argv[0]]+rest)

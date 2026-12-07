"""Source-selected default load policy probe; mocked transport, never touches a game."""
import argparse,copy,importlib.util,sys,tempfile
from pathlib import Path
from unittest.mock import patch
p=argparse.ArgumentParser();p.add_argument('--source-file',type=Path,required=True);a=p.parse_args()
if not a.source_file.is_file():print('LOAD_POLICY_SOURCE_UNAVAILABLE fixture_only=1');raise SystemExit(1)
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'tools'))
spec=importlib.util.spec_from_file_location('policy_target',a.source_file);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
state={'snapshot':dict(session={'id':'fixture'},world={'incarnation':1},mode='singleplayer',time={'paused':True},action_revision=1,state={'date':{'raw':100}})}
sent=[]
def dispatch(*args,**kwargs):sent.append(args);raise RuntimeError('LOAD_REACHED_NATIVE_DISPATCH')
with tempfile.TemporaryDirectory() as t,patch.object(m,'capture',side_effect=lambda *args:copy.deepcopy(state)),patch.object(m,'observe',return_value=state['snapshot']),patch.object(m,'validate_decision',return_value=('campaign.load',62,0)),patch.object(m,'act',side_effect=dispatch):
 s=m.PlayerSession(t,1,Path(t)/'session')
 try:s.step({'turn':1,'decision':{'operation':'campaign.load','parameter':62,'secondary':0,'world':1,'action_revision':1,'reason':'Probe explicit restore isolation'}})
 except ValueError as e:
  if str(e)=='CAMPAIGN_LOAD_DISABLED_IN_PLAY_SESSION' and not sent and s.record['actions']==0:
   print('LOAD_BLOCKED_BEFORE_NATIVE_DISPATCH actions=0 fixture_only=1');raise SystemExit(0)
  raise
 except RuntimeError as e:
  if str(e)=='LOAD_REACHED_NATIVE_DISPATCH':print('LOAD_REACHED_NATIVE_DISPATCH fixture_only=1');raise SystemExit(1)
  raise
raise AssertionError('Unexpected probe result')

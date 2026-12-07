"""Replay the real Python request builder with a mock native transport; no game writes."""
import argparse,importlib.util,json,sys,tempfile
from pathlib import Path
from unittest.mock import patch
p=argparse.ArgumentParser();p.add_argument('--source-file',type=Path,required=True);a=p.parse_args()
if not a.source_file.is_file():print('WAIT_BUILDER_UNAVAILABLE fixture_only=1');raise SystemExit(1)
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'tools'));spec=importlib.util.spec_from_file_location('wait_target',a.source_file);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
with tempfile.TemporaryDirectory()as t:
 h=Path(t);(h/'reports').mkdir();seen=[];snap=dict(world={'incarnation':2},session={'id':'1-0000000000000001'},action_revision=3,capabilities={'time_control':{'available':True}})
 def exchange(host,pid,payload):
  values=m.REQUEST.unpack(payload);assert values[3]==49 and values[-2]==72;seen.append(values);return {'code':'CONTEXT_UNAVAILABLE'}
 with patch.object(m,'require_native_method',return_value={'config_version':1,'max_watches':128,'max_hours':720}),patch.object(m,'ticks',return_value=0),patch.object(m,'exchange',side_effect=exchange):
  try:m.act(h,1,'time.wait',72,snapshot=snap)
  except ValueError as e:print('LONG_WAIT_REJECTED_BEFORE_NATIVE_REQUEST fixture_only=1 '+str(e));raise SystemExit(1)
 assert len(seen)==1
 print('ONE_NATIVE_WAIT_REQUEST hours=72 opcode=49 fixture_only=1')

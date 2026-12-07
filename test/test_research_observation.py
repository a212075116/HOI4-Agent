"""Synthetic rate calculations never claim to be native research ETA."""
import copy
import importlib.util
from pathlib import Path
import sys

source=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else Path(__file__).resolve().parents[1]/'tools/research_observation.py'
if not source.is_file():
    print('RESEARCH_EMPIRICAL_RATE_UNAVAILABLE fixture_only=1');raise SystemExit(1)
spec=importlib.util.spec_from_file_location('research_observation_fixture',source);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
def state(raw,progress=0,technology=7,remaining='1200000'):
    return {'snapshot':{'session':{'id':'fixture'},'world':{'incarnation':1},'state':{'date':{'raw':raw}}},
            'research':{'slots':[{'slot':0,'technology_id':technology,'progress_raw':progress,
                                  'decision_info':{'available':True,'remaining_work_raw':remaining}}]}}
def run(before,after,hours):
    module.annotate_research_rates(before,after,hours);return after['research']['slots'][0].get('empirical_progress')
a=state(100,100000);b=state(220,700000);r=run(a,b,120)
assert r['available'] and r['progress_gained_raw']=='600000' and r['average_work_per_day_raw']=='120000'
assert r['projection_available'] and r['estimated_days_at_observed_rate']==10 and not r['native_calendar_eta']
assert 'historical_average_not_native_eta' in r['limitations']
assert run(state(100),state(171,100000),71) is None
assert run(state(100),state(220,100000,technology=8),120) is None
bad=state(220,100000);bad['snapshot']['world']['incarnation']=2;assert run(state(100),bad,120) is None
bad=state(220,100000);bad['snapshot']['session']['id']='other';assert run(state(100),bad,120) is None
assert run(state(100,200000),state(220,100000),120) is None
assert run(state(100),state(220,100000,remaining='-1'),120) is None
assert run(state(100),state(221,100000),120) is None
r=run(state(100,100000),state(220,100000),120);assert r['available'] and not r['projection_available'] and r['estimated_days_at_observed_rate'] is None
r=run(state(100),state(220,100000,remaining='0'),120);assert not r['projection_available']
bad=state(220,100000);bad['research']['slots'].append(copy.deepcopy(bad['research']['slots'][0]));assert run(state(100),bad,120) is None
bad=state(171,100000);bad['research']['slots'][0]['empirical_progress']={'projection_available':True};assert run(state(100),bad,71) is None
bad=state(220,100000);bad['snapshot']['session']={};assert run(state(100),bad,120) is None
bad=state(220,100000);bad['research']['slots'][0]['slot']=-1;assert run(state(100),bad,120) is None
bad=state(100,technology=True);assert run(bad,state(220,100000,technology=1),120) is None
print('RESEARCH_EMPIRICAL_RATE_OK cases=15 fixture_only=1')

"""Exercise model-session continuation only for observable, requested attention reasons."""
import copy
import importlib.util
import inspect
from pathlib import Path
import sys

path = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / 'tools/player_session.py'
sys.path.insert(0, str(path.parent))
spec = importlib.util.spec_from_file_location('attention_session_fixture', path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
policy = getattr(module, 'continue_after_interruption', None)
if not callable(policy) or len(inspect.signature(policy).parameters) < 4:
    print('ATTENTION_SESSION_INPUTS_UNAVAILABLE fixture_only=1')
    raise SystemExit(1)
unit = '0000000100000033'
state = {'snapshot': {'capabilities': {'research': {'start_available': True}, 'focus': {'select_available': True},
                                      'events': {'choose_available': True}}},
         'research': {'slot_count': 2, 'slots': [{'slot': 0, 'technology_id': 0}, {'slot': 1, 'technology_id': 8}]},
         'focus': {'current': None, 'candidates': []},
         'events': {'available': True, 'complete': True, 'pending_count': 1, 'events': [{'id': 1}]},
         'military': {'units': [{'id': unit, 'combat': {'available': True, 'memberships': 1},
                                 'readiness': {'available': True, 'organization_ratio_raw': 40000}}]}}
attention = {'research_idle': True, 'focus_idle': True, 'required_events': True,
             'units': [{'unit': unit, 'combat': True, 'organization_below_raw': 50000}]}
def receipt(mask, unit_id='0000000000000000'):
    return {'wait': {'reason_mask': mask, 'unit': unit_id}}

cases = []
def check(name, value, expected):
    cases.append(value is expected)
    if value is not expected:
        print('ATTENTION_SESSION_FAIL ' + name)
        raise SystemExit(1)
check('research', policy('ATTENTION_REQUIRED', state, receipt(1), attention), True)
check('focus', policy('ATTENTION_REQUIRED', state, receipt(2), attention), True)
check('event', policy('ATTENTION_REQUIRED', state, receipt(4), attention), True)
check('all', policy('ATTENTION_REQUIRED', state, receipt(31, unit), attention), True)
check('combat', policy('ATTENTION_REQUIRED', state, receipt(8, unit), attention), True)
check('organization', policy('ATTENTION_REQUIRED', state, receipt(16, unit), attention), True)
check('no_mask', policy('ATTENTION_REQUIRED', state, receipt(0), attention), False)
check('unknown_mask', policy('ATTENTION_REQUIRED', state, receipt(64), attention), False)
missing = copy.deepcopy(state);missing['military']={'scope':'own_country_owned_and_controlled_land_divisions','units':[]}
check('watched_missing', policy('ATTENTION_REQUIRED', missing, receipt(32, unit), attention), True)
check('watched_missing_and_research', policy('ATTENTION_REQUIRED', missing, receipt(33, unit), attention), True)
check('missing_wrong_unit', policy('ATTENTION_REQUIRED', missing, receipt(32, '0000000200000033'), attention), False)
check('missing_but_present', policy('ATTENTION_REQUIRED', state, receipt(32, unit), attention), False)
check('missing_combined_with_unit_reason', policy('ATTENTION_REQUIRED', missing, receipt(40, unit), attention), False)
bad=copy.deepcopy(missing);bad['military']['scope']='unknown'
check('missing_unknown_scope', policy('ATTENTION_REQUIRED', bad, receipt(32, unit), attention), False)
bad=copy.deepcopy(missing);bad['military']['units']=[{'id':'dup'},{'id':'dup'}]
check('missing_duplicate_catalog', policy('ATTENTION_REQUIRED', bad, receipt(32, unit), attention), False)
bad = copy.deepcopy(state);bad['research']['slots'][0]['technology_id'] = 7
check('research_not_idle', policy('ATTENTION_REQUIRED', bad, receipt(1), attention), False)
bad = copy.deepcopy(state);bad['focus']['current'] = {'focus': 4}
check('focus_not_idle', policy('ATTENTION_REQUIRED', bad, receipt(2), attention), False)
bad = copy.deepcopy(state);bad['events']['pending_count'] = 0
check('event_missing', policy('ATTENTION_REQUIRED', bad, receipt(4), attention), False)
bad = copy.deepcopy(attention);bad['units'] = []
check('not_whitelisted', policy('ATTENTION_REQUIRED', state, receipt(8, unit), bad), False)
bad = copy.deepcopy(attention);bad['research_idle'] = False
check('not_requested', policy('ATTENTION_REQUIRED', state, receipt(1), bad), False)
bad = copy.deepcopy(state);bad['military']['units'][0]['readiness']['organization_ratio_raw'] = 60000
check('organization_not_low', policy('ATTENTION_REQUIRED', bad, receipt(16, unit), attention), False)
check('event_existing', policy('EVENT_REQUIRED', state, {}, None), True)
check('peace_existing', policy('PEACE_REQUIRED', {}, {}, None), True)
print('ATTENTION_SESSION_CONTINUITY_OK cases=' + str(len(cases)) + ' fixture_only=1')

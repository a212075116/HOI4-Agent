"""Validate actual PlayerSession reservations without issuing game actions."""
import copy
import importlib.util
from pathlib import Path
import sys
import time

own = Path(__file__).resolve().parents[1]
source = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else own / 'tools/player_session.py'
sys.path.insert(0, str(own / 'tools'))
sys.path.insert(0, str(source.parent))
spec = importlib.util.spec_from_file_location('budget_session_fixture', source)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

def snapshot(raw):
    return {'session': {'id': 'fixture', 'pid': 7}, 'world': {'incarnation': 1}, 'action_revision': 4, 'mode': 'singleplayer',
            'time': {'paused': True}, 'state': {'date': {'raw': raw}},
            'capabilities': {'research': {'start_available': True}, 'events': {'choose_available': True}}}

def exercise(delta, code='ATTENTION_REQUIRED', status='completed', bad_receipt=False, timeout=False, prior=0):
    before = snapshot(100)
    after = {'snapshot': snapshot(100 + delta), 'research': {'slot_count': 1, 'slots': [{'slot': 0, 'technology_id': 0}]}}
    session = module.PlayerSession.__new__(module.PlayerSession)
    session.host = Path('.');session.pid = 7;session.allow_campaign_load = False
    session.state = {'snapshot': before};session.identity = session.pin(before);session.deadline = time.monotonic() + 300
    session.record = {'limits': {'actions': 10, 'hours': 1000, 'seconds': 300}, 'actions': 0,
                      'charged_hours': prior, 'observed_hours': 0, 'steps': []}
    session.write = lambda *args: None;session.persist = lambda: None;session.save_state = lambda: None
    module.validate_decision = lambda *args: ('time.wait', 24, 0)
    module.observe = lambda pid: copy.deepcopy(before)
    module.capture = lambda *args: copy.deepcopy(after)
    def fake_act(*args, **kwargs):
        if timeout:
            raise TimeoutError('RECEIPT_TIMEOUT_DO_NOT_BLINDLY_RETRY')
        return {'status': status, 'code': code, 'paused': True, 'world': 1, 'before_raw': 100,
                'after_raw': 100 + delta + int(bad_receipt),
                'wait': {'reason_mask': 1 if code == 'ATTENTION_REQUIRED' else 0,
                         'unit': '0000000000000000', 'hour_checks': delta, 'initial_stop': delta == 0}}
    module.act = fake_act
    message = {'turn': 1, 'decision': {'operation': 'time.wait', 'parameter': 24, 'secondary': 0,
                                      'world': 1, 'action_revision': 4, 'reason': 'fixture'}}
    try:
        outcome = session.step(message)
    except (TimeoutError, ValueError):
        outcome = 'ERROR'
    return session, outcome

cases = [(3, 'ATTENTION_REQUIRED', 'completed', False, False, 0, 3, 21),
         (0, 'ATTENTION_REQUIRED', 'rejected', False, False, 0, 0, 24),
         (24, 'OK', 'completed', False, False, 0, 24, 0),
         (3, 'ATTENTION_REQUIRED', 'completed', False, False, 10, 13, 21),
         (0, 'ATTENTION_REQUIRED', 'rejected', False, True, 0, 24, 0),
         (3, 'ATTENTION_REQUIRED', 'completed', True, False, 0, 24, 0)]
for delta, code, status, bad, timeout, prior, expected_charge, expected_release in cases:
    session, outcome = exercise(delta, code, status, bad, timeout, prior)
    step = session.record['steps'][0]
    if session.record['charged_hours'] != expected_charge or step.get('released_unused_hours', 0) != expected_release:
        print('TIME_BUDGET_SETTLEMENT_UNAVAILABLE fixture_only=1')
        raise SystemExit(1)
    if (bad or timeout) != (outcome == 'ERROR'):
        raise SystemExit('TIME_BUDGET_FAILURE_SEMANTICS_MISMATCH')
print('TIME_BUDGET_SETTLEMENT_OK cases=' + str(len(cases)) + ' fixture_only=1')

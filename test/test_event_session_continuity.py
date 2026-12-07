"""Exercise the real PlayerSession interruption policy without a running game."""
import importlib.util
import inspect
from pathlib import Path
import sys

path = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / 'tools' / 'player_session.py'
sys.path.insert(0, str(path.parent))
spec = importlib.util.spec_from_file_location('tested_player_session', path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
policy = getattr(module, 'continue_after_interruption', None)
if not callable(policy) or 'continue_after_interruption(' not in inspect.getsource(module.PlayerSession.step):
    print('EVENT_NATIVE_SESSION_INPUTS_UNAVAILABLE fixture_only=1')
    raise SystemExit(1)
valid = {'events': {'available': True, 'complete': True, 'pending_count': 1, 'events': [{'id': 1}]},
         'snapshot': {'capabilities': {'events': {'choose_available': True}}}}
cases = [
    ('PEACE_REQUIRED', {}, True),
    ('EVENT_REQUIRED', valid, True),
    ('EVENT_REQUIRED', {}, False),
    ('EVENT_REQUIRED', {'events': None}, False),
    ('EVENT_REQUIRED', {'events': {'available': False, 'complete': True, 'pending_count': 1, 'events': [{}]}}, False),
    ('EVENT_REQUIRED', {'events': {'available': True, 'complete': False, 'pending_count': 1, 'events': [{}]}}, False),
    ('EVENT_REQUIRED', {'events': {'available': True, 'complete': True, 'pending_count': 2, 'events': [{}]}}, False),
    ('EVENT_REQUIRED', {'events': valid['events'], 'snapshot': {'capabilities': {'events': {'choose_available': False}}}}, False),
    ('ATTENTION_REQUIRED', valid, False),
]
for code, state, expected in cases:
    if policy(code, state) is not expected:
        print('EVENT_NATIVE_SESSION_CONTINUITY_FAIL code=' + code)
        raise SystemExit(1)
print('EVENT_NATIVE_SESSION_CONTINUITY_OK cases=' + str(len(cases)) + ' fixture_only=1')

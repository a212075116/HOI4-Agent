"""Exercise the actual snapshot decoder at the event-only permission boundary."""
import importlib.util
from pathlib import Path
import sys

path = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / 'tools' / 'observe.py'
sys.path.insert(0, str(path.parent))
spec = importlib.util.spec_from_file_location('tested_observe', path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

def decode(flags, paused=1):
    wire = module.WIRE.pack(0x314F4148, 3, module.WIRE.size, 77, 123, 1, 1000, 456,
        flags, 0, 0, 1, 1940, 7, 4, 2, 1, 0, 0, 1, paused, 0, 1)
    return module.decode(wire, 77, 123, 1000)

base = 1 | 2 | 4 | 8 | 16 | 32 | 128 | 2097152
pending = decode(base)
if (pending['capabilities']['events']['choose_available'] is not True or
    pending['capabilities']['actions']['available'] is not False or
    pending['capabilities']['actions']['reason'] != 'EVENT_CHOICE_ONLY' or
    pending['capabilities']['actions']['allowed'] != ['events.choose']):
    print('EVENT_ONLY_CAPABILITY_UNAVAILABLE fixture_only=1')
    raise SystemExit(1)
assert not decode(base, paused=0)['capabilities']['events']['choose_available']
assert not decode(base & ~128)['capabilities']['events']['choose_available']
assert not decode(base & ~2097152)['capabilities']['events']['choose_available']
assert decode(base | 64)['capabilities']['events']['choose_available']
multiplayer_wire = module.WIRE.pack(0x314F4148, 3, module.WIRE.size, 77, 123, 1, 1000, 456,
    4, 3, 0, -1, 0, 0, 0, 0, 0, 4, 0, 0, 0, 1, 1)
multiplayer = module.decode(multiplayer_wire, 77, 123, 1000)
assert multiplayer['mode'] == 'multiplayer'
assert not multiplayer['capabilities']['events']['choose_available']
assert 'events.choose' not in multiplayer['capabilities']['actions']['allowed']
print('EVENT_ONLY_CAPABILITY_OK cases=6 fixture_only=1')

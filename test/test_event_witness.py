"""Check the native witnesses against the independently live-tested event broker."""
import json
from pathlib import Path
import re

root = Path(__file__).resolve().parents[1]
broker = (root / 'tools/version_event_broker.js').read_text(encoding='utf8')
checks = json.loads(broker.split('const checks=', 1)[1].split(';', 1)[0])
header = (root / 'src/plugin/adapter/event_new_witness.h').read_text(encoding='ascii')
rows = re.findall(r'\{(0x[0-9a-f]+),\s*\{([^}]+)\}\},\s*//\s*(\w+)', header)
assert len(rows) == len(checks) == 7
for address, byte_values, name in rows:
    expected = checks[name]
    actual = bytes(int(value.strip(), 0) for value in byte_values.split(','))
    assert int(address, 0) == expected['rva']
    assert len(actual) == 32 and actual.hex() == expected['bytes']
print('EVENT_NATIVE_WITNESSES_MATCH count=7 fixture_only=1')

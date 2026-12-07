"""Check the broker's real JSON print expression under a Windows GBK stream."""
import ast
import json
import os
from pathlib import Path
import subprocess
import sys

source = Path(sys.argv[1]).resolve() if len(sys.argv)>1 else Path(__file__).resolve().parents[1]/'tools'/'version_event_broker.py'
tree = ast.parse(source.read_text(encoding='utf-8'), filename=str(source))
matches = []
for call in ast.walk(tree):
    if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name) or call.func.id != 'print' or not call.args:
        continue
    dumped = call.args[0]
    if (isinstance(dumped, ast.Call) and isinstance(dumped.func, ast.Attribute) and isinstance(dumped.func.value, ast.Name)
            and dumped.func.value.id == 'json' and dumped.func.attr == 'dumps' and dumped.args
            and isinstance(dumped.args[0], ast.Name) and dumped.args[0].id == 'result'):
        matches.append(call)
if len(matches) != 1:
    raise SystemExit('BROKER_RESULT_PRINT_NOT_UNIQUE')
# Use characters not representable in GBK or CP1252; the encoded stream must be ASCII-safe JSON.
expected = {'kind':'result','text':'G\u00f6ring F\u00fchrer \U0001f3ae'}
child = 'import json; result=' + repr(expected) + '; ' + ast.unparse(matches[0])
env = dict(os.environ, PYTHONIOENCODING='gbk')
r = subprocess.run([sys.executable, '-c', child], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
if r.returncode != 0:
    print('BROKER_UNICODE_GBK FAIL exit='+str(r.returncode)+' stderr='+r.stderr.decode('ascii',errors='replace').splitlines()[-1])
    raise SystemExit(1)
try:
    decoded = json.loads(r.stdout.decode('ascii'))
except (UnicodeError, ValueError) as e:
    print('BROKER_UNICODE_GBK FAIL invalid_ascii_json='+str(e));raise SystemExit(1)
if decoded != expected:
    print('BROKER_UNICODE_GBK FAIL roundtrip');raise SystemExit(1)
print('BROKER_UNICODE_GBK PASS roundtrip_ascii_json')

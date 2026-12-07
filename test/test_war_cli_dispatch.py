"""Regression test for the CLI-to-action argument boundary; no game is contacted."""
import ast
import contextlib
import io
import json
from pathlib import Path
import runpy
import sys

SOURCE = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / 'tools' / 'act.py'
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
sys.path.insert(0, str(SOURCE.parent))

def invoke(operation, *arguments):
    namespace = runpy.run_path(str(SOURCE), run_name='cli_dispatch_fixture')
    tree = ast.parse(SOURCE.read_text(encoding='utf-8'), filename=str(SOURCE))
    branches = [node for node in tree.body if isinstance(node, ast.If) and
                isinstance(node.test, ast.Compare) and
                isinstance(node.test.left, ast.Name) and node.test.left.id == '__name__']
    if len(branches) != 1:
        raise AssertionError('MAIN_BRANCH_UNAVAILABLE')
    def stub(host, pid, op, parameter=0, **kwargs):
        return {'status': 'completed', 'code': 'OK', 'operation': op,
                'parameter': parameter, 'technology': kwargs.get('technology')}
    namespace['act'] = stub
    previous = sys.argv
    output = io.StringIO()
    sys.argv = [str(SOURCE), operation, '--host', 'FIXTURE_HOST', '--pid', '42', *arguments]
    try:
        with contextlib.redirect_stdout(output):
            try:
                exec(compile(ast.fix_missing_locations(ast.Module(body=branches[0].body, type_ignores=[])), str(SOURCE), 'exec'), namespace)
            except SystemExit as error:
                code = error.code
    finally:
        sys.argv = previous
    return code, json.loads(output.getvalue())

cases = [
    ('options_target', 'diplomacy.justification_options', ['--target','6'], 0, {'parameter':6, 'technology':0}),
    ('justify_state', 'diplomacy.justify_state', ['--target','6','--province','8'], 0, {'parameter':6, 'technology':8}),
    ('options_missing_target', 'diplomacy.justification_options', [], 1, {'code':'WAR_JUSTIFICATION_TARGET_REQUIRED'}),
    ('justify_missing_state', 'diplomacy.justify_state', ['--target','6'], 1, {'code':'WAR_JUSTIFICATION_STATE_REQUIRED'}),
    ('declaration_unchanged', 'diplomacy.declaration_options', ['--target','6'], 0, {'parameter':6, 'technology':0}),
]
failed = 0
for name, operation, arguments, expected_code, expected_fields in cases:
    code, result = invoke(operation, *arguments)
    ok = code == expected_code and all(result.get(k) == v for k, v in expected_fields.items())
    if not ok:
        failed += 1
        print('FAIL ' + name + ' ' + json.dumps({'exit':code, 'result':result}, sort_keys=True))
    else:
        print('PASS ' + name)
print('CLI_DISPATCH_FIXTURE ' + ('FAIL' if failed else 'PASS') + ' failed=' + str(failed) + ' cases=' + str(len(cases)))
raise SystemExit(1 if failed else 0)

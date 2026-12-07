"""The worktree may share only the same repository's private test hosts."""
import importlib.util
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

source = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / 'tools/private_host_scope.py'
if not source.is_file():
    print('WORKTREE_PRIVATE_HOST_SCOPE_UNAVAILABLE fixture_only=1')
    raise SystemExit(1)
spec = importlib.util.spec_from_file_location('private_host_scope_fixture', source)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
with tempfile.TemporaryDirectory() as temporary:
    main = Path(temporary).resolve() / 'main'
    (main / '.git/worktrees/bridge').mkdir(parents=True)
    (main / '.git/worktrees/bridge/commondir').write_text('../..', encoding='utf8')
    (main / 'tools').mkdir()
    (main / 'tools/act.py').write_text('', encoding='utf8')
    (main / 'bridge_project.json').write_text('{}', encoding='utf8')
    nested = main / 'test/reports/integration/worktree'
    nested.mkdir(parents=True)
    (nested / '.git').write_text('gitdir: ' + str(main / '.git/worktrees/bridge'), encoding='utf8')
    shared = main / 'test/reports/existing-host'
    shared.mkdir(parents=True)
    (shared / 'hoi4.exe').write_bytes(b'fixture')
    local = nested / 'test/reports/local-host'
    local.mkdir(parents=True)
    (local / 'hoi4.exe').write_bytes(b'fixture')
    outside = main / 'outside-host'
    outside.mkdir()
    (outside / 'hoi4.exe').write_bytes(b'fixture')
    assert module.private_host_allowed(shared, nested)
    assert module.private_host_allowed(local, nested)
    assert not module.private_host_allowed(outside, nested)
    assert not module.private_host_allowed(main / 'test/reports/no-exe', nested)
    original_symlink = Path.is_symlink
    with patch.object(Path, 'is_symlink', lambda path: path == main / 'test' or original_symlink(path)):
        assert not module.private_host_allowed(shared, nested)
    cases = 7
    if hasattr(Path, 'is_junction'):
        original_junction = Path.is_junction
        with patch.object(Path, 'is_junction', lambda path: path == main / 'test' or original_junction(path)):
            assert not module.private_host_allowed(shared, nested)
        cases += 1
    foreign = main / '.git/foreign'
    foreign.mkdir()
    (nested / '.git').write_text('gitdir: ' + str(foreign), encoding='utf8')
    assert not module.private_host_allowed(shared, nested)
    assert module.private_host_allowed(local, nested)
print('WORKTREE_PRIVATE_HOST_SCOPE_OK cases=' + str(cases) + ' fixture_only=1')

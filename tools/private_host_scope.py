"""Resolve private test hosts shared by nested worktrees of the same Git repository."""
from pathlib import Path


def _common_git_dir(project):
    marker = project / '.git'
    try:
        if marker.is_dir():
            return marker.resolve()
        if not marker.is_file():
            return None
        line = marker.read_text(encoding='utf8').strip()
        if not line.startswith('gitdir: '):
            return None
        gitdir = Path(line[8:].strip())
        if not gitdir.is_absolute():
            gitdir = project / gitdir
        gitdir = gitdir.resolve()
        common = gitdir / 'commondir'
        return (gitdir / common.read_text(encoding='utf8').strip()).resolve() if common.is_file() else gitdir
    except (OSError, UnicodeError, ValueError):
        return None


def _reports_root(project):
    test = project / 'test'
    reports = test / 'reports'
    for path in (test, reports):
        if path.is_symlink() or (hasattr(path, 'is_junction') and path.is_junction()):
            return None
    resolved = reports.resolve()
    return resolved if resolved.is_relative_to(project) else None


def private_report_roots(project):
    project = Path(project).resolve()
    local = _reports_root(project)
    roots = [local] if local is not None else []
    common = _common_git_dir(project)
    if common is None:
        return tuple(roots)
    for parent in project.parents:
        reports = _reports_root(parent)
        if (reports is not None and project.is_relative_to(reports) and (parent / 'bridge_project.json').is_file() and
                (parent / 'tools/act.py').is_file() and _common_git_dir(parent) == common):
            roots.append(reports)
    return tuple(dict.fromkeys(roots))


def _bridge_cfg_binds_host(game_dir: Path, project: Path, host: Path) -> bool:
    cfg_path = game_dir / 'hoi4mcpagent' / 'bridge.cfg'
    if not cfg_path.is_file():
        return False
    vals: dict[str, str] = {}
    try:
        for line in cfg_path.read_text(encoding='utf-8', errors='ignore').splitlines():
            s = line.strip()
            if not s or s.startswith('#') or '=' not in s:
                continue
            k, v = s.split('=', 1)
            vals[k.strip().lower()] = v.strip()
        if vals.get('enabled') != '1':
            return False
        ar = vals.get('action_root', '')
        sd = vals.get('session_dir', '')
        if not ar or not sd:
            return False
        return Path(ar).resolve() == project and Path(sd).resolve() == host
    except (OSError, ValueError):
        return False


def private_host_allowed(host, project):
    host = Path(host).resolve()
    project = Path(project).resolve()
    if not any(host.is_relative_to(root) for root in private_report_roots(project)):
        return False
    executable = host / 'hoi4.exe'
    if executable.is_file() and executable.resolve().parent == host:
        return True
    real_marker = host / 'real_host.json'
    if real_marker.is_file() and (host / 'reports').is_dir() and (host / 'userdir.txt').is_file():
        try:
            import json
            meta = json.loads(real_marker.read_text(encoding='utf-8'))
            real_exe = Path(meta.get('exe', '')).resolve()
            if not real_exe.is_file() or real_exe.name.lower() != 'hoi4.exe':
                return False
            expected_exe = (project.parent / 'hoi4.exe').resolve()
            if real_exe == expected_exe:
                return True
            return _bridge_cfg_binds_host(real_exe.parent, project, host)
        except (OSError, ValueError, TypeError):
            return False
    return False

"""Safe backup, deployment, status check, and one-click restore for real HOI4 root."""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import shutil
import time

ROOT = Path(__file__).resolve().parents[1]

PROTECTED_FILES = (
    "winmm.dll",
    "winhttp.dll",
    "PDXSDK.dll",
    "steam_api64.dll",
    "launcher-settings.json",
    "tbb.dll",
    "tbb_real.dll",
)

MANAGED_ROOT_FILES = (
    "version.dll",
    "version_real.dll",
    "hoi4mcpagent.dll",
)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _running_hoi4_at_root(game_dir: Path) -> list[int]:
    """Return PIDs of running hoi4.exe processes whose image sits inside game_dir."""
    target_exe = (game_dir / "hoi4.exe").resolve()
    if os.name != "nt" or not target_exe.is_file():
        return []
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    arr = (wintypes.DWORD * 4096)()
    needed = wintypes.DWORD()
    if not psapi.EnumProcesses(ctypes.byref(arr), ctypes.sizeof(arr), ctypes.byref(needed)):
        return []
    count = needed.value // ctypes.sizeof(wintypes.DWORD)
    found: list[int] = []
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes = (
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    )
    kernel.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    for idx in range(count):
        pid = int(arr[idx])
        if pid <= 0:
            continue
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            continue
        try:
            buf = ctypes.create_unicode_buffer(4096)
            size = wintypes.DWORD(4096)
            if kernel.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                try:
                    if Path(buf.value).resolve() == target_exe:
                        found.append(pid)
                except OSError:
                    pass
        finally:
            kernel.CloseHandle(handle)
    return found


def _protected_snapshot(game_dir: Path) -> dict[str, dict]:
    out: dict[str, dict] = {}
    extra = [x.strip() for x in os.environ.get("HOI4_EXTRA_PROTECTED_FILES", "").split(",") if x.strip()]
    for name in dict.fromkeys((*PROTECTED_FILES, *extra)):
        p = game_dir / name
        if p.is_file():
            out[name] = {"present": True, "size": p.stat().st_size, "sha256": _sha256(p)}
        else:
            out[name] = {"present": False}
    return out


def _windows_documents_dir() -> Path:
    if os.name == "nt":
        try:
            buf = ctypes.create_unicode_buffer(4096)
            # CSIDL_PERSONAL = 5 (Documents folder)
            hr = ctypes.windll.shell32.SHGetFolderPathW(0, 5, 0, 0, buf)
            if hr == 0 and buf.value:
                return Path(buf.value)
        except Exception:
            pass
    return Path.home() / "Documents"


def resolve_real_userdir(game_dir: Path, repo_root: Path = ROOT) -> Path:
    docs = _windows_documents_dir()
    candidate = docs / "Paradox Interactive" / "Hearts of Iron IV"
    launcher = game_dir / "launcher-settings.json"
    if launcher.is_file():
        try:
            settings = json.loads(launcher.read_text(encoding="utf-8"))
            raw_gdp = settings.get("gameDataPath") if isinstance(settings, dict) else None
            if isinstance(raw_gdp, str) and raw_gdp.strip():
                expanded = raw_gdp.strip().replace("%USER_DOCUMENTS%", str(docs))
                expanded = os.path.expandvars(expanded)
                candidate = Path(expanded).expanduser()
        except Exception:
            pass
    if candidate.is_dir():
        return candidate.resolve()
    fallback = (repo_root / "test" / "reports" / "real_host" / "fallback_userdir").resolve()
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback


def _real_host_dir(repo_root: Path = ROOT) -> Path:
    return (repo_root.resolve() / "test" / "reports" / "real_host").resolve()


def _bridge_cfg_content(game_dir: Path, repo_root: Path = ROOT, userdir: Path | None = None) -> str:
    repo = repo_root.resolve()
    real_host = _real_host_dir(repo)
    resolved_user = userdir.resolve() if userdir is not None else resolve_real_userdir(game_dir, repo)
    return (
        "enabled=1\n"
        f"action_root={repo}\n"
        f"session_dir={real_host}\n"
        f"userdir={resolved_user}\n"
    )


def ensure_real_host_dir(game_dir: Path, repo_root: Path = ROOT) -> dict:
    game_dir = game_dir.resolve()
    repo_root = repo_root.resolve()
    real_host = _real_host_dir(repo_root)
    reports_dir = real_host / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    userdir = resolve_real_userdir(game_dir, repo_root)
    (real_host / "userdir.txt").write_text(str(userdir) + "\n", encoding="utf-8")
    meta = {
        "exe": str((game_dir / "hoi4.exe").resolve()),
        "mode": "real_game",
        "userdir": str(userdir),
    }
    (real_host / "real_host.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return {
        "real_host_dir": real_host,
        "reports_dir": reports_dir,
        "userdir": userdir,
    }


def _collect_managed_relpaths(game_dir: Path, repo_root: Path) -> list[str]:
    rels = list(MANAGED_ROOT_FILES)
    rels.append("hoi4mcpagent/bridge.cfg")
    binding_names: set[str] = set()
    game_bindings = game_dir / "hoi4mcpagent" / "bindings"
    if game_bindings.is_dir():
        for p in game_bindings.iterdir():
            if p.is_file():
                binding_names.add(p.name)
    repo_bindings = repo_root / "bindings"
    if repo_bindings.is_dir():
        for p in repo_bindings.iterdir():
            if p.is_file():
                binding_names.add(p.name)
    for name in sorted(binding_names):
        rels.append(f"hoi4mcpagent/bindings/{name}")
    return rels


def ensure_baseline_backup(game_dir: Path, backup_dir: Path, repo_root: Path = ROOT) -> dict:
    """Capture a one-time pristine backup of managed files if no baseline manifest exists."""
    manifest_path = backup_dir / "manifest.json"
    if manifest_path.is_file():
        return json.loads(manifest_path.read_text(encoding="utf-8"))

    files_root = backup_dir / "files"
    files_root.mkdir(parents=True, exist_ok=True)
    entries: dict[str, dict] = {}
    for rel in _collect_managed_relpaths(game_dir, repo_root):
        src = game_dir / rel
        if src.is_file():
            dst = files_root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            entries[rel] = {
                "existed": True,
                "size": src.stat().st_size,
                "sha256": _sha256(src),
            }
        else:
            entries[rel] = {"existed": False}

    manifest = {
        "schema_version": 1,
        "created_at_unix": round(time.time(), 3),
        "game_dir": str(game_dir),
        "protected_baseline": _protected_snapshot(game_dir),
        "files": entries,
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def _bridge_cfg_matches(game_dir: Path, repo_root: Path) -> bool:
    cfg_path = game_dir / "hoi4mcpagent" / "bridge.cfg"
    if not cfg_path.is_file():
        return False
    vals: dict[str, str] = {}
    for line in cfg_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        vals[k.strip().lower()] = v.strip()
    ar = vals.get("action_root", "")
    sd = vals.get("session_dir", "")
    ud = vals.get("userdir", "")
    if vals.get("enabled") != "1" or not ar or not sd or not ud:
        return False
    try:
        return (
            Path(ar).resolve() == repo_root.resolve()
            and Path(sd).resolve() == _real_host_dir(repo_root)
        )
    except OSError:
        return False


def get_status(game_dir: Path, backup_dir: Path, repo_root: Path = ROOT) -> dict:
    game_dir = game_dir.resolve()
    backup_dir = backup_dir.resolve()
    repo_root = repo_root.resolve()
    rel_dir = repo_root / "build" / "Release"
    manifest_path = backup_dir / "manifest.json"
    active_path = backup_dir / "active_deployment.json"
    baseline = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else None

    release_hashes = {
        name: _sha256(rel_dir / name)
        for name in ("version.dll", "hoi4mcpagent.dll")
        if (rel_dir / name).is_file()
    }
    game_hashes = {
        name: _sha256(game_dir / name)
        for name in MANAGED_ROOT_FILES
        if (game_dir / name).is_file()
    }
    repo_bindings_dir = repo_root / "bindings"
    game_bindings_dir = game_dir / "hoi4mcpagent" / "bindings"
    bindings_match = repo_bindings_dir.is_dir() and all(
        (game_bindings_dir / p.name).is_file() and _sha256(game_bindings_dir / p.name) == _sha256(p)
        for p in repo_bindings_dir.iterdir()
        if p.is_file()
    )
    cfg_path = game_dir / "hoi4mcpagent" / "bridge.cfg"
    cfg_valid = _bridge_cfg_matches(game_dir, repo_root)
    real_host = _real_host_dir(repo_root)
    real_host_ready = (
        (real_host / "real_host.json").is_file()
        and (real_host / "reports").is_dir()
        and (real_host / "userdir.txt").is_file()
    )
    deployed_matches_release = (
        len(release_hashes) == 2
        and all(game_hashes.get(k) == v for k, v in release_hashes.items())
        and (game_dir / "version_real.dll").is_file()
        and bindings_match
        and cfg_valid
        and real_host_ready
    )
    return {
        "ok": True,
        "game_dir": str(game_dir),
        "hoi4_exe_present": (game_dir / "hoi4.exe").is_file(),
        "running_real_hoi4_pids": _running_hoi4_at_root(game_dir),
        "backup_ready": manifest_path.is_file(),
        "backup_manifest": str(manifest_path) if manifest_path.is_file() else None,
        "active_deployment_recorded": active_path.is_file(),
        "bridge_cfg_present": cfg_path.is_file(),
        "bridge_cfg_valid": cfg_valid,
        "real_host_dir": str(real_host),
        "real_host_ready": real_host_ready,
        "deployed_matches_release": deployed_matches_release,
        "release_hashes": release_hashes,
        "game_hashes": game_hashes,
        "protected_files": _protected_snapshot(game_dir),
        "baseline_file_count": len((baseline or {}).get("files") or {}),
    }


def deploy_to_real_game(game_dir: Path, backup_dir: Path, repo_root: Path = ROOT) -> dict:
    game_dir = game_dir.resolve()
    backup_dir = backup_dir.resolve()
    repo_root = repo_root.resolve()
    if not (game_dir / "hoi4.exe").is_file():
        raise ValueError(f"HOI4_EXE_NOT_FOUND:{game_dir} (pass --game \"<HOI4_INSTALL_DIR>\" or set HOI4_GAME_DIR)")
    running = _running_hoi4_at_root(game_dir)
    if running:
        raise RuntimeError(f"REAL_HOI4_CURRENTLY_RUNNING:{running}")

    rel_dir = repo_root / "build" / "Release"
    for req in ("version.dll", "hoi4mcpagent.dll"):
        if not (rel_dir / req).is_file():
            raise FileNotFoundError(f"MISSING_RELEASE_ARTIFACT:{rel_dir / req}")

    protected_before = _protected_snapshot(game_dir)
    manifest = ensure_baseline_backup(game_dir, backup_dir, repo_root)

    # Ensure newly introduced binding files are also recorded in baseline as existed=False if absent
    manifest_changed = False
    for rel in _collect_managed_relpaths(game_dir, repo_root):
        if rel not in manifest["files"]:
            src = game_dir / rel
            if src.is_file():
                dst = backup_dir / "files" / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
                manifest["files"][rel] = {
                    "existed": True,
                    "size": src.stat().st_size,
                    "sha256": _sha256(src),
                }
            else:
                manifest["files"][rel] = {"existed": False}
            manifest_changed = True
    if manifest_changed:
        (backup_dir / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    sys_version = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "version.dll"
    if not (game_dir / "version_real.dll").is_file():
        if not sys_version.is_file():
            raise FileNotFoundError(f"SYSTEM_VERSION_DLL_NOT_FOUND:{sys_version}")
        shutil.copy2(sys_version, game_dir / "version_real.dll")

    shutil.copy2(rel_dir / "version.dll", game_dir / "version.dll")
    shutil.copy2(rel_dir / "hoi4mcpagent.dll", game_dir / "hoi4mcpagent.dll")

    target_bindings = game_dir / "hoi4mcpagent" / "bindings"
    target_bindings.mkdir(parents=True, exist_ok=True)
    copied_bindings = []
    for p in sorted((repo_root / "bindings").iterdir()):
        if p.is_file():
            shutil.copy2(p, target_bindings / p.name)
            copied_bindings.append(p.name)

    real_info = ensure_real_host_dir(game_dir, repo_root)
    cfg_path = game_dir / "hoi4mcpagent" / "bridge.cfg"
    cfg_path.write_text(
        _bridge_cfg_content(game_dir, repo_root, userdir=real_info["userdir"]),
        encoding="utf-8",
    )

    protected_after = _protected_snapshot(game_dir)
    if protected_before != protected_after:
        raise RuntimeError("PROTECTED_FILES_UNEXPECTEDLY_CHANGED")

    active_info = {
        "deployed_at_unix": round(time.time(), 3),
        "game_dir": str(game_dir),
        "version_dll_sha256": _sha256(game_dir / "version.dll"),
        "version_real_dll_sha256": _sha256(game_dir / "version_real.dll"),
        "hoi4mcpagent_dll_sha256": _sha256(game_dir / "hoi4mcpagent.dll"),
        "copied_bindings": copied_bindings,
        "bridge_cfg": str(cfg_path),
        "real_host_dir": str(real_info["real_host_dir"]),
        "real_userdir": str(real_info["userdir"]),
    }
    (backup_dir / "active_deployment.json").write_text(
        json.dumps(active_info, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    status = get_status(game_dir, backup_dir, repo_root)
    status["action"] = "deploy"
    return status


def restore_real_game(game_dir: Path, backup_dir: Path, repo_root: Path = ROOT) -> dict:
    game_dir = game_dir.resolve()
    backup_dir = backup_dir.resolve()
    repo_root = repo_root.resolve()
    running = _running_hoi4_at_root(game_dir)
    if running:
        raise RuntimeError(f"REAL_HOI4_CURRENTLY_RUNNING:{running}")

    manifest_path = backup_dir / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"BACKUP_MANIFEST_NOT_FOUND:{manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    protected_before = _protected_snapshot(game_dir)

    restored = []
    removed = []
    for rel, meta in (manifest.get("files") or {}).items():
        dst = game_dir / rel
        if meta.get("existed") is True:
            src = backup_dir / "files" / rel
            if not src.is_file():
                raise FileNotFoundError(f"BACKUP_FILE_MISSING:{src}")
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            if _sha256(dst) != meta.get("sha256"):
                raise RuntimeError(f"RESTORE_HASH_MISMATCH:{rel}")
            restored.append(rel)
        else:
            if dst.is_file():
                dst.unlink()
                removed.append(rel)

    for empty_dir in (game_dir / "hoi4mcpagent" / "bindings", game_dir / "hoi4mcpagent"):
        if empty_dir.is_dir() and not any(empty_dir.iterdir()):
            empty_dir.rmdir()

    active_path = backup_dir / "active_deployment.json"
    if active_path.is_file():
        active_path.unlink()

    protected_after = _protected_snapshot(game_dir)
    if protected_before != protected_after:
        raise RuntimeError("PROTECTED_FILES_UNEXPECTEDLY_CHANGED_DURING_RESTORE")

    status = get_status(game_dir, backup_dir, repo_root)
    status["action"] = "restore"
    status["restored_files"] = restored
    status["removed_files"] = removed
    return status


def _default_game_dir(repo_root: Path = ROOT) -> Path:
    env_dir = os.environ.get("HOI4_GAME_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    return repo_root.parent


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Safely deploy or restore HOI4-Agent-Bridge DLLs in the real HOI4 folder"
    )
    parser.add_argument(
        "--game",
        type=Path,
        default=_default_game_dir(),
        help="Real HOI4 installation directory (default: $HOI4_GAME_DIR or repo parent directory)",
    )
    parser.add_argument(
        "--backup-dir",
        type=Path,
        default=ROOT / "build" / "real_game_backup",
        help="Directory holding the pristine baseline backup",
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--status", action="store_true", help="Inspect current deployment and backup state")
    mode.add_argument("--deploy", action="store_true", help="Backup (if needed) and deploy Release DLLs + bindings")
    mode.add_argument("--restore", action="store_true", help="One-click restore original real-game files from backup")
    args = parser.parse_args(argv)

    if args.status:
        res = get_status(args.game, args.backup_dir)
    elif args.deploy:
        res = deploy_to_real_game(args.game, args.backup_dir)
    else:
        res = restore_real_game(args.game, args.backup_dir)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

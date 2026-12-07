import ctypes
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
from prepare_test_host import stage_host
from private_game_process import HiddenGame, launch_private_game
from observe import observe
from act import act
from research_observation import active_research_blocked_ids, is_research_candidate_eligible

GAME_DIR = ROOT.parent
REPORT_ROOT = ROOT / "test" / "reports"
BUILD_DIR = ROOT / "build" / "Release"


def fresh_report_root():
    import tempfile
    REPORT_ROOT.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix="agent_startup_", dir=REPORT_ROOT))


def copy_private_host(destination, userdir, *, nosound=False):
    return stage_host(destination, userdir, GAME_DIR, root=ROOT, reports_root=REPORT_ROOT,
                      build_dir=BUILD_DIR, carrier_build=True, nosound=nosound)


def time_operation(snapshot):
    allowed = snapshot["capabilities"]["actions"]["allowed"]
    for name in ("time.wait", "time.advance"):
        if name in allowed:
            return name
    raise ValueError("TIME_CONTROL_UNAVAILABLE")


def prepare_wait_prerequisites(host, pid, snapshot):
    """Fill idle research slots and pick an initial focus so time.wait(flags&7==7) can advance."""
    current = snapshot
    prep_actions = []

    if current.get("capabilities", {}).get("research", {}).get("start_available"):
        res_obs = act(host, pid, "research.observe", snapshot=current)
        research = res_obs.get("research") or {}
        _, blocked_ids, xor_map = active_research_blocked_ids(research)
        candidates = research.get("candidates") or []
        idle_slots = [
            s.get("slot")
            for s in (research.get("slots") or [])
            if isinstance(s, dict) and s.get("technology_id", 0) == 0 and isinstance(s.get("slot"), int)
        ]
        for slot in idle_slots:
            choice = next(
                (c for c in candidates if is_research_candidate_eligible(c, blocked_ids, require_native_flag=True)),
                None,
            )
            if choice is None:
                break
            tech_id = choice["id"]
            started = act(host, pid, "research.start", slot, technology=tech_id, snapshot=current)
            prep_actions.append({"operation": "research.start", "slot": slot, "technology": tech_id, "code": started.get("code")})
            if started.get("code") != "OK":
                raise ValueError(f"PREP_RESEARCH_START_FAILED:{started.get('code')}")
            blocked_ids.add(tech_id)
            blocked_ids.update(xor_map.get(tech_id, ()))
            current = observe(pid)

    if current.get("capabilities", {}).get("focus", {}).get("select_available"):
        foc_obs = act(host, pid, "focus.observe", snapshot=current)
        focus = foc_obs.get("focus") or {}
        if focus.get("current") is None:
            choice = next(
                (
                    c for c in (focus.get("candidates") or [])
                    if isinstance(c, dict) and c.get("selectable_now") is True and isinstance(c.get("focus"), int)
                ),
                None,
            )
            if choice is not None:
                focus_id = choice["focus"]
                selected = act(host, pid, "focus.select", focus_id, snapshot=current)
                prep_actions.append({"operation": "focus.select", "focus": focus_id, "code": selected.get("code")})
                if selected.get("code") != "OK":
                    raise ValueError(f"PREP_FOCUS_SELECT_FAILED:{selected.get('code')}")
                current = observe(pid)

    return current, prep_actions


def close_window(pid):
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    enum_windows = user32.EnumWindows
    enum_windows.argtypes = [ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p), ctypes.c_void_p]
    enum_windows.restype = ctypes.c_bool
    get_pid = user32.GetWindowThreadProcessId
    get_pid.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    post = user32.PostMessageW
    post.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
    callback_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    found = []

    @callback_type
    def callback(hwnd, _):
        owner = ctypes.c_ulong()
        get_pid(hwnd, ctypes.byref(owner))
        if owner.value == pid:
            found.append(hwnd)
            post(hwnd, 0x0010, 0, 0)
        return True

    enum_windows(callback, 0)
    return bool(found)


def main(args):
    report = fresh_report_root()
    host = report / "host"
    userdir = report / "userdata"
    copy_private_host(host, userdir, nosound=args.nosound)
    command = [
        str(host / "hoi4.exe"),
        "-gdpr-compliant",
        "-nolauncher",
        "-start_tag=" + args.tag,
        "-no-plugin-console",
    ]
    environment = os.environ.copy()
    environment.update(
        {
            "HOI4_AGENT_BRIDGE_READONLY": "1",
            "HOI4_AGENT_BRIDGE_ACTION_ROOT": str(ROOT),
            "HOI4_AGENT_BRIDGE_DIAGNOSTIC_ROOT": str(report),
            "SteamAppId": "394360",
            "SteamGameId": "394360",
        }
    )
    started = time.monotonic()
    process = launch_private_game(command, host, environment, hidden_desktop=args.hidden_desktop, nosound=args.nosound)
    result = {
        "scope": "agent_owned_private_startup",
        "pid": process.pid,
        "host": str(host),
        "userdir": str(userdir),
        "command": command + (["-nosound"] if args.nosound else []),
        "desktop": getattr(process, "desktop_name", None),
        "identity": "agent_process_owned",
        "observations": [],
        "errors": [],
    }
    try:
        ready_snapshot = None
        last_revision = None
        while time.monotonic() - started < 120:
            if process.poll() is not None:
                result["exit_before_observation"] = process.returncode
                break
            try:
                snapshot = observe(process.pid)
                if snapshot.get("state_revision") != last_revision:
                    result["observations"].append(snapshot)
                    last_revision = snapshot.get("state_revision")
                if snapshot.get("capabilities", {}).get("actions", {}).get("available"):
                    ready_snapshot = snapshot
                    result["first_action_ready_elapsed_seconds"] = time.monotonic() - started
                    result["accepted"] = True
                    break
            except (OSError, ValueError) as error:
                result["last_observation_error"] = str(error)
            time.sleep(0.5)
        else:
            result["timeout"] = True

        if ready_snapshot is not None and args.advance_hours:
            try:
                op = time_operation(ready_snapshot)
                action_snapshot = ready_snapshot
                if op == "time.wait":
                    action_snapshot, prep_actions = prepare_wait_prerequisites(str(host), process.pid, ready_snapshot)
                    result["prep_actions"] = prep_actions
                result["action"] = act(str(host), process.pid, op, hours=args.advance_hours, snapshot=action_snapshot)
                after = observe(process.pid)
                result["post_action_snapshot"] = after
                elapsed = after["state"]["date"]["raw"] - action_snapshot["state"]["date"]["raw"]
                result["accepted"] = (result["action"]["code"] == "OK" and after["time"]["paused"]
                                      and elapsed == args.advance_hours)
            except (OSError, ValueError, TimeoutError) as error:
                result["action_error"] = str(error)
                result["accepted"] = False
    except BaseException as exc:
        result["fatal_error"] = f"{type(exc).__name__}: {exc}"
        result["accepted"] = False
        raise
    finally:
        try:
            result["alive_before_close"] = process.poll() is None
            if args.leave_running and result.get("accepted"):
                result["left_running"] = result["alive_before_close"]
            elif result["alive_before_close"] and isinstance(process, HiddenGame):
                process.terminate()
                process.wait(timeout=10)
            elif result["alive_before_close"]:
                try:
                    result["close_window_sent"] = close_window(process.pid)
                except Exception:
                    result["close_window_sent"] = False
                try:
                    process.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    result["forced_termination"] = True
                    process.terminate()
                    process.wait(timeout=10)
        finally:
            result["exit"] = process.returncode
            result["elapsed_seconds"] = time.monotonic() - started
            (report / "startup-result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result.get("accepted") else 1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Agent-owned private HOI4 startup smoke test")
    parser.add_argument("--tag", default="CHI")
    parser.add_argument("--advance-hours", type=int, default=1)
    parser.add_argument("--leave-running", action="store_true")
    parser.add_argument("--hidden-desktop", action="store_true")
    parser.add_argument("--nosound", action="store_true")
    args = parser.parse_args()
    if not 0 <= args.advance_hours <= 24:
        raise SystemExit("ADVANCE_HOURS_OUT_OF_RANGE")
    main(args)

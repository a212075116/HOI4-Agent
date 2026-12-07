"""Run a private-host save/load smoke test; does not implement a player policy."""
import argparse
import hashlib
import json
import subprocess
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT = None
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "test/modules/agent_bridge"))
from observe import observe
from act import act
from player_session import PlayerSession
from read_live_reference import inspect
import agent_owned_startup as startup

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def write(ledger):
    (OUT / "live-result.json").write_text(json.dumps(ledger, ensure_ascii=False, indent=2), encoding="utf-8")

def decision(session, operation, parameter, secondary=0, **extra):
    snapshot = session.state["snapshot"]
    return {"turn": session.record["actions"] + 1, "decision": {
        "operation": operation, "parameter": parameter, "secondary": secondary,
        "world": snapshot["world"]["incarnation"], "action_revision": snapshot["action_revision"],
        "reason": "private integration test for native save and recovery", **extra}}

def main():
    ledger = {"scope": "agent-owned private host save/load integration; scripted test, not model play",
              "accepted": False, "errors": [], "steps": []}
    old = ROOT / "test/reports/20261025_campaign_load/userdata/save games/AT00000001.hoi4"
    backup = OUT / "old-stage-before.hoi4"
    if old.exists():
        backup.write_bytes(old.read_bytes())
        ledger["old_stage_before"] = {"path": str(old), "sha256": sha(old), "backup_sha256": sha(backup)}
    launcher = ROOT / "tools/agent_owned_startup.py"
    launch_out = OUT / "launcher-stdout.txt"
    launch_err = OUT / "launcher-stderr.txt"
    pid = None
    session = None
    host = None
    try:
        command = [sys.executable, str(launcher), "--tag", "CHI", "--advance-hours", "0", "--leave-running"]
        with launch_out.open("w", encoding="utf-8") as stdout, launch_err.open("w", encoding="utf-8") as stderr:
            run = subprocess.run(command, cwd=ROOT, stdout=stdout, stderr=stderr, timeout=180)
        ledger["launcher"] = {"command": command, "exit": run.returncode,
                              "stdout_path": str(launch_out), "stderr_path": str(launch_err)}
        if run.returncode:
            raise RuntimeError("LAUNCHER_FAILED")
        launch = json.loads(launch_out.read_text(encoding="utf-8"))
        pid = launch["pid"]
        host = Path(launch["host"]).resolve()
        userdir = Path(launch["userdir"]).resolve()
        ledger["pid"] = pid
        ledger["host"] = str(host)
        ledger["userdir"] = str(userdir)
        ledger["launch_session"] = launch["observations"][-1]["session"]
        assert host.is_relative_to(ROOT / "test/reports") and userdir.is_relative_to(ROOT / "test/reports")
        native_path = json.loads((host / "launcher-settings.json").read_text(encoding="utf-8"))["gameDataPath"]
        bridge_path = (host / "userdir.txt").read_text(encoding="ascii").strip()
        assert Path(native_path).resolve() == Path(bridge_path).resolve() == userdir
        reference = inspect(pid, host)
        loaded_paths = {str(Path(path).resolve()).casefold() for path in reference["modules"]}
        ledger["loaded_build_hashes"] = {}
        for name in ("version.dll", "hoi4mcpagent.dll"):
            assert str((host / name).resolve()).casefold() in loaded_paths
            assert sha(host / name) == sha(ROOT / "build/Release" / name)
            ledger["loaded_build_hashes"][name] = sha(host / name)
        session = PlayerSession(host, pid, OUT / "player-session", max_actions=8, max_hours=48,
                                max_seconds=600, allow_campaign_load=True)
        assert session.state["snapshot"]["session"] == ledger["launch_session"]
        choices = session.state["research"]["candidates"]
        tech = next(x for x in choices if x["name"] == "basic_machine_tools" and x["native_start_check_passed"])
        assert session.state["research"]["slots"][0]["technology_id"] == 0
        session.step(decision(session, "research.start", 0, tech["id"]))
        before_save = session.state["snapshot"]
        saved_research = session.state["research"]["slots"][0]
        session.step(decision(session, "campaign.save", 1))
        save = userdir / "save games/Bridge_1.hoi4"
        assert save.is_file() and save.stat().st_size > 0
        save_hash = sha(save)
        ledger["save"] = {"path": str(save), "bytes": save.stat().st_size, "sha256": save_hash,
                          "research_id": saved_research["technology_id"], "research_progress": saved_research["progress_raw"],
                          "before_raw": before_save["state"]["date"]["raw"], "world": before_save["world"]["incarnation"]}
        attention = {"research_idle": False, "focus_idle": False, "required_events": True, "units": []}
        session.step(decision(session, "time.wait", 24, attention=attention))
        after_advance = session.state["snapshot"]
        assert after_advance["state"]["date"]["raw"] == before_save["state"]["date"]["raw"] + 24
        ledger["advanced"] = {"raw": after_advance["state"]["date"]["raw"],
                              "research_progress": session.state["research"]["slots"][0]["progress_raw"]}
        session.step(decision(session, "campaign.load", 1))
        after_load = session.state["snapshot"]
        restored_research = session.state["research"]["slots"][0]
        assert after_load["session"] == before_save["session"]
        assert after_load["world"]["incarnation"] == before_save["world"]["incarnation"] + 1
        assert after_load["state"]["date"]["raw"] == before_save["state"]["date"]["raw"]
        assert after_load["time"]["paused"]
        assert restored_research["technology_id"] == saved_research["technology_id"]
        assert restored_research["progress_raw"] == saved_research["progress_raw"]
        assert sha(save) == save_hash
        ledger["restored"] = {"raw": after_load["state"]["date"]["raw"],
                              "world": after_load["world"]["incarnation"],
                              "research_id": restored_research["technology_id"],
                              "research_progress": restored_research["progress_raw"]}
        stale = act(host, pid, "time.pause", snapshot=before_save)
        ledger["stale_world_receipt"] = stale
        assert stale["status"] == "rejected" and stale["code"] == "WORLD_MISMATCH"
        assert observe(pid)["state"]["date"]["raw"] == before_save["state"]["date"]["raw"]
        session.step(decision(session, "time.wait", 2, attention=attention))
        continued = session.state["snapshot"]
        assert continued["state"]["date"]["raw"] == before_save["state"]["date"]["raw"] + 2
        assert continued["world"] == after_load["world"] and continued["time"]["paused"]
        assert sha(save) == save_hash
        ledger["continued"] = {"raw": continued["state"]["date"]["raw"], "world": continued["world"]["incarnation"]}
        if "old_stage_before" in ledger:
            assert old.is_file() and sha(old) == ledger["old_stage_before"]["sha256"]
            ledger["old_stage_unchanged"] = True
        ledger["accepted"] = True
    except BaseException as exc:
        ledger["errors"].append({"type": type(exc).__name__, "message": str(exc), "traceback": traceback.format_exc()})
    finally:
        if session is not None:
            try:
                ledger["session_finish"] = session.finish("INTEGRATION_TEST_FINISHED")
            except Exception as exc:
                ledger["accepted"] = False
                ledger["errors"].append({"type": type(exc).__name__, "message": str(exc), "phase": "session_finish"})
        if pid is not None and host is not None:
            try:
                live = observe(pid)
                if live["session"] == ledger["launch_session"]:
                    ledger["close_window_sent"] = startup.close_window(pid)
                    for _ in range(200):
                        try:
                            observe(pid)
                        except (OSError, ValueError) as exc:
                            if str(exc) == "PROCESS_UNAVAILABLE":
                                ledger["process_exited"] = True
                                break
                        time.sleep(.1)
                    else:
                        ledger["process_exited"] = False
                        ledger["accepted"] = False
                        ledger["errors"].append({"type": "RuntimeError", "message": "OWNED_PROCESS_DID_NOT_EXIT"})
            except (OSError, ValueError) as exc:
                ledger["close_check"] = str(exc)
        write(ledger)
    print(json.dumps({k: ledger.get(k) for k in ("accepted", "pid", "save", "advanced", "restored", "continued", "old_stage_unchanged", "process_exited", "errors")}, ensure_ascii=False))
    return 0 if ledger["accepted"] else 1

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="Fresh directory inside test/reports")
    args = parser.parse_args()
    OUT = args.output.resolve()
    reports = (ROOT / "test/reports").resolve()
    if OUT == reports or not OUT.is_relative_to(reports) or OUT.exists():
        raise SystemExit("FRESH_PRIVATE_OUTPUT_REQUIRED")
    OUT.mkdir(parents=True)
    raise SystemExit(main())

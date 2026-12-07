import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
from observe import observe
from host_process import close, pids
from read_live_reference import inspect

parser = argparse.ArgumentParser(description="Private native savecheck + twice load same test save; no visual or generic command endpoint")
parser.add_argument("--host", type=Path, required=True)
parser.add_argument("--report", type=Path, required=True)
parser.add_argument("--probe-resign", action="store_true", help="Additional exploratory test; requires observed native destruction, not assumed menu exit")
args = parser.parse_args()
host, report = args.host.resolve(), args.report.resolve()
if not host.is_relative_to(ROOT / "test/reports") or not report.is_relative_to(ROOT / "test/reports") or report.exists():
    raise SystemExit("FRESH_PRIVATE_REPORT_AND_HOST_REQUIRED")
user = Path((host / "userdir.txt").read_text(encoding="ascii").strip()).resolve()
if not user.is_relative_to(ROOT / "test/reports") or (host / "hoi4.exe").resolve().parent != host:
    raise SystemExit("PRIVATE_EXE_AND_USERDIR_REQUIRED")
if pids("hoi4.exe"):
    raise SystemExit("EXISTING_GAME_NOT_TOUCHED")
for name in ("Test_01.hoi4", "Test_02.hoi4"):
    if (user / "save games" / name).exists():
        raise SystemExit("EXISTING_TEST_SAVE_NOT_OVERWRITTEN")
report.mkdir(parents=True)
ledger = dict(host=str(host), userdir=str(user), samples=[], errors=[], stages=[], diagnostic_not_agent_api=True, visual_input=False, arbitrary_commands=False)
process = None
last = None

def flush():
    (report / "live.json").write_text(json.dumps(ledger, indent=2), encoding="utf-8")

def sample():
    global last
    if process.poll() is not None:
        raise RuntimeError("GAME_EXITED:" + str(process.returncode))
    try:
        result = observe(process.pid)
        if last is None or result["state_revision"] != last["state_revision"]:
            ledger["samples"].append(result)
            last = result
        return result
    except (ValueError, OSError) as error:
        text = str(error)
        if not ledger.get("observation_errors") or ledger["observation_errors"][-1] != text:
            ledger.setdefault("observation_errors", []).append(text)
        return None

def log():
    path = host / "hoi4mcpagent_function_log.log"
    return path.read_text(encoding="utf-8", errors="replace") if path.exists() else ""

def wait_ready(timeout):
    start = time.monotonic()
    while time.monotonic() - start < timeout:
        s = sample()
        if s and s["capabilities"]["player_country"]["available"] and s["mode"] == "singleplayer":
            return s
        time.sleep(0.05)
    raise RuntimeError("READY_TIMEOUT")

try:
    for name in ("version.dll", "hoi4mcpagent.dll"):
        shutil.copy2(ROOT / "build/Release" / name, host / name)
    command = [str(host / "hoi4.exe"), "-gdpr-compliant", "-nolauncher", "-start_tag=CHI", "-no-plugin-console"]
    ledger["command"] = command
    process = subprocess.Popen(command, cwd=host, env=dict(os.environ, HOI4_AGENT_BRIDGE_READONLY="1", HOI4_AGENT_BRIDGE_DIAGNOSTIC_ROOT=str(ROOT), SteamAppId="394360", SteamGameId="394360"))
    ledger["pid"] = process.pid
    ledger["binary_hashes"] = {name: hashlib.sha256((host / name).read_bytes()).hexdigest() for name in ("hoi4.exe", "version.dll", "hoi4mcpagent.dll")}
    print("STARTED", process.pid, flush=True)
    flush()
    first = wait_ready(400)
    ledger["initial_reference"] = inspect(process.pid, host)
    request = host / "reports" / ("lifecycle-" + str(process.pid) + ".request")
    save = user / "save games/Test_01.hoi4"
    for stage in (1, 2, 3):
        before = wait_ready(30)
        if stage > 1:
            if not save.resolve().is_relative_to(user) or not save.is_file():
                raise RuntimeError("PRIVATE_TEST_SAVE_MISSING")
            save_hash = hashlib.sha256(save.read_bytes()).hexdigest()
        else:
            save_hash = None
        event_before = log().count("NATIVE_LOAD_ENTER")
        temp = request.with_suffix(".tmp")
        temp.write_text(str(stage), encoding="ascii")
        os.replace(temp, request)
        record = dict(stage=stage, requested_revision=before["state_revision"], save_sha256_before=save_hash, event_count_before=event_before)
        ledger["stages"].append(record)
        print("REQUEST", stage, flush=True)
        start = time.monotonic()
        while time.monotonic() - start < 180:
            s = sample()
            text = log()
            if "END_STAGE_-1" in text or "DIAGNOSTIC_BINDING_UNAVAILABLE" in text or "INVALID_SEQUENCE_OR_CONTEXT" in text:
                raise RuntimeError("NATIVE_DIAGNOSTIC_REJECTED")
            if ("END_STAGE_" + str(stage) + "_OK_1") in text and s and s["capabilities"]["player_country"]["available"] and s["state_revision"] > before["state_revision"]:
                record.update(returned_revision=s["state_revision"], event_count_after=text.count("NATIVE_LOAD_ENTER"), true_count=text.count("NATIVE_LOAD_RETURN_TRUE"), state=s["state"], reference=inspect(process.pid, host))
                break
            time.sleep(0.02)
        else:
            raise RuntimeError("STAGE_TIMEOUT:" + str(stage))
        record["save_sha256_after"] = hashlib.sha256(save.read_bytes()).hexdigest()
        if stage > 1 and record["save_sha256_after"] != save_hash:
            raise RuntimeError("READ_LOAD_CHANGED_SAVE")
        if record["event_count_after"] != event_before + 1 or record["true_count"] != stage:
            raise RuntimeError("NATIVE_LOAD_EVENTS_MISMATCH")
        print("COMPLETED", stage, "revision", record["returned_revision"], "events", record["event_count_after"], flush=True)
        flush()
        time.sleep(1)
    ledger["checks"] = dict(three_native_loads=log().count("NATIVE_LOAD_ENTER") == 3, three_successful_returns=log().count("NATIVE_LOAD_RETURN_TRUE") == 3, loading_snapshot_observed=any(s["status"] == "LOAD_IN_PROGRESS" for s in ledger["samples"]), same_publisher=all(s["session"]["id"] == first["session"]["id"] for s in ledger["samples"]), no_actions=all(not s["capabilities"]["actions"]["available"] for s in ledger["samples"]), repeated_identical_save=ledger["stages"][1]["save_sha256_before"] == ledger["stages"][2]["save_sha256_after"])
    if not all(ledger["checks"].values()):
        raise RuntimeError("LIFECYCLE_CHECK_FAILED")
    if args.probe_resign:
        before_exit = wait_ready(30)
        temp = request.with_suffix(".tmp")
        temp.write_text("4", encoding="ascii")
        os.replace(temp, request)
        start = time.monotonic()
        while time.monotonic() - start < 45:
            state = sample()
            if "NATIVE_INGAME_DESTROY_ENTER" in log():
                ledger["unload_while_process_alive"] = process.poll() is None
                ledger["unload_snapshot"] = state
                break
            time.sleep(0.02)
        else:
            raise RuntimeError("RESIGN_DID_NOT_DESTROY_WORLD")
except (Exception, KeyboardInterrupt) as error:
    ledger["errors"].append(type(error).__name__ + ": " + str(error))
finally:
    if process:
        ledger["alive_before_close"] = process.poll() is None
        ledger["graceful_close"] = close(process, 60)
        ledger["exit"] = process.poll()
        if not ledger["graceful_close"] or ledger["exit"] != 0:
            ledger["errors"].append("NORMAL_EXIT_NOT_VERIFIED; no kill issued")
        if ledger["exit"] is not None:
            try:
                observe(process.pid)
                ledger["errors"].append("POST_EXIT_OBSERVATION_ACCEPTED")
            except (ValueError, OSError) as error:
                ledger["post_exit"] = str(error)
        ledger["destroy_event_observed"] = "NATIVE_INGAME_DESTROY_ENTER" in log()
        if args.probe_resign and not ledger["destroy_event_observed"]:
            ledger["errors"].append("NATIVE_DESTRUCTION_NOT_OBSERVED")
        (report / "function_log.log").write_text(log(), encoding="utf-8")
    ledger["accepted_scope"] = "native_reload_and_resign_destruction_probe" if args.probe_resign else "same_process_private_save_reload_only"
    ledger["accepted"] = not ledger["errors"]
    flush()
    print(json.dumps({k: ledger.get(k) for k in ("pid", "checks", "errors", "exit", "accepted")}), flush=True)
raise SystemExit(0 if ledger["accepted"] else 1)

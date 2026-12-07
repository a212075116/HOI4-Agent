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

parser = argparse.ArgumentParser()
parser.add_argument("--report", type=Path, required=True)
parser.add_argument("--host", type=Path, required=True)
parser.add_argument("--tag", default="CHI")
parser.add_argument("--timeout", type=float, default=400)
args = parser.parse_args()
report, host = args.report.resolve(), args.host.resolve()
if not host.is_relative_to(ROOT / "test/reports") or not (host / "userdir.txt").is_file():
    raise SystemExit("ISOLATED_HOST_REQUIRED")
userdir = Path((host / "userdir.txt").read_text(encoding="ascii").strip()).resolve()
if not userdir.is_relative_to(ROOT / "test/reports") or userdir == ROOT / "test/reports":
    raise SystemExit("PRIVATE_USERDIR_REQUIRED")
if (host / "hoi4.exe").resolve().parent != host:
    raise SystemExit("PRIVATE_EXE_COPY_REQUIRED")
if not __import__("re").fullmatch("[A-Z0-9]{3}", args.tag) or not 0 < args.timeout <= 1800:
    raise SystemExit("INVALID_TAG_OR_TIMEOUT")
if pids("hoi4.exe"):
    raise SystemExit("EXISTING_GAME_NOT_TOUCHED")
report.mkdir(parents=True, exist_ok=True)
process = None
ledger = {"host": str(host), "samples": [], "failures": [], "tag_argument": args.tag, "game_commands_executed": []}
try:
    for name in ("version.dll", "hoi4mcpagent.dll"):
        shutil.copy2(ROOT / "build/Release" / name, host / name)
    environment = dict(os.environ, HOI4_AGENT_BRIDGE_READONLY="1", SteamAppId="394360", SteamGameId="394360")
    command = [str(host / "hoi4.exe"), "-gdpr-compliant", "-nolauncher", "-start_tag=" + args.tag, "-no-plugin-console"]
    ledger["command"] = command
    process = subprocess.Popen(command, cwd=host, env=environment)
    ledger["pid"] = process.pid
    ledger["loaded_candidates"] = {name: hashlib.sha256((host / name).read_bytes()).hexdigest() for name in ("hoi4.exe", "version.dll", "hoi4mcpagent.dll")}
    (report / "live.json").write_text(json.dumps(ledger, indent=2), encoding="utf-8")
    print("STARTED", process.pid, str(host), flush=True)
    started = time.monotonic()
    last_error = ""
    while time.monotonic() - started < args.timeout:
        if process.poll() is not None:
            raise RuntimeError("GAME_EXITED: " + str(process.returncode))
        try:
            sample = observe(process.pid)
            if sample["capabilities"]["date"]["available"] and sample["capabilities"]["player_country"]["available"]:
                ledger["samples"].append(sample)
                if "independent_reference" not in ledger:
                    from read_live_reference import inspect
                    ledger["independent_reference"] = inspect(process.pid, host)
                print("SAMPLE", len(ledger["samples"]), json.dumps(sample["state"]), "revision", sample["state_revision"], flush=True)
            elif sample["status"] != last_error:
                last_error = sample["status"]
                print("WAIT", json.dumps(sample), flush=True)
        except (OSError, ValueError) as error:
            if str(error) != last_error:
                last_error = str(error)
                print("WAIT", last_error, flush=True)
        (report / "live.json").write_text(json.dumps(ledger, indent=2), encoding="utf-8")
        if len(ledger["samples"]) >= 12:
            break
        time.sleep(1)
    if not ledger["samples"]:
        raise RuntimeError("NO_ACCEPTED_LIVE_SNAPSHOT: " + last_error)
    ledger["checks"] = {"twelve_samples": len(ledger["samples"]) >= 12,
                         "revisions_increase": all(b["state_revision"] > a["state_revision"] for a, b in zip(ledger["samples"], ledger["samples"][1:])),
                         "singleplayer": all(s["mode"] == "singleplayer" for s in ledger["samples"]),
                         "no_actions": all(not s["capabilities"]["actions"]["available"] for s in ledger["samples"])}
    import re
    userdir = Path((host / "userdir.txt").read_text(encoding="ascii").strip())
    game_log = (userdir / "logs/game.log").read_text(encoding="utf-8", errors="replace")
    (report / "game.log").write_text(game_log, encoding="utf-8")
    match = re.search(r"Start-date: (\d+)\.(\d+)\.(\d+)\.(\d+)", game_log)
    reference = ledger["independent_reference"]
    ledger["checks"]["reference_tag"] = reference["country_tag"] == args.tag
    ledger["checks"]["reference_country_id"] = reference["country_id"] == ledger["samples"][0]["state"]["player_country"]["id"]
    ledger["checks"]["native_module_paths"] = all(str((host / name).resolve()).casefold() in {str(Path(path).resolve()).casefold() for path in reference["modules"]} for name in ("hoi4mcpagent.dll", "version.dll"))
    first = ledger["samples"][0]["state"]["date"]
    ledger["checks"]["game_log_date"] = bool(match) and tuple(map(int, match.groups())) == tuple(first[k] for k in ("year", "month", "day", "hour"))
    functions = (host / "hoi4mcpagent_function_log.log").read_text(encoding="utf-8", errors="replace")
    (report / "function_log.log").write_text(functions, encoding="utf-8")
    ledger["checks"]["observer_only"] = "OBSERVER_ONLY_LEGACY_DISABLED" in functions and "OBSERVER_ONLY_NO_COMMAND_PIPES" in functions
    ledger["checks"]["load_boundary_installed"] = "LOAD_INVALIDATION_HOOK_INSTALLED" in functions
    if not all(ledger["checks"].values()):
        raise RuntimeError("LIVE_CHECK_FAILED")
except (Exception, KeyboardInterrupt) as error:
    ledger["failures"].append(type(error).__name__ + ": " + str(error))
finally:
    if process:
        ledger["alive_before_close"] = process.poll() is None
        if not ledger["alive_before_close"]:
            ledger["failures"].append("GAME_EXITED_BEFORE_CLOSE")
        ledger["graceful_close"] = close(process, 60)
        ledger["game_exit"] = process.poll()
        if ledger["game_exit"] not in (None, 0):
            ledger["failures"].append("GAME_EXIT_NONZERO")
        if ledger["game_exit"] is not None:
            try:
                observe(process.pid)
                ledger["failures"].append("EXITED_PROCESS_SNAPSHOT_ACCEPTED")
            except (ValueError, OSError) as error:
                ledger["post_exit_observation"] = str(error)
        if not ledger["graceful_close"]:
            ledger["failures"].append("CLOSE_TIMEOUT: game left running; do not restart")
    ledger["accepted"] = not ledger["failures"]
    (report / "live.json").write_text(json.dumps(ledger, indent=2), encoding="utf-8")
    print(json.dumps({k: ledger.get(k) for k in ("pid", "checks", "failures", "graceful_close", "game_exit", "accepted")}), flush=True)
raise SystemExit(0 if ledger["accepted"] else 1)

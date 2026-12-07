"""Interactive/watchable isolated HOI4 LLM gameplay launcher and spectator streamer."""

import argparse
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = ROOT / "tools"
TEST_AGENT_DIR = ROOT / "test" / "modules" / "agent_bridge"
for _p in (TOOLS_DIR, TEST_AGENT_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import host_process  # noqa: E402
import llm_player  # noqa: E402
from observe import observe  # noqa: E402


def resolve_run_paths(run_dir):
    """Resolve and validate that an isolated watch run directory sits inside test/reports."""
    reports_root = (ROOT / "test" / "reports").resolve()
    target = Path(run_dir).resolve()
    if target == reports_root or not target.is_relative_to(reports_root):
        raise ValueError("RUN_DIR_MUST_BE_FRESH_SUBDIR_OF_TEST_REPORTS")
    return {
        "run_dir": target,
        "host": target / "host",
        "userdata": target / "userdata",
        "output": target / "llm_output",
    }


def build_launch_env(action_root, diagnostic_root):
    """Construct isolated HOI4 environment variables without mutating global env."""
    env = os.environ.copy()
    env.update(
        {
            "HOI4_AGENT_BRIDGE_READONLY": "1",
            "HOI4_AGENT_BRIDGE_ACTION_ROOT": str(action_root),
            "HOI4_AGENT_BRIDGE_DIAGNOSTIC_ROOT": str(diagnostic_root),
            "SteamAppId": "394360",
            "SteamGameId": "394360",
        }
    )
    return env


def stage_isolated_host(paths, *, game_dir=None, carrier_build=True):
    """Prepare a windowed 1280x720 private HOI4 host and userdata directory."""
    cmd = [
        sys.executable,
        str(TOOLS_DIR / "prepare_test_host.py"),
        "--host",
        str(paths["host"]),
        "--userdata",
        str(paths["userdata"]),
        "--game",
        str((game_dir or ROOT.parent).resolve()),
    ]
    if carrier_build:
        cmd.append("--carrier-build")
    subprocess.run(cmd, cwd=ROOT, check=True)


def wait_until_ready(proc, *, timeout=120.0):
    """Wait until the private hoi4.exe process exposes ready action capabilities."""
    deadline = time.monotonic() + timeout
    last_err = None
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"HOST_EXITED_BEFORE_READY:{proc.returncode}")
        try:
            snap = observe(proc.pid)
            if (snap.get("capabilities") or {}).get("actions", {}).get("available"):
                return snap
        except Exception as exc:
            last_err = str(exc)
        time.sleep(0.5)
    raise RuntimeError(f"HOST_READY_TIMEOUT:{last_err}")


def build_arg_parser():
    """Create the CLI argument parser for live watchable LLM gameplay."""
    p = argparse.ArgumentParser(
        description="Launch windowed 1280x720 isolated HOI4 and stream live LLM + Paradox bot turns"
    )
    p.add_argument("--run-dir", type=Path, required=True, help="Fresh directory under test/reports/")
    p.add_argument("--tag", default="GER", help="Starting country tag (default: GER)")
    p.add_argument("--game-dir", type=Path, default=ROOT.parent, help="Base HOI4 install dir")
    p.add_argument("--base-url", default=os.environ.get("HOI4_LLM_BASE_URL", "https://api.deepseek.com/v1"))
    p.add_argument("--model", default=os.environ.get("HOI4_LLM_MODEL", "deepseek-chat"))
    p.add_argument("--api-key-env", default="DEEPSEEK_API_KEY")
    p.add_argument("--goal", default="Lead Germany strategically from 1936 buildup through war victory and peace settlement using Paradox bot advice.")
    p.add_argument("--max-actions", type=int, default=None, help="Optional action limit (default: unlimited)")
    p.add_argument("--max-hours", type=int, default=None, help="Optional game-hour limit (default: unlimited)")
    p.add_argument("--max-seconds", type=int, default=None, help="Optional wall-clock second limit (default: unlimited)")
    p.add_argument("--decision-timeout", type=int, default=60)
    p.add_argument("--max-tokens", type=int, default=4096)
    p.add_argument("--reasoning-effort")
    p.add_argument("--no-json-mode", action="store_true")
    p.add_argument("--allow-campaign-load", action="store_true")
    p.add_argument("--keep-open", action="store_true", help="Keep windowed HOI4 open paused after session ends for user inspection")
    p.add_argument("--user-watch", action="store_true", help="Stream structured watch banners to stdout (enabled by default in watch_llm_play.py)")
    p.add_argument("--ready-timeout", type=float, default=120.0)
    return p


def main(argv=None):
    args = build_arg_parser().parse_args(argv)
    paths = resolve_run_paths(args.run_dir)
    if any(p.exists() for p in (paths["host"], paths["userdata"])):
        raise SystemExit("HOST_OR_USERDATA_ALREADY_EXISTS_USE_FRESH_RUN_DIR")
    existing = host_process.pids("hoi4.exe")
    if existing:
        raise SystemExit(f"EXISTING_HOI4_PROCESSES_DETECTED:{existing}")

    api_key = os.environ.get(args.api_key_env) if args.api_key_env else None
    if not api_key:
        raise SystemExit(f"MISSING_API_KEY_ENV:{args.api_key_env}")

    paths["run_dir"].mkdir(parents=True, exist_ok=True)
    if paths["output"].exists():
        raise SystemExit(f"FRESH_REPORT_REQUIRED:{paths['output']}")
    stage_isolated_host(paths, game_dir=args.game_dir, carrier_build=True)

    cmd = [
        str(paths["host"] / "hoi4.exe"),
        "-gdpr-compliant",
        "-nolauncher",
        f"-start_tag={args.tag}",
        "-no-plugin-console",
    ]
    env = build_launch_env(ROOT, paths["run_dir"])
    proc = subprocess.Popen(cmd, cwd=paths["host"], env=env)
    summary = None
    try:
        print(
            f"[watch_llm_play] Launched windowed 1280x720 HOI4 PID={proc.pid} tag={args.tag} run_dir={paths['run_dir']}",
            flush=True,
        )
        wait_until_ready(proc, timeout=args.ready_timeout)
        print(
            f"[watch_llm_play] Ready! Streaming turns below (watch-feed: {paths['output'] / 'watch-feed.log'})",
            flush=True,
        )
        client = llm_player.OpenAICompatibleClient(
            args.base_url,
            args.model,
            api_key=api_key,
            max_tokens=args.max_tokens,
            timeout=args.decision_timeout,
            json_mode=not args.no_json_mode,
            reasoning_effort=args.reasoning_effort,
        )
        summary = llm_player.run_llm_session(
            paths["host"],
            proc.pid,
            paths["output"],
            client,
            goal=args.goal,
            max_actions=args.max_actions,
            max_hours=args.max_hours,
            max_seconds=args.max_seconds,
            allow_campaign_load=args.allow_campaign_load,
            user_watch=True,
        )
        print(json.dumps({"summary": summary, "pid": proc.pid, "keep_open": args.keep_open}, ensure_ascii=False), flush=True)
    finally:
        if args.keep_open:
            print(
                f"[watch_llm_play] --keep-open active: leaving HOI4 PID={proc.pid} open paused for user viewing.",
                flush=True,
            )
        else:
            host_process.close(proc, timeout=45.0)
    ok_reasons = (
        "EVENT_REQUIRED", "ATTENTION_REQUIRED", "PEACE_REQUIRED", "MODEL_STOP",
        "ACTION_BUDGET_EXHAUSTED", "GAME_HOUR_BUDGET_EXHAUSTED", "WALL_BUDGET_EXHAUSTED",
    )
    if not summary:
        return 1
    return 0 if summary.get("reason") in ok_reasons and summary.get("paused_confirmed") else 1


if __name__ == "__main__":
    raise SystemExit(main())

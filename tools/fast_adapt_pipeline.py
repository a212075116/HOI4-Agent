"""One-command fast HOI4 version adaptation + parallel live Suite 1 & Suite 2 pipeline.

Orchestrates the full adaptation cycle in ~3-5 minutes for minor HOI4 1.20.x patches:
  Phase 1 (~12s) : Run `adapt_game_version.py` (PE RVA match + 44/44 offline witness
                   preflight + `.symbols`/`.registry`/`.vprofile` generation; 0 C++ edits
                   or DLL rebuild required for data-driven `.vprofile` patches).
  Phase 2 (~2m)  : Run ALL 5 isolated live stages (Suite 1 ger/ita/eng + Suite 2 GER/ITA)
                   across a shared multi-worker hidden-desktop pool with 5s Fail-Fast.
  Phase 3 (~25s) : Run offline `verify_all.py` gates (8/8 or 11/11 with --build).

Usage:
  # Full end-to-end adaptation + parallel live verification:
  python tools/fast_adapt_pipeline.py --old-exe <old/hoi4.exe> --new-exe <new/hoi4.exe> --version 1.20.3.0 --write

  # Verify an already-adapted hoi4.exe with parallel Suite 1 + Suite 2:
  python tools/fast_adapt_pipeline.py --verify-exe <hoi4.exe> --workers 3
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
from pathlib import Path
import subprocess
import sys
import time
import traceback

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

import adapt_game_version
import brute_force_test
import capability_audit


def run_pipeline(
    *,
    old_exe: Path | None,
    new_exe: Path | None,
    verify_exe: Path | None,
    version_label: str,
    write_bindings: bool,
    out_dir: Path,
    workers: int = 3,
    smoke_only: bool = False,
    run_verify_all: bool = True,
    build_dlls: bool = False,
) -> dict:
    t0 = time.monotonic()
    out_dir.mkdir(parents=True, exist_ok=True)
    summary: dict = {"ok": False, "phases": {}}

    # Phase 1: Offline PE adaptation / witness preflight (~1-12s)
    t1 = time.monotonic()
    if old_exe and new_exe:
        p1 = adapt_game_version.adapt_old_to_new(
            old_exe,
            new_exe,
            version_label,
            write=write_bindings,
            out_dir=None if write_bindings else (out_dir / "generated_bindings"),
        )
        game_dir = new_exe.resolve().parent
    elif verify_exe:
        p1 = adapt_game_version.verify_single_exe(verify_exe)
        game_dir = verify_exe.resolve().parent
    else:
        raise ValueError("Provide either --verify-exe OR both --old-exe and --new-exe")
    summary["phases"]["offline_adapt_preflight"] = {
        "ok": bool(p1.get("ok")),
        "elapsed_s": round(time.monotonic() - t1, 2),
        "detail": p1,
    }
    if not p1.get("ok"):
        summary["total_elapsed_s"] = round(time.monotonic() - t0, 2)
        return summary

    # Optional Phase 1b: Build DLLs if requested (skipped for 0-recompile .vprofile patches!)
    if build_dlls:
        t_b = time.monotonic()
        proc_b = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "verify_all.py"), "--build"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        summary["phases"]["build_and_verify_all"] = {
            "ok": proc_b.returncode == 0,
            "elapsed_s": round(time.monotonic() - t_b, 2),
            "tail": "\n".join(proc_b.stdout.splitlines()[-14:]),
        }
        if proc_b.returncode != 0:
            summary["total_elapsed_s"] = round(time.monotonic() - t0, 2)
            return summary

    # Phase 2: Shared multi-worker live Suite 1 + Suite 2 pool
    t2 = time.monotonic()
    s1_ledger = capability_audit.AuditLedger()
    s2_ledger = brute_force_test.BruteForceLedger(mods=[])

    if smoke_only:
        jobs = [
            ("suite1:ger", lambda: capability_audit.audit_stage_ger(s1_ledger, game_dir)),
            ("suite2:ITA", lambda: brute_force_test.run_scenario_ita_wartime(s2_ledger, game_dir, 30, [])),
        ]
    else:
        # Schedule longest jobs first (stage2_ita, stage1_ger, bf_ger) for optimal makespan!
        jobs = [
            ("suite1:ita", lambda: capability_audit.audit_stage_ita_war_peace(s1_ledger, game_dir)),
            ("suite1:ger", lambda: capability_audit.audit_stage_ger(s1_ledger, game_dir)),
            ("suite2:GER", lambda: brute_force_test.run_scenario_ger_combinatorial(s2_ledger, game_dir, 90, [])),
            ("suite2:ITA", lambda: brute_force_test.run_scenario_ita_wartime(s2_ledger, game_dir, 60, [])),
            ("suite1:eng", lambda: capability_audit.audit_stage_eng_empire(s1_ledger, game_dir)),
        ]

    stage_errors: list[str] = []

    def _run_job(name: str, fn) -> tuple[str, float]:
        jt0 = time.monotonic()
        try:
            fn()
        except Exception as exc:
            err = f"{name}:{type(exc).__name__}:{exc}"
            stage_errors.append(err)
            if name.startswith("suite1:"):
                s1_ledger.record_subsystem(name, "FAIL", f"{err}\n{traceback.format_exc()[-240:]}")
            else:
                with s2_ledger._lock:
                    s2_ledger.errors.append(f"{err}\n{traceback.format_exc()[-240:]}")
        return name, round(time.monotonic() - jt0, 2)

    job_timings: dict[str, float] = {}
    max_w = max(1, min(int(workers), len(jobs)))
    with ThreadPoolExecutor(max_workers=max_w) as pool:
        futs = [pool.submit(_run_job, name, fn) for name, fn in jobs]
        for fut in as_completed(futs):
            jname, jsec = fut.result()
            job_timings[jname] = jsec

    s1_report = capability_audit.finalize_audit_report(
        s1_ledger, out_dir / "suite1", mark_untested_blocked=(not smoke_only)
    )
    s2_report = brute_force_test.finalize_brute_force_report(s2_ledger, out_dir / "suite2")

    s1_sum = s1_report["summary"]
    s2_sum = s2_report["summary"]
    s1_fail = int((s1_sum.get("opcodes_by_status") or {}).get("FAIL", 0))
    live_ok = (s1_fail == 0 and s2_sum.get("overall_verdict") == "PASS" and not stage_errors)
    summary["phases"]["parallel_live_suites"] = {
        "ok": live_ok,
        "elapsed_s": round(time.monotonic() - t2, 2),
        "workers": max_w,
        "job_timings_s": job_timings,
        "suite1_summary": s1_sum,
        "suite2_summary": s2_sum,
        "errors": stage_errors,
    }

    # Phase 3: Offline verify_all.py gate (if not already run with --build)
    gates_ok = True
    if run_verify_all and not build_dlls:
        t3 = time.monotonic()
        proc_v = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "verify_all.py")],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        gates_ok = proc_v.returncode == 0
        summary["phases"]["offline_verify_all"] = {
            "ok": gates_ok,
            "elapsed_s": round(time.monotonic() - t3, 2),
            "tail": "\n".join(proc_v.stdout.splitlines()[-11:]),
        }

    summary["ok"] = bool(p1.get("ok") and live_ok and gates_ok)
    summary["total_elapsed_s"] = round(time.monotonic() - t0, 2)
    (out_dir / "fast_adapt_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fast end-to-end HOI4 adaptation + parallel live Suite 1 & 2 pipeline.")
    parser.add_argument("--old-exe", type=Path, default=None)
    parser.add_argument("--new-exe", type=Path, default=None)
    parser.add_argument("--verify-exe", type=Path, default=None)
    parser.add_argument("--version", type=str, default="1.20.x")
    parser.add_argument("--write", action="store_true", help="Write generated bindings into bindings/")
    parser.add_argument("--out-dir", type=Path, default=ROOT / "test" / "reports" / "fast_adapt_latest")
    parser.add_argument("--workers", type=int, default=3, help="Concurrent isolated HOI4 processes (default 3)")
    parser.add_argument("--smoke", action="store_true", help="Fast 1-minute 2-stage smoke check instead of full 5-stage")
    parser.add_argument("--no-verify-all", action="store_true")
    parser.add_argument("--build", action="store_true")
    args = parser.parse_args(argv)

    res = run_pipeline(
        old_exe=args.old_exe,
        new_exe=args.new_exe,
        verify_exe=args.verify_exe,
        version_label=args.version,
        write_bindings=args.write,
        out_dir=args.out_dir,
        workers=args.workers,
        smoke_only=args.smoke,
        run_verify_all=not args.no_verify_all,
        build_dlls=args.build,
    )
    print("\n=== FAST ADAPT PIPELINE SUMMARY ===")
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

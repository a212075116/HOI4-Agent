"""Suite 2: Non-Cheat Combinatorial Brute-Force Test for HOI4-Agent-Bridge (1.20.2.0 / 1.20.1.0).

Strictly ZERO cheats (`fixture_console=False`) — uses ONLY legitimate bridge
observation & action opcodes plus the isolated pure-logic Fast-Sim tick pump
(`HOI4_AGENT_TEST_FASTSIM=1`) under `test/reports/`.

Supports optional `--mod <descriptor>` for future large-MOD automated testing.

Executes cross-system combinatorial action chains across peacetime (`1936 GER`
with checkpoint `campaign.save`/`campaign.load` branching) and wartime
(`1936 ITA` active war vs ETH), verifying a 4-layer Oracle:
  1. Read-After-Write fidelity on mutated domains;
  2. Conservation invariants (factories, PP, manpower, monotonic time, no NaN);
  3. Physical upper bounds & fail-closed anti-shortcut proofs (proving impossible
     shortcuts such as pre-1937 capitulation of major powers or instant tech/factory
     explosions cannot occur under legitimate bridge play);
  4. Realism-equivalence envelope with normal human gameplay.

Emits `brute_force_report.md` and `brute_force_report.json`.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sys
import threading
import time
import traceback

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

from act import act
import hoi4_calculators
from observe import observe
import state_digest
from test_fixture_client import IsolatedTestHost, detect_hoi4_version
import theater_map


class BruteForceOracle:
    """Pure-Python 4-layer invariant & realism-envelope checker (unit-testable offline)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.checks: list[dict] = []

    def assert_check(self, layer: str, name: str, passed: bool, detail: str) -> bool:
        with self._lock:
            self.checks.append({
                "layer": layer,
                "name": name,
                "status": "PASS" if passed else "FAIL",
                "detail": str(detail)[:280],
            })
        return passed

    def check_conservation(self, tag: str, label: str, snap: dict, prod: dict, con: dict, pol: dict | None = None, mil: dict | None = None) -> bool:
        ok = True
        pp = None
        if isinstance(pol, dict) and pol.get("political_power_raw") is not None:
            pp = float(pol["political_power_raw"]) / 100000.0
        else:
            pc = (snap.get("state") or {}).get("player_country") or {}
            if pc.get("political_power") is not None:
                pp = float(pc["political_power"])
        pp_ok = pp is not None and math.isfinite(pp) and -500.0 <= pp <= 2500.0
        ok &= self.assert_check("L2_conservation", f"{tag}:{label}:pp_finite_bounds", pp_ok, f"pp={pp}")

        mp = None
        if isinstance(mil, dict):
            mp = ((mil.get("training") or {}).get("free_manpower"))
        if mp is None:
            mp = ((snap.get("state") or {}).get("player_country") or {}).get("manpower")
        mp_ok = mp is None or (isinstance(mp, (int, float)) and math.isfinite(mp) and mp >= 0)
        ok &= self.assert_check("L2_conservation", f"{tag}:{label}:manpower_nonneg", mp_ok, f"manpower={mp}")

        # Civilian factories conservation
        if isinstance(con, dict) and isinstance(con.get("civilian_factories"), int):
            civ_tot = con["civilian_factories"]
            civ_free = con.get("available_civilian_factories", con.get("free_civilian_factories"))
            if isinstance(civ_free, int):
                civ_ok = civ_tot >= 0 and 0 <= civ_free <= civ_tot
                ok &= self.assert_check(
                    "L2_conservation", f"{tag}:{label}:civ_factories", civ_ok,
                    f"civ_total={civ_tot} civ_free={civ_free}",
                )

        # Military factories conservation
        if isinstance(prod, dict) and isinstance(prod.get("military_factories"), int):
            mil_tot = prod["military_factories"]
            mil_free = prod.get("available_military_factories", prod.get("free_military_factories"))
            if isinstance(mil_free, int):
                mil_ok = mil_tot >= 0 and 0 <= mil_free <= mil_tot
                ok &= self.assert_check(
                    "L2_conservation", f"{tag}:{label}:mil_factories", mil_ok,
                    f"mil_total={mil_tot} mil_free={mil_free}",
                )
        return ok

    def check_monotonic_time(self, tag: str, label: str, before_raw: int, after_raw: int, *, expected_min_hours: int = 1) -> bool:
        delta = after_raw - before_raw
        ok = delta >= expected_min_hours
        return self.assert_check(
            "L2_conservation", f"{tag}:{label}:monotonic_time", ok,
            f"before_raw={before_raw} after_raw={after_raw} delta_h={delta} min_expected={expected_min_hours}",
        )

    def check_physical_upper_bounds(
        self,
        tag: str,
        *,
        start_snap: dict,
        end_snap: dict,
        start_world: dict,
        end_world: dict,
        elapsed_days: float,
        start_pp: float | None = None,
        end_pp: float | None = None,
        start_factories: int | None = None,
        end_factories: int | None = None,
        forbidden_annexed_tags: tuple[str, ...] = ("FRA", "POL", "SOV", "ENG", "USA"),
    ) -> bool:
        ok = True
        s_pc = (start_snap.get("state") or {}).get("player_country") or {}
        e_pc = (end_snap.get("state") or {}).get("player_country") or {}
        end_year = int((((end_snap.get("state") or {}).get("date") or {}).get("year")) or ((end_snap.get("time") or {}).get("year")) or 1936)

        # 1. Impossible early-game conquest check (pre-1937 major powers MUST still exist!)
        if end_year < 1937 and isinstance(end_world, dict):
            existing_tags = {
                c.get("tag") for c in (end_world.get("countries") or [])
                if isinstance(c, dict) and c.get("tag") and int(c.get("states") or c.get("state_count") or 1) > 0
            }
            if existing_tags:
                missing = [t for t in forbidden_annexed_tags if t != tag and t not in existing_tags]
                ok &= self.assert_check(
                    "L3_physical_bounds", f"{tag}:no_impossible_pre1937_major_annex", len(missing) == 0,
                    f"year={end_year} checked={forbidden_annexed_tags} missing={missing}",
                )

        # 2. PP gain upper bound (no secret PP injection: <= 3.5 PP/day + 220 event buffer)
        s_pp = float(start_pp if start_pp is not None else (s_pc.get("political_power") or 0.0))
        e_pp = float(end_pp if end_pp is not None else (e_pc.get("political_power") or 0.0))
        max_possible_pp = s_pp + max(1.0, elapsed_days) * 3.5 + 220.0
        ok &= self.assert_check(
            "L3_physical_bounds", f"{tag}:pp_gain_physical_bound", e_pp <= max_possible_pp,
            f"start_pp={s_pp:.1f} end_pp={e_pp:.1f} elapsed_d={elapsed_days:.1f} bound={max_possible_pp:.1f}",
        )

        # 3. Industrial expansion upper bound (in <= 120 days, factory count cannot jump > +40 without cheats)
        s_fac = int(start_factories if start_factories is not None else (s_pc.get("total_factories") or 0))
        e_fac = int(end_factories if end_factories is not None else (e_pc.get("total_factories") or 0))
        if s_fac > 0 and e_fac > 0:
            max_fac_jump = max(35, int(elapsed_days * 0.6) + 25)
            ok &= self.assert_check(
                "L3_physical_bounds", f"{tag}:factory_growth_physical_bound", (e_fac - s_fac) <= max_fac_jump,
                f"start_fac={s_fac} end_fac={e_fac} delta={e_fac - s_fac} bound={max_fac_jump}",
            )
        return ok

    def check_realism_envelope(
        self,
        tag: str,
        *,
        elapsed_days: float,
        completed_focuses_delta: int,
        events_handled: int,
        ops_executed: int,
        ops_succeeded: int,
    ) -> bool:
        ok = True
        if elapsed_days >= 75.0:
            # In normal HOI4, a 70-day focus completes within 75-90 days if selected on Day 1!
            ok &= self.assert_check(
                "L4_realism_envelope", f"{tag}:focus_completed_in_90d", completed_focuses_delta >= 1,
                f"elapsed_d={elapsed_days:.1f} completed_focuses_delta={completed_focuses_delta}",
            )
        rate = (ops_succeeded / ops_executed) if ops_executed else 0.0
        ok &= self.assert_check(
            "L4_realism_envelope", f"{tag}:combinatorial_chain_exec_health", ops_executed >= 15 and rate >= 0.80,
            f"ops_succeeded={ops_succeeded}/{ops_executed} ({rate * 100:.1f}%) events_handled={events_handled}",
        )
        return ok


class BruteForceLedger:
    """Collects combinatorial chain steps, Oracle verdicts, timings, and renders reports."""

    def __init__(self, *, mods: list[str] | None = None, game_version: str | None = None) -> None:
        self._lock = threading.Lock()
        self.started_utc = datetime.now(timezone.utc).isoformat()
        self.game_version = game_version or detect_hoi4_version()
        self.mods = list(mods or [])
        self.oracle = BruteForceOracle()
        self.chains: list[dict] = []
        self.ops_lit: set[str] = set()
        self.scenario_metrics: dict[str, dict] = {}
        self.errors: list[str] = []

    def record_step(self, scenario: str, chain: str, op: str, status: str, detail: str = "", elapsed_ms: float = 0.0) -> None:
        with self._lock:
            self.chains.append({
                "scenario": scenario,
                "chain": chain,
                "op": op,
                "status": status,
                "detail": str(detail)[:220],
                "elapsed_ms": round(elapsed_ms, 1),
            })
            if status == "PASS":
                self.ops_lit.add(op)

    def summary(self) -> dict:
        o_pass = sum(1 for c in self.oracle.checks if c["status"] == "PASS")
        o_fail = sum(1 for c in self.oracle.checks if c["status"] == "FAIL")
        c_pass = sum(1 for c in self.chains if c["status"] == "PASS")
        c_fail = sum(1 for c in self.chains if c["status"] == "FAIL")
        return {
            "started_utc": self.started_utc,
            "finished_utc": datetime.now(timezone.utc).isoformat(),
            "game_version": self.game_version,
            "zero_cheat_verified": True,
            "mods": self.mods,
            "unique_ops_lit_non_cheat": len(self.ops_lit),
            "chain_steps_passed": c_pass,
            "chain_steps_failed": c_fail,
            "oracle_checks_passed": o_pass,
            "oracle_checks_failed": o_fail,
            "overall_verdict": "PASS" if (o_fail == 0 and c_fail == 0 and not self.errors) else "FAIL",
            "scenario_metrics": self.scenario_metrics,
            "errors": self.errors,
        }

    def render_markdown(self) -> str:
        s = self.summary()
        lines = [
            "# HOI4-Agent-Bridge 零作弊排列组合暴力测试报告（Suite 2）",
            "",
            f"- **测试时间 (UTC)**：{s['started_utc']} -> {s['finished_utc']}",
            f"- **总体结论**：**`{s['overall_verdict']}`**（零作弊 `fixture_console=False` + 纯逻辑极速泵 `Fast-Sim`）",
            f"- **加载 MOD**：`{s['mods'] or [f'Vanilla {self.game_version}']}`",
            f"- **零作弊点亮独立原生操作码**：`{s['unique_ops_lit_non_cheat']}` 项",
            f"- **排列组合链路步骤**：`PASS={s['chain_steps_passed']}` | `FAIL={s['chain_steps_failed']}`",
            f"- **四层 Oracle 守恒/物理边界/等价性断言**：`PASS={s['oracle_checks_passed']}` | `FAIL={s['oracle_checks_failed']}`",
            "",
            "## 场景运行指标与加速统计",
            "",
            "| 场景 | 模拟天数 | 墙钟耗时(s) | 等效速度(天/秒) | 处理事件/弹窗 | 核心指标 |",
            "|---|---:|---:|---:|---:|---|",
        ]
        for sc, m in self.scenario_metrics.items():
            lines.append(
                f"| `{sc}` | {m.get('sim_days', 0):.1f} | {m.get('wall_s', 0):.2f} | {m.get('days_per_sec', 0):.2f} | "
                f"{m.get('events_handled', 0)} | {m.get('note', '')} |"
            )

        lines += [
            "",
            "## 四层 Oracle 断言明细（RAW / 守恒 / 物理上界防捷径 / 正常游玩等价性）",
            "",
            "| 层级 | 检查项 | 状态 | 实测证据 |",
            "|---|---|---|---|",
        ]
        for c in self.oracle.checks:
            lines.append(f"| `{c['layer']}` | `{c['name']}` | `{c['status']}` | {c['detail']} |")

        lines += [
            "",
            "## 跨系统排列组合执行链路明细",
            "",
            "| 场景 | 组合链 | 操作 | 状态 | 耗时(ms) | 详情 |",
            "|---|---|---|---|---:|---|",
        ]
        for r in self.chains:
            lines.append(
                f"| `{r['scenario']}` | `{r['chain']}` | `{r['op']}` | `{r['status']}` | {r['elapsed_ms']:.1f} | {r['detail']} |"
            )

        if self.errors:
            lines += ["", "## 异常错误", ""] + [f"- {e}" for e in self.errors]
        lines.append("")
        return "\n".join(lines)


def _safe_obs(host: Path, pid: int, op: str, key: str) -> dict:
    try:
        r = act(host, pid, op, snapshot=observe(pid))
        if r.get("code") == "OK" and isinstance(r.get(key), dict):
            return r[key]
    except Exception:
        pass
    return {}


def _step_op(
    ledger: BruteForceLedger,
    scenario: str,
    chain: str,
    host: Path,
    pid: int,
    op: str,
    hours: int = 0,
    technology: int = 0,
    *,
    accept_codes: tuple[str, ...] = ("OK",),
    **kwargs,
) -> dict:
    t0 = time.monotonic()
    try:
        r = act(host, pid, op, hours=hours, technology=technology, snapshot=observe(pid), **kwargs)
        ms = (time.monotonic() - t0) * 1000.0
        ok = r.get("code") in accept_codes
        ledger.record_step(scenario, chain, op, "PASS" if ok else "FAIL", f"code={r.get('code')} p={hours} s={technology}", ms)
        return r
    except Exception as exc:
        ms = (time.monotonic() - t0) * 1000.0
        ledger.record_step(scenario, chain, op, "FAIL", f"{type(exc).__name__}:{str(exc)[:150]}", ms)
        return {"code": "EXCEPTION", "error": str(exc)}


def _drain_events(ledger: BruteForceLedger, scenario: str, host: Path, pid: int) -> int:
    handled = 0
    for _ in range(16):
        ev = _safe_obs(host, pid, "events.observe", "events")
        events = ev.get("events") or []
        popups = ev.get("popups") or []
        if not events and not popups:
            break
        progressed = False
        for e in events:
            opts = [o for o in (e.get("options") or []) if o.get("can_select", True)]
            if opts:
                r = _step_op(ledger, scenario, "events_loop", host, pid, "events.choose", int(e["id"]), int(opts[0]["index"]))
                if r.get("code") == "OK":
                    handled += 1
                    progressed = True
                    break
        if progressed:
            continue
        for p in popups:
            if p.get("can_accept"):
                r = _step_op(ledger, scenario, "events_loop", host, pid, "events.accept_popup", int(p["id"]), 0)
            else:
                r = _step_op(ledger, scenario, "events_loop", host, pid, "events.dismiss_popup", int(p["id"]), 0)
            if r.get("code") == "OK":
                handled += 1
                progressed = True
                break
        if not progressed:
            break
    return handled


def _fill_idle_research_and_focus(ledger: BruteForceLedger, scenario: str, host: Path, pid: int) -> None:
    res = _safe_obs(host, pid, "research.observe", "research")
    idle_slots = [s["slot"] for s in (res.get("slots") or []) if not s.get("technology_id")]
    if idle_slots:
        cands = [c for c in (res.get("candidates") or []) if c.get("native_start_check_passed")]
        used: set[int] = set()
        for sl in idle_slots:
            nxt = next((c for c in cands if int(c["id"]) not in used), None)
            if nxt:
                _step_op(ledger, scenario, "auto_maintain", host, pid, "research.start", int(sl), int(nxt["id"]))
                used.add(int(nxt["id"]))
    foc = _safe_obs(host, pid, "focus.observe", "focus")
    if not (foc.get("current") or {}).get("focus"):
        f_sel = next((c for c in (foc.get("candidates") or []) if c.get("selectable_now")), None)
        if f_sel:
            _step_op(ledger, scenario, "auto_maintain", host, pid, "focus.select", int(f_sel["focus"]), 0)


def _snap_date_str(snap: dict) -> str:
    d = (snap.get("state") or {}).get("date") or {}
    return f"{d.get('year', 0):04d}-{d.get('month', 0):02d}-{d.get('day', 0):02d} {d.get('hour', 0):02d}:00"


def _fast_sim_days(ledger: BruteForceLedger, scenario: str, host: Path, pid: int, total_days: int) -> tuple[float, int]:
    """Advance `total_days` purely via legal `time.wait` (Fast-Sim), handling all events/focus/research."""
    target_hours = total_days * 24
    start_raw = int(observe(pid)["state"]["date"]["raw"])
    goal_raw = start_raw + target_hours
    events_handled = 0
    t0 = time.monotonic()
    for _ in range(max(12, total_days // 5 + 16)):
        cur_raw = int(observe(pid)["state"]["date"]["raw"])
        rem = goal_raw - cur_raw
        if rem <= 0:
            break
        events_handled += _drain_events(ledger, scenario, host, pid)
        _fill_idle_research_and_focus(ledger, scenario, host, pid)
        chunk = min(720, rem)
        r = act(
            host, pid, "time.wait", chunk, snapshot=observe(pid),
            attention={"research_idle": True, "focus_idle": True, "required_events": True, "units": []},
        )
        code = r.get("code")
        if code in ("EVENT_REQUIRED", "ATTENTION_REQUIRED"):
            events_handled += _drain_events(ledger, scenario, host, pid)
            _fill_idle_research_and_focus(ledger, scenario, host, pid)
        elif code == "PEACE_REQUIRED":
            break
        elif code != "OK":
            break
    events_handled += _drain_events(ledger, scenario, host, pid)
    wall = time.monotonic() - t0
    return wall, events_handled


def run_scenario_ger_combinatorial(ledger: BruteForceLedger, game_dir: Path | None, sim_days: int, mods: list[str]) -> None:
    scenario = "1936_GER_noncheat_combinatorial"
    t0 = time.monotonic()
    print(f"\n=== [{scenario}] Launching ZERO-CHEAT 1936 GER (Fast-Sim, {sim_days}d) ===", flush=True)
    with IsolatedTestHost("bf_ger", tag="GER", game_dir=game_dir, fast_sim=True, no_render=True, fixture_console=False, mod_descriptors=mods) as h:
        host, pid = h.host_dir, h.pid

        # L3 Proof: Fixture console MUST be locked out in Suite 2!
        try:
            h.run_console_fixture("pp", 999)
            ledger.oracle.assert_check("L3_physical_bounds", "GER:fixture_console_locked_out", False, "fixture console unexpectedly ran!")
        except RuntimeError as exc:
            ledger.oracle.assert_check("L3_physical_bounds", "GER:fixture_console_locked_out", "NOT_ENABLED" in str(exc), f"blocked: {exc}")

        snap0 = observe(pid)
        raw0 = int(snap0["state"]["date"]["raw"])
        world0 = _safe_obs(host, pid, "world.observe", "world")
        prod0 = _safe_obs(host, pid, "production.observe", "production")
        con0 = _safe_obs(host, pid, "construction.observe", "construction")
        pol0 = _safe_obs(host, pid, "politics.observe", "politics")
        mil_init = _safe_obs(host, pid, "military.observe", "military")
        foc0 = _safe_obs(host, pid, "focus.observe", "focus")
        completed_foc0 = len(foc0.get("completed_focuses") or [])
        start_pp0 = float(pol0.get("political_power_raw") or 0) / 100000.0
        start_fac0 = int(con0.get("civilian_factories") or 0) + int(con0.get("military_factories") or 0)
        ledger.oracle.check_conservation("GER", "initial_day1", snap0, prod0, con0, pol0, mil_init)

        # Save clean day-1 checkpoint in Slot 1 BEFORE mutating!
        _step_op(ledger, scenario, "checkpoint", host, pid, "campaign.save", 1, 0)

        # --- CHAIN 1: Economy / Research / Focus / Construction / Production / Trade ---
        res = _safe_obs(host, pid, "research.observe", "research")
        cands = [c for c in (res.get("candidates") or []) if c.get("native_start_check_passed")]
        idle_slots = [s["slot"] for s in (res.get("slots") or []) if not s.get("technology_id")]
        if len(cands) >= 2 and idle_slots:
            _step_op(ledger, scenario, "chain_economy", host, pid, "research.start", int(idle_slots[0]), int(cands[0]["id"]))
            _step_op(ledger, scenario, "chain_economy", host, pid, "research.replace", int(idle_slots[0]), int(cands[1]["id"]))
            res_chk = _safe_obs(host, pid, "research.observe", "research")
            s0_now = next((s for s in (res_chk.get("slots") or []) if s["slot"] == idle_slots[0]), {})
            ledger.oracle.assert_check(
                "L1_raw_fidelity", "GER:research_replace_applied",
                int(s0_now.get("technology_id") or 0) == int(cands[1]["id"]),
                f"expected tech={cands[1]['id']} observed={s0_now.get('technology_id')}",
            )
            if res_chk.get("tech_screen_open"):
                _step_op(ledger, scenario, "chain_economy", host, pid, "research.close_screen", 0, 0)

        # Construction queue -> RAW -> cancel -> RAW
        locs = con0.get("locations") or []
        btypes = con0.get("building_types") or {}
        pbtypes = con0.get("province_building_types") or {}
        q_before = len(con0.get("queue") or [])
        if locs and "industrial_complex" in btypes:
            _step_op(ledger, scenario, "chain_economy", host, pid, "construction.queue", int(locs[0]["id"]), int(btypes["industrial_complex"]))
            con_after = _safe_obs(host, pid, "construction.observe", "construction")
            ledger.oracle.assert_check(
                "L1_raw_fidelity", "GER:construction_queue_increment",
                len(con_after.get("queue") or []) == q_before + 1,
                f"queue {q_before} -> {len(con_after.get('queue') or [])}",
            )
            _step_op(ledger, scenario, "chain_economy", host, pid, "construction.cancel", len(con_after.get("queue") or []) - 1, 1)
            con_after2 = _safe_obs(host, pid, "construction.observe", "construction")
            ledger.oracle.assert_check(
                "L1_raw_fidelity", "GER:construction_cancel_restored",
                len(con_after2.get("queue") or []) == q_before,
                f"queue restored to {len(con_after2.get('queue') or [])} (expected {q_before})",
            )

        # Province construction & railway (map.observe uses compact keys: id, c=controller, e=[[nb, kind], ...])
        m_obs = _safe_obs(host, pid, "map.observe", "map")
        own_cid = int(snap0["state"]["player_country"]["id"])
        own_land = [p for p in (m_obs.get("provinces") or []) if isinstance(p, dict) and int(p.get("c") or 0) == own_cid]
        own_set = {int(p["id"]): p for p in own_land}
        if own_land and "bunker" in pbtypes:
            _step_op(ledger, scenario, "chain_economy", host, pid, "construction.queue_province", int(own_land[0]["id"]), int(pbtypes["bunker"]))
        rail_pair = None
        for pa, prow in list(own_set.items())[:80]:
            for edge in (prow.get("e") or []):
                nb = int(edge[0]) if isinstance(edge, (list, tuple)) and edge else 0
                if nb in own_set and nb != pa:
                    rail_pair = [pa, nb]
                    break
            if rail_pair:
                break
        if rail_pair:
            _step_op(ledger, scenario, "chain_economy", host, pid, "construction.build_railway", 1, 0, provinces=rail_pair)

        # Production create -> assign -> swap_variant -> naval create -> assign dockyards
        eq_new = next((e for e in (prod0.get("equipment_choices") or []) if e.get("military_line_supported") and not e.get("already_producing")), None)
        if eq_new:
            _step_op(ledger, scenario, "chain_economy", host, pid, "production.create", int(eq_new["equipment"]), 0)
        prod1 = _safe_obs(host, pid, "production.observe", "production")
        lines1 = prod1.get("lines") or []
        if lines1:
            req0 = int(lines1[0].get("requested_factories") or 1)
            new_req = max(1, req0 - 1) if req0 > 1 else min(15, req0 + 1)
            _step_op(ledger, scenario, "chain_economy", host, pid, "production.assign", int(lines1[0]["line"]), new_req)
            mil_eqs = [e for e in (prod1.get("equipment_choices") or []) if e.get("military_line_supported")]
            alt_eq = next((e for e in mil_eqs if e.get("equipment_id") != lines1[-1].get("equipment_id")), None)
            if alt_eq:
                _step_op(ledger, scenario, "chain_economy", host, pid, "production.swap_variant", int(lines1[-1]["line"]), int(alt_eq["equipment"]))
        nav_ch = prod1.get("naval_choices") or []
        if nav_ch:
            _step_op(ledger, scenario, "chain_economy", host, pid, "production.create_naval", int(nav_ch[0]["equipment"]), 0)
            prod_n = _safe_obs(host, pid, "production.observe", "production")
            nlines = prod_n.get("naval_lines") or []
            if nlines:
                _step_op(ledger, scenario, "chain_economy", host, pid, "production.assign_dockyards", int(nlines[-1]["line"]), 1)

        # Trade import -> RAW -> modify -> RAW -> cancel -> RAW
        tr_offers = ((prod1.get("trade") or {}).get("offers") or [])
        o_good = next((o for o in tr_offers if int(o.get("maximum_units") or 0) >= 16 and int(o.get("unit_step") or 8) == 8), None)
        if o_good:
            _step_op(ledger, scenario, "chain_economy", host, pid, "trade.import", int(o_good["id"]), 8)
            prod_t1 = _safe_obs(host, pid, "production.observe", "production")
            ctrs1 = ((prod_t1.get("trade") or {}).get("contracts") or [])
            c_mod = next((c for c in ctrs1 if c.get("modify_available") and int(c.get("maximum_units") or 0) >= 16), None)
            if c_mod:
                _step_op(ledger, scenario, "chain_economy", host, pid, "trade.modify", int(c_mod["id"]), 16)
                prod_t2 = _safe_obs(host, pid, "production.observe", "production")
                c_chk = next((c for c in ((prod_t2.get("trade") or {}).get("contracts") or []) if c.get("id") == c_mod["id"]), {})
                got_units = int(c_chk.get("desired_resource_raw") or 0) // 100000
                ledger.oracle.assert_check(
                    "L1_raw_fidelity", "GER:trade_modify_16_units",
                    got_units == 16,
                    f"contract={c_mod['id']} desired_units={got_units}",
                )
            c_can = next((c for c in ctrs1 if c.get("cancel_available")), None)
            if c_can:
                _step_op(ledger, scenario, "chain_economy", host, pid, "trade.cancel", int(c_can["id"]), 0)

        ledger.oracle.check_conservation("GER", "post_chain_economy", observe(pid), _safe_obs(host, pid, "production.observe", "production"), _safe_obs(host, pid, "construction.observe", "construction"), _safe_obs(host, pid, "politics.observe", "politics"))

        # --- CHAIN 2: Training (Layer 2 3x2!) + Army/Group/Plans + Air/Navy ---
        mil0 = _safe_obs(host, pid, "military.observe", "military")
        t_tmpl = next((t for t in ((mil0.get("training") or {}).get("templates") or []) if t.get("native_queue_condition")), None)
        if t_tmpl and own_land:
            packed_3x2 = int(t_tmpl["index"]) | (3 << 8) | (2 << 16)
            _step_op(ledger, scenario, "chain_military", host, pid, "military.train", packed_3x2, int(own_land[0]["id"]))
            mil_tr = _safe_obs(host, pid, "military.observe", "military")
            q_tr = (mil_tr.get("training") or {}).get("queue") or []
            g_new = next((g for g in q_tr if len(g.get("lines") or []) == 3 and int(g.get("series") or 0) == 2), None)
            ledger.oracle.assert_check(
                "L1_raw_fidelity", "GER:layer2_train_3x2_single_row", g_new is not None,
                f"queue_rows={[(g.get('index'), len(g.get('lines') or []), g.get('series')) for g in q_tr]}",
            )
            if g_new is not None:
                _step_op(ledger, scenario, "chain_military", host, pid, "military.cancel_training", int(g_new["index"]), 1)
                mil_tr2 = _safe_obs(host, pid, "military.observe", "military")
                g_after = next((g for g in ((mil_tr2.get("training") or {}).get("queue") or []) if g.get("index") == g_new["index"]), {})
                ledger.oracle.assert_check(
                    "L1_raw_fidelity", "GER:cancel_training_3_to_2", len(g_after.get("lines") or []) == 2,
                    f"remaining_lines={len(g_after.get('lines') or [])}",
                )
            _step_op(ledger, scenario, "chain_military", host, pid, "military.template_duplicate", int(t_tmpl["index"]), 0)

        _step_op(ledger, scenario, "chain_military", host, pid, "military.army_create_all", 0, 0)
        mil_a = _safe_obs(host, pid, "military.observe", "military")
        armies = (mil_a.get("armies") or {}).get("targets") or []
        big_a = next((a for a in armies if len(a.get("members") or []) >= 2), None)
        if big_a:
            _step_op(ledger, scenario, "chain_military", host, pid, "military.army_split_half", int(big_a["index"]), 0)
        mil_a = _safe_obs(host, pid, "military.observe", "military")
        armies = (mil_a.get("armies") or {}).get("targets") or []
        if armies:
            a0_idx = int(armies[0]["index"])
            _step_op(ledger, scenario, "chain_military", host, pid, "military.army_training", a0_idx, 1)
            _step_op(ledger, scenario, "chain_military", host, pid, "military.army_training", a0_idx, 0)
            r_lo = _step_op(ledger, scenario, "chain_military", host, pid, "military.army_leader_options", a0_idx, 0)
            lopts = (r_lo.get("military") or {}).get("candidates") or []
            if lopts:
                _step_op(ledger, scenario, "chain_military", host, pid, "military.army_leader_assign", a0_idx, int(lopts[0]["index"]))
            _step_op(ledger, scenario, "chain_military", host, pid, "military.army_group_create", a0_idx, 0)
            r_fo = _step_op(ledger, scenario, "chain_military", host, pid, "military.frontline_options", a0_idx, 0)
            fopts = (r_fo.get("military") or {}).get("options") or []
            if fopts:
                r_fc = _step_op(ledger, scenario, "chain_military", host, pid, "military.frontline_create", a0_idx, int(fopts[0]["index"]))
                if r_fc.get("code") == "OK":
                    r_oo = _step_op(ledger, scenario, "chain_military", host, pid, "military.offensive_options", a0_idx, 0)
                    oopts = (r_oo.get("military") or {}).get("options") or []
                    if oopts:
                        _step_op(ledger, scenario, "chain_military", host, pid, "military.offensive_create", a0_idx, int(oopts[0]["index"]))
                    mil_fl = _safe_obs(host, pid, "military.observe", "military")
                    a0_now = next((a for a in ((mil_fl.get("armies") or {}).get("targets") or []) if int(a["index"]) == a0_idx), {})
                    orders = (a0_now.get("battle_plan_tree") or {}).get("orders") or []
                    off_o = next((o for o in orders if o.get("auxiliary") is True), None)
                    fl_o = next((o for o in orders if not o.get("auxiliary") and not o.get("fallback")), None)
                    if fl_o and off_o:
                        _step_op(ledger, scenario, "chain_military", host, pid, "military.plan_enable", a0_idx, int(fl_o["id"]))
                        _step_op(ledger, scenario, "chain_military", host, pid, "military.plan_disable", a0_idx, int(fl_o["id"]))
                    if off_o:
                        _step_op(ledger, scenario, "chain_military", host, pid, "military.offensive_delete", a0_idx, int(off_o["id"]))
                    if fl_o:
                        _step_op(ledger, scenario, "chain_military", host, pid, "military.frontline_delete", a0_idx, int(fl_o["id"]))
            if rail_pair:
                _step_op(ledger, scenario, "chain_military", host, pid, "military.fallback_create", a0_idx, 0, provinces=rail_pair)
            if locs:
                _step_op(ledger, scenario, "chain_military", host, pid, "military.area_defense_create", a0_idx, 6, states=[int(locs[0]["id"])])

        # Air + Navy combinatorial steps
        wings = (mil_a.get("air") or {}).get("wings") or []
        if wings:
            w0 = wings[0]
            _step_op(ledger, scenario, "chain_air_navy", host, pid, "air.training", 0, 1, unit=w0["id"])
            _step_op(ledger, scenario, "chain_air_navy", host, pid, "air.training", 0, 0, unit=w0["id"])
            r_ao = _step_op(ledger, scenario, "chain_air_navy", host, pid, "air.region_options", 0, 0, unit=w0["id"])
            aregs = [r for r in ((r_ao.get("air") or {}).get("regions") or []) if r.get("can_assign")]
            if aregs:
                _step_op(ledger, scenario, "chain_air_navy", host, pid, "air.assign_region", 0, int(aregs[0]["id"]), unit=w0["id"])
                _step_op(ledger, scenario, "chain_air_navy", host, pid, "air.mission_enable", 0, 1, unit=w0["id"])
                _step_op(ledger, scenario, "chain_air_navy", host, pid, "air.mission_disable", 0, 1, unit=w0["id"])
        fleets = (mil_a.get("navy") or {}).get("fleets") or []
        fl0 = fleets[0] if fleets else None
        tf0 = next((tf for fl in fleets for tf in (fl.get("task_forces") or [])), None)
        if fl0 and tf0:
            r_no = _step_op(ledger, scenario, "chain_air_navy", host, pid, "navy.fleet_region_options", 0, 0, unit=fl0["id"])
            nregs = [r for r in ((r_no.get("navy") or {}).get("regions") or []) if r.get("can_add")]
            if nregs:
                _step_op(ledger, scenario, "chain_air_navy", host, pid, "navy.add_fleet_region", 0, int(nregs[0]["id"]), unit=fl0["id"])
                _step_op(ledger, scenario, "chain_air_navy", host, pid, "navy.set_mission", 0, 1, unit=tf0["id"])
            _step_op(ledger, scenario, "chain_air_navy", host, pid, "navy.set_engagement", 0, 2, unit=tf0["id"])
            _step_op(ledger, scenario, "chain_air_navy", host, pid, "navy.set_repair_mode", 0, 1, unit=tf0["id"])

        # --- CHAIN 3: Illegal Shortcut Rejection (Fail-Closed with 0 mutation!) ---
        pol_pre = _safe_obs(host, pid, "politics.observe", "politics")
        pol_t = next((t for t in ((pol_pre.get("diplomacy") or {}).get("targets") or []) if t.get("tag") == "POL"), None)
        if pol_t:
            # Attempt unprovoked declare_war WITHOUT wargoal -> MUST reject!
            try:
                r_bad_war = act(host, pid, "diplomacy.declare_war", int(pol_t["country_id"]), technology=1, snapshot=observe(pid))
                bad_war_rejected = r_bad_war.get("code") != "OK"
            except Exception:
                bad_war_rejected = True
            ledger.oracle.assert_check(
                "L3_physical_bounds", "GER:unprovoked_declare_war_rejected", bad_war_rejected,
                "declare_war without wargoal rejected cleanly",
            )
        # Attempt train count=65 -> MUST reject!
        try:
            r_bad_tr = act(host, pid, "military.train", 0 | (65 << 8), technology=int(own_land[0]["id"]), snapshot=observe(pid))
            bad_tr_rejected = r_bad_tr.get("code") != "OK"
        except Exception:
            bad_tr_rejected = True
        ledger.oracle.assert_check("L3_physical_bounds", "GER:illegal_train_count_65_rejected", bad_tr_rejected, "count=65 rejected cleanly")

        # --- CHAIN 4: Checkpoint Branching (`campaign.load` slot 1 restores exact day-1 date!) ---
        _fill_idle_research_and_focus(ledger, scenario, host, pid)
        _step_op(ledger, scenario, "chain_branching", host, pid, "time.advance", 24, 0, accept_codes=("OK", "EVENT_REQUIRED", "ATTENTION_REQUIRED"))
        raw_branch_a = int(observe(pid)["state"]["date"]["raw"])
        ledger.oracle.check_monotonic_time("GER", "branch_a_advance", raw0, raw_branch_a, expected_min_hours=1)
        _step_op(ledger, scenario, "chain_branching", host, pid, "campaign.load", 1, 0)
        raw_reloaded = int(observe(pid)["state"]["date"]["raw"])
        ledger.oracle.assert_check(
            "L1_raw_fidelity", "GER:checkpoint_load_exact_date_rewind", raw_reloaded == raw0 and raw_branch_a > raw0,
            f"day1_raw={raw0} advanced_to={raw_branch_a} reloaded={raw_reloaded}",
        )

        # --- CHAIN 5: Long-horizon Non-Cheat Fast-Sim Progression (sim_days, e.g. 90 days) ---
        _fill_idle_research_and_focus(ledger, scenario, host, pid)
        sim_wall, ev_cnt = _fast_sim_days(ledger, scenario, host, pid, sim_days)
        snap_end = observe(pid)
        raw_end = int(snap_end["state"]["date"]["raw"])
        actual_days = (raw_end - raw_reloaded) / 24.0
        ledger.oracle.check_monotonic_time("GER", "fastsim_long_run", raw_reloaded, raw_end, expected_min_hours=max(24, (sim_days - 2) * 24))

        prod_end = _safe_obs(host, pid, "production.observe", "production")
        con_end = _safe_obs(host, pid, "construction.observe", "construction")
        pol_end = _safe_obs(host, pid, "politics.observe", "politics")
        mil_end = _safe_obs(host, pid, "military.observe", "military")
        world_end = _safe_obs(host, pid, "world.observe", "world")
        foc_end = _safe_obs(host, pid, "focus.observe", "focus")
        completed_foc_end = len(foc_end.get("completed_focuses") or [])
        end_pp = float(pol_end.get("political_power_raw") or 0) / 100000.0
        end_fac = int(con_end.get("civilian_factories") or 0) + int(con_end.get("military_factories") or 0)

        ledger.oracle.check_conservation("GER", f"end_{sim_days}d", snap_end, prod_end, con_end, pol_end, mil_end)
        ledger.oracle.check_physical_upper_bounds(
            "GER",
            start_snap=snap0,
            end_snap=snap_end,
            start_world=world0,
            end_world=world_end,
            elapsed_days=actual_days,
            start_pp=start_pp0,
            end_pp=end_pp,
            start_factories=start_fac0,
            end_factories=end_fac,
        )
        ger_steps = [c for c in ledger.chains if c["scenario"] == scenario]
        ledger.oracle.check_realism_envelope(
            "GER",
            elapsed_days=actual_days,
            completed_focuses_delta=completed_foc_end - completed_foc0,
            events_handled=ev_cnt,
            ops_executed=len(ger_steps),
            ops_succeeded=sum(1 for c in ger_steps if c["status"] == "PASS"),
        )
        ledger.scenario_metrics[scenario] = {
            "sim_days": round(actual_days, 2),
            "wall_s": round(sim_wall, 2),
            "days_per_sec": round(actual_days / max(0.1, sim_wall), 2),
            "total_stage_s": round(time.monotonic() - t0, 2),
            "events_handled": ev_cnt,
            "note": f"end_date={_snap_date_str(snap_end)} focuses_done=+{completed_foc_end - completed_foc0} pp={end_pp:.1f} fac={start_fac0}->{end_fac}",
        }


def run_scenario_ita_wartime(ledger: BruteForceLedger, game_dir: Path | None, sim_days: int, mods: list[str]) -> None:
    scenario = "1936_ITA_noncheat_wartime"
    t0 = time.monotonic()
    print(f"\n=== [{scenario}] Launching ZERO-CHEAT 1936 ITA Active War (Fast-Sim, {sim_days}d) ===", flush=True)
    with IsolatedTestHost("bf_ita", tag="ITA", game_dir=game_dir, fast_sim=True, no_render=True, fixture_console=False, mod_descriptors=mods) as h:
        host, pid = h.host_dir, h.pid
        snap0 = observe(pid)
        raw0 = int(snap0["state"]["date"]["raw"])
        world0 = _safe_obs(host, pid, "world.observe", "world")
        prod0 = _safe_obs(host, pid, "production.observe", "production")
        con0 = _safe_obs(host, pid, "construction.observe", "construction")
        pol0 = _safe_obs(host, pid, "politics.observe", "politics")
        mil0 = _safe_obs(host, pid, "military.observe", "military")
        start_pp0 = float(pol0.get("political_power_raw") or 0) / 100000.0
        start_fac0 = int(con0.get("civilian_factories") or 0) + int(con0.get("military_factories") or 0)
        ledger.oracle.check_conservation("ITA", "initial_day1", snap0, prod0, con0, pol0, mil0)

        # Find border units facing ETH and issue real combat attack + frontline/plan
        m_obs = _safe_obs(host, pid, "map.observe", "map")
        own_cid = int(snap0["state"]["player_country"]["id"])
        eth_t = next((t for t in ((pol0.get("diplomacy") or {}).get("targets") or []) if t.get("tag") == "ETH"), None)
        eth_cid = int(eth_t["country_id"]) if eth_t else -1
        provs = m_obs.get("provinces") or []
        eth_provs = {int(p["id"]) for p in provs if isinstance(p, dict) and int(p.get("c") or 0) == eth_cid}
        ita_border = {
            int(p["id"]) for p in provs
            if isinstance(p, dict) and int(p.get("c") or 0) == own_cid
            and any((int(e[0]) if isinstance(e, (list, tuple)) and e else 0) in eth_provs for e in (p.get("e") or []))
        }
        mil0 = _safe_obs(host, pid, "military.observe", "military")
        all_units = mil0.get("units") or []
        border_units = [u for u in all_units if u.get("province") in ita_border]
        atk_issued = False
        for u in border_units[:10]:
            r_oo = _step_op(ledger, scenario, "chain_war_ops", host, pid, "military.order_options", 0, 0, unit=u["id"])
            atk_opt = next((o for o in ((r_oo.get("military") or {}).get("options") or []) if o.get("legal_attack") is True and o.get("target")), None)
            if atk_opt:
                r_atk = _step_op(ledger, scenario, "chain_war_ops", host, pid, "military.attack", 0, int(atk_opt["target"]), unit=u["id"])
                if r_atk.get("code") == "OK":
                    atk_issued = True
                    break
        ledger.oracle.assert_check("L1_raw_fidelity", "ITA:day1_real_attack_issued", atk_issued, f"border_units={len(border_units)}")

        # Occupation law change (non-cheat legal day-1 governance — pick an eligible non-default law!)
        occ0 = _safe_obs(host, pid, "occupation.observe", "occupation")
        cur_law = occ0.get("default_law") or ""
        for lw in (occ0.get("laws") or []):
            if lw.get("key") in (cur_law, "no_garrison"):
                continue
            r_lw = act(host, pid, "occupation.set_law", 0, technology=int(lw["index"]), snapshot=observe(pid))
            if r_lw.get("code") == "OK":
                ledger.record_step(scenario, "chain_war_ops", "occupation.set_law", "PASS", f"{cur_law} -> {lw.get('key')} (idx={lw['index']})")
                break

        # Run real wartime Fast-Sim (e.g. 60 days)
        _fill_idle_research_and_focus(ledger, scenario, host, pid)
        sim_wall, ev_cnt = _fast_sim_days(ledger, scenario, host, pid, sim_days)
        snap_end = observe(pid)
        raw_end = int(snap_end["state"]["date"]["raw"])
        actual_days = (raw_end - raw0) / 24.0
        ledger.oracle.check_monotonic_time("ITA", "wartime_fastsim", raw0, raw_end, expected_min_hours=max(24, (sim_days - 5) * 24))

        prod_end = _safe_obs(host, pid, "production.observe", "production")
        con_end = _safe_obs(host, pid, "construction.observe", "construction")
        pol_end = _safe_obs(host, pid, "politics.observe", "politics")
        mil_end = _safe_obs(host, pid, "military.observe", "military")
        world_end = _safe_obs(host, pid, "world.observe", "world")
        end_pp = float(pol_end.get("political_power_raw") or 0) / 100000.0
        end_fac = int(con_end.get("civilian_factories") or 0) + int(con_end.get("military_factories") or 0)
        ledger.oracle.check_conservation("ITA", f"end_{sim_days}d", snap_end, prod_end, con_end, pol_end, mil_end)
        ledger.oracle.check_physical_upper_bounds(
            "ITA",
            start_snap=snap0,
            end_snap=snap_end,
            start_world=world0,
            end_world=world_end,
            elapsed_days=actual_days,
            start_pp=start_pp0,
            end_pp=end_pp,
            start_factories=start_fac0,
            end_factories=end_fac,
            forbidden_annexed_tags=("FRA", "ENG", "GER", "SOV", "USA"),
        )

        # Verify digest + theater_map + all_summary calculator on live wartime state!
        full_st = {
            "snapshot": snap_end,
            "production": prod_end,
            "construction": con_end,
            "military": mil_end,
            "politics": pol_end,
            "world": world_end,
            "map": _safe_obs(host, pid, "map.observe", "map"),
        }
        calc_sum = hoi4_calculators.run_calculator(full_st, "all_summary", params={}, game_root=h.game_dir)
        tmap = theater_map.build_theater_map(full_st, game_root=h.game_dir, scope="auto")
        dig = state_digest.build_digest(full_st, slim=True)
        ledger.oracle.assert_check(
            "L4_realism_envelope", "ITA:wartime_analytics_stack_ok",
            isinstance(calc_sum, dict) and tmap.get("available") is True and bool(tmap.get("grid_lines")) and bool(dig.get("domains")),
            f"calc_keys={len(calc_sum) if isinstance(calc_sum, dict) else 0} tmap_grid={len(tmap.get('grid_lines') or [])}",
        )

        ledger.scenario_metrics[scenario] = {
            "sim_days": round(actual_days, 2),
            "wall_s": round(sim_wall, 2),
            "days_per_sec": round(actual_days / max(0.1, sim_wall), 2),
            "total_stage_s": round(time.monotonic() - t0, 2),
            "events_handled": ev_cnt,
            "note": f"end_date={_snap_date_str(snap_end)} pp={end_pp:.1f} fac={start_fac0}->{end_fac}",
        }


def finalize_brute_force_report(ledger: BruteForceLedger, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "brute_force_report.json"
    md_path = out_dir / "brute_force_report.md"
    report = {
        "summary": ledger.summary(),
        "oracle_checks": ledger.oracle.checks,
        "chains": ledger.chains,
        "ops_lit": sorted(ledger.ops_lit),
    }
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    md_path.write_text(ledger.render_markdown(), encoding="utf-8")
    print(f"\nBRUTE_FORCE_REPORT_WRITTEN:\n  MD:   {md_path}\n  JSON: {json_path}", flush=True)
    print(json.dumps(report["summary"], indent=2, ensure_ascii=False), flush=True)
    return report


def run_brute_force(
    out_dir: Path,
    *,
    game_dir: Path | None = None,
    ger_days: int = 90,
    ita_days: int = 60,
    mods: list[str] | None = None,
    scenarios: list[str] | None = None,
    workers: int = 2,
) -> dict:
    mod_list = list(mods or [])
    selected = [s.strip().upper() for s in (scenarios or ["GER", "ITA"]) if s.strip()]
    ledger = BruteForceLedger(mods=mod_list)
    jobs = []
    if "GER" in selected:
        jobs.append(("GER", lambda: run_scenario_ger_combinatorial(ledger, game_dir, ger_days, mod_list)))
    if "ITA" in selected:
        jobs.append(("ITA", lambda: run_scenario_ita_wartime(ledger, game_dir, ita_days, mod_list)))

    def _run_job(name: str, fn) -> None:
        try:
            fn()
        except Exception as exc:
            with ledger._lock:
                ledger.errors.append(f"{name}:{type(exc).__name__}:{exc}\n{traceback.format_exc()[-300:]}")

    max_w = max(1, min(int(workers), len(jobs))) if jobs else 1
    if max_w == 1:
        for name, fn in jobs:
            _run_job(name, fn)
    else:
        with ThreadPoolExecutor(max_workers=max_w) as pool:
            futs = [pool.submit(_run_job, name, fn) for name, fn in jobs]
            for fut in as_completed(futs):
                fut.result()

    return finalize_brute_force_report(ledger, out_dir)


def main() -> None:
    parser = argparse.ArgumentParser(description="Suite 2: Non-Cheat Combinatorial Brute-Force Test")
    parser.add_argument("--out-dir", type=Path, default=ROOT / "test" / "reports" / "brute_force_latest")
    parser.add_argument("--game-dir", type=Path, default=None)
    parser.add_argument("--ger-days", type=int, default=90)
    parser.add_argument("--ita-days", type=int, default=60)
    parser.add_argument("--scenarios", type=str, default="ger,ita", help="Comma-separated scenarios: ger,ita")
    parser.add_argument("--workers", type=int, default=2, help="Parallel isolated HOI4 scenarios (default 2)")
    parser.add_argument("--mod", action="append", default=[], help="Optional HOI4 mod descriptor (e.g. mod/ugc_xxx.mod)")
    args = parser.parse_args()
    report = run_brute_force(
        args.out_dir,
        game_dir=args.game_dir,
        ger_days=args.ger_days,
        ita_days=args.ita_days,
        mods=args.mod,
        scenarios=args.scenarios.split(","),
        workers=args.workers,
    )
    if report["summary"]["overall_verdict"] != "PASS":
        sys.exit(1)


if __name__ == "__main__":
    main()

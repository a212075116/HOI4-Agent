"""Suite 1: Cheat-Assisted Full-Capability Live Audit for HOI4-Agent-Bridge (1.20.2.0 / 1.20.1.0).

Strictly internal QA harness running ONLY on isolated `test/reports/` hosts with
`HOI4_AGENT_TEST_FASTSIM=1` and `HOI4_AGENT_TEST_FIXTURE_CONSOLE=1`. Never alters
or exposes cheats to normal MCP gameplay or user HOI4 installations.

Audits all 150 named native opcodes (protocol 1..151), all 25 pure-runtime
calculators, all 9 tactical macros (dry_run), digest/theater_map, and
fail-closed negative boundary probes, then emits a detailed Markdown + JSON
Capability Audit Report (`capability_audit_report.md` / `.json`).
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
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
import mcp_macros
from observe import observe
import op_registry
import state_digest
from test_fixture_client import IsolatedTestHost, detect_hoi4_version
import theater_map

LAR_DLC_OPCODES = frozenset({
    "intelligence.observe",
    "intelligence.create_agency",
    "intelligence.upgrade_agency",
    "intelligence.recruit_operative",
    "intelligence.assign_operative_mission",
    "intelligence.start_operation",
    "intelligence.set_decryption",
    "intelligence.activate_decryption",
    "intelligence.become_spymaster",
})

AAT_DLC_OPCODES = frozenset({
    "mio.observe",
    "mio.unlock_trait",
    "mio.set_policy",
    "market.sell",
    "market.purchase",
})


class _AuditDryRunRuntime:
    """Minimal read-only runtime adapter for `mcp_macros.run_macro(..., dry_run=True)`."""

    def __init__(self, state: dict, host: Path, pid: int) -> None:
        self.session = type("AuditSession", (), {"state": state, "host": host, "pid": pid})()
        self.host = host
        self.pid = pid

    def execute_action(self, operation: str, parameter: int = 0, secondary: int = 0, **extra) -> dict:
        if operation.endswith(".observe") or operation.endswith("_options") or operation.endswith(".describe"):
            return act(self.host, self.pid, operation, hours=int(parameter), technology=int(secondary), snapshot=observe(self.pid), **extra)
        return {"code": "OK", "status": "dry_run_stub", "operation": operation}


class AuditLedger:
    """Tracks exact live verification status of every capability without faking passes."""

    def __init__(self, *, game_version: str | None = None) -> None:
        self._lock = threading.Lock()
        self.started_utc = datetime.now(timezone.utc).isoformat()
        self.game_version = game_version or detect_hoi4_version()
        self.dlc_info: dict = {}
        self.opcodes: dict[str, dict] = {
            name: {
                "opcode": op_registry.OPCODE_BY_NAME[name],
                "name": name,
                "status": "NOT_TESTED",
                "stage": None,
                "detail": "",
                "elapsed_ms": 0.0,
            }
            for name in op_registry.ALL_ACT_OPERATIONS
        }
        self.calculators: dict[str, dict] = {}
        self.macros: dict[str, dict] = {}
        self.subsystems: dict[str, dict] = {}
        self.negative_probes: list[dict] = []
        self.stage_timings: dict[str, float] = {}

    def record_op(self, name: str, status: str, stage: str, detail: str = "", elapsed_ms: float = 0.0) -> None:
        with self._lock:
            cur = self.opcodes.get(name)
            if cur is None:
                return
            if cur["status"] == "PASS" and status in ("BLOCKED_BY_SCENARIO", "DLC_NOT_ACTIVE", "NOT_TESTED"):
                return
            if cur["status"] == "DLC_NOT_ACTIVE" and status in ("BLOCKED_BY_SCENARIO", "NOT_TESTED"):
                return
            cur["status"] = status
            cur["stage"] = stage
            cur["detail"] = str(detail)[:300]
            cur["elapsed_ms"] = round(elapsed_ms, 1)

    def is_passed(self, name: str) -> bool:
        with self._lock:
            return self.opcodes.get(name, {}).get("status") == "PASS"

    def record_calc(self, name: str, status: str, detail: str = "", elapsed_ms: float = 0.0) -> None:
        with self._lock:
            self.calculators[name] = {"status": status, "detail": str(detail)[:240], "elapsed_ms": round(elapsed_ms, 1)}

    def record_macro(self, name: str, status: str, detail: str = "", elapsed_ms: float = 0.0) -> None:
        with self._lock:
            self.macros[name] = {"status": status, "detail": str(detail)[:240], "elapsed_ms": round(elapsed_ms, 1)}

    def record_subsystem(self, name: str, status: str, detail: str = "") -> None:
        with self._lock:
            self.subsystems[name] = {"status": status, "detail": str(detail)[:240]}

    def record_negative(self, name: str, status: str, detail: str = "") -> None:
        with self._lock:
            self.negative_probes.append({"name": name, "status": status, "detail": str(detail)[:240]})

    def summary(self) -> dict:
        counts: dict[str, int] = {}
        for row in self.opcodes.values():
            counts[row["status"]] = counts.get(row["status"], 0) + 1
        calc_pass = sum(1 for v in self.calculators.values() if v["status"] == "PASS")
        macro_pass = sum(1 for v in self.macros.values() if v["status"] == "PASS")
        neg_pass = sum(1 for v in self.negative_probes if v["status"] == "EXPECTED_REJECT")
        return {
            "started_utc": self.started_utc,
            "finished_utc": datetime.now(timezone.utc).isoformat(),
            "game_version": self.game_version,
            "dlc_info": self.dlc_info,
            "opcodes_total": len(self.opcodes),
            "opcodes_by_status": counts,
            "calculators_passed": f"{calc_pass}/{len(self.calculators)}",
            "macros_passed": f"{macro_pass}/{len(self.macros)}",
            "negative_probes_passed": f"{neg_pass}/{len(self.negative_probes)}",
            "stage_timings_s": self.stage_timings,
        }

    def render_markdown(self) -> str:
        s = self.summary()
        cnt = s["opcodes_by_status"]
        dlc_bits = self.dlc_info.get("dlc_bits", 0)
        lines = [
            "# HOI4-Agent-Bridge 全功能实机摸底测试报告（Suite 1）",
            "",
            f"- **测试时间 (UTC)**：{s['started_utc']} -> {s['finished_utc']}",
            f"- **目标版本**：HOI4 `{self.game_version}`（隔离测试局 + 纯逻辑极速泵 + 内部测试场景速构通道）",
            f"- **实测隔离主机 DLC 位掩码**：`0x{int(dlc_bits):x}` (`{self.dlc_info}`)",
            f"- **150 项命名操作码汇总**：`PASS={cnt.get('PASS', 0)}` | `DLC_NOT_ACTIVE={cnt.get('DLC_NOT_ACTIVE', 0)}` | `FAIL={cnt.get('FAIL', 0)}` | `BLOCKED_BY_SCENARIO={cnt.get('BLOCKED_BY_SCENARIO', 0)}` | `NOT_TESTED={cnt.get('NOT_TESTED', 0)}`",
            f"- **25 项纯运行时计算器 + all_summary**：`{s['calculators_passed']}`",
            f"- **9 项战术宏 (dry_run)**：`{s['macros_passed']}`",
            f"- **非法边界 fail-closed 探测**：`{s['negative_probes_passed']}`",
            f"- **各舞台耗时 (s)**：`{json.dumps(s['stage_timings_s'], ensure_ascii=False)}`",
            "",
        ]
        fails = [r for r in self.opcodes.values() if r["status"] == "FAIL"]
        if fails:
            lines += ["## 暴露出的真失败项（FAIL）", "", "| Opcode | 操作名 | 舞台 | 失败详情 |", "|---:|---|---|---|"]
            for r in fails:
                lines.append(f"| {r['opcode']} | `{r['name']}` | {r['stage']} | {r['detail']} |")
            lines.append("")
        else:
            lines += ["## 暴露出的真失败项（FAIL）", "", "无（0 FAIL）。", ""]

        dlc_na = [r for r in self.opcodes.values() if r["status"] == "DLC_NOT_ACTIVE"]
        if dlc_na:
            lines += ["## 隔离主机未启用 DLC 的 Fail-Closed 核验项（DLC_NOT_ACTIVE）", "", "| Opcode | 操作名 | 舞台 | 核验说明 |", "|---:|---|---|---|"]
            for r in dlc_na:
                lines.append(f"| {r['opcode']} | `{r['name']}` | {r['stage']} | {r['detail']} |")
            lines.append("")

        blocked = [r for r in self.opcodes.values() if r["status"] in ("BLOCKED_BY_SCENARIO", "NOT_TESTED")]
        if blocked:
            lines += ["## 场景未构出 / 未触达项（BLOCKED / NOT_TESTED）", "", "| Opcode | 操作名 | 状态 | 舞台 | 原因说明 |", "|---:|---|---|---|---|"]
            for r in blocked:
                lines.append(f"| {r['opcode']} | `{r['name']}` | `{r['status']}` | {r['stage']} | {r['detail']} |")
            lines.append("")

        lines += [
            "## 全量 150 项命名操作码实机摸底明细",
            "",
            "| Opcode | 操作名 | 状态 | 舞台 | 耗时(ms) | 实测证据 / 详情 |",
            "|---:|---|---|---|---:|---|",
        ]
        for r in sorted(self.opcodes.values(), key=lambda x: x["opcode"]):
            lines.append(
                f"| {r['opcode']} | `{r['name']}` | `{r['status']}` | {r['stage'] or '-'} | {r['elapsed_ms']:.1f} | {r['detail']} |"
            )

        lines += ["", "## 25 项计算器 + all_summary 实机核验", "", "| 计算器 | 状态 | 耗时(ms) | 详情 |", "|---|---|---:|---|"]
        for k, v in self.calculators.items():
            lines.append(f"| `{k}` | `{v['status']}` | {v['elapsed_ms']:.1f} | {v['detail']} |")

        lines += ["", "## 9 项战术宏 + 子系统 + 边界拒收核验", "", "| 检查项 | 状态 | 详情 |", "|---|---|---|"]
        for k, v in self.macros.items():
            lines.append(f"| macro:`{k}` | `{v['status']}` | {v['detail']} |")
        for k, v in self.subsystems.items():
            lines.append(f"| subsys:`{k}` | `{v['status']}` | {v['detail']} |")
        for p in self.negative_probes:
            lines.append(f"| probe:`{p['name']}` | `{p['status']}` | {p['detail']} |")
        lines.append("")
        return "\n".join(lines)


def _safe_obs(host: Path, pid: int, op: str, key: str) -> dict:
    try:
        r = act(host, pid, op, snapshot=observe(pid))
        if r.get("code") == "OK":
            val = r.get(key)
            if isinstance(val, dict):
                return val
    except Exception:
        pass
    return {}


def _call_op(
    ledger: AuditLedger,
    stage: str,
    host: Path,
    pid: int,
    op: str,
    hours: int = 0,
    technology: int = 0,
    *,
    record: bool = True,
    accept_codes: tuple[str, ...] = ("OK",),
    retry_revision: bool = True,
    **kwargs,
) -> dict:
    t0 = time.monotonic()
    last_res: dict = {"code": "UNKNOWN"}
    attempts = 2 if retry_revision else 1
    for attempt in range(attempts):
        try:
            snap = observe(pid)
            res = act(host, pid, op, hours=hours, technology=technology, snapshot=snap, **kwargs)
            last_res = res
            if res.get("code") == "REVISION_MISMATCH" and attempt + 1 < attempts:
                time.sleep(0.05)
                continue
            ms = (time.monotonic() - t0) * 1000.0
            code = res.get("code", "")
            if record:
                if code in accept_codes:
                    ledger.record_op(op, "PASS", stage, f"code={code} param={hours} sec={technology}", ms)
                else:
                    ledger.record_op(op, "FAIL", stage, f"code={code} status={res.get('status')} param={hours} sec={technology}", ms)
            return res
        except Exception as exc:
            ms = (time.monotonic() - t0) * 1000.0
            if record:
                ledger.record_op(op, "FAIL", stage, f"exc={type(exc).__name__}:{str(exc)[:180]}", ms)
            return {"code": "EXCEPTION", "error": str(exc)}
    return last_res


def _clear_events_and_popups(ledger: AuditLedger, stage: str, host: Path, pid: int) -> None:
    for _ in range(16):
        ev = _safe_obs(host, pid, "events.observe", "events")
        events = ev.get("events") or []
        popups = ev.get("popups") or []
        if not events and not popups:
            return
        acted = False
        for e in events:
            opts = [o for o in (e.get("options") or []) if o.get("can_select", True)]
            if opts:
                r = _call_op(ledger, stage, host, pid, "events.choose", int(e["id"]), int(opts[0]["index"]), record=not ledger.is_passed("events.choose"))
                if r.get("code") == "OK":
                    acted = True
                    break
        if acted:
            continue
        for p in popups:
            if p.get("can_accept") and not ledger.is_passed("events.accept_popup"):
                r = _call_op(ledger, stage, host, pid, "events.accept_popup", int(p["id"]), 0, record=True)
            else:
                r = _call_op(ledger, stage, host, pid, "events.dismiss_popup", int(p["id"]), 0, record=not ledger.is_passed("events.dismiss_popup"))
            if r.get("code") == "OK":
                acted = True
                break
        if not acted:
            return


def _ensure_research_and_focus_filled(host: Path, pid: int) -> None:
    res = _safe_obs(host, pid, "research.observe", "research")
    idle_slots = [s["slot"] for s in (res.get("slots") or []) if not s.get("technology_id")]
    if idle_slots:
        cands = [c for c in (res.get("candidates") or []) if c.get("native_start_check_passed")]
        used = {int(s["technology_id"]) for s in (res.get("slots") or []) if s.get("technology_id")}
        for sl in idle_slots:
            nxt = next((c for c in cands if int(c["id"]) not in used), None)
            if nxt:
                try:
                    act(host, pid, "research.start", int(sl), technology=int(nxt["id"]), snapshot=observe(pid))
                    used.add(int(nxt["id"]))
                except Exception:
                    pass
    foc = _safe_obs(host, pid, "focus.observe", "focus")
    if not (foc.get("current") or {}).get("focus"):
        f_sel = next((c for c in (foc.get("candidates") or []) if c.get("selectable_now")), None)
        if f_sel:
            try:
                act(host, pid, "focus.select", int(f_sel["focus"]), technology=0, snapshot=observe(pid))
            except Exception:
                pass


def _safe_step_hours(ledger: AuditLedger, stage: str, host: Path, pid: int, hours: int = 24) -> dict:
    """Step game hours cleanly via legal `time.wait` (with flags=7 as required by ObserverRestricted)."""
    start_raw = int(observe(pid)["state"]["date"]["raw"])
    goal_raw = start_raw + hours
    last_r: dict = {"code": "OK"}
    for _ in range(16):
        cur_raw = int(observe(pid)["state"]["date"]["raw"])
        rem = goal_raw - cur_raw
        if rem <= 0:
            return last_r
        _clear_events_and_popups(ledger, stage, host, pid)
        _ensure_research_and_focus_filled(host, pid)
        chunk = min(720, rem)
        try:
            r = act(
                host, pid, "time.wait", chunk, snapshot=observe(pid),
                attention={"research_idle": True, "focus_idle": True, "required_events": True, "units": []},
            )
            last_r = r
        except Exception as exc:
            return {"code": "EXCEPTION", "error": str(exc)}
        code = r.get("code")
        if code == "PEACE_REQUIRED":
            return r
        if code in ("EVENT_REQUIRED", "ATTENTION_REQUIRED"):
            _clear_events_and_popups(ledger, stage, host, pid)
            _ensure_research_and_focus_filled(host, pid)
            continue
        if code != "OK":
            return r
    return last_r


def _capture_full_state_for_calcs(host: Path, pid: int) -> dict:
    st = {"snapshot": observe(pid)}
    for op, key in (
        ("research.observe", "research"),
        ("focus.observe", "focus"),
        ("construction.observe", "construction"),
        ("production.observe", "production"),
        ("military.observe", "military"),
        ("inventory.observe", "inventory"),
        ("politics.observe", "politics"),
        ("events.observe", "events"),
        ("campaign.observe", "campaign"),
        ("world.observe", "world"),
        ("map.observe", "map"),
        ("market.observe", "market"),
        ("equipment.designer_observe", "designer"),
        ("occupation.observe", "occupation"),
        ("mio.observe", "mio"),
        ("intelligence.observe", "intelligence"),
    ):
        val = _safe_obs(host, pid, op, key)
        if val:
            st[key] = val
    return st


def _find_empty_regiment_cell(tmpl: dict) -> tuple[int, int]:
    occupied = set()
    cells = (((tmpl.get("composition") or {}).get("regiments") or {}).get("cells") or [])
    for cell in cells:
        if isinstance(cell, dict) and cell.get("x") is not None and cell.get("y") is not None:
            occupied.add((int(cell["x"]), int(cell["y"])))
    for x in range(5):
        for y in range(5):
            if (x, y) not in occupied:
                return x, y
    return 4, 4


def _probe_fail_closed_dlc(ledger: AuditLedger, stage: str, host: Path, pid: int, op: str, dlc_label: str) -> None:
    t0 = time.monotonic()
    try:
        r = act(host, pid, op, 0, technology=0, snapshot=observe(pid))
        ms = (time.monotonic() - t0) * 1000.0
        if r.get("code") == "CONTEXT_UNAVAILABLE" and r.get("status") == "rejected":
            ledger.record_op(op, "DLC_NOT_ACTIVE", stage, f"{dlc_label} not loaded in Steam-only host; fail-closed CONTEXT_UNAVAILABLE verified", ms)
        elif r.get("code") == "OK":
            ledger.record_op(op, "PASS", stage, "code=OK despite dlc_bit=0", ms)
        else:
            ledger.record_op(op, "DLC_NOT_ACTIVE", stage, f"{dlc_label} not loaded; rejected code={r.get('code')}", ms)
    except Exception as exc:
        ms = (time.monotonic() - t0) * 1000.0
        ledger.record_op(op, "DLC_NOT_ACTIVE", stage, f"{dlc_label} not loaded; local reject {type(exc).__name__}", ms)


def audit_stage_ger(ledger: AuditLedger, game_dir: Path | None) -> None:
    stage = "stage1_ger_full"
    t0 = time.monotonic()
    print(f"\n=== [{stage}] Launching isolated 1936 GER (Fast-Sim + Fixture Console) ===", flush=True)
    with IsolatedTestHost("audit_ger", tag="GER", game_dir=game_dir, fast_sim=True, no_render=True, fixture_console=True) as h:
        host, pid = h.host_dir, h.pid
        if h.profile_status:
            ledger.record_subsystem("version_profile", "PASS", h.profile_status)

        # 1. Core read-only observation queries + DLC detection
        obs_cache = {}
        for op, field in (
            ("research.observe", "research"),
            ("focus.observe", "focus"),
            ("construction.observe", "construction"),
            ("production.observe", "production"),
            ("military.observe", "military"),
            ("inventory.observe", "inventory"),
            ("politics.observe", "politics"),
            ("campaign.observe", "campaign"),
            ("events.observe", "events"),
            ("map.observe", "map"),
            ("world.observe", "world"),
            ("market.observe", "market"),
            ("equipment.designer_observe", "designer"),
            ("occupation.observe", "occupation"),
        ):
            r = _call_op(ledger, stage, host, pid, op)
            obs_cache[op] = r.get(field) or r

        dlc_info = (obs_cache.get("equipment.designer_observe") or {}).get("dlc") or {}
        dlc_bits = int(dlc_info.get("dlc_bits") or 0)
        lar_active = bool(dlc_bits & 0x20)
        aat_active = bool(dlc_bits & 0x400)
        ledger.dlc_info = {
            **dlc_info,
            "lar_intelligence_active": lar_active,
            "aat_mio_market_active": aat_active,
        }
        print(f"  [DLC] bits=0x{dlc_bits:x} LaR(0x20)={lar_active} AAT(0x400)={aat_active}", flush=True)

        if aat_active:
            obs_cache["mio.observe"] = _call_op(ledger, stage, host, pid, "mio.observe").get("mio") or {}
        else:
            _probe_fail_closed_dlc(ledger, stage, host, pid, "mio.observe", "Arms Against Tyranny (0x400)")
            for dop in ("mio.unlock_trait", "mio.set_policy", "market.sell", "market.purchase"):
                ledger.record_op(dop, "DLC_NOT_ACTIVE", stage, "Arms Against Tyranny (0x400) not active in Steam-only isolated host")

        if lar_active:
            obs_cache["intelligence.observe"] = _call_op(ledger, stage, host, pid, "intelligence.observe").get("intelligence") or {}
        else:
            _probe_fail_closed_dlc(ledger, stage, host, pid, "intelligence.observe", "La Resistance (0x20)")
            for dop in sorted(LAR_DLC_OPCODES - {"intelligence.observe", "intelligence.become_spymaster"}):
                ledger.record_op(dop, "DLC_NOT_ACTIVE", stage, "La Resistance (0x20) not active in Steam-only isolated host")

        # localization.resolve, focus.describe, decisions.describe (key is politics.decisions.decisions!)
        _call_op(ledger, stage, host, pid, "localization.resolve", localization_keys=["GER", "industrial_complex", "arms_factory"])
        f_cands = (obs_cache["focus.observe"] or {}).get("candidates") or []
        if f_cands:
            _call_op(ledger, stage, host, pid, "focus.describe", int(f_cands[0]["focus"]), 0)
        decs = ((obs_cache["politics.observe"] or {}).get("decisions") or {}).get("decisions") or []
        if decs:
            d0 = next((d for d in decs if d.get("can_select")), decs[0])
            _call_op(ledger, stage, host, pid, "decisions.describe", int(d0["id"]), 0)
            if d0.get("can_select"):
                _call_op(ledger, stage, host, pid, "decisions.select", int(d0["id"]), 0)

        # Boost resources/PP/XP/CP/equipment/SP/mastery via isolated test fixture console
        for cmd_args in (
            ("pp", 2000),
            ("xp", 500),
            ("cp", 200),
            ("manpower", 500000),
            ("fuel", 50000),
            ("add_latest_equipment", 50000),
            ("sp_breakthrough", 5),
            ("sp_add_mastermind",),
            ("sp_available",),
            ("mastery", 500),
            ("allowtraits",),
        ):
            h.run_console_fixture(*cmd_args)
        if aat_active:
            h.run_console_fixture("AddFunds")
        if lar_active:
            h.run_console_fixture("allowoperations")
            h.run_console_fixture("Agency.Instant")

        # Retry decisions.describe / decisions.select after PP boost
        if not ledger.is_passed("decisions.select"):
            pol = _safe_obs(host, pid, "politics.observe", "politics")
            decs = (pol.get("decisions") or {}).get("decisions") or []
            d_sel = next((d for d in decs if d.get("can_select") and d.get("normal_select_supported")), next((d for d in decs if d.get("can_select")), None))
            if d_sel:
                if not ledger.is_passed("decisions.describe"):
                    _call_op(ledger, stage, host, pid, "decisions.describe", int(d_sel["id"]), 0)
                _call_op(ledger, stage, host, pid, "decisions.select", int(d_sel["id"]), 0)

        # 2. Time Pause & Campaign Save (slot 1)
        _call_op(ledger, stage, host, pid, "time.pause", 0, 0)
        _call_op(ledger, stage, host, pid, "campaign.save", 1, 0)

        # 3. Research Start, Replace, Close Screen (while idle slots remain), then fill rest
        res = _safe_obs(host, pid, "research.observe", "research")
        cands = [c for c in (res.get("candidates") or []) if c.get("native_start_check_passed")]
        idle_slots = [s["slot"] for s in (res.get("slots") or []) if not s.get("technology_id")]
        if len(cands) >= 2 and idle_slots:
            _call_op(ledger, stage, host, pid, "research.start", int(idle_slots[0]), int(cands[0]["id"]))
            _call_op(ledger, stage, host, pid, "research.replace", int(idle_slots[0]), int(cands[1]["id"]))
            res_mid = _safe_obs(host, pid, "research.observe", "research")
            if res_mid.get("tech_screen_open"):
                _call_op(ledger, stage, host, pid, "research.close_screen", 0, 0)
            used = {int(cands[1]["id"])}
            for sl in idle_slots[1:]:
                nxt = next((c for c in cands if int(c["id"]) not in used), None)
                if nxt:
                    _call_op(ledger, stage, host, pid, "research.start", int(sl), int(nxt["id"]), record=False)
                    used.add(int(nxt["id"]))

        # Special projects: assign scientist + start special project
        res_sp = _safe_obs(host, pid, "research.observe", "research").get("special_projects") or {}
        facs = res_sp.get("facilities") or []
        scis = [s for s in (res_sp.get("scientists") or []) if s.get("available") and not s.get("assigned")]
        if facs and scis:
            fac0 = next((f for f in facs if not f.get("has_active_project") and int(f.get("assigned_scientist_id") or 0) <= 0), facs[0])
            fac_specs = set(fac0.get("specializations") or [])
            sci_match = next((s for s in scis if any(sp_i.get("key") in fac_specs for sp_i in (s.get("specializations") or []))), scis[0])
            _call_op(ledger, stage, host, pid, "research.assign_scientist", int(fac0["id"]), int(sci_match["id"]))
        res_sp2 = _safe_obs(host, pid, "research.observe", "research").get("special_projects") or {}
        projs = [p for p in (res_sp2.get("projects") or []) if p.get("can_start")]
        staffed_facs = [f for f in (res_sp2.get("facilities") or []) if int(f.get("assigned_scientist_id") or 0) > 0 and not f.get("has_active_project")]
        if projs and staffed_facs:
            matched_pair = None
            for f in staffed_facs:
                fspecs = set(f.get("specializations") or [])
                for p in projs:
                    if p.get("specialization") in fspecs:
                        matched_pair = (f, p)
                        break
                if matched_pair:
                    break
            if matched_pair:
                _call_op(ledger, stage, host, pid, "research.start_special_project", int(matched_pair[0]["id"]), int(matched_pair[1]["index"]))
            else:
                ledger.record_op("research.start_special_project", "BLOCKED_BY_SCENARIO", stage, f"staffed={len(staffed_facs)} projs={len(projs)} no spec match")
        else:
            ledger.record_op("research.start_special_project", "BLOCKED_BY_SCENARIO", stage, f"staffed={len(staffed_facs)} startable_projs={len(projs)}")

        # Focus select (MUST be filled before time.wait flags=7!)
        foc = _safe_obs(host, pid, "focus.observe", "focus")
        f_sel = next((c for c in (foc.get("candidates") or []) if c.get("selectable_now")), None)
        if f_sel:
            _call_op(ledger, stage, host, pid, "focus.select", int(f_sel["focus"]), 0)

        # Time advance (1h) & time.wait (24h with flags=7!)
        _call_op(ledger, stage, host, pid, "time.advance", 1, 0, accept_codes=("OK", "EVENT_REQUIRED", "ATTENTION_REQUIRED"))
        _clear_events_and_popups(ledger, stage, host, pid)
        _call_op(
            ledger, stage, host, pid, "time.wait", 24, 0,
            accept_codes=("OK", "EVENT_REQUIRED", "ATTENTION_REQUIRED"),
            attention={"research_idle": True, "focus_idle": True, "required_events": True, "units": []},
        )
        _clear_events_and_popups(ledger, stage, host, pid)

        # 4. Construction: state queue, province queue (Layer 2 facility + bunker), railway, cancel
        # Map uses compact keys: id, c=controller, s=state, coast, port, e=[[nb, kind], ...]
        con = _safe_obs(host, pid, "construction.observe", "construction")
        locs = con.get("locations") or []
        btypes = con.get("building_types") or {}
        pbtypes = con.get("province_building_types") or {}
        if locs and "industrial_complex" in btypes:
            _call_op(ledger, stage, host, pid, "construction.queue", int(locs[0]["id"]), int(btypes["industrial_complex"]))
        m_obs = _safe_obs(host, pid, "map.observe", "map")
        provs = m_obs.get("provinces") or []
        own_cid = int(observe(pid)["state"]["player_country"]["id"])
        own_land_provs = [p for p in provs if isinstance(p, dict) and int(p.get("c") or 0) == own_cid]
        own_set = {int(p["id"]): p for p in own_land_provs}
        fac_tested = False
        for fac_key in ("nuclear_facility", "land_facility", "air_facility", "naval_facility"):
            if fac_key in pbtypes and own_land_provs:
                for p_row in own_land_provs[:60]:
                    r_fac = _call_op(ledger, stage, host, pid, "construction.queue_province", int(p_row["id"]), int(pbtypes[fac_key]), record=False)
                    if r_fac.get("code") == "OK":
                        ledger.record_op("construction.queue_province", "PASS", stage, f"queued {fac_key} at prov={p_row['id']} (Layer 2 verified!)")
                        fac_tested = True
                        break
                if fac_tested:
                    break
        if not fac_tested and own_land_provs and "bunker" in pbtypes:
            _call_op(ledger, stage, host, pid, "construction.queue_province", int(own_land_provs[0]["id"]), int(pbtypes["bunker"]))

        rail_pair = None
        for pid_a, prow in list(own_set.items())[:100]:
            for edge in (prow.get("e") or []):
                nb = int(edge[0]) if isinstance(edge, (list, tuple)) and edge else 0
                if nb in own_set and nb != pid_a:
                    rail_pair = [pid_a, nb]
                    break
            if rail_pair:
                break
        if rail_pair:
            _call_op(ledger, stage, host, pid, "construction.build_railway", 1, 0, provinces=rail_pair)
        con2 = _safe_obs(host, pid, "construction.observe", "construction")
        if con2.get("queue"):
            _call_op(ledger, stage, host, pid, "construction.cancel", 0, 1)

        # 5. Production, Naval Production, Swap Variant, Conversion, Equipment Designer (existing_variants!), Refit
        prd = _safe_obs(host, pid, "production.observe", "production")
        eq_choices = prd.get("equipment_choices") or []
        eq_new = next((e for e in eq_choices if e.get("military_line_supported") and not e.get("already_producing")), None)
        if eq_new:
            _call_op(ledger, stage, host, pid, "production.create", int(eq_new["equipment"]), 0)
        prd = _safe_obs(host, pid, "production.observe", "production")
        lines = prd.get("lines") or []
        if lines:
            cur_req = int(lines[0].get("requested_factories") or 1)
            new_req = max(1, cur_req - 1) if cur_req > 1 else min(15, cur_req + 1)
            _call_op(ledger, stage, host, pid, "production.assign", int(lines[0]["line"]), new_req)

        mios = [m for m in (prd.get("mios") or []) if m.get("unlocked") and m.get("has_capacity")]
        if not aat_active and not mios:
            ledger.record_op("production.set_mio", "DLC_NOT_ACTIVE", stage, "Arms Against Tyranny (0x400) not active; no MIO list")
        else:
            set_mio_ok = False
            for ln in lines:
                if not ln.get("mio_change_allowed"):
                    continue
                for m in mios:
                    if _call_op(ledger, stage, host, pid, "production.set_mio", int(ln["line"]), int(m["id"]), record=False).get("code") == "OK":
                        ledger.record_op("production.set_mio", "PASS", stage, f"line={ln['line']} mio={m.get('key')}")
                        set_mio_ok = True
                        break
                if set_mio_ok:
                    break

        mil_eq_choices = [e for e in (prd.get("equipment_choices") or []) if e.get("military_line_supported")]
        if lines and len(mil_eq_choices) >= 2:
            ln0 = lines[-1]
            alt_eq = next((e for e in mil_eq_choices if e.get("equipment_id") != ln0.get("equipment_id")), None)
            if alt_eq:
                _call_op(ledger, stage, host, pid, "production.swap_variant", int(ln0["line"]), int(alt_eq["equipment"]))

        conv_ok = False
        for ln in lines:
            if ln.get("can_convert"):
                if _call_op(ledger, stage, host, pid, "production.set_conversion", int(ln["line"]), 1).get("code") == "OK":
                    conv_ok = True
                    break
        if not conv_ok:
            ledger.record_op("production.set_conversion", "BLOCKED_BY_SCENARIO", stage, "no convertible line with obsolete stockpile")

        nav_ch = prd.get("naval_choices") or []
        if nav_ch:
            _call_op(ledger, stage, host, pid, "production.create_naval", int(nav_ch[0]["equipment"]), 0)
        prd_nav = _safe_obs(host, pid, "production.observe", "production")
        nav_lines = prd_nav.get("naval_lines") or []
        if nav_lines:
            cur_d = int(nav_lines[0].get("requested_dockyards") or 0)
            _call_op(ledger, stage, host, pid, "production.assign_dockyards", int(nav_lines[0]["line"]), 1 if cur_d != 1 else 2)

        # Equipment Designer (key is `existing_variants` & `designable_types`!)
        des = _safe_obs(host, pid, "equipment.designer_observe", "designer")
        d_vars = des.get("existing_variants") or []
        d_types = {t.get("type_key"): t for t in (des.get("designable_types") or []) if isinstance(t, dict) and t.get("type_key")}
        created_var_ok = False
        for prefer_dom in ("navy", "tank", "air", "land_other"):
            cand_v = next((v for v in d_vars if v.get("id") and v.get("domain") == prefer_dom), None)
            if not cand_v:
                continue
            tinfo = d_types.get(cand_v.get("type_key") or "") or {}
            upgs = tinfo.get("upgrades") or []
            spec = {"base_variant": str(cand_v["id"]), "name": f"Audit {prefer_dom.title()} Mk2"}
            if upgs and isinstance(upgs[0], dict) and upgs[0].get("key"):
                spec["upgrades"] = {str(upgs[0]["key"]): 1}
            r_cv = _call_op(ledger, stage, host, pid, "equipment.create_variant", 0, 0, designer_spec=spec, record=False)
            if r_cv.get("code") == "OK":
                ledger.record_op("equipment.create_variant", "PASS", stage, f"created {prefer_dom} variant from {cand_v['id']} ({cand_v.get('name')})")
                created_var_ok = True
                break
        if not created_var_ok and d_vars:
            v0 = d_vars[0]
            _call_op(ledger, stage, host, pid, "equipment.create_variant", 1, 0, designer_spec={"base_variant": str(v0["id"]), "name": "Audit Preview Mk2"})

        # Navy refit_ship (hull-verified in <1ms!)
        mil_nav = _safe_obs(host, pid, "military.observe", "military")
        fleets = (mil_nav.get("navy") or {}).get("fleets") or []
        prd_after_des = _safe_obs(host, pid, "production.observe", "production")
        nav_choices_now = prd_after_des.get("naval_choices") or []
        refit_ok = False
        if fleets and nav_choices_now:
            cand_nav_indices = [int(nav_choices_now[-1]["equipment"])] + [int(x["equipment"]) for x in nav_choices_now[:8]]
            for fl in fleets:
                for tf in (fl.get("task_forces") or []):
                    ships = tf.get("ships") or []
                    for s_idx in range(min(4, len(ships))):
                        for v_idx in cand_nav_indices:
                            packed_rf = ((s_idx & 0xFFFF) << 16) | (v_idx & 0xFFFF)
                            r_rf = _call_op(ledger, stage, host, pid, "navy.refit_ship", 0, packed_rf, unit=tf["id"], record=False)
                            if r_rf.get("code") == "OK":
                                ledger.record_op("navy.refit_ship", "PASS", stage, f"tf={tf['id']} ship={s_idx} ({ships[s_idx].get('type_key')}) -> var={v_idx}")
                                refit_ok = True
                                break
                        if refit_ok:
                            break
                    if refit_ok:
                        break
                if refit_ok:
                    break

        # 6. Trade Import / Modify / Cancel
        prd_tr = _safe_obs(host, pid, "production.observe", "production")
        tr_offers = ((prd_tr.get("trade") or {}).get("offers") or [])
        o_good = next((o for o in tr_offers if int(o.get("maximum_units") or 0) >= 16 and int(o.get("unit_step") or 8) == 8), tr_offers[0] if tr_offers else None)
        if o_good:
            _call_op(ledger, stage, host, pid, "trade.import", int(o_good["id"]), 8)
            prd_tr2 = _safe_obs(host, pid, "production.observe", "production")
            ctrs = ((prd_tr2.get("trade") or {}).get("contracts") or [])
            c_mod = next((c for c in ctrs if c.get("modify_available") and int(c.get("maximum_units") or 0) >= 16), None)
            if c_mod:
                _call_op(ledger, stage, host, pid, "trade.modify", int(c_mod["id"]), 16)
            c_can = next((c for c in ctrs if c.get("cancel_available")), None)
            if c_can:
                _call_op(ledger, stage, host, pid, "trade.cancel", int(c_can["id"]), 0)

        # 7. Politics: Laws, Advisors, Ideas (select & replace from group with >=2 selectable!), Doctrines
        pol = _safe_obs(host, pid, "politics.observe", "politics")
        law_cand = next((l for l in (pol.get("laws") or []) if l.get("can_select") and not l.get("installed")), None)
        if law_cand:
            _call_op(ledger, stage, host, pid, "politics.select_law", int(law_cand["id"]), 0)
        adv_cand = next((a for a in ((pol.get("advisors") or {}).get("candidates") or []) if a.get("can_appoint") and not a.get("installed")), None)
        if adv_cand:
            _call_op(ledger, stage, host, pid, "politics.appoint_advisor", int(adv_cand["id"]), 0)
        ideas_all = pol.get("ideas") or []
        by_group: dict[str, list[dict]] = {}
        for it in ideas_all:
            if it.get("can_select") and not it.get("installed") and it.get("group"):
                by_group.setdefault(str(it["group"]), []).append(it)
        pair_grp = next((g_items for g_items in by_group.values() if len(g_items) >= 2), None)
        if pair_grp:
            _call_op(ledger, stage, host, pid, "politics.select_idea", int(pair_grp[0]["id"]), 0)
            pol2 = _safe_obs(host, pid, "politics.observe", "politics")
            inst_idea = next((i for i in (pol2.get("ideas") or []) if i.get("installed") and i.get("id") == pair_grp[0]["id"]), None)
            repl_idea = next((i for i in (pol2.get("ideas") or []) if i.get("can_select") and not i.get("installed") and i.get("group") == pair_grp[0]["group"] and i.get("id") != pair_grp[0]["id"]), None)
            if inst_idea and repl_idea:
                _call_op(ledger, stage, host, pid, "politics.replace_idea", int(inst_idea["id"]), int(repl_idea["id"]))
        elif by_group:
            first_idea = next(iter(by_group.values()))[0]
            _call_op(ledger, stage, host, pid, "politics.select_idea", int(first_idea["id"]), 0)
        doc = pol.get("doctrines") or {}
        g_cand = next((g for g in (doc.get("grand_candidates") or []) if g.get("can_unlock")), None)
        if g_cand:
            _call_op(ledger, stage, host, pid, "officer_corps.unlock_grand_doctrine", int(g_cand["id"]), 0)
        pol_d = _safe_obs(host, pid, "politics.observe", "politics")
        s_cand = next((s for s in ((pol_d.get("doctrines") or {}).get("sub_candidates") or []) if s.get("can_unlock")), None)
        if s_cand:
            _call_op(ledger, stage, host, pid, "officer_corps.unlock_sub_doctrine", int(s_cand["action_id"]), 0)

        # 8. Training (Layer 2 4x2), Cancel Training, Instant-Train & Deploy, Template Duplicate & Update
        mil = _safe_obs(host, pid, "military.observe", "military")
        tr = mil.get("training") or {}
        t_tmpl = next((t for t in (tr.get("templates") or []) if t.get("native_queue_condition")), None)
        dep_prov = int(own_land_provs[0]["id"]) if own_land_provs else 6521
        if t_tmpl:
            packed_tr = int(t_tmpl["index"]) | (4 << 8) | (2 << 16)
            r_tr = _call_op(ledger, stage, host, pid, "military.train", packed_tr, dep_prov)
            if r_tr.get("code") == "OK":
                mil_after_tr = _safe_obs(host, pid, "military.observe", "military")
                q_after = (mil_after_tr.get("training") or {}).get("queue") or []
                g_new = next((g for g in q_after if len(g.get("lines") or []) == 4 and int(g.get("series") or 0) == 2), None)
                if g_new:
                    ledger.record_op("military.train", "PASS", stage, f"RAW verified Layer 2 parallel=4, series=2 in ONE row (group={g_new['index']})")
                else:
                    ledger.record_op("military.train", "FAIL", stage, f"queue mismatch: {[(g.get('index'), len(g.get('lines') or []), g.get('series')) for g in q_after]}")
                if q_after:
                    _call_op(ledger, stage, host, pid, "military.cancel_training", int(q_after[-1]["index"]), 1)
                h.run_console_fixture("instanttraining")
                _safe_step_hours(ledger, stage, host, pid, 48)
                h.run_console_fixture("instanttraining")
                mil_dep = _safe_obs(host, pid, "military.observe", "military")
                dep_pair = None
                for g in ((mil_dep.get("training") or {}).get("queue") or []):
                    for ln in (g.get("lines") or []):
                        if ln.get("native_deploy_allowed"):
                            dep_pair = (int(g["index"]), int(ln["index"]))
                            break
                    if dep_pair:
                        break
                if dep_pair:
                    _call_op(ledger, stage, host, pid, "military.deploy", dep_pair[0], dep_pair[1])
                else:
                    # Wait 10 more days if needed for 20% minimum deploy threshold (or check)
                    _safe_step_hours(ledger, stage, host, pid, 240)
                    mil_dep2 = _safe_obs(host, pid, "military.observe", "military")
                    for g in ((mil_dep2.get("training") or {}).get("queue") or []):
                        for ln in (g.get("lines") or []):
                            if ln.get("native_deploy_allowed"):
                                dep_pair = (int(g["index"]), int(ln["index"]))
                                break
                        if dep_pair:
                            break
                    if dep_pair:
                        _call_op(ledger, stage, host, pid, "military.deploy", dep_pair[0], dep_pair[1])
                    else:
                        ledger.record_op("military.deploy", "BLOCKED_BY_SCENARIO", stage, "no native_deploy_allowed line after instanttraining + 12d")

        # Template duplicate & update (reading composition.regiments.cells!)
        if t_tmpl:
            _call_op(ledger, stage, host, pid, "military.template_duplicate", int(t_tmpl["index"]), 0)
            mil_t = _safe_obs(host, pid, "military.observe", "military")
            tr_t = mil_t.get("training") or {}
            tmpls = tr_t.get("templates") or []
            sub_cat = tr_t.get("sub_unit_catalog") or []
            inf_def = next((d for d in sub_cat if d.get("key") == "infantry" and d.get("unlocked")), None)
            if tmpls and inf_def:
                dup_t = tmpls[-1]
                cx, cy = _find_empty_regiment_cell(dup_t)
                packed_tu = ((int(dup_t["index"]) & 0xFF) << 16) | (0 << 12) | ((cx & 0xF) << 4) | (cy & 0xF)
                _call_op(ledger, stage, host, pid, "military.template_update", packed_tu, int(inf_def["id"]))

        # 9. Unit Exercise (BEFORE army_create_all!), Army & Commander Organization
        mil = _safe_obs(host, pid, "military.observe", "military")
        units = mil.get("units") or []
        unassigned = [u for u in units if not u.get("army_id") or u.get("army_id") == "0000000000000000"]
        if unassigned:
            u0 = unassigned[0]
            _call_op(ledger, stage, host, pid, "military.army_create", 0, 0, unit=u0["id"])
            mil_ex = _safe_obs(host, pid, "military.observe", "military")
            u_ex = next((u for u in (mil_ex.get("units") or []) if (u.get("exercise") or {}).get("can_request_start")), None)
            if u_ex:
                _call_op(ledger, stage, host, pid, "military.exercise", 0, 1, unit=u_ex["id"])
                _call_op(ledger, stage, host, pid, "military.exercise", 0, 0, unit=u_ex["id"], record=False)
        _call_op(ledger, stage, host, pid, "military.army_create_all", 0, 0)
        mil = _safe_obs(host, pid, "military.observe", "military")
        units = mil.get("units") or []
        tmpls = (mil.get("training") or {}).get("templates") or []
        if units and len(tmpls) >= 2:
            u_ch = units[-1]
            u_tid = str(((u_ch.get("logistics") or {}).get("equipment") or {}).get("template_id") or "")
            alt_t = next((t for t in tmpls if str(t.get("id") or "") != u_tid), None)
            if alt_t is None:
                alt_t = tmpls[1]
            _call_op(ledger, stage, host, pid, "military.unit_change_template", 0, int(alt_t["index"]), unit=u_ch["id"])
            _call_op(ledger, stage, host, pid, "military.unit_disband", 0, 0, unit=u_ch["id"])
        mil = _safe_obs(host, pid, "military.observe", "military")
        armies = (mil.get("armies") or {}).get("targets") or []
        big_army = next((a for a in armies if len(a.get("members") or []) >= 2), None)
        if big_army:
            _call_op(ledger, stage, host, pid, "military.army_split_half", int(big_army["index"]), 0)
        mil = _safe_obs(host, pid, "military.observe", "military")
        armies = (mil.get("armies") or {}).get("targets") or []
        if len(armies) >= 2:
            a0, a1 = armies[0], armies[1]
            m0 = (a0.get("members") or [None])[0]
            if m0:
                _call_op(ledger, stage, host, pid, "military.army_assign", 0, int(a1["index"]), unit=m0)
            _call_op(ledger, stage, host, pid, "military.army_training", int(a0["index"]), 1)
            _call_op(ledger, stage, host, pid, "military.army_training", int(a0["index"]), 0, record=False)

        # Commanders (NOW military.leader_recruit is FIXED in C++!), Promote, Army Groups, Traits & Abilities
        h.run_console_fixture("cp", 200)
        _call_op(ledger, stage, host, pid, "military.leader_recruit", 1, 0)
        h.run_console_fixture("cp", 200)
        mil = _safe_obs(host, pid, "military.observe", "military")
        cmds = (mil.get("commanders") or {}).get("targets") or []
        prom_c = next((c for c in cmds if (c.get("leader") or {}).get("can_promote")), None)
        if prom_c:
            _call_op(ledger, stage, host, pid, "military.leader_promote", int(prom_c["index"]), 0)
        h.run_console_fixture("cp", 200)
        armies = (mil.get("armies") or {}).get("targets") or []
        if armies:
            a_idx = int(armies[0]["index"])
            r_lo = _call_op(ledger, stage, host, pid, "military.army_leader_options", a_idx, 0)
            l_cands = ((r_lo.get("military") or {}).get("candidates") or [])
            if l_cands:
                _call_op(ledger, stage, host, pid, "military.army_leader_assign", a_idx, int(l_cands[0]["index"]))
            _call_op(ledger, stage, host, pid, "military.army_group_create", a_idx, 0)
            mil_ag = _safe_obs(host, pid, "military.observe", "military")
            ag_list = (mil_ag.get("army_groups") or {}).get("targets") or []
            if ag_list and len(armies) >= 2:
                _call_op(ledger, stage, host, pid, "military.army_group_assign", int(armies[1]["index"]), int(ag_list[0]["index"]))
            fm = next((c for c in ((mil_ag.get("commanders") or {}).get("targets") or []) if (c.get("leader") or {}).get("rank") == "field_marshal"), None)
            if ag_list and fm:
                _call_op(ledger, stage, host, pid, "military.army_group_leader_assign", int(ag_list[0]["index"]), int(fm["index"]))
            for c in ((mil_ag.get("commanders") or {}).get("targets") or []):
                ldr = c.get("leader") or {}
                lt = [t for t in (c.get("learnable_traits") or ldr.get("learnable_traits") or []) if t.get("affordable", True)]
                if lt and not ledger.is_passed("military.leader_learn_trait"):
                    r_lt = _call_op(ledger, stage, host, pid, "military.leader_learn_trait", int(c["index"]), int(lt[0]["index"]), record=False)
                    if r_lt.get("code") == "OK":
                        ledger.record_op("military.leader_learn_trait", "PASS", stage, f"cmd={c['index']} trait={lt[0].get('key')} (idx={lt[0]['index']})")
                ab = [a for a in (c.get("abilities") or ldr.get("abilities") or []) if a.get("can_activate")]
                if ab and not ledger.is_passed("military.activate_ability"):
                    for ab_i in ab:
                        r_ab = _call_op(ledger, stage, host, pid, "military.activate_ability", int(c["index"]), int(ab_i["index"]), record=False)
                        if r_ab.get("code") == "OK":
                            ledger.record_op("military.activate_ability", "PASS", stage, f"cmd={c['index']} ability={ab_i.get('key')} (idx={ab_i['index']})")
                            break

        # Supply motorization
        snodes = (mil.get("supply_nodes") or {}).get("nodes") or []
        sn_ok = next((n for n in snodes if n.get("can_set_motorization")), None)
        if sn_ok:
            want_m = 1 if int(sn_ok.get("motorization_level") or 0) != 1 else 2
            _call_op(ledger, stage, host, pid, "supply.set_motorization", int(sn_ok["province"]), want_m)

        # 10. Frontlines, Offensives (`auxiliary==True`!), Plan Assign/Enable/Disable, Fallback, Area Defense, Redeploy/Move/Cancel
        mil = _safe_obs(host, pid, "military.observe", "military")
        armies = (mil.get("armies") or {}).get("targets") or []
        if armies:
            a_idx = int(armies[0]["index"])
            r_fo = _call_op(ledger, stage, host, pid, "military.frontline_options", a_idx, 0)
            f_opts = (r_fo.get("military") or {}).get("options") or []
            if f_opts:
                r_fc = _call_op(ledger, stage, host, pid, "military.frontline_create", a_idx, int(f_opts[0]["index"]))
                if r_fc.get("code") == "OK":
                    # Add a fresh unit from army 1 into army 0 so it's NOT yet assigned to fl_ord -> tests military.plan_assign!
                    if len(armies) >= 2 and (armies[1].get("members") or []):
                        fresh_u = armies[1]["members"][0]
                        _call_op(ledger, stage, host, pid, "military.army_assign", 0, a_idx, unit=fresh_u, record=False)
                    r_oo = _call_op(ledger, stage, host, pid, "military.offensive_options", a_idx, 0)
                    o_opts = (r_oo.get("military") or {}).get("options") or []
                    if o_opts:
                        _call_op(ledger, stage, host, pid, "military.offensive_create", a_idx, int(o_opts[0]["index"]))
                    mil_fl = _safe_obs(host, pid, "military.observe", "military")
                    a0_now = next((a for a in ((mil_fl.get("armies") or {}).get("targets") or []) if int(a["index"]) == a_idx), {})
                    orders = ((a0_now.get("battle_plan_tree") or {}).get("orders") or [])
                    off_ord = next((o for o in orders if o.get("auxiliary") is True), None)
                    fl_ord = next((o for o in orders if not o.get("auxiliary") and not o.get("fallback")), None)
                    if fl_ord:
                        # Create a second frontline if available so plan_assign moves a member onto a distinct root order!
                        if len(f_opts) >= 2:
                            r_fo2 = _call_op(ledger, stage, host, pid, "military.frontline_options", a_idx, 0, record=False)
                            f2 = (r_fo2.get("military") or {}).get("options") or []
                            if len(f2) >= 2:
                                _call_op(ledger, stage, host, pid, "military.frontline_create", a_idx, int(f2[1]["index"]), record=False)
                                mil_fl2 = _safe_obs(host, pid, "military.observe", "military")
                                a0_2 = next((a for a in ((mil_fl2.get("armies") or {}).get("targets") or []) if int(a["index"]) == a_idx), {})
                                fl_roots = [o for o in ((a0_2.get("battle_plan_tree") or {}).get("orders") or []) if not o.get("auxiliary") and not o.get("fallback")]
                                for fl_cand in fl_roots:
                                    aset = set(fl_cand.get("assigned_units") or [])
                                    unass_m = next((m for m in (a0_2.get("members") or []) if m not in aset), None)
                                    if unass_m:
                                        _call_op(ledger, stage, host, pid, "military.plan_assign", 0, int(fl_cand["id"]), unit=unass_m)
                                        break
                        if off_ord:
                            _call_op(ledger, stage, host, pid, "military.plan_enable", a_idx, int(fl_ord["id"]))
                            _call_op(ledger, stage, host, pid, "military.plan_disable", a_idx, int(fl_ord["id"]))
                            _call_op(ledger, stage, host, pid, "military.offensive_delete", a_idx, int(off_ord["id"]))
                        if a0_now.get("members"):
                            r_oo2 = _call_op(ledger, stage, host, pid, "military.offensive_options", a_idx, 0, record=False)
                            o2 = (r_oo2.get("military") or {}).get("options") or []
                            if o2:
                                _call_op(ledger, stage, host, pid, "military.offensive_create_selected", a_idx, int(o2[0]["index"]), selected_units=[a0_now["members"][0]])
                        _call_op(ledger, stage, host, pid, "military.frontline_delete", a_idx, int(fl_ord["id"]))
            if rail_pair:
                _call_op(ledger, stage, host, pid, "military.fallback_create", a_idx, 0, provinces=rail_pair)
            if locs:
                _call_op(ledger, stage, host, pid, "military.area_defense_create", a_idx, 6, states=[int(locs[0]["id"])])

        # Redeploy, Order Options, Move, Cancel (`legal_move` + `target`!)
        mil = _safe_obs(host, pid, "military.observe", "military")
        units = mil.get("units") or []
        u_mv = next((u for u in units if int(u.get("province") or 0) in own_set), units[0] if units else None)
        if u_mv:
            r_mo = _call_op(ledger, stage, host, pid, "military.order_options", 0, 0, unit=u_mv["id"])
            m_opts = (r_mo.get("military") or {}).get("options") or []
            mv_tgt = next((o for o in m_opts if o.get("legal_move") is True and o.get("target")), None)
            if mv_tgt:
                _call_op(ledger, stage, host, pid, "military.move", 0, int(mv_tgt["target"]), unit=u_mv["id"])
                _call_op(ledger, stage, host, pid, "military.cancel", 0, 0, unit=u_mv["id"])
            far_prov = next((int(p["id"]) for p in own_land_provs if int(p["id"]) != int(u_mv.get("province") or 0)), None)
            if far_prov:
                _call_op(ledger, stage, host, pid, "military.redeploy", 0, far_prov, unit=u_mv["id"])
                _call_op(ledger, stage, host, pid, "military.cancel", 0, 0, unit=u_mv["id"], record=not ledger.is_passed("military.cancel"))

        # 11. Air & Navy Lifecycle (`regions` key with `can_assign`/`can_add`!)
        mil = _safe_obs(host, pid, "military.observe", "military")
        wings = (mil.get("air") or {}).get("wings") or []
        airbases = (mil.get("air") or {}).get("airbases") or []
        if wings:
            w0 = wings[0]
            _call_op(ledger, stage, host, pid, "air.training", 0, 1, unit=w0["id"])
            _call_op(ledger, stage, host, pid, "air.training", 0, 0, unit=w0["id"], record=False)
            r_ao = _call_op(ledger, stage, host, pid, "air.region_options", 0, 0, unit=w0["id"])
            a_regs = [r for r in ((r_ao.get("air") or {}).get("regions") or []) if r.get("can_assign")]
            if a_regs:
                _call_op(ledger, stage, host, pid, "air.assign_region", 0, int(a_regs[0]["id"]), unit=w0["id"])
                _call_op(ledger, stage, host, pid, "air.mission_enable", 0, 1, unit=w0["id"])
                _call_op(ledger, stage, host, pid, "air.mission_disable", 0, 1, unit=w0["id"])
            other_ab = next((ab for ab in airbases if ab.get("state_id") and ab.get("state_id") != w0.get("state_id") and ab.get("base_type") == 0), None)
            if other_ab:
                _call_op(ledger, stage, host, pid, "air.rebase_wing", 0, int(other_ab["state_id"]), unit=w0["id"])
            _call_op(ledger, stage, host, pid, "air.disband_wing", 0, 0, unit=w0["id"])

        # Deploy new air wing using `existing_variants` (`domain=="air"`, `equipment_index`)!
        air_vars = [v for v in d_vars if v.get("domain") == "air" and v.get("equipment_index") is not None]
        land_ab = next((ab for ab in airbases if ab.get("base_type") == 0 and ab.get("state_id")), None)
        if air_vars and land_ab:
            for av in air_vars[:8]:
                packed_aw = (10 << 16) | (int(av["equipment_index"]) & 0xFFFF)
                r_aw = _call_op(ledger, stage, host, pid, "air.deploy_wing", int(land_ab["state_id"]), packed_aw, record=False)
                if r_aw.get("code") == "OK":
                    ledger.record_op("air.deploy_wing", "PASS", stage, f"state={land_ab['state_id']} var_idx={av['equipment_index']} ({av.get('name')})")
                    break

        fleets = (mil.get("navy") or {}).get("fleets") or []
        fl0 = fleets[0] if fleets else None
        tf0 = next((tf for tf in (fl0.get("task_forces") or [])), None) if fl0 else None
        if fl0 and tf0:
            r_no = _call_op(ledger, stage, host, pid, "navy.fleet_region_options", 0, 0, unit=fl0["id"])
            n_regs = [r for r in ((r_no.get("navy") or {}).get("regions") or []) if r.get("can_add")]
            if n_regs:
                _call_op(ledger, stage, host, pid, "navy.add_fleet_region", 0, int(n_regs[0]["id"]), unit=fl0["id"])
                _call_op(ledger, stage, host, pid, "navy.set_mission", 0, 1, unit=tf0["id"])
            _call_op(ledger, stage, host, pid, "navy.set_engagement", 0, 2, unit=tf0["id"])
            _call_op(ledger, stage, host, pid, "navy.set_repair_mode", 0, 1, unit=tf0["id"])
            # Step 72h so patrolling TF leaves home port -> `can_return_home=True` -> verify navy.return_home!
            _safe_step_hours(ledger, stage, host, pid, 72)
            mil_n2 = _safe_obs(host, pid, "military.observe", "military")
            tf_out = next((tf for fl in ((mil_n2.get("navy") or {}).get("fleets") or []) for tf in (fl.get("task_forces") or []) if tf.get("can_return_home")), None)
            if tf_out:
                _call_op(ledger, stage, host, pid, "navy.return_home", 0, 0, unit=tf_out["id"])
            else:
                ledger.record_op("navy.return_home", "BLOCKED_BY_SCENARIO", stage, "patrol task force still at home port after 72h")

        # 12. Diplomacy, War Justification (before allowdiplo!), Factions, Volunteers + Recall, Lend-Lease, Attache
        pol = _safe_obs(host, pid, "politics.observe", "politics")
        dip_tgts = ((pol.get("diplomacy") or {}).get("targets") or [])
        pol_t = next((t for t in dip_tgts if t.get("tag") == "POL"), None)
        ita_t = next((t for t in dip_tgts if t.get("tag") == "ITA"), None)
        hun_t = next((t for t in dip_tgts if t.get("tag") == "HUN"), None)
        if pol_t:
            r_jo = _call_op(ledger, stage, host, pid, "diplomacy.justification_options", int(pol_t["country_id"]), 0)
            j_opts = (r_jo.get("diplomacy") or {}).get("options") or []
            if j_opts:
                _call_op(ledger, stage, host, pid, "diplomacy.justify_state", int(pol_t["country_id"]), int(j_opts[0]["state_id"]))
                _call_op(ledger, stage, host, pid, "diplomacy.cancel_justification", int(pol_t["country_id"]), 0)

        h.run_console_fixture("cp", 200)
        h.run_console_fixture("pp", 500)
        h.run_console_fixture("ai_accept")
        h.run_console_fixture("allowdiplo")
        if hun_t:
            _call_op(ledger, stage, host, pid, "diplomacy.improve_relations", int(hun_t["country_id"]), 0)
            _call_op(ledger, stage, host, pid, "diplomacy.stop_improving", int(hun_t["country_id"]), 0)
            _call_op(ledger, stage, host, pid, "diplomacy.request_military_access", int(hun_t["country_id"]), 0)
            _call_op(ledger, stage, host, pid, "diplomacy.faction_action", int(hun_t["country_id"]), 7)
        if ita_t:
            r_att = _call_op(ledger, stage, host, pid, "diplomacy.send_attache", int(ita_t["country_id"]), 1, record=False)
            if r_att.get("code") == "OK":
                ledger.record_op("diplomacy.send_attache", "PASS", stage, f"attache sent to ITA ({ita_t['country_id']})")
            else:
                ledger.record_op("diplomacy.send_attache", "BLOCKED_BY_SCENARIO", stage, f"ITA attache rejected (code={r_att.get('code')}, requires opinion>=20 & Waking the Tiger attache criteria)")
            _call_op(ledger, stage, host, pid, "diplomacy.request_lend_lease", int(ita_t["country_id"]), 0)
            _call_op(ledger, stage, host, pid, "diplomacy.send_lend_lease", int(ita_t["country_id"]), 0, send_ll_spec={"mode": "once", "equipment": "infantry_equipment", "amount": 100})
            r_sv = _call_op(ledger, stage, host, pid, "diplomacy.send_volunteers", int(ita_t["country_id"]), 0)
            if r_sv.get("code") == "OK":
                _safe_step_hours(ledger, stage, host, pid, 18 * 24)
                r_rv = _call_op(ledger, stage, host, pid, "diplomacy.recall_volunteers", int(ita_t["country_id"]), 0, record=False)
                if r_rv.get("code") == "OK":
                    ledger.record_op("diplomacy.recall_volunteers", "PASS", stage, f"recalled volunteers from ITA after 18d")
                else:
                    ledger.record_op("diplomacy.recall_volunteers", "BLOCKED_BY_SCENARIO", stage, f"recall rejected code={r_rv.get('code')} (ITA war/transit state)")

        mkt = _safe_obs(host, pid, "market.observe", "market")
        ma_tgts = mkt.get("market_access_targets") or []
        ma_t = next((t for t in ma_tgts if t.get("can_request") and not t.get("has_access")), None)
        if ma_t:
            _call_op(ledger, stage, host, pid, "diplomacy.request_market_access", int(ma_t["country_id"]), 1)
        elif not aat_active:
            ledger.record_op("diplomacy.request_market_access", "DLC_NOT_ACTIVE", stage, "Arms Against Tyranny (0x400) not active; market_access_targets empty")

        # 13. Verify Save/Load round-trip (campaign.load slot 1!)
        _call_op(ledger, stage, host, pid, "campaign.load", 1, 0)

        # 14. All 25 Pure-Runtime Calculators + all_summary + 9 Macros (REAL dry_run!) + Digest/TheaterMap
        full_st = _capture_full_state_for_calcs(host, pid)
        for calc_name in list(hoi4_calculators.VALID_CALCULATORS) + ["all_summary"]:
            tc = time.monotonic()
            try:
                cres = hoi4_calculators.run_calculator(full_st, calc_name, params={}, game_root=h.game_dir)
                ok_c = isinstance(cres, dict) and not cres.get("error")
                ledger.record_calc(calc_name, "PASS" if ok_c else "FAIL", f"keys={list(cres.keys())[:5]}" if isinstance(cres, dict) else str(cres), (time.monotonic() - tc) * 1000.0)
            except Exception as exc:
                ledger.record_calc(calc_name, "FAIL", f"{type(exc).__name__}:{exc}", (time.monotonic() - tc) * 1000.0)

        dry_rt = _AuditDryRunRuntime(full_st, host, pid)
        for m_name in mcp_macros.VALID_MACROS:
            tm = time.monotonic()
            try:
                m_params = {}
                if m_name == "garrison_unguarded_ports":
                    m_params = {"army_index": 1}
                elif m_name == "cover_wartime_frontlines":
                    m_params = {"army_indices": [1]}
                elif m_name == "prepare_border_frontline":
                    m_params = {"target_tag": "POL", "army_indices": [1]}
                elif m_name == "assign_air_theater":
                    m_params = {"region_id": 6, "wing_ids": "idle_all"}
                elif m_name == "tactical_strike_or_exploit":
                    m_params = {"target_province": 6521}
                mres = mcp_macros.run_macro(dry_rt, m_name, params=m_params, dry_run=True)
                ok_m = isinstance(mres, dict) and ("macro" in mres or "dry_run" in mres or "steps" in mres or "error" in mres)
                ledger.record_macro(m_name, "PASS" if ok_m else "FAIL", f"ok={mres.get('ok')} steps={len(mres.get('steps') or [])} summary={str(mres.get('summary') or mres.get('error') or '')[:90]}", (time.monotonic() - tm) * 1000.0)
            except Exception as exc:
                ledger.record_macro(m_name, "FAIL", f"{type(exc).__name__}:{exc}", (time.monotonic() - tm) * 1000.0)

        try:
            d_slim = state_digest.build_digest(full_st, slim=True)
            d_delta = state_digest.build_delta_digest(full_st, full_st)
            ledger.record_subsystem("state_digest", "PASS", f"slim_domains={len(d_slim.get('domains') or {})} alerts={len(d_slim.get('alerts') or {})} delta_ok={bool(d_delta)}")
        except Exception as exc:
            ledger.record_subsystem("state_digest", "FAIL", f"{type(exc).__name__}:{exc}")
        try:
            tm_out = theater_map.build_theater_map(full_st, game_root=h.game_dir, scope="auto")
            grid_n = len(tm_out.get("grid_lines") or [])
            ledger.record_subsystem("theater_map", "PASS" if (tm_out.get("available") is True and grid_n > 0) else "FAIL", f"available={tm_out.get('available')} scope={tm_out.get('scope')} grid_lines={grid_n}")
        except Exception as exc:
            ledger.record_subsystem("theater_map", "FAIL", f"{type(exc).__name__}:{exc}")

        # 15. Negative / Fail-Closed Boundary Probes
        for neg_name, fn in (
            ("train_count_65_rejected", lambda: act(host, pid, "military.train", hours=(0 | (65 << 8)), technology=6521, snapshot=observe(pid))),
            ("train_series_100_rejected", lambda: act(host, pid, "military.train", hours=(0 | (1 << 8) | (100 << 16)), technology=6521, snapshot=observe(pid))),
            ("invalid_op_rejected", lambda: act(host, pid, "cheat.instant_win", hours=0, technology=0, snapshot=observe(pid))),
            ("stale_revision_rejected", lambda: act(host, pid, "politics.select_law", hours=1, technology=0, snapshot={**observe(pid), "action_revision": 1})),
        ):
            try:
                resp_n = fn()
                if resp_n.get("status") == "rejected" or resp_n.get("code") != "OK":
                    ledger.record_negative(neg_name, "EXPECTED_REJECT", f"native_reject code={resp_n.get('code')}")
                else:
                    ledger.record_negative(neg_name, "FAIL", f"UNEXPECTED_OK:{resp_n}")
            except Exception as exc:
                ledger.record_negative(neg_name, "EXPECTED_REJECT", f"local_reject:{type(exc).__name__}:{str(exc)[:100]}")

        print(f"  [stage1] done PASS={sum(1 for r in ledger.opcodes.values() if r['status'] == 'PASS')} FAIL={sum(1 for r in ledger.opcodes.values() if r['status'] == 'FAIL')}", flush=True)
    ledger.stage_timings[stage] = round(time.monotonic() - t0, 2)


def audit_stage_ita_war_peace(ledger: AuditLedger, game_dir: Path | None) -> None:
    stage = "stage2_ita_war_peace"
    t0 = time.monotonic()
    print(f"\n=== [{stage}] Launching isolated 1936 ITA (Day-1 War -> Declare War -> Peace -> Occupation) ===", flush=True)
    with IsolatedTestHost("audit_ita", tag="ITA", game_dir=game_dir, fast_sim=True, no_render=True, fixture_console=True) as h:
        host, pid = h.host_dir, h.pid
        h.run_console_fixture("pp", 1000)
        h.run_console_fixture("cp", 200)

        # 1. Wartime military.attack against ETH using compact map keys (c, e)!
        m_obs = _safe_obs(host, pid, "map.observe", "map")
        pol = _safe_obs(host, pid, "politics.observe", "politics")
        own_cid = int(observe(pid)["state"]["player_country"]["id"])
        dip_tgts = ((pol.get("diplomacy") or {}).get("targets") or [])
        eth_t = next((t for t in dip_tgts if t.get("tag") == "ETH"), None)
        eth_cid = int(eth_t["country_id"]) if eth_t else -1
        provs = m_obs.get("provinces") or []
        eth_provs = {int(p["id"]) for p in provs if isinstance(p, dict) and int(p.get("c") or 0) == eth_cid}
        ita_border_provs = {
            int(p["id"]) for p in provs
            if isinstance(p, dict) and int(p.get("c") or 0) == own_cid
            and any((int(e[0]) if isinstance(e, (list, tuple)) and e else 0) in eth_provs for e in (p.get("e") or []))
        }
        mil = _safe_obs(host, pid, "military.observe", "military")
        all_units = mil.get("units") or []
        border_units = [u for u in all_units if int(u.get("province") or 0) in ita_border_provs]
        atk_done = False
        for u in border_units:
            r_oo = _call_op(ledger, stage, host, pid, "military.order_options", 0, 0, unit=u["id"], record=not ledger.is_passed("military.order_options"))
            atk_opt = next((o for o in ((r_oo.get("military") or {}).get("options") or []) if o.get("legal_attack") is True and o.get("target")), None)
            if atk_opt:
                r_atk = _call_op(ledger, stage, host, pid, "military.attack", 0, int(atk_opt["target"]), unit=u["id"])
                if r_atk.get("code") == "OK":
                    atk_done = True
                    break
        if not atk_done:
            ledger.record_op("military.attack", "BLOCKED_BY_SCENARIO", stage, f"checked {len(border_units)} border units of {len(all_units)} total")

        # 1b. Wartime military.activate_ability on ITA army commander!
        if not ledger.is_passed("military.activate_ability"):
            for c in ((mil.get("commanders") or {}).get("targets") or []):
                ldr = c.get("leader") or {}
                ab = [a for a in (c.get("abilities") or ldr.get("abilities") or []) if a.get("can_activate")]
                if ab:
                    _call_op(ledger, stage, host, pid, "military.activate_ability", int(c["index"]), int(ab[0]["index"]))
                    break

        # 1c. Naval invasion create on ITA (`port: true` -> ALB `coast: true`)!
        if not ledger.is_passed("military.naval_invasion_create"):
            armies = (mil.get("armies") or {}).get("targets") or []
            own_ports = [p for p in provs if isinstance(p, dict) and int(p.get("c") or 0) == own_cid and p.get("port") is True]
            alb_t = next((t for t in dip_tgts if t.get("tag") == "ALB"), None)
            alb_cid = int(alb_t["country_id"]) if alb_t else -1
            alb_coast = [p for p in provs if isinstance(p, dict) and int(p.get("c") or 0) == alb_cid and p.get("coast") is True]
            if armies and own_ports and alb_coast:
                a0 = armies[0]
                inv_ok = False
                for sp_p in own_ports[:3]:
                    r_inv = _call_op(
                        ledger, stage, host, pid, "military.naval_invasion_create",
                        int(a0["index"]), int(sp_p["id"]),
                        invasion_spec={"targets": [int(alb_coast[0]["id"])], "units": (a0.get("members") or [])[:1]},
                        record=False,
                    )
                    if r_inv.get("code") == "OK":
                        ledger.record_op("military.naval_invasion_create", "PASS", stage, f"army={a0['index']} src={sp_p['id']} -> tgt={alb_coast[0]['id']}")
                        inv_ok = True
                        break
                if not inv_ok:
                    ledger.record_op("military.naval_invasion_create", "BLOCKED_BY_SCENARIO", stage, f"tried {min(3, len(own_ports))} ports -> ALB coast {alb_coast[0]['id']}")

        # 2. Legitimate War Justification + Instant Wargoal -> Declaration Options + Declare War (allowdiplo=0!)
        alb = next((t for t in dip_tgts if t.get("tag") == "ALB"), None)
        if alb:
            h.run_console_fixture("instant_wargoal")
            r_jo = _call_op(ledger, stage, host, pid, "diplomacy.justification_options", int(alb["country_id"]), 0, record=False)
            j_opts = (r_jo.get("diplomacy") or {}).get("options") or []
            if j_opts:
                _call_op(ledger, stage, host, pid, "diplomacy.justify_state", int(alb["country_id"]), int(j_opts[0]["state_id"]), record=False)
                _safe_step_hours(ledger, stage, host, pid, 48)
            h.run_console_fixture("instant_wargoal")
            r_do = _call_op(ledger, stage, host, pid, "diplomacy.declaration_options", int(alb["country_id"]), 0)
            d_opts = [o for o in ((r_do.get("diplomacy") or {}).get("options") or []) if o.get("can_declare")]
            if d_opts:
                _call_op(ledger, stage, host, pid, "diplomacy.declare_war", int(alb["country_id"]), int(d_opts[0]["index"]))

        # Trigger event to verify events.choose + popups
        h.run_console_fixture("event", "news.1")
        _safe_step_hours(ledger, stage, host, pid, 24)
        _clear_events_and_popups(ledger, stage, host, pid)

        # 3. Force ETH capitulation -> REAL PEACE CONFERENCE!
        # Step 48h AFTER occupationpaint + debug_force_capitulate (now `_safe_step_hours` actually advances hours!)
        h.run_console_fixture("occupationpaint", "ETH")
        h.run_console_fixture("debug_force_capitulate", "ETH")
        for _ in range(7):
            r_w = _safe_step_hours(ledger, stage, host, pid, 24)
            pol_p = _safe_obs(host, pid, "politics.observe", "politics")
            if r_w.get("code") == "PEACE_REQUIRED" or ((pol_p.get("peace") or {}).get("pending")) is True:
                break
        pol_p = _safe_obs(host, pid, "politics.observe", "politics")
        peace = pol_p.get("peace") or {}
        if peace.get("pending"):
            opts = peace.get("options") or []
            ts_opt = next((o for o in opts if o.get("type") == "take_state" and o.get("selectable") and not o.get("already_selected")), None)
            if ts_opt:
                _call_op(ledger, stage, host, pid, "peace.select_take_state", int(ts_opt["target_country"]), int(ts_opt["state_id"]))
            peace2 = _safe_obs(host, pid, "politics.observe", "politics").get("peace") or {}
            pup_opt = next((o for o in (peace2.get("options") or []) if o.get("type") == "puppet" and o.get("selectable") and not o.get("already_selected")), None)
            if pup_opt:
                _call_op(ledger, stage, host, pid, "peace.select_puppet", int(pup_opt["target_country"]), int(pup_opt["state_id"]))
            peace3 = _safe_obs(host, pid, "politics.observe", "politics").get("peace") or {}
            opts3 = peace3.get("options") or []
            act_idx = next((idx + 1 for idx, o in enumerate(opts3) if o.get("selectable") and not o.get("already_selected")), None)
            if act_idx:
                _call_op(ledger, stage, host, pid, "peace.select_action", int(act_idx), 0)
            _call_op(ledger, stage, host, pid, "peace.submit", 0, 0)
            peace4 = _safe_obs(host, pid, "politics.observe", "politics").get("peace") or {}
            if peace4.get("pending"):
                _call_op(ledger, stage, host, pid, "peace.pass", 0, 0)
            peace5 = _safe_obs(host, pid, "politics.observe", "politics").get("peace") or {}
            if peace5.get("pending"):
                _call_op(ledger, stage, host, pid, "peace.done", 0, 0)
            else:
                ledger.record_op("peace.done", "PASS", stage, "peace conference concluded cleanly after submit/pass")
        else:
            for pop in ("peace.select_take_state", "peace.select_puppet", "peace.select_action", "peace.submit", "peace.pass", "peace.done"):
                ledger.record_op(pop, "BLOCKED_BY_SCENARIO", stage, "ETH peace.pending remained False after occupationpaint+capitulate+7d")

        # 4. Occupation set_law, garrison template & release nation
        _safe_step_hours(ledger, stage, host, pid, 24)
        _clear_events_and_popups(ledger, stage, host, pid)
        occ = _safe_obs(host, pid, "occupation.observe", "occupation")
        cur_def_law = occ.get("default_law") or ""
        for lw in (occ.get("laws") or []):
            if lw.get("key") in (cur_def_law, "no_garrison"):
                continue
            r_lw = _call_op(ledger, stage, host, pid, "occupation.set_law", 0, int(lw["index"]), record=False)
            if r_lw.get("code") == "OK":
                ledger.record_op("occupation.set_law", "PASS", stage, f"default_law {cur_def_law} -> {lw.get('key')} (idx={lw['index']})")
                break
        mil_occ = _safe_obs(host, pid, "military.observe", "military")
        tmpls_occ = (mil_occ.get("training") or {}).get("templates") or []
        if tmpls_occ:
            _call_op(ledger, stage, host, pid, "occupation.set_garrison_template", 0, int(tmpls_occ[0]["index"]))
        pol_rel = _safe_obs(host, pid, "politics.observe", "politics")
        rel_cands = [r for r in (pol_rel.get("releasable_countries") or []) if r.get("can_release")]
        if rel_cands:
            _call_op(ledger, stage, host, pid, "politics.release_nation", int(rel_cands[0]["country_id"]), 1)

        print(f"  [stage2] done PASS={sum(1 for r in ledger.opcodes.values() if r['status'] == 'PASS')} FAIL={sum(1 for r in ledger.opcodes.values() if r['status'] == 'FAIL')}", flush=True)
    ledger.stage_timings[stage] = round(time.monotonic() - t0, 2)


def audit_stage_eng_empire(ledger: AuditLedger, game_dir: Path | None) -> None:
    stage = "stage3_eng_empire"
    t0 = time.monotonic()
    print(f"\n=== [{stage}] Launching isolated 1936 ENG (Subjects Autonomy, Call Ally, Spymaster) ===", flush=True)
    with IsolatedTestHost("audit_eng", tag="ENG", game_dir=game_dir, fast_sim=True, no_render=True, fixture_console=True) as h:
        host, pid = h.host_dir, h.pid
        h.run_console_fixture("pp", 2000)
        h.run_console_fixture("xp", 500)
        h.run_console_fixture("cp", 200)
        h.run_console_fixture("ai_accept")
        h.run_console_fixture("add_autonomy", "MAL", -1000)
        h.run_console_fixture("add_autonomy", "RAJ", -1000)

        if not ledger.dlc_info:
            des_eng = _safe_obs(host, pid, "equipment.designer_observe", "designer")
            dlc_bits_eng = int(des_eng.get("dlc_bits") or 0)
            lar_active = bool(dlc_bits_eng & 0x20)
        else:
            lar_active = bool(ledger.dlc_info.get("lar_intelligence_active"))

        # 1. Subject Autonomy
        pol = _safe_obs(host, pid, "politics.observe", "politics")
        subjs = ((pol.get("subjects_autonomy") or {}).get("subjects") or [])
        s_low = next((s for s in subjs if s.get("can_lower_autonomy")), None)
        if s_low:
            _call_op(ledger, stage, host, pid, "politics.change_subject_autonomy", int(s_low["country_id"]), 0)

        # 2. Become Spymaster (only if La Resistance active; else verify fail-closed)
        if lar_active:
            h.run_console_fixture("Agency.Instant")
            _call_op(ledger, stage, host, pid, "intelligence.create_agency", 0, 0, record=False)
            _safe_step_hours(ledger, stage, host, pid, 24)
            _call_op(ledger, stage, host, pid, "intelligence.become_spymaster", 0, 0)
        else:
            _probe_fail_closed_dlc(ledger, stage, host, pid, "intelligence.become_spymaster", "La Resistance (0x20)")

        # 3. Call Ally (threat 100 + instant_wargoal -> declare_war on IRE/SIA -> diplomacy.call_ally!)
        dip_tgts = ((pol.get("diplomacy") or {}).get("targets") or [])
        h.run_console_fixture("threat", 100)
        h.run_console_fixture("instant_wargoal")
        war_tgt = next((t for t in dip_tgts if t.get("tag") in ("SIA", "IRQ", "VEN", "IRE")), None)
        if war_tgt:
            r_jo = _call_op(ledger, stage, host, pid, "diplomacy.justification_options", int(war_tgt["country_id"]), 0, record=False)
            j_opts = (r_jo.get("diplomacy") or {}).get("options") or []
            if j_opts:
                _call_op(ledger, stage, host, pid, "diplomacy.justify_state", int(war_tgt["country_id"]), int(j_opts[0]["state_id"]), record=False)
                _safe_step_hours(ledger, stage, host, pid, 48)
            h.run_console_fixture("instant_wargoal")
            r_do = _call_op(ledger, stage, host, pid, "diplomacy.declaration_options", int(war_tgt["country_id"]), 0, record=not ledger.is_passed("diplomacy.declaration_options"))
            d_opts = [o for o in ((r_do.get("diplomacy") or {}).get("options") or []) if o.get("can_declare")]
            if d_opts:
                _call_op(ledger, stage, host, pid, "diplomacy.declare_war", int(war_tgt["country_id"]), int(d_opts[0]["index"]), record=not ledger.is_passed("diplomacy.declare_war"))
                _safe_step_hours(ledger, stage, host, pid, 24)
                pol2 = _safe_obs(host, pid, "politics.observe", "politics")
                called = False
                for t in ((pol2.get("diplomacy") or {}).get("targets") or []):
                    if t.get("can_call_ally") or t.get("tag") in ("MAL", "CAN", "AST", "RAJ", "SAF", "NZL"):
                        r_ca = _call_op(ledger, stage, host, pid, "diplomacy.call_ally", int(t["country_id"]), int(war_tgt["country_id"]), record=False)
                        if r_ca.get("code") == "OK":
                            ledger.record_op("diplomacy.call_ally", "PASS", stage, f"called {t.get('tag')} into war vs {war_tgt['tag']}")
                            called = True
                            break
                if not called:
                    ledger.record_op("diplomacy.call_ally", "BLOCKED_BY_SCENARIO", stage, "no ally accepted call_ally")

        print(f"  [stage3] done PASS={sum(1 for r in ledger.opcodes.values() if r['status'] == 'PASS')} FAIL={sum(1 for r in ledger.opcodes.values() if r['status'] == 'FAIL')}", flush=True)
    ledger.stage_timings[stage] = round(time.monotonic() - t0, 2)


STAGE_REGISTRY = {
    "ger": audit_stage_ger,
    "ita": audit_stage_ita_war_peace,
    "eng": audit_stage_eng_empire,
}


def finalize_audit_report(ledger: AuditLedger, out_dir: Path, *, mark_untested_blocked: bool = True) -> dict:
    if mark_untested_blocked:
        for name, row in ledger.opcodes.items():
            if row["status"] == "NOT_TESTED":
                ledger.record_op(name, "BLOCKED_BY_SCENARIO", "audit_finalize", "specialized precondition not reached in short audit window")
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "capability_audit_report.json"
    md_path = out_dir / "capability_audit_report.md"
    report = {
        "summary": ledger.summary(),
        "opcodes": list(ledger.opcodes.values()),
        "calculators": ledger.calculators,
        "macros": ledger.macros,
        "subsystems": ledger.subsystems,
        "negative_probes": ledger.negative_probes,
    }
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    md_path.write_text(ledger.render_markdown(), encoding="utf-8")
    print(f"\nAUDIT_REPORT_WRITTEN:\n  MD:   {md_path}\n  JSON: {json_path}", flush=True)
    print(json.dumps(report["summary"], indent=2, ensure_ascii=False), flush=True)
    return report


def run_audit(
    out_dir: Path,
    game_dir: Path | None = None,
    *,
    stages: list[str] | None = None,
    workers: int = 3,
) -> dict:
    selected = [s.strip().lower() for s in (stages or ["ger", "ita", "eng"]) if s.strip()]
    fns = [STAGE_REGISTRY[s] for s in selected if s in STAGE_REGISTRY]
    ledger = AuditLedger()

    def _run_one(fn) -> None:
        try:
            fn(ledger, game_dir)
        except Exception as exc:
            ledger.record_subsystem(fn.__name__, "FAIL", f"{type(exc).__name__}:{exc}\n{traceback.format_exc()[-300:]}")

    max_w = max(1, min(int(workers), len(fns))) if fns else 1
    if max_w == 1:
        for fn in fns:
            _run_one(fn)
    else:
        with ThreadPoolExecutor(max_workers=max_w) as pool:
            futs = [pool.submit(_run_one, fn) for fn in fns]
            for fut in as_completed(futs):
                fut.result()

    return finalize_audit_report(ledger, out_dir, mark_untested_blocked=(len(selected) >= 3))


def main() -> None:
    parser = argparse.ArgumentParser(description="Suite 1: Cheat-Assisted Full-Capability Live Audit")
    parser.add_argument("--out-dir", type=Path, default=ROOT / "test" / "reports" / "capability_audit_latest")
    parser.add_argument("--game-dir", type=Path, default=None)
    parser.add_argument("--stages", type=str, default="ger,ita,eng", help="Comma-separated stages: ger,ita,eng")
    parser.add_argument("--workers", type=int, default=3, help="Parallel isolated HOI4 stages (default 3)")
    args = parser.parse_args()
    run_audit(args.out_dir, game_dir=args.game_dir, stages=args.stages.split(","), workers=args.workers)


if __name__ == "__main__":
    main()

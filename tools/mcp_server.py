"""Stdlib-only stdio MCP server exposing structured HOI4 observation & validated semantic actions.

Allows external agent tools (Antigravity, Claude Code, Codex, OpenCode, etc.) to
inspect game digests, drill down into domains read-only, and submit validated
single/batched actions directly via Model Context Protocol without external LLM API keys.
"""

import argparse
from contextlib import redirect_stdout
import copy
import difflib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = ROOT / "tools"
TEST_AGENT_DIR = ROOT / "test" / "modules" / "agent_bridge"
for _p in (TOOLS_DIR, TEST_AGENT_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import act as hoi4_act_mod  # noqa: E402
import batch_helpers  # noqa: E402
import bot_strategy  # noqa: E402
import briefing  # noqa: E402
import campaign_memory  # noqa: E402
import decision_feedback  # noqa: E402
import deploy_real_game  # noqa: E402
import episode  # noqa: E402
import hoi4_calculators  # noqa: E402
import host_process  # noqa: E402
import llm_player  # noqa: E402
from loop_detector import LoopDetector  # noqa: E402
import mcp_macros  # noqa: E402
import plan_guard  # noqa: E402
from private_host_scope import private_host_allowed  # noqa: E402
from private_game_process import HiddenGame, launch_private_game
import player_session_recoverable as recoverable  # noqa: E402
from state_digest import (  # noqa: E402
    ALL_SECTIONS,
    CACHED_OPTION_KEYS,
    _digest_politics,
    build_delta_digest,
    build_digest,
    clean_text,
    compute_state_diff,
    enrich_cached_option_payload,
    extract_domain_detail,
)
import semantic_resolver  # noqa: E402
import strategic_planner  # noqa: E402
import theater_map  # noqa: E402
import watch_llm_play  # noqa: E402
import world_intel  # noqa: E402

import land_routes  # noqa: E402
import mcp_fast_batch  # noqa: E402
import mcp_schemas  # noqa: E402
from mcp_schemas import (  # noqa: E402
    PROMPT_SPECS,
    PROTOCOL_VERSION,
    RESOURCE_SPECS,
    SERVER_INFO,
    TOOL_SPECS,
    _AUTO_QUOTE_SPECS,
    _BATCH_QUOTE_DEPS,
    _INDEX0_ONLY_OPS,
    _INSPECT_DOMAIN_ALIASES,
    _PLAN_UPDATE_FIELDS,
    _PROMPT_BY_NAME,
    _QUOTE_DEPENDENT_ERRORS,
    _RESOURCE_BY_URI,
    _SOLO_ONLY_OPS,
    _TERMINAL_ONLY_OPS,
    _TOOL_NAME_SUGGESTIONS,
    _render_prompt,
)
import mcp_wait_loop  # noqa: E402


def _process_creation_time(pid):
    """Return the Windows process creation FILETIME for a live pid, or None when the process is gone."""
    if os.name != "nt" or not isinstance(pid, int) or pid <= 0:
        return None
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    k.OpenProcess.restype = wintypes.HANDLE
    k.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.POINTER(wintypes.FILETIME),) * 4
    k.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    k.CloseHandle.argtypes = (wintypes.HANDLE,)
    h = k.OpenProcess(0x1000 | 0x100000, False, pid)
    if not h:
        return None
    try:
        if k.WaitForSingleObject(h, 0) != 258:
            return None
        t = [wintypes.FILETIME() for _ in range(4)]
        if not k.GetProcessTimes(h, *(ctypes.byref(x) for x in t)):
            return None
        return (t[0].dwHighDateTime << 32) | t[0].dwLowDateTime
    finally:
        k.CloseHandle(h)


def _dedupe_popup_decisions(decisions):
    """Coalesce duplicate `events.dismiss_popup` items targeting the same popup ID inside one batch."""
    deduped = []
    seen_popup_ids = set()
    coalesced = 0
    for d in decisions:
        if isinstance(d, dict) and d.get("operation") == "events.dismiss_popup":
            try:
                pid = int(d.get("parameter", 0))
            except (TypeError, ValueError):
                pid = 0
            if pid != 0:
                if pid in seen_popup_ids:
                    coalesced += 1
                    continue
                seen_popup_ids.add(pid)
        deduped.append(d)
    return deduped, coalesced


def _coalesce_training_decisions(decisions):
    """Coalesce repeated `military.train` actions for the same (template, province, series) inside one batch."""
    out = []
    slot_by_key = {}
    coalesced = 0
    for d in decisions:
        if not isinstance(d, dict) or d.get("operation") != "military.train":
            out.append(d)
            continue
        p_raw = d.get("parameter", 0)
        s_raw = d.get("secondary", 0)
        cnt_raw = d.get("count")
        ser_raw = d.get("series")
        # Only auto-coalesce unpacked template index or string name (leave pre-packed ints alone if count/series unset and > 255)
        if isinstance(p_raw, int) and not isinstance(p_raw, bool) and p_raw > 255:
            t_idx = p_raw & 0xFF
            par = ((p_raw >> 8) & 0xFF) or 1
            ser_b = (p_raw >> 16) & 0xFF
            ser_norm = "infinite" if ser_b == 255 else (ser_b or 1)
            key = ("idx", t_idx, s_raw, ser_norm)
            add_cnt = par
        else:
            if isinstance(cnt_raw, int) and not isinstance(cnt_raw, bool) and 1 <= cnt_raw <= 64:
                add_cnt = cnt_raw
            elif cnt_raw is None:
                add_cnt = 1
            else:
                out.append(d)
                continue
            if ser_raw is None:
                ser_norm = 1
            elif isinstance(ser_raw, str) and ser_raw.strip().lower() in ("infinite", "inf", "0"):
                ser_norm = "infinite"
            elif isinstance(ser_raw, int) and not isinstance(ser_raw, bool) and ser_raw == 0:
                ser_norm = "infinite"
            else:
                ser_norm = ser_raw
            p_key = p_raw.strip().lower() if isinstance(p_raw, str) else p_raw
            key = ("raw", p_key, s_raw, ser_norm)
        prev_idx = slot_by_key.get(key)
        if prev_idx is not None:
            prev_d = out[prev_idx]
            prev_cnt = prev_d.get("count")
            if not (isinstance(prev_cnt, int) and not isinstance(prev_cnt, bool)):
                prev_cnt = ((prev_d["parameter"] >> 8) & 0xFF or 1) if isinstance(prev_d.get("parameter"), int) and prev_d["parameter"] > 255 else 1
            if prev_cnt + add_cnt <= 64:
                merged = dict(prev_d)
                if isinstance(merged.get("parameter"), int) and not isinstance(merged.get("parameter"), bool) and merged["parameter"] > 255:
                    merged["parameter"] = merged["parameter"] & 0xFF
                merged["count"] = prev_cnt + add_cnt
                if ser_norm == "infinite":
                    merged["series"] = "infinite"
                elif ser_norm != 1:
                    merged["series"] = ser_norm
                out[prev_idx] = merged
                coalesced += 1
                continue
        item = dict(d)
        slot_by_key[key] = len(out)
        out.append(item)
    return out, coalesced


def _partition_mcp_chunks(decisions):
    """Partition 1..16 MCP decisions into maximal native-valid chunks so SOLO/TERMINAL/options chains auto-sequence."""
    chunks = []
    cur = []
    for d in decisions:
        op = d.get("operation") if isinstance(d, dict) else None
        sec_val = d.get("secondary") if isinstance(d, dict) else None
        is_prod_delete = op in ("production.assign", "production.assign_dockyards") and sec_val in (0, "0")
        is_solo = (
            op in ("military.army_fill", "military.pull_reserve")
            or (
                op in batch_helpers.REQUIRES_INITIAL_REVISION_OPERATIONS
                and op in batch_helpers.TERMINAL_BATCH_OPERATIONS
            )
        )
        is_idx0 = op in batch_helpers.REQUIRES_INITIAL_REVISION_OPERATIONS
        # Context-shifting ops (deploy, accept_popup, redeploy, cancel, army_training, military.train,
        # and 0-factory production line deletions) end their chunk so queue/line indices refresh cleanly.
        is_term = (
            op in batch_helpers.TERMINAL_BATCH_OPERATIONS
            or op in ("military.army_training", "events.accept_popup", "military.redeploy", "military.cancel", "military.train")
            or is_prod_delete
        )
        if is_solo:
            if cur:
                chunks.append(cur)
                cur = []
            chunks.append([d])
            continue
        if is_idx0 and cur:
            chunks.append(cur)
            cur = []
        cur.append(d)
        if is_term:
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    return chunks




class Hoi4McpRuntime:
    """Stateful session orchestrator backing MCP tool calls cleanly without stdout noise."""

    def __init__(
        self,
        *,
        session_cls=None,
        existing_pids_fn=None,
        launch_fn=None,
        wait_ready_fn=None,
        close_proc_fn=None,
        stage_host_fn=None,
        real_host_dir=None,
    ):
        self._purging_zero_lines = False
        self.session_cls = session_cls or recoverable.RecoverablePlayerSession
        self.existing_pids_fn = existing_pids_fn or (lambda: host_process.pids("hoi4.exe"))
        self.launch_fn = launch_fn or self._default_launch_proc
        self.wait_ready_fn = wait_ready_fn or watch_llm_play.wait_until_ready
        self.close_proc_fn = close_proc_fn or self._close_private_process
        self.stage_host_fn = stage_host_fn or self._default_stage_host
        self.real_host_dir = Path(real_host_dir).resolve() if real_host_dir is not None else None

        self.session = None
        self.spawned_proc = None
        self._spawned_pid = None
        self._spawned_ctime = None
        self.host_path = None
        self.pid = None
        self._pid_ctime = None
        self.prev_digest_state = None
        self.last_stop_code = None
        self.last_resynced_on_error = False
        self.last_stale_context = None
        self.briefing_dir = None
        self._pending_briefing_dir = None
        self._last_wait_meta = {}
        self._last_allowed_ops = None
        self.guard_mode = "advisory"
        self.loop_detector = LoopDetector()
        self.memory = campaign_memory.CampaignMemory()
        self._diag_warnings = []

    def _record_diag(self, context, exc):
        """Record a non-fatal helper exception without ever writing to MCP stdout or raising."""
        entry = {"context": str(context), "type": type(exc).__name__, "error": str(exc)[:240]}
        self._diag_warnings.append(entry)
        if len(self._diag_warnings) > 50:
            del self._diag_warnings[:-50]
        if os.environ.get("HOI4_MCP_DEBUG", "").strip().lower() in ("1", "true", "yes", "on"):
            line = f"[hoi4-mcp-diag] {entry['context']}: {entry['type']}: {entry['error']}\n"
            try:
                err_stream = sys.stderr
                if err_stream is None:
                    return
                try:
                    err_stream.write(line)
                except UnicodeEncodeError:
                    enc = getattr(err_stream, "encoding", None) or "ascii"
                    err_stream.write(line.encode(enc, errors="replace").decode(enc, errors="replace"))
                err_stream.flush()
            except Exception:
                return

    def recent_diagnostics(self, limit=20):
        """Return recent bounded non-fatal diagnostic entries captured by this runtime."""
        n = max(1, min(50, int(limit or 20)))
        return list(self._diag_warnings[-n:])

    @staticmethod
    def _close_private_process(process):
        if isinstance(process, HiddenGame):
            process.terminate()
            process.wait(timeout=10)
            return process.poll() is not None
        return bool(host_process.close(process, timeout=45.0))

    def _clear_spawned_proc(self):
        self.spawned_proc = None
        self._spawned_pid = None
        self._spawned_ctime = None

    def _clear_active_session(self):
        self.session = None
        self.host_path = None
        self.pid = None
        self.prev_digest_state = None
        self._pid_ctime = None
        self._last_allowed_ops = None
        self.last_stop_code = None
        self.last_native_failure = None
        self.last_resynced_on_error = False
        self.last_stale_context = None
        self._last_wait_meta = {}
        self.loop_detector = LoopDetector()
        self.memory = campaign_memory.CampaignMemory()

    def _spawned_proc_pid(self):
        if self._spawned_pid is not None:
            return int(self._spawned_pid)
        raw_pid = getattr(self.spawned_proc, "pid", None)
        return int(raw_pid) if raw_pid is not None else None

    def _session_matches_spawned(self):
        """Return True iff the active session PID/creation-time belongs to self.spawned_proc."""
        if self.spawned_proc is None or self.pid is None:
            return False
        spawned_pid = self._spawned_proc_pid()
        if spawned_pid is None or int(self.pid) != spawned_pid:
            return False
        pid_ctime = getattr(self, "_pid_ctime", None)
        spawned_ctime = getattr(self, "_spawned_ctime", None)
        if pid_ctime is not None and spawned_ctime is not None and pid_ctime != spawned_ctime:
            return False
        return True

    def _close_spawned_proc(self):
        if self.spawned_proc is None:
            return False, None, None
        target_pid = self._spawned_proc_pid()
        try:
            closed = bool(self.close_proc_fn(self.spawned_proc))
        except Exception as exc:
            return False, None, f"{type(exc).__name__}: {exc}"
        if closed:
            self._clear_spawned_proc()
            return True, target_pid, None
        return False, None, "CLOSE_PROCESS_RETURNED_FALSE"

    @staticmethod
    def _default_stage_host(paths, *, game_dir=None, carrier_build=True):
        cmd = [
            sys.executable,
            str(TOOLS_DIR / "prepare_test_host.py"),
            "--host",
            str(paths["host"]),
            "--userdata",
            str(paths["userdata"]),
            "--game",
            str((Path(game_dir) if game_dir else (Path(os.environ["HOI4_GAME_DIR"]) if os.environ.get("HOI4_GAME_DIR", "").strip() else ROOT.parent)).resolve()),
        ]
        if paths.get("nosound"):
            cmd.append("--nosound")
        if carrier_build:
            cmd.append("--carrier-build")
        proc = subprocess.run(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if proc.returncode != 0:
            raise RuntimeError(f"STAGE_HOST_FAILED:{proc.returncode}:{(proc.stderr or proc.stdout).strip()}")

    @staticmethod
    def _default_launch_proc(paths, tag):
        cmd = [
            str(paths["host"] / "hoi4.exe"),
            "-gdpr-compliant",
            "-nolauncher",
            f"-start_tag={tag}",
            "-no-plugin-console",
        ]
        env = watch_llm_play.build_launch_env(ROOT, paths["run_dir"])
        return launch_private_game(cmd, paths["host"], env, hidden_desktop=paths.get("hidden_desktop", False),
                                   nosound=paths.get("nosound", False))

    def _require_session(self):
        if self.session is None:
            raise ValueError("NO_ACTIVE_SESSION_CALL_LAUNCH_OR_ATTACH_FIRST")
        self._check_host_alive()
        return self.session

    def _check_host_alive(self):
        """Fail with HOST_PROCESS_GONE when the attached hoi4.exe exited or was replaced (pid + creation time)."""
        if self._host_alive() is False:
            try:
                live = [int(p) for p in (self.existing_pids_fn() or [])]
            except Exception:
                live = []
            raise ValueError(
                f"HOST_PROCESS_GONE:attached_pid={self.pid}:live_pids={live}: the attached game process exited or was replaced; "
                "call hoi4_finish_session, then hoi4_attach_session (pid auto-detected when exactly one hoi4.exe runs)."
            )

    def _host_alive(self):
        if self.pid is None:
            return None
        if self._session_matches_spawned():
            poll_fn = getattr(self.spawned_proc, "poll", None)
            if callable(poll_fn):
                try:
                    if poll_fn() is not None:
                        return False
                    return True
                except Exception as exc:
                    self._record_diag("host_alive.poll", exc)
        want = getattr(self, "_pid_ctime", None)
        if want is None:
            return None
        return _process_creation_time(self.pid) == want

    def _remaining(self, session):
        limits = session.record.get("limits") or {}
        rem_actions = None if limits.get("actions") is None else int(limits["actions"]) - session.record["actions"]
        rem_hours = None if limits.get("hours") is None else int(limits["hours"]) - session.record["charged_hours"]
        deadline = getattr(session, "deadline", None)
        rem_wall = None if deadline is None else round(max(0.0, deadline - time.monotonic()), 1)
        return {
            "actions": rem_actions,
            "game_hours": rem_hours,
            "wall_seconds": rem_wall,
        }

    def _refresh_map_if_available(self, session, *, force=False, after_world_step=False):
        st = getattr(session, "state", None)
        host = getattr(session, "host", None)
        pid = getattr(session, "pid", None)
        if not isinstance(st, dict) or host is None or pid is None:
            return
        if not ((st.get("snapshot") or {}).get("capabilities") or {}).get("military", {}).get("available"):
            return
        cur_rev = (st.get("snapshot") or {}).get("action_revision")
        cur_map = st.get("map")
        at_war = bool(((st.get("military") or {}).get("war_context") or {}).get("at_war"))
        if isinstance(cur_map, dict) and cur_map.get("available") is True:
            if not force and (cur_map.get("_rev") == cur_rev or (not at_war and not after_world_step)):
                return
        try:
            if not (Path(host) / "reports").is_dir():
                return
            resp = hoi4_act_mod.act(host, pid, "map.observe", snapshot=st["snapshot"])
            if isinstance(resp, dict) and resp.get("code") == "OK" and isinstance(resp.get("map"), dict):
                resp["map"]["_rev"] = cur_rev
                st["map"] = resp["map"]
                self._track_territory(st)
        except Exception as exc:
            self._record_diag("refresh.map", exc)

    def _refresh_world_if_available(self, session, *, force=False):
        st = getattr(session, "state", None)
        host = getattr(session, "host", None)
        pid = getattr(session, "pid", None)
        if not isinstance(st, dict) or host is None or pid is None:
            return
        if not ((st.get("snapshot") or {}).get("capabilities") or {}).get("politics", {}).get("available"):
            return
        cur_rev = (st.get("snapshot") or {}).get("action_revision")
        cur_wl = st.get("world_live")
        if not force and isinstance(cur_wl, dict) and cur_wl.get("available") is True and cur_wl.get("_rev") == cur_rev:
            return
        try:
            if not (Path(host) / "reports").is_dir():
                return
            resp = hoi4_act_mod.act(host, pid, "world.observe", snapshot=st["snapshot"])
            if isinstance(resp, dict) and resp.get("code") == "OK" and isinstance(resp.get("world"), dict):
                resp["world"]["_rev"] = cur_rev
                st["world_live"] = resp["world"]
        except Exception as exc:
            self._record_diag("refresh.world", exc)

    @staticmethod
    def _market_missing_or_stale(state):
        if not isinstance(state, dict):
            return True
        mkt = state.get("market")
        if not isinstance(mkt, dict) or mkt.get("available") is not True:
            return True
        snap = state.get("snapshot") or {}
        cur_world = (snap.get("world") or {}).get("incarnation") if isinstance(snap.get("world"), dict) else snap.get("world")
        cur_rev = snap.get("action_revision")
        return mkt.get("world") != cur_world or mkt.get("action_revision") != cur_rev

    def _refresh_market_if_available(self, session, *, force=False):
        st = getattr(session, "state", None)
        host = getattr(session, "host", None)
        pid = getattr(session, "pid", None)
        if not isinstance(st, dict) or host is None or pid is None:
            return None
        snap = st.get("snapshot") or {}
        caps = snap.get("capabilities") or {}
        if not (caps.get("politics") or {}).get("available"):
            return None
        dip_sup = ((st.get("politics") or {}).get("diplomacy") or {}).get("supported_actions") or []
        act_allowed = (caps.get("actions") or {}).get("allowed") or []
        if "market.observe" not in dip_sup and "market.observe" not in act_allowed:
            return None
        if not force and not self._market_missing_or_stale(st):
            return st.get("market")
        try:
            act_fn = hoi4_act_mod.act
            has_mock = hasattr(act_fn, "return_value") or hasattr(act_fn, "side_effect")
            if not (Path(host) / "reports").is_dir() and not has_mock:
                return None
            resp = act_fn(host, pid, "market.observe", snapshot=snap)
            if isinstance(resp, dict) and resp.get("code") == "OK" and isinstance(resp.get("market"), dict):
                cur_world = (snap.get("world") or {}).get("incarnation") if isinstance(snap.get("world"), dict) else snap.get("world")
                resp["market"].setdefault("world", cur_world)
                resp["market"].setdefault("action_revision", snap.get("action_revision"))
                st["market"] = resp["market"]
                return st["market"]
        except Exception as exc:
            self._record_diag("refresh.market", exc)
        return None

    @staticmethod
    def _designer_missing_or_stale(state):
        if not isinstance(state, dict):
            return True
        des = state.get("designer")
        if not isinstance(des, dict) or des.get("available") is not True:
            return True
        snap = state.get("snapshot") or {}
        cur_world = (snap.get("world") or {}).get("incarnation") if isinstance(snap.get("world"), dict) else snap.get("world")
        cur_rev = snap.get("action_revision")
        return des.get("world") != cur_world or des.get("action_revision") != cur_rev

    def _refresh_designer_if_available(self, session, *, force=False):
        st = getattr(session, "state", None)
        host = getattr(session, "host", None)
        pid = getattr(session, "pid", None)
        if not isinstance(st, dict) or host is None or pid is None:
            return None
        snap = st.get("snapshot") or {}
        caps = snap.get("capabilities") or {}
        if not (caps.get("production") or {}).get("available"):
            return None
        prd_dom = st.get("production") or {}
        act_allowed = (caps.get("actions") or {}).get("allowed") or []
        if prd_dom.get("designer_supported") is not True and "equipment.designer_observe" not in act_allowed:
            return None
        if not force and not self._designer_missing_or_stale(st):
            return st.get("designer")
        try:
            act_fn = hoi4_act_mod.act
            has_mock = hasattr(act_fn, "return_value") or hasattr(act_fn, "side_effect")
            if not (Path(host) / "reports").is_dir() and not has_mock:
                return None
            resp = act_fn(host, pid, "equipment.designer_observe", snapshot=snap)
            if isinstance(resp, dict) and resp.get("code") == "OK" and isinstance(resp.get("designer"), dict):
                cur_world = (snap.get("world") or {}).get("incarnation") if isinstance(snap.get("world"), dict) else snap.get("world")
                resp["designer"].setdefault("world", cur_world)
                resp["designer"].setdefault("action_revision", snap.get("action_revision"))
                st["designer"] = resp["designer"]
                return st["designer"]
        except Exception as exc:
            self._record_diag("refresh.designer", exc)
        return None

    @staticmethod
    def _cached_query_missing_or_stale(state, key):
        if not isinstance(state, dict):
            return True
        val = state.get(key)
        if not isinstance(val, dict) or val.get("available") is not True:
            return True
        snap = state.get("snapshot") or {}
        cur_world = (snap.get("world") or {}).get("incarnation") if isinstance(snap.get("world"), dict) else snap.get("world")
        cur_rev = snap.get("action_revision")
        return val.get("world") != cur_world or val.get("action_revision") != cur_rev

    def _refresh_cached_dlc_query(self, session, *, op, dest_key, cap_domain, domain_flag, force=False):
        st = getattr(session, "state", None)
        host = getattr(session, "host", None)
        pid = getattr(session, "pid", None)
        if not isinstance(st, dict) or host is None or pid is None:
            return None
        snap = st.get("snapshot") or {}
        caps = snap.get("capabilities") or {}
        if not (caps.get(cap_domain) or {}).get("available"):
            return None
        dom_obj = st.get(cap_domain) or {}
        act_allowed = (caps.get("actions") or {}).get("allowed") or []
        if dom_obj.get(domain_flag) is not True and op not in act_allowed:
            return None
        if not force and not self._cached_query_missing_or_stale(st, dest_key):
            return st.get(dest_key)
        try:
            act_fn = hoi4_act_mod.act
            has_mock = hasattr(act_fn, "return_value") or hasattr(act_fn, "side_effect")
            if not (Path(host) / "reports").is_dir() and not has_mock:
                return None
            resp = act_fn(host, pid, op, snapshot=snap)
            if isinstance(resp, dict) and resp.get("code") == "OK" and isinstance(resp.get(dest_key), dict):
                cur_world = (snap.get("world") or {}).get("incarnation") if isinstance(snap.get("world"), dict) else snap.get("world")
                resp[dest_key].setdefault("world", cur_world)
                resp[dest_key].setdefault("action_revision", snap.get("action_revision"))
                st[dest_key] = resp[dest_key]
                return st[dest_key]
        except Exception as exc:
            self._record_diag(f"refresh.{dest_key}", exc)
        return None

    def _refresh_occupation_if_available(self, session, *, force=False):
        return self._refresh_cached_dlc_query(
            session, op="occupation.observe", dest_key="occupation",
            cap_domain="politics", domain_flag="occupation_supported", force=force,
        )

    def _refresh_mio_if_available(self, session, *, force=False):
        return self._refresh_cached_dlc_query(
            session, op="mio.observe", dest_key="mio",
            cap_domain="production", domain_flag="mio_traits_supported", force=force,
        )

    def _refresh_intelligence_if_available(self, session, *, force=False):
        return self._refresh_cached_dlc_query(
            session, op="intelligence.observe", dest_key="intelligence",
            cap_domain="politics", domain_flag="intelligence_supported", force=force,
        )

    @staticmethod
    def _collect_localizable_keys(st):
        keys = set()
        if not isinstance(st, dict):
            return []
        for tag in (((st.get("snapshot") or {}).get("state") or {}).get("player_country") or {}), ((st.get("research") or {}).get("country") or {}):
            if isinstance(tag, dict) and tag.get("tag"):
                keys.add(str(tag["tag"]))
        foc = st.get("focus") or {}
        if isinstance(foc.get("current"), dict) and foc["current"].get("name"):
            keys.add(str(foc["current"]["name"]))
        for c in (foc.get("candidates") or []):
            if isinstance(c, dict) and c.get("name"):
                keys.add(str(c["name"]))
        res = st.get("research") or {}
        for s in (res.get("slots") or []):
            if isinstance(s, dict) and s.get("technology"):
                keys.add(str(s["technology"]))
        for c in (res.get("candidates") or []):
            if isinstance(c, dict) and c.get("name"):
                keys.add(str(c["name"]))
        prd = st.get("production") or {}
        for ln in (prd.get("lines") or []):
            if isinstance(ln, dict) and ln.get("equipment"):
                keys.add(str(ln["equipment"]))
        for c in (prd.get("equipment_choices") or []):
            if isinstance(c, dict) and c.get("name"):
                keys.add(str(c["name"]))
        for m in (prd.get("mios") or []):
            if isinstance(m, dict) and m.get("key"):
                keys.add(str(m["key"]))
        pol = st.get("politics") or {}
        for it in (pol.get("laws") or []):
            if isinstance(it, dict) and it.get("name"):
                keys.add(str(it["name"]))
        for it in (pol.get("ideas") or []):
            if isinstance(it, dict) and it.get("key"):
                keys.add(str(it["key"]))
            for v in (((it.get("effects") or {}).get("values")) or []):
                if isinstance(v, dict):
                    if v.get("localization_key"):
                        keys.add(str(v["localization_key"]))
                    if v.get("key"):
                        keys.add(f"MODIFIER_{str(v['key']).upper()}")
        doc = pol.get("doctrines") or {}
        for g in (doc.get("grand_candidates") or []) + (doc.get("sub_candidates") or []):
            if isinstance(g, dict) and g.get("key"):
                keys.add(str(g["key"]))
        for d in ((pol.get("decisions") or {}).get("decisions") or []):
            if isinstance(d, dict):
                if d.get("key"):
                    keys.add(str(d["key"]))
                if d.get("category_key"):
                    keys.add(str(d["category_key"]))
        dip = pol.get("diplomacy") or {}
        for t in (dip.get("targets") or []):
            if isinstance(t, dict) and t.get("tag"):
                keys.add(str(t["tag"]))
        fac = dip.get("faction")
        if isinstance(fac, dict) and fac.get("key"):
            keys.add(str(fac["key"]))
        wl = st.get("world_live") or {}
        for wc in (wl.get("countries") or []):
            if not isinstance(wc, dict):
                continue
            for fk in ("tag", "ideology_group"):
                if wc.get(fk):
                    keys.add(str(wc[fk]))
            if isinstance(wc.get("faction"), dict) and wc["faction"].get("key"):
                keys.add(str(wc["faction"]["key"]))
            for it in (wc.get("ideas") or []):
                if isinstance(it, dict) and it.get("key"):
                    keys.add(str(it["key"]))
            for tk in (wc.get("researched_technologies") or []):
                if tk:
                    keys.add(str(tk))
        rt_map = st.get("map") if isinstance(st.get("map"), dict) else {}
        for p in (rt_map.get("provinces") or []):
            if not isinstance(p, dict):
                continue
            sid = p.get("s")
            pid = p.get("id")
            if isinstance(sid, int) and sid > 0:
                keys.add(f"STATE_{sid}")
            if isinstance(pid, int) and pid > 0 and (p.get("vp") or 0) > 0:
                keys.add(f"VICTORY_POINTS_{pid}")
        terr = ((st.get("strategic_plan") or {}).get("territory") or {})
        lost_all = list(terr.get("lost") or []) + list((terr.get("period_log") or {}).get("lost") or [])
        for lr in lost_all:
            if isinstance(lr, dict):
                if isinstance(lr.get("state_id"), int) and lr["state_id"] > 0:
                    keys.add(f"STATE_{lr['state_id']}")
                if isinstance(lr.get("province"), int) and lr["province"] > 0:
                    keys.add(f"VICTORY_POINTS_{lr['province']}")
        return sorted(k for k in keys if k and len(k) <= 240 and "\n" not in k and "\r" not in k)

    def _refresh_localization(self, session):
        st = getattr(session, "state", None)
        host = getattr(session, "host", None)
        pid = getattr(session, "pid", None)
        if not isinstance(st, dict) or host is None or pid is None:
            return
        if not ((st.get("snapshot") or {}).get("capabilities") or {}).get("politics", {}).get("available"):
            return
        if not (Path(host) / "reports").is_dir():
            return
        cache = st.setdefault("localization", {"language": None, "entries": {}, "missing": []})
        entries = cache.setdefault("entries", {})
        missing_set = set(cache.get("missing") or [])
        wanted = [k for k in self._collect_localizable_keys(st) if k not in entries and k not in missing_set]
        if not wanted:
            return
        try:
            for idx in range(0, len(wanted), 1024):
                batch = wanted[idx:idx + 1024]
                resp = hoi4_act_mod.act(host, pid, "localization.resolve", snapshot=st["snapshot"], localization_keys=batch)
                if not isinstance(resp, dict) or resp.get("code") != "OK":
                    break
                loc_obj = resp.get("localization") or {}
                if loc_obj.get("language"):
                    cache["language"] = loc_obj["language"]
                entries.update(loc_obj.get("entries") or {})
                for mk in (loc_obj.get("missing") or []):
                    missing_set.add(mk)
            cache["missing"] = sorted(missing_set)
            terr = ((st.get("strategic_plan") or {}).get("territory") or {})
            for lr in (terr.get("lost") or []):
                if isinstance(lr, dict):
                    sid, pid = lr.get("state_id"), lr.get("province")
                    if sid and not lr.get("state_name") and entries.get(f"STATE_{sid}"):
                        lr["state_name"] = entries[f"STATE_{sid}"]
                    if pid and not lr.get("province_name") and entries.get(f"VICTORY_POINTS_{pid}"):
                        lr["province_name"] = entries[f"VICTORY_POINTS_{pid}"]
        except Exception as exc:
            self._record_diag("refresh.localization", exc)

    def _track_territory(self, st, *, forced_lost_province=None):
        """Diff runtime province control against the previous map; enemy captures raise a frontline review gate."""
        import campaign_guards as cg
        cur = cg.control_snapshot(st)
        prev = getattr(self, "_prev_control", None)
        if cur is not None:
            self._prev_control = cur
        lost, gained = cg.territory_changes(st, prev) if (cur is not None and prev) else ([], [])
        if isinstance(forced_lost_province, int) and forced_lost_province > 0:
            if not any(isinstance(r, dict) and r.get("province") == forced_lost_province for r in lost):
                rt_map = st.get("map") if isinstance(st.get("map"), dict) else {}
                provs = rt_map.get("provinces") or []
                row = next((p for p in provs if isinstance(p, dict) and p.get("id") == forced_lost_province), {})
                cid_to_tag = rt_map.get("countries") if isinstance(rt_map.get("countries"), dict) else {}
                ctrl = row.get("c")
                sid = row.get("s")
                loc_entries = ((st.get("localization") or {}).get("entries") or {})
                item = {
                    "province": forced_lost_province,
                    "state_id": sid,
                    "vp": row.get("vp", 0),
                    **({"state_name": loc_entries[f"STATE_{sid}"]} if sid and loc_entries.get(f"STATE_{sid}") else {}),
                    **({"province_name": loc_entries[f"VICTORY_POINTS_{forced_lost_province}"]} if loc_entries.get(f"VICTORY_POINTS_{forced_lost_province}") else {}),
                    **({"now_controller": cid_to_tag.get(str(ctrl), f"CID_{ctrl}")} if ctrl else {}),
                }
                lost.append(item)
        if not lost and not gained:
            return
        plan = strategic_planner.ensure_strategic_plan(st)
        terr = plan.setdefault("territory", {})
        date = (((st.get("snapshot") or {}).get("state") or {}).get("date") or {})
        iso = f"{date.get('year', 0):04d}-{date.get('month', 0):02d}-{date.get('day', 0):02d}" if date else None
        log = terr.setdefault("period_log", {"lost": [], "gained": []})
        log["lost"] = (log.get("lost") or [])[-200:] + lost
        log["gained"] = (log.get("gained") or [])[-200:] + gained
        if lost:
            def_plan = plan.get("defense_plan") if isinstance(plan.get("defense_plan"), dict) else {}
            lure_ids = {
                int(s) for s in ((plan.get("current_plan") or {}).get("lure_state_ids") or ())
                if isinstance(s, int) and s > 0
            }
            if def_plan.get("configured") is True:
                base_guarded = {int(s) for s in (def_plan.get("guarded_state_ids") or []) if isinstance(s, int)}
                eval_sids = {int(s) for s in (def_plan.get("evaluated_state_ids") or []) if isinstance(s, int)}
                front_ids = set(strategic_planner.active_frontline_state_ids(st))
                new_front_ids = (front_ids - eval_sids) if base_guarded else set()
                guarded_ids = (base_guarded | new_front_ids) - lure_ids
                triggering_lost = [r for r in lost if isinstance(r, dict) and r.get("state_id") in guarded_ids]
                ignored_lost = [r for r in lost if not (isinstance(r, dict) and r.get("state_id") in guarded_ids)]
            else:
                triggering_lost = [r for r in lost if not (isinstance(r, dict) and r.get("state_id") in lure_ids)]
                ignored_lost = [r for r in lost if isinstance(r, dict) and r.get("state_id") in lure_ids]
            if ignored_lost:
                terr["unguarded_lost"] = ((terr.get("unguarded_lost") or []) + ignored_lost)[-60:]
            if triggering_lost:
                terr["pending_review"] = True
                terr["inspected_after_loss"] = False
                terr["lost"] = ((terr.get("lost") or []) + triggering_lost)[-60:]
                terr.setdefault("since_date", iso)
        if isinstance(getattr(self.session, "record", None), dict):
            self.session.record["strategic_plan"] = plan

    def _clear_territory_review(self, session, reason):
        plan = ((getattr(session, "state", None) or {}).get("strategic_plan") or {})
        terr = plan.get("territory") if isinstance(plan, dict) else None
        if isinstance(terr, dict) and terr.get("pending_review"):
            terr["pending_review"] = False
            terr["last_review"] = {"by": reason, "lost": terr.get("lost") or []}
            terr["lost"] = []
            terr.pop("since_date", None)
            return True
        return False

    def _resolve_map_game_root(self):
        if self.host_path and (Path(self.host_path) / "map" / "unitstacks.txt").is_file():
            return str(self.host_path)
        return None

    def _record_memory_transition(self, prev_state, curr_state):
        if self.memory is None or not isinstance(prev_state, dict) or not isinstance(curr_state, dict):
            return []
        added = self.memory.record_state_transition(prev_state, curr_state)
        if added:
            self.memory.save()
        return added

    def _inject_runtime_overlays(self, digest, state):
        if not isinstance(digest, dict):
            return digest
        if getattr(self.session, "_land_routes", None):
            digest["land_routes"] = land_routes.summary(self.session)
        if self.loop_detector is not None:
            lw = self.loop_detector.analyze()
            if lw is not None:
                digest.setdefault("alerts", {})["loop_intervention"] = lw
                if digest.get("detail") == "delta" and "loop_warning" not in digest:
                    digest["loop_warning"] = lw
        if self.memory is not None:
            date_iso, _ = campaign_memory._extract_state_date(state)
            digest.setdefault("meta", {})["memory_summary"] = self.memory.summary(current_date=date_iso)
        return digest

    def _record_steps_in_loop_detector(self, session, new_steps, status, blocked_by, rejection, fallback_decisions=None):
        if self.loop_detector is None:
            return None
        cur_snap = (getattr(session, "state", None) or {}).get("snapshot") or {}
        cur_date_raw = ((cur_snap.get("state") or {}).get("date") or {}).get("raw")
        cur_rev = cur_snap.get("action_revision")
        interr = (getattr(session, "state", None) or {}).get("interruption")
        interr_code = interr.get("code") if isinstance(interr, dict) else None
        steps = list(new_steps or [])
        if steps:
            for st in steps:
                dec = st.get("decision") if isinstance(st.get("decision"), dict) else {}
                op = st.get("operation") or dec.get("operation")
                if not op:
                    continue
                param = st["parameter"] if "parameter" in st else dec.get("parameter", 0)
                sec = st["secondary"] if "secondary" in st else dec.get("secondary", 0)
                unit = st.get("unit") if "unit" in st else dec.get("unit")
                b_raw = st.get("before_raw")
                a_raw = st.get("after_raw")
                obs_h = max(0, int(a_raw) - int(b_raw)) if isinstance(b_raw, int) and isinstance(a_raw, int) else 0
                st_status = str(st.get("status") or status or "ok").lower()
                if (
                    op in ("time.wait", "time.advance")
                    and status == "noop_blocked"
                    and obs_h <= 0
                    and st_status not in ("locally_rejected", "failed_no_resend", "rejected", "error")
                ):
                    st_status = "noop_blocked"
                elif st_status in ("completed", "observed"):
                    st_status = "ok"
                err_code = st.get("code") or st.get("reason")
                err_msg = st.get("error")
                if st_status == "noop_blocked" and not err_code:
                    err_code = (blocked_by.get("interruption_code") if isinstance(blocked_by, dict) else None) or interr_code or "NOOP_BLOCKED"
                if st_status in ("locally_rejected", "failed_no_resend", "rejected", "error") and not err_code and isinstance(rejection, dict):
                    err_code = rejection.get("reason") or rejection.get("code")
                self.loop_detector.record_attempt(
                    operation=op,
                    parameter=param,
                    secondary=sec,
                    unit=unit,
                    status=st_status,
                    code=err_code,
                    error=err_msg,
                    date_raw=a_raw if isinstance(a_raw, int) else cur_date_raw,
                    action_revision=cur_rev,
                    observed_hours=obs_h,
                )
        elif rejection is not None or fallback_decisions:
            for raw_d in (fallback_decisions or ()):
                if not isinstance(raw_d, dict) or not raw_d.get("operation"):
                    continue
                self.loop_detector.record_attempt(
                    operation=raw_d["operation"],
                    parameter=raw_d.get("parameter", 0),
                    secondary=raw_d.get("secondary", 0),
                    unit=raw_d.get("unit"),
                    status="rejected",
                    code=(rejection.get("reason") if isinstance(rejection, dict) else None) or status,
                    date_raw=cur_date_raw,
                    action_revision=cur_rev,
                    observed_hours=0,
                )
        return self.loop_detector.analyze()

    def _record_exception_attempt(self, session, raw_decision, exc):
        if self.loop_detector is None or not isinstance(raw_decision, dict):
            return None
        op = raw_decision.get("operation")
        if not op:
            return None
        cur_snap = (getattr(session, "state", None) or {}).get("snapshot") or {}
        cur_date_raw = ((cur_snap.get("state") or {}).get("date") or {}).get("raw")
        cur_rev = cur_snap.get("action_revision")
        msg = str(exc)
        code = msg.split(":", 1)[0].strip() if msg else "ERROR"
        try:
            self.loop_detector.record_attempt(
                operation=op,
                parameter=raw_decision.get("parameter", 0),
                secondary=raw_decision.get("secondary", 0),
                unit=raw_decision.get("unit"),
                status="error",
                code=code,
                error=msg,
                date_raw=cur_date_raw,
                action_revision=cur_rev,
                observed_hours=0,
            )
        except Exception:
            return None
        return self.loop_detector.analyze()

    def _apply_guard_mode(self, session, guard_mode=None):
        if guard_mode is not None:
            self.guard_mode = episode.normalize_guard_mode(guard_mode, default="advisory")
        mode = self.guard_mode
        if hasattr(session, "enforce_setup_alerts"):
            session.enforce_setup_alerts = (mode == "guided")
        if isinstance(getattr(session, "state", None), dict):
            session.state["guard_mode"] = mode
            session.state["enforce_setup_alerts"] = (mode == "guided")
            plan = strategic_planner.ensure_strategic_plan(session.state)
            plan["gates_enabled"] = (mode == "guided")
            if isinstance(getattr(session, "record", None), dict):
                session.record["strategic_plan"] = plan

    def _attach_due_milestones(self, state):
        if not isinstance(state, dict) or self.memory is None:
            return
        if hasattr(self.memory, "reconcile_schedules"):
            pruned = self.memory.reconcile_schedules(state)
            if pruned:
                try:
                    self.memory.save()
                except Exception as exc:
                    self._record_diag("memory.save_after_prune", exc)
        date_iso, _ = campaign_memory._extract_state_date(state)
        due_ms = self.memory.due_milestones(date_iso) if date_iso else []
        if due_ms:
            state["_memory_due_milestones"] = due_ms
        else:
            state.pop("_memory_due_milestones", None)

    def _build_digest(self, session, *, full_refresh=False, max_candidates=16, slim=True, detail=None):
        detail_norm = str(detail if detail is not None else ("slim" if slim else "full")).strip().lower()
        if detail_norm not in ("slim", "delta", "full"):
            raise ValueError(f"INVALID_DIGEST_DETAIL:{detail}")
        prev = None if full_refresh else self.prev_digest_state
        self._attach_due_milestones(session.state)
        try:
            if detail_norm == "delta":
                lw = self.loop_detector.analyze() if self.loop_detector is not None else None
                date_iso, _ = campaign_memory._extract_state_date(session.state)
                ms = self.memory.summary(current_date=date_iso) if self.memory is not None else None
                digest = build_delta_digest(
                    session.state,
                    prev_state=prev,
                    loop_warning=lw,
                    memory_summary=ms,
                )
            else:
                is_slim = detail_norm != "full"
                omit_allowed = bool(is_slim and not full_refresh and self._last_allowed_ops is not None)
                digest = build_digest(
                    session.state,
                    prev_state=prev,
                    max_research_candidates=int(max_candidates),
                    slim=is_slim,
                    omit_unchanged_allowed_ops=omit_allowed,
                    prev_allowed_ops=(self._last_allowed_ops if omit_allowed else None),
                )
                if "allowed_operations" in digest.get("meta", {}):
                    self._last_allowed_ops = list(digest["meta"]["allowed_operations"])
        finally:
            if isinstance(getattr(session, "state", None), dict):
                session.state.pop("_memory_due_milestones", None)
        return self._inject_runtime_overlays(digest, session.state)

    def _session_info(self, session, digest):
        snap = session.state["snapshot"]
        return {
            "pid": self.pid,
            "pid_alive": self._host_alive(),
            "host": str(self.host_path) if self.host_path else None,
            "turn": session.record["actions"] + 1,
            "world": snap["world"]["incarnation"],
            "action_revision": snap["action_revision"],
            "guard_mode": self.guard_mode,
            "remaining": self._remaining(session),
            "stop_code": self.last_stop_code,
            "digest": digest,
        }

    def launch_test_game(
        self,
        run_dir,
        *,
        tag="GER",
        game_dir=None,
        carrier_build=True,
        hidden_desktop=False,
        nosound=False,
        ready_timeout=120.0,
        max_actions=None,
        max_hours=None,
        max_seconds=None,
        allow_campaign_load=False,
        guard_mode="advisory",
    ):
        if self.session is not None:
            raise ValueError("SESSION_ALREADY_ACTIVE_FINISH_FIRST")
        clean_tag = str(tag or "GER").strip().upper()
        if not re.fullmatch(r"[A-Z0-9]{2,4}", clean_tag):
            raise ValueError(f"INVALID_COUNTRY_TAG:{tag}")
        existing = self.existing_pids_fn()
        if existing:
            raise RuntimeError(f"EXISTING_HOI4_PROCESSES_DETECTED:{existing}")
        raw_run_p = Path(run_dir)
        resolved_run_dir = raw_run_p if raw_run_p.is_absolute() else (ROOT / raw_run_p)
        paths = watch_llm_play.resolve_run_paths(resolved_run_dir)
        if any(p.exists() for p in (paths["host"], paths["userdata"])):
            raise ValueError("HOST_OR_USERDATA_ALREADY_EXISTS_USE_FRESH_RUN_DIR")
        if paths["output"].exists():
            raise ValueError(f"FRESH_REPORT_REQUIRED:{paths['output']}")
        paths["run_dir"].mkdir(parents=True, exist_ok=True)
        paths["hidden_desktop"] = hidden_desktop
        paths["nosound"] = nosound
        self.stage_host_fn(paths, game_dir=game_dir, carrier_build=carrier_build)
        proc = self.launch_fn(paths, clean_tag)
        self.spawned_proc = proc
        self._spawned_pid = int(proc.pid) if getattr(proc, "pid", None) is not None else None
        self._spawned_ctime = _process_creation_time(self._spawned_pid) if self._spawned_pid is not None else None
        try:
            self.wait_ready_fn(proc, timeout=float(ready_timeout))
            self._pending_briefing_dir = paths["run_dir"] / "briefings"
            return self.attach_session(
                paths["host"],
                proc.pid,
                paths["output"],
                max_actions=max_actions,
                max_hours=max_hours,
                max_seconds=max_seconds,
                allow_campaign_load=allow_campaign_load,
                guard_mode=guard_mode,
            )
        except Exception:
            self._close_spawned_proc()
            raise

    def _resolve_attach_host(self, host):
        if host is None or str(host).strip().lower() in ("", "auto", "real", "real_host"):
            default_real = (ROOT / "test" / "reports" / "real_host").resolve()
            host_p = self.real_host_dir if self.real_host_dir is not None else default_real
            if host_p == default_real:
                if not private_host_allowed(host_p, ROOT):
                    env_game = os.environ.get("HOI4_GAME_DIR", "").strip()
                    real_game = Path(env_game) if env_game else ROOT.parent
                    if (real_game / "hoi4.exe").is_file() and (real_game / "hoi4mcpagent" / "bridge.cfg").is_file():
                        deploy_real_game.ensure_real_host_dir(real_game, ROOT)
                if not private_host_allowed(host_p, ROOT):
                    raise ValueError("REAL_HOST_NOT_PREPARED_RUN_DEPLOY_REAL_GAME")
            else:
                if not ((host_p / "real_host.json").is_file() and (host_p / "reports").is_dir() and (host_p / "userdir.txt").is_file()):
                    raise ValueError("REAL_HOST_NOT_PREPARED_RUN_DEPLOY_REAL_GAME")
            return host_p
        raw_h = Path(host)
        if not raw_h.is_absolute() and (ROOT / raw_h).exists():
            return (ROOT / raw_h).resolve()
        return raw_h

    def _resolve_attach_pid(self, pid):
        if pid is None or int(pid) == 0:
            pids = [int(p) for p in (self.existing_pids_fn() or [])]
            if not pids:
                raise RuntimeError("NO_RUNNING_HOI4_PROCESS_FOUND")
            if len(pids) > 1:
                raise RuntimeError(f"MULTIPLE_HOI4_PROCESSES_FOUND:{pids}")
            return pids[0]
        return int(pid)

    def _resolve_attach_output(self, output_dir, pid):
        if output_dir is None or not str(output_dir).strip():
            stamp = time.strftime("%Y%m%d_%H%M%S")
            out_base = ROOT / "test" / "reports" / "real_sessions"
            if self.session_cls is recoverable.RecoverablePlayerSession:
                out_base.mkdir(parents=True, exist_ok=True)
            cand = out_base / f"session_{stamp}_pid{pid}"
            idx = 2
            while cand.exists():
                cand = out_base / f"session_{stamp}_pid{pid}_{idx}"
                idx += 1
            return cand
        raw_out = Path(output_dir)
        if not raw_out.is_absolute() and self.session_cls is recoverable.RecoverablePlayerSession:
            return ROOT / raw_out
        return raw_out

    def attach_session(
        self,
        host=None,
        pid=None,
        output_dir=None,
        *,
        max_actions=None,
        max_hours=None,
        max_seconds=None,
        allow_campaign_load=False,
        guard_mode="advisory",
    ):
        if self.session is not None and self._host_alive() is False:
            self.finish_session(reason="HOST_PROCESS_GONE_REATTACH")
        if self.session is not None:
            raise ValueError("SESSION_ALREADY_ACTIVE_FINISH_FIRST")
        resolved_mode = episode.normalize_guard_mode(guard_mode, default="advisory")
        resolved_pid = self._resolve_attach_pid(pid)
        host_p = self._resolve_attach_host(host)
        out_p = self._resolve_attach_output(output_dir, resolved_pid)
        extra_kwargs = {}
        if self.session_cls is recoverable.RecoverablePlayerSession:
            extra_kwargs["enforce_setup_alerts"] = (resolved_mode == "guided")
        with redirect_stdout(sys.stderr):
            session = self.session_cls(
                host_p,
                resolved_pid,
                out_p,
                max_actions=(None if max_actions is None else int(max_actions)),
                max_hours=(None if max_hours is None else int(max_hours)),
                max_seconds=(None if max_seconds is None else int(max_seconds)),
                allow_campaign_load=bool(allow_campaign_load),
                **extra_kwargs,
            )
        self._apply_guard_mode(session, resolved_mode)
        self.session = session
        self.host_path = host_p
        self.pid = resolved_pid
        self._pid_ctime = _process_creation_time(resolved_pid)
        self._prev_control = None
        self._refresh_map_if_available(session, force=True)
        self._refresh_world_if_available(session, force=True)
        self._refresh_localization(session)
        self.briefing_dir = self._pending_briefing_dir or (Path(getattr(session, "output", out_p)) / "briefings")
        self._pending_briefing_dir = None
        self.loop_detector = LoopDetector()
        mem_path = Path(getattr(session, "output", out_p)) / "campaign_memory.json"
        self.memory = campaign_memory.CampaignMemory(storage_path=mem_path)
        self.memory.load()
        date_iso, date_raw = campaign_memory._extract_state_date(session.state)
        self.memory.record_event(
            "session_attached",
            f"Session attached (pid={resolved_pid}).",
            date=date_iso,
            date_raw=date_raw,
            details={"pid": resolved_pid, "host": str(host_p)},
        )
        self.memory.save()
        world_files = None
        if isinstance(getattr(session, "state", None), dict):
            try:
                world_dir = self.briefing_dir.parent if self.briefing_dir is not None else Path(getattr(session, "output", out_p))
                wres = world_intel.write_opening_world_files(session.state, world_dir)
                if isinstance(wres, dict) and wres.get("md_path"):
                    world_files = {
                        "md_path": wres["md_path"],
                        "json_path": wres.get("json_path"),
                        "stronger_countries_count": wres.get("stronger_countries_count", 0),
                    }
            except Exception:
                world_files = None
        brief_info = self._maybe_briefing(session, force=True)
        self.prev_digest_state = copy.deepcopy(session.state)
        self.last_stop_code = None
        self.last_native_failure = None
        self.last_resynced_on_error = False
        self.last_stale_context = None
        self._last_wait_meta = {}
        self._diag_warnings = []
        self._last_allowed_ops = None
        digest = self._build_digest(session, full_refresh=True, max_candidates=16, slim=True)
        info = self._session_info(session, digest)
        if brief_info:
            info["briefing"] = brief_info
        if world_files:
            info["world_opening"] = world_files
        info["gameplay_primer"] = {
            "guide": "docs/hoi4-gameplay-primer.md",
            "pre_play_user_confirmation": (
                "BEFORE advancing time, ask the user in plain language: "
                "(1) Play mode: competitive_master (default: top-player speedrun/optimal play) vs feature_test (comprehensive feature-coverage test; TODO: future large-mod testing); "
                "(2) If a target date is set, what minimum concrete milestones must be achieved BEFORE that date (save play_mode, deadline_date, deadline_milestones via hoi4_plan). "
                "NEVER treat reaching the target date as the goal itself, and NEVER stuff long ahead-of-time techs to avoid time.wait interruptions!"
            ),
            "core_rules": [
                "Anti-clock-running: target date is a DEADLINE to maximize army/industry/conquests BEFORE, never a fast-forward sprint; never stuff 500-1100d techs to dodge wait stops, hoard 250+ PP, ignore severe resource deficits, or skip semi-annual plan reviews.",
                "Win condition: fast core/claim annexation via focus + early-war factory snowballing ALWAYS beats passive peaceful sim-city; meet army/manpower prerequisites on time (e.g. Anschluss/Sudetenland).",
                "Research: NEVER pick >1yr ahead-of-time tech without strong reduction bonuses; prioritize industry/electronics/current land-air; land majors should NOT waste 1936-1938 slots on ships.",
                "HOI4 1.20 Nuclear trap: atomic_research alone unlocks NEITHER reactors nor nukes — nuclear weapons require nuclear_facility + scientist breakthroughs + Special Projects.",
                "Doctrines/MIO/Facilities: unlock Grand & Sub-Doctrines via XP (no research slot used), assign MIOs to active military lines & spend trait points, staff idle Special Project facilities.",
                "Trade hygiene: cancel/modify surplus imports (alerts.trade_over_import) and replace exporter-shrunk contracts (alerts.trade_contract_shortfall) immediately.",
            ],
        }
        return info

    def _maybe_briefing(self, session, *, force=False):
        """Generate the half-month briefing when due; never breaks play on failure."""
        if not isinstance(getattr(session, "state", None), dict) or self.briefing_dir is None:
            return None
        try:
            info = briefing.maybe_generate(session.state, self.briefing_dir, force=force)
        except Exception as exc:  # pragma: no cover - defensive
            return {"error": f"BRIEFING_FAILED:{exc}"}
        if info:
            info["must_read"] = "hoi4_briefing(section='summary') before the next time.wait"
        return info

    def read_briefing(self, section="summary"):
        session = self._require_session()
        out = briefing.read_section(session.state, section)
        if hasattr(session, "persist"):
            with redirect_stdout(sys.stderr):
                session.persist()
        return out

    def observe_digest(self, *, max_candidates=16, full_refresh=False, detail="slim"):
        session = self._require_session()
        detail_norm = str(detail or "slim").strip().lower()
        if detail_norm not in ("slim", "delta", "full"):
            raise ValueError(f"INVALID_DIGEST_DETAIL:{detail}")
        prev_for_mem = self.prev_digest_state
        if full_refresh and hasattr(session, "refresh_full"):
            with redirect_stdout(sys.stderr):
                session.refresh_full()
            self._apply_guard_mode(session)
            self._refresh_map_if_available(session, force=True)
            self._refresh_world_if_available(session, force=True)
            self._refresh_localization(session)
        self._record_memory_transition(prev_for_mem, session.state)
        brief_info = self._maybe_briefing(session) if full_refresh else None
        digest = self._build_digest(
            session,
            full_refresh=full_refresh,
            max_candidates=max_candidates,
            detail=detail_norm,
        )
        self.prev_digest_state = copy.deepcopy(session.state)
        info = self._session_info(session, digest)
        if brief_info:
            info["briefing"] = brief_info
        if full_refresh:
            info["resynced"] = True
        return info

    def inspect_domain(self, domain, *, filter_id=None, detail="compact"):
        session = self._require_session()
        orig_domain = domain
        aliased_from = None
        if isinstance(domain, str) and domain not in ALL_SECTIONS:
            norm_dom = domain.strip().lower()
            if norm_dom in _INSPECT_DOMAIN_ALIASES:
                mapped_dom, default_filter = _INSPECT_DOMAIN_ALIASES[norm_dom]
                aliased_from = orig_domain
                domain = mapped_dom
                if filter_id is None and default_filter is not None:
                    filter_id = default_filter
        if domain not in ALL_SECTIONS:
            dym = difflib.get_close_matches(str(domain or ""), list(ALL_SECTIONS) + list(_INSPECT_DOMAIN_ALIASES.keys()), n=3, cutoff=0.4)
            dym_s = f"; did you mean: {', '.join(dym)}?" if dym else ""
            raise ValueError(f"UNKNOWN_INSPECT_DOMAIN:{domain} (valid: {', '.join(ALL_SECTIONS)}{dym_s})")
        compact = str(detail or "compact").lower() != "raw"
        if domain == "world":
            self._refresh_world_if_available(session)
        if domain == "politics" and str(filter_id or "").strip().lower() == "market":
            self._refresh_market_if_available(session)
        if domain == "politics" and str(filter_id or "").strip().lower() == "occupation":
            self._refresh_occupation_if_available(session)
        if domain == "politics" and str(filter_id or "").strip().lower() in ("intelligence", "intel"):
            self._refresh_intelligence_if_available(session)
        if domain == "production" and str(filter_id or "").strip().lower().split(":", 1)[0] == "designer":
            self._refresh_designer_if_available(session)
        if domain == "production" and str(filter_id or "").strip().lower() in ("mio_traits", "mios", "mio"):
            self._refresh_mio_if_available(session)
        if domain == "military" and isinstance(getattr(session, "state", None), dict):
            q_head = str(filter_id or "").strip().lower().split(":", 1)[0]
            if q_head in ("frontlines", "frontline", "gaps", "front", "map_graph", "graph", "borders", "enclaves", "state", "province", "theater_map"):
                terr = ((session.state.get("strategic_plan") or {}).get("territory"))
                if isinstance(terr, dict) and terr.get("pending_review") is True:
                    terr["inspected_after_loss"] = True
        self._refresh_localization(session)
        snap = session.state["snapshot"]
        out_data = extract_domain_detail(
            session.state,
            domain,
            filter_id=filter_id,
            compact=compact,
            game_root=self._resolve_map_game_root(),
        )
        if domain == "focus" and filter_id is not None and str(Path(getattr(session, "host", "")) / "reports"):
            q_s = str(filter_id).strip()
            if q_s.lower() not in ("all", "full", "tree", "overview", "branches") and not q_s.lower().startswith(("tree:", "branch:")):
                foc = session.state.get("focus") or {}
                cands = ([foc.get("current")] if isinstance(foc.get("current"), dict) else []) + list(foc.get("candidates") or [])
                matched = next(
                    (c for c in cands if isinstance(c, dict) and (c.get("name") == q_s or str(c.get("focus")) == q_s or str(c.get("name", "")).lower() == q_s.lower())),
                    None,
                )
                host = getattr(session, "host", None)
                pid = getattr(session, "pid", None)
                if matched and isinstance(matched.get("focus"), int) and host is not None and pid is not None and (Path(host) / "reports").is_dir():
                    try:
                        d_resp = hoi4_act_mod.act(host, pid, "focus.describe", hours=int(matched["focus"]), snapshot=snap)
                        if isinstance(d_resp, dict) and d_resp.get("code") == "OK" and isinstance(d_resp.get("focus"), dict) and isinstance(out_data, dict):
                            out_data["native_describe"] = d_resp["focus"]
                    except Exception as exc:
                        self._record_diag("inspect.focus_describe", exc)
        return {
            "domain": domain,
            **({"aliased_from": aliased_from} if aliased_from else {}),
            "filter_id": filter_id,
            "world": snap["world"]["incarnation"],
            "action_revision": snap["action_revision"],
            "data": out_data,
        }

    def calculate(self, calculator, params=None):
        """Run one of the 24 read-only pure-runtime mathematical calculators or `all_summary`."""
        session = self._require_session()
        if params is not None and not isinstance(params, dict):
            raise ValueError("PARAMS_MUST_BE_OBJECT")
        if calculator in ("aid_and_market_optimizer", "xp_optimizer", "all_summary"):
            self._refresh_market_if_available(session)
        if calculator in ("equipment_designer_optimizer", "all_summary"):
            self._refresh_designer_if_available(session)
        if calculator in ("occupation_garrison_optimizer", "all_summary"):
            self._refresh_occupation_if_available(session)
        if calculator in ("capitulation_planner", "occupation_garrison_optimizer", "intel_and_collab_planner", "all_summary"):
            self._refresh_intelligence_if_available(session)
        if calculator in ("mio_and_special_project_planner", "all_summary"):
            self._refresh_mio_if_available(session)
        res = hoi4_calculators.run_calculator(
            session.state,
            calculator,
            params=params,
            game_root=self._resolve_map_game_root(),
        )
        if (
            self.memory is not None
            and isinstance(res, dict)
            and isinstance(res.get("key_milestones"), list)
            and res["key_milestones"]
        ):
            date_iso, _ = campaign_memory._extract_state_date(session.state)
            self.memory.record_milestones(calculator, res["key_milestones"], current_date=date_iso)
            self.memory.save()
        return res

    def manage_plan(self, **kwargs):
        session = self._require_session()
        action = kwargs.get("action")
        if action is None:
            action = "update" if any(kwargs.get(k) is not None for k in _PLAN_UPDATE_FIELDS) else "get"
        if action == "get":
            plan = strategic_planner.ensure_strategic_plan(session.state)
            return {
                "action": "get",
                "schedules": strategic_planner.evaluate_plan_schedules(session.state),
                "plan": {k: v for k, v in plan.items() if k != "briefing"},
            }
        if action != "update":
            raise ValueError(f"UNKNOWN_PLAN_ACTION:{action}")
        due_now = strategic_planner.evaluate_plan_schedules(session.state)["due"]
        plan_cur = strategic_planner.ensure_strategic_plan(session.state)
        terr_cur = plan_cur.get("territory") if isinstance(plan_cur, dict) else None
        tactical_terr_only = (
            isinstance(terr_cur, dict)
            and terr_cur.get("pending_review") is True
            and bool(kwargs.get("military_and_frontline_plan"))
            and kwargs.get("review_scope", "auto") == "auto"
            and not any(
                kwargs.get(k) is not None
                for k in (
                    "play_mode", "deadline_date", "deadline_milestones",
                    "overall_strategy", "focus_roadmap", "research_priorities",
                    "pp_spending_plan", "pp_triggers", "doctrine_and_template_plan",
                    "industrial_plan", "diplomacy_and_war_plan", "war_plan",
                    "guarded_states", "lure_states", "custom_interval_days", "custom_next_review_date",
                )
            )
        )
        defense_only = (
            (kwargs.get("guarded_states") is not None or kwargs.get("lure_states") is not None or kwargs.get("focus_queue") is not None)
            and kwargs.get("review_scope", "auto") == "auto"
            and not any(
                kwargs.get(k) is not None
                for k in (
                    "play_mode", "deadline_date", "deadline_milestones",
                    "overall_strategy", "focus_roadmap", "research_priorities",
                    "pp_spending_plan", "pp_triggers", "doctrine_and_template_plan",
                    "industrial_plan", "diplomacy_and_war_plan", "war_plan",
                    "custom_interval_days", "custom_next_review_date",
                )
            )
        )
        bstate = (session.state.get("strategic_plan") or {}).get("briefing") or {}
        briefing_pending = bool(due_now and bstate.get("last_period") and bstate.get("full_read_period") != bstate.get("last_period"))
        periodic_note = None
        if briefing_pending and not tactical_terr_only and not defense_only:
            if episode.effective_guard_mode(session.state) == "guided":
                raise ValueError(
                    "FULL_BRIEFING_REQUIRED_BEFORE_PLAN_REVIEW: scheduled review "
                    f"{due_now} is due; call hoi4_briefing(section='all') first, then update hoi4_plan."
                )
            periodic_note = f"Scheduled periodic review {due_now} remains open; call hoi4_briefing(section='all') when ready."
        if (tactical_terr_only or defense_only) and briefing_pending:
            # Emergency tactical / monthly defense update: record without blocking on periodic briefing or advancing semi-annual schedules.
            plan = plan_cur
            raw_now, iso_now = strategic_planner._extract_raw_and_iso(session.state)
            if kwargs.get("guarded_states") is not None:
                def_res = strategic_planner.resolve_guarded_states(session.state, kwargs.get("guarded_states"))
                plan["defense_plan"] = {
                    "configured": True,
                    "updated_raw": raw_now,
                    "updated_date": iso_now,
                    "raw_selection": list(kwargs.get("guarded_states")),
                    **def_res,
                }
                plan["defense_schedule"] = {
                    "interval_days": strategic_planner.DEFENSE_MONTH_DAYS,
                    "last_review_raw": raw_now,
                    "next_due_raw": raw_now + strategic_planner.DEFENSE_MONTH_HOURS,
                }
            if kwargs.get("lure_states") is not None:
                l_labels, l_ids = strategic_planner.resolve_lure_states(session.state, kwargs.get("lure_states"))
                plan["current_plan"]["lure_states"] = l_labels
                plan["current_plan"]["lure_state_ids"] = l_ids
            if kwargs.get("focus_queue") is not None:
                if not isinstance(kwargs.get("focus_queue"), list):
                    raise ValueError("FOCUS_QUEUE_LIST_REQUIRED")
                plan["current_plan"]["focus_queue"] = [str(x).strip() for x in kwargs["focus_queue"] if str(x).strip()][:16]
            if kwargs.get("military_and_frontline_plan"):
                plan["current_plan"]["military_and_frontline_plan"] = str(kwargs["military_and_frontline_plan"]).strip()[:1000]
                plan["current_plan"]["updated_raw"] = raw_now
                plan["current_plan"]["updated_date"] = iso_now
            plan["revision"] = int(plan.get("revision") or 0) + 1
            periodic_note = f"Scheduled periodic review {due_now} remains open; call hoi4_briefing(section='all') then full hoi4_plan when ready."
        else:
            plan = strategic_planner.update_strategic_plan(
                session.state,
                play_mode=kwargs.get("play_mode"),
                deadline_date=kwargs.get("deadline_date"),
                deadline_milestones=kwargs.get("deadline_milestones"),
                overall_strategy=kwargs.get("overall_strategy"),
                focus_roadmap=kwargs.get("focus_roadmap"),
                focus_queue=kwargs.get("focus_queue"),
                research_priorities=kwargs.get("research_priorities"),
                pp_spending_plan=kwargs.get("pp_spending_plan"),
                pp_triggers=kwargs.get("pp_triggers"),
                doctrine_and_template_plan=kwargs.get("doctrine_and_template_plan"),
                industrial_plan=kwargs.get("industrial_plan"),
                military_and_frontline_plan=kwargs.get("military_and_frontline_plan"),
                diplomacy_and_war_plan=kwargs.get("diplomacy_and_war_plan"),
                war_plan=kwargs.get("war_plan"),
                guarded_states=kwargs.get("guarded_states"),
                lure_states=kwargs.get("lure_states"),
                custom_interval_days=kwargs.get("custom_interval_days"),
                custom_next_review_date=kwargs.get("custom_next_review_date"),
                review_scope=kwargs.get("review_scope", "auto"),
            )
        if isinstance(getattr(session, "record", None), dict):
            session.record["strategic_plan"] = plan
        terr_still_pending = None
        if kwargs.get("military_and_frontline_plan"):
            terr_blk = plan.get("territory") if isinstance(plan, dict) else None
            if isinstance(terr_blk, dict) and terr_blk.get("pending_review") is True:
                if terr_blk.get("inspected_after_loss") is True:
                    self._clear_territory_review(session, "hoi4_plan.military_and_frontline_plan")
                else:
                    terr_still_pending = (
                        "TERRITORY_LOST_FRONTLINE_REVIEW_REQUIRED still active: inspect "
                        "hoi4_inspect_domain(domain='military', filter_id='frontlines') (or 'borders:<TAG>') first, "
                        "or issue a frontline/movement action (frontline_create/delete, plan_assign, move, redeploy, attack)."
                    )
        if hasattr(session, "persist"):
            with redirect_stdout(sys.stderr):
                session.persist()
        def_plan = plan.get("defense_plan") if isinstance(plan, dict) else None
        dropped_def = (def_plan.get("dropped_states") or []) if (kwargs.get("guarded_states") is not None and isinstance(def_plan, dict)) else []
        unres_def = (def_plan.get("unresolved_states") or []) if (kwargs.get("guarded_states") is not None and isinstance(def_plan, dict)) else []
        feasibility_check = hoi4_calculators.audit_strategic_plan(
            session.state,
            game_root=self._resolve_map_game_root(),
        )
        return {
            "action": "update",
            "schedules": strategic_planner.evaluate_plan_schedules(session.state),
            "plan": {k: v for k, v in plan.items() if k != "briefing"},
            "plan_feasibility_check": feasibility_check,
            **({"roadmap_unresolved": plan["roadmap_unresolved"]} if plan.get("roadmap_unresolved") else {}),
            **({"defense_states_dropped_non_contiguous": dropped_def} if dropped_def else {}),
            **({"defense_states_unresolved": unres_def} if unres_def else {}),
            **({"territory_review_still_pending": terr_still_pending} if terr_still_pending else {}),
            **({"periodic_briefing_note": periodic_note} if periodic_note else {}),
        }

    @staticmethod
    def _coerce_raw_decision(raw):
        if not isinstance(raw, dict):
            return raw
        out = dict(raw)
        if "operation" not in out and isinstance(out.get("op"), str):
            out["operation"] = out.pop("op")
        return out

    @staticmethod
    def _precheck_raw_decision(raw):
        if not isinstance(raw, dict):
            raise ValueError("DECISION_OBJECT_REQUIRED")
        if "operation" not in raw and isinstance(raw.get("op"), str):
            raw["operation"] = raw.pop("op")
        if "operation" not in raw or not isinstance(raw["operation"], str):
            raise ValueError("DECISION_OPERATION_REQUIRED")
        if raw.get("attention") is not None and raw.get("attention_preset") is not None:
            raise ValueError("CONFLICTING_ATTENTION_AND_PRESET")
        if raw.get("attention_preset") is not None and raw["operation"] not in ("time.wait", "time.advance"):
            raise ValueError("ATTENTION_PRESET_ONLY_FOR_TIME_WAIT")
        if raw.get("civs") is not None and raw["operation"] != "market.purchase":
            raise ValueError("MARKET_HELPERS_ONLY_FOR_MARKET_PURCHASE")
        if raw.get("amount") is not None and raw["operation"] not in ("market.purchase", "market.sell"):
            raise ValueError("MARKET_HELPERS_ONLY_FOR_MARKET_PURCHASE")
        if raw.get("amount") is not None and raw["operation"] == "market.sell":
            amt = raw.get("amount")
            if type(amt) is not int or not (1 <= amt <= 0xFFFFFF):
                raise ValueError("MARKET_SELL_AMOUNT_OUT_OF_RANGE")
        if (raw.get("count") is not None or raw.get("series") is not None) and raw["operation"] != "military.train":
            raise ValueError("TRAINING_HELPERS_ONLY_FOR_MILITARY_TRAIN")

    def _normalize_decision_with_aliases(self, raw, snap):
        self._precheck_raw_decision(raw)
        state = getattr(getattr(self, "session", None), "state", None)
        try:
            resolved_raw, aliases_used = semantic_resolver.resolve_decision_aliases(state, raw)
        except ValueError as exc:
            if raw.get("operation") == "focus.select":
                key_str = raw.get("focus_key") or raw.get("key") or raw.get("parameter")
                raise ValueError(f"FOCUS_KEY_NOT_CURRENTLY_AVAILABLE:{key_str} ({exc})") from exc
            raise
        raw_reason = str(resolved_raw.get("reason") or "").strip()
        raw_param = resolved_raw.get("parameter", 0)
        if raw_param is None:
            raw_param = 0
        raw_sec = resolved_raw.get("secondary", 0)
        if raw_sec is None:
            raw_sec = 0
        if (
            resolved_raw["operation"] in ("military.redeploy", "military.move", "military.attack")
            and resolved_raw.get("unit") is not None
            and isinstance(raw_param, int)
            and not isinstance(raw_param, bool)
            and raw_param > 0
            and int(raw_sec or 0) == 0
        ):
            raw_sec = int(raw_param)
            raw_param = 0
        dec = {
            "operation": resolved_raw["operation"],
            "parameter": int(raw_param),
            "secondary": int(raw_sec),
            "world": int(resolved_raw["world"]) if "world" in resolved_raw and resolved_raw["world"] is not None else snap["world"]["incarnation"],
            "action_revision": (
                int(resolved_raw["action_revision"])
                if "action_revision" in resolved_raw and resolved_raw["action_revision"] is not None
                else snap["action_revision"]
            ),
            "reason": (raw_reason or f"mcp:{resolved_raw['operation']}")[:2000],
        }
        if resolved_raw.get("unit") is not None:
            dec["unit"] = resolved_raw["unit"]
        if resolved_raw.get("selected_units") is not None:
            dec["selected_units"] = resolved_raw["selected_units"]
        if resolved_raw.get("provinces") is not None:
            dec["provinces"] = resolved_raw["provinces"]
        if resolved_raw.get("states") is not None:
            dec["states"] = resolved_raw["states"]
        if resolved_raw.get("designer_spec") is not None:
            dec["designer_spec"] = resolved_raw["designer_spec"]
        if resolved_raw.get("intel_op_spec") is not None:
            dec["intel_op_spec"] = resolved_raw["intel_op_spec"]
        if resolved_raw.get("invasion_spec") is not None:
            dec["invasion_spec"] = resolved_raw["invasion_spec"]
        if resolved_raw.get("send_ll_spec") is not None:
            dec["send_ll_spec"] = resolved_raw["send_ll_spec"]
        if resolved_raw.get("attention") is not None:
            dec["attention"] = resolved_raw["attention"]
        elif resolved_raw.get("attention_preset") is not None:
            dec["attention"] = llm_player.resolve_attention_preset(state, resolved_raw["attention_preset"])
            dec["operation"] = "time.wait"
        return dec, list(aliases_used or [])

    def _normalize_decision(self, raw, snap):
        dec, _ = self._normalize_decision_with_aliases(raw, snap)
        return dec

    @staticmethod
    def _compact_step_entry(st, state=None):
        dec = st.get("decision") if isinstance(st.get("decision"), dict) else {}
        op = st.get("operation") or dec.get("operation")
        item = {
            "op": op,
            "param": st["parameter"] if "parameter" in st else dec.get("parameter", 0),
            "sec": st["secondary"] if "secondary" in st else dec.get("secondary", 0),
            "status": st.get("status"),
        }
        unit_val = st.get("unit") or dec.get("unit")
        if unit_val:
            item["unit"] = unit_val
        if st.get("status") == "locally_rejected" and st.get("reason"):
            item["rejection_code"] = st.get("reason")
        if st.get("after_raw") is not None:
            item["after_raw"] = st.get("after_raw")
        if (
            op in ("time.wait", "time.advance")
            and isinstance(st.get("before_raw"), int)
            and isinstance(st.get("after_raw"), int)
        ):
            item["advanced_hours"] = st["after_raw"] - st["before_raw"]
        if op == "production.create" and st.get("status") != "locally_rejected" and isinstance(state, dict):
            prod = state.get("production") if isinstance(state.get("production"), dict) else {}
            if isinstance(prod.get("available_military_factories"), int):
                item["mil_free"] = prod["available_military_factories"]
            if isinstance(prod.get("military_factories"), int):
                item["mil_total"] = prod["military_factories"]
            lines = prod.get("lines") if isinstance(prod.get("lines"), list) else []
            item["line_count"] = len(lines)
            if lines:
                choices = prod.get("equipment_choices") if isinstance(prod.get("equipment_choices"), list) else []
                target_eid = next(
                    (c.get("equipment_id") for c in choices if isinstance(c, dict) and c.get("equipment") == item["param"]),
                    None,
                )
                matched = next(
                    (ln for ln in reversed(lines) if isinstance(ln, dict) and target_eid and ln.get("equipment_id") == target_eid),
                    lines[-1],
                )
                if isinstance(matched, dict):
                    if matched.get("line") is not None:
                        item["created_line"] = matched.get("line")
                    req_f = matched.get("requested_factories")
                    if req_f is not None:
                        item["assigned_factories"] = req_f
                    elif matched.get("active_factories") is not None:
                        item["assigned_factories"] = matched.get("active_factories")
        if op == "diplomacy.justify_state" and st.get("status") != "locally_rejected" and isinstance(state, dict):
            pol_d = _digest_politics(state.get("politics") or {}, None, force_details=False, slim=True, snapshot=state.get("snapshot")) or {}
            act_j = (pol_d.get("diplomacy") or {}).get("active_justifications") or []
            matched_j = next(
                (j for j in act_j if isinstance(j, dict) and j.get("target_country_id") == item["param"]),
                act_j[-1] if act_j and isinstance(act_j[-1], dict) else None,
            )
            if isinstance(matched_j, dict):
                if matched_j.get("target_tag"):
                    item["target_tag"] = matched_j["target_tag"]
                eta_d = matched_j.get("estimated_remaining_days")
                if eta_d is None:
                    eta_d = matched_j.get("estimated_total_days")
                if eta_d is not None:
                    item["estimated_days"] = eta_d
                if matched_j.get("estimated_completion_date"):
                    item["estimated_completion_date"] = matched_j["estimated_completion_date"]
        return item

    @staticmethod
    def _diagnose_wait_blockers(state, new_steps):
        intr = state.get("interruption") if isinstance(state.get("interruption"), dict) else {}
        code = intr.get("code")
        mask = int(intr.get("reason_mask") or 0)
        ev = state.get("events") if isinstance(state.get("events"), dict) else {}
        pending_events = [
            e.get("id") for e in (ev.get("events") or [])
            if isinstance(e, dict) and e.get("id") is not None
        ]
        popups = []
        acceptable_popups = []
        dismiss_only_popups = []
        seen_pids = set()
        for p in (ev.get("popups") or []):
            if isinstance(p, dict) and p.get("id") is not None and p["id"] not in seen_pids:
                seen_pids.add(p["id"])
                popups.append(p["id"])
                if p.get("can_accept") is True:
                    acceptable_popups.append({
                        "id": p["id"],
                        **({"sender_tag": p.get("sender_tag")} if p.get("sender_tag") else {}),
                        **({"title": clean_text(p.get("title"))} if p.get("title") else {}),
                    })
                else:
                    dismiss_only_popups.append(p["id"])
        res_sec = state.get("research") if isinstance(state.get("research"), dict) else {}
        idle_slots = [
            s.get("slot") if "slot" in s else s.get("index")
            for s in (res_sec.get("slots") or [])
            if isinstance(s, dict) and not s.get("active") and not s.get("technology_id") and not s.get("technology")
        ]
        foc_sec = state.get("focus") if isinstance(state.get("focus"), dict) else {}
        focus_idle = foc_sec.get("available") is not False and not foc_sec.get("current")
        peace_pending = bool((((state.get("politics") or {}).get("peace") or {}).get("pending")))

        reasons = []
        hints = []
        if code == "PEACE_REQUIRED" or peace_pending:
            reasons.append("peace_conference_pending")
            hints.append("Complete peace conference via peace.select_take_state / peace.submit / peace.done.")
        if (mask & 4) or pending_events or (code == "EVENT_REQUIRED" and popups):
            if pending_events:
                reasons.append("pending_choice_events")
                hints.append(f"Resolve choice event(s) {pending_events[:6]} via events.choose(event_id, option_index).")
            if popups:
                reasons.append("open_popups")
                if acceptable_popups:
                    acc_ids = [x["id"] for x in acceptable_popups[:6]]
                    hints.append(
                        f"Diplomatic proposal popup(s) {acc_ids}: ACCEPT via events.accept_popup(popup_id, 0) "
                        f"or DECLINE via events.dismiss_popup(popup_id, 0)."
                    )
                if dismiss_only_popups:
                    hints.append(
                        f"Dismiss info popup(s) {dismiss_only_popups[:6]} via events.dismiss_popup(popup_id, 0) "
                        f"(or hoi4_macro('dismiss_non_decision_popups'))."
                    )
        if (mask & 1) or (code == "ATTENTION_REQUIRED" and idle_slots and not mask):
            reasons.append("research_slot_idle")
            hints.append(f"Fill idle research slot(s) {idle_slots} via research.start(slot, tech_id) or pass attention={{\"research_idle\": false}}.")
        if (mask & 2) or (code == "ATTENTION_REQUIRED" and focus_idle and not mask):
            reasons.append("national_focus_idle")
            hints.append('Select a national focus via focus.select(focus_id, 0) or pass attention={"focus_idle": false}.')
        if mask & 8:
            reasons.append("watched_unit_in_combat")
            hints.append("Watched unit is already in combat (`combat_watch` interrupts at 0h while battles are active). Use attention_preset='standard' during ongoing battles.")
        if mask & 16:
            reasons.append("watched_unit_low_org")
            hints.append("Watched unit organization is below threshold; use attention_preset='standard' or adjust attention.units.")
        if mask & 32:
            reasons.append("watched_unit_unavailable")
        if not reasons and popups:
            reasons.append("open_popups")
            if acceptable_popups:
                acc_ids = [x["id"] for x in acceptable_popups[:6]]
                hints.append(
                    f"Diplomatic proposal popup(s) {acc_ids}: ACCEPT via events.accept_popup(popup_id, 0) "
                    f"or DECLINE via events.dismiss_popup(popup_id, 0)."
                )
            if dismiss_only_popups:
                hints.append(
                    f"Dismiss info popup(s) {dismiss_only_popups[:6]} via events.dismiss_popup(popup_id, 0) "
                    f"(or hoi4_macro('dismiss_non_decision_popups'))."
                )

        out = {"interruption_code": code, "reason_mask": mask, "reasons": reasons}
        if intr.get("unit") and intr.get("unit") != "0" * 16:
            out["watched_unit"] = intr["unit"]
        if pending_events:
            out["pending_event_ids"] = pending_events[:6]
        if popups:
            out["open_popup_ids"] = popups[:8]
        if acceptable_popups:
            out["acceptable_popups"] = acceptable_popups[:6]
        if idle_slots:
            out["idle_research_slots"] = idle_slots
        if hints:
            out["unblock_hints"] = hints
        return out

    @staticmethod
    def _build_touched_summary(state, executed_ops):
        touched = {}
        prefixes = {str(op).split(".", 1)[0] for op in executed_ops if op}
        wanted_secs = []
        if "focus" in prefixes and "focus" in state:
            wanted_secs.append("focus")
        if "research" in prefixes and "research" in state:
            wanted_secs.append("research")
        if "construction" in prefixes and "construction" in state:
            wanted_secs.append("construction")
        if "production" in prefixes and "production" in state:
            wanted_secs.append("production")
        if prefixes & {"military", "air", "navy"} and "military" in state:
            wanted_secs.append("military")
        if prefixes & {"politics", "laws", "advisors", "ideas", "doctrines", "decisions", "diplomacy", "peace"} and "politics" in state:
            wanted_secs.append("politics")
        if "events" in prefixes and "events" in state:
            wanted_secs.append("events")

        mini = build_digest(
            state,
            prev_state=None,
            sections=list(dict.fromkeys(wanted_secs + ["events", "research", "focus", "construction", "production", "military", "politics"])),
            slim=True,
            max_units=8,
            max_research_candidates=6,
            max_construction_locations=6,
        )
        doms = mini.get("domains") or {}
        if "focus" in wanted_secs and isinstance(doms.get("focus"), dict):
            touched["focus"] = {"current": doms["focus"].get("current"), "progress": doms["focus"].get("progress")}
        if "research" in wanted_secs and isinstance(doms.get("research"), dict):
            r = doms["research"]
            touched["research"] = {"idle_slots": r.get("idle_slots"), "tech_screen_open": r.get("tech_screen_open")}
        if "construction" in wanted_secs and isinstance(doms.get("construction"), dict):
            c = doms["construction"]
            touched["construction"] = {"civ_free": c.get("civ_free"), "queue_len": len(c.get("queue") or [])}
        if "production" in wanted_secs and isinstance(doms.get("production"), dict):
            p = doms["production"]
            touched["production"] = {
                "mil_free": p.get("mil_free"),
                "lines": [
                    [ln.get("line"), ln.get("equipment"), ln.get("active"), ln.get("req")]
                    for ln in (p.get("lines") or [])[:10]
                ],
            }
        if "military" in wanted_secs and isinstance(doms.get("military"), dict):
            m = doms["military"]
            mil_touch = {
                "unit_count": m.get("unit_count"),
                "unassigned": m.get("unassigned_unit_count"),
                "in_combat": m.get("in_combat"),
            }
            if isinstance(m.get("war"), dict) and m["war"].get("at_war"):
                mil_touch["war"] = m["war"]
            tr = m.get("training") if isinstance(m.get("training"), dict) else {}
            if tr and (
                any(op in ("military.train", "military.deploy") for op in executed_ops)
                or tr.get("queue_count", 0) > 0
                or tr.get("deploy_ready")
            ):
                mil_touch["training"] = {
                    "queue_count": tr.get("queue_count", 0),
                    "queued_divisions": tr.get("queued_divisions", 0),
                    "queued_manpower": tr.get("queued_manpower", 0),
                    "free_manpower": tr.get("free_manpower", 0),
                    "deploy_ready": tr.get("deploy_ready", []),
                }
            if isinstance(m.get("armies"), dict):
                mil_touch["armies"] = [
                    {
                        "index": a.get("index"),
                        "members": a.get("members"),
                        "leader": a.get("leader"),
                        "max_divisions": a.get("max_divisions"),
                        "overloaded": a.get("overloaded"),
                        "group": a.get("parent_army_group_index"),
                        **({"frontline_status": a["frontline_status"]} if a.get("frontline_status") else {}),
                    }
                    for a in (m["armies"].get("targets") or [])[:10]
                ]
            if isinstance(m.get("army_groups"), dict):
                mil_touch["army_groups"] = m["army_groups"].get("targets", [])[:6]
            if m.get("frontline_gaps"):
                mil_touch["frontline_gaps"] = m["frontline_gaps"]
            if m.get("unguarded_enemy_front"):
                mil_touch["unguarded_enemy_front"] = m["unguarded_enemy_front"]
            if m.get("wartime_front_sectors"):
                mil_touch["wartime_front_sectors"] = m["wartime_front_sectors"]
            advice_mil = (bot_strategy.build_bot_advice(state).get("military") or {})
            if advice_mil.get("next_step"):
                mil_touch["next_step"] = advice_mil["next_step"]
            touched["military"] = mil_touch
        if "politics" in wanted_secs and isinstance(doms.get("politics"), dict):
            pol = doms["politics"]
            dip = pol.get("diplomacy") or {}
            touched["politics"] = {
                "pp": pol.get("pp"),
                "war_opponents": dip.get("war_opponents") or [],
                "active_justifications": dip.get("active_justifications") or [],
            }
        if "events" in wanted_secs and isinstance(doms.get("events"), dict):
            ev = doms["events"]
            touched["events"] = {"pending_count": ev.get("pending_count"), "popup_count": ev.get("popup_count", 0)}
        return touched, mini.get("alerts") or {}, doms.get("events")

    def _collect_decision_staff_notes(self, state, dec, *, game_root=None, include_plan_dev=True):
        """Collect per-decision non-blocking calculator, plan-deviation, war-readiness, and offensive notes."""
        if not isinstance(state, dict) or not isinstance(dec, dict):
            return []
        op = dec.get("operation")
        if not op:
            return []
        param = dec.get("parameter", 0)
        sec = dec.get("secondary", 0)
        notes = []
        try:
            adv = hoi4_calculators.build_action_advisory_note(state, op, param, sec, game_root=game_root)
            if adv:
                notes.append(adv)
        except Exception as exc:
            self._record_diag("staff_notes.calc_advisory", exc)
        if include_plan_dev and self.guard_mode == "advisory":
            try:
                pdev = plan_guard.evaluate_plan_deviation(state, dec)
                if pdev:
                    notes.append(pdev)
            except Exception as exc:
                self._record_diag("staff_notes.plan_deviation", exc)
        try:
            war_adv = episode.evaluate_war_declaration_readiness(state, dec)
            if war_adv:
                notes.append(war_adv)
        except Exception as exc:
            self._record_diag("staff_notes.war_readiness", exc)
        try:
            off_adv = episode.evaluate_offensive_target_advisory(state, dec)
            if off_adv:
                notes.append(off_adv)
        except Exception as exc:
            self._record_diag("staff_notes.offensive_advisory", exc)
        if op == "military.frontline_create" and isinstance(param, int) and isinstance(sec, int):
            fl_opts = state.get("frontline_options") if isinstance(state.get("frontline_options"), dict) else {}
            opt_row = next(
                (o for o in (fl_opts.get("options") or []) if isinstance(o, dict) and o.get("index") == sec),
                None,
            )
            if isinstance(opt_row, dict):
                already = [a for a in (opt_row.get("already_assigned_armies") or []) if a != param]
                if already or opt_row.get("already_covered") is True:
                    armies_list = (((state.get("military") or {}).get("armies") or {}).get("targets")) or []
                    div_by_idx = {
                        a.get("index"): len(a.get("members") or []) if isinstance(a.get("members"), list) else int(a.get("members") or 0)
                        for a in armies_list if isinstance(a, dict) and a.get("index") is not None
                    }
                    combined_divs = div_by_idx.get(param, 0) + sum(div_by_idx.get(a, 0) for a in already)
                    prov_cnt = max(1, len(opt_row.get("provinces") or []) or int(opt_row.get("province_count") or 1))
                    if combined_divs > max(12, int(prov_cnt * 2.2)):
                        notes.append({
                            "code": "FRONTLINE_OVERLAP_SUPPLY_WARNING",
                            "operation": op,
                            "headline": (
                                f"Army {param} overlaps already-covered front option {sec} (with armies {already}: "
                                f"{combined_divs} total divs across {prov_cnt} tile(s), {round(combined_divs / prov_cnt, 1)} divs/tile -> supply overload risk! "
                                "Keep extra armies unattached for manual blitz, port garrison, or next-war staging instead of stacking overlapping frontlines)."
                            ),
                        })
        if op in ("research.start", "research.replace") and isinstance(sec, int):
            res_sec = state.get("research") if isinstance(state.get("research"), dict) else {}
            cand = next(
                (c for c in (res_sec.get("candidates") or []) if isinstance(c, dict) and c.get("id") == sec),
                None,
            )
            if isinstance(cand, dict):
                di = cand.get("decision_info") if isinstance(cand.get("decision_info"), dict) else {}
                ahead_d = di.get("calendar_days_ahead")
                tname = str(cand.get("name") or "")
                tlow = tname.lower()
                cur_yr = (((state.get("snapshot") or {}).get("state") or {}).get("date") or {}).get("year")
                sp_facs = ((res_sec.get("special_projects") or {}).get("facilities") or [])
                has_nuc_fac = any(
                    isinstance(f, dict)
                    and ("nuclear" in str(f.get("building") or "").lower() or any("nuclear" in str(k).lower() for k in (f.get("specializations") or [])))
                    for f in sp_facs
                )
                is_nuc = ("atomic_research" in tlow) or ("nuclear" in tlow)
                if (isinstance(ahead_d, (int, float)) and ahead_d >= 365) or (is_nuc and ((isinstance(cur_yr, int) and cur_yr < 1940) or not has_nuc_fac)):
                    extra_nuc = (
                        " In HOI4 1.20, atomic_research alone unlocks neither nuclear reactors nor bombs without a nuclear_facility + scientist breakthroughs + Special Projects."
                        if is_nuc else ""
                    )
                    notes.append({
                        "code": "RESEARCH_AHEAD_OF_TIME_OR_NUCLEAR_TRAP",
                        "operation": op,
                        "headline": (
                            f"Warning: '{tname}' is {int(ahead_d) if isinstance(ahead_d, (int, float)) else 0} days ahead-of-time "
                            f"(severe penalty wastes research slot for years). Prefer current-year industrial/electronics/land-air tech or replace via research.replace.{extra_nuc}"
                        ),
                    })
        if op in ("time.wait", "time.advance") and isinstance(param, int) and param > 72:
            try:
                import campaign_guards as cg
                at_war_note = bool((((state.get("military") or {}).get("war_context") or {}).get("at_war")) or cg.at_war_ids(state))
            except Exception:
                at_war_note = bool(((state.get("military") or {}).get("war_context") or {}).get("at_war"))
            if at_war_note:
                notes.append({
                    "code": "WARTIME_LONG_WAIT_ADVISORY",
                    "operation": op,
                    "headline": f"Wartime wait of {param}h ({round(param / 24.0, 1)}d) risks missing empty-tile breakthroughs; prefer 24-48h ticks during active offensives.",
                })
        if op in ("time.wait", "time.advance") and isinstance(param, int) and param >= 168:
            neglected = []
            raw_pol = state.get("politics") if isinstance(state.get("politics"), dict) else {}
            pol_scale = float(raw_pol.get("fixed_scale") or 100000)
            pp_now = (float(raw_pol["political_power_raw"]) / pol_scale) if raw_pol.get("political_power_raw") is not None else None
            if isinstance(pp_now, (int, float)) and pp_now >= 250:
                can_spend_pp = any(
                    isinstance(l, dict) and l.get("can_select") and not l.get("installed")
                    for l in (raw_pol.get("laws") or [])
                ) or any(
                    isinstance(a, dict) and a.get("can_appoint") and not a.get("installed")
                    for a in ((raw_pol.get("advisors") or {}).get("candidates") or [])
                ) or any(
                    isinstance(i, dict) and i.get("can_select") and not i.get("installed") and i.get("currency") == "pp"
                    for i in (raw_pol.get("ideas") or [])
                )
                if can_spend_pp:
                    neglected.append(f"unspent_pp={round(pp_now, 0):.0f}")
            raw_prd = state.get("production") if isinstance(state.get("production"), dict) else {}
            sev_defs = [
                f"{e.get('name') or e.get('resource')}={round(float(e['balance']), 1)}"
                for e in ((raw_prd.get("resources") or {}).get("entries") or [])
                if isinstance(e, dict) and isinstance(e.get("balance"), (int, float)) and float(e["balance"]) <= -8.0
            ]
            if sev_defs:
                neglected.append("severe_resource_deficits(" + ",".join(sev_defs[:4]) + ")")
            raw_res = state.get("research") if isinstance(state.get("research"), dict) else {}
            trapped = [
                str(s.get("technology") or s.get("tech") or "")
                for s in (raw_res.get("slots") or [])
                if isinstance(s, dict)
                and (s.get("technology") or s.get("tech"))
                and isinstance((s.get("decision_info") or {}).get("calendar_days_ahead"), (int, float))
                and float((s.get("decision_info") or {})["calendar_days_ahead"]) >= 365
            ]
            if trapped:
                neglected.append("ahead_of_time_research(" + ",".join(trapped[:3]) + ")")
            if "strategic_plan" in state:
                due_scheds = strategic_planner.evaluate_plan_schedules(state).get("due") or []
                if due_scheds:
                    neglected.append("overdue_plan(" + ",".join(due_scheds[:2]) + ")")
            if neglected:
                notes.append({
                    "code": "CLOCK_RUNNING_RISK_AUDIT",
                    "operation": op,
                    "headline": (
                        f"Advancing {round(param / 24.0, 1)}d while neglecting: {'; '.join(neglected)}. "
                        "Do NOT rush the clock or stuff long ahead-of-time techs to avoid wait stops — spend PP, import severe deficits, fix research slots, and update overdue plans first."
                    ),
                })
        return notes

    def _collect_staff_notes(self, session, prev_state, new_steps, *, note_state=None):
        """Collect concise non-blocking advisory notes for actions, plan deviations, and post-wait state."""
        notes = []
        seen = set()

        def _add_note(item):
            if not isinstance(item, dict):
                return
            key = (item.get("code"), item.get("calculator"), item.get("headline"), item.get("operation"))
            if key not in seen:
                seen.add(key)
                notes.append(item)

        game_root = self._resolve_map_game_root()
        has_time_wait = False
        eval_state = note_state if isinstance(note_state, dict) else prev_state
        for st in (new_steps or ()):
            if not isinstance(st, dict) or st.get("status") in ("locally_rejected", "failed_no_resend"):
                continue
            dec = st.get("decision") if isinstance(st.get("decision"), dict) else {}
            op = st.get("operation") or dec.get("operation")
            if not op:
                continue
            if op in ("time.wait", "time.advance"):
                has_time_wait = True
            dec_eval = dict(dec)
            dec_eval.setdefault("operation", op)
            if "parameter" in st:
                dec_eval["parameter"] = st["parameter"]
            if "secondary" in st:
                dec_eval["secondary"] = st["secondary"]
            if isinstance(eval_state, dict):
                for item in self._collect_decision_staff_notes(eval_state, dec_eval, game_root=game_root):
                    _add_note(item)
        if has_time_wait and isinstance(getattr(session, "state", None), dict):
            try:
                for wn in episode.collect_advisory_pre_wait_notes(session.state)[:4]:
                    _add_note(wn)
            except Exception as exc:
                self._record_diag("staff_notes.pre_wait", exc)
        return notes

    def _purge_zero_factory_lines(self, session, executed_ops):
        """Script-level safety net: immediately delete any 0-factory military/naval line."""
        if self._purging_zero_lines or not isinstance(getattr(session, "state", None), dict):
            return []
        if not any(str(op).startswith("production.") for op in (executed_ops or ())):
            return []
        snap = session.state.get("snapshot") or {}
        if not ((snap.get("capabilities") or {}).get("production") or {}).get("assign_available"):
            return []
        deleted = []
        self._purging_zero_lines = True
        try:
            for _ in range(8):
                prod = session.state.get("production") or {}
                zero_mil = sorted(
                    [
                        int(ln["line"])
                        for ln in (prod.get("lines") or [])
                        if isinstance(ln, dict) and isinstance(ln.get("line"), int) and ln.get("requested_factories") == 0
                    ],
                    reverse=True,
                )
                zero_nav = sorted(
                    [
                        int(ln["line"])
                        for ln in (prod.get("naval_lines") or [])
                        if isinstance(ln, dict) and isinstance(ln.get("line"), int) and ln.get("requested_dockyards") == 0
                    ],
                    reverse=True,
                )
                if not zero_mil and not zero_nav:
                    break
                cur_snap = session.state.get("snapshot") or {}
                cur_turn = session.record["actions"] + 1
                if zero_mil:
                    target_idx = zero_mil[0]
                    op_name = "production.assign"
                else:
                    target_idx = zero_nav[0]
                    op_name = "production.assign_dockyards"
                dec = {
                    "operation": op_name,
                    "parameter": target_idx,
                    "secondary": 0,
                    "world": cur_snap["world"]["incarnation"],
                    "action_revision": cur_snap["action_revision"],
                    "reason": "auto_delete_illegal_zero_factory_production_line",
                }
                sc, st, rej = self._step_payload_once(session, {"turn": cur_turn, "decision": dec})
                if sc is not None or rej is not None or not st:
                    break
                deleted.append({"operation": op_name, "line": target_idx})
        except Exception as exc:
            self._record_diag("production.purge_zero_lines", exc)
        finally:
            self._purging_zero_lines = False
        return deleted

    def _format_action_result(
        self,
        session,
        prev_state,
        new_steps,
        stop_code,
        rejection,
        turn,
        *,
        return_mode="compact",
        chunks_executed=1,
        skipped_remaining=0,
        coalesced_popups=0,
        resolved_aliases=None,
        auto_prefetched_quote=None,
        note_state=None,
        batch_decision_details=None,
    ):
        auto_deleted_zero = []
        if stop_code is None and rejection is None:
            ran_ops = [
                st.get("operation") or (st.get("decision") or {}).get("operation")
                for st in (new_steps or ())
                if isinstance(st, dict) and st.get("status") not in ("locally_rejected", "failed_no_resend")
            ]
            auto_deleted_zero = self._purge_zero_factory_lines(session, ran_ops)
        snap = session.state["snapshot"]
        defeated = strategic_planner.detect_country_defeat(session.state, prev_state=prev_state)
        if defeated is not None:
            session.state["country_defeated"] = defeated
            if not stop_code:
                stop_code = "CAPITULATED"
                self.last_stop_code = stop_code
        status = "stopped" if stop_code else ("rejected" if rejection else "ok")
        blocked_by = None
        if status == "ok":
            for st in new_steps:
                dec = st.get("decision") if isinstance(st.get("decision"), dict) else {}
                op = st.get("operation") or dec.get("operation")
                param = st["parameter"] if "parameter" in st else dec.get("parameter", 0)
                if (
                    op in ("time.wait", "time.advance")
                    and st.get("status") not in ("locally_rejected", "failed_no_resend")
                    and isinstance(param, int)
                    and param > 0
                    and isinstance(st.get("before_raw"), int)
                    and isinstance(st.get("after_raw"), int)
                    and st["after_raw"] == st["before_raw"]
                ):
                    status = "noop_blocked"
                    blocked_by = self._diagnose_wait_blockers(session.state, new_steps)
                    break
        self._record_memory_transition(prev_state, session.state)
        loop_warning = self._record_steps_in_loop_detector(session, new_steps, status, blocked_by, rejection)
        staff_notes = self._collect_staff_notes(session, prev_state, new_steps, note_state=note_state)
        if str(return_mode or "compact").lower() == "digest":
            self.prev_digest_state = prev_state
            digest = self._build_digest(session, full_refresh=False, slim=True)
            self.prev_digest_state = copy.deepcopy(session.state)
            res = {
                "turn": turn,
                "status": status,
                "stop_code": stop_code,
                "previous_rejection": rejection,
                "dispatched": [self._compact_step_entry(s, session.state) for s in new_steps],
                "world": snap["world"]["incarnation"],
                "action_revision": snap["action_revision"],
                "next_turn": session.record["actions"] + 1,
                "remaining": self._remaining(session),
                "digest": digest,
            }
            if blocked_by is not None:
                res["blocked_by"] = blocked_by
            if loop_warning is not None:
                res["loop_warning"] = loop_warning
            if staff_notes:
                res["staff_notes"] = staff_notes
            if resolved_aliases:
                res["resolved_aliases"] = resolved_aliases
            if auto_prefetched_quote:
                res["auto_prefetched_quote"] = auto_prefetched_quote
            if coalesced_popups > 0:
                res["coalesced_popups"] = coalesced_popups
            if skipped_remaining > 0:
                res["skipped_remaining"] = skipped_remaining
            if batch_decision_details:
                res["batch_decision_details"] = list(batch_decision_details)
            self._attach_plan_extras(session, res, new_steps)
            return res

        executed_ops = [
            (s.get("operation") or (s.get("decision") or {}).get("operation"))
            for s in new_steps
        ]
        self._attach_due_milestones(session.state)
        try:
            touched, alerts, ev_dom = self._build_touched_summary(session.state, executed_ops)
        finally:
            if isinstance(getattr(session, "state", None), dict):
                session.state.pop("_memory_due_milestones", None)
        time_advanced = (
            ((session.state.get("snapshot") or {}).get("state", {}).get("date", {}).get("raw") or 0)
            > (((prev_state or {}).get("snapshot") or {}).get("state", {}).get("date", {}).get("raw") or 0)
        )
        if not time_advanced:
            alerts.pop("strategic_plan_due", None)
        # Compact receipts already lift pending_events to top level; omit duplicate choices and verbose calculator prose hints in alerts.
        alerts.pop("pending_event_choices", None)
        for _hk in ("focus_calc_hint", "research_calc_hint", "pp_calc_hint", "war_countdown_hint"):
            alerts.pop(_hk, None)
        d = (snap.get("state") or {}).get("date") or {}
        date_compact = (
            {
                "raw": d.get("raw"),
                "iso": f"{d.get('year', 0):04d}-{d.get('month', 0):02d}-{d.get('day', 0):02d} {d.get('hour', 0):02d}:00",
            }
            if d
            else None
        )
        res = {
            "turn": turn,
            "next_turn": session.record["actions"] + 1,
            "status": status,
            "stop_code": stop_code,
            "world": snap["world"]["incarnation"],
            "action_revision": snap["action_revision"],
            "date": date_compact,
            "remaining": self._remaining(session),
            "dispatched": [self._compact_step_entry(s, session.state) for s in new_steps],
            "alerts": alerts,
            "diff": compute_state_diff(prev_state, session.state) or {},
        }
        if blocked_by is not None:
            res["blocked_by"] = blocked_by
        if coalesced_popups > 0:
            res["coalesced_popups"] = coalesced_popups
        if self._last_wait_meta.get("coalesced_training"):
            res["coalesced_training"] = self._last_wait_meta["coalesced_training"]
        if auto_deleted_zero:
            res["auto_deleted_zero_factory_lines"] = auto_deleted_zero
        if chunks_executed > 1:
            res["chunks_executed"] = chunks_executed
        if skipped_remaining > 0:
            res["skipped_remaining"] = skipped_remaining
        if rejection is not None:
            res["previous_rejection"] = rejection
        if isinstance(session.state.get("interruption"), dict):
            res["interruption"] = session.state["interruption"]
        if alerts.get("pending_events") and isinstance(ev_dom, dict):
            res["pending_events"] = [
                {
                    "id": e.get("id"),
                    **({"is_news": bool(e.get("is_news"))} if "is_news" in e else {}),
                    **({"event_key": e.get("event_key")} if e.get("event_key") else {}),
                    "title": e.get("title"),
                    **({"description": e.get("description")} if e.get("description") else {}),
                    "requires_choice": e.get("requires_choice"),
                    **({"immediate_effects": e.get("immediate_effects")} if e.get("immediate_effects") else {}),
                    **({"immediate_hidden_effects": e.get("immediate_hidden_effects")} if e.get("immediate_hidden_effects") else {}),
                    **({"immediate_triggered_events": e.get("immediate_triggered_events")} if e.get("immediate_triggered_events") else {}),
                    **({"after_effects": e.get("after_effects")} if e.get("after_effects") else {}),
                    **({"after_hidden_effects": e.get("after_hidden_effects")} if e.get("after_hidden_effects") else {}),
                    **({"after_triggered_events": e.get("after_triggered_events")} if e.get("after_triggered_events") else {}),
                    "options": [
                        {
                            "index": o.get("index"),
                            "can_select": o.get("can_select"),
                            "text": o.get("text"),
                            **({"effects": o.get("effects")} if o.get("effects") else {}),
                            **({"hidden_effects": o.get("hidden_effects")} if o.get("hidden_effects") else {}),
                            **({"triggered_events": o.get("triggered_events")} if o.get("triggered_events") else {}),
                        }
                        for o in (e.get("options") or [])
                    ],
                }
                for e in (ev_dom.get("events") or [])[:6]
            ]
        option_keys_queried = [
            batch_helpers.OPTION_RECEIPT_FIELDS[op][1]
            for op in executed_ops
            if op in batch_helpers.OPTION_RECEIPT_FIELDS and batch_helpers.OPTION_RECEIPT_FIELDS[op][1] in session.state
        ]
        cached_out = {}
        if option_keys_queried:
            for k in dict.fromkeys(option_keys_queried):
                val = enrich_cached_option_payload(k, session.state.get(k), session.state)
                if isinstance(val, dict):
                    val = dict(val)
                    if k == "army_leader_options" and isinstance(val.get("candidates"), list):
                        raw_c = val["candidates"]
                        val["candidates_total"] = len(raw_c)
                        compact_c = []
                        skipped_assigned = 0
                        for c in raw_c:
                            if not isinstance(c, dict) or not c.get("can_assign", True):
                                continue
                            if c.get("already_assigned"):
                                skipped_assigned += 1
                                continue
                            ldr = c.get("leader") if isinstance(c.get("leader"), dict) else {}
                            row = {
                                "index": c.get("index"),
                                "id": ldr.get("id") or c.get("id"),
                                "name": ldr.get("name") or c.get("name"),
                                "rank": ldr.get("rank") or c.get("rank"),
                                "rank_code": ldr.get("rank_code", c.get("rank_code")),
                                "max_divisions": ldr.get("max_divisions", c.get("max_divisions")),
                                "max_armies": ldr.get("max_armies", c.get("max_armies")),
                                "free": True,
                            }
                            for lf in ("cooldown_status", "in_cooldown", "cooldown_remaining_hours", "is_sick", "is_wounded", "traits", "timed_traits"):
                                if lf in ldr:
                                    row[lf] = ldr[lf]
                                elif lf in c:
                                    row[lf] = c[lf]
                            attrs = [a.get("value") for a in (ldr.get("attributes") or []) if isinstance(a, dict)]
                            if attrs:
                                row["attributes"] = attrs
                            compact_c.append(row)
                        val["candidates"] = compact_c[:10]
                        if skipped_assigned:
                            val["already_assigned_filtered"] = skipped_assigned
                    if k == "declaration_options" and isinstance(val.get("goals"), list):
                        raw_g = val["goals"]
                        val["goals_total"] = len(raw_g)
                        decl_ok = [g for g in raw_g if isinstance(g, dict) and g.get("can_declare") is True]
                        picked_g = decl_ok[:12] if decl_ok else [g for g in raw_g if isinstance(g, dict)][:10]
                        val["goals"] = [
                            {fk: g.get(fk) for fk in ("index", "id", "key", "name", "type", "can_declare", "expire_date") if fk in g}
                            for g in picked_g
                        ]
                        val.pop("raw_description", None)
                    elif k in ("air_region_options", "navy_region_options") and isinstance(val.get("regions"), list):
                        raw_r = val["regions"]
                        val["regions_total"] = len(raw_r)
                        flag_k = "can_assign" if k == "air_region_options" else "can_add"
                        ok_r = [r for r in raw_r if isinstance(r, dict) and r.get(flag_k) is True]
                        val["regions"] = [
                            {fk: r.get(fk) for fk in ("id", "name", flag_k, "adjacent_to_member_position") if fk in r}
                            for r in (ok_r[:20] if ok_r else raw_r[:12])
                        ]
                    elif k in ("frontline_options", "offensive_options") and isinstance(val.get("options"), list):
                        compact_opts = []
                        for o in val["options"][:12]:
                            if isinstance(o, dict):
                                oc = dict(o)
                                if isinstance(oc.get("provinces"), list) and len(oc["provinces"]) > 8:
                                    oc["province_count"] = len(oc["provinces"])
                                    oc["provinces"] = oc["provinces"][:8]
                                compact_opts.append(oc)
                        if len(val["options"]) > 12:
                            val["options_total"] = len(val["options"])
                        val["options"] = compact_opts
                    for list_key in ("options", "candidates", "targets"):
                        if list_key in val and isinstance(val[list_key], list) and len(val[list_key]) > 14:
                            val[list_key + "_total"] = len(val[list_key])
                            val[list_key] = val[list_key][:14]
                cached_out[k] = val
        if batch_decision_details:
            if "decision_details" not in cached_out:
                cached_out["decision_details"] = batch_decision_details[-1]
            res["batch_decision_details"] = list(batch_decision_details)
        if cached_out:
            res["cached_options"] = cached_out
        if touched:
            res["touched"] = touched
        if loop_warning is not None:
            res["loop_warning"] = loop_warning
        if staff_notes:
            res["staff_notes"] = staff_notes
        if resolved_aliases:
            res["resolved_aliases"] = resolved_aliases
        if auto_prefetched_quote:
            res["auto_prefetched_quote"] = auto_prefetched_quote
        if any(op in ("time.wait", "time.advance") for op in executed_ops):
            wt = self._build_wartime_tactical_brief(session.state)
            if wt:
                res["wartime_tactical"] = wt
        self._attach_plan_extras(session, res, new_steps)
        return res

    def _attach_plan_extras(self, session, res, new_steps):
        """Add half-month briefing notice, plan status line, wait metadata, and discouraged-action warnings."""
        wait_meta = dict(self._last_wait_meta or {})
        self._last_wait_meta = {}
        if wait_meta.get("route_events"):
            res["route_events"] = wait_meta["route_events"]
        if getattr(session, "_land_routes", None):
            res["land_routes"] = land_routes.summary(session)
        if wait_meta.get("pp_trigger_cap"):
            res["pp_trigger_cap"] = wait_meta["pp_trigger_cap"]
        if wait_meta.get("auto_bypassed_focus_idle"):
            res["auto_bypassed_focus_idle"] = wait_meta["auto_bypassed_focus_idle"]
        if wait_meta.get("auto_resolved_flavor_events"):
            res["auto_resolved_flavor_events"] = wait_meta["auto_resolved_flavor_events"]
        if wait_meta.get("auto_dismissed_popups"):
            res["auto_dismissed_popups"] = wait_meta["auto_dismissed_popups"]
        if wait_meta.get("auto_selected_focuses"):
            res["auto_selected_focuses"] = wait_meta["auto_selected_focuses"]
        if wait_meta.get("focus_queue_blocked"):
            res["focus_queue_blocked"] = wait_meta["focus_queue_blocked"]
        if wait_meta.get("cascade_warnings"):
            res.setdefault("warnings", []).extend(wait_meta["cascade_warnings"])
        if wait_meta.get("army_fill"):
            res["army_fill"] = wait_meta["army_fill"]

        brief_info = self._maybe_briefing(session)
        if brief_info:
            res["briefing"] = brief_info
            if isinstance(res.get("alerts"), dict):
                res["alerts"]["briefing_unread"] = brief_info.get("period")
        line = plan_guard.plan_status_line(session.state)
        if line:
            res["plan"] = line
        ops = {(s.get("operation") or (s.get("decision") or {}).get("operation")) for s in new_steps}
        if "military.army_group_assign" in ops:
            mil_dom = build_digest(session.state, prev_state=None, sections=["military"], slim=True).get("domains", {}).get("military") or {}
            over = [
                {"group": g.get("index"), "armies": g.get("army_count"), "max_armies": g.get("max_armies")}
                for g in ((mil_dom.get("army_groups") or {}).get("targets") or [])
                if isinstance(g, dict) and g.get("over_cap")
            ]
            if over:
                res.setdefault("warnings", []).append({
                    "code": "FIELD_MARSHAL_OVER_CAP_NOT_RECOMMENDED",
                    "groups": over,
                    "hint": "Allowed, but strongly not recommended: the Field Marshal now commands more armies than max_armies. "
                            "Create another army group with its own Field Marshal instead.",
                })
        if ops & {"military.army_create", "military.army_create_all", "military.army_split_half", "military.army_group_create"}:
            cmdr_blk = episode.find_unassigned_commander_blockers(session.state)
            if cmdr_blk:
                res["leader_assignment_required"] = {
                    **cmdr_blk,
                    "hint": (
                        "Unled army/army_group detected. Assign a commander via military.army_leader_options/"
                        "military.army_leader_assign, promote a General via military.leader_promote, or recruit "
                        "a new General via military.leader_recruit(1, 0) before advancing time "
                        "(UNASSIGNED_COMMANDER_BLOCKS_TIME_WAIT)."
                        + (" NOTE: military.army_split_half renumbers army indices; use the new indices in armies_after_split." if "military.army_split_half" in ops else "")
                    ),
                }
            if "military.army_split_half" in ops:
                raw_armies = (((getattr(session, "state", None) or {}).get("military") or {}).get("armies") or {}).get("targets") or []
                res["armies_after_split"] = [
                    {
                        "index": a.get("index"),
                        "id": a.get("id"),
                        "members": len(a.get("members") or []),
                        "leader": a.get("leader_ref"),
                        "group": a.get("parent_army_group_index", 0),
                    }
                    for a in raw_armies
                    if isinstance(a, dict)
                ]

    def _prepare_wait_decision(self, session, dec, raw):
        return mcp_wait_loop.prepare_wait_decision(self, session, dec, raw)

    def _cascade_plan_enable_children(self, session, army_idx, order_id, reason):
        """Recursively enable remaining un-enabled non-auxiliary offensive descendants."""
        extra_steps = []
        warnings = []
        mil = (session.state or {}).get("military") or {}
        targets = ((mil.get("armies") or {}).get("targets")) or []
        target = next((t for t in targets if isinstance(t, dict) and t.get("index") == army_idx), None)
        if not target:
            return extra_steps, warnings
        orders = ((target.get("battle_plan_tree") or {}).get("orders")) or []
        by_id = {o.get("id"): o for o in orders if isinstance(o, dict) and o.get("id") is not None}
        queue = list((by_id.get(order_id) or {}).get("children") or [])
        seen = {order_id}
        ordered_children = []
        while queue:
            cid = queue.pop(0)
            if cid in seen:
                continue
            seen.add(cid)
            node = by_id.get(cid)
            if isinstance(node, dict):
                if not node.get("auxiliary") and node.get("native_type") in (1, 2):
                    ordered_children.append(cid)
                for gcid in (node.get("children") or []):
                    if gcid not in seen:
                        queue.append(gcid)
        for cid in ordered_children:
            cur_targets = (((session.state or {}).get("military") or {}).get("armies") or {}).get("targets") or []
            cur_t = next((t for t in cur_targets if isinstance(t, dict) and t.get("index") == army_idx), None)
            cur_orders = ((cur_t or {}).get("battle_plan_tree") or {}).get("orders") or []
            cur_node = next((o for o in cur_orders if isinstance(o, dict) and o.get("id") == cid), None)
            if not cur_node or cur_node.get("execution_enabled") is not False:
                continue
            cur_snap = session.state["snapshot"]
            cdec = self._normalize_decision(
                {
                    "operation": "military.plan_enable",
                    "parameter": army_idx,
                    "secondary": cid,
                    "reason": f"{reason}:cascade_child_{cid}"[:2000],
                },
                cur_snap,
            )
            try:
                cur_turn = session.record["actions"] + 1
                _, csteps, crej = self._step_payload_once(session, {"turn": cur_turn, "decision": cdec})
                extra_steps.extend(csteps)
                if crej is not None:
                    warnings.append({
                        "code": "PLAN_ENABLE_CHILD_CASCADE_STOPPED",
                        "child_order_id": cid,
                        "rejection": crej,
                    })
                    break
            except Exception as exc:
                warnings.append({
                    "code": "PLAN_ENABLE_CHILD_CASCADE_ERROR",
                    "child_order_id": cid,
                    "error": str(exc),
                })
                break
        return extra_steps, warnings

    def _run_unit_op_batches(self, session, operation, pairs, reason):
        """Dispatch (unit, parameter, secondary) triples as native batches of <=16; stops on the first rejection."""
        steps, stop_code, rejection, chunks = [], None, None, 0
        for i in range(0, len(pairs), 16):
            cur_snap = session.state["snapshot"]
            batch = [
                self._normalize_decision(
                    {"operation": operation, "parameter": p, "secondary": s, "unit": uid, "reason": reason[:2000]},
                    cur_snap,
                )
                for uid, p, s in pairs[i:i + 16]
            ]
            turn = session.record["actions"] + 1
            payload = {"turn": turn, "decision": batch[0]} if len(batch) == 1 else {"turn": turn, "batch": batch}
            stop_code, chunk_steps, rejection = self._step_payload_once(session, payload)
            steps.extend(chunk_steps)
            chunks += 1
            if rejection is not None or stop_code is not None:
                break
        return steps, stop_code, rejection, chunks

    def _execute_army_fill_steps(self, session, param, sec, reason):
        """army_fill = cancel moves of unassigned divisions -> fill free army slots -> attach them to the army's frontline order."""
        import campaign_guards as cg
        mil = (session.state or {}).get("military") or {}
        loose = [
            u for u in (mil.get("units") or [])
            if isinstance(u, dict) and isinstance(u.get("id"), str)
            and not (((u.get("exercise") or {}).get("army") or {}).get("id") or "").strip("0")
        ]
        to_cancel = [
            (u["id"], 0, 0) for u in loose
            if int(u.get("destination") or 0) != 0 and (u.get("cancel") or {}).get("legal") is True
            and int((u.get("combat") or {}).get("memberships") or 0) == 0
        ]
        in_combat = [u["id"] for u in loose if int((u.get("combat") or {}).get("memberships") or 0) > 0]
        meta = {"cancelled_moves": [p[0] for p in to_cancel], "skipped_in_combat": in_combat}
        all_steps, chunks = [], 0
        if to_cancel:
            c_steps, stop_code, rejection, c_chunks = self._run_unit_op_batches(session, "military.cancel", to_cancel, f"{reason}:cancel_move_before_fill")
            all_steps.extend(c_steps)
            chunks += c_chunks
            if rejection is not None or stop_code is not None:
                self._last_wait_meta["army_fill"] = meta
                return all_steps, stop_code, rejection, chunks, 0
        f_steps, stop_code, rejection, f_chunks, skipped = self._execute_army_fill_core(session, param, sec, reason)
        all_steps.extend(f_steps)
        chunks += f_chunks
        assigned = [
            ((s.get("decision") or {}).get("unit"), (s.get("decision") or {}).get("secondary"))
            for s in f_steps
            if (s.get("decision") or {}).get("operation") == "military.army_assign" and s.get("status") not in ("locally_rejected", "failed_no_resend")
        ]
        if rejection is None and stop_code is None and assigned:
            armies = {a.get("index"): a for a in (((session.state or {}).get("military") or {}).get("armies") or {}).get("targets") or [] if isinstance(a, dict)}
            attach = []
            for uid, idx in assigned:
                army_obj = armies.get(idx) or {}
                f_roots = army_obj.get("frontline_roots")
                if isinstance(f_roots, dict) and f_roots.get("available") is not False:
                    fronts = [
                        o for o in (f_roots.get("orders") or [])
                        if isinstance(o, dict) and isinstance(o.get("id"), int)
                    ]
                else:
                    fronts = cg._front_orders(army_obj)
                if fronts and uid:
                    attach.append((uid, 0, int(fronts[0].get("id"))))
            if attach and "military.plan_assign" in ((((session.state or {}).get("military") or {}).get("armies") or {}).get("supported_actions") or []):
                a_steps, stop_code, rejection, a_chunks = self._run_unit_op_batches(session, "military.plan_assign", attach, f"{reason}:attach_to_front")
                all_steps.extend(a_steps)
                chunks += a_chunks
                meta["attached_to_front"] = len([s for s in a_steps if s.get("status") not in ("locally_rejected", "failed_no_resend")])
        self._last_wait_meta["army_fill"] = meta
        return all_steps, stop_code, rejection, chunks, skipped

    @staticmethod
    def _army_only_fallback_or_area_defense(target):
        if ((target.get("frontline_roots") or {}).get("orders") or []):
            return False
        orders = [
            o for o in ((target.get("battle_plan_tree") or {}).get("orders") or [])
            if isinstance(o, dict)
        ]
        if not orders:
            return False
        return all(
            o.get("native_type") == 5 or (o.get("native_type") == 2 and bool(o.get("fallback")))
            for o in orders
        )

    def _execute_army_fill_core(self, session, param, sec, reason):
        """Fill unassigned divisions into free slots of eligible existing armies without exceeding max_divisions.

        `param` selects a target army index (>0) or any eligible army (0).
        `sec` is `max_divisions_to_add` (0 = fill all free slots up to commander cap).
        """
        st = session.state or {}
        mil = st.get("military") or {}
        units = mil.get("units") or []
        targets = ((mil.get("armies") or {}).get("targets")) or []
        cmdrs = ((mil.get("commanders") or {}).get("targets")) or []
        param = int(param) if isinstance(param, int) and not isinstance(param, bool) else 0
        sec = int(sec) if isinstance(sec, int) and not isinstance(sec, bool) else 0

        cap_by_id = {}
        for c in cmdrs:
            if not isinstance(c, dict):
                continue
            c_ldr = c.get("leader") if isinstance(c.get("leader"), dict) else c
            cid = c_ldr.get("id") or c.get("id")
            cmax = c_ldr.get("max_divisions") or c.get("max_divisions")
            if cid and isinstance(cmax, int) and cmax > 0:
                cap_by_id[cid] = cmax

        assigned_member_ids = {
            m
            for t in targets
            if isinstance(t, dict)
            for m in (t.get("members") or [])
            if isinstance(m, str)
        }

        unassigned = []
        for u in units:
            if not isinstance(u, dict) or not isinstance(u.get("id"), str):
                continue
            if u["id"] in assigned_member_ids:
                continue
            ex_army = (u.get("exercise") or {}).get("army")
            has_ex_army = isinstance(ex_army, dict) and bool(str(ex_army.get("id") or "").strip("0"))
            raw_army_id = u.get("army_id")
            has_army_id = bool(raw_army_id and str(raw_army_id).strip("0"))
            raw_army_idx = u.get("army_index")
            has_army_idx = isinstance(raw_army_idx, int) and not isinstance(raw_army_idx, bool) and raw_army_idx > 0
            if has_ex_army or has_army_id or has_army_idx:
                continue
            if int(u.get("destination") or 0) != 0 or int((u.get("combat") or {}).get("memberships") or 0) > 0:
                continue
            unassigned.append(u["id"])

        eligible_slots = []
        for t in targets:
            if not isinstance(t, dict):
                continue
            idx = t.get("index")
            if not isinstance(idx, int) or idx < 1:
                continue
            if param > 0 and idx != param:
                continue
            can_rcv = t.get("can_receive_unit")
            if can_rcv is None:
                can_rcv = t.get("eligible")
            if can_rcv is not True:
                trn = t.get("training") or {}
                if (
                    t.get("can_receive_unit") is not False
                    and self._army_only_fallback_or_area_defense(t)
                    and trn.get("all_members_owned_flat", True) is True
                    and trn.get("enabled") is not True
                    and trn.get("until_trained") is not True
                ):
                    can_rcv = True
            if can_rcv is not True:
                continue
            ldr = t.get("leader") if isinstance(t.get("leader"), dict) else {}
            raw_lid = ldr.get("id") or t.get("leader_ref") or (t.get("leader") if isinstance(t.get("leader"), str) else None)
            lid = raw_lid if raw_lid and str(raw_lid).strip("0") else None
            if isinstance(t.get("members"), list):
                cur_members = len(t["members"])
            elif isinstance(t.get("member_count"), int):
                cur_members = t["member_count"]
            elif isinstance(t.get("unit_count"), int):
                cur_members = t["unit_count"]
            else:
                cur_members = len([
                    u for u in units
                    if isinstance(u, dict) and (((u.get("exercise") or {}).get("army") or {}).get("id") == t.get("id"))
                ])
            raw_max = ldr.get("max_divisions") or t.get("max_divisions") or (cap_by_id.get(lid) if lid else None)
            max_div = int(raw_max) if isinstance(raw_max, (int, float)) and raw_max > 0 else 24
            free = max(0, max_div - cur_members)
            if free > 0:
                eligible_slots.append([idx, free])

        assignments = []
        limit = sec if sec > 0 else len(unassigned)
        u_idx = 0
        for slot_entry in eligible_slots:
            while slot_entry[1] > 0 and u_idx < len(unassigned) and len(assignments) < limit:
                assignments.append((unassigned[u_idx], slot_entry[0]))
                slot_entry[1] -= 1
                u_idx += 1

        if not assignments:
            raise ValueError("ARMY_FILL_NO_ELIGIBLE_SLOTS_OR_UNASSIGNED_UNITS")

        all_steps = []
        stop_code = None
        rejection = None
        chunks_executed = 0
        consumed = 0
        for i in range(0, len(assignments), 16):
            pair_chunk = assignments[i:i + 16]
            cur_snap = session.state["snapshot"]
            batch = [
                self._normalize_decision(
                    {
                        "operation": "military.army_assign",
                        "parameter": 0,
                        "secondary": army_idx,
                        "unit": uid,
                        "reason": f"{reason}:army_{army_idx}"[:2000],
                    },
                    cur_snap,
                )
                for uid, army_idx in pair_chunk
            ]
            cur_turn = session.record["actions"] + 1
            payload = {"turn": cur_turn, "decision": batch[0]} if len(batch) == 1 else {"turn": cur_turn, "batch": batch}
            stop_code, chunk_steps, rejection = self._step_payload_once(session, payload)
            all_steps.extend(chunk_steps)
            chunks_executed += 1
            if rejection is not None:
                consumed += len(chunk_steps)
                break
            consumed += len(pair_chunk)
            if stop_code is not None:
                break
        skipped = max(0, len(assignments) - consumed)
        return all_steps, stop_code, rejection, chunks_executed, skipped

    def _step_payload_once(self, session, payload):
        steps_before = len(session.record["steps"])
        self.last_resynced_on_error = False
        self.last_stale_context = None
        self.last_native_failure = None
        try:
            with redirect_stdout(sys.stderr):
                stop_code = session.step(payload)
            self._apply_guard_mode(session)
        except Exception as exc:
            is_stale = str(exc) == "OBSERVATION_STALE_NO_RESEND"
            if is_stale:
                self.last_stale_context = copy.deepcopy(getattr(session, "last_stale_context", None))
            nf = getattr(session, "last_native_failure", None)
            if isinstance(nf, dict):
                self.last_native_failure = copy.deepcopy(nf)
            elif str(exc).startswith("NATIVE_ACTION_NOT_CONFIRMED:"):
                dec_fallback = None
                if isinstance(payload, dict):
                    if isinstance(payload.get("decision"), dict):
                        dec_fallback = payload["decision"]
                    elif isinstance(payload.get("batch"), list) and payload["batch"]:
                        idx_done = max(0, len(session.record["steps"]) - steps_before - 1)
                        idx_pick = min(idx_done, len(payload["batch"]) - 1)
                        dec_fallback = payload["batch"][idx_pick]
                if isinstance(dec_fallback, dict):
                    self.last_native_failure = {
                        "operation": dec_fallback.get("operation"),
                        "parameter": dec_fallback.get("parameter", 0),
                        "secondary": dec_fallback.get("secondary", 0),
                        **({"unit": dec_fallback.get("unit")} if dec_fallback.get("unit") else {}),
                        "code": str(exc).split(":", 1)[1],
                    }
            if (is_stale or len(session.record["steps"]) > steps_before) and hasattr(session, "refresh_full"):
                try:
                    with redirect_stdout(sys.stderr):
                        session.refresh_full()
                    self._apply_guard_mode(session)
                    self._refresh_map_if_available(session)
                    self._refresh_localization(session)
                    self.last_resynced_on_error = True
                except Exception as exc:
                    self._record_diag("step.error_resync", exc)
            raise
        new_steps = session.record["steps"][steps_before:]
        moved_world = any(
            (s.get("decision") or {}).get("operation") in ("time.wait", "time.advance", "diplomacy.declare_war", "diplomacy.call_ally", "peace.done")
            and s.get("status") not in ("locally_rejected", "failed_no_resend")
            for s in new_steps
        )
        interr = (getattr(session, "state", None) or {}).get("interruption")
        terr_lost_prov = interr.get("territory_lost_province") if isinstance(interr, dict) else None
        terr_interr = isinstance(interr, dict) and (interr.get("territory_lost") or terr_lost_prov or (interr.get("reason_mask", 0) & 64))
        self._refresh_map_if_available(session, force=bool(terr_interr), after_world_step=moved_world)
        self._refresh_localization(session)
        if isinstance(terr_lost_prov, int) and terr_lost_prov > 0 and isinstance(getattr(session, "state", None), dict):
            self._track_territory(session.state, forced_lost_province=terr_lost_prov)
        self.last_stop_code = stop_code
        try:
            import campaign_guards as cg
            done_steps = [
                s for s in new_steps
                if s.get("status") not in ("locally_rejected", "failed_no_resend")
            ]
            done_ops = {
                (s.get("decision") or {}).get("operation") for s in done_steps
            }
            if "diplomacy.call_ally" in done_ops and isinstance(getattr(session, "state", None), dict):
                plan_ca = strategic_planner.ensure_strategic_plan(session.state)
                called_list = plan_ca.setdefault("called_allies", [])
                cur_raw_ca = int((((session.state.get("snapshot") or {}).get("state") or {}).get("date") or {}).get("raw") or 0)
                for st_ca in done_steps:
                    d_ca = st_ca.get("decision") or {}
                    if d_ca.get("operation") == "diplomacy.call_ally":
                        entry = {"ally_country_id": d_ca.get("parameter"), "enemy_country_id": d_ca.get("secondary"), "raw": cur_raw_ca}
                        called_list = [x for x in called_list if not (isinstance(x, dict) and x.get("ally_country_id") == entry["ally_country_id"] and x.get("enemy_country_id") == entry["enemy_country_id"])]
                        called_list.append(entry)
                plan_ca["called_allies"] = called_list[-32:]
            if done_ops & cg.FRONTLINE_REVIEW_OPS:
                self._clear_territory_review(session, sorted(done_ops & cg.FRONTLINE_REVIEW_OPS)[0])
        except Exception as exc:
            self._record_diag("step.post_bookkeeping", exc)
        rejection = None
        if new_steps and new_steps[-1].get("status") == "locally_rejected":
            local_rejs = session.record.get("local_rejections") or []
            rejection = copy.deepcopy(local_rejs[-1]) if local_rejs else {
                "reason": new_steps[-1].get("reason"),
                "decision": new_steps[-1].get("decision"),
            }
        return stop_code, new_steps, rejection

    def _execute_pull_reserve(self, session, param, unit_id, reason):
        """Pull a division out of frontline combat pressure: cancel move, then assign reserve army or rear redeploy."""
        st = session.state or {}
        mil = st.get("military") or {}
        unit = next((u for u in (mil.get("units") or []) if isinstance(u, dict) and u.get("id") == unit_id), None)
        if not unit:
            raise ValueError("RESERVE_UNIT_NOT_FOUND")
        if int((unit.get("combat") or {}).get("memberships") or 0) > 0:
            raise ValueError("ARMY_ASSIGN_UNIT_IN_COMBAT")
        all_steps, chunks = [], 0
        if int(unit.get("destination") or 0) != 0:
            c_steps, stop_code, rejection, c_chunks = self._run_unit_op_batches(
                session, "military.cancel", [(unit_id, 0, 0)], f"{reason}:cancel_before_reserve"
            )
            all_steps.extend(c_steps)
            chunks += c_chunks
            if rejection is not None or stop_code is not None:
                return all_steps, stop_code, rejection, chunks
        if param > 0:
            a_steps, stop_code, rejection, a_chunks = self._run_unit_op_batches(
                session, "military.army_assign", [(unit_id, 0, param)], f"{reason}:assign_reserve_army"
            )
            all_steps.extend(a_steps)
            chunks += a_chunks
            return all_steps, stop_code, rejection, chunks
        # Pick an adjacent safe rear own province (no foreign controller neighbors) or any safe own province in map.
        st = session.state or {}
        cur_u = next((u for u in ((st.get("military") or {}).get("units") or []) if isinstance(u, dict) and u.get("id") == unit_id), unit)
        cur_p = cur_u.get("province")
        own_id = ((st.get("snapshot") or {}).get("state") or {}).get("player_country", {}).get("id")
        provs = ((st.get("map") or {}).get("provinces") or []) if isinstance(st.get("map"), dict) else []
        by_id = {p.get("id"): p for p in provs if isinstance(p, dict) and isinstance(p.get("id"), int)}
        rear_target = None
        if cur_p in by_id and own_id:
            for e in (by_id[cur_p].get("e") or []):
                nid = int(e[0]) if isinstance(e, (list, tuple)) and e else None
                nrow = by_id.get(nid)
                if nrow and nrow.get("c") == own_id:
                    adj_foreign = any(by_id.get(int(ee[0]), {}).get("c") not in (None, own_id) for ee in (nrow.get("e") or []) if ee)
                    if not adj_foreign:
                        rear_target = nid
                        break
        if rear_target is None and own_id:
            for p in provs:
                if isinstance(p, dict) and p.get("c") == own_id and p.get("id") != cur_p:
                    if not any(by_id.get(int(ee[0]), {}).get("c") not in (None, own_id) for ee in (p.get("e") or []) if ee):
                        rear_target = p.get("id")
                        break
        if rear_target is None:
            cand_edges = [
                e.get("target") for e in ((st.get("military") or {}).get("movement_options") or [])
                if isinstance(e, dict) and e.get("unit") == unit_id and e.get("legal_redeploy") is True and e.get("target") != cur_p
            ]
            rear_target = cand_edges[0] if cand_edges else None
        if rear_target is not None:
            r_steps, stop_code, rejection, r_chunks = self._run_unit_op_batches(
                session, "military.redeploy", [(unit_id, 0, int(rear_target))], f"{reason}:redeploy_rear"
            )
            all_steps.extend(r_steps)
            chunks += r_chunks
        plan = strategic_planner.ensure_strategic_plan(session.state)
        res_list = plan.setdefault("reserve_units", [])
        if unit_id not in res_list:
            res_list.append(unit_id)
        return all_steps, stop_code if all_steps else None, rejection if all_steps else None, max(1, chunks)

    def execute_action(self, operation, parameter=0, secondary=0, **extra):
        """Execute one validated semantic action through `act_single` (used by `mcp_macros`)."""
        payload = {"operation": operation, "parameter": parameter, "secondary": secondary}
        payload.update(extra)
        return self.act_single(payload)

    def manage_memory(self, **kwargs):
        """Read, search, or update bounded two-layer CampaignMemory without spending actions."""
        session = self._require_session()
        action = str(kwargs.get("action") or "read").strip().lower()
        date_iso, _ = campaign_memory._extract_state_date(session.state)
        if action == "read":
            limit = kwargs.get("limit")
            chron = self.memory.chronicle
            if limit is not None:
                chron = chron[-max(1, int(limit)):]
            return {
                "action": "read",
                "chronicle": chron,
                "notes": self.memory.list_notes(
                    include_resolved=bool(kwargs.get("include_resolved", False)),
                    category=kwargs.get("category"),
                    current_date=date_iso,
                ),
                "summary": self.memory.summary(current_date=date_iso),
            }
        if action == "add_note":
            note = self.memory.add_note(
                kwargs.get("text"),
                category=kwargs.get("category", "general"),
                target_id=kwargs.get("target_id"),
                expires_date=kwargs.get("expires_date"),
                date=date_iso,
            )
            self.memory.save()
            return {
                "action": "add_note",
                "note": note,
                "summary": self.memory.summary(current_date=date_iso),
            }
        if action == "resolve_note":
            note = self.memory.resolve_note(
                kwargs.get("note_id"),
                resolution=kwargs.get("resolution"),
                date=date_iso,
            )
            self.memory.save()
            return {
                "action": "resolve_note",
                "note": note,
                "summary": self.memory.summary(current_date=date_iso),
            }
        if action == "search":
            hits = self.memory.search(
                kwargs.get("query", ""),
                limit=int(kwargs.get("limit", 15)),
            )
            return {"action": "search", **hits}
        raise ValueError(f"UNKNOWN_MEMORY_ACTION:{action}")

    def _build_wartime_tactical_brief(self, state):
        return mcp_fast_batch.build_wartime_tactical_brief(self, state)

    def execute_fast_ops(self, op_specs):
        return mcp_fast_batch.execute_fast_ops(self, op_specs)

    def execute_leader_assign_fast(self, army_indices, used_leaders, pick_fn):
        return mcp_fast_batch.execute_leader_assign_fast(self, army_indices, used_leaders, pick_fn)

    def execute_frontline_create_fast(self, army_indices, target_cid, target_tag, covered_sections, pick_fn, section_key_fn):
        return mcp_fast_batch.execute_frontline_create_fast(
            self, army_indices, target_cid, target_tag, covered_sections, pick_fn, section_key_fn
        )

    def execute_tactical_strike_fast(self, order_specs):
        return mcp_fast_batch.execute_tactical_strike_fast(self, order_specs)

    def run_macro_tool(self, *, macro, params=None, dry_run=False):
        """Execute or dry-run one deterministic non-cheating macro workflow."""
        session = self._require_session()
        res = mcp_macros.run_macro(self, macro, params=params, dry_run=bool(dry_run))
        if not dry_run and isinstance(res, dict) and res.get("ok") is True and self.memory is not None:
            date_iso, date_raw = campaign_memory._extract_state_date(session.state)
            steps = res.get("executed_steps") or []
            self.memory.record_event(
                "macro_executed",
                res.get("summary") or f"Executed macro {macro} ({len(steps)} step(s)).",
                date=date_iso,
                date_raw=date_raw,
                details={"macro": macro, "step_count": len(steps)},
            )
            self.memory.save()
        if isinstance(res, dict) and self.loop_detector is not None:
            lw = self.loop_detector.analyze()
            if lw is not None:
                res["loop_warning"] = lw
        return res

    def read_resource(self, uri):
        """Render one of the 8 exposed MCP resources as `(text, mime_type)`."""
        spec = _RESOURCE_BY_URI.get(uri)
        if spec is None:
            raise ValueError(f"UNKNOWN_RESOURCE_URI:{uri}")
        session = self._require_session()
        mime = spec["mimeType"]
        if uri == "hoi4://digest/slim":
            digest = self._build_digest(session, full_refresh=False, detail="slim")
            return json.dumps(digest, ensure_ascii=False, separators=(",", ":")), mime
        if uri == "hoi4://digest/delta":
            digest = self._build_digest(session, full_refresh=False, detail="delta")
            return json.dumps(digest, ensure_ascii=False, separators=(",", ":")), mime
        if uri == "hoi4://plan/current":
            plan_data = self.manage_plan(action="get")
            return json.dumps(plan_data, ensure_ascii=False, separators=(",", ":")), mime
        if uri == "hoi4://briefing/latest":
            bstate = ((session.state.get("strategic_plan") or {}).get("briefing") or {})
            md_path = bstate.get("md_path")
            if md_path and Path(md_path).is_file():
                return Path(md_path).read_text(encoding="utf-8"), mime
            brief = briefing.build_briefing(session.state)
            return briefing.render_markdown(brief), mime
        if uri == "hoi4://memory/chronicle":
            date_iso, _ = campaign_memory._extract_state_date(session.state)
            return self.memory.render_markdown(current_date=date_iso), mime
        if uri == "hoi4://map/theater":
            tmap = extract_domain_detail(
                session.state,
                "military",
                filter_id="theater_map",
                compact=True,
                game_root=self._resolve_map_game_root(),
            )
            md = tmap.get("markdown") if isinstance(tmap, dict) else None
            return md or theater_map.render_theater_map_markdown(tmap), mime
        if uri == "hoi4://world/opening":
            world_dir = self.briefing_dir.parent if self.briefing_dir is not None else Path(getattr(session, "output", "."))
            md_file = world_dir / "world_opening.md"
            if md_file.is_file():
                return md_file.read_text(encoding="utf-8"), mime
            summary = world_intel.build_opening_world_intel(session.state)
            if summary.get("available"):
                world_intel.write_opening_world_files(session.state, world_dir)
                if md_file.is_file():
                    return md_file.read_text(encoding="utf-8"), mime
            reason = summary.get("reason", "UNAVAILABLE") if isinstance(summary, dict) else "UNAVAILABLE"
            return f"# Opening & Runtime World Intel\n\nUnavailable: `{reason}`\n", mime
        if uri == "hoi4://calc/overview":
            return hoi4_calculators.render_overview_markdown(
                session.state,
                game_root=self._resolve_map_game_root(),
            ), mime
        raise ValueError(f"UNKNOWN_RESOURCE_URI:{uri}")

    @staticmethod
    def _quote_context_matches(ctx, snap):
        if not isinstance(ctx, dict) or not isinstance(snap, dict):
            return False
        if ctx.get("action_revision") != snap.get("action_revision"):
            return False
        if ctx.get("session") != snap.get("session"):
            return False
        cw, sw = ctx.get("world"), snap.get("world")
        if isinstance(cw, dict) and isinstance(sw, dict):
            return cw.get("incarnation") == sw.get("incarnation")
        if isinstance(cw, int) and isinstance(sw, dict):
            return cw == sw.get("incarnation")
        return cw == sw

    def _quote_missing_or_stale(self, state, op, param, unit):
        spec = _AUTO_QUOTE_SPECS.get(op)
        if not spec or not isinstance(state, dict):
            return False
        snap = state.get("snapshot") or {}
        qobj = state.get(spec["state_key"])
        if not isinstance(qobj, dict):
            return True
        if not self._quote_context_matches(qobj.get("context"), snap):
            return True
        if op in ("decisions.select", "diplomacy.justify_state", "diplomacy.declare_war", "military.move", "military.attack") and qobj.get("available") is not True:
            return True
        if op in ("air.assign_region", "navy.add_fleet_region", "diplomacy.justify_state", "diplomacy.declare_war", "military.move", "military.attack") and qobj.get("complete") is not True:
            return True
        expected_target = unit if spec["target_mode"] == "unit" else param
        if qobj.get(spec["target_field"]) != expected_target:
            return True
        if op in ("military.frontline_create", "military.offensive_create", "military.offensive_create_selected"):
            if qobj.get("available") is False:
                return True
            targets = ((state.get("military") or {}).get("armies") or {}).get("targets") or []
            target = next((t for t in targets if isinstance(t, dict) and t.get("index") == param), None)
            if target is not None and qobj.get("army_id") != target.get("id"):
                return True
        return False

    def _build_quote_decision(self, op, param, unit, snap):
        spec = _AUTO_QUOTE_SPECS[op]
        q_raw = {
            "operation": spec["quote_op"],
            "parameter": 0 if spec["target_mode"] == "unit" else param,
            "secondary": 0,
            "reason": f"auto_quote:{spec['quote_op']}",
        }
        if spec["target_mode"] == "unit" and unit is not None:
            q_raw["unit"] = unit
        return self._normalize_decision(q_raw, snap)

    def _try_auto_prefetch_quote(self, session, op, param, unit, turn):
        """Safely execute a read-only prerequisite quote op if missing/stale and itself valid."""
        if op not in _AUTO_QUOTE_SPECS or not hasattr(session, "step"):
            return None, []
        if not self._quote_missing_or_stale(session.state, op, param, unit):
            return None, []
        snap = session.state["snapshot"]
        try:
            q_dec = self._build_quote_decision(op, param, unit, snap)
            episode.validate_decision(session.state, q_dec)
        except Exception:
            return None, []
        try:
            q_stop, q_steps, q_rej = self._step_payload_once(session, {"turn": turn, "decision": q_dec})
        except Exception as exc:
            if str(exc) == "OBSERVATION_STALE_NO_RESEND":
                raise
            return None, []
        if q_stop is None and q_rej is None and q_steps and q_steps[-1].get("status") not in ("locally_rejected", "failed_no_resend"):
            return q_dec["operation"], list(q_steps)
        return None, []

    def _dry_run_decisions(self, session, raw_decisions, *, is_batch=False):
        """Run zero-cost pre-flight semantic resolution, validation, and staff_notes preview without mutation."""
        snap = session.state["snapshot"]
        world_id = snap["world"]["incarnation"]
        rev_id = snap["action_revision"]
        game_root = self._resolve_map_game_root()
        normalized_decisions = []
        resolved_aliases = []
        checks = []
        staff_notes = []
        seen_notes = set()
        prior_quotes = []

        def _add_note(item):
            if not isinstance(item, dict):
                return
            key = (item.get("code"), item.get("calculator"), item.get("headline"), item.get("operation"))
            if key not in seen_notes:
                seen_notes.add(key)
                staff_notes.append(item)

        def _has_prior_quote(op_name, target_param, target_unit):
            req_q = _BATCH_QUOTE_DEPS.get(op_name)
            if not req_q:
                return False
            for p_op, p_param, p_unit in prior_quotes:
                if p_op != req_q:
                    continue
                if op_name in ("air.assign_region", "navy.add_fleet_region", "military.move", "military.attack"):
                    if p_unit == target_unit:
                        return True
                elif p_param == target_param:
                    return True
            return False

        for idx, raw in enumerate(raw_decisions):
            raw_copy = self._coerce_raw_decision(raw) if isinstance(raw, dict) else raw
            if isinstance(raw_copy, dict):
                raw_copy.pop("return_mode", None)
                raw_copy.pop("dry_run", None)
                raw_copy.pop("auto_quote", None)
            op_hint = raw_copy.get("operation") if isinstance(raw_copy, dict) else None
            try:
                dec, aliases = self._normalize_decision_with_aliases(raw_copy, snap)
            except Exception as exc:
                if (
                    is_batch
                    and idx > 0
                    and op_hint == "diplomacy.justify_state"
                    and isinstance(raw_copy, dict)
                    and isinstance(raw_copy.get("secondary"), str)
                ):
                    try:
                        cid_dec, _ = self._normalize_decision_with_aliases(
                            {"operation": "diplomacy.justification_options", "parameter": raw_copy.get("parameter")},
                            snap,
                        )
                        if _has_prior_quote("diplomacy.justify_state", cid_dec["parameter"], None):
                            normalized_decisions.append({
                                "operation": op_hint,
                                "parameter": cid_dec["parameter"],
                                "secondary": raw_copy.get("secondary"),
                                "world": world_id,
                                "action_revision": rev_id,
                            })
                            checks.append({
                                "index": idx,
                                "operation": op_hint,
                                "status": "depends_on_prior_step",
                                "depends_on": "diplomacy.justification_options",
                                "reason": str(exc),
                            })
                            continue
                    except Exception as inner_exc:
                        self._record_diag("dry_run.justify_fallback", inner_exc)
                reason_str = str(exc)
                try:
                    fb = decision_feedback.build_rejection_feedback(session.state, raw_copy if isinstance(raw_copy, dict) else None, reason_str)
                except Exception:
                    fb = None
                chk = {"index": idx, "operation": op_hint, "status": "rejected", "reason": reason_str}
                if fb:
                    chk["feedback"] = fb
                checks.append(chk)
                continue

            normalized_decisions.append(dec)
            for a in aliases:
                item = dict(a)
                if is_batch:
                    item["index"] = idx
                    item["operation"] = dec["operation"]
                resolved_aliases.append(item)

            if dec["operation"] in _BATCH_QUOTE_DEPS.values():
                prior_quotes.append((dec["operation"], dec["parameter"], dec.get("unit")))

            if dec["operation"] in ("military.army_fill", "military.pull_reserve"):
                checks.append({"index": idx, "operation": dec["operation"], "status": "ok"})
            else:
                val_dec = dict(dec)
                if not is_batch and val_dec["operation"] == "time.wait" and val_dec["parameter"] > 720:
                    val_dec["parameter"] = 720
                try:
                    episode.validate_decision(session.state, val_dec)
                    if recoverable.RecoverablePlayerSession._cancel_illegal_unit(session.state, val_dec) is not None:
                        raise ValueError("CANCEL_NOT_CURRENTLY_LEGAL")
                    checks.append({"index": idx, "operation": dec["operation"], "status": "ok"})
                except Exception as exc:
                    reason_str = str(exc)
                    if (
                        is_batch
                        and idx > 0
                        and reason_str in _QUOTE_DEPENDENT_ERRORS
                        and _has_prior_quote(dec["operation"], dec["parameter"], dec.get("unit"))
                    ):
                        checks.append({
                            "index": idx,
                            "operation": dec["operation"],
                            "status": "depends_on_prior_step",
                            "depends_on": _BATCH_QUOTE_DEPS[dec["operation"]],
                            "reason": reason_str,
                        })
                    else:
                        try:
                            fb = decision_feedback.build_rejection_feedback(session.state, dec, reason_str)
                        except Exception:
                            fb = None
                        chk = {"index": idx, "operation": dec["operation"], "status": "rejected", "reason": reason_str}
                        if fb:
                            chk["feedback"] = fb
                        checks.append(chk)
                        continue

            for note in self._collect_decision_staff_notes(session.state, dec, game_root=game_root):
                _add_note(note)
            if dec["operation"] in ("time.wait", "time.advance"):
                try:
                    for wn in episode.collect_advisory_pre_wait_notes(session.state)[:4]:
                        _add_note(wn)
                except Exception as exc:
                    self._record_diag("dry_run.pre_wait_notes", exc)

        has_rejected = any(c.get("status") == "rejected" for c in checks)
        out = {
            "status": "dry_run_rejected" if has_rejected else "dry_run_ok",
            "dry_run": True,
            "world": world_id,
            "action_revision": rev_id,
            "normalized_decisions": normalized_decisions,
            "checks": checks,
        }
        if resolved_aliases:
            out["resolved_aliases"] = resolved_aliases
        if staff_notes:
            out["staff_notes"] = staff_notes
        return out

    @staticmethod
    def _is_pure_flavor_event(ev):
        return mcp_wait_loop.is_pure_flavor_event(ev)

    @staticmethod
    def _is_auto_dismissible_popup(popup):
        return mcp_wait_loop.is_auto_dismissible_popup(popup)

    def _try_auto_resolve_wait_interruptions(self, session, *, allow_flavor=True):
        return mcp_wait_loop.try_auto_resolve_wait_interruptions(self, session, allow_flavor=allow_flavor)

    def _execute_wait_chunks(self, session, raw, total_hours, *, auto_resolve_flavor=True):
        return mcp_wait_loop.execute_wait_chunks(
            self, session, raw, total_hours, auto_resolve_flavor=auto_resolve_flavor
        )

    def act_single(self, args, *, return_mode=None, dry_run=None, auto_quote=None):
        session = self._require_session()
        if not isinstance(args, dict):
            raise ValueError("DECISION_OBJECT_REQUIRED")
        raw = dict(args)
        mode = return_mode or raw.pop("return_mode", "compact")
        is_dry_run = bool(raw.pop("dry_run", False) if dry_run is None else dry_run)
        aq_raw = raw.pop("auto_quote", True)
        use_auto_quote = bool(aq_raw if auto_quote is None else auto_quote)
        ar_raw = raw.pop("auto_resolve_flavor_events", True)
        use_auto_flavor = bool(ar_raw)
        if "operation" not in raw and "op" not in raw and isinstance(raw.get("decision"), dict):
            raw = dict(raw["decision"])
        raw = self._coerce_raw_decision(raw)
        if is_dry_run:
            return self._dry_run_decisions(session, [raw], is_batch=False)

        prev_state = copy.deepcopy(session.state)
        self._last_wait_meta = {}
        snap = session.state["snapshot"]
        turn = session.record["actions"] + 1
        auto_prefetched_quote = None
        prefetched_steps = []
        pre_main_state = prev_state
        try:
            self._precheck_raw_decision(raw)
            if (
                use_auto_quote
                and raw.get("operation") in ("diplomacy.justify_state", "military.army_leader_assign")
                and isinstance(raw.get("secondary"), str)
            ):
                try:
                    pre_op = raw.get("operation")
                    pre_qop = _AUTO_QUOTE_SPECS[pre_op]["quote_op"]
                    cid_dec, _ = self._normalize_decision_with_aliases(
                        {"operation": pre_qop, "parameter": raw.get("parameter")},
                        snap,
                    )
                    q_op, q_steps = self._try_auto_prefetch_quote(
                        session, pre_op, cid_dec["parameter"], None, turn
                    )
                    if q_op:
                        auto_prefetched_quote = q_op
                        prefetched_steps = q_steps
                        pre_main_state = copy.deepcopy(session.state)
                        snap = session.state["snapshot"]
                        turn = session.record["actions"] + 1
                except Exception as exc:
                    if str(exc) == "OBSERVATION_STALE_NO_RESEND":
                        raise

            if use_auto_quote and auto_prefetched_quote is None:
                raw_op = raw.get("operation")
                if raw_op in ("occupation.set_law", "occupation.set_garrison_template") and self._cached_query_missing_or_stale(session.state, "occupation"):
                    occ = self._refresh_occupation_if_available(session, force=True)
                    if isinstance(occ, dict) and occ.get("available") is True:
                        auto_prefetched_quote = "occupation.observe"
                elif raw_op in ("mio.unlock_trait", "mio.set_policy") and self._cached_query_missing_or_stale(session.state, "mio"):
                    mio_d = self._refresh_mio_if_available(session, force=True)
                    if isinstance(mio_d, dict) and mio_d.get("available") is True:
                        auto_prefetched_quote = "mio.observe"
                elif raw_op in (
                    "intelligence.create_agency", "intelligence.upgrade_agency",
                    "intelligence.recruit_operative", "intelligence.assign_operative_mission", "intelligence.start_operation",
                    "intelligence.set_decryption", "intelligence.activate_decryption", "intelligence.become_spymaster",
                ) and self._cached_query_missing_or_stale(session.state, "intelligence"):
                    itl = self._refresh_intelligence_if_available(session, force=True)
                    if isinstance(itl, dict) and itl.get("available") is True:
                        auto_prefetched_quote = "intelligence.observe"

            decision, aliases_used = self._normalize_decision_with_aliases(raw, snap)
            if use_auto_quote and auto_prefetched_quote is None and decision["operation"] == "market.purchase":
                if self._market_missing_or_stale(session.state):
                    mkt = self._refresh_market_if_available(session, force=True)
                    if isinstance(mkt, dict) and mkt.get("available") is True:
                        auto_prefetched_quote = "market.observe"
            if use_auto_quote and auto_prefetched_quote is None and decision["operation"] == "equipment.create_variant":
                if self._designer_missing_or_stale(session.state):
                    des = self._refresh_designer_if_available(session, force=True)
                    if isinstance(des, dict) and des.get("available") is True:
                        auto_prefetched_quote = "equipment.designer_observe"
            if use_auto_quote and auto_prefetched_quote is None and decision["operation"] in _AUTO_QUOTE_SPECS:
                q_op, q_steps = self._try_auto_prefetch_quote(
                    session, decision["operation"], decision["parameter"], decision.get("unit"), turn
                )
                if q_op:
                    auto_prefetched_quote = q_op
                    prefetched_steps = q_steps
                    pre_main_state = copy.deepcopy(session.state)
                    cur_snap = session.state["snapshot"]
                    turn = session.record["actions"] + 1
                    decision["world"] = cur_snap["world"]["incarnation"]
                    decision["action_revision"] = cur_snap["action_revision"]

            if decision["operation"] == "military.army_fill":
                new_steps, stop_code, rejection, chunks_executed, skipped = self._execute_army_fill_steps(
                    session,
                    decision["parameter"],
                    decision["secondary"],
                    decision["reason"],
                )
                return self._format_action_result(
                    session,
                    prev_state,
                    new_steps,
                    stop_code,
                    rejection,
                    turn,
                    return_mode=mode,
                    chunks_executed=chunks_executed,
                    skipped_remaining=skipped,
                    resolved_aliases=aliases_used,
                )
            if decision["operation"] == "military.pull_reserve":
                new_steps, stop_code, rejection, chunks_executed = self._execute_pull_reserve(
                    session,
                    decision["parameter"],
                    decision.get("unit"),
                    decision["reason"],
                )
                return self._format_action_result(
                    session,
                    prev_state,
                    new_steps,
                    stop_code,
                    rejection,
                    turn,
                    return_mode=mode,
                    chunks_executed=chunks_executed,
                    resolved_aliases=aliases_used,
                )
            if decision["operation"] == "time.wait" or (
                decision["operation"] == "time.advance" and getattr(session, "_land_routes", None)
            ):
                all_steps, chunks, stop_code, rejection = self._execute_wait_chunks(
                    session, raw, decision["parameter"], auto_resolve_flavor=use_auto_flavor
                )
                return self._format_action_result(
                    session,
                    prev_state,
                    all_steps,
                    stop_code,
                    rejection,
                    turn,
                    return_mode=mode,
                    chunks_executed=chunks,
                    resolved_aliases=aliases_used,
                )
            self._prepare_wait_decision(session, decision, raw)
            stop_code, new_steps, rejection = self._step_payload_once(session, {"turn": turn, "decision": decision})
            if (
                rejection is None
                and stop_code is None
                and decision["operation"] == "military.plan_enable"
                and new_steps
                and new_steps[-1].get("status") not in ("locally_rejected", "failed_no_resend")
            ):
                extra_steps, cascade_warnings = self._cascade_plan_enable_children(
                    session,
                    decision["parameter"],
                    decision["secondary"],
                    decision["reason"],
                )
                new_steps = list(new_steps) + extra_steps
                if cascade_warnings:
                    self._last_wait_meta["cascade_warnings"] = cascade_warnings
            combined_steps = list(prefetched_steps) + list(new_steps)
            return self._format_action_result(
                session,
                prev_state,
                combined_steps,
                stop_code,
                rejection,
                turn,
                return_mode=mode,
                chunks_executed=1 + (1 if prefetched_steps else 0),
                resolved_aliases=aliases_used,
                auto_prefetched_quote=auto_prefetched_quote,
                note_state=pre_main_state,
            )
        except Exception as exc:
            self._record_exception_attempt(session, raw, exc)
            raise

    def _resolve_batch_deploy_indices(self, raw_copy, deploy_entry, session, orig_remaining, completed_deploys):
        """Adjust military.deploy (group, line) indices when prior batch steps removed/shifted queue groups."""
        if not deploy_entry:
            return
        cur_q = (((getattr(session, "state", None) or {}).get("military") or {}).get("training") or {}).get("queue") or []
        gid = deploy_entry.get("grp_id")
        lid = deploy_entry.get("line_id")
        if gid and lid:
            for g in cur_q:
                if isinstance(g, dict) and g.get("id") == gid:
                    for ln in (g.get("lines") or []):
                        if isinstance(ln, dict) and ln.get("id") == lid:
                            raw_copy["parameter"] = int(g["index"])
                            raw_copy["secondary"] = int(ln["index"])
                            return
        orig_p = deploy_entry["orig_p"]
        orig_s = deploy_entry["orig_s"]
        if gid:
            for g in cur_q:
                if isinstance(g, dict) and g.get("id") == gid:
                    same_before = sum(1 for dp, ds in completed_deploys if dp == orig_p and ds < orig_s)
                    raw_copy["parameter"] = int(g["index"])
                    raw_copy["secondary"] = max(0, orig_s - same_before)
                    return
        emptied_before = sum(1 for k, cnt in orig_remaining.items() if k < orig_p and cnt <= 0)
        same_before = sum(1 for dp, ds in completed_deploys if dp == orig_p and ds < orig_s)
        raw_copy["parameter"] = max(0, orig_p - emptied_before)
        raw_copy["secondary"] = max(0, orig_s - same_before)

    def act_batch(self, decisions, *, return_mode="compact", dry_run=False, auto_quote=True, auto_resolve_flavor_events=True):
        session = self._require_session()
        if not isinstance(decisions, list) or not (1 <= len(decisions) <= 16):
            raise ValueError("BATCH_MUST_HAVE_1_TO_16_DECISIONS")
        decisions = [self._coerce_raw_decision(d) for d in decisions]
        for d in decisions:
            self._precheck_raw_decision(d)
        if len(decisions) > 1 and any(d.get("operation") == "campaign.load" for d in decisions):
            raise ValueError("CAMPAIGN_LOAD_CANNOT_BATCH")
        if dry_run:
            return self._dry_run_decisions(session, decisions, is_batch=True)

        use_auto_quote = bool(auto_quote)
        prev_state = copy.deepcopy(session.state)
        self._last_wait_meta = {}
        self.last_native_failure = None
        initial_snap = session.state["snapshot"]
        initial_world = initial_snap["world"]["incarnation"]
        initial_rev = initial_snap["action_revision"]
        start_turn = session.record["actions"] + 1
        deduped_decisions, coalesced_popups = _dedupe_popup_decisions(decisions)
        deduped_decisions, coalesced_training = _coalesce_training_decisions(deduped_decisions)
        if coalesced_training > 0:
            self._last_wait_meta["coalesced_training"] = coalesced_training
        dec_index_by_id = {id(d): i for i, d in enumerate(deduped_decisions)}

        init_q = (((session.state or {}).get("military") or {}).get("training") or {}).get("queue") or []
        orig_remaining = {
            g.get("index"): len(g.get("lines") or [])
            for g in init_q
            if isinstance(g, dict) and isinstance(g.get("index"), int)
        }
        deploy_meta = {}
        for d in deduped_decisions:
            if d.get("operation") == "military.deploy":
                p = int(d.get("parameter", 0))
                s = int(d.get("secondary", 0))
                grp = next((g for g in init_q if isinstance(g, dict) and g.get("index") == p), None)
                ln = next((l for l in (grp.get("lines") or []) if isinstance(l, dict) and l.get("index") == s), None) if grp else None
                deploy_meta[id(d)] = {
                    "orig_p": p,
                    "orig_s": s,
                    "grp_id": grp.get("id") if isinstance(grp, dict) else None,
                    "line_id": ln.get("id") if isinstance(ln, dict) else None,
                }
        completed_deploys = []

        chunks = _partition_mcp_chunks(deduped_decisions)

        all_steps = []
        all_resolved_aliases = []
        auto_prefetched_quotes = []
        captured_decision_details = []
        stop_code = None
        rejection = None
        chunks_executed = 0
        consumed_decisions = 0
        current_failing_raw = deduped_decisions[0] if deduped_decisions else None

        def _collect_chunk_decision_details(c_steps):
            for st in (c_steps or ()):
                if not isinstance(st, dict) or st.get("status") in ("locally_rejected", "failed_no_resend"):
                    continue
                op_name = st.get("operation") or (st.get("decision") or {}).get("operation")
                if op_name == "decisions.describe":
                    dd = (session.state or {}).get("decision_details")
                    if not isinstance(dd, dict):
                        rec = st.get("receipt") if isinstance(st.get("receipt"), dict) else {}
                        dd = rec.get("decisions")
                    if isinstance(dd, dict):
                        enriched = enrich_cached_option_payload("decision_details", dd, session.state)
                        captured_decision_details.append(copy.deepcopy(enriched))

        try:
            for idx, raw_chunk in enumerate(chunks):
                current_failing_raw = raw_chunk[0] if raw_chunk else current_failing_raw
                cur_snap = session.state["snapshot"]
                if idx > 0 and cur_snap["world"]["incarnation"] != initial_world:
                    break
                if len(raw_chunk) == 1 and raw_chunk[0].get("operation") == "military.army_fill":
                    f_raw = raw_chunk[0]
                    current_failing_raw = f_raw
                    f_dec, f_aliases = self._normalize_decision_with_aliases(dict(f_raw), cur_snap)
                    for a in f_aliases:
                        all_resolved_aliases.append({**a, "index": dec_index_by_id.get(id(f_raw), 0), "operation": f_dec["operation"]})
                    f_steps, stop_code, rejection, f_chunks, _ = self._execute_army_fill_steps(
                        session, f_dec["parameter"], f_dec["secondary"], f_dec["reason"]
                    )
                    all_steps.extend(f_steps)
                    chunks_executed += max(1, f_chunks)
                    if rejection is not None:
                        consumed_decisions += (1 if f_steps else 0)
                        break
                    consumed_decisions += 1
                    if stop_code is not None or isinstance(session.state.get("interruption"), dict):
                        break
                    continue
                if len(raw_chunk) == 1 and raw_chunk[0].get("operation") == "military.pull_reserve":
                    p_raw = raw_chunk[0]
                    current_failing_raw = p_raw
                    p_dec, p_aliases = self._normalize_decision_with_aliases(dict(p_raw), cur_snap)
                    for a in p_aliases:
                        all_resolved_aliases.append({**a, "index": dec_index_by_id.get(id(p_raw), 0), "operation": p_dec["operation"]})
                    p_steps, stop_code, rejection, p_chunks = self._execute_pull_reserve(
                        session, p_dec["parameter"], p_dec.get("unit"), p_dec["reason"]
                    )
                    all_steps.extend(p_steps)
                    chunks_executed += max(1, p_chunks)
                    if rejection is not None:
                        consumed_decisions += (1 if p_steps else 0)
                        break
                    consumed_decisions += 1
                    if stop_code is not None or isinstance(session.state.get("interruption"), dict):
                        break
                    continue

                if (
                    use_auto_quote
                    and raw_chunk
                    and raw_chunk[0].get("operation") in ("diplomacy.justify_state", "military.army_leader_assign")
                    and isinstance(raw_chunk[0].get("secondary"), str)
                ):
                    try:
                        pre_op = raw_chunk[0]["operation"]
                        pre_qop = _AUTO_QUOTE_SPECS[pre_op]["quote_op"]
                        cid_dec, _ = self._normalize_decision_with_aliases(
                            {"operation": pre_qop, "parameter": raw_chunk[0].get("parameter")},
                            cur_snap,
                        )
                        q_op, q_steps = self._try_auto_prefetch_quote(
                            session, pre_op, cid_dec["parameter"], None, session.record["actions"] + 1
                        )
                        if q_op:
                            all_steps.extend(q_steps)
                            chunks_executed += 1
                            auto_prefetched_quotes.append(q_op)
                            cur_snap = session.state["snapshot"]
                    except Exception as exc:
                        if str(exc) == "OBSERVATION_STALE_NO_RESEND":
                            raise

                norm_chunk = []
                for raw in raw_chunk:
                    current_failing_raw = raw
                    raw_copy = dict(raw)
                    raw_copy.pop("return_mode", None)
                    raw_copy.pop("dry_run", None)
                    item_aq = raw_copy.pop("auto_quote", None)
                    if idx > 0 and raw_copy.get("operation") == "military.deploy":
                        self._resolve_batch_deploy_indices(
                            raw_copy,
                            deploy_meta.get(id(raw)),
                            session,
                            orig_remaining,
                            completed_deploys,
                        )
                    if (
                        idx > 0
                        and "action_revision" in raw_copy
                        and raw_copy["action_revision"] is not None
                        and int(raw_copy["action_revision"]) == initial_rev
                    ):
                        raw_copy.pop("action_revision", None)
                    if use_auto_quote and raw_copy.get("auto_quote", True) is not False:
                        r_op = raw_copy.get("operation")
                        if r_op in ("occupation.set_law", "occupation.set_garrison_template") and self._cached_query_missing_or_stale(session.state, "occupation"):
                            occ = self._refresh_occupation_if_available(session, force=True)
                            if isinstance(occ, dict) and occ.get("available") is True:
                                auto_prefetched_quotes.append("occupation.observe")
                        elif r_op in ("mio.unlock_trait", "mio.set_policy") and self._cached_query_missing_or_stale(session.state, "mio"):
                            mio_d = self._refresh_mio_if_available(session, force=True)
                            if isinstance(mio_d, dict) and mio_d.get("available") is True:
                                auto_prefetched_quotes.append("mio.observe")
                        elif r_op in (
                            "intelligence.create_agency", "intelligence.upgrade_agency",
                            "intelligence.recruit_operative", "intelligence.assign_operative_mission", "intelligence.start_operation",
                            "intelligence.set_decryption", "intelligence.activate_decryption", "intelligence.become_spymaster",
                        ) and self._cached_query_missing_or_stale(session.state, "intelligence"):
                            itl = self._refresh_intelligence_if_available(session, force=True)
                            if isinstance(itl, dict) and itl.get("available") is True:
                                auto_prefetched_quotes.append("intelligence.observe")
                    dec_norm, raw_aliases = self._normalize_decision_with_aliases(raw_copy, cur_snap)
                    for a in raw_aliases:
                        all_resolved_aliases.append({**a, "index": dec_index_by_id.get(id(raw), 0), "operation": dec_norm["operation"]})
                    if not (dec_norm["operation"] in ("time.wait", "time.advance") and
                            (getattr(session, "_land_routes", None) or
                             (dec_norm["operation"] == "time.wait" and dec_norm["parameter"] > 720))):
                        self._prepare_wait_decision(session, dec_norm, raw_copy)
                    norm_chunk.append(dec_norm)

                chunk_use_aq = use_auto_quote and (raw_chunk[0].get("auto_quote", True) is not False if raw_chunk else True)
                if chunk_use_aq and norm_chunk:
                    op0 = norm_chunk[0]["operation"]
                    if op0 == "market.purchase" and self._market_missing_or_stale(session.state):
                        mkt = self._refresh_market_if_available(session, force=True)
                        if isinstance(mkt, dict) and mkt.get("available") is True:
                            auto_prefetched_quotes.append("market.observe")
                    elif op0 == "equipment.create_variant" and self._designer_missing_or_stale(session.state):
                        des = self._refresh_designer_if_available(session, force=True)
                        if isinstance(des, dict) and des.get("available") is True:
                            auto_prefetched_quotes.append("equipment.designer_observe")
                    elif op0 in ("occupation.set_law", "occupation.set_garrison_template") and self._cached_query_missing_or_stale(session.state, "occupation"):
                        occ = self._refresh_occupation_if_available(session, force=True)
                        if isinstance(occ, dict) and occ.get("available") is True:
                            auto_prefetched_quotes.append("occupation.observe")
                    elif op0 in ("mio.unlock_trait", "mio.set_policy") and self._cached_query_missing_or_stale(session.state, "mio"):
                        mio_d = self._refresh_mio_if_available(session, force=True)
                        if isinstance(mio_d, dict) and mio_d.get("available") is True:
                            auto_prefetched_quotes.append("mio.observe")
                    elif op0 in (
                        "intelligence.create_agency", "intelligence.upgrade_agency",
                        "intelligence.recruit_operative", "intelligence.assign_operative_mission", "intelligence.start_operation",
                        "intelligence.set_decryption", "intelligence.activate_decryption", "intelligence.become_spymaster",
                    ) and self._cached_query_missing_or_stale(session.state, "intelligence"):
                        itl = self._refresh_intelligence_if_available(session, force=True)
                        if isinstance(itl, dict) and itl.get("available") is True:
                            auto_prefetched_quotes.append("intelligence.observe")
                    elif op0 in _AUTO_QUOTE_SPECS:
                        q_op, q_steps = self._try_auto_prefetch_quote(
                            session,
                            op0,
                            norm_chunk[0]["parameter"],
                            norm_chunk[0].get("unit"),
                            session.record["actions"] + 1,
                        )
                        if q_op:
                            all_steps.extend(q_steps)
                            chunks_executed += 1
                            auto_prefetched_quotes.append(q_op)
                            cur_snap = session.state["snapshot"]
                            for nd in norm_chunk:
                                nd["world"] = cur_snap["world"]["incarnation"]
                                nd["action_revision"] = cur_snap["action_revision"]

                if (norm_chunk and norm_chunk[-1]["operation"] in ("time.wait", "time.advance") and
                        (getattr(session, "_land_routes", None) or
                         (norm_chunk[-1]["operation"] == "time.wait" and norm_chunk[-1]["parameter"] > 720))):
                    prefix_raw = raw_chunk[:-1]
                    prefix_norm = norm_chunk[:-1]
                    if prefix_norm:
                        cur_turn = session.record["actions"] + 1
                        prefix_payload = (
                            {"turn": cur_turn, "decision": prefix_norm[0]}
                            if len(prefix_norm) == 1
                            else {"turn": cur_turn, "batch": prefix_norm}
                        )
                        current_failing_raw = prefix_raw[-1]
                        stop_code, p_steps, rejection = self._step_payload_once(session, prefix_payload)
                        all_steps.extend(p_steps)
                        _collect_chunk_decision_details(p_steps)
                        chunks_executed += 1
                        if rejection is not None:
                            consumed_decisions += len(p_steps)
                            break
                        consumed_decisions += len(prefix_raw)
                        for raw in prefix_raw:
                            dm = deploy_meta.get(id(raw))
                            if dm is not None:
                                op_k = dm["orig_p"]
                                orig_remaining[op_k] = max(0, orig_remaining.get(op_k, 1) - 1)
                                completed_deploys.append((dm["orig_p"], dm["orig_s"]))
                        if stop_code is not None or isinstance(session.state.get("interruption"), dict):
                            break
                    wait_raw = dict(raw_chunk[-1])
                    if getattr(session, "_land_routes", None) and wait_raw.get("action_revision") == initial_rev:
                        wait_raw.pop("action_revision")
                    current_failing_raw = wait_raw
                    w_steps, w_chunks, stop_code, rejection = self._execute_wait_chunks(
                        session,
                        wait_raw,
                        norm_chunk[-1]["parameter"],
                        auto_resolve_flavor=bool(wait_raw.get("auto_resolve_flavor_events", auto_resolve_flavor_events)),
                    )
                    all_steps.extend(w_steps)
                    chunks_executed += max(1, w_chunks)
                    if rejection is not None:
                        consumed_decisions += (1 if w_steps else 0)
                        break
                    consumed_decisions += 1
                    if (stop_code is not None or isinstance(session.state.get("interruption"), dict)
                            or self._last_wait_meta.get("pp_trigger_cap")
                            or (self._last_wait_meta.get("route_events") and not getattr(session, "_land_routes", None))):
                        break
                    continue

                cur_turn = session.record["actions"] + 1
                if len(norm_chunk) == 1 and len(chunks) > 1:
                    payload = {"turn": cur_turn, "decision": norm_chunk[0]}
                else:
                    payload = {"turn": cur_turn, "batch": norm_chunk}
                current_failing_raw = raw_chunk[-1] if raw_chunk else current_failing_raw
                stop_code, chunk_steps, rejection = self._step_payload_once(session, payload)
                all_steps.extend(chunk_steps)
                _collect_chunk_decision_details(chunk_steps)
                chunks_executed += 1
                if rejection is not None:
                    # Count up to the rejected substep in this chunk; remaining decisions are skipped.
                    consumed_decisions += len(chunk_steps)
                    break
                consumed_decisions += len(raw_chunk)
                for raw in raw_chunk:
                    dm = deploy_meta.get(id(raw))
                    if dm is not None:
                        op_k = dm["orig_p"]
                        orig_remaining[op_k] = max(0, orig_remaining.get(op_k, 1) - 1)
                        completed_deploys.append((dm["orig_p"], dm["orig_s"]))
                if (
                    len(norm_chunk) == 1
                    and norm_chunk[0]["operation"] == "military.plan_enable"
                    and stop_code is None
                    and chunk_steps
                    and chunk_steps[-1].get("status") not in ("locally_rejected", "failed_no_resend")
                ):
                    extra_steps, cascade_warnings = self._cascade_plan_enable_children(
                        session,
                        norm_chunk[0]["parameter"],
                        norm_chunk[0]["secondary"],
                        norm_chunk[0]["reason"],
                    )
                    all_steps.extend(extra_steps)
                    if cascade_warnings:
                        self._last_wait_meta.setdefault("cascade_warnings", []).extend(cascade_warnings)
                if stop_code is not None:
                    break
                if (
                    isinstance(session.state.get("interruption"), dict)
                    and norm_chunk
                    and norm_chunk[-1]["operation"] == "time.wait"
                    and rejection is None
                    and not self._last_wait_meta.get("pp_trigger_cap")
                ):
                    last_st = chunk_steps[-1] if chunk_steps else {}
                    req_h = int(norm_chunk[-1]["parameter"] or 0)
                    el_h = int(last_st.get("after_raw", 0) or 0) - int(last_st.get("before_raw", 0) or 0)
                    rem_h = max(0, req_h - max(0, el_h))
                    use_af = bool((raw_chunk[-1] if raw_chunk else {}).get("auto_resolve_flavor_events", auto_resolve_flavor_events))
                    if rem_h > 0:
                        can_res, auto_st = self._try_auto_resolve_wait_interruptions(session, allow_flavor=use_af)
                        if auto_st:
                            all_steps.extend(auto_st)
                        if can_res:
                            w_steps, w_chunks, stop_code, rejection = self._execute_wait_chunks(
                                session, raw_chunk[-1], rem_h, auto_resolve_flavor=use_af
                            )
                            all_steps.extend(w_steps)
                            chunks_executed += w_chunks
                            if stop_code is not None or rejection is not None or isinstance(session.state.get("interruption"), dict):
                                break
                            continue
                if isinstance(session.state.get("interruption"), dict):
                    break
        except Exception as exc:
            if isinstance(getattr(self, "last_native_failure", None), dict):
                nf = self.last_native_failure
                prior_done = consumed_decisions + int(nf.get("completed_in_batch") or 0)
                nf["completed_in_batch"] = prior_done
                nf["failed_index"] = min(prior_done, max(0, len(deduped_decisions) - 1))
                nf["skipped_remaining"] = max(0, len(deduped_decisions) - prior_done - 1)
            if all_steps:
                self._record_steps_in_loop_detector(session, all_steps, "ok", None, None)
            self._record_exception_attempt(session, current_failing_raw, exc)
            raise

        skipped_remaining = max(0, len(deduped_decisions) - consumed_decisions)
        aq_out = (
            auto_prefetched_quotes[0]
            if len(auto_prefetched_quotes) == 1
            else (auto_prefetched_quotes or None)
        )
        return self._format_action_result(
            session,
            prev_state,
            all_steps,
            stop_code,
            rejection,
            start_turn,
            return_mode=return_mode,
            chunks_executed=chunks_executed,
            skipped_remaining=skipped_remaining,
            coalesced_popups=coalesced_popups,
            resolved_aliases=all_resolved_aliases,
            auto_prefetched_quote=aq_out,
            batch_decision_details=captured_decision_details or None,
        )

    @staticmethod
    def _format_finish_result(summary, *, game_closed=False, closed_pid=None, close_error=None, close_skipped_reason=None):
        out = {"summary": summary, "game_closed": game_closed, "closed_pid": closed_pid}
        if isinstance(summary, dict) and closed_pid is not None:
            summary["closed_pid"] = closed_pid
        if close_error:
            if isinstance(summary, dict):
                summary["close_error"] = close_error
            out["close_error"] = close_error
        if close_skipped_reason:
            if isinstance(summary, dict):
                summary["close_skipped_reason"] = close_skipped_reason
            out["close_skipped_reason"] = close_skipped_reason
        return out

    def finish_session(self, *, reason="MCP_SESSION_FINISHED", close_game=False):
        clean_reason = str(reason or "MCP_SESSION_FINISHED")
        if self.session is None:
            if close_game and self.spawned_proc is not None:
                game_closed, closed_pid, close_error = self._close_spawned_proc()
                summary = {
                    "reason": clean_reason,
                    "session_already_finished": True,
                }
                return self._format_finish_result(
                    summary,
                    game_closed=game_closed,
                    closed_pid=closed_pid,
                    close_error=close_error,
                )
            raise ValueError("NO_ACTIVE_SESSION_CALL_LAUNCH_OR_ATTACH_FIRST")
        session = self.session
        if self.memory is not None:
            try:
                self.memory.save()
            except Exception as exc:
                self._record_diag("finish_session.memory_save", exc)
        if self._host_alive() is False:
            session.record["status"] = "host_gone"
            if hasattr(session, "persist"):
                with redirect_stdout(sys.stderr):
                    session.persist()
            matches_spawned = self._session_matches_spawned()
            if matches_spawned:
                poll_fn = getattr(self.spawned_proc, "poll", None)
                polled = None
                if callable(poll_fn):
                    try:
                        polled = poll_fn()
                    except Exception:
                        polled = None
                if polled is not None:
                    self._clear_spawned_proc()
            close_skipped_reason = (
                "ATTACHED_SESSION_NOT_SPAWNED_BY_SERVER"
                if (close_game and not matches_spawned)
                else None
            )
            self._clear_active_session()
            summary = {
                "reason": clean_reason,
                "host_already_exited": True,
                "actions": session.record.get("actions", 0),
            }
            return self._format_finish_result(
                summary,
                game_closed=False,
                closed_pid=None,
                close_skipped_reason=close_skipped_reason,
            )
        try:
            with redirect_stdout(sys.stderr):
                summary = session.finish(clean_reason)
        except Exception as exc:
            summary = {
                "reason": clean_reason,
                "paused_confirmed": False,
                "host_already_exited": True,
                "finish_error": str(exc),
                "actions": session.record.get("actions", 0),
            }
        game_closed = False
        closed_pid = None
        close_error = None
        close_skipped_reason = None
        if close_game:
            if self._session_matches_spawned():
                game_closed, closed_pid, close_error = self._close_spawned_proc()
            else:
                close_skipped_reason = "ATTACHED_SESSION_NOT_SPAWNED_BY_SERVER"
        self._clear_active_session()
        return self._format_finish_result(
            summary,
            game_closed=game_closed,
            closed_pid=closed_pid,
            close_error=close_error,
            close_skipped_reason=close_skipped_reason,
        )

    def close_on_eof(self, *, close_game=False, max_close_attempts=2):
        if self.session is None and not (close_game and self.spawned_proc is not None):
            return {"ok": True, "game_closed": False, "closed_pid": None, "pid": None, "skipped": True}
        fallback_pid = self._spawned_proc_pid() if self.spawned_proc is not None else self.pid
        summary = None
        game_closed = False
        closed_pid = None
        close_error = None
        finish_error = None
        close_attempts_used = 0
        if self.session is not None or (close_game and self.spawned_proc is not None):
            close_with_session = bool(
                close_game and (self.session is None or self._session_matches_spawned())
            )
            try:
                res = self.finish_session(reason="MCP_SERVER_EOF", close_game=close_with_session)
                summary = res.get("summary")
                game_closed = bool(res.get("game_closed"))
                closed_pid = res.get("closed_pid")
                close_error = res.get("close_error")
                if close_with_session:
                    close_attempts_used = 1
            except Exception as exc:
                err_pid = self._spawned_proc_pid() if self.spawned_proc is not None else fallback_pid
                finish_error = f"{type(exc).__name__}: {exc}"
                if close_with_session:
                    close_attempts_used = 1
                print(
                    f"[hoi4-mcp] finish on EOF failed (pid={err_pid}, reason=MCP_SERVER_EOF): {finish_error}",
                    file=sys.stderr,
                    flush=True,
                )
        max_attempts = max(1, int(max_close_attempts))
        while close_game and self.spawned_proc is not None and close_attempts_used < max_attempts:
            close_attempts_used += 1
            attempt_closed, attempt_pid, attempt_err = self._close_spawned_proc()
            if attempt_closed:
                game_closed = True
                closed_pid = attempt_pid
                close_error = None
                break
            close_error = attempt_err or close_error or "CLOSE_PROCESS_RETURNED_FALSE"
        if close_game and not game_closed and self.spawned_proc is not None:
            target_pid = self._spawned_proc_pid()
            err_detail = finish_error or close_error or "CLOSE_PROCESS_RETURNED_FALSE"
            if finish_error and close_error and close_error not in finish_error:
                err_detail = f"{finish_error}; {close_error}"
            print(
                f"[hoi4-mcp] close spawned game on EOF failed after {close_attempts_used} attempt(s) "
                f"(pid={target_pid}, reason=MCP_SERVER_EOF): {err_detail}",
                file=sys.stderr,
                flush=True,
            )
            return {
                "ok": False,
                "game_closed": False,
                "closed_pid": None,
                "pid": target_pid,
                "close_error": err_detail,
                "close_attempts": close_attempts_used,
                "reason": "MCP_SERVER_EOF",
                "summary": summary,
            }
        if finish_error:
            return {
                "ok": False,
                "game_closed": game_closed,
                "closed_pid": closed_pid,
                "pid": closed_pid if closed_pid is not None else fallback_pid,
                "close_error": finish_error,
                "close_attempts": close_attempts_used,
                "reason": "MCP_SERVER_EOF",
                "summary": summary,
            }
        return {
            "ok": True,
            "game_closed": game_closed,
            "closed_pid": closed_pid,
            "pid": closed_pid if closed_pid is not None else fallback_pid,
            "close_attempts": close_attempts_used,
            "summary": summary,
        }


def _read_message(in_buf):
    """Read either Content-Length framed or newline-delimited JSON-RPC 2.0 message."""
    while True:
        line = in_buf.readline()
        if not line:
            return None, None
        stripped = line.strip()
        if stripped:
            break
    if stripped.lower().startswith(b"content-length:"):
        headers = [stripped]
        while True:
            hdr = in_buf.readline()
            if not hdr:
                return None, None
            if not hdr.strip():
                break
            headers.append(hdr.strip())
        length = None
        for h in headers:
            if h.lower().startswith(b"content-length:"):
                length = int(h.split(b":", 1)[1].strip())
        if length is None or length < 0:
            raise ValueError("INVALID_CONTENT_LENGTH_HEADER")
        body = in_buf.read(length)
        if len(body) != length:
            raise ValueError("TRUNCATED_MCP_FRAME")
        return json.loads(body.decode("utf-8")), "lsp"
    return json.loads(stripped.decode("utf-8")), "jsonl"


def _write_message(out_buf, payload, framing="jsonl"):
    encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    if framing == "lsp":
        header = f"Content-Length: {len(encoded)}\r\n\r\n".encode("ascii")
        out_buf.write(header + encoded)
    else:
        out_buf.write(encoded + b"\n")
    out_buf.flush()


def handle_rpc_request(runtime, request):
    """Dispatch a single JSON-RPC 2.0 / MCP request dict; returns response dict or None for notifications."""
    if not isinstance(request, dict) or request.get("jsonrpc") != "2.0":
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}}
    method = request.get("method")
    req_id = request.get("id")
    params = request.get("params") if isinstance(request.get("params"), dict) else {}

    # Notifications have no id and expect no reply.
    if "id" not in request or req_id is None and method and method.startswith("notifications/"):
        return None
    if "id" not in request:
        return None

    if method == "initialize":
        req_proto = params.get("protocolVersion")
        proto = req_proto if isinstance(req_proto, str) and req_proto else PROTOCOL_VERSION
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": proto,
                "capabilities": {
                    "tools": {"listChanged": False},
                    "resources": {"subscribe": False, "listChanged": False},
                    "prompts": {"listChanged": False},
                },
                "serverInfo": SERVER_INFO,
                "instructions": (
                    "Play Hearts of Iron IV exclusively through structured game observations and semantic actions. "
                    "Call hoi4_launch_test_game or hoi4_attach_session first (unless pre-attached). "
                    "Guard modes: sessions default to guard_mode='advisory' (only COUNTRY_CAPITULATED and EVENT_CHOICE_REQUIRED_BEFORE_WAIT "
                    "block time.wait; strategic/setup/plan/calculator guidance surfaces as non-blocking alerts and `staff_notes`). "
                    "Pass guard_mode='guided' when launching/attaching to opt in to strict setup/briefing/plan gates. "
                    "Think globally, not step by step: a half-month global briefing is generated on the 1st/15th of each "
                    "game month with an embedded `optimal_dashboard` across all 25 pure-runtime calculators; read hoi4_briefing(section='summary') "
                    "for changes/risks/dashboard and hoi4_briefing(section='all') for full country/plan review. "
                    "Keep your long-horizon strategy in hoi4_plan (`overall_strategy`, `focus_roadmap`, `research_priorities`, "
                    "`pp_spending_plan`, `doctrine_and_template_plan`, `industrial_plan`, `military_and_frontline_plan`, "
                    "`diplomacy_and_war_plan`, `war_plan`, `guarded_states`); hoi4_plan(action='update') runs a non-blocking "
                    "`plan_feasibility_check` across focus, industrial, and war countdown calculators. "
                    "bot_strategy hints are suggestions; your plan decides. "
                    "At campaign opening (and on your semi-annual/custom cadence), inspect the National Focus Tree via "
                    "hoi4_inspect_domain(domain='focus', filter_id='all'|'tree') and schedule focus/research/PP/industry timelines. "
                    "Draw army frontlines (`战线`) proactively across distinct enemy border sections (`alerts.armies_missing_frontline`), "
                    "delete frontlines, area-defense orders (`native_type=5`), or fallback lines (`fallback=true`) via `military.frontline_delete(army_index, order_id)`, "
                    "check 2D spatial layout via the pure-text ASCII `theater_map` (auto-embedded in wartime `hoi4_briefing` and `frontlines`, "
                    "or call hoi4_inspect_domain(domain='military', filter_id='theater_map') / read resource `hoi4://map/theater`) and `compass_direction` on `frontline_options` before assigning armies, "
                    "and check unguarded gaps (`漏防`) via hoi4_inspect_domain(domain='military', filter_id='frontlines'|'province:<id>'). "
                    "While at war, call `hoi4_calculate(calculator='encirclement_planner')` (pure live runtime, zero fog-of-war peeking) to sweep already cut-off enemy pockets, execute high-efficiency 1-3 tile pincer encirclements, and reinforce own bottleneck neck risks. "
                    "Pre-drawing stopped offensive arrows before war builds Planning Bonus; enable plan execution only against active war enemies "
                    "(in opt-in guard_mode='guided', PLAN_DEVIATION_WAR_REQUIRES_PLAN_UPDATE, WAR_DECLARATION_WITHOUT_FRONTLINE — which also respects fallback/area-defense lines — and neutral military.plan_enable enforce gates; in default guard_mode='advisory', they emit non-blocking staff_notes). "
                    "For pincers use hoi4_macro(macro='tactical_strike_or_exploit', params={units:[full_id], waypoints:[...]}) then time.wait. "
                    "Preview with dry_run=true. Use a separate route per spearhead. Recheck route_events and land_routes before extending the wait. "
                    "Use `hoi4_macro` (`organize_command_hierarchy`, `garrison_unguarded_ports`, `cover_wartime_frontlines`, `dismiss_non_decision_popups`, `apply_production_plan`, `prepare_border_frontline`, `assign_air_theater`, `tactical_strike_or_exploit`, `resolve_peace_conference`, supports `dry_run=true`) "
                    "for routine mechanical choreography, `hoi4_memory` (`hoi4://memory/chronicle`) to keep tactical notes and calculator schedule milestones across compactions, "
                    "and `hoi4_observe_digest(detail='delta')` on routine turns to minimize token usage. "
                    "NEVER guess or eyeball factory line assignments, civ-to-mil switch dates, focus paths, ahead-of-time tech timing, PP unlock orders, war countdown lead times, frontline division splits, template edits, or mountain/river attacks: "
                    "before quantitative decisions call `hoi4_calculate` (zero action cost across 25 pure-runtime calculators: `template_optimizer`, `frontline_allocator`, `combat_whatif`, `production_allocator`, `industrial_planner`, `trade_roi`, `focus_scheduler`, `research_scheduler`, `pp_scheduler`, `war_countdown_planner`, `capitulation_planner`, `encirclement_planner`, `early_war_roi_planner`, `xp_optimizer`, `aid_and_market_optimizer`, `infrastructure_and_conversion_roi`, `law_tradeoff_calculator`, `supply_logistics_planner`, `equipment_designer_optimizer`, `occupation_garrison_optimizer`, `peace_conference_optimizer`, `puppet_and_annex_optimizer`, `intel_and_collab_planner`, `mio_and_special_project_planner`, `force_structure_optimizer`, or `all_summary`) or read resource `hoi4://calc/overview`. "
                    "Use tools via hoi4_attach_session(host='auto') for running real singleplayer HOI4 games or hoi4_launch_test_game for isolated tests (see docs/agent-play-guide.md). "
                    "hoi4_act and hoi4_act_batch auto-fill world/action_revision, resolve semantic aliases (focus_key, days/'14d', state/building/tech/law/advisor/idea/country/template names, 'ports_vp'), "
                    "support dry_run=true zero-cost pre-flight checks (and auto_quote=true safe quote prefetch on hoi4_act, including military.frontline_create), return compact <1.5 KB receipts (with "
                    "status='noop_blocked' + blocked_by diagnostics if time.wait advances 0h, plus non-blocking `staff_notes` when relevant), and auto-sequence "
                    "SOLO/TERMINAL/options chains. Call hoi4_observe_digest(full_refresh=true) to resync stale snapshots "
                    "(preserving matching cached_options), pass NEW TOTAL factories (0..max_factories from defines; 0 deletes the line) for production.assign, "
                    "and call hoi4_finish_session when done."
                ),
            },
        }
    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}
    if method == "resources/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"resources": RESOURCE_SPECS}}
    if method == "resources/read":
        uri = params.get("uri")
        if not isinstance(uri, str) or uri not in _RESOURCE_BY_URI:
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": f"Unknown resource URI: {uri}"}}
        try:
            text, mime_type = runtime.read_resource(uri)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "contents": [{"uri": uri, "mimeType": mime_type, "text": text}],
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32000, "message": f"Resource unavailable ({uri}): {exc}"},
            }
    if method == "prompts/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"prompts": PROMPT_SPECS}}
    if method == "prompts/get":
        p_name = params.get("name")
        p_args = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        if not isinstance(p_name, str) or p_name not in _PROMPT_BY_NAME:
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": f"Unknown prompt: {p_name}"}}
        desc, messages = _render_prompt(p_name, p_args)
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"description": desc, "messages": messages},
        }
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOL_SPECS}}
    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        try:
            if name == "hoi4_launch_test_game":
                out = runtime.launch_test_game(**args)
            elif name == "hoi4_attach_session":
                out = runtime.attach_session(**args)
            elif name == "hoi4_observe_digest":
                out = runtime.observe_digest(**args)
            elif name == "hoi4_inspect_domain":
                out = runtime.inspect_domain(
                    args["domain"],
                    filter_id=args.get("filter_id"),
                    detail=args.get("detail", "compact"),
                )
            elif name == "hoi4_plan":
                out = runtime.manage_plan(**args)
            elif name == "hoi4_briefing":
                out = runtime.read_briefing(args.get("section", "summary"))
            elif name == "hoi4_memory":
                out = runtime.manage_memory(**args)
            elif name == "hoi4_macro":
                out = runtime.run_macro_tool(**args)
            elif name == "hoi4_calculate":
                out = runtime.calculate(args.get("calculator"), params=args.get("params"))
            elif name == "hoi4_act":
                out = runtime.act_single(args)
            elif name == "hoi4_act_batch":
                batch_decs = args.get("decisions")
                if batch_decs is None:
                    batch_decs = args.get("ops") if args.get("ops") is not None else args.get("actions")
                out = runtime.act_batch(
                    batch_decs,
                    return_mode=args.get("return_mode", "compact"),
                    dry_run=bool(args.get("dry_run", False)),
                    auto_quote=bool(args.get("auto_quote", True)),
                    auto_resolve_flavor_events=bool(args.get("auto_resolve_flavor_events", True)),
                )
            elif name == "hoi4_finish_session":
                out = runtime.finish_session(**args)
            else:
                hint_tool = _TOOL_NAME_SUGGESTIONS.get(str(name or "").strip().lower())
                if not hint_tool:
                    matches = difflib.get_close_matches(str(name or ""), [t["name"] for t in TOOL_SPECS], n=3, cutoff=0.45)
                    hint_tool = ", ".join(matches) if matches else None
                suffix = f". Did you mean: {hint_tool}?" if hint_tool else ""
                return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Unknown tool: {name}{suffix}"}}
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False, separators=(",", ":"))}],
                    "isError": False,
                },
            }
        except Exception as exc:
            err = {"error": str(exc), "tool": name}
            session = getattr(runtime, "session", None)
            if str(exc) == "OBSERVATION_STALE_NO_RESEND":
                ctx = getattr(runtime, "last_stale_context", None) or getattr(session, "last_stale_context", None) or {}
                exp_rev = ctx.get("expected_action_revision")
                act_rev = ctx.get("actual_action_revision")
                resynced = bool(session is not None and getattr(runtime, "last_resynced_on_error", False))
                snap = (getattr(session, "state", None) or {}).get("snapshot") or {}
                new_world = (snap.get("world") or {}).get("incarnation")
                new_rev = snap.get("action_revision")
                err.update({
                    "code": "OBSERVATION_STALE_SNAPSHOT",
                    "expected_action_revision": exp_rev,
                    "actual_action_revision": act_rev,
                    "expected_world": ctx.get("expected_world"),
                    "actual_world": ctx.get("actual_world"),
                    **(
                        {"caught_local_rejection": ctx["caught_local_rejection"]}
                        if ctx.get("caught_local_rejection")
                        else {}
                    ),
                    **({"auto_resynced": True, "world": new_world, "action_revision": new_rev} if resynced else {}),
                    "recovery_tool": {"name": "hoi4_observe_digest", "arguments": {"full_refresh": True}},
                    "hint": (
                        f"Session snapshot action_revision ({exp_rev}) was behind live HOI4 ({act_rev}); "
                        f"auto-resynced in-place to action_revision={new_rev} without resending the action. "
                        "Re-issue your call directly (or call hoi4_observe_digest(full_refresh=true) to inspect)."
                        if resynced
                        else (
                            f"Session snapshot action_revision ({exp_rev}) is behind live HOI4 ({act_rev}). "
                            "Do NOT finish/restart the session; call hoi4_observe_digest(full_refresh=true) "
                            "to resync the live snapshot without losing budgets, then retry with the new action_revision."
                        )
                    ),
                })
            else:
                err.setdefault("reason", str(exc))
                if str(exc) == "GAME_HOUR_BUDGET_EXCEEDED" and session is not None:
                    rem = runtime._remaining(session)
                    gh = rem.get("game_hours")
                    allowed_h = max(0, int(gh)) if isinstance(gh, int) else 0
                    err.update({
                        "code": "GAME_HOUR_BUDGET_EXCEEDED",
                        "allowed_hours": allowed_h,
                        "remaining": rem,
                        "hint": (
                            f"Requested time.wait/advance exceeds remaining game_hours budget ({allowed_h}h left). "
                            f"Pass parameter <= {allowed_h} (or call hoi4_finish_session if {allowed_h} == 0)."
                        ),
                    })
                elif session is not None and isinstance(getattr(session, "state", None), dict):
                    nf = getattr(runtime, "last_native_failure", None)
                    if isinstance(nf, dict):
                        err["failed_decision"] = {
                            k: v for k, v in nf.items()
                            if k in ("operation", "parameter", "secondary", "unit", "code")
                        }
                        if nf.get("failed_index") is not None:
                            err["failed_index"] = nf["failed_index"]
                        elif nf.get("batch_index") is not None:
                            err["failed_index"] = nf["batch_index"]
                        if nf.get("completed_in_batch") is not None:
                            err["completed_in_batch"] = nf["completed_in_batch"]
                        if nf.get("skipped_remaining") is not None:
                            err["skipped_remaining"] = nf["skipped_remaining"]
                    dec_ctx = (
                        nf
                        if isinstance(nf, dict) and nf.get("operation")
                        else (args if isinstance(args, dict) and "operation" in args else None)
                    )
                    try:
                        fb = decision_feedback.build_rejection_feedback(session.state, dec_ctx, str(exc))
                    except Exception:
                        fb = None
                    if isinstance(fb, dict):
                        for fk, fv in fb.items():
                            if fv is not None and fk not in err:
                                err[fk] = fv
                        if "fix" not in err and isinstance(fb.get("hint"), str):
                            err["fix"] = fb["hint"]
                if session is not None and getattr(runtime, "last_resynced_on_error", False):
                    snap = (getattr(session, "state", None) or {}).get("snapshot") or {}
                    err["session_resynced"] = True
                    err["world"] = (snap.get("world") or {}).get("incarnation")
                    err["action_revision"] = snap.get("action_revision")
            if session is not None and getattr(runtime, "loop_detector", None) is not None:
                lw = runtime.loop_detector.analyze()
                if lw is not None:
                    err["loop_warning"] = lw
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(err, ensure_ascii=False)}],
                    "isError": True,
                },
            }
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}


def serve_stdio(runtime, in_buf, out_buf, *, close_on_eof=False):
    """Run synchronous MCP stdio loop supporting both JSONL and Content-Length framings."""
    eof_result = None
    try:
        while True:
            try:
                req, framing = _read_message(in_buf)
            except ValueError as exc:
                _write_message(
                    out_buf,
                    {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}},
                    "jsonl",
                )
                continue
            if req is None:
                break
            reply = handle_rpc_request(runtime, req)
            if reply is not None:
                _write_message(out_buf, reply, framing)
    finally:
        eof_result = runtime.close_on_eof(close_game=close_on_eof)
    return eof_result


def main(argv=None):
    p = argparse.ArgumentParser(description="Stdio MCP server for HOI4-Agent-Bridge")
    p.add_argument("--host", type=Path, help="Optional private HOI4 host directory to attach on startup")
    p.add_argument("--pid", type=int, help="Optional running private hoi4.exe PID to attach on startup")
    p.add_argument("--output", type=Path, help="Optional session report output directory for pre-attach")
    p.add_argument("--max-actions", type=int, default=None)
    p.add_argument("--max-hours", type=int, default=None)
    p.add_argument("--max-seconds", type=int, default=None)
    p.add_argument("--allow-campaign-load", action="store_true")
    p.add_argument("--close-on-exit", action="store_true", help="Close spawned test game if stdio disconnects")
    args = p.parse_args(argv)

    runtime = Hoi4McpRuntime()
    if any(x is not None for x in (args.host, args.pid, args.output)):
        if not all(x is not None for x in (args.host, args.pid, args.output)):
            raise SystemExit("PREATTACH_REQUIRES_HOST_PID_AND_OUTPUT")
        runtime.attach_session(
            args.host,
            args.pid,
            args.output,
            max_actions=args.max_actions,
            max_hours=args.max_hours,
            max_seconds=args.max_seconds,
            allow_campaign_load=args.allow_campaign_load,
        )
    eof_result = serve_stdio(runtime, sys.stdin.buffer, sys.stdout.buffer, close_on_eof=args.close_on_exit)
    return 0 if (not isinstance(eof_result, dict) or eof_result.get("ok", True)) else 1


if __name__ == "__main__":
    raise SystemExit(main())

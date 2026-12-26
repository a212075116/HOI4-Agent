"""Time-wait preparation, flavor/popup/focus_queue auto-resolution, and multi-chunk wait loop for HOI4 MCP runtime."""

from __future__ import annotations

from pathlib import Path
import re

import land_routes
import llm_player
from state_digest import clean_text
import strategic_planner


def prepare_wait_decision(runtime, session, dec, raw):
    """Auto-bypass unselectable focus_idle 0h deadlocks, sync territory-loss watch filter, and cap wait hours to PP triggers."""
    if dec.get("operation") not in ("time.wait", "time.advance"):
        return
    st = getattr(session, "state", None)
    if not isinstance(st, dict):
        return
    raw_att = raw.get("attention") if isinstance(raw.get("attention"), dict) else None
    explicit_focus_pref = raw_att is not None and "focus_idle" in raw_att
    focus_sec = st.get("focus")
    if (
        not explicit_focus_pref
        and isinstance(focus_sec, dict)
        and focus_sec.get("available") is not False
        and focus_sec.get("current") is None
        and isinstance(focus_sec.get("candidates"), list)
        and len(focus_sec["candidates"]) > 0
        and not any(isinstance(c, dict) and c.get("selectable_now") is True for c in focus_sec["candidates"])
    ):
        if isinstance(dec.get("attention"), dict):
            att = dict(dec["attention"])
        else:
            try:
                att = llm_player.resolve_attention_preset(st, "standard")
            except Exception as exc:
                runtime._record_diag("wait.resolve_attention_focus_bypass", exc)
                att = {"research_idle": True, "focus_idle": False, "required_events": True, "units": []}
        att["focus_idle"] = False
        dec["attention"] = att
        dec["operation"] = "time.wait"
        runtime._last_wait_meta["auto_bypassed_focus_idle"] = "no_selectable_focus_available"

    req_h = dec.get("parameter")
    try:
        import campaign_guards as cg
        at_war_now = bool((((st.get("military") or {}).get("war_context") or {}).get("at_war")) or cg.at_war_ids(st))
    except Exception as exc:
        runtime._record_diag("wait.at_war_check", exc)
        at_war_now = bool(((st.get("military") or {}).get("war_context") or {}).get("at_war"))
    tw_cap = (st.get("research") or {}).get("time_wait") or {}
    def_plan = ((st.get("strategic_plan") or {}).get("defense_plan") or {})
    def_configured = bool(isinstance(def_plan, dict) and def_plan.get("configured") is True)
    cur_plan = ((st.get("strategic_plan") or {}).get("current_plan") or {})
    lure_ids = {int(s) for s in (cur_plan.get("lure_state_ids") or ()) if isinstance(s, int) and s > 0}
    front_ids = set(strategic_planner.active_frontline_state_ids(st)) if at_war_now else set()
    if def_configured:
        base_guarded = {int(s) for s in (def_plan.get("guarded_state_ids") or []) if isinstance(s, int) and s > 0}
        eval_sids = {int(s) for s in (def_plan.get("evaluated_state_ids") or []) if isinstance(s, int) and s > 0}
        new_front_ids = (front_ids - eval_sids) if base_guarded else set()
        guarded_ids = sorted((base_guarded | new_front_ids) - lure_ids)
    elif lure_ids:
        # No explicit guarded_states list, but explicit lure_states exist: watch all controlled states EXCEPT lure_states.
        m_obj = st.get("map") if isinstance(st.get("map"), dict) else {}
        own_cid = int(
            m_obj.get("own_country_id")
            or ((((st.get("snapshot") or {}).get("state") or {}).get("player_country") or {}).get("id") or 0)
        )
        all_ctrl = {
            int(p["s"]) for p in (m_obj.get("provinces") or [])
            if isinstance(p, dict) and int(p.get("c") or 0) == own_cid and isinstance(p.get("s"), int) and p["s"] > 0
        }
        guarded_ids = sorted((all_ctrl | front_ids) - lure_ids)
    else:
        guarded_ids = sorted(front_ids)
    write_guard_filter = def_configured or bool(lure_ids)
    sess_host = getattr(session, "host", None)
    sess_pid = getattr(session, "pid", None)
    reports_dir = Path(sess_host) / "reports" if sess_host else None
    if reports_dir is not None and reports_dir.is_dir() and isinstance(sess_pid, int) and sess_pid > 0:
        guard_file = reports_dir / f"wait-guarded-states-{sess_pid}.txt"
        try:
            if write_guard_filter:
                guard_file.write_text(" ".join(str(s) for s in guarded_ids), encoding="ascii")
            else:
                guard_file.unlink(missing_ok=True)
        except OSError as exc:
            runtime._record_diag("wait.write_guard_filter", exc)
    if (
        at_war_now
        and tw_cap.get("territory_loss_watch_available") is True
        and not (raw_att is not None and raw_att.get("watch_territory_loss") is False)
        and not (write_guard_filter and not guarded_ids and (raw_att is None or raw_att.get("watch_territory_loss") is None))
    ):
        if isinstance(dec.get("attention"), dict):
            att = dict(dec["attention"])
        else:
            try:
                att = llm_player.resolve_attention_preset(st, "standard")
            except Exception as exc:
                runtime._record_diag("wait.resolve_attention_territory_watch", exc)
                att = {"research_idle": True, "focus_idle": False, "required_events": True, "units": []}
        att["watch_territory_loss"] = True
        dec["attention"] = att
        dec["operation"] = "time.wait"
    if isinstance(req_h, int) and req_h > 1:
        capped_h, pp_trig = strategic_planner.compute_pp_wait_cap(st, req_h)
        if isinstance(pp_trig, dict) and isinstance(capped_h, int) and 1 <= capped_h < req_h:
            runtime._last_wait_meta["pp_trigger_cap"] = {
                "requested_hours": req_h,
                "capped_hours": capped_h,
                **pp_trig,
            }
            dec["parameter"] = capped_h


def is_pure_flavor_event(ev):
    """Return (True, option_index) ONLY when an event has exactly 1 selectable option with zero mechanical effects."""
    if not isinstance(ev, dict) or ev.get("requires_choice") is not True:
        return False, None
    ev_id = ev.get("id")
    if type(ev_id) is not int or ev_id <= 0:
        return False, None
    opts = [o for o in (ev.get("options") or []) if isinstance(o, dict)]
    sel = [o for o in opts if o.get("can_select") is True]
    if len(sel) != 1:
        return False, None
    opt0 = sel[0]
    if type(opt0.get("index")) is not int:
        return False, None
    raw_eff = opt0.get("effects_text") if "effects_text" in opt0 else opt0.get("effects")
    eff_clean = re.sub(r"§[A-Za-z0-9!]", "", str(raw_eff or "")).strip().lower()
    if eff_clean in ("", "-", "none", "no effect", "no effects", "无效果", "没有效果"):
        return True, opt0["index"]
    return False, None


def is_auto_dismissible_popup(popup):
    """Return True ONLY for non-interactive informational popups (never diplomatic/Lend-Lease can_accept offers)."""
    if not isinstance(popup, dict):
        return False
    pid_val = popup.get("id")
    if type(pid_val) is not int or pid_val <= 0:
        return False
    if popup.get("can_accept") is True:
        return False
    return True


def try_auto_resolve_wait_interruptions(runtime, session, *, allow_flavor=True):
    """Auto-clear zero-effect flavor news, info popups, and advance focus_queue if cleanly safe.

    Returns (can_resume_wait: bool, extra_steps: list).
    NEVER auto-clicks multi-option events, events with non-empty effects, or can_accept diplomatic popups.
    """
    extra_steps = []
    did_action = False
    st = session.state
    intr = st.get("interruption") if isinstance(st.get("interruption"), dict) else {}
    intr_code = intr.get("code")
    intr_mask = int(intr.get("reason_mask") or 0)
    if intr_code == "PEACE_REQUIRED":
        return False, extra_steps
    # Never run auto-steps when a non-resumable attention bit fired (research/combat/low_org/unit_lost/territory_loss);
    # running an extra step would replace session.state and wipe session.state["interruption"].
    if intr_code == "ATTENTION_REQUIRED" and (intr_mask & (1 | 8 | 16 | 32 | 64)):
        return False, extra_steps

    if allow_flavor:
        ev_dom = st.get("events") if isinstance(st.get("events"), dict) else {}
        pending_evs = [e for e in (ev_dom.get("events") or []) if isinstance(e, dict) and e.get("requires_choice") is True]
        open_pops = [p for p in (ev_dom.get("popups") or []) if isinstance(p, dict) and type(p.get("id")) is int and p.get("id") > 0]

        flavor_choices = []
        for e in pending_evs:
            is_flav, opt_idx = runtime._is_pure_flavor_event(e)
            if not is_flav:
                return False, extra_steps
            flavor_choices.append((e["id"], opt_idx, str(e.get("title") or "")))

        if any(p.get("can_accept") is True for p in open_pops):
            return False, extra_steps

        cur_allowed = (((st.get("snapshot") or {}).get("capabilities") or {}).get("actions") or {}).get("allowed") or []
        if flavor_choices and "events.choose" in cur_allowed:
            for ev_id, opt_idx, ev_title in flavor_choices:
                snap_now = session.state["snapshot"]
                dec = {
                    "operation": "events.choose",
                    "parameter": int(ev_id),
                    "secondary": int(opt_idx),
                    "world": snap_now["world"]["incarnation"],
                    "action_revision": snap_now["action_revision"],
                    "reason": f"auto_flavor_event:{ev_id}",
                }
                sc, c_steps, rej = runtime._step_payload_once(session, {"turn": session.record["actions"] + 1, "decision": dec})
                extra_steps.extend(c_steps)
                if sc is not None or rej is not None:
                    return False, extra_steps
                did_action = True
                runtime._last_wait_meta.setdefault("auto_resolved_flavor_events", []).append({
                    "id": ev_id,
                    "option": opt_idx,
                    "title": ev_title[:80],
                })

        ev_dom2 = session.state.get("events") if isinstance(session.state.get("events"), dict) else {}
        cur_allowed2 = (((session.state.get("snapshot") or {}).get("capabilities") or {}).get("actions") or {}).get("allowed") or []
        if ev_dom2.get("dismiss_popup_available") is True and "events.dismiss_popup" in cur_allowed2:
            seen_pids = set()
            for p in (ev_dom2.get("popups") or []):
                if not runtime._is_auto_dismissible_popup(p):
                    if isinstance(p, dict) and p.get("can_accept") is True:
                        return False, extra_steps
                    continue
                pid_val = int(p["id"])
                if pid_val in seen_pids:
                    continue
                seen_pids.add(pid_val)
                snap_now = session.state["snapshot"]
                dec = {
                    "operation": "events.dismiss_popup",
                    "parameter": pid_val,
                    "secondary": 0,
                    "world": snap_now["world"]["incarnation"],
                    "action_revision": snap_now["action_revision"],
                    "reason": f"auto_info_popup:{p.get('kind') or pid_val}",
                }
                sc, c_steps, rej = runtime._step_payload_once(session, {"turn": session.record["actions"] + 1, "decision": dec})
                extra_steps.extend(c_steps)
                if sc is not None or rej is not None:
                    return False, extra_steps
                did_action = True
                runtime._last_wait_meta.setdefault("auto_dismissed_popups", []).append({
                    "id": pid_val,
                    "kind": p.get("kind"),
                    "title": str(p.get("title") or "")[:80],
                })

    foc_dom = session.state.get("focus") if isinstance(session.state.get("focus"), dict) else {}
    sp_cur = ((session.state.get("strategic_plan") or {}).get("current_plan") or {})
    f_queue = sp_cur.get("focus_queue") if isinstance(sp_cur.get("focus_queue"), list) else []
    done_f_keys = {str(x).strip().lower() for x in ((session.state.get("strategic_plan") or {}).get("completed_focuses") or ()) if x}
    while f_queue and str(f_queue[0]).strip().lower() in done_f_keys:
        f_queue.pop(0)
    if foc_dom.get("available") is True and foc_dom.get("current") is None and f_queue:
        cur_allowed3 = (((session.state.get("snapshot") or {}).get("capabilities") or {}).get("actions") or {}).get("allowed") or []
        if "focus.select" in cur_allowed3:
            loc_map = ((session.state.get("localization") or {}).get("entries") or {})
            head_q = str(f_queue[0]).strip()
            head_low = head_q.lower()
            matched = None
            for cand in (foc_dom.get("candidates") or []):
                if not isinstance(cand, dict) or cand.get("selectable_now") is not True:
                    continue
                ck = str(cand.get("name") or cand.get("key") or "").strip().lower()
                loc_nm = clean_text(loc_map.get(cand.get("name") or cand.get("key") or "") or "").strip().lower()
                cid = cand.get("focus")
                if (head_low and head_low in (ck, loc_nm)) or (head_q.isdigit() and cid == int(head_q)):
                    matched = cand
                    break
            if matched is not None and type(matched.get("focus")) is int:
                snap_now = session.state["snapshot"]
                dec = {
                    "operation": "focus.select",
                    "parameter": int(matched["focus"]),
                    "secondary": 0,
                    "world": snap_now["world"]["incarnation"],
                    "action_revision": snap_now["action_revision"],
                    "reason": f"auto_focus_queue:{matched.get('name') or head_q}",
                }
                sc, c_steps, rej = runtime._step_payload_once(session, {"turn": session.record["actions"] + 1, "decision": dec})
                extra_steps.extend(c_steps)
                if rej is not None:
                    return False, extra_steps
                cur_q_now = ((session.state.get("strategic_plan") or {}).get("current_plan") or {}).get("focus_queue")
                if isinstance(cur_q_now, list) and cur_q_now:
                    cur_q_now.pop(0)
                if isinstance(getattr(session, "record", None), dict) and isinstance(session.state.get("strategic_plan"), dict):
                    session.record["strategic_plan"] = session.state["strategic_plan"]
                    if hasattr(session, "persist"):
                        session.persist()
                did_action = True
                runtime._last_wait_meta.setdefault("auto_selected_focuses", []).append({
                    "focus": int(matched["focus"]),
                    "key": matched.get("name") or head_q,
                })
                if sc is not None:
                    return False, extra_steps
            else:
                runtime._last_wait_meta["focus_queue_blocked"] = {"head": head_q, "reason": "NOT_CURRENTLY_SELECTABLE"}
                return False, extra_steps

    if not did_action:
        return False, extra_steps

    ev_after = session.state.get("events") if isinstance(session.state.get("events"), dict) else {}
    if any(isinstance(e, dict) and e.get("requires_choice") is True for e in (ev_after.get("events") or [])):
        return False, extra_steps
    if any(isinstance(p, dict) and p.get("can_accept") is True for p in (ev_after.get("popups") or [])):
        return False, extra_steps
    if (session.state.get("politics") or {}).get("peace", {}).get("pending") is True:
        return False, extra_steps
    if intr_code == "ATTENTION_REQUIRED" and (intr_mask & (1 | 8 | 16 | 32 | 64)):
        return False, extra_steps
    if intr_code == "ATTENTION_REQUIRED" and (intr_mask & 2) and (session.state.get("focus") or {}).get("current") is None:
        return False, extra_steps
    session.state.pop("interruption", None)
    return True, extra_steps


def execute_wait_chunks(runtime, session, raw, total_hours, *, auto_resolve_flavor=True):
    """Execute a time.wait (chunking >720h and optionally auto-resuming past zero-effect flavor events & focus_queue)."""
    remaining_h = int(total_hours)
    all_steps, chunks, stop_code, rejection = [], 0, None, None
    auto_resumes = 0
    max_auto_resumes = 16
    routed = bool(getattr(session, "_land_routes", None))
    if routed:
        remaining_budget = runtime._remaining(session)["game_hours"]
        if remaining_budget is not None and remaining_h > remaining_budget:
            raise ValueError("GAME_HOUR_BUDGET_EXCEEDED")
        snap = session.state["snapshot"]
        if (raw.get("world") not in (None, snap["world"]["incarnation"])
                or raw.get("action_revision") not in (None, snap["action_revision"])):
            raise ValueError("DECISION_CONTEXT_MISMATCH")
        # Preserve time.advance's 24 h limit and the normal event/setup gates
        # even if an arrival deferred by a previous interruption needs service.
        import episode
        initial = runtime._normalize_decision(raw, snap)
        if initial["operation"] == "time.wait":
            initial["parameter"] = min(initial["parameter"], 720)
        episode.validate_decision(session.state, initial)
        raw = dict(raw, operation="time.wait")
        raw.pop("action_revision", None)
    while remaining_h > 0:
        chunk_h = min(720, remaining_h)
        if routed:
            # Never reclaim orders first observed between calls. Resolve arrivals
            # deferred by an event only after the normal wait gates are clear.
            stop_code = land_routes.reconcile(runtime, session, all_steps, after_wait=False)
            if stop_code or not session._land_routes:
                break
            chunk_h = land_routes.wait_limit(session, chunk_h)
        cur_snap = session.state["snapshot"]
        chunk_raw = dict(raw, parameter=chunk_h)
        chunk_raw.pop("days", None)
        chunk_raw.pop("auto_resolve_flavor_events", None)
        chunk_dec = runtime._normalize_decision(chunk_raw, cur_snap)
        runtime._prepare_wait_decision(session, chunk_dec, chunk_raw)
        actual_h = int(chunk_dec["parameter"])
        chunk_turn = session.record["actions"] + 1
        stop_code, c_steps, rejection = runtime._step_payload_once(session, {"turn": chunk_turn, "decision": chunk_dec})
        all_steps.extend(c_steps)
        chunks += 1
        st0 = c_steps[-1] if c_steps else {}
        elapsed = int(st0.get("after_raw", 0) or 0) - int(st0.get("before_raw", 0) or 0)
        remaining_h = max(0, remaining_h - max(0, elapsed))
        if rejection is not None or runtime._last_wait_meta.get("pp_trigger_cap"):
            break
        if stop_code is not None and stop_code not in ("EVENT_REQUIRED", "ATTENTION_REQUIRED"):
            break
        has_intr = isinstance(session.state.get("interruption"), dict) or stop_code in ("EVENT_REQUIRED", "ATTENTION_REQUIRED")
        if routed and not has_intr and elapsed == actual_h and elapsed > 0:
            stop_code = land_routes.reconcile(runtime, session, all_steps, after_wait=True)
            if stop_code or not session._land_routes:
                break
        if has_intr or elapsed < actual_h:
            if auto_resumes < max_auto_resumes:
                can_resume, auto_steps = runtime._try_auto_resolve_wait_interruptions(
                    session, allow_flavor=auto_resolve_flavor
                )
                if auto_steps:
                    all_steps.extend(auto_steps)
                if can_resume:
                    stop_code = None
                    auto_resumes += 1
                    if remaining_h > 0:
                        continue
            break
        if elapsed <= 0:
            break
    return all_steps, chunks, stop_code, rejection

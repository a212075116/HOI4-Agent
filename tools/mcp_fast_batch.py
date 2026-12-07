"""Single-capture fast batch dispatchers and inline wartime tactical brief for HOI4 MCP runtime.

Consolidates the shared fast-session entry/exit lifecycle (`_begin_fast_session` and
`_finalize_fast_session`) used by macro acceleration paths so N native actions complete
with ONE full capture instead of N captures, while preserving identical session invariants
and routing any suppressed exceptions through `runtime._record_diag(...)` (never stdout).
"""

from __future__ import annotations

from contextlib import redirect_stdout
import sys

import batch_helpers
import hoi4_calculators
from state_digest import extract_domain_detail


def _begin_fast_session(runtime, *, has_items: bool = True):
    """Validate that `runtime.session` supports fast single-capture dispatch and return `(session, prev_state, fresh0)` or `None`."""
    session = runtime.session
    if session is None or not all(
        callable(getattr(session, attr, None))
        for attr in ("_observe_fresh", "_dispatch_one", "_finish_capture", "pin")
    ):
        return None
    if not isinstance(getattr(session, "record", None), dict) or not isinstance(getattr(session, "state", None), dict):
        return None
    if not has_items or session.limit_reason():
        return None
    prev_state = session.state
    try:
        fresh0 = session._observe_fresh()
        if session.pin(fresh0) != session.identity or not fresh0.get("time", {}).get("paused"):
            return None
        if fresh0.get("action_revision") != (session.state.get("snapshot") or {}).get("action_revision"):
            with redirect_stdout(sys.stderr):
                session.refresh_full()
            if callable(getattr(runtime, "_refresh_map_if_available", None)):
                runtime._refresh_map_if_available(session)
            if callable(getattr(runtime, "_refresh_localization", None)):
                runtime._refresh_localization(session)
            fresh0 = session._observe_fresh()
            if session.pin(fresh0) != session.identity or not fresh0.get("time", {}).get("paused"):
                return None
    except Exception as exc:
        runtime._record_diag("fast_batch.begin_session", exc)
        return None
    return session, prev_state, fresh0


def _finalize_fast_session(
    runtime,
    session,
    prev_state,
    fresh0,
    executed_tuples,
    option_caches,
    *,
    clear_review_tag: str | None = None,
):
    """Commit ONE shared final capture and synchronize runtime flags/memory after fast dispatch."""
    if not executed_tuples:
        return
    with redirect_stdout(sys.stderr):
        session._finish_capture(executed_tuples, fresh0, 0, option_caches)
    if getattr(session, "enforce_setup_alerts", False) and isinstance(session.state, dict):
        session.state["enforce_setup_alerts"] = True
    if isinstance(session.state, dict):
        session.state["guard_mode"] = runtime.guard_mode
    if callable(getattr(runtime, "_refresh_map_if_available", None)):
        runtime._refresh_map_if_available(session)
    if callable(getattr(runtime, "_refresh_localization", None)):
        runtime._refresh_localization(session)
    if clear_review_tag:
        runtime._clear_territory_review(session, clear_review_tag)
    runtime._record_memory_transition(prev_state, session.state)


def build_wartime_tactical_brief(runtime, state):
    """Build an ultra-compact (~500B) inline wartime tactical brief for post-wait receipts so LLM skips extra inspect turns."""
    if not isinstance(state, dict):
        return None
    try:
        import campaign_guards as cg
        at_war_now = bool((((state.get("military") or {}).get("war_context") or {}).get("at_war")) or cg.at_war_ids(state))
    except Exception as exc:
        runtime._record_diag("wartime_brief.at_war_check", exc)
        at_war_now = bool(((state.get("military") or {}).get("war_context") or {}).get("at_war"))
    if not at_war_now:
        return None
    out = {}
    try:
        ft = extract_domain_detail(state, "military", filter_id="front_tactical")
        if isinstance(ft, dict) and ft.get("available"):
            empty_by_tgt = {}
            openings = []
            for row in (ft.get("front_provinces") or []):
                if not isinstance(row, dict):
                    continue
                idle_u = row.get("idle_units") or []
                if not idle_u:
                    continue
                adj_compact = []
                for e in (row.get("adj_enemies") or [])[:3]:
                    if not isinstance(e, dict) or not e.get("target"):
                        continue
                    tgt = int(e["target"])
                    vp = int(e.get("vp") or 0)
                    vis = e.get("visible_enemy_divisions")
                    flk = int(e.get("flank_dirs") or 1)
                    bp = (e.get("battle") or {}).get("progress_pct") if isinstance(e.get("battle"), dict) else None
                    entry = [tgt, vp, vis, flk]
                    if bp is not None:
                        entry.append(bp)
                    adj_compact.append(entry)
                    if e.get("empty_walkin") and not e.get("battle"):
                        eb = empty_by_tgt.setdefault(tgt, {"target": tgt, "vp": vp, "state": e.get("state"), "units": []})
                        for iu in idle_u:
                            uid = iu[0] if isinstance(iu, list) and iu else None
                            if uid and uid not in eb["units"] and len(eb["units"]) < 3:
                                eb["units"].append(uid)
                if adj_compact and len(openings) < 8:
                    openings.append({
                        "prov": row.get("prov"),
                        "idle": len(idle_u),
                        "enemies": adj_compact,
                    })
            if empty_by_tgt:
                ranked_e = sorted(empty_by_tgt.values(), key=lambda r: (-r["vp"], -len(r["units"]), r["target"]))[:6]
                out["empty_walkins"] = [{k: v for k, v in r.items() if v is not None} for r in ranked_e]
            if openings:
                out["front_openings_cols"] = ["target", "vp", "vis_divs", "flanks", "battle_pct?"]
                out["front_openings"] = openings
    except Exception as exc:
        runtime._record_diag("wartime_brief.front_tactical", exc)
    try:
        cap = hoi4_calculators.run_calculator(state, "capitulation_planner", game_root=runtime._resolve_map_game_root())
        if isinstance(cap, dict) and cap.get("available"):
            top_vps = cap.get("priority_targets") or cap.get("top_vp_targets") or []
            lim = cap.get("effective_surrender_limit")
            cur_s = cap.get("current_surrender_progress")
            if top_vps and isinstance(top_vps[0], dict):
                t0 = top_vps[0]
                proj = t0.get("cumulative_surrender_after") or t0.get("projected_surrender_after")
                imminent = bool(isinstance(proj, (int, float)) and isinstance(lim, (int, float)) and float(proj) >= float(lim))
                out["top_knockout_vp"] = {
                    "target_tag": cap.get("target_tag"),
                    "province": t0.get("province"),
                    "name": t0.get("name"),
                    "vp": t0.get("vp"),
                    **({"cur_surrender_pct": round(float(cur_s) * 100.0, 1)} if isinstance(cur_s, (int, float)) else {}),
                    **({"projected_after_pct": round(float(proj) * 100.0, 1)} if isinstance(proj, (int, float)) else {}),
                    **({"imminent_knockout": True} if imminent else {}),
                }
    except Exception as exc:
        runtime._record_diag("wartime_brief.capitulation_planner", exc)
    return out if out else None


def execute_fast_ops(runtime, op_specs):
    """Execute a sequence of simple validated native ops with ONE final capture() instead of N full captures.

    Each item in `op_specs`: dict(operation, parameter, secondary, unit?, reason?).
    Returns None on lightweight mock sessions lacking low-level dispatch hooks.
    """
    started = _begin_fast_session(runtime, has_items=bool(op_specs))
    if started is None:
        return None
    session, prev_state, fresh0 = started

    executed_tuples = []
    option_caches = {}
    step_records = []
    skipped = []
    ok = True
    for spec in op_specs:
        if session.limit_reason():
            skipped.append("budget_exhausted")
            break
        op = spec["operation"]
        param = int(spec.get("parameter", 0))
        sec = int(spec.get("secondary", 0))
        unit = spec.get("unit")
        reason = str(spec.get("reason") or f"macro_fast:{op}")
        try:
            fresh = fresh0 if not executed_tuples else session._observe_fresh()
            if session.pin(fresh) != session.identity or not fresh.get("time", {}).get("paused"):
                skipped.append(f"session_state_changed:{op}")
                ok = False
                break
            turn = session.record["actions"] + 1
            dec = {
                "operation": op,
                "parameter": param,
                "secondary": sec,
                "world": fresh["world"]["incarnation"],
                "action_revision": fresh["action_revision"],
                "reason": reason,
            }
            if unit:
                dec["unit"] = unit
            st, rec, hrs, intr = session._dispatch_one(
                turn, {"turn": turn, "decision": dec}, dec, op, param, sec, fresh
            )
            executed_tuples.append((st, rec, hrs, intr))
            if op in batch_helpers.OPTION_RECEIPT_FIELDS and rec.get("code") == "OK":
                rk, sk = batch_helpers.OPTION_RECEIPT_FIELDS[op]
                if rk in rec:
                    option_caches[sk] = rec[rk]
            step_records.append({
                "operation": op,
                "parameter": param,
                "secondary": sec,
                **({"unit": unit} if unit else {}),
                "status": "ok",
                "action_revision": rec.get("action_revision"),
            })
        except ValueError as exc:
            ok = False
            skipped.append(f"{op}_failed:{param},{sec}:{exc}")
            continue

    _finalize_fast_session(runtime, session, prev_state, fresh0, executed_tuples, option_caches)
    return {"ok": ok, "executed": step_records, "skipped": skipped, "captures_used": 1 if executed_tuples else 0}


def execute_leader_assign_fast(runtime, army_indices, used_leaders, pick_fn):
    """Execute N (military.army_leader_options -> military.army_leader_assign) pairs with ONE final capture()."""
    started = _begin_fast_session(runtime, has_items=bool(army_indices))
    if started is None:
        return None
    session, prev_state, fresh0 = started

    executed_tuples = []
    option_caches = {}
    step_records = []
    skipped = []
    for a_idx in army_indices:
        if session.limit_reason():
            skipped.append("budget_exhausted")
            break
        try:
            fresh = fresh0 if not executed_tuples else session._observe_fresh()
            q_turn = session.record["actions"] + 1
            q_dec = {
                "operation": "military.army_leader_options",
                "parameter": int(a_idx),
                "secondary": 0,
                "world": fresh["world"]["incarnation"],
                "action_revision": fresh["action_revision"],
                "reason": f"macro_fast_leader_quote:{a_idx}",
            }
            q_st, q_rec, q_h, q_int = session._dispatch_one(
                q_turn, {"turn": q_turn, "decision": q_dec}, q_dec, "military.army_leader_options", int(a_idx), 0, fresh
            )
            executed_tuples.append((q_st, q_rec, q_h, q_int))
            opts = q_rec.get("military") if isinstance(q_rec.get("military"), dict) else {}
            if q_rec.get("code") == "OK" and opts:
                option_caches["army_leader_options"] = opts
            step_records.append({"operation": "military.army_leader_options", "parameter": int(a_idx), "secondary": 0, "status": "ok"})
            cands = opts.get("candidates") if isinstance(opts, dict) else None
            if not isinstance(cands, list):
                skipped.append(f"army_leader_options_empty:army={a_idx}")
                continue
            best = pick_fn(cands, used_leaders)
            if best is None:
                skipped.append(f"no_eligible_free_general:army={a_idx}")
                continue
            b_idx = int(best["index"])
            b_ldr = best.get("leader") or {}
            b_id = str(b_ldr.get("id") or best.get("id") or "")
            if session.limit_reason():
                skipped.append("budget_exhausted")
                break
            fresh2 = session._observe_fresh()
            if session.pin(fresh2) != session.identity or not fresh2.get("time", {}).get("paused"):
                skipped.append(f"session_state_changed:army={a_idx}")
                break
            a_turn = session.record["actions"] + 1
            a_dec = {
                "operation": "military.army_leader_assign",
                "parameter": int(a_idx),
                "secondary": b_idx,
                "world": fresh2["world"]["incarnation"],
                "action_revision": fresh2["action_revision"],
                "reason": f"macro_fast_leader_assign:{a_idx}<-{b_idx}",
            }
            a_st, a_rec, a_h, a_int = session._dispatch_one(
                a_turn, {"turn": a_turn, "decision": a_dec}, a_dec, "military.army_leader_assign", int(a_idx), b_idx, fresh2
            )
            executed_tuples.append((a_st, a_rec, a_h, a_int))
            if b_id:
                used_leaders.add(b_id)
            step_records.append({
                "operation": "military.army_leader_assign",
                "parameter": int(a_idx),
                "secondary": b_idx,
                "leader_name": b_ldr.get("name"),
                "status": "ok",
            })
        except ValueError as exc:
            skipped.append(f"army_leader_assign_failed:army={a_idx}:{exc}")
            continue

    _finalize_fast_session(runtime, session, prev_state, fresh0, executed_tuples, option_caches)
    return {"executed": step_records, "skipped": skipped, "captures_used": 1 if executed_tuples else 0}


def execute_frontline_create_fast(runtime, army_indices, target_cid, target_tag, covered_sections, pick_fn, section_key_fn):
    """Execute N (military.frontline_options -> military.frontline_create) pairs with ONE final capture()."""
    started = _begin_fast_session(runtime, has_items=bool(army_indices))
    if started is None:
        return None
    session, prev_state, fresh0 = started

    executed_tuples = []
    option_caches = {}
    step_records = []
    skipped = []
    for a_idx in army_indices:
        if session.limit_reason():
            skipped.append("budget_exhausted")
            break
        try:
            fresh = fresh0 if not executed_tuples else session._observe_fresh()
            q_turn = session.record["actions"] + 1
            q_dec = {
                "operation": "military.frontline_options",
                "parameter": int(a_idx),
                "secondary": 0,
                "world": fresh["world"]["incarnation"],
                "action_revision": fresh["action_revision"],
                "reason": f"macro_fast_frontline_quote:{a_idx}",
            }
            q_st, q_rec, q_h, q_int = session._dispatch_one(
                q_turn, {"turn": q_turn, "decision": q_dec}, q_dec, "military.frontline_options", int(a_idx), 0, fresh
            )
            executed_tuples.append((q_st, q_rec, q_h, q_int))
            opts = q_rec.get("military") if isinstance(q_rec.get("military"), dict) else {}
            if q_rec.get("code") == "OK" and opts:
                option_caches["frontline_options"] = opts
            step_records.append({"operation": "military.frontline_options", "parameter": int(a_idx), "secondary": 0, "status": "ok"})
            if not isinstance(opts, dict) or not isinstance(opts.get("options"), list):
                skipped.append(f"frontline_options_empty:army={a_idx}")
                continue
            if opts.get("can_create") is False:
                skipped.append(f"frontline_create_not_allowed:army={a_idx}")
                continue
            chosen = pick_fn(opts, session.state, target_cid, target_tag, covered_sections)
            if chosen is None:
                skipped.append(f"no_uncovered_target_frontline:army={a_idx},target={target_tag or target_cid}")
                continue
            if session.limit_reason():
                skipped.append("budget_exhausted")
                break
            fresh2 = session._observe_fresh()
            if session.pin(fresh2) != session.identity or not fresh2.get("time", {}).get("paused"):
                skipped.append(f"session_state_changed:army={a_idx}")
                break
            c_turn = session.record["actions"] + 1
            c_idx = int(chosen["index"])
            c_dec = {
                "operation": "military.frontline_create",
                "parameter": int(a_idx),
                "secondary": c_idx,
                "world": fresh2["world"]["incarnation"],
                "action_revision": fresh2["action_revision"],
                "reason": f"macro_fast_frontline_create:{a_idx}->{c_idx}",
            }
            c_st, c_rec, c_h, c_int = session._dispatch_one(
                c_turn, {"turn": c_turn, "decision": c_dec}, c_dec, "military.frontline_create", int(a_idx), c_idx, fresh2
            )
            executed_tuples.append((c_st, c_rec, c_h, c_int))
            covered_sections.add(section_key_fn(chosen))
            step_records.append({
                "operation": "military.frontline_create",
                "parameter": int(a_idx),
                "secondary": c_idx,
                "target_country_id": target_cid,
                "target_tag": target_tag,
                "states": chosen.get("state_names", []),
                "status": "ok",
            })
        except ValueError as exc:
            skipped.append(f"frontline_create_failed:army={a_idx}:{exc}")
            continue

    created_any = any(s.get("operation") == "military.frontline_create" for s in step_records)
    _finalize_fast_session(
        runtime,
        session,
        prev_state,
        fresh0,
        executed_tuples,
        option_caches,
        clear_review_tag="macro.prepare_border_frontline" if created_any else None,
    )
    return {"executed": step_records, "skipped": skipped, "captures_used": 1 if executed_tuples else 0}


def execute_tactical_strike_fast(runtime, order_specs):
    """Execute N (order_options -> move/attack) pairs with ONE final capture() instead of N*2 full captures.

    Returns None when the session object is a lightweight mock lacking low-level dispatch hooks,
    allowing `tactical_strike_or_exploit` to seamlessly fall back to standard `_exec_action`.
    """
    started = _begin_fast_session(runtime, has_items=bool(order_specs))
    if started is None:
        return None
    session, prev_state, fresh0 = started

    executed_tuples = []
    option_caches = {}
    step_records = []
    skipped = []
    ok = True
    for spec in (order_specs or ()):
        if session.limit_reason():
            skipped.append("budget_exhausted")
            break
        uid = spec["unit"]
        prov = spec["from_province"]
        tgt = spec["target_province"]
        org_pct = spec["org_pct"]
        t_mode = spec["mode"]
        try:
            fresh = fresh0 if not executed_tuples else session._observe_fresh()
            if session.pin(fresh) != session.identity or not fresh.get("time", {}).get("paused"):
                skipped.append(f"session_state_changed:{uid}")
                ok = False
                break
            q_turn = session.record["actions"] + 1
            q_dec = {
                "operation": "military.order_options",
                "parameter": 0,
                "secondary": 0,
                "unit": uid,
                "world": fresh["world"]["incarnation"],
                "action_revision": fresh["action_revision"],
                "reason": f"macro_tactical_fast_quote:{uid}",
            }
            q_step, q_rec, q_h, q_int = session._dispatch_one(
                q_turn, {"turn": q_turn, "decision": q_dec}, q_dec, "military.order_options", 0, 0, fresh
            )
            executed_tuples.append((q_step, q_rec, q_h, q_int))
            opts = q_rec.get("military") if isinstance(q_rec.get("military"), dict) else {}
            if q_rec.get("code") == "OK" and opts:
                option_caches["ordinary_order_options"] = opts
            t_row = next(
                (r for r in (opts.get("options") or opts.get("targets") or []) if isinstance(r, dict) and r.get("target") == tgt),
                None,
            )
            if not t_row:
                skipped.append(f"target_not_adjacent:{uid}->{tgt}")
                continue
            can_move = t_row.get("legal_move") is True
            can_attack = t_row.get("legal_attack") is True
            chosen_op = None
            if t_mode == "move" and can_move:
                chosen_op = "military.move"
            elif t_mode == "attack" and can_attack:
                chosen_op = "military.attack"
            elif t_mode == "auto":
                chosen_op = "military.move" if can_move else ("military.attack" if can_attack else None)
            if not chosen_op:
                hint_msg = (
                    "enemy_tile_requires_attack_use_mode_auto_or_attack"
                    if (t_mode == "move" and can_attack)
                    else f"move={can_move}:attack={can_attack}"
                )
                skipped.append(f"order_not_legal:{uid}->{tgt}:{hint_msg}")
                continue
            if session.limit_reason():
                skipped.append("budget_exhausted")
                break
            fresh2 = session._observe_fresh()
            if session.pin(fresh2) != session.identity or not fresh2.get("time", {}).get("paused"):
                skipped.append(f"session_state_changed:{uid}")
                ok = False
                break
            a_turn = session.record["actions"] + 1
            a_dec = {
                "operation": chosen_op,
                "parameter": 0,
                "secondary": tgt,
                "unit": uid,
                "world": fresh2["world"]["incarnation"],
                "action_revision": fresh2["action_revision"],
                "reason": f"tactical_strike_or_exploit:{chosen_op}->{tgt}",
            }
            a_step, a_rec, a_h, a_int = session._dispatch_one(
                a_turn, {"turn": a_turn, "decision": a_dec}, a_dec, chosen_op, 0, tgt, fresh2
            )
            executed_tuples.append((a_step, a_rec, a_h, a_int))
            step_records.append({
                "operation": chosen_op,
                "parameter": 0,
                "secondary": tgt,
                "unit": uid,
                "from_province": prov,
                "org_pct": org_pct,
                "status": "ok",
                "action_revision": a_rec.get("action_revision"),
            })
        except ValueError as exc:
            ok = False
            skipped.append(f"fast_dispatch_failed:{uid}->{tgt}:{exc}")
            continue

    _finalize_fast_session(
        runtime,
        session,
        prev_state,
        fresh0,
        executed_tuples,
        option_caches,
        clear_review_tag="macro.tactical_strike_or_exploit" if step_records else None,
    )
    return {
        "ok": ok and bool(step_records),
        "executed": step_records,
        "skipped": skipped,
        "captures_used": 1 if executed_tuples else 0,
    }

"""Deterministic, non-cheating macro workflows over validated native HOI4 actions.

Provides `run_macro(runtime, macro_name, *, params=None, dry_run=False)` for 7
bounded operational workflows:
1. `organize_command_hierarchy`
2. `garrison_unguarded_ports`
3. `cover_wartime_frontlines`
4. `dismiss_non_decision_popups`
5. `apply_production_plan`
6. `prepare_border_frontline`
7. `assign_air_theater`

Never uses cheats, never selects focuses/techs/war targets for the LLM, and
supports `dry_run=True` to preview `planned_steps` without mutating state.
"""

import campaign_guards as cg
import hoi4_defines
import state_digest as sd

try:
    import economy_calculators
except ImportError:  # pragma: no cover - package import fallback
    from . import economy_calculators

try:
    import semantic_resolver
except ImportError:  # pragma: no cover - package import fallback
    from . import semantic_resolver

ZERO_REF = cg.ZERO_REF
VALID_MACROS = (
    "organize_command_hierarchy",
    "garrison_unguarded_ports",
    "cover_wartime_frontlines",
    "dismiss_non_decision_popups",
    "apply_production_plan",
    "prepare_border_frontline",
    "assign_air_theater",
    "tactical_strike_or_exploit",
    "resolve_peace_conference",
)


def _get_state(runtime):
    session = getattr(runtime, "session", None)
    state = getattr(session, "state", None)
    if not isinstance(state, dict):
        raise ValueError("NO_ACTIVE_SESSION_STATE")
    return state


def _exec_action(runtime, operation, parameter=0, secondary=0, **extra):
    if hasattr(runtime, "execute_action"):
        return runtime.execute_action(operation, parameter=parameter, secondary=secondary, **extra)
    if hasattr(runtime, "act_single"):
        payload = {"operation": operation, "parameter": parameter, "secondary": secondary, **extra}
        return runtime.act_single(payload)
    raise ValueError("RUNTIME_MISSING_EXECUTE_ACTION")


def _action_succeeded(res):
    if res is None:
        return True
    if not isinstance(res, dict):
        return True
    if res.get("ok") is False:
        return False
    status = str(res.get("status") or "").lower()
    if status in ("rejected", "locally_rejected", "failed_no_resend", "error", "client_error", "cancelled"):
        return False
    code = res.get("code")
    if code is not None and code != "OK" and status != "ok":
        return False
    return True


def _is_field_marshal(ldr):
    rank = str(ldr.get("rank") or "").strip().lower()
    if rank in ("field_marshal", "marshal"):
        return True
    if rank == "general":
        return False
    return ldr.get("rank_code") in (0, 2)


def _is_general(ldr):
    rank = str(ldr.get("rank") or "").strip().lower()
    if rank == "general":
        return True
    if rank in ("field_marshal", "marshal"):
        return False
    return ldr.get("rank_code") == 1


def _leader_skill_tuple(ldr, cand=None):
    cand = cand or {}
    attrs = ldr.get("attributes") or cand.get("attributes") or []
    attr_sum = sum(int(a.get("value") or 0) for a in attrs if isinstance(a, dict) and a.get("value") is not None)
    skill = int(ldr.get("skill") or cand.get("skill") or 0)
    return (skill, attr_sum)


def _leader_is_eligible(ldr, cand=None, *, used_ids=()):
    cand = cand or {}
    if cand.get("can_assign", True) is not True or cand.get("already_assigned") is True:
        return False
    ldr_id = str(ldr.get("id") or cand.get("id") or "")
    if ldr_id and ldr_id in used_ids:
        return False
    ref = str(ldr.get("assigned_army_ref") or cand.get("assigned_army_ref") or "")
    if ref and ref != ZERO_REF:
        return False
    cd_status = ldr.get("cooldown_status", cand.get("cooldown_status", "no_cooldown"))
    if cd_status != "no_cooldown":
        return False
    if ldr.get("in_cooldown") or cand.get("in_cooldown"):
        return False
    if ldr.get("is_sick") or ldr.get("sick") or cand.get("is_sick"):
        return False
    if ldr.get("is_wounded") or ldr.get("wounded") or cand.get("is_wounded"):
        return False
    return True


def _collect_assigned_leader_ids(state):
    mil = (state.get("military") or {}) if isinstance(state, dict) else {}
    used = set()
    for a in ((mil.get("armies") or {}).get("targets") or []):
        if isinstance(a, dict):
            lid = str(a.get("leader_ref") or a.get("leader") or "")
            if lid and lid != ZERO_REF:
                used.add(lid)
    for g in ((mil.get("army_groups") or {}).get("targets") or []):
        if isinstance(g, dict):
            lid = str(g.get("leader_ref") or "")
            if lid and lid != ZERO_REF:
                used.add(lid)
    for c in ((mil.get("commanders") or {}).get("targets") or []):
        if isinstance(c, dict) and isinstance(c.get("leader"), dict):
            ldr = c["leader"]
            ref = str(ldr.get("assigned_army_ref") or "")
            if ref and ref != ZERO_REF and ldr.get("id"):
                used.add(str(ldr["id"]))
    return used


def _compact_step_result(result):
    """Strip heavy alerts/domains from per-step receipts to keep macro responses <2 KB."""
    if not isinstance(result, dict):
        return result
    compact = {}
    for key in ("status", "code", "ok", "turn", "world", "action_revision", "stop_code", "error", "reason"):
        if key in result and result[key] is not None:
            compact[key] = result[key]
    date_obj = result.get("date")
    if isinstance(date_obj, dict) and date_obj.get("iso"):
        compact["date"] = date_obj["iso"]
    dispatched = result.get("dispatched")
    if isinstance(dispatched, list) and dispatched:
        compact["dispatched_status"] = dispatched[-1].get("status")
    return compact or result


def _step_record(op, param=0, sec=0, *, reason="", extra=None, result=None):
    rec = {"operation": op, "parameter": param, "secondary": sec}
    if reason:
        rec["reason"] = reason
    if extra:
        rec.update(extra)
    if result is not None:
        rec["result"] = _compact_step_result(result)
    return rec


def _run_organize_command_hierarchy(runtime, params, dry_run):
    state = _get_state(runtime)
    mil = state.get("military") or {}
    armies_cat = mil.get("armies") or {}
    groups_cat = mil.get("army_groups") or {}
    cmdrs_cat = mil.get("commanders") or {}

    if armies_cat.get("available") is False:
        return {
            "macro": "organize_command_hierarchy",
            "dry_run": dry_run,
            "ok": False,
            "error": "ARMIES_UNAVAILABLE",
            "planned_steps" if dry_run else "executed_steps": [],
            "skipped_reasons": ["military_armies_unavailable"],
            "summary": "Military armies domain is unavailable.",
        }

    sup_actions = set(armies_cat.get("supported_actions") or ())
    has_sup = bool(sup_actions)

    def _op_supported(op):
        return (not has_sup) or (op in sup_actions)

    planned = []
    executed = []
    skipped = []
    used_leaders = _collect_assigned_leader_ids(state)

    armies = [a for a in (armies_cat.get("targets") or []) if isinstance(a, dict) and a.get("index") is not None]
    groups = [g for g in (groups_cat.get("targets") or []) if isinstance(g, dict) and g.get("index") is not None]
    cmdrs = [c for c in (cmdrs_cat.get("targets") or []) if isinstance(c, dict) and isinstance(c.get("leader"), dict)]

    # 0. Optional auto-split of severely overloaded (>24 div) armies in ONE macro pass before grouping & assigning generals!
    auto_split = bool(params.get("auto_split_overcap", True))
    if auto_split and _op_supported("military.army_split_half"):
        split_guard = 0
        while split_guard < 8:
            over_a = next(
                (
                    a for a in armies
                    if (len(a.get("members") or []) if isinstance(a.get("members"), list) else int(a.get("members") or 0))
                    > int(a.get("max_divisions") or 24)
                ),
                None,
            )
            if over_a is None:
                break
            a_idx = int(over_a["index"])
            if dry_run:
                planned.append(_step_record("military.army_split_half", a_idx, 0, reason="split_overloaded_army_to_24_cap"))
                break
            s_res = _exec_action(runtime, "military.army_split_half", a_idx, 0, reason="macro_auto_split_overcap")
            if not _action_succeeded(s_res):
                skipped.append(f"army_split_half_failed:army={a_idx}")
                break
            executed.append(_step_record("military.army_split_half", a_idx, 0, result=s_res))
            split_guard += 1
            state = _get_state(runtime)
            mil = state.get("military") or {}
            armies = [a for a in ((mil.get("armies") or {}).get("targets") or []) if isinstance(a, dict) and a.get("index") is not None]
            groups = [g for g in ((mil.get("army_groups") or {}).get("targets") or []) if isinstance(g, dict) and g.get("index") is not None]
            cmdrs = [c for c in ((mil.get("commanders") or {}).get("targets") or []) if isinstance(c, dict) and isinstance(c.get("leader"), dict)]
            used_leaders.update(_collect_assigned_leader_ids(state))

    # 1. Army group creation & assignment for ungrouped armies.
    if groups_cat.get("available") is True:
        ungrouped = [
            a for a in armies
            if (a.get("members") or [])
            and (a.get("training") or {}).get("all_members_owned_flat", True) is not False
            and (a.get("parent_army_group_index") or 0) == 0
            and a.get("parent_army_group_ref") in (None, "", ZERO_REF)
        ]
        fm_cap_by_id = {
            str(c["leader"].get("id")): int(c["leader"].get("max_armies") or 5)
            for c in cmdrs
            if c["leader"].get("id") and _is_field_marshal(c["leader"])
        }
        group_slots = []
        for g in groups:
            lref = g.get("leader_ref")
            cap = fm_cap_by_id.get(str(lref), 5) if (lref and lref != ZERO_REF) else 5
            cnt = int(g.get("army_count") if g.get("army_count") is not None else len(g.get("army_indices") or []))
            group_slots.append({"index": int(g["index"]), "free": max(0, cap - cnt)})

        remaining_ungrouped = []
        if not dry_run:
            fast_asg = []
            for a in ungrouped:
                slot = next((gs for gs in group_slots if gs["free"] > 0), None)
                if slot is not None and _op_supported("military.army_group_assign"):
                    fast_asg.append({"operation": "military.army_group_assign", "parameter": int(a["index"]), "secondary": slot["index"], "reason": "assign_to_existing_group"})
                    slot["free"] -= 1
                else:
                    remaining_ungrouped.append(a)
            if fast_asg:
                fast_ops_fn = getattr(runtime, "execute_fast_ops", None)
                f_res = fast_ops_fn(fast_asg) if callable(fast_ops_fn) else None
                if isinstance(f_res, dict):
                    executed.extend(f_res.get("executed") or [])
                    skipped.extend(f_res.get("skipped") or [])
                else:
                    for op_s in fast_asg:
                        res = _exec_action(runtime, op_s["operation"], op_s["parameter"], op_s["secondary"])
                        if _action_succeeded(res):
                            executed.append(_step_record(op_s["operation"], op_s["parameter"], op_s["secondary"], result=res))
                        else:
                            skipped.append(f"army_group_assign_failed:army={op_s['parameter']},group={op_s['secondary']}")
        else:
            for a in ungrouped:
                slot = next((gs for gs in group_slots if gs["free"] > 0), None)
                if slot is not None and _op_supported("military.army_group_assign"):
                    a_idx = int(a["index"])
                    g_idx = slot["index"]
                    planned.append(_step_record("military.army_group_assign", a_idx, g_idx, reason="assign_to_existing_group"))
                    slot["free"] -= 1
                else:
                    remaining_ungrouped.append(a)

        if remaining_ungrouped:
            if _op_supported("military.army_group_create"):
                chunk_size = 5
                for off in range(0, len(remaining_ungrouped), chunk_size):
                    batch = remaining_ungrouped[off:off + chunk_size]
                    first_a = int(batch[0]["index"])
                    if dry_run:
                        pred_grp = max([int(g["index"]) for g in groups] + [0]) + 1 + (off // chunk_size)
                        planned.append(_step_record(
                            "military.army_group_create",
                            first_a,
                            0,
                            reason="create_army_group_for_ungrouped_armies",
                            extra={"predicted_group_index": pred_grp},
                        ))
                        if len(batch) > 1 and _op_supported("military.army_group_assign"):
                            for follow in batch[1:]:
                                planned.append(_step_record(
                                    "military.army_group_assign",
                                    int(follow["index"]),
                                    pred_grp,
                                    reason="assign_remaining_ungrouped_to_new_group",
                                ))
                    else:
                        before_ids = {int(g["index"]) for g in ((_get_state(runtime).get("military") or {}).get("army_groups") or {}).get("targets") or [] if isinstance(g, dict) and g.get("index") is not None}
                        res = _exec_action(runtime, "military.army_group_create", first_a, 0)
                        if not _action_succeeded(res):
                            skipped.append(f"army_group_create_failed:army={first_a}")
                            break
                        executed.append(_step_record("military.army_group_create", first_a, 0, result=res))
                        cur_state = _get_state(runtime)
                        cur_groups = [
                            g for g in (((cur_state.get("military") or {}).get("army_groups") or {}).get("targets") or [])
                            if isinstance(g, dict) and g.get("index") is not None
                        ]
                        new_grp = next((g for g in cur_groups if int(g["index"]) not in before_ids), None)
                        if new_grp is None:
                            new_grp = next(
                                (g for g in cur_groups if first_a in (g.get("army_indices") or [])),
                                cur_groups[-1] if cur_groups else None,
                            )
                        if new_grp is None:
                            skipped.append("army_group_create_no_visible_group")
                            break
                        new_g_idx = int(new_grp["index"])
                        if len(batch) > 1 and _op_supported("military.army_group_assign"):
                            for follow in batch[1:]:
                                f_idx = int(follow["index"])
                                r2 = _exec_action(runtime, "military.army_group_assign", f_idx, new_g_idx)
                                if _action_succeeded(r2):
                                    executed.append(_step_record("military.army_group_assign", f_idx, new_g_idx, result=r2))
                                else:
                                    skipped.append(f"army_group_assign_failed:army={f_idx},group={new_g_idx}")
            else:
                skipped.append("army_group_create_unsupported")
    else:
        skipped.append("army_groups_unavailable")

    # Refresh state references after group changes in live execution.
    if not dry_run:
        state = _get_state(runtime)
        mil = state.get("military") or {}
        armies = [a for a in ((mil.get("armies") or {}).get("targets") or []) if isinstance(a, dict) and a.get("index") is not None]
        groups = [g for g in ((mil.get("army_groups") or {}).get("targets") or []) if isinstance(g, dict) and g.get("index") is not None]
        cmdrs = [c for c in ((mil.get("commanders") or {}).get("targets") or []) if isinstance(c, dict) and isinstance(c.get("leader"), dict)]
        used_leaders.update(_collect_assigned_leader_ids(state))

    # 2. Assign free Field Marshals to unled army groups.
    unled_groups = [
        g for g in groups
        if g.get("leader_ref") in (None, "", ZERO_REF)
        and (int(g.get("army_count") or 0) > 0 or bool(g.get("army_indices")))
    ]
    if dry_run and not unled_groups:
        # Check planned army_group_create steps so dry_run also plans FM assignment for newly created groups.
        for stp in planned:
            if stp["operation"] == "military.army_group_create" and stp.get("predicted_group_index"):
                unled_groups.append({"index": stp["predicted_group_index"], "leader_ref": ZERO_REF, "army_count": 1})

    if unled_groups:
        if cmdrs_cat.get("available") is False or not _op_supported("military.army_group_leader_assign"):
            skipped.append("army_group_leader_assign_unavailable")
        else:
            free_fms = []
            for c in cmdrs:
                ldr = c["leader"]
                if _is_field_marshal(ldr) and _leader_is_eligible(ldr, c, used_ids=used_leaders):
                    free_fms.append((-_leader_skill_tuple(ldr, c)[0], -_leader_skill_tuple(ldr, c)[1], int(c["index"]), c))
            free_fms.sort()
            for g in unled_groups:
                g_idx = int(g["index"])
                if not free_fms:
                    skipped.append(f"no_free_field_marshal:group={g_idx}")
                    continue
                _, _, fm_idx, fm_obj = free_fms.pop(0)
                fm_id = str(fm_obj["leader"].get("id") or "")
                if fm_id:
                    used_leaders.add(fm_id)
                if dry_run:
                    planned.append(_step_record(
                        "military.army_group_leader_assign",
                        g_idx,
                        fm_idx,
                        reason="assign_free_field_marshal",
                        extra={"leader_name": fm_obj["leader"].get("name")},
                    ))
                else:
                    res = _exec_action(runtime, "military.army_group_leader_assign", g_idx, fm_idx)
                    if _action_succeeded(res):
                        executed.append(_step_record("military.army_group_leader_assign", g_idx, fm_idx, result=res))
                    else:
                        skipped.append(f"army_group_leader_assign_failed:group={g_idx},leader={fm_idx}")

    # 3. Assign free Generals to unled armies via military.army_leader_options -> military.army_leader_assign.
    unled_armies = [
        a for a in armies
        if (a.get("members") or [])
        and (a.get("training") or {}).get("all_members_owned_flat", a.get("eligible", True)) is not False
        and (a.get("leader_ref") if "leader_ref" in a else a.get("leader")) in (None, "", ZERO_REF)
    ]
    if unled_armies:
        if not (_op_supported("military.army_leader_options") and _op_supported("military.army_leader_assign")):
            skipped.append("army_leader_assign_unsupported")
        elif not dry_run and callable(getattr(runtime, "execute_leader_assign_fast", None)):
            fast_ldr = runtime.execute_leader_assign_fast(
                [int(a["index"]) for a in unled_armies],
                used_leaders,
                _pick_best_army_leader,
            )
            if isinstance(fast_ldr, dict):
                executed.extend(fast_ldr.get("executed") or [])
                skipped.extend(fast_ldr.get("skipped") or [])
            else:
                for a in unled_armies:
                    a_idx = int(a["index"])
                    opt_res = _exec_action(runtime, "military.army_leader_options", a_idx, 0)
                    if not _action_succeeded(opt_res):
                        skipped.append(f"army_leader_options_failed:army={a_idx}")
                        continue
                    executed.append(_step_record("military.army_leader_options", a_idx, 0, result=opt_res))
                    cur_state = _get_state(runtime)
                    opts = cur_state.get("army_leader_options") or {}
                    cands = opts.get("candidates") if isinstance(opts, dict) else None
                    if not isinstance(cands, list):
                        skipped.append(f"army_leader_options_empty:army={a_idx}")
                        continue
                    best = _pick_best_army_leader(cands, used_leaders)
                    if best is None:
                        skipped.append(f"no_eligible_free_general:army={a_idx}")
                        continue
                    b_idx = int(best["index"])
                    b_ldr = best.get("leader") or {}
                    b_id = str(b_ldr.get("id") or best.get("id") or "")
                    if b_id:
                        used_leaders.add(b_id)
                    asg_res = _exec_action(runtime, "military.army_leader_assign", a_idx, b_idx)
                    if _action_succeeded(asg_res):
                        executed.append(_step_record(
                            "military.army_leader_assign",
                            a_idx,
                            b_idx,
                            extra={"leader_name": b_ldr.get("name")},
                            result=asg_res,
                        ))
                    else:
                        skipped.append(f"army_leader_assign_failed:army={a_idx},cand={b_idx}")
        else:
            for a in unled_armies:
                a_idx = int(a["index"])
                if dry_run:
                    cached = state.get("army_leader_options")
                    if isinstance(cached, dict) and cached.get("army_index") == a_idx and isinstance(cached.get("candidates"), list):
                        best = _pick_best_army_leader(cached["candidates"], used_leaders)
                        if best is None:
                            skipped.append(f"no_eligible_free_general:army={a_idx}")
                            continue
                        b_idx = int(best["index"])
                        b_ldr = best.get("leader") or {}
                        b_id = str(b_ldr.get("id") or best.get("id") or "")
                        if b_id:
                            used_leaders.add(b_id)
                        planned.append(_step_record(
                            "military.army_leader_assign",
                            a_idx,
                            b_idx,
                            reason="assign_free_general_from_cached_options",
                            extra={"leader_name": b_ldr.get("name")},
                        ))
                    else:
                        planned.append(_step_record(
                            "military.army_leader_options",
                            a_idx,
                            0,
                            reason="query_army_leader_options_before_assign",
                        ))
                else:
                    opt_res = _exec_action(runtime, "military.army_leader_options", a_idx, 0)
                    if not _action_succeeded(opt_res):
                        skipped.append(f"army_leader_options_failed:army={a_idx}")
                        continue
                    executed.append(_step_record("military.army_leader_options", a_idx, 0, result=opt_res))
                    cur_state = _get_state(runtime)
                    opts = cur_state.get("army_leader_options") or {}
                    cands = opts.get("candidates") if isinstance(opts, dict) else None
                    if not isinstance(cands, list):
                        skipped.append(f"army_leader_options_empty:army={a_idx}")
                        continue
                    best = _pick_best_army_leader(cands, used_leaders)
                    if best is None:
                        skipped.append(f"no_eligible_free_general:army={a_idx}")
                        continue
                    b_idx = int(best["index"])
                    b_ldr = best.get("leader") or {}
                    b_id = str(b_ldr.get("id") or best.get("id") or "")
                    if b_id:
                        used_leaders.add(b_id)
                    asg_res = _exec_action(runtime, "military.army_leader_assign", a_idx, b_idx)
                    if _action_succeeded(asg_res):
                        executed.append(_step_record(
                            "military.army_leader_assign",
                            a_idx,
                            b_idx,
                            extra={"leader_name": b_ldr.get("name")},
                            result=asg_res,
                        ))
                    else:
                        skipped.append(f"army_leader_assign_failed:army={a_idx},cand={b_idx}")

    steps = planned if dry_run else executed
    ok = not any(s.startswith(("army_group_create_failed", "army_group_leader_assign_failed", "army_leader_assign_failed")) for s in skipped)
    summary = (
        f"{'Planned' if dry_run else 'Executed'} {len(steps)} command-hierarchy step(s)"
        + (f"; skipped={len(skipped)}" if skipped else "")
    )
    return {
        "macro": "organize_command_hierarchy",
        "dry_run": dry_run,
        "ok": ok,
        "planned_steps" if dry_run else "executed_steps": steps,
        "skipped_reasons": skipped,
        "summary": summary,
    }


def _pick_best_army_leader(candidates, used_leaders):
    eligible = []
    for c in candidates:
        if not isinstance(c, dict) or c.get("index") is None:
            continue
        ldr = c.get("leader") if isinstance(c.get("leader"), dict) else {}
        if not _leader_is_eligible(ldr, c, used_ids=used_leaders):
            continue
        # Only assign Generals (rank_code == 1) to regular armies if rank is known; skip Field Marshals.
        if _is_field_marshal(ldr) and not _is_general(ldr):
            continue
        sk, attr_sum = _leader_skill_tuple(ldr, c)
        eligible.append((0 if _is_general(ldr) else 1, -sk, -attr_sum, int(c["index"]), c))
    if not eligible:
        return None
    eligible.sort()
    return eligible[0][4]


def _fallback_unguarded_coastal_ports(state):
    """Scan runtime map ports directly when wartime-gated `find_unguarded_coastal_ports` returns None (e.g. pre-war)."""
    if not isinstance(state, dict):
        return None
    m = state.get("map") if isinstance(state.get("map"), dict) else None
    if not m or m.get("available") is not True or not isinstance(m.get("provinces"), list):
        return None
    own = cg.own_country_id(state)
    if not own:
        return None
    present_counts = {}
    incoming_counts = {}
    for u in ((state.get("military") or {}).get("units") or []):
        if not isinstance(u, dict):
            continue
        p = u.get("province")
        d = u.get("destination")
        if isinstance(p, int) and p > 0:
            present_counts[p] = present_counts.get(p, 0) + 1
        if isinstance(d, int) and d > 0 and d != p:
            incoming_counts[d] = incoming_counts.get(d, 0) + 1

    unguarded = []
    en_route_count = 0
    for row in m["provinces"]:
        if not isinstance(row, dict) or row.get("c") != own or row.get("port") is not True:
            continue
        pid = row.get("id")
        if not isinstance(pid, int) or pid <= 0:
            continue
        if present_counts.get(pid, 0) > 0:
            continue
        if incoming_counts.get(pid, 0) > 0:
            en_route_count += 1
            continue
        sid = row.get("s")
        if isinstance(sid, int) and sid > 0:
            unguarded.append((int(row.get("vp") or 0), pid, sid))
    if not unguarded and en_route_count == 0:
        return None
    unguarded.sort(key=lambda x: (-x[0], x[1]))
    seen_states = set()
    states_set = []
    for _, _, sid in unguarded:
        if sid not in seen_states:
            seen_states.add(sid)
            states_set.append(sid)
    return {
        "count": len(unguarded),
        "en_route_count": en_route_count,
        "recommended_area_defense_states": states_set[:16],
    }


def _run_garrison_unguarded_ports(runtime, params, dry_run):
    state = _get_state(runtime)
    mil = state.get("military") or {}
    armies_cat = mil.get("armies") or {}
    targets = [a for a in (armies_cat.get("targets") or []) if isinstance(a, dict) and a.get("index") is not None]

    army_index = params.get("army_index")
    if army_index is None or isinstance(army_index, bool) or not isinstance(army_index, int):
        non_front = [
            {
                "index": int(a["index"]),
                "members": len(a.get("members") or []),
                "has_area_defense": cg.army_task_summary(a)["has_area_defense"],
                "has_fallback": cg.army_task_summary(a)["has_fallback"],
            }
            for a in targets
            if not cg.army_task_summary(a)["has_frontline"]
        ]
        return {
            "macro": "garrison_unguarded_ports",
            "dry_run": dry_run,
            "ok": False,
            "error": "ARMY_INDEX_REQUIRED",
            "candidate_armies": non_front,
            "planned_steps" if dry_run else "executed_steps": [],
            "skipped_reasons": ["army_index_missing_must_explicitly_select_non_frontline_army"],
            "summary": f"army_index is required (candidates without frontline: {[x['index'] for x in non_front]}).",
        }

    army = next((a for a in targets if int(a["index"]) == army_index), None)
    if army is None:
        return {
            "macro": "garrison_unguarded_ports",
            "dry_run": dry_run,
            "ok": False,
            "error": f"ARMY_NOT_FOUND:{army_index}",
            "planned_steps" if dry_run else "executed_steps": [],
            "skipped_reasons": [f"army_not_found:{army_index}"],
            "summary": f"Army {army_index} not found.",
        }

    if cg.army_task_summary(army)["has_frontline"]:
        return {
            "macro": "garrison_unguarded_ports",
            "dry_run": dry_run,
            "ok": False,
            "error": "ARMY_HAS_ACTIVE_FRONTLINE",
            "planned_steps" if dry_run else "executed_steps": [],
            "skipped_reasons": [f"army_{army_index}_has_active_frontline_refusing_reassignment"],
            "summary": f"Refused: Army {army_index} holds an active frontline; pass a dedicated garrison army.",
        }

    sup = set(armies_cat.get("supported_actions") or ())
    if sup and "military.area_defense_create" not in sup:
        return {
            "macro": "garrison_unguarded_ports",
            "dry_run": dry_run,
            "ok": False,
            "error": "AREA_DEFENSE_UNSUPPORTED",
            "planned_steps" if dry_run else "executed_steps": [],
            "skipped_reasons": ["military.area_defense_create_unsupported"],
            "summary": "military.area_defense_create is not in supported_actions.",
        }

    max_states = int(params.get("max_states", 4))
    if max_states < 1:
        max_states = 1
    settings_mask = int(params.get("settings_mask", 6))
    if (settings_mask & ~0x1FE) != 0 or settings_mask <= 0:
        return {
            "macro": "garrison_unguarded_ports",
            "dry_run": dry_run,
            "ok": False,
            "error": "INVALID_SETTINGS_MASK",
            "planned_steps" if dry_run else "executed_steps": [],
            "skipped_reasons": [f"invalid_settings_mask:{settings_mask}"],
            "summary": f"Invalid settings_mask={settings_mask} (allowed bits 0x1FE; e.g. 6=VP|PORTS).",
        }

    port_info = cg.find_unguarded_coastal_ports(state) or _fallback_unguarded_coastal_ports(state)
    if not port_info or not port_info.get("recommended_area_defense_states"):
        reason = (
            "all_empty_ports_have_en_route_reinforcements"
            if port_info and port_info.get("en_route_count", 0) > 0
            else "no_unguarded_coastal_ports"
        )
        return {
            "macro": "garrison_unguarded_ports",
            "dry_run": dry_run,
            "ok": True,
            "planned_steps" if dry_run else "executed_steps": [],
            "skipped_reasons": [reason],
            "summary": f"No unguarded coastal ports requiring area defense ({reason}).",
        }

    raw_states = [int(s) for s in port_info["recommended_area_defense_states"]]
    raw_excl = params.get("exclude_frontline_states", True)
    if raw_excl is None:
        exclude_frontline = True
    elif isinstance(raw_excl, bool):
        exclude_frontline = raw_excl
    elif isinstance(raw_excl, str) and raw_excl.strip().lower() in ("true", "1", "yes", "on", "false", "0", "no", "off"):
        exclude_frontline = raw_excl.strip().lower() in ("true", "1", "yes", "on")
    else:
        return {
            "macro": "garrison_unguarded_ports",
            "dry_run": dry_run,
            "ok": False,
            "error": "INVALID_EXCLUDE_FRONTLINE_STATES_BOOL",
            "planned_steps" if dry_run else "executed_steps": [],
            "skipped_reasons": ["invalid_exclude_frontline_states"],
            "summary": "exclude_frontline_states must be a boolean.",
        }
    excluded_front_states = []
    if exclude_frontline:
        try:
            import strategic_planner as _sp
            front_sids = {int(s) for s in (_sp.active_frontline_state_ids(state) or ()) if str(s).isdigit()}
        except Exception:
            front_sids = set()
        if front_sids:
            excluded_front_states = [s for s in raw_states if s in front_sids]
            raw_states = [s for s in raw_states if s not in front_sids]
    if not raw_states:
        return {
            "macro": "garrison_unguarded_ports",
            "dry_run": dry_run,
            "ok": True,
            "planned_steps" if dry_run else "executed_steps": [],
            "excluded_contested_front_states": excluded_front_states,
            "skipped_reasons": ["all_candidate_port_states_on_active_land_frontline"],
            "summary": (
                f"Skipped area_defense on contested land-front coastal state(s) {excluded_front_states} "
                "(hold them with frontline armies instead, or pass exclude_frontline_states=false)."
            ),
        }

    target_states = raw_states[:max_states]
    step_extra = {"states": target_states}
    if dry_run:
        steps = [_step_record("military.area_defense_create", army_index, settings_mask, reason="garrison_unguarded_ports", extra=step_extra)]
        return {
            "macro": "garrison_unguarded_ports",
            "dry_run": True,
            "ok": True,
            "planned_steps": steps,
            "skipped_reasons": [],
            **({"excluded_contested_front_states": excluded_front_states} if excluded_front_states else {}),
            "summary": f"Planned area defense for army {army_index} (mask={settings_mask}) on states {target_states}.",
        }

    res = _exec_action(runtime, "military.area_defense_create", army_index, settings_mask, states=target_states)
    ok = _action_succeeded(res)
    executed = [_step_record("military.area_defense_create", army_index, settings_mask, extra=step_extra, result=res)] if ok else []
    skipped = [] if ok else [f"area_defense_create_failed:army={army_index}"]
    return {
        "macro": "garrison_unguarded_ports",
        "dry_run": False,
        "ok": ok,
        "executed_steps": executed,
        "skipped_reasons": skipped,
        **({"excluded_contested_front_states": excluded_front_states} if excluded_front_states else {}),
        "summary": (
            f"Assigned army {army_index} to garrison unguarded port states {target_states} (mask={settings_mask})."
            if ok else f"Failed to create area defense for army {army_index}."
        ),
    }


def _run_cover_wartime_frontlines(runtime, params, dry_run):
    state = _get_state(runtime)
    army_indices = params.get("army_indices")
    if (
        not isinstance(army_indices, list)
        or not army_indices
        or any(isinstance(x, bool) or not isinstance(x, int) for x in army_indices)
    ):
        return {
            "macro": "cover_wartime_frontlines",
            "dry_run": dry_run,
            "ok": False,
            "error": "ARMY_INDICES_REQUIRED",
            "planned_steps" if dry_run else "executed_steps": [],
            "skipped_reasons": ["army_indices_list_of_ints_required"],
            "summary": "army_indices (non-empty list of army index integers) is required.",
        }

    mil = state.get("military") or {}
    war_ids = cg.at_war_ids(state)
    at_war = bool(war_ids or (mil.get("war_context") or {}).get("at_war"))
    if not at_war:
        return {
            "macro": "cover_wartime_frontlines",
            "dry_run": dry_run,
            "ok": False,
            "error": "NOT_AT_WAR",
            "planned_steps" if dry_run else "executed_steps": [],
            "skipped_reasons": ["not_at_war"],
            "summary": "Country is not at war; wartime frontline coverage skipped.",
        }

    armies_cat = mil.get("armies") or {}
    sup = set(armies_cat.get("supported_actions") or ())
    if sup and not ({"military.frontline_options", "military.frontline_create"} <= sup):
        return {
            "macro": "cover_wartime_frontlines",
            "dry_run": dry_run,
            "ok": False,
            "error": "FRONTLINE_ACTIONS_UNSUPPORTED",
            "planned_steps" if dry_run else "executed_steps": [],
            "skipped_reasons": ["frontline_actions_unsupported"],
            "summary": "military.frontline_options / frontline_create not supported.",
        }

    by_idx = {int(a["index"]): a for a in (armies_cat.get("targets") or []) if isinstance(a, dict) and a.get("index") is not None}

    # Track already covered (front_ref, section) pairs so armies spread out instead of stacking.
    covered_sections = set()
    for a in by_idx.values():
        for r in ((a.get("frontline_roots") or {}).get("orders") or []):
            if isinstance(r, dict) and r.get("front_ref") is not None:
                covered_sections.add(_section_key(r))

    planned = []
    executed = []
    skipped = []
    seen_armies = set()

    for raw_idx in army_indices:
        a_idx = int(raw_idx)
        if a_idx in seen_armies:
            continue
        seen_armies.add(a_idx)
        army = by_idx.get(a_idx)
        if army is None:
            skipped.append(f"army_not_found:{a_idx}")
            continue
        if cg.army_task_summary(army)["has_frontline"]:
            skipped.append(f"army_{a_idx}_already_has_frontline")
            continue
        trn = army.get("training") or {}
        if trn.get("enabled") or trn.get("until_trained"):
            skipped.append(f"army_{a_idx}_exercising_stop_training_first")
            continue

        if dry_run:
            cached = state.get("frontline_options")
            if isinstance(cached, dict) and cached.get("army_index") == a_idx and isinstance(cached.get("options"), list):
                chosen = _pick_wartime_frontline_option(cached, state, war_ids, covered_sections)
                if chosen is None:
                    skipped.append(f"no_uncovered_real_enemy_frontline:army={a_idx}")
                    continue
                covered_sections.add(_section_key(chosen))
                planned.append(_step_record(
                    "military.frontline_create",
                    a_idx,
                    int(chosen["index"]),
                    reason="assign_uncovered_wartime_frontline",
                    extra={"states": chosen.get("state_names", [])},
                ))
            else:
                planned.append(_step_record(
                    "military.frontline_options",
                    a_idx,
                    0,
                    reason="query_frontline_options_for_wartime_assignment",
                ))
            continue

        opt_res = _exec_action(runtime, "military.frontline_options", a_idx, 0)
        if not _action_succeeded(opt_res):
            skipped.append(f"frontline_options_failed:army={a_idx}")
            continue
        executed.append(_step_record("military.frontline_options", a_idx, 0, result=opt_res))
        cur_state = _get_state(runtime)
        opts = cur_state.get("frontline_options")
        if not isinstance(opts, dict) or not isinstance(opts.get("options"), list):
            skipped.append(f"frontline_options_empty:army={a_idx}")
            continue
        if opts.get("can_create") is False:
            skipped.append(f"frontline_create_not_allowed:army={a_idx}")
            continue
        chosen = _pick_wartime_frontline_option(opts, cur_state, war_ids, covered_sections)
        if chosen is None:
            skipped.append(f"no_uncovered_real_enemy_frontline:army={a_idx}")
            continue
        covered_sections.add(_section_key(chosen))
        c_res = _exec_action(runtime, "military.frontline_create", a_idx, int(chosen["index"]))
        if _action_succeeded(c_res):
            executed.append(_step_record(
                "military.frontline_create",
                a_idx,
                int(chosen["index"]),
                extra={"states": chosen.get("state_names", [])},
                result=c_res,
            ))
        else:
            skipped.append(f"frontline_create_failed:army={a_idx},opt={chosen['index']}")

    steps = planned if dry_run else executed
    ok = not any(s.startswith(("frontline_options_failed", "frontline_create_failed")) for s in skipped)
    return {
        "macro": "cover_wartime_frontlines",
        "dry_run": dry_run,
        "ok": ok,
        "planned_steps" if dry_run else "executed_steps": steps,
        "skipped_reasons": skipped,
        "summary": f"{'Planned' if dry_run else 'Executed'} {len(steps)} wartime frontline step(s).",
    }


def _section_key(opt):
    if opt.get("front_ref") is not None:
        return ("ref", opt.get("front_ref"), opt.get("section"))
    provs = tuple(sorted(p for p in (opt.get("provinces") or []) if isinstance(p, int)))
    if provs:
        return ("provs", provs)
    return ("opt", opt.get("index"))


def _pick_wartime_frontline_option(raw_opts, state, war_ids, covered_sections):
    enriched = sd.enrich_cached_option_payload("frontline_options", raw_opts, state)
    cands = []
    for o in (enriched.get("options") or []):
        if not isinstance(o, dict) or o.get("index") is None:
            continue
        if o.get("faces_real_enemy") is not True:
            continue
        ctrls = o.get("land_adjacent_controllers")
        if war_ids and isinstance(ctrls, list) and ctrls:
            if not any(int(c.get("country_id") or 0) in war_ids for c in ctrls if isinstance(c, dict)):
                continue
        sec_key = _section_key(o)
        already_cov = bool(o.get("already_assigned_armies")) or (sec_key in covered_sections)
        if already_cov:
            continue
        cands.append((
            -int(o.get("province_count") or len(o.get("provinces") or [])),
            -int(o.get("war_edge_count") or 0),
            int(o["index"]),
            o,
        ))
    if not cands:
        return None
    cands.sort()
    return cands[0][3]


def _run_dismiss_non_decision_popups(runtime, params, dry_run):
    state = _get_state(runtime)
    events = state.get("events") or {}
    if events.get("available") is False:
        return {
            "macro": "dismiss_non_decision_popups",
            "dry_run": dry_run,
            "ok": False,
            "error": "EVENTS_UNAVAILABLE",
            "planned_steps" if dry_run else "executed_steps": [],
            "skipped_reasons": ["events_unavailable"],
            "summary": "Events domain is unavailable.",
        }
    if events.get("dismiss_popup_available") is False:
        return {
            "macro": "dismiss_non_decision_popups",
            "dry_run": dry_run,
            "ok": False,
            "error": "DISMISS_POPUP_UNAVAILABLE",
            "planned_steps" if dry_run else "executed_steps": [],
            "skipped_reasons": ["dismiss_popup_unavailable"],
            "summary": "events.dismiss_popup is unavailable.",
        }

    raw_popups = events.get("popups") if isinstance(events.get("popups"), list) else []
    seen_ids = set()
    to_dismiss = []
    skipped = []
    for p in raw_popups:
        if not isinstance(p, dict):
            continue
        pid = p.get("id")
        if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
            continue
        if p.get("can_accept") is True:
            skipped.append(f"kept_acceptable_diplomatic_popup:{pid}")
            continue
        if pid in seen_ids:
            continue
        seen_ids.add(pid)
        to_dismiss.append((pid, str(p.get("title") or p.get("kind") or "")))

    if not to_dismiss:
        if not skipped:
            skipped.append("no_non_decision_popups")
        return {
            "macro": "dismiss_non_decision_popups",
            "dry_run": dry_run,
            "ok": True,
            "planned_steps" if dry_run else "executed_steps": [],
            "skipped_reasons": skipped,
            "summary": "No non-decision popups to dismiss.",
        }

    if dry_run:
        planned = [
            _step_record("events.dismiss_popup", pid, 0, reason="dismiss_informational_popup", extra={"title": title})
            for pid, title in to_dismiss
        ]
        return {
            "macro": "dismiss_non_decision_popups",
            "dry_run": True,
            "ok": True,
            "planned_steps": planned,
            "skipped_reasons": skipped,
            "summary": f"Planned dismissal of {len(planned)} non-decision popup(s).",
        }

    executed = []
    ok = True
    for pid, title in to_dismiss:
        res = _exec_action(runtime, "events.dismiss_popup", pid, 0)
        if _action_succeeded(res):
            executed.append(_step_record("events.dismiss_popup", pid, 0, extra={"title": title}, result=res))
        else:
            ok = False
            skipped.append(f"dismiss_popup_failed:{pid}")
    return {
        "macro": "dismiss_non_decision_popups",
        "dry_run": False,
        "ok": ok,
        "executed_steps": executed,
        "skipped_reasons": skipped,
        "summary": f"Dismissed {len(executed)} non-decision popup(s).",
    }


def _macro_error(macro_name, dry_run, error_code, skipped_reasons, summary):
    return {
        "macro": macro_name,
        "dry_run": dry_run,
        "ok": False,
        "error": error_code,
        "planned_steps" if dry_run else "executed_steps": [],
        "skipped_reasons": list(skipped_reasons),
        "summary": summary,
    }


def _run_apply_production_plan(runtime, params, dry_run):
    state = _get_state(runtime)
    prod = state.get("production") or {}
    if prod.get("available") is False:
        return _macro_error(
            "apply_production_plan",
            dry_run,
            "PRODUCTION_UNAVAILABLE",
            ["production_unavailable"],
            "Production domain is unavailable.",
        )
    lines = [ln for ln in (prod.get("lines") or []) if isinstance(ln, dict) and ln.get("line") is not None]
    if not lines:
        return _macro_error(
            "apply_production_plan",
            dry_run,
            "NO_PRODUCTION_LINES",
            ["no_production_lines"],
            "No active military production lines found.",
        )

    assignments = params.get("assignments")
    use_calc = bool(params.get("use_calculator"))
    has_assignments = isinstance(assignments, dict) and bool(assignments)
    if assignments is not None and not isinstance(assignments, dict):
        return _macro_error(
            "apply_production_plan",
            dry_run,
            "INVALID_ASSIGNMENTS",
            ["assignments_must_be_dict"],
            "assignments must be a dict mapping line index or equipment name to target factories.",
        )
    if has_assignments and use_calc:
        return _macro_error(
            "apply_production_plan",
            dry_run,
            "CONFLICTING_PRODUCTION_PLAN_INPUTS",
            ["conflicting_assignments_and_use_calculator"],
            "Provide either assignments or use_calculator=True, not both.",
        )
    if not has_assignments and not use_calc:
        return _macro_error(
            "apply_production_plan",
            dry_run,
            "PRODUCTION_ASSIGNMENTS_REQUIRED",
            ["assignments_or_use_calculator_required"],
            "Either non-empty assignments dict or use_calculator=True is required.",
        )

    by_line = {int(ln["line"]): ln for ln in lines}
    target_by_line = {}
    skipped = []

    if use_calc:
        calc = economy_calculators.calculate_production_allocator(state, params=params)
        if not isinstance(calc, dict) or calc.get("available") is False:
            reason = (calc.get("reason") if isinstance(calc, dict) else None) or "PRODUCTION_ALLOCATOR_UNAVAILABLE"
            return _macro_error(
                "apply_production_plan",
                dry_run,
                str(reason),
                [str(reason).lower()],
                f"Production allocator unavailable: {reason}.",
            )
        for act_row in (calc.get("suggested_actions") or []):
            if not isinstance(act_row, dict):
                continue
            l_idx = act_row.get("parameter")
            t_fac = act_row.get("secondary")
            if isinstance(l_idx, int) and not isinstance(l_idx, bool) and l_idx in by_line:
                line_cap = hoi4_defines.max_mil_factories_per_line(state, line=by_line[l_idx])
                if isinstance(t_fac, int) and not isinstance(t_fac, bool) and 0 <= t_fac <= line_cap:
                    target_by_line[l_idx] = t_fac
    else:
        loc_idx = semantic_resolver._build_loc_index(semantic_resolver._loc_entries(state))
        line_cands = semantic_resolver._production_line_candidates(state, loc_idx)
        for raw_key, raw_fac in assignments.items():
            if isinstance(raw_fac, bool) or not isinstance(raw_fac, int) or raw_fac < 0:
                return _macro_error(
                    "apply_production_plan",
                    dry_run,
                    "INVALID_FACTORY_TARGET",
                    [f"invalid_factory_target:{raw_key}={raw_fac}"],
                    f"Target factory count for {raw_key!r} must be a non-negative integer.",
                )
            if isinstance(raw_key, int) and not isinstance(raw_key, bool):
                l_idx = raw_key
                if l_idx not in by_line:
                    return _macro_error(
                        "apply_production_plan",
                        dry_run,
                        "PRODUCTION_LINE_NOT_FOUND",
                        [f"line_not_found:{l_idx}"],
                        f"Production line {l_idx} not found.",
                    )
            elif isinstance(raw_key, str) and raw_key.strip().isdigit() and int(raw_key.strip()) in by_line:
                l_idx = int(raw_key.strip())
            elif isinstance(raw_key, str):
                try:
                    l_idx, _ = semantic_resolver._resolve_from_catalog("production.assign", "parameter", raw_key, line_cands)
                except ValueError as exc:
                    return _macro_error(
                        "apply_production_plan",
                        dry_run,
                        "PRODUCTION_LINE_RESOLUTION_FAILED",
                        [str(exc)],
                        str(exc),
                    )
                if l_idx not in by_line:
                    return _macro_error(
                        "apply_production_plan",
                        dry_run,
                        "PRODUCTION_LINE_NOT_FOUND",
                        [f"line_not_found:{raw_key}"],
                        f"Production line {raw_key!r} not found.",
                    )
            else:
                return _macro_error(
                    "apply_production_plan",
                    dry_run,
                    "INVALID_LINE_KEY",
                    [f"invalid_line_key:{raw_key!r}"],
                    f"Invalid production line key {raw_key!r}.",
                )
            line_cap = hoi4_defines.max_mil_factories_per_line(state, line=by_line[l_idx])
            if raw_fac > line_cap:
                return _macro_error(
                    "apply_production_plan",
                    dry_run,
                    "INVALID_FACTORY_TARGET",
                    [f"invalid_factory_target:{raw_key}={raw_fac}"],
                    f"Target factory count for {raw_key!r} must be an integer in 0..{line_cap}.",
                )
            target_by_line[l_idx] = raw_fac

    final_by_line = {
        idx: int(ln.get("requested_factories") or 0)
        for idx, ln in by_line.items()
    }
    for l_idx, t_fac in target_by_line.items():
        final_by_line[l_idx] = t_fac

    total_mil = prod.get("military_factories")
    if isinstance(total_mil, bool) or not isinstance(total_mil, int):
        avail_mil = prod.get("available_military_factories")
        if isinstance(avail_mil, int) and not isinstance(avail_mil, bool):
            total_mil = sum(int(ln.get("requested_factories") or 0) for ln in lines) + avail_mil
        else:
            total_mil = None
    total_requested_after = sum(final_by_line.values())
    if total_mil is not None and total_requested_after > total_mil:
        return _macro_error(
            "apply_production_plan",
            dry_run,
            "TOTAL_FACTORIES_EXCEEDED",
            [f"requested={total_requested_after}_exceeds_total_mil={total_mil}"],
            f"Requested {total_requested_after} military factories exceeds total_military_factories={total_mil}.",
        )

    changes = []
    for l_idx, t_fac in sorted(target_by_line.items()):
        ln = by_line[l_idx]
        cur_fac = int(ln.get("requested_factories") or 0)
        delta = t_fac - cur_fac
        if delta == 0 and t_fac > 0:
            skipped.append(f"unchanged:line={l_idx}")
            continue
        eq_name = str(ln.get("equipment") or ln.get("name") or "")
        changes.append((delta, l_idx, cur_fac, t_fac, eq_name, ln.get("line_id")))

    # Order deletions (t_fac == 0, descending index) first, then decreases, then increases.
    changes.sort(key=lambda item: (0 if item[3] == 0 else (1 if item[0] < 0 else 2), -item[1] if item[3] == 0 else item[0], item[1]))

    if not changes:
        if not skipped:
            skipped.append("no_production_changes_needed")
        return {
            "macro": "apply_production_plan",
            "dry_run": dry_run,
            "ok": True,
            "planned_steps" if dry_run else "executed_steps": [],
            "skipped_reasons": skipped,
            "summary": "Production lines already match target allocation.",
        }

    if dry_run:
        planned = [
            _step_record(
                "production.assign",
                l_idx,
                t_fac,
                reason="delete_line" if t_fac == 0 else ("decrease_factories" if delta < 0 else "increase_factories"),
                extra={"equipment": eq_name, "current_factories": cur_fac, "delta": delta},
            )
            for delta, l_idx, cur_fac, t_fac, eq_name, _lid in changes
        ]
        return {
            "macro": "apply_production_plan",
            "dry_run": True,
            "ok": True,
            "planned_steps": planned,
            "skipped_reasons": skipped,
            "summary": f"Planned {len(planned)} production.assign step(s) (deletions & decreases before increases).",
        }

    executed = []
    ok = True
    for delta, l_idx, cur_fac, t_fac, eq_name, line_id in changes:
        cur_idx = l_idx
        if line_id:
            live_lines = (((getattr(getattr(runtime, "session", None), "state", None) or {}).get("production") or {}).get("lines")) or []
            live_match = next((x for x in live_lines if isinstance(x, dict) and x.get("line_id") == line_id and isinstance(x.get("line"), int)), None)
            if live_match is not None:
                cur_idx = int(live_match["line"])
        res = _exec_action(runtime, "production.assign", cur_idx, t_fac)
        if _action_succeeded(res):
            executed.append(_step_record(
                "production.assign",
                cur_idx,
                t_fac,
                extra={"equipment": eq_name, "current_factories": cur_fac, "delta": delta},
                result=res,
            ))
        else:
            ok = False
            skipped.append(f"production_assign_failed:line={cur_idx}")
            break
    return {
        "macro": "apply_production_plan",
        "dry_run": False,
        "ok": ok,
        "executed_steps": executed,
        "skipped_reasons": skipped,
        "summary": f"Executed {len(executed)} production.assign step(s).",
    }


def _resolve_target_country(state, params):
    """Resolve `(target_country_id, target_tag)` from diplomacy.targets / map.countries."""
    raw_cid = params.get("target_country_id")
    raw_tag = params.get("target_tag")
    if raw_cid is not None and (isinstance(raw_cid, bool) or not isinstance(raw_cid, int) or raw_cid <= 0):
        raise ValueError("INVALID_TARGET_COUNTRY_ID")

    dip = ((state.get("politics") or {}).get("diplomacy")) or {}
    targets = [t for t in (dip.get("targets") or []) if isinstance(t, dict)]
    mp_countries = ((state.get("map") or {}).get("countries"))

    id_to_tag = {}
    for t in targets:
        if isinstance(t.get("country_id"), int) and t.get("tag"):
            id_to_tag[t["country_id"]] = str(t["tag"]).upper()
    if isinstance(mp_countries, dict):
        for k, v in mp_countries.items():
            cid = int(k) if str(k).isdigit() else (k if isinstance(k, int) and not isinstance(k, bool) else None)
            if cid is not None and isinstance(v, str) and v.strip():
                id_to_tag.setdefault(cid, v.strip().upper())

    if raw_cid is not None:
        resolved_tag = str(raw_tag).strip().upper() if isinstance(raw_tag, str) and raw_tag.strip() else id_to_tag.get(raw_cid)
        return raw_cid, resolved_tag

    if not isinstance(raw_tag, str) or not raw_tag.strip():
        raise ValueError("TARGET_COUNTRY_REQUIRED")

    loc_idx = semantic_resolver._build_loc_index(semantic_resolver._loc_entries(state))
    cands = semantic_resolver._country_candidates(state, loc_idx, role="target")
    cid, label = semantic_resolver._resolve_from_catalog("prepare_border_frontline", "target_tag", raw_tag, cands)
    resolved_tag = id_to_tag.get(cid) or (raw_tag.strip().upper() if len(raw_tag.strip()) <= 4 else label)
    return cid, resolved_tag


def _pick_target_frontline_option(raw_opts, state, target_cid, target_tag, covered_sections):
    enriched = sd.enrich_cached_option_payload("frontline_options", raw_opts, state)
    target_tag_up = str(target_tag).upper() if target_tag else None
    cands = []
    for o in (enriched.get("options") or []):
        if not isinstance(o, dict) or o.get("index") is None:
            continue
        sec_key = _section_key(o)
        if bool(o.get("already_assigned_armies")) or (sec_key in covered_sections):
            continue

        matched_edges = 0
        matched = False
        for c in (o.get("land_adjacent_controllers") or []):
            if not isinstance(c, dict):
                continue
            cid = c.get("country_id")
            ctag = str(c.get("tag") or "").upper() if c.get("tag") else None
            if (target_cid is not None and cid == target_cid) or (target_tag_up and ctag == target_tag_up):
                matched = True
                matched_edges += int(c.get("edge_count") or 1)
        if not matched:
            opt_cid = o.get("controller") if o.get("controller") is not None else o.get("country_id")
            opt_tag = str(o.get("tag") or o.get("target_tag") or "").upper()
            if (target_cid is not None and opt_cid == target_cid) or (target_tag_up and opt_tag == target_tag_up):
                matched = True
                matched_edges = 1
        if not matched:
            continue

        cands.append((
            -matched_edges,
            -int(o.get("province_count") or len(o.get("provinces") or [])),
            int(o["index"]),
            o,
        ))
    if not cands:
        return None
    cands.sort()
    return cands[0][3]


def _run_prepare_border_frontline(runtime, params, dry_run):
    state = _get_state(runtime)
    army_indices = params.get("army_indices")
    if (
        not isinstance(army_indices, list)
        or not army_indices
        or any(isinstance(x, bool) or not isinstance(x, int) for x in army_indices)
    ):
        return _macro_error(
            "prepare_border_frontline",
            dry_run,
            "ARMY_INDICES_REQUIRED",
            ["army_indices_list_of_ints_required"],
            "army_indices (non-empty list of army index integers) is required.",
        )

    try:
        target_cid, target_tag = _resolve_target_country(state, params)
    except ValueError as exc:
        msg = str(exc)
        err = msg.split(":", 1)[0] if ":" in msg else msg
        return _macro_error(
            "prepare_border_frontline",
            dry_run,
            err,
            [msg],
            f"Could not resolve target country: {msg}.",
        )

    mil = state.get("military") or {}
    armies_cat = mil.get("armies") or {}
    if armies_cat.get("available") is False:
        return _macro_error(
            "prepare_border_frontline",
            dry_run,
            "ARMIES_UNAVAILABLE",
            ["military_armies_unavailable"],
            "Military armies domain is unavailable.",
        )
    sup = set(armies_cat.get("supported_actions") or ())
    if sup and not ({"military.frontline_options", "military.frontline_create"} <= sup):
        return _macro_error(
            "prepare_border_frontline",
            dry_run,
            "FRONTLINE_ACTIONS_UNSUPPORTED",
            ["frontline_actions_unsupported"],
            "military.frontline_options / frontline_create not supported.",
        )

    by_idx = {
        int(a["index"]): a
        for a in (armies_cat.get("targets") or [])
        if isinstance(a, dict) and a.get("index") is not None
    }
    covered_sections = set()
    for a in by_idx.values():
        for r in ((a.get("frontline_roots") or {}).get("orders") or []):
            if isinstance(r, dict) and r.get("front_ref") is not None:
                covered_sections.add(_section_key(r))

    planned = []
    executed = []
    skipped = []
    seen_armies = set()

    eligible_live_armies = []
    for raw_idx in army_indices:
        a_idx = int(raw_idx)
        if a_idx in seen_armies:
            continue
        seen_armies.add(a_idx)
        army = by_idx.get(a_idx)
        if army is None:
            skipped.append(f"army_not_found:{a_idx}")
            continue
        if cg.army_task_summary(army)["has_frontline"]:
            skipped.append(f"army_{a_idx}_already_has_frontline")
            continue
        trn = army.get("training") or {}
        if trn.get("enabled") or trn.get("until_trained"):
            skipped.append(f"army_{a_idx}_exercising_stop_training_first")
            continue

        if dry_run:
            cached = state.get("frontline_options")
            if isinstance(cached, dict) and cached.get("army_index") == a_idx and isinstance(cached.get("options"), list):
                chosen = _pick_target_frontline_option(cached, state, target_cid, target_tag, covered_sections)
                if chosen is None:
                    skipped.append(f"no_uncovered_target_frontline:army={a_idx},target={target_tag or target_cid}")
                    continue
                covered_sections.add(_section_key(chosen))
                planned.append(_step_record(
                    "military.frontline_create",
                    a_idx,
                    int(chosen["index"]),
                    reason="assign_border_frontline",
                    extra={"target_country_id": target_cid, "target_tag": target_tag, "states": chosen.get("state_names", [])},
                ))
            else:
                planned.append(_step_record(
                    "military.frontline_options",
                    a_idx,
                    0,
                    reason="query_frontline_options_for_target_border",
                    extra={"target_country_id": target_cid, "target_tag": target_tag},
                ))
            continue
        eligible_live_armies.append(a_idx)

    if not dry_run and eligible_live_armies:
        fast_fl_fn = getattr(runtime, "execute_frontline_create_fast", None)
        fast_fl = (
            fast_fl_fn(eligible_live_armies, target_cid, target_tag, covered_sections, _pick_target_frontline_option, _section_key)
            if callable(fast_fl_fn)
            else None
        )
        if isinstance(fast_fl, dict):
            executed.extend(fast_fl.get("executed") or [])
            skipped.extend(fast_fl.get("skipped") or [])
        else:
            for a_idx in eligible_live_armies:
                opt_res = _exec_action(runtime, "military.frontline_options", a_idx, 0)
                if not _action_succeeded(opt_res):
                    skipped.append(f"frontline_options_failed:army={a_idx}")
                    continue
                executed.append(_step_record("military.frontline_options", a_idx, 0, result=opt_res))
                cur_state = _get_state(runtime)
                opts = cur_state.get("frontline_options")
                if not isinstance(opts, dict) or not isinstance(opts.get("options"), list):
                    skipped.append(f"frontline_options_empty:army={a_idx}")
                    continue
                if opts.get("can_create") is False:
                    skipped.append(f"frontline_create_not_allowed:army={a_idx}")
                    continue
                chosen = _pick_target_frontline_option(opts, cur_state, target_cid, target_tag, covered_sections)
                if chosen is None:
                    skipped.append(f"no_uncovered_target_frontline:army={a_idx},target={target_tag or target_cid}")
                    continue
                covered_sections.add(_section_key(chosen))
                c_res = _exec_action(runtime, "military.frontline_create", a_idx, int(chosen["index"]))
                if _action_succeeded(c_res):
                    executed.append(_step_record(
                        "military.frontline_create",
                        a_idx,
                        int(chosen["index"]),
                        extra={"target_country_id": target_cid, "target_tag": target_tag, "states": chosen.get("state_names", [])},
                        result=c_res,
                    ))
                else:
                    skipped.append(f"frontline_create_failed:army={a_idx},opt={chosen['index']}")

    steps = planned if dry_run else executed
    ok = not any(s.startswith(("frontline_options_failed", "frontline_create_failed")) for s in skipped)
    return {
        "macro": "prepare_border_frontline",
        "dry_run": dry_run,
        "ok": ok,
        "target_country_id": target_cid,
        "target_tag": target_tag,
        "planned_steps" if dry_run else "executed_steps": steps,
        "skipped_reasons": skipped,
        "summary": f"{'Planned' if dry_run else 'Executed'} {len(steps)} border frontline step(s) toward {target_tag or target_cid}.",
    }


_AIR_MISSION_MAP = {
    "air_superiority": (1, "air_superiority"),
    "superiority": (1, "air_superiority"),
    1: (1, "air_superiority"),
    "interception": (4, "interception"),
    "intercept": (4, "interception"),
    4: (4, "interception"),
}


def _is_wing_idle(w):
    if w.get("training"):
        return False
    has_region = bool(w.get("assigned_region") or w.get("region"))
    has_mission = (
        int(w.get("mission_mask") or 0) > 0
        or bool((w.get("air_superiority") or {}).get("enabled"))
        or bool((w.get("interception") or {}).get("enabled"))
    )
    return (not has_region) or (not has_mission)


def _is_fighter_wing(w):
    air_sup = w.get("air_superiority") if isinstance(w.get("air_superiority"), dict) else {}
    if air_sup.get("can_enable") is True or air_sup.get("enabled") is True:
        return True
    if (int(w.get("supported_mission_mask") or 0) & 1) != 0:
        return True
    label = " ".join(
        str(w.get(k) or "") for k in ("archetype", "equipment", "type", "name")
    ).lower()
    return "fighter" in label


def _run_assign_air_theater(runtime, params, dry_run):
    state = _get_state(runtime)
    air = (state.get("military") or {}).get("air") or {}
    if air.get("available") is not True:
        return _macro_error(
            "assign_air_theater",
            dry_run,
            "AIR_UNAVAILABLE",
            ["air_domain_unavailable"],
            "Military air domain is unavailable.",
        )

    region_id = params.get("region_id")
    if isinstance(region_id, bool) or not isinstance(region_id, int) or region_id <= 0:
        return _macro_error(
            "assign_air_theater",
            dry_run,
            "REGION_ID_REQUIRED",
            ["positive_integer_region_id_required"],
            "region_id (positive integer strategic air region ID) is required.",
        )

    raw_missions = params.get("missions")
    if raw_missions is None:
        raw_missions = ["air_superiority"]
    if not isinstance(raw_missions, list) or not raw_missions:
        return _macro_error(
            "assign_air_theater",
            dry_run,
            "INVALID_AIR_MISSIONS",
            ["missions_must_be_nonempty_list"],
            "missions must be a non-empty list of 'air_superiority'/'interception' or 1/4.",
        )
    parsed_missions = []
    seen_bits = set()
    for m in raw_missions:
        key = m.strip().lower() if isinstance(m, str) else (m if not isinstance(m, bool) else None)
        entry = _AIR_MISSION_MAP.get(key)
        if entry is None:
            return _macro_error(
                "assign_air_theater",
                dry_run,
                "INVALID_AIR_MISSIONS",
                [f"unsupported_mission:{m!r}"],
                f"Unsupported air mission {m!r}; use 'air_superiority' (1) or 'interception' (4).",
            )
        if entry[0] not in seen_bits:
            seen_bits.add(entry[0])
            parsed_missions.append(entry)

    all_wings = [w for w in (air.get("wings") or []) if isinstance(w, dict) and w.get("id")]
    wing_by_id = {w["id"]: w for w in all_wings}

    raw_wings = params.get("wing_ids")
    skipped = []
    selected_wings = []
    if isinstance(raw_wings, str):
        selector = raw_wings.strip().lower()
        if selector == "idle_all":
            selected_wings = [w for w in all_wings if _is_wing_idle(w)]
        elif selector == "idle_fighters":
            selected_wings = [w for w in all_wings if _is_wing_idle(w) and _is_fighter_wing(w)]
        else:
            return _macro_error(
                "assign_air_theater",
                dry_run,
                "INVALID_WING_SELECTOR",
                [f"invalid_wing_selector:{raw_wings!r}"],
                "wing_ids must be a list of wing hex IDs, 'idle_fighters', or 'idle_all'.",
            )
    elif isinstance(raw_wings, list) and raw_wings and all(isinstance(x, str) and x.strip() for x in raw_wings):
        seen_w = set()
        for wid in raw_wings:
            if wid in seen_w:
                continue
            seen_w.add(wid)
            w = wing_by_id.get(wid)
            if w is None:
                skipped.append(f"wing_not_found:{wid}")
            else:
                selected_wings.append(w)
    else:
        return _macro_error(
            "assign_air_theater",
            dry_run,
            "WING_IDS_REQUIRED",
            ["wing_ids_required"],
            "wing_ids must be a non-empty list of wing IDs, 'idle_fighters', or 'idle_all'.",
        )

    if not selected_wings:
        if not skipped:
            skipped.append("no_matching_wings")
        return {
            "macro": "assign_air_theater",
            "dry_run": dry_run,
            "ok": True,
            "region_id": region_id,
            "planned_steps" if dry_run else "executed_steps": [],
            "skipped_reasons": skipped,
            "summary": "No eligible air wings matched selection.",
        }

    sup = set(air.get("supported_actions") or ())
    if sup and not ({"air.region_options", "air.assign_region", "air.mission_enable"} <= sup):
        return _macro_error(
            "assign_air_theater",
            dry_run,
            "AIR_ACTIONS_UNSUPPORTED",
            ["air_actions_unsupported"],
            "Required air actions (region_options, assign_region, mission_enable) not supported.",
        )

    planned = []
    executed = []
    ok = True

    for w in selected_wings:
        wid = w["id"]
        cur_region = w.get("assigned_region") if "assigned_region" in w else w.get("region")
        already_in_region = (cur_region == region_id)

        if dry_run:
            can_reach_region = already_in_region
            if not already_in_region:
                cached = state.get("air_region_options")
                if (
                    isinstance(cached, dict)
                    and cached.get("wing_id") == wid
                    and cached.get("complete") is True
                    and isinstance(cached.get("regions"), list)
                ):
                    reg_row = next((r for r in cached["regions"] if isinstance(r, dict) and r.get("id") == region_id), None)
                    if not reg_row or reg_row.get("can_assign") is not True:
                        skipped.append(f"region_not_eligible:wing={wid},region={region_id}")
                        continue
                    can_reach_region = True
                    planned.append(_step_record(
                        "air.assign_region", 0, region_id, reason="assign_air_region", extra={"unit": wid}
                    ))
                else:
                    can_reach_region = True
                    planned.append(_step_record(
                        "air.region_options", 0, 0, reason="query_air_region_options", extra={"unit": wid}
                    ))
                    planned.append(_step_record(
                        "air.assign_region", 0, region_id, reason="assign_air_region_if_eligible", extra={"unit": wid}
                    ))
            if can_reach_region:
                for bit, m_key in parsed_missions:
                    m_obj = w.get(m_key) if isinstance(w.get(m_key), dict) else {}
                    if m_obj.get("enabled") is True:
                        skipped.append(f"mission_already_enabled:wing={wid},mission={m_key}")
                        continue
                    if already_in_region and m_obj.get("can_enable") is not True:
                        skipped.append(f"mission_not_eligible:wing={wid},mission={m_key}")
                        continue
                    planned.append(_step_record(
                        "air.mission_enable", 0, bit, reason=f"enable_{m_key}", extra={"unit": wid, "mission": m_key}
                    ))
            continue

        cur_wing = w
        if not already_in_region:
            opt_res = _exec_action(runtime, "air.region_options", 0, 0, unit=wid)
            if not _action_succeeded(opt_res):
                ok = False
                skipped.append(f"air_region_options_failed:wing={wid}")
                continue
            executed.append(_step_record("air.region_options", 0, 0, extra={"unit": wid}, result=opt_res))
            cur_state = _get_state(runtime)
            opts = cur_state.get("air_region_options")
            if not isinstance(opts, dict) or opts.get("wing_id") not in (None, wid) or opts.get("complete") is False:
                regs = []
            else:
                regs = opts.get("regions") if isinstance(opts.get("regions"), list) else []
            reg_row = next((r for r in regs if isinstance(r, dict) and r.get("id") == region_id), None)
            if not reg_row or reg_row.get("can_assign") is not True:
                skipped.append(f"region_not_eligible:wing={wid},region={region_id}")
                continue
            asg_res = _exec_action(runtime, "air.assign_region", 0, region_id, unit=wid)
            if not _action_succeeded(asg_res):
                ok = False
                skipped.append(f"air_assign_region_failed:wing={wid},region={region_id}")
                continue
            executed.append(_step_record("air.assign_region", 0, region_id, extra={"unit": wid}, result=asg_res))
            cur_state = _get_state(runtime)
            refreshed_wings = (((cur_state.get("military") or {}).get("air") or {}).get("wings")) or []
            cur_wing = next((rw for rw in refreshed_wings if isinstance(rw, dict) and rw.get("id") == wid), cur_wing)

        for bit, m_key in parsed_missions:
            m_obj = cur_wing.get(m_key) if isinstance(cur_wing.get(m_key), dict) else {}
            if m_obj.get("enabled") is True:
                skipped.append(f"mission_already_enabled:wing={wid},mission={m_key}")
                continue
            if m_obj.get("can_enable") is not True:
                skipped.append(f"mission_not_eligible:wing={wid},mission={m_key}")
                continue
            m_res = _exec_action(runtime, "air.mission_enable", 0, bit, unit=wid)
            if _action_succeeded(m_res):
                executed.append(_step_record(
                    "air.mission_enable", 0, bit, extra={"unit": wid, "mission": m_key}, result=m_res
                ))
            else:
                ok = False
                skipped.append(f"air_mission_enable_failed:wing={wid},mission={m_key}")

    steps = planned if dry_run else executed
    return {
        "macro": "assign_air_theater",
        "dry_run": dry_run,
        "ok": ok,
        "region_id": region_id,
        "planned_steps" if dry_run else "executed_steps": steps,
        "skipped_reasons": skipped,
        "summary": f"{'Planned' if dry_run else 'Executed'} {len(steps)} air theater step(s) in region {region_id}.",
    }


def _run_tactical_strike_or_exploit(runtime, params, dry_run):
    """Fast single-capture multi-unit breakthrough walk-in (`military.move`) or assault (`military.attack`) onto 1 or more target provinces."""
    if any(k in params for k in ("waypoints", "route_action", "reclaim_on_arrival")):
        import land_routes
        return land_routes.run(runtime, params, dry_run)
    state = _get_state(runtime)
    default_mode = str(params.get("mode") or "auto").strip().lower()
    if default_mode not in ("auto", "move", "attack"):
        return {
            "macro": "tactical_strike_or_exploit",
            "dry_run": dry_run,
            "ok": False,
            "error": "INVALID_MODE",
            "planned_steps" if dry_run else "executed_steps": [],
            "skipped_reasons": [f"invalid_mode:{default_mode}"],
            "summary": "mode must be 'auto', 'move', or 'attack'.",
        }
    min_org_pct = float(params.get("min_org_pct", 30.0))
    army_filter = params.get("army_index")
    from_provs_filter = set(int(p) for p in (params.get("from_provinces") or []) if isinstance(p, int))
    explicit_units = params.get("units")

    # Build normalized list of target specs (supports single target_province OR multi-target blitz via target_provinces/orders)
    raw_orders = params.get("orders")
    raw_targets = params.get("target_provinces")
    target_specs = []
    if isinstance(raw_orders, list) and raw_orders:
        for row in raw_orders[:12]:
            if not isinstance(row, dict):
                continue
            tp = row.get("target_province") if row.get("target_province") is not None else row.get("target")
            if isinstance(tp, bool) or not isinstance(tp, int) or not 1 <= tp <= 100000:
                continue
            rm = str(row.get("mode") or default_mode).strip().lower()
            if rm not in ("auto", "move", "attack"):
                rm = default_mode
            target_specs.append({
                "target": tp,
                "mode": rm,
                "max_units": max(1, min(24, int(row.get("max_units", params.get("max_units_per_target", 2))))),
                "units": row.get("units"),
            })
    elif isinstance(raw_targets, list) and raw_targets:
        per_t = max(1, min(6, int(params.get("max_units_per_target", 2))))
        for tp in raw_targets[:12]:
            if not isinstance(tp, bool) and isinstance(tp, int) and 1 <= tp <= 100000:
                target_specs.append({"target": tp, "mode": default_mode, "max_units": per_t, "units": None})
    else:
        target = params.get("target_province")
        if target is None:
            target = params.get("target")
        if not isinstance(target, bool) and isinstance(target, int) and 1 <= target <= 100000:
            target_specs.append({
                "target": target,
                "mode": default_mode,
                "max_units": max(1, min(24, int(params.get("max_units", 6)))),
                "units": explicit_units,
            })

    if not target_specs:
        return {
            "macro": "tactical_strike_or_exploit",
            "dry_run": dry_run,
            "ok": False,
            "error": "TARGET_PROVINCE_REQUIRED",
            "planned_steps" if dry_run else "executed_steps": [],
            "skipped_reasons": ["integer_target_province_required"],
            "summary": "Pass integer target_province (1..100000), target_provinces=[...], or orders=[...].",
        }

    total_unit_cap = max(1, min(24, int(params.get("max_units", 24 if len(target_specs) > 1 else 6))))
    raw_wait_h = params.get("wait_hours")
    wait_hours = max(0, min(72, int(raw_wait_h))) if (isinstance(raw_wait_h, int) and not isinstance(raw_wait_h, bool) and raw_wait_h > 0) else 0
    mil = state.get("military") or {}
    all_units = [u for u in (mil.get("units") or []) if isinstance(u, dict) and u.get("id")]
    armies = ((mil.get("armies") or {}).get("targets") or [])
    army_by_id = {a.get("id"): a.get("index") for a in armies if isinstance(a, dict) and a.get("id")}
    mp = state.get("map") if isinstance(state.get("map"), dict) else {}
    prov_adj = {}
    for p in (mp.get("provinces") or []):
        if isinstance(p, dict) and p.get("id"):
            nbs = set()
            for e in (p.get("e") or []):
                nb = int(e[0]) if isinstance(e, list) and e else (int(e) if isinstance(e, int) else 0)
                if nb > 0:
                    nbs.add(nb)
            prov_adj[int(p["id"])] = nbs

    edge_hint_by_pair = {}
    for e in (mil.get("ordinary_movement_options") or []):
        if isinstance(e, dict) and e.get("target") and e.get("unit"):
            edge_hint_by_pair[(e["unit"], int(e["target"]))] = e

    used_units = set()
    order_specs = []
    skipped = []
    for tspec in target_specs:
        if len(order_specs) >= total_unit_cap:
            break
        target = tspec["target"]
        t_mode = tspec["mode"]
        t_max = min(tspec["max_units"], total_unit_cap - len(order_specs))
        t_explicit = tspec["units"] if isinstance(tspec["units"], list) and tspec["units"] else (explicit_units if len(target_specs) == 1 else None)

        adj_provs = set(prov_adj.get(target) or ())
        for (u_id, e_tgt), e_row in edge_hint_by_pair.items():
            if e_tgt == target and e_row.get("from"):
                adj_provs.add(int(e_row["from"]))

        candidates = []
        for u in all_units:
            uid = u["id"]
            if uid in used_units:
                continue
            if isinstance(t_explicit, list) and t_explicit and uid not in t_explicit:
                continue
            a_idx = army_by_id.get(((u.get("exercise") or {}).get("army") or {}).get("id"))
            if army_filter is not None and a_idx != int(army_filter):
                continue
            u_prov = int(u.get("province") or 0)
            if from_provs_filter and u_prov not in from_provs_filter:
                continue
            if not t_explicit and adj_provs and u_prov not in adj_provs and (uid, target) not in edge_hint_by_pair:
                continue
            if int(u.get("destination") or 0) > 0 or int((u.get("combat") or {}).get("memberships") or 0) > 0:
                skipped.append(f"unit_busy:{uid}")
                continue
            ready = u.get("readiness") if isinstance(u.get("readiness"), dict) else {}
            org_pct = (float(ready.get("organization_ratio_raw") or 0) / 1000.0) if ready.get("available") else 100.0
            if org_pct < min_org_pct:
                skipped.append(f"unit_low_org:{uid}:{round(org_pct, 1)}%")
                continue
            candidates.append((u_prov, org_pct, uid))

        # Spread selection across distinct origin provinces first for multi-direction flanking, highest org first
        by_prov = {}
        for prov, org_pct, uid in sorted(candidates, key=lambda x: (-x[1], x[2])):
            by_prov.setdefault(prov, []).append((prov, org_pct, uid))
        prov_keys = sorted(by_prov.keys())
        picked_for_t = 0
        while prov_keys and picked_for_t < t_max:
            next_keys = []
            for pk in prov_keys:
                if picked_for_t >= t_max:
                    break
                prov, org_pct, uid = by_prov[pk].pop(0)
                used_units.add(uid)
                order_specs.append({
                    "unit": uid,
                    "from_province": prov,
                    "target_province": target,
                    "org_pct": round(org_pct, 1),
                    "mode": t_mode,
                })
                picked_for_t += 1
                if by_prov[pk]:
                    next_keys.append(pk)
            prov_keys = next_keys

    primary_target = target_specs[0]["target"]
    targets_list = [ts["target"] for ts in target_specs]
    if not order_specs:
        return {
            "macro": "tactical_strike_or_exploit",
            "dry_run": dry_run,
            "ok": False,
            "error": "NO_ELIGIBLE_ADJACENT_IDLE_UNITS",
            "target_province": primary_target,
            **({"target_provinces": targets_list} if len(targets_list) > 1 else {}),
            "planned_steps" if dry_run else "executed_steps": [],
            "skipped_reasons": skipped[:12] or ["no_idle_adjacent_units_found"],
            "summary": f"No eligible idle divisions adjacent to target province(s) {targets_list} (min_org_pct={min_org_pct}).",
        }

    if dry_run:
        planned = []
        for spec in order_specs:
            uid = spec["unit"]
            tgt = spec["target_province"]
            t_mode = spec["mode"]
            hint = edge_hint_by_pair.get((uid, tgt)) or {}
            op_guess = "military.move" if (t_mode == "move" or (t_mode == "auto" and hint.get("legal_move") is True)) else "military.attack"
            planned.append(_step_record("military.order_options", 0, 0, reason=f"quote_{uid}", extra={"unit": uid}))
            planned.append(_step_record(op_guess, 0, tgt, reason=f"tactical_strike_or_exploit:{t_mode}", extra={"unit": uid, "from_province": spec["from_province"], "org_pct": spec["org_pct"]}))
        return {
            "macro": "tactical_strike_or_exploit",
            "dry_run": True,
            "ok": True,
            "target_province": primary_target,
            **({"target_provinces": targets_list} if len(targets_list) > 1 else {}),
            "mode": default_mode,
            "units_ordered": len(order_specs),
            "planned_steps": planned,
            "skipped_reasons": skipped[:12],
            "summary": f"Planned {len(order_specs)} unit(s) onto province(s) {targets_list} (mode={default_mode}).",
        }

    # Fast single-capture path on real PlayerSession (1 full capture total instead of N*2!)
    fast_used = False
    executed = []
    ok = True
    fast_fn = getattr(runtime, "execute_tactical_strike_fast", None)
    fast_res = fast_fn(order_specs) if callable(fast_fn) else None
    if isinstance(fast_res, dict):
        fast_used = True
        executed = list(fast_res.get("executed") or [])
        skipped.extend(fast_res.get("skipped") or [])
        if fast_res.get("ok") is False:
            ok = False
    else:
        for spec in order_specs:
            uid = spec["unit"]
            prov = spec["from_province"]
            tgt = spec["target_province"]
            org_pct = spec["org_pct"]
            t_mode = spec["mode"]
            q_res = _exec_action(runtime, "military.order_options", 0, 0, unit=uid, reason=f"macro_tactical_quote:{uid}")
            if not _action_succeeded(q_res):
                skipped.append(f"order_options_failed:{uid}")
                continue
            cur_state = _get_state(runtime)
            opts = cur_state.get("ordinary_order_options") if isinstance(cur_state.get("ordinary_order_options"), dict) else {}
            t_row = next((r for r in (opts.get("options") or opts.get("targets") or []) if isinstance(r, dict) and r.get("target") == tgt), None)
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
                hint_msg = "enemy_tile_requires_attack_use_mode_auto_or_attack" if (t_mode == "move" and can_attack) else f"move={can_move}:attack={can_attack}"
                skipped.append(f"order_not_legal:{uid}->{tgt}:{hint_msg}")
                continue
            a_res = _exec_action(runtime, chosen_op, 0, tgt, unit=uid, reason=f"tactical_strike_or_exploit:{chosen_op}->{tgt}")
            if _action_succeeded(a_res):
                executed.append(_step_record(chosen_op, 0, tgt, extra={"unit": uid, "from_province": prov, "org_pct": org_pct}, result=a_res))
            else:
                ok = False
                skipped.append(f"{chosen_op}_failed:{uid}->{tgt}")

    if not executed:
        ok = False
    wait_result = None
    if ok and wait_hours > 0:
        w_res = _exec_action(
            runtime,
            "time.wait",
            wait_hours,
            0,
            auto_resolve_flavor_events=True,
            reason=f"macro_blitz_wait:{wait_hours}h",
        )
        if isinstance(w_res, dict):
            wait_result = {
                k: w_res[k]
                for k in ("status", "stop_code", "date", "action_revision", "alerts", "interruption", "wartime_tactical", "diff")
                if k in w_res
            }
    return {
        "macro": "tactical_strike_or_exploit",
        "dry_run": False,
        "ok": ok,
        "target_province": primary_target,
        **({"target_provinces": targets_list} if len(targets_list) > 1 else {}),
        "mode": default_mode,
        **({"fast_single_capture": True} if fast_used else {}),
        "units_ordered": len(executed),
        "executed_steps": executed,
        "skipped_reasons": skipped[:12],
        **({"wait_hours": wait_hours, "wait_result": wait_result} if wait_result is not None else {}),
        "summary": (
            f"Ordered {len(executed)} unit(s) onto province(s) {targets_list} (mode={default_mode}"
            + (", single-capture fast path" if fast_used else "")
            + (f", waited {wait_hours}h" if wait_result is not None else "")
            + ")."
        ),
    }


def _run_resolve_peace_conference(runtime, params, dry_run):
    """One-shot peace conference solver: runs peace_conference_optimizer, submits bids across rounds, closes treaty, & dismisses info popups."""
    try:
        import peace_and_puppet_calculators as _ppc
    except ImportError:  # pragma: no cover
        from . import peace_and_puppet_calculators as _ppc

    state = _get_state(runtime)
    goal = str(params.get("goal") or "balanced").strip().lower()
    if goal not in ("balanced", "annex_all", "puppet_economy", "take_navy"):
        goal = "balanced"
    max_rounds = max(1, min(8, int(params.get("max_rounds", 6))))
    dismiss_popups = bool(params.get("dismiss_popups", True))

    peace_blk = ((state.get("politics") or {}).get("peace") or {})
    if not isinstance(peace_blk, dict) or peace_blk.get("pending") is not True:
        return _macro_error(
            "resolve_peace_conference",
            dry_run,
            "NO_ACTIVE_PEACE_CONFERENCE",
            ["peace_conference_not_pending"],
            "No active peace conference is currently pending.",
        )

    planned = []
    executed = []
    skipped = []
    rounds_run = 0

    if dry_run:
        opt = _ppc.calculate_peace_conference_optimizer(state, params={"goal": goal})
        for act_item in (opt.get("ready_actions") or []):
            if not isinstance(act_item, dict) or not act_item.get("operation"):
                continue
            planned.append(_step_record(
                act_item["operation"],
                int(act_item.get("parameter", 0)),
                int(act_item.get("secondary", 0)),
                reason=str(act_item.get("reason") or f"peace_bid:{goal}"),
            ))
        if not any(s["operation"] == "peace.done" for s in planned):
            planned.append(_step_record("peace.done", 0, 0, reason="close_peace_conference"))
        return {
            "macro": "resolve_peace_conference",
            "dry_run": True,
            "ok": True,
            "goal": goal,
            "planned_steps": planned,
            "skipped_reasons": skipped,
            "summary": f"Planned {len(planned)} peace-conference step(s) (goal={goal}).",
        }

    fast_ops_fn = getattr(runtime, "execute_fast_ops", None)
    for _r in range(max_rounds):
        cur_state = _get_state(runtime)
        p_now = ((cur_state.get("politics") or {}).get("peace") or {})
        if not isinstance(p_now, dict) or p_now.get("pending") is not True:
            break
        rounds_run += 1
        opt = _ppc.calculate_peace_conference_optimizer(cur_state, params={"goal": goal})
        ready = [a for a in (opt.get("ready_actions") or []) if isinstance(a, dict) and a.get("operation")]
        select_ops = [
            {
                "operation": a["operation"],
                "parameter": int(a.get("parameter", 0)),
                "secondary": int(a.get("secondary", 0)),
                "reason": str(a.get("reason") or f"macro_peace:{goal}"),
            }
            for a in ready
            if a["operation"] in ("peace.select_action", "peace.select_take_state", "peace.select_puppet")
        ]
        if select_ops:
            round_batch = list(select_ops) + [{"operation": "peace.submit", "parameter": 0, "secondary": 0, "reason": f"macro_peace_submit:round_{rounds_run}"}]
            f_res = fast_ops_fn(round_batch) if callable(fast_ops_fn) else None
            if isinstance(f_res, dict):
                executed.extend(f_res.get("executed") or [])
                skipped.extend(f_res.get("skipped") or [])
            else:
                for step_op in round_batch:
                    res = _exec_action(runtime, step_op["operation"], step_op["parameter"], step_op["secondary"], reason=step_op["reason"])
                    if _action_succeeded(res):
                        executed.append(_step_record(step_op["operation"], step_op["parameter"], step_op["secondary"], result=res))
                    else:
                        skipped.append(f"{step_op['operation']}_failed:{step_op['parameter']},{step_op['secondary']}")
        else:
            cur_allowed = (((cur_state.get("snapshot") or {}).get("capabilities") or {}).get("actions") or {}).get("allowed") or []
            close_op = "peace.done" if ("peace.done" in cur_allowed or not cur_allowed) else ("peace.pass" if "peace.pass" in cur_allowed else "peace.done")
            c_res = _exec_action(runtime, close_op, 0, 0, reason=f"macro_peace_close:round_{rounds_run}")
            if _action_succeeded(c_res):
                executed.append(_step_record(close_op, 0, 0, result=c_res))
            else:
                skipped.append(f"{close_op}_failed")
                break
            after_p = ((_get_state(runtime).get("politics") or {}).get("peace") or {})
            if after_p.get("pending") is not True:
                break

    # Final close attempt if still pending after bidding rounds
    final_p = ((_get_state(runtime).get("politics") or {}).get("peace") or {})
    if isinstance(final_p, dict) and final_p.get("pending") is True:
        c_res = _exec_action(runtime, "peace.done", 0, 0, reason="macro_peace_final_done")
        if _action_succeeded(c_res):
            executed.append(_step_record("peace.done", 0, 0, result=c_res))
        else:
            skipped.append("peace.done_final_failed")

    # Auto-dismiss non-interactive treaty summary popups (never can_accept diplomatic offers)
    if dismiss_popups:
        ev_now = (_get_state(runtime).get("events") or {})
        if isinstance(ev_now, dict) and ev_now.get("dismiss_popup_available") is True:
            pop_ops = [
                {"operation": "events.dismiss_popup", "parameter": int(p["id"]), "secondary": 0, "reason": "macro_peace_dismiss_treaty_popup"}
                for p in (ev_now.get("popups") or [])
                if isinstance(p, dict) and isinstance(p.get("id"), int) and p["id"] > 0 and p.get("can_accept") is not True
            ]
            if pop_ops:
                f_pop = fast_ops_fn(pop_ops) if callable(fast_ops_fn) else None
                if isinstance(f_pop, dict):
                    executed.extend(f_pop.get("executed") or [])
                else:
                    for po in pop_ops:
                        pr = _exec_action(runtime, "events.dismiss_popup", po["parameter"], 0, reason=po["reason"])
                        if _action_succeeded(pr):
                            executed.append(_step_record("events.dismiss_popup", po["parameter"], 0, result=pr))

    still_pending = bool(((_get_state(runtime).get("politics") or {}).get("peace") or {}).get("pending"))
    return {
        "macro": "resolve_peace_conference",
        "dry_run": False,
        "ok": (not still_pending) and bool(executed),
        "goal": goal,
        "rounds_executed": rounds_run,
        "peace_still_pending": still_pending,
        "executed_steps": executed,
        "skipped_reasons": skipped[:12],
        "summary": (
            f"Resolved peace conference in {rounds_run} round(s) ({len(executed)} step(s), goal={goal})."
            if not still_pending
            else f"Ran {rounds_run} peace round(s) ({len(executed)} step(s)); conference still pending."
        ),
    }


_MACRO_HANDLERS = {
    "organize_command_hierarchy": _run_organize_command_hierarchy,
    "garrison_unguarded_ports": _run_garrison_unguarded_ports,
    "cover_wartime_frontlines": _run_cover_wartime_frontlines,
    "dismiss_non_decision_popups": _run_dismiss_non_decision_popups,
    "apply_production_plan": _run_apply_production_plan,
    "prepare_border_frontline": _run_prepare_border_frontline,
    "assign_air_theater": _run_assign_air_theater,
    "tactical_strike_or_exploit": _run_tactical_strike_or_exploit,
    "resolve_peace_conference": _run_resolve_peace_conference,
}


def run_macro(runtime, macro_name, *, params=None, dry_run=False):
    """Execute or dry-run one deterministic non-cheating macro workflow."""
    if macro_name not in _MACRO_HANDLERS:
        raise ValueError(f"UNKNOWN_MACRO:{macro_name}")
    if params is None:
        params = {}
    if not isinstance(params, dict):
        raise ValueError("MACRO_PARAMS_MUST_BE_OBJECT")
    return _MACRO_HANDLERS[macro_name](runtime, params, bool(dry_run))

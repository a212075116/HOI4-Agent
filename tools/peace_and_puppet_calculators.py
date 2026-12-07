"""Pure live-runtime Peace Conference Optimizer (#21) and Puppet & Annexation Optimizer (#22).

Zero disk scanning: consumes exclusively live runtime memory from
`state["politics"]["peace"]`, `state["politics"]["subjects_autonomy"]`,
`state["map"]`, `state["world_live"]`, and `state["inventory"]`/`state["production"]`.
"""

_STACKABLE_IDS = {
    "demilitarized_zone": 1,
    "war_reparation": 2,
    "resource_rights": 3,
    "dismantle_military_industry": 4,
}

# Approximate HOI4 TfV autonomy drop per convoy lend-leased (1 convoy ~ 1.4 autonomy points).
_AUTONOMY_DROP_PER_CONVOY = 1.4


def _dict(v):
    return v if isinstance(v, dict) else {}


def _list(v):
    return v if isinstance(v, list) else []


def _f(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _i(v, default=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def _build_state_value_index(state):
    """Estimate live strategic value (VP, coastal port, factories proxy) per state_id from runtime map."""
    mp = _dict(state.get("map"))
    by_state = {}
    for p in _list(mp.get("provinces")):
        if not isinstance(p, dict):
            continue
        sid = _i(p.get("s"), 0)
        if sid <= 0:
            continue
        rec = by_state.setdefault(sid, {"vp": 0, "coastal": False, "ports": 0, "provinces": 0})
        rec["provinces"] += 1
        rec["vp"] += max(0, _i(p.get("vp"), 0))
        if p.get("co") or p.get("coastal"):
            rec["coastal"] = True
        if _i(p.get("n") or p.get("nb") or p.get("naval_base"), 0) > 0:
            rec["ports"] += 1
            rec["coastal"] = True
    return by_state


def calculate_peace_conference_optimizer(state, *, params=None, game_root=None):
    """Score BBA peace conference options by strategic value per warscore point and emit optimal bids."""
    del game_root
    st = _dict(state)
    p = _dict(params)
    goal = str(p.get("goal") or "balanced").strip().lower()
    if goal not in ("balanced", "annex_all", "puppet_economy", "take_navy"):
        goal = "balanced"

    pol = _dict(st.get("politics"))
    peace = _dict(pol.get("peace"))
    if peace.get("available") is not True or peace.get("pending") is not True:
        return {
            "available": False,
            "calculator": "peace_conference_optimizer",
            "reason": "NO_ACTIVE_PEACE_CONFERENCE",
            "ready_actions": [],
            "key_milestones": [],
        }

    score = max(0, _i(peace.get("score_available"), 0))
    winners = _list(peace.get("winners"))
    multi_winner = len(winners) > 1
    state_vals = _build_state_value_index(st)
    options = [o for o in _list(peace.get("options")) if isinstance(o, dict)]
    staged = [s for s in _list(peace.get("staged_actions")) if isinstance(s, dict)]
    has_select_action = "peace.select_action" in _list(peace.get("supported_actions"))

    scored = []
    for idx, opt in enumerate(options):
        if opt.get("selectable") is not True or opt.get("already_selected") is True:
            continue
        price = max(1, _i(opt.get("price"), 1))
        otype = str(opt.get("type") or "take_state")
        sid = _i(opt.get("state_id"), 0)
        tcid = _i(opt.get("target_country"), 0)
        opt_idx = _i(opt.get("option_index"), idx + 1)
        sval = state_vals.get(sid) or {"vp": 0, "coastal": False, "ports": 0, "provinces": 1}

        if otype == "take_navy":
            share = max(1.0, _f(opt.get("navy_share_pct"), 10.0))
            base_val = share * 2.5
            role_mult = 1.6 if goal == "take_navy" else 1.15
        elif otype == "puppet":
            base_val = 18.0 + sval["vp"] * 1.1 + sval["provinces"] * 1.4 + (8.0 if sval["coastal"] else 0.0)
            valid_stacks = _list(opt.get("valid_stackables"))
            if "war_reparation" in valid_stacks:
                base_val += 12.0
            if "resource_rights" in valid_stacks:
                base_val += 10.0
            role_mult = 1.45 if goal == "puppet_economy" else (0.75 if goal == "annex_all" else 1.05)
        elif otype == "take_state":
            base_val = 20.0 + sval["vp"] * 1.4 + sval["provinces"] * 1.5 + (10.0 if sval["coastal"] else 0.0)
            role_mult = 1.35 if goal == "annex_all" else (0.85 if goal == "puppet_economy" else 1.15)
        elif otype == "force_government":
            base_val = 8.0 + sval["vp"] * 0.4
            role_mult = 0.55
        else:  # liberate
            base_val = 5.0 + sval["vp"] * 0.2
            role_mult = 0.35

        value_score = round(base_val * role_mult, 2)
        roi = round(value_score / float(price), 4)
        rec_stack = None
        if otype == "puppet" and opt.get("can_stackables"):
            vs = _list(opt.get("valid_stackables"))
            if "war_reparation" in vs:
                rec_stack = "war_reparation"
            elif "resource_rights" in vs:
                rec_stack = "resource_rights"

        scored.append({
            "option_index": opt_idx,
            "type": otype,
            "target_country": tcid,
            "target_tag": opt.get("target_tag"),
            "state_id": sid,
            "state_name": opt.get("state_name") or opt.get("ship_name") or str(sid),
            "price": price,
            "value_score": value_score,
            "value_per_point": roi,
            "recommended_stackable": rec_stack,
            "can_stackables": bool(opt.get("can_stackables")),
            "valid_stackables": _list(opt.get("valid_stackables")),
        })

    scored.sort(key=lambda r: (-r["value_per_point"], -r["value_score"], r["price"], r["option_index"]))

    # Greedy warscore knapsack avoiding duplicate claims on the same (type!=take_navy, state_id)
    chosen = []
    ready_actions = []
    remaining = score
    claimed_states = set()
    for row in scored:
        if row["price"] > remaining:
            continue
        if row["type"] != "take_navy" and row["state_id"] in claimed_states:
            continue
        chosen.append(row)
        remaining -= row["price"]
        if row["type"] != "take_navy":
            claimed_states.add(row["state_id"])

        if has_select_action and _i(row.get("option_index"), 0) > 0:
            stk_id = _STACKABLE_IDS.get(row["recommended_stackable"], 0)
            ready_actions.append({
                "operation": "peace.select_action",
                "parameter": row["option_index"],
                "secondary": stk_id,
                "stackable": row["recommended_stackable"] or "none",
                "reason": f"Peace bid #{row['option_index']} ({row['type']} {row['state_name']}, cost={row['price']}, ROI={row['value_per_point']})",
            })
        elif row["type"] == "puppet":
            ready_actions.append({
                "operation": "peace.select_puppet",
                "parameter": row["target_country"],
                "secondary": row["state_id"],
                "reason": f"Puppet {row['state_name']} (cost={row['price']}, ROI={row['value_per_point']})",
            })
        elif row["type"] == "take_state":
            ready_actions.append({
                "operation": "peace.select_take_state",
                "parameter": row["target_country"],
                "secondary": row["state_id"],
                "reason": f"Annex {row['state_name']} (cost={row['price']}, ROI={row['value_per_point']})",
            })
        else:
            ready_actions.append({
                "operation": "peace.select_action",
                "parameter": row["option_index"],
                "secondary": 0,
                "reason": f"Peace demand {row['type']} #{row['option_index']} (cost={row['price']})",
            })
        if len(chosen) >= 12:
            break

    # Also suggest stackables on already-staged puppet/force_gov actions if budget remains
    if has_select_action and staged and remaining > 0:
        for sr in staged:
            if sr.get("can_stackables") is True:
                existing_stk = set(_list(sr.get("stackables")))
                for wanted_stk in ("war_reparation", "resource_rights"):
                    if wanted_stk not in existing_stk:
                        ready_actions.append({
                            "operation": "peace.select_action",
                            "parameter": 0x10000 | _i(sr.get("staged_index"), 1),
                            "secondary": _STACKABLE_IDS[wanted_stk],
                            "stackable": wanted_stk,
                            "reason": f"Add {wanted_stk} onto staged #{sr.get('staged_index')} (state {sr.get('state_id')})",
                        })
                        break

    if ready_actions:
        ready_actions.append({
            "operation": "peace.submit",
            "parameter": 0,
            "secondary": 0,
            "reason": "Submit selected round bids",
        })
    elif peace.get("can_submit") is True:
        ready_actions.append({"operation": "peace.submit", "parameter": 0, "secondary": 0, "reason": "Submit staged bids"})
    elif peace.get("can_done") is True:
        ready_actions.append({"operation": "peace.done", "parameter": 0, "secondary": 0, "reason": "Finish peace conference"})

    tactics_notes = []
    if multi_winner:
        tactics_notes.append(
            "Multi-winner BBA conference: prioritize high-IC coastal/puppet states on Round 1 before AI allies bid; "
            "stack war_reparation + resource_rights onto puppeted industrial/resource states."
        )
    if any(o.get("type") == "take_navy" and o.get("selectable") for o in options):
        tactics_notes.append("Enemy capital ships available via take_navy (BBA): high naval IC per warscore point.")

    headline = (
        f"Peace Round {peace.get('round', 1)}: score={score}, {len(scored)} legal bids, "
        f"recommended {len(chosen)} bid(s) spending {score - remaining}/{score} pts."
    )
    return {
        "available": True,
        "calculator": "peace_conference_optimizer",
        "data_source": "live_runtime_memory",
        "goal": goal,
        "round": _i(peace.get("round"), 1),
        "score_available": score,
        "projected_score_spent": score - remaining,
        "projected_score_remaining": remaining,
        "multi_winner": multi_winner,
        "top_options": scored[:15],
        "recommended_bids": chosen,
        "tactics_notes": tactics_notes,
        "ready_actions": ready_actions[:14],
        "summary_headline": headline,
        "key_milestones": [headline],
    }


def calculate_puppet_and_annex_optimizer(state, *, params=None, game_root=None):
    """Evaluate subject autonomy reduction, convoy-dump annexation cost/ROI, and keep-vs-annex tradeoffs."""
    del game_root
    st = _dict(state)
    p = _dict(params)
    pol = _dict(st.get("politics"))
    sa = _dict(pol.get("subjects_autonomy"))
    if sa.get("available") is not True:
        return {
            "available": False,
            "calculator": "puppet_and_annex_optimizer",
            "reason": "AUTONOMY_NOT_AVAILABLE",
            "ready_actions": [],
            "key_milestones": [],
        }

    scale = _f(pol.get("fixed_scale"), 100000.0) or 100000.0
    pp_now = round(_f(pol.get("political_power_raw"), 0.0) / scale, 1)
    convoys_avail = _i(_dict(st.get("inventory")).get("convoys") or _dict(_dict(st.get("production")).get("convoys")).get("available"), 0)

    # World-live factory/navy lookup per tag for annexation value estimation
    wl_by_tag = {}
    for wc in _list(_dict(st.get("world_live")).get("countries")):
        if isinstance(wc, dict) and wc.get("tag"):
            wl_by_tag[str(wc["tag"]).upper()] = wc

    subjects = [s for s in _list(sa.get("subjects")) if isinstance(s, dict)]
    evaluations = []
    ready_actions = []

    for s in subjects:
        cid = _i(s.get("country_id"), 0)
        tag = str(s.get("tag") or f"C{cid}").upper()
        pts = _f(s.get("points"), 0.0)
        min_pts = _f(s.get("min_points"), 0.0)
        pts_needed_tier = max(0.0, round(pts - min_pts, 1))
        convoys_for_tier = int((pts_needed_tier / _AUTONOMY_DROP_PER_CONVOY) + 0.999) if pts_needed_tier > 0 else 0
        next_low = str(s.get("next_lower_state") or "")
        is_annex_step = (next_low == "ANNEX")
        low_pp = _f(s.get("lower_pp_cost"), 50.0)
        can_low = bool(s.get("can_lower_autonomy"))
        can_annex = bool(s.get("can_annex"))

        wc = wl_by_tag.get(tag) or {}
        civs = _i(wc.get("civilian_factories"), 0)
        mils = _i(wc.get("military_factories"), 0)
        docks = _i(wc.get("dockyards"), 0)
        ships = _i(wc.get("ship_count"), 0)
        cur_state = str(s.get("autonomy_state") or "")

        # Strategic verdict: Integrated Puppet gives 75% MIL / 25% CIV + 0 garrison + colonial manpower.
        # Annexing is best when subject has large navy/dockyards, cores you want directly, or excess convoys+PP.
        if is_annex_step:
            if ships >= 15 or docks >= 4 or (civs + mils) >= 15:
                verdict = "annex_for_fleet_and_industry"
            else:
                verdict = "keep_integrated_puppet_for_manpower_or_annex_when_spare_pp"
        else:
            verdict = "lower_toward_integrated_puppet"

        evaluations.append({
            "country_id": cid,
            "tag": tag,
            "autonomy_state": cur_state,
            "next_lower_state": next_low or "UNKNOWN",
            "points": round(pts, 1),
            "min_points": round(min_pts, 1),
            "points_to_next_lower": pts_needed_tier,
            "convoys_to_reach_lower": convoys_for_tier,
            "convoys_reclaimed_on_annex": is_annex_step,
            "lower_pp_cost": round(low_pp, 1),
            "pp_affordable_now": pp_now >= low_pp,
            "can_lower_autonomy": can_low,
            "can_annex": can_annex,
            "estimated_factories": civs + mils + docks,
            "estimated_ships": ships,
            "verdict": verdict,
        })

        if can_low and cid > 0:
            ready_actions.append({
                "operation": "politics.change_subject_autonomy",
                "parameter": cid,
                "secondary": 0,
                "tag": tag,
                "action": "annex" if can_annex else "lower_autonomy",
                "pp_cost": round(low_pp, 1),
                "reason": (
                    f"{'Annex' if can_annex else 'Lower autonomy of'} {tag} ({cur_state} -> {next_low}, cost {low_pp:.0f} PP)"
                ),
            })

    # If player itself is a subject, check raise autonomy / independence readiness
    own_note = None
    if sa.get("is_subject") is True:
        oa = _dict(sa.get("own_autonomy"))
        own_cid = _i(_dict(_dict(st.get("snapshot")).get("state")).get("player_country", {}).get("id"), 0)
        if oa.get("can_raise_autonomy") is True and own_cid > 0:
            ready_actions.append({
                "operation": "politics.change_subject_autonomy",
                "parameter": own_cid,
                "secondary": 1,
                "action": "become_free" if oa.get("can_become_free") else "raise_autonomy",
                "reason": f"Raise own autonomy ({oa.get('state')} -> {oa.get('next_higher_state')})",
            })
        own_note = {
            "overlord_tag": sa.get("overlord_tag"),
            "state": oa.get("state"),
            "next_higher_state": oa.get("next_higher_state"),
            "points": oa.get("points"),
            "max_points": oa.get("max_points"),
            "can_raise_autonomy": bool(oa.get("can_raise_autonomy")),
        }

    evaluations.sort(key=lambda r: (not r["can_annex"], not r["can_lower_autonomy"], r["points_to_next_lower"], -r["estimated_factories"]))
    headline = (
        f"Subjects audit: {len(evaluations)} subject(s), {sum(1 for e in evaluations if e['can_lower_autonomy'])} actionable now, "
        f"{sum(1 for e in evaluations if e['can_annex'])} ready to annex (PP={pp_now:.0f})."
    )
    milestones = [headline]
    if ready_actions:
        milestones.append(ready_actions[0]["reason"])
    return {
        "available": True,
        "calculator": "puppet_and_annex_optimizer",
        "data_source": "live_runtime_memory",
        "pp_available": pp_now,
        "convoys_available": convoys_avail,
        "is_subject": bool(sa.get("is_subject")),
        **({"own_subject_status": own_note} if own_note else {}),
        "subject_count": len(evaluations),
        "actionable_count": sum(1 for e in evaluations if e["can_lower_autonomy"]),
        "annexable_count": sum(1 for e in evaluations if e["can_annex"]),
        "subjects": evaluations[:16],
        "ready_actions": ready_actions[:8],
        "summary_headline": headline,
        "key_milestones": milestones,
    }

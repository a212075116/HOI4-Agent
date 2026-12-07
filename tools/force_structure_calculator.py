"""Pure live-runtime Force Structure, Army Downsizing & Dual-Tier (Main Force + Line-Holder) Optimizer (#25).

Uses ONLY live structured HOI4 state (units, readiness/strength, templates, inventory shortages,
active MIL production lines, frontline/port counts, free manpower). Zero disk scanning, zero cheats.

Core military-economic principle:
1. Compute the minimum Line-Holder (filler) division count required to hold active/planned fronts + essential ports.
2. Scientifically tier Line-Holder template quality (Tier 0 bare infantry -> Tier 1 standard -> Tier 2 fortified industrial)
   strictly from net industrial IC capacity & active support/AA/artillery MIL lines so line-holders never starve the spearhead.
3. Allocate remaining stockpile + horizon MIL IC production to 100%-equipped Main Force (spearhead/assault) divisions.
4. When fielded divisions exceed sustainable full-strength capacity (low average strength / severe rifle deficit),
   recommend exact lowest-experience / lowest-strength idle divisions to disband (`military.unit_disband`) or
   consolidate via 0-XP `military.template_duplicate` + `military.unit_change_template`.
"""

import math


def _d(v):
    return v if isinstance(v, dict) else {}


def _l(v):
    return v if isinstance(v, list) else []


def _f(v, default=0.0):
    try:
        return float(v) if v is not None and not isinstance(v, bool) else default
    except (TypeError, ValueError):
        return default


def _i(v, default=0):
    try:
        return int(v) if v is not None and not isinstance(v, bool) else default
    except (TypeError, ValueError):
        return default


def _template_ic_and_rifles(tmpl):
    """Extract live per-division IC cost, rifle requirement, manpower, width, and battalion count."""
    cs = _d(tmpl.get("combat_stats"))
    ic = _f(cs.get("build_cost_ic") or cs.get("ic_cost"), 0.0)
    width = _f(cs.get("combat_width"), 0.0)
    mp = _i(tmpl.get("required_manpower") or cs.get("manpower"), 0)
    sub_cnt = _i(cs.get("sub_unit_count"), 0)
    rifles = 0.0
    art = 0.0
    sup_eq = 0.0
    for eq in _l(tmpl.get("equipment_requirements")):
        if not isinstance(eq, dict):
            continue
        ek = str(eq.get("equipment") or "").lower()
        amt = _f(eq.get("amount_raw"), 0.0) / 100000.0 if eq.get("amount_raw") is not None else _f(eq.get("amount"), 0.0)
        if "infantry_equipment" in ek:
            rifles += amt
        elif "artillery" in ek:
            art += amt
        elif "support_equipment" in ek:
            sup_eq += amt
    if ic <= 0.0:
        ic = max(180.0, rifles * 0.5 + art * 3.5 + sup_eq * 4.0)
    if width <= 0.0 and sub_cnt > 0:
        width = float(sub_cnt * 2)
    return {
        "index": _i(tmpl.get("index"), 0),
        "id": str(tmpl.get("id") or ""),
        "name": str(tmpl.get("name") or f"Template_{tmpl.get('index', 0)}"),
        "ic": round(ic, 1),
        "rifles": round(rifles, 1),
        "artillery": round(art, 1),
        "support_eq": round(sup_eq, 1),
        "manpower": mp,
        "width": round(width, 1),
        "battalions": sub_cnt,
        "can_train": bool(tmpl.get("native_queue_condition", True)),
    }


def _estimate_front_and_port_requirement(state, params):
    """Estimate minimum line-holder tiles from live map/frontlines/ports (or explicit override)."""
    if params.get("front_tiles") is not None:
        front_tiles = max(1, _i(params.get("front_tiles"), 12))
        src = "params_override"
    else:
        mil = _d(state.get("military"))
        front_provs = set()
        for a in _l(_d(mil.get("armies")).get("targets")):
            if not isinstance(a, dict):
                continue
            for o in _l(_d(a.get("battle_plan_tree")).get("orders")):
                if isinstance(o, dict) and o.get("native_type") == 1 and not o.get("auxiliary"):
                    for p in _l(o.get("provinces")):
                        if isinstance(p, int):
                            front_provs.add(p)
        if front_provs:
            front_tiles = len(front_provs)
            src = "active_frontlines"
        else:
            # Estimate from war/neighbor border length via map.observe if present
            mp = _d(state.get("map"))
            provs = [p for p in _l(mp.get("provinces")) if isinstance(p, dict)]
            own_cid = _i(_d(_d(_d(state.get("snapshot")).get("state")).get("player_country")).get("id"), 0)
            p_by_id = {p.get("id"): p for p in provs if p.get("id")}
            border_tiles = 0
            if own_cid and provs:
                for p in provs:
                    if p.get("c") != own_cid:
                        continue
                    for e in _l(p.get("e")):
                        nb = e[0] if isinstance(e, list) and e else e
                        np = p_by_id.get(nb)
                        if np and np.get("c") and np.get("c") != own_cid:
                            border_tiles += 1
                            break
            # Realistic active-front subset (~35% of total border, bounded 8..45)
            front_tiles = max(8, min(45, int(round(border_tiles * 0.35)))) if border_tiles else 14
            src = "map_border_estimate" if border_tiles else "default_estimate"

    ports_need = _i(params.get("port_garrison_divs"), None)
    if ports_need is None:
        mp = _d(state.get("map"))
        own_cid = _i(_d(_d(_d(state.get("snapshot")).get("state")).get("player_country")).get("id"), 0)
        port_cnt = sum(1 for p in _l(mp.get("provinces")) if isinstance(p, dict) and p.get("c") == own_cid and p.get("port") is True)
        ports_need = min(12, port_cnt) if port_cnt > 0 else 0
    return front_tiles, ports_need, src


def calculate_force_structure_optimizer(state, *, params=None, game_root=None):
    """Evaluate army downsizing/consolidation and mathematically tier Line-Holders vs Main Force."""
    st = _d(state)
    p = _d(params)
    mil = _d(st.get("military"))
    prd = _d(st.get("production"))
    inv = _d(st.get("inventory"))
    trn = _d(mil.get("training"))

    units = [u for u in _l(mil.get("units")) if isinstance(u, dict) and u.get("id")]
    if not units and not _l(trn.get("templates")):
        return {
            "available": False,
            "calculator": "force_structure_optimizer",
            "reason": "NO_MILITARY_UNITS_OR_TEMPLATES",
            "ready_actions": [],
        }

    horizon_days = max(30, min(720, _i(p.get("horizon_days"), 180)))
    target_strength_pct = max(75.0, min(100.0, _f(p.get("target_strength_pct"), 95.0)))
    divs_per_front_tile = max(1.0, min(3.0, _f(p.get("divs_per_front_tile"), 1.5)))

    # 1. Inspect live templates
    tmpls = [_template_ic_and_rifles(t) for t in _l(trn.get("templates")) if isinstance(t, dict)]
    tmpl_by_id = {t["id"]: t for t in tmpls if t["id"]}
    tmpl_by_name = {t["name"].lower(): t for t in tmpls if t["name"]}
    avg_tmpl_ic = (sum(t["ic"] for t in tmpls) / len(tmpls)) if tmpls else 420.0
    avg_tmpl_rifles = (sum(t["rifles"] for t in tmpls) / len(tmpls)) if tmpls else 700.0

    # 2. Inspect fielded divisions: strength %, XP, idle/combat status
    div_rows = []
    strengths = []
    for u in units:
        rdy = _d(u.get("readiness"))
        s_pct = (_f(rdy.get("strength_ratio_raw"), 100000.0) / 1000.0) if rdy.get("available") else 100.0
        s_pct = max(0.0, min(100.0, s_pct))
        strengths.append(s_pct)
        xp_obj = u.get("experience")
        xp_raw = _f(xp_obj.get("ratio_raw") if isinstance(xp_obj, dict) else (u.get("experience_raw") if u.get("experience_raw") is not None else xp_obj), 0.0)
        in_combat = _i(_d(u.get("combat")).get("memberships"), 0) > 0
        moving = _i(u.get("destination"), 0) > 0
        t_id = str(u.get("template_id") or "")
        t_info = tmpl_by_id.get(t_id) or tmpl_by_name.get(str(u.get("template") or "").lower())
        div_rows.append({
            "id": u["id"],
            "province": _i(u.get("province"), 0),
            "strength_pct": round(s_pct, 1),
            "xp_raw": xp_raw,
            "idle": (not in_combat) and (not moving),
            "in_combat": in_combat,
            "template_name": t_info["name"] if t_info else str(u.get("template") or "unknown"),
            "template_ic": t_info["ic"] if t_info else avg_tmpl_ic,
            "template_rifles": t_info["rifles"] if t_info else avg_tmpl_rifles,
        })

    total_divs = len(div_rows)
    avg_strength_pct = round(sum(strengths) / len(strengths), 1) if strengths else 100.0
    low_strength_divs = sum(1 for s in strengths if s < 80.0)
    fielded_ic_need = sum(d["template_ic"] for d in div_rows)
    fielded_ic_held = sum(d["template_ic"] * (d["strength_pct"] / 100.0) for d in div_rows)
    fielded_rifles_need = sum(d["template_rifles"] for d in div_rows)
    fielded_rifles_held = sum(d["template_rifles"] * (d["strength_pct"] / 100.0) for d in div_rows)

    # 3. Inspect live inventory shortages & active MIL production lines
    sh = _d(inv.get("shortages"))
    sh_scale = _f(sh.get("fixed_scale"), 100000.0) or 100000.0
    inf_deficit = 0.0
    art_deficit = 0.0
    sup_deficit = 0.0
    army_inf_reinforce_need = 0.0
    stockpile_rifles = 0.0
    for ent in _l(inv.get("entries")):
        if not isinstance(ent, dict):
            continue
        ek = str(ent.get("equipment") or ent.get("archetype") or "").lower()
        q = _f(ent.get("quantity"), 0.0)
        if "infantry_equipment" in ek and q > 0.0:
            stockpile_rifles += q
    for ent in _l(sh.get("entries")):
        if not isinstance(ent, dict):
            continue
        # Live 1.20.1.0 native inventory.shortages uses "archetype" (fallback "equipment") and string raw fields!
        ek = str(ent.get("archetype") or ent.get("equipment") or "").lower()
        bal = _f(ent.get("balance_raw"), None)
        d_raw = _f(ent.get("deficit_raw"), None)
        if d_raw is not None and d_raw > 0:
            def_v = d_raw / sh_scale
        elif bal is not None and bal < 0:
            def_v = abs(bal) / sh_scale
        else:
            def_v = max(0.0, _f(ent.get("deficit"), 0.0))
        if "infantry_equipment" in ek:
            inf_deficit += def_v
            ar_raw = _f(ent.get("army_reinforce_need_raw"), None)
            if ar_raw is not None and ar_raw > 0:
                army_inf_reinforce_need += ar_raw / sh_scale
        elif "artillery" in ek:
            art_deficit += def_v
        elif "support_equipment" in ek:
            sup_deficit += def_v

    # Reconcile early-game/Day-1 unit readiness=100% against true native inventory rifle deficit!
    # In HOI4, strength_ratio_raw can report 100000 on early ticks while inventory.shortages already shows -33,613 rifles.
    eff_deficit_for_fill = max(inf_deficit, army_inf_reinforce_need)
    if fielded_rifles_need > 0.0 and eff_deficit_for_fill > 0.0:
        implied_rifles_held = max(0.0, fielded_rifles_need - eff_deficit_for_fill)
        implied_str_pct = round(max(0.0, min(100.0, (implied_rifles_held / fielded_rifles_need) * 100.0)), 1)
        if implied_str_pct < avg_strength_pct:
            avg_strength_pct = implied_str_pct
            fielded_rifles_held = min(fielded_rifles_held, implied_rifles_held)
            fielded_ic_held = min(
                fielded_ic_held,
                max(0.0, fielded_ic_need - inf_deficit * 0.50 - art_deficit * 3.5 - sup_deficit * 4.0),
            )

    total_mil = _i(prd.get("military_factories"), 0)
    mil_on_rifles = 0
    mil_on_art = 0
    mil_on_sup = 0
    mil_on_aa = 0
    mil_on_armor = 0
    daily_mil_ic = 0.0
    for ln in _l(prd.get("lines")):
        if not isinstance(ln, dict):
            continue
        eq = str(ln.get("equipment") or "").lower()
        facs = _i(ln.get("active_factories") if ln.get("active_factories") is not None else ln.get("requested_factories"), 0)
        eff = _f(_d(ln.get("efficiency")).get("ratio_raw"), 50000.0) / 100000.0
        eff = max(0.10, min(1.20, eff))
        daily_mil_ic += facs * 4.5 * eff
        if "infantry_equipment" in eq:
            mil_on_rifles += facs
        elif "artillery" in eq:
            mil_on_art += facs
        elif "support_equipment" in eq:
            mil_on_sup += facs
        elif "anti_air" in eq:
            mil_on_aa += facs
        elif any(k in eq for k in ("tank", "armor", "mechanized", "motorized")):
            mil_on_armor += facs
    if daily_mil_ic <= 0.0 and total_mil > 0:
        daily_mil_ic = total_mil * 4.5 * 0.50

    horizon_mil_ic = daily_mil_ic * horizon_days
    # Equipment conservation: fielded_ic_held already reflects actual strength-weighted equipment in the field.
    effective_total_ic_pool = max(0.0, fielded_ic_held + stockpile_rifles * 0.50 + horizon_mil_ic * 0.70)

    # 4. Scientific Line-Holder (filler) vs Main Force mathematical allocation
    front_tiles, port_divs, front_src = _estimate_front_and_port_requirement(st, p)
    min_filler_divs = max(6, int(math.ceil(front_tiles * divs_per_front_tile)) + port_divs)

    # Estimate Main Force target share: 15-25% of army or 6-18 elite assault divisions, capped by industry
    if total_mil >= 35 and (mil_on_armor > 0 or mil_on_art >= 4):
        main_force_ic_each = 1600.0
        main_force_blueprint = "Elite Assault (9inf+3art / 30w armor-mech + eng/art/AA/logi)"
    elif total_mil >= 15 and (mil_on_art > 0 or mil_on_sup > 0):
        main_force_ic_each = 950.0
        main_force_blueprint = "Infantry Push Spearhead (9inf+1-2art + support art/eng/AA)"
    else:
        main_force_ic_each = 620.0
        main_force_blueprint = "Budget Breakthrough Corps (9-10inf + support art/eng when produced; 100% full rifles)"

    # Scientific Line-Holder tiering strictly from residual IC per filler after funding a minimum spearhead
    seed_main_divs = min(12, max(4, int(round(total_mil * 0.35))))
    residual_ic_for_fillers = max(0.0, effective_total_ic_pool - seed_main_divs * main_force_ic_each)
    filler_ic_budget = residual_ic_for_fillers / max(1, min_filler_divs)

    if inf_deficit >= 3000.0 or total_mil < 12 or filler_ic_budget < 450.0:
        filler_tier = "tier_0_bare_infantry"
        filler_ic_each = 300.0
        filler_rifles_each = 600.0
        filler_blueprint = "Bare Line-Holder (5-6 pure infantry battalions, 0 expensive support companies; minimizes IC & rifle bleed)"
    elif filler_ic_budget < 700.0 or (mil_on_sup <= 0 and mil_on_aa <= 0):
        filler_tier = "tier_1_standard_infantry"
        filler_ic_each = 500.0
        filler_rifles_each = 900.0
        filler_blueprint = "Standard Line-Holder (9 pure infantry + optional support AA/eng ONLY if support/AA MILs are running)"
    else:
        filler_tier = "tier_2_fortified_industrial"
        filler_ic_each = 700.0
        filler_rifles_each = 900.0
        filler_blueprint = "Industrial Line-Holder (9inf + support engineer + support AA + support artillery; fully sustainable by MIL base)"

    # Sustainable full-strength total divisions under current equipment + horizon production
    max_filler_sustainable = int(effective_total_ic_pool // max(150.0, filler_ic_each))
    recommended_filler_divs = min(min_filler_divs, max(4, max_filler_sustainable))
    rem_ic_for_main = max(0.0, effective_total_ic_pool - recommended_filler_divs * filler_ic_each)
    recommended_main_divs = min(24, int(rem_ic_for_main // max(300.0, main_force_ic_each)))
    sustainable_total_divs = recommended_filler_divs + recommended_main_divs

    # Immediate equipment-conservation consolidation math (without waiting 180 days!)
    total_owned_rifles = fielded_rifles_held + stockpile_rifles
    rifles_per_div_at_target = max(100.0, avg_tmpl_rifles * (target_strength_pct / 100.0))
    now_full_strength_divs = int(total_owned_rifles // max(300.0, avg_tmpl_rifles))
    max_divs_at_target_str = int(total_owned_rifles // rifles_per_div_at_target)
    surplus_divs = max(0, total_divs - max(min_filler_divs, sustainable_total_divs))
    severe_understrength = (avg_strength_pct < 82.0 or inf_deficit >= 5000.0 or low_strength_divs >= max(5, int(total_divs * 0.25)))

    if severe_understrength and total_divs > max(min_filler_divs, max_divs_at_target_str + 2):
        verdict = "DOWNSIZE_AND_CONSOLIDATE"
        max_safe_cut = max(0, total_divs - max(min_filler_divs, 12))
        needed_cut_for_rifles = max(0, total_divs - max_divs_at_target_str)
        recommended_disband_count = min(max_safe_cut, max(surplus_divs, needed_cut_for_rifles))
    elif total_divs >= min_filler_divs + 4 and len(tmpls) <= 2 and recommended_main_divs >= 4:
        verdict = "SPLIT_ELITE_AND_FILLER"
        recommended_disband_count = 0
    elif total_divs < min_filler_divs and inf_deficit < 1000.0:
        verdict = "EXPAND_FILLER_LINE"
        recommended_disband_count = 0
    else:
        verdict = "BALANCED_DUAL_TIER"
        recommended_disband_count = 0

    # Pick exact lowest-XP, lowest-strength IDLE divisions for safe disbandment
    idle_cands = sorted(
        [d for d in div_rows if d["idle"]],
        key=lambda d: (d["xp_raw"], d["strength_pct"], d["id"]),
    )
    disband_picks = idle_cands[:recommended_disband_count]
    recovered_rifles = round(sum(d["template_rifles"] * (d["strength_pct"] / 100.0) for d in disband_picks), 0)
    recovered_ic = round(sum(d["template_ic"] * (d["strength_pct"] / 100.0) for d in disband_picks), 1)
    rem_need_rifles = max(1.0, fielded_rifles_need - sum(d["template_rifles"] for d in disband_picks))
    projected_strength_pct = round(min(100.0, (total_owned_rifles / rem_need_rifles) * 100.0), 1) if disband_picks else avg_strength_pct

    ready_actions = []
    if disband_picks:
        for d in disband_picks[:8]:
            ready_actions.append({
                "operation": "military.unit_disband",
                "parameter": 0,
                "secondary": 0,
                "unit": d["id"],
                "reason": f"Consolidate surplus low-XP/understrength division ({d['template_name']}, str={d['strength_pct']}%) to refill Main Force rifles",
            })
    if recommended_main_divs >= 4 and tmpls:
        best_base = max(tmpls, key=lambda t: (t["can_train"], t["battalions"], t["ic"]))
        ready_actions.append({
            "operation": "military.template_duplicate",
            "parameter": best_base["index"],
            "secondary": 0,
            "reason": f"0-XP clone '{best_base['name']}' to separate Main Force elite template from cheap {filler_tier} line-holders",
        })

    warnings = []
    if verdict == "DOWNSIZE_AND_CONSOLIDATE":
        warnings.append(
            f"ARMY_OVEREXTENDED_LOW_STRENGTH: {total_divs} divisions at {avg_strength_pct}% avg strength "
            f"(infantry deficit={int(round(inf_deficit))}). Disbanding {len(disband_picks)} idle low-XP surplus divisions "
            f"recovers ~{int(recovered_rifles)} rifles and raises remaining strength to ~{projected_strength_pct}%."
        )
    if filler_tier == "tier_0_bare_infantry":
        warnings.append(
            "DO_NOT_OVER_EQUIP_LINE_HOLDERS: industrial base cannot sustain artillery/support companies on line-holders; "
            "keep fillers bare infantry and concentrate heavy equipment exclusively in Main Force divisions."
        )

    headline = (
        f"{verdict}: {total_divs} divs ({avg_strength_pct}% avg str, rifle deficit={int(round(inf_deficit))}) -> "
        f"{recommended_main_divs} Main Force + {recommended_filler_divs} {filler_tier} fillers"
        + (f"; disband {len(disband_picks)} surplus -> ~{projected_strength_pct}% str" if disband_picks else "")
    )
    return {
        "available": True,
        "calculator": "force_structure_optimizer",
        "verdict": verdict,
        "summary_headline": headline,
        "industrial_tier_math": {
            "horizon_days": horizon_days,
            "target_strength_pct": target_strength_pct,
            "daily_mil_ic": round(daily_mil_ic, 1),
            "horizon_mil_ic": round(horizon_mil_ic, 1),
            "effective_total_ic_pool": round(effective_total_ic_pool, 1),
            "filler_ic_budget_per_div": round(filler_ic_budget, 1),
            "now_full_strength_divs": now_full_strength_divs,
            "max_divs_at_target_str": max_divs_at_target_str,
            "tier_thresholds_ic_per_filler": {"tier_0_lt": 450, "tier_1_lt": 700, "tier_2_ge_with_sup_or_aa": 700},
        },
        "current_army": {
            "total_divisions": total_divs,
            "avg_strength_pct": avg_strength_pct,
            "low_strength_divisions_lt80": low_strength_divs,
            "infantry_equipment_deficit": round(inf_deficit, 1),
            "artillery_deficit": round(art_deficit, 1),
            "support_equipment_deficit": round(sup_deficit, 1),
            "total_mil_factories": total_mil,
            "daily_mil_ic": round(daily_mil_ic, 1),
            "mil_breakdown": {
                "rifles": mil_on_rifles,
                "artillery": mil_on_art,
                "support": mil_on_sup,
                "anti_air": mil_on_aa,
                "armor_mobile": mil_on_armor,
            },
        },
        "frontline_baseline": {
            "estimated_front_tiles": front_tiles,
            "port_garrison_divs": port_divs,
            "divs_per_front_tile": divs_per_front_tile,
            "min_line_holder_divisions": min_filler_divs,
            "source": front_src,
        },
        "line_holder_plan": {
            "tier": filler_tier,
            "recommended_divisions": recommended_filler_divs,
            "budget_ic_per_div": round(filler_ic_budget, 1),
            "target_ic_per_div": filler_ic_each,
            "blueprint": filler_blueprint,
        },
        "main_force_plan": {
            "recommended_divisions": recommended_main_divs,
            "target_ic_per_div": main_force_ic_each,
            "blueprint": main_force_blueprint,
        },
        "consolidation_plan": {
            "should_downsize": bool(disband_picks),
            "recommended_disband_count": len(disband_picks),
            "recovered_rifles_est": recovered_rifles,
            "recovered_ic_est": recovered_ic,
            "projected_strength_pct_after_cut": projected_strength_pct,
            "candidate_unit_ids": [d["id"] for d in disband_picks[:12]],
        },
        "ready_actions": ready_actions,
        "key_milestones": [
            f"Force structure verdict: {verdict} ({recommended_main_divs} Main Force + {recommended_filler_divs} {filler_tier} fillers)"
        ],
        "warnings": warnings,
    }

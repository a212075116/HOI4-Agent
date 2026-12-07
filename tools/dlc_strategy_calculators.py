"""Pure live-runtime Intel/Collab Planner (#23) and MIO & Special Project Planner (#24).

Zero disk scanning: consumes exclusively live runtime memory from
`state["intelligence"]`, `state["mio"]`, `state["production"]`,
`state["research"]["special_projects"]`, `state["strategic_plan"]`, and `state["world_live"]`.
"""

_HISTORICAL_MAJORS = frozenset({"GER", "ENG", "FRA", "ITA", "SOV", "USA", "JAP", "CHI"})

# Competitive HOI4 Special Project ROI weights (higher = prioritize earlier).
_SP_PRIORITY_WEIGHTS = {
    "sp_land_flamethrower_tank": (98, "S", "Cheap support company giving massive terrain attack bonuses (urban/forest/forts/river)."),
    "sp_air_radar": (95, "S", "Huge air detection + naval spotting + fighter trade multiplier."),
    "sp_air_centimetric_radar": (94, "S", "Top-tier radar coverage and naval/air detection spike."),
    "sp_air_helicopter": (90, "S", "Support helicopters give massive supply, recon, and trickledown field-hospital efficiency."),
    "sp_land_armored_engineer": (86, "A", "Strong breakthrough/fort/river engineering support."),
    "sp_land_military_engineering_vehicle": (86, "A", "High-leverage breakthrough/fort support company."),
    "sp_naval_cruiser_submarine": (84, "A", "Extreme range convoy raiding / naval spotting."),
    "sp_naval_fleet_submarine": (84, "A", "Best mid-game raiding sub hull."),
    "sp_air_jet_engine": (82, "A", "Major speed/air superiority leap for mid/late air war."),
    "sp_nuclear_reactor": (76, "B", "Prerequisite for nuclear weapons in late stalemates."),
    "sp_nuclear_bomb": (78, "B", "Strategic deadlock breaker."),
    "sp_land_super_heavy_howitzer": (42, "C", "Niche siege artillery; defer unless fighting entrenched majors."),
    "sp_land_land_cruiser": (25, "D", "Win-more IC/supply trap; defer until war is already won."),
}

# Competitive MIO trait bonus weights (industrial output & combat efficiency prioritized).
_MIO_STAT_WEIGHTS = {
    "production_capacity_factor": 120.0,
    "production_efficiency_cap": 115.0,
    "production_efficiency_gain": 90.0,
    "build_cost_ic": -110.0,  # Negative IC cost = cheaper equipment = huge positive value!
    "soft_attack": 85.0,
    "breakthrough": 80.0,
    "air_attack": 85.0,
    "air_agility": 80.0,
    "air_defence": 60.0,
    "air_ground_attack": 80.0,
    "air_range": 45.0,
    "reliability": 50.0,
    "hard_attack": 55.0,
    "ap_attack": 55.0,
    "armor_value": 50.0,
    "defense": 45.0,
    "maximum_speed": 45.0,
    "lg_attack": 65.0,
    "hg_attack": 60.0,
    "torpedo_attack": 65.0,
    "sub_visibility": -75.0,
}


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


def calculate_intel_and_collab_planner(state, *, params=None, game_root=None):
    """Plan LaR agency creation, upgrades, operative recruitment, collaboration timing, and cryptology."""
    del game_root
    st = _dict(state)
    p = _dict(params)
    pol = _dict(st.get("politics"))
    intel = _dict(st.get("intelligence"))

    if intel.get("available") is not True:
        sup = pol.get("intelligence_supported") is True
        return {
            "available": False,
            "calculator": "intel_and_collab_planner",
            "reason": "INTELLIGENCE_NOT_OBSERVED" if sup else "INTELLIGENCE_NOT_SUPPORTED",
            "ready_actions": [],
            "key_milestones": [],
        }

    ag = _dict(intel.get("agency"))
    created = bool(ag.get("created"))
    in_creation = bool(ag.get("in_creation"))
    can_create = bool(ag.get("can_create"))
    free_civs = _i(ag.get("free_civ_factories"), _i(_dict(st.get("construction")).get("available_civilian_factories"), 0))
    free_slots = _i(ag.get("free_operative_slots"), 0)
    rec_ops = _list(intel.get("recruitable_operatives"))
    ops = [o for o in _list(intel.get("operatives")) if isinstance(o, dict)]
    upgrades = [u for u in _list(intel.get("upgrades")) if isinstance(u, dict)]
    crypto = _dict(intel.get("cryptology"))

    # Identify priority major targets from explicit param, war_plan, or active enemies
    priority_tags = []
    if isinstance(p.get("target_tag"), str) and p["target_tag"].strip():
        priority_tags.append(p["target_tag"].strip().upper())
    for wp in _list(_dict(_dict(st.get("strategic_plan")).get("current_plan")).get("war_plan")):
        if isinstance(wp, dict) and wp.get("target_tag"):
            t = str(wp["target_tag"]).strip().upper()
            if t not in priority_tags:
                priority_tags.append(t)
    for row in _list(_dict(pol.get("diplomacy")).get("targets")):
        if isinstance(row, dict) and row.get("at_war") is True and row.get("tag"):
            t = str(row["tag"]).strip().upper()
            if t not in priority_tags:
                priority_tags.append(t)

    # Map tag -> country_id, network strength, collab_pct
    cid_by_tag = {}
    for row in _list(_dict(pol.get("diplomacy")).get("targets")):
        if isinstance(row, dict) and row.get("tag") and row.get("country_id"):
            cid_by_tag[str(row["tag"]).upper()] = _i(row["country_id"], 0)
    net_by_tag = {
        str(n.get("tag") or "").upper(): _f(n.get("strength_pct") if n.get("strength_pct") is not None else n.get("strength"), 0.0)
        for n in _list(intel.get("intel_networks"))
        if isinstance(n, dict) and n.get("tag")
    }
    col_by_tag = {
        str(c.get("tag") or "").upper(): _f(c.get("collab_pct"), 0.0)
        for c in _list(intel.get("collaborations"))
        if isinstance(c, dict) and c.get("tag")
    }

    ready_actions = []
    # 1. Agency creation & high-value upgrade path (5 upgrades unlocks 2nd operative slot!)
    if not created and not in_creation:
        if can_create and free_civs >= _i(ag.get("creation_civ_cost"), 5):
            ready_actions.append({
                "operation": "intelligence.create_agency",
                "parameter": 0,
                "secondary": 0,
                "reason": f"Form Intelligence Agency ({ag.get('creation_civ_cost', 5)} CIV x {ag.get('creation_days', 30)}d) to start Collaboration Governments & Cryptology",
            })
    elif created:
        if free_slots > 0 and rec_ops:
            ready_actions.append({
                "operation": "intelligence.recruit_operative",
                "parameter": 0,
                "secondary": 0,
                "reason": f"Recruit operative into {free_slots} free slot(s)",
            })
        # High-ROI upgrade ranking: 5 cheap upgrades unlock slot #2; prioritize form_department, passive_defense, invisible_ink, localized_training_centers
        upg_priority = [
            "upgrade_form_department",
            "upgrade_decryption_boost",
            "upgrade_invisible_ink",
            "upgrade_localized_training_centers",
            "upgrade_passive_defense",
            "upgrade_anti_partisan",
            "upgrade_economy_civilian",
            "upgrade_army_department",
        ]
        by_ukey = {str(u.get("key") or ""): u for u in upgrades}
        if not ag.get("current_upgrade"):
            chosen_upg = None
            for uk in upg_priority:
                u = by_ukey.get(uk)
                if u and u.get("can_start") is True:
                    chosen_upg = u
                    break
            if chosen_upg is None:
                chosen_upg = next((u for u in upgrades if u.get("can_start") is True), None)
            if chosen_upg:
                tot_upgs = _i(ag.get("total_upgrade_levels"), 0)
                slot_note = f" ({max(0, 5 - tot_upgs)} more upgrade(s) to unlock 2nd operative slot)" if tot_upgs < 5 else ""
                ready_actions.append({
                    "operation": "intelligence.upgrade_agency",
                    "parameter": _i(chosen_upg.get("index"), 1),
                    "secondary": 0,
                    "upgrade_key": chosen_upg.get("key"),
                    "reason": f"Start agency upgrade {chosen_upg.get('key')} ({chosen_upg.get('civ_cost')} CIV x {chosen_upg.get('days')}d){slot_note}",
                })

    # 2. Collaboration Government plans per priority major target
    collab_plans = []
    for tag in priority_tags[:5]:
        cur_col = round(col_by_tag.get(tag, 0.0), 1)
        cur_net = round(net_by_tag.get(tag, 0.0), 1)
        is_major = tag in _HISTORICAL_MAJORS
        ops_needed = max(0, int((90.0 - cur_col + 29.9) // 30)) if is_major else (1 if cur_col < 30.0 else 0)
        est_days_total = (max(0, int((50.0 - cur_net) * 1.4)) if cur_net < 50.0 else 0) + ops_needed * 115
        can_launch_now = created and cur_net >= 50.0 and len(ops) >= 2 and cur_col < 90.0
        cid = cid_by_tag.get(tag, 0)
        collab_plans.append({
            "tag": tag,
            "country_id": cid,
            "is_major": is_major,
            "current_collab_pct": cur_col,
            "current_network_pct": cur_net,
            "recommended_extra_collabs": ops_needed,
            "surrender_limit_reduction_pct": round(min(30.0, ops_needed * 9.0), 1),
            "est_lead_time_days": est_days_total,
            "ready_to_start_operation": can_launch_now,
        })
        if can_launch_now and cid > 0:
            ready_actions.append({
                "operation": "intelligence.start_operation",
                "parameter": 0,
                "secondary": 0,
                "intel_op_spec": {"op": "operation_collaboration_government", "target": cid, "auto_commence": True, "auto_repeat": False},
                "reason": f"Launch Collaboration Government on {tag} (network={cur_net:.0f}%, collab={cur_col:.0f}% -> +30%)",
            })

    # 3. Cryptology decryption schedule & ready bonus activation
    crypto_targets = [t for t in _list(crypto.get("targets")) if isinstance(t, dict)]
    dec_power = _f(crypto.get("decryption_power"), 0.0)
    act_cnt = max(1, _i(crypto.get("active_decrypting_count"), 0))
    crypto_schedule = []
    for t in crypto_targets:
        rem = max(0.0, _f(t.get("required"), 0.0) - _f(t.get("progress"), 0.0))
        daily_rate = (dec_power / act_cnt) if (t.get("is_decrypting") and dec_power > 0) else 0.0
        eta_days = round(rem / daily_rate, 1) if daily_rate > 0 else None
        crypto_schedule.append({
            "country_id": _i(t.get("country_id"), 0),
            "tag": t.get("tag"),
            "is_decrypting": bool(t.get("is_decrypting")),
            "progress_pct": _f(t.get("progress_pct"), 0.0),
            "eta_days": eta_days,
            "fully_decrypted": bool(t.get("fully_decrypted")),
            "bonus_active": bool(t.get("bonus_active")),
            "can_activate_bonus": bool(t.get("can_activate_bonus")),
        })
        if t.get("can_activate_bonus") is True and _i(t.get("country_id"), 0) > 0:
            ready_actions.append({
                "operation": "intelligence.activate_decryption",
                "parameter": _i(t.get("country_id"), 0),
                "secondary": 0,
                "tag": t.get("tag"),
                "reason": f"100% cipher decrypted for {t.get('tag')}: activate 30-day combat/invasion bonus right before offensive",
            })

    if crypto.get("active") is True and _i(crypto.get("active_decrypting_count"), 0) == 0 and priority_tags:
        top_t = priority_tags[0]
        top_cid = cid_by_tag.get(top_t, 0)
        if top_cid > 0 and not any(t.get("country_id") == top_cid and t.get("fully_decrypted") for t in crypto_targets):
            ready_actions.append({
                "operation": "intelligence.set_decryption",
                "parameter": top_cid,
                "secondary": 1,
                "tag": top_t,
                "reason": f"Start decrypting priority target {top_t} (power={dec_power:.1f}/day)",
            })

    idle_ops = [
        o.get("id") for o in ops
        if str(o.get("mission") or o.get("mission_type") or "") in ("no_mission", "") and not o.get("busy_on_operation")
    ]
    headline = (
        f"Intel/Collab: agency={'created' if created else ('forming' if in_creation else 'none')}, "
        f"operatives={len(ops)} (idle={len(idle_ops)}, free_slots={free_slots}), "
        f"cryptology={'active' if crypto.get('active') else 'inactive'}, {len(ready_actions)} actionable step(s)."
    )
    return {
        "available": True,
        "calculator": "intel_and_collab_planner",
        "data_source": "live_runtime_memory",
        "agency_created": created,
        "agency_in_creation": in_creation,
        "operative_count": len(ops),
        "idle_operative_ids": idle_ops[:8],
        "free_operative_slots": free_slots,
        "total_upgrade_levels": _i(ag.get("total_upgrade_levels"), 0),
        "upgrades_to_second_slot": max(0, 5 - _i(ag.get("total_upgrade_levels"), 0)),
        "collaboration_plans": collab_plans,
        "cryptology_active": bool(crypto.get("active")),
        "decryption_power": round(dec_power, 2),
        "cryptology_schedule": crypto_schedule[:8],
        "ready_actions": ready_actions[:8],
        "summary_headline": headline,
        "key_milestones": [headline],
    }


def calculate_mio_and_special_project_planner(state, *, params=None, game_root=None):
    """Rank unlockable AAT MIO traits, unassigned production lines, and GdW Special Projects by ROI."""
    del game_root, params
    st = _dict(state)
    mio_st = _dict(st.get("mio"))
    prd = _dict(st.get("production"))
    sp = _dict(_dict(st.get("research")).get("special_projects"))

    mio_avail = mio_st.get("available") is True
    sp_avail = sp.get("available") is True
    if not mio_avail and not sp_avail:
        return {
            "available": False,
            "calculator": "mio_and_special_project_planner",
            "reason": "MIO_AND_SPECIAL_PROJECTS_UNAVAILABLE",
            "ready_actions": [],
            "key_milestones": [],
        }

    ready_actions = []

    # 1. Rank unlockable MIO traits across all MIOs with available_trait_points > 0
    mio_recs = []
    if mio_avail:
        for m in _list(mio_st.get("mios")):
            if not isinstance(m, dict):
                continue
            pts = _i(m.get("available_trait_points"), 0)
            if pts <= 0:
                continue
            best_traits = []
            for t in _list(m.get("traits")):
                if not isinstance(t, dict) or t.get("can_unlock") is not True:
                    continue
                bonuses = _dict(t.get("equipment_bonuses"))
                score = 0.0
                for bk, bv in bonuses.items():
                    w = _MIO_STAT_WEIGHTS.get(str(bk).lower(), 25.0)
                    score += _f(bv, 0.0) * w
                if score == 0.0:
                    score = 5.0  # Non-equipment org bonus trait (funds/capacity/policy)
                best_traits.append({
                    "trait_index": _i(t.get("index"), 0),
                    "trait_key": str(t.get("key") or ""),
                    "score": round(score, 2),
                    "equipment_bonuses": bonuses,
                })
            best_traits.sort(key=lambda x: (-x["score"], x["trait_index"]))
            if best_traits:
                top_t = best_traits[0]
                mio_recs.append({
                    "mio_index": _i(m.get("index"), 0),
                    "mio_key": str(m.get("key") or m.get("name") or ""),
                    "size": _i(m.get("size"), 0),
                    "available_trait_points": pts,
                    "recommended_trait": top_t,
                    "alternatives": best_traits[1:4],
                })
                ready_actions.append({
                    "operation": "mio.unlock_trait",
                    "parameter": _i(m.get("index"), 0),
                    "secondary": top_t["trait_index"],
                    "mio_key": str(m.get("key") or ""),
                    "trait_key": top_t["trait_key"],
                    "reason": f"Spend MIO point on {m.get('key')} -> {top_t['trait_key']} (score={top_t['score']})",
                })

    # Detect production lines with no MIO assigned
    unassigned_mio_lines = []
    if prd.get("mios_available") is True:
        for ln in _list(prd.get("lines")):
            if isinstance(ln, dict) and ln.get("mio_change_allowed") is True and ln.get("mio_id") in (None, "", "0000000000000000"):
                unassigned_mio_lines.append({
                    "line": ln.get("line"),
                    "equipment": ln.get("equipment"),
                    "factories": ln.get("factories") or ln.get("req"),
                })

    # 2. Rank Gotterdammerung Special Projects & idle facilities/scientists
    sp_ranked = []
    idle_staffed_facs = []
    unassigned_facs = []
    if sp_avail:
        facs = [f for f in _list(sp.get("facilities")) if isinstance(f, dict)]
        scis = [s for s in _list(sp.get("scientists")) if isinstance(s, dict)]
        for f in facs:
            if f.get("has_active_project") is True:
                continue
            if _i(f.get("assigned_scientist_id"), 0) > 0:
                idle_staffed_facs.append(f)
            else:
                unassigned_facs.append(f)
                # Recommend matching idle scientist
                f_specs = set(_list(f.get("specializations")))
                idle_sci = next(
                    (s for s in scis if s.get("available") is True and not s.get("assigned") and (
                        not f_specs or any(isinstance(sp_i, dict) and sp_i.get("key") in f_specs for sp_i in _list(s.get("specializations")))
                    )),
                    next((s for s in scis if s.get("available") is True and not s.get("assigned")), None),
                )
                if idle_sci and _i(f.get("id"), 0) > 0 and _i(idle_sci.get("id"), 0) > 0:
                    ready_actions.append({
                        "operation": "research.assign_scientist",
                        "parameter": _i(f.get("id"), 0),
                        "secondary": _i(idle_sci.get("id"), 0),
                        "reason": f"Assign idle scientist '{idle_sci.get('name')}' to facility {f.get('id')} ({f.get('building')})",
                    })

        for prj in _list(sp.get("projects")):
            if not isinstance(prj, dict) or prj.get("completed") is True:
                continue
            pkey = str(prj.get("key") or "")
            spec = str(prj.get("specialization") or "")
            base_w, tier, note = _SP_PRIORITY_WEIGHTS.get(pkey, (60, "B", "Standard special project; evaluate against breakthrough cost."))
            cost = _i(prj.get("breakthrough_cost"), 1)
            can_start = bool(prj.get("can_start"))
            adj_score = round(base_w / max(1.0, cost * 0.65) + (15.0 if can_start else 0.0), 1)
            sp_ranked.append({
                "index": _i(prj.get("index"), 0),
                "key": pkey,
                "specialization": spec,
                "breakthrough_cost": cost,
                "tier": tier,
                "can_start": can_start,
                "roi_score": adj_score,
                "rationale": note,
            })
        sp_ranked.sort(key=lambda r: (not r["can_start"], -r["roi_score"], r["breakthrough_cost"], r["index"]))

        if sp.get("start_project_supported") is True and idle_staffed_facs:
            used_facs = set()
            for prj in sp_ranked:
                if not prj["can_start"]:
                    continue
                fac = next(
                    (f for f in idle_staffed_facs if _i(f.get("id"), 0) not in used_facs and (
                        not prj["specialization"] or prj["specialization"] in _list(f.get("specializations"))
                    )),
                    None,
                )
                if fac:
                    fid = _i(fac.get("id"), 0)
                    used_facs.add(fid)
                    ready_actions.append({
                        "operation": "research.start_special_project",
                        "parameter": fid,
                        "secondary": prj["index"],
                        "project_key": prj["key"],
                        "reason": f"Start Tier-{prj['tier']} Special Project '{prj['key']}' in facility {fid} (ROI={prj['roi_score']})",
                    })

    headline = (
        f"MIO & Special Projects: {len(mio_recs)} MIO(s) with unspent points, "
        f"{len(unassigned_mio_lines)} line(s) missing MIO, "
        f"{sum(1 for x in sp_ranked if x['can_start'])} startable special project(s), {len(ready_actions)} ready action(s)."
    )
    return {
        "available": True,
        "calculator": "mio_and_special_project_planner",
        "data_source": "live_runtime_memory",
        "mio_trait_recommendations": mio_recs[:8],
        "unassigned_mio_lines": unassigned_mio_lines[:8],
        "special_projects_ranked": sp_ranked[:12],
        "breakthroughs": _dict(sp.get("breakthroughs")),
        "idle_staffed_facilities": [f.get("id") for f in idle_staffed_facs],
        "unassigned_facilities": [f.get("id") for f in unassigned_facs],
        "ready_actions": ready_actions[:10],
        "summary_headline": headline,
        "key_milestones": [headline],
    }

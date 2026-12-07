"""Unified router and Markdown overview renderer for HOI4 mathematical calculators.

Routes all 25 pure-stdlib runtime calculators (`template_optimizer`,
`frontline_allocator`, `combat_whatif`, `production_allocator`,
`industrial_planner`, `trade_roi`, `focus_scheduler`, `research_scheduler`,
`pp_scheduler`, `war_countdown_planner`, `capitulation_planner`,
`encirclement_planner`, `early_war_roi_planner`, `xp_optimizer`,
`aid_and_market_optimizer`, `infrastructure_and_conversion_roi`,
`law_tradeoff_calculator`, `supply_logistics_planner`,
`equipment_designer_optimizer`, `occupation_garrison_optimizer`,
`peace_conference_optimizer`, `puppet_and_annex_optimizer`,
`intel_and_collab_planner`, `mio_and_special_project_planner`,
`force_structure_optimizer`) plus `all_summary` for MCP tool `hoi4_calculate`,
resource `hoi4://calc/overview`, action advisories, and briefing dashboards.
"""

from datetime import date

try:
    import aid_market_calculator
    import capitulation_calculator
    import dlc_strategy_calculators
    import early_war_calculator
    import economy_calculators
    import encirclement_calculator
    import force_structure_calculator
    import hoi4_defines
    import infra_law_calculators
    import military_calculators
    import occupation_garrison_calculator
    import peace_and_puppet_calculators
    import supply_designer_calculators
    import template_calculator
    import time_calculators
    import xp_calculator
except ImportError:  # pragma: no cover - package import fallback
    from . import aid_market_calculator
    from . import capitulation_calculator
    from . import dlc_strategy_calculators
    from . import early_war_calculator
    from . import economy_calculators
    from . import encirclement_calculator
    from . import force_structure_calculator
    from . import hoi4_defines
    from . import infra_law_calculators
    from . import military_calculators
    from . import occupation_garrison_calculator
    from . import peace_and_puppet_calculators
    from . import supply_designer_calculators
    from . import template_calculator
    from . import time_calculators
    from . import xp_calculator


VALID_CALCULATORS = (
    "template_optimizer",
    "frontline_allocator",
    "combat_whatif",
    "production_allocator",
    "industrial_planner",
    "trade_roi",
    "focus_scheduler",
    "research_scheduler",
    "pp_scheduler",
    "war_countdown_planner",
    "capitulation_planner",
    "encirclement_planner",
    "early_war_roi_planner",
    "xp_optimizer",
    "aid_and_market_optimizer",
    "infrastructure_and_conversion_roi",
    "law_tradeoff_calculator",
    "supply_logistics_planner",
    "equipment_designer_optimizer",
    "occupation_garrison_optimizer",
    "peace_conference_optimizer",
    "puppet_and_annex_optimizer",
    "intel_and_collab_planner",
    "mio_and_special_project_planner",
    "force_structure_optimizer",
    "all_summary",
)


def _safe_subcalc(name, fn, *args, **kwargs):
    try:
        res = fn(*args, **kwargs)
        if isinstance(res, dict):
            return res
        return {"available": False, "reason": f"INVALID_RESULT:{name}"}
    except Exception as exc:
        return {"available": False, "reason": f"CALC_ERROR:{type(exc).__name__}:{exc}"}


def _summarize_production(res):
    if not res.get("available"):
        return {"available": False, "reason": res.get("reason") or "UNAVAILABLE"}
    actions = res.get("suggested_actions") or []
    proj = res.get("current_projection") or []
    rec = res.get("recommended_allocation") or []
    unprod = res.get("unproduced_deficits") or []

    max_def_row = None
    for row in proj:
        d = row.get("deficit") or 0.0
        if max_def_row is None or d > (max_def_row.get("deficit") or 0.0):
            max_def_row = row
    for row in unprod:
        d = row.get("deficit") or 0.0
        if max_def_row is None or d > (max_def_row.get("deficit") or 0.0):
            max_def_row = row

    fill_days = [
        r.get("current_days_to_fill")
        for r in rec
        if isinstance(r.get("current_days_to_fill"), (int, float))
    ]
    proj_days = [
        r.get("projected_days_to_fill")
        for r in rec
        if isinstance(r.get("projected_days_to_fill"), (int, float))
    ]
    out = {
        "available": True,
        "total_military_factories": res.get("total_military_factories"),
        "suggested_changes": len(actions),
        "top_actions": [
            {
                "line": a.get("parameter"),
                "equipment": a.get("equipment"),
                "from": a.get("current_factories"),
                "to": a.get("secondary"),
                "delta": a.get("delta"),
            }
            for a in actions[:5]
        ],
        "unproduced_deficits_count": len(unprod),
        "max_deficit": (
            {
                "archetype": max_def_row.get("archetype"),
                "equipment": max_def_row.get("equipment"),
                "deficit": max_def_row.get("deficit"),
                "current_days_to_fill": max_def_row.get("current_days_to_fill"),
            }
            if max_def_row is not None
            else None
        ),
    }
    if fill_days:
        out["longest_current_fill_days"] = max(fill_days)
    if proj_days:
        out["longest_projected_fill_days"] = max(proj_days)
    return out


def _summarize_industrial(res):
    if not res.get("available"):
        return {"available": False, "reason": res.get("reason") or "UNAVAILABLE"}
    opt_days = res.get("optimal_switch_for_mil_days") or {}
    opt_peak = res.get("optimal_switch_for_peak_mils") or {}
    top_states = res.get("top_build_states") or []
    return {
        "available": True,
        "start_date": res.get("start_date"),
        "target_war_date": res.get("target_war_date"),
        "total_months": res.get("total_months"),
        "optimal_switch_month": opt_days.get("switch_month"),
        "optimal_switch_date": opt_days.get("switch_date"),
        "mil_at_war_start": opt_days.get("mil_at_war_start"),
        "cumulative_mil_days": opt_days.get("cumulative_mil_days"),
        "optimal_peak_switch_month": opt_peak.get("switch_month"),
        "peak_mil_at_war_start": opt_peak.get("mil_at_war_start"),
        "top_build_state": (
            {
                "state_id": top_states[0].get("state_id"),
                "name": top_states[0].get("name"),
                "free_slots": top_states[0].get("free_slots"),
                "speed_multiplier": top_states[0].get("speed_multiplier"),
            }
            if top_states
            else None
        ),
    }


def _summarize_trade(res):
    if not res.get("available"):
        return {"available": False, "reason": res.get("reason") or "UNAVAILABLE"}
    evals = res.get("resource_evaluations") or []
    rec_imports = [
        {
            "resource": e.get("resource"),
            "shortfall": e.get("shortfall"),
            "seller_tag": (e.get("best_offer") or {}).get("seller_tag"),
            "import_units": (e.get("best_offer") or {}).get("import_units"),
            "civ_cost": (e.get("best_offer") or {}).get("civ_cost"),
            "mil_saved_per_civ": (e.get("best_offer") or {}).get("mil_saved_per_civ"),
        }
        for e in evals
        if e.get("verdict") == "import_recommended"
    ]
    cancels = [
        {
            "contract_id": c.get("contract_id"),
            "resource": c.get("resource"),
            "seller_tag": c.get("seller_tag"),
            "surplus": c.get("surplus"),
            "civ_freed": c.get("civ_freed"),
        }
        for c in (res.get("cancel_candidates") or [])
    ]
    ref_payback = {
        r.get("resource"): r.get("payback_days")
        for r in (res.get("refinery_roi") or [])
        if r.get("resource")
    }
    return {
        "available": True,
        "recommended_import_count": len(rec_imports),
        "recommended_imports": rec_imports[:5],
        "cancel_candidate_count": len(cancels),
        "cancel_candidates": cancels[:5],
        **({"refinery_payback_days": ref_payback} if ref_payback else {}),
    }


def _summarize_frontline(res):
    if not res.get("available"):
        return {"available": False, "reason": res.get("reason") or "UNAVAILABLE"}
    sectors = res.get("sectors") or []
    bottlenecks = res.get("supply_bottlenecks") or []
    moto = res.get("motorization_recommendations") or []
    return {
        "available": True,
        "summary": res.get("summary") or {},
        "sector_deltas": [
            {
                "sector_id": s.get("sector_id"),
                "name": s.get("name"),
                "current_divs": s.get("current_divs"),
                "recommended_divs": s.get("recommended_divs"),
                "delta_divs": s.get("delta_divs"),
                "max_supply_divs": s.get("max_supply_divs"),
                "supply_bottleneck": bool(s.get("supply_bottleneck")),
            }
            for s in sectors[:8]
        ],
        "bottleneck_sectors": [b.get("name") for b in bottlenecks[:6]],
        "motorization_count": len(moto),
    }


def _summarize_template(res):
    if not res.get("available"):
        return {"available": False, "reason": res.get("reason") or "UNAVAILABLE"}
    rankings = res.get("template_rankings") or []
    cands = res.get("upgrade_candidates") or []
    best = rankings[0] if rankings else None
    best_stats = (best.get("combat_stats") or {}) if best else {}
    top_up = cands[0] if cands else None
    return {
        "available": True,
        "role": res.get("role"),
        "terrain": res.get("terrain"),
        "army_xp": res.get("army_xp"),
        "template_count": len(rankings),
        "best_template": (
            {
                "index": best.get("index"),
                "name": best.get("name"),
                "division_count": best.get("division_count"),
                "combat_width": best_stats.get("combat_width"),
                "max_organization": best_stats.get("max_organization"),
                "soft_attack": best_stats.get("soft_attack"),
                "ic_cost": best_stats.get("ic_cost"),
                "width_efficiency": best.get("width_efficiency"),
                "score": best.get("score"),
            }
            if best is not None
            else None
        ),
        "top_upgrade": (
            {
                "base_template_name": top_up.get("base_template_name"),
                "xp_cost": top_up.get("xp_cost"),
                "affordable": top_up.get("affordable"),
                "width_efficiency": top_up.get("width_efficiency"),
                "stats_delta": top_up.get("stats_delta"),
                "step_count": len(top_up.get("steps") or []),
            }
            if top_up is not None
            else None
        ),
    }


def _summarize_combat_whatif(res):
    if not res.get("available"):
        return {"available": False, "reason": res.get("reason") or "UNAVAILABLE"}
    atk = res.get("attacker") or {}
    dfn = res.get("defender") or {}
    return {
        "available": True,
        "verdict": res.get("verdict"),
        "exchange_ratio": res.get("exchange_ratio"),
        "hp_exchange_ratio": res.get("hp_exchange_ratio"),
        "template_name": atk.get("template_name"),
        "terrain": (res.get("geography") or {}).get("terrain"),
        "defender_profile": dfn.get("profile"),
        "reason_summary": res.get("reason_summary"),
    }


def _summarize_focus_scheduler(res):
    if not res.get("available"):
        return {"available": False, "reason": res.get("reason") or "UNAVAILABLE"}
    sched = res.get("schedule") or []
    return {
        "available": True,
        "current_focus": res.get("current_focus"),
        "current_focus_remaining_days": res.get("current_focus_remaining_days"),
        "total_days_required": res.get("total_days_required"),
        "earliest_completion_date": res.get("earliest_completion_date"),
        "slack_days": res.get("slack_days"),
        "feasible_before_target": res.get("feasible_before_target"),
        "conflict_count": len(res.get("conflicts") or []),
        "recommended_next": [r.get("key") for r in sched[:5]],
        "ready_next_action": res.get("ready_next_action"),
    }


def _summarize_research_scheduler(res):
    if not res.get("available"):
        return {"available": False, "reason": res.get("reason") or "UNAVAILABLE"}
    ahead = res.get("ahead_of_time_analyses") or []
    sched = res.get("slot_schedule") or []
    return {
        "available": True,
        "slot_count": res.get("slot_count"),
        "speed_bonus": res.get("speed_bonus"),
        "ready_actions_count": len(res.get("ready_actions") or []),
        "ready_actions": (res.get("ready_actions") or [])[:4],
        "next_scheduled": [
            {
                "slot": r.get("slot"),
                "tech": r.get("tech"),
                "start_date": r.get("start_date"),
                "verdict": r.get("ahead_verdict"),
            }
            for r in sched[:6]
        ],
        "ahead_warnings": [
            {
                "tech": a.get("tech"),
                "verdict": a.get("verdict"),
                "best_start": a.get("best_efficiency_start_date"),
                "saves_days": a.get("waiting_saves_slot_days"),
            }
            for a in ahead
            if a.get("verdict") != "start_now"
        ][:4],
    }


def _summarize_pp_scheduler(res):
    if not res.get("available"):
        return {"available": False, "reason": res.get("reason") or "UNAVAILABLE"}
    opt = res.get("optimal_order") or []
    return {
        "available": True,
        "current_pp": res.get("current_pp"),
        "daily_pp_gain": res.get("daily_pp_gain"),
        "ready_actions": (res.get("ready_actions") or [])[:3],
        "optimal_order": [
            {
                "name": o.get("name"),
                "kind": o.get("kind"),
                "pp_cost": o.get("pp_cost"),
                "unlock_date": o.get("unlock_date"),
                "affordable_now": o.get("affordable_now"),
            }
            for o in opt[:5]
        ],
    }


def _summarize_war_countdown(res):
    if not res.get("available"):
        return {"available": False, "reason": res.get("reason") or "UNAVAILABLE"}
    ms = res.get("milestones") or []
    return {
        "available": True,
        "target_war_date": res.get("target_war_date"),
        "days_until_war": res.get("days_until_war"),
        "overall_readiness": res.get("overall_readiness"),
        "overdue_count": len(res.get("overdue_items") or []),
        "due_soon_count": len(res.get("due_soon_items") or []),
        "milestones": [
            {
                "id": m.get("id"),
                "latest_start_date": m.get("latest_start_date"),
                "status": m.get("status"),
            }
            for m in ms[:6]
        ],
    }


def _summarize_capitulation_planner(res):
    if not res.get("available"):
        return {"available": False, "reason": res.get("reason") or "UNAVAILABLE"}
    special_events = [
        {
            "id": sp.get("id"),
            "bypasses_vp_capitulation": sp.get("bypasses_vp_capitulation"),
            "feasible_by_land": sp.get("feasible_by_land"),
            "summary": sp.get("summary") or sp.get("title"),
        }
        for sp in (res.get("special_surrender_paths") or [])[:5]
        if isinstance(sp, dict)
    ]
    top_targets = [
        {
            "province_id": t.get("province_id"),
            "city_name": t.get("city_name"),
            "state_name": t.get("state_name"),
            "vp": t.get("vp"),
            "cumulative_surrender_pct": t.get("cumulative_surrender_pct"),
        }
        for t in (res.get("capture_targets") or [])[:6]
        if isinstance(t, dict)
    ]
    return {
        "available": True,
        "target_tag": res.get("target_tag"),
        "recommended_strategy": res.get("recommended_strategy"),
        "effective_surrender_limit": res.get("effective_surrender_limit"),
        "current_surrender_progress": res.get("current_surrender_progress"),
        "target_is_major": res.get("target_is_major"),
        "other_enemy_majors": res.get("other_enemy_majors") or [],
        "land_vp_sufficient": res.get("land_vp_sufficient"),
        "special_events": special_events,
        "top_targets": top_targets,
    }


def _summarize_encirclement_planner(res):
    if not res.get("available"):
        return {"available": False, "reason": res.get("reason") or "UNAVAILABLE"}
    raw_cut_off = res.get("already_cut_off_pockets") or []
    raw_opps = res.get("top_encirclement_opportunities") or []
    raw_risks = res.get("own_encirclement_risks") or []
    cut_off = [
        {
            "pocket_provinces": pk.get("pocket_provinces") or [],
            "size": pk.get("size"),
            "total_vp": pk.get("total_vp"),
            "has_port": pk.get("has_port"),
            "status": pk.get("status"),
            "states": pk.get("states") or [],
            "nearby_own_divisions": pk.get("nearby_own_divisions"),
        }
        for pk in raw_cut_off[:5]
        if isinstance(pk, dict)
    ]
    top_opps = [
        {
            "rank": o.get("rank"),
            "cut_provinces": o.get("cut_provinces") or [],
            "cut_size": o.get("cut_size"),
            "cut_labels": o.get("cut_labels") or [],
            "pattern": o.get("pattern"),
            "pocket_size": o.get("pocket_size"),
            "pocket_vps": o.get("pocket_vps"),
            "pocket_states": o.get("pocket_states") or [],
            "pocket_has_port": o.get("pocket_has_port"),
            "seal_status": o.get("seal_status"),
            "cut_difficulty": o.get("cut_difficulty"),
            "nearby_own_divisions": o.get("nearby_own_divisions"),
            "launch_provinces": o.get("launch_provinces") or [],
            "launch_armies": o.get("launch_armies") or [],
            "efficiency_score": o.get("efficiency_score"),
            "verdict": o.get("verdict"),
        }
        for o in raw_opps[:5]
        if isinstance(o, dict)
    ]
    own_risks = [
        {
            "severity": r.get("severity"),
            "cut_size": r.get("cut_size"),
            "bottleneck_provinces": r.get("bottleneck_provinces") or [],
            "bottleneck_labels": r.get("bottleneck_labels") or [],
            "at_risk_division_count": r.get("at_risk_division_count"),
            "has_port_escape": r.get("has_port_escape"),
            "hint": r.get("hint"),
        }
        for r in raw_risks[:5]
        if isinstance(r, dict)
    ]
    crit_risk = next((r for r in own_risks if r.get("severity") == "critical"), None)
    out = {
        "available": True,
        "player_tag": res.get("player_tag"),
        "target_tag": res.get("target_tag"),
        "enemy_tags": res.get("enemy_tags") or [],
        "at_war": bool(res.get("at_war")),
        "frontline_summary": res.get("frontline_summary") or {},
        "already_cut_off_count": len(raw_cut_off),
        "already_cut_off_pockets": cut_off,
        "opportunities_count": len(raw_opps),
        "top_opportunities": top_opps,
        "top_opportunity": top_opps[0] if top_opps else None,
        "own_risks_count": len(raw_risks),
        "own_encirclement_risks": own_risks,
        "critical_own_risk": crit_risk,
        "summary_headline": res.get("summary_headline"),
    }
    if res.get("reason"):
        out["reason"] = res["reason"]
    return out


def _summarize_early_war(res):
    if not res.get("available"):
        return {"available": False, "reason": res.get("reason") or "UNAVAILABLE"}
    top = res.get("top_target") if isinstance(res.get("top_target"), dict) else None
    targets = [
        {
            "rank": t.get("rank"),
            "tag": t.get("tag"),
            "net_roi_score": t.get("net_roi_score"),
            "verdict": t.get("verdict"),
            "loot_score": t.get("loot_score"),
            "diplomatic_risk_mult": t.get("diplomatic_risk_mult"),
            "military_difficulty": t.get("military_difficulty"),
            "core_states_gained": t.get("core_states_gained"),
            "total_vp": t.get("total_vp"),
            "is_land_neighbor": t.get("is_land_neighbor"),
        }
        for t in (res.get("targets") or [])[:5]
        if isinstance(t, dict)
    ]
    chains = [
        {
            "faction_name": c.get("faction_name"),
            "target_major_tag": c.get("target_major_tag"),
            "minors_knocked_out": c.get("minors_knocked_out") or [],
            "single_major_knockout": c.get("single_major_knockout"),
        }
        for c in (res.get("faction_chain_opportunities") or [])[:3]
        if isinstance(c, dict)
    ]
    baits = [
        {
            "bait_target_tag": b.get("bait_target_tag"),
            "guarantor_tag": b.get("guarantor_tag"),
            "clean_1v2_without_coalition": b.get("clean_1v2_without_coalition"),
        }
        for b in (res.get("guarantee_bait_opportunities") or [])[:3]
        if isinstance(b, dict)
    ]
    return {
        "available": True,
        "player_tag": res.get("player_tag"),
        "current_world_tension_pct": res.get("current_world_tension_pct"),
        "candidate_count": res.get("candidate_count", 0),
        "top_target_tag": top.get("tag") if top else None,
        "top_target_verdict": top.get("verdict") if top else None,
        "top_net_roi_score": top.get("net_roi_score") if top else None,
        "top_target": targets[0] if targets else None,
        "top_targets": targets,
        "faction_chain_count": len(res.get("faction_chain_opportunities") or []),
        "faction_chains": chains,
        "guarantee_bait_count": len(res.get("guarantee_bait_opportunities") or []),
        "guarantee_baits": baits,
        "multi_justify_windows_count": len(res.get("multi_justify_windows") or []),
        "summary_headline": res.get("summary_headline"),
    }


def _summarize_xp_optimizer(res):
    if not res.get("available"):
        return {"available": False, "reason": res.get("reason") or "UNAVAILABLE"}
    doc_xp = res.get("doctrine_xp") or {}
    domains = {}
    fastest_days = None
    fastest_domain = None
    for dom in ("army", "navy", "air"):
        d_res = res.get(dom)
        if not isinstance(d_res, dict):
            continue
        fc = d_res.get("fastest_combo") or {}
        days_val = fc.get("days_to_target")
        domains[dom] = {
            "current_xp": d_res.get("current_xp"),
            "target_xp": d_res.get("target_xp"),
            "xp_needed": d_res.get("xp_needed"),
            "current_daily_xp": d_res.get("current_estimated_daily_xp"),
            "fastest_daily_xp": fc.get("combined_daily_xp"),
            "fastest_days_to_target": days_val,
            "projected_target_date": fc.get("projected_target_date"),
            "pp_required": fc.get("pp_required"),
            "pp_affordable_now": fc.get("pp_affordable_now"),
            "zero_attrition": fc.get("zero_attrition"),
            "ready_actions_count": len(d_res.get("ready_actions") or []),
        }
        if isinstance(days_val, (int, float)) and (fastest_days is None or days_val < fastest_days):
            fastest_days = days_val
            fastest_domain = dom
    army_info = domains.get("army") or {}
    return {
        "available": True,
        "player_tag": res.get("player_tag"),
        "at_war": bool(res.get("at_war")),
        "doctrine_xp": doc_xp,
        "army_xp": doc_xp.get("army"),
        "navy_xp": doc_xp.get("navy"),
        "air_xp": doc_xp.get("air"),
        "army_fastest_days_to_target": army_info.get("fastest_days_to_target"),
        "fastest_domain": fastest_domain,
        "fastest_days_to_target": fastest_days,
        "domains": domains,
        "ready_actions_count": len(res.get("ready_actions") or []),
        "ready_actions": (res.get("ready_actions") or [])[:5],
    }


def _summarize_aid_and_market(res):
    if not res.get("available"):
        return {"available": False, "reason": res.get("reason") or "UNAVAILABLE"}
    pending = res.get("pending_incoming_aid") or {}
    donors_info = res.get("eligible_aid_donors") or {}
    top_donors = donors_info.get("top_donors") or []
    top_donor = top_donors[0] if (top_donors and isinstance(top_donors[0], dict)) else None
    bvb = res.get("buy_vs_build_market_analysis") or {}
    items = [it for it in (bvb.get("items") or []) if isinstance(it, dict)]
    market_favored_count = sum(
        1
        for it in items
        if it.get("verdict") == "market_buy_strongly_favored"
        or it.get("market_vs_build_verdict") == "market_buy_strongly_favored"
    )
    guide = res.get("legal_deficit_signaling_guide") or {}
    return {
        "available": True,
        "player_tag": res.get("player_tag"),
        "at_war": bool(res.get("at_war")),
        "pending_aid_count": int(pending.get("acceptable_aid_count") or 0),
        "donor_candidate_count": int(donors_info.get("candidate_count") or 0),
        "top_donor_tag": top_donor.get("tag") if top_donor else None,
        "top_donor_score": top_donor.get("score") if top_donor else None,
        "top_donor_route": top_donor.get("route_type") if top_donor else None,
        "overall_verdict": bvb.get("overall_verdict"),
        "market_items_count": len(items),
        "market_favored_count": market_favored_count,
        "recommended_queue_divisions": guide.get("recommended_queue_divisions"),
        "ready_actions_count": len(res.get("ready_actions") or []),
        "ready_actions": (res.get("ready_actions") or [])[:5],
        "summary_headline": res.get("summary_headline"),
    }


def _summarize_infra_conversion(res):
    if not res.get("available"):
        return {"available": False, "reason": res.get("reason") or "UNAVAILABLE"}
    conv = res.get("conversion_vs_new_mil") or {}
    ranks = [r for r in (res.get("state_infra_rankings") or []) if isinstance(r, dict)]
    top = ranks[0] if ranks else None
    upgrade_first_cnt = sum(1 for r in ranks if str(r.get("verdict") or "").startswith("upgrade_infra_first"))
    return {
        "available": True,
        "start_date": res.get("start_date"),
        "target_war_date": res.get("target_war_date"),
        "horizon_months": res.get("horizon_months"),
        "recommended_strategy": conv.get("recommended_strategy"),
        "optimal_conversion_start_months_before_war": conv.get("optimal_conversion_start_months_before_war"),
        "optimal_conversion_start_date": conv.get("optimal_conversion_start_date"),
        "civ_vs_conversion_payback_days": conv.get("civ_vs_conversion_payback_days"),
        "upgrade_infra_first_count": upgrade_first_cnt,
        "top_infra_state": (
            {
                "state_id": top.get("state_id"),
                "name": top.get("name"),
                "infrastructure": top.get("infrastructure"),
                "verdict": top.get("verdict"),
                "net_roi_ratio": top.get("net_roi_ratio"),
            }
            if top
            else None
        ),
    }


def _summarize_law_tradeoff(res):
    if not res.get("available"):
        return {"available": False, "reason": res.get("reason") or "UNAVAILABLE"}
    tr = res.get("trade_law_analysis") or {}
    con = res.get("conscription_analysis") or {}
    ec = res.get("economy_law_analysis") or {}
    tot_audit = ec.get("total_mobilization_manpower_audit") or {}
    ready = res.get("ready_actions") or []
    return {
        "available": True,
        "current_date": res.get("current_date"),
        "installed_economy_law": ec.get("installed_economy_law"),
        "recommended_economy_law": ec.get("recommended_economy_law"),
        "installed_trade_law": tr.get("installed_trade_law"),
        "recommended_trade_law": tr.get("recommended_trade_law"),
        "installed_conscription_law": con.get("installed_conscription_law"),
        "recommended_conscription_law": con.get("recommended_conscription_law"),
        "days_until_manpower_exhaustion": con.get("days_until_manpower_exhaustion"),
        "latest_switch_date": con.get("latest_switch_date"),
        "premature_service_by_requirement_warning": bool(con.get("premature_service_by_requirement_warning")),
        "tot_mob_manpower_wipeout_risk": bool(tot_audit.get("manpower_wipeout_risk")),
        "ready_actions_count": len(ready),
        "ready_actions": ready[:3],
    }


def _summarize_supply_logistics(res):
    if not res.get("available"):
        return {"available": False, "reason": res.get("reason") or "UNAVAILABLE"}
    stock = res.get("logistics_stockpile_audit") or {}
    hub = res.get("hub_motorization_plan") or {}
    cure = res.get("supply_cure_options") or {}
    ready = res.get("ready_actions") or []
    return {
        "available": True,
        "player_tag": res.get("player_tag"),
        "trucks_available": stock.get("trucks_available"),
        "max_motorization_upgrades_affordable": stock.get("max_motorization_upgrades_affordable"),
        "trains_available": stock.get("trains_available"),
        "train_shortage_warning": bool(stock.get("train_shortage_warning")),
        "convoys_available": stock.get("convoys_available"),
        "convoy_safety_margin": stock.get("convoy_safety_margin"),
        "convoy_shortage_warning": bool(stock.get("convoy_shortage_warning")),
        "recommended_upgrade_count": hub.get("recommended_upgrade_count"),
        "low_supply_unit_count": cure.get("low_supply_unit_count"),
        "low_supply_pockets_count": len(cure.get("low_supply_pockets") or []),
        "ready_actions_count": len(ready),
        "ready_actions": ready[:5],
    }


def _summarize_equipment_designer(res):
    if not res.get("available"):
        return {"available": False, "reason": res.get("reason") or "UNAVAILABLE"}
    fa = res.get("fleet_audit") or {}
    aa = res.get("air_wing_audit") or {}
    tb = res.get("tank_blueprint") or {}
    ab = res.get("air_blueprint") or {}
    nb = res.get("navy_blueprint") or {}
    return {
        "available": True,
        "player_tag": res.get("player_tag"),
        "domain": res.get("domain"),
        "tech_eras": res.get("tech_eras") or {},
        "researched_tech_count": res.get("researched_tech_count"),
        "tank_role": tb.get("role"),
        "tank_ic_cost": tb.get("estimated_ic_cost") or tb.get("ic_cost"),
        "air_role": ab.get("role"),
        "air_range_km": ab.get("estimated_range_km") or ab.get("range_km"),
        "air_wing_audit_warnings_count": len(aa.get("warnings") or []),
        "navy_role": nb.get("role"),
        "fleet_audit": {
            "available": bool(fa.get("available")),
            "fleet_count": fa.get("fleet_count", 0),
            "task_force_count": fa.get("task_force_count", 0),
            "total_ships": fa.get("total_ships", 0),
            "screening_deficit_count": fa.get("screening_deficit_count", 0),
            "carrier_overcrowding_count": fa.get("carrier_overcrowding_count", 0),
            "warnings": (fa.get("warnings") or [])[:4],
        },
    }


def _is_at_war(state):
    st = state if isinstance(state, dict) else {}
    mil = st.get("military") or {}
    wc = mil.get("war_context") or {}
    war_d = mil.get("war") or {}
    dip = (st.get("politics") or {}).get("diplomacy") or {}
    return bool(
        wc.get("at_war")
        or war_d.get("at_war")
        or dip.get("war_opponents")
        or wc.get("opponents")
        or war_d.get("opponents")
        or any(isinstance(r, dict) and r.get("at_war") is True for r in (dip.get("targets") or []))
    )


def _has_war_or_war_plan(state):
    st = state if isinstance(state, dict) else {}
    sp = (st.get("strategic_plan") or {}).get("current_plan") or {}
    return _is_at_war(st) or bool(sp.get("war_plan"))


def _run_all_summary(state, *, params=None, game_root=None):
    st = state if isinstance(state, dict) else {}
    p = params if isinstance(params, dict) else {}

    def _sub_params(key):
        sub = p.get(key)
        return dict(sub) if isinstance(sub, dict) else None

    ind_params = _sub_params("industrial_planner")
    if ind_params is None:
        war_dt = time_calculators._earliest_war_plan_date(st)
        if war_dt is not None:
            ind_params = {"target_war_date": war_dt.isoformat()}

    prod = _safe_subcalc(
        "production_allocator",
        economy_calculators.calculate_production_allocator,
        st,
        params=_sub_params("production_allocator"),
    )
    ind = _safe_subcalc(
        "industrial_planner",
        economy_calculators.calculate_industrial_planner,
        st,
        params=ind_params,
        game_root=game_root,
    )
    trd = _safe_subcalc(
        "trade_roi",
        economy_calculators.calculate_trade_roi,
        st,
        params=_sub_params("trade_roi"),
        game_root=game_root,
    )
    flt = _safe_subcalc(
        "frontline_allocator",
        military_calculators.calculate_frontline_allocator,
        st,
        params=_sub_params("frontline_allocator"),
        game_root=game_root,
    )
    tmpl = _safe_subcalc(
        "template_optimizer",
        template_calculator.optimize_template,
        st,
        params=_sub_params("template_optimizer"),
        game_root=game_root,
    )
    cwi = _safe_subcalc(
        "combat_whatif",
        military_calculators.calculate_combat_whatif,
        st,
        params=_sub_params("combat_whatif"),
        game_root=game_root,
    )
    foc = _safe_subcalc(
        "focus_scheduler",
        time_calculators.calculate_focus_scheduler,
        st,
        params=_sub_params("focus_scheduler"),
        game_root=game_root,
    )
    res_calc = _safe_subcalc(
        "research_scheduler",
        time_calculators.calculate_research_scheduler,
        st,
        params=_sub_params("research_scheduler"),
        game_root=game_root,
    )
    pp = _safe_subcalc(
        "pp_scheduler",
        time_calculators.calculate_pp_scheduler,
        st,
        params=_sub_params("pp_scheduler"),
        game_root=game_root,
    )
    wcp = _safe_subcalc(
        "war_countdown_planner",
        time_calculators.calculate_war_countdown_planner,
        st,
        params=_sub_params("war_countdown_planner"),
        game_root=game_root,
    )
    cap_params = _sub_params("capitulation_planner")
    if cap_params is None and p.get("target_tag"):
        cap_params = {"target_tag": p.get("target_tag")}
    if _has_war_or_war_plan(st) or cap_params is not None or "capitulation_planner" in p:
        cap = _safe_subcalc(
            "capitulation_planner",
            capitulation_calculator.calculate_capitulation_planner,
            st,
            params=cap_params,
            game_root=game_root,
        )
        cap_summary = _summarize_capitulation_planner(cap)
    else:
        cap_summary = {"available": False, "reason": "PEACETIME_NO_WAR_OR_PLAN"}

    enc_params = _sub_params("encirclement_planner")
    if enc_params is None and p.get("target_tag"):
        enc_params = {"target_tag": p.get("target_tag")}
    if _is_at_war(st) or enc_params is not None or "encirclement_planner" in p:
        enc = _safe_subcalc(
            "encirclement_planner",
            encirclement_calculator.calculate_encirclement_planner,
            st,
            params=enc_params,
            game_root=game_root,
        )
        enc_summary = _summarize_encirclement_planner(enc)
    else:
        enc_summary = {"available": False, "reason": "PEACETIME_NOT_AT_WAR"}

    ew_params = _sub_params("early_war_roi_planner")
    if not _is_at_war(st) or ew_params is not None or "early_war_roi_planner" in p:
        ew = _safe_subcalc(
            "early_war_roi_planner",
            early_war_calculator.calculate_early_war_roi_planner,
            st,
            params=ew_params,
            game_root=game_root,
        )
        ew_summary = _summarize_early_war(ew)
    else:
        ew_summary = {"available": False, "reason": "WARTIME_ALREADY_AT_WAR"}

    xp_res = _safe_subcalc(
        "xp_optimizer",
        xp_calculator.calculate_xp_optimizer,
        st,
        params=_sub_params("xp_optimizer"),
        game_root=game_root,
    )
    aid_res = _safe_subcalc(
        "aid_and_market_optimizer",
        aid_market_calculator.calculate_aid_and_market_optimizer,
        st,
        params=_sub_params("aid_and_market_optimizer"),
        game_root=game_root,
    )
    inf_res = _safe_subcalc(
        "infrastructure_and_conversion_roi",
        infra_law_calculators.calculate_infrastructure_and_conversion_roi,
        st,
        params=_sub_params("infrastructure_and_conversion_roi"),
        game_root=game_root,
    )
    law_res = _safe_subcalc(
        "law_tradeoff_calculator",
        infra_law_calculators.calculate_law_tradeoff_calculator,
        st,
        params=_sub_params("law_tradeoff_calculator"),
        game_root=game_root,
    )
    sup_res = _safe_subcalc(
        "supply_logistics_planner",
        supply_designer_calculators.calculate_supply_logistics_planner,
        st,
        params=_sub_params("supply_logistics_planner"),
        game_root=game_root,
    )
    eqd_res = _safe_subcalc(
        "equipment_designer_optimizer",
        supply_designer_calculators.calculate_equipment_designer_optimizer,
        st,
        params=_sub_params("equipment_designer_optimizer"),
        game_root=game_root,
    )
    occ_res = _safe_subcalc(
        "occupation_garrison_optimizer",
        occupation_garrison_calculator.calculate_occupation_garrison_optimizer,
        st,
        params=_sub_params("occupation_garrison_optimizer"),
        game_root=game_root,
    )
    pc_res = _safe_subcalc(
        "peace_conference_optimizer",
        peace_and_puppet_calculators.calculate_peace_conference_optimizer,
        st,
        params=_sub_params("peace_conference_optimizer"),
        game_root=game_root,
    )
    pup_res = _safe_subcalc(
        "puppet_and_annex_optimizer",
        peace_and_puppet_calculators.calculate_puppet_and_annex_optimizer,
        st,
        params=_sub_params("puppet_and_annex_optimizer"),
        game_root=game_root,
    )
    ic_intel_res = _safe_subcalc(
        "intel_and_collab_planner",
        dlc_strategy_calculators.calculate_intel_and_collab_planner,
        st,
        params=_sub_params("intel_and_collab_planner"),
        game_root=game_root,
    )
    msp_res = _safe_subcalc(
        "mio_and_special_project_planner",
        dlc_strategy_calculators.calculate_mio_and_special_project_planner,
        st,
        params=_sub_params("mio_and_special_project_planner"),
        game_root=game_root,
    )
    fso_res = _safe_subcalc(
        "force_structure_optimizer",
        force_structure_calculator.calculate_force_structure_optimizer,
        st,
        params=_sub_params("force_structure_optimizer"),
        game_root=game_root,
    )

    return {
        "available": True,
        "calculator": "all_summary",
        "production_allocator": _summarize_production(prod),
        "industrial_planner": _summarize_industrial(ind),
        "trade_roi": _summarize_trade(trd),
        "frontline_allocator": _summarize_frontline(flt),
        "template_optimizer": _summarize_template(tmpl),
        "combat_whatif": _summarize_combat_whatif(cwi),
        "focus_scheduler": _summarize_focus_scheduler(foc),
        "research_scheduler": _summarize_research_scheduler(res_calc),
        "pp_scheduler": _summarize_pp_scheduler(pp),
        "war_countdown_planner": _summarize_war_countdown(wcp),
        "capitulation_planner": cap_summary,
        "encirclement_planner": enc_summary,
        "early_war_roi_planner": ew_summary,
        "xp_optimizer": _summarize_xp_optimizer(xp_res),
        "aid_and_market_optimizer": _summarize_aid_and_market(aid_res),
        "infrastructure_and_conversion_roi": _summarize_infra_conversion(inf_res),
        "law_tradeoff_calculator": _summarize_law_tradeoff(law_res),
        "supply_logistics_planner": _summarize_supply_logistics(sup_res),
        "equipment_designer_optimizer": _summarize_equipment_designer(eqd_res),
        "occupation_garrison_optimizer": _summarize_occupation_garrison(occ_res),
        "peace_conference_optimizer": _summarize_generic_calc(pc_res),
        "puppet_and_annex_optimizer": _summarize_generic_calc(pup_res),
        "intel_and_collab_planner": _summarize_generic_calc(ic_intel_res),
        "mio_and_special_project_planner": _summarize_generic_calc(msp_res),
        "force_structure_optimizer": _summarize_force_structure(fso_res),
    }


def _summarize_force_structure(res):
    if not res.get("available"):
        return {"available": False, "reason": res.get("reason") or "UNAVAILABLE"}
    cur = res.get("current_army") or {}
    lh = res.get("line_holder_plan") or {}
    mf = res.get("main_force_plan") or {}
    cons = res.get("consolidation_plan") or {}
    return {
        "available": True,
        "verdict": res.get("verdict"),
        "summary_headline": res.get("summary_headline"),
        "total_divisions": cur.get("total_divisions"),
        "avg_strength_pct": cur.get("avg_strength_pct"),
        "infantry_equipment_deficit": cur.get("infantry_equipment_deficit"),
        "filler_tier": lh.get("tier"),
        "recommended_filler_divs": lh.get("recommended_divisions"),
        "recommended_main_divs": mf.get("recommended_divisions"),
        "should_downsize": bool(cons.get("should_downsize")),
        "recommended_disband_count": cons.get("recommended_disband_count", 0),
        "ready_actions_count": len(res.get("ready_actions") or []),
        "ready_actions": (res.get("ready_actions") or [])[:3],
    }


def _summarize_generic_calc(res):
    if not res.get("available"):
        return {"available": False, "reason": res.get("reason") or "UNAVAILABLE"}
    return {
        "available": True,
        "summary_headline": res.get("summary_headline"),
        "ready_actions_count": len(res.get("ready_actions") or []),
        "ready_actions": (res.get("ready_actions") or [])[:3],
    }


def _summarize_occupation_garrison(res):
    if not res.get("available"):
        return {"available": False, "reason": res.get("reason") or "UNAVAILABLE"}
    return {
        "available": True,
        "default_law": res.get("default_law"),
        "recommended_default_law": res.get("recommended_default_law"),
        "template_switch_recommended": bool(res.get("template_switch_recommended")),
        "best_garrison_template": (res.get("best_garrison_template") or {}).get("name"),
        "total_garrison_manpower_need": res.get("total_garrison_manpower_need", 0),
        "occupied_country_count": res.get("occupied_country_count", 0),
        "max_resistance": res.get("max_resistance", 0.0),
        "min_fulfillment_pct": res.get("min_fulfillment_pct", 100.0),
        "ready_actions_count": len(res.get("ready_actions") or []),
        "ready_actions": (res.get("ready_actions") or [])[:3],
    }


def run_calculator(state, calculator, *, params=None, game_root=None):
    """Dispatch to one of the 20 mathematical calculators or `all_summary`."""
    if not isinstance(calculator, str) or calculator not in VALID_CALCULATORS:
        raise ValueError(f"UNKNOWN_CALCULATOR:{calculator}")
    if calculator == "template_optimizer":
        return template_calculator.optimize_template(state, params=params, game_root=game_root)
    if calculator == "frontline_allocator":
        return military_calculators.calculate_frontline_allocator(state, params=params, game_root=game_root)
    if calculator == "combat_whatif":
        return military_calculators.calculate_combat_whatif(state, params=params, game_root=game_root)
    if calculator == "production_allocator":
        return economy_calculators.calculate_production_allocator(state, params=params)
    if calculator == "industrial_planner":
        return economy_calculators.calculate_industrial_planner(state, params=params, game_root=game_root)
    if calculator == "trade_roi":
        return economy_calculators.calculate_trade_roi(state, params=params, game_root=game_root)
    if calculator == "focus_scheduler":
        return time_calculators.calculate_focus_scheduler(state, params=params, game_root=game_root)
    if calculator == "research_scheduler":
        return time_calculators.calculate_research_scheduler(state, params=params, game_root=game_root)
    if calculator == "pp_scheduler":
        return time_calculators.calculate_pp_scheduler(state, params=params, game_root=game_root)
    if calculator == "war_countdown_planner":
        return time_calculators.calculate_war_countdown_planner(state, params=params, game_root=game_root)
    if calculator == "capitulation_planner":
        return capitulation_calculator.calculate_capitulation_planner(state, params=params, game_root=game_root)
    if calculator == "encirclement_planner":
        return encirclement_calculator.calculate_encirclement_planner(state, params=params, game_root=game_root)
    if calculator == "early_war_roi_planner":
        return early_war_calculator.calculate_early_war_roi_planner(state, params=params, game_root=game_root)
    if calculator == "xp_optimizer":
        return xp_calculator.calculate_xp_optimizer(state, params=params, game_root=game_root)
    if calculator == "aid_and_market_optimizer":
        return aid_market_calculator.calculate_aid_and_market_optimizer(state, params=params, game_root=game_root)
    if calculator == "infrastructure_and_conversion_roi":
        return infra_law_calculators.calculate_infrastructure_and_conversion_roi(state, params=params, game_root=game_root)
    if calculator == "law_tradeoff_calculator":
        return infra_law_calculators.calculate_law_tradeoff_calculator(state, params=params, game_root=game_root)
    if calculator == "supply_logistics_planner":
        return supply_designer_calculators.calculate_supply_logistics_planner(state, params=params, game_root=game_root)
    if calculator == "equipment_designer_optimizer":
        return supply_designer_calculators.calculate_equipment_designer_optimizer(state, params=params, game_root=game_root)
    if calculator == "occupation_garrison_optimizer":
        return occupation_garrison_calculator.calculate_occupation_garrison_optimizer(state, params=params, game_root=game_root)
    if calculator == "peace_conference_optimizer":
        return peace_and_puppet_calculators.calculate_peace_conference_optimizer(state, params=params, game_root=game_root)
    if calculator == "puppet_and_annex_optimizer":
        return peace_and_puppet_calculators.calculate_puppet_and_annex_optimizer(state, params=params, game_root=game_root)
    if calculator == "intel_and_collab_planner":
        return dlc_strategy_calculators.calculate_intel_and_collab_planner(state, params=params, game_root=game_root)
    if calculator == "mio_and_special_project_planner":
        return dlc_strategy_calculators.calculate_mio_and_special_project_planner(state, params=params, game_root=game_root)
    if calculator == "force_structure_optimizer":
        return force_structure_calculator.calculate_force_structure_optimizer(state, params=params, game_root=game_root)
    return _run_all_summary(state, params=params, game_root=game_root)


def _is_aid_popup_msg(popup):
    if not isinstance(popup, dict) or not popup.get("can_accept"):
        return False
    blob = " ".join(str(popup.get(k) or "").lower() for k in ("kind", "title", "description", "source"))
    return any(
        tok in blob
        for tok in ("lend", "lease", "aid", "expedition", "volunteer", "租借", "远征军", "志愿军", "军援", "援助")
    )


def _extract_recommendation_context(state):
    """Extract cheap scalar signals from live runtime state to gate calculator evaluators."""
    st = state if isinstance(state, dict) else {}
    at_war = _is_at_war(st)
    sp = (st.get("strategic_plan") or {}).get("current_plan") or {}
    has_war_plan = isinstance(sp, dict) and bool(sp.get("war_plan"))
    map_obj = st.get("map")
    has_live_map = isinstance(map_obj, dict) and map_obj.get("available") is not False and bool(map_obj.get("provinces"))
    cur_dt = time_calculators._extract_current_date(st)

    pol = st.get("politics") if isinstance(st.get("politics"), dict) else {}
    pol_scale = float(pol.get("fixed_scale") or 100000.0) or 100000.0
    pp_val = (pol.get("summary") or {}).get("political_power")
    if not isinstance(pp_val, (int, float)) or isinstance(pp_val, bool):
        pp_raw = pol.get("political_power_raw")
        try:
            pp_val = float(pp_raw) / pol_scale if pp_raw is not None else 0.0
        except (TypeError, ValueError):
            pp_val = 0.0
    pp_val = float(pp_val)

    mil = st.get("military") if isinstance(st.get("military"), dict) else {}
    trn = mil.get("training") if isinstance(mil.get("training"), dict) else {}
    army_xp = trn.get("army_xp")
    if not isinstance(army_xp, (int, float)) or isinstance(army_xp, bool):
        if trn.get("army_xp_raw") is not None:
            try:
                army_xp = float(trn["army_xp_raw"]) / float(trn.get("army_xp_scale") or 100000.0)
            except (TypeError, ValueError, ZeroDivisionError):
                army_xp = None
        else:
            army_xp = None
    if army_xp is None:
        doc_xp = (pol.get("doctrine_xp") or {}).get("army")
        if isinstance(doc_xp, (int, float)) and not isinstance(doc_xp, bool):
            army_xp = float(doc_xp)

    con = st.get("construction") if isinstance(st.get("construction"), dict) else {}
    civ_free = con.get("available_civilian_factories")
    civ_free = civ_free if isinstance(civ_free, int) and not isinstance(civ_free, bool) else 0

    prd = st.get("production") if isinstance(st.get("production"), dict) else {}
    mil_free = prd.get("available_military_factories")
    mil_free = mil_free if isinstance(mil_free, int) and not isinstance(mil_free, bool) else 0
    mil_total = prd.get("military_factories") if prd.get("military_factories") is not None else con.get("military_factories")

    inv = st.get("inventory") if isinstance(st.get("inventory"), dict) else {}
    sh = inv.get("shortages") if isinstance(inv.get("shortages"), dict) else {}
    sh_scale = float(sh.get("fixed_scale") or 100000.0) or 100000.0
    has_eq_shortages = False
    has_severe_deficit = False
    for row in (sh.get("entries") or []):
        if not isinstance(row, dict):
            continue
        df = row.get("deficit")
        if df is None and row.get("deficit_raw") is not None:
            try:
                df = float(row["deficit_raw"]) / sh_scale
            except (TypeError, ValueError):
                df = 0.0
        bal = row.get("balance")
        if bal is None and row.get("balance_raw") is not None:
            try:
                bal = float(row["balance_raw"]) / sh_scale
            except (TypeError, ValueError):
                bal = None
        df_val = float(df) if isinstance(df, (int, float)) and not isinstance(df, bool) else 0.0
        if df_val > 0.0 or (isinstance(bal, (int, float)) and bal < 0.0):
            has_eq_shortages = True
        if df_val >= 2000.0:
            db = row.get("daily_balance")
            if db is None and row.get("daily_balance_raw") is not None:
                try:
                    db = float(row["daily_balance_raw"]) / sh_scale
                except (TypeError, ValueError):
                    db = None
            dtf = row.get("days_to_fill")
            if (isinstance(db, (int, float)) and db <= 0.0) or (isinstance(dtf, (int, float)) and dtf > 180) or db is None:
                has_severe_deficit = True

    popups = (st.get("events") or {}).get("popups") if isinstance(st.get("events"), dict) else []
    has_acceptable_aid_popup = any(_is_aid_popup_msg(p) for p in (popups or []))

    return {
        "at_war": at_war,
        "has_war_plan": has_war_plan,
        "has_live_map": has_live_map,
        "map_obj": map_obj if has_live_map else {},
        "year": cur_dt.year,
        "pol": pol,
        "pp": pp_val,
        "mil": mil,
        "trn": trn,
        "army_xp": army_xp,
        "con": con,
        "civ_free": civ_free,
        "prd": prd,
        "mil_free": mil_free,
        "mil_total": mil_total,
        "has_eq_shortages": has_eq_shortages,
        "has_severe_deficit": has_severe_deficit,
        "has_acceptable_aid_popup": has_acceptable_aid_popup,
    }


def _rec_encirclement(st, ctx, game_root):
    if not (ctx["at_war"] and ctx["has_live_map"]):
        return None
    enc = encirclement_calculator.calculate_encirclement_planner(st, game_root=game_root)
    if not isinstance(enc, dict) or not enc.get("available"):
        return None
    cut_off = [p for p in (enc.get("already_cut_off_pockets") or []) if isinstance(p, dict)]
    has_own_units = int((enc.get("frontline_summary") or {}).get("own_divisions_count") or 0) > 0
    actionable_cut_off = [p for p in cut_off if p.get("actionable", True)] if has_own_units else cut_off
    own_risks = [r for r in (enc.get("own_encirclement_risks") or []) if isinstance(r, dict)]
    prime_opps = [
        o for o in (enc.get("top_encirclement_opportunities") or [])
        if isinstance(o, dict) and o.get("verdict") in ("prime_encirclement", "coastal_pin_seize_port")
    ]
    rest_first_opps = [
        o for o in (enc.get("top_encirclement_opportunities") or [])
        if isinstance(o, dict) and o.get("verdict") == "prime_encirclement_rest_first"
    ]
    if not (actionable_cut_off or own_risks or prime_opps or rest_first_opps):
        return None
    parts = []
    if actionable_cut_off:
        parts.append(f"{len(actionable_cut_off)} cut-off enemy pocket{'s' if len(actionable_cut_off) != 1 else ''}")
    if prime_opps:
        top_o = prime_opps[0]
        p_sz = top_o.get("pocket_size") or len(top_o.get("cut_provinces") or [])
        parts.append(f"{len(prime_opps)} prime pincer trapping {p_sz} provs")
    elif rest_first_opps:
        top_r = rest_first_opps[0]
        p_sz = top_r.get("pocket_size") or len(top_r.get("cut_provinces") or [])
        parts.append(f"{len(rest_first_opps)} pincer ({p_sz} provs) wait: {top_r.get('launch_readiness', 'rest_first')}")
    if own_risks:
        risk_divs = sum(int(r.get("at_risk_division_count") or 0) for r in own_risks)
        if risk_divs > 0:
            parts.append(f"{risk_divs} own divs at neck risk")
        else:
            parts.append(f"{len(own_risks)} own neck risk{'s' if len(own_risks) != 1 else ''}")
    params = {"target_tag": enc["target_tag"]} if enc.get("target_tag") else {}
    ko_override = enc.get("knockout_vp_override") if isinstance(enc.get("knockout_vp_override"), dict) else None
    non_contained_pockets = [p for p in actionable_cut_off if p.get("status") != "CONTAIN_ONLY_KNOCKOUT_VP_PRIORITY"]
    if ko_override and not own_risks and not prime_opps and not non_contained_pockets:
        prio = 75
        parts.insert(0, f"Contain pockets only — rush knockout VP {ko_override.get('name')} ({ko_override.get('province')})")
    else:
        prio = 98 if (non_contained_pockets or own_risks or prime_opps) else 80
    return {
        "calculator": "encirclement_planner",
        "priority": prio,
        "hook": ", ".join(parts),
        "suggested_params": params,
    }


def _rec_capitulation(st, ctx, game_root):
    if not ((ctx["at_war"] or ctx["has_war_plan"]) and ctx["has_live_map"]):
        return None
    cap = capitulation_calculator.calculate_capitulation_planner(st, game_root=game_root)
    if not isinstance(cap, dict) or not cap.get("available"):
        return None
    target = cap.get("target_tag") or "?"
    strat = cap.get("recommended_strategy") or "?"
    lim = cap.get("effective_surrender_limit")
    lim_str = f"{round(float(lim) * 100.0, 1)}%" if isinstance(lim, (int, float)) else "?"
    sp_names = [
        str(sp.get("id") or sp.get("title"))
        for sp in (cap.get("special_surrender_paths") or [])
        if isinstance(sp, dict) and (sp.get("id") or sp.get("title"))
    ]
    sp_str = f"; special peace: {', '.join(sp_names[:2])}" if sp_names else ""
    prio = 92
    ko_prefix = ""
    if ctx["at_war"] and isinstance(lim, (int, float)):
        top_vps = cap.get("priority_targets") or cap.get("top_vp_targets") or []
        if top_vps and isinstance(top_vps[0], dict):
            t0 = top_vps[0]
            proj0 = t0.get("cumulative_surrender_after") or t0.get("projected_surrender_after")
            hops0 = t0.get("hops_from_front") if t0.get("hops_from_front") is not None else t0.get("distance_hops")
            if isinstance(proj0, (int, float)) and float(proj0) >= float(lim) and (hops0 is None or int(hops0) <= 3):
                prio = 99
                ko_prefix = f"IMMINENT KNOCKOUT: rush {t0.get('name') or t0.get('province')} ({t0.get('province')}) instead of grinding pockets! "
    return {
        "calculator": "capitulation_planner",
        "priority": prio,
        "hook": f"{ko_prefix}Target {target}: {strat} (surrender limit {lim_str}{sp_str})",
        "suggested_params": {"target_tag": target} if target != "?" else {},
    }


def _rec_combat_whatif(st, ctx, _game_root):
    if not ctx["at_war"]:
        return None
    cc = ctx["mil"].get("combat_context")
    battles = (cc.get("battles") or []) if isinstance(cc, dict) else []
    losing = []
    for b in battles:
        if not isinstance(b, dict):
            continue
        prog = str(b.get("native_progress_text") or "").lower()
        if "losing" in prog or "失利" in prog or "战败" in prog or b.get("winning") is False:
            losing.append(b)
    if not losing:
        return None
    b0 = losing[0]
    prov = b0.get("province")
    terrain = b0.get("terrain_name") or b0.get("terrain")
    if not terrain and isinstance(prov, int) and ctx["has_live_map"]:
        terrains = ctx["map_obj"].get("terrains") or []
        p_row = next((p for p in (ctx["map_obj"].get("provinces") or []) if isinstance(p, dict) and p.get("id") == prov), None)
        if p_row and isinstance(p_row.get("t"), int) and 0 <= p_row["t"] < len(terrains):
            terrain = terrains[p_row["t"]]
    loc_str = f"prov {prov}" if prov else "front"
    terr_str = f", {terrain}" if terrain else ""
    params = {}
    if isinstance(prov, int) and prov > 0:
        params["target_province"] = prov
    if terrain:
        params["terrain"] = str(terrain).strip().lower()
    return {
        "calculator": "combat_whatif",
        "priority": 88,
        "hook": f"{len(losing)} losing battle{'s' if len(losing) != 1 else ''} ({loc_str}{terr_str}); check template/width/terrain",
        "suggested_params": params,
    }


def _rec_aid_market(st, ctx, game_root):
    mil_t = ctx["mil_total"]
    low_mil_shortage = (
        isinstance(mil_t, (int, float))
        and not isinstance(mil_t, bool)
        and float(mil_t) <= 12.0
        and ctx["has_eq_shortages"]
    )
    if not (ctx["has_acceptable_aid_popup"] or low_mil_shortage):
        return None
    am = aid_market_calculator.calculate_aid_and_market_optimizer(st, game_root=game_root)
    if not isinstance(am, dict) or not am.get("available"):
        return None
    pending_cnt = int((am.get("pending_incoming_aid") or {}).get("acceptable_aid_count") or 0)
    top_donors = (am.get("eligible_aid_donors") or {}).get("top_donors") or []
    td = top_donors[0] if top_donors and isinstance(top_donors[0], dict) else None
    bvb_items = [it for it in ((am.get("buy_vs_build_market_analysis") or {}).get("items") or []) if isinstance(it, dict)]
    mkt_fav = sum(
        1 for it in bvb_items
        if it.get("verdict") == "market_buy_strongly_favored" or it.get("market_vs_build_verdict") == "market_buy_strongly_favored"
    )
    sup_ops = (am.get("native_action_support") or {}).get("supported") or []
    avail_ops = [op for op in ("diplomacy.request_lend_lease", "market.observe") if op in sup_ops]
    parts = []
    if pending_cnt > 0:
        parts.append(f"{pending_cnt} pending aid popup(s)")
    if td:
        parts.append(f"top donor {td.get('tag')} ({td.get('route_type')}, score {td.get('score')})")
    parts.append(f"{mkt_fav} market-favored")
    if avail_ops:
        parts.append(f"ops: {', '.join(avail_ops)}")
    return {
        "calculator": "aid_and_market_optimizer",
        "priority": 86,
        "hook": "; ".join(parts),
        "suggested_params": {},
    }


def _rec_supply_logistics(st, ctx, game_root):
    units = [u for u in (ctx["mil"].get("units") or []) if isinstance(u, dict)]
    low_units = 0
    has_combat_unit = False
    for u in units:
        sp = supply_designer_calculators._extract_unit_supply_pct(u)
        if sp is not None and sp < 80.0:
            low_units += 1
        if int(((u.get("combat") or {}).get("memberships") or 0)) > 0:
            has_combat_unit = True
    cc = ctx["mil"].get("combat_context")
    has_battles = bool(isinstance(cc, dict) and cc.get("battles"))
    trains = supply_designer_calculators._inspect_equipment_stockpile(st, ("train_equipment", "train"))
    train_def = float(trains.get("deficit") or 0.0)
    train_warn = train_def > 0.0 or (trains.get("known") and float(trains.get("stockpile") or 0.0) <= 0.0)
    trucks = supply_designer_calculators._inspect_equipment_stockpile(st, ("motorized_equipment", "truck"))
    trucks_avail = float(trucks.get("stockpile") or 0.0)
    raw_nodes = (ctx["mil"].get("supply_nodes") or {}).get("nodes") or []
    has_upg_node = any(
        isinstance(n, dict) and n.get("can_set_motorization") is True and int(n.get("motorization_level") or 0) < 2
        for n in raw_nodes
    )
    moto_check = trucks_avail >= 80.0 and has_upg_node and (low_units > 0 or has_combat_unit or has_battles)
    if not (low_units > 0 or train_warn or moto_check):
        return None
    lg = supply_designer_calculators.calculate_supply_logistics_planner(st, game_root=game_root)
    if not isinstance(lg, dict) or not lg.get("available"):
        return None
    stock = lg.get("logistics_stockpile_audit") or {}
    cure = lg.get("supply_cure_options") or {}
    low_cnt = int(cure.get("low_supply_unit_count") or 0)
    t_def = float(stock.get("train_deficit") or 0.0)
    upg_aff = int(stock.get("max_motorization_upgrades_affordable") or 0)
    hub_q = (lg.get("hub_motorization_plan") or {}).get("prioritized_hubs") or []
    active_hubs = sum(
        1 for h in hub_q
        if isinstance(h, dict) and ((h.get("low_supply_units_nearby") or 0) > 0 or (h.get("combat_units_nearby") or 0) > 0)
    )
    if low_cnt == 0 and t_def <= 0.0 and not stock.get("train_shortage_warning") and not (upg_aff > 0 and active_hubs > 0):
        return None
    parts = []
    if low_cnt > 0:
        parts.append(f"{low_cnt} low-supply div(s) (<80%)")
    if t_def > 0.0:
        parts.append(f"train deficit {int(round(t_def))}")
    elif stock.get("train_shortage_warning"):
        parts.append("0 trains available")
    if upg_aff > 0 and active_hubs > 0:
        parts.append(f"{upg_aff} motorization upgrade(s) affordable ({active_hubs} active hub(s))")
    if not parts:
        return None
    total_units = len(units)
    severe_supply = (
        low_cnt >= 5
        or (low_cnt >= 3 and total_units > 0 and (low_cnt / total_units) >= 0.20)
        or t_def > 0.0
    )
    return {
        "calculator": "supply_logistics_planner",
        "priority": 96 if severe_supply else 84,
        "hook": "; ".join(parts),
        "suggested_params": {},
    }


def _rec_early_war(st, ctx, game_root):
    if ctx["at_war"] or not ctx["has_live_map"]:
        return None
    if ctx["has_war_plan"] and ctx["year"] > 1937:
        return None
    ew = early_war_calculator.calculate_early_war_roi_planner(st, game_root=game_root)
    if not isinstance(ew, dict) or not ew.get("available"):
        return None
    top = ew.get("top_target")
    if not isinstance(top, dict):
        return None
    cores = int(top.get("core_states_gained") or 0)
    verdict = top.get("verdict")
    if ctx["has_war_plan"] and not (cores > 0 or verdict in ("prime_early_target", "high_value_core_reclaim")):
        return None
    tag = top.get("tag") or "?"
    roi = top.get("net_roi_score")
    if top.get("faction"):
        dip_risk_str = f"faction:{(top['faction'] or {}).get('name') or 'yes'}"
    elif top.get("guaranteed_by"):
        dip_risk_str = f"guaranteed:{','.join(top['guaranteed_by'])}"
    elif top.get("overlord_tag"):
        dip_risk_str = f"subject:{top['overlord_tag']}"
    else:
        dip_risk_str = "unaligned"
    core_str = f", +{cores} own-core states" if cores > 0 else ""
    return {
        "calculator": "early_war_roi_planner",
        "priority": 82,
        "hook": f"Top early expansion: {tag} (ROI {roi}{core_str}, {dip_risk_str})",
        "suggested_params": {},
    }


def _rec_xp_optimizer(st, ctx, game_root):
    army_xp = ctx["army_xp"]
    if army_xp is not None and float(army_xp) >= 75.0:
        return None
    has_xp_chief = any(
        isinstance(c, dict)
        and c.get("can_appoint")
        and not c.get("installed")
        and (c.get("category") or c.get("slot")) in ("army_chief", "navy_chief", "air_chief", "theorist")
        for c in ((ctx["pol"].get("advisors") or {}).get("candidates") or [])
    )
    has_idle_army = (not ctx["at_war"]) and any(
        isinstance(a, dict)
        and (
            (isinstance(a.get("members"), list) and len(a["members"]) > 0)
            or (isinstance(a.get("members"), int) and not isinstance(a.get("members"), bool) and a["members"] > 0)
        )
        and not a.get("exercising")
        for a in ((ctx["mil"].get("armies") or {}).get("targets") or [])
    )
    mkt_att = ((st.get("market") or {}).get("attache_targets") if isinstance(st.get("market"), dict) else None) or []
    dip_att = ((ctx["pol"].get("diplomacy") or {}).get("attache_targets") or [])
    has_attache = any(isinstance(t, dict) and t.get("can_send") is True for t in (list(mkt_att) + list(dip_att)))
    if not (has_xp_chief or has_idle_army or has_attache):
        return None
    xp_res = xp_calculator.calculate_xp_optimizer(st, params={"target_domain": "army"}, game_root=game_root)
    if not isinstance(xp_res, dict) or not xp_res.get("available"):
        return None
    army_d = xp_res.get("army") or {}
    cur_xp = army_d.get("current_xp")
    fc = army_d.get("fastest_combo") or {}
    days = fc.get("days_to_target")
    app = [a for a in (army_d.get("appointable_xp_advisors") or []) if isinstance(a, dict)]
    atts = [a for a in (xp_res.get("attache_options") or []) if isinstance(a, dict) and a.get("can_send")]
    source_str = ""
    if app:
        source_str = f", top advisor {app[0].get('name')} (+{app[0].get('daily_xp')} XP/d)"
    elif atts:
        source_str = f", attache {atts[0].get('tag')} ready"
    return {
        "calculator": "xp_optimizer",
        "priority": 78,
        "hook": f"Army XP {cur_xp}: fastest combo {days}d to target{source_str}",
        "suggested_params": {"target_domain": "army"},
    }


def _rec_law_tradeoff(st, ctx, game_root):
    changeable = [
        l for l in (ctx["pol"].get("laws") or [])
        if isinstance(l, dict) and l.get("can_select") and not l.get("installed")
    ]
    if ctx["pp"] < 140.0 and not changeable:
        return None
    lw = infra_law_calculators.calculate_law_tradeoff_calculator(st, game_root=game_root)
    if not isinstance(lw, dict) or not lw.get("available"):
        return None
    tr = lw.get("trade_law_analysis") or {}
    ec = lw.get("economy_law_analysis") or {}
    con_an = lw.get("conscription_analysis") or {}
    rec_ec = ec.get("recommended_economy_law")
    inst_ec = ec.get("installed_economy_law")
    rec_tr = tr.get("recommended_trade_law")
    inst_tr = tr.get("installed_trade_law")
    days_ex = con_an.get("days_until_manpower_exhaustion")
    tot_wipe = bool((ec.get("total_mobilization_manpower_audit") or {}).get("manpower_wipeout_risk"))

    parts = []
    if rec_ec and rec_ec != inst_ec:
        tier = next((t for t in (ec.get("tier_comparisons") or []) if t.get("law") == rec_ec), {})
        parts.append(f"switch {inst_ec}->{rec_ec} (+{tier.get('civs_freed', 0)} eff CIV)")
    if rec_tr and rec_tr != inst_tr:
        row = next((t for t in (tr.get("trade_law_comparison") or []) if t.get("law") == rec_tr), {})
        parts.append(
            f"trade {inst_tr}->{rec_tr} (net {row.get('net_effective_civ_change', 0):+.1f} CIV, {row.get('net_effective_mil_change', 0):+.1f} MIL)"
        )
    if days_ex is not None and days_ex <= 180:
        parts.append(f"manpower exhaustion in {days_ex}d")
    if tot_wipe:
        parts.append("Total Mob manpower wipeout risk")
    if not parts:
        return None
    return {
        "calculator": "law_tradeoff_calculator",
        "priority": 76,
        "hook": "; ".join(parts),
        "suggested_params": {},
    }


def _rec_infra_conversion(st, ctx, game_root):
    if ctx["civ_free"] <= 0 or not (ctx["con"].get("locations") or []):
        return None
    ic = infra_law_calculators.calculate_infrastructure_and_conversion_roi(st, game_root=game_root)
    if not isinstance(ic, dict) or not ic.get("available"):
        return None
    ranks = [r for r in (ic.get("state_infra_rankings") or []) if isinstance(r, dict)]
    upg = [r for r in ranks if str(r.get("verdict") or "").startswith("upgrade_infra_first")]
    conv = ic.get("conversion_vs_new_mil") or {}
    conv_now = (conv.get("recommended_strategy") == "convert_civ_to_mil_now") or (
        (conv.get("convert_now_vs_new_mil") or {}).get("winner") == "convert_civ_to_mil"
    )
    if not (upg or conv_now):
        return None
    parts = []
    if upg:
        top = upg[0]
        parts.append(
            f"{len(upg)} state(s) {top.get('verdict')} (top: {top.get('name') or top.get('state_id')} ROI {top.get('net_roi_ratio')}x)"
        )
    if conv_now:
        d_mil = (conv.get("convert_now_vs_new_mil") or {}).get("delta_mil_at_war")
        parts.append(f"convert Civ->Mil now (delta MIL {d_mil:+d})" if isinstance(d_mil, int) else "convert Civ->Mil now")
    return {
        "calculator": "infrastructure_and_conversion_roi",
        "priority": 74,
        "hook": "; ".join(parts),
        "suggested_params": {},
    }


def _rec_production(st, ctx, _game_root):
    if ctx["mil_free"] <= 0 and not ctx["has_severe_deficit"]:
        return None
    pa = economy_calculators.calculate_production_allocator(st)
    if not isinstance(pa, dict) or not pa.get("available"):
        return None
    pa_s = _summarize_production(pa)
    chg = int(pa_s.get("suggested_changes") or 0)
    if ctx["mil_free"] <= 0 and not (ctx["has_severe_deficit"] and chg >= 2):
        return None
    max_def = pa_s.get("max_deficit") or {}
    max_days = max_def.get("current_days_to_fill") or pa_s.get("longest_current_fill_days")
    parts = []
    if ctx["mil_free"] > 0:
        parts.append(f"{ctx['mil_free']} idle MIL")
    parts.append(f"{chg} factory shift(s)")
    if max_days is not None:
        parts.append(f"max deficit {int(round(float(max_days)))}d ({max_def.get('archetype') or '?'})")
    return {
        "calculator": "production_allocator",
        "priority": 72,
        "hook": ", ".join(parts),
        "suggested_params": {},
    }


def _rec_equipment_designer(st, ctx, game_root):
    has_navy = bool((ctx["mil"].get("navy") or {}).get("fleets"))
    has_air = bool((ctx["mil"].get("air") or {}).get("wings"))
    if not (has_navy or has_air):
        return None
    ed = supply_designer_calculators.calculate_equipment_designer_optimizer(st, game_root=game_root)
    if not isinstance(ed, dict) or not ed.get("available"):
        return None
    fa = ed.get("fleet_audit") or {}
    aa = ed.get("air_wing_audit") or {}
    scr_def = int(fa.get("screening_deficit_count") or 0)
    cv_over = int(fa.get("carrier_overcrowding_count") or 0)
    air_rub = int(aa.get("wing_count") or 0) > 0 and any(
        str(w).startswith("RUBBER_SHORTAGE_AIR") for w in (aa.get("warnings") or [])
    )
    if not (scr_def > 0 or cv_over > 0 or air_rub):
        return None
    parts = []
    if scr_def > 0:
        parts.append(f"{scr_def} TF(s) <4:1 screen ratio")
    if cv_over > 0:
        parts.append(f"{cv_over} TF(s) >4 carriers overcrowded")
    if air_rub:
        parts.append(f"air wings rubber starvation (bal={aa.get('rubber_balance')})")
    dom = "navy" if (scr_def or cv_over) and not air_rub else ("air" if air_rub and not (scr_def or cv_over) else "all")
    return {
        "calculator": "equipment_designer_optimizer",
        "priority": 70,
        "hook": "; ".join(parts),
        "suggested_params": {"domain": dom},
    }


def _rec_trade_roi(st, ctx, game_root):
    trade = ctx["prd"].get("trade") if isinstance(ctx["prd"].get("trade"), dict) else {}
    if not (trade.get("offers") or trade.get("contracts")):
        return None
    tr = economy_calculators.calculate_trade_roi(st, game_root=game_root)
    tr_s = _summarize_trade(tr)
    if not tr_s.get("available"):
        return None
    imp_cnt = int(tr_s.get("recommended_import_count") or 0)
    can_cnt = int(tr_s.get("cancel_candidate_count") or 0)
    if imp_cnt <= 0 and can_cnt <= 0:
        return None
    parts = []
    if imp_cnt > 0:
        top_imp = (tr_s.get("recommended_imports") or [{}])[0]
        parts.append(
            f"{imp_cnt} import(s) rec (top: {top_imp.get('resource')} from {top_imp.get('seller_tag')}, {top_imp.get('mil_saved_per_civ')} MIL/CIV)"
        )
    if can_cnt > 0:
        freed = sum(int(c.get("civ_freed") or 0) for c in (tr_s.get("cancel_candidates") or []))
        parts.append(f"{can_cnt} surplus contract(s) cancelable (+{freed} CIV)")
    return {
        "calculator": "trade_roi",
        "priority": 68,
        "hook": "; ".join(parts),
        "suggested_params": {},
    }


def _rec_template_optimizer(st, ctx, game_root):
    army_xp = ctx["army_xp"]
    if army_xp is None or float(army_xp) < 30.0 or not (ctx["trn"].get("templates") or []):
        return None
    tmpl = template_calculator.optimize_template(st, game_root=game_root)
    if not isinstance(tmpl, dict) or not tmpl.get("available"):
        return None
    cands = [c for c in (tmpl.get("upgrade_candidates") or []) if isinstance(c, dict)]
    if not cands:
        return None
    top = cands[0]
    return {
        "calculator": "template_optimizer",
        "priority": 65,
        "hook": (
            f"Army XP {round(float(army_xp), 1)}: top upgrade {top.get('base_template_name')} "
            f"(cost {top.get('xp_cost')} XP, eff {top.get('width_efficiency')})"
        ),
        "suggested_params": {"terrain": "mixed", "role": "infantry_hold"},
    }


def _rec_occupation_garrison(st, ctx, game_root):
    occ = st.get("occupation") if isinstance(st.get("occupation"), dict) else {}
    if occ.get("available") is not True or not (occ.get("occupied_countries") or []):
        return None
    og = occupation_garrison_calculator.calculate_occupation_garrison_optimizer(st, game_root=game_root)
    if not isinstance(og, dict) or not og.get("available"):
        return None
    max_res = float(og.get("max_resistance") or 0.0)
    min_ful = float(og.get("min_fulfillment_pct") or 100.0)
    tmpl_sw = bool(og.get("template_switch_recommended"))
    ready = og.get("ready_actions") or []
    if max_res < 25.0 and min_ful >= 88.0 and not tmpl_sw and not ready:
        return None
    prio = 82 if (max_res >= 35.0 or min_ful < 75.0) else (74 if tmpl_sw else 66)
    parts = [f"max_res={max_res:.1f}%", f"min_ful={min_ful:.0f}%"]
    if tmpl_sw:
        parts.append(f"switch garrison -> {(og.get('best_garrison_template') or {}).get('name')} (-{og.get('template_mp_savings_pct')}% MP)")
    if ready:
        parts.append(f"{len(ready)} law/template action(s)")
    return {
        "calculator": "occupation_garrison_optimizer",
        "priority": prio,
        "hook": "; ".join(parts),
        "suggested_params": {"goal": "auto"},
    }


def _rec_peace_conference(st, ctx, game_root):
    pol = st.get("politics") if isinstance(st.get("politics"), dict) else {}
    peace = pol.get("peace") if isinstance(pol.get("peace"), dict) else {}
    if peace.get("available") is not True or peace.get("pending") is not True:
        return None
    return {
        "calculator": "peace_conference_optimizer",
        "priority": 98,
        "hook": f"Active peace conference Round {peace.get('round', 1)} (score={peace.get('score_available', 0)}): optimize warscore bids & stackables",
        "suggested_params": {"goal": "balanced"},
    }


def _rec_puppet_annex(st, ctx, game_root):
    pol = st.get("politics") if isinstance(st.get("politics"), dict) else {}
    sa = pol.get("subjects_autonomy") if isinstance(pol.get("subjects_autonomy"), dict) else {}
    if sa.get("available") is not True:
        return None
    actionable = [s for s in (sa.get("subjects") or []) if isinstance(s, dict) and s.get("can_lower_autonomy") is True]
    if not actionable:
        return None
    top = actionable[0]
    return {
        "calculator": "puppet_and_annex_optimizer",
        "priority": 80 if top.get("can_annex") else 72,
        "hook": f"{len(actionable)} subject(s) actionable now (top: {top.get('tag')} -> {top.get('next_lower_state')}, {top.get('lower_pp_cost')} PP)",
        "suggested_params": {},
    }


def _rec_mio_sp(st, ctx, game_root):
    prd = st.get("production") if isinstance(st.get("production"), dict) else {}
    unspent = sum(int(m.get("available_trait_points") or 0) for m in (prd.get("mios") or []) if isinstance(m, dict))
    sp = ((st.get("research") or {}).get("special_projects") or {})
    startable = sum(1 for p in (sp.get("projects") or []) if isinstance(p, dict) and p.get("can_start") is True)
    if unspent <= 0 and startable <= 0:
        return None
    return {
        "calculator": "mio_and_special_project_planner",
        "priority": 73,
        "hook": f"unspent MIO pts={unspent}, startable special projects={startable}",
        "suggested_params": {},
    }


def _rec_force_structure(st, ctx, game_root):
    res = _safe_subcalc(
        "force_structure_optimizer",
        force_structure_calculator.calculate_force_structure_optimizer,
        st,
        params={},
        game_root=game_root,
    )
    if not res.get("available"):
        return None
    verdict = res.get("verdict")
    cur = res.get("current_army") or {}
    cons = res.get("consolidation_plan") or {}
    lh = res.get("line_holder_plan") or {}
    mf = res.get("main_force_plan") or {}
    if verdict == "DOWNSIZE_AND_CONSOLIDATE" and cons.get("recommended_disband_count", 0) > 0:
        return {
            "calculator": "force_structure_optimizer",
            "priority": 86,
            "hook": (
                f"Overextended army ({cur.get('total_divisions')} divs @ {cur.get('avg_strength_pct')}% str, "
                f"rifle deficit={int(round(cur.get('infantry_equipment_deficit') or 0))}): "
                f"disband {cons.get('recommended_disband_count')} surplus -> ~{cons.get('projected_strength_pct_after_cut')}% str "
                f"({mf.get('recommended_divisions')} Main Force + {lh.get('recommended_divisions')} {lh.get('tier')})"
            ),
            "suggested_params": {},
        }
    if verdict == "SPLIT_ELITE_AND_FILLER":
        return {
            "calculator": "force_structure_optimizer",
            "priority": 68,
            "hook": (
                f"Split army into {mf.get('recommended_divisions')} Main Force + {lh.get('recommended_divisions')} "
                f"{lh.get('tier')} line-holders via 0-XP template_duplicate"
            ),
            "suggested_params": {},
        }
    return None


_RECOMMENDATION_EVALUATORS = (
    _rec_peace_conference,
    _rec_encirclement,
    _rec_capitulation,
    _rec_force_structure,
    _rec_combat_whatif,
    _rec_aid_market,
    _rec_supply_logistics,
    _rec_occupation_garrison,
    _rec_puppet_annex,
    _rec_mio_sp,
    _rec_early_war,
    _rec_xp_optimizer,
    _rec_law_tradeoff,
    _rec_infra_conversion,
    _rec_production,
    _rec_equipment_designer,
    _rec_trade_roi,
    _rec_template_optimizer,
)


def recommend_calculators_for_state(state, *, max_items=3, game_root=None):
    """Return up to `max_items` high-SNR calculator recommendations with numeric hooks, or [] when quiet."""
    if not isinstance(state, dict) or not isinstance(max_items, int) or max_items <= 0:
        return []
    ctx = _extract_recommendation_context(state)
    recs = []
    for fn in _RECOMMENDATION_EVALUATORS:
        try:
            item = fn(state, ctx, game_root)
        except Exception:
            item = None
        if isinstance(item, dict):
            recs.append(item)
    recs.sort(key=lambda r: (-int(r.get("priority") or 0), str(r.get("calculator") or "")))
    return recs[:max_items]


def build_optimal_dashboard(state, *, game_root=None):
    """Return a context-aware (peacetime vs wartime) decision dashboard across calculators."""
    st = state if isinstance(state, dict) else {}
    at_war = _is_at_war(st)
    top_recommended = recommend_calculators_for_state(st, max_items=3, game_root=game_root)
    summary = _run_all_summary(st, game_root=game_root)

    ip = summary["industrial_planner"]
    fc = summary["focus_scheduler"]
    rs = summary["research_scheduler"]
    pp = summary["pp_scheduler"]
    wc = summary["war_countdown_planner"]
    pa = summary["production_allocator"]
    fa = summary["frontline_allocator"]
    tr = summary["trade_roi"]
    cap = summary.get("capitulation_planner") or {}
    enc = summary.get("encirclement_planner") or {}
    ew = summary.get("early_war_roi_planner") or {}
    xp_s = summary.get("xp_optimizer") or {}
    am_s = summary.get("aid_and_market_optimizer") or {}
    ic_s = summary.get("infrastructure_and_conversion_roi") or {}
    lw_s = summary.get("law_tradeoff_calculator") or {}
    lg_s = summary.get("supply_logistics_planner") or {}
    ed_s = summary.get("equipment_designer_optimizer") or {}
    og_s = summary.get("occupation_garrison_optimizer") or {}
    fs_s = summary.get("force_structure_optimizer") or {}

    sections = {}
    if not at_war:
        sections["civ_to_mil_switch"] = (
            {
                "available": True,
                "switch_date": ip.get("optimal_switch_date"),
                "switch_month": ip.get("optimal_switch_month"),
                "target_war_date": ip.get("target_war_date"),
                "mil_at_war_start": ip.get("mil_at_war_start"),
            }
            if ip.get("available")
            else ip
        )
        sections["early_war"] = (
            {
                "available": True,
                "top_target_tag": ew.get("top_target_tag"),
                "verdict": ew.get("top_target_verdict"),
                "net_roi_score": ew.get("top_net_roi_score"),
                "candidate_count": ew.get("candidate_count", 0),
            }
            if ew.get("available")
            else ew
        )

    sections["focus_path"] = (
        {
            "available": True,
            "current_focus": fc.get("current_focus"),
            "total_days_required": fc.get("total_days_required"),
            "earliest_completion_date": fc.get("earliest_completion_date"),
            "slack_days": fc.get("slack_days"),
            "feasible_before_target": fc.get("feasible_before_target"),
            "recommended_next": fc.get("recommended_next"),
        }
        if fc.get("available")
        else fc
    )
    sections["research_timing"] = (
        {
            "available": True,
            "slot_count": rs.get("slot_count"),
            "ready_actions": rs.get("ready_actions"),
            "next_scheduled": (rs.get("next_scheduled") or [])[:4],
            "ahead_warnings": rs.get("ahead_warnings"),
        }
        if rs.get("available")
        else rs
    )
    sections["pp_next"] = (
        {
            "available": True,
            "current_pp": pp.get("current_pp"),
            "daily_pp_gain": pp.get("daily_pp_gain"),
            "next_unlocks": (pp.get("optimal_order") or [])[:3],
            "ready_actions": pp.get("ready_actions"),
        }
        if pp.get("available")
        else pp
    )
    sections["war_countdown"] = (
        {
            "available": True,
            "target_war_date": wc.get("target_war_date"),
            "days_until_war": wc.get("days_until_war"),
            "overall_readiness": wc.get("overall_readiness"),
            "overdue_count": wc.get("overdue_count"),
            "due_soon_count": wc.get("due_soon_count"),
            "next_deadlines": (wc.get("milestones") or [])[:3],
        }
        if wc.get("available")
        else wc
    )
    sections["production"] = (
        {
            "available": True,
            "suggested_changes": pa.get("suggested_changes"),
            "top_actions": (pa.get("top_actions") or [])[:3],
            "unproduced_deficits_count": pa.get("unproduced_deficits_count"),
            "max_deficit": pa.get("max_deficit"),
        }
        if pa.get("available")
        else pa
    )
    sections["frontline"] = (
        {
            "available": True,
            "total_divisions": (fa.get("summary") or {}).get("total_divisions"),
            "sector_count": (fa.get("summary") or {}).get("sector_count"),
            "bottleneck_sectors": fa.get("bottleneck_sectors"),
            "motorization_count": fa.get("motorization_count"),
        }
        if fa.get("available")
        else fa
    )
    sections["trade"] = (
        {
            "available": True,
            "recommended_import_count": tr.get("recommended_import_count"),
            "recommended_imports": (tr.get("recommended_imports") or [])[:3],
            "cancel_candidate_count": tr.get("cancel_candidate_count"),
        }
        if tr.get("available")
        else tr
    )
    if cap.get("available"):
        sections["capitulation"] = {
            "available": True,
            "target_tag": cap.get("target_tag"),
            "recommended_strategy": cap.get("recommended_strategy"),
            "effective_surrender_limit": cap.get("effective_surrender_limit"),
            "current_surrender_progress": cap.get("current_surrender_progress"),
            "special_events": cap.get("special_events") or [],
            "top_targets": cap.get("top_targets") or [],
        }
    elif _has_war_or_war_plan(st):
        sections["capitulation"] = cap

    if at_war:
        if enc.get("available"):
            sections["encirclement"] = {
                "available": True,
                "already_cut_off_count": enc.get("already_cut_off_count", 0),
                "top_opportunity": enc.get("top_opportunity"),
                "own_risks_count": enc.get("own_risks_count", 0),
                "critical_own_risk": enc.get("critical_own_risk"),
            }
        else:
            sections["encirclement"] = enc

    sections["xp"] = (
        {
            "available": True,
            "army_xp": xp_s.get("army_xp"),
            "navy_xp": xp_s.get("navy_xp"),
            "air_xp": xp_s.get("air_xp"),
            "fastest_domain": xp_s.get("fastest_domain"),
            "fastest_days_to_target": xp_s.get("fastest_days_to_target"),
            "army_fastest_days_to_target": xp_s.get("army_fastest_days_to_target"),
        }
        if xp_s.get("available")
        else xp_s
    )
    sections["aid_market"] = (
        {
            "available": True,
            "pending_aid_count": am_s.get("pending_aid_count", 0),
            "top_donor_tag": am_s.get("top_donor_tag"),
            "top_donor_score": am_s.get("top_donor_score"),
            "overall_verdict": am_s.get("overall_verdict"),
            "market_favored_count": am_s.get("market_favored_count", 0),
        }
        if am_s.get("available")
        else am_s
    )
    sections["infra_conversion"] = (
        {
            "available": True,
            "recommended_strategy": ic_s.get("recommended_strategy"),
            "optimal_conversion_start_months_before_war": ic_s.get("optimal_conversion_start_months_before_war"),
            "optimal_conversion_start_date": ic_s.get("optimal_conversion_start_date"),
            "upgrade_infra_first_count": ic_s.get("upgrade_infra_first_count", 0),
            "top_infra_state": ic_s.get("top_infra_state"),
        }
        if ic_s.get("available")
        else ic_s
    )
    sections["laws"] = (
        {
            "available": True,
            "installed_economy_law": lw_s.get("installed_economy_law"),
            "recommended_economy_law": lw_s.get("recommended_economy_law"),
            "installed_trade_law": lw_s.get("installed_trade_law"),
            "recommended_trade_law": lw_s.get("recommended_trade_law"),
            "installed_conscription_law": lw_s.get("installed_conscription_law"),
            "recommended_conscription_law": lw_s.get("recommended_conscription_law"),
            "days_until_manpower_exhaustion": lw_s.get("days_until_manpower_exhaustion"),
            "tot_mob_manpower_wipeout_risk": lw_s.get("tot_mob_manpower_wipeout_risk", False),
            "ready_actions": lw_s.get("ready_actions") or [],
        }
        if lw_s.get("available")
        else lw_s
    )
    sections["logistics"] = (
        {
            "available": True,
            "trucks_available": lg_s.get("trucks_available"),
            "max_motorization_upgrades_affordable": lg_s.get("max_motorization_upgrades_affordable"),
            "train_shortage_warning": lg_s.get("train_shortage_warning", False),
            "convoy_safety_margin": lg_s.get("convoy_safety_margin"),
            "low_supply_unit_count": lg_s.get("low_supply_unit_count", 0),
            "recommended_upgrade_count": lg_s.get("recommended_upgrade_count", 0),
            "ready_actions": lg_s.get("ready_actions") or [],
        }
        if lg_s.get("available")
        else lg_s
    )
    if fs_s.get("available"):
        sections["force_structure"] = {
            "available": True,
            "verdict": fs_s.get("verdict"),
            "avg_strength_pct": fs_s.get("avg_strength_pct"),
            "filler_tier": fs_s.get("filler_tier"),
            "recommended_filler_divs": fs_s.get("recommended_filler_divs"),
            "recommended_main_divs": fs_s.get("recommended_main_divs"),
            "recommended_disband_count": fs_s.get("recommended_disband_count", 0),
        }
    fa_ed = ed_s.get("fleet_audit") or {}
    has_designer_warning = (
        int(fa_ed.get("screening_deficit_count") or 0) > 0
        or int(fa_ed.get("carrier_overcrowding_count") or 0) > 0
        or int(ed_s.get("air_wing_audit_warnings_count") or 0) > 0
    )
    if ed_s.get("available") and has_designer_warning:
        sections["fleet_audit"] = {
            "available": bool(fa_ed.get("available")),
            "tech_eras": ed_s.get("tech_eras") or {},
            "fleet_count": fa_ed.get("fleet_count", 0),
            "task_force_count": fa_ed.get("task_force_count", 0),
            "total_ships": fa_ed.get("total_ships", 0),
            "screening_deficit_count": fa_ed.get("screening_deficit_count", 0),
            "carrier_overcrowding_count": fa_ed.get("carrier_overcrowding_count", 0),
            "air_wing_audit_warnings_count": ed_s.get("air_wing_audit_warnings_count", 0),
            "warnings": fa_ed.get("warnings") or [],
        }

    order = (
        (
            "capitulation", "encirclement", "frontline", "logistics", "production",
            "aid_market", "trade", "laws", "xp", "focus_path", "research_timing",
            "pp_next", "war_countdown", "infra_conversion", "fleet_audit",
        )
        if at_war
        else (
            "early_war", "civ_to_mil_switch", "infra_conversion", "laws", "focus_path",
            "research_timing", "xp", "pp_next", "war_countdown", "production",
            "trade", "aid_market", "frontline", "logistics", "capitulation", "fleet_audit",
        )
    )
    dash = {
        "mode": "wartime" if at_war else "peacetime",
        "top_recommended": top_recommended,
    }
    for key in order:
        if key in sections:
            dash[key] = sections[key]
    return dash


def audit_strategic_plan(state, *, game_root=None):
    """Non-blocking feasibility audit for `hoi4_plan` combining focus, industrial, and war countdown calculators."""
    st = state if isinstance(state, dict) else {}
    cur_dt = time_calculators._extract_current_date(st)
    war_dt = time_calculators._earliest_war_plan_date(st)
    sp_cur = ((st.get("strategic_plan") or {}).get("current_plan") or {}) if isinstance(st.get("strategic_plan"), dict) else {}
    roadmap = list(sp_cur.get("focus_roadmap") or sp_cur.get("focus_roadmap_keys") or [])

    foc_params = {}
    if war_dt is not None:
        foc_params["target_date"] = war_dt.isoformat()
    if roadmap:
        foc_params["target_focuses"] = roadmap

    foc = _safe_subcalc(
        "focus_scheduler",
        time_calculators.calculate_focus_scheduler,
        st,
        params=foc_params or None,
        game_root=game_root,
    )
    ind_params = {"target_war_date": war_dt.isoformat()} if war_dt is not None else None
    ind = _safe_subcalc(
        "industrial_planner",
        economy_calculators.calculate_industrial_planner,
        st,
        params=ind_params,
        game_root=game_root,
    )
    wcp_params = {"target_war_date": war_dt.isoformat()} if war_dt is not None else None
    wcp = _safe_subcalc(
        "war_countdown_planner",
        time_calculators.calculate_war_countdown_planner,
        st,
        params=wcp_params,
        game_root=game_root,
    )

    warnings = []
    if foc.get("available"):
        if foc.get("conflicts"):
            warnings.append(f"{len(foc['conflicts'])} focus roadmap XOR/exclusion conflict(s) detected.")
        if foc.get("unresolved_targets"):
            warnings.append(f"Unresolved focus_roadmap entries: {foc['unresolved_targets'][:4]}.")
        if foc.get("feasible_before_target") is False:
            warnings.append(
                f"Focus path finishes {foc.get('earliest_completion_date')} after target {foc.get('target_date')} "
                f"(slack {foc.get('slack_days')}d)."
            )

    opt_sw = (ind.get("optimal_switch_for_mil_days") or {}) if ind.get("available") else {}
    sw_date = opt_sw.get("switch_date")
    sw_dt = time_calculators._parse_iso_date(sw_date)
    if war_dt is not None and sw_dt is not None and cur_dt > sw_dt:
        warnings.append(
            f"Current date {cur_dt.isoformat()} is past optimal civ->mil switch date {sw_date} for {war_dt.isoformat()} war."
        )

    overdue = (wcp.get("overdue_items") or []) if wcp.get("available") else []
    if overdue:
        warnings.append(
            "Overdue war countdown milestones: " + ", ".join(str(m.get("id")) for m in overdue[:4]) + "."
        )

    feasible = not warnings
    if not any(x.get("available") for x in (foc, ind, wcp)):
        feasible = None

    return {
        "advisory": True,
        "blocking": False,
        "current_date": cur_dt.isoformat(),
        "target_war_date": (war_dt.isoformat() if war_dt is not None else wcp.get("target_war_date")),
        "feasible": feasible,
        "warnings": warnings,
        "focus_audit": (
            {
                "available": True,
                "total_days_required": foc.get("total_days_required"),
                "earliest_completion_date": foc.get("earliest_completion_date"),
                "slack_days": foc.get("slack_days"),
                "feasible_before_target": foc.get("feasible_before_target"),
                "conflicts": (foc.get("conflicts") or [])[:4],
                "unresolved_targets": (foc.get("unresolved_targets") or [])[:4],
            }
            if foc.get("available")
            else foc
        ),
        "industrial_audit": (
            {
                "available": True,
                "target_war_date": ind.get("target_war_date"),
                "optimal_switch_date": sw_date,
                "optimal_switch_month": opt_sw.get("switch_month"),
                "mil_at_war_start": opt_sw.get("mil_at_war_start"),
            }
            if ind.get("available")
            else ind
        ),
        "war_countdown": (
            {
                "available": True,
                "target_war_date": wcp.get("target_war_date"),
                "days_until_war": wcp.get("days_until_war"),
                "overall_readiness": wcp.get("overall_readiness"),
                "overdue_items": [
                    {"id": m.get("id"), "latest_start_date": m.get("latest_start_date"), "days_until_latest_start": m.get("days_until_latest_start")}
                    for m in overdue[:5]
                ],
                "due_soon_items": [
                    {"id": m.get("id"), "latest_start_date": m.get("latest_start_date"), "days_until_latest_start": m.get("days_until_latest_start")}
                    for m in (wcp.get("due_soon_items") or [])[:5]
                ],
            }
            if wcp.get("available")
            else wcp
        ),
    }


def _line_efficiency(ln):
    eff = ln.get("efficiency")
    if isinstance(eff, dict) and eff.get("available") is not False:
        scale = float(eff.get("ratio_scale") or 100000.0)
        raw = eff.get("ratio_raw")
        if isinstance(raw, (int, float)):
            return max(0.05, min(1.5, float(raw) / scale))
    if isinstance(ln.get("efficiency_raw"), (int, float)):
        scale = float(ln.get("efficiency_scale") or 100000.0)
        return max(0.05, min(1.5, float(ln["efficiency_raw"]) / scale))
    return economy_calculators._line_efficiency_ratio(ln)


def _estimate_template_width_after_update(state, parameter, secondary):
    tr = ((state.get("military") or {}).get("training") or {}) if isinstance(state, dict) else {}
    templates = tr.get("templates") or []
    tmpl_idx = (int(parameter) >> 16) & 0xFF
    grid_kind = (int(parameter) >> 12) & 0xF
    cell_x = (int(parameter) >> 4) & 0xF
    cell_y = int(parameter) & 0xF
    tmpl = next((t for t in templates if isinstance(t, dict) and t.get("index") == tmpl_idx), None)
    if tmpl is None:
        return None, None
    name = str(tmpl.get("name") or f"template_{tmpl_idx}")
    cs = tmpl.get("combat_stats") or {}
    base_w = cs.get("combat_width")
    if not isinstance(base_w, (int, float)) or base_w <= 0:
        comp = tmpl.get("composition") or {}
        cells = ((comp.get("regiments") or {}).get("cells") or []) if isinstance(comp, dict) else []
        cat_by_id = {
            s.get("id"): s
            for s in (tr.get("sub_unit_catalog") or [])
            if isinstance(s, dict) and s.get("id") is not None
        }
        w_sum = 0.0
        for c in cells:
            if not isinstance(c, dict):
                continue
            item = cat_by_id.get(c.get("definition_id")) or {}
            rs = item.get("runtime_stats") or {}
            if isinstance(rs.get("combat_width"), (int, float)):
                w_sum += float(rs["combat_width"])
        base_w = w_sum if w_sum > 0 else None

    if grid_kind == 0:
        comp = tmpl.get("composition") or {}
        cells = ((comp.get("regiments") or {}).get("cells") or []) if isinstance(comp, dict) else []
        cat_by_id = {
            s.get("id"): s
            for s in (tr.get("sub_unit_catalog") or [])
            if isinstance(s, dict) and s.get("id") is not None
        }
        existing = next(
            (c for c in cells if isinstance(c, dict) and c.get("x") == cell_x and c.get("y") == cell_y),
            None,
        )
        old_w = 0.0
        if existing is not None:
            old_item = cat_by_id.get(existing.get("definition_id")) or {}
            old_rs = old_item.get("runtime_stats") or {}
            if isinstance(old_rs.get("combat_width"), (int, float)):
                old_w = float(old_rs["combat_width"])
        new_w = 0.0
        if secondary:
            new_item = cat_by_id.get(secondary) or {}
            new_rs = new_item.get("runtime_stats") or {}
            if isinstance(new_rs.get("combat_width"), (int, float)):
                new_w = float(new_rs["combat_width"])
        if isinstance(base_w, (int, float)):
            est_w = max(0.0, float(base_w) - old_w + new_w)
            return name, est_w
    return name, (float(base_w) if isinstance(base_w, (int, float)) and base_w > 0 else None)


def build_action_advisory_note(state, operation, parameter, secondary, *, game_root=None):
    """Return a concise non-blocking advisory note for specific high-impact operations, or None."""
    if not isinstance(state, dict) or not isinstance(operation, str):
        return None
    try:
        if operation in ("research.start", "research.replace"):
            cands = (state.get("research") or {}).get("candidates") or []
            cand = next((c for c in cands if isinstance(c, dict) and c.get("id") == secondary), None)
            if not cand:
                return None
            di = cand.get("decision_info") or {}
            ahead_days = di.get("calendar_days_ahead")
            if not isinstance(ahead_days, (int, float)) or ahead_days <= 365:
                return None
            tname = cand.get("name")
            sched = time_calculators.calculate_research_scheduler(
                state,
                params={"target_techs": [tname]} if tname else None,
                game_root=game_root,
            )
            analyses = sched.get("ahead_of_time_analyses") or []
            match = next((a for a in analyses if a.get("tech") == tname), None)
            if match is None:
                cur_dt = time_calculators._extract_current_date(state)
                sy = di.get("template_start_year") or (cur_dt.year + max(1, int(round(ahead_days / 365.0))))
                rc_raw = di.get("base_research_cost_raw")
                rc = (float(rc_raw) / 100000.0) if isinstance(rc_raw, (int, float)) and rc_raw > 0 else 1.5
                bundle = hoi4_defines.get_hoi4_defines(game_root)
                speed_b, _ = time_calculators._infer_research_speed_bonus(state)
                match = time_calculators._analyze_ahead_of_time(
                    tname or f"tech_{secondary}",
                    research_cost=rc,
                    start_year=int(sy),
                    current_date=cur_dt,
                    speed_bonus=speed_b,
                    ahead_reduction_years=0.0,
                    banked_days=0.0,
                    defines=bundle["defines"],
                )
            return {
                "advisory": True,
                "blocking": False,
                "calculator": "research_scheduler",
                "headline": (
                    f"Ahead-of-time research ({int(round(ahead_days))}d ahead): "
                    f"start now={match.get('start_now_days')}d vs wait until "
                    f"{match.get('best_efficiency_start_date')} (saves {match.get('waiting_saves_slot_days')} slot-days)."
                ),
                "detail": {
                    "tech": tname or secondary,
                    "calendar_days_ahead": int(round(ahead_days)),
                    "start_now_days": match.get("start_now_days"),
                    "start_now_completion": match.get("start_now_completion"),
                    "best_efficiency_start_date": match.get("best_efficiency_start_date"),
                    "waiting_saves_slot_days": match.get("waiting_saves_slot_days"),
                    "completion_delay_if_wait_days": match.get("completion_delay_if_wait_days"),
                    "verdict": match.get("verdict"),
                },
            }

        if operation == "construction.queue":
            con = state.get("construction") if isinstance(state.get("construction"), dict) else {}
            btypes = con.get("building_types") if isinstance(con.get("building_types"), dict) else {}
            civ_tokens = {t for t in (con.get("civilian_type"), btypes.get("industrial_complex")) if isinstance(t, int)}
            mil_tokens = {t for t in (con.get("military_type"), btypes.get("arms_factory")) if isinstance(t, int)}
            if secondary not in civ_tokens and secondary not in mil_tokens:
                return None
            if secondary in civ_tokens:
                war_dt = time_calculators._earliest_war_plan_date(state)
                if war_dt is not None:
                    ind = economy_calculators.calculate_industrial_planner(
                        state,
                        params={"target_war_date": war_dt.isoformat()},
                        game_root=game_root,
                    )
                    opt = ind.get("optimal_switch_for_mil_days") or {}
                    sw_str = opt.get("switch_date")
                    sw_dt = time_calculators._parse_iso_date(sw_str)
                    cur_dt = time_calculators._extract_current_date(state)
                    sw_month = opt.get("switch_month")
                    if sw_dt is not None and (cur_dt >= sw_dt or sw_month == 0):
                        return {
                            "advisory": True,
                            "blocking": False,
                            "calculator": "industrial_planner",
                            "headline": (
                                f"Civilian factory queued on {cur_dt.isoformat()} is past optimal civ->mil switch date "
                                f"({sw_str}) for {war_dt.isoformat()} war."
                            ),
                            "detail": {
                                "current_date": cur_dt.isoformat(),
                                "optimal_switch_date": sw_str,
                                "target_war_date": war_dt.isoformat(),
                                "mil_at_war_start": opt.get("mil_at_war_start"),
                            },
                        }
            planned_btype = "industrial_complex" if secondary in civ_tokens else "arms_factory"
            ic_res = infra_law_calculators.calculate_infrastructure_and_conversion_roi(
                state,
                params={"planned_building_type": planned_btype},
                game_root=game_root,
            )
            if isinstance(ic_res, dict) and ic_res.get("available"):
                st_row = next(
                    (
                        r for r in (ic_res.get("state_infra_rankings") or [])
                        if isinstance(r, dict) and r.get("state_id") == parameter
                    ),
                    None,
                )
                if st_row and st_row.get("verdict") == "upgrade_infra_first_resource_jackpot":
                    return {
                        "advisory": True,
                        "blocking": False,
                        "calculator": "infrastructure_and_conversion_roi",
                        "headline": (
                            f"State {st_row.get('name') or parameter} is upgrade_infra_first_resource_jackpot: "
                            f"+{st_row.get('equivalent_civs_saved')} equiv CIVs "
                            f"({st_row.get('resource_ic_equivalent')} resource IC vs {st_row.get('infra_effective_cost_ic')} infra IC, "
                            f"ROI {st_row.get('net_roi_ratio')}x)."
                        ),
                        "detail": {
                            "state_id": parameter,
                            "state_name": st_row.get("name"),
                            "planned_building_type": planned_btype,
                            "verdict": st_row.get("verdict"),
                            "resource_ic_equivalent": st_row.get("resource_ic_equivalent"),
                            "infra_effective_cost_ic": st_row.get("infra_effective_cost_ic"),
                            "equivalent_civs_saved": st_row.get("equivalent_civs_saved"),
                            "net_roi_ratio": st_row.get("net_roi_ratio"),
                        },
                    }
            return None

        if operation == "politics.select_law":
            laws = (state.get("politics") or {}).get("laws") or []
            law_row = next((x for x in laws if isinstance(x, dict) and x.get("id") == parameter), None)
            if not law_row:
                return None
            raw_name = str(law_row.get("name") or law_row.get("key") or "").strip().lower()
            raw_name = infra_law_calculators._ECONOMY_LAW_ALIASES.get(raw_name, raw_name)
            lw = infra_law_calculators.calculate_law_tradeoff_calculator(state, game_root=game_root)
            if not isinstance(lw, dict) or not lw.get("available"):
                return None
            if raw_name == "tot_economic_mobilisation":
                tot_audit = (lw.get("economy_law_analysis") or {}).get("total_mobilization_manpower_audit") or {}
                if tot_audit.get("manpower_wipeout_risk"):
                    return {
                        "advisory": True,
                        "blocking": False,
                        "calculator": "law_tradeoff_calculator",
                        "headline": (
                            f"MANPOWER WIPEOUT RISK: tot_economic_mobilisation (-3.0% recruitable pop) "
                            f"drops {tot_audit.get('current_conscription_law')} ({tot_audit.get('current_recruitable_pct')}%) "
                            f"to {tot_audit.get('projected_recruitable_pct')}%! {tot_audit.get('mitigation')}"
                        ),
                        "detail": tot_audit,
                    }
            elif raw_name == "service_by_requirement":
                con_an = lw.get("conscription_analysis") or {}
                days_ex = con_an.get("days_until_manpower_exhaustion")
                eff_mp = con_an.get("effective_free_manpower") or 0
                abundant = (days_ex is not None and days_ex > 365) or (days_ex is None and eff_mp >= 50000)
                if abundant:
                    return {
                        "advisory": True,
                        "blocking": False,
                        "calculator": "law_tradeoff_calculator",
                        "headline": con_an.get("premature_service_by_requirement_warning") or (
                            f"Premature service_by_requirement with abundant manpower ({eff_mp:,} free): "
                            "wastes -10% MIL output & -10% build speed."
                        ),
                        "detail": {
                            "chosen_law": raw_name,
                            "effective_free_manpower": eff_mp,
                            "days_until_manpower_exhaustion": days_ex,
                            "recommended_conscription_law": con_an.get("recommended_conscription_law"),
                        },
                    }
            elif raw_name in infra_law_calculators._TRADE_LAW_MAP:
                tr_an = lw.get("trade_law_analysis") or {}
                rec_trade = tr_an.get("recommended_trade_law")
                if rec_trade and raw_name != rec_trade:
                    comps = tr_an.get("trade_law_comparison") or []
                    chosen_row = next((c for c in comps if c.get("law") == raw_name), None)
                    rec_row = next((c for c in comps if c.get("law") == rec_trade), None)
                    if chosen_row and rec_row:
                        score_gap = float(rec_row.get("composite_score") or 0.0) - float(chosen_row.get("composite_score") or 0.0)
                        if score_gap >= 1.5:
                            return {
                                "advisory": True,
                                "blocking": False,
                                "calculator": "law_tradeoff_calculator",
                                "headline": (
                                    f"Trade law {raw_name} trails recommended {rec_trade} by {round(score_gap, 1)} factory-score "
                                    f"({chosen_row.get('net_effective_civ_change'):+.1f} CIV / {chosen_row.get('net_effective_mil_change'):+.1f} MIL "
                                    f"vs {rec_row.get('net_effective_civ_change'):+.1f} CIV / {rec_row.get('net_effective_mil_change'):+.1f} MIL)."
                                ),
                                "detail": {
                                    "chosen_law": raw_name,
                                    "recommended_trade_law": rec_trade,
                                    "score_gap": round(score_gap, 2),
                                    "chosen_metrics": chosen_row,
                                    "recommended_metrics": rec_row,
                                },
                            }
            return None

        if operation in ("military.attack", "military.offensive_create"):
            target_prov = None
            if operation == "military.attack":
                if isinstance(secondary, int) and secondary > 0:
                    target_prov = secondary
            else:
                opts = state.get("offensive_options") if isinstance(state.get("offensive_options"), dict) else {}
                if opts.get("army_index") in (None, parameter):
                    picked = next(
                        (x for x in (opts.get("options") or []) if isinstance(x, dict) and x.get("index") == secondary),
                        None,
                    )
                    if picked and isinstance(picked.get("province"), int) and picked["province"] > 0:
                        target_prov = picked["province"]
                if target_prov is None and isinstance(secondary, int) and secondary > 0:
                    target_prov = secondary
            if not target_prov:
                return None
            map_obj = state.get("map") if isinstance(state.get("map"), dict) else {}
            terrains = map_obj.get("terrains") or []
            p_row = next(
                (p for p in (map_obj.get("provinces") or []) if isinstance(p, dict) and p.get("id") == target_prov),
                None,
            )
            if not p_row:
                return None
            terrain = None
            if isinstance(p_row.get("t"), int) and 0 <= p_row["t"] < len(terrains):
                terrain = str(terrains[p_row["t"]]).strip().lower()
            elif isinstance(p_row.get("terrain"), str):
                terrain = p_row["terrain"].strip().lower()
            if not terrain:
                return None
            bundle = hoi4_defines.get_hoi4_defines(game_root)
            t_info = (bundle.get("terrain") or {}).get(terrain) or {}
            atk_mod = t_info.get("attack")
            if terrain not in ("mountain", "marsh") and not (isinstance(atk_mod, (int, float)) and atk_mod <= -0.40):
                return None
            atk_pct = int(round(float(atk_mod if isinstance(atk_mod, (int, float)) else (-0.50 if terrain == "mountain" else -0.40)) * 100))
            return {
                "advisory": True,
                "blocking": False,
                "calculator": "combat_whatif",
                "headline": (
                    f"Attacking {terrain} terrain at province {target_prov} ({atk_pct}% atk); "
                    "check combat_whatif or encirclement_planner to bypass/pinch instead."
                ),
                "detail": {
                    "target_province": target_prov,
                    "terrain": terrain,
                    "terrain_attack_modifier": atk_mod,
                    "suggested_calculators": ["combat_whatif", "encirclement_planner"],
                },
            }

        if operation == "production.assign":
            lines = (state.get("production") or {}).get("lines") or []
            ln = next((x for x in lines if isinstance(x, dict) and x.get("line") == parameter), None)
            if not ln:
                return None
            prev = ln.get("requested_factories")
            if not isinstance(prev, int):
                prev = ln.get("active_factories")
            if not isinstance(prev, int) or prev < 2 or not isinstance(secondary, int) or secondary > (prev // 2):
                return None
            eff = _line_efficiency(ln)
            if eff < 0.50:
                return None
            return {
                "advisory": True,
                "blocking": False,
                "calculator": "production_allocator",
                "headline": (
                    f"Cutting line {parameter} ({ln.get('equipment')}) from {prev} to {secondary} factories "
                    f"at {round(eff * 100.0, 1)}% efficiency forfeits ramped output."
                ),
                "detail": {
                    "line": parameter,
                    "equipment": ln.get("equipment"),
                    "prev_factories": prev,
                    "new_factories": secondary,
                    "efficiency": round(eff, 3),
                },
            }

        if operation == "military.template_update":
            tmpl_name, est_w = _estimate_template_width_after_update(state, parameter, secondary)
            if est_w is None or est_w <= 0:
                return None
            bundle = hoi4_defines.get_hoi4_defines(game_root)
            packing = {
                t: hoi4_defines.combat_width_packing(est_w, t, defines_bundle=bundle)
                for t in ("plains", "forest", "hills", "mountain")
            }
            return {
                "advisory": True,
                "blocking": False,
                "calculator": "template_optimizer",
                "headline": (
                    f"Template '{tmpl_name}' width={round(est_w, 1)} packing: "
                    f"plains={packing['plains']['effective_utilization']} "
                    f"forest={packing['forest']['effective_utilization']} "
                    f"mountain={packing['mountain']['effective_utilization']}."
                ),
                "detail": {
                    "template": tmpl_name,
                    "estimated_width": round(est_w, 1),
                    "packing": packing,
                },
            }
    except Exception:
        return None
    return None


def render_calculators_overview_markdown(state, *, game_root=None):
    """Render a compact Markdown overview of all 19 strategic/tactical calculators for `hoi4://calc/overview`."""
    st = state if isinstance(state, dict) else {}
    snap_state = ((st.get("snapshot") or {}).get("state") or {}) if isinstance(st.get("snapshot"), dict) else {}
    tag = snap_state.get("player_tag") or snap_state.get("tag") or "?"
    d = snap_state.get("date") if isinstance(snap_state.get("date"), dict) else {}
    date_str = (
        f"{int(d['year']):04d}-{int(d['month']):02d}-{int(d['day']):02d}"
        if all(k in d for k in ("year", "month", "day"))
        else "unknown-date"
    )

    summary = _run_all_summary(st, game_root=game_root)
    lines = [
        f"# HOI4 Mathematical Calculator Overview ({tag} @ {date_str})",
        "",
        "Zero-cheat quantitative baselines computed from live state and game defines.",
        "",
    ]

    # 1. Production Allocator
    pa = summary["production_allocator"]
    lines.append("## 1. Production Allocator (`production_allocator`)")
    if pa.get("available"):
        lines.append(
            f"- Military factories: `{pa.get('total_military_factories')}` | "
            f"Suggested line changes: `{pa.get('suggested_changes')}` | "
            f"Unproduced deficits: `{pa.get('unproduced_deficits_count')}`"
        )
        md = pa.get("max_deficit")
        if isinstance(md, dict):
            lines.append(
                f"- Largest deficit: `{md.get('archetype')}` (`{md.get('deficit')}` units, "
                f"current fill days: `{md.get('current_days_to_fill')}`)"
            )
        for act in (pa.get("top_actions") or []):
            lines.append(
                f"  - Line {act.get('line')} (`{act.get('equipment')}`): "
                f"`{act.get('from')}` -> `{act.get('to')}` (delta `{act.get('delta'):+d}`)"
            )
    else:
        lines.append(f"- Unavailable: `{pa.get('reason')}`")
    lines.append("")

    # 2. Industrial Planner
    ip = summary["industrial_planner"]
    lines.append("## 2. Industrial Timing (`industrial_planner`)")
    if ip.get("available"):
        lines.append(
            f"- Horizon: `{ip.get('start_date')}` -> `{ip.get('target_war_date')}` (`{ip.get('total_months')}` months)"
        )
        lines.append(
            f"- Optimal civ->mil switch (max cumulative mil-days): month `{ip.get('optimal_switch_month')}` "
            f"(`{ip.get('optimal_switch_date')}`), yielding `{ip.get('mil_at_war_start')}` mils at war start"
        )
        tbs = ip.get("top_build_state")
        if isinstance(tbs, dict):
            lines.append(
                f"- Top build state: `{tbs.get('name')}` (ID `{tbs.get('state_id')}`, "
                f"free slots `{tbs.get('free_slots')}`, speed `{tbs.get('speed_multiplier')}x`)"
            )
    else:
        lines.append(f"- Unavailable: `{ip.get('reason')}`")
    lines.append("")

    # 3. Trade ROI
    tr = summary["trade_roi"]
    lines.append("## 3. Trade & Synthetic Refinery ROI (`trade_roi`)")
    if tr.get("available"):
        lines.append(
            f"- Recommended imports: `{tr.get('recommended_import_count')}` | "
            f"Cancelable surplus contracts: `{tr.get('cancel_candidate_count')}`"
        )
        for imp in (tr.get("recommended_imports") or []):
            lines.append(
                f"  - Import `{imp.get('import_units')}` `{imp.get('resource')}` from `{imp.get('seller_tag')}` "
                f"({imp.get('civ_cost')} civ, `{imp.get('mil_saved_per_civ')}` mil/civ)"
            )
        for c in (tr.get("cancel_candidates") or []):
            lines.append(
                f"  - Cancel contract `{c.get('contract_id')}` (`{c.get('resource')}` from `{c.get('seller_tag')}`, "
                f"surplus `{c.get('surplus')}`, frees `{c.get('civ_freed')}` civ)"
            )
        if tr.get("refinery_payback_days"):
            lines.append(f"- Synthetic refinery payback (days): `{tr['refinery_payback_days']}`")
    else:
        lines.append(f"- Unavailable: `{tr.get('reason')}`")
    lines.append("")

    # 4. Frontline Allocator
    fa = summary["frontline_allocator"]
    lines.append("## 4. Frontline & Supply Allocator (`frontline_allocator`)")
    if fa.get("available"):
        fsum = fa.get("summary") or {}
        lines.append(
            f"- Divisions: `{fsum.get('total_divisions')}` total | Sectors: `{fsum.get('sector_count')}` | "
            f"Supply bottlenecks: `{len(fa.get('bottleneck_sectors') or [])}` | "
            f"Hub motorization hints: `{fa.get('motorization_count')}`"
        )
        for sec in (fa.get("sector_deltas") or []):
            flag = " [BOTTLENECK]" if sec.get("supply_bottleneck") else ""
            lines.append(
                f"  - {sec.get('name')}: `{sec.get('current_divs')}` -> `{sec.get('recommended_divs')}` "
                f"(delta `{sec.get('delta_divs'):+d}`, supply cap `{sec.get('max_supply_divs')}`){flag}"
            )
    else:
        lines.append(f"- Unavailable: `{fa.get('reason')}`")
    lines.append("")

    # 5. Template Optimizer
    to = summary["template_optimizer"]
    lines.append("## 5. Division Template Optimizer (`template_optimizer`)")
    if to.get("available"):
        lines.append(
            f"- Role: `{to.get('role')}` | Terrain: `{to.get('terrain')}` | Army XP: `{to.get('army_xp')}`"
        )
        bt = to.get("best_template")
        if isinstance(bt, dict):
            lines.append(
                f"- Best current template: `{bt.get('name')}` (#{bt.get('index')}, `{bt.get('division_count')}` divs, "
                f"width `{bt.get('combat_width')}`, org `{bt.get('max_organization')}`, "
                f"soft `{bt.get('soft_attack')}`, IC `{bt.get('ic_cost')}`, width_eff `{bt.get('width_efficiency')}`)"
            )
        tu = to.get("top_upgrade")
        if isinstance(tu, dict):
            lines.append(
                f"- Top upgrade candidate on `{tu.get('base_template_name')}`: "
                f"XP `{tu.get('xp_cost')}` (affordable=`{tu.get('affordable')}`), "
                f"width_eff `{tu.get('width_efficiency')}`, delta `{tu.get('stats_delta')}`"
            )
    else:
        lines.append(f"- Unavailable: `{to.get('reason')}`")
    lines.append("")

    # 6. Combat What-If
    cw = summary["combat_whatif"]
    lines.append("## 6. Pre-Attack Combat What-If (`combat_whatif`)")
    if cw.get("available"):
        lines.append(
            f"- Template: `{cw.get('template_name')}` vs `{cw.get('defender_profile')}` on `{cw.get('terrain')}` | "
            f"Verdict: `{cw.get('verdict')}` (org exchange `{cw.get('exchange_ratio')}`, hp `{cw.get('hp_exchange_ratio')}`)"
        )
        if cw.get("reason_summary"):
            lines.append(f"- Factors: {cw['reason_summary']}")
    else:
        lines.append(f"- Unavailable: `{cw.get('reason')}`")
    lines.append("")

    # 7. Focus Scheduler
    fc = summary["focus_scheduler"]
    lines.append("## 7. National Focus Scheduler (`focus_scheduler`)")
    if fc.get("available"):
        lines.append(
            f"- Current: `{fc.get('current_focus')}` (rem `{fc.get('current_focus_remaining_days')}d`) | "
            f"Total path: `{fc.get('total_days_required')}d` -> `{fc.get('earliest_completion_date')}` | "
            f"Conflicts: `{fc.get('conflict_count')}`"
        )
        if fc.get("recommended_next"):
            lines.append(f"- Recommended next: `{fc['recommended_next']}`")
    else:
        lines.append(f"- Unavailable: `{fc.get('reason')}`")
    lines.append("")

    # 8. Research Scheduler
    rs = summary["research_scheduler"]
    lines.append("## 8. Research Timing & Parallel Scheduler (`research_scheduler`)")
    if rs.get("available"):
        lines.append(
            f"- Slots: `{rs.get('slot_count')}` | Speed bonus: `{rs.get('speed_bonus')}` | "
            f"Ready actions: `{rs.get('ready_actions_count')}`"
        )
        for aw in (rs.get("ahead_warnings") or []):
            lines.append(
                f"  - Ahead `{aw.get('tech')}` (`{aw.get('verdict')}`): best start `{aw.get('best_start')}`, "
                f"saves `{aw.get('saves_days')}` slot-days"
            )
    else:
        lines.append(f"- Unavailable: `{rs.get('reason')}`")
    lines.append("")

    # 9. PP Scheduler
    pp = summary["pp_scheduler"]
    lines.append("## 9. Political Power Scheduler (`pp_scheduler`)")
    if pp.get("available"):
        lines.append(
            f"- PP: `{pp.get('current_pp')}` (+`{pp.get('daily_pp_gain')}/day`) | "
            f"Ready now: `{len(pp.get('ready_actions') or [])}`"
        )
        for o in (pp.get("optimal_order") or []):
            lines.append(
                f"  - `{o.get('name')}` ({o.get('kind')}, `{o.get('pp_cost')} PP`, "
                f"unlock `{o.get('unlock_date')}`, affordable=`{o.get('affordable_now')}`)"
            )
    else:
        lines.append(f"- Unavailable: `{pp.get('reason')}`")
    lines.append("")

    # 10. War Countdown Planner
    wc = summary["war_countdown_planner"]
    lines.append("## 10. War Countdown Planner (`war_countdown_planner`)")
    if wc.get("available"):
        lines.append(
            f"- Target war: `{wc.get('target_war_date')}` (`{wc.get('days_until_war')}d` away) | "
            f"Readiness: `{wc.get('overall_readiness')}` | Overdue: `{wc.get('overdue_count')}`, "
            f"Due soon: `{wc.get('due_soon_count')}`"
        )
        for m in (wc.get("milestones") or []):
            lines.append(f"  - `{m.get('id')}`: latest `{m.get('latest_start_date')}` (`{m.get('status')}`)")
    else:
        lines.append(f"- Unavailable: `{wc.get('reason')}`")
    lines.append("")

    # 11. Capitulation Planner
    cp = summary["capitulation_planner"]
    lines.append("## 11. Capitulation & Knockout Planner (`capitulation_planner`)")
    if cp.get("available"):
        lines.append(
            f"- Target: `{cp.get('target_tag')}` (major=`{cp.get('target_is_major')}`) | "
            f"Strategy: `{cp.get('recommended_strategy')}` | "
            f"Surrender limit: `{cp.get('effective_surrender_limit')}` (progress `{cp.get('current_surrender_progress')}`)"
        )
        for tgt in (cp.get("top_targets") or [])[:4]:
            lines.append(
                f"  - `{tgt.get('city_name') or tgt.get('province_id')}` ({tgt.get('state_name')}, "
                f"VP `{tgt.get('vp')}` -> cum `{tgt.get('cumulative_surrender_pct')}%`)"
            )
        for sp in (cp.get("special_events") or [])[:3]:
            lines.append(f"  - Special path `{sp.get('id')}`: {sp.get('summary')}")
    else:
        lines.append(f"- Unavailable: `{cp.get('reason')}`")
    lines.append("")

    # 12. Encirclement Planner
    ep = summary["encirclement_planner"]
    lines.append("## 12. Encirclement & Anti-Pocket Planner (`encirclement_planner`)")
    if ep.get("available"):
        lines.append(
            f"- Enemies: `{','.join(ep.get('enemy_tags') or []) or ep.get('target_tag') or 'NONE'}` | "
            f"Cut-off pockets: `{ep.get('already_cut_off_count')}` | "
            f"Opportunities: `{ep.get('opportunities_count')}` | "
            f"Own neck risks: `{ep.get('own_risks_count')}`"
        )
        for pk in (ep.get("already_cut_off_pockets") or [])[:3]:
            lines.append(
                f"  - Existing pocket {pk.get('pocket_provinces')} (`{pk.get('size')}` tiles, "
                f"VP `{pk.get('total_vp')}`, `{pk.get('status')}`)"
            )
        for opp in (ep.get("top_opportunities") or [])[:3]:
            lines.append(
                f"  - #{opp.get('rank')} `{opp.get('pattern')}` cut {opp.get('cut_provinces')} -> "
                f"traps `{opp.get('pocket_size')}` tile(s) (`{opp.get('verdict')}`, score `{opp.get('efficiency_score')}`)"
            )
        for rsk in (ep.get("own_encirclement_risks") or [])[:3]:
            lines.append(f"  - [{rsk.get('severity')}] {rsk.get('hint')}")
    else:
        lines.append(f"- Unavailable: `{ep.get('reason')}`")
    lines.append("")

    # 13. Early War ROI Planner
    ew = summary["early_war_roi_planner"]
    lines.append("## 13. Early War ROI & Diplomatic Exploitation Planner (`early_war_roi_planner`)")
    if ew.get("available"):
        lines.append(
            f"- Candidates: `{ew.get('candidate_count')}` | Top target: `{ew.get('top_target_tag') or 'NONE'}` "
            f"(`{ew.get('top_target_verdict')}`, ROI `{ew.get('top_net_roi_score')}`) | "
            f"Faction chains: `{ew.get('faction_chain_count')}` | Guarantee baits: `{ew.get('guarantee_bait_count')}`"
        )
        for tgt in (ew.get("top_targets") or [])[:3]:
            lines.append(
                f"  - #{tgt.get('rank')} `{tgt.get('tag')}`: ROI `{tgt.get('net_roi_score')}` "
                f"(`{tgt.get('verdict')}`, loot `{tgt.get('loot_score')}`, risk `{tgt.get('diplomatic_risk_mult')}x`)"
            )
    else:
        lines.append(f"- Unavailable: `{ew.get('reason')}`")
    lines.append("")

    # 14. XP Optimizer
    xp_s = summary["xp_optimizer"]
    lines.append("## 14. Army / Navy / Air XP Optimizer (`xp_optimizer`)")
    if xp_s.get("available"):
        lines.append(
            f"- XP: Army `{xp_s.get('army_xp')}` | Navy `{xp_s.get('navy_xp')}` | Air `{xp_s.get('air_xp')}` | "
            f"Fastest domain: `{xp_s.get('fastest_domain')}` (`{xp_s.get('fastest_days_to_target')}d`) | "
            f"Ready actions: `{xp_s.get('ready_actions_count')}`"
        )
        for dom in ("army", "navy", "air"):
            dinfo = (xp_s.get("domains") or {}).get(dom)
            if isinstance(dinfo, dict):
                lines.append(
                    f"  - {dom.title()}: `{dinfo.get('current_xp')}` -> `{dinfo.get('target_xp')}` "
                    f"(cur `{dinfo.get('current_daily_xp')}/d`, fastest `{dinfo.get('fastest_daily_xp')}/d` "
                    f"in `{dinfo.get('fastest_days_to_target')}d`, zero_attrition=`{dinfo.get('zero_attrition')}`)"
                )
    else:
        lines.append(f"- Unavailable: `{xp_s.get('reason')}`")
    lines.append("")

    # 15. Aid & Market Optimizer
    am = summary["aid_and_market_optimizer"]
    lines.append("## 15. Lend-Lease Aid & Market ROI Optimizer (`aid_and_market_optimizer`)")
    if am.get("available"):
        lines.append(
            f"- Verdict: `{am.get('overall_verdict')}` | Pending aid popups: `{am.get('pending_aid_count')}` | "
            f"Top donor: `{am.get('top_donor_tag') or 'NONE'}` (`{am.get('top_donor_score')}`) | "
            f"Market-favored items: `{am.get('market_favored_count')}`"
        )
        if am.get("summary_headline"):
            lines.append(f"- {am['summary_headline']}")
    else:
        lines.append(f"- Unavailable: `{am.get('reason')}`")
    lines.append("")

    # 16. Infrastructure & Conversion ROI
    ic = summary["infrastructure_and_conversion_roi"]
    lines.append("## 16. Infrastructure & Civ-to-Mil Conversion ROI (`infrastructure_and_conversion_roi`)")
    if ic.get("available"):
        lines.append(
            f"- Strategy: `{ic.get('recommended_strategy')}` | Horizon: `{ic.get('horizon_months')}m` (`{ic.get('target_war_date')}`) | "
            f"Conv start: `{ic.get('optimal_conversion_start_months_before_war')}m` before war | "
            f"Upgrade-infra-first states: `{ic.get('upgrade_infra_first_count')}`"
        )
        top_st = ic.get("top_infra_state")
        if isinstance(top_st, dict):
            lines.append(
                f"- Top state: `{top_st.get('name') or top_st.get('state_id')}` "
                f"(infra `{top_st.get('infrastructure')}`, `{top_st.get('verdict')}`, ROI `{top_st.get('net_roi_ratio')}`)"
            )
    else:
        lines.append(f"- Unavailable: `{ic.get('reason')}`")
    lines.append("")

    # 17. Law Tradeoff Calculator
    lw = summary["law_tradeoff_calculator"]
    lines.append("## 17. Trade, Conscription & Economy Law Tradeoffs (`law_tradeoff_calculator`)")
    if lw.get("available"):
        lines.append(
            f"- Economy: `{lw.get('installed_economy_law')}` -> `{lw.get('recommended_economy_law')}` | "
            f"Trade: `{lw.get('installed_trade_law')}` -> `{lw.get('recommended_trade_law')}` | "
            f"Conscription: `{lw.get('installed_conscription_law')}` -> `{lw.get('recommended_conscription_law')}`"
        )
        lines.append(
            f"- Manpower exhaustion: `{lw.get('days_until_manpower_exhaustion')}`d | "
            f"Tot-Mob wipeout risk: `{lw.get('tot_mob_manpower_wipeout_risk')}` | "
            f"Ready law actions: `{lw.get('ready_actions_count')}`"
        )
    else:
        lines.append(f"- Unavailable: `{lw.get('reason')}`")
    lines.append("")

    # 18. Supply Logistics Planner
    lg = summary["supply_logistics_planner"]
    lines.append("## 18. Supply Logistics & Hub Motorization Planner (`supply_logistics_planner`)")
    if lg.get("available"):
        lines.append(
            f"- Trucks: `{lg.get('trucks_available')}` (`{lg.get('max_motorization_upgrades_affordable')}` hub upgrades) | "
            f"Trains: `{lg.get('trains_available')}` (shortage=`{lg.get('train_shortage_warning')}`) | "
            f"Convoys: `{lg.get('convoys_available')}` (margin `{lg.get('convoy_safety_margin')}`)"
        )
        lines.append(
            f"- Low-supply units: `{lg.get('low_supply_unit_count')}` across `{lg.get('low_supply_pockets_count')}` pocket(s) | "
            f"Ready motorization actions: `{lg.get('ready_actions_count')}`"
        )
    else:
        lines.append(f"- Unavailable: `{lg.get('reason')}`")
    lines.append("")

    # 19. Equipment Designer Optimizer & Fleet Audit
    ed = summary["equipment_designer_optimizer"]
    lines.append("## 19. Equipment Designer Optimizer & Fleet Audit (`equipment_designer_optimizer`)")
    if ed.get("available"):
        fa_ed = ed.get("fleet_audit") or {}
        lines.append(
            f"- Tech eras: `{ed.get('tech_eras')}` | Tank `{ed.get('tank_role')}` (`{ed.get('tank_ic_cost')} IC`) | "
            f"Air `{ed.get('air_role')}` (`{ed.get('air_range_km')} km`)"
        )
        lines.append(
            f"- Fleet audit: `{fa_ed.get('fleet_count')}` fleet(s), `{fa_ed.get('total_ships')}` ship(s), "
            f"screening deficits=`{fa_ed.get('screening_deficit_count')}`, carrier overcrowding=`{fa_ed.get('carrier_overcrowding_count')}`"
        )
    else:
        lines.append(f"- Unavailable: `{ed.get('reason')}`")
    lines.append("")

    # 20. Occupation & Garrison Optimizer (La Resistance)
    og = summary.get("occupation_garrison_optimizer") or {}
    lines.append("## 20. Occupation & Garrison Optimizer (`occupation_garrison_optimizer`)")
    if og.get("available"):
        lines.append(
            f"- Occupied countries: `{og.get('occupied_country_count')}` | Garrison need: `{og.get('total_garrison_manpower_need')}` MP | "
            f"Max resistance: `{og.get('max_resistance')}%` | Min fulfillment: `{og.get('min_fulfillment_pct')}%`"
        )
        lines.append(
            f"- Default law: `{og.get('default_law')}` (rec `{og.get('recommended_default_law')}`) | "
            f"Best template: `{og.get('best_garrison_template')}` | Ready actions: `{og.get('ready_actions_count')}`"
        )
    else:
        lines.append(f"- Unavailable: `{og.get('reason')}`")
    lines.append("")

    # 21-25. Peace, Puppet/Annex, Intel/Collab, MIO/SP & Force Structure
    for num, title, key in (
        (21, "Peace Conference Optimizer", "peace_conference_optimizer"),
        (22, "Puppet & Annexation Optimizer", "puppet_and_annex_optimizer"),
        (23, "Intel, Collab & Cryptology Planner", "intel_and_collab_planner"),
        (24, "MIO & Special Project Planner", "mio_and_special_project_planner"),
        (25, "Force Structure & Dual-Tier Optimizer", "force_structure_optimizer"),
    ):
        sub = summary.get(key) or {}
        lines.append(f"## {num}. {title} (`{key}`)")
        if sub.get("available"):
            lines.append(f"- {sub.get('summary_headline')} | Ready actions: `{sub.get('ready_actions_count')}`")
        else:
            lines.append(f"- Unavailable: `{sub.get('reason')}`")
        lines.append("")

    lines.append(
        "Use `hoi4_calculate(calculator=..., params=...)` for detailed parameters across "
        "`template_optimizer`, `frontline_allocator`, `combat_whatif`, `production_allocator`, "
        "`industrial_planner`, `trade_roi`, `focus_scheduler`, `research_scheduler`, `pp_scheduler`, "
        "`war_countdown_planner`, `capitulation_planner`, `encirclement_planner`, "
        "`early_war_roi_planner`, `xp_optimizer`, `aid_and_market_optimizer`, "
        "`infrastructure_and_conversion_roi`, `law_tradeoff_calculator`, `supply_logistics_planner`, "
        "`equipment_designer_optimizer`, `occupation_garrison_optimizer`, "
        "`peace_conference_optimizer`, `puppet_and_annex_optimizer`, "
        "`intel_and_collab_planner`, `mio_and_special_project_planner`, "
        "`force_structure_optimizer`, or `all_summary`."
    )
    return "\n".join(lines) + "\n"


render_overview_markdown = render_calculators_overview_markdown

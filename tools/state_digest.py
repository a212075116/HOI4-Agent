"""Token-efficient hierarchical state digest and turn-to-turn diff for LLM play.

Reads structured captures produced by `episode.capture()` / `capture_attention()`
and distills them into compact digests with actionable alerts, valid decision IDs,
and deltas from the previous state. Does not mutate game state or call native actions.
"""
import argparse
from datetime import date as _dt_date, timedelta as _dt_timedelta
import json
from pathlib import Path
import re

import bot_strategy
import hoi4_defines
import map_and_tree_intel
from research_observation import active_research_blocked_ids, is_research_candidate_eligible
import strategic_planner
import template_calculator
import world_intel

CACHED_OPTION_KEYS = (
    "ordinary_order_options",
    "air_region_options",
    "navy_region_options",
    "decision_details",
    "offensive_options",
    "frontline_options",
    "army_leader_options",
    "declaration_options",
    "war_justification_options",
)

ALL_SECTIONS = (
    "research",
    "focus",
    "construction",
    "production",
    "military",
    "inventory",
    "politics",
    "events",
    "campaign",
    "cached_options",
    "bot_strategy",
    "world",
)

_PARADOX_ESCAPE_RE = map_and_tree_intel._COLOR_ESCAPE_RE


def clean_text(value):
    """Strip Paradox UI color/formatting control escapes and trim whitespace."""
    return map_and_tree_intel.strip_paradox_escapes(value)


def _loc_entries(state):
    loc = state.get("localization") if isinstance(state, dict) else None
    return (loc.get("entries") or {}) if isinstance(loc, dict) else {}


def _loc_get(loc_map, key):
    if not loc_map or not key:
        return None
    val = loc_map.get(key)
    return clean_text(val) if val else None


def _scaled_float(raw_value, scale=100000, digits=2):
    if raw_value is None or raw_value == "":
        return None
    try:
        num = int(raw_value)
    except (TypeError, ValueError):
        return None
    return round(num / scale, digits)


def _date_info(snapshot):
    d = snapshot.get("state", {}).get("date") or {}
    if not d:
        return None
    return {
        "raw": d.get("raw"),
        "iso": f"{d.get('year', 0):04d}-{d.get('month', 0):02d}-{d.get('day', 0):02d} {d.get('hour', 0):02d}:00",
        "year": d.get("year"),
        "month": d.get("month"),
        "day": d.get("day"),
        "hour": d.get("hour"),
    }


def _iso_plus_days(snapshot, days):
    if days is None:
        return None
    d = ((snapshot or {}).get("state") or {}).get("date") or {}
    try:
        base = _dt_date(int(d["year"]), int(d["month"]), int(d["day"]))
        return (base + _dt_timedelta(days=max(0, int(round(float(days)))))).isoformat()
    except (KeyError, TypeError, ValueError):
        return None


def _country_info(state):
    snapshot = state.get("snapshot", {})
    research_country = state.get("research", {}).get("country")
    snap_country = snapshot.get("state", {}).get("player_country") or {}
    cid = (research_country or {}).get("id") or snap_country.get("id")
    tag = (research_country or {}).get("tag") or snap_country.get("tag")
    return {"id": cid, "tag": tag}


def _unit_combat_count(unit):
    combat = unit.get("combat")
    if isinstance(combat, dict) and isinstance(combat.get("memberships"), int):
        return combat["memberships"]
    cancel = unit.get("cancel")
    if isinstance(cancel, dict) and isinstance(cancel.get("combat_memberships"), int):
        return cancel["combat_memberships"]
    return 0


_TECH_EFFECT_LABELS = {
    "research_speed_factor": "research_speed",
    "production_factory_max_efficiency_factor": "max_eff",
    "production_factory_efficiency_gain_factor": "eff_gain",
    "production_factory_start_efficiency_factor": "start_eff",
    "industrial_capacity_factory": "factory_output",
    "production_speed_buildings_factor": "build_speed",
    "line_change_production_efficiency_factor": "line_change_eff",
}


def _format_tech_effects(modifiers):
    """Format concise modifier summaries (e.g. '+10% max_eff') for a technology."""
    effects = []
    if not isinstance(modifiers, dict):
        return effects
    for mk, mv in modifiers.items():
        try:
            pct = round(float(mv) * 100.0, 1)
        except (TypeError, ValueError):
            continue
        if pct == 0.0:
            continue
        pct_str = str(int(pct)) if pct == int(pct) else str(pct)
        sign = "+" if pct > 0 else ""
        label = _TECH_EFFECT_LABELS.get(mk, str(mk))
        effects.append(f"{sign}{pct_str}% {label}")
    return effects


def _build_research_candidate_info(sliced, research, snapshot):
    """Compute est_days and modifier summaries for shown research candidates."""
    if not sliced:
        return {}
    try:
        tech_meta = (hoi4_defines.get_tech_metadata() or {}).get("techs") or {}
    except Exception:
        tech_meta = {}
    try:
        defines = (hoi4_defines.get_hoi4_defines() or {}).get("defines")
    except Exception:
        defines = None

    current_dt = None
    d = ((snapshot or {}).get("state") or {}).get("date") or {}
    if isinstance(d, dict):
        try:
            current_dt = _dt_date(int(d["year"]), int(d["month"]), int(d["day"]))
        except (KeyError, TypeError, ValueError):
            current_dt = None

    speed_bonus = 0.0
    for s in (research.get("slots") or []):
        if not isinstance(s, dict):
            continue
        di = s.get("decision_info") or {}
        emp = s.get("empirical_progress") or {}
        ahead = di.get("calendar_days_ahead") or 0
        avg_raw = emp.get("average_work_per_day_raw")
        if emp.get("available") and avg_raw is not None and ahead == 0:
            try:
                avg_val = float(avg_raw)
                if avg_val > 0:
                    speed_bonus = max(0.0, round((avg_val / 100000.0) - 1.0, 4))
                    break
            except (TypeError, ValueError):
                pass

    info_map = {}
    for c in sliced:
        t_name = c.get("name")
        if not t_name:
            continue
        meta = tech_meta.get(t_name) if isinstance(tech_meta, dict) else None
        meta = meta if isinstance(meta, dict) else {}
        di = c.get("decision_info") or {}
        entry = {}

        if current_dt is not None:
            rc = None
            rc_raw = di.get("base_research_cost_raw")
            if rc_raw is not None:
                try:
                    rc_val = float(rc_raw) / 100000.0
                    if rc_val > 0:
                        rc = rc_val
                except (TypeError, ValueError):
                    pass
            if rc is None and meta.get("research_cost") is not None:
                try:
                    rc = float(meta["research_cost"])
                except (TypeError, ValueError):
                    rc = None
            sy = di.get("template_start_year")
            if not isinstance(sy, int):
                sy = meta.get("start_year") if isinstance(meta.get("start_year"), int) else current_dt.year
            if rc is not None:
                try:
                    sim = hoi4_defines.simulate_research_days(
                        base_research_cost=rc,
                        start_year=sy,
                        current_date=current_dt,
                        speed_bonus=speed_bonus,
                        defines=defines,
                    )
                    entry["est_days"] = int(sim["days"])
                except Exception:
                    pass

        effects = _format_tech_effects(meta.get("modifiers"))
        if effects:
            entry["effects"] = effects

        if entry:
            info_map[t_name] = entry
    return info_map


def _digest_research(research, prev_research, *, force_candidates, max_candidates, slim=False, loc_map=None, snapshot=None):
    if not isinstance(research, dict):
        return None
    if research.get("available") is False:
        return {"available": False, "reason": research.get("reason")}
    slots = []
    idle_slots = []
    for s in research.get("slots", []):
        tid = s.get("technology_id", 0)
        if tid == 0:
            idle_slots.append(s.get("slot"))
        info = s.get("decision_info") or {}
        emp = s.get("empirical_progress")
        tech_key = s.get("technology")
        slot_row = {
            "slot": s.get("slot"),
            "tech_id": tid,
            "tech": tech_key,
            "progress_pct": _scaled_float(info.get("work_fraction_raw"), 1000, 1)
            if info.get("work_fraction_raw") is not None else s.get("progress_raw"),
            "ahead_days": info.get("calendar_days_ahead"),
        }
        t_title = _loc_get(loc_map, tech_key)
        if t_title:
            slot_row["tech_title"] = t_title
        if isinstance(emp, dict) and emp.get("available") and emp.get("estimated_days_at_observed_rate") is not None:
            slot_row["est_days"] = emp["estimated_days_at_observed_rate"]
        slots.append(slot_row)
    raw_candidates = research.get("candidates") or []
    _, blocked_ids, _ = active_research_blocked_ids(research)
    filtered_candidates = [
        c for c in raw_candidates
        if is_research_candidate_eligible(c, blocked_ids, require_native_flag=False)
    ]
    sig = research.get("signature")
    prev_sig = prev_research.get("signature") if isinstance(prev_research, dict) else None
    include_candidates = (
        force_candidates
        or bool(idle_slots)
        or prev_research is None
        or (not slim and sig != prev_sig)
    )
    out = {
        "slot_count": research.get("slot_count", len(slots)),
        "idle_slots": idle_slots,
        "slots": slots,
        "candidate_count": len(filtered_candidates),
    }
    if research.get("tech_screen_open") is True:
        out["tech_screen_open"] = True
        if research.get("close_screen_available") is True:
            out["close_screen_available"] = True
    if research.get("replacement_available"):
        out["replace_available"] = True
    sp = research.get("special_projects")
    if isinstance(sp, dict):
        if sp.get("available") is not True:
            out["special_projects"] = {"available": False}
        else:
            facs = list(sp.get("facilities") or [])
            scis = list(sp.get("scientists") or [])
            prev_sp = prev_research.get("special_projects") if isinstance(prev_research, dict) else None
            unassigned_idle = any(
                isinstance(f, dict) and not f.get("has_active_project") and int(f.get("assigned_scientist_id") or 0) == 0
                for f in facs
            ) and any(
                isinstance(s, dict) and s.get("available") is True and not s.get("assigned")
                for s in scis
            )
            if slim and not force_candidates and prev_sp == sp and not unassigned_idle:
                out["special_projects"] = {
                    "available": True,
                    "facility_count": sp.get("facility_count", len(facs)),
                    "unchanged": True,
                }
            elif slim:
                out["special_projects"] = {
                    "available": True,
                    "facility_count": sp.get("facility_count", len(facs)),
                    **({"start_project_supported": sp["start_project_supported"]} if "start_project_supported" in sp else {}),
                    **({"breakthroughs": sp["breakthroughs"]} if isinstance(sp.get("breakthroughs"), dict) else {}),
                    "facilities": [
                        {
                            "id": f.get("id"),
                            "building": f.get("building"),
                            "state_id": f.get("state_id"),
                            "specializations": f.get("specializations"),
                            "has_active_project": f.get("has_active_project"),
                            "assigned_scientist_id": f.get("assigned_scientist_id"),
                            "assigned_scientist_key": f.get("assigned_scientist_key"),
                        }
                        for f in facs if isinstance(f, dict)
                    ],
                    "scientists": [
                        {
                            "id": s.get("id"),
                            "name": s.get("name"),
                            "assigned": s.get("assigned"),
                            "specs": {
                                str(sp_item.get("key") or "").replace("specialization_", ""): sp_item.get("level")
                                for sp_item in (s.get("specializations") or [])
                                if isinstance(sp_item, dict) and (sp_item.get("level") or 0) > 0
                            },
                        }
                        for s in scis
                        if isinstance(s, dict) and (s.get("available") is True or s.get("assigned") is True)
                    ][:8],
                    **({
                        "startable_projects": [
                            {"index": p.get("index"), "key": p.get("key"), "specialization": p.get("specialization"), "breakthrough_cost": p.get("breakthrough_cost")}
                            for p in (sp.get("projects") or [])
                            if isinstance(p, dict) and p.get("can_start") is True
                        ][:8]
                    } if isinstance(sp.get("projects"), list) else {}),
                }
            else:
                out["special_projects"] = {
                    "available": True,
                    "facility_count": sp.get("facility_count", len(facs)),
                    **({"start_project_supported": sp["start_project_supported"]} if "start_project_supported" in sp else {}),
                    **({"breakthroughs": sp["breakthroughs"]} if isinstance(sp.get("breakthroughs"), dict) else {}),
                    "facilities": facs,
                    "scientist_count": sp.get("scientist_count", len(scis)),
                    "scientists": scis,
                    **({"projects": sp["projects"]} if isinstance(sp.get("projects"), list) else {}),
                }
    if include_candidates:
        def sort_key(c):
            di = c.get("decision_info") or {}
            can_start = bool(c.get("native_start_check_passed", True))
            ahead = di.get("calendar_days_ahead")
            ahead_num = ahead if isinstance(ahead, int) else 0
            yr = di.get("template_start_year")
            yr_num = yr if isinstance(yr, int) else 9999
            tier_score = bot_strategy.score_research_tech(c.get("name"))
            return (0 if can_start else 1, ahead_num > 0, -tier_score, ahead_num, yr_num, c.get("id", 0))

        ordered = sorted(filtered_candidates, key=sort_key)
        cap = min(max_candidates, 12) if slim and not force_candidates else max_candidates
        sliced = ordered[:cap]
        out["candidate_cols"] = ["id", "name", "year", "ahead_days", "can_start", "xor"]
        out["candidates"] = [
            [
                c.get("id"),
                c.get("name"),
                (c.get("decision_info") or {}).get("template_start_year"),
                (c.get("decision_info") or {}).get("calendar_days_ahead"),
                bool(c.get("native_start_check_passed", True)),
                [
                    p.get("id")
                    for p in (
                        ((c.get("decision_info") or {}).get("requirements") or {}).get("mutually_exclusive_peers")
                        or (c.get("decision_info") or {}).get("mutually_exclusive_peers")
                        or []
                    )
                    if isinstance(p, dict) and p.get("id")
                ],
            ]
            for c in sliced
        ]
        if idle_slots and out["candidates"]:
            out["start_hint"] = "Pass candidates[][0] integer id as secondary to research.start(parameter=slot, secondary=candidate_id)."
        if loc_map:
            c_loc = {c[1]: _loc_get(loc_map, c[1]) for c in out["candidates"] if c[1] and _loc_get(loc_map, c[1])}
            if c_loc:
                out["loc"] = c_loc
        cand_info = _build_research_candidate_info(sliced, research, snapshot)
        if cand_info:
            out["candidate_info"] = cand_info
        if len(ordered) > len(sliced):
            out["candidates_truncated"] = True
    else:
        out["candidates_unchanged"] = True
    has_ahead = any(
        isinstance(s.get("ahead_days"), (int, float)) and s["ahead_days"] > 0
        for s in slots
    ) or (
        bool(idle_slots)
        and any(
            isinstance((c.get("decision_info") or {}).get("calendar_days_ahead"), (int, float))
            and c["decision_info"]["calendar_days_ahead"] > 0
            for c in filtered_candidates
        )
    )
    if has_ahead:
        out["research_calc_hint"] = (
            "Ahead-of-time tech detected: call hoi4_calculate('research_scheduler') "
            "to compare start-now vs wait efficiency and multi-slot scheduling."
        )
    return out


def _digest_focus(focus, prev_focus, *, force_candidates, slim=False, loc_map=None):
    if not isinstance(focus, dict):
        return None
    if focus.get("available") is False:
        return {"available": False, "reason": focus.get("reason")}
    cur = focus.get("current")
    cur_title = _loc_get(loc_map, cur.get("name")) if isinstance(cur, dict) else None
    out = {
        "current": {
            "focus": cur.get("focus"),
            "name": cur.get("name"),
            **({"title": cur_title} if cur_title else {}),
            "progress_raw": focus.get("progress_raw"),
        } if isinstance(cur, dict) else None,
        "candidate_count": len(focus.get("candidates") or []),
    }
    if focus.get("completed_focuses_available") is True:
        cf = [x for x in (focus.get("completed_focuses") or []) if isinstance(x, str)]
        out["completed_count"] = len(cf)
        if cf:
            out["recent_completed"] = cf[-5:]
    prev_cur = (prev_focus or {}).get("current") if isinstance(prev_focus, dict) else None
    cur_id = cur.get("focus") if isinstance(cur, dict) else None
    prev_id = prev_cur.get("focus") if isinstance(prev_cur, dict) else None
    if force_candidates or cur is None or (not slim and (prev_focus is None or cur_id != prev_id)):
        raw_cands = focus.get("candidates") or []
        if slim and not force_candidates:
            raw_cands = [c for c in raw_cands if isinstance(c, dict) and c.get("selectable_now")][:8]
        out["candidates"] = [
            {
                "focus": c.get("focus"),
                "name": c.get("name"),
                **({"title": _loc_get(loc_map, c.get("name"))} if _loc_get(loc_map, c.get("name")) else {}),
                "selectable_now": c.get("selectable_now"),
            }
            for c in raw_cands
        ]
    else:
        out["candidates_unchanged"] = True
    if cur is None:
        out["focus_calc_hint"] = (
            "No active focus: call hoi4_calculate('focus_scheduler') "
            "for minimum-day prerequisite closure and compounding-first focus ordering."
        )
    return out


def _digest_construction(construction, prev_construction, *, force_details, max_locations, slim=False):
    if not isinstance(construction, dict):
        return None
    if construction.get("available") is False:
        return {"available": False, "reason": construction.get("reason")}
    free_civ = construction.get("available_civilian_factories", 0)
    queue = construction.get("queue") or []
    locs = construction.get("locations") or []
    out = {
        "civ_total": construction.get("civilian_factories"),
        "mil_total": construction.get("military_factories"),
        "civ_free": free_civ,
        "civilian_type": construction.get("civilian_type"),
        "military_type": construction.get("military_type"),
        "queue": (
            [
                {
                    "index": q_item.get("index"),
                    "location": q_item.get("location"),
                    "type": q_item.get("type"),
                    **({"type_name": q_item.get("type_name")} if q_item.get("type_name") else {}),
                    "assigned_factories": q_item.get("assigned_factories"),
                    "progress_raw": q_item.get("progress_raw"),
                }
                for q_item in queue[:6]
                if isinstance(q_item, dict)
            ]
            if slim and not force_details
            else queue
        ),
        "location_count": len(locs),
    }
    if isinstance(free_civ, int) and not isinstance(free_civ, bool) and free_civ > 0:
        out["industrial_calc_hint"] = (
            "Idle civilian factories available: call hoi4_calculate('industrial_planner', "
            "{'target_war_date': 'YYYY-MM-DD'}) to compute the civ-to-mil switch point and best build states."
        )
    if isinstance(construction.get("building_types"), dict) and construction["building_types"]:
        out["building_types"] = construction["building_types"]
        if len(construction["building_types"]) > 2:
            out["building_hint"] = (
                "Pass building_types[name] as secondary to construction.queue(state_id, token) "
                "(supports industrial_complex, arms_factory, dockyard, infrastructure, air_base, "
                "anti_air_building, radar_station, synthetic_refinery, fuel_silo, rocket_site, nuclear_reactor); "
                "cancel queued items via construction.cancel(queue_index, 0)."
            )
    if construction.get("cancel_available") is True:
        out["cancel_available"] = True
    if isinstance(construction.get("province_building_types"), dict) and construction["province_building_types"]:
        out["province_building_types"] = construction["province_building_types"]
    fa = construction.get("factory_allocation")
    if isinstance(fa, dict) and fa.get("available") is True:
        out["factory_allocation"] = {
            "effective_total": fa.get("effective_total"),
            "construction": fa.get("construction"),
            "unallocated": fa.get("unallocated"),
            "consumer_goods": fa.get("consumer_goods"),
            "trade_imports": fa.get("trade_imports"),
            "special_projects": fa.get("special_projects"),
        }
    if slim and not force_details and len(queue) > 6:
        out["queue_total"] = len(queue)
    prev_free = (prev_construction or {}).get("available_civilian_factories")
    prev_qlen = len((prev_construction or {}).get("queue") or [])
    if force_details or prev_construction is None or free_civ > 0 or prev_free != free_civ or prev_qlen != len(queue):
        compact_locs = []
        for loc in locs:
            di = loc.get("decision_info") or {}
            shared = di.get("shared_slots") or {}
            bldgs = {b.get("name"): b.get("level") for b in (di.get("buildings") or []) if b.get("name")}
            compact_locs.append((
                -(shared.get("free") if isinstance(shared.get("free"), int) else -1),
                loc.get("id") or 0,
                [
                    loc.get("id"),
                    clean_text(di.get("state_name")),
                    shared.get("free"),
                    bldgs.get("industrial_complex"),
                    bldgs.get("arms_factory"),
                    bool(loc.get("can_queue_civilian")),
                    bool(loc.get("can_queue_military")),
                ],
            ))
        compact_locs.sort(key=lambda x: (x[0], x[1]))
        loc_cap = min(max_locations, 8) if slim and not force_details else max_locations
        out["location_cols"] = ["id", "name", "free_slots", "civ", "mil", "can_civ", "can_mil"]
        out["locations"] = [row for _, _, row in compact_locs[:loc_cap]]
        if len(compact_locs) > loc_cap:
            out["locations_truncated"] = True
    else:
        out["locations_unchanged"] = True
    return out


def _digest_production(production, prev_production, *, force_details, slim=False, loc_map=None):
    if not isinstance(production, dict):
        return None
    if production.get("available") is False:
        return {"available": False, "reason": production.get("reason")}
    mil_free = production.get("available_military_factories", 0)
    lines_out = []
    for ln in (production.get("lines") or []):
        eff_val = (
            (ln.get("efficiency") or {}).get("ratio_raw")
            if isinstance(ln.get("efficiency"), dict) and ln["efficiency"].get("available")
            else None
        )
        mio_id = ln.get("mio_id")
        mio_key = ln.get("mio_key")
        has_real_mio = bool(mio_key) or (mio_id not in (None, "", "0000000000000000"))
        eq_title = _loc_get(loc_map, ln.get("equipment"))
        line_max = ln.get("max_factories")
        if slim and not force_details:
            row = {
                "line": ln.get("line"),
                "equipment": ln.get("equipment"),
                **({"title": eq_title} if eq_title else {}),
                "req": ln.get("requested_factories"),
                "act": ln.get("active_factories"),
                **({"max": line_max} if isinstance(line_max, int) and line_max != production.get("max_mil_factories_per_line") else {}),
            }
            if eff_val is not None:
                row["eff"] = eff_val
            if has_real_mio:
                row["mio_key"] = mio_key or mio_id
            lines_out.append(row)
        else:
            row = {
                "line": ln.get("line"),
                "equipment": ln.get("equipment"),
                **({"title": eq_title} if eq_title else {}),
                "req": ln.get("requested_factories"),
                "act": ln.get("active_factories"),
                **({"max": line_max} if isinstance(line_max, int) else {}),
                "speed_raw": ln.get("speed_raw"),
                "eff": eff_val,
            }
            if "mio_id" in ln or "mio_key" in ln:
                row["mio_id"] = mio_id
                row["mio_key"] = mio_key
                row["mio_change_allowed"] = ln.get("mio_change_allowed")
            lines_out.append(row)
    out = {
        "mil_total": production.get("military_factories"),
        "mil_free": mil_free,
        **({"max_per_line": production.get("max_mil_factories_per_line")} if isinstance(production.get("max_mil_factories_per_line"), int) else {}),
        "lines": lines_out,
    }
    if production.get("naval_production_supported") is True:
        out["dockyards_total"] = production.get("dockyards_total")
        out["dockyards_free"] = production.get("dockyards_free")
        nlines = production.get("naval_lines") or []
        if nlines:
            out["naval_lines"] = [
                {
                    "line": nl.get("line"),
                    "equipment": nl.get("equipment"),
                    "req": nl.get("requested_dockyards"),
                    "act": nl.get("active_dockyards"),
                    **({"is_refit": True} if nl.get("is_refit") else {}),
                }
                for nl in nlines[:8]
            ]
    if production.get("mios_available") is True:
        all_mios = [m for m in (production.get("mios") or []) if isinstance(m, dict)]
        if slim and not force_details:
            unlocked_mios = [m for m in all_mios if m.get("unlocked") is True]
            out["mios_total"] = len(all_mios)
            if unlocked_mios:
                out["mios"] = [
                    {
                        "id": m.get("id"),
                        "key": m.get("key"),
                        "name": clean_text(m.get("name")),
                        "has_capacity": m.get("has_capacity"),
                    }
                    for m in unlocked_mios[:10]
                ]
        else:
            out["mios_available"] = True
            out["mios"] = [
                {
                    "id": m.get("id"),
                    "mio_id": m.get("mio_id"),
                    "key": m.get("key"),
                    "name": clean_text(m.get("name")),
                    "size": m.get("size"),
                    "assigned_tasks": m.get("assigned_tasks"),
                    "unlocked": m.get("unlocked"),
                    "has_capacity": m.get("has_capacity"),
                }
                for m in all_mios
            ]
    raw_choices = production.get("equipment_choices") or []
    prev_choices_len = len((prev_production or {}).get("equipment_choices") or [])
    show_choices = production.get("equipment_choices_available") and (
        force_details
        or prev_production is None
        or (not slim and isinstance(mil_free, int) and mil_free > 0)
        or (slim and len(raw_choices) != prev_choices_len)
    )
    if show_choices:
        filtered_choices = (
            [c for c in raw_choices if isinstance(c, dict) and c.get("military_line_supported", True) and not c.get("already_producing")][:14]
            if slim and not force_details
            else raw_choices
        )
        out["equipment_choice_cols"] = ["equipment", "name", "mil_supported", "already_producing"]
        out["equipment_choices"] = [
            [
                c.get("equipment"),
                c.get("name"),
                bool(c.get("military_line_supported", True)),
                bool(c.get("already_producing")),
            ]
            for c in filtered_choices
        ]
        if loc_map:
            eq_loc = {c[1]: _loc_get(loc_map, c[1]) for c in out["equipment_choices"] if c[1] and _loc_get(loc_map, c[1])}
            if eq_loc:
                out["loc"] = eq_loc
    elif slim and production.get("equipment_choices_available"):
        out["equipment_choices_unchanged"] = True
    for key in ("resources", "fuel", "trade"):
        sub = production.get(key)
        if isinstance(sub, dict) and sub.get("available") is True:
            if key == "resources":
                entries = sub.get("resources") or sub.get("entries") or []
                deficits = {
                    r.get("resource") or r.get("name"): r.get("balance") if "balance" in r else r.get("deficit")
                    for r in entries
                    if isinstance(r, dict) and isinstance(r.get("balance", r.get("deficit")), (int, float)) and r.get("balance", -1) < 0
                }
                # Also aggregate real native production-line resource shortfalls (scale 100000)
                line_short = {}
                for ln in (production.get("lines") or []):
                    ra = ln.get("resource_allocation") if isinstance(ln, dict) else None
                    if isinstance(ra, dict) and ra.get("available") is True:
                        for re_item in (ra.get("entries") or []):
                            if not isinstance(re_item, dict):
                                continue
                            rname = re_item.get("name")
                            try:
                                sf = int(re_item.get("shortfall_raw") or 0)
                            except (TypeError, ValueError):
                                sf = 0
                            if rname and sf > 0:
                                line_short[rname] = line_short.get(rname, 0) + sf
                for rname, sf_raw in line_short.items():
                    deficits[rname] = -round(sf_raw / 100000.0, 1)
                if deficits:
                    out["resource_deficits"] = deficits
                if not (slim and not force_details):
                    out[key] = sub
            elif key == "fuel":
                ratio_val = sub.get("capacity_ratio_raw") if "capacity_ratio_raw" in sub else sub.get("ratio_raw")
                if ratio_val is not None:
                    out["fuel_pct"] = _scaled_float(ratio_val, 1000, 1)
                net_q15 = sub.get("daily_net_q15_raw")
                if net_q15 is not None:
                    try:
                        out["fuel_net_day"] = round(int(net_q15) / 32768.0, 1)
                    except (TypeError, ValueError):
                        pass
                if not (slim and not force_details):
                    out[key] = sub
            elif key == "trade":
                if slim and not force_details:
                    contracts = sub.get("contracts") or []
                    offers = sub.get("offers") or []
                    trade_slim = {"contract_count": len(contracts)}
                    if contracts:
                        trade_slim["contracts"] = contracts[:8]
                    if out.get("resource_deficits") and offers:
                        deficit_res = set(out["resource_deficits"].keys())
                        offer_fields = ("id", "resource", "seller_tag", "suggested_units", "factory_cost_for_suggestion")
                        ordered_offers = sorted(
                            offers,
                            key=lambda o: (
                                0 if (o.get("resource") in deficit_res) else 1,
                                out["resource_deficits"].get(o.get("resource"), 0.0),
                                int(o.get("factory_cost_for_suggestion") or 99),
                                int(o.get("id") or 0),
                            ),
                        )
                        trade_slim["top_offers"] = [{k: o.get(k) for k in offer_fields if k in o} for o in ordered_offers[:6]]
                    out["trade"] = trade_slim
                else:
                    offer_fields = (
                        "id", "resource", "seller_id", "seller_tag", "country_tag",
                        "suggested_units", "unit_step", "maximum_units", "factory_cost_for_suggestion",
                    )
                    out["trade"] = {
                        "contracts": sub.get("contracts") or [],
                        "offers": [
                            {k: o.get(k) for k in offer_fields if k in o}
                            for o in (sub.get("offers") or [])[:24]
                        ],
                    }
    return out


def _build_military_prov_names(state, shown_unit_rows, battle_rows, loc_entries, limit=20):
    """Map province_id -> 'ProvinceName (StateName)' for shown units and battles."""
    pids = []
    seen = set()
    for row in shown_unit_rows:
        if isinstance(row, (list, tuple)) and len(row) > 1 and isinstance(row[1], int) and row[1] > 0:
            if row[1] not in seen:
                seen.add(row[1])
                pids.append(row[1])
    for b in battle_rows:
        if isinstance(b, dict) and isinstance(b.get("province"), int) and b["province"] > 0:
            if b["province"] not in seen:
                seen.add(b["province"])
                pids.append(b["province"])
    if not pids:
        return {}

    rt_map_provs = {
        p.get("id"): p
        for p in (((state or {}).get("map") or {}).get("provinces") or [])
        if isinstance(p, dict) and isinstance(p.get("id"), int)
    } if isinstance(state, dict) else {}
    battle_ctx = {
        b.get("province"): b
        for b in battle_rows
        if isinstance(b, dict) and isinstance(b.get("province"), int)
    }
    con_state_names = {
        loc.get("id"): clean_text((loc.get("decision_info") or {}).get("state_name"))
        for loc in (((state or {}).get("construction") or {}).get("locations") or [])
        if isinstance(loc, dict) and isinstance(loc.get("id"), int) and (loc.get("decision_info") or {}).get("state_name")
    } if isinstance(state, dict) else {}
    prov_meta = {}
    try:
        meta_root = map_and_tree_intel._resolve_game_root(None)
        prov_meta = (map_and_tree_intel.load_map_metadata(str(meta_root) if meta_root else "") or {}).get("provinces") or {}
    except Exception:
        prov_meta = {}

    prov_names = {}
    for pid in pids:
        p_meta = prov_meta.get(pid) or {}
        rt_p = rt_map_provs.get(pid) or {}
        b_ctx = battle_ctx.get(pid) or {}
        sid = rt_p.get("s") or p_meta.get("state_id")
        vp_name = (
            _loc_get(loc_entries, f"VICTORY_POINTS_{pid}")
            or clean_text(b_ctx.get("province_name"))
            or clean_text(p_meta.get("city"))
        )
        st_name = (
            (_loc_get(loc_entries, f"STATE_{sid}") if sid else None)
            or clean_text(b_ctx.get("state_name"))
            or (con_state_names.get(sid) if sid else None)
            or clean_text(p_meta.get("state_name"))
        )
        if vp_name and st_name and vp_name != st_name:
            label = f"{vp_name} ({st_name})"
        elif vp_name or st_name:
            label = vp_name or st_name
        else:
            continue
        prov_names[pid] = label
        if len(prov_names) >= limit:
            break
    return prov_names


def _build_war_scorecard(state, total_battles, winning_battles, losing_battles, low_org_count, low_supply_count):
    """Build compact wartime status scorecard for military digest."""
    terr = ((state.get("strategic_plan") or {}).get("territory") or {}) if isinstance(state, dict) else {}
    lost_list = terr.get("lost") if isinstance(terr, dict) and isinstance(terr.get("lost"), list) else []
    gained_list = terr.get("gained") if isinstance(terr, dict) and isinstance(terr.get("gained"), list) else []
    scorecard = {
        "battles_total": total_battles,
        "battles_winning": winning_battles,
        "battles_losing": losing_battles,
        "battle_win_ratio": round(winning_battles / total_battles, 2) if total_battles > 0 else None,
        "low_org_divisions": low_org_count,
        "low_supply_divisions": low_supply_count,
        "recent_lost_provinces": len(lost_list),
        "recent_gained_provinces": len(gained_list),
    }
    raw_fuel = ((state.get("production") or {}).get("fuel") or {}) if isinstance(state, dict) else {}
    if isinstance(raw_fuel, dict) and raw_fuel.get("available") is not False:
        try:
            net_q = raw_fuel.get("daily_net_q15_raw")
            if net_q is not None and int(net_q) < 0:
                days_rem = None
                stock_q = raw_fuel.get("stock_q15_raw")
                if stock_q is not None:
                    days_rem = max(0, int(int(stock_q) // (-int(net_q))))
                elif raw_fuel.get("capacity_q15_raw") is not None and (
                    "capacity_ratio_raw" in raw_fuel or "ratio_raw" in raw_fuel
                ):
                    ratio_raw = raw_fuel.get("capacity_ratio_raw") if "capacity_ratio_raw" in raw_fuel else raw_fuel.get("ratio_raw")
                    if ratio_raw is not None:
                        est_stock = float(raw_fuel["capacity_q15_raw"]) * (float(ratio_raw) / 100000.0)
                        days_rem = max(0, int(est_stock // (-int(net_q))))
                if days_rem is not None:
                    scorecard["fuel_days_remaining"] = days_rem
        except (TypeError, ValueError, ZeroDivisionError):
            pass
    return scorecard


def _digest_military(military, *, max_units, slim=False, force_details=False, state=None):
    if not isinstance(military, dict):
        return None
    if military.get("available") is False:
        return {"available": False, "reason": military.get("reason")}
    units = military.get("units") or []
    at_war = bool((military.get("war_context") or {}).get("at_war"))
    training_army_ids = {
        t.get("id")
        for t in ((military.get("armies") or {}).get("targets") or [])
        if isinstance(t, dict) and (t.get("training") or {}).get("enabled") is True and t.get("id")
    }
    in_combat = 0
    moving = 0
    exercising = 0
    low_org_ids = []
    low_supply_ids = []
    compact_units = []
    scale = military.get("readiness_ratio_scale") or 100000
    for u in units:
        uid = u.get("id")
        prov = u.get("province")
        dest = u.get("destination", 0)
        combat_cnt = _unit_combat_count(u)
        if combat_cnt > 0:
            in_combat += 1
        if isinstance(dest, int) and dest > 0:
            moving += 1
        ready = u.get("readiness") or {}
        str_pct = _scaled_float(ready.get("strength_ratio_raw"), scale / 100, 1) if ready.get("available") else None
        org_raw = ready.get("organization_ratio_raw") if ready.get("available") else None
        org_pct = _scaled_float(org_raw, scale / 100, 1) if org_raw is not None else None
        sup_pct = map_and_tree_intel.extract_unit_supply_pct(u)
        if sup_pct is not None and sup_pct < 80.0 and uid:
            low_supply_ids.append(uid)
        ex_obj = u.get("exercise") or {}
        army_id = (ex_obj.get("army") or {}).get("id")
        is_peacetime_exercise = (
            not at_war
            and combat_cnt == 0
            and bool(ex_obj.get("active") or ex_obj.get("enabled") or (army_id and army_id in training_army_ids))
        )
        if is_peacetime_exercise:
            exercising += 1
        elif isinstance(org_raw, int) and org_raw < 30000 and uid:
            low_org_ids.append(uid)
        prio = (
            0
            if combat_cnt > 0
            else (
                1
                if ((org_raw is not None and org_raw < 50000 and not is_peacetime_exercise) or (sup_pct is not None and sup_pct < 75.0))
                else (2 if dest else 3)
            )
        )
        compact_units.append((prio, [uid, prov, dest, str_pct, org_pct, combat_cnt, army_id, sup_pct]))
    compact_units.sort(key=lambda item: (item[0], item[1][0] or ""))
    out = {
        "at_war": at_war,
        "unit_count": len(units),
        "in_combat": in_combat,
        "moving": moving,
        "low_org_count": len(low_org_ids),
    }
    if low_supply_ids:
        out["low_supply_count"] = len(low_supply_ids)
    if exercising > 0:
        out["exercising"] = exercising
    if slim and not force_details:
        noteworthy = [row for prio, row in compact_units if prio < 3]
        slim_cap = min(max_units, 12 if at_war else 6)
        if noteworthy:
            out["unit_cols"] = ["id", "province", "destination", "str_pct", "org_pct", "combat", "army_id", "supply_pct"]
            out["active_units"] = noteworthy[:slim_cap]
            if len(noteworthy) > slim_cap:
                out["active_units_truncated"] = True
                out["units_hint"] = (
                    "Full unit list is paged: call hoi4_inspect_domain(domain='military', filter_id='units:page:0') "
                    "(or page:1, 'units:unassigned', 'units:moving', 'units:no_order', 'units:army:<index>')."
                )
    else:
        out["unit_cols"] = ["id", "province", "destination", "str_pct", "org_pct", "combat", "army_id", "supply_pct"]
        out["units"] = [row for _, row in compact_units[:max_units]]
        if len(compact_units) > max_units:
            out["units_truncated"] = True
            out["units_hint"] = (
                "Full unit list is paged: call hoi4_inspect_domain(domain='military', filter_id='units:page:0') "
                "(or page:1, 'units:unassigned', 'units:moving', 'units:no_order', 'units:army:<index>')."
            )
    cc = military.get("combat_context") or {}
    winning_battles = 0
    losing_battles = 0
    total_battles = 0
    if cc.get("available") and cc.get("battles"):
        battles_rows = []
        for b in cc["battles"]:
            prog_clean = clean_text(b.get("native_progress_text")) or ""
            prog_low = prog_clean.lower()
            if "winning" in prog_low or "获胜" in prog_low or "占优" in prog_low:
                winning_battles += 1
            elif "losing" in prog_low or "失利" in prog_low or "战败" in prog_low:
                losing_battles += 1
            pctx = b.get("province_context") if isinstance(b.get("province_context"), dict) else {}
            b_row = {
                "id": b.get("id"),
                "province": b.get("province"),
                "side": b.get("own_side"),
                "own_count": len(b.get("own_participants") or []),
                "terrain": clean_text(b.get("terrain_name")),
                "progress": prog_clean,
            }
            if pctx.get("state_name"):
                b_row["state_name"] = clean_text(pctx.get("state_name"))
            if pctx.get("province_name") and pctx.get("province_name") != pctx.get("state_name"):
                b_row["province_name"] = clean_text(pctx.get("province_name"))
            battles_rows.append(b_row)
        total_battles = len(battles_rows)
        out["battles"] = battles_rows[:10] if slim and not force_details else battles_rows
    out["_battle_counts"] = (total_battles, winning_battles, losing_battles)
    if at_war:
        out["war_scorecard"] = _build_war_scorecard(
            state, total_battles, winning_battles, losing_battles, len(low_org_ids), len(low_supply_ids),
        )
    shown_unit_rows = (
        out.get("active_units") or [row for _, row in compact_units[:12]]
        if (slim and not force_details)
        else (out.get("units") or [])[:12]
    )
    prov_names = _build_military_prov_names(state, shown_unit_rows, out.get("battles") or [], _loc_entries(state), limit=20)
    if prov_names:
        out["prov_names"] = prov_names
    cancellable = [u.get("id") for u in units if (u.get("cancel") or {}).get("legal") is True and u.get("id")]
    if cancellable and (not slim or force_details or at_war):
        out["cancellable_units"] = cancellable[:12 if slim else 24]
    priority_order = [row[0] for _, row in compact_units if row[0]]
    rank_map = {uid: i for i, uid in enumerate(priority_order)}
    for opt_key, count_key, hint_key, legal_fn in (
        ("movement_options", "redeploy_edges", "redeploy_hints", lambda e: e.get("legal_redeploy") is True),
        ("ordinary_movement_options", "ordinary_edges", "ordinary_hints", lambda e: e.get("legal_move") is True or e.get("legal_attack") is True),
    ):
        edges = military.get(opt_key)
        if isinstance(edges, list):
            if not slim or force_details:
                out[count_key] = len(edges)
            hints = {}
            def _edge_sort_key(e):
                if opt_key == "ordinary_movement_options":
                    return (
                        0 if e.get("legal_attack") is True else 1,
                        0 if e.get("at_war_with_controller") is True else 1,
                        rank_map.get(e["unit"], 999999),
                        e["unit"],
                        e.get("target") or 0,
                    )
                return (rank_map.get(e["unit"], 999999), e["unit"], e.get("target") or 0)

            if not slim or force_details:
                for edge in sorted(
                    (e for e in edges if isinstance(e, dict) and e.get("unit") and legal_fn(e)),
                    key=_edge_sort_key,
                ):
                    uid = edge["unit"]
                    if uid not in hints and len(hints) >= 10:
                        continue
                    bucket = hints.setdefault(uid, [])
                    if len(bucket) < 4:
                        target = edge.get("target")
                        if opt_key == "ordinary_movement_options" and edge.get("legal_attack"):
                            bucket.append({"target": target, "attack": True})
                        else:
                            bucket.append(target)
                if hints:
                    out[hint_key] = hints
            if opt_key == "ordinary_movement_options":
                unit_by_id = {u.get("id"): u for u in units if u.get("id")}
                engaged_targets = {(u.get("destination") or 0) for u in units if (u.get("destination") or 0) > 0}
                attack_hints = []
                seen_hint_units = set()
                war_edges = [
                    e for e in edges
                    if isinstance(e, dict)
                    and e.get("unit")
                    and e.get("legal_attack") is True
                    and e.get("at_war_with_controller") is True
                ]
                def _war_hint_key(e):
                    u = unit_by_id.get(e["unit"]) or {}
                    engaged = bool((u.get("destination") or 0) > 0 or _unit_combat_count(u) > 0 or (u.get("action") or {}).get("label") == "attack")
                    vis = e.get("visible_enemy_divisions")
                    vis_rank = 0 if vis == 0 else (1 if vis is None else (2 + min(20, int(vis))))
                    vp = int(((e.get("public_context") or {}).get("victory_points")) or 0)
                    return (
                        1 if engaged else 0,
                        vis_rank,
                        1 if e.get("target") in engaged_targets else 0,
                        -vp,
                        rank_map.get(e["unit"], 999999),
                        e["unit"],
                        e.get("target") or 0,
                    )
                hint_limit = 8 if slim and not force_details else 16
                for edge in sorted(war_edges, key=_war_hint_key):
                    if edge["unit"] in seen_hint_units and len(attack_hints) >= 8:
                        continue
                    seen_hint_units.add(edge["unit"])
                    hint = {
                        "unit": edge["unit"],
                        "from": edge.get("from"),
                        "target": edge.get("target"),
                        "controller": edge.get("controller"),
                    }
                    if edge.get("visible_enemy_divisions") is not None:
                        hint["visible_enemy_divisions"] = int(edge["visible_enemy_divisions"])
                    pub = edge.get("public_context")
                    if isinstance(pub, dict):
                        if pub.get("state_name"):
                            hint["state_name"] = clean_text(pub.get("state_name"))
                        if pub.get("victory_points") is not None:
                            hint["vp"] = pub.get("victory_points")
                    attack_hints.append(hint)
                    if len(attack_hints) >= hint_limit:
                        break
                if attack_hints:
                    out["attack_hints"] = attack_hints
                # Pure zero-fog-of-war walk-in & breakthrough radar:
                # Native HOI4 uses legal_attack=True (NOT legal_move) for ALL enemy-controlled provinces (even empty!).
                # Prioritize confirmed-empty adjacent enemy tiles (visible_enemy_divisions==0) and uncontested enemy VPs.
                active_battle_provs = {
                    int(b["province"]) for b in (military.get("battles") or [])
                    if isinstance(b, dict) and b.get("province")
                }
                walkin_by_tgt = {}
                for edge in edges:
                    if not isinstance(edge, dict) or not edge.get("unit") or edge.get("at_war_with_controller") is not True:
                        continue
                    can_move = edge.get("legal_move") is True
                    can_attack = edge.get("legal_attack") is True
                    if not can_move and not can_attack:
                        continue
                    u = unit_by_id.get(edge["unit"]) or {}
                    if (u.get("destination") or 0) > 0 or _unit_combat_count(u) > 0:
                        continue
                    tgt = edge.get("target")
                    if not tgt or int(tgt) in active_battle_provs:
                        continue
                    vis_divs = edge.get("visible_enemy_divisions")
                    if isinstance(vis_divs, int) and vis_divs > 0:
                        # Visibly defended by enemy division(s): not an uncontested walk-in.
                        continue
                    empty_confirmed = (vis_divs == 0) or can_move
                    pub = edge.get("public_context") if isinstance(edge.get("public_context"), dict) else {}
                    row = walkin_by_tgt.setdefault(tgt, {
                        "target": tgt,
                        "controller": edge.get("controller"),
                        "state_name": clean_text(pub.get("state_name")) if pub.get("state_name") else None,
                        "vp": int(pub.get("victory_points") or 0),
                        "op": "military.move" if can_move else "military.attack",
                        **({"legal_move": True} if can_move else {"legal_attack": True}),
                        **({"visible_enemy_divisions": int(vis_divs)} if isinstance(vis_divs, int) else {}),
                        **({"empty_confirmed": True} if empty_confirmed else {}),
                        "units": [],
                        "from_provinces": [],
                    })
                    if empty_confirmed:
                        row["empty_confirmed"] = True
                    if isinstance(vis_divs, int):
                        row["visible_enemy_divisions"] = min(row.get("visible_enemy_divisions", vis_divs), int(vis_divs))
                    if edge["unit"] not in row["units"] and len(row["units"]) < 6:
                        row["units"].append(edge["unit"])
                    if edge.get("from") and edge["from"] not in row["from_provinces"]:
                        row["from_provinces"].append(edge["from"])
                if walkin_by_tgt:
                    ranked_wi = sorted(
                        walkin_by_tgt.values(),
                        key=lambda r: (
                            0 if r.get("empty_confirmed") else 1,
                            -r["vp"],
                            -len(r["from_provinces"]),
                            -len(r["units"]),
                            r["target"],
                        ),
                    )[:6]
                    out["walkin_vp_opportunities"] = [
                        {k: v for k, v in r.items() if v is not None}
                        for r in ranked_wi
                    ]
    if "command_power" in military:
        out["command_power"] = military.get("command_power")
    if "unassigned_unit_count" in military:
        out["unassigned_unit_count"] = military.get("unassigned_unit_count")

    cmd_ref_map = _commander_ref_map(military)
    loc_entries = _loc_entries(state)
    raw_cmdrs = _digest_military_sub("commanders", military["commanders"], ref_map=cmd_ref_map, loc_entries=loc_entries)["targets"] if isinstance(military.get("commanders"), dict) and military["commanders"].get("available") is True else []
    cap_by_id = {c["id"]: c.get("max_divisions") for c in raw_cmdrs if c.get("id") and c.get("max_divisions")}

    front_state = state if isinstance(state, dict) else {"military": military}
    front_intel = map_and_tree_intel.analyze_frontlines(front_state)
    if isinstance(military.get("armies"), dict) and military["armies"].get("available") is True:
        armies_out = _digest_military_sub("armies", military["armies"])
        if slim and not force_details:
            armies_out.pop("supported_actions", None)
        per_army_front = front_intel.get("per_army") or {}
        for a in armies_out.get("targets") or []:
            if cap_by_id:
                cap = int(cap_by_id.get(a.get("leader")) or 24)
                a["max_divisions"] = cap
                a["overloaded"] = (a.get("members") or 0) > cap
            a["free_slots"] = max(0, int(a.get("max_divisions") or 24) - int(a.get("members") or 0))
            f_stat = per_army_front.get(a.get("index"))
            if slim and not force_details:
                # Slim army plans to compact summaries (drop huge raw province arrays)
                raw_plans = a.get("plans") or []
                a["plans"] = [
                    {
                        "id": p.get("id"),
                        "type": p.get("type"),
                        "aux": p.get("aux"),
                        **({"fallback": True} if p.get("fallback") else {}),
                        "enabled": p.get("enabled"),
                        "units": p.get("units"),
                        "prov_count": len(p.get("provinces") or []),
                    }
                    for p in raw_plans[:6]
                    if isinstance(p, dict)
                ]
                if f_stat:
                    unm = f_stat.get("unmanned_provinces") or []
                    a["frontline_status"] = {
                        "has_frontline": f_stat.get("has_frontline"),
                        "front_provinces": f_stat.get("front_provinces"),
                        "manned": f_stat.get("manned"),
                        "unmanned_count": len(unm),
                        **({"unmanned_sample": unm[:4]} if unm else {}),
                        **({"states": (f_stat.get("states") or [])[:4]} if f_stat.get("states") else {}),
                    }
            elif f_stat:
                a["frontline_status"] = f_stat
                if f_stat.get("occupied_states"):
                    a["occupied_states"] = f_stat["occupied_states"]
        out["armies"] = armies_out
        if front_intel.get("unguarded_enemy_front"):
            out["unguarded_enemy_front"] = front_intel["unguarded_enemy_front"]
        if front_intel.get("wartime_front_sectors"):
            out["wartime_front_sectors"] = front_intel["wartime_front_sectors"]
        if front_intel.get("gap_alert"):
            out["frontline_gaps"] = front_intel["gap_alert"]
    if front_intel.get("supply_overload_alert"):
        out["supply_overload"] = front_intel["supply_overload_alert"]
    if front_intel.get("supply_refill_alert"):
        out["supply_refill"] = _normalize_supply_refill_alert(front_intel["supply_refill_alert"])

    if isinstance(military.get("army_groups"), dict) and military["army_groups"].get("available") is True:
        out["army_groups"] = _digest_military_sub("army_groups", military["army_groups"])
        fm_caps = {c["id"]: c.get("max_armies") for c in raw_cmdrs if c.get("id")}
        for g in out["army_groups"].get("targets") or []:
            cap = fm_caps.get(g.get("leader_ref"))
            cnt = g.get("army_count") if g.get("army_count") is not None else len(g.get("army_indices") or [])
            g["max_armies"] = int(cap) if isinstance(cap, int) and cap > 0 else None
            if g["max_armies"] is not None:
                g["over_cap"] = int(cnt or 0) > g["max_armies"]

    if slim and not force_details:
        armies_list = (out.get("armies") or {}).get("targets") or []
        groups_list = (out.get("army_groups") or {}).get("targets") or []
        needs_leader = (
            any(not a.get("leader") or a.get("leader") == "0000000000000000" or a.get("overloaded") for a in armies_list)
            or any(not g.get("leader_ref") or g.get("leader_ref") == "0000000000000000" for g in groups_list)
        )
        cmd_meta = military.get("commanders") if isinstance(military.get("commanders"), dict) else {}
        if raw_cmdrs or needs_leader:
            if needs_leader:
                idle_cmdrs = [
                    {
                        "index": c.get("index"),
                        "id": c.get("id"),
                        "name": c.get("name"),
                        "rank_code": c.get("rank_code"),
                        "max_divisions": c.get("max_divisions"),
                        "can_promote": c.get("can_promote"),
                        **({k: c[k] for k in ("cooldown_status", "in_cooldown", "cooldown_remaining_hours", "is_sick", "is_wounded", "traits", "timed_traits", "attributes") if c.get(k)}),
                    }
                    for c in raw_cmdrs
                    if c.get("free", not c.get("assigned_army_ref") or c.get("assigned_army_ref") == "0000000000000000")
                ]
                cmd_slim = {"total": len(raw_cmdrs), "unassigned_top": idle_cmdrs[:8]}
                if "can_recruit_general" in cmd_meta:
                    cmd_slim["can_recruit_general"] = cmd_meta.get("can_recruit_general")
                    cmd_slim["recruit_general_cp_cost"] = cmd_meta.get("recruit_general_cp_cost")
                out["commanders"] = cmd_slim
            else:
                out["commanders_total"] = len(raw_cmdrs)
            cmd_warns = [
                {
                    "index": c.get("index"),
                    "name": c.get("name"),
                    **({k: c[k] for k in ("assigned_to", "cooldown_status", "cooldown_remaining_hours", "is_sick", "is_wounded", "timed_traits") if c.get(k)}),
                }
                for c in raw_cmdrs
                if c.get("in_cooldown") or c.get("is_sick") or c.get("is_wounded")
            ]
            if cmd_warns:
                out["commander_warnings"] = cmd_warns[:8]
        tr_raw = military.get("training")
        if isinstance(tr_raw, dict) and tr_raw.get("available") is True:
            raw_q = [g for g in (tr_raw.get("queue") or []) if isinstance(g, dict)]
            queued_divs = sum(len(g.get("lines") or []) for g in raw_q)
            deploy_ready = _collect_deploy_ready_lines(tr_raw, limit=8)
            tr_slim = {
                "free_manpower": tr_raw.get("free_manpower"),
                "queued_manpower": tr_raw.get("queued_manpower"),
                "queue_count": len(raw_q),
                "queued_divisions": queued_divs,
                "army_xp": _scaled_float(tr_raw.get("army_xp_raw"), tr_raw.get("army_xp_scale") or 100000, 1)
                if tr_raw.get("army_xp_raw") is not None else None,
                "templates": [
                    {"index": t.get("index"), "name": clean_text(t.get("name")), "can_train": bool(t.get("native_queue_condition"))}
                    for t in (tr_raw.get("templates") or [])[:12]
                ],
            }
            if deploy_ready:
                tr_slim["deploy_ready"] = deploy_ready
            if raw_q:
                tmpl_name_by_id = {
                    t.get("id"): clean_text(t.get("name"))
                    for t in (tr_raw.get("templates") or [])
                    if isinstance(t, dict) and t.get("id")
                }
                tr_slim["queue_groups"] = [
                    {
                        "group": g.get("index"),
                        "template": tmpl_name_by_id.get(g.get("template_id")) or (g.get("template_index") if "template_index" in g else g.get("template")),
                        "parallel": len(g.get("lines") or []),
                        "lines": len(g.get("lines") or []),
                        **({"series": g.get("series")} if g.get("series") is not None else {}),
                    }
                    for g in raw_q[:6]
                ]
            out["training"] = tr_slim
        for sub, count_field, list_key in (("air", "air_wings", "wings"), ("navy", "navy_fleets", "fleets"), ("supply_nodes", "supply_nodes_count", "nodes")):
            sv = military.get(sub)
            if isinstance(sv, dict) and sv.get("available") is True:
                out[count_field] = len(sv.get(list_key) or [])
    else:
        for sub in ("commanders", "training", "air", "navy", "supply_nodes"):
            sv = military.get(sub)
            if isinstance(sv, dict) and sv.get("available") is True:
                out[sub] = _digest_military_sub(sub, sv, ref_map=cmd_ref_map, loc_entries=loc_entries) if sub == "commanders" else _digest_military_sub(sub, sv)
    return out


def _is_training_line_deployable(ln):
    if not isinstance(ln, dict):
        return False
    if not ln.get("native_deploy_allowed"):
        return False
    if ln.get("deploy_check_available") is False or ln.get("can_deploy") is False:
        return False
    ready_cnt = ln.get("ready_count")
    if isinstance(ready_cnt, (int, float)) and not isinstance(ready_cnt, bool) and ready_cnt <= 0:
        return False
    return True


def _collect_deploy_ready_lines(tr_raw, limit=8):
    if not isinstance(tr_raw, dict):
        return []
    ready_cnt = tr_raw.get("ready_count")
    if isinstance(ready_cnt, (int, float)) and not isinstance(ready_cnt, bool) and ready_cnt <= 0:
        return []
    raw_q = [g for g in (tr_raw.get("queue") or []) if isinstance(g, dict)]
    out = [
        {"group": g.get("index"), "line": ln.get("index")}
        for g in raw_q
        for ln in (g.get("lines") or [])
        if _is_training_line_deployable(ln)
    ]
    return out[:limit]


def _normalize_supply_refill_alert(alert):
    if not isinstance(alert, dict):
        return alert
    hint = alert.get("hint")
    if not isinstance(hint, str) or "plan_assign(" not in hint:
        return alert
    fixed = re.sub(
        r"plan_assign\(\s*army_index\s*,[^)]*\)",
        "plan_assign(0, <order_id>, unit=<unit_id>)",
        hint,
    )
    if fixed == hint:
        return alert
    out = dict(alert)
    out["hint"] = fixed
    return out


def _commander_ref_map(military):
    ref_map = {}
    if not isinstance(military, dict):
        return ref_map
    for a in ((military.get("armies") or {}).get("targets") or []):
        if isinstance(a, dict) and a.get("id"):
            ref_map[a["id"]] = f"army #{a.get('index')}"
    for g in ((military.get("army_groups") or {}).get("targets") or []):
        if isinstance(g, dict) and g.get("id"):
            ref_map[g["id"]] = f"army_group #{g.get('index')}"
    return ref_map


def _commander_status_fields(ldr, *, ref_map=None, loc_entries=None, target_army_id=None):
    ref = ldr.get("assigned_army_ref") or ""
    is_zero = not ref or ref == "0000000000000000"
    assigned_to = None if is_zero else (ref_map.get(ref) if isinstance(ref_map, dict) and ref in ref_map else ref)
    already_assigned = bool((not is_zero) and (target_army_id is None or ref != target_army_id))
    traits_raw = [str(t) for t in (ldr.get("traits") or []) if t]
    traits_out = []
    for t in traits_raw:
        loc = _loc_get(loc_entries, t) if loc_entries else None
        traits_out.append(f"{loc} ({t})" if loc and loc != t else t)
    timed_out = []
    for tt in (ldr.get("timed_traits") or []):
        if not isinstance(tt, dict) or not tt.get("key"):
            continue
        tk = str(tt["key"])
        loc = _loc_get(loc_entries, tk) if loc_entries else None
        timed_out.append({
            "key": tk,
            **({"name": loc} if loc and loc != tk else {}),
            "days_remaining": tt.get("days_remaining"),
        })
    fields = {
        "free": is_zero,
        "assigned_to": assigned_to,
        "already_assigned": already_assigned,
        "cooldown_status": ldr.get("cooldown_status") or "no_cooldown",
        "in_cooldown": bool(ldr.get("in_cooldown")),
        "cooldown_remaining_hours": int(ldr.get("cooldown_remaining_hours") or 0),
        "is_sick": bool(ldr.get("sick") if "sick" in ldr else ldr.get("is_sick")),
        "is_wounded": bool(ldr.get("wounded") if "wounded" in ldr else ldr.get("is_wounded")),
    }
    if fields["cooldown_remaining_hours"] > 0:
        fields["cooldown_remaining_days"] = round(fields["cooldown_remaining_hours"] / 24.0, 1)
    if traits_out:
        fields["traits"] = traits_out
    if timed_out:
        fields["timed_traits"] = timed_out
    return fields


def _digest_military_sub(name, sv, *, ref_map=None, loc_entries=None):
    if name == "armies":
        return {
            "supported_actions": sv.get("supported_actions") or [],
            "targets": [
                {
                    "index": t.get("index"),
                    "id": t.get("id"),
                    "members": len(t.get("members") or []),
                    "leader": t.get("leader_ref") if "leader_ref" in t else t.get("leader"),
                    "parent_army_group_index": t.get("parent_army_group_index", 0),
                    "all_flat": (t.get("training") or {}).get("all_members_owned_flat"),
                    "eligible": t.get("eligible"),
                    "can_receive": t.get("can_receive_unit"),
                    "training": (t.get("training") or {}).get("enabled"),
                    "can_train_start": (t.get("training") or {}).get("can_request_start"),
                    "can_train_stop": (t.get("training") or {}).get("can_request_stop"),
                    "frontline_ready": bool((t.get("frontline_roots") or {}).get("orders")),
                    "roots": [o.get("id") for o in (t.get("frontline_roots") or {}).get("orders", [])],
                    "plans": [
                        {
                            "id": o.get("id"),
                            "type": o.get("native_type"),
                            "aux": o.get("auxiliary"),
                            "fallback": bool(o.get("fallback")),
                            "enabled": o.get("execution_enabled"),
                            "units": len(o.get("assigned_units") or []),
                            "provinces": o.get("provinces"),
                            **({"target_states": o.get("target_states")} if "target_states" in o else {}),
                            **({"settings_mask": o.get("settings_mask")} if "settings_mask" in o else {}),
                        }
                        for o in (t.get("battle_plan_tree") or {}).get("orders", [])
                    ],
                }
                for t in (sv.get("targets") or [])
            ],
        }
    if name == "training":
        compact_templates = []
        for t in (sv.get("templates") or []):
            entry = {
                "index": t.get("index"),
                "name": clean_text(t.get("name")),
                "manpower": t.get("required_manpower"),
                "can_train": bool(t.get("native_queue_condition")),
            }
            reqs = {}
            for r in (t.get("equipment_requirements") or []):
                if isinstance(r, dict) and r.get("equipment"):
                    qty = _scaled_float(r.get("amount_raw"), 100000, 1)
                    if qty is not None:
                        reqs[r["equipment"]] = int(qty) if float(qty).is_integer() else qty
            if reqs:
                entry["eq"] = reqs
            comp = t.get("composition") if isinstance(t.get("composition"), dict) else {}
            if comp.get("available") is True:
                reg_counts = {}
                for c in (comp.get("regiments") or {}).get("cells") or []:
                    k = c.get("key")
                    if k:
                        reg_counts[k] = reg_counts.get(k, 0) + 1
                sup_keys = [
                    c.get("key") for c in ((comp.get("support") or {}).get("cells") or []) if c.get("key")
                ]
                entry["regiments"] = reg_counts
                entry["support"] = sup_keys
            if isinstance(t.get("combat_stats"), dict):
                from template_calculator import _decode_stats as _tc_decode_stats
                cstats = _tc_decode_stats(t.get("combat_stats"))
                if cstats:
                    entry["combat_stats"] = cstats
            compact_templates.append(entry)
        res = {
            "free_manpower": sv.get("free_manpower"),
            "queued_manpower": sv.get("queued_manpower"),
            "templates": compact_templates,
            "queue": sv.get("queue") or [],
        }
        sub_deploy_ready = _collect_deploy_ready_lines(sv, limit=8)
        if sub_deploy_ready:
            res["deploy_ready"] = sub_deploy_ready
        if sv.get("template_edit_available") is not None:
            res["template_edit_available"] = bool(sv.get("template_edit_available"))
        if sv.get("army_xp_raw") is not None:
            res["army_xp"] = _scaled_float(sv.get("army_xp_raw"), sv.get("army_xp_scale") or 100000, 1)
        if sv.get("sub_unit_catalog"):
            from template_calculator import _decode_stats as _tc_decode_stats
            res["sub_unit_catalog"] = [
                {
                    "id": s.get("id"),
                    "key": s.get("key"),
                    "sup": bool(s.get("is_support")),
                    "cat": s.get("category"),
                    "eq": [
                        e.get("equipment") for e in (s.get("equipment") or [])
                        if isinstance(e, dict) and e.get("equipment")
                    ],
                    **({"runtime_stats": rs} if (rs := _tc_decode_stats(s.get("runtime_stats"))) else {}),
                }
                for s in sv.get("sub_unit_catalog") or []
                if isinstance(s, dict) and s.get("can_design") and s.get("unlocked") and s.get("can_train")
            ]
        return res
    if name == "air":
        wings = []
        for w in (sv.get("wings") or []):
            entry = {
                "id": w.get("id"),
                "base_state": w.get("base_state"),
                "aircraft": w.get("aircraft_count"),
                "region": w.get("assigned_region") if "assigned_region" in w else w.get("region"),
                "training": w.get("training"),
                "can_train_start": w.get("can_start_training"),
                "can_train_stop": w.get("can_stop_training"),
                "air_superiority": w.get("air_superiority"),
                "interception": w.get("interception"),
            }
            if w.get("name"):
                entry["name"] = clean_text(w.get("name"))
            wings.append(entry)
        air_out = {
            "supported_actions": sv.get("supported_actions") or [],
            "wings": wings,
        }
        if isinstance(sv.get("airbases"), list):
            over = [b for b in sv["airbases"] if isinstance(b, dict) and b.get("overcrowded") is True]
            air_out["airbase_count"] = len(sv["airbases"])
            if over:
                air_out["overcrowded_airbases"] = over[:8]
        return air_out
    if name == "navy":
        return {
            "supported_actions": sv.get("supported_actions") or [],
            "fleets": [
                {
                    "id": f.get("id"),
                    "name": clean_text(f.get("name")),
                    "regions": f.get("regions") or [],
                    "task_forces": [
                        {
                            "id": t.get("id"),
                            "mission": t.get("mission_type") if "mission_type" in t else t.get("mission"),
                            "province": t.get("province"),
                            "destination": t.get("destination"),
                            "ships": len(t.get("ships") or []),
                            "can_hold": t.get("can_request_hold"),
                            "can_patrol": t.get("can_request_patrol"),
                            "can_home": t.get("can_return_home"),
                            **({"eng": t.get("engagement_rule"), "rep": t.get("repair_priority"), "split": t.get("auto_split_off")} if "engagement_rule" in t else {}),
                        }
                        for t in (f.get("task_forces") or [])
                    ],
                }
                for f in (sv.get("fleets") or [])
            ],
        }
    if name == "army_groups":
        return {
            "targets": [
                {
                    "index": g.get("index"),
                    "id": g.get("id"),
                    "name": clean_text(g.get("name")),
                    "leader_ref": g.get("leader_ref"),
                    "army_count": g.get("army_count"),
                    "army_indices": g.get("army_indices") or [],
                }
                for g in (sv.get("targets") or [])
                if isinstance(g, dict)
            ]
        }
    if name == "commanders":
        res_cmd = {
            "targets": [
                {
                    "index": c.get("index"),
                    "id": (c.get("leader") or {}).get("id"),
                    "name": clean_text((c.get("leader") or {}).get("name")),
                    "rank": (c.get("leader") or {}).get("rank"),
                    "rank_code": (c.get("leader") or {}).get("rank_code"),
                    "max_divisions": (c.get("leader") or {}).get("max_divisions"),
                    "max_armies": (c.get("leader") or {}).get("max_armies"),
                    "can_promote": (c.get("leader") or {}).get("can_promote"),
                    "assigned_army_ref": (c.get("leader") or {}).get("assigned_army_ref"),
                    **({"trait_slots": c.get("available_trait_slots") or (c.get("leader") or {}).get("available_trait_slots")} if (c.get("available_trait_slots") or (c.get("leader") or {}).get("available_trait_slots")) else {}),
                    **({"trait_cp_cost": c.get("trait_cp_cost") or (c.get("leader") or {}).get("trait_cp_cost")} if (c.get("available_trait_slots") or (c.get("leader") or {}).get("available_trait_slots")) and (c.get("trait_cp_cost") or (c.get("leader") or {}).get("trait_cp_cost")) is not None else {}),
                    **({"learnable_traits": [[t.get("index"), t.get("key")] for t in (c.get("learnable_traits") or (c.get("leader") or {}).get("learnable_traits") or []) if isinstance(t, dict) and t.get("affordable") is not False][:6]} if (c.get("available_trait_slots") or (c.get("leader") or {}).get("available_trait_slots")) and (c.get("learnable_traits") or (c.get("leader") or {}).get("learnable_traits")) else {}),
                    **({"abilities": [a.get("key") for a in (c.get("abilities") or (c.get("leader") or {}).get("abilities") or []) if isinstance(a, dict) and a.get("can_activate")]} if any(isinstance(a, dict) and a.get("can_activate") for a in (c.get("abilities") or (c.get("leader") or {}).get("abilities") or [])) else {}),
                    "attributes": [
                        a.get("value") for a in ((c.get("leader") or {}).get("attributes") or [])
                        if isinstance(a, dict)
                    ],
                    **_commander_status_fields(c.get("leader") or {}, ref_map=ref_map, loc_entries=loc_entries),
                }
                for c in (sv.get("targets") or [])
                if isinstance(c, dict) and isinstance(c.get("leader"), dict)
            ]
        }
        for k in ("can_recruit_general", "recruit_general_cp_cost", "can_recruit_admiral", "recruit_admiral_cp_cost"):
            if k in sv:
                res_cmd[k] = sv.get(k)
        return res_cmd
    if name == "supply_nodes":
        return {
            "nodes": [
                {
                    "province": n.get("province"),
                    "motor": n.get("motorization_level"),
                    "can_set": n.get("can_set_motorization"),
                }
                for n in (sv.get("nodes") or [])
            ]
        }
    return sv


def _digest_inventory(inventory, *, slim=False):
    if not isinstance(inventory, dict):
        return None
    if inventory.get("available") is False:
        return {"available": False, "reason": inventory.get("reason")}
    nonzero = [[e.get("equipment"), e.get("quantity")] for e in (inventory.get("entries") or []) if e.get("quantity")]
    total = inventory.get("total_entries", len(inventory.get("entries") or []))
    out = {"total_entries": total, "nonzero_cols": ["equipment", "quantity"], "nonzero": nonzero[:10] if slim and len(nonzero) > 10 else nonzero}
    if slim and len(nonzero) > 10:
        out["nonzero_total"] = len(nonzero)
    sh = inventory.get("shortages")
    if isinstance(sh, dict) and sh.get("available") is True:
        scale = float(sh.get("fixed_scale") or 100000)
        deficits = []
        balances = []
        for row in (sh.get("entries") or []):
            if not isinstance(row, dict) or not row.get("archetype"):
                continue
            try:
                stock = int(row.get("stockpile_raw") or 0) / scale
                need = int(row.get("need_raw") or 0) / scale
                bal = int(row.get("balance_raw") or 0) / scale
                def_v = int(row.get("deficit_raw") or 0) / scale
                dprod = int(row.get("daily_production_raw") or 0) / scale
                dbal = int(row.get("daily_balance_raw") or 0) / scale
            except (TypeError, ValueError):
                continue
            item = {
                "archetype": row["archetype"],
                "balance": round(bal, 1),
                "stockpile": round(stock, 1),
                "need": round(need, 1),
                "daily_prod": round(dprod, 2),
                "daily_bal": round(dbal, 2),
            }
            if def_v > 0:
                item["deficit"] = round(def_v, 1)
                if dbal > 0.01:
                    item["days_to_fill"] = int(round(def_v / dbal))
                deficits.append(item)
            balances.append(item)
        deficits.sort(key=lambda x: -x["deficit"])
        out["shortages_available"] = True
        if deficits:
            out["deficits"] = deficits[:12] if slim else deficits
        if not slim:
            out["archetype_balances"] = balances
    return out


def _summarize_advisor_effects(trait_effects, limit=2):
    """Extract up to `limit` concise effect strings from flat or nested trait_effects."""
    out = []
    if not isinstance(trait_effects, list):
        return out

    def _fmt_entry(item):
        if not isinstance(item, dict):
            return None
        k = clean_text(str(item.get("key") or item.get("localization_key") or item.get("name") or "")).strip()
        if not k:
            return None
        val = item.get("value_decimal") if item.get("value_decimal") is not None else item.get("value")
        if val is None or val == "":
            return k
        try:
            fval = float(val)
            sign = "+" if fval > 0 else ""
            return f"{k}: {sign}{fval:g}"
        except (TypeError, ValueError):
            v_str = clean_text(str(val)).strip()
            return f"{k}: {v_str}" if v_str else k

    for te in trait_effects:
        if isinstance(te, str):
            s = clean_text(te).strip()
            if s:
                out.append(s)
        elif isinstance(te, dict):
            vals = te.get("values")
            if isinstance(vals, list):
                for v in vals:
                    s = _fmt_entry(v)
                    if s:
                        out.append(s)
                        if len(out) >= limit:
                            return out
            else:
                s = _fmt_entry(te)
                if s:
                    out.append(s)
        if len(out) >= limit:
            break
    return out[:limit]


def _digest_politics(politics, prev_politics, *, force_details, slim=False, snapshot=None, loc_map=None):
    if not isinstance(politics, dict):
        return None
    if politics.get("available") is False:
        return {"available": False, "reason": politics.get("reason")}
    scale = politics.get("fixed_scale") or 100000
    laws = politics.get("laws") or []
    installed_laws = [
        {"id": l.get("id"), "name": l.get("name"), **({"title": _loc_get(loc_map, l.get("name"))} if _loc_get(loc_map, l.get("name")) else {}), "group": l.get("group")}
        for l in laws if l.get("installed")
    ]
    changeable_laws = [
        {
            "id": l.get("id"),
            "name": l.get("name"),
            **({"title": _loc_get(loc_map, l.get("name"))} if _loc_get(loc_map, l.get("name")) else {}),
            "group": l.get("group"),
            "pp_cost": _scaled_float(l.get("cost_raw"), scale, 1),
            **({"cost_raw": l.get("cost_raw")} if (not slim or force_details) else {}),
        }
        for l in laws if l.get("can_select") and not l.get("installed")
    ]
    if slim and not force_details:
        changeable_laws = changeable_laws[:8]
    out = {
        "pp": _scaled_float(politics.get("political_power_raw"), scale, 2),
        "stability_pct": _scaled_float(politics.get("stability_raw"), scale / 100, 1),
        "war_support_pct": _scaled_float(politics.get("war_support_raw"), scale / 100, 1),
        "installed_laws": installed_laws,
        "changeable_laws": changeable_laws,
    }
    if len(changeable_laws) < 3:
        upcoming_laws = [
            {
                "id": l.get("id"),
                "name": l.get("name"),
                **({"title": _loc_get(loc_map, l.get("name"))} if _loc_get(loc_map, l.get("name")) else {}),
                "group": l.get("group"),
                "pp_cost": _scaled_float(l.get("cost_raw"), scale, 1),
                "affordable": False,
            }
            for l in laws
            if isinstance(l, dict)
            and not l.get("installed")
            and not l.get("can_select")
            and l.get("allowed") is not False
            and l.get("available") is not False
        ][:6]
        if upcoming_laws:
            out["upcoming_laws"] = upcoming_laws
    adv = politics.get("advisors") or {}
    if adv.get("available"):
        if slim and not force_details:
            adv_installed = []
            adv_selectable = []
            adv_upcoming_elig = []
            adv_upcoming_other = []
            for c in (adv.get("candidates") or []):
                is_inst = bool(c.get("installed"))
                is_app = bool(c.get("can_appoint"))
                is_elig_nf = bool(c.get("eligible_except_funds"))
                if not (is_inst or is_app or is_elig_nf) and (c.get("allowed") is False or c.get("available") is False):
                    continue
                traits_clean = [
                    clean_text(str(t)).strip()
                    for t in (c.get("traits") or [])
                    if t is not None and clean_text(str(t)).strip()
                ][:2]
                effects_clean = _summarize_advisor_effects(c.get("trait_effects"), limit=2)
                row = {
                    "id": c.get("id"),
                    "name": clean_text(c.get("name")),
                    "category": c.get("category") or c.get("slot"),
                    **({"traits": traits_clean} if traits_clean else {}),
                    **({"effects": effects_clean} if effects_clean else {}),
                    "pp_cost": _scaled_float(c.get("political_power_cost_raw"), scale, 1),
                    "cp_cost": _scaled_float(c.get("command_power_cost_raw"), scale, 1),
                    "installed": c.get("installed"),
                    "can_appoint": c.get("can_appoint"),
                }
                if is_inst:
                    adv_installed.append(row)
                elif is_app:
                    if len(adv_selectable) < 5:
                        adv_selectable.append(row)
                else:
                    row["affordable"] = False
                    if is_elig_nf:
                        row["eligible_except_funds"] = True
                        adv_upcoming_elig.append(row)
                    else:
                        adv_upcoming_other.append(row)
            adv_upcoming_elig.sort(key=lambda r: 0 if r.get("category") == "political_advisor" else 1)
            adv_upcoming_other.sort(key=lambda r: 0 if r.get("category") == "political_advisor" else 1)
            adv_upcoming = (adv_upcoming_elig + adv_upcoming_other)[:3]
            if prev_politics is not None:
                out["advisors_summary"] = {
                    "installed": len(adv_installed),
                    "can_appoint": len(adv_selectable),
                    "top_appointable": [{"id": r["id"], "name": r["name"], "category": r["category"], "pp_cost": r["pp_cost"]} for r in adv_selectable[:4]],
                }
            elif adv_upcoming_elig or len(adv_selectable) < 3:
                out["advisors"] = adv_installed + adv_selectable + adv_upcoming
            else:
                out["advisors"] = adv_installed + adv_selectable
        else:
            adv_rows = []
            for c in (adv.get("candidates") or []):
                is_inst = bool(c.get("installed"))
                is_app = bool(c.get("can_appoint"))
                is_elig_nf = bool(c.get("eligible_except_funds"))
                if not (is_inst or is_app or is_elig_nf):
                    continue
                row = {
                    "id": c.get("id"),
                    "name": clean_text(c.get("name")),
                    "category": c.get("category") or c.get("slot"),
                    "traits": c.get("traits") or [],
                    "trait_effects": c.get("trait_effects") or [],
                    "pp_cost": _scaled_float(c.get("political_power_cost_raw"), scale, 1),
                    "cp_cost": _scaled_float(c.get("command_power_cost_raw"), scale, 1),
                    "installed": c.get("installed"),
                    "can_appoint": c.get("can_appoint"),
                }
                if not is_inst:
                    row["eligible_except_funds"] = is_elig_nf
                    row["affordable"] = is_app
                adv_rows.append(row)
            out["advisors"] = adv_rows
    xp = politics.get("doctrine_xp")
    if isinstance(xp, dict) and xp.get("available"):
        out["doctrine_xp"] = {
            "army": xp.get("army"),
            "navy": xp.get("navy"),
            "air": xp.get("air"),
        }
    if politics.get("ideas_available") is True:
        out["ideas_available"] = True
        ideas_out = []
        selectable_seen = 0
        for it in (politics.get("ideas") or []):
            if not isinstance(it, dict):
                continue
            if slim and not force_details:
                if not (it.get("installed") or it.get("can_select") or (it.get("allowed") and it.get("available") and it.get("affordable"))):
                    continue
            else:
                if not (it.get("installed") or it.get("can_select") or (it.get("allowed") and it.get("available"))):
                    continue
            if slim and not force_details:
                if not it.get("installed"):
                    if selectable_seen >= 4:
                        continue
                    selectable_seen += 1
                ideas_out.append({
                    "id": it.get("id"),
                    "key": it.get("key"),
                    "group": it.get("group"),
                    "currency": it.get("currency"),
                    "cost": it.get("cost"),
                    "installed": it.get("installed"),
                    "can_select": it.get("can_select"),
                })
                continue
            eff_vals = [
                {
                    "key": v.get("key") or v.get("localization_key"),
                    **({"title": _loc_get(loc_map, f"MODIFIER_{str(v.get('key')).upper()}") or _loc_get(loc_map, v.get("localization_key"))}
                       if (_loc_get(loc_map, f"MODIFIER_{str(v.get('key')).upper()}") or _loc_get(loc_map, v.get("localization_key"))) else {}),
                    "val": v.get("value_decimal"),
                }
                for v in ((it.get("effects") or {}).get("companies") or (it.get("effects") or {}).get("values") or [])
                if isinstance(v, dict)
            ]
            ideas_out.append({
                "id": it.get("id"),
                "key": it.get("key"),
                "group": it.get("group"),
                "category": it.get("category"),
                "currency": it.get("currency"),
                "cost": it.get("cost"),
                "cost_raw": it.get("cost_raw"),
                "max_slots": it.get("max_slots"),
                "group_installed": it.get("group_installed"),
                "installed": it.get("installed"),
                "can_select": it.get("can_select"),
                "slot_free": it.get("slot_free"),
                "affordable": it.get("affordable"),
                "effects": eff_vals[:6],
            })
        out["ideas"] = ideas_out
    doc = politics.get("doctrines")
    if isinstance(doc, dict) and doc.get("available") is True:
        grand_cands = [g for g in (doc.get("grand_candidates") or []) if isinstance(g, dict)]
        grand_cands.sort(key=lambda g: (0 if g.get("can_unlock") else 1, g.get("id", 0)))
        sub_cands = [s for s in (doc.get("sub_candidates") or []) if isinstance(s, dict)]
        sub_cands.sort(key=lambda s: (0 if s.get("can_unlock") else 1, s.get("track_id", 0), s.get("slot", 0), s.get("cost", 999), s.get("action_id", 0)))
        if slim and not force_details:
            grand_unlock = [
                {"id": g.get("id"), "track_id": g.get("track_id"), "key": g.get("key"), **({"title": _loc_get(loc_map, g.get("key"))} if _loc_get(loc_map, g.get("key")) else {}), "cost": g.get("cost"), "can_unlock": True}
                for g in grand_cands if g.get("can_unlock")
            ]
            sub_unlock = [
                {"action_id": s.get("action_id"), "track_id": s.get("track_id"), "slot": s.get("slot"), "cost": s.get("cost"), "key": s.get("key"), **({"title": _loc_get(loc_map, s.get("key"))} if _loc_get(loc_map, s.get("key")) else {}), "can_unlock": True}
                for s in sub_cands if s.get("can_unlock")
            ]
            doc_slim = {
                "available": True,
                "unlockable_grand": len(grand_unlock),
                "unlockable_sub": len(sub_unlock),
            }
            active_mastery = []
            for tr in (doc.get("tracks") or []):
                if not isinstance(tr, dict):
                    continue
                for sl in (tr.get("slots") or []):
                    if isinstance(sl, dict) and sl.get("unlocked_sub") and ("mastery_level" in sl or "mastery_raw" in sl):
                        m_raw = sl.get("mastery_raw")
                        try:
                            m_val = round(int(m_raw) / 100000.0, 1) if m_raw is not None else None
                        except (TypeError, ValueError):
                            m_val = None
                        active_mastery.append({
                            "track": tr.get("key"),
                            "sub": sl.get("unlocked_sub"),
                            "mastery_level": sl.get("mastery_level"),
                            **({"mastery": m_val} if m_val is not None else {}),
                        })
            if active_mastery:
                doc_slim["active_mastery"] = active_mastery[:12]
            if grand_unlock:
                doc_slim["grand_candidates"] = grand_unlock[:6]
            if sub_unlock:
                doc_slim["sub_candidates"] = sub_unlock[:8]
            out["doctrines"] = doc_slim
        else:
            out["doctrines"] = {
                "available": True,
                "unlockable_grand": sum(1 for g in grand_cands if g.get("can_unlock")),
                "unlockable_sub": sum(1 for s in sub_cands if s.get("can_unlock")),
                "tracks": doc.get("tracks") or [],
                "grand_candidates": grand_cands[:16],
                "sub_candidates": sub_cands[:24],
            }
    decs = politics.get("decisions") or {}
    if decs.get("available"):
        all_decs = decs.get("decisions") or []
        if slim and not force_details:
            out["decisions"] = [
                {
                    "id": d.get("id"),
                    "key": d.get("key"),
                    **({"title": _loc_get(loc_map, d.get("key"))} if _loc_get(loc_map, d.get("key")) else {}),
                    **({"category_title": _loc_get(loc_map, d.get("category_key"))} if _loc_get(loc_map, d.get("category_key")) else {}),
                    "pp_cost": _scaled_float(d.get("political_power_cost_raw"), scale, 1),
                    "pp_raw": d.get("political_power_cost_raw"),
                    "can_select": True,
                }
                for d in all_decs
                if isinstance(d, dict) and d.get("can_select") and bool(d.get("normal_select_supported", True))
            ][:10]
            upcoming_decisions = [
                {
                    "id": d.get("id"),
                    "key": d.get("key"),
                    **({"title": _loc_get(loc_map, d.get("key"))} if _loc_get(loc_map, d.get("key")) else {}),
                    **({"category_title": _loc_get(loc_map, d.get("category_key"))} if _loc_get(loc_map, d.get("category_key")) else {}),
                    "pp_cost": _scaled_float(d.get("political_power_cost_raw"), scale, 1),
                    "pp_raw": d.get("political_power_cost_raw"),
                    "can_select": False,
                    "affordable": False,
                }
                for d in all_decs
                if isinstance(d, dict)
                and bool(d.get("normal_select_supported", True))
                and not d.get("can_select")
                and d.get("allowed") is not False
            ][:6]
            if upcoming_decisions:
                out["upcoming_decisions"] = upcoming_decisions
        else:
            out["decisions"] = [
                {
                    "id": d.get("id"),
                    "key": d.get("key"),
                    **({"title": _loc_get(loc_map, d.get("key"))} if _loc_get(loc_map, d.get("key")) else {}),
                    **({"category_key": d.get("category_key")} if d.get("category_key") else {}),
                    **({"category_title": _loc_get(loc_map, d.get("category_key"))} if _loc_get(loc_map, d.get("category_key")) else {}),
                    "pp_cost": _scaled_float(d.get("political_power_cost_raw"), scale, 1),
                    "pp_raw": d.get("political_power_cost_raw"),
                    "normal": bool(d.get("normal_select_supported", True)),
                    "can_select": d.get("can_select"),
                }
                for d in all_decs
            ]
            upcoming_decisions = [
                {
                    "id": d.get("id"),
                    "key": d.get("key"),
                    **({"title": _loc_get(loc_map, d.get("key"))} if _loc_get(loc_map, d.get("key")) else {}),
                    **({"category_key": d.get("category_key")} if d.get("category_key") else {}),
                    **({"category_title": _loc_get(loc_map, d.get("category_key"))} if _loc_get(loc_map, d.get("category_key")) else {}),
                    "pp_cost": _scaled_float(d.get("political_power_cost_raw"), scale, 1),
                    "pp_raw": d.get("political_power_cost_raw"),
                    "normal": True,
                    "can_select": False,
                    "affordable": False,
                }
                for d in all_decs
                if isinstance(d, dict)
                and bool(d.get("normal_select_supported", True))
                and not d.get("can_select")
                and d.get("allowed") is not False
            ]
            if upcoming_decisions:
                out["upcoming_decisions"] = upcoming_decisions
    dip = politics.get("diplomacy") or {}
    if dip.get("available"):
        prog = (dip.get("war_justification") or {}).get("progress_observation") or {}
        targets = dip.get("targets") or []
        prev_targets = ((prev_politics or {}).get("diplomacy") or {}).get("targets") or []
        access_by_id = {
            a.get("country_id"): a
            for a in ((dip.get("military_access") or {}).get("targets") or [])
            if isinstance(a, dict)
        }
        active_dip = []
        for t in targets:
            cid = t.get("country_id")
            acc = access_by_id.get(cid) or {}
            if t.get("outgoing_improve_active") or t.get("can_stop_improving") or acc.get("explicit_access"):
                active_dip.append({
                    "id": cid,
                    "tag": t.get("tag"),
                    "improving": t.get("outgoing_improve_active"),
                    "can_stop": t.get("can_stop_improving"),
                    "access": acc.get("explicit_access"),
                })
        war_opponents = bot_strategy.extract_war_opponents(dip)
        id_to_tag = {
            t.get("country_id"): t.get("tag")
            for t in targets
            if isinstance(t, dict) and t.get("country_id") is not None and t.get("tag")
        }
        enriched_active_just = []
        raw_active_just = prog.get("active") if isinstance(prog.get("active"), list) else []
        for j in raw_active_just:
            if not isinstance(j, dict):
                enriched_active_just.append(j)
                continue
            jc = dict(j)
            t_tag = jc.get("target_tag") or jc.get("target") or id_to_tag.get(jc.get("target_country_id"))
            if t_tag:
                jc["target_tag"] = t_tag
            if jc.get("progress_raw") is not None:
                jc["progress_pct"] = _scaled_float(jc.get("progress_raw"), 1000, 1)
            try:
                req_w = int(jc.get("required_work_raw") or 0)
                rate_w = int(jc.get("daily_rate_raw") or 0)
                if req_w > 0 and rate_w > 0:
                    tot_days = round(req_w / rate_w, 1)
                    jc["estimated_total_days"] = tot_days
                    if jc.get("estimated_remaining_days") is None:
                        frac = max(0.0, min(1.0, float(jc.get("progress_raw") or 0) / 100000.0))
                        jc["estimated_remaining_days"] = round(tot_days * (1.0 - frac), 1)
            except (TypeError, ValueError):
                pass
            eta_days = jc.get("estimated_remaining_days")
            if eta_days is None:
                eta_days = jc.get("estimated_total_days")
            eta_iso = _iso_plus_days(snapshot, eta_days)
            if eta_iso:
                jc["estimated_completion_date"] = eta_iso
            enriched_active_just.append(jc)
        dip_out = {
            "declaration_available": bool((dip.get("declaration") or {}).get("available")),
            "target_count": len(targets),
            "active_justifications": enriched_active_just,
            "finished_goals": prog.get("finished_instances") or [],
        }
        if not slim or force_details:
            dip_out["supported_actions"] = dip.get("supported_actions") or []
        if war_opponents:
            if loc_map:
                dip_out["war_opponents"] = [
                    {**w, **({"name": _loc_get(loc_map, w.get("tag"))} if isinstance(w, dict) and w.get("tag") and _loc_get(loc_map, w.get("tag")) else {})}
                    if isinstance(w, dict) else w
                    for w in war_opponents
                ]
            else:
                dip_out["war_opponents"] = war_opponents
        if isinstance(dip.get("faction"), dict):
            fac_copy = dict(dip["faction"])
            if loc_map and isinstance(fac_copy.get("key"), str) and _loc_get(loc_map, fac_copy["key"]):
                fac_copy.setdefault("name", _loc_get(loc_map, fac_copy["key"]))
            if isinstance(fac_copy.get("members"), list):
                fac_copy["members"] = [
                    {**m, **({"name": _loc_get(loc_map, m.get("tag"))} if isinstance(m, dict) and m.get("tag") and not m.get("name") and _loc_get(loc_map, m.get("tag")) else {})}
                    if isinstance(m, dict) else m
                    for m in fac_copy["members"]
                ]
            dip_out["faction"] = fac_copy
        if dip.get("allies_in_war"):
            dip_out["allies_in_war"] = [
                {**a, **({"name": _loc_get(loc_map, a.get("tag"))} if isinstance(a, dict) and a.get("tag") and not a.get("name") and _loc_get(loc_map, a.get("tag")) else {})}
                if isinstance(a, dict) else a
                for a in dip["allies_in_war"]
            ]
        if dip.get("overlord"):
            dip_out["overlord"] = dip["overlord"]
        if dip.get("guarantees_given"):
            dip_out["guarantees_given"] = dip["guarantees_given"]
        if dip.get("guaranteed_by"):
            dip_out["guaranteed_by"] = dip["guaranteed_by"]
        if dip.get("callable_allies"):
            dip_out["callable_allies"] = dip["callable_allies"]
        if dip.get("pending_call_allies"):
            dip_out["pending_call_allies"] = dip["pending_call_allies"]
        if "call_ally_available" in dip:
            dip_out["call_ally_available"] = dip["call_ally_available"]
        if active_dip:
            dip_out["active_diplomacy"] = active_dip
        if slim and not force_details:
            rel_tags = set()
            for w in (war_opponents or []):
                if isinstance(w, dict) and w.get("tag"):
                    rel_tags.add(w["tag"])
            for j in enriched_active_just:
                if isinstance(j, dict) and j.get("target_tag"):
                    rel_tags.add(j["target_tag"])
            for a in active_dip:
                if isinstance(a, dict) and a.get("tag"):
                    rel_tags.add(a["tag"])
            if rel_tags:
                dip_out["targets"] = {t.get("tag"): t.get("country_id") for t in targets if t.get("tag") in rel_tags}
        elif force_details or prev_politics is None or len(targets) != len(prev_targets) or (out.get("pp") or 0) >= 25 or bool(prog.get("active")) or bool(prog.get("finished_instances")) or bool(active_dip):
            dip_out["targets"] = {t.get("tag"): t.get("country_id") for t in targets if t.get("tag")}
        out["diplomacy"] = dip_out
    peace = politics.get("peace") or {}
    if isinstance(peace, dict) and peace.get("pending") is True:
        opts = [
            {k: o.get(k) for k in ("option_index", "type", "target_country", "target_tag", "subject_country", "state_id", "state_name", "ship_name", "navy_share_pct", "price", "selectable", "already_selected", "can_stackables", "valid_stackables") if k in o}
            for o in (peace.get("options") or []) if isinstance(o, dict)
        ]
        peace_cap = 16 if (slim and not force_details) else 60
        peace_out = {
            "pending": True,
            "can_act": peace.get("can_act"),
            "can_submit": peace.get("can_submit"),
            "can_done": peace.get("can_done"),
            "round": peace.get("round"),
            "score_available": peace.get("score_available"),
            "supported_actions": peace.get("supported_actions") or [],
            "options": opts[:peace_cap],
            **({"staged_actions": peace["staged_actions"]} if isinstance(peace.get("staged_actions"), list) and peace["staged_actions"] else {}),
        }
        if len(opts) > peace_cap:
            peace_out["options_truncated"] = True
        out["peace"] = peace_out
    if isinstance(out.get("pp"), (int, float)) and out["pp"] >= 150:
        has_pp_options = bool(changeable_laws) or any(
            isinstance(a, dict) and a.get("can_appoint") and not a.get("installed")
            for a in (out.get("advisors") or [])
        )
        if has_pp_options:
            out["pp_calc_hint"] = (
                "High PP (>= 150) with available laws/advisors: call hoi4_calculate('pp_scheduler') "
                "for compounding unlock order."
            )
    doc_army_xp = (out.get("doctrine_xp") or {}).get("army") if isinstance(out.get("doctrine_xp"), dict) else None
    has_xp_chief = any(
        isinstance(c, dict)
        and c.get("can_appoint")
        and not c.get("installed")
        and (c.get("category") or c.get("slot")) in ("army_chief", "navy_chief", "air_chief", "theorist")
        for c in ((politics.get("advisors") or {}).get("candidates") or [])
    )
    if has_xp_chief and (doc_army_xp is None or float(doc_army_xp) < 75.0):
        out["xp_calc_hint"] = (
            "Low Army XP or appointable XP chief: call hoi4_calculate('xp_optimizer') "
            "for fastest zero-attrition/fuel-safe XP path."
        )
    bop = politics.get("balance_of_power")
    if isinstance(bop, dict) and bop.get("active") is True:
        out["balance_of_power"] = {
            k: bop.get(k)
            for k in ("active", "id", "value", "current_range", "left_side", "right_side")
            if k in bop
        }
    sa = politics.get("subjects_autonomy")
    if isinstance(sa, dict) and sa.get("available") is True and (sa.get("is_subject") is True or sa.get("subjects")):
        out["subjects_autonomy"] = {
            "is_subject": bool(sa.get("is_subject")),
            **({"overlord_tag": sa.get("overlord_tag"), "own_autonomy": sa.get("own_autonomy")} if sa.get("is_subject") else {}),
            "subject_count": len(sa.get("subjects") or []),
            "subjects": (sa.get("subjects") or [])[:12],
        }
    rels = politics.get("releasable_countries")
    if isinstance(rels, list) and rels:
        out["releasable_countries"] = [r.get("tag") for r in rels[:12] if isinstance(r, dict) and r.get("tag")]
    return out


def _clean_triggered_events(items):
    out = []
    for te in (items or []):
        if not isinstance(te, dict):
            continue
        row = {
            "event_key": clean_text(te.get("event_key")),
            "trigger_kind": te.get("trigger_kind"),
            "is_news": bool(te.get("is_news")),
            "is_hidden_event": bool(te.get("is_hidden_event")),
            "from_hidden_effect": bool(te.get("from_hidden_effect")),
            "delay_hours": int(te.get("delay_hours") or 0),
            "title": clean_text(te.get("title")),
            "description": clean_text(te.get("description")),
        }
        if te.get("scope_hint"):
            row["scope_hint"] = clean_text(te.get("scope_hint"))
        if te.get("truncated_recursion"):
            row["truncated_recursion"] = True
        for raw_k, dst_k in (
            ("immediate_effects_text", "immediate_effects"),
            ("immediate_hidden_effects_text", "immediate_hidden_effects"),
            ("after_effects_text", "after_effects"),
            ("after_hidden_effects_text", "after_hidden_effects"),
        ):
            val = clean_text(te.get(raw_k))
            if val:
                row[dst_k] = val
        for raw_k, dst_k in (
            ("immediate_triggered_events", "immediate_triggered_events"),
            ("after_triggered_events", "after_triggered_events"),
        ):
            nested = _clean_triggered_events(te.get(raw_k))
            if nested:
                row[dst_k] = nested
        opts = []
        for opt in (te.get("options") or []):
            if not isinstance(opt, dict):
                continue
            o_row = {
                "index": opt.get("index"),
                "text": clean_text(opt.get("text")),
                "effects": clean_text(opt.get("effects_text")),
            }
            h_eff = clean_text(opt.get("hidden_effects_text"))
            if h_eff:
                o_row["hidden_effects"] = h_eff
            t_evs = _clean_triggered_events(opt.get("triggered_events"))
            if t_evs:
                o_row["triggered_events"] = t_evs
            opts.append(o_row)
        if opts:
            row["options"] = opts
        out.append(row)
    return out


def _digest_events(events):
    if not isinstance(events, dict):
        return None
    if events.get("available") is False:
        return {"available": False, "reason": events.get("reason")}
    cleaned_events = []
    for ev in (events.get("events") or []):
        if not isinstance(ev, dict):
            continue
        ev_row = {
            "id": ev.get("id"),
            "requires_choice": ev.get("requires_choice"),
            **({"is_news": bool(ev.get("is_news"))} if "is_news" in ev else {}),
            **({"event_key": clean_text(ev.get("event_key"))} if ev.get("event_key") else {}),
            "title": clean_text(ev.get("title")),
            "description": clean_text(ev.get("description")),
        }
        for raw_k, dst_k in (
            ("immediate_effects_text", "immediate_effects"),
            ("immediate_hidden_effects_text", "immediate_hidden_effects"),
            ("after_effects_text", "after_effects"),
            ("after_hidden_effects_text", "after_hidden_effects"),
        ):
            val = clean_text(ev.get(raw_k))
            if val:
                ev_row[dst_k] = val
        for raw_k, dst_k in (
            ("immediate_triggered_events", "immediate_triggered_events"),
            ("after_triggered_events", "after_triggered_events"),
        ):
            nested = _clean_triggered_events(ev.get(raw_k))
            if nested:
                ev_row[dst_k] = nested
        opts_out = []
        for opt in (ev.get("options") or []):
            if not isinstance(opt, dict):
                continue
            o_row = {
                "index": opt.get("index"),
                "can_select": opt.get("can_select"),
                "text": clean_text(opt.get("text")),
                "effects": clean_text(opt.get("effects_text")),
            }
            h_eff = clean_text(opt.get("hidden_effects_text"))
            if h_eff:
                o_row["hidden_effects"] = h_eff
            t_evs = _clean_triggered_events(opt.get("triggered_events"))
            if t_evs:
                o_row["triggered_events"] = t_evs
            opts_out.append(o_row)
        ev_row["options"] = opts_out
        cleaned_events.append(ev_row)
    raw_popups = events.get("popups") if isinstance(events.get("popups"), list) else []
    deduped_popups = []
    seen_popup_ids = set()
    for p in raw_popups:
        if isinstance(p, dict) and p.get("id") and p.get("id") not in seen_popup_ids:
            seen_popup_ids.add(p.get("id"))
            deduped_popups.append(p)
    cleaned_popups = [
        {
            "id": p.get("id"),
            "source": p.get("source"),
            "kind": p.get("kind"),
            "title": clean_text(p.get("title")),
            "description": clean_text(p.get("description") or ""),
            **({"can_accept": True} if p.get("can_accept") else {}),
            **({"sender_country_id": p.get("sender_country_id")} if p.get("sender_country_id") else {}),
            **({"sender_tag": p.get("sender_tag")} if p.get("sender_tag") else {}),
        }
        for p in deduped_popups[:8]
    ]
    out = {"pending_count": events.get("pending_count", len(cleaned_events)), "events": cleaned_events}
    if cleaned_popups:
        out["popup_count"] = len(deduped_popups)
        out["popups"] = cleaned_popups
        if events.get("dismiss_popup_available") is True:
            out["dismiss_popup_available"] = True
    return out


def _digest_campaign(campaign):
    if not isinstance(campaign, dict):
        return None
    if campaign.get("available") is False:
        return {"available": False, "reason": campaign.get("reason")}
    return {
        "next_free_slot": campaign.get("next_free_slot"),
        "occupied_count": campaign.get("occupied_count"),
        "slot_range": campaign.get("slot_range"),
    }


def _compute_diff(prev_state, cur_state):
    if not isinstance(prev_state, dict):
        return None
    ps = prev_state.get("snapshot", {})
    cs = cur_state.get("snapshot", {})
    p_raw = (ps.get("state") or {}).get("date", {}).get("raw")
    c_raw = (cs.get("state") or {}).get("date", {}).get("raw")
    changes = {}
    if isinstance(p_raw, int) and isinstance(c_raw, int) and p_raw != c_raw:
        changes["hours_elapsed"] = c_raw - p_raw
    p_world = (ps.get("world") or {}).get("incarnation")
    c_world = (cs.get("world") or {}).get("incarnation")
    if p_world != c_world:
        changes["world"] = {"from": p_world, "to": c_world}

    p_focus = ((prev_state.get("focus") or {}).get("current") or {}).get("focus")
    c_focus = ((cur_state.get("focus") or {}).get("current") or {}).get("focus")
    if p_focus != c_focus:
        changes["focus"] = {"from": p_focus, "to": c_focus}

    p_slots = {s.get("slot"): s.get("technology_id") for s in (prev_state.get("research") or {}).get("slots", [])}
    c_slots = {s.get("slot"): s.get("technology_id") for s in (cur_state.get("research") or {}).get("slots", [])}
    if p_slots and c_slots and p_slots != c_slots:
        changes["research_slots"] = {str(k): {"from": p_slots.get(k), "to": c_slots.get(k)} for k in c_slots if p_slots.get(k) != c_slots.get(k)}

    p_civ = (prev_state.get("construction") or {}).get("available_civilian_factories")
    c_civ = (cur_state.get("construction") or {}).get("available_civilian_factories")
    if p_civ is not None and c_civ is not None and p_civ != c_civ:
        changes["civ_free"] = {"from": p_civ, "to": c_civ}

    p_mil = (prev_state.get("production") or {}).get("available_military_factories")
    c_mil = (cur_state.get("production") or {}).get("available_military_factories")
    if p_mil is not None and c_mil is not None and p_mil != c_mil:
        changes["mil_free"] = {"from": p_mil, "to": c_mil}

    p_pp = _scaled_float((prev_state.get("politics") or {}).get("political_power_raw"), 100000, 2)
    c_pp = _scaled_float((cur_state.get("politics") or {}).get("political_power_raw"), 100000, 2)
    if p_pp is not None and c_pp is not None and p_pp != c_pp:
        changes["pp"] = round(c_pp - p_pp, 2)

    p_evs = {e.get("id") for e in (prev_state.get("events") or {}).get("events", []) if isinstance(e, dict)}
    c_evs = {e.get("id") for e in (cur_state.get("events") or {}).get("events", []) if isinstance(e, dict)}
    if p_evs != c_evs:
        changes["events"] = {"added": sorted(c_evs - p_evs), "resolved": sorted(p_evs - c_evs)}

    p_just_raw = (((((prev_state.get("politics") or {}).get("diplomacy") or {}).get("war_justification") or {}).get("progress_observation") or {}).get("active"))
    c_just_raw = (((((cur_state.get("politics") or {}).get("diplomacy") or {}).get("war_justification") or {}).get("progress_observation") or {}).get("active"))
    p_just = p_just_raw if isinstance(p_just_raw, list) else []
    c_just = c_just_raw if isinstance(c_just_raw, list) else []
    if c_just:
        def _jkey(j):
            sts = tuple(j.get("states") or ([j["state_id"]] if j.get("state_id") is not None else ()))
            return (j.get("target_country_id") or j.get("target_tag") or j.get("target"), sts)

        prev_jkeys = {_jkey(j) for j in p_just if isinstance(j, dict)}
        cur_pol_dig = _digest_politics(cur_state.get("politics") or {}, None, force_details=False, slim=True, snapshot=cs) or {}
        enriched_cur_just = ((cur_pol_dig.get("diplomacy") or {}).get("active_justifications") or [])
        started = [
            {
                "target_country_id": j.get("target_country_id"),
                "target_tag": j.get("target_tag"),
                "states": j.get("states") or ([j["state_id"]] if j.get("state_id") is not None else []),
                "estimated_days": j.get("estimated_remaining_days") if j.get("estimated_remaining_days") is not None else j.get("estimated_total_days"),
                "estimated_completion_date": j.get("estimated_completion_date"),
            }
            for j in enriched_cur_just
            if isinstance(j, dict) and _jkey(j) not in prev_jkeys
        ]
        if started:
            changes["justifications_started"] = started

    p_units = {u.get("id"): u for u in (prev_state.get("military") or {}).get("units", []) if isinstance(u, dict) and u.get("id")}
    c_units = {u.get("id"): u for u in (cur_state.get("military") or {}).get("units", []) if isinstance(u, dict) and u.get("id")}
    if p_units and c_units:
        unit_deltas = {}
        if len(p_units) != len(c_units):
            unit_deltas["count_delta"] = len(c_units) - len(p_units)
        moved = [uid for uid, u in c_units.items() if uid in p_units and u.get("province") != p_units[uid].get("province")]
        combat_started = [uid for uid, u in c_units.items() if _unit_combat_count(u) > 0 and _unit_combat_count(p_units.get(uid, {})) == 0]
        if moved:
            unit_deltas["moved_provinces"] = moved[:24]
        if combat_started:
            unit_deltas["combat_started"] = combat_started[:24]
        if unit_deltas:
            changes["military"] = unit_deltas
    return changes


compute_state_diff = _compute_diff


def _slim_bot_strategy(advice):
    if not isinstance(advice, dict):
        return advice
    out = {
        "country": advice.get("country"),
        "phase": advice.get("phase"),
    }
    if advice.get("popups_to_dismiss"):
        out["popups_to_dismiss"] = advice["popups_to_dismiss"]
    if advice.get("close_research_screen"):
        out["close_research_screen"] = advice["close_research_screen"]
    if advice.get("focus_priority"):
        fp = advice["focus_priority"]
        if isinstance(fp, dict):
            fp_slim = dict(fp)
            if isinstance(fp_slim.get("recommended"), list):
                fp_slim["recommended"] = fp_slim["recommended"][:3]
            out["focus_priority"] = fp_slim
        elif isinstance(fp, list):
            out["focus_priority"] = fp[:3]
    if isinstance(advice.get("research"), dict):
        res_slim = dict(advice["research"])
        for k in ("recommended_candidates", "recommended"):
            if isinstance(res_slim.get(k), list):
                res_slim[k] = res_slim[k][:4]
        out["research"] = res_slim
    if advice.get("special_projects"):
        out["special_projects"] = advice["special_projects"]
    if isinstance(advice.get("economy"), dict):
        ec = advice["economy"]
        ec_slim = {k: ec[k] for k in ("phase_plan", "free_civ", "free_mil", "unused_lines_to_reduce", "next_step") if k in ec}
        if isinstance(ec.get("civ_target_locations"), list):
            ec_slim["civ_target_locations"] = ec["civ_target_locations"][:3]
        if isinstance(ec.get("mio_assignments"), list):
            ec_slim["mio_assignments"] = ec["mio_assignments"][:3]
        if isinstance(ec.get("production_gaps"), list):
            ec_slim["production_gaps"] = ec["production_gaps"][:4]
        if ec_slim:
            out["economy"] = ec_slim
    if isinstance(advice.get("military"), dict):
        mil = advice["military"]
        mil_slim = {
            k: mil[k]
            for k in (
                "unassigned_units",
                "army_count",
                "army_group_count",
                "overloaded_armies",
                "unled_armies",
                "armies_missing_frontline",
                "armies_missing_offensive",
                "next_step",
                "training_suggestion",
                "combat_watch",
            )
            if k in mil
        }
        if isinstance(mil.get("template_actions"), list):
            mil_slim["template_actions"] = mil["template_actions"][:2]
        if isinstance(mil.get("attack_targets"), list):
            mil_slim["attack_targets"] = mil["attack_targets"][:6]
        if mil_slim:
            out["military"] = mil_slim
    if isinstance(advice.get("politics"), dict):
        pol_slim = {}
        for k, v in advice["politics"].items():
            pol_slim[k] = v[:3] if isinstance(v, list) else v
        out["politics"] = pol_slim
    if advice.get("diplomacy"):
        out["diplomacy"] = advice["diplomacy"]
    if advice.get("peace"):
        out["peace"] = advice["peace"]
    return out


def enrich_cached_option_payload(key, val, state):
    """Enrich cached option receipts with controller tags, diplomatic relations, and wartime target guards."""
    if not isinstance(val, dict):
        return val
    out = dict(val)
    if key == "war_justification_options":
        raw_rows = out.get("options") or []
        scale = (raw_rows[0].get("fixed_scale") if raw_rows and isinstance(raw_rows[0], dict) else None) or 100000
        pp_scaled = _scaled_float(out.get("political_power_raw"), scale, 2)
        if pp_scaled is not None:
            out["political_power"] = pp_scaled
        if isinstance(raw_rows, list):
            new_rows = []
            for row in raw_rows:
                if not isinstance(row, dict):
                    new_rows.append(row)
                    continue
                row_copy = dict(row)
                cost_scaled = _scaled_float(row.get("initial_political_power_cost_raw"), row.get("fixed_scale") or scale, 2)
                if cost_scaled is not None:
                    row_copy["initial_political_power_cost"] = cost_scaled
                new_rows.append(row_copy)
            out["options"] = new_rows
        return out

    if key == "army_leader_options" and isinstance(out.get("candidates"), list):
        mil_s = (state or {}).get("military") or {}
        ref_map = _commander_ref_map(mil_s)
        loc_entries = _loc_entries(state)
        army_id = out.get("army_id")
        new_cands = []
        free_indices = []
        best_cands = []
        for c in out["candidates"]:
            if not isinstance(c, dict):
                new_cands.append(c)
                continue
            cc = dict(c)
            ldr = dict(cc.get("leader") or {})
            st_fields = _commander_status_fields(ldr, ref_map=ref_map, loc_entries=loc_entries, target_army_id=army_id)
            ldr.update({k: v for k, v in st_fields.items() if k in ("free", "assigned_to", "cooldown_status", "in_cooldown", "cooldown_remaining_hours", "cooldown_remaining_days", "is_sick", "is_wounded", "traits", "timed_traits")})
            cc["leader"] = ldr
            cc["already_assigned"] = st_fields["already_assigned"]
            cc["free"] = st_fields["free"]
            if st_fields["assigned_to"]:
                cc["currently_commands"] = st_fields["assigned_to"]
            for kf in ("cooldown_status", "in_cooldown", "cooldown_remaining_hours", "is_sick", "is_wounded", "traits", "timed_traits"):
                if kf in st_fields:
                    cc[kf] = st_fields[kf]
            if not cc["already_assigned"] and cc.get("index") is not None:
                free_indices.append(cc["index"])
                best_cands.append((
                    0 if ldr.get("rank_code", 1) == 1 else 1,
                    1 if (st_fields["in_cooldown"] or st_fields["is_wounded"] or st_fields["is_sick"]) else 0,
                    -sum(int(a.get("value") or 0) for a in (ldr.get("attributes") or []) if isinstance(a, dict)),
                    cc["index"],
                ))
            new_cands.append(cc)
        out["candidates"] = new_cands
        out["free_candidate_indices"] = free_indices
        if best_cands:
            best_cands.sort()
            out["recommended_candidate_index"] = best_cands[0][3]
        out["reassign_warning"] = (
            "Picking already_assigned=true is blocked (LEADER_ALREADY_ASSIGNED); reassigning an active commander strips their "
            "current army/group and triggers ~14-day travel cooldown. Pick only free/unassigned candidates (free=true, in_cooldown=false)."
        )
        return out

    if key not in ("offensive_options", "frontline_options"):
        return out

    dip = ((state or {}).get("politics") or {}).get("diplomacy") or {}
    targets = [t for t in (dip.get("targets") or []) if isinstance(t, dict)]
    id_to_tag = {t.get("country_id"): t.get("tag") for t in targets if t.get("country_id") is not None and t.get("tag")}
    tag_to_id = {t.get("tag"): t.get("country_id") for t in targets if t.get("tag") and t.get("country_id") is not None}
    war_ids = {
        o.get("country_id") for o in bot_strategy.extract_war_opponents(dip) if o.get("country_id") is not None
    } | {t.get("country_id") for t in targets if t.get("at_war") is True and t.get("country_id") is not None}
    at_war_now = bool(war_ids or ((((state or {}).get("military") or {}).get("war_context") or {}).get("at_war")))
    prog = (dip.get("war_justification") or {}).get("progress_observation") or {}
    act_jr = prog.get("active") if isinstance(prog.get("active"), list) else []
    fin_jr = prog.get("finished_instances") if isinstance(prog.get("finished_instances"), list) else []
    just_ids = set()
    for jr in act_jr + fin_jr:
        if isinstance(jr, dict):
            jcid = jr.get("target_country_id") or tag_to_id.get(jr.get("target_tag") or jr.get("target"))
            if jcid is not None:
                just_ids.add(jcid)
    ally_ids = {t.get("country_id") for t in targets if t.get("in_same_faction") is True and t.get("country_id") is not None}

    def _rel(cid, *, explicit_war=False):
        if explicit_war or (cid is not None and cid in war_ids):
            return "at_war"
        if cid is not None and cid in just_ids:
            return "justifying_war"
        if cid is not None and cid in ally_ids:
            return "ally"
        return "neutral"

    if key == "offensive_options" and isinstance(out.get("options"), list):
        new_opts = []
        wartime_indices = []
        for o in out["options"]:
            if not isinstance(o, dict):
                new_opts.append(o)
                continue
            oc = dict(o)
            ctrl = oc.get("controller")
            at_w = bool(oc.get("at_war_with_controller") is True or (ctrl is not None and ctrl in war_ids))
            pub = oc.get("public_context") if isinstance(oc.get("public_context"), dict) else {}
            own_cid = oc.get("owner") if oc.get("owner") is not None else pub.get("owner_country_id")
            if id_to_tag.get(ctrl):
                oc["controller_tag"] = id_to_tag[ctrl]
            owner_tag = id_to_tag.get(own_cid) or id_to_tag.get(ctrl)
            if owner_tag:
                oc["target_owner_tag"] = owner_tag
            oc["at_war"] = at_w
            oc["relation"] = _rel(ctrl, explicit_war=at_w)
            if pub.get("state_name"):
                oc["state_name"] = clean_text(pub.get("state_name"))
            if pub.get("province_name"):
                oc["province_name"] = clean_text(pub.get("province_name"))
            if pub.get("victory_points") is not None:
                oc["victory_points"] = pub.get("victory_points")
            if at_w and oc.get("index") is not None:
                wartime_indices.append(oc["index"])
            new_opts.append(oc)
        out["options"] = new_opts
        out["valid_wartime_targets"] = len(wartime_indices)
        out["wartime_option_indices"] = wartime_indices
        diag = out.get("diagnostics") if isinstance(out.get("diagnostics"), dict) else {}
        if len(new_opts) == 0:
            out["warning"] = "EMPTY_OFFENSIVE_OPTIONS"
            if diag.get("auxiliary_order_present"):
                out["advice"] = "An offensive/auxiliary battle-plan order already exists on this army (or delete it first via military.offensive_delete)."
            elif diag.get("frontline_root_count", 1) == 0:
                out["advice"] = "Army has no frontline root order yet; create a frontline via military.frontline_options + frontline_create first."
            else:
                out["advice"] = "No adjacent foreign province candidate was generated for this frontline root; verify the frontline sits on an international border or use military.offensive_create_selected / military.attack."
        elif at_war_now and not wartime_indices:
            out["warning"] = "NO_TARGET_ON_CONTROLLER_AT_WAR"
            out["advice"] = (
                "All offensive_options target neutral/non-war provinces! Do NOT call offensive_create or plan_enable "
                "on this frontline; delete this neutral frontline (military.frontline_delete) and redraw onto a war "
                "opponent (military.frontline_options -> military.frontline_create), or attack enemy provinces via "
                "military.order_options + military.attack."
            )
        return out

    if key == "frontline_options" and isinstance(out.get("options"), list):
        war_plan_entries = ((((state or {}).get("strategic_plan") or {}).get("current_plan") or {}).get("war_plan") or [])
        planned_war_tags = set()
        for wp in war_plan_entries:
            if isinstance(wp, dict):
                if wp.get("target_tag"):
                    planned_war_tags.add(str(wp["target_tag"]).upper())
                for et in (wp.get("expected_enemies") or []):
                    if et:
                        planned_war_tags.add(str(et).upper())
        assigned_by_sec = {}
        for a in ((((state or {}).get("military") or {}).get("armies") or {}).get("targets") or []):
            if not isinstance(a, dict):
                continue
            for r in ((a.get("frontline_roots") or {}).get("orders") or []):
                if isinstance(r, dict) and r.get("front_ref") is not None:
                    assigned_by_sec.setdefault((r.get("front_ref"), r.get("section")), []).append(a.get("index"))
        loc_entries = _loc_entries(state)
        meta_root = map_and_tree_intel._resolve_game_root(None)
        prov_meta = (map_and_tree_intel.load_map_metadata(str(meta_root) if meta_root else "") or {}).get("provinces") or {}
        rt_map_provs = {
            p.get("id"): p for p in (((state or {}).get("map") or {}).get("provinces") or [])
            if isinstance(p, dict) and isinstance(p.get("id"), int)
        }
        div_at_prov = {}
        for u in (((state or {}).get("military") or {}).get("units") or []):
            if isinstance(u, dict) and isinstance(u.get("province"), int):
                div_at_prov[u["province"]] = div_at_prov.get(u["province"], 0) + 1
        new_opts = []
        for o in out["options"]:
            if not isinstance(o, dict):
                new_opts.append(o)
                continue
            oc = dict(o)
            provs = oc.get("provinces") if isinstance(oc.get("provinces"), list) else []
            oc["province_count"] = len(provs)
            oc["already_assigned_armies"] = list(assigned_by_sec.get((oc.get("front_ref"), oc.get("section")), ()))
            oc["already_covered"] = bool(oc["already_assigned_armies"])
            oc["suggested_armies"] = max(1, (len(provs) + 7) // 8)
            oc["own_divisions_present"] = sum(div_at_prov.get(p, 0) for p in provs if isinstance(p, int))
            snames = []
            for p in provs:
                if not isinstance(p, int):
                    continue
                sid = (rt_map_provs.get(p) or {}).get("s") or (prov_meta.get(p) or {}).get("state_id")
                sname = _loc_get(loc_entries, f"STATE_{sid}") if sid else None
                if not sname:
                    sname = (prov_meta.get(p) or {}).get("state_name")
                if sname and sname not in snames:
                    snames.append(sname)
            if snames:
                oc["state_names"] = snames[:8]
            if provs:
                try:
                    import theater_map as _tm_opt
                    cdir = _tm_opt.classify_provinces_direction(provs, state)
                    if cdir:
                        oc["compass_direction"] = cdir
                except Exception:
                    pass
            ctrls_in = oc.get("land_adjacent_controllers") if isinstance(oc.get("land_adjacent_controllers"), list) else []
            ctrls_out = []
            for c in ctrls_in:
                if not isinstance(c, dict):
                    continue
                cc = dict(c)
                cid = cc.get("country_id")
                tag_str = id_to_tag.get(cid)
                if tag_str:
                    cc["tag"] = tag_str
                rel = _rel(cid)
                if rel == "neutral" and tag_str and tag_str.upper() in planned_war_tags:
                    rel = "planned_war"
                cc["relation"] = rel
                ctrls_out.append(cc)
            oc["land_adjacent_controllers"] = ctrls_out
            war_e = sum(int(c.get("edge_count") or 0) for c in ctrls_out if c.get("relation") == "at_war")
            just_e = sum(int(c.get("edge_count") or 0) for c in ctrls_out if c.get("relation") == "justifying_war")
            plan_e = sum(int(c.get("edge_count") or 0) for c in ctrls_out if c.get("relation") in ("at_war", "justifying_war", "planned_war"))
            oc["war_edge_count"] = war_e
            oc["justifying_edge_count"] = just_e
            oc["planned_war_edge_count"] = plan_e
            if ctrls_out:
                prim = sorted(
                    ctrls_out,
                    key=lambda c: (
                        0 if c.get("relation") == "at_war" else (1 if c.get("relation") == "justifying_war" else (2 if c.get("relation") == "planned_war" else 3)),
                        -int(c.get("edge_count") or 0),
                        int(c.get("country_id") or 0),
                    ),
                )[0]
                oc["primary_controller_id"] = prim.get("country_id")
                oc["primary_controller_tag"] = prim.get("tag")
                oc["primary_relation"] = prim.get("relation")
            new_opts.append(oc)
        out["options"] = new_opts
        import campaign_guards as cg
        real_ids = cg.real_enemy_ids(state or {})
        for oc in new_opts:
            if isinstance(oc, dict):
                oc["faces_real_enemy"] = any(
                    int(c.get("country_id") or 0) in real_ids for c in (oc.get("land_adjacent_controllers") or []) if isinstance(c, dict)
                )
        out["frontline_rule"] = (
            "Frontlines may only be drawn toward real enemies (at war, war_plan target/expected_enemies, justification target); "
            "options with faces_real_enemy=false are rejected (FRONTLINE_TARGET_NOT_REAL_ENEMY). Armies with no real-enemy border stay in reserve."
        )
        out["recommended_wartime_options"] = [
            o["index"]
            for o in sorted(
                (x for x in new_opts if isinstance(x, dict) and x.get("war_edge_count", 0) > 0 and x.get("index") is not None),
                key=lambda x: (1 if x.get("already_assigned_armies") else 0, -int(x.get("province_count") or 0), -int(x.get("war_edge_count") or 0), int(x["index"])),
            )
        ]
        uncovered_war = [
            {"index": o.get("index"), "provinces": o.get("province_count"), "states": o.get("state_names", []), "suggested_armies": o.get("suggested_armies", 1)}
            for o in new_opts
            if isinstance(o, dict) and o.get("war_edge_count", 0) > 0 and not o.get("already_assigned_armies")
        ]
        if uncovered_war:
            out["uncovered_wartime_options"] = uncovered_war
            out["allocation_advice"] = (
                f"Priority: assign armies to uncovered wartime sector(s) {uncovered_war} FIRST! "
                "Do NOT stack multiple armies on a small covered pocket while other wartime states have 0 armies."
            )
        out["recommended_prewar_options"] = [
            o["index"]
            for o in sorted(
                (x for x in new_opts if isinstance(x, dict) and x.get("index") is not None and x.get("faces_real_enemy")),
                key=lambda x: (
                    0 if x.get("justifying_edge_count", 0) > 0 else (1 if x.get("planned_war_edge_count", 0) > 0 else 2),
                    1 if x.get("already_assigned_armies") else 0,
                    -int(x.get("justifying_edge_count") or 0),
                    -int(x.get("planned_war_edge_count") or 0),
                    -int(x.get("edge_count") or 0),
                    int(x["index"]),
                ),
            )[:6]
        ]
        return out
    return out


def _digest_cached_options(state):
    cached = {}
    for key in CACHED_OPTION_KEYS:
        if key not in state:
            continue
        cached[key] = enrich_cached_option_payload(key, state[key], state)
    return cached


def _build_base_meta(state, snap):
    """Build common digest metadata header without static allowed_operations."""
    actions_cap = (snap.get("capabilities") or {}).get("actions") or {}
    meta = {
        "world": (snap.get("world") or {}).get("incarnation"),
        "action_revision": snap.get("action_revision"),
        "paused": (snap.get("time") or {}).get("paused"),
        "date": _date_info(snap),
        "country": _country_info(state),
        "capture_scope": state.get("capture_scope", "full"),
    }
    if "strategic_plan" in state:
        meta["strategic_plan"] = strategic_planner.compact_plan_meta(state)
    if actions_cap.get("available") is False:
        meta["capability_lock_reason"] = actions_cap.get("reason") or "CAPABILITY_LOCKED"
    return meta


def _build_digest_domains(
    state,
    prev_state,
    *,
    wanted,
    explicit,
    max_units,
    max_research_candidates,
    max_construction_locations,
    slim,
):
    """Build domain summaries and national-status alerts without duplicating logic."""
    snap = state["snapshot"]
    actions_cap = (snap.get("capabilities") or {}).get("actions") or {}
    loc_map = _loc_entries(state)
    prev_ref = prev_state or {}
    domains = {}
    if "research" in wanted and "research" in state:
        domains["research"] = _digest_research(
            state.get("research"), prev_ref.get("research"),
            force_candidates=explicit, max_candidates=max_research_candidates, slim=slim, loc_map=loc_map, snapshot=snap,
        )
    if "focus" in wanted and "focus" in state:
        domains["focus"] = _digest_focus(
            state.get("focus"), prev_ref.get("focus"), force_candidates=explicit, slim=slim, loc_map=loc_map,
        )
        if isinstance(domains["focus"], dict) and "strategic_plan" in state:
            watched = map_and_tree_intel.compute_watched_focuses(state)
            if watched:
                domains["focus"]["watched_focuses"] = watched[:6]
    if "construction" in wanted and "construction" in state:
        domains["construction"] = _digest_construction(
            state.get("construction"), prev_ref.get("construction"),
            force_details=explicit, max_locations=max_construction_locations, slim=slim,
        )
    if "production" in wanted and "production" in state:
        domains["production"] = _digest_production(
            state.get("production"), prev_ref.get("production"), force_details=explicit, slim=slim, loc_map=loc_map,
        )
    if "military" in wanted and "military" in state:
        domains["military"] = _digest_military(
            state.get("military"), max_units=max_units, slim=slim, force_details=explicit, state=state,
        )
        dip_s = (state.get("politics") or {}).get("diplomacy") or {}
        war_opponents = bot_strategy.extract_war_opponents(dip_s)
        if isinstance(domains["military"], dict):
            b_tot, b_win, b_lose = domains["military"].pop("_battle_counts", (0, 0, 0))
            if war_opponents:
                domains["military"]["war_opponents"] = war_opponents
            opp_detail = [
                {
                    "country_id": o.get("country_id"),
                    "tag": o.get("tag"),
                    **({"name": _loc_get(loc_map, o.get("tag"))} if o.get("tag") and _loc_get(loc_map, o.get("tag")) else {}),
                }
                for o in war_opponents if isinstance(o, dict)
            ]
            allies_in_war = [
                {
                    "country_id": a.get("country_id"),
                    "tag": a.get("tag"),
                    **({"name": _loc_get(loc_map, a.get("tag")) or a.get("name")} if (a.get("name") or (a.get("tag") and _loc_get(loc_map, a.get("tag")))) else {}),
                    "in_same_faction": bool(a.get("in_same_faction")),
                }
                for a in (dip_s.get("allies_in_war") or []) if isinstance(a, dict)
            ]
            fac_s = dip_s.get("faction") if isinstance(dip_s.get("faction"), dict) else {}
            fac_allies = [
                {
                    "country_id": m.get("country_id"),
                    "tag": m.get("tag"),
                    **({"name": _loc_get(loc_map, m.get("tag")) or m.get("name")} if (m.get("name") or (m.get("tag") and _loc_get(loc_map, m.get("tag")))) else {}),
                    **({"in_war": m.get("in_war")} if "in_war" in m else {}),
                }
                for m in (fac_s.get("members") or []) if isinstance(m, dict)
            ]
            domains["military"]["war"] = {
                "at_war": bool(domains["military"].get("at_war") or war_opponents),
                "opponents": [o.get("tag") or o.get("country_id") for o in war_opponents],
                **({"opponents_detail": opp_detail} if opp_detail else {}),
                **({"allies_in_war": allies_in_war} if allies_in_war else {}),
                **({"faction_allies": fac_allies} if fac_allies else {}),
                **({"callable_allies": dip_s["callable_allies"]} if dip_s.get("callable_allies") else {}),
                **({"pending_call_allies": dip_s["pending_call_allies"]} if dip_s.get("pending_call_allies") else {}),
                "battles": b_tot,
                "winning": b_win,
                "losing": b_lose,
            }
    if "inventory" in wanted and "inventory" in state:
        domains["inventory"] = _digest_inventory(state.get("inventory"), slim=slim and not explicit)
    if "politics" in wanted and "politics" in state:
        domains["politics"] = _digest_politics(
            state.get("politics"), prev_ref.get("politics"), force_details=explicit, slim=slim, snapshot=snap, loc_map=loc_map,
        )
        mkt_raw = state.get("market")
        if isinstance(domains.get("politics"), dict) and isinstance(mkt_raw, dict) and mkt_raw.get("available") is True:
            offers_raw = mkt_raw.get("offers") or []
            ma_raw = mkt_raw.get("market_access_targets") or []
            ll_raw = mkt_raw.get("lend_lease_targets") or []
            att_raw = mkt_raw.get("attache_targets") or []
            domains["politics"]["market"] = {
                "available": True,
                "purchase_supported": bool(mkt_raw.get("purchase_supported")),
                "offers_count": len(offers_raw),
                "accessible_offers_count": sum(1 for o in offers_raw if isinstance(o, dict) and o.get("has_access") is True),
                "market_access_targets_count": len(ma_raw),
                "lend_lease_targets_count": len(ll_raw),
                "attache_targets_count": len(att_raw),
                "active_buyer_contracts": mkt_raw.get("active_buyer_contracts", 0),
                "pending_buyer_requests": mkt_raw.get("pending_buyer_requests", 0),
            }
    if "events" in wanted and "events" in state:
        domains["events"] = _digest_events(state.get("events"))
    if "campaign" in wanted and "campaign" in state:
        domains["campaign"] = _digest_campaign(state.get("campaign"))
    if "cached_options" in wanted:
        cached = _digest_cached_options(state)
        if cached:
            domains["cached_options"] = cached
    if "bot_strategy" in wanted:
        if not (slim and not explicit and state.get("guard_mode") == "advisory"):
            raw_advice = bot_strategy.build_bot_advice(state)
            domains["bot_strategy"] = _slim_bot_strategy(raw_advice) if (slim and not explicit) else raw_advice
    if "world" in wanted and explicit:
        domains["world"] = world_intel.build_opening_world_intel(state)

    defeated = strategic_planner.detect_country_defeat(state, prev_state=prev_state)
    if defeated is not None:
        if isinstance(domains.get("events"), dict):
            domains["events"]["national_status_events"] = [defeated]
        if isinstance(domains.get("military"), dict) and domains["military"].get("unit_count") == 0:
            domains["military"]["defeated_notice"] = (
                defeated.get("summary") or "Player country capitulated / lost all divisions in war defeat."
            )

    if actions_cap.get("available") is False:
        cap_reason = actions_cap.get("reason") or "CAPABILITY_LOCKED"
        for d_name, d_val in domains.items():
            if not isinstance(d_val, dict):
                continue
            if d_val.get("available") is False:
                d_val["locked_by"] = cap_reason
                p_dom = prev_ref.get(d_name) if isinstance(prev_ref, dict) else None
                if isinstance(p_dom, dict) and p_dom.get("available") is not False:
                    lk = {}
                    if d_name == "military":
                        lk = {
                            "unit_count": len(p_dom.get("units") or []),
                            "at_war": bool((p_dom.get("war_context") or {}).get("at_war")),
                        }
                    elif d_name == "production":
                        lk = {
                            "mil_total": p_dom.get("military_factories"),
                            "mil_free": p_dom.get("available_military_factories"),
                        }
                    elif d_name == "construction":
                        lk = {
                            "civ_total": p_dom.get("civilian_factories"),
                            "civ_free": p_dom.get("available_civilian_factories"),
                        }
                    elif d_name == "politics":
                        lk = {"pp": _scaled_float(p_dom.get("political_power_raw"), p_dom.get("fixed_scale") or 100000, 2)}
                    if lk:
                        d_val["last_known"] = lk
            elif d_name == "military":
                raw_m = state.get("military") or {}
                locked_subs = [
                    sk for sk in ("supply", "supply_nodes", "air", "navy", "armies", "training")
                    if isinstance(raw_m.get(sk), dict) and raw_m[sk].get("available") is False
                ]
                if locked_subs:
                    d_val["locked_by"] = cap_reason
                    d_val["locked_subdomains"] = locked_subs
            elif d_name == "production":
                raw_p = state.get("production") or {}
                locked_subs = [
                    sk for sk in ("resources", "fuel", "trade")
                    if isinstance(raw_p.get(sk), dict) and raw_p[sk].get("available") is False
                ]
                if locked_subs:
                    d_val["locked_by"] = cap_reason
                    d_val["locked_subdomains"] = locked_subs

    return domains, defeated


def build_digest(
    state,
    prev_state=None,
    *,
    sections=None,
    max_units=80,
    max_research_candidates=64,
    max_construction_locations=40,
    slim=False,
    omit_unchanged_allowed_ops=False,
    prev_allowed_ops=None,
):
    """Build a compact structured state digest + turn diff from a full or checkpoint capture."""
    if not isinstance(state, dict) or not isinstance(state.get("snapshot"), dict):
        raise ValueError("STATE_SNAPSHOT_REQUIRED")
    if sections is not None:
        unknown = set(sections) - set(ALL_SECTIONS)
        if unknown:
            raise ValueError("UNKNOWN_DIGEST_SECTION:" + ",".join(sorted(unknown)))
        wanted = set(sections)
        explicit = True
    else:
        wanted = set(ALL_SECTIONS)
        explicit = False

    snap = state["snapshot"]
    actions_cap = (snap.get("capabilities") or {}).get("actions") or {}
    cur_allowed = actions_cap.get("allowed") or []
    prev_allowed = (
        ((((prev_state or {}).get("snapshot") or {}).get("capabilities") or {}).get("actions") or {}).get("allowed") or []
        if isinstance(prev_state, dict)
        else []
    )
    meta = _build_base_meta(state, snap)
    if omit_unchanged_allowed_ops:
        ref_allowed = prev_allowed_ops if prev_allowed_ops is not None else prev_allowed
        should_omit = bool(ref_allowed and list(ref_allowed) == list(cur_allowed))
    else:
        should_omit = bool(slim and prev_state is not None and prev_allowed and prev_allowed == cur_allowed)
    if should_omit:
        meta["allowed_operations_count"] = len(cur_allowed)
        meta["allowed_operations_unchanged"] = True
    else:
        meta["allowed_operations"] = cur_allowed

    domains, defeated = _build_digest_domains(
        state,
        prev_state,
        wanted=wanted,
        explicit=explicit,
        max_units=max_units,
        max_research_candidates=max_research_candidates,
        max_construction_locations=max_construction_locations,
        slim=slim,
    )

    alerts = _collect_alerts(state, domains, defeated=defeated)
    out = {
        "schema": "hoi4-agent-state-digest-v1",
        "digest_version": "1.2",
        "meta": meta,
        "alerts": alerts,
        "domains": {k: v for k, v in domains.items() if v is not None},
    }
    if isinstance(state.get("interruption"), dict):
        out["interruption"] = state["interruption"]
    if isinstance(state.get("action_outcome"), dict):
        out["action_outcome"] = state["action_outcome"]
    if prev_state is not None:
        out["diff"] = _compute_diff(prev_state, state)
    return out


def _compact_delta_alerts(alerts):
    """Keep all blocking signals/counts/hints in delta mode while stripping bulky reference lists."""
    if not isinstance(alerts, dict):
        return {}
    out = {}
    for k, v in alerts.items():
        if k == "defense_plan_due" and isinstance(v, dict):
            row = {dk: dv for dk, dv in v.items() if dk != "candidate_states"}
            cands = v.get("candidate_states")
            if isinstance(cands, list):
                row["candidate_states_count"] = len(cands)
            out[k] = row
        elif k == "unguarded_coastal_ports" and isinstance(v, dict):
            row = dict(v)
            ports = v.get("ports")
            if isinstance(ports, list) and len(ports) > 5:
                row["ports"] = ports[:5]
                row["ports_truncated"] = True
            en_route = v.get("en_route_ports")
            if isinstance(en_route, list) and len(en_route) > 5:
                row["en_route_ports"] = en_route[:5]
                row["en_route_ports_truncated"] = True
            out[k] = row
        elif k == "commander_trait_available" and isinstance(v, dict):
            row = dict(v)
            cmds = v.get("commanders")
            if isinstance(cmds, list):
                row["commanders"] = [
                    {**c, "traits": (c.get("traits") or [])[:3]} if isinstance(c, dict) else c
                    for c in cmds[:3]
                ]
            out[k] = row
        elif k == "empty_enemy_walkins" and isinstance(v, dict):
            row = dict(v)
            tgts = v.get("targets")
            if isinstance(tgts, list) and len(tgts) > 4:
                row["targets"] = tgts[:4]
            out[k] = row
        elif k == "unassigned_division_ids" and isinstance(v, list) and len(v) > 6:
            out[k] = v[:6]
            out["unassigned_division_ids_truncated"] = True
        else:
            out[k] = v
    return out


def build_delta_digest(
    state,
    prev_state=None,
    *,
    loop_warning=None,
    memory_summary=None,
):
    """Build an ultra-minimal delta digest omitting domain snapshots and static allowed_operations."""
    if not isinstance(state, dict) or not isinstance(state.get("snapshot"), dict):
        raise ValueError("STATE_SNAPSHOT_REQUIRED")
    snap = state["snapshot"]
    actions_cap = (snap.get("capabilities") or {}).get("actions") or {}
    cur_allowed = actions_cap.get("allowed") or []
    meta = _build_base_meta(state, snap)
    if isinstance(prev_state, dict):
        prev_allowed = (
            (((prev_state.get("snapshot") or {}).get("capabilities") or {}).get("actions") or {}).get("allowed") or []
        )
        if list(prev_allowed) != list(cur_allowed):
            prev_set = set(prev_allowed)
            cur_set = set(cur_allowed)
            meta["allowed_operations_changed"] = {
                "added": [op for op in cur_allowed if op not in prev_set],
                "removed": [op for op in prev_allowed if op not in cur_set],
            }

    domains, defeated = _build_digest_domains(
        state,
        prev_state,
        wanted=set(ALL_SECTIONS),
        explicit=False,
        max_units=80,
        max_research_candidates=16,
        max_construction_locations=8,
        slim=True,
    )
    alerts = _compact_delta_alerts(_collect_alerts(state, domains, defeated=defeated))
    out = {
        "schema": "hoi4-agent-state-digest-v1",
        "digest_version": "1.2",
        "detail": "delta",
        "meta": meta,
        "alerts": alerts,
        "diff": (_compute_diff(prev_state, state) or {}) if prev_state is not None else {},
    }
    if isinstance(state.get("interruption"), dict):
        out["interruption"] = state["interruption"]
    if isinstance(state.get("action_outcome"), dict):
        out["action_outcome"] = state["action_outcome"]
    if loop_warning:
        out["loop_warning"] = loop_warning
    if memory_summary:
        out["memory_summary"] = memory_summary
    return out


def _is_aid_popup(popup):
    if not isinstance(popup, dict) or not popup.get("can_accept"):
        return False
    blob = " ".join(
        str(popup.get(k) or "").lower()
        for k in ("kind", "title", "description", "source")
    )
    return any(
        tok in blob
        for tok in (
            "lend_lease",
            "lend-lease",
            "lendlease",
            "expeditionary",
            "volunteer",
            "military_aid",
            "military aid",
            "租借",
            "远征军",
            "志愿军",
            "军援",
            "援助",
        )
    )


def _collect_alerts(state, domains, *, defeated=None):
    alerts = {}
    if defeated is None:
        defeated = strategic_planner.detect_country_defeat(state)
    if isinstance(defeated, dict):
        alerts["country_capitulated"] = defeated
    actions_cap = (((state.get("snapshot") or {}).get("capabilities") or {}).get("actions") or {})
    if actions_cap.get("available") is False:
        cap_reason = actions_cap.get("reason") or "CAPABILITY_LOCKED"
        alerts["capability_locked"] = {
            "reason": cap_reason,
            "allowed": actions_cap.get("allowed") or [],
            "fix": (
                "Resolve pending_events via events.choose(event_id, option_index) first; all other actions are blocked until chosen."
                if cap_reason == "EVENT_CHOICE_ONLY"
                else "Only operations in allowed are currently available."
            ),
        }
    if isinstance(state.get("interruption"), dict):
        alerts["interruption"] = state["interruption"].get("code")
    ev = domains.get("events") or _digest_events(state.get("events"))
    if ev and ev.get("pending_count"):
        alerts["pending_events"] = [e.get("id") for e in ev.get("events", []) if isinstance(e, dict)]
    if ev and ev.get("popups"):
        alerts["pending_popups"] = [
            {
                "id": p.get("id"),
                "kind": p.get("kind"),
                "title": p.get("title"),
                **({"can_accept": True} if p.get("can_accept") else {}),
                **({"sender_tag": p.get("sender_tag")} if p.get("sender_tag") else {}),
            }
            for p in ev.get("popups", []) if isinstance(p, dict)
        ]
        acc_popups = [p for p in alerts["pending_popups"] if p.get("can_accept")]
        if acc_popups:
            alerts["diplomatic_popups_actionable"] = {
                "blocking": False,
                "popups": acc_popups[:6],
                "hint": (
                    "Diplomatic proposal popup(s) can be ACCEPTED via events.accept_popup(popup_id, 0) "
                    "or DECLINED via events.dismiss_popup(popup_id, 0) — do NOT blindly dismiss!"
                ),
            }
    pol = domains.get("politics")
    if isinstance(pol, dict):
        if isinstance(pol.get("peace"), dict) and pol["peace"].get("pending"):
            alerts["peace_conference_pending"] = True
            p_obj = pol["peace"]
            alerts["peace_conference_guide"] = {
                "blocking": True,
                "round": p_obj.get("round"),
                "score": p_obj.get("score"),
                "options_count": len(p_obj.get("options") or []),
                "hint": (
                    "Peace conference active! Call hoi4_calculate('peace_conference_optimizer') -> "
                    "peace.select_action(option_index, stackable_0_to_4) (or peace.select_take_state(target_country_id, state_id)) "
                    "-> peace.submit(0, 0) -> peace.done(0, 0)."
                ),
            }
        doc_obj = pol.get("doctrines") if isinstance(pol.get("doctrines"), dict) else {}
        if doc_obj.get("available") is True:
            u_grand = int(doc_obj.get("unlockable_grand") or 0)
            u_sub = int(doc_obj.get("unlockable_sub") or 0)
            if u_grand > 0 or u_sub > 0:
                alerts["doctrines_unlockable"] = {
                    "blocking": False,
                    "unlockable_grand": u_grand,
                    "unlockable_sub": u_sub,
                    "hint": (
                        "Doctrine XP ready to unlock doctrine(s)! Inspect hoi4_inspect_domain('politics', 'doctrines') "
                        "and call officer_corps.unlock_grand_doctrine / officer_corps.unlock_sub_doctrine."
                    ),
                }
        pp_val = pol.get("pp")
        raw_pol = state.get("politics") if isinstance(state.get("politics"), dict) else {}
        pol_scale = float(raw_pol.get("fixed_scale") or 100000)
        has_pp_spend = False
        if isinstance(pp_val, (int, float)):
            for law in (raw_pol.get("laws") or []):
                if isinstance(law, dict) and law.get("can_select") and not law.get("installed"):
                    c_val = float(law.get("cost_raw") or 0) / pol_scale if law.get("cost_raw") is not None else 0.0
                    if pp_val >= c_val:
                        has_pp_spend = True
                        break
            if not has_pp_spend:
                for adv in ((raw_pol.get("advisors") or {}).get("candidates") or []):
                    if isinstance(adv, dict) and adv.get("can_appoint") and not adv.get("installed"):
                        c_val = float(adv.get("political_power_cost_raw") or 0) / pol_scale
                        if pp_val >= c_val:
                            has_pp_spend = True
                            break
            if not has_pp_spend:
                for it in (raw_pol.get("ideas") or []):
                    if isinstance(it, dict) and it.get("can_select") and not it.get("installed") and it.get("currency") == "pp":
                        c_val = float(it.get("cost") if it.get("cost") is not None else (float(it.get("cost_raw") or 0) / pol_scale))
                        if pp_val >= c_val:
                            has_pp_spend = True
                            break
        if isinstance(pp_val, (int, float)) and pp_val >= 150 and has_pp_spend:
            alerts["high_unspent_pp"] = round(pp_val, 1)
            alerts["pp_calc_hint"] = (
                "SEVERE PP hoarding (>= 300 PP unspent with selectable laws/advisors/ideas)! "
                "Stop advancing time and spend PP immediately via hoi4_calculate('pp_scheduler') -> politics.select_law/appoint_advisor/select_idea."
                if pp_val >= 300
                else (
                    "PP >= 150 with changeable laws/advisors: call hoi4_calculate('pp_scheduler') "
                    "for optimal compounding unlock order."
                )
            )
        if isinstance(pp_val, (int, float)) and pp_val >= 1850:
            alerts["pp_near_cap"] = round(pp_val, 1)
    res = domains.get("research")
    if isinstance(res, dict) and res.get("idle_slots"):
        alerts["idle_research_slots"] = res["idle_slots"]
    if isinstance(res, dict) and res.get("research_calc_hint"):
        alerts["research_calc_hint"] = res["research_calc_hint"]
    if isinstance(res, dict) and isinstance(res.get("slots"), list):
        cur_year = (((state.get("snapshot") or {}).get("state") or {}).get("date") or {}).get("year")
        raw_sp_facs = (((state.get("research") or {}).get("special_projects") or {}).get("facilities") or [])
        has_nuclear_fac = any(
            isinstance(f, dict)
            and (
                "nuclear" in str(f.get("building") or "").lower()
                or any("nuclear" in str(sp_k).lower() for sp_k in (f.get("specializations") or []))
            )
            for f in raw_sp_facs
        )
        trapped_slots = []
        for s_row in res["slots"]:
            if not isinstance(s_row, dict) or not s_row.get("tech"):
                continue
            tkey = str(s_row.get("tech") or "").lower()
            ahead_d = s_row.get("ahead_days")
            est_d = s_row.get("est_days")
            is_nuc = ("atomic_research" in tkey) or ("nuclear" in tkey)
            severe_ahead = isinstance(ahead_d, (int, float)) and ahead_d >= 365
            slow_ahead = isinstance(ahead_d, (int, float)) and ahead_d > 0 and isinstance(est_d, (int, float)) and est_d >= 360
            early_nuc_trap = is_nuc and ((isinstance(cur_year, int) and cur_year < 1940) or not has_nuclear_fac)
            if severe_ahead or slow_ahead or early_nuc_trap:
                reasons = []
                if severe_ahead or slow_ahead:
                    reasons.append(f"ahead_days={int(ahead_d)}")
                if isinstance(est_d, (int, float)):
                    reasons.append(f"est_days={int(est_d)}")
                if early_nuc_trap:
                    reasons.append("1.20_nuclear_requires_nuclear_facility_and_special_projects")
                trapped_slots.append({
                    "slot": s_row.get("slot"),
                    "tech": s_row.get("tech"),
                    "ahead_days": ahead_d,
                    **({"est_days": est_d} if est_d is not None else {}),
                    "why": ", ".join(reasons),
                })
        if trapped_slots:
            alerts["research_ahead_of_time_trap"] = {
                "blocking": False,
                "slots": trapped_slots,
                "fix": (
                    "SEVERE research slot waste detected! NEVER stuff 400-1100d ahead-of-time techs just to avoid time.wait interruptions. "
                    "Replace ahead-of-time (>1yr) or early nuclear tech immediately via research.replace(slot, current_year_tech_id) "
                    "(industrial/electronics/current land-air first). In HOI4 1.20, atomic_research alone unlocks neither nuclear reactors nor bombs without a nuclear_facility + Special Projects."
                ),
            }
    if isinstance(res, dict) and res.get("tech_screen_open") and not res.get("idle_slots") and res.get("close_screen_available"):
        alerts["close_research_screen"] = True
    raw_sp = ((state.get("research") or {}).get("special_projects") or {})
    if isinstance(raw_sp, dict) and raw_sp.get("available") is True:
        raw_facs = raw_sp.get("facilities") or []
        raw_scis = raw_sp.get("scientists") or []
        idle_facs = [
            f.get("id") for f in raw_facs
            if isinstance(f, dict) and not f.get("has_active_project") and int(f.get("assigned_scientist_id") or 0) == 0
        ]
        idle_scis = [
            s.get("id") for s in raw_scis
            if isinstance(s, dict) and s.get("available") is True and not s.get("assigned")
        ]
        if idle_facs and idle_scis:
            alerts["unassigned_research_facilities"] = idle_facs
            alerts["unassigned_research_facilities_hint"] = (
                f"Staff idle Special Project facility {idle_facs[0]} with available scientist {idle_scis[0]} "
                f"via research.assign_scientist({idle_facs[0]}, {idle_scis[0]}) to accumulate breakthroughs."
            )
        ready_facs = [
            f for f in raw_facs
            if isinstance(f, dict) and not f.get("has_active_project") and int(f.get("assigned_scientist_id") or 0) > 0
        ]
        startable_projs = [
            {"index": p.get("index"), "key": p.get("key"), "specialization": p.get("specialization")}
            for p in (raw_sp.get("projects") or [])
            if isinstance(p, dict) and p.get("can_start") is True
        ]
        if ready_facs and startable_projs and raw_sp.get("start_project_supported") is True:
            alerts["special_project_startable"] = {
                "blocking": False,
                "facilities": [f.get("id") for f in ready_facs[:4]],
                "projects": startable_projs[:4],
                "hint": "Idle staffed research facility can start a Special Project via research.start_special_project(facility_id, project_index).",
            }
    foc = domains.get("focus")
    if isinstance(foc, dict) and foc.get("available") is not False and foc.get("current") is None:
        alerts["focus_idle"] = True
        alerts["focus_calc_hint"] = (
            "National Focus idle: call hoi4_calculate('focus_scheduler') "
            "for prerequisite closure and compounding-first ordering."
        )
    con = domains.get("construction")
    if isinstance(con, dict) and isinstance(con.get("civ_free"), int) and con["civ_free"] > 0:
        alerts["idle_civ_factories"] = con["civ_free"]
    prd = domains.get("production")
    if isinstance(prd, dict):
        if isinstance(prd.get("mil_free"), int) and prd["mil_free"] > 0:
            alerts["idle_mil_factories"] = prd["mil_free"]
        if isinstance(prd.get("dockyards_free"), int) and prd["dockyards_free"] > 0:
            alerts["idle_dockyards"] = {
                "blocking": False,
                "free_dockyards": prd["dockyards_free"],
                "hint": "Idle dockyards available! Queue convoys/ships via production.create_naval + production.assign_dockyards.",
            }
        if prd.get("resource_deficits"):
            alerts["resource_deficits"] = prd["resource_deficits"]
            sev_res = {k: v for k, v in prd["resource_deficits"].items() if isinstance(v, (int, float)) and v <= -8}
            if sev_res:
                alerts["severe_resource_deficit"] = {
                    "blocking": False,
                    "deficits": sev_res,
                    "hint": (
                        "SEVERE resource deficit (<= -8) is actively crushing military factory output! "
                        "Spending 1 civilian factory for +8 resources via trade.import saves far more military IC than building 1 civ — "
                        "do NOT ignore severe deficits; call hoi4_calculate('trade_roi') and import immediately."
                    ),
                }
            top_offers = ((prd.get("trade") or {}).get("top_offers") or [])
            matched_offers = [o for o in top_offers if o.get("resource") in prd["resource_deficits"]]
            if matched_offers:
                o0 = matched_offers[0]
                extra_syn = " (or build synthetic_refinery via construction.queue for rubber/oil)" if any(r in prd["resource_deficits"] for r in ("rubber", "oil")) else ""
                alerts["trade_import_opportunity"] = {
                    "blocking": False,
                    "recommended_offers": matched_offers[:4],
                    "hint": (
                        f"Fix resource deficit(s) via trade.import({o0.get('id')}, {o0.get('suggested_units')}) "
                        f"from {o0.get('seller_tag') or '?'} ({o0.get('resource')}){extra_syn}. "
                        "Call hoi4_calculate('trade_roi') to evaluate mil-saved-per-civ ROI and refinery payback."
                    ),
                }
        raw_prd = state.get("production") if isinstance(state.get("production"), dict) else {}
        if isinstance(raw_prd.get("trade"), dict) and raw_prd["trade"].get("contracts"):
            import economy_calculators as _ec
            _td = _ec.analyze_trade_contracts(state)
            if _td["shrunk_contracts"]:
                alerts["trade_contract_shortfall"] = {
                    "blocking": False,
                    "contracts": _td["shrunk_contracts"][:5],
                    "hint": (
                        "Exporter trade-law shrinkage or delivery shortfall detected! "
                        "Use suggested trade.modify / trade.cancel + switch to a healthy seller in trade.offers "
                        "so civilian factories are not wasted."
                    ),
                }
            if _td["cancel_candidates"]:
                alerts["trade_over_import"] = {
                    "blocking": False,
                    "contracts": _td["cancel_candidates"][:5],
                    "hint": (
                        "Surplus resource import(s) detected (balance >= 1 trade step with zero line shortfall)! "
                        "Use suggested trade.modify (partial shrink) or trade.cancel to reclaim idle civilian factories."
                    ),
                }
        unspent_mios = [
            {"index": m.get("id"), "key": m.get("key"), "points": m.get("available_trait_points")}
            for m in (raw_prd.get("mios") or [])
            if isinstance(m, dict) and int(m.get("available_trait_points") or 0) > 0
        ]
        if unspent_mios and raw_prd.get("mio_traits_supported") is True:
            alerts["mio_unspent_trait_points"] = {
                "blocking": False,
                "mios": unspent_mios[:5],
                "hint": "MIO(s) have unspent trait points! Inspect hoi4_inspect_domain('production', 'mio_traits') and call mio.unlock_trait(mio_index, trait_index).",
            }
        if raw_prd.get("mios_available") is True:
            has_cap_mio = any(
                isinstance(m, dict) and m.get("unlocked") is True and m.get("has_capacity") is True
                for m in (raw_prd.get("mios") or [])
            )
            if has_cap_mio:
                missing_mio_lines = [
                    {"line": ln.get("line"), "equipment": ln.get("equipment"), "factories": ln.get("active_factories") or ln.get("requested_factories")}
                    for ln in (raw_prd.get("lines") or [])
                    if isinstance(ln, dict)
                    and ln.get("mio_change_allowed") is True
                    and not ln.get("mio_key")
                    and ln.get("mio_id") in (None, "", "0000000000000000")
                    and int(ln.get("active_factories") or ln.get("requested_factories") or 0) >= 3
                ]
                if missing_mio_lines:
                    alerts["production_lines_missing_mio"] = {
                        "blocking": False,
                        "lines": missing_mio_lines[:6],
                        "hint": "Active military production line(s) have no MIO assigned! Assign a matching unlocked MIO via production.set_mio(line_index, mio_index).",
                    }
        raw_occ = state.get("occupation") if isinstance(state.get("occupation"), dict) else {}
        if raw_occ.get("available") is True:
            hot_occ = [
                {
                    "tag": c.get("tag"),
                    "country_id": c.get("country_id"),
                    "avg_resistance": c.get("avg_resistance"),
                    "avg_compliance": c.get("avg_compliance"),
                    "law": c.get("effective_law"),
                }
                for c in (raw_occ.get("occupied_countries") or [])
                if isinstance(c, dict) and (
                    float(c.get("avg_resistance") or 0.0) >= 25.0
                    or any(float(s.get("fulfillment_pct") or 100.0) < 85.0 for s in (c.get("states") or []) if isinstance(s, dict))
                )
            ]
            if hot_occ:
                alerts["occupation_resistance_alert"] = {
                    "blocking": False,
                    "countries": hot_occ[:5],
                    "hint": "Occupied territory resistance/garrison pressure detected. Call hoi4_calculate('occupation_garrison_optimizer') to optimize garrison template and occupation laws.",
                }
        raw_intel = state.get("intelligence") if isinstance(state.get("intelligence"), dict) else {}
        if raw_intel.get("available") is True:
            ag = raw_intel.get("agency") or {}
            if ag.get("created") is True and int(ag.get("free_operative_slots") or 0) > 0:
                alerts["free_operative_slots"] = {
                    "blocking": False,
                    "slots": int(ag.get("free_operative_slots") or 0),
                    "hint": "Intelligence agency has free operative slot(s)! Recruit via intelligence.recruit_operative(0, 0) and assign missions.",
                }
            cr = raw_intel.get("cryptology") or {}
            ready_ciphers = [
                {"country_id": t.get("country_id"), "tag": t.get("tag")}
                for t in (cr.get("targets") or [])
                if isinstance(t, dict) and t.get("can_activate_bonus") is True
            ]
            if ready_ciphers:
                alerts["cryptology_bonus_ready"] = {
                    "blocking": False,
                    "targets": ready_ciphers[:4],
                    "hint": "100% decrypted cipher(s) ready! Activate 30-day combat/invasion bonus via intelligence.activate_decryption(target_country_id, 0) right before an offensive.",
                }
        raw_pol = state.get("politics") if isinstance(state.get("politics"), dict) else {}
        raw_sa = raw_pol.get("subjects_autonomy") if isinstance(raw_pol.get("subjects_autonomy"), dict) else {}
        if raw_sa.get("available") is True:
            actionable_subjs = [
                {"country_id": s.get("country_id"), "tag": s.get("tag"), "can_annex": bool(s.get("can_annex")), "next_lower_state": s.get("next_lower_state"), "lower_pp_cost": s.get("lower_pp_cost")}
                for s in (raw_sa.get("subjects") or [])
                if isinstance(s, dict) and s.get("can_lower_autonomy") is True
            ]
            if actionable_subjs:
                alerts["subject_autonomy_actionable"] = {
                    "blocking": False,
                    "subjects": actionable_subjs[:5],
                    "hint": "Subject(s) ready to lower autonomy / annex! Call politics.change_subject_autonomy(subject_tag, 'lower').",
                }
        raw_res_entries = ((raw_prd.get("resources") or {}).get("entries") or [])
        surplus_by_res = {}
        for re_row in raw_res_entries:
            if isinstance(re_row, dict):
                rn = re_row.get("resource") or re_row.get("name")
                bal = re_row.get("balance")
                if rn and isinstance(bal, (int, float)) and bal >= 8:
                    surplus_by_res[rn] = bal
        redundant_contracts = [
            {
                "id": c.get("id"),
                "resource": c.get("resource"),
                "seller_tag": c.get("seller_tag"),
                "surplus": surplus_by_res.get(c.get("resource")),
            }
            for c in (((raw_prd.get("trade") or {}).get("contracts")) or [])
            if isinstance(c, dict) and c.get("id") and c.get("resource") in surplus_by_res
        ]
        if redundant_contracts:
            alerts["surplus_trade_contracts"] = {
                "blocking": False,
                "contracts": redundant_contracts[:4],
                "hint": "Active import contract(s) on surplus resources (>= +8). Cancel via trade.cancel(contract_id, 0) to free civilian factories.",
            }
        fuel_pct = prd.get("fuel_pct")
        fuel_net = prd.get("fuel_net_day")
        if isinstance(fuel_net, (int, float)) and fuel_net < 0:
            est_days = None
            raw_fuel = raw_prd.get("fuel") if isinstance(raw_prd.get("fuel"), dict) else {}
            try:
                if raw_fuel.get("stock_q15_raw") is not None and raw_fuel.get("daily_net_q15_raw") is not None:
                    net_q = int(raw_fuel["daily_net_q15_raw"])
                    if net_q < 0:
                        est_days = max(0, int(int(raw_fuel["stock_q15_raw"]) // (-net_q)))
            except (TypeError, ValueError):
                est_days = None
            if (isinstance(fuel_pct, (int, float)) and fuel_pct < 25.0) or (est_days is not None and est_days < 30):
                alerts["low_fuel_warning"] = {
                    "blocking": False,
                    "fuel_pct": fuel_pct,
                    "fuel_net_day": fuel_net,
                    **({"est_days_remaining": est_days} if est_days is not None else {}),
                    "hint": "Fuel reserves draining! Import oil via trade.import, build synthetic_refinery/fuel_silo via construction.queue, or stop air/army training.",
                }
    raw_tr_q = (((state.get("military") or {}).get("training") or {}).get("queue")) or []
    if isinstance(raw_tr_q, list) and len(raw_tr_q) >= 3:
        single_by_tmpl = {}
        for g in raw_tr_q:
            if isinstance(g, dict) and len(g.get("lines") or []) == 1 and int(g.get("series") or 1) == 1:
                tk = g.get("template_id") or g.get("template") or "unknown"
                single_by_tmpl[tk] = single_by_tmpl.get(tk, 0) + 1
        frag = {str(k): v for k, v in single_by_tmpl.items() if v >= 3}
        if frag:
            alerts["fragmented_training_queue"] = {
                "blocking": False,
                "single_division_rows_by_template": frag,
                "hint": "Avoid stacking separate 1/1 single-division training rows! Use military.train(template, province, count=N, series=M) to queue N parallel divisions cleanly in ONE row.",
            }
    mil = domains.get("military")
    if isinstance(mil, dict):
        import campaign_guards as cg
        if (mil.get("unassigned_unit_count") or 0) > 0:
            alerts["unassigned_divisions"] = mil["unassigned_unit_count"]
            raw_units = ((state.get("military") or {}).get("units") or [])
            ids = [
                u.get("id") for u in raw_units
                if isinstance(u, dict) and u.get("id") and not ((u.get("exercise") or {}).get("army") or {}).get("id")
            ]
            if ids:
                alerts["unassigned_division_ids"] = ids[:40]
                moving = [u.get("id") for u in raw_units if isinstance(u, dict) and u.get("id") in set(ids) and not cg.unit_stationary(u)]
                if moving:
                    alerts["unassigned_divisions_moving"] = {
                        "ids": moving[:24],
                        "hint": "Moving/in-combat divisions cannot join an army; military.cancel(unit=...) first (military.army_fill does this automatically).",
                    }
        if isinstance(mil.get("armies"), dict):
            idle_uncov = cg.find_idle_armies_while_war_uncovered(state)
            missing_front = cg.find_armies_missing_real_frontline(state)
            if idle_uncov:
                alerts["armies_missing_frontline"] = {
                    "blocking": True,
                    "armies": missing_front,
                    "idle_armies": idle_uncov["idle_armies"],
                    "uncovered_sectors": [
                        {"states": s.get("state_names"), "enemies": s.get("enemies"), "provinces": s.get("province_count")}
                        for s in idle_uncov["uncovered_sectors"]
                    ],
                    "hint": (
                        "At war with uncovered wartime front sector(s)! Assign each idle army via "
                        "hoi4_macro(macro='cover_wartime_frontlines', params={'army_indices': [...]}) "
                        "or military.frontline_options(army) -> frontline_create; "
                        "call hoi4_calculate('frontline_allocator') for optimal division splits per sector."
                    ),
                }
            elif missing_front:
                alerts["armies_missing_frontline"] = missing_front
        try:
            neutral = cg.find_neutral_frontlines(state)
            if neutral:
                alerts["neutral_frontlines"] = {
                    "armies": neutral,
                    "blocking": False,
                    "hint": "Frontlines face neutral borders rather than active enemies; keep for deterrence/guarding or reassign via military.frontline_delete/create.",
                }
            from episode import _supply_reserve_exempt
            no_order = cg.find_divisions_missing_order(state, exempt=_supply_reserve_exempt(state))
            if no_order:
                alerts["divisions_without_orders"] = no_order
            no_order_ns = cg.find_divisions_without_order_non_stationary(state, exempt=_supply_reserve_exempt(state))
            if no_order_ns:
                alerts["divisions_without_orders_moving_or_combat"] = {
                    "blocking": False,
                    "armies": no_order_ns,
                    "hint": "Unordered divisions currently moving or in combat cannot run plan_assign directly: call military.cancel(unit=...) for moving ones, or military.order_options+move if retreating from combat.",
                }
            over = cg.find_armies_over_cap(state)
            if over:
                actionable_over = cg.find_actionable_over_cap_armies(state)
                alerts["armies_over_commander_cap"] = {
                    "blocking": bool(actionable_over),
                    "armies": actionable_over or over,
                    "hint": (
                        "Commander capacity exceeded (combat penalties apply)! Move excess divisions via "
                        "military.army_assign(0, <target_army>, unit=...) into an army with free_slots, "
                        "or if no free slots remain split with military.army_split_half(<army>, 0)."
                    ),
                }
            grp = cg.find_armies_without_group(state)
            if grp:
                alerts["army_group_required"] = grp
            allies = cg.find_callable_allies(state)
            if allies:
                alerts["callable_allies_not_called"] = {
                    "blocking": False,
                    "allies": allies,
                    "hint": "Eligible allies can be called via diplomacy.call_ally(ally_country_id, enemy_country_id); keeping puppets/allies out can also be strategic.",
                }
            evs = cg.pending_event_choices(state)
            if evs:
                alerts["pending_event_choices"] = evs[:4]
            terr = ((state.get("strategic_plan") or {}).get("territory") or {})
            if isinstance(terr, dict) and terr.get("pending_review"):
                alerts["territory_lost"] = {"lost": (terr.get("lost") or [])[:24], "since": terr.get("since_date")}
            def_due = cg.find_defense_plan_due(state)
            if def_due:
                def_due_slim = {k: v for k, v in def_due.items() if k != "candidate_states"}
                if isinstance(def_due.get("candidate_states"), list):
                    def_due_slim["candidate_states_count"] = len(def_due["candidate_states"])
                    def_due_slim["sample_states"] = [[s.get("id"), s.get("name")] for s in def_due["candidate_states"][:5] if isinstance(s, dict)]
                alerts["defense_plan_due"] = {
                    "blocking": True,
                    **def_due_slim,
                    "hint": (
                        "Monthly (30d) defense-state selection required: call hoi4_inspect_domain('military', 'defense') "
                        "and hoi4_plan(action='update', guarded_states=[...])."
                    ),
                }
            def_plan = ((state.get("strategic_plan") or {}).get("defense_plan") or {})
            if isinstance(def_plan, dict) and def_plan.get("dropped_states"):
                alerts["defense_states_dropped_non_contiguous"] = def_plan["dropped_states"]
            if isinstance(terr, dict) and terr.get("unguarded_lost"):
                alerts["unguarded_territory_lost"] = {"blocking": False, "count": len(terr["unguarded_lost"]), "recent": terr["unguarded_lost"][-6:]}
            unguarded_ports = cg.find_unguarded_coastal_ports(state)
            if unguarded_ports:
                alerts["unguarded_coastal_ports"] = unguarded_ports
            try:
                import theater_map as _tm_alert
                imb = _tm_alert.find_spatial_imbalance_alert(state)
                if imb:
                    alerts["spatial_imbalance"] = imb
            except Exception:
                pass
        except Exception:
            pass
        raw_trn = ((state.get("military") or {}).get("training") or {})
        ready_deploy = _collect_deploy_ready_lines(raw_trn, limit=8)
        mil_trn_dig = mil.get("training") if isinstance(mil.get("training"), dict) else None
        if mil_trn_dig is not None and "deploy_ready" in mil_trn_dig and not mil_trn_dig.get("deploy_ready"):
            ready_deploy = []
        if ready_deploy:
            alerts["undeployed_divisions_ready"] = ready_deploy[:8]
        if mil.get("commander_warnings"):
            alerts["commanders_status_warnings"] = mil["commander_warnings"]
        if mil.get("frontline_gaps"):
            alerts["frontline_gaps"] = mil["frontline_gaps"]
        if mil.get("supply_overload"):
            alerts["frontline_supply_overload"] = mil["supply_overload"]
        if mil.get("supply_refill"):
            alerts["frontline_supply_refill_ready"] = _normalize_supply_refill_alert(mil["supply_refill"])
        if mil.get("battles"):
            alerts["active_battles"] = len(mil["battles"])
        if mil.get("in_combat"):
            alerts["units_in_combat"] = mil["in_combat"]
        if mil.get("low_org_count"):
            alerts["low_org_count"] = mil["low_org_count"]
        raw_mil = state.get("military") if isinstance(state.get("military"), dict) else {}
        # Surface assignable commander trait slots (glowing '+' icon in HOI4 UI) for ACTIVE field commanders/marshals!
        raw_cmdrs_blk = raw_mil.get("commanders") if isinstance(raw_mil.get("commanders"), dict) else {}
        if raw_cmdrs_blk.get("available") is True:
            army_idx_by_id = {
                a.get("id"): a.get("index")
                for a in (((raw_mil.get("armies") or {}).get("targets")) or [])
                if isinstance(a, dict) and a.get("id") and a.get("index") is not None
            }
            group_idx_by_leader = {
                g.get("leader_ref"): g.get("index")
                for g in (((raw_mil.get("army_groups") or {}).get("targets")) or [])
                if isinstance(g, dict) and g.get("leader_ref") and g.get("leader_ref") != "0000000000000000"
            }
            cur_cp = raw_mil.get("command_power")
            ready_trait_cmdrs = []
            for c in (raw_cmdrs_blk.get("targets") or []):
                if not isinstance(c, dict):
                    continue
                ldr = c.get("leader") if isinstance(c.get("leader"), dict) else {}
                slots = int(c.get("available_trait_slots") or ldr.get("available_trait_slots") or 0)
                if slots <= 0:
                    continue
                a_ref = ldr.get("assigned_army_ref")
                a_idx = army_idx_by_id.get(a_ref) if a_ref else None
                ag_idx = group_idx_by_leader.get(ldr.get("id")) if ldr.get("id") else None
                # Skip idle unassigned commanders (e.g. advisors not commanding any active army/group) to prevent noise!
                if a_idx is None and ag_idx is None:
                    continue
                t_cost = c.get("trait_cp_cost") if c.get("trait_cp_cost") is not None else ldr.get("trait_cp_cost")
                if t_cost is None:
                    t_cost = 15.0
                l_traits = c.get("learnable_traits") or ldr.get("learnable_traits") or []
                affordable_traits = []
                for t in l_traits:
                    if not isinstance(t, dict):
                        continue
                    if t.get("affordable") is False:
                        continue
                    if t.get("affordable") is None and isinstance(cur_cp, (int, float)) and float(cur_cp) < float(t_cost):
                        continue
                    if t.get("key") or t.get("index") is not None:
                        affordable_traits.append({"index": t.get("index"), "key": t.get("key")})
                if not affordable_traits:
                    continue
                ready_trait_cmdrs.append({
                    "commander_index": c.get("index"),
                    "name": clean_text(ldr.get("name")),
                    **({"army_index": a_idx} if a_idx is not None else {}),
                    **({"army_group_index": ag_idx} if ag_idx is not None else {}),
                    "slots": slots,
                    "trait_cp_cost": t_cost,
                    "traits": affordable_traits[:5],
                })
            if ready_trait_cmdrs:
                ready_trait_cmdrs.sort(key=lambda r: (0 if r.get("army_index") is not None else 1, -r["slots"], r.get("commander_index") or 999))
                alerts["commander_trait_available"] = {
                    "blocking": False,
                    "commanders": ready_trait_cmdrs[:5],
                    "hint": (
                        "Active field commander(s) have assignable trait slot(s) and affordable learnable trait(s)! "
                        "Call military.leader_learn_trait(parameter=<commander_index>, secondary=<trait_index_or_key>) "
                        "to boost army combat stats immediately."
                    ),
                }
        # Surface confirmed-empty adjacent enemy walk-ins / VPs directly in alerts (visible even in delta mode!)
        wi_list = [w for w in (mil.get("walkin_vp_opportunities") or []) if isinstance(w, dict) and w.get("empty_confirmed")]
        if wi_list:
            alerts["empty_enemy_walkins"] = {
                "blocking": False,
                "targets": [
                    {
                        "target": w.get("target"),
                        "vp": w.get("vp", 0),
                        **({"state_name": w.get("state_name")} if w.get("state_name") else {}),
                        "units": (w.get("units") or [])[:3],
                    }
                    for w in wi_list[:5]
                ],
                "hint": (
                    "Adjacent enemy province(s) have 0 visible enemy divisions! Snipe immediately via "
                    "hoi4_macro('tactical_strike_or_exploit', {'target_province': <target>, 'mode': 'auto', 'max_units': 2}) "
                    "to grab empty tiles/VPs and collapse enemy fronts fast."
                ),
            }
        at_war_now = bool(cg.at_war_ids(state))
        if at_war_now:
            raw_air = raw_mil.get("air") if isinstance(raw_mil.get("air"), dict) else {}
            if raw_air.get("available") is True:
                all_wings = [w for w in (raw_air.get("wings") or []) if isinstance(w, dict)]
                idle_wings = [
                    w for w in all_wings
                    if not w.get("training")
                    and (not (w.get("assigned_region") or w.get("region")) or int(w.get("mission_mask") or 0) == 0)
                ]
                if idle_wings:
                    alerts["idle_air_wings"] = {
                        "blocking": False,
                        "idle_count": len(idle_wings),
                        "total_wings": len(all_wings),
                        "sample_wing_ids": [w.get("id") for w in idle_wings[:4] if w.get("id")],
                        "hint": "At war with idle air wing(s)! Inspect hoi4_inspect_domain('military', 'air') -> air.region_options -> air.assign_region + air.mission_enable.",
                    }
            raw_navy = raw_mil.get("navy") if isinstance(raw_mil.get("navy"), dict) else {}
            if raw_navy.get("available") is True:
                all_fleets = [f for f in (raw_navy.get("fleets") or []) if isinstance(f, dict)]
                idle_fleets = [
                    f for f in all_fleets
                    if not (f.get("regions") or [])
                    and all(int(tf.get("mission_type", tf.get("mission", 0)) or 0) == 0 for tf in (f.get("task_forces") or []) if isinstance(tf, dict))
                ]
                if idle_fleets:
                    alerts["idle_navy_fleets"] = {
                        "blocking": False,
                        "idle_count": len(idle_fleets),
                        "total_fleets": len(all_fleets),
                        "sample_fleet_ids": [f.get("id") for f in idle_fleets[:4] if f.get("id")],
                        "hint": "At war with idle navy fleet(s)! Inspect hoi4_inspect_domain('military', 'navy') -> navy.fleet_region_options -> navy.add_fleet_region + navy.set_mission.",
                    }
        high_attrition = [
            u.get("id") for u in (raw_mil.get("units") or [])
            if isinstance(u, dict)
            and int((((u.get("logistics") or {}).get("attrition") or {}).get("native_current_ratio_raw") or 0)) >= 5000
        ]
        low_sup_cnt = int(mil.get("low_supply_count") or 0)
        if low_sup_cnt > 0 or alerts.get("frontline_supply_overload") or high_attrition:
            raw_sn = raw_mil.get("supply_nodes") if isinstance(raw_mil.get("supply_nodes"), dict) else {}
            if raw_sn.get("available") is True:
                upg_hubs = [
                    {"province": n.get("province"), "motorization_level": int(n.get("motorization_level") or 0)}
                    for n in (raw_sn.get("nodes") or [])
                    if isinstance(n, dict) and n.get("can_set_motorization") is True and int(n.get("motorization_level") or 0) < 2
                ]
                if upg_hubs:
                    alerts["supply_motorization_opportunity"] = {
                        "blocking": False,
                        "low_supply_units": low_sup_cnt,
                        "high_attrition_units": len(high_attrition),
                        "upgradeable_hubs": upg_hubs[:6],
                        "hint": (
                            "Supply pressure/attrition detected! Motorize nearby hubs via "
                            "supply.set_motorization(province, 1|2) (or build infrastructure via construction.queue), "
                            "and call hoi4_calculate('frontline_allocator') for sector supply caps and hub priorities."
                        ),
                    }
        try:
            from episode import find_unassigned_commander_blockers

            unled_info = find_unassigned_commander_blockers(state)
            if unled_info:
                alerts["unassigned_commanders"] = unled_info
        except Exception:
            pass
        over_cap = [
            {"group": g.get("index"), "armies": g.get("army_count"), "max_armies": g.get("max_armies")}
            for g in ((mil.get("army_groups") or {}).get("targets") or [])
            if isinstance(g, dict) and g.get("over_cap")
        ]
        if over_cap:
            alerts["army_groups_over_cap"] = {
                "groups": over_cap,
                "hint": "Allowed by the game but STRONGLY NOT RECOMMENDED (command penalties): create another army group "
                        "with its own Field Marshal or move armies out until army_count <= max_armies.",
            }
        army_rows = [
            a for a in ((mil.get("armies") or {}).get("targets") or [])
            if isinstance(a, dict) and isinstance(a.get("members"), int)
        ]
        if len(army_rows) >= 2:
            sizes = [a["members"] for a in army_rows]
            spare = [
                {"army": a.get("index"), "members": a["members"], "max": a.get("max_divisions"), "free_slots": a.get("free_slots")}
                for a in army_rows if (a.get("free_slots") or 0) >= 4
            ]
            crowded = any(a.get("overloaded") for a in army_rows)
            if spare and (crowded or max(sizes) - min(sizes) >= 8):
                alerts["army_imbalance"] = {
                    "armies_with_free_slots": spare[:8],
                    "hint": "Some armies have spare command slots while others are full/overloaded; rebalance divisions "
                            "(military.army_assign) so every front is staffed evenly.",
                }
        raw_trn = raw_mil.get("training") if isinstance(raw_mil.get("training"), dict) else {}
        dig_trn = mil.get("training") if isinstance(mil.get("training"), dict) else {}
        army_xp_val = dig_trn.get("army_xp")
        if army_xp_val is None and raw_trn.get("army_xp_raw") is not None:
            army_xp_val = _scaled_float(raw_trn.get("army_xp_raw"), raw_trn.get("army_xp_scale") or 100000, 1)
        if isinstance(army_xp_val, (int, float)) and not isinstance(army_xp_val, bool) and float(army_xp_val) >= 30.0:
            alerts["army_xp_template_ready"] = {
                "blocking": False,
                "army_xp": round(float(army_xp_val), 1),
                "hint": (
                    f"Army XP ({float(army_xp_val):.1f}) is ready for division template upgrades: "
                    "call hoi4_calculate('template_optimizer', {'terrain': 'mixed', 'role': 'infantry_hold'}) "
                    "for XP-bounded battalion/support recommendations."
                ),
            }
    inv_d = domains.get("inventory")
    if isinstance(inv_d, dict) and inv_d.get("deficits"):
        eq_defs = [
            {k: d[k] for k in ("archetype", "deficit", "daily_prod", "daily_bal", "days_to_fill") if k in d}
            for d in inv_d["deficits"][:8]
        ]
        alerts["equipment_deficits"] = eq_defs
        severe_eq = [
            d for d in eq_defs
            if (d.get("deficit") or 0) >= 2000
            and ((d.get("daily_bal") is not None and d["daily_bal"] <= 0) or (d.get("days_to_fill") is not None and d["days_to_fill"] > 180))
        ]
        if severe_eq:
            alerts["severe_equipment_deficit_hint"] = (
                f"Severe chronic equipment deficit ({', '.join(d['archetype'] for d in severe_eq[:3])}): "
                "call hoi4_calculate('production_allocator') for optimal integer factory allocation, "
                "shift mil factories via production.assign, cancel non-urgent civ queue via construction.cancel to build arms_factory, "
                "or lighten/consolidate divisions via military.unit_change_template / military.unit_disband."
            )
    try:
        from episode import collect_blocking_pre_wait_gates
        blocking_gates = collect_blocking_pre_wait_gates(state)
        if len(blocking_gates) >= 2:
            alerts["all_blocking_gates"] = [g["code"] for g in blocking_gates]
    except Exception:
        pass
    if "strategic_plan" in state:
        sched = strategic_planner.evaluate_plan_schedules(state)
        if sched["due"]:
            alerts["strategic_plan_due"] = sched["due"]
        recent_pp_trigs = (((state.get("strategic_plan") or {}).get("pp_telemetry") or {}).get("recently_triggered") or [])
        if recent_pp_trigs:
            alerts["pp_trigger_reached"] = recent_pp_trigs
        try:
            import plan_guard

            unready_prewar = plan_guard.find_unready_prewar_borders(state)
            if unready_prewar:
                alerts["prewar_border_unready"] = unready_prewar
        except Exception:
            pass
        brief = (state.get("strategic_plan") or {}).get("briefing") or {}
        if isinstance(brief, dict) and brief.get("unread"):
            alerts["briefing_unread"] = brief.get("last_period")

    try:
        import hoi4_calculators as _hc_rec

        rec_calcs = _hc_rec.recommend_calculators_for_state(state, max_items=3)
        if rec_calcs:
            alerts["recommended_calculators"] = rec_calcs
    except Exception:
        pass
    due_ms = state.get("_memory_due_milestones")
    if isinstance(due_ms, list) and due_ms:
        alerts["schedule_milestones_due"] = {
            "blocking": False,
            "count": len(due_ms),
            "milestones": due_ms[:6],
            "hint": "Calculator schedule milestone(s) due soon or overdue; review hoi4_calculate or hoi4_memory.",
        }
    if state.get("guard_mode") == "advisory":
        for a_key, a_val in alerts.items():
            if a_key in ("country_capitulated", "pending_events"):
                continue
            if a_key == "capability_locked" and isinstance(a_val, dict) and a_val.get("reason") == "EVENT_CHOICE_ONLY":
                continue
            if isinstance(a_val, dict) and "blocking" in a_val:
                a_val["blocking"] = False
    return alerts


def _units_listing(state, payload, q, cap):
    """Paged/filtered own-division listing: units, units:page:N, units:unassigned, units:moving, units:no_order, units:army:<idx>."""
    import campaign_guards as cg
    units = [u for u in (payload.get("units") or []) if isinstance(u, dict)]
    army_by_id = {a.get("id"): a.get("index") for a in ((payload.get("armies") or {}).get("targets") or []) if isinstance(a, dict)}
    parts = q.split(":")
    page = 0
    flt = None
    if len(parts) >= 3 and parts[1] == "page" and parts[2].isdigit():
        page = int(parts[2])
    elif len(parts) >= 2:
        flt = parts[1]
    if flt == "unassigned":
        units = [u for u in units if not ((u.get("exercise") or {}).get("army") or {}).get("id")]
    elif flt == "moving":
        units = [u for u in units if not cg.unit_stationary(u)]
    elif flt == "no_order":
        ids = {uid for row in cg.find_divisions_missing_order(state) for uid in row["divisions"]}
        units = [u for u in units if u.get("id") in ids]
    elif flt == "army" and len(parts) >= 3 and parts[2].isdigit():
        want = int(parts[2])
        units = [u for u in units if army_by_id.get(((u.get("exercise") or {}).get("army") or {}).get("id")) == want]
    size = 50
    rows = []
    for u in units[page * size:(page + 1) * size]:
        ready = u.get("readiness") or {}
        rows.append([
            u.get("id"), u.get("province"), u.get("destination"),
            _scaled_float(ready.get("organization_ratio_raw"), 1000, 1) if ready.get("available") else None,
            int((u.get("combat") or {}).get("memberships") or 0),
            army_by_id.get(((u.get("exercise") or {}).get("army") or {}).get("id")),
            map_and_tree_intel.extract_unit_supply_pct(u),
        ])
    total = len(units)
    out = {
        "filter": flt or "all", "total": total, "page": page, "page_size": size,
        "unit_cols": ["id", "province", "destination", "org_pct", "combat", "army_index", "supply_pct"],
        "units": rows,
    }
    if (page + 1) * size < total:
        out["next"] = f"units:page:{page + 1}" if not flt else None
        out["more"] = total - (page + 1) * size
    return out


def _build_front_tactical_table(state):
    """Compact zero-fog-of-war frontline tactical table: own idle units -> adjacent enemy provinces, VPs, battles & flanking."""
    import campaign_guards as cg

    mil = state.get("military") if isinstance(state.get("military"), dict) else {}
    units = [u for u in (mil.get("units") or []) if isinstance(u, dict) and u.get("id")]
    armies = ((mil.get("armies") or {}).get("targets") or [])
    army_by_id = {a.get("id"): a.get("index") for a in armies if isinstance(a, dict) and a.get("id")}
    war_ids = set(cg.at_war_ids(state) or ())
    if not war_ids:
        war_ids = {
            w.get("country_id")
            for w in (bot_strategy.extract_war_opponents(((state.get("politics") or {}).get("diplomacy") or {})) or [])
            if isinstance(w, dict) and w.get("country_id") is not None
        }

    # Index live battles by province
    battle_by_prov = {}
    for b in (mil.get("battles") or []):
        if not isinstance(b, dict) or not b.get("province"):
            continue
        battle_by_prov[int(b["province"])] = {
            "progress_pct": b.get("progress_pct"),
            "eta_days": b.get("estimated_days"),
            "width_used": b.get("combat_width_used"),
            "width_max": b.get("combat_width_max"),
            "attacker_divs": b.get("attacker_divisions"),
            "defender_divs": b.get("defender_divisions"),
        }

    # Index ordinary movement options (legal_move / legal_attack / visible_enemy_divisions) by (from_prov, target_prov)
    edge_flags = {}
    for e in (mil.get("ordinary_movement_options") or []):
        if not isinstance(e, dict) or not e.get("from") or not e.get("target"):
            continue
        key = (int(e["from"]), int(e["target"]))
        cur_f = edge_flags.setdefault(key, {"legal_move": False, "legal_attack": False, "controller": e.get("controller"), "pub": e.get("public_context") or {}, "visible_enemy_divisions": None})
        if e.get("legal_move") is True:
            cur_f["legal_move"] = True
        if e.get("legal_attack") is True:
            cur_f["legal_attack"] = True
        if isinstance(e.get("visible_enemy_divisions"), int):
            cur_f["visible_enemy_divisions"] = int(e["visible_enemy_divisions"])

    # Build public province adjacency from live map.observe (zero fog-of-war peeking)
    mp = state.get("map") if isinstance(state.get("map"), dict) else {}
    provs = {int(p["id"]): p for p in (mp.get("provinces") or []) if isinstance(p, dict) and p.get("id")}
    states_by_id = {int(s["id"]): s for s in (mp.get("states") or []) if isinstance(s, dict) and s.get("id")}
    terrains = mp.get("terrains") if isinstance(mp.get("terrains"), list) else []

    # Group own units by province
    own_by_prov = {}
    for u in units:
        p_id = u.get("province")
        if not p_id:
            continue
        p_id = int(p_id)
        ready = u.get("readiness") if isinstance(u.get("readiness"), dict) else {}
        org_pct = _scaled_float(ready.get("organization_ratio_raw"), 1000, 1) if ready.get("available") else None
        is_idle = (int(u.get("destination") or 0) == 0) and (int((u.get("combat") or {}).get("memberships") or 0) == 0)
        a_idx = army_by_id.get(((u.get("exercise") or {}).get("army") or {}).get("id"))
        bucket = own_by_prov.setdefault(p_id, {"idle": [], "busy": 0})
        if is_idle:
            bucket["idle"].append([u["id"], org_pct, a_idx])
        else:
            bucket["busy"] += 1

    # Count how many distinct own occupied provinces border each enemy province (flanking directions!)
    flank_sources = {}
    for own_p in own_by_prov:
        p_obj = provs.get(own_p)
        if not p_obj:
            continue
        for edge in (p_obj.get("e") or []):
            nb = int(edge[0]) if isinstance(edge, list) and edge else (int(edge) if isinstance(edge, int) else 0)
            nb_obj = provs.get(nb)
            if nb_obj and nb_obj.get("c") in war_ids:
                flank_sources.setdefault(nb, set()).add(own_p)

    front_rows = []
    for own_p, ub in own_by_prov.items():
        p_obj = provs.get(own_p)
        adj_enemies = []
        if p_obj:
            for edge in (p_obj.get("e") or []):
                nb = int(edge[0]) if isinstance(edge, list) and edge else (int(edge) if isinstance(edge, int) else 0)
                nb_obj = provs.get(nb)
                if not nb_obj or nb_obj.get("c") not in war_ids:
                    continue
                ef = edge_flags.get((own_p, nb), {})
                st_obj = states_by_id.get(int(nb_obj.get("s") or 0)) or {}
                t_idx = nb_obj.get("t")
                t_name = terrains[t_idx] if isinstance(t_idx, int) and 0 <= t_idx < len(terrains) else None
                b_info = battle_by_prov.get(nb)
                vis_d = ef.get("visible_enemy_divisions")
                is_empty_wi = (vis_d == 0) or bool(ef.get("legal_move"))
                adj_enemies.append({
                    "target": nb,
                    "controller": nb_obj.get("c"),
                    "state": clean_text(st_obj.get("name")) if st_obj.get("name") else None,
                    "vp": int(nb_obj.get("vp") or 0),
                    **({"terrain": t_name} if t_name else {}),
                    **({"visible_enemy_divisions": vis_d} if vis_d is not None else {}),
                    **({"empty_walkin": True} if is_empty_wi else {}),
                    **({"legal_move": True} if ef.get("legal_move") else {}),
                    **({"legal_attack": True} if ef.get("legal_attack") else {}),
                    **({"battle": b_info} if b_info else {}),
                    "flank_dirs": len(flank_sources.get(nb) or ()),
                })
        else:
            # Fallback to ordinary_movement_options when map.observe isn't loaded
            for (fp, tp), ef in edge_flags.items():
                if fp != own_p:
                    continue
                if war_ids and ef.get("controller") not in war_ids:
                    continue
                pub = ef.get("pub") or {}
                vis_d = ef.get("visible_enemy_divisions")
                is_empty_wi = (vis_d == 0) or bool(ef.get("legal_move"))
                adj_enemies.append({
                    "target": tp,
                    "controller": ef.get("controller"),
                    "state": clean_text(pub.get("state_name")) if pub.get("state_name") else None,
                    "vp": int(pub.get("victory_points") or 0),
                    **({"visible_enemy_divisions": vis_d} if vis_d is not None else {}),
                    **({"empty_walkin": True} if is_empty_wi else {}),
                    **({"legal_move": True} if ef.get("legal_move") else {}),
                    **({"legal_attack": True} if ef.get("legal_attack") else {}),
                    **({"battle": battle_by_prov[tp]} if tp in battle_by_prov else {}),
                })
        if not adj_enemies:
            continue
        adj_enemies.sort(key=lambda x: (
            0 if x.get("empty_walkin") else (1 if not x.get("battle") and x.get("visible_enemy_divisions") is None else 2),
            x.get("visible_enemy_divisions") if isinstance(x.get("visible_enemy_divisions"), int) else 99,
            -x["vp"],
            -x.get("flank_dirs", 1),
            x["target"],
        ))
        own_st = states_by_id.get(int((p_obj or {}).get("s") or 0)) or {}
        idle_sorted = sorted(ub["idle"], key=lambda r: -(r[1] if isinstance(r[1], (int, float)) else 0.0))
        front_rows.append({
            "prov": own_p,
            "state": clean_text(own_st.get("name")) if own_st.get("name") else None,
            "idle_units": idle_sorted[:6],
            "idle_count": len(idle_sorted),
            "busy_count": ub["busy"],
            "adj_enemies": adj_enemies[:5],
            "_max_vp": max((e["vp"] for e in adj_enemies), default=0),
            "_has_empty": any(e.get("empty_walkin") for e in adj_enemies),
        })

    front_rows.sort(key=lambda r: (0 if (r["_has_empty"] and r["idle_count"] > 0) else 1, -r["_max_vp"], -r["idle_count"], r["prov"]))
    cleaned = [{k: v for k, v in r.items() if not k.startswith("_") and v is not None} for r in front_rows[:18]]
    return {
        "available": True,
        "at_war": bool(war_ids),
        "front_provinces_total": len(front_rows),
        "idle_unit_cols": ["id", "org_pct", "army_index"],
        "front_provinces": cleaned,
        "hint": (
            "Enemy provinces (even empty ones with visible_enemy_divisions=0) use military.attack! "
            "Use hoi4_macro('tactical_strike_or_exploit', {'target_province': <id>, 'mode': 'auto'}) "
            "to snipe empty walk-ins/VPs or coordinate multi-unit flanking attacks in ONE fast batch."
        ),
    }


def _extract_theater_map_detail(state, filter_id, *, game_root=None):
    """Build pure-text 2D theater map plus rendered Markdown for military inspect."""
    q = str(filter_id or "").strip().lower()
    scope = "auto"
    if ":" in q:
        part = q.split(":", 1)[1].strip()
        if part:
            scope = part
    import theater_map

    tmap = theater_map.build_theater_map(state, game_root=game_root, scope=scope)
    out = dict(tmap)
    out["markdown"] = theater_map.render_theater_map_markdown(tmap)
    return out


def _extract_compact_domain_detail(state, domain, *, filter_id=None, limit=30, game_root=None):
    cap = max(1, min(int(limit or 30), 60))
    if domain == "world":
        return world_intel.inspect_world_domain(state, filter_id=filter_id)
    if domain == "bot_strategy":
        return bot_strategy.build_bot_advice(state)
    if domain == "cached_options":
        cached = _digest_cached_options(state)
        if filter_id and filter_id in cached:
            return {filter_id: cached[filter_id]}
        return cached
    if domain not in state:
        raise ValueError("DOMAIN_NOT_PRESENT:" + str(domain))
    payload = state[domain]
    if not isinstance(payload, dict):
        return payload

    q = str(filter_id).strip().lower() if filter_id is not None and str(filter_id).strip() else None
    if q is None:
        sec = build_digest(
            state,
            None,
            sections=[domain],
            slim=False,
            max_units=min(cap, 24),
            max_research_candidates=min(cap, 32),
            max_construction_locations=min(cap, 24),
        )["domains"].get(domain)
        if domain == "military" and isinstance(sec, dict):
            sec = dict(sec)
            cmd = sec.get("commanders")
            if isinstance(cmd, dict) and isinstance(cmd.get("targets"), list) and len(cmd["targets"]) > 14:
                sec["commanders"] = {
                    "targets_total": len(cmd["targets"]),
                    "targets": cmd["targets"][:14],
                    "hint": "Pass filter_id='commanders' for all commanders.",
                }
            trn = sec.get("training")
            if isinstance(trn, dict) and isinstance(trn.get("sub_unit_catalog"), list) and len(trn["sub_unit_catalog"]) > 16:
                trn = dict(trn)
                trn["sub_unit_catalog_total"] = len(trn["sub_unit_catalog"])
                trn["sub_unit_catalog"] = trn["sub_unit_catalog"][:16]
                sec["training"] = trn
        if domain == "focus" and isinstance(sec, dict):
            sec = dict(sec)
            sec["full_tree_hint"] = (
                "Pass filter_id='tree' (branches + paginated nodes), 'all' (100% complete national focus tree), "
                "'branch:<root_key>', or '<focus_key_or_keyword>' to read the entire focus tree."
            )
        return sec

    if domain == "military":
        if q == "theater_map" or q.startswith("theater_map:"):
            return _extract_theater_map_detail(state, filter_id, game_root=game_root)
        if q in ("front_tactical", "tactical", "walkins", "breakthroughs"):
            return _build_front_tactical_table(state)
        if q in ("frontlines", "frontline", "gaps", "front"):
            fl = map_and_tree_intel.analyze_frontlines(state)
            if isinstance(fl, dict) and (state.get("map") or {}).get("available") is True:
                try:
                    import theater_map as _tm_fl
                    sc = "war" if ((fl.get("wartime_front_sectors") or {}).get("sector_count") or 0) > 0 else "auto"
                    snap_map = _tm_fl.build_compact_spatial_snapshot(state, game_root=game_root, scope=sc)
                    if snap_map:
                        fl["theater_map"] = snap_map
                except Exception:
                    pass
            return fl
        if q in ("defense", "defense_states", "guarded_states", "guarded"):
            return strategic_planner.build_defense_states_overview(state)
        if q in ("template_calc", "template_calculator", "optimizer") or q.startswith("template_calc:"):
            role = q.split(":", 1)[1].strip() if ":" in q else None
            return template_calculator.evaluate_templates(state, role=role)
        if q in ("map_graph", "graph", "borders", "enclaves") or q.startswith(("province:", "prov:", "state:", "map:", "borders:", "path:", "path_own:")):
            return map_and_tree_intel.inspect_map_query(state, filter_id)
        if q in ("commanders", "leaders", "generals"):
            sv = payload.get("commanders")
            return _digest_military_sub("commanders", sv, ref_map=_commander_ref_map(payload), loc_entries=_loc_entries(state)) if isinstance(sv, dict) else {}
        if q in ("templates", "training", "catalog", "sub_unit_catalog"):
            sv = payload.get("training")
            return _digest_military_sub("training", sv) if isinstance(sv, dict) else {}
        if q in ("armies", "army_groups", "groups"):
            out = {}
            if isinstance(payload.get("armies"), dict):
                armies_sub = _digest_military_sub("armies", payload["armies"])
                per_army_front = (map_and_tree_intel.analyze_frontlines(state).get("per_army") or {})
                for a in armies_sub.get("targets") or []:
                    if a.get("index") in per_army_front:
                        a["frontline_status"] = per_army_front[a["index"]]
                out["armies"] = armies_sub
            if isinstance(payload.get("army_groups"), dict):
                out["army_groups"] = _digest_military_sub("army_groups", payload["army_groups"])
            return out
        if q in ("air", "navy", "supply_nodes"):
            sv = payload.get(q)
            return _digest_military_sub(q, sv) if isinstance(sv, dict) else {}
        if q == "units" or q.startswith("units:"):
            return _units_listing(state, payload, q, cap)
        fid = str(filter_id).strip()
        armies = ((payload.get("armies") or {}).get("targets") or [])
        unit_obj = next((u for u in (payload.get("units") or []) if u.get("id") == fid), None)
        compact_unit = None
        if isinstance(unit_obj, dict):
            compact_unit = {
                "id": unit_obj.get("id"),
                "province": unit_obj.get("province"),
                "destination": unit_obj.get("destination"),
                "readiness": unit_obj.get("readiness"),
                "combat": unit_obj.get("combat"),
                "cancel": unit_obj.get("cancel"),
                "exercise": unit_obj.get("exercise"),
            }
        return {
            "unit": compact_unit,
            "redeploy_targets": [
                e.get("target") for e in (payload.get("movement_options") or [])
                if e.get("unit") == fid and e.get("legal_redeploy") is True
            ][:cap],
            "ordinary_targets": [
                {"target": e.get("target"), "move": e.get("legal_move"), "attack": e.get("legal_attack"), "controller": e.get("controller")}
                for e in (payload.get("ordinary_movement_options") or [])
                if e.get("unit") == fid and (e.get("legal_move") or e.get("legal_attack"))
            ][:cap],
            "army": next((a for a in armies if a.get("id") == fid or str(a.get("index")) == fid), None),
        }

    if domain == "research":
        if q in ("special_projects", "scientists", "facilities"):
            return payload.get("special_projects") or {}
        dig_res = _digest_research(payload, None, force_candidates=True, max_candidates=200, slim=False, loc_map=_loc_entries(state), snapshot=state.get("snapshot")) or {}
        cols = dig_res.get("candidate_cols") or []
        res_loc = dig_res.get("loc") or {}
        matched = [
            row for row in (dig_res.get("candidates") or [])
            if str(row[0]).lower() == q or q in str(row[1] or "").lower() or q in str(row[2] or "").lower() or q in str(res_loc.get(row[1]) or "").lower()
        ][:cap]
        out = {"slots": dig_res.get("slots"), "candidate_cols": cols, "candidates": matched}
        if res_loc:
            out["loc"] = {r[1]: res_loc[r[1]] for r in matched if r[1] in res_loc}
        if "special_projects" in dig_res:
            out["special_projects"] = dig_res["special_projects"]
        return out

    if domain == "construction":
        dig_con = _digest_construction(payload, None, force_details=True, max_locations=200, slim=False) or {}
        matched = [
            row for row in (dig_con.get("locations") or [])
            if str(row[0]).lower() == q or q in str(row[1] or "").lower()
        ][:cap]
        return {
            "civ_free": dig_con.get("civ_free"),
            "queue": dig_con.get("queue"),
            "location_cols": dig_con.get("location_cols"),
            "locations": matched,
        }

    if domain == "production":
        if q == "designer" or q.startswith("designer:"):
            des = state.get("designer")
            if not isinstance(des, dict) or des.get("available") is not True:
                return {"available": False, "reason": "DESIGNER_NOT_OBSERVED"}
            dom_filt = q.split(":", 1)[1].strip().lower() if ":" in q else None
            d_types = [t for t in (des.get("designable_types") or []) if isinstance(t, dict) and (not dom_filt or t.get("domain") == dom_filt)]
            e_vars = [v for v in (des.get("existing_variants") or []) if isinstance(v, dict) and (not dom_filt or v.get("domain") == dom_filt)]
            return {
                "available": True,
                "dlc": des.get("dlc"),
                "xp": des.get("xp"),
                "unlocked_module_count": len(des.get("unlocked_modules") or []),
                "designable_types": [
                    {
                        "type_key": t.get("type_key"),
                        "domain": t.get("domain"),
                        "is_designable": t.get("is_designable"),
                        "year": t.get("year"),
                        "base_variant_id": t.get("base_variant_id"),
                        "base_stats": t.get("base_stats"),
                        "base_resources": t.get("base_resources"),
                        "slots": [
                            {"slot": s.get("slot"), "required": s.get("required"), "default_module": s.get("default_module"), "allowed_unlocked_modules": s.get("allowed_unlocked_modules", [])}
                            for s in (t.get("slots") or []) if isinstance(s, dict)
                        ],
                        "upgrades": [{"key": u.get("key"), "max_level": u.get("max_level"), "currency": u.get("currency")} for u in (t.get("upgrades") or []) if isinstance(u, dict)],
                        "compatible_mios": t.get("compatible_mios", []),
                    }
                    for t in d_types[:cap]
                ],
                "existing_variants": [
                    {
                        "id": v.get("id"),
                        "variant_id": v.get("id"),
                        "equipment_index": v.get("equipment_index"),
                        "name": v.get("name"),
                        "type_key": v.get("type_key"),
                        "domain": v.get("domain"),
                        "is_frame": v.get("is_frame"),
                        "is_obsolete": v.get("is_obsolete"),
                        "build_cost_ic": v.get("build_cost_ic"),
                        "modules": v.get("modules"),
                        "upgrades": v.get("upgrades"),
                        "stats": v.get("stats"),
                        "resources": v.get("resources"),
                    }
                    for v in e_vars[:cap]
                ],
            }
        dig_prd = _digest_production(payload, None, force_details=True, slim=False, loc_map=_loc_entries(state)) or {}
        if q in ("mio_traits", "mios", "mio"):
            mio_live = state.get("mio")
            if isinstance(mio_live, dict) and mio_live.get("available") is True:
                return {
                    "available": True,
                    "mios": mio_live.get("mios", []),
                    "lines": dig_prd.get("lines", []),
                }
            return {"mios": dig_prd.get("mios", []), "lines": dig_prd.get("lines", [])}
        if q in ("choices", "equipment_choices"):
            return {"mil_free": dig_prd.get("mil_free"), "equipment_choices": dig_prd.get("equipment_choices", []), **({"loc": dig_prd["loc"]} if dig_prd.get("loc") else {})}
        if q in ("trade", "resources", "imports"):
            return {"trade": dig_prd.get("trade"), "imports": dig_prd.get("imports")}
        return {
            "mil_free": dig_prd.get("mil_free"),
            "lines": [ln for ln in (dig_prd.get("lines") or []) if str(ln.get("line")).lower() == q or q in str(ln.get("equipment") or "").lower() or q in str(ln.get("title") or "").lower()][:cap],
            "equipment_choices": [
                c for c in (dig_prd.get("equipment_choices") or [])
                if isinstance(c, list) and len(c) >= 2 and (str(c[0]).lower() == q or q in str(c[1] or "").lower())
            ][:cap],
        }

    if domain == "politics":
        if q == "market":
            mkt = state.get("market")
            return mkt if isinstance(mkt, dict) else {"available": False, "reason": "MARKET_NOT_OBSERVED"}
        if q == "occupation":
            occ = state.get("occupation")
            return occ if isinstance(occ, dict) else {"available": False, "reason": "OCCUPATION_NOT_OBSERVED"}
        if q in ("intelligence", "intel"):
            intel = state.get("intelligence")
            return intel if isinstance(intel, dict) else {"available": False, "reason": "INTELLIGENCE_NOT_OBSERVED"}
        if q in ("balance_of_power", "bop"):
            return payload.get("balance_of_power") or {"active": False}
        if q in ("autonomy", "subjects", "subjects_autonomy"):
            return payload.get("subjects_autonomy") or {"available": False}
        dig_pol = _digest_politics(payload, None, force_details=True, slim=False, snapshot=state.get("snapshot"), loc_map=_loc_entries(state)) or {}
        compact_advisors = [
            {
                "id": a.get("id"),
                "name": a.get("name"),
                "category": a.get("category"),
                "traits": a.get("traits") or [],
                "effects": {
                    str(e.get("key") or e.get("localization_key")): (
                        e.get("value_decimal") if "value_decimal" in e else e.get("value")
                    )
                    for e in (a.get("trait_effects") or [])
                    if isinstance(e, dict) and (e.get("key") or e.get("localization_key"))
                },
                "pp_cost": a.get("pp_cost"),
                "cp_cost": a.get("cp_cost"),
                "installed": a.get("installed"),
                "can_appoint": a.get("can_appoint"),
                **({"eligible_except_funds": a["eligible_except_funds"]} if "eligible_except_funds" in a else {}),
                **({"affordable": a["affordable"]} if "affordable" in a else {}),
            }
            for a in (dig_pol.get("advisors") or [])
            if isinstance(a, dict)
        ]
        if q == "advisors":
            return {"pp": dig_pol.get("pp"), "advisors": compact_advisors}
        if q in ("ideas", "doctrines", "decisions", "diplomacy", "peace"):
            res = {"pp": dig_pol.get("pp"), q: dig_pol.get(q)}
            if q == "decisions" and dig_pol.get("upcoming_decisions"):
                res["upcoming_decisions"] = dig_pol["upcoming_decisions"]
            return res
        if q == "laws":
            return {
                "pp": dig_pol.get("pp"),
                "installed_laws": dig_pol.get("installed_laws"),
                "changeable_laws": dig_pol.get("changeable_laws"),
                **({"upcoming_laws": dig_pol["upcoming_laws"]} if dig_pol.get("upcoming_laws") else {}),
            }
        if q == "targets":
            return {"pp": dig_pol.get("pp"), "targets": (dig_pol.get("diplomacy") or {}).get("targets", {})}
        targets = ((payload.get("diplomacy") or {}).get("targets") or [])
        return {
            "pp": dig_pol.get("pp"),
            "laws": [l for l in (dig_pol.get("changeable_laws") or []) if str(l.get("id")).lower() == q or q in str(l.get("name", "")).lower()][:cap],
            "advisors": [a for a in compact_advisors if str(a.get("id")).lower() == q or q in str(a.get("name", "")).lower() or q in str(a.get("category", "")).lower()][:cap],
            "ideas": [i for i in (dig_pol.get("ideas") or []) if str(i.get("id")).lower() == q or q in str(i.get("key", "")).lower() or q in str(i.get("group", "")).lower()][:cap],
            "decisions": [d for d in (dig_pol.get("decisions") or []) if str(d.get("id")).lower() == q or q in str(d.get("key", "")).lower()][:cap],
            "diplomacy_targets": [
                {
                    "country_id": t.get("country_id"),
                    "tag": t.get("tag"),
                    "at_war": t.get("at_war"),
                    "can_justify": t.get("can_justify_war"),
                    "can_declare": t.get("can_declare_war"),
                    "opinion": t.get("opinion"),
                }
                for t in targets
                if str(t.get("country_id")).lower() == q or str(t.get("tag", "")).lower() == q
            ][:cap],
        }

    if domain == "focus":
        return map_and_tree_intel.inspect_focus_tree(state, filter_id=filter_id)

    return build_digest(state, None, sections=[domain], slim=False)["domains"].get(domain)


def extract_domain_detail(state, domain, *, filter_id=None, limit=100, compact=False, game_root=None):
    """Return bounded raw or filtered slices from a specific domain without blowing up context."""
    if not isinstance(state, dict):
        raise ValueError("STATE_OBJECT_REQUIRED")
    if compact:
        return _extract_compact_domain_detail(state, domain, filter_id=filter_id, limit=limit, game_root=game_root)
    if domain == "world":
        return world_intel.inspect_world_domain(state, filter_id=filter_id)
    if domain == "bot_strategy" and domain not in state:
        return bot_strategy.build_bot_advice(state)
    if domain not in state:
        raise ValueError("DOMAIN_NOT_PRESENT:" + str(domain))
    payload = state[domain]
    if not isinstance(payload, dict):
        return payload
    if domain == "focus" and filter_id is not None:
        return map_and_tree_intel.inspect_focus_tree(state, filter_id=filter_id)
    if domain == "military":
        if filter_id is not None:
            q_raw = str(filter_id).strip().lower()
            if q_raw == "theater_map" or q_raw.startswith("theater_map:"):
                return _extract_theater_map_detail(state, filter_id, game_root=game_root)
            if q_raw in ("front_tactical", "tactical", "walkins", "breakthroughs"):
                return _build_front_tactical_table(state)
            if q_raw == "units" or q_raw.startswith("units:"):
                return _units_listing(state, payload, q_raw, limit)
            if q_raw in ("frontlines", "frontline", "gaps", "front"):
                fl = map_and_tree_intel.analyze_frontlines(state)
                if isinstance(fl, dict) and (state.get("map") or {}).get("available") is True:
                    try:
                        import theater_map as _tm_fl
                        sc = "war" if ((fl.get("wartime_front_sectors") or {}).get("sector_count") or 0) > 0 else "auto"
                        snap_map = _tm_fl.build_compact_spatial_snapshot(state, game_root=game_root, scope=sc)
                        if snap_map:
                            fl["theater_map"] = snap_map
                    except Exception:
                        pass
                return fl
            if q_raw in ("defense", "defense_states", "guarded_states", "guarded"):
                return strategic_planner.build_defense_states_overview(state)
            if q_raw in ("template_calc", "template_calculator", "optimizer") or q_raw.startswith("template_calc:"):
                role = q_raw.split(":", 1)[1].strip() if ":" in q_raw else None
                return template_calculator.evaluate_templates(state, role=role)
            if q_raw in ("map_graph", "graph", "borders", "enclaves") or q_raw.startswith(("province:", "prov:", "state:", "map:", "borders:", "path:", "path_own:")):
                return map_and_tree_intel.inspect_map_query(state, filter_id)
            armies = ((payload.get("armies") or {}).get("targets") or [])
            return {
                "unit": next((u for u in payload.get("units", []) if u.get("id") == filter_id), None),
                "movement_options": [e for e in payload.get("movement_options", []) if e.get("unit") == filter_id][:limit],
                "ordinary_movement_options": [e for e in payload.get("ordinary_movement_options", []) if e.get("unit") == filter_id][:limit],
                "army": next((a for a in armies if a.get("id") == filter_id or str(a.get("index")) == str(filter_id)), None),
            }
        trimmed = dict(payload)
        for key in ("units", "movement_options", "ordinary_movement_options"):
            if isinstance(trimmed.get(key), list) and len(trimmed[key]) > limit:
                trimmed[key + "_total"] = len(trimmed[key])
                trimmed[key] = trimmed[key][:limit]
        return trimmed
    if domain == "research":
        cands = payload.get("candidates") or []
        if filter_id is not None:
            q = str(filter_id).lower()
            out = {
                "slots": payload.get("slots"),
                "candidates": [c for c in cands if str(c.get("id")) == q or q in str(c.get("name", "")).lower()][:limit],
            }
            if "special_projects" in payload:
                out["special_projects"] = payload["special_projects"]
            return out
        trimmed = dict(payload)
        if len(cands) > limit:
            trimmed["candidates_total"] = len(cands)
            trimmed["candidates"] = cands[:limit]
        return trimmed
    if domain == "construction":
        locs = payload.get("locations") or []
        if filter_id is not None:
            q = str(filter_id).lower()
            return {
                "queue": payload.get("queue"),
                "locations": [
                    loc for loc in locs
                    if str(loc.get("id")) == q or q in clean_text((loc.get("decision_info") or {}).get("state_name", "")).lower()
                ][:limit],
            }
        trimmed = dict(payload)
        if len(locs) > limit:
            trimmed["locations_total"] = len(locs)
            trimmed["locations"] = locs[:limit]
        return trimmed
    if domain == "production" and filter_id is not None:
        q = str(filter_id).lower()
        if q in ("mio_traits", "mios", "mio") and isinstance(state.get("mio"), dict):
            return state["mio"]
        if q == "designer" or q.startswith("designer:"):
            des = state.get("designer")
            return des if isinstance(des, dict) else {"available": False, "reason": "DESIGNER_NOT_OBSERVED"}
    if domain == "politics" and filter_id is not None:
        q = str(filter_id).lower()
        if q == "market":
            mkt = state.get("market")
            return mkt if isinstance(mkt, dict) else {"available": False, "reason": "MARKET_NOT_OBSERVED"}
        if q == "occupation":
            occ = state.get("occupation")
            return occ if isinstance(occ, dict) else {"available": False, "reason": "OCCUPATION_NOT_OBSERVED"}
        if q in ("intelligence", "intel"):
            intel = state.get("intelligence")
            return intel if isinstance(intel, dict) else {"available": False, "reason": "INTELLIGENCE_NOT_OBSERVED"}
        if q in ("balance_of_power", "bop"):
            return payload.get("balance_of_power") or {"active": False}
        if q in ("autonomy", "subjects", "subjects_autonomy"):
            return payload.get("subjects_autonomy") or {"available": False}
        targets = ((payload.get("diplomacy") or {}).get("targets") or [])
        decs = ((payload.get("decisions") or {}).get("decisions") or [])
        laws = payload.get("laws") or []
        return {
            "laws": [l for l in laws if str(l.get("id")) == q or q in str(l.get("name", "")).lower()][:limit],
            "decisions": [d for d in decs if str(d.get("id")) == q or q in str(d.get("key", "")).lower()][:limit],
            "diplomacy_targets": [t for t in targets if str(t.get("country_id")) == q or str(t.get("tag", "")).lower() == q][:limit],
        }
    return payload


def main():
    p = argparse.ArgumentParser(description="Build compact structured digest + diff from captured HOI4 state JSON")
    p.add_argument("--state", type=Path, required=True)
    p.add_argument("--prev-state", type=Path)
    p.add_argument("--sections", nargs="+")
    p.add_argument("--detail-domain")
    p.add_argument("--filter-id")
    p.add_argument("--output", type=Path)
    args = p.parse_args()
    cur = json.loads(args.state.read_text(encoding="utf-8"))
    if args.detail_domain:
        result = extract_domain_detail(cur, args.detail_domain, filter_id=args.filter_id)
    else:
        prev = json.loads(args.prev_state.read_text(encoding="utf-8")) if args.prev_state else None
        result = build_digest(cur, prev, sections=args.sections)
    text = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
    if args.output:
        args.output.write_text(text, encoding="utf-8")
    else:
        print(text)


if __name__ == "__main__":
    main()

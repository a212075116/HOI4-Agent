"""Half-month global intelligence briefing: one structured view of everything the country can know.

Generated automatically on the 1st and 15th of every in-game month (and on attach) by the MCP runtime.
Writes `<briefing_dir>/<YYYY-MM-DD>.md` (human readable) and `.json` (same content for agents).
"""

import json
from pathlib import Path

import hoi4_calculators
import map_and_tree_intel
import plan_guard
import strategic_planner
from state_digest import build_digest
import template_calculator
import theater_map
import world_intel

SECTION_ORDER = (
    "changes", "country", "focus", "research", "industry",
    "military", "diplomacy", "war", "plan_check", "risks",
)
SECTION_TITLES = {
    "changes": "本期变化",
    "country": "国家概况",
    "focus": "国策",
    "research": "科研",
    "industry": "工业与生产",
    "military": "军事编制",
    "diplomacy": "外交与世界",
    "war": "战争态势",
    "plan_check": "规划对照",
    "risks": "风险与机会",
}
SUMMARY_SECTIONS = ("changes", "plan_check", "risks")
_WAR_REWARD_PREFIXES = ("wargoal:", "annex:", "claim", "core", "puppet")
_DONE = ("completed", "completed_inferred")


def _date(state):
    d = ((((state or {}).get("snapshot") or {}).get("state") or {}).get("date") or {})
    try:
        return int(d["year"]), int(d["month"]), int(d["day"])
    except (KeyError, TypeError, ValueError):
        return None


def period_start(state):
    ymd = _date(state)
    if not ymd:
        return None
    y, m, day = ymd
    return f"{y:04d}-{m:02d}-{'01' if day < 15 else '15'}"


def _rows(section, cols_key, rows_key):
    cols = (section or {}).get(cols_key) or []
    return [dict(zip(cols, r)) for r in ((section or {}).get(rows_key) or []) if isinstance(r, list)]


def _metrics(dom, plan):
    pol = dom.get("politics") or {}
    mil = dom.get("military") or {}
    con = dom.get("construction") or {}
    return {
        "pp": pol.get("pp"),
        "stability_pct": pol.get("stability_pct"),
        "war_support_pct": pol.get("war_support_pct"),
        "free_manpower": (mil.get("training") or {}).get("free_manpower"),
        "civ_factories": con.get("civ_total"),
        "mil_factories": (dom.get("production") or {}).get("mil_total", con.get("mil_total")),
        "divisions": mil.get("unit_count"),
        "armies": len(((mil.get("armies") or {}).get("targets")) or []),
        "completed_focuses": list((plan or {}).get("completed_focuses") or []),
        "at_war": bool((mil.get("war") or {}).get("at_war")),
        "war_opponents": sorted(str(x) for x in ((mil.get("war") or {}).get("opponents") or [])),
    }


def _changes(cur, prev):
    if not prev:
        return {"first_briefing": True, "metrics": {k: v for k, v in cur.items() if not isinstance(v, list)}}
    deltas = []
    for k, v in cur.items():
        if isinstance(v, list):
            continue
        pv = prev.get(k)
        if pv != v:
            row = {"metric": k, "from": pv, "to": v}
            if isinstance(v, (int, float)) and isinstance(pv, (int, float)):
                row["delta"] = round(v - pv, 2)
            deltas.append(row)
    out = {"metric_changes": deltas}
    new_focus = [f for f in cur["completed_focuses"] if f not in (prev.get("completed_focuses") or [])]
    if new_focus:
        out["focuses_completed"] = new_focus
    new_wars = [t for t in cur["war_opponents"] if t not in (prev.get("war_opponents") or [])]
    ended = [t for t in (prev.get("war_opponents") or []) if t not in cur["war_opponents"]]
    if new_wars:
        out["new_wars"] = new_wars
    if ended:
        out["wars_ended"] = ended
    return out


def _country(state, dom):
    pol = dom.get("politics") or {}
    mil = dom.get("military") or {}
    tag = plan_guard._player_tag(state)
    doctrines = []
    for t in ((pol.get("doctrines") or {}).get("tracks") or []):
        if isinstance(t, dict) and t.get("unlocked_grand"):
            doctrines.append({
                "grand": t.get("unlocked_grand"),
                "subs": [s.get("unlocked_sub") for s in (t.get("slots") or []) if isinstance(s, dict) and s.get("unlocked_sub")],
            })
    return {
        "tag": tag,
        "pp": pol.get("pp"),
        "stability_pct": pol.get("stability_pct"),
        "war_support_pct": pol.get("war_support_pct"),
        "free_manpower": (mil.get("training") or {}).get("free_manpower"),
        "command_power": mil.get("command_power"),
        "laws": [{"group": l.get("group"), "law": l.get("name"), **({"title": l["title"]} if l.get("title") else {})} for l in (pol.get("installed_laws") or []) if isinstance(l, dict)],
        "changeable_laws": [l.get("title") or l.get("name") for l in (pol.get("changeable_laws") or []) if isinstance(l, dict)][:10],
        "advisors_installed": [
            {"name": a.get("name"), "category": a.get("category")}
            for a in (pol.get("advisors") or []) if isinstance(a, dict) and a.get("installed")
        ],
        "advisors_appointable": [
            {"name": a.get("name"), "category": a.get("category"), "pp_cost": a.get("pp_cost")}
            for a in (pol.get("advisors") or []) if isinstance(a, dict) and a.get("can_appoint") and not a.get("installed")
        ][:10],
        "ideas_installed": [
            {
                "key": i.get("key"),
                **({"title": i["title"]} if i.get("title") else {}),
                **({"effects": i["effects"]} if i.get("effects") else {}),
            }
            for i in (pol.get("ideas") or []) if isinstance(i, dict) and i.get("installed")
        ],
        "doctrines": doctrines,
    }


def _focus(state, dom, ctx):
    foc = dom.get("focus") or {}
    cur = foc.get("current") if isinstance(foc.get("current"), dict) else None
    out = {"current": cur.get("name") if cur else None}
    if not ctx:
        out["tree_available"] = False
        out["selectable_now"] = [c.get("name") for c in (foc.get("candidates") or []) if isinstance(c, dict) and c.get("selectable_now")]
        return out
    nodes, status = ctx["nodes"], ctx["status"]
    out["selectable_now"] = [
        {"key": k, "title": nodes[k].get("title"), "days": nodes[k].get("days"), "rewards": nodes[k].get("rewards")}
        for k, s in status.items() if s == "selectable_now" and k in nodes
    ]
    counts = {}
    for s in status.values():
        counts[s] = counts.get(s, 0) + 1
    out["status_counts"] = counts
    out["status_note"] = (
        "Completed focuses are tracked from this session's observations plus prerequisite inference; "
        "focuses finished before attach may still show as locked."
    )
    order = {"selectable_now": 0, "in_progress": 0, "candidate_locked": 1, "locked": 2}
    war_focus = [
        {"key": k, "title": n.get("title"), "status": status.get(k), "days": n.get("days"),
         "rewards": [r for r in n.get("rewards") or [] if str(r).startswith(_WAR_REWARD_PREFIXES)]}
        for k, n in nodes.items()
        if any(str(r).startswith(_WAR_REWARD_PREFIXES) for r in (n.get("rewards") or []))
        and status.get(k) not in _DONE + ("mutually_excluded",)
    ]
    war_focus.sort(key=lambda f: (order.get(f["status"], 3), f["key"]))
    out["war_and_territory_focuses"] = war_focus[:20]
    watched = map_and_tree_intel.compute_watched_focuses(state)
    if watched:
        out["watched_focuses"] = watched[:12]
    view = map_and_tree_intel.inspect_focus_tree(state, filter_id="tree")
    out["branches"] = [
        {"root": b.get("root_key"), "title": b.get("title"), "focuses": b.get("focus_count"), "selectable": len(b.get("selectable_now") or [])}
        for b in (view.get("branches") or []) if isinstance(b, dict)
    ][:20]
    return out


def _research(dom, plan_cur):
    res = dom.get("research") or {}
    slots = [
        {"slot": s.get("slot"), "tech": s.get("tech"), "progress_pct": s.get("progress_pct"), "est_days": s.get("est_days")}
        for s in (res.get("slots") or []) if isinstance(s, dict)
    ]
    cand_names = {r.get("name") for r in _rows(res, "candidate_cols", "candidates")}
    active = {s.get("tech") for s in slots}
    prio = []
    for p in plan_cur.get("research_priorities") or []:
        st = "in_progress" if p in active else ("available" if p in cand_names else "done_or_unavailable")
        prio.append({"tech": p, "status": st})
    return {"slot_count": res.get("slot_count"), "idle_slots": res.get("idle_slots") or [], "slots": slots, "priorities": prio}


def _industry(dom, state=None):
    con = dom.get("construction") or {}
    prd = dom.get("production") or {}
    inv = dom.get("inventory") or {}
    loc_name = {r.get("id"): r.get("name") for r in _rows(con, "location_cols", "locations")}
    kinds = {con.get("civilian_type"): "civ", con.get("military_type"): "mil"}
    queue = []
    for q in (con.get("queue") or [])[:8]:
        if not isinstance(q, dict):
            continue
        cost = q.get("cost_raw") or 0
        queue.append({
            "state": loc_name.get(q.get("location"), q.get("location")),
            "type": kinds.get(q.get("type"), q.get("type")),
            "progress_pct": round(100.0 * (q.get("progress_raw") or 0) / cost, 1) if cost else None,
            "factories": q.get("assigned_factories"),
        })
    calc_baseline = None
    if isinstance(state, dict):
        try:
            summary = hoi4_calculators.run_calculator(state, "all_summary")
            pa = summary.get("production_allocator") if isinstance(summary, dict) else None
            tr = summary.get("trade_roi") if isinstance(summary, dict) else None
            if isinstance(pa, dict) and pa.get("available"):
                calc_baseline = {
                    "suggested_factory_changes": pa.get("suggested_changes"),
                    "longest_deficit_days": pa.get("longest_current_fill_days"),
                    "max_deficit": pa.get("max_deficit"),
                    "unproduced_deficits": pa.get("unproduced_deficits_count"),
                }
                if isinstance(tr, dict) and tr.get("available"):
                    calc_baseline["recommended_imports"] = tr.get("recommended_import_count")
                    calc_baseline["cancelable_contracts"] = tr.get("cancel_candidate_count")
        except Exception:
            calc_baseline = None
    return {
        "civ_total": con.get("civ_total"),
        "civ_free": con.get("civ_free"),
        "mil_total": prd.get("mil_total"),
        "mil_free": prd.get("mil_free"),
        "construction_queue_len": len(con.get("queue") or []),
        "construction_top": queue,
        "production_lines": [
            {"line": ln.get("line"), "equipment": ln.get("equipment"), "req": ln.get("req"), "active": ln.get("act")}
            for ln in (prd.get("lines") or []) if isinstance(ln, dict)
        ],
        "resource_deficits": prd.get("resource_deficits"),
        **({"fuel_pct": prd.get("fuel_pct")} if prd.get("fuel_pct") is not None else {}),
        **({"fuel_net_day": prd.get("fuel_net_day")} if prd.get("fuel_net_day") is not None else {}),
        "stockpile": [
            {"equipment": r.get("equipment"), "quantity": r.get("quantity")}
            for r in _rows(inv, "nonzero_cols", "nonzero")
            if str(r.get("quantity") or "0").strip("0.") != ""
        ][:12],
        "calculator_baseline": calc_baseline,
    }


def _military(state, dom):
    mil = dom.get("military") or {}
    cmdrs = {c.get("id"): c for c in ((mil.get("commanders") or {}).get("targets") or []) if isinstance(c, dict)}
    groups = [
        {
            "index": g.get("index"), "name": g.get("name"),
            "field_marshal": (cmdrs.get(g.get("leader_ref")) or {}).get("name"),
            "armies": g.get("army_count"), "max_armies": g.get("max_armies"), "over_cap": g.get("over_cap", False),
        }
        for g in ((mil.get("army_groups") or {}).get("targets") or []) if isinstance(g, dict)
    ]
    armies = []
    for a in ((mil.get("armies") or {}).get("targets") or []):
        if not isinstance(a, dict):
            continue
        fs = a.get("frontline_status") or {}
        log = fs.get("logistics") or {}
        armies.append({
            "index": a.get("index"),
            "general": (cmdrs.get(a.get("leader")) or {}).get("name"),
            "group": a.get("parent_army_group_index"),
            "members": a.get("members"),
            "max": a.get("max_divisions"),
            "free_slots": a.get("free_slots"),
            "frontline": f"{fs.get('manned')}/{fs.get('front_provinces')}" if fs else ("yes" if a.get("frontline_ready") else "none"),
            "supply_avg_pct": log.get("avg_supply_pct"),
            "over_supply_cap": log.get("over_supply_capacity"),
            "states": (fs.get("states") or [])[:4],
        })
    raw_trn = ((state.get("military") or {}).get("training") or {})
    tmpl_calc = template_calculator.evaluate_templates(state)
    calc_baseline = None
    try:
        fa = hoi4_calculators.run_calculator(state, "frontline_allocator")
        if isinstance(fa, dict) and fa.get("available"):
            fsum = fa.get("summary") or {}
            calc_baseline = {
                "total_divisions": fsum.get("total_divisions"),
                "bottleneck_sectors": fsum.get("bottleneck_sector_count", len(fa.get("supply_bottlenecks") or [])),
                "motorization_hints": len(fa.get("motorization_recommendations") or []),
                "sectors": [
                    {
                        "name": s.get("name"),
                        "current_divs": s.get("current_divs"),
                        "recommended_divs": s.get("recommended_divs"),
                        "delta_divs": s.get("delta_divs"),
                        "supply_bottleneck": bool(s.get("supply_bottleneck")),
                    }
                    for s in (fa.get("sectors") or [])[:8]
                ],
            }
    except Exception:
        calc_baseline = None
    return {
        "divisions": mil.get("unit_count"),
        "unassigned": mil.get("unassigned_unit_count"),
        "in_combat": mil.get("in_combat"),
        "army_groups": groups,
        "armies": armies,
        "free_slots_total": sum(a.get("free_slots") or 0 for a in armies),
        "training_queue_groups": len(raw_trn.get("queue") or []),
        "templates": len(((mil.get("training") or {}).get("templates")) or []),
        "template_calculator": {
            role_k: {
                "best_template": rv.get("best_current_template"),
                "recommended_steps": (rv.get("recommended_upgrades") or [])[:1],
            }
            for role_k, rv in (tmpl_calc.get("roles") or {}).items()
        } if tmpl_calc.get("available") else None,
        "calculator_baseline": calc_baseline,
        "air_wings": len(((mil.get("air") or {}).get("wings")) or []),
        "air_active_wings": sum(
            1 for w in (((state.get("military") or {}).get("air") or {}).get("wings") or [])
            if isinstance(w, dict) and ((w.get("assigned_region") or w.get("region")) and int(w.get("mission_mask") or 0) > 0)
        ),
        "fleets": len(((mil.get("navy") or {}).get("fleets")) or []),
        "navy_active_fleets": sum(
            1 for f in (((state.get("military") or {}).get("navy") or {}).get("fleets") or [])
            if isinstance(f, dict) and (
                bool(f.get("regions"))
                or any(int(tf.get("mission_type", tf.get("mission", 0)) or 0) > 0 for tf in (f.get("task_forces") or []) if isinstance(tf, dict))
            )
        ),
    }


def _diplomacy(state, dom, plan_cur):
    dip = ((dom.get("politics") or {}).get("diplomacy") or {})
    return {
        "at_war_with": [w.get("tag") for w in (dip.get("war_opponents") or []) if isinstance(w, dict)],
        "allies_in_war": dip.get("allies_in_war") or [],
        "faction": dip.get("faction"),
        "overlord": dip.get("overlord"),
        "guarantees_given": dip.get("guarantees_given") or [],
        "guaranteed_by": dip.get("guaranteed_by") or [],
        "callable_allies": dip.get("callable_allies") or [],
        "pending_call_allies": dip.get("pending_call_allies") or [],
        "active_justifications": dip.get("active_justifications") or [],
        "finished_wargoals": dip.get("finished_goals") or [],
        "known_countries": dip.get("target_count"),
        "planned_wars": plan_guard.estimate_war_dates(state) or (plan_cur.get("war_plan") or []),
        "opening_world_intel": world_intel.build_opening_world_intel(state),
        "known_unknowns": {
            "unreadable": ["world_tension"],
            "note": "Factions, guarantees, overlords, callable allies, and live country national spirits/modifiers/researched techs are readable at runtime; only world_tension remains unread.",
        },
    }


def _war(state, dom, alerts):
    war = ((dom.get("military") or {}).get("war") or {})
    mil_d = dom.get("military") or {}
    terr = ((state.get("strategic_plan") or {}).get("territory") or {})
    def_plan = ((state.get("strategic_plan") or {}).get("defense_plan") or {})
    plog = terr.get("period_log") if isinstance(terr.get("period_log"), dict) else {}
    lost_rows = list(plog.get("lost") or [])
    gained_rows = list(plog.get("gained") or [])
    out = {
        "at_war": bool(war.get("at_war")),
        "opponents": war.get("opponents") or [],
        "allies_in_war": war.get("allies_in_war") or [],
        "battles": war.get("battles"),
        "winning": war.get("winning"),
        "losing": war.get("losing"),
        "low_supply_count": mil_d.get("low_supply_count", 0),
        "territory_lost_period": len(lost_rows),
        "territory_gained_period": len(gained_rows),
        "territory_review_pending": bool(terr.get("pending_review")),
        **({"guarded_states": def_plan.get("guarded_state_ids") or []} if def_plan.get("configured") else {}),
        **({"guarded_states_dropped": def_plan["dropped_states"]} if def_plan.get("dropped_states") else {}),
        "frontline_gaps": alerts.get("frontline_gaps"),
        "wartime_front_sectors": mil_d.get("wartime_front_sectors"),
        "armies_missing_frontline": alerts.get("armies_missing_frontline"),
        "low_org_divisions": alerts.get("low_org_count"),
    }
    if lost_rows:
        out["lost_provinces_sample"] = lost_rows[-12:]
    tmap_snap = theater_map.build_compact_spatial_snapshot(state, scope="auto", width=44, height=14)
    if tmap_snap:
        out["theater_map"] = tmap_snap
    return out


def _war_entry_status(w, dom, ctx):
    tag = w.get("target_tag")
    dip = ((dom.get("politics") or {}).get("diplomacy") or {})
    if tag in [x.get("tag") for x in (dip.get("war_opponents") or []) if isinstance(x, dict)]:
        return "at_war"
    for j in dip.get("active_justifications") or []:
        if isinstance(j, dict) and j.get("target_tag") == tag:
            return f"justifying (ETA {j.get('estimated_completion_date')})"
    for g in dip.get("finished_goals") or []:
        if isinstance(g, dict) and g.get("target_tag") == tag:
            return "wargoal_ready"
    if w.get("casus_belli") == "focus" and ctx:
        return f"focus {w.get('focus_key')}: {ctx['status'].get(w.get('focus_key'), 'unknown_key')}"
    return "not_started"


def _plan_check(state, dom, ctx, plan):
    cur = plan.get("current_plan") or {}
    sched = strategic_planner.evaluate_plan_schedules(state)
    raw_now = int((((state.get("snapshot") or {}).get("state") or {}).get("date") or {}).get("raw") or 0)
    out = {
        "revision": plan.get("revision"),
        "updated_date": cur.get("updated_date"),
        "age_days": round((raw_now - cur["updated_raw"]) / 24.0) if isinstance(cur.get("updated_raw"), int) else None,
        "schedules_due": sched["due"],
        "semi_annual_due_in_days": sched["semi_annual_due_in_days"],
        "custom_due_in_days": sched["custom_due_in_days"],
    }
    pillars = ("overall_strategy", "focus_roadmap", "research_priorities", "pp_spending_plan", "doctrine_and_template_plan",
               "industrial_plan", "military_and_frontline_plan", "diplomacy_and_war_plan")
    out["empty_pillars"] = [k for k in pillars if not cur.get(k)]
    deviations = []
    keys = plan_guard.roadmap_keys(state, ctx) if ctx else []
    if ctx:
        out["focus_roadmap"] = [
            {"key": k, "title": ctx["nodes"][k].get("title"), "status": ctx["status"].get(k)} for k in keys
        ]
        for row in out["focus_roadmap"]:
            if row["status"] == "mutually_excluded":
                deviations.append(f"roadmap focus {row['key']} is no longer reachable (mutually excluded)")
    if plan.get("roadmap_unresolved"):
        out["roadmap_unresolved"] = plan["roadmap_unresolved"]
        deviations.append("some focus_roadmap entries do not match any focus key/title")
    cur_focus = ((dom.get("focus") or {}).get("current") or {})
    if isinstance(cur_focus, dict) and cur_focus.get("name") and keys and cur_focus["name"] not in keys:
        deviations.append(f"current focus {cur_focus['name']} is not on the roadmap")
    out["research_priorities"] = _research(dom, cur)["priorities"]
    out["pp_triggers"] = cur.get("pp_triggers") or []
    out["war_plan"] = [dict(w, status=_war_entry_status(w, dom, ctx)) for w in (plan_guard.estimate_war_dates(state) or cur.get("war_plan") or []) if isinstance(w, dict)]
    prewar_unready = plan_guard.find_unready_prewar_borders(state)
    if prewar_unready:
        out["prewar_border_warnings"] = prewar_unready
    planned = set()
    for w in (cur.get("war_plan") or []):
        if isinstance(w, dict):
            if w.get("target_tag"):
                planned.add(str(w["target_tag"]).upper())
            for enemy in (w.get("expected_enemies") or []):
                if enemy:
                    planned.add(str(enemy).upper())
    unplanned = [t for t in ((dom.get("military") or {}).get("war") or {}).get("opponents") or [] if str(t).upper() not in planned]
    if unplanned:
        out["wars_not_in_plan"] = unplanned
    if out["age_days"] is not None and out["age_days"] > 200:
        deviations.append(f"plan not updated for {out['age_days']} days")
    out["deviations"] = deviations
    return out


def _risks(alerts, sections):
    risks, opps = [], []
    for key, text in (
        ("idle_civ_factories", "idle civilian factories"),
        ("idle_mil_factories", "idle military factories"),
        ("unassigned_divisions", "unassigned divisions"),
        ("unassigned_commanders", "staffed armies or army groups missing commanders"),
        ("prewar_border_unready", "war within 30 days with unstaffed border frontline"),
        ("frontline_gaps", "unguarded frontline provinces"),
        ("frontline_supply_overload", "frontline division count exceeds local supply (pull excess to reserve)"),
        ("army_groups_over_cap", "army group over Field Marshal cap (strongly not recommended)"),
        ("army_imbalance", "armies with spare slots while others are full"),
        ("resource_deficits", "resource deficits"),
        ("high_unspent_pp", "political power piling up unspent"),
        ("pp_trigger_reached", "planned PP trigger threshold reached"),
        ("unassigned_research_facilities", "research facility without scientist"),
        ("strategic_plan_due", "strategic plan review due"),
    ):
        if alerts.get(key):
            risks.append(text)
    if sections["plan_check"].get("deviations"):
        risks.extend(sections["plan_check"]["deviations"])
    if sections["plan_check"].get("wars_not_in_plan"):
        risks.append(f"wars not covered by war_plan: {sections['plan_check']['wars_not_in_plan']}")
    ready_war_focus = [f["key"] for f in sections["focus"].get("war_and_territory_focuses") or [] if f.get("status") == "selectable_now"]
    if ready_war_focus:
        opps.append(f"war/territory focuses selectable now: {ready_war_focus}")
    if sections["country"].get("changeable_laws"):
        opps.append(f"laws that can be changed: {sections['country']['changeable_laws'][:4]}")
    if sections["country"].get("advisors_appointable"):
        opps.append(f"{len(sections['country']['advisors_appointable'])} advisors/designers appointable")
    if sections["military"].get("free_slots_total"):
        opps.append(f"{sections['military']['free_slots_total']} free division slots across armies")
    return {"risks": risks, "opportunities": opps}


def build_briefing(state, prev_metrics=None):
    plan = strategic_planner.ensure_strategic_plan(state)
    digest = build_digest(state, prev_state=None, slim=False)
    dom = digest.get("domains") or {}
    alerts = digest.get("alerts") or {}
    ctx = plan_guard.load_focus_context(state)
    cur_plan = plan.get("current_plan") or {}
    metrics = _metrics(dom, plan)
    sections = {
        "changes": _changes(metrics, prev_metrics),
        "country": _country(state, dom),
        "focus": _focus(state, dom, ctx),
        "research": _research(dom, cur_plan),
        "industry": _industry(dom, state=state),
        "military": _military(state, dom),
        "diplomacy": _diplomacy(state, dom, cur_plan),
        "war": _war(state, dom, alerts),
        "plan_check": _plan_check(state, dom, ctx, plan),
    }
    sections["risks"] = _risks(alerts, sections)
    try:
        optimal_dashboard = hoi4_calculators.build_optimal_dashboard(state)
    except Exception:
        optimal_dashboard = None
    ymd = _date(state)
    return {
        "schema": "hoi4-global-briefing-v1",
        "period": period_start(state),
        "date": f"{ymd[0]:04d}-{ymd[1]:02d}-{ymd[2]:02d}" if ymd else None,
        "country": sections["country"]["tag"],
        "sections": sections,
        "optimal_dashboard": optimal_dashboard,
        "metrics": metrics,
    }


def _md_value(v):
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False)
    return "-" if v is None else str(v).replace("|", "/")


def _md_block(value, lines):
    for k, v in value.items():
        if k == "theater_map" and isinstance(v, dict) and isinstance(v.get("grid_lines"), list):
            lines.append(f"**{k}** ({v.get('main_theater') or 'Main'} | {v.get('compass') or '[N↑ S↓ W← E→]'})")
            if v.get("quadrants_summary"):
                lines.append(f"- Quadrants: `{v['quadrants_summary']}`")
            lines += ["", "```text", *v["grid_lines"], "```", f"- Legend: `{v.get('legend') or ''}`"]
            for w in (v.get("warnings") or []):
                lines.append(f"- Warning: {w}")
            lines.append("")
        elif isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
            cols = list(dict.fromkeys(c for x in v for c in x))
            lines += [f"**{k}**", "", "| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
            lines += ["| " + " | ".join(_md_value(x.get(c)) for c in cols) + " |" for x in v[:40]]
            lines.append("")
        elif isinstance(v, list):
            lines.append(f"- **{k}**: " + (", ".join(_md_value(x) for x in v) if v else "-"))
        elif isinstance(v, dict):
            lines.append(f"- **{k}**:")
            lines += [f"  - {sk}: {_md_value(sv)}" for sk, sv in v.items()]
        else:
            lines.append(f"- **{k}**: {_md_value(v)}")


def render_markdown(brief):
    lines = [f"# 全局简报 {brief.get('country')} {brief.get('date')}", "", f"周期：{brief.get('period')}", ""]
    for i, key in enumerate(SECTION_ORDER, 1):
        lines += [f"## {i}. {SECTION_TITLES[key]}", ""]
        _md_block(brief["sections"].get(key) or {}, lines)
        lines.append("")
    if isinstance(brief.get("optimal_dashboard"), dict):
        lines += ["## 最优决策仪表盘 (Optimal Dashboard)", ""]
        _md_block(brief["optimal_dashboard"], lines)
        lines.append("")
    return "\n".join(lines)


def maybe_generate(state, out_dir, *, force=False):
    """Generate a briefing when the half-month period changed OR war status transitioned; returns info dict or None."""
    period = period_start(state)
    if not period or out_dir is None:
        return None
    plan = strategic_planner.ensure_strategic_plan(state)
    bstate = plan.setdefault("briefing", {})
    prev_m = bstate.get("metrics") or {}
    dip = ((state.get("politics") or {}).get("diplomacy") or {})
    raw_opps = ((state.get("military") or {}).get("war_context") or {})
    cur_war = bool(raw_opps.get("at_war"))
    cur_opps = sorted(
        str(w.get("tag") or w.get("country_id"))
        for w in (dip.get("war_opponents") or [])
        if isinstance(w, dict)
    )
    war_changed = bool(
        bstate.get("last_period") == period
        and prev_m
        and (bool(prev_m.get("at_war")) != cur_war or list(prev_m.get("war_opponents") or []) != cur_opps)
    )
    if not force and not war_changed and bstate.get("last_period") == period:
        return None
    brief = build_briefing(state, bstate.get("metrics"))
    if war_changed and isinstance(brief.get("sections", {}).get("changes"), dict):
        brief["sections"]["changes"]["war_status_changed"] = True
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    suffix = f"{period}-war" if war_changed else period
    md_path = out / f"{suffix}.md"
    json_path = out / f"{suffix}.json"
    md_path.write_text(render_markdown(brief), encoding="utf-8")
    json_path.write_text(json.dumps(brief, ensure_ascii=False, indent=1), encoding="utf-8")
    terr = plan.get("territory")
    if isinstance(terr, dict) and isinstance(terr.get("period_log"), dict):
        terr["period_log"] = {"lost": [], "gained": []}
    bstate.update({
        "last_period": period,
        "unread": True,
        "md_path": str(md_path),
        "json_path": str(json_path),
        "metrics": brief["metrics"],
    })
    return {"period": period, "md": str(md_path), "json": str(json_path), **({"war_status_changed": True} if war_changed else {})}


def read_section(state, section="summary"):
    """Return a briefing section; 'summary' and 'all' mark the briefing as read."""
    plan = strategic_planner.ensure_strategic_plan(state)
    bstate = plan.get("briefing") or {}
    path = bstate.get("json_path")
    if not path or not Path(path).is_file():
        raise ValueError("NO_BRIEFING_AVAILABLE")
    brief = json.loads(Path(path).read_text(encoding="utf-8"))
    sec = str(section or "summary").strip().lower()
    head = {"period": brief.get("period"), "date": brief.get("date"), "country": brief.get("country"), "md": bstate.get("md_path")}
    if sec == "summary":
        bstate["unread"] = False
        out = dict(head, sections={k: brief["sections"].get(k) for k in SUMMARY_SECTIONS})
        dash = brief.get("optimal_dashboard")
        if not isinstance(dash, dict):
            try:
                dash = hoi4_calculators.build_optimal_dashboard(state)
            except Exception:
                dash = None
        out["optimal_dashboard"] = dash
        war_sec = (brief.get("sections") or {}).get("war") or {}
        tmap = war_sec.get("theater_map")
        if isinstance(tmap, dict) and (
            war_sec.get("at_war")
            or war_sec.get("frontline_gaps")
            or war_sec.get("territory_review_pending")
            or tmap.get("warnings")
        ):
            out["theater_map"] = tmap
        return out
    if sec == "all":
        bstate["unread"] = False
        bstate["full_read_period"] = brief.get("period")
        out = dict(head, sections=brief["sections"])
        if isinstance(brief.get("optimal_dashboard"), dict):
            out["optimal_dashboard"] = brief["optimal_dashboard"]
        return out
    if sec not in SECTION_ORDER:
        raise ValueError(f"UNKNOWN_BRIEFING_SECTION:{sec}")
    return dict(head, sections={sec: brief["sections"].get(sec)})

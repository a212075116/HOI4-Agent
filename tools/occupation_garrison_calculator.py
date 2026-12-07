"""Pure live-runtime La Resistance Occupation & Garrison Optimizer for HOI4-Agent-Bridge.

Zero disk scanning: consumes exclusively live runtime memory from:
- `state["occupation"]` (`occupation.observe`, opcode 108): default law & garrison template,
  total garrison manpower need, live law catalog, owned templates, and per-occupied-country/state
  resistance, resistance_target, compliance, fulfillment_pct, and available_law_indices;
- `state["military"]["training"]` (`templates`, `sub_unit_catalog`): live battalion composition
  to compute exact suppression, manpower, estimated IC, and hardness per template;
- `state["inventory"]` / `state["politics"]` / `state["intelligence"]`: equipment/manpower
  shortage pressure and anti-partisan operative tips.

Emits directly executable `ready_actions` (`occupation.set_garrison_template`, `occupation.set_law`).
"""

import re

# Baseline HOI4 suppression, manpower, estimated IC, and hardness per battalion key.
# Pure engine mechanics constants (matching HOI4 defines/sub-unit baseline; zero disk IO).
_REGIMENT_GARRISON_STATS = {
    "cavalry": {"suppression": 2.0, "manpower": 1000, "ic": 60.0, "hardness": 0.0},
    "camelry": {"suppression": 2.0, "manpower": 1000, "ic": 60.0, "hardness": 0.0},
    "armored_car": {"suppression": 2.5, "manpower": 500, "ic": 240.0, "hardness": 0.65},
    "light_armor": {"suppression": 2.0, "manpower": 500, "ic": 350.0, "hardness": 0.80},
    "medium_armor": {"suppression": 2.0, "manpower": 500, "ic": 600.0, "hardness": 0.85},
    "heavy_armor": {"suppression": 2.0, "manpower": 500, "ic": 1000.0, "hardness": 0.90},
    "infantry": {"suppression": 1.0, "manpower": 1000, "ic": 50.0, "hardness": 0.0},
    "irregular_infantry": {"suppression": 1.0, "manpower": 1000, "ic": 45.0, "hardness": 0.0},
    "militia": {"suppression": 1.0, "manpower": 1000, "ic": 40.0, "hardness": 0.0},
    "bicycle_battalion": {"suppression": 1.5, "manpower": 1000, "ic": 65.0, "hardness": 0.0},
    "motorized": {"suppression": 1.0, "manpower": 1200, "ic": 140.0, "hardness": 0.10},
    "mechanized": {"suppression": 1.0, "manpower": 1200, "ic": 400.0, "hardness": 0.60},
    "mountaineers": {"suppression": 1.0, "manpower": 1000, "ic": 70.0, "hardness": 0.0},
    "marine": {"suppression": 1.0, "manpower": 1000, "ic": 70.0, "hardness": 0.0},
    "paratrooper": {"suppression": 1.0, "manpower": 1000, "ic": 70.0, "hardness": 0.0},
    "artillery_brigade": {"suppression": 0.0, "manpower": 500, "ic": 126.0, "hardness": 0.0},
    "anti_air_brigade": {"suppression": 0.0, "manpower": 500, "ic": 144.0, "hardness": 0.0},
    "anti_tank_brigade": {"suppression": 0.0, "manpower": 500, "ic": 144.0, "hardness": 0.0},
}

_SUPPORT_GARRISON_STATS = {
    "military_police": {"suppression_mult": 0.20, "manpower": 500, "ic": 60.0},
    "engineer": {"suppression_mult": 0.0, "manpower": 300, "ic": 120.0},
    "recon": {"suppression_mult": 0.0, "manpower": 500, "ic": 60.0},
    "artillery": {"suppression_mult": 0.0, "manpower": 300, "ic": 42.0},
    "anti_air": {"suppression_mult": 0.0, "manpower": 300, "ic": 80.0},
    "anti_tank": {"suppression_mult": 0.0, "manpower": 300, "ic": 96.0},
    "logistics_company": {"suppression_mult": 0.0, "manpower": 500, "ic": 120.0},
    "field_hospital": {"suppression_mult": 0.0, "manpower": 500, "ic": 160.0},
    "signal_company": {"suppression_mult": 0.0, "manpower": 500, "ic": 140.0},
    "maintenance_company": {"suppression_mult": 0.0, "manpower": 500, "ic": 100.0},
}

# Standard La Resistance occupation law profiles (higher compliance_gain = better long-term factories/manpower;
# lower garrison_mult = cheaper guns/manpower; stronger resistance_delta = faster resistance suppression).
_OCCUPATION_LAW_PROFILES = {
    "foreign_civilian_oversight": {
        "rank_name": "Civilian Oversight",
        "garrison_mult": 0.75,
        "resistance_delta": -10.0,
        "compliance_gain": 0.020,
        "role": "compliance_farming",
    },
    "civilian_oversight": {
        "rank_name": "Civilian Oversight",
        "garrison_mult": 0.75,
        "resistance_delta": -10.0,
        "compliance_gain": 0.020,
        "role": "compliance_farming",
    },
    "local_police_force_garrison": {
        "rank_name": "Local Police Force",
        "garrison_mult": 0.65,
        "resistance_delta": -15.0,
        "compliance_gain": 0.010,
        "role": "low_garrison_drain",
    },
    "secret_police_oversight": {
        "rank_name": "Secret Police",
        "garrison_mult": 0.85,
        "resistance_delta": -20.0,
        "compliance_gain": 0.005,
        "role": "balanced_security",
    },
    "military_governor_occupation": {
        "rank_name": "Military Governor",
        "garrison_mult": 1.00,
        "resistance_delta": -25.0,
        "compliance_gain": 0.000,
        "role": "resistance_suppression",
    },
    "martial_law_occupation": {
        "rank_name": "Martial Law",
        "garrison_mult": 1.25,
        "resistance_delta": -40.0,
        "compliance_gain": -0.025,
        "role": "crackdown",
    },
    "brutally_oppressive_occupation": {
        "rank_name": "Brutal Oppression",
        "garrison_mult": 1.75,
        "resistance_delta": -55.0,
        "compliance_gain": -0.050,
        "role": "emergency_uprising",
    },
    "autonomous_occupation": {
        "rank_name": "Local Autonomy",
        "garrison_mult": 0.60,
        "resistance_delta": -15.0,
        "compliance_gain": 0.030,
        "role": "compliance_farming",
    },
    "liberate_workers_occupation": {
        "rank_name": "Liberated Workers",
        "garrison_mult": 0.85,
        "resistance_delta": -15.0,
        "compliance_gain": 0.015,
        "role": "factory_extraction",
    },
}

_EXCLUDED_LAW_KEYS = frozenset({
    "missing_garrison_scaled_effect",
    "no_garrison",
})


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


def _guess_template_stats_from_name(name, manpower):
    """Heuristic fallback when training template grid is absent for an occupation template."""
    low = str(name or "").lower()
    mp = max(500, _i(manpower, 4000))
    bats = max(1.0, mp / 1000.0)
    if any(tok in low for tok in ("cav", "kavall", "kavaler", "caball", "caval", "horse", "骑")):
        supp = 2.0 * bats
        ic = 60.0 * bats
        hard = 0.0
    elif any(tok in low for tok in ("armored car", "panzerwagen", "装甲车")):
        supp = 2.5 * max(1.0, mp / 500.0)
        ic = 240.0 * max(1.0, mp / 500.0)
        hard = 0.65
    elif any(tok in low for tok in ("tank", "panzer", "armour", "armor", "blind", "坦")):
        supp = 2.0 * max(1.0, mp / 500.0)
        ic = 420.0 * max(1.0, mp / 500.0)
        hard = 0.75
    else:
        supp = 1.0 * bats
        ic = 65.0 * bats
        hard = 0.0
    return {
        "suppression": round(supp, 2),
        "manpower": mp,
        "estimated_ic": round(ic, 1),
        "hardness_pct": round(hard * 100.0, 1),
        "has_mp_support": False,
        "combat_battalions": int(round(bats)),
        "support_companies": 0,
        "source": "name_and_manpower_estimate",
    }


def _evaluate_template_garrison_metrics(occ_tmpl, train_tmpl, sub_unit_by_id):
    """Compute exact suppression, manpower/suppression, and IC/suppression for one owned template."""
    name = str(occ_tmpl.get("name") or (train_tmpl or {}).get("name") or "")
    mp_live = _i(occ_tmpl.get("manpower"), _i((train_tmpl or {}).get("manpower"), 0))
    comp = _dict((train_tmpl or {}).get("composition"))
    if comp.get("available") is True:
        reg_cells = _list(_dict(comp.get("regiments")).get("cells"))
        sup_cells = _list(_dict(comp.get("support")).get("cells"))
        base_supp = 0.0
        est_mp = 0
        est_ic = 0.0
        hard_num = 0.0
        reg_cnt = 0
        cav_cnt = 0
        non_supp_line = 0
        for c in reg_cells:
            if not isinstance(c, dict):
                continue
            su = sub_unit_by_id.get(c.get("definition_id")) or {}
            key = str(c.get("key") or su.get("key") or "").lower()
            st = _REGIMENT_GARRISON_STATS.get(key)
            if st is None:
                if "cavalry" in key or "camelry" in key:
                    st = _REGIMENT_GARRISON_STATS["cavalry"]
                elif "armored_car" in key:
                    st = _REGIMENT_GARRISON_STATS["armored_car"]
                elif "armor" in key or "tank" in key:
                    st = _REGIMENT_GARRISON_STATS["light_armor"]
                elif any(k in key for k in ("artillery", "anti_air", "anti_tank", "rocket")):
                    st = _REGIMENT_GARRISON_STATS["artillery_brigade"]
                else:
                    st = _REGIMENT_GARRISON_STATS["infantry"]
            base_supp += st["suppression"]
            est_mp += st["manpower"]
            est_ic += st["ic"]
            hard_num += st["hardness"]
            reg_cnt += 1
            if "cav" in key or "camel" in key:
                cav_cnt += 1
            if st["suppression"] <= 0.0:
                non_supp_line += 1
        mp_mult = 1.0
        has_mp = False
        sup_cnt = 0
        for c in sup_cells:
            if not isinstance(c, dict):
                continue
            su = sub_unit_by_id.get(c.get("definition_id")) or {}
            key = str(c.get("key") or su.get("key") or "").lower()
            sst = _SUPPORT_GARRISON_STATS.get(key, {"suppression_mult": 0.0, "manpower": 400, "ic": 90.0})
            if key == "military_police" or "military_police" in key:
                mp_mult += 0.20
                has_mp = True
            est_mp += sst["manpower"]
            est_ic += sst["ic"]
            sup_cnt += 1
        final_mp = mp_live if mp_live > 0 else max(500, est_mp)
        final_supp = round(max(0.1, base_supp * mp_mult), 2)
        hard_pct = round((hard_num / max(1, reg_cnt)) * 100.0, 1)
        metrics = {
            "suppression": final_supp,
            "manpower": final_mp,
            "estimated_ic": round(max(10.0, est_ic), 1),
            "hardness_pct": hard_pct,
            "has_mp_support": has_mp,
            "combat_battalions": reg_cnt,
            "cavalry_battalions": cav_cnt,
            "wasted_zero_suppression_regiments": non_supp_line,
            "support_companies": sup_cnt,
            "source": "live_template_grid",
        }
    else:
        metrics = _guess_template_stats_from_name(name, mp_live)

    supp = max(0.1, float(metrics["suppression"]))
    mp_per_supp = round(metrics["manpower"] / supp, 1)
    ic_per_supp = round(metrics["estimated_ic"] / supp, 1)
    # Effective casualty/drain score: lower is better. Hardness cuts garrison manpower/equipment losses up to ~40%.
    loss_factor = max(0.55, 1.0 - 0.45 * (metrics["hardness_pct"] / 100.0))
    eff_score = round((mp_per_supp / 500.0) * 0.55 + (ic_per_supp / 30.0) * 0.45 * loss_factor, 3)

    return {
        "index": _i(occ_tmpl.get("index"), 0),
        "id": str(occ_tmpl.get("id") or ""),
        "name": name,
        **metrics,
        "mp_per_suppression": mp_per_supp,
        "ic_per_suppression": ic_per_supp,
        "efficiency_score": eff_score,
    }


def _select_best_law(
    laws_by_idx,
    avail_indices,
    *,
    avg_res,
    max_res,
    max_res_target,
    avg_comp,
    min_fulfillment,
    shortage_pressure,
    goal="auto",
):
    """Pick the optimal legal occupation law for a country or global default."""
    legal = [
        laws_by_idx[idx]
        for idx in avail_indices
        if idx in laws_by_idx and laws_by_idx[idx].get("key") not in _EXCLUDED_LAW_KEYS
    ]
    if not legal:
        return None, "NO_LEGAL_LAWS"

    by_key = {str(l.get("key") or ""): l for l in legal}

    def pick_first(keys):
        for k in keys:
            if k in by_key:
                return by_key[k]
        return None

    # Emergency crackdown: active uprising or very high resistance
    if max_res >= 60.0 or avg_res >= 50.0 or (max_res >= 45.0 and max_res_target >= 55.0):
        chosen = pick_first([
            "brutally_oppressive_occupation",
            "martial_law_occupation",
            "military_governor_occupation",
        ])
        if chosen:
            return chosen, f"Emergency resistance crackdown (max_res={max_res:.1f}%, target={max_res_target:.1f}%)"

    # Elevated resistance: suppress before sabotage burns factories
    if goal == "suppress_resistance" or max_res >= 30.0 or avg_res >= 25.0 or max_res_target >= 40.0:
        chosen = pick_first([
            "martial_law_occupation" if max_res >= 42.0 else "military_governor_occupation",
            "military_governor_occupation",
            "secret_police_oversight",
            "local_police_force_garrison",
        ])
        if chosen:
            return chosen, f"Suppress elevated resistance (avg={avg_res:.1f}%, max_target={max_res_target:.1f}%)"

    # Garrison shortage or manpower/gun squeeze with moderate resistance: Local Police Force saves 35% garrison drain
    if goal == "minimize_garrison" or shortage_pressure or min_fulfillment < 85.0 or (12.0 <= max_res < 30.0) or (25.0 <= max_res_target < 40.0):
        chosen = pick_first([
            "local_police_force_garrison",
            "autonomous_occupation",
            "foreign_civilian_oversight",
            "civilian_oversight",
            "secret_police_oversight",
        ])
        if chosen:
            why = (
                f"Minimize garrison drain (fulfillment={min_fulfillment:.0f}%, shortage={shortage_pressure})"
                if (shortage_pressure or min_fulfillment < 85.0)
                else f"Low-drain resistance control while growing compliance (target={max_res_target:.1f}%, comp={avg_comp:.1f}%)"
            )
            return chosen, why

    # Low resistance: maximize compliance snowball for free factories, resources, and collaboration governments
    chosen = pick_first([
        "autonomous_occupation",
        "foreign_civilian_oversight",
        "civilian_oversight",
        "liberate_workers_occupation",
        "local_police_force_garrison",
    ])
    if chosen:
        return chosen, f"Farm compliance for factories/manpower (res={avg_res:.1f}%, comp={avg_comp:.1f}%)"

    return legal[0], "Fallback legal occupation law"


def calculate_occupation_garrison_optimizer(state, *, params=None, game_root=None):
    """Optimize La Resistance garrison template and per-country/default occupation laws from live RAM."""
    del game_root
    st = _dict(state)
    p = _dict(params)
    goal = str(p.get("goal") or "auto").strip().lower()
    if goal not in ("auto", "maximize_compliance", "minimize_garrison", "suppress_resistance"):
        goal = "auto"

    occ = _dict(st.get("occupation"))
    pol = _dict(st.get("politics"))
    if occ.get("available") is not True:
        supported = pol.get("occupation_supported") is True
        return {
            "available": False,
            "reason": "OCCUPATION_NOT_OBSERVED" if supported else "OCCUPATION_NOT_SUPPORTED",
            "hint": (
                "Call hoi4_inspect_domain('politics', 'occupation') or occupation.observe(0, 0) first."
                if supported
                else "Live occupation governance binding requires HOI4 1.20.1.0."
            ),
            "ready_actions": [],
            "key_milestones": [],
        }

    # Check live manpower / infantry equipment shortage pressure
    inv = _dict(st.get("inventory"))
    inf_deficit = 0.0
    for row in _list(inv.get("shortages")):
        if isinstance(row, dict) and "infantry" in str(row.get("archetype") or row.get("equipment") or "").lower():
            inf_deficit += max(0.0, abs(_f(row.get("deficit") or row.get("need") or 0.0)))
    snap_mp = _f(_dict(_dict(st.get("snapshot")).get("state")).get("manpower"), 0.0)
    total_mp_need = _i(occ.get("total_garrison_manpower_need"), 0)
    shortage_pressure = bool(inf_deficit >= 1500.0 or (snap_mp > 0 and total_mp_need > 0 and snap_mp < total_mp_need * 2.0))

    # 1. Rank owned named division templates for garrison duty
    trn = _dict(_dict(st.get("military")).get("training"))
    sub_unit_by_id = {
        su.get("id"): su
        for su in _list(trn.get("sub_unit_catalog"))
        if isinstance(su, dict) and su.get("id") is not None
    }
    train_by_id = {
        str(t.get("id") or "").lower(): t
        for t in _list(trn.get("templates"))
        if isinstance(t, dict) and t.get("id")
    }
    train_by_name = {
        str(t.get("name") or ""): t
        for t in _list(trn.get("templates"))
        if isinstance(t, dict) and t.get("name")
    }

    def_tmpl = _dict(occ.get("default_garrison_template"))
    cur_tmpl_id = str(def_tmpl.get("id") or "").lower()
    cur_tmpl_name = str(def_tmpl.get("name") or "")

    ranked_templates = []
    cur_tmpl_eval = None
    for ot in _list(occ.get("garrison_templates")):
        if not isinstance(ot, dict):
            continue
        nm = str(ot.get("name") or "").strip()
        if not nm:
            continue  # Skip engine-internal unnamed default template (index 0)
        oid = str(ot.get("id") or "").lower()
        tt = train_by_id.get(oid) or train_by_name.get(nm)
        ev = _evaluate_template_garrison_metrics(ot, tt, sub_unit_by_id)
        ranked_templates.append(ev)
        if (cur_tmpl_id and oid == cur_tmpl_id) or (cur_tmpl_name and nm == cur_tmpl_name):
            cur_tmpl_eval = ev

    ranked_templates.sort(key=lambda r: (r["efficiency_score"], r["mp_per_suppression"], r["ic_per_suppression"], r["index"]))
    best_tmpl = ranked_templates[0] if ranked_templates else None

    ready_actions = []
    template_switch_recommended = False
    mp_savings_pct = 0.0
    ic_savings_pct = 0.0
    if best_tmpl and cur_tmpl_eval and best_tmpl["index"] != cur_tmpl_eval["index"]:
        if cur_tmpl_eval["mp_per_suppression"] > 0:
            mp_savings_pct = round(
                (1.0 - best_tmpl["mp_per_suppression"] / cur_tmpl_eval["mp_per_suppression"]) * 100.0, 1
            )
        if cur_tmpl_eval["ic_per_suppression"] > 0:
            ic_savings_pct = round(
                (1.0 - best_tmpl["ic_per_suppression"] / cur_tmpl_eval["ic_per_suppression"]) * 100.0, 1
            )
        if mp_savings_pct >= 15.0 or ic_savings_pct >= 15.0 or (best_tmpl["efficiency_score"] + 0.12 < cur_tmpl_eval["efficiency_score"]):
            template_switch_recommended = True
            ready_actions.append({
                "operation": "occupation.set_garrison_template",
                "parameter": 0,
                "secondary": best_tmpl["index"],
                "template_name": best_tmpl["name"],
                "reason": (
                    f"Switch default garrison template from '{cur_tmpl_eval['name']}' to '{best_tmpl['name']}' "
                    f"(saves {mp_savings_pct:.1f}% MP / {ic_savings_pct:.1f}% IC per suppression)"
                ),
            })

    # Also compute ideal template design note (e.g., if player lacks Cavalry or MP support)
    ideal_template_note = None
    if best_tmpl:
        if best_tmpl["mp_per_suppression"] > 600.0:
            ideal_template_note = (
                "No pure Cavalry garrison template detected (best owned costs "
                f"{best_tmpl['mp_per_suppression']} MP/supp vs 500 MP/supp for pure Cavalry, or 417 MP/supp with Military Police). "
                "Consider creating a pure Cavalry (2-width or 50-width + Military Police) garrison template."
            )
        elif not best_tmpl.get("has_mp_support") and total_mp_need >= 25000:
            ideal_template_note = (
                f"High total garrison need ({total_mp_need:,} MP): adding Military Police support to a large Cavalry template "
                "reduces garrison manpower & equipment drain by ~17-33%."
            )

    # 2. Evaluate occupied countries & optimal occupation laws
    laws_by_idx = {
        _i(l.get("index"), -1): l
        for l in _list(occ.get("laws"))
        if isinstance(l, dict) and l.get("index") is not None
    }
    occupied = [c for c in _list(occ.get("occupied_countries")) if isinstance(c, dict)]
    def_law_key = str(occ.get("default_law") or "")

    country_plans = []
    high_resistance_states = []
    unfulfilled_states = []
    global_avail_intersection = None

    for c in occupied:
        cid = _i(c.get("country_id"), 0)
        tag = str(c.get("tag") or f"C{cid}")
        avg_res = round(_f(c.get("avg_resistance"), 0.0), 2)
        avg_comp = round(_f(c.get("avg_compliance"), 0.0), 2)
        eff_law = str(c.get("effective_law") or def_law_key)
        states = [s for s in _list(c.get("states")) if isinstance(s, dict)]
        max_res = max((_f(s.get("resistance"), 0.0) for s in states), default=avg_res)
        max_tgt = max((_f(s.get("resistance_target"), 0.0) for s in states), default=avg_res)
        min_ful = min((_f(s.get("fulfillment_pct"), 100.0) for s in states), default=100.0)
        mp_need = sum(_i(s.get("manpower_needed"), 0) for s in states)
        mp_ful = sum(_i(s.get("manpower_fulfilled"), 0) for s in states)

        avail_l = [_i(x, -1) for x in _list(c.get("available_law_indices")) if _i(x, -1) in laws_by_idx]
        if avail_l:
            s_avail = set(avail_l)
            global_avail_intersection = s_avail if global_avail_intersection is None else (global_avail_intersection & s_avail)

        for s in states:
            r_val = _f(s.get("resistance"), 0.0)
            r_tgt = _f(s.get("resistance_target"), 0.0)
            ful = _f(s.get("fulfillment_pct"), 100.0)
            if r_val >= 25.0 or r_tgt >= 40.0:
                high_resistance_states.append({
                    "state_id": _i(s.get("state_id"), 0),
                    "tag": tag,
                    "resistance": round(r_val, 1),
                    "resistance_target": round(r_tgt, 1),
                    "compliance": round(_f(s.get("compliance"), 0.0), 1),
                    "fulfillment_pct": round(ful, 1),
                })
            if ful < 90.0 and _i(s.get("manpower_needed"), 0) > 0:
                unfulfilled_states.append({
                    "state_id": _i(s.get("state_id"), 0),
                    "tag": tag,
                    "fulfillment_pct": round(ful, 1),
                    "manpower_missing": max(0, _i(s.get("manpower_needed"), 0) - _i(s.get("manpower_fulfilled"), 0)),
                    "resistance_target": round(r_tgt, 1),
                })

        rec_law, why = _select_best_law(
            laws_by_idx,
            avail_l or list(laws_by_idx.keys()),
            avg_res=avg_res,
            max_res=max_res,
            max_res_target=max_tgt,
            avg_comp=avg_comp,
            min_fulfillment=min_ful,
            shortage_pressure=shortage_pressure,
            goal=goal,
        )
        rec_key = str(rec_law.get("key") or "") if rec_law else eff_law
        rec_idx = _i(rec_law.get("index"), -1) if rec_law else -1
        needs_change = bool(rec_law and rec_key != eff_law)

        plan_row = {
            "country_id": cid,
            "tag": tag,
            "state_count": len(states),
            "avg_resistance": avg_res,
            "max_resistance": round(max_res, 2),
            "max_resistance_target": round(max_tgt, 2),
            "avg_compliance": avg_comp,
            "manpower_needed": mp_need,
            "manpower_fulfilled": mp_ful,
            "min_fulfillment_pct": round(min_ful, 1),
            "current_law": eff_law,
            "recommended_law": rec_key,
            "recommended_law_index": rec_idx,
            "change_recommended": needs_change,
            "rationale": why,
        }
        country_plans.append(plan_row)
        if needs_change and cid > 0 and rec_idx >= 0:
            ready_actions.append({
                "operation": "occupation.set_law",
                "parameter": cid,
                "secondary": rec_idx,
                "tag": tag,
                "law_key": rec_key,
                "reason": f"Set {tag} occupation law {eff_law} -> {rec_key}: {why}",
            })

    # Recommend optimal global default occupation law when occupied territories exist or default is harsh
    all_legal_default = sorted(global_avail_intersection) if global_avail_intersection else [
        idx for idx, l in laws_by_idx.items() if l.get("key") not in _EXCLUDED_LAW_KEYS
    ]
    def_rec_law, def_why = _select_best_law(
        laws_by_idx,
        all_legal_default,
        avg_res=max((c["avg_resistance"] for c in country_plans), default=0.0),
        max_res=max((c["max_resistance"] for c in country_plans), default=0.0),
        max_res_target=max((c["max_resistance_target"] for c in country_plans), default=0.0),
        avg_comp=min((c["avg_compliance"] for c in country_plans), default=0.0),
        min_fulfillment=min((c["min_fulfillment_pct"] for c in country_plans), default=100.0),
        shortage_pressure=shortage_pressure,
        goal=goal,
    )
    default_law_change = False
    if def_rec_law and str(def_rec_law.get("key") or "") != def_law_key:
        default_law_change = True
        if not occupied:
            ready_actions.append({
                "operation": "occupation.set_law",
                "parameter": 0,
                "secondary": _i(def_rec_law.get("index"), 0),
                "law_key": str(def_rec_law.get("key") or ""),
                "reason": f"Set default occupation law {def_law_key} -> {def_rec_law.get('key')}: {def_why}",
            })

    # Optional LaR Intelligence operative anti-partisan synergy
    intel = _dict(st.get("intelligence"))
    anti_partisan_tip = None
    if high_resistance_states and intel.get("available") is True:
        idle_ops = [
            o for o in _list(intel.get("operatives"))
            if isinstance(o, dict) and str(o.get("mission") or o.get("mission_type") or "") in ("no_mission", "counter_intelligence", "")
        ]
        if idle_ops:
            top_hot = sorted(high_resistance_states, key=lambda x: (-x["resistance"], -x["resistance_target"]))[0]
            anti_partisan_tip = (
                f"State {top_hot['state_id']} ({top_hot['tag']}) has {top_hot['resistance']}% resistance "
                f"(target {top_hot['resistance_target']}%): assign operative '{idle_ops[0].get('id')}' with "
                f"intelligence.assign_operative_mission(unit='{idle_ops[0].get('id')}', mission='root_out_resistance', target={top_hot['state_id']})."
            )

    country_plans.sort(key=lambda r: (-r["max_resistance"], -r["max_resistance_target"], r["min_fulfillment_pct"]))
    high_resistance_states.sort(key=lambda r: (-r["resistance"], -r["resistance_target"]))
    unfulfilled_states.sort(key=lambda r: (r["fulfillment_pct"], -r["manpower_missing"]))

    law_change_count = sum(1 for c in country_plans if c["change_recommended"])
    max_res_overall = max((c["max_resistance"] for c in country_plans), default=0.0)
    min_ful_overall = min((c["min_fulfillment_pct"] for c in country_plans), default=100.0)

    milestones = []
    if template_switch_recommended and best_tmpl:
        milestones.append(
            f"Switch default garrison template -> '{best_tmpl['name']}' (idx={best_tmpl['index']}, saves {mp_savings_pct:.1f}% MP / {ic_savings_pct:.1f}% IC)"
        )
    if law_change_count > 0:
        milestones.append(f"Optimize occupation law on {law_change_count}/{len(country_plans)} occupied countries")
    if unfulfilled_states:
        milestones.append(f"Garrison deficit in {len(unfulfilled_states)} state(s) (min fulfillment {min_ful_overall:.0f}%)")
    if not milestones:
        milestones.append(
            f"Occupation stable ({len(country_plans)} occupied countries, max resistance {max_res_overall:.1f}%, default law={def_law_key})"
        )

    headline = (
        f"Occupation audit: {len(country_plans)} occupied countries, total garrison need {total_mp_need:,} MP, "
        f"max resistance {max_res_overall:.1f}%, min fulfillment {min_ful_overall:.0f}%, "
        f"{len(ready_actions)} actionable optimization(s)."
    )

    return {
        "available": True,
        "calculator": "occupation_garrison_optimizer",
        "data_source": "live_runtime_memory",
        "goal": goal,
        "default_law": def_law_key,
        "recommended_default_law": str(def_rec_law.get("key") or def_law_key) if def_rec_law else def_law_key,
        "default_law_change_recommended": default_law_change,
        "default_garrison_template": cur_tmpl_eval or def_tmpl,
        "best_garrison_template": best_tmpl,
        "template_switch_recommended": template_switch_recommended,
        "template_mp_savings_pct": mp_savings_pct,
        "template_ic_savings_pct": ic_savings_pct,
        "ranked_garrison_templates": ranked_templates[:8],
        "ideal_template_note": ideal_template_note,
        "total_garrison_manpower_need": total_mp_need,
        "shortage_pressure": shortage_pressure,
        "occupied_country_count": len(country_plans),
        "max_resistance": round(max_res_overall, 2),
        "min_fulfillment_pct": round(min_ful_overall, 1),
        "high_resistance_states": high_resistance_states[:12],
        "unfulfilled_states": unfulfilled_states[:12],
        "country_law_recommendations": country_plans[:16],
        "anti_partisan_operative_tip": anti_partisan_tip,
        "ready_actions": ready_actions[:12],
        "summary_headline": headline,
        "key_milestones": milestones,
    }

"""Pure live-runtime Army, Navy, and Air XP optimizer for HOI4-Agent-Bridge.

100% pure Python stdlib and live runtime RAM state (`state["politics"]`,
`state["military"]`, `state["production"]`, `state["world_live"]`,
`state["snapshot"]`): zero disk scanning (`game_root` is always ignored).
"""

from datetime import date, timedelta
import math
import re

_DEFAULT_SCALE = 100000.0
_Q15_SCALE = 32768.0
_DAILY_TRAINING_ATTRITION_RATE = 0.06 / 365.0  # ~0.016438% of exercising IC/day
_AIR_FUEL_PER_PLANE_DAY = 0.20
_NAVY_FUEL_PER_SHIP_DAY = 1.50
_COLOR_ESCAPE_RE = re.compile(r"(?:\x11.|§.)")

_DOMAIN_DEFAULT_TARGETS = {
    "army": 75.0,
    "navy": 50.0,
    "air": 50.0,
}

_SINGLE_SLOT_ADVISOR_CATEGORIES = frozenset({
    "army_chief",
    "navy_chief",
    "air_chief",
    "theorist",
})

_SPIRIT_CATEGORIES = frozenset({
    "academy_spirit",
    "army_spirit",
    "division_command_spirit",
    "air_force_spirit",
    "naval_academy_spirit",
    "navy_spirit",
    "naval_command_spirit",
})

# Standard HOI4 trait-name fallback when live `trait_effects` omits XP keys.
_TRAIT_XP_FALLBACK = (
    # Chiefs tier 1/2/3 -> +0.2 / +0.3 / +0.4
    ("army_chief_", "_1", "army", 0.20),
    ("army_chief_", "_2", "army", 0.30),
    ("army_chief_", "_3", "army", 0.40),
    ("navy_chief_", "_1", "navy", 0.20),
    ("navy_chief_", "_2", "navy", 0.30),
    ("navy_chief_", "_3", "navy", 0.40),
    ("air_chief_", "_1", "air", 0.20),
    ("air_chief_", "_2", "air", 0.30),
    ("air_chief_", "_3", "air", 0.40),
)

_THEORIST_TRAIT_EXACT = {
    "military_theorist": ("army", 0.05),
    "mobile_warfare_expert": ("army", 0.05),
    "superior_firepower_expert": ("army", 0.05),
    "grand_battle_plan_expert": ("army", 0.05),
    "mass_assault_expert": ("army", 0.05),
    "blitzkrieg_theorist": ("army", 0.05),
    "naval_theorist": ("navy", 0.05),
    "naval_aviation_pioneer": ("navy", 0.05),
    "grand_fleet_proponent": ("navy", 0.05),
    "submarine_specialist": ("navy", 0.05),
    "air_warfare_theorist": ("air", 0.05),
    "dive_bomber": ("air", 0.05),
    "victory_through_airpower": ("air", 0.05),
    "close_air_support_proponent": ("air", 0.05),
    "assault_avaition": ("air", 0.05),
}


def _dict(obj):
    return obj if isinstance(obj, dict) else {}


def _list(obj):
    return obj if isinstance(obj, list) else []


def _as_float(val, default=None):
    if val is None or isinstance(val, bool):
        return default
    if isinstance(val, (int, float)):
        fv = float(val)
        return default if (math.isnan(fv) or math.isinf(fv)) else fv
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return default
        try:
            fv = float(s)
            return default if (math.isnan(fv) or math.isinf(fv)) else fv
        except ValueError:
            return default
    return default


def _as_int(val, default=None):
    fv = _as_float(val, None)
    if fv is None:
        return default
    return int(round(fv))


def _clean_text(val):
    if not isinstance(val, str):
        return ""
    return _COLOR_ESCAPE_RE.sub("", val).strip()


def _extract_current_date(state):
    d = _dict(_dict(_dict(state).get("snapshot")).get("state")).get("date")
    if isinstance(d, dict):
        y = _as_int(d.get("year"), None)
        m = _as_int(d.get("month"), None)
        day = _as_int(d.get("day"), None)
        if y and m and day:
            try:
                return date(y, m, day)
            except ValueError:
                pass
    return date(1936, 1, 1)


def _iso_plus_days(base_date, days):
    if days is None or base_date is None:
        return None
    try:
        d_int = max(0, int(round(float(days))))
        if d_int > 36500:
            return None
        return (base_date + timedelta(days=d_int)).isoformat()
    except (TypeError, ValueError, OverflowError):
        return None


def _extract_player_identity(state):
    st = _dict(state)
    snap_pc = _dict(_dict(_dict(st.get("snapshot")).get("state")).get("player_country"))
    res_pc = _dict(_dict(st.get("research")).get("country"))
    cid = res_pc.get("id") if res_pc.get("id") is not None else snap_pc.get("id")
    raw_tag = res_pc.get("tag") or snap_pc.get("tag") or ""
    tag = _clean_text(str(raw_tag)).upper()
    if not tag and cid is not None:
        for wc in _list(_dict(st.get("world_live")).get("countries")):
            if isinstance(wc, dict) and (wc.get("country_id") == cid or wc.get("id") == cid):
                tag = _clean_text(str(wc.get("tag") or "")).upper()
                if tag:
                    break
    return cid, tag


def _is_player_at_war(state, player_tag):
    st = _dict(state)
    mil = _dict(st.get("military"))
    if _dict(mil.get("war_context")).get("at_war") is True:
        return True
    pol = _dict(st.get("politics"))
    dip = _dict(pol.get("diplomacy"))
    if _list(dip.get("war_opponents")):
        return True
    if player_tag:
        for wc in _list(_dict(st.get("world_live")).get("countries")):
            if isinstance(wc, dict) and _clean_text(str(wc.get("tag") or "")).upper() == player_tag:
                if wc.get("at_war") is True:
                    return True
    return False


def _extract_modifier_map(item):
    """Parse flat or nested `trait_effects` and `effects` into a float dict."""
    mods = {}
    if not isinstance(item, dict):
        return mods

    def _add_entry(entry):
        if not isinstance(entry, dict):
            return
        k = entry.get("key") or entry.get("name") or entry.get("localization_key")
        if not k:
            return
        val = _as_float(
            entry.get("value_decimal") if entry.get("value_decimal") is not None else entry.get("value"),
            None,
        )
        if val is not None:
            ks = str(k).strip()
            mods[ks] = mods.get(ks, 0.0) + val

    for te in _list(item.get("trait_effects")):
        if not isinstance(te, dict):
            continue
        vals = te.get("values")
        if isinstance(vals, list):
            for v in vals:
                _add_entry(v)
        else:
            _add_entry(te)

    eff = item.get("effects")
    if isinstance(eff, dict):
        for v in (_list(eff.get("values")) + _list(eff.get("companies"))):
            _add_entry(v)
    elif isinstance(eff, list):
        for v in eff:
            _add_entry(v)
    return mods


def _fallback_xp_from_traits(traits):
    """Fallback daily XP map when live `trait_effects` omits `experience_gain_*`."""
    gains = {"army": 0.0, "navy": 0.0, "air": 0.0}
    for raw_t in _list(traits):
        t = _clean_text(str(raw_t or "")).lower()
        if not t:
            continue
        if t in _THEORIST_TRAIT_EXACT:
            dom, val = _THEORIST_TRAIT_EXACT[t]
            gains[dom] += val
            continue
        for prefix, suffix, dom, val in _TRAIT_XP_FALLBACK:
            if t.startswith(prefix) and t.endswith(suffix):
                gains[dom] += val
                break
        else:
            if "theorist" in t:
                if "navy" in t or "naval" in t:
                    gains["navy"] += 0.05
                elif "air" in t:
                    gains["air"] += 0.05
                elif "military" in t or "army" in t:
                    gains["army"] += 0.05
    return gains


def _extract_advisor_xp_profile(adv, scale, cur_pp):
    """Return normalized XP profile dict for one advisor candidate."""
    mods = _extract_modifier_map(adv)
    traits = [_clean_text(str(t)) for t in _list(adv.get("traits")) if t is not None and _clean_text(str(t))]
    fallback = _fallback_xp_from_traits(traits)

    daily_xp = {}
    daily_factor = {}
    for dom in ("army", "navy", "air"):
        ek = f"experience_gain_{dom}"
        fk = f"experience_gain_{dom}_factor"
        if ek in mods:
            daily_xp[dom] = round(mods[ek], 4)
        else:
            daily_xp[dom] = round(fallback[dom], 4)
        daily_factor[dom] = round(mods.get(fk, 0.0), 4)

    pp_cost = _as_float(adv.get("pp_cost"), None)
    if pp_cost is None:
        raw_pp_cost = _as_float(adv.get("political_power_cost_raw"), None)
        pp_cost = (raw_pp_cost / scale) if raw_pp_cost is not None else 150.0
    pp_cost = max(0.0, round(float(pp_cost), 1))

    cp_cost = _as_float(adv.get("cp_cost"), None)
    if cp_cost is None:
        raw_cp = _as_float(adv.get("command_power_cost_raw"), None)
        cp_cost = (raw_cp / scale) if raw_cp is not None else 0.0
    cp_cost = max(0.0, round(float(cp_cost), 1))

    installed = bool(adv.get("installed"))
    elig_nf = bool(adv.get("eligible_except_funds"))
    if "can_appoint" in adv:
        can_appoint = bool(adv.get("can_appoint"))
    else:
        can_appoint = (not installed) and (not elig_nf) and (cur_pp + 1e-6 >= pp_cost)
    affordable_now = (not installed) and can_appoint

    return {
        "id": _as_int(adv.get("id"), None),
        "name": _clean_text(str(adv.get("name") or adv.get("character_key") or f"Advisor {adv.get('id')}")),
        "category": _clean_text(str(adv.get("category") or adv.get("slot") or "")).lower(),
        "traits": traits,
        "pp_cost": pp_cost,
        "cp_cost": cp_cost,
        "installed": installed,
        "affordable_now": affordable_now,
        "eligible_except_funds": elig_nf or ((not installed) and (not affordable_now) and cur_pp + 1e-6 < pp_cost),
        "daily_xp": daily_xp,
        "daily_xp_factor": daily_factor,
        "raw_modifiers": mods,
    }


def _extract_ideas_xp_and_spirits(state, scale):
    """Extract installed & selectable Officer Corps spirits and XP-modifying ideas."""
    pol = _dict(state.get("politics"))
    installed_flat = {"army": 0.0, "navy": 0.0, "air": 0.0}
    installed_factor = {"army": 0.0, "navy": 0.0, "air": 0.0}
    spirits_by_domain = {"army": [], "navy": [], "air": []}

    for it in _list(pol.get("ideas")):
        if not isinstance(it, dict):
            continue
        key = _clean_text(str(it.get("key") or it.get("name") or ""))
        cat = _clean_text(str(it.get("category") or it.get("group") or "")).lower()
        mods = _extract_modifier_map(it)
        installed = bool(it.get("installed"))
        can_select = bool(it.get("can_select"))
        is_spirit = (cat in _SPIRIT_CATEGORIES) or ("spirit" in cat) or ("spirit" in key.lower())

        for dom in ("army", "navy", "air"):
            xp_val = mods.get(f"experience_gain_{dom}", 0.0)
            fac_val = mods.get(f"experience_gain_{dom}_factor", 0.0)
            if installed:
                installed_flat[dom] += xp_val
                installed_factor[dom] += fac_val

            doc_key = {
                "army": "land_doctrine_cost_factor",
                "navy": "naval_doctrine_cost_factor",
                "air": "air_doctrine_cost_factor",
            }[dom]
            doc_cost_fac = mods.get(doc_key, 0.0)
            army_org_fac = mods.get("army_org_factor", 0.0) if dom == "army" else 0.0

            domain_match = (
                xp_val != 0.0
                or fac_val != 0.0
                or doc_cost_fac != 0.0
                or army_org_fac != 0.0
                or (
                    is_spirit
                    and (
                        (dom == "army" and any(k in cat for k in ("army", "academy", "division")))
                        or (dom == "navy" and ("navy" in cat or "naval" in cat))
                        or (dom == "air" and "air" in cat)
                    )
                )
            )
            if not domain_match:
                continue
            if not (installed or can_select or (it.get("allowed") is True and it.get("available") is True)):
                continue

            cost = _as_float(it.get("cost"), None)
            if cost is None:
                cr = _as_float(it.get("cost_raw"), None)
                cost = (cr / scale) if cr is not None else 0.0
            cost = max(0.0, round(float(cost), 1))
            currency = _clean_text(str(it.get("currency") or "political_power")).lower()
            idea_id = _as_int(it.get("id"), None)
            ready_action = None
            if can_select and not installed and idea_id is not None:
                ready_action = {
                    "operation": "politics.select_idea",
                    "parameter": idea_id,
                    "secondary": 0,
                    "key": key,
                    "currency": currency,
                    "cost": cost,
                }
            spirits_by_domain[dom].append({
                "id": idea_id,
                "key": key,
                "category": cat,
                "currency": currency,
                "cost": cost,
                "installed": installed,
                "can_select": can_select,
                "daily_xp": round(xp_val, 4),
                "daily_xp_factor": round(fac_val, 4),
                "doctrine_cost_factor": round(doc_cost_fac, 4),
                **({"army_org_factor": round(army_org_fac, 4)} if dom == "army" and army_org_fac != 0.0 else {}),
                "ready_action": ready_action,
            })

    return installed_flat, installed_factor, spirits_by_domain


def _extract_fuel_status(state):
    """Extract live fuel stockpile, capacity, and daily net in fuel units (Q15)."""
    raw = _dict(_dict(state.get("production")).get("fuel"))
    if not raw or raw.get("available") is False:
        return {
            "available": False,
            "stockpile": None,
            "capacity": None,
            "ratio": None,
            "daily_net": None,
        }

    cap = _as_float(raw.get("capacity"), None)
    if cap is None:
        cq = _as_float(raw.get("capacity_q15_raw"), None)
        if cq is not None:
            cap = cq / _Q15_SCALE

    ratio = _as_float(raw.get("ratio"), None)
    if ratio is None:
        rr = _as_float(raw.get("capacity_ratio_raw") if "capacity_ratio_raw" in raw else raw.get("ratio_raw"), None)
        if rr is not None:
            ratio = rr / _DEFAULT_SCALE

    stock = _as_float(raw.get("stockpile"), None)
    if stock is None:
        sq = _as_float(raw.get("stock_q15_raw"), None)
        if sq is not None:
            stock = sq / _Q15_SCALE
        elif cap is not None and ratio is not None:
            stock = cap * ratio

    if ratio is None and stock is not None and cap and cap > 0:
        ratio = stock / cap

    net = _as_float(raw.get("daily_net"), None)
    if net is None:
        nq = _as_float(raw.get("daily_net_q15_raw"), None)
        if nq is not None:
            net = nq / _Q15_SCALE

    return {
        "available": True,
        "stockpile": round(stock, 1) if stock is not None else None,
        "capacity": round(cap, 1) if cap is not None else None,
        "ratio": round(ratio, 4) if ratio is not None else None,
        "daily_net": round(net, 2) if net is not None else None,
    }


def _fuel_safety_metrics(fuel, exercise_fuel_burn, already_exercising_fuel=0.0):
    """Compute `safe_exercise_days_before_20pct_fuel` and low-fuel warning flag."""
    if not fuel.get("available"):
        return {
            "fuel_available": False,
            "safe_exercise_days_before_20pct_fuel": None,
            "low_fuel_warning": False,
            "fuel_sustainable": None,
        }

    stock = fuel.get("stockpile")
    cap = fuel.get("capacity")
    net = fuel.get("daily_net")
    ratio = fuel.get("ratio")

    floor_20 = (0.20 * cap) if (cap is not None and cap > 0) else 0.0
    if stock is None and cap is not None and ratio is not None:
        stock = cap * ratio

    extra_burn = max(0.0, float(exercise_fuel_burn) - float(already_exercising_fuel))
    proj_net = (float(net) - extra_burn) if net is not None else (-extra_burn if extra_burn > 0 else 0.0)

    safe_days = None
    sustainable = True
    if stock is not None:
        buffer = max(0.0, float(stock) - floor_20)
        if proj_net < -1e-6:
            safe_days = round(buffer / (-proj_net), 1)
            sustainable = False
        elif stock <= floor_20 and exercise_fuel_burn > 0:
            safe_days = 0.0
            sustainable = False

    low_ratio = (ratio is not None and ratio <= 0.25) or (
        stock is not None and cap is not None and cap > 0 and stock <= 0.25 * cap
    )
    short_runway = (safe_days is not None and safe_days < 30.0 and exercise_fuel_burn > 0)
    neg_net_low = (net is not None and net < 0 and exercise_fuel_burn > 0 and (safe_days is None or safe_days < 45.0))
    low_fuel = bool(low_ratio or short_runway or neg_net_low)

    return {
        "fuel_available": True,
        "stockpile": stock,
        "capacity": cap,
        "daily_net": net,
        "projected_daily_net_with_exercise": round(proj_net, 2),
        "safe_exercise_days_before_20pct_fuel": safe_days,
        "fuel_sustainable": sustainable,
        "low_fuel_warning": low_fuel,
    }


def _template_profile(tmpl):
    """Estimate battalion count and equipment IC cost for one live template."""
    comp = _dict(tmpl.get("composition"))
    reg_cells = _list(_dict(comp.get("regiments")).get("cells"))
    sup_cells = _list(_dict(comp.get("support")).get("cells"))
    if reg_cells:
        battalions = len(reg_cells)
    else:
        reg_map = tmpl.get("regiments")
        if isinstance(reg_map, dict) and reg_map:
            battalions = sum(max(0, _as_int(v, 0) or 0) for v in reg_map.values())
        else:
            mp = _as_float(tmpl.get("required_manpower") or tmpl.get("manpower"), None)
            battalions = max(1, int(round(mp / 1000.0))) if mp else 6

    cs = _dict(tmpl.get("combat_stats"))
    ic = _as_float(cs.get("ic_cost") or cs.get("build_cost_ic"), None)
    if ic is None and cs.get("ic_cost_raw") is not None:
        ic_scale = _as_float(cs.get("scale"), 1000.0) or 1000.0
        ic = _as_float(cs.get("ic_cost_raw"), 0.0) / ic_scale
    if ic is None or ic <= 0:
        ic = float(battalions) * 55.0 + float(len(sup_cells)) * 45.0

    return {
        "index": _as_int(tmpl.get("index"), 0),
        "name": _clean_text(str(tmpl.get("name") or f"Template {tmpl.get('index')}")),
        "battalions": max(1, int(battalions)),
        "ic_cost": round(float(ic), 1),
    }


def _army_exercise_xp(exercising_battalions, total_battalions, xp_factor=0.0):
    """HOI4 proportion-based daily Army XP formula (bounded for large armies)."""
    if exercising_battalions <= 0 or total_battalions <= 0:
        return 0.0
    ex_ratio = min(1.0, float(exercising_battalions) / max(1.0, float(total_battalions)))
    # Base proportion term (~0.05/day at 100% exercising) + size term capped at +0.15/day (total cap ~0.20/day).
    base_xp = 0.05 * ex_ratio + min(0.15, 0.001 * float(exercising_battalions) * ex_ratio)
    return round(base_xp * max(0.0, 1.0 + float(xp_factor)), 4)


def _extract_world_wars(state, player_tag, *, attache_supported=False):
    """Extract non-player active war theaters from `world_live.countries`."""
    wl = _dict(state.get("world_live"))
    countries = _list(wl.get("countries"))
    if not countries or wl.get("available") is False:
        return []

    seen_pairs = set()
    theaters = []
    single_at_war = []

    for c in countries:
        if not isinstance(c, dict):
            continue
        tag = _clean_text(str(c.get("tag") or "")).upper()
        if not tag or tag == player_tag:
            continue
        at_war = bool(c.get("at_war") is True)
        raw_enemies = (
            _list(c.get("war_enemy_tags"))
            or _list(c.get("enemies"))
            or _list(c.get("at_war_with"))
            or _list(c.get("war_opponents"))
        )
        enemy_tags = []
        for e in raw_enemies:
            et = _clean_text(str(e.get("tag") if isinstance(e, dict) else e)).upper()
            if et and et != tag:
                enemy_tags.append(et)

        if not at_war and not enemy_tags:
            continue
        if enemy_tags:
            for et in enemy_tags:
                if et == player_tag:
                    continue
                pair_key = tuple(sorted((tag, et)))
                if pair_key in seen_pairs:
                    continue
                seen_pairs.add(pair_key)
                theaters.append({
                    "theater": f"{tag} vs {et}",
                    "participants": [tag, et],
                    "attache_potential": True,
                    "native_bridge_supported": attache_supported,
                    "note": (
                        "Active foreign war detected in live world state. Attaché can be sent via "
                        "diplomacy.send_attache (check market.observe attache_targets for PP/CP costs and acceptance)."
                        if attache_supported
                        else "Active foreign war detected in live world state. Attaché/volunteers grant XP in HOI4, "
                        "but current bridge native actions support politics.appoint_advisor, military.army_training, "
                        "air.training, and politics.select_idea (no native attaché/volunteer binding yet)."
                    ),
                })
        else:
            single_at_war.append(tag)

    participants_in_pairs = {t for row in theaters for t in row["participants"]}
    for tag in single_at_war:
        if tag not in participants_in_pairs:
            theaters.append({
                "theater": f"{tag} (active war)",
                "participants": [tag],
                "attache_potential": True,
                "native_bridge_supported": attache_supported,
                "note": (
                    "Country flagged at_war in live world state; check diplomacy.send_attache via market.observe."
                    if attache_supported
                    else "Country flagged at_war in live world state without explicit opponent list; "
                    "attaché/volunteers do not yet have native bridge bindings."
                ),
            })

    return theaters


def _build_advisor_list_and_installed(advisors_raw, domain, scale, cur_pp):
    installed_flat = 0.0
    installed_factor = 0.0
    installed_sources = []
    occupied_single_slots = set()
    appointable = []

    for raw in advisors_raw:
        if not isinstance(raw, dict):
            continue
        prof = _extract_advisor_xp_profile(raw, scale, cur_pp)
        dx = prof["daily_xp"][domain]
        df = prof["daily_xp_factor"][domain]
        if prof["installed"]:
            if prof["category"] in _SINGLE_SLOT_ADVISOR_CATEGORIES:
                occupied_single_slots.add(prof["category"])
            if dx != 0.0 or df != 0.0:
                installed_flat += dx
                installed_factor += df
                installed_sources.append({
                    "kind": "advisor",
                    "id": prof["id"],
                    "name": prof["name"],
                    "category": prof["category"],
                    "daily_xp": dx,
                    "daily_xp_factor": df,
                })
            continue

        if dx <= 0.0 and df <= 0.0:
            continue
        if raw.get("allowed") is False or raw.get("available") is False:
            if not (prof["affordable_now"] or prof["eligible_except_funds"]):
                continue

        pp_cost = prof["pp_cost"]
        xp_per_100_pp = round((dx * 100.0 / max(1.0, pp_cost)), 4) if dx > 0 else 0.0
        ready_action = None
        if prof["affordable_now"] and prof["id"] is not None:
            ready_action = {
                "operation": "politics.appoint_advisor",
                "parameter": prof["id"],
                "secondary": 0,
                "name": prof["name"],
                "category": prof["category"],
                "pp_cost": pp_cost,
            }
        appointable.append({
            "id": prof["id"],
            "name": prof["name"],
            "category": prof["category"],
            "traits": prof["traits"],
            "pp_cost": pp_cost,
            "cp_cost": prof["cp_cost"],
            "affordable_now": prof["affordable_now"],
            "eligible_except_funds": prof["eligible_except_funds"],
            "daily_xp": dx,
            "daily_xp_factor": df,
            "xp_per_100_pp": xp_per_100_pp,
            "slot_occupied": prof["category"] in occupied_single_slots,
            "ready_action": ready_action,
        })

    appointable.sort(key=lambda a: (-a["daily_xp"], -a["daily_xp_factor"], a["pp_cost"], a["id"] or 0))
    return installed_flat, installed_factor, installed_sources, occupied_single_slots, appointable


def _simulate_advisor_combo_timeline(
    *,
    xp_needed,
    base_rate_without_advisors,
    installed_flat,
    installed_factor,
    exercise_base_xp,
    chosen_advisors,
    cur_pp,
    daily_pp,
):
    """Simulate exact sequential PP unlock timing for chosen advisors."""
    if xp_needed <= 0.0:
        return [], round(base_rate_without_advisors, 4), 0.0, 0.0

    # Order immediate affordable advisors first (highest daily XP first), then PP-gated ones.
    ordered = sorted(
        chosen_advisors,
        key=lambda a: (0 if a["pp_cost"] <= cur_pp + 1e-6 else 1, -a["daily_xp"], -a["daily_xp_factor"], a["pp_cost"]),
    )

    t_days = 0.0
    pp = float(cur_pp)
    xp = 0.0
    flat = float(installed_flat)
    fac = float(installed_factor)
    ex_base = float(exercise_base_xp)
    used_advisors = []

    def _rate(fl, fc):
        return (fl * (1.0 + fc)) + (ex_base * (1.0 + fc))

    cur_rate = _rate(flat, fac)
    for adv in ordered:
        cost = float(adv["pp_cost"])
        if pp + 1e-6 < cost:
            wait = (cost - pp) / max(0.1, float(daily_pp))
            xp_gain = cur_rate * wait
            if xp + xp_gain >= xp_needed - 1e-9 and cur_rate > 1e-9:
                t_days += (xp_needed - xp) / cur_rate
                xp = xp_needed
                break
            xp += xp_gain
            t_days += wait
            pp = cost

        pp = max(0.0, pp - cost)
        flat += float(adv["daily_xp"])
        fac += float(adv["daily_xp_factor"])
        cur_rate = _rate(flat, fac)
        used_advisors.append(adv)

    if xp < xp_needed - 1e-9:
        if cur_rate > 1e-9:
            t_days += (xp_needed - xp) / cur_rate
        else:
            return used_advisors, round(cur_rate, 4), None, round(sum(a["pp_cost"] for a in used_advisors), 1)

    pp_req = round(sum(a["pp_cost"] for a in used_advisors), 1)
    return used_advisors, round(cur_rate, 4), round(t_days, 1), pp_req


def _select_best_compatible_advisors(appointable, occupied_single_slots, max_pp_spend=None):
    """Pick the highest-XP compatible advisors respecting single-slot categories."""
    chosen = []
    used_single = set(occupied_single_slots)
    for adv in appointable:
        cat = adv["category"]
        if cat in _SINGLE_SLOT_ADVISOR_CATEGORIES and cat in used_single:
            continue
        if max_pp_spend is not None and adv["pp_cost"] > max_pp_spend + 1e-6:
            continue
        chosen.append(adv)
        if cat in _SINGLE_SLOT_ADVISOR_CATEGORIES:
            used_single.add(cat)
    return chosen


def _extract_attache_options(state, attache_supported, cur_pp, scale):
    mkt = _dict(_dict(state).get("market"))
    if not attache_supported or mkt.get("available") is not True:
        return [], []
    raw_targets = [t for t in _list(mkt.get("attache_targets")) if isinstance(t, dict)]
    options = []
    ready = []
    for t in raw_targets:
        cid = _as_int(t.get("country_id"), None)
        if cid is None or cid <= 0:
            continue
        tag = _clean_text(str(t.get("tag") or "")).upper()
        has_att = bool(t.get("has_attache"))
        can_send = bool(t.get("can_send"))
        will_acc = bool(t.get("will_accept"))
        score = _as_int(t.get("accept_score"), 0) or 0
        pp_raw = _as_float(t.get("pp_cost_raw"), 0.0) or 0.0
        cp_raw = _as_float(t.get("cp_cost_raw"), 0.0) or 0.0
        pp_cost = round(pp_raw / max(1.0, scale), 1)
        cp_cost = round(cp_raw / max(1.0, scale), 1)
        row = {
            "country_id": cid,
            "tag": tag,
            "has_attache": has_att,
            "can_send": can_send,
            "will_accept": will_acc,
            "accept_score": score,
            "pp_cost": pp_cost,
            "cp_cost": cp_cost,
            "pp_affordable_now": cur_pp + 1e-6 >= pp_cost,
        }
        options.append(row)
        if can_send and not has_att and will_acc and cur_pp + 1e-6 >= pp_cost:
            act = {
                "operation": "diplomacy.send_attache",
                "parameter": cid,
                "secondary": 0,
                "tag": tag,
                "accept_score": score,
                "pp_cost": pp_cost,
                "cp_cost": cp_cost,
            }
            row["ready_action"] = act
            ready.append(act)
    options.sort(key=lambda r: (0 if r.get("ready_action") else 1, 0 if r["will_accept"] else 1, -r["accept_score"], r["country_id"]))
    ready.sort(key=lambda r: (-r["accept_score"], r["parameter"]))
    return options, ready


def _evaluate_army_domain(
    *,
    state,
    start_dt,
    current_xp,
    target_xp,
    cur_pp,
    daily_pp,
    advisors_raw,
    ideas_flat,
    ideas_factor,
    spirits,
    scale,
    at_war,
    prefer_zero_attrition,
):
    mil = _dict(state.get("military"))
    units = _list(mil.get("units"))
    armies_obj = _dict(mil.get("armies"))
    armies = [a for a in _list(armies_obj.get("targets")) if isinstance(a, dict)]
    supported_army_actions = _list(armies_obj.get("supported_actions"))
    training_obj = _dict(mil.get("training"))
    templates_raw = [t for t in _list(training_obj.get("templates")) if isinstance(t, dict)]

    tmpls = [_template_profile(t) for t in templates_raw]
    if tmpls:
        avg_bat = sum(t["battalions"] for t in tmpls) / len(tmpls)
        avg_ic = sum(t["ic_cost"] for t in tmpls) / len(tmpls)
        largest_tmpl = max(tmpls, key=lambda t: (t["battalions"], t["ic_cost"]))
    else:
        avg_bat = 6.0
        avg_ic = 330.0
        largest_tmpl = {"index": 0, "name": "Largest Template", "battalions": 9, "ic_cost": 495.0}

    total_divisions = len(units) if units else sum(len(_list(a.get("members"))) for a in armies)
    total_battalions = max(float(total_divisions) * avg_bat, float(largest_tmpl["battalions"]) if total_divisions > 0 else 0.0)
    total_ic = float(total_divisions) * avg_ic

    inst_adv_flat, inst_adv_fac, inst_adv_srcs, occ_slots, appointable = _build_advisor_list_and_installed(
        advisors_raw, "army", scale, cur_pp
    )
    installed_flat = inst_adv_flat + ideas_flat["army"]
    installed_factor = inst_adv_fac + ideas_factor["army"]
    installed_sources = list(inst_adv_srcs) + [
        {"kind": "spirit", "key": s["key"], "daily_xp": s["daily_xp"], "daily_xp_factor": s["daily_xp_factor"]}
        for s in spirits if s["installed"] and (s["daily_xp"] != 0.0 or s["daily_xp_factor"] != 0.0)
    ]

    # Analyze armies for exercise eligibility (orders_count == 0 required).
    exercising_divs = 0
    eligible_armies = []
    blocked_armies = []
    army_ready_actions = []

    for a in armies:
        a_idx = _as_int(a.get("index"), None)
        tr = _dict(a.get("training"))
        is_ex = bool(tr.get("enabled") is True)
        can_start = bool(tr.get("can_request_start"))
        orders = _list(_dict(a.get("battle_plan_tree")).get("orders"))
        orders_cnt = _as_int(a.get("orders_count"), len(orders))
        members_cnt = len(_list(a.get("members")))
        if members_cnt == 0 and total_divisions > 0 and len(armies) == 1:
            members_cnt = total_divisions

        if is_ex:
            exercising_divs += members_cnt
            installed_sources.append({
                "kind": "army_exercise",
                "army_index": a_idx,
                "divisions": members_cnt,
            })

        if orders_cnt > 0:
            blocked_armies.append({
                "army_index": a_idx,
                "orders_count": orders_cnt,
                "reason": "military.army_training requires orders_count == 0 (delete frontline orders first)",
            })
        elif a_idx is not None and (is_ex or can_start):
            act_ok = (not supported_army_actions) or ("military.army_training" in supported_army_actions)
            row = {
                "army_index": a_idx,
                "divisions": members_cnt,
                "already_exercising": is_ex,
                "can_start": can_start and act_ok,
                "orders_count": orders_cnt,
            }
            eligible_armies.append(row)
            if not is_ex and can_start and act_ok:
                army_ready_actions.append({
                    "operation": "military.army_training",
                    "parameter": a_idx,
                    "secondary": 1,
                    "army_index": a_idx,
                    "divisions": members_cnt,
                    "orders_count": orders_cnt,
                })

    cur_ex_bat = float(exercising_divs) * avg_bat
    cur_ex_xp = _army_exercise_xp(cur_ex_bat, total_battalions, installed_factor)
    cur_rate = round(installed_flat * (1.0 + installed_factor) + cur_ex_xp, 4)

    xp_needed = max(0.0, round(target_xp - current_xp, 2))
    days_cur = round(xp_needed / cur_rate, 1) if (xp_needed > 0 and cur_rate > 1e-9) else (0.0 if xp_needed <= 0 else None)

    options = []
    # 1. Advisor options (zero attrition!)
    for adv in appointable:
        d_xp = round(adv["daily_xp"] * (1.0 + installed_factor + adv["daily_xp_factor"]), 4)
        t_alone = _simulate_advisor_combo_timeline(
            xp_needed=xp_needed,
            base_rate_without_advisors=cur_rate,
            installed_flat=installed_flat,
            installed_factor=installed_factor,
            exercise_base_xp=_army_exercise_xp(cur_ex_bat, total_battalions, 0.0),
            chosen_advisors=[adv],
            cur_pp=cur_pp,
            daily_pp=daily_pp,
        )[2]
        options.append({
            "option_id": f"advisor_{adv['id'] or adv['name']}",
            "kind": "advisor",
            "label": f"Appoint {adv['name']} ({adv['category'] or 'advisor'})",
            "daily_xp_gain": d_xp,
            "estimated_daily_attrition_ic": 0.0,
            "estimated_daily_fuel": 0.0,
            "pp_cost": adv["pp_cost"],
            "affordable_now": adv["affordable_now"],
            "zero_attrition": True,
            "days_to_target_alone": round(t_alone, 1) if t_alone is not None else None,
            "ready_actions": [adv["ready_action"]] if adv["ready_action"] else [],
            "notes": "Zero equipment attrition; stacks with exercise.",
        })

    # 2. Selectable spirits modifying XP/doctrine
    for sp in spirits:
        if sp["installed"]:
            continue
        d_xp = round(sp["daily_xp"] * (1.0 + installed_factor + sp["daily_xp_factor"]), 4)
        options.append({
            "option_id": f"spirit_{sp['key']}",
            "kind": "spirit",
            "label": f"Select spirit {sp['key']}",
            "daily_xp_gain": d_xp,
            "estimated_daily_attrition_ic": 0.0,
            "estimated_daily_fuel": 0.0,
            "pp_cost": sp["cost"] if "political" in sp["currency"] or sp["currency"] == "pp" else 0.0,
            "affordable_now": sp["can_select"],
            "zero_attrition": True,
            "days_to_target_alone": None,
            "ready_actions": [sp["ready_action"]] if sp["ready_action"] else [],
            "notes": f"doctrine_cost_factor={sp['doctrine_cost_factor']}",
        })

    # 3. Concrete Army Exercise options
    # Determine full exercisable divisions (armies with orders_count == 0, or all divisions in peacetime if no armies formed yet)
    exercisable_armies_divs = sum(ea["divisions"] for ea in eligible_armies)
    if armies:
        full_ex_divs = exercisable_armies_divs if exercisable_armies_divs > 0 else (0 if blocked_armies else total_divisions)
    else:
        full_ex_divs = total_divisions

    full_ex_bat = float(full_ex_divs) * avg_bat
    full_ex_ic = float(full_ex_divs) * avg_ic
    full_ex_xp = _army_exercise_xp(full_ex_bat, total_battalions, installed_factor)
    full_attrition_ic = round(full_ex_ic * _DAILY_TRAINING_ATTRITION_RATE, 2)

    options.append({
        "option_id": "full_army_exercise",
        "kind": "exercise",
        "label": "Full Army Exercise (all non-frontline armies)",
        "daily_xp_gain": full_ex_xp,
        "exercising_divisions": full_ex_divs,
        "exercising_ratio": round(min(1.0, full_ex_bat / max(1.0, total_battalions)), 3) if total_battalions > 0 else 0.0,
        "estimated_daily_attrition_ic": full_attrition_ic,
        "estimated_daily_attrition_pct_per_div": round(_DAILY_TRAINING_ATTRITION_RATE * 100.0, 4),
        "estimated_daily_fuel": 0.0,
        "pp_cost": 0.0,
        "affordable_now": bool(full_ex_divs > 0),
        "zero_attrition": False,
        "days_to_target_alone": round(xp_needed / max(1e-9, installed_flat * (1.0 + installed_factor) + full_ex_xp), 1)
        if (xp_needed > 0 and (installed_flat * (1.0 + installed_factor) + full_ex_xp) > 0)
        else (0.0 if xp_needed <= 0 else None),
        "ready_actions": list(army_ready_actions),
        "notes": "Requires military.army_training(army_index, 1) with orders_count == 0 on each army.",
    })

    # Single army exercise
    if eligible_armies:
        best_single = max(eligible_armies, key=lambda ea: ea["divisions"])
        single_divs = best_single["divisions"]
        single_actions = [a for a in army_ready_actions if a["army_index"] == best_single["army_index"]]
    else:
        single_divs = min(24, full_ex_divs) if (not armies and full_ex_divs > 0) else (max(1, full_ex_divs // max(1, len(armies))) if full_ex_divs > 0 else 0)
        single_actions = []

    single_bat = float(single_divs) * avg_bat
    single_ic = float(single_divs) * avg_ic
    single_ex_xp = _army_exercise_xp(single_bat, total_battalions, installed_factor)
    single_attrition_ic = round(single_ic * _DAILY_TRAINING_ATTRITION_RATE, 2)

    options.append({
        "option_id": "single_army_exercise",
        "kind": "exercise",
        "label": "Single Army Exercise (1 non-frontline army)",
        "daily_xp_gain": single_ex_xp,
        "exercising_divisions": single_divs,
        "exercising_ratio": round(min(1.0, single_bat / max(1.0, total_battalions)), 3) if total_battalions > 0 else 0.0,
        "estimated_daily_attrition_ic": single_attrition_ic,
        "estimated_daily_attrition_pct_per_div": round(_DAILY_TRAINING_ATTRITION_RATE * 100.0, 4),
        "estimated_daily_fuel": 0.0,
        "pp_cost": 0.0,
        "affordable_now": bool(single_divs > 0),
        "zero_attrition": False,
        "days_to_target_alone": round(xp_needed / max(1e-9, installed_flat * (1.0 + installed_factor) + single_ex_xp), 1)
        if (xp_needed > 0 and (installed_flat * (1.0 + installed_factor) + single_ex_xp) > 0)
        else (0.0 if xp_needed <= 0 else None),
        "ready_actions": single_actions,
        "notes": "Lower daily equipment attrition than full army exercise; proportionally lower XP.",
    })

    # 3rd option: peacetime_high_ratio_one_div_training ONLY when at_war == False
    if not at_war and total_divisions > 0:
        one_bat = float(largest_tmpl["battalions"])
        one_ic = float(largest_tmpl["ic_cost"])
        # Exercising 1 large division while holding only 1 fielded division gives 100% exercising ratio!
        one_xp = _army_exercise_xp(one_bat, one_bat, installed_factor)
        one_attrition = round(one_ic * _DAILY_TRAINING_ATTRITION_RATE, 2)
        red_pct = round(max(0.0, (1.0 - (one_attrition / max(1e-6, full_attrition_ic))) * 100.0), 1) if full_attrition_ic > 0 else 0.0
        options.append({
            "option_id": "peacetime_high_ratio_one_div_training",
            "kind": "exercise",
            "label": "Peacetime High-Ratio 1-Division Training (100% exercising proportion)",
            "daily_xp_gain": one_xp,
            "exercising_divisions": 1,
            "exercising_ratio": 1.0,
            "largest_template": largest_tmpl,
            "estimated_daily_attrition_ic": one_attrition,
            "attrition_reduction_vs_full_pct": red_pct,
            "estimated_daily_fuel": 0.0,
            "pp_cost": 0.0,
            "affordable_now": True,
            "zero_attrition": False,
            "days_to_target_alone": round(xp_needed / max(1e-9, installed_flat * (1.0 + installed_factor) + one_xp), 1)
            if (xp_needed > 0 and (installed_flat * (1.0 + installed_factor) + one_xp) > 0)
            else (0.0 if xp_needed <= 0 else None),
            "ready_actions": [],
            "notes": (
                f"PEACETIME ONLY: Exercising 1 large '{largest_tmpl['name']}' ({largest_tmpl['battalions']} battalions) "
                f"after disbanding excess tiny divisions achieves 100% exercising ratio with ~{red_pct}% less daily "
                f"rifle attrition ({one_attrition} vs {full_attrition_ic} IC/day). Leaves country vulnerable if war starts soon."
            ),
        })

    # Sort options by fastest/best ROI (or zero-attrition first if requested)
    options.sort(key=lambda o: (
        0 if (prefer_zero_attrition and o["zero_attrition"]) else (1 if prefer_zero_attrition else 0),
        0 if o["affordable_now"] else 1,
        -(o["daily_xp_gain"]),
        o["estimated_daily_attrition_ic"],
        o["pp_cost"],
    ))

    # Inspect live inventory shortages so full-army exercise warns on severe rifle/infantry deficits.
    inv_sh = _dict(_dict(state.get("inventory")).get("shortages"))
    inf_deficit = 0.0
    sh_scale = _as_float(inv_sh.get("fixed_scale"), 100000.0) or 100000.0
    for ent in _list(inv_sh.get("entries")):
        if not isinstance(ent, dict):
            continue
        ek = str(ent.get("equipment") or "").lower()
        if "infantry_equipment" in ek:
            bal = _as_float(ent.get("balance_raw"), None)
            if bal is not None and bal < 0:
                inf_deficit += abs(bal) / sh_scale
            elif _as_float(ent.get("deficit"), 0.0) > 0:
                inf_deficit += float(ent.get("deficit"))
    severe_inf_deficit = inf_deficit >= 2000.0

    # Build fastest_combo using sequential PP timeline
    chosen_advisors = _select_best_compatible_advisors(appointable, occ_slots)
    use_exercise = (not prefer_zero_attrition) and (not severe_inf_deficit) and (full_ex_divs > 0)
    ex_base_xp = _army_exercise_xp(full_ex_bat, total_battalions, 0.0) if use_exercise else 0.0
    used_advisors, combined_daily_xp, days_to_target_r, pp_req = _simulate_advisor_combo_timeline(
        xp_needed=xp_needed,
        base_rate_without_advisors=installed_flat * (1.0 + installed_factor) + ex_base_xp * (1.0 + installed_factor),
        installed_flat=installed_flat,
        installed_factor=installed_factor,
        exercise_base_xp=ex_base_xp,
        chosen_advisors=chosen_advisors,
        cur_pp=cur_pp,
        daily_pp=daily_pp,
    )

    combo_actions = []
    for adv in used_advisors:
        if adv["ready_action"]:
            combo_actions.append(adv["ready_action"])
        else:
            combo_actions.append({
                "operation": "politics.appoint_advisor",
                "parameter": adv["id"],
                "secondary": 0,
                "name": adv["name"],
                "pp_cost": adv["pp_cost"],
                "status": "wait_for_pp" if adv["eligible_except_funds"] else "pending_eligibility",
                "pp_needed": round(max(0.0, adv["pp_cost"] - cur_pp), 1),
            })
    if use_exercise:
        if army_ready_actions:
            combo_actions.extend(army_ready_actions)
        elif eligible_armies:
            combo_actions.append({"kind": "exercise", "option_id": "full_army_exercise", "status": "already_exercising"})

    ready_actions = [a["ready_action"] for a in chosen_advisors if a["ready_action"]]
    for sp in spirits:
        if sp["ready_action"]:
            ready_actions.append(sp["ready_action"])
    if use_exercise:
        ready_actions.extend(army_ready_actions)

    warnings = []
    if at_war:
        warnings.append("at_war_peacetime_one_div_disabled")
    if blocked_armies:
        warnings.append("armies_have_frontline_orders_blocking_exercise")
    if severe_inf_deficit:
        warnings.append(
            f"SEVERE_EQUIPMENT_DEFICIT_AVOID_FULL_ARMY_EXERCISE (infantry_equipment deficit ~{int(round(inf_deficit))}; "
            "prefer zero-attrition XP chief/theorist or 1-div exercise over burning scarce rifles)"
        )

    return {
        "domain": "army",
        "current_xp": round(current_xp, 2),
        "target_xp": round(target_xp, 2),
        "xp_needed": xp_needed,
        "current_estimated_daily_xp": cur_rate,
        "days_at_current_rate": days_cur,
        "at_war": at_war,
        "installed_xp_sources": installed_sources,
        "appointable_xp_advisors": appointable,
        "officer_corps_spirits": spirits,
        "army_exercise_context": {
            "total_divisions": total_divisions,
            "total_armies": len(armies),
            "exercising_divisions": exercising_divs,
            "eligible_armies_count": len(eligible_armies),
            "blocked_armies": blocked_armies,
            "largest_template": largest_tmpl,
            "formula": "daily_xp = (0.05 * ex_ratio + min(0.15, 0.001 * ex_battalions * ex_ratio)) * (1 + xp_factor); daily_attrition_ic = ex_ic * (0.06 / 365)",
        },
        "options": options,
        "fastest_combo": {
            "actions": combo_actions,
            "combined_daily_xp": combined_daily_xp,
            "days_to_target": days_to_target_r,
            "projected_target_date": _iso_plus_days(start_dt, days_to_target_r),
            "estimated_daily_attrition_ic": full_attrition_ic if use_exercise else 0.0,
            "pp_required": pp_req,
            "pp_affordable_now": cur_pp + 1e-6 >= pp_req,
            "zero_attrition": not use_exercise,
        },
        "ready_actions": ready_actions,
        "warnings": warnings,
    }


def _evaluate_air_or_navy_domain(
    *,
    domain,
    state,
    start_dt,
    current_xp,
    target_xp,
    cur_pp,
    daily_pp,
    advisors_raw,
    ideas_flat,
    ideas_factor,
    spirits,
    fuel,
    scale,
    prefer_zero_attrition,
):
    mil = _dict(state.get("military"))
    inst_adv_flat, inst_adv_fac, inst_adv_srcs, occ_slots, appointable = _build_advisor_list_and_installed(
        advisors_raw, domain, scale, cur_pp
    )
    installed_flat = inst_adv_flat + ideas_flat[domain]
    installed_factor = inst_adv_fac + ideas_factor[domain]
    installed_sources = list(inst_adv_srcs) + [
        {"kind": "spirit", "key": s["key"], "daily_xp": s["daily_xp"], "daily_xp_factor": s["daily_xp_factor"]}
        for s in spirits if s["installed"] and (s["daily_xp"] != 0.0 or s["daily_xp_factor"] != 0.0)
    ]

    ex_ready_actions = []
    already_ex_fuel = 0.0
    air_mils = 0
    full_ex_attrition_ic = 0.0
    prd = _dict(state.get("production"))
    if domain == "air":
        for ln in _list(prd.get("lines")):
            if not isinstance(ln, dict):
                continue
            eq_low = str(ln.get("equipment") or "").lower()
            if any(tok in eq_low for tok in ("airframe", "fighter", "bomber", "cas_equipment", "nav_bomber", "tac_bomber", "strat_bomber", "plane")):
                air_mils += max(0, _as_int(ln.get("requested_factories") or ln.get("active_factories"), 0) or 0)
        air_obj = _dict(mil.get("air"))
        wings = [w for w in _list(air_obj.get("wings")) if isinstance(w, dict)]
        sup_air = _list(air_obj.get("supported_actions"))
        air_ok = (not sup_air) or ("air.training" in sup_air)
        total_planes = sum(max(0, _as_int(w.get("aircraft_count") or w.get("aircraft"), 0) or 0) for w in wings)
        ex_planes = sum(
            max(0, _as_int(w.get("aircraft_count") or w.get("aircraft"), 0) or 0)
            for w in wings if w.get("training") is True
        )
        already_ex_fuel = ex_planes * _AIR_FUEL_PER_PLANE_DAY
        cur_ex_xp = min(0.25, 0.002 * float(ex_planes)) * (1.0 + installed_factor)
        full_ex_xp = min(0.25, 0.002 * float(total_planes)) * (1.0 + installed_factor)
        full_ex_fuel = round(float(total_planes) * _AIR_FUEL_PER_PLANE_DAY, 2)
        # Training accidents destroy irreplaceable aircraft (~0.1%/day * ~22 IC/plane)
        full_ex_attrition_ic = round(float(total_planes) * 22.0 * 0.001, 2)
        for w in wings:
            if w.get("training") is True:
                installed_sources.append({"kind": "air_training", "wing_id": w.get("id"), "aircraft": w.get("aircraft_count") or w.get("aircraft")})
            elif air_ok and w.get("can_start_training") is True and w.get("id"):
                ex_ready_actions.append({
                    "operation": "air.training",
                    "parameter": 0,
                    "secondary": 1,
                    "unit": w.get("id"),
                    "aircraft": w.get("aircraft_count") or w.get("aircraft") or 0,
                })
        domain_ctx = {
            "total_wings": len(wings),
            "total_planes": total_planes,
            "exercising_planes": ex_planes,
            "aircraft_mil_factories": air_mils,
            "estimated_daily_fuel_burn": full_ex_fuel,
            "estimated_daily_accident_attrition_ic": full_ex_attrition_ic,
        }
    else:
        navy_obj = _dict(mil.get("navy"))
        fleets = [f for f in _list(navy_obj.get("fleets")) if isinstance(f, dict)]
        sup_navy = _list(navy_obj.get("supported_actions"))
        total_tfs = 0
        total_ships = 0
        ex_ships = 0
        native_navy_train = False
        for f in fleets:
            tfs = [t for t in _list(f.get("task_forces")) if isinstance(t, dict)]
            total_tfs += len(tfs)
            for t in tfs:
                ships = _list(t.get("ships"))
                scnt = len(ships) if ships else max(0, _as_int(t.get("ship_count"), 0) or 0)
                total_ships += scnt
                if t.get("all_missions_supported") is True:
                    native_navy_train = True
                if int(t.get("mission_type", t.get("mission", 0)) or 0) == 7:
                    ex_ships += scnt
                elif (t.get("all_missions_supported") is True) and ((not sup_navy) or ("navy.set_mission" in sup_navy)) and scnt > 0 and t.get("id"):
                    ex_ready_actions.append({
                        "operation": "navy.set_mission",
                        "parameter": 0,
                        "secondary": 7,
                        "unit": t.get("id"),
                        "ships": scnt,
                    })
        already_ex_fuel = ex_ships * _NAVY_FUEL_PER_SHIP_DAY
        cur_ex_xp = min(0.20, 0.004 * float(ex_ships)) * (1.0 + installed_factor)
        full_ex_xp = min(0.20, 0.004 * float(total_ships)) * (1.0 + installed_factor)
        full_ex_fuel = round(float(total_ships) * _NAVY_FUEL_PER_SHIP_DAY, 2)
        domain_ctx = {
            "total_fleets": len(fleets),
            "total_task_forces": total_tfs,
            "total_ships": total_ships,
            "exercising_ships": ex_ships,
            "dockyards_total": _as_int(prd.get("dockyards_total"), 0) or 0,
            "estimated_daily_fuel_burn": full_ex_fuel,
            "native_exercise_action_available": native_navy_train,
        }

    fuel_safety = _fuel_safety_metrics(fuel, full_ex_fuel, already_exercising_fuel=already_ex_fuel)
    low_fuel = fuel_safety["low_fuel_warning"]
    safe_days_val = fuel_safety.get("safe_exercise_days_before_20pct_fuel")
    unsustainable_fuel = (
        fuel_safety.get("fuel_available") is True
        and fuel_safety.get("fuel_sustainable") is False
        and (safe_days_val is None or safe_days_val < 180.0)
    )
    has_prod_lines = bool(_list(prd.get("lines")))
    air_no_production = (domain == "air" and has_prod_lines and air_mils <= 0)
    navy_low_relevance = (domain == "navy" and total_ships < 10 and (_as_int(prd.get("dockyards_total"), 0) or 0) < 5)
    exercise_discouraged = bool(low_fuel or unsustainable_fuel or air_no_production or (domain == "navy" and navy_low_relevance))
    if exercise_discouraged:
        domain_ctx["exercise_discouraged"] = True
        if air_no_production:
            domain_ctx["exercise_discouraged_reason"] = (
                f"DO_NOT_TRAIN_AIR_NO_FUEL_OR_NO_PRODUCTION: 0 aircraft MIL factories cannot replace training accidents "
                f"(~{full_ex_attrition_ic} IC/day) and burning {full_ex_fuel} fuel/day yields only ~{full_ex_xp:.3f} XP/day."
            )
        elif unsustainable_fuel or low_fuel:
            domain_ctx["exercise_discouraged_reason"] = (
                f"DO_NOT_TRAIN_{domain.upper()}_UNSUSTAINABLE_FUEL: projected net fuel {fuel_safety.get('projected_daily_net_with_exercise')}/day "
                f"(safe runway={safe_days_val}d); reserve fuel for wartime ops and use zero-fuel advisors instead."
            )
        else:
            domain_ctx["exercise_discouraged_reason"] = "Small fleet / <5 dockyards: avoid burning fuel on naval exercise."

    cur_rate = round(installed_flat * (1.0 + installed_factor) + cur_ex_xp, 4)
    xp_needed = max(0.0, round(target_xp - current_xp, 2))
    days_cur = round(xp_needed / cur_rate, 1) if (xp_needed > 0 and cur_rate > 1e-9) else (0.0 if xp_needed <= 0 else None)

    options = []
    for adv in appointable:
        d_xp = round(adv["daily_xp"] * (1.0 + installed_factor + adv["daily_xp_factor"]), 4)
        t_alone = _simulate_advisor_combo_timeline(
            xp_needed=xp_needed,
            base_rate_without_advisors=cur_rate,
            installed_flat=installed_flat,
            installed_factor=installed_factor,
            exercise_base_xp=(cur_ex_xp / max(1e-6, 1.0 + installed_factor)),
            chosen_advisors=[adv],
            cur_pp=cur_pp,
            daily_pp=daily_pp,
        )[2]
        options.append({
            "option_id": f"advisor_{adv['id'] or adv['name']}",
            "kind": "advisor",
            "label": f"Appoint {adv['name']} ({adv['category'] or domain})",
            "daily_xp_gain": d_xp,
            "estimated_daily_attrition_ic": 0.0,
            "estimated_daily_fuel": 0.0,
            "pp_cost": adv["pp_cost"],
            "affordable_now": adv["affordable_now"],
            "zero_attrition": True,
            "days_to_target_alone": round(t_alone, 1) if t_alone is not None else None,
            "ready_actions": [adv["ready_action"]] if adv["ready_action"] else [],
            "notes": "Zero fuel & zero equipment attrition.",
        })

    for sp in spirits:
        if sp["installed"]:
            continue
        d_xp = round(sp["daily_xp"] * (1.0 + installed_factor + sp["daily_xp_factor"]), 4)
        options.append({
            "option_id": f"spirit_{sp['key']}",
            "kind": "spirit",
            "label": f"Select spirit {sp['key']}",
            "daily_xp_gain": d_xp,
            "estimated_daily_attrition_ic": 0.0,
            "estimated_daily_fuel": 0.0,
            "pp_cost": sp["cost"] if "political" in sp["currency"] or sp["currency"] == "pp" else 0.0,
            "affordable_now": sp["can_select"],
            "zero_attrition": True,
            "days_to_target_alone": None,
            "ready_actions": [sp["ready_action"]] if sp["ready_action"] else [],
            "notes": f"doctrine_cost_factor={sp['doctrine_cost_factor']}",
        })

    if full_ex_xp > 0 or full_ex_fuel > 0:
        ex_total_rate = installed_flat * (1.0 + installed_factor) + full_ex_xp
        options.append({
            "option_id": f"{domain}_exercise",
            "kind": "exercise",
            "label": f"{domain.title()} Exercise",
            "daily_xp_gain": round(full_ex_xp, 4),
            "estimated_daily_attrition_ic": full_ex_attrition_ic,
            "estimated_daily_fuel": full_ex_fuel,
            "safe_exercise_days_before_20pct_fuel": fuel_safety.get("safe_exercise_days_before_20pct_fuel"),
            "pp_cost": 0.0,
            "affordable_now": (not exercise_discouraged) and bool(ex_ready_actions),
            "zero_attrition": False,
            "days_to_target_alone": round(xp_needed / max(1e-9, ex_total_rate), 1)
            if (xp_needed > 0 and ex_total_rate > 0)
            else (0.0 if xp_needed <= 0 else None),
            "ready_actions": [] if exercise_discouraged else list(ex_ready_actions),
            "notes": (
                domain_ctx.get("exercise_discouraged_reason")
                if exercise_discouraged
                else "Fuel reserves and production support training."
            ),
        })

    # Prefer zero-fuel advisors whenever low_fuel, exercise_discouraged, or prefer_zero_attrition is set
    options.sort(key=lambda o: (
        0 if ((prefer_zero_attrition or low_fuel or exercise_discouraged) and o["estimated_daily_fuel"] == 0.0 and o["zero_attrition"]) else (1 if (prefer_zero_attrition or low_fuel or exercise_discouraged) else 0),
        0 if o["affordable_now"] else 1,
        -o["daily_xp_gain"],
        o["estimated_daily_fuel"],
        o["pp_cost"],
    ))

    chosen_advisors = _select_best_compatible_advisors(appointable, occ_slots)
    can_safe_exercise = (
        not prefer_zero_attrition
        and not exercise_discouraged
        and full_ex_xp > 0
        and bool(ex_ready_actions or already_ex_fuel > 0)
    )
    ex_base_xp = (full_ex_xp / max(1e-6, 1.0 + installed_factor)) if can_safe_exercise else (cur_ex_xp / max(1e-6, 1.0 + installed_factor))
    used_advisors, combined_daily_xp, days_to_target_r, pp_req = _simulate_advisor_combo_timeline(
        xp_needed=xp_needed,
        base_rate_without_advisors=installed_flat * (1.0 + installed_factor) + ex_base_xp * (1.0 + installed_factor),
        installed_flat=installed_flat,
        installed_factor=installed_factor,
        exercise_base_xp=ex_base_xp,
        chosen_advisors=chosen_advisors,
        cur_pp=cur_pp,
        daily_pp=daily_pp,
    )

    combo_actions = []
    for adv in used_advisors:
        if adv["ready_action"]:
            combo_actions.append(adv["ready_action"])
        else:
            combo_actions.append({
                "operation": "politics.appoint_advisor",
                "parameter": adv["id"],
                "secondary": 0,
                "name": adv["name"],
                "pp_cost": adv["pp_cost"],
                "status": "wait_for_pp" if adv["eligible_except_funds"] else "pending_eligibility",
                "pp_needed": round(max(0.0, adv["pp_cost"] - cur_pp), 1),
            })
    if can_safe_exercise and ex_ready_actions:
        combo_actions.extend(ex_ready_actions)

    ready_actions = [a["ready_action"] for a in chosen_advisors if a["ready_action"]]
    for sp in spirits:
        if sp["ready_action"]:
            ready_actions.append(sp["ready_action"])
    if not low_fuel and not prefer_zero_attrition and not exercise_discouraged:
        ready_actions.extend(ex_ready_actions)

    warnings = []
    if low_fuel:
        warnings.append("low_fuel_prefer_chief_over_exercise")
    if exercise_discouraged and domain_ctx.get("exercise_discouraged_reason"):
        warnings.append(domain_ctx["exercise_discouraged_reason"])

    return {
        "domain": domain,
        "current_xp": round(current_xp, 2),
        "target_xp": round(target_xp, 2),
        "xp_needed": xp_needed,
        "current_estimated_daily_xp": cur_rate,
        "days_at_current_rate": days_cur,
        "installed_xp_sources": installed_sources,
        "appointable_xp_advisors": appointable,
        "officer_corps_spirits": spirits,
        "exercise_context": domain_ctx,
        "fuel_safety": fuel_safety,
        "options": options,
        "fastest_combo": {
            "actions": combo_actions,
            "combined_daily_xp": combined_daily_xp,
            "days_to_target": days_to_target_r,
            "projected_target_date": _iso_plus_days(start_dt, days_to_target_r),
            "estimated_daily_attrition_ic": full_ex_attrition_ic if can_safe_exercise else 0.0,
            "estimated_daily_fuel": full_ex_fuel if can_safe_exercise else 0.0,
            "pp_required": pp_req,
            "pp_affordable_now": cur_pp + 1e-6 >= pp_req,
            "zero_attrition": not can_safe_exercise,
        },
        "ready_actions": ready_actions,
        "warnings": warnings,
    }


def calculate_xp_optimizer(state, *, params=None, game_root=None):
    """Compute fastest and most equipment/fuel-efficient Army/Navy/Air XP paths from live runtime RAM."""
    _ = game_root  # Explicitly ignored: zero disk I/O allowed.
    st = _dict(state)
    p = _dict(params)

    raw_domain = _clean_text(str(p.get("target_domain") or "all")).lower()
    if raw_domain in ("army", "navy", "air"):
        domains = (raw_domain,)
    else:
        raw_domain = "all"
        domains = ("army", "navy", "air")

    prefer_zero_attrition = bool(p.get("prefer_zero_attrition", False))
    start_dt = _extract_current_date(st)
    _, player_tag = _extract_player_identity(st)
    at_war = _is_player_at_war(st, player_tag)

    pol = _dict(st.get("politics"))
    scale = _as_float(pol.get("fixed_scale"), _DEFAULT_SCALE) or _DEFAULT_SCALE

    cur_pp = _as_float(_dict(pol.get("summary")).get("political_power"), None)
    if cur_pp is None:
        pp_raw = _as_float(pol.get("political_power_raw"), None)
        cur_pp = (pp_raw / scale) if pp_raw is not None else 0.0
    cur_pp = max(0.0, round(float(cur_pp), 2))

    daily_pp = _as_float(_dict(pol.get("summary")).get("daily_political_power"), None)
    if daily_pp is None:
        dpp_raw = _as_float(pol.get("daily_political_power_raw"), None)
        daily_pp = (dpp_raw / scale) if dpp_raw is not None else 2.0
    daily_pp = max(0.1, float(daily_pp))

    doc_xp = _dict(pol.get("doctrine_xp"))
    mil = _dict(st.get("military"))
    tr = _dict(mil.get("training"))
    fallback_army_xp = 0.0
    if tr.get("army_xp_raw") is not None:
        tr_scale = _as_float(tr.get("army_xp_scale"), scale) or scale
        fallback_army_xp = _as_float(tr.get("army_xp_raw"), 0.0) / tr_scale

    current_xp_map = {
        "army": max(0.0, float(_as_float(doc_xp.get("army"), fallback_army_xp) or 0.0)),
        "navy": max(0.0, float(_as_float(doc_xp.get("navy"), 0.0) or 0.0)),
        "air": max(0.0, float(_as_float(doc_xp.get("air"), 0.0) or 0.0)),
    }

    snap_allowed = {str(x).strip() for x in _list(_dict(_dict(_dict(st.get("snapshot")).get("capabilities")).get("actions")).get("allowed")) if str(x).strip()}
    dip_supported = {str(x).strip() for x in _list(_dict(pol.get("diplomacy")).get("supported_actions")) if str(x).strip()}
    attache_supported = "diplomacy.send_attache" in (snap_allowed | dip_supported)

    advisors_raw = _list(_dict(pol.get("advisors")).get("candidates"))
    ideas_flat, ideas_factor, spirits_by_domain = _extract_ideas_xp_and_spirits(st, scale)
    fuel = _extract_fuel_status(st)
    world_wars = _extract_world_wars(st, player_tag, attache_supported=attache_supported)
    attache_options, attache_ready = _extract_attache_options(st, attache_supported, cur_pp, scale)

    results = {}
    for dom in domains:
        dom_target_key = f"target_{dom}_xp"
        tgt = _as_float(p.get(dom_target_key), None)
        if tgt is None:
            tgt = _as_float(p.get("target_xp"), None)
        if tgt is None:
            tgt = _DOMAIN_DEFAULT_TARGETS[dom]
        tgt = max(0.0, float(tgt))

        if dom == "army":
            results["army"] = _evaluate_army_domain(
                state=st,
                start_dt=start_dt,
                current_xp=current_xp_map["army"],
                target_xp=tgt,
                cur_pp=cur_pp,
                daily_pp=daily_pp,
                advisors_raw=advisors_raw,
                ideas_flat=ideas_flat,
                ideas_factor=ideas_factor,
                spirits=spirits_by_domain["army"],
                scale=scale,
                at_war=at_war,
                prefer_zero_attrition=prefer_zero_attrition,
            )
        else:
            results[dom] = _evaluate_air_or_navy_domain(
                domain=dom,
                state=st,
                start_dt=start_dt,
                current_xp=current_xp_map[dom],
                target_xp=tgt,
                cur_pp=cur_pp,
                daily_pp=daily_pp,
                advisors_raw=advisors_raw,
                ideas_flat=ideas_flat,
                ideas_factor=ideas_factor,
                spirits=spirits_by_domain[dom],
                fuel=fuel,
                scale=scale,
                prefer_zero_attrition=prefer_zero_attrition,
            )

    if attache_ready and "army" in results:
        results["army"]["attache_options"] = attache_options
        results["army"]["ready_actions"].extend(attache_ready)

    all_ready = []
    for dom in domains:
        for act in results[dom]["ready_actions"]:
            all_ready.append({"domain": dom, **act})

    supported_ops = ["politics.appoint_advisor", "military.army_training", "air.training", "politics.select_idea"]
    unsupported_ops = ["send_volunteers"]
    if attache_supported:
        supported_ops.append("diplomacy.send_attache")
    else:
        unsupported_ops.insert(0, "send_attache")

    return {
        "available": True,
        "calculator": "xp_optimizer",
        "data_source": "live_runtime_memory",
        "date": start_dt.isoformat(),
        "player_tag": player_tag or None,
        "at_war": at_war,
        "target_domain": raw_domain,
        "prefer_zero_attrition": prefer_zero_attrition,
        "current_pp": cur_pp,
        "daily_pp_gain": round(daily_pp, 2),
        "doctrine_xp": {k: round(v, 2) for k, v in current_xp_map.items()},
        "fuel": fuel,
        "active_world_war_theaters": world_wars,
        "attache_options": attache_options,
        "native_action_support": {
            "supported": supported_ops,
            "unsupported": unsupported_ops,
        },
        **results,
        "ready_actions": all_ready,
    }

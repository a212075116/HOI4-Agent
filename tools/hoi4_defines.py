"""Pure runtime-first HOI4 math formulas and verified 1.20.1.0 baseline constants.

Never scans the game installation directory on disk: calculators always prefer live
values observed from HOI4 process memory (`state["map"]`, `state["world_live"]`,
`state["military"]`, `state["research"]`, `state["production"]`, `state["construction"]`)
and use these pure in-memory formulas/constants strictly as deterministic baselines.
"""
from datetime import date, timedelta
from functools import lru_cache

DEFAULT_TERRAIN = {
    "plains": {"combat_width": 70, "combat_support_width": 35, "attack": 0.0},
    "forest": {"combat_width": 60, "combat_support_width": 30, "attack": -0.15},
    "hills": {"combat_width": 70, "combat_support_width": 35, "attack": -0.25},
    "mountain": {"combat_width": 50, "combat_support_width": 25, "attack": -0.50},
    "urban": {"combat_width": 80, "combat_support_width": 40, "attack": -0.30},
    "jungle": {"combat_width": 60, "combat_support_width": 30, "attack": -0.30},
    "marsh": {"combat_width": 50, "combat_support_width": 25, "attack": -0.40},
    "desert": {"combat_width": 70, "combat_support_width": 35, "attack": 0.0},
}

_TERRAIN_ALIASES = {
    "plains": "plains", "plain": "plains", "平原": "plains",
    "forest": "forest", "森林": "forest",
    "hills": "hills", "hill": "hills", "丘陵": "hills",
    "mountain": "mountain", "mountains": "mountain", "山地": "mountain",
    "urban": "urban", "city": "urban", "城市": "urban", "城镇": "urban",
    "jungle": "jungle", "丛林": "jungle",
    "marsh": "marsh", "swamp": "marsh", "沼泽": "marsh",
    "desert": "desert", "沙漠": "desert",
}

DEFAULT_BUILDINGS = {
    "industrial_complex": {"base_cost": 10800},
    "arms_factory": {"base_cost": 7200},
    "dockyard": {"base_cost": 6400},
    "infrastructure": {"base_cost": 6000},
    "synthetic_refinery": {"base_cost": 14500},
    "fuel_silo": {"base_cost": 5000},
    "air_base": {"base_cost": 1250},
    "anti_air_building": {"base_cost": 2500},
    "radar_station": {"base_cost": 3375},
    "rocket_site": {"base_cost": 6400},
    "nuclear_reactor": {"base_cost": 30000},
    "land_facility": {"base_cost": 10000},
    "naval_facility": {"base_cost": 10000},
    "air_facility": {"base_cost": 10000},
    "nuclear_facility": {"base_cost": 15000},
}

DEFAULT_DEFINES = {
    "MAX_MIL_FACTORIES_PER_LINE": 150,
    "MAX_CIV_FACTORIES_PER_LINE": 15,
    "DEFAULT_MAX_NAV_FACTORIES_PER_LINE": 10,
    "CONVOY_MAX_NAV_FACTORIES_PER_LINE": 15,
    "CAPITAL_SHIP_MAX_NAV_FACTORIES_PER_LINE": 5,
    "BASE_FACTORY_SPEED": 4.0,
    "BASE_FACTORY_SPEED_MIL": 3.5,
    "BASE_FACTORY_SPEED_NAV": 2.0,
    "INFRA_CONSTRUCTION_PER_LEVEL": 0.2,
    "BASE_FACTORY_START_EFFICIENCY_FACTOR": 10.0,
    "BASE_FACTORY_MAX_EFFICIENCY_FACTOR": 50.0,
    "BASE_FACTORY_EFFICIENCY_GAIN": 1.0,
    "BASE_RESEARCH_POINTS_SAVED": 30.0,
    "BASE_YEAR_AHEAD_PENALTY_FACTOR": 2.0,
    "BASE_TECH_COST": 110.0,
    "BASE_POLITICAL_POWER_INCREASE": 2.0,
    "BASE_GENERATE_WARGOAL_DAILY_PP": 0.2,
    "PLANNING_GAIN": 0.02,
    "PLANNING_MAX": 0.30,
    "MIN_DIVISION_DEPLOYMENT_TRAINING": 0.20,
    "BASE_SURRENDER_LIMIT": 0.80,
    "MIN_SURRENDER_LIMIT": 0.20,
    "VICTORY_POINT_WORTH_FACTOR": 10.0,
    "SURRENDER_LIMIT_REDUCTION_PER_COLLABORATION": 0.15,
    "SURRENDER_LIMIT_MULT_FOR_COUNTRIES_WITH_NO_CORES": 0.70,
    "COMBAT_OVER_WIDTH_PENALTY": -1.0,
    "COMBAT_OVER_WIDTH_PENALTY_MAX": -0.33,
    "PIERCING_THRESHOLDS": (1.00, 0.75, 0.50, 0.00),
    "PIERCING_THRESHOLD_DAMAGE_VALUES": (1.00, 0.80, 0.65, 0.50),
    "BASE_CHANCE_TO_AVOID_HIT": 90.0,
    "CHANCE_TO_AVOID_HIT_AT_NO_DEF": 60.0,
    "RIVER_CROSSING_PENALTY": -0.30,
    "RIVER_CROSSING_PENALTY_LARGE": -0.60,
    "BASE_FORT_PENALTY": -0.15,
}

DEFAULT_TECH_METADATA = {
    "electronic_mechanical_engineering": {
        "research_cost": 1.0, "start_year": 1936, "prerequisites": [], "leads_to": ["mechanical_computing", "radio"],
        "xor": [], "categories": ["electronics"], "modifiers": {"research_speed_factor": 0.02},
    },
    "mechanical_computing": {
        "research_cost": 1.5, "start_year": 1936, "prerequisites": ["electronic_mechanical_engineering"],
        "leads_to": ["computing_machine"], "xor": [], "categories": ["electronics", "computing_tech"],
        "modifiers": {"research_speed_factor": 0.04},
    },
    "computing_machine": {
        "research_cost": 2.5, "start_year": 1938, "prerequisites": ["mechanical_computing"],
        "leads_to": ["improved_computing_machine"], "xor": [], "categories": ["electronics", "computing_tech"],
        "modifiers": {"research_speed_factor": 0.05},
    },
    "improved_computing_machine": {
        "research_cost": 2.0, "start_year": 1940, "prerequisites": ["computing_machine"],
        "leads_to": ["advanced_computing_machine"], "xor": [], "categories": ["electronics", "computing_tech"],
        "modifiers": {"research_speed_factor": 0.08},
    },
    "basic_machine_tools": {
        "research_cost": 1.5, "start_year": 1936, "prerequisites": [],
        "leads_to": ["improved_machine_tools", "concentrated_industry", "dispersed_industry"],
        "xor": [], "categories": ["industry", "cat_production"],
        "modifiers": {"production_factory_max_efficiency_factor": 0.1},
    },
    "improved_machine_tools": {
        "research_cost": 1.5, "start_year": 1937, "prerequisites": ["basic_machine_tools"],
        "leads_to": ["advanced_machine_tools"], "xor": [], "categories": ["industry", "cat_production"],
        "modifiers": {"production_factory_max_efficiency_factor": 0.1},
    },
    "advanced_machine_tools": {
        "research_cost": 2.0, "start_year": 1939, "prerequisites": ["improved_machine_tools"],
        "leads_to": ["assembly_line_production"], "xor": [], "categories": ["industry", "cat_production"],
        "modifiers": {"production_factory_max_efficiency_factor": 0.1},
    },
    "concentrated_industry": {
        "research_cost": 2.0, "start_year": 1936, "prerequisites": ["basic_machine_tools"],
        "leads_to": ["concentrated_industry2"], "xor": ["dispersed_industry"],
        "categories": ["industry", "cat_production"], "modifiers": {"industrial_capacity_factory": 0.15},
    },
    "dispersed_industry": {
        "research_cost": 2.0, "start_year": 1936, "prerequisites": ["basic_machine_tools"],
        "leads_to": ["dispersed_industry2"], "xor": ["concentrated_industry"],
        "categories": ["industry", "cat_production"], "modifiers": {"industrial_capacity_factory": 0.10, "production_factory_start_efficiency_factor": 0.05},
    },
    "construction1": {
        "research_cost": 2.0, "start_year": 1936, "prerequisites": [], "leads_to": ["construction2"],
        "xor": [], "categories": ["industry", "construction_tech"],
        "modifiers": {"production_speed_buildings_factor": 0.1},
    },
    "construction2": {
        "research_cost": 2.0, "start_year": 1937, "prerequisites": ["construction1"], "leads_to": ["construction3"],
        "xor": [], "categories": ["industry", "construction_tech"],
        "modifiers": {"production_speed_buildings_factor": 0.1},
    },
    "construction3": {
        "research_cost": 2.0, "start_year": 1939, "prerequisites": ["construction2"], "leads_to": ["construction4"],
        "xor": [], "categories": ["industry", "construction_tech"],
        "modifiers": {"production_speed_buildings_factor": 0.1},
    },
    "infantry_weapons1": {
        "research_cost": 1.5, "start_year": 1936, "prerequisites": ["infantry_weapons"],
        "leads_to": ["improved_infantry_weapons"], "xor": [], "categories": ["infantry_weapons"], "modifiers": {},
    },
    "improved_infantry_weapons": {
        "research_cost": 2.0, "start_year": 1938, "prerequisites": ["infantry_weapons1"],
        "leads_to": ["advanced_infantry_weapons"], "xor": [], "categories": ["infantry_weapons"], "modifiers": {},
    },
    "basic_medium_tank_chassis": {
        "research_cost": 2.0, "start_year": 1938, "prerequisites": ["gwtank_chassis"],
        "leads_to": ["improved_medium_tank_chassis"], "xor": [], "categories": ["armor"], "modifiers": {},
    },
    "improved_medium_tank_chassis": {
        "research_cost": 2.0, "start_year": 1940, "prerequisites": ["basic_medium_tank_chassis"],
        "leads_to": ["advanced_medium_tank_chassis"], "xor": [], "categories": ["armor"], "modifiers": {},
    },
}


def normalize_runtime_terrain(raw_name):
    """Map live runtime terrain strings (English or Chinese) to canonical terrain key."""
    if not isinstance(raw_name, str) or not raw_name.strip():
        return "plains"
    low = raw_name.strip().lower()
    if low in _TERRAIN_ALIASES:
        return _TERRAIN_ALIASES[low]
    for k, canonical in _TERRAIN_ALIASES.items():
        if k in low:
            return canonical
    return "plains"


def extract_runtime_surrender_limit_delta(ideas):
    """Extract live `surrender_limit` modifier sum directly from `world_live` installed ideas."""
    total = 0.0
    matched = []
    for idea in (ideas or []):
        if not isinstance(idea, dict):
            continue
        ikey = str(idea.get("key") or idea.get("name") or "").strip()
        eff = idea.get("effects")
        vals = []
        if isinstance(eff, dict):
            for list_key in ("values", "companies"):
                arr = eff.get(list_key)
                if isinstance(arr, list):
                    vals.extend(arr)
        elif isinstance(eff, list):
            vals.extend(eff)
        for v in vals:
            if not isinstance(v, dict):
                continue
            vk = str(v.get("key") or "").strip().lower()
            lk = str(v.get("localization_key") or "").strip().upper()
            if vk == "surrender_limit" or lk == "MODIFIER_SURRENDER_LIMIT":
                num = None
                if v.get("value_decimal") is not None:
                    try:
                        num = float(v["value_decimal"])
                    except (TypeError, ValueError):
                        num = None
                elif v.get("raw") is not None:
                    try:
                        num = float(v["raw"]) / 100000.0
                    except (TypeError, ValueError):
                        num = None
                if num is not None and abs(num) > 1e-9:
                    total += num
                    matched.append({"idea": ikey or "unknown", "delta": round(num, 4)})
    return round(total, 4), matched


@lru_cache(maxsize=4)
def load_hoi4_defines(game_root_str=""):
    """Return pure runtime-first baseline HOI4 constants without scanning disk game files."""
    del game_root_str
    return {
        "source": "runtime_first_1201_baseline",
        "terrain": {k: dict(v) for k, v in DEFAULT_TERRAIN.items()},
        "buildings": {k: dict(v) for k, v in DEFAULT_BUILDINGS.items()},
        "defines": dict(DEFAULT_DEFINES),
    }


def get_hoi4_defines(game_root=None):
    del game_root
    return load_hoi4_defines("")


@lru_cache(maxsize=4)
def load_tech_metadata(game_root_str=""):
    """Return runtime-first baseline tech metadata without scanning disk game files."""
    del game_root_str
    techs = {
        k: {
            **v,
            "prerequisites": list(v["prerequisites"]),
            "leads_to": list(v["leads_to"]),
            "xor": list(v["xor"]),
            "categories": list(v["categories"]),
            "modifiers": dict(v["modifiers"]),
        }
        for k, v in DEFAULT_TECH_METADATA.items()
    }
    return {"source": "runtime_first_1201_baseline", "techs": techs}


def get_tech_metadata(game_root=None):
    del game_root
    return load_tech_metadata("")


def piercing_damage_multiplier(piercing, armor, *, defines=None):
    """Exact HOI4 partial-piercing damage multiplier using PIERCING_THRESHOLDS."""
    armor = max(0.0, float(armor or 0.0))
    piercing = max(0.0, float(piercing or 0.0))
    if armor <= 0.0:
        return 1.0
    defs = defines or DEFAULT_DEFINES
    thresholds = defs.get("PIERCING_THRESHOLDS") or DEFAULT_DEFINES["PIERCING_THRESHOLDS"]
    values = defs.get("PIERCING_THRESHOLD_DAMAGE_VALUES") or DEFAULT_DEFINES["PIERCING_THRESHOLD_DAMAGE_VALUES"]
    ratio = piercing / armor
    for thr, mult in zip(thresholds, values):
        if ratio >= thr:
            return float(mult)
    return float(values[-1]) if values else 0.5


def combat_width_packing(div_width, terrain_name="plains", *, directions=1, defines_bundle=None):
    """Compute exact HOI4 combat-width packing, over-width penalty, and effective utilization."""
    bundle = defines_bundle or load_hoi4_defines("")
    tmap = bundle["terrain"]
    defs = bundle["defines"]
    canon = normalize_runtime_terrain(terrain_name)
    t_info = tmap.get(canon) or tmap["plains"]
    base_w = int(t_info["combat_width"])
    sup_w = int(t_info["combat_support_width"])
    dirs = max(1, int(directions or 1))
    battle_w = base_w + (dirs - 1) * sup_w

    w = float(div_width or 0.0)
    if w <= 0:
        return {
            "terrain": canon,
            "directions": dirs,
            "battle_width": battle_w,
            "divisions_fit": 0,
            "total_width": 0.0,
            "over_width_pct": 0.0,
            "over_width_penalty": 0.0,
            "effective_utilization": 0.0,
        }

    pen_per_pct = abs(float(defs.get("COMBAT_OVER_WIDTH_PENALTY", -1.0)))
    max_pen = abs(float(defs.get("COMBAT_OVER_WIDTH_PENALTY_MAX", -0.33)))
    n_floor = max(1, int(battle_w // w))
    candidates = [n_floor]
    if n_floor * w < battle_w:
        n_over = n_floor + 1
        over_pct = (n_over * w - battle_w) / battle_w
        if over_pct * pen_per_pct <= max_pen + 1e-9:
            candidates.append(n_over)

    best = None
    for n in candidates:
        tot_w = n * w
        over_pct = max(0.0, (tot_w - battle_w) / battle_w)
        pen = min(max_pen, over_pct * pen_per_pct)
        eff_util = (tot_w / battle_w) * (1.0 - pen)
        row = {
            "terrain": canon,
            "directions": dirs,
            "battle_width": battle_w,
            "divisions_fit": n,
            "total_width": round(tot_w, 1),
            "over_width_pct": round(over_pct * 100.0, 2),
            "over_width_penalty": round(-pen, 4),
            "effective_utilization": round(eff_util, 4),
        }
        if best is None or row["effective_utilization"] > best["effective_utilization"]:
            best = row
    return best


def simulate_efficiency_ramp(
    days,
    *,
    start_eff,
    cap_eff,
    gain_factor=1.0,
    base_daily_output_at_100=1.0,
    defines=None,
):
    """Simulate exact HOI4 daily quadratic factory efficiency ramp-up."""
    defs = defines or DEFAULT_DEFINES
    base_gain = float(defs.get("BASE_FACTORY_EFFICIENCY_GAIN", 1.0))
    cap = max(0.05, float(cap_eff or 0.5))
    eff = max(0.01, min(cap, float(start_eff or 0.1)))
    gf = max(0.05, float(gain_factor or 1.0))
    out100 = max(0.0, float(base_daily_output_at_100 or 0.0))
    n_days = max(0, int(days or 0))
    if n_days == 0:
        return {
            "days": 0,
            "start_eff": round(eff, 4),
            "end_eff": round(eff, 4),
            "cap_eff": round(cap, 4),
            "avg_eff": round(eff, 4),
            "cumulative_output": 0.0,
            "days_to_90pct_cap": 0 if eff >= 0.9 * cap else None,
        }
    total_out = 0.0
    sum_eff = 0.0
    d90 = 0 if eff >= 0.9 * cap else None
    for d in range(1, n_days + 1):
        total_out += out100 * eff
        sum_eff += eff
        if eff < cap:
            delta = 0.001 * (cap * cap / max(0.01, eff)) * gf * base_gain
            eff = min(cap, eff + delta)
        if d90 is None and eff >= 0.9 * cap:
            d90 = d
    return {
        "days": n_days,
        "start_eff": round(max(0.01, min(cap, float(start_eff or 0.1))), 4),
        "end_eff": round(eff, 4),
        "cap_eff": round(cap, 4),
        "avg_eff": round(sum_eff / n_days, 4),
        "cumulative_output": round(total_out, 3),
        "days_to_90pct_cap": d90,
    }


def efficiency_days_to_output(
    target_output,
    *,
    start_eff,
    cap_eff,
    gain_factor=1.0,
    base_daily_output_at_100=1.0,
    defines=None,
    max_days=3650,
):
    """Exact days to produce `target_output` under HOI4 quadratic efficiency growth."""
    target = float(target_output or 0.0)
    if target <= 0.0:
        return 0
    out100 = float(base_daily_output_at_100 or 0.0)
    if out100 <= 1e-9:
        return None
    defs = defines or DEFAULT_DEFINES
    base_gain = float(defs.get("BASE_FACTORY_EFFICIENCY_GAIN", 1.0))
    cap = max(0.05, float(cap_eff or 0.5))
    eff = max(0.01, min(cap, float(start_eff or 0.1)))
    gf = max(0.05, float(gain_factor or 1.0))
    acc = 0.0
    for d in range(1, int(max_days) + 1):
        acc += out100 * eff
        if acc >= target - 1e-9:
            return d
        if eff < cap:
            eff = min(cap, eff + 0.001 * (cap * cap / max(0.01, eff)) * gf * base_gain)
    return None


def simulate_research_days(
    *,
    base_research_cost,
    start_year,
    current_date,
    speed_bonus=0.0,
    ahead_reduction_years=0.0,
    banked_days=0.0,
    progress_fraction=0.0,
    defines=None,
    max_days=2000,
):
    """Exact day-by-day integration of HOI4 tech research time with daily-decaying ahead penalty."""
    defs = defines or DEFAULT_DEFINES
    base_tech_cost = float(defs.get("BASE_TECH_COST", 110.0))
    ahead_factor = float(defs.get("BASE_YEAR_AHEAD_PENALTY_FACTOR", 2.0))
    max_saved = float(defs.get("BASE_RESEARCH_POINTS_SAVED", 30.0))

    total_work = max(1.0, base_tech_cost * max(0.1, float(base_research_cost or 1.0)))
    prog = max(0.0, min(1.0, float(progress_fraction or 0.0)))
    remaining = total_work * (1.0 - prog)
    if remaining <= 1e-9:
        return {
            "days": 0,
            "completion_date": current_date.isoformat(),
            "base_days_no_ahead": round(total_work / max(0.1, 1.0 + float(speed_bonus or 0.0)), 1),
            "initial_years_ahead": 0.0,
            "initial_ahead_penalty_mult": 1.0,
            "slot_days_lost_to_ahead": 0.0,
        }

    eff_speed = max(0.1, 1.0 + float(speed_bonus or 0.0))
    target_jan1 = date(max(1900, int(start_year or 1936)), 1, 1)
    red_years = max(0.0, float(ahead_reduction_years or 0.0))

    def _mult_on(dt):
        days_ahead = (target_jan1 - dt).days
        yrs_ahead = max(0.0, (days_ahead / 365.0) - red_years)
        return yrs_ahead, 1.0 + ahead_factor * yrs_ahead

    init_yrs, init_mult = _mult_on(current_date)
    saved = max(0.0, min(max_saved, float(banked_days or 0.0)))
    if saved > 0.0:
        remaining -= saved * (eff_speed / init_mult)
        if remaining <= 1e-9:
            return {
                "days": 1,
                "completion_date": (current_date + timedelta(days=1)).isoformat(),
                "base_days_no_ahead": round(total_work / eff_speed, 1),
                "initial_years_ahead": round(init_yrs, 3),
                "initial_ahead_penalty_mult": round(init_mult, 3),
                "slot_days_lost_to_ahead": 0.0,
            }

    cur = current_date
    days_taken = None
    for d in range(1, int(max_days) + 1):
        _, mult = _mult_on(cur)
        remaining -= eff_speed / mult
        cur = cur + timedelta(days=1)
        if remaining <= 1e-9:
            days_taken = d
            break
    if days_taken is None:
        days_taken = int(max_days)
    base_no_ahead = max(0.0, (total_work * (1.0 - prog)) / eff_speed - saved)
    return {
        "days": int(days_taken),
        "completion_date": (current_date + timedelta(days=days_taken)).isoformat(),
        "base_days_no_ahead": round(base_no_ahead, 1),
        "initial_years_ahead": round(init_yrs, 3),
        "initial_ahead_penalty_mult": round(init_mult, 3),
        "slot_days_lost_to_ahead": round(max(0.0, float(days_taken) - base_no_ahead), 1),
    }


def max_mil_factories_per_line(state=None, *, line=None, defines=None) -> int:
    """Resolve max military factories for a production line from live engine defines (vanilla/MOD safe)."""
    if isinstance(line, dict):
        lm = line.get("max_factories")
        if isinstance(lm, int) and not isinstance(lm, bool) and 1 <= lm <= 100000:
            return lm
    if isinstance(state, dict):
        prod = state.get("production")
        if isinstance(prod, dict):
            pm = prod.get("max_mil_factories_per_line")
            if isinstance(pm, int) and not isinstance(pm, bool) and 1 <= pm <= 100000:
                return pm
    if isinstance(defines, dict):
        dm = defines.get("MAX_MIL_FACTORIES_PER_LINE")
        if isinstance(dm, (int, float)) and not isinstance(dm, bool) and 1 <= int(dm) <= 100000:
            return int(dm)
    return int(DEFAULT_DEFINES["MAX_MIL_FACTORIES_PER_LINE"])


def max_naval_factories_per_line(state=None, *, line=None, defines=None) -> int:
    """Resolve max dockyards for a naval production line from live engine defines (vanilla/MOD safe)."""
    if isinstance(line, dict):
        for key in ("max_dockyards", "max_factories"):
            lm = line.get(key)
            if isinstance(lm, int) and not isinstance(lm, bool) and 1 <= lm <= 100000:
                return lm
    if isinstance(defines, dict):
        dm = defines.get("CONVOY_MAX_NAV_FACTORIES_PER_LINE") or defines.get("DEFAULT_MAX_NAV_FACTORIES_PER_LINE")
        if isinstance(dm, (int, float)) and not isinstance(dm, bool) and 1 <= int(dm) <= 100000:
            return int(dm)
    return int(DEFAULT_DEFINES["CONVOY_MAX_NAV_FACTORIES_PER_LINE"])

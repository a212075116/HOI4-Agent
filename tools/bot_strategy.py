"""Paradox HOI4 AI heuristic synthesizer for structured LLM gameplay guidance.

Distills Paradox native AI strategy plans, defines (NAI), production ratios,
tech focuses, division training/deployment thresholds, battleplan readiness,
and peace conference preferences into a compact advice block attached to the
state digest. Reads native game files when available and falls back cleanly to
builtin baseline heuristics when run offline in test sandboxes.
"""

from functools import lru_cache
from pathlib import Path
import re

import campaign_guards as cg
import hoi4_defines

SCALE = 100000

DEFAULT_NAI = {
    "ORG_UNIT_STRONG": 0.75,
    "STR_UNIT_STRONG": 0.70,
    "ORG_UNIT_WEAK": 0.25,
    "STR_UNIT_WEAK": 0.30,
    "PLAN_AVG_PREPARATION_TO_EXECUTE": 0.50,
    "PLAN_FACTION_WEAK_TO_ABORT": 0.65,
    "DEPLOY_MIN_TRAINING_PEACE_FACTOR": 0.98,
    "DEPLOY_MIN_EQUIPMENT_PEACE_FACTOR": 0.98,
    "DEPLOY_MIN_TRAINING_WAR_FACTOR": 0.95,
    "DEPLOY_MIN_EQUIPMENT_WAR_FACTOR": 0.95,
    "START_TRAINING_EQUIPMENT_LEVEL": 0.40,
    "STOP_TRAINING_EQUIPMENT_LEVEL": 0.25,
    "STOP_TRAINING_ACTIVE_COMBAT_RATIO": 0.10,
    "PRODUCTION_EQUIPMENT_SURPLUS_FACTOR": 0.80,
    "MAX_AHEAD_RESEARCH_PENALTY": 3,
}

DEFAULT_FOCUS_PRIORITIES = {
    "GER": [
        "GER_the_triumphant_will",
        "GER_the_four_year_plan",
        "GER_remilitarize_the_rhineland",
        "GER_construct_the_reichsautobahn",
        "GER_autarky_efforts",
        "GER_institute_price_controls",
        "GER_fuhrerprinzip",
        "GER_accelerate_the_rearmament_program",
        "GER_kdf_wagen_factories",
        "GER_develop_modern_maneuver_warfare",
        "GER_anschluss",
        "GER_demand_sudetenland",
        "GER_fate_of_czechoslovakia",
        "GER_danzig_or_war",
    ],
}

DEFAULT_MIN_FACTORIES = {
    "GER": {
        "infantry_equipment": 6,
        "artillery_equipment": 4,
        "anti_air_equipment": 1,
        "motorized_equipment": 1,
        "support_equipment": 2,
    },
    "DEFAULT": {
        "infantry_equipment": 4,
        "artillery_equipment": 2,
        "support_equipment": 1,
    },
}

DEFAULT_TECH_WEIGHTS = {
    "industry": 130.0,
    "electronics": 115.0,
    "computing_tech": 115.0,
    "construction_tech": 125.0,
    "infantry_weapons": 92.0,
    "artillery": 84.0,
    "support_tech": 78.0,
    "armor": 65.0,
    "air": 50.0,
    "land_doctrine": 50.0,
}

_TECH_TIER_RULES = (
    # Tier 1: Core industrial production, construction, resource extraction, research-speed computing/electronics.
    (130.0, "industry", ("machine_tools", "concentrated_industry", "dispersed_industry", "construction")),
    (118.0, "electronics", ("electronic_mechanical", "computing_machine", "mechanical_computing", "computing")),
    (110.0, "electronics", ("radio", "radar_tech", "decryption", "encryption")),
    (98.0, "industry", ("excavation", "synth_", "fuel_refining", "fuel_silos", "rubber_processing", "oil_processing")),
    # Tier 2: Infantry equipment, artillery, anti-air/anti-tank, support companies.
    (92.0, "infantry_weapons", ("infantry_weapons", "support_weapons", "infantry_at", "motorised_infantry", "motorized_rocket", "mechanized", "tech_trucks")),
    (84.0, "artillery", ("artillery", "gw_artillery", "interwar_artillery", "antiair", "antitank")),
    (78.0, "support_tech", ("tech_support", "engineer", "recon", "logistics_company", "maintenance_company", "signal_company", "field_hospital", "military_police")),
    # Tier 3: Viable armor (suppress heavy / super-heavy / amphibious armor so industry/infantry come first).
    (10.0, "armor", ("heavy_tank", "heavy_armor", "super_heavy", "amphibious_tank", "basic_heavy_td", "basic_heavy_art", "basic_heavy_spaa")),
    (65.0, "armor", ("medium_tank", "light_tank", "gwtank", "tank", "armor", "panzer")),
    # Tier 4: Air power (fighters & CAS preferred over heavy/strategic/naval air).
    (54.0, "air", ("fighter", "small_airframe", "cas", "aircraft_construction")),
    (38.0, "air", ("tactical_bomber", "tac_bomber", "medium_airframe", "engines_")),
    (20.0, "air", ("heavy_fighter", "strategic_bomber", "large_airframe")),
    # Tier 5: Naval & exotic late-game techs are explicitly deprioritized during standard land/industrial campaigns.
    (-60.0, "naval", (
        "ship_hull", "ship_", "submarine", "destroyer", "cruiser", "battleship", "carrier", "convoy",
        "sonar", "depth_charge", "torpedo", "naval_", "mtg_", "smoke_generator", "damage_control",
        "fire_control_methods", "light_shell", "heavy_shell", "secondary_battery", "basic_battery",
        "basic_light_battery", "basic_medium_battery", "basic_heavy_battery", "magnetic_detonator",
        "snorkel", "landing_craft", "transport_plane", "floating_harbor", "cv_", "marines",
    )),
    (-20.0, "exotic", ("experimental_rockets", "atomic_research", "nuclear", "rocketry")),
)

_BRACED_RE = re.compile(r"ai_national_focuses\s*=\s*\{([^}]*)\}", re.DOTALL)


def find_game_root(explicit_root=None):
    """Locate the HOI4 installation root containing common/, or return None."""
    if explicit_root is not None:
        cand = Path(explicit_root)
        return cand if (cand / "common" / "defines" / "00_defines.lua").is_file() else None
    here = Path(__file__).resolve()
    for cand in (here.parents[2], here.parents[1]):
        if (cand / "common" / "defines" / "00_defines.lua").is_file():
            return cand
    return None


def _strip_comments(text, marker="#"):
    lines = []
    for raw in text.splitlines():
        idx = raw.find(marker)
        lines.append(raw if idx < 0 else raw[:idx])
    return "\n".join(lines)


@lru_cache(maxsize=8)
def load_nai_defines(game_root_str):
    """Parse key NAI thresholds from 00_defines.lua with fallback defaults."""
    out = dict(DEFAULT_NAI)
    if not game_root_str:
        return out
    defines_path = Path(game_root_str) / "common" / "defines" / "00_defines.lua"
    if not defines_path.is_file():
        return out
    text = defines_path.read_text(encoding="utf-8", errors="replace")
    nai_pos = text.find("NAI = {")
    if nai_pos < 0:
        return out
    snippet = text[nai_pos : nai_pos + 60000]
    for key in list(out.keys()):
        m = re.search(rf"\b{re.escape(key)}\s*=\s*([-+]?\d+(?:\.\d+)?)", snippet)
        if m:
            val = float(m.group(1))
            out[key] = int(val) if isinstance(out[key], int) and val.is_integer() else val
    return out


@lru_cache(maxsize=32)
def load_historical_focus_order(tag, game_root_str):
    """Read ordered historical focus IDs from Paradox ai_strategy_plans."""
    if not tag:
        return []
    tag_upper = str(tag).upper()
    if game_root_str:
        plan_dir = Path(game_root_str) / "common" / "ai_strategy_plans"
        if plan_dir.is_dir():
            for name in (
                f"{tag_upper}_historical_strategy_plan.txt",
                f"{tag_upper}_historical.txt",
            ):
                plan_path = plan_dir / name
                if plan_path.is_file():
                    clean = _strip_comments(plan_path.read_text(encoding="utf-8", errors="replace"))
                    m = _BRACED_RE.search(clean)
                    if m:
                        tokens = [tok.strip() for tok in m.group(1).split() if tok.strip()]
                        if tokens:
                            return tokens
    return list(DEFAULT_FOCUS_PRIORITIES.get(tag_upper, []))


@lru_cache(maxsize=32)
def load_min_factories(tag, game_root_str):
    """Read minimum archetype factory targets from Paradox ai_strategy/<TAG>.txt."""
    tag_upper = str(tag or "DEFAULT").upper()
    targets = dict(DEFAULT_MIN_FACTORIES.get(tag_upper, DEFAULT_MIN_FACTORIES["DEFAULT"]))
    if not game_root_str or not tag:
        return targets
    strat_path = Path(game_root_str) / "common" / "ai_strategy" / f"{tag_upper}.txt"
    if not strat_path.is_file():
        return targets
    clean = _strip_comments(strat_path.read_text(encoding="utf-8", errors="replace"))
    pat = re.compile(
        r"type\s*=\s*equipment_production_min_factories_archetype\s+"
        r"id\s*=\s*(\w+)\s+value\s*=\s*(\d+)",
        re.DOTALL,
    )
    for m in pat.finditer(clean):
        targets[m.group(1)] = max(targets.get(m.group(1), 0), int(m.group(2)))
    return targets


@lru_cache(maxsize=32)
def load_ai_research_keywords(tag, game_root_str):
    """Extract positive tech weight keywords from Paradox ai_focuses/<TAG>.txt."""
    weights = dict(DEFAULT_TECH_WEIGHTS)
    if not game_root_str or not tag:
        return weights
    focus_path = Path(game_root_str) / "common" / "ai_focuses" / f"{str(tag).upper()}.txt"
    if not focus_path.is_file():
        return weights
    clean = _strip_comments(focus_path.read_text(encoding="utf-8", errors="replace"))
    for m in re.finditer(r"\b([a-z_]+)\s*=\s*(\d+(?:\.\d+)?)", clean):
        key, val = m.group(1), float(m.group(2))
        if val > weights.get(key, 0.0):
            weights[key] = val
    return weights


def _detect_tag_and_year(state):
    state = state if isinstance(state, dict) else {}
    snap = state.get("snapshot") if isinstance(state.get("snapshot"), dict) else {}
    snap_state = snap.get("state") if isinstance(snap.get("state"), dict) else {}
    player = snap_state.get("player_country") if isinstance(snap_state.get("player_country"), dict) else {}

    def _valid_tag(val):
        if isinstance(val, str):
            s = val.strip()
            if s:
                return s.upper()
        return None

    tag = _valid_tag(player.get("tag"))
    if not tag:
        for sec_key in ("research", "focus", "politics", "military"):
            sec = state.get(sec_key)
            if isinstance(sec, dict):
                country = sec.get("country")
                if isinstance(country, dict):
                    tag = _valid_tag(country.get("tag"))
                    if tag:
                        break
    if not tag:
        pc_id = player.get("id")
        if pc_id is not None:
            wl = state.get("world_live")
            if isinstance(wl, dict):
                for c in (wl.get("countries") or []):
                    if not isinstance(c, dict):
                        continue
                    cid = c.get("id") if "id" in c else c.get("country_id")
                    if cid == pc_id or (c.get("country_id") is not None and c.get("country_id") == pc_id):
                        tag = _valid_tag(c.get("tag"))
                        if tag:
                            break
    if not tag:
        tag = "GENERIC"
    date = snap_state.get("date") if isinstance(snap_state.get("date"), dict) else {}
    return tag, int(date.get("year") or 1936), int(date.get("month") or 1)


def _determine_phase(state):
    pol = state.get("politics") or {}
    peace = pol.get("peace") or {}
    if peace.get("pending"):
        return "peace_conference"
    mil = state.get("military") or {}
    if (mil.get("war_context") or {}).get("at_war"):
        return "active_war"
    war_just = ((pol.get("diplomacy") or {}).get("war_justification") or {}).get("progress_observation") or {}
    if war_just.get("active") or war_just.get("finished_instances"):
        return "prewar_mobilization"
    return "peace_buildup"


def _focus_advice(state, focus_order):
    focus = state.get("focus") or {}
    if not focus or focus.get("current"):
        return None
    rank_map = {name: i for i, name in enumerate(focus_order)}
    cur_plan = ((state.get("strategic_plan") or {}).get("current_plan") or {})
    roadmap = cur_plan.get("focus_roadmap_keys") or cur_plan.get("focus_roadmap") or []
    road_rank = {name: i for i, name in enumerate(roadmap)}
    selectable = [c for c in (focus.get("candidates") or []) if c.get("selectable_now")]
    if not selectable:
        return None
    ranked = sorted(
        selectable,
        key=lambda c: (road_rank.get(c.get("name"), 9999), rank_map.get(c.get("name"), 9999), c.get("name") or ""),
    )
    return [
        {
            "focus": c.get("focus"),
            "name": c.get("name"),
            "source": "hoi4_plan" if c.get("name") in road_rank else "paradox_historical",
            "plan_rank": road_rank.get(c.get("name"), rank_map.get(c.get("name"))),
        }
        for c in ranked[:3]
    ]


def score_research_tech(name, weights=None):
    """Score a research candidate name according to Industry > Infantry > Armor > Air >> Navy priority."""
    lname = str(name or "").lower()
    if "fortification" in lname:
        return 12.0
    wmap = weights or {}
    for base_score, wkey, patterns in _TECH_TIER_RULES:
        if any(pat in lname for pat in patterns):
            if base_score < 0:
                return base_score
            # Allow ai_focuses keyword weights only as a bounded within-tier tiebreaker.
            bonus = min(max(float(wmap.get(wkey, 0.0)), 0.0), 40.0) * 0.1
            return base_score + bonus
    return 0.0


def _score_tech_name(name, weights):
    return score_research_tech(name, weights)


def _research_advice(state, weights, nai):
    from research_observation import active_research_blocked_ids, is_research_candidate_eligible

    res = state.get("research") or {}
    slots = res.get("slots") or []
    idle_slots = [s.get("slot") for s in slots if (s.get("technology_id") or 0) == 0]
    if not idle_slots:
        return None
    raw_cands = res.get("candidates") or []
    _, active_blocked, xor_map = active_research_blocked_ids(res)
    cands = [c for c in raw_cands if is_research_candidate_eligible(c, active_blocked, require_native_flag=True)]
    if not cands:
        return None
    max_ahead_days = int(nai.get("MAX_AHEAD_RESEARCH_PENALTY", 3)) * 365
    scored = []
    for c in cands:
        info = c.get("decision_info") or {}
        ahead = int(info.get("calendar_days_ahead") or 0)
        if ahead > max_ahead_days:
            continue
        base = score_research_tech(c.get("name"), weights)
        penalty = max(0, ahead) * 0.12
        prio = base - penalty + (20.0 if ahead <= 0 else 0.0)
        scored.append((prio, base, ahead, c.get("id"), c.get("name")))
    has_non_naval = any(row[1] >= 0.0 for row in scored)
    if has_non_naval:
        scored = [row for row in scored if row[1] >= 0.0]
    scored.sort(key=lambda row: (-row[0], row[2], row[3]))
    recommended = []
    chosen_blocked = set(active_blocked)
    for _, _, ahead, cid, cname in scored:
        if type(cid) is int and cid in chosen_blocked:
            continue
        recommended.append({"id": cid, "name": cname, "days_ahead": ahead})
        if type(cid) is int:
            chosen_blocked.add(cid)
            chosen_blocked.update(xor_map.get(cid, ()))
        if len(recommended) >= 4:
            break
    return {
        "idle_slots": idle_slots,
        "recommended": recommended,
        "priority_order": "industry > infantry/artillery/support > medium_armor > air_fighters_cas (avoid_naval)",
    }


def _special_projects_advice(state):
    res = state.get("research") if isinstance(state.get("research"), dict) else {}
    sp = res.get("special_projects") if isinstance(res.get("special_projects"), dict) else {}
    if sp.get("available") is not True:
        return None
    facs = [f for f in (sp.get("facilities") or []) if isinstance(f, dict)]
    scis = [s for s in (sp.get("scientists") or []) if isinstance(s, dict)]
    idle_facs = [
        f for f in facs
        if not f.get("has_active_project") and int(f.get("assigned_scientist_id") or 0) == 0
    ]
    idle_scis = [
        s for s in scis
        if s.get("available") is True and not s.get("assigned")
    ]
    if not idle_facs or not idle_scis:
        return None

    def sci_levels(sci):
        out = {}
        for row in sci.get("specializations") or []:
            if isinstance(row, dict) and row.get("key"):
                out[row["key"]] = max(out.get(row["key"], 0), int(row.get("level") or 0))
        return out

    used_sci_ids = set()
    recs = []
    # Pair highest specialization match first (matching NProject::AI scoring), then best fallback.
    while True:
        best = None
        for f in idle_facs:
            fid = f.get("id")
            if any(r["facility_id"] == fid for r in recs):
                continue
            f_specs = [k for k in (f.get("specializations") or []) if isinstance(k, str)]
            for s in idle_scis:
                sid = s.get("id")
                if sid in used_sci_ids:
                    continue
                levels = sci_levels(s)
                matched = sum(levels.get(k, 0) for k in f_specs)
                any_max = max(levels.values()) if levels else 0
                cand_key = (-matched, -any_max, int(fid or 0), int(sid or 0))
                if best is None or cand_key < best[0]:
                    best = (cand_key, matched, f, s)
        if best is None:
            break
        _, matched, f, s = best
        used_sci_ids.add(s.get("id"))
        recs.append({
            "facility_id": f.get("id"),
            "building": f.get("building"),
            "state_id": f.get("state_id"),
            "specializations": f.get("specializations") or [],
            "scientist_id": s.get("id"),
            "scientist_key": s.get("key"),
            "scientist_name": s.get("name"),
            "matched_level": matched,
        })
    if not recs:
        return None
    top = recs[0]
    label = top.get("scientist_name") or top.get("scientist_key") or f"scientist#{top['scientist_id']}"
    return {
        "unassigned_facilities": [f.get("id") for f in idle_facs],
        "available_scientists": [s.get("id") for s in idle_scis],
        "recommended_assignments": recs,
        "next_step": (
            f"Assign idle scientist {label} (id={top['scientist_id']}) to {top.get('building')} "
            f"(facility id={top['facility_id']}) via research.assign_scientist({top['facility_id']}, {top['scientist_id']})."
        ),
    }


_ARCHETYPE_PREFIXES = {
    "light_tank_chassis": ("light_tank_chassis", "light_tank_equipment", "gw_tank_equipment"),
    "medium_tank_chassis": ("medium_tank_chassis", "medium_tank_equipment", "heavy_tank_equipment"),
    "heavy_tank_chassis": ("heavy_tank_chassis", "heavy_tank_equipment"),
    "modern_tank_chassis": ("modern_tank_chassis", "modern_tank_equipment"),
    "medium_tank_destroyer_chassis": ("medium_tank_destroyer_chassis", "medium_tank_destroyer_equipment"),
}

_LAW_TIERS = {
    "economy": (
        "undisturbed_isolation",
        "isolation",
        "civilian_economy",
        "low_economic_mobilisation",
        "partial_economic_mobilisation",
        "war_economy",
        "tot_economic_mobilisation",
    ),
    "mobilization_laws": (
        "disarmed_nation",
        "volunteer_only",
        "limited_conscription",
        "extensive_conscription",
        "service_by_requirement",
        "all_adults_serve",
        "scraping_the_barrel",
    ),
}

_EARLY_WAR_TARGET_ORDER = (
    "LUX", "AUS", "DEN", "HOL", "BEL", "CZE", "SWI", "POL", "LIT", "LAT", "EST",
    "YUG", "HUN", "ROM", "BUL", "GRE", "NOR", "SWE",
)


_LINE_ARCHETYPE_RULES = (
    ("infantry_equipment", ("infantry_equipment",)),
    ("support_equipment", ("support_equipment",)),
    ("artillery_equipment", ("artillery_equipment",)),
    ("anti_air_equipment", ("anti_air_equipment",)),
    ("anti_tank_equipment", ("anti_tank_equipment",)),
    ("motorized_equipment", ("motorized_equipment", "mechanized_equipment")),
    ("light_tank_chassis", ("light_tank_chassis", "light_tank_equipment", "gw_tank_equipment")),
    ("medium_tank_chassis", ("medium_tank_chassis", "medium_tank_equipment")),
    ("heavy_tank_chassis", ("heavy_tank_chassis", "heavy_tank_equipment")),
    ("fighter_equipment", ("fighter_equipment", "small_plane_airframe")),
    ("CAS_equipment", ("cas_equipment", "small_plane_cas_airframe")),
    ("tac_bomber_equipment", ("tac_bomber_equipment", "medium_plane_airframe")),
    ("strat_bomber_equipment", ("strat_bomber_equipment", "large_plane_airframe")),
    ("nav_bomber_equipment", ("nav_bomber_equipment",)),
    ("transport_plane_equipment", ("transport_plane_equipment",)),
)

_CORE_AIR_SUPPORT_ARCHETYPES = frozenset({"fighter_equipment", "CAS_equipment"})


def _normalize_line_archetype(eq_name):
    low = str(eq_name or "").lower()
    for arch, prefixes in _LINE_ARCHETYPE_RULES:
        if any(low.startswith(p.lower()) for p in prefixes):
            return arch
    return low


def _collect_template_equipment_demand(state, planned_archetypes=None):
    """Gather template-required land archetypes and aggregate division equipment shortfalls."""
    mil = state.get("military") or {}
    training = mil.get("training") or {}
    templates = [t for t in (training.get("templates") or []) if isinstance(t, dict)]
    units = [u for u in (mil.get("units") or []) if isinstance(u, dict)]
    used_archetypes = set(planned_archetypes or ())
    shortfalls = {}
    has_template_data = bool(planned_archetypes)
    for tmpl in templates:
        for req in (tmpl.get("equipment_requirements") or []):
            if not isinstance(req, dict):
                continue
            eq = str(req.get("equipment") or "")
            if not eq:
                continue
            has_template_data = True
            used_archetypes.add(eq)
    for u in units:
        log_eq = ((u.get("logistics") or {}).get("equipment") or {})
        for req in (log_eq.get("full_template_requirements") or []):
            if not isinstance(req, dict):
                continue
            eq = str(req.get("equipment") or "")
            if not eq:
                continue
            has_template_data = True
            used_archetypes.add(eq)
            try:
                sf = int(req.get("shortfall_raw") or 0)
            except (TypeError, ValueError):
                sf = 0
            if sf > 0:
                shortfalls[eq] = shortfalls.get(eq, 0) + sf
    return has_template_data, used_archetypes, {k: round(v / SCALE, 1) for k, v in shortfalls.items()}


def _best_construction_states(con, building_kind, *, limit=3):
    locs = con.get("locations") or []
    flag_key = "can_queue_civilian" if building_kind == "civilian_factory" else "can_queue_military"
    scored = []
    for loc in locs:
        if not isinstance(loc, dict) or not loc.get(flag_key):
            continue
        di = loc.get("decision_info") or {}
        shared = di.get("shared_slots") or {}
        free_slots = int(shared.get("free") or 0)
        if free_slots <= 0:
            continue
        infra = 0
        for b in (di.get("buildings") or []):
            if b.get("name") == "infrastructure":
                infra = int(b.get("level") or 0)
        scored.append((-infra, -free_slots, int(loc.get("id") or 0), di.get("state_name")))
    scored.sort()
    return [
        {"state_id": row[2], "name": row[3], "infra": -row[0], "free_slots": -row[1]}
        for row in scored[:limit]
    ]


def _economy_advice(state, phase, year, min_factories):
    con = state.get("construction") or {}
    prd = state.get("production") or {}
    free_civ = int(con.get("available_civilian_factories") or 0)
    free_mil = int(prd.get("available_military_factories") or 0)
    out = {}
    is_civ_buildup = (phase != "active_war" and year < 1938)
    build_target = "civilian_factory" if is_civ_buildup else "military_factory"
    out["buildup_stage"] = "civilian_buildup" if is_civ_buildup else "military_expansion"
    out["avoid_dockyards"] = True
    if free_civ > 0:
        out["queue_building"] = build_target
        out["free_civ"] = free_civ
        best_states = _best_construction_states(con, build_target)
        if best_states:
            out["recommended_states"] = best_states

    lines = prd.get("lines") or []
    choices = prd.get("equipment_choices") or []
    supported_choice_names = [
        str(c.get("name") or "") for c in choices if c.get("military_line_supported")
    ]
    evo = _template_evolution_plan(state)
    planned_archetypes = set(evo.get("planned_archetypes") or ()) if isinstance(evo, dict) else set()
    has_template_data, used_archetypes, shortfalls = _collect_template_equipment_demand(
        state, planned_archetypes=planned_archetypes
    )
    if shortfalls:
        out["division_shortfalls"] = shortfalls

    unused_lines = []
    if has_template_data:
        for ln in lines:
            eq_name = str(ln.get("equipment") or "")
            arch = _normalize_line_archetype(eq_name)
            req_fac = int(ln.get("requested_factories") or 0)
            if req_fac <= 0:
                continue
            if arch in used_archetypes or arch in _CORE_AIR_SUPPORT_ARCHETYPES:
                continue
            if arch == "heavy_tank_chassis" and "medium_tank_chassis" not in used_archetypes:
                reason = "heavy_tank unused by any current/target template"
            elif arch == "transport_plane_equipment":
                reason = "transport_plane diverts factories from core template & fighter production"
            else:
                reason = f"{arch} not required by any deployed or training division template"
            unused_lines.append({
                "line": ln.get("line"),
                "equipment": eq_name,
                "req": req_fac,
                "recommended_assign": 0,
                "reason": reason,
            })
    if unused_lines:
        out["unused_or_excess_lines"] = unused_lines[:5]

    gaps = []
    for arch, target in min_factories.items():
        if has_template_data and arch not in used_archetypes and arch not in _CORE_AIR_SUPPORT_ARCHETYPES:
            continue
        prefixes = _ARCHETYPE_PREFIXES.get(arch, (arch.replace("_equipment", ""), arch))
        matched_lines = [
            ln for ln in lines if any(str(ln.get("equipment") or "").startswith(p) for p in prefixes)
        ]
        cur = sum(int(ln.get("requested_factories") or ln.get("active_factories") or 0) for ln in matched_lines)
        if cur >= target:
            continue
        if not matched_lines and supported_choice_names:
            if not any(any(name.startswith(p) for p in prefixes) for name in supported_choice_names):
                continue
        row = {"archetype": arch, "current_fac": cur, "target_fac": target}
        if matched_lines and free_mil > 0:
            primary = matched_lines[0]
            line_cur = int(primary.get("requested_factories") or primary.get("active_factories") or 0)
            line_cap = hoi4_defines.max_mil_factories_per_line(state, line=primary)
            assignable = min(line_cap - line_cur, target - cur, free_mil)
            if assignable > 0:
                row["line"] = primary.get("line")
                row["assign_total"] = line_cur + assignable
        gaps.append(row)
    gaps.sort(key=lambda g: (-(g["target_fac"] - g["current_fac"]), g["archetype"]))
    if prd.get("mios_available") is True:
        mio_recs = _recommend_mios(lines, prd.get("mios") or [])
        if mio_recs:
            out["mio_assignments"] = mio_recs[:4]
    if gaps or free_mil > 0 or unused_lines:
        out["free_mil"] = free_mil
        out["assign_semantics"] = "secondary=NEW_TOTAL_FACTORIES (overwrites line req; never pass increment)"
        if gaps:
            out["production_gaps"] = gaps[:5]
    return out or None


def _recommend_mios(lines, mios):
    """Match unassigned production lines that permit an MIO to compatible unlocked MIOs with capacity."""
    usable = [
        m for m in mios
        if isinstance(m, dict) and m.get("unlocked") is True and m.get("has_capacity") is True
    ]
    if not usable:
        return []
    recs = []
    for ln in lines:
        if not isinstance(ln, dict) or not ln.get("mio_change_allowed"):
            continue
        cur_mio = str(ln.get("mio_id") or "")
        if cur_mio and cur_mio != "0000000000000000":
            continue
        eq = str(ln.get("equipment") or "").lower()
        if not eq or any(k in eq for k in ("convoy", "submarine", "destroyer", "cruiser", "battleship", "carrier", "ship")):
            continue
        scored = []
        for m in usable:
            mk = str(m.get("key") or "").lower()
            score = 0
            if "infantry_equipment" in eq:
                if "infantry" in mk:
                    score = 50
            elif "artillery" in eq or "anti_air" in eq or "anti_tank" in eq:
                if "artillery" in mk or "ordnance" in mk or "materiel" in mk:
                    score = 50
            elif "support" in eq or "motorized" in eq or "mechanized" in eq or "truck" in eq:
                if any(k in mk for k in ("motorized", "truck", "support", "infantry", "materiel")):
                    score = 45
            elif "tank" in eq or "armor" in eq:
                if any(k in mk for k in ("tank", "armor", "panzer", "mobile_tank", "medium_tank")):
                    score = 55
            elif "small_plane_cas" in eq or "cas" in eq:
                if any(k in mk for k in ("cas", "dive", "ground_support", "tactical", "aircraft")):
                    score = 50
            elif "small_plane" in eq or "fighter" in eq:
                if any(k in mk for k in ("fighter", "interceptor", "light_aircraft", "aircraft")):
                    score = 50
            elif "plane" in eq or "bomber" in eq:
                if any(k in mk for k in ("aircraft", "bomber", "medium_aircraft", "heavy_aircraft")):
                    score = 40
            if score > 0 and not any(bad in mk for bad in ("ship", "naval", "escort", "raiding", "task_force", "refurbishment")):
                scored.append((-score, int(m.get("id") or 0), m))
        if scored:
            scored.sort(key=lambda r: (r[0], r[1]))
            best = scored[0][2]
            recs.append({
                "line": ln.get("line"),
                "equipment": ln.get("equipment"),
                "mio_id": best.get("id"),
                "mio_key": best.get("key"),
                "operation": "production.set_mio",
            })
    return recs


def extract_war_opponents(dip):
    """Return active war opponent dicts from a politics.diplomacy mapping."""
    if not isinstance(dip, dict):
        return []
    direct = dip.get("war_opponents")
    if isinstance(direct, list) and direct:
        return [o for o in direct if isinstance(o, dict)]
    return [
        {"country_id": t.get("country_id"), "tag": t.get("tag")}
        for t in (dip.get("targets") or [])
        if isinstance(t, dict) and t.get("at_war") is True
    ]


def _war_front_edges(opt, opponent_ids):
    enemy_edges = 0
    neutral_count = 0
    for ctrl in (opt.get("land_adjacent_controllers") or []):
        if not isinstance(ctrl, dict):
            continue
        if ctrl.get("at_war_with_controller") is True or ctrl.get("country_id") in opponent_ids:
            enemy_edges += int(ctrl.get("edge_count") or 1)
        else:
            neutral_count += 1
    return enemy_edges, neutral_count


def _front_opt_hits_enemy(opt, opponent_ids):
    return _war_front_edges(opt, opponent_ids)[0] > 0


def _unit_combat_count(u):
    if isinstance(u.get("combat"), dict) and int(u["combat"].get("memberships") or 0) > 0:
        return int(u["combat"].get("memberships") or 0)
    if isinstance(u.get("cancel"), dict) and int(u["cancel"].get("combat_memberships") or 0) > 0:
        return int(u["cancel"].get("combat_memberships") or 0)
    return 0


def _unit_engaged(u):
    return (
        bool((u.get("destination") or 0) > 0)
        or _unit_combat_count(u) > 0
        or ((u.get("action") or {}).get("label") == "attack")
    )


def _select_idle_attack_targets(edges, unit_by_id, engaged_targets, *, limit=8):
    """Rank idle border-attack edges preferring unengaged targets, high VP, and distinct units."""
    candidates = []
    for e in edges:
        if not isinstance(e, dict) or not e.get("unit") or e.get("legal_attack") is not True or e.get("at_war_with_controller") is not True:
            continue
        u = unit_by_id.get(e["unit"])
        if u is not None and _unit_engaged(u):
            continue
        pub = e.get("public_context") if isinstance(e.get("public_context"), dict) else {}
        vp = int(pub.get("victory_points") or 0)
        org = int(((u.get("readiness") or {}).get("organization_ratio_raw")) or 0) if u else 0
        candidates.append((e, vp, org))
    if not candidates:
        return []
    picked = []
    seen_units = set()
    chosen_targets = set(engaged_targets)
    remaining = list(candidates)
    while remaining and len(picked) < limit:
        remaining.sort(key=lambda row: (
            0 if row[0].get("target") not in chosen_targets else 1,
            -row[1],
            -row[2],
            row[0]["unit"],
            row[0].get("target") or 0,
        ))
        best, vp, _ = remaining.pop(0)
        uid = best["unit"]
        if uid in seen_units:
            continue
        seen_units.add(uid)
        tgt = best.get("target")
        if tgt:
            chosen_targets.add(tgt)
        row = {
            "unit": uid,
            "from": best.get("from"),
            "target": tgt,
            "controller": best.get("controller"),
        }
        if vp > 0:
            row["vp"] = vp
        picked.append(row)
        remaining = [r for r in remaining if r[0]["unit"] not in seen_units]
    return picked


DEFAULT_GENERAL_CAP = 24


def _army_member_count(army):
    members = army.get("members")
    if isinstance(members, list):
        return len(members)
    return int(army.get("member_count") or 0)


def _army_has_leader(army):
    if "leader_ref" in army:
        ref = army.get("leader_ref")
        return bool(ref and str(ref).strip("0"))
    if "leader" in army:
        ref = army.get("leader")
        return bool(ref and str(ref).strip("0"))
    return True


def _pick_army_leader_choice(state, army_index):
    cached = state.get("army_leader_options") or {}
    if not isinstance(cached, dict) or cached.get("army_index") != army_index:
        return None
    mil = state.get("military") or {}
    assigned_ids = {
        str(a.get("leader_ref") or a.get("leader"))
        for a in ((mil.get("armies") or {}).get("targets") or [])
        if isinstance(a, dict) and (a.get("leader_ref") or a.get("leader")) and str(a.get("leader_ref") or a.get("leader")).strip("0")
    } | {
        str(g.get("leader_ref"))
        for g in ((mil.get("army_groups") or {}).get("targets") or [])
        if isinstance(g, dict) and g.get("leader_ref") and str(g.get("leader_ref")).strip("0")
    } | {
        str((c.get("leader") or {}).get("id"))
        for c in ((mil.get("commanders") or {}).get("targets") or [])
        if isinstance(c, dict)
        and isinstance(c.get("leader"), dict)
        and (c["leader"].get("id"))
        and (c["leader"].get("assigned_army_ref") and str(c["leader"].get("assigned_army_ref")).strip("0"))
    }
    cands = []
    for c in (cached.get("candidates") or []):
        if not isinstance(c, dict) or not c.get("can_assign", True) or c.get("already_assigned"):
            continue
        ldr = c.get("leader") if isinstance(c.get("leader"), dict) else {}
        assigned_ref = str(ldr.get("assigned_army_ref") or c.get("assigned_army_ref") or "").strip("0")
        ldr_id = str(ldr.get("id") or c.get("id") or "")
        if assigned_ref or (ldr_id and ldr_id in assigned_ids):
            continue
        cands.append(c)
    if not cands:
        return None
    # Prefer Generals (rank_code=1) for regular armies, saving Field Marshals (rank_code=0) for Army Groups.
    def _rank_key(c):
        ldr = c.get("leader") if isinstance(c.get("leader"), dict) else {}
        rank_str = ldr.get("rank") or c.get("rank")
        if rank_str in ("general", "field_marshal"):
            is_general = rank_str == "general"
        elif "rank_code" in ldr:
            is_general = ldr.get("rank_code") == 1
        elif "rank_code" in c:
            is_general = c.get("rank_code") == 1
        else:
            is_general = True
        attrs = ldr.get("attributes") or c.get("attributes") or []
        attr_sum = sum(int(a.get("value") or 0) for a in attrs if isinstance(a, dict))
        skill = int(ldr.get("skill") or c.get("skill") or 0) or attr_sum
        return (0 if is_general else 1, -skill, int(c.get("index") or 0))
    cands.sort(key=_rank_key)
    return cands[0]


def _leader_attr_score(ldr):
    attrs = ldr.get("attributes") or []
    attr_sum = sum(int(a.get("value") or 0) for a in attrs if isinstance(a, dict) and a.get("value") is not None)
    return int(ldr.get("skill") or 0) or attr_sum


def _plan_army_group_organization(state, armies, supported_actions):
    mil = state.get("military") or {}
    groups_dom = mil.get("army_groups") or {}
    if groups_dom.get("available") is not True or not armies:
        return None
    groups = [g for g in (groups_dom.get("targets") or []) if isinstance(g, dict)]
    cmdrs_dom = mil.get("commanders") or {}
    cmdrs = [
        c for c in (cmdrs_dom.get("targets") or [])
        if isinstance(c, dict) and isinstance(c.get("leader"), dict)
    ]
    active_group_leaders = {
        g.get("leader_ref") for g in groups
        if g.get("leader_ref") and str(g.get("leader_ref")).strip("0")
    }
    active_army_leaders = {
        (a.get("leader_ref") or a.get("leader")) for a in armies
        if _army_has_leader(a)
    }
    fm_by_id = {
        c["leader"].get("id"): c for c in cmdrs
        if c["leader"].get("rank_code") == 0 and c["leader"].get("id")
    }
    ungrouped = [
        a for a in armies
        if (a.get("training") or {}).get("all_members_owned_flat", True)
        and (a.get("parent_army_group_index") or 0) == 0
        and a.get("parent_army_group_ref") in (None, "", "0000000000000000")
    ]
    if ungrouped:
        target_army = ungrouped[0]
        if groups and "military.army_group_assign" in supported_actions:
            for g in groups:
                fm_entry = fm_by_id.get(g.get("leader_ref"))
                max_armies = int(fm_entry["leader"].get("max_armies") or 0) if fm_entry else 0
                leaderless = g.get("leader_ref") in (None, "", "0000000000000000")
                if max_armies <= 0 and not leaderless:
                    continue  # Field Marshal cap unreadable: never guess, never risk over-cap.
                grp_cap = max_armies if max_armies > 0 else 5  # leaderless group: base Field Marshal cap
                cnt = int(g.get("army_count") if g.get("army_count") is not None else len(g.get("army_indices") or g.get("army_ids") or []))
                if cnt < grp_cap:
                    return {
                        "ungrouped_armies": [a["index"] for a in ungrouped],
                        "next_step": (
                            f"Assign army {target_army['index']} to Army Group {g['index']}: "
                            f"military.army_group_assign({target_army['index']}, {g['index']})."
                        ),
                    }
        if "military.army_group_create" in supported_actions:
            return {
                "ungrouped_armies": [a["index"] for a in ungrouped],
                "next_step": (
                    f"Create Army Group from army {target_army['index']}: "
                    f"military.army_group_create({target_army['index']}, 0)."
                ),
            }
    leaderless_groups = [g for g in groups if g.get("leader_ref") in (None, "", "0000000000000000")]
    if leaderless_groups and cmdrs_dom.get("available") is True and "military.army_group_leader_assign" in supported_actions:
        g = leaderless_groups[0]
        idle_fms = [
            c for c in cmdrs
            if c["leader"].get("rank_code") == 0
            and c["leader"].get("id") not in active_group_leaders
            and c["leader"].get("id") not in active_army_leaders
        ]
        if idle_fms:
            idle_fms.sort(key=lambda c: (-_leader_attr_score(c["leader"]), int(c.get("index") or 0)))
            fm = idle_fms[0]
            fm_name = str(fm["leader"].get("name") or f"FM #{fm['index']}")
            return {
                "army_groups_missing_marshal": [x["index"] for x in leaderless_groups],
                "next_step": (
                    f"Assign Field Marshal {fm_name} (index {fm['index']}) to Army Group {g['index']}: "
                    f"military.army_group_leader_assign({g['index']}, {fm['index']})."
                ),
            }
        if "military.leader_promote" in supported_actions:
            promotable = [
                c for c in cmdrs
                if c["leader"].get("rank_code") == 1 and c["leader"].get("can_promote") is True
            ]
            if promotable:
                def _prom_key(c):
                    assigned = c["leader"].get("assigned_army_ref")
                    is_assigned = bool(assigned and str(assigned).strip("0")) or c["leader"].get("id") in active_army_leaders
                    return (1 if is_assigned else 0, -_leader_attr_score(c["leader"]), int(c.get("index") or 0))
                promotable.sort(key=_prom_key)
                cand = promotable[0]
                return {
                    "army_groups_missing_marshal": [x["index"] for x in leaderless_groups],
                    "next_step": (
                        f"Promote General (index {cand['index']}) to Field Marshal for Army Group {g['index']}: "
                        f"military.leader_promote({cand['index']}, 0)."
                    ),
                }
    return None


def _plan_army_organization(state, armies, unassigned):
    """Enforce select-all grouping, commander assignment, half-splitting within cap, and Field Marshal groups."""
    mil = state.get("military") or {}
    armies_dom = mil.get("armies") or {}
    supported_actions = set(armies_dom.get("supported_actions") or [])
    cmdrs_dom = mil.get("commanders") or {}
    cmdrs = [
        c for c in (cmdrs_dom.get("targets") or [])
        if isinstance(c, dict) and isinstance(c.get("leader"), dict)
    ]
    leader_cap_by_id = {
        c["leader"].get("id"): int(c["leader"].get("max_divisions"))
        for c in cmdrs
        if c["leader"].get("id") and int(c["leader"].get("max_divisions") or 0) > 0
    }
    unassigned_total = max(len(unassigned), int(mil.get("unassigned_unit_count") or 0))

    if unassigned_total > 0 and "military.army_create_all" in supported_actions:
        return {
            "unassigned_units": unassigned_total,
            "next_step": (
                f"Group all {unassigned_total} unassigned division(s) into an army first: "
                "military.army_create_all(0, 0)."
            ),
        }

    if not armies and unassigned:
        first_uid = unassigned[0].get("id")
        plan = {
            "unassigned_units": len(unassigned),
            "next_step": (
                "URGENT before time.wait: run military.army_create(parameter=0, secondary=0, "
                f"unit='{first_uid or '<hex>'}') standalone this turn so divisions can be grouped."
            ),
        }
        if first_uid:
            plan["create_army_unit"] = first_uid
        return plan

    if unassigned and armies:
        target_army = next(
            (a for a in armies if _army_member_count(a) < int(a.get("max_divisions") or DEFAULT_GENERAL_CAP)),
            None,
        )
        # During initial 1-army grouping, fill Army 1 first (unless >1 army already exists at cap).
        if len(armies) == 1:
            target_army = armies[0]
        if target_army is None:
            first_uid = unassigned[0].get("id")
            plan = {
                "unassigned_units": len(unassigned),
                "next_step": (
                    f"All existing armies reached commander capacity; create new army via "
                    f"military.army_create(0, 0, unit='{first_uid or '<hex>'}') before time.wait."
                ),
            }
            if first_uid:
                plan["create_army_unit"] = first_uid
            return plan
        t_idx = target_army["index"]
        batch_units = [u.get("id") for u in unassigned[:16] if u.get("id")]
        return {
            "unassigned_units": len(unassigned),
            "assign_target_army": t_idx,
            "unassigned_sample": batch_units,
            "next_step": (
                f"Assign {len(unassigned)} unassigned division(s) to army {t_idx} via batched "
                f"military.army_assign(0, {t_idx}, unit=...) (up to 16 per batch) before time.wait."
            ),
        }

    def _army_cap(a):
        ref = a.get("leader_ref") if "leader_ref" in a else a.get("leader")
        if ref and ref in leader_cap_by_id:
            return leader_cap_by_id[ref]
        return int(a.get("max_divisions") or DEFAULT_GENERAL_CAP)

    # All units are grouped; walk armies in order: assign commander first, then half-split until within cap.
    over_cap = [a for a in armies if _army_member_count(a) > _army_cap(a)]
    active_army_leaders = {(a.get("leader_ref") or a.get("leader")) for a in armies if _army_has_leader(a)}
    active_group_leaders = {
        g.get("leader_ref") for g in ((mil.get("army_groups") or {}).get("targets") or [])
        if isinstance(g, dict) and g.get("leader_ref") and str(g.get("leader_ref")).strip("0")
    }
    has_free_commander = True
    if cmdrs_dom.get("available") is True:
        has_free_commander = any(
            c["leader"].get("id") not in active_army_leaders
            and c["leader"].get("id") not in active_group_leaders
            and not (c["leader"].get("assigned_army_ref") and str(c["leader"].get("assigned_army_ref")).strip("0"))
            for c in cmdrs
        )
    missing_leaders = [
        a for a in armies
        if a.get("eligible") is True and not _army_has_leader(a) and _army_member_count(a) > 0
    ]

    if "military.army_split_half" in supported_actions:
        for a in armies:
            a_idx = a["index"]
            if a.get("eligible") is True and not _army_has_leader(a) and _army_member_count(a) > 0 and has_free_commander:
                choice = _pick_army_leader_choice(state, a_idx)
                if choice is not None:
                    return {
                        "armies_missing_leader": [x["index"] for x in missing_leaders],
                        "leader_assign_suggestion": {"army_index": a_idx, "choice_index": choice.get("index"), "name": choice.get("name")},
                        "next_step": f"Assign general to army {a_idx}: military.army_leader_assign({a_idx}, {choice.get('index')}).",
                    }
                return {
                    "armies_missing_leader": [x["index"] for x in missing_leaders],
                    "next_step": f"Query general candidates for army {a_idx}: military.army_leader_options({a_idx}, 0).",
                }
            a_cap = _army_cap(a)
            a_cnt = _army_member_count(a)
            a_flat = (a.get("training") or {}).get("all_members_owned_flat", True)
            if a_cnt > a_cap and a_cnt >= 2 and a_flat:
                return {
                    "over_cap_armies": [{"index": x["index"], "members": _army_member_count(x), "cap": _army_cap(x)} for x in over_cap],
                    "next_step": (
                        f"Army {a_idx} has {a_cnt} > cap {a_cap}; split half into a new army: "
                        f"military.army_split_half({a_idx}, 0)."
                    ),
                }
        grp_plan = _plan_army_group_organization(state, armies, supported_actions)
        if grp_plan:
            return grp_plan
        return None

    # Legacy fallback when native Stage 3B split/group actions are absent in older snapshots.
    if over_cap:
        src = over_cap[0]
        src_idx = src["index"]
        src_cap = _army_cap(src)
        src_members = [m for m in (src.get("members") or []) if isinstance(m, str)]
        if len(src_members) > src_cap:
            dst = next(
                (
                    a for a in armies
                    if a.get("index") != src_idx
                    and not _army_has_leader(a)
                    and not ((a.get("frontline_roots") or {}).get("orders"))
                    and _army_member_count(a) < _army_cap(a)
                ),
                None,
            )
            if dst is not None:
                dst_idx = dst["index"]
                dst_cnt = _army_member_count(dst)
                dst_cap = _army_cap(dst)
                target_in_dst = min(dst_cap, (len(src_members) + dst_cnt) // 2)
                need = max(1, min(16, target_in_dst - dst_cnt, len(src_members) - 1))
                move_units = src_members[-need:]
                return {
                    "over_cap_armies": [{"index": a["index"], "members": _army_member_count(a), "cap": _army_cap(a)} for a in over_cap],
                    "split_target_army": dst_idx,
                    "split_units_sample": move_units,
                    "next_step": (
                        f"Complete half-split of army {src_idx} ({len(src_members)}/{src_cap}) into army {dst_idx} "
                        f"({dst_cnt}/{target_in_dst}): batch {len(move_units)}x military.army_assign(0, {dst_idx}, unit=...) "
                        f"using units {move_units[:4]}..."
                    ),
                }

    if missing_leaders and has_free_commander:
        la = missing_leaders[0]
        l_idx = la["index"]
        choice = _pick_army_leader_choice(state, l_idx)
        if choice is not None:
            return {
                "armies_missing_leader": [a["index"] for a in missing_leaders],
                "leader_assign_suggestion": {"army_index": l_idx, "choice_index": choice.get("index"), "name": choice.get("name")},
                "next_step": f"Assign general to army {l_idx}: military.army_leader_assign({l_idx}, {choice.get('index')}).",
            }
        return {
            "armies_missing_leader": [a["index"] for a in missing_leaders],
            "next_step": f"Query general candidates for army {l_idx}: military.army_leader_options({l_idx}, 0).",
        }

    if over_cap:
        src = over_cap[0]
        src_idx = src["index"]
        src_cap = _army_cap(src)
        src_members = [m for m in (src.get("members") or []) if isinstance(m, str)]
        if len(src_members) > src_cap:
            split_seed = src_members[-1]
            return {
                "over_cap_armies": [{"index": a["index"], "members": _army_member_count(a), "cap": _army_cap(a)} for a in over_cap],
                "split_seed_unit": split_seed,
                "next_step": (
                    f"Army {src_idx} has {len(src_members)} > cap {src_cap}; split half by creating a new army "
                    f"standalone: military.army_create(0, 0, unit='{split_seed}')."
                ),
            }
    return None


def _pack_template_cell(template_index, grid_kind, x, y):
    return ((int(template_index) & 0xff) << 16) | ((int(grid_kind) & 0xf) << 12) | ((int(x) & 0xf) << 4) | (int(y) & 0xf)


def _find_regiment_cell(reg_cells, target_cat, cat_by_id):
    occupied = {(c.get("x"), c.get("y")): c.get("definition_id") for c in reg_cells if isinstance(c, dict)}
    for x in range(5):
        col_cats = {
            cat_by_id[did]["category"]
            for (cx, _cy), did in occupied.items()
            if cx == x and did in cat_by_id and cat_by_id[did].get("category") is not None
        }
        if col_cats == {target_cat}:
            for y in range(5):
                if (x, y) not in occupied:
                    return x, y, False
    for x in range(5):
        if not any(cx == x for (cx, _cy) in occupied):
            return x, 0, True
    return None, None, False


def _template_evolution_plan(state):
    """Identify feasible division template upgrades and the equipment archetypes they require."""
    tr = (state.get("military") or {}).get("training") or {}
    if not tr.get("template_edit_available"):
        return None
    templates = [t for t in (tr.get("templates") or []) if isinstance(t, dict)]
    catalog = [s for s in (tr.get("sub_unit_catalog") or []) if isinstance(s, dict)]
    if not templates or not catalog:
        return None
    scale = tr.get("army_xp_scale") or 100000
    try:
        army_xp = round(int(tr.get("army_xp_raw") or 0) / scale, 1)
    except (TypeError, ValueError):
        army_xp = 0.0
    cat_by_id = {s.get("id"): s for s in catalog if s.get("id") is not None}
    usable_reg = {
        str(s.get("key") or ""): s for s in catalog
        if not s.get("is_support") and s.get("can_design") and s.get("unlocked") and s.get("can_train")
    }
    usable_sup = {
        str(s.get("key") or ""): s for s in catalog
        if s.get("is_support") and s.get("can_design") and s.get("unlocked") and s.get("can_train")
    }

    candidates = []
    planned_archetypes = set()
    for tmpl in templates:
        comp = tmpl.get("composition") if isinstance(tmpl.get("composition"), dict) else {}
        if not comp.get("available"):
            continue
        reg_cells = ((comp.get("regiments") or {}).get("cells") or [])
        sup_cells = ((comp.get("support") or {}).get("cells") or [])
        if not reg_cells:
            continue
        reg_keys = [str(c.get("key") or "") for c in reg_cells]
        sup_keys = [str(c.get("key") or "") for c in sup_cells]
        inf_n = sum(1 for k in reg_keys if k in ("infantry", "bicycle_battalion", "mountaineers"))
        art_n = sum(1 for k in reg_keys if k == "artillery_brigade")
        arm_n = sum(1 for k in reg_keys if k in ("light_armor", "medium_armor"))
        mot_n = sum(1 for k in reg_keys if k in ("motorized", "mechanized"))
        free_sup_y = next((y for y in range(5) if not any(c.get("y") == y for c in sup_cells)), None)

        goals = []
        if inf_n > 0 and arm_n == 0:
            if inf_n < 9 and "infantry" in usable_reg:
                goals.append((0, "infantry", 5.0, "Expand infantry template toward 9 battalions (18w)"))
            for skey, sreason in (
                ("artillery", "Add support artillery for soft attack"),
                ("engineer", "Add engineer company for entrenchment & river defense"),
                ("anti_air", "Add support AA for air attack & piercing"),
                ("logistics_company", "Add logistics company for supply consumption"),
            ):
                if skey not in sup_keys and skey in usable_sup and free_sup_y is not None:
                    goals.append((1, skey, 10.0, sreason))
            if inf_n >= 9 and art_n < 1 and "artillery_brigade" in usable_reg:
                goals.append((0, "artillery_brigade", 25.0, "Add line artillery toward 9/1 (21w) infantry"))
        elif arm_n > 0:
            if "medium_armor" in usable_reg and sum(1 for k in reg_keys if k == "medium_armor") < 4:
                goals.append((0, "medium_armor", 25.0 if "medium_armor" not in reg_keys else 5.0, "Upgrade armor template with medium tanks"))
            if mot_n < max(3, arm_n) and "motorized" in usable_reg:
                goals.append((0, "motorized", 25.0 if "motorized" not in reg_keys else 5.0, "Balance armor organization with motorized infantry"))
            for skey, sreason in (
                ("engineer", "Add engineer support for mobile terrain crossing"),
                ("artillery", "Add support artillery to armor division"),
                ("logistics_company", "Add logistics company to reduce armor fuel/supply"),
            ):
                if skey not in sup_keys and skey in usable_sup and free_sup_y is not None:
                    goals.append((1, skey, 10.0, sreason))

        for grid_kind, key, base_cost, reason in goals:
            item = usable_sup.get(key) if grid_kind == 1 else usable_reg.get(key)
            if not item:
                continue
            for eq in (item.get("equipment") or []):
                if isinstance(eq, dict) and eq.get("equipment"):
                    planned_archetypes.add(str(eq["equipment"]))
            if grid_kind == 1:
                if free_sup_y is None:
                    continue
                x, y, est_cost = 0, free_sup_y, base_cost
            else:
                x, y, new_col = _find_regiment_cell(reg_cells, item.get("category"), cat_by_id)
                if x is None:
                    continue
                est_cost = 25.0 if (key not in reg_keys and new_col) else 5.0
            packed = _pack_template_cell(tmpl.get("index"), grid_kind, x, y)
            candidates.append({
                "operation": "military.template_update",
                "template_index": tmpl.get("index"),
                "template_name": tmpl.get("name"),
                "grid": "support" if grid_kind == 1 else "regiments",
                "x": x,
                "y": y,
                "parameter": packed,
                "secondary": item.get("id"),
                "sub_unit_key": key,
                "est_xp_cost": est_cost,
                "affordable": army_xp >= est_cost,
                "reason": reason,
            })

    affordable = [c for c in candidates if c["affordable"]]
    return {
        "army_xp": army_xp,
        "planned_archetypes": sorted(planned_archetypes),
        "ready_updates": affordable[:4],
        "planned_updates": candidates[:5],
    }


def _military_advice(state, phase, nai):
    mil = state.get("military") or {}
    units = mil.get("units") or []
    armies = (mil.get("armies") or {}).get("targets") or []
    training = mil.get("training") or {}
    out = {"unit_count": len(units), "army_count": len(armies)}

    opponents = extract_war_opponents((state.get("politics") or {}).get("diplomacy"))
    opponent_ids = {o.get("country_id") for o in opponents if o.get("country_id") is not None}
    op_tags = ", ".join(str(o.get("tag") or o.get("country_id")) for o in opponents[:4])
    if phase == "active_war" and opponents:
        out["war_opponents"] = opponents[:12]

    dip_sec = (state.get("politics") or {}).get("diplomacy") or {}
    tag_to_id = {
        t.get("tag"): t.get("country_id")
        for t in (dip_sec.get("targets") or [])
        if isinstance(t, dict) and t.get("tag") and t.get("country_id") is not None
    }
    prog_obs = (dip_sec.get("war_justification") or {}).get("progress_observation") or {}
    act_rows = prog_obs.get("active") if isinstance(prog_obs.get("active"), list) else []
    fin_rows = prog_obs.get("finished_instances") if isinstance(prog_obs.get("finished_instances"), list) else []
    justifying_ids = set()
    for j_row in act_rows + fin_rows:
        if isinstance(j_row, dict):
            j_cid = j_row.get("target_country_id") or tag_to_id.get(j_row.get("target_tag") or j_row.get("target"))
            if j_cid is not None:
                justifying_ids.add(j_cid)
    preferred_prewar_ids = justifying_ids or {
        tag_to_id[tg] for tg in _EARLY_WAR_TARGET_ORDER if tg in tag_to_id
    }

    covered_sections = {
        (r.get("front_ref"), r.get("section"))
        for a in armies
        for r in ((a.get("frontline_roots") or {}).get("orders") or [])
        if isinstance(r, dict) and r.get("front_ref") is not None
    }
    armies_by_idx = {a.get("index"): a for a in armies if a.get("index") is not None}
    front_cached = state.get("frontline_options") or {}
    front_opts = front_cached.get("options") if isinstance(front_cached, dict) else None
    front_idx = front_cached.get("army_index") if isinstance(front_cached, dict) else None
    front_matches = isinstance(front_opts, list) and front_idx in armies_by_idx
    war_front_opts = (
        sorted(
            (o for o in front_opts if isinstance(o, dict) and _front_opt_hits_enemy(o, opponent_ids)),
            key=lambda o: (
                0 if (o.get("front_ref"), o.get("section")) not in covered_sections else 1,
                -_war_front_edges(o, opponent_ids)[0],
                _war_front_edges(o, opponent_ids)[1],
                int(o.get("index") or 0),
            ),
        )
        if front_matches else []
    )
    prewar_front_opts = (
        sorted(
            (o for o in front_opts if isinstance(o, dict)),
            key=lambda o: (
                0 if (preferred_prewar_ids and _front_opt_hits_enemy(o, preferred_prewar_ids)) else 1,
                0 if (o.get("front_ref"), o.get("section")) not in covered_sections else 1,
                -(_war_front_edges(o, preferred_prewar_ids)[0] if preferred_prewar_ids else int(o.get("edge_count") or 0)),
                -int(o.get("edge_count") or 0),
                int(o.get("index") or 0),
            ),
        )
        if front_matches else []
    )

    unassigned = [u for u in units if not ((u.get("exercise") or {}).get("army"))]
    army_tasks = {
        a["index"]: cg.army_task_summary(a)
        for a in armies
        if isinstance(a, dict) and a.get("index") is not None
    }
    frontline_armies = [
        a for a in armies
        if isinstance(a, dict) and a.get("index") is not None and army_tasks[a["index"]]["has_frontline"]
    ]
    no_front = [
        a["index"] for a in armies
        if isinstance(a, dict) and a.get("index") is not None and cg.army_is_idle_for_frontline(a)
    ]
    pure_no_front = [
        idx for idx in no_front
        if not army_tasks[idx]["has_area_defense"] and not army_tasks[idx]["has_fallback"]
    ]
    no_off = []
    ready_plans = []
    for a in armies:
        roots = (a.get("frontline_roots") or {}).get("orders") or []
        root_ids = {r.get("id") for r in roots if r.get("id") is not None}
        orders = (a.get("battle_plan_tree") or {}).get("orders") or []
        off = [
            o for o in orders
            if o.get("native_type") in (1, 2) and not o.get("fallback") and (o.get("auxiliary") is True or o.get("id") not in root_ids)
        ]
        if roots and not off:
            no_off.append(a["index"])
        if off:
            unenabled_roots = [r for r in roots if r.get("execution_enabled") is False]
            if unenabled_roots:
                for r in unenabled_roots:
                    ready_plans.append({"army_index": a["index"], "order_id": r.get("id")})
            elif not any("execution_enabled" in r for r in roots):
                for o in off:
                    if not o.get("execution_enabled"):
                        ready_plans.append({"army_index": a["index"], "order_id": o.get("id")})

    armies_sup = (mil.get("armies") or {}).get("supported_actions")
    can_frontline = armies_sup is None or "military.frontline_options" in armies_sup
    org_plan = _plan_army_organization(state, armies, unassigned)
    if org_plan:
        out.update(org_plan)
    elif pure_no_front and can_frontline and phase in ("peace_buildup", "prewar_mobilization", "active_war"):
        nf_idx = pure_no_front[0]
        nf_trn = (armies_by_idx.get(nf_idx) or {}).get("training") or {}
        if nf_trn.get("enabled") or nf_trn.get("until_trained"):
            out["next_step"] = (
                f"Stop exercising army {nf_idx} before drawing frontline (exercising blocks frontline_create): "
                f"military.army_training({nf_idx}, 0)."
            )
        elif phase == "active_war" and front_matches and front_idx == nf_idx:
            if war_front_opts and front_cached.get("can_create", True):
                out["next_step"] = (
                    f"Draw frontline for army {nf_idx} toward war opponent ({op_tags or 'enemy'}): "
                    f"military.frontline_create({nf_idx}, {war_front_opts[0]['index']})."
                )
            elif not war_front_opts and opponents:
                out["next_step"] = (
                    f"No land frontline borders remaining war opponent(s) ({op_tags}); do NOT create a neutral frontline. "
                    "Consult hoi4_plan war_plan (allies, naval invasion, or a planned new front) or advance time via time.wait(parameter=168, attention_preset='standard')."
                )
        elif phase != "active_war" and front_matches and front_idx == nf_idx and prewar_front_opts and front_cached.get("can_create", True):
            out["next_step"] = (
                f"Assign distinct strategic border frontline (`战线`) for army {nf_idx}: "
                f"military.frontline_create({nf_idx}, {prewar_front_opts[0]['index']})."
            )
        if "next_step" not in out:
            out["next_step"] = (
                f"Draw frontline (`战线`) for army {nf_idx} onto strategic/war border (avoid stacking all armies on one short neutral border): "
                f"military.frontline_options({nf_idx}, 0) then military.frontline_create({nf_idx}, option_index)."
            )
    elif no_front and can_frontline and phase in ("peace_buildup", "prewar_mobilization", "active_war"):
        mix_idx = no_front[0]
        mix_idle = army_tasks[mix_idx]["idle_divisions"]
        out["next_step"] = (
            f"Army {mix_idx} holds area_defense/fallback order(s) but still has {mix_idle} unassigned division(s); "
            f"transfer unassigned divisions via military.army_assign or military.army_split_half({mix_idx}, 0) instead of overwriting its defense/fallback order."
        )
    elif phase == "active_war" and ready_plans:
        rp = ready_plans[0]
        rp_trn = (armies_by_idx.get(rp["army_index"]) or {}).get("training") or {}
        if rp_trn.get("enabled") or rp_trn.get("until_trained"):
            out["next_step"] = (
                f"Stop exercising army {rp['army_index']} before enabling battleplan: "
                f"military.army_training({rp['army_index']}, 0)."
            )
        else:
            out["next_step"] = f"Enable battleplan: military.plan_enable({rp['army_index']}, {rp['order_id']})."
    elif phase == "prewar_mobilization" and frontline_armies and not unassigned and not no_front and "next_step" not in out:
        out["frontline_ready"] = True
        out["next_step"] = (
            "Frontline already active for army(s); keep existing frontline as-is "
            "(do NOT query frontline_options or delete/recreate frontlines prewar). "
            "Advance time via time.wait(360..720) until justification/events/focus complete."
        )

    mil_cur = state.get("military") or {}
    unit_by_id = {u.get("id"): u for u in units if u.get("id")}
    engaged_targets = {
        (u.get("destination") or 0) for u in units if (u.get("destination") or 0) > 0
    } | {
        b.get("province") for b in ((mil_cur.get("combat_context") or {}).get("battles") or [])
        if isinstance(b, dict) and b.get("province")
    }
    attack_targets = (
        _select_idle_attack_targets(mil_cur.get("ordinary_movement_options") or [], unit_by_id, engaged_targets)
        if phase == "active_war" else []
    )
    if "next_step" not in out and phase == "active_war":
        ord_quote = state.get("ordinary_order_options") or {}
        q_unit = ord_quote.get("unit") if isinstance(ord_quote, dict) else None
        q_obj = unit_by_id.get(q_unit) if isinstance(q_unit, str) else None
        q_from = ord_quote.get("from") if isinstance(ord_quote, dict) else None
        q_unit_idle = (
            q_obj is not None
            and not (q_obj.get("destination") or 0)
            and (q_from is None or q_obj.get("province") == q_from)
        )
        q_candidates = [
            opt for opt in (ord_quote.get("options") or [])
            if isinstance(opt, dict)
            and opt.get("target")
            and opt.get("legal_attack") is True
            and opt.get("at_war_with_controller") is not False
        ] if (isinstance(ord_quote, dict) and q_unit_idle) else []
        q_candidates.sort(key=lambda opt: (
            0 if opt.get("at_war_with_controller") is True else 1,
            0 if opt.get("target") not in engaged_targets else 1,
            -int(((opt.get("public_context") or {}).get("victory_points")) or 0),
            opt.get("target") or 0,
        ))
        q_attack_opt = q_candidates[0] if q_candidates else None

        off_cached = state.get("offensive_options") or {}
        target_ids = {t["target"] for t in attack_targets if t.get("target")}
        in_combat_count = sum(1 for u in units if _unit_combat_count(u) > 0)
        advancing_to_target = any(
            ((u.get("destination") or 0) in target_ids)
            or ((u.get("action") or {}).get("label") == "attack")
            for u in units
        )
        off_matches = (
            bool(no_off)
            and isinstance(off_cached, dict)
            and off_cached.get("army_index") == no_off[0]
            and isinstance(off_cached.get("options"), list)
        )
        war_off_opts = (
            [o for o in off_cached["options"] if isinstance(o, dict) and o.get("at_war_with_controller") is True]
            if off_matches else []
        )
        no_off_has_neutral_only = off_matches and not war_off_opts

        any_moving = any((u.get("destination") or 0) > 0 for u in units)

        if q_attack_opt is not None:
            out["next_step"] = (
                f"Execute quoted attack immediately: military.attack(0, {q_attack_opt['target']}, unit='{q_unit}')."
            )
        elif war_off_opts:
            out["next_step"] = (
                f"Create offensive plan for army {no_off[0]} toward war enemy: "
                f"military.offensive_create({no_off[0]}, {war_off_opts[0]['index']})."
            )
        elif attack_targets and (not no_off or off_matches or in_combat_count > 0):
            at = attack_targets[0]
            out["next_step"] = (
                f"Issue direct attack on war enemy ({len(attack_targets)} idle border attacker(s) ready): "
                f"military.order_options(0, 0, unit='{at['unit']}') then military.attack(0, {at['target']}, unit='{at['unit']}')."
            )
        elif in_combat_count > 0 or advancing_to_target:
            out["next_step"] = (
                f"Active attack/combat in progress ({in_combat_count} in combat); "
                "advance hours via time.wait(parameter=48, attention_preset='standard') until battle resolves or peace conference opens "
                "(do NOT use combat_watch while combat is active)."
            )
        elif not attack_targets and opponents and front_matches:
            f_roots = (armies_by_idx[front_idx].get("frontline_roots") or {}).get("orders") or []
            existing_pairs = {
                (r.get("front_ref"), r.get("section"))
                for r in f_roots
                if r.get("front_ref") is not None
            }
            already_facing_war = any(
                (o.get("front_ref"), o.get("section")) in existing_pairs
                for o in war_front_opts
                if o.get("front_ref") is not None
            )
            if war_front_opts:
                if already_facing_war:
                    out["next_step"] = (
                        f"Army {front_idx} already has a frontline facing war opponent(s) ({op_tags}); "
                        "do NOT delete/recreate it. Advance hours via time.wait(parameter=24, attention_preset='standard') "
                        "so divisions march onto the border (note: Rhineland/Moselland states are DMZ until Rhineland focus)."
                    )
                elif front_cached.get("can_create") is False and f_roots:
                    out["next_step"] = (
                        f"Delete neutral frontline on army {front_idx} to redeploy vs war opponent(s) ({op_tags}): "
                        f"military.frontline_delete({front_idx}, {f_roots[0]['id']})."
                    )
                else:
                    out["next_step"] = (
                        f"Draw frontline for army {front_idx} toward war opponent ({op_tags}): "
                        f"military.frontline_create({front_idx}, {war_front_opts[0]['index']})."
                    )
            elif any_moving:
                out["next_step"] = (
                    "Divisions are moving/redeploying; advance hours via time.wait(parameter=24, attention_preset='standard')."
                )
            else:
                out["next_step"] = (
                    f"No land frontline borders remaining war opponent(s) ({op_tags}); do NOT loop offensive_options or order_options. "
                    "Consult hoi4_plan war_plan (allies, naval invasion, or a planned new front) or advance time via time.wait(parameter=168, attention_preset='standard')."
                )
        elif no_off and not no_off_has_neutral_only:
            out["next_step"] = (
                f"Draw offensive plan for army {no_off[0]} (pick option with at_war_with_controller=true): "
                f"military.offensive_options({no_off[0]}, 0) then military.offensive_create({no_off[0]}, option_index)."
            )
        elif not attack_targets and opponents and (no_off_has_neutral_only or (frontline_armies and not no_off and not ready_plans)):
            if any_moving and not no_off_has_neutral_only:
                out["next_step"] = (
                    "Divisions are moving toward frontline/target; advance hours via time.wait(parameter=24, attention_preset='standard')."
                )
            else:
                f_target_idx = no_off[0] if no_off else frontline_armies[0]["index"]
                out["next_step"] = (
                    f"Existing frontline has no enemy contact; query military.frontline_options({f_target_idx}, 0) "
                    f"to inspect which border touches war opponent(s) ({op_tags})."
                )

    if attack_targets:
        out["attack_targets"] = attack_targets[:6]
    if no_front:
        out["armies_missing_frontline"] = no_front[:4]
    if phase == "active_war" and no_off:
        out["armies_missing_offensive"] = no_off[:4]
    if phase == "active_war" and ready_plans:
        out["plans_ready_to_enable"] = ready_plans[:4]

    weak_threshold_org = int(nai["ORG_UNIT_WEAK"] * SCALE)
    weak_units = sum(
        1 for u in units if ((u.get("readiness") or {}).get("organization_ratio_raw") or SCALE) < weak_threshold_org
    )
    if weak_units:
        out["weak_org_units"] = weak_units

    deployable = []
    for grp in training.get("queue") or []:
        for ln in grp.get("lines") or []:
            if ln.get("native_deploy_allowed"):
                deployable.append({"group": grp.get("index"), "line": ln.get("index")})
    if deployable:
        out["deployable_lines"] = deployable[:4]
    elif training.get("available") and int(training.get("queued_manpower") or 0) == 0:
        cap_prov = units[0].get("province") if units else None
        if cap_prov:
            out["can_queue_training_in_province"] = cap_prov

    evo = _template_evolution_plan(state)
    if evo:
        out["template_evolution"] = evo
        ready = evo.get("ready_updates") or []
        if ready and "next_step" not in out:
            top = ready[0]
            out["next_step"] = (
                f"Evolve template {top['template_index']} ({top['template_name']}) with {top['sub_unit_key']} "
                f"via military.template_update(parameter={top['parameter']}, secondary={top['secondary']})."
            )
    return out


def _peace_advice(state):
    pol = state.get("politics") or {}
    peace = pol.get("peace") or {}
    if not peace.get("pending"):
        return None
    score = int(peace.get("score_available") or 0)
    opts = [
        o for o in (peace.get("options") or [])
        if o.get("selectable") and not o.get("already_selected") and int(o.get("price") or 0) <= score
    ]
    opts.sort(key=lambda o: (int(o.get("price") or 0), int(o.get("state_id") or 0)))
    return {
        "score_available": score,
        "can_submit": bool(peace.get("can_submit")),
        "can_done": bool(peace.get("can_done")),
        "affordable_states": [
            {
                "target_country": o.get("target_country"),
                "target_tag": o.get("target_tag"),
                "state_id": o.get("state_id"),
                "price": o.get("price"),
            }
            for o in opts[:5]
        ],
    }


def _law_rank(group, name):
    tiers = _LAW_TIERS.get(group)
    if not tiers:
        return None
    try:
        return tiers.index(str(name or ""))
    except ValueError:
        return None


_DECISION_PRIORITY = (
    ("improved_worker_conditions", 100, "stability boost"),
    ("GER_arbeit_und_brot", 95, "economic/consumer boost"),
    ("GER_guns_before_butter", 92, "industrial mobilization"),
    ("GER_collect_scrap_metal", 88, "resource output"),
    ("GER_implement_wage_controls", 85, "economy control"),
    ("GER_implement_rations", 82, "economy control"),
    ("GER_import_tariffs", 80, "economy control"),
    ("war_propaganda", 75, "war support"),
    ("anti_democratic_raids", 68, "stability"),
    ("anti_communist_raids", 65, "stability"),
    ("infrastructure_building_slot", 62, "building slot"),
    ("war_building_slot", 60, "building slot"),
)
_DECISION_SKIP_KEYS = frozenset({"GER_cancel_mefos", "emergency_factory_conversion_offensive"})


_ADVISOR_CATEGORY_ORDER = {
    "political_advisor": 10,
    "theorist": 20,
    "army_chief": 25,
    "high_command": 30,
    "air_chief": 35,
    "navy_chief": 70,
}

_IDEA_CATEGORY_ORDER = {
    "industrial_concern": 12,
    "materiel_manufacturer": 16,
    "tank_manufacturer": 18,
    "aircraft_manufacturer": 22,
    "academy_spirit": 24,
    "army_spirit": 26,
    "division_command_spirit": 28,
    "air_force_spirit": 32,
    "naval_manufacturer": 75,
    "naval_academy_spirit": 80,
    "navy_spirit": 82,
    "naval_command_spirit": 84,
}


def _score_advisor_candidate(adv):
    cat = str(adv.get("category") or adv.get("slot") or "").lower()
    base = _ADVISOR_CATEGORY_ORDER.get(cat, 50)
    traits = " ".join(str(t) for t in (adv.get("traits") or [])).lower()
    effects = " ".join(str(e) for e in (adv.get("trait_effects") or [])).lower()
    text = f"{adv.get('name', '')} {traits} {effects}".lower()
    bonus = 0
    if any(
        k in text
        for k in (
            "silent_workhorse",
            "captain_of_industry",
            "war_industrialist",
            "financial_expert",
            "armaments_organizer",
            "mefo",
            "economy",
            "industry",
            "labor",
            "factory",
            "research",
        )
    ):
        bonus -= 8
    elif any(
        k in text
        for k in (
            "army_offense",
            "army_infantry",
            "army_armored",
            "army_logistics",
            "army_org",
            "air_close_air",
            "air_superiority",
            "mobile_warfare",
            "superior_firepower",
        )
    ):
        bonus -= 5
    if any(
        k in text
        for k in (
            "communist_revolutionary",
            "democratic_reformer",
            "fascist_demagogue",
            "monarchist",
            "neutrality_social",
        )
    ):
        bonus += 30
    if "naval" in cat or "navy" in cat or "submarine" in text or "capital_ship" in text:
        bonus += 25
    return (base + bonus, int(adv.get("id") or 0))


def _mix_available_advisors(advisors, limit=6):
    if len(advisors) <= limit:
        return list(advisors)

    selected = []
    seen = set()

    def _add(item):
        key = (item.get("id"), str(item.get("category") or item.get("slot") or ""))
        if key in seen:
            return False
        seen.add(key)
        selected.append(item)
        return True

    pol_count = 0
    for adv in advisors:
        cat = str(adv.get("category") or adv.get("slot") or "").lower()
        if cat == "political_advisor" and _add(adv):
            pol_count += 1
            if pol_count >= 3 or len(selected) >= limit:
                break

    for target_cat in ("army_chief", "high_command", "air_chief", "theorist"):
        if len(selected) >= limit:
            break
        for adv in advisors:
            cat = str(adv.get("category") or adv.get("slot") or "").lower()
            if cat == target_cat and _add(adv):
                break

    for adv in advisors:
        if len(selected) >= limit:
            break
        cat = str(adv.get("category") or adv.get("slot") or "").lower()
        if "naval" not in cat and "navy" not in cat:
            _add(adv)

    for adv in advisors:
        if len(selected) >= limit:
            break
        _add(adv)

    return selected


def _score_idea_candidate(idea):
    cat = str(idea.get("category") or "").lower()
    grp = str(idea.get("group") or "").lower()
    key = str(idea.get("key") or "").lower()
    base = _IDEA_CATEGORY_ORDER.get(cat, _IDEA_CATEGORY_ORDER.get(grp, 45))
    bonus = 0
    if any(k in key for k in ("ig_farben", "krupp", "siemens", "henschel", "porsche", "mauser", "messerschmitt", "industrial")):
        bonus -= 6
    if any(k in key for k in ("naval", "blohm", "kriegsmarine", "jeune_ecole", "raiding_fleet")):
        bonus += 25
    return (base + bonus, int(idea.get("id") or 0))


def _political_advice(state):
    pol = state.get("politics") or {}
    raw_pp = pol.get("political_power_raw")
    scale = float(pol.get("fixed_scale") or SCALE)
    try:
        pp = int(raw_pp) / scale
    except (TypeError, ValueError):
        pp = 0.0
    installed_rank = {}
    all_laws = pol.get("laws") or []
    for lw in all_laws:
        if lw.get("installed"):
            grp = lw.get("group")
            rk = _law_rank(grp, lw.get("name"))
            if rk is not None:
                installed_rank[grp] = max(installed_rank.get(grp, -1), rk)

    laws = []
    for lw in all_laws:
        if not lw.get("can_select") or lw.get("installed"):
            continue
        grp = lw.get("group")
        rk = _law_rank(grp, lw.get("name"))
        if rk is not None:
            if rk <= installed_rank.get(grp, -1):
                continue
        elif not any(k in str(lw.get("name") or "") for k in ("economy", "conscription", "war", "mobilization", "extensive")):
            continue
        laws.append({"id": lw.get("id"), "name": lw.get("name"), "group": grp})

    adv_block = pol.get("advisors") or {}
    advisors = sorted(
        [
            {
                "id": a.get("id"),
                "name": a.get("name"),
                "category": a.get("category") or a.get("slot"),
                "traits": a.get("traits") or [],
                "operation": "politics.appoint_advisor",
            }
            for a in (adv_block.get("candidates") or [])
            if adv_block.get("available") and a.get("can_appoint") and not a.get("installed")
        ],
        key=_score_advisor_candidate,
    )

    ideas_selectable = []
    if pol.get("ideas_available"):
        ideas_selectable = sorted(
            [
                {
                    "id": i.get("id"),
                    "key": i.get("key"),
                    "group": i.get("group"),
                    "category": i.get("category"),
                    "currency": i.get("currency"),
                    "cost": i.get("cost"),
                    "operation": "politics.select_idea",
                }
                for i in (pol.get("ideas") or [])
                if isinstance(i, dict) and i.get("can_select") and not i.get("installed")
            ],
            key=_score_idea_candidate,
        )
    concerns_designers = [
        i for i in ideas_selectable if str(i.get("currency") or "pp") == "pp"
    ]
    command_spirits = [
        i for i in ideas_selectable if str(i.get("currency") or "") != "pp"
    ]

    doc_block = pol.get("doctrines") or {}
    grand_unlocks = []
    sub_unlocks = []
    if isinstance(doc_block, dict) and doc_block.get("available"):
        def _doc_rank(key):
            low = str(key or "").lower()
            if any(k in low for k in ("naval", "fleet", "submarine", "convoy", "carrier", "trade_interdiction")):
                return 2
            return 0 if any(k in low for k in ("land", "mobile", "firepower", "grand_battleplan", "assault", "armored", "infantry")) else 1

        grand_unlocks = sorted(
            [
                {
                    "operation": "officer_corps.unlock_grand_doctrine",
                    "id": g.get("id"),
                    "track_id": g.get("track_id"),
                    "key": g.get("key"),
                    "cost": g.get("cost"),
                    "xp_type": g.get("xp_type"),
                }
                for g in (doc_block.get("grand_candidates") or [])
                if isinstance(g, dict) and g.get("can_unlock")
            ],
            key=lambda g: (_doc_rank(g.get("key")), g.get("cost") or 0, g.get("id") or 0),
        )
        sub_unlocks = sorted(
            [
                {
                    "operation": "officer_corps.unlock_sub_doctrine",
                    "action_id": s.get("action_id"),
                    "track_id": s.get("track_id"),
                    "slot": s.get("slot"),
                    "key": s.get("key"),
                    "cost": s.get("cost"),
                    "xp_type": s.get("xp_type"),
                }
                for s in (doc_block.get("sub_candidates") or [])
                if isinstance(s, dict) and s.get("can_unlock")
            ],
            key=lambda s: (_doc_rank(s.get("key")), s.get("slot") or 0, s.get("action_id") or 0),
        )

    prio_map = {k: (score, reason) for k, score, reason in _DECISION_PRIORITY}
    decs = ((pol.get("decisions") or {}).get("decisions") or []) if (pol.get("decisions") or {}).get("available") else []
    priority_decisions = []
    for d in decs:
        if not isinstance(d, dict) or not d.get("can_select") or not d.get("normal_select_supported", True):
            continue
        key = str(d.get("key") or "")
        if key in _DECISION_SKIP_KEYS:
            continue
        try:
            cost = int(d.get("political_power_cost_raw") or 0) / scale
        except (TypeError, ValueError):
            cost = 0.0
        if cost > pp:
            continue
        rank_score, why = prio_map.get(key, (30, d.get("category_key") or "political decision"))
        priority_decisions.append((
            -rank_score,
            cost,
            int(d.get("id") or 0),
            {"id": d.get("id"), "key": key, "pp_cost": round(cost, 1), "reason": why},
        ))
    priority_decisions.sort(key=lambda row: (row[0], row[1], row[2]))

    if not any((laws, advisors, concerns_designers, command_spirits, grand_unlocks, sub_unlocks, priority_decisions)):
        return None
    out = {"pp": round(pp, 1)}
    if isinstance(pol.get("doctrine_xp"), dict):
        out["doctrine_xp"] = pol.get("doctrine_xp")
    if laws:
        out["priority_laws"] = laws[:3]
    if advisors:
        out["available_advisors"] = _mix_available_advisors(advisors, limit=6)
    if concerns_designers:
        out["selectable_concerns_and_designers"] = concerns_designers[:6]
    if command_spirits:
        out["selectable_command_spirits"] = command_spirits[:6]
    if grand_unlocks or sub_unlocks:
        out["officer_corps_doctrines"] = {
            **({"grand_unlocks": grand_unlocks[:4]} if grand_unlocks else {}),
            **({"sub_unlocks": sub_unlocks[:4]} if sub_unlocks else {}),
        }
    need_pp_for_core = bool(laws or advisors or concerns_designers)
    if priority_decisions:
        top_decs = [row[3] for row in priority_decisions[:4]]
        out["priority_decisions"] = top_decs
        top_score = priority_decisions[0][0]
        top_cost = float(top_decs[0].get("pp_cost") or 0)
        emit_dec_step = (
            not need_pp_for_core
            or top_cost <= 0
            or (top_score >= 80 and pp >= top_cost)
        )
        if emit_dec_step:
            details = state.get("decision_details") or {}
            if isinstance(details, dict) and details.get("decision_id") == top_decs[0]["id"] and details.get("can_select"):
                out["decision_next_step"] = f"Select described decision: decisions.select({top_decs[0]['id']}, 0)."
            else:
                out["decision_next_step"] = (
                    f"Describe and select beneficial decision '{top_decs[0]['key']}' ({top_decs[0]['pp_cost']} PP): "
                    f"decisions.describe({top_decs[0]['id']}, 0) then decisions.select({top_decs[0]['id']}, 0)."
                )
        else:
            out["decision_hold_reason"] = (
                f"Conserve PP ({round(pp, 1)}) for priority laws, advisors (politics.appoint_advisor), "
                "and concerns (politics.select_idea) before taking non-urgent PP decisions."
            )
    if pp >= 150.0 and laws:
        out["spending_guidance"] = (
            f"PP={round(pp, 1)} >= 150 with law upgrades available: "
            f"prioritize politics.select_law({laws[0]['id']}, 0) ('{laws[0].get('name')}') first, "
            "then appoint advisors (politics.appoint_advisor) and concerns/designers (politics.select_idea)."
        )
    elif pp >= 150.0 and (advisors or concerns_designers):
        out["spending_guidance"] = (
            f"PP={round(pp, 1)} >= 150 with open government/manufacturer/military-staff slots: "
            "appoint advisors (politics.appoint_advisor) and concerns/designers (politics.select_idea) now."
        )
    elif pp < 150.0 and need_pp_for_core:
        out["spending_guidance"] = (
            f"PP={round(pp, 1)} < 150 with priority laws/advisors/concerns still unfilled: "
            "save PP instead of taking minor PP decisions or diplomacy.improve_relations."
        )
    pp_roadmap = []
    if laws:
        pp_roadmap.append(f"1) Economy/Conscription Law: {laws[0].get('name')} (id={laws[0]['id']})")
    if advisors:
        pp_roadmap.append(f"2) Political/Military Advisors: {advisors[0].get('name')} (id={advisors[0]['id']})")
    if concerns_designers:
        pp_roadmap.append(f"3) Industrial/Design Concerns: {concerns_designers[0].get('key')} (id={concerns_designers[0]['id']})")
    pp_roadmap.append("4) Keep ~50 PP reserve when war justification is planned; never hoard >300 PP with open slots")
    out["pp_roadmap"] = pp_roadmap
    return out


def _diplomacy_advice(state, phase, tag):
    if phase == "peace_conference":
        return None
    pol = state.get("politics") or {}
    dip = pol.get("diplomacy") or {}
    prog = (dip.get("war_justification") or {}).get("progress_observation") or {}
    finished = prog.get("finished_instances") or []
    active = prog.get("active") or []
    raw_pp = pol.get("political_power_raw")
    try:
        pp = int(raw_pp) / float(pol.get("fixed_scale") or SCALE)
    except (TypeError, ValueError):
        pp = 0.0
    if finished:
        import map_and_tree_intel
        gap_alert = map_and_tree_intel.analyze_frontlines(state).get("gap_alert")
        res_dip = {
            "ready_to_declare": True,
            "finished_goals": finished[:3],
            "next_step": "Call diplomacy.declaration_options(country_id, 0) then diplomacy.declare_war(country_id, goal_index).",
        }
        if gap_alert and gap_alert.get("unmanned_province_count"):
            res_dip["frontline_gap_warning"] = gap_alert
            res_dip["next_step"] = (
                f"WARNING: Frontline currently has {gap_alert['unmanned_province_count']} unmanned province(s) (`漏防`)! "
                "Wait for marching divisions to arrive (time.wait(24..48)) or assign/redeploy divisions to close gaps "
                "BEFORE calling diplomacy.declare_war!"
            )
        return res_dip
    if active:
        armies = ((state.get("military") or {}).get("armies") or {}).get("targets") or []
        has_front = bool(armies) and all(((a.get("frontline_roots") or {}).get("orders")) for a in armies)
        return {
            "justifying": True,
            "active_count": len(active) if isinstance(active, (list, tuple, dict)) else 1,
            "frontline_ready": has_front,
            "next_step": (
                "Justification active and army frontline(s) ready; keep existing frontlines (do NOT call frontline_options or delete/recreate them) and advance time via time.wait(168)."
                if has_front
                else "Ensure armies and frontline_options/frontline_create are ready while justification completes."
            ),
        }
    targets = {
        t.get("tag"): t.get("country_id")
        for t in (dip.get("targets") or [])
        if isinstance(t, dict) and t.get("tag") and t.get("tag") != tag
    }
    if phase == "peace_buildup":
        cur_plan = ((state.get("strategic_plan") or {}).get("current_plan") or {})
        planned = [
            {
                "tag": w.get("target_tag"),
                "country_id": targets.get(w.get("target_tag")),
                "casus_belli": w.get("casus_belli"),
                "expected_enemies": w.get("expected_enemies") or [],
            }
            for w in (cur_plan.get("war_plan") or []) if isinstance(w, dict)
        ]
        return {
            "pp": round(pp, 1),
            "planned_wars": planned,
            "note": (
                "War is a strategic choice owned by hoi4_plan.war_plan, not a default next step. Prefer focus-granted "
                "wargoals/annexations; manual justification costs PP and raises tension and may trigger guarantors."
            ),
        }
    return None


def build_bot_advice(state, *, game_root=None):
    """Build a compact Paradox-AI-grounded strategy advisory block for `state`."""
    root = find_game_root(game_root)
    root_str = str(root) if root else ""
    tag, year, _month = _detect_tag_and_year(state)
    phase = _determine_phase(state)
    nai = load_nai_defines(root_str)
    focus_order = load_historical_focus_order(tag, root_str)
    min_fac = load_min_factories(tag, root_str)
    tech_weights = load_ai_research_keywords(tag, root_str)

    advice = {
        "source": "paradox_ai_heuristics" if root else "builtin_paradox_baseline",
        "country": tag,
        "phase": phase,
        "thresholds": {
            "org_strong": nai["ORG_UNIT_STRONG"],
            "org_weak": nai["ORG_UNIT_WEAK"],
            "str_strong": nai["STR_UNIT_STRONG"],
            "deploy_peace_readiness": nai["DEPLOY_MIN_TRAINING_PEACE_FACTOR"],
            "deploy_war_readiness": nai["DEPLOY_MIN_TRAINING_WAR_FACTOR"],
        },
    }
    foc = _focus_advice(state, focus_order)
    if foc:
        advice["focus_priority"] = foc
    res = _research_advice(state, tech_weights, nai)
    if res:
        advice["research"] = res
    sp = _special_projects_advice(state)
    if sp:
        advice["special_projects"] = sp
    econ = _economy_advice(state, phase, year, min_fac)
    if econ:
        advice["economy"] = econ
    mil = _military_advice(state, phase, nai)
    if mil:
        advice["military"] = mil
    pol = _political_advice(state)
    if pol:
        advice["politics"] = pol
    dip = _diplomacy_advice(state, phase, tag)
    if dip:
        advice["diplomacy"] = dip
    peace = _peace_advice(state)
    if peace:
        advice["peace"] = peace
    events_state = state.get("events") if isinstance(state.get("events"), dict) else {}
    raw_popups_list = events_state.get("popups") if isinstance(events_state.get("popups"), list) else []
    raw_popups = []
    seen_pids = set()
    for p in raw_popups_list:
        if isinstance(p, dict) and p.get("id") and p.get("id") not in seen_pids:
            seen_pids.add(p.get("id"))
            raw_popups.append(p)
    if raw_popups and events_state.get("dismiss_popup_available"):
        advice["popups_to_dismiss"] = {
            "count": len(raw_popups),
            "popups": [
                {"id": p.get("id"), "kind": p.get("kind"), "title": p.get("title")}
                for p in raw_popups[:6]
                if isinstance(p, dict) and p.get("id")
            ],
            "next_step": (
                f"Dismiss open informational popup(s) via events.dismiss_popup(id, 0) "
                f"(first id={raw_popups[0].get('id')} '{raw_popups[0].get('title') or raw_popups[0].get('kind')}')."
            ),
        }
    res_state = state.get("research") if isinstance(state.get("research"), dict) else {}
    if (
        res_state.get("tech_screen_open") is True
        and res_state.get("close_screen_available") is True
        and not (isinstance(res, dict) and res.get("idle_slots"))
    ):
        advice["close_research_screen"] = {
            "tech_screen_open": True,
            "next_step": "All research slots assigned; close open research screen via research.close_screen(0, 0).",
        }
    return advice

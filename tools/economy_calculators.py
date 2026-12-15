"""Runtime-driven economy, military production, and trade ROI calculators.

Consumes structured runtime state from `episode.capture()` together with
`tools/hoi4_defines.py` (static Paradox building costs and economy defines,
with verified 1.20.1.0 offline fallbacks). Pure Python stdlib; zero cheating,
zero visual/OCR dependencies.
"""

from datetime import date, timedelta
import math
import re

try:
    import hoi4_defines
except ImportError:  # pragma: no cover - package import fallback
    from . import hoi4_defines


_DEFAULT_SCALE = 100000.0
_MAX_FACTORIES_PER_CONSTRUCTION_SLOT = int(hoi4_defines.DEFAULT_DEFINES["MAX_CIV_FACTORIES_PER_LINE"])
_DAYS_PER_MONTH = 30.0
_RE_ISO_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")

# Fallback per-factory daily unit output (at ~50% efficiency) used ONLY when a
# shortage archetype has zero active factories and no line cost metadata.
_FALLBACK_DAILY_OUTPUT_BY_ARCHETYPE = {
    "infantry_equipment": 4.5,
    "artillery_equipment": 0.65,
    "support_equipment": 0.55,
    "anti_air_equipment": 0.55,
    "anti_tank_equipment": 0.55,
    "motorized_equipment": 0.90,
    "mechanized_equipment": 0.30,
    "light_tank_chassis": 0.25,
    "medium_tank_chassis": 0.20,
    "heavy_tank_chassis": 0.12,
    "small_plane_airframe": 0.15,
    "medium_plane_airframe": 0.10,
    "large_plane_airframe": 0.06,
    "fighter_equipment": 0.15,
    "CAS_equipment": 0.15,
    "convoy": 0.10,
}

# Air equipment prefix -> ordered candidate shortage archetypes (prefers BBA airframe
# archetypes, falling back to legacy archetypes when those are observed in shortages).
_AIR_ARCHETYPE_PREFIX_CANDIDATES = (
    (
        ("small_plane_cas_airframe", "cv_small_plane_cas_airframe", "cas_equipment", "cv_cas_equipment"),
        ("small_plane_cas_airframe", "small_plane_airframe", "CAS_equipment", "cas_equipment"),
    ),
    (
        ("small_plane_naval_bomber_airframe", "cv_small_plane_naval_bomber_airframe", "nav_bomber_equipment", "cv_nav_bomber_equipment"),
        ("small_plane_naval_bomber_airframe", "small_plane_airframe", "nav_bomber_equipment"),
    ),
    (
        ("small_plane_airframe", "cv_small_plane_airframe", "fighter_equipment", "cv_fighter_equipment"),
        ("small_plane_airframe", "fighter_equipment", "cv_fighter_equipment"),
    ),
    (
        ("medium_plane_airframe", "medium_plane_fighter_airframe", "medium_plane_scout_plane_airframe", "tac_bomber_equipment", "heavy_fighter_equipment"),
        ("medium_plane_airframe", "tac_bomber_equipment", "heavy_fighter_equipment"),
    ),
    (
        ("large_plane_airframe", "large_plane_maritime_patrol_plane_airframe", "strat_bomber_equipment"),
        ("large_plane_airframe", "strat_bomber_equipment"),
    ),
)

# Equipment prefix -> canonical shortage archetype aliases (checked only when
# direct prefix match against observed shortage archetypes does not hit).
_EQUIPMENT_ARCHETYPE_ALIASES = (
    ("gw_tank_equipment", "light_tank_chassis"),
    ("light_tank_equipment", "light_tank_chassis"),
    ("light_tank_chassis", "light_tank_chassis"),
    ("medium_tank_equipment", "medium_tank_chassis"),
    ("medium_tank_chassis", "medium_tank_chassis"),
    ("heavy_tank_equipment", "heavy_tank_chassis"),
    ("heavy_tank_chassis", "heavy_tank_chassis"),
    ("modern_tank_equipment", "modern_tank_chassis"),
    ("modern_tank_chassis", "modern_tank_chassis"),
    ("small_plane_cas_airframe", "small_plane_airframe"),
    ("cas_equipment", "small_plane_airframe"),
    ("small_plane_airframe", "small_plane_airframe"),
    ("fighter_equipment", "small_plane_airframe"),
    ("medium_plane_airframe", "medium_plane_airframe"),
    ("large_plane_airframe", "large_plane_airframe"),
    ("motorized_equipment", "motorized_equipment"),
    ("mechanized_equipment", "mechanized_equipment"),
    ("infantry_equipment", "infantry_equipment"),
    ("artillery_equipment", "artillery_equipment"),
    ("support_equipment", "support_equipment"),
    ("anti_air_equipment", "anti_air_equipment"),
    ("anti_tank_equipment", "anti_tank_equipment"),
)

# Standard HOI4 economy & trade law construction speed modifiers (for optional
# inference when caller does not supply explicit civ_speed_bonus / mil_speed_bonus).
_ECONOMY_LAW_BONUSES = {
    "undisturbed_isolation": (-0.50, -0.50),
    "isolation": (-0.40, -0.40),
    "civilian_economy": (-0.30, -0.30),
    "low_economic_mobilisation": (0.00, -0.10),
    "partial_economic_mobilisation": (0.00, 0.10),
    "war_economy": (0.00, 0.20),
    "tot_economic_mobilisation": (0.00, 0.30),
}
_TRADE_LAW_CONSTRUCTION_BONUS = {
    "free_trade": 0.15,
    "export_focus": 0.10,
    "limited_exports": 0.05,
    "closed_economy": 0.00,
}

_VERDICT_IMPORT_THRESHOLD = 1.0
_VERDICT_MARGINAL_THRESHOLD = 0.4


def _as_float(val, default=None):
    if val is None or isinstance(val, bool):
        return default
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return default
        try:
            return float(s)
        except ValueError:
            return default
    return default


def _as_int(val, default=None):
    fv = _as_float(val, None)
    if fv is None or math.isnan(fv) or math.isinf(fv):
        return default
    return int(round(fv))


def _strip_tier_suffix(name):
    parts = str(name or "").rsplit("_", 1)
    if len(parts) == 2 and parts[1].isdigit():
        return parts[0]
    return str(name or "")


def _resolve_archetype(line_obj, known_archetypes):
    explicit = line_obj.get("archetype")
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip()
    eq = str(line_obj.get("equipment") or "").strip()
    if not eq:
        return "unknown"
    eq_low = eq.lower()

    # Prefer longest prefix match against observed shortage archetypes.
    best_match = None
    for arch in known_archetypes:
        a_low = arch.lower()
        if eq_low == a_low or eq_low.startswith(a_low + "_") or eq_low.startswith(a_low):
            if best_match is None or len(arch) > len(best_match):
                best_match = arch
    if best_match is not None:
        return best_match

    known_low = {arch.lower(): arch for arch in known_archetypes}
    for prefixes, candidates in _AIR_ARCHETYPE_PREFIX_CANDIDATES:
        if any(eq_low.startswith(p) for p in prefixes):
            for cand in candidates:
                if cand.lower() in known_low:
                    return known_low[cand.lower()]
            return "small_plane_airframe" if "small_plane_airframe" in candidates else candidates[0]

    for prefix, canonical in _EQUIPMENT_ARCHETYPE_ALIASES:
        if eq_low.startswith(prefix):
            if canonical in known_archetypes or not known_archetypes:
                return canonical
            return canonical

    stem = _strip_tier_suffix(eq)
    return stem or eq


def _parse_shortages(state):
    inv = state.get("inventory") if isinstance(state, dict) else {}
    sh = inv.get("shortages") if isinstance(inv, dict) else {}
    if not isinstance(sh, dict) or sh.get("available") is False:
        return {}
    scale = _as_float(sh.get("fixed_scale"), _DEFAULT_SCALE) or _DEFAULT_SCALE
    out = {}
    for row in (sh.get("entries") or []):
        if not isinstance(row, dict):
            continue
        arch = row.get("archetype")
        if not isinstance(arch, str) or not arch.strip():
            continue
        arch = arch.strip()
        stockpile = (_as_float(row.get("stockpile_raw"), 0.0) or 0.0) / scale
        need = (_as_float(row.get("need_raw"), 0.0) or 0.0) / scale
        balance = (_as_float(row.get("balance_raw"), 0.0) or 0.0) / scale
        deficit_raw = _as_float(row.get("deficit_raw"), None)
        deficit = max(0.0, (deficit_raw / scale) if deficit_raw is not None else -balance)
        daily_prod = max(0.0, (_as_float(row.get("daily_production_raw"), 0.0) or 0.0) / scale)
        daily_bal = (_as_float(row.get("daily_balance_raw"), 0.0) or 0.0) / scale
        daily_consumption = max(0.0, daily_prod - daily_bal)
        out[arch] = {
            "archetype": arch,
            "stockpile": stockpile,
            "need": need,
            "balance": balance,
            "deficit": deficit,
            "daily_production": daily_prod,
            "daily_balance": daily_bal,
            "daily_consumption": daily_consumption,
        }
    return out


def _line_efficiency_ratio(ln):
    eff = ln.get("efficiency")
    if isinstance(eff, dict) and eff.get("available") is not False:
        scale = _as_float(eff.get("ratio_scale"), _DEFAULT_SCALE) or _DEFAULT_SCALE
        raw = _as_float(eff.get("ratio_raw"), None)
        if raw is not None:
            return max(0.05, min(1.5, raw / scale))
    act = _as_int(ln.get("active_factories"), 0) or 0
    return 0.50 if act > 0 else 0.10


def _line_resource_factor(ln):
    ra = ln.get("resource_allocation")
    if not isinstance(ra, dict) or ra.get("available") is False:
        return 1.0
    scale = _as_float(ra.get("fixed_scale"), _DEFAULT_SCALE) or _DEFAULT_SCALE
    adj_raw = _as_float(ra.get("output_factor_adjustment_raw"), None)
    if adj_raw is not None:
        return max(0.05, min(1.5, 1.0 + (adj_raw / scale)))
    entries = ra.get("entries") or []
    worst_penalty = 0.0
    for e in entries:
        if not isinstance(e, dict):
            continue
        req = _as_float(e.get("required_raw"), 0.0) or 0.0
        sf = _as_float(e.get("shortfall_raw"), 0.0) or 0.0
        if req > 0.0 and sf > 0.0:
            worst_penalty = max(worst_penalty, min(0.95, sf / req))
    return max(0.05, 1.0 - worst_penalty)


def _fallback_daily_prod_per_fac(ln, arch, eff_ratio, res_factor):
    cost_raw = _as_float(ln.get("cost_raw"), None)
    if cost_raw is not None and cost_raw > 0.0:
        ic_cost = cost_raw / _DEFAULT_SCALE
        if ic_cost > 0.01:
            return max(0.02, (4.5 * eff_ratio * res_factor) / ic_cost)
    base_at_half = _FALLBACK_DAILY_OUTPUT_BY_ARCHETYPE.get(arch)
    if base_at_half is None:
        for k, v in _FALLBACK_DAILY_OUTPUT_BY_ARCHETYPE.items():
            if arch.lower().startswith(k.lower()):
                base_at_half = v
                break
    if base_at_half is None:
        base_at_half = 1.0
    return max(0.02, base_at_half * (eff_ratio / 0.50) * res_factor)


def _days_to_fill(deficit, daily_bal):
    if deficit <= 1e-6:
        return 0.0
    if daily_bal > 1e-6:
        return round(deficit / daily_bal, 1)
    return None


def _normalize_eff_cap_value(raw_val):
    fv = _as_float(raw_val, None)
    if fv is None or fv <= 0.0:
        return None
    if fv > 2.0:
        fv /= 100.0
    return max(0.05, min(1.5, fv))


def _line_efficiency_cap(ln, eff_ratio, default_cap, param_cap=None):
    eff = ln.get("efficiency") if isinstance(ln.get("efficiency"), dict) else {}
    for candidate in (
        ln.get("efficiency_cap"),
        ln.get("max_efficiency"),
        eff.get("cap_ratio"),
        eff.get("max_ratio"),
        eff.get("efficiency_cap"),
        eff.get("max_efficiency"),
    ):
        norm = _normalize_eff_cap_value(candidate)
        if norm is not None:
            return max(eff_ratio, norm)
    scale = _as_float(eff.get("ratio_scale"), _DEFAULT_SCALE) or _DEFAULT_SCALE
    for raw_key in ("cap_raw", "max_raw"):
        rv = _as_float(eff.get(raw_key), None)
        if rv is not None and rv > 0.0:
            return max(eff_ratio, max(0.05, min(1.5, rv / scale)))
    if param_cap is not None:
        norm = _normalize_eff_cap_value(param_cap)
        if norm is not None:
            return max(eff_ratio, norm)
    return max(eff_ratio, default_cap)


def _line_gain_factor(ln, default_gain_factor):
    eff = ln.get("efficiency") if isinstance(ln.get("efficiency"), dict) else {}
    for candidate in (ln.get("efficiency_gain_factor"), eff.get("gain_factor")):
        fv = _as_float(candidate, None)
        if fv is not None:
            return max(0.05, fv)
    return max(0.05, default_gain_factor)


def _simulate_archetype_ramp_days_to_fill(
    deficit,
    group,
    fac_by_line,
    consumption,
    defines,
    max_days=3650,
):
    """Exact quadratic-ramp days to clear `deficit` accounting for daily consumption."""
    if deficit <= 1e-6:
        return 0.0
    active = []
    for li in group:
        fac = max(0, int(fac_by_line.get(li["line"], 0) or 0))
        if fac > 0:
            active.append([
                fac * li["base_daily_output_at_100"],
                li["eff_ratio"],
                li["eff_cap"],
                li["gain_factor"],
            ])
    if not active:
        return None
    max_prod = sum(out100 * cap for out100, _, cap, _ in active)
    if max_prod <= consumption + 1e-9:
        return None

    # Exact match to constant-rate linear formula when every active line is at cap.
    if all(eff >= cap - 1e-9 for _, eff, cap, _ in active):
        const_prod = sum(out100 * eff for out100, eff, _, _ in active)
        return _days_to_fill(deficit, const_prod - consumption)

    if consumption <= 1e-9 and len(active) == 1:
        out100, start_e, cap_e, gf_e = active[0]
        d_int = hoi4_defines.efficiency_days_to_output(
            deficit,
            start_eff=start_e,
            cap_eff=cap_e,
            gain_factor=gf_e,
            base_daily_output_at_100=out100,
            defines=defines,
            max_days=max_days,
        )
        if d_int is None:
            return None

    base_gain = float(defines.get("BASE_FACTORY_EFFICIENCY_GAIN", 1.0))
    acc = 0.0
    for d in range(1, int(max_days) + 1):
        day_prod = 0.0
        for row in active:
            out100, eff, cap, gf = row
            day_prod += out100 * eff
            if eff < cap:
                delta = 0.001 * (cap * cap / max(0.01, eff)) * gf * base_gain
                row[1] = min(cap, eff + delta)
        day_net = day_prod - consumption
        acc_prev = acc
        acc += day_net
        if day_net > 1e-9 and acc >= deficit - 1e-9:
            frac = max(0.0, min(1.0, (deficit - acc_prev) / day_net))
            return round((d - 1) + frac, 1)
    return None


def _evaluate_line_swap(line_infos, params, defines, max_days=730, state=None):
    """Compare keeping an existing high-efficiency line vs swapping to higher-tier equipment."""
    sc = params.get("swap_candidate")
    if sc is False:
        return None

    target_li = None
    sc_dict = sc if isinstance(sc, dict) else {}

    if sc is not None:
        if isinstance(sc, int) and not isinstance(sc, bool):
            target_li = next((li for li in line_infos if li["line"] == sc), None)
        elif isinstance(sc, str):
            target_li = next(
                (li for li in line_infos if li["equipment"] == sc or li["archetype"] == sc),
                None,
            )
        elif isinstance(sc, dict):
            if sc.get("line") is not None:
                lid = _as_int(sc.get("line"), None)
                if lid is not None:
                    target_li = next((li for li in line_infos if li["line"] == lid), None)
            if target_li is None and sc.get("equipment"):
                eq_q = str(sc.get("equipment"))
                target_li = next(
                    (li for li in line_infos if li["equipment"] == eq_q or li["archetype"] == eq_q),
                    None,
                )
        if target_li is None and line_infos:
            target_li = max(
                line_infos,
                key=lambda li: (li["eff_ratio"], li["cur_req"], -li["line"]),
            )
    else:
        eligible = [li for li in line_infos if li["eff_ratio"] >= 0.40 - 1e-9]
        if not eligible:
            return None
        target_li = max(
            eligible,
            key=lambda li: (li["eff_ratio"], li["cur_req"], -li["line"]),
        )

    if target_li is not None:
        line_id = target_li["line"]
        equipment = target_li["equipment"]
        cur_eff = target_li["eff_ratio"]
        eff_cap = target_li["eff_cap"]
        gain_factor = target_li["gain_factor"]
    elif sc_dict and sc_dict.get("current_eff") is not None:
        line_id = _as_int(sc_dict.get("line"), 0) or 0
        equipment = str(sc_dict.get("equipment") or f"line_{line_id}")
        cur_eff = max(0.05, min(1.5, _as_float(sc_dict.get("current_eff"), 0.50) or 0.50))
        default_cap = float(defines.get("BASE_FACTORY_MAX_EFFICIENCY_FACTOR", 50.0)) / 100.0
        eff_cap = max(cur_eff, _as_float(sc_dict.get("eff_cap"), default_cap) or default_cap)
        gain_factor = max(0.05, _as_float(sc_dict.get("gain_factor"), 1.0) or 1.0)
    else:
        return None

    for cap_key in ("efficiency_cap", "max_efficiency", "eff_cap"):
        if sc_dict.get(cap_key) is not None:
            norm_cap = _normalize_eff_cap_value(sc_dict.get(cap_key))
            if norm_cap is not None:
                eff_cap = max(cur_eff, norm_cap)
            break

    if sc_dict.get("gain_factor") is not None:
        gain_factor = max(0.05, _as_float(sc_dict.get("gain_factor"), gain_factor) or gain_factor)

    val_mult = _as_float(
        sc_dict.get("value_multiplier")
        if sc_dict.get("value_multiplier") is not None
        else (
            sc_dict.get("swap_value_multiplier")
            if sc_dict.get("swap_value_multiplier") is not None
            else params.get("swap_value_multiplier")
        ),
        1.20,
    )
    val_mult = max(0.01, val_mult if val_mult is not None else 1.20)

    # Auto-derive live Dispersed Industry retention ratio when not overridden (base 10% + 10% per dispersed tier)
    live_ret_default = 0.30
    res_block = state.get("research") if isinstance(state, dict) and isinstance(state.get("research"), dict) else {}
    done_set = {
        str(c.get("name") or "").lower()
        for c in (res_block.get("candidates") or [])
        if isinstance(c, dict) and c.get("researched") is True
    }
    disp_tiers = sum(1 for k in ("dispersed_industry", "dispersed_industry2", "dispersed_industry3", "dispersed_industry4", "dispersed_industry5") if k in done_set)
    if disp_tiers > 0:
        live_ret_default = round(min(0.80, 0.10 + disp_tiers * 0.10), 2)

    ret_ratio = _as_float(
        sc_dict.get("retention_ratio")
        if sc_dict.get("retention_ratio") is not None
        else (
            sc_dict.get("swap_retention_ratio")
            if sc_dict.get("swap_retention_ratio") is not None
            else params.get("swap_retention_ratio")
        ),
        live_ret_default,
    )
    ret_ratio = max(0.0, min(1.0, ret_ratio if ret_ratio is not None else live_ret_default))

    start_floor = float(defines.get("BASE_FACTORY_START_EFFICIENCY_FACTOR", 10.0)) / 100.0
    swapped_start_eff = min(eff_cap, max(start_floor, cur_eff * ret_ratio))

    base_gain = float(defines.get("BASE_FACTORY_EFFICIENCY_GAIN", 1.0))
    old_e = min(eff_cap, max(0.01, cur_eff))
    new_e = min(eff_cap, max(0.01, swapped_start_eff))
    old_cum = 0.0
    new_cum = 0.0
    breakeven_day = None
    old_180 = 0.0
    new_180 = 0.0
    old_365 = 0.0
    new_365 = 0.0

    for d in range(1, int(max_days) + 1):
        old_cum += old_e
        new_cum += new_e * val_mult
        if breakeven_day is None and new_cum >= old_cum - 1e-9:
            breakeven_day = d
        if d == 180:
            old_180 = old_cum
            new_180 = new_cum
        if d == 365:
            old_365 = old_cum
            new_365 = new_cum
        if old_e < eff_cap:
            old_e = min(eff_cap, old_e + 0.001 * (eff_cap * eff_cap / max(0.01, old_e)) * gain_factor * base_gain)
        if new_e < eff_cap:
            new_e = min(eff_cap, new_e + 0.001 * (eff_cap * eff_cap / max(0.01, new_e)) * gain_factor * base_gain)

    if breakeven_day is not None and breakeven_day <= 180:
        verdict = "swap_profitable_short_term"
    elif breakeven_day is not None and breakeven_day <= 365:
        verdict = "swap_profitable_medium_term"
    else:
        verdict = "keep_old_line_near_war"

    out = {
        "line": line_id,
        "equipment": equipment,
        "current_eff": round(cur_eff, 4),
        "swapped_start_eff": round(swapped_start_eff, 4),
        "eff_cap": round(eff_cap, 4),
        "retention_ratio": round(ret_ratio, 4),
        "value_multiplier": round(val_mult, 4),
        "breakeven_day": breakeven_day,
        "old_180d_value": round(old_180, 2),
        "new_180d_value": round(new_180, 2),
        "old_365d_value": round(old_365, 2),
        "new_365d_value": round(new_365, 2),
        "verdict": verdict,
    }
    if sc_dict.get("new_equipment") or sc_dict.get("target_equipment"):
        out["target_equipment"] = str(sc_dict.get("new_equipment") or sc_dict.get("target_equipment"))
    return out


def calculate_production_allocator(state, *, params=None, game_root=None):
    """Allocate integer military factories (0..max_factories/line from defines; 0 deletes the line) to clear equipment deficits.

    Uses runtime `inventory.shortages.entries` and `production.lines` to estimate
    each line's effective daily output per factory, compute needed factories to
    cover ongoing consumption + clear deficits within `target_days`, and optimize
    integer factory assignments under total military factory and per-line defines caps.
    Also models HOI4 quadratic factory efficiency ramp-up and line-swap ROI.
    """
    st = state if isinstance(state, dict) else {}
    p = params if isinstance(params, dict) else {}
    bundle = hoi4_defines.get_hoi4_defines(game_root)
    defines = bundle["defines"]
    default_eff_cap = max(0.05, float(defines.get("BASE_FACTORY_MAX_EFFICIENCY_FACTOR", 50.0)) / 100.0)
    default_gain_factor = max(0.05, _as_float(p.get("efficiency_gain_factor"), 1.0) or 1.0)
    param_eff_cap = p.get("efficiency_cap")

    target_days = max(1.0, _as_float(p.get("target_days"), 90.0) or 90.0)
    raw_weights = p.get("priority_weights") if isinstance(p.get("priority_weights"), dict) else {}
    priority_weights = {str(k): max(0.05, _as_float(v, 1.0) or 1.0) for k, v in raw_weights.items()}
    preserve_eff_weight = max(0.0, min(2.0, _as_float(p.get("preserve_efficiency_weight"), 0.15) or 0.0))

    prd = st.get("production") if isinstance(st.get("production"), dict) else {}
    raw_lines = [ln for ln in (prd.get("lines") or []) if isinstance(ln, dict)]

    # Determine total available military factory pool.
    con = st.get("construction") if isinstance(st.get("construction"), dict) else {}
    override_mil = _as_int(p.get("total_mil_override"), None)
    if override_mil is not None:
        total_mil = max(0, override_mil)
    elif _as_int(prd.get("military_factories"), None) is not None:
        total_mil = max(0, _as_int(prd.get("military_factories"), 0))
    elif _as_int(con.get("military_factories"), None) is not None:
        total_mil = max(0, _as_int(con.get("military_factories"), 0))
    else:
        assigned_sum = sum(max(0, _as_int(ln.get("requested_factories"), 0) or 0) for ln in raw_lines)
        free_mil = max(0, _as_int(prd.get("available_military_factories"), 0) or 0)
        total_mil = assigned_sum + free_mil

    shortages = _parse_shortages(st)
    known_archs = sorted(shortages.keys(), key=len, reverse=True)

    # Build per-line state and group by archetype.
    line_infos = []
    lines_by_arch = {}
    for idx, ln in enumerate(raw_lines):
        line_id = _as_int(ln.get("line"), idx)
        eq = str(ln.get("equipment") or f"line_{line_id}")
        arch = _resolve_archetype(ln, known_archs)
        cur_req = max(0, _as_int(ln.get("requested_factories"), 0) or 0)
        cur_act = max(0, _as_int(ln.get("active_factories"), cur_req) or 0)
        eff_ratio = _line_efficiency_ratio(ln)
        eff_cap = _line_efficiency_cap(ln, eff_ratio, default_eff_cap, param_cap=param_eff_cap)
        gain_factor = _line_gain_factor(ln, default_gain_factor)
        res_factor = _line_resource_factor(ln)
        resource_starved = res_factor <= 0.35
        line_max = hoi4_defines.max_mil_factories_per_line(state, line=ln, defines=defines)
        info = {
            "line": line_id,
            "equipment": eq,
            "archetype": arch,
            "cur_req": min(line_max, cur_req),
            "cur_act": cur_act,
            "line_max": line_max,
            "eff_ratio": eff_ratio,
            "eff_cap": eff_cap,
            "gain_factor": gain_factor,
            "res_factor": res_factor,
            "resource_starved": resource_starved,
            "weight_per_fac": eff_ratio * res_factor,
            "raw_line": ln,
        }
        line_infos.append(info)
        lines_by_arch.setdefault(arch, []).append(info)

    # Calibrate per-factory daily output from observed shortage daily_production.
    for arch, group in lines_by_arch.items():
        sh = shortages.get(arch)
        total_weight = sum(li["cur_act"] * li["weight_per_fac"] for li in group)
        if sh and sh["daily_production"] > 0.0 and total_weight > 0.0:
            base_rate = sh["daily_production"] / total_weight
            for li in group:
                li["daily_prod_per_fac"] = max(1e-4, base_rate * li["weight_per_fac"])
                li["rate_source"] = "observed_shortages"
        else:
            for li in group:
                li["daily_prod_per_fac"] = _fallback_daily_prod_per_fac(
                    li["raw_line"], arch, li["eff_ratio"], li["res_factor"]
                )
                li["rate_source"] = "fallback_estimate"
        for li in group:
            li["base_daily_output_at_100"] = li["daily_prod_per_fac"] / max(0.05, li["eff_ratio"])

    # Archetype target daily production and needed factories.
    arch_targets = {}
    for arch, group in lines_by_arch.items():
        sh = shortages.get(arch)
        deficit = sh["deficit"] if sh else 0.0
        consumption = sh["daily_consumption"] if sh else 0.0
        if sh:
            cur_prod = sh["daily_production"]
            cur_bal = sh["daily_balance"]
        else:
            cur_prod = sum(li["cur_act"] * li["daily_prod_per_fac"] for li in group)
            cur_bal = cur_prod
        target_daily_prod = consumption + (deficit / target_days if deficit > 0.0 else 0.0)
        if target_daily_prod <= 0.0 and any(li["cur_req"] > 0 for li in group):
            # Maintain modest baseline if no shortage data exists.
            target_daily_prod = 0.0
        prio = priority_weights.get(arch)
        if prio is None:
            for li in group:
                if li["equipment"] in priority_weights:
                    prio = priority_weights[li["equipment"]]
                    break
        if prio is None:
            prio = 1.0
        arch_targets[arch] = {
            "deficit": deficit,
            "consumption": consumption,
            "cur_prod": cur_prod,
            "cur_bal": cur_bal,
            "target_daily_prod": target_daily_prod,
            "priority": prio,
        }

    # Greedy concave marginal-utility integer solver over 0..line_max per line (from defines).
    # Resource-starved lines (res_factor <= 0.35) are capped at min(cur_req, 1)
    # — or 0 when severely starved (res_factor <= 0.25) and healthy demand exists —
    # and never outbid healthy lines (including healthy equipment stockpiling).
    has_healthy_demand = any(
        (not x["resource_starved"])
        and (arch_targets[x["archetype"]]["deficit"] > 0.0 or arch_targets[x["archetype"]]["consumption"] > 0.0)
        for x in line_infos
    )

    def _line_cap(li):
        line_max = li["line_max"]
        if not li["resource_starved"]:
            return line_max
        prio = arch_targets[li["archetype"]]["priority"]
        if li["res_factor"] <= 0.25 and has_healthy_demand and prio <= 1.0:
            return 0
        return min(li["cur_req"], 1)

    alloc = {li["line"]: 0 for li in line_infos}
    arch_prod = {arch: 0.0 for arch in lines_by_arch}
    max_assignable = min(total_mil, sum(_line_cap(li) for li in line_infos))

    def _marginal_utility(li):
        k = alloc[li["line"]]
        if k >= _line_cap(li):
            return -1e9
        arch = li["archetype"]
        at = arch_targets[arch]
        prio = at["priority"]
        dp = li["daily_prod_per_fac"]
        cur_p = arch_prod[arch]
        new_p = cur_p + dp
        cons = at["consumption"]
        req_p = at["target_daily_prod"]
        deficit = at["deficit"]

        # Base utility from covering deficit/consumption.
        if cur_p < cons - 1e-9:
            # Stopping negative stockpile bleed has top urgency.
            bleed_frac = (min(new_p, cons) - cur_p) / max(1e-6, dp)
            rem_frac = 1.0 - bleed_frac
            urgency = 3.0 + min(4.0, deficit / max(1.0, cons * target_days)) if cons > 0 else 3.0
            base_u = prio * (bleed_frac * urgency + rem_frac * 1.5)
        elif cur_p < req_p - 1e-9:
            # Filling deficit toward target_days.
            fill_frac = (min(new_p, req_p) - cur_p) / max(1e-6, dp)
            gap_ratio = (req_p - cur_p) / max(1e-6, req_p - cons) if req_p > cons else 0.5
            urgency = 1.2 + 1.5 * min(1.0, gap_ratio)
            if deficit > 0.0 and dp > 0.0:
                urgency += min(1.5, (deficit / dp) / max(10.0, target_days))
            base_u = prio * (fill_frac * urgency + (1.0 - fill_frac) * 0.15)
        else:
            # Surplus over target_days requirement: diminishing returns.
            excess_facs = max(0.0, (cur_p - req_p) / max(1e-6, dp))
            if deficit <= 0.0 and cons <= 0.0 and li["cur_req"] == 0:
                base_u = prio * 0.02 / (1.0 + excess_facs)
            else:
                base_u = prio * 0.20 / (1.0 + 0.5 * excess_facs)

        # Efficiency preservation bonus when keeping factories on an active line.
        eff_bonus = 0.0
        if k < li["cur_req"]:
            eff_bonus = preserve_eff_weight * li["eff_ratio"] * (1.8 if k == 0 else 0.9)
        elif li["cur_req"] > 0 and li["eff_ratio"] >= 0.40:
            # Slight preference to scale an already-tooled line over a brand-new 10% line.
            eff_bonus = preserve_eff_weight * li["eff_ratio"] * 0.15

        u = base_u + eff_bonus
        if li["resource_starved"]:
            u = u * 0.05 if prio > 1.0 else min(u * 0.05, 1e-4)
        return u

    for _ in range(max_assignable):
        best_li = None
        best_u = -1e9
        for li in line_infos:
            if alloc[li["line"]] >= _line_cap(li):
                continue
            u = _marginal_utility(li)
            if u > best_u + 1e-12:
                best_u = u
                best_li = li
            elif abs(u - best_u) <= 1e-12 and best_li is not None:
                # Deterministic tie-break: preserve existing line, then lower line index.
                if (li["cur_req"] > 0 and best_li["cur_req"] == 0) or (
                    (li["cur_req"] > 0) == (best_li["cur_req"] > 0) and li["line"] < best_li["line"]
                ):
                    best_li = li
        if best_li is None:
            break
        alloc[best_li["line"]] += 1
        arch_prod[best_li["archetype"]] += best_li["daily_prod_per_fac"]

    # Build current_projection, recommended_allocation, suggested_actions, resource delta.
    current_projection = []
    recommended_allocation = []
    suggested_actions = []
    resource_delta = {}

    # Compute projected archetype balances and quadratic-ramp fill projections.
    proj_arch_prod = {arch: 0.0 for arch in lines_by_arch}
    for li in line_infos:
        proj_arch_prod[li["archetype"]] += alloc[li["line"]] * li["daily_prod_per_fac"]

    cur_fac_by_line = {li["line"]: li["cur_act"] for li in line_infos}
    ramp_days_by_arch = {}
    for arch, group in lines_by_arch.items():
        at = arch_targets[arch]
        deficit = at["deficit"]
        ramp_cur = _simulate_archetype_ramp_days_to_fill(
            deficit, group, cur_fac_by_line, at["consumption"], defines
        )
        ramp_proj = _simulate_archetype_ramp_days_to_fill(
            deficit, group, alloc, at["consumption"], defines
        )
        ramp_days_by_arch[arch] = (ramp_cur, ramp_proj)

    for li in line_infos:
        arch = li["archetype"]
        at = arch_targets[arch]
        deficit = at["deficit"]
        cur_days = _days_to_fill(deficit, at["cur_bal"])
        # Damp transient single-day wartime consumption spikes (>2x production) so days_to_fill doesn't wildly oscillate.
        obs_cons = at["consumption"]
        damp_cons = min(obs_cons, max(at["cur_prod"] * 0.85, obs_cons * 0.5)) if (obs_cons > at["cur_prod"] * 1.5 and at["cur_prod"] > 0) else obs_cons
        smoothed_cur_days = _days_to_fill(deficit, at["cur_prod"] - damp_cons)
        proj_bal = proj_arch_prod[arch] - at["consumption"]
        proj_days = _days_to_fill(deficit, proj_bal)
        ramp_cur_days, ramp_proj_days = ramp_days_by_arch[arch]

        ramp_info = hoi4_defines.simulate_efficiency_ramp(
            1500,
            start_eff=li["eff_ratio"],
            cap_eff=li["eff_cap"],
            gain_factor=li["gain_factor"],
            base_daily_output_at_100=li["base_daily_output_at_100"],
            defines=defines,
        )
        ramp_d90 = ramp_info["days_to_90pct_cap"]
        if ramp_d90 is None:
            ramp_d90 = hoi4_defines.simulate_efficiency_ramp(
                3650,
                start_eff=li["eff_ratio"],
                cap_eff=li["eff_cap"],
                gain_factor=li["gain_factor"],
                base_daily_output_at_100=li["base_daily_output_at_100"],
                defines=defines,
            )["days_to_90pct_cap"]

        # Share of archetype target factories needed on this line.
        other_prod = sum(
            alloc[o["line"]] * o["daily_prod_per_fac"]
            for o in lines_by_arch[arch]
            if o["line"] != li["line"]
        )
        rem_target_prod = max(0.0, at["target_daily_prod"] - other_prod)
        needed_fac = min(
            li["line_max"],
            int(math.ceil(rem_target_prod / max(1e-6, li["daily_prod_per_fac"]))) if rem_target_prod > 1e-6 else 0,
        )

        rec_fac = alloc[li["line"]]
        delta = rec_fac - li["cur_req"]

        current_projection.append({
            "line": li["line"],
            "equipment": li["equipment"],
            "archetype": arch,
            "current_factories": li["cur_req"],
            "active_factories": li["cur_act"],
            "efficiency_pct": round(li["eff_ratio"] * 100.0, 1),
            "efficiency_cap_pct": round(li["eff_cap"] * 100.0, 1),
            "daily_prod_per_fac": round(li["daily_prod_per_fac"], 3),
            "base_daily_output_at_100": round(li["base_daily_output_at_100"], 3),
            "rate_source": li["rate_source"],
            "deficit": round(deficit, 1),
            "daily_consumption": round(at["consumption"], 2),
            "current_days_to_fill": cur_days,
            "smoothed_days_to_fill": smoothed_cur_days,
            "ramp_current_days_to_fill": ramp_cur_days,
            "ramp_days_to_90pct_cap": ramp_d90,
            **({"resource_starved": True} if li["resource_starved"] else {}),
        })
        recommended_allocation.append({
            "line": li["line"],
            "equipment": li["equipment"],
            "archetype": arch,
            "current_factories": li["cur_req"],
            "recommended_factories": rec_fac,
            "delta": delta,
            "needed_factories": needed_fac,
            "current_days_to_fill": cur_days,
            "projected_days_to_fill": proj_days,
            "ramp_current_days_to_fill": ramp_cur_days,
            "ramp_projected_days_to_fill": ramp_proj_days,
            "ramp_days_to_90pct_cap": ramp_d90,
            **({"resource_starved": True} if li["resource_starved"] else {}),
        })
        if delta != 0:
            suggested_actions.append({
                "operation": "production.assign",
                "parameter": li["line"],
                "secondary": rec_fac,
                "equipment": li["equipment"],
                "current_factories": li["cur_req"],
                "delta": delta,
            })
            # Resource delta estimation using required_raw / active_factories.
            ra = li["raw_line"].get("resource_allocation")
            if isinstance(ra, dict) and ra.get("available") is not False:
                ra_scale = _as_float(ra.get("fixed_scale"), _DEFAULT_SCALE) or _DEFAULT_SCALE
                denom = li["cur_act"] if li["cur_act"] > 0 else li["cur_req"]
                if denom > 0:
                    for re_item in (ra.get("entries") or []):
                        if not isinstance(re_item, dict):
                            continue
                        rname = re_item.get("name") or re_item.get("resource")
                        req_val = (_as_float(re_item.get("required_raw"), 0.0) or 0.0) / ra_scale
                        if rname and req_val > 0.0:
                            per_fac = req_val / float(denom)
                            resource_delta[rname] = resource_delta.get(rname, 0.0) + per_fac * delta

    # Sort actions: decreases first so freed mil factories cover increases!
    suggested_actions.sort(key=lambda a: (0 if a["delta"] < 0 else 1, a["delta"], a["parameter"]))
    estimated_resource_delta = {
        k: round(v, 2) for k, v in sorted(resource_delta.items()) if abs(v) >= 0.01
    }

    # Unproduced deficits: shortages with no matching production line.
    choices = [c for c in (prd.get("equipment_choices") or []) if isinstance(c, dict)]
    unproduced_deficits = []
    for arch, sh in sorted(shortages.items(), key=lambda kv: -kv[1]["deficit"]):
        if arch in lines_by_arch:
            continue
        if sh["deficit"] <= 0.0 and sh["daily_balance"] >= 0.0:
            continue
        matched_choice = None
        for c in choices:
            if c.get("military_line_supported") is False or c.get("already_producing") is True:
                continue
            cname = str(c.get("name") or "")
            if _resolve_archetype({"equipment": cname}, [arch]) == arch:
                matched_choice = {"equipment_index": c.get("equipment"), "name": cname}
                break
        item = {
            "archetype": arch,
            "deficit": round(sh["deficit"], 1),
            "need": round(sh["need"], 1),
            "stockpile": round(sh["stockpile"], 1),
            "daily_balance": round(sh["daily_balance"], 2),
            "hint": f"No production line for {arch}; consider production.create.",
        }
        if matched_choice is not None:
            item["matching_choice"] = matched_choice
        unproduced_deficits.append(item)

    line_swap_analysis = _evaluate_line_swap(line_infos, p, defines, state=state)

    assigned_before = sum(li["cur_req"] for li in line_infos)
    assigned_after = sum(alloc.values())
    return {
        "available": True,
        "target_days": int(round(target_days)),
        "total_military_factories": total_mil,
        "assigned_before": assigned_before,
        "assigned_after": assigned_after,
        "unallocated_after": max(0, total_mil - assigned_after),
        "current_projection": current_projection,
        "recommended_allocation": recommended_allocation,
        "suggested_actions": suggested_actions,
        "estimated_resource_delta": estimated_resource_delta,
        "unproduced_deficits": unproduced_deficits,
        "line_swap_analysis": line_swap_analysis,
    }


def _extract_current_date(state):
    snap = state.get("snapshot") if isinstance(state, dict) else {}
    d = ((snap.get("state") or {}).get("date") or {}) if isinstance(snap, dict) else {}
    y = _as_int(d.get("year"), None)
    m = _as_int(d.get("month"), None)
    day = _as_int(d.get("day"), None)
    if y and m and day:
        try:
            return date(y, m, day)
        except ValueError:
            pass
    return date(1936, 1, 1)


def _add_months(dt, months):
    total_m = (dt.year * 12 + (dt.month - 1)) + int(months)
    y = total_m // 12
    m = (total_m % 12) + 1
    max_day = 28 if m == 2 else (30 if m in (4, 6, 9, 11) else 31)
    return date(y, m, min(dt.day, max_day))


def _infer_law_construction_bonuses(state):
    pol = state.get("politics") if isinstance(state, dict) else {}
    laws = pol.get("laws") if isinstance(pol, dict) else []
    civ_bonus = 0.0
    mil_bonus = 0.0
    matched = []
    for law in (laws or []):
        if not isinstance(law, dict) or not law.get("installed"):
            continue
        lname = str(law.get("name") or "").strip().lower()
        if lname in _ECONOMY_LAW_BONUSES:
            cb, mb = _ECONOMY_LAW_BONUSES[lname]
            civ_bonus += cb
            mil_bonus += mb
            matched.append(lname)
        elif lname in _TRADE_LAW_CONSTRUCTION_BONUS:
            tb = _TRADE_LAW_CONSTRUCTION_BONUS[lname]
            civ_bonus += tb
            mil_bonus += tb
            matched.append(lname)
    return civ_bonus, mil_bonus, matched


def _extract_build_states(state, infra_per_level):
    con = state.get("construction") if isinstance(state, dict) else {}
    locs = con.get("locations") if isinstance(con, dict) else []
    rows = []
    for loc in (locs or []):
        if not isinstance(loc, dict):
            continue
        sid = _as_int(loc.get("id"), None)
        if sid is None:
            continue
        can_civ = bool(loc.get("can_queue_civilian"))
        can_mil = bool(loc.get("can_queue_military"))
        di = loc.get("decision_info") if isinstance(loc.get("decision_info"), dict) else {}
        shared = di.get("shared_slots") if isinstance(di.get("shared_slots"), dict) else {}
        free_slots = _as_int(shared.get("free"), None)
        if free_slots is None:
            free_slots = _as_int(loc.get("free_slots"), 0) or 0
        infra = None
        for b in (di.get("buildings") or []):
            if isinstance(b, dict) and b.get("name") == "infrastructure":
                infra = _as_int(b.get("level"), 0)
                break
        if infra is None:
            infra = _as_int(loc.get("infrastructure"), 0) or 0
        mult = round(1.0 + infra_per_level * infra, 4)
        name = str(di.get("state_name") or loc.get("name") or f"State {sid}")
        # Strip Paradox control escapes if any.
        name = re.sub(r"(?:\x11[!A-Za-z0-9]?|\x12(?:[A-Z][A-Z0-9]{2})?|§[!A-Za-z0-9])", "", name).strip()
        rows.append({
            "state_id": sid,
            "name": name,
            "free_slots": max(0, free_slots),
            "infra_level": max(0, infra),
            "speed_multiplier": mult,
            "can_queue_civilian": can_civ,
            "can_queue_military": can_mil,
        })
    rows.sort(key=lambda r: (-r["speed_multiplier"], -r["free_slots"], r["state_id"]))
    return rows


def _simulate_build_schedule(
    *,
    total_months,
    switch_month,
    start_civ,
    start_mil,
    cg_pct,
    trade_other_civ,
    civ_daily_per_fac,
    mil_daily_per_fac,
    civ_cost,
    mil_cost,
):
    civ = float(start_civ)
    mil = float(start_mil)
    cum_mil_days = 0.0
    total_days = int(round(total_months * _DAYS_PER_MONTH))
    switch_day = int(round(switch_month * _DAYS_PER_MONTH))

    civ_slots = []
    mil_slots = []

    for day_idx in range(total_days):
        cum_mil_days += mil
        avail_civ = max(0.0, civ * (1.0 - cg_pct) - float(trade_other_civ))
        if avail_civ <= 1e-9:
            continue
        building_civ = day_idx < switch_day
        slots = civ_slots if building_civ else mil_slots
        cost = civ_cost if building_civ else mil_cost
        rate_per_fac = civ_daily_per_fac if building_civ else mil_daily_per_fac

        # Ensure enough active parallel slots for available factories (15 max per slot).
        needed_slots = max(1, int(math.ceil(avail_civ / _MAX_FACTORIES_PER_CONSTRUCTION_SLOT)))
        while len(slots) < needed_slots:
            slots.append(0.0)

        rem = avail_civ
        completed = 0
        next_slots = []
        for prog in slots:
            assigned = min(float(_MAX_FACTORIES_PER_CONSTRUCTION_SLOT), rem)
            rem = max(0.0, rem - assigned)
            if assigned > 0.0:
                prog += assigned * rate_per_fac
            while prog >= cost - 1e-9:
                completed += 1
                prog -= cost
            if prog > 1e-9:
                next_slots.append(prog)
        slots[:] = next_slots
        if completed:
            if building_civ:
                civ += completed
            else:
                mil += completed

    return {
        "switch_month": int(switch_month),
        "mil_at_war_start": int(round(mil)),
        "civ_at_war_start": int(round(civ)),
        "cumulative_mil_days": round(cum_mil_days, 1),
    }


def calculate_industrial_planner(state, *, params=None, game_root=None):
    """Simulate civilian-factory compounding vs civ->mil switch timing up to war date.

    Uses `hoi4_defines.get_hoi4_defines(game_root)` building base costs and
    infrastructure multiplier, plus live `construction.factory_allocation` and
    `construction.locations` to rank states and compare switch schedules.
    """
    st = state if isinstance(state, dict) else {}
    p = params if isinstance(params, dict) else {}
    bundle = hoi4_defines.get_hoi4_defines(game_root)
    buildings = bundle["buildings"]
    defines = bundle["defines"]

    civ_cost = float(buildings["industrial_complex"]["base_cost"])
    mil_cost = float(buildings["arms_factory"]["base_cost"])
    base_speed = float(defines["BASE_FACTORY_SPEED"])
    infra_per_level = float(defines.get("INFRA_CONSTRUCTION_PER_LEVEL", 0.2))

    start_dt = _extract_current_date(st)
    target_war_date_raw = p.get("target_war_date")
    if isinstance(target_war_date_raw, str) and _RE_ISO_DATE.match(target_war_date_raw.strip()):
        m = _RE_ISO_DATE.match(target_war_date_raw.strip())
        target_dt = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        cal_months = (target_dt.year - start_dt.year) * 12 + (target_dt.month - start_dt.month)
        if target_dt.day - start_dt.day >= 15:
            cal_months += 1
        elif target_dt.day - start_dt.day <= -15:
            cal_months -= 1
        total_months = max(1, cal_months)
    else:
        total_months = max(1, _as_int(p.get("months_until_war"), 36) or 36)
        target_dt = _add_months(start_dt, total_months)

    con = st.get("construction") if isinstance(st.get("construction"), dict) else {}
    prd = st.get("production") if isinstance(st.get("production"), dict) else {}
    fa = con.get("factory_allocation") if isinstance(con.get("factory_allocation"), dict) else {}
    fa_ok = fa.get("available") is True

    start_civ = _as_int(fa.get("effective_total") if fa_ok else None, None)
    if start_civ is None:
        start_civ = max(0, _as_int(con.get("civilian_factories"), 0) or 0)
    start_mil = _as_int(con.get("military_factories"), None)
    if start_mil is None:
        start_mil = max(0, _as_int(prd.get("military_factories"), 0) or 0)

    assumptions = []
    if p.get("consumer_goods_pct") is not None:
        cg_pct = max(0.0, min(0.95, float(p["consumer_goods_pct"])))
        cg_source = "params_override"
    elif fa_ok and start_civ > 0 and fa.get("consumer_goods") is not None:
        cg_pct = max(0.0, min(0.95, float(fa["consumer_goods"]) / float(start_civ)))
        cg_source = "factory_allocation"
    else:
        cg_pct = 0.25
        cg_source = "default_fallback_0.25"
        assumptions.append("consumer_goods_pct defaulted to 0.25 (factory_allocation unavailable).")

    if p.get("trade_and_other_civ") is not None:
        trade_other_civ = max(0, int(p["trade_and_other_civ"]))
    elif fa_ok:
        trade_other_civ = max(
            0,
            sum(
                _as_int(fa.get(k), 0) or 0
                for k in ("trade_imports", "special_projects", "licensed_production", "contract_payments")
            ),
        )
    else:
        trade_other_civ = 0

    inferred_civ_b, inferred_mil_b, matched_laws = _infer_law_construction_bonuses(st)
    if p.get("civ_speed_bonus") is not None:
        civ_bonus = float(p["civ_speed_bonus"])
        civ_bonus_src = "params_override"
    elif matched_laws:
        civ_bonus = inferred_civ_b
        civ_bonus_src = f"inferred_from_laws:{','.join(matched_laws)}"
    else:
        civ_bonus = 0.0
        civ_bonus_src = "default_0.0"
        assumptions.append("civ_speed_bonus set to 0.0 (no override or recognized economy/trade law).")

    if p.get("mil_speed_bonus") is not None:
        mil_bonus = float(p["mil_speed_bonus"])
        mil_bonus_src = "params_override"
    elif matched_laws:
        mil_bonus = inferred_mil_b
        mil_bonus_src = f"inferred_from_laws:{','.join(matched_laws)}"
    else:
        mil_bonus = 0.0
        mil_bonus_src = "default_0.0"
        assumptions.append("mil_speed_bonus set to 0.0 (no override or recognized economy/trade law).")

    build_states = _extract_build_states(st, infra_per_level)
    eligible_build_states = [
        r for r in build_states
        if r["free_slots"] > 0 and (r["can_queue_civilian"] or r["can_queue_military"])
    ]
    if eligible_build_states:
        total_free = sum(r["free_slots"] for r in eligible_build_states)
        avg_infra = sum(r["infra_level"] * r["free_slots"] for r in eligible_build_states) / float(total_free)
    else:
        avg_infra = 3.0
        assumptions.append("No buildable state locations with free slots found; assumed avg_infra=3.0.")
    avg_infra_mult = 1.0 + infra_per_level * avg_infra

    civ_daily_per_fac = max(0.2, base_speed * avg_infra_mult * max(0.1, 1.0 + civ_bonus))
    mil_daily_per_fac = max(0.2, base_speed * avg_infra_mult * max(0.1, 1.0 + mil_bonus))

    schedules = []
    for s in range(0, total_months + 1):
        sim = _simulate_build_schedule(
            total_months=total_months,
            switch_month=s,
            start_civ=start_civ,
            start_mil=start_mil,
            cg_pct=cg_pct,
            trade_other_civ=trade_other_civ,
            civ_daily_per_fac=civ_daily_per_fac,
            mil_daily_per_fac=mil_daily_per_fac,
            civ_cost=civ_cost,
            mil_cost=mil_cost,
        )
        sim["switch_date"] = _add_months(start_dt, s).isoformat()
        schedules.append(sim)

    best_mil_days = max(schedules, key=lambda x: (x["cumulative_mil_days"], x["mil_at_war_start"], -x["switch_month"]))
    best_peak_mils = max(schedules, key=lambda x: (x["mil_at_war_start"], x["cumulative_mil_days"], -x["switch_month"]))

    half_s = total_months // 2
    late_s = max(0, int(round(total_months * 0.75)))
    if late_s == total_months and total_months >= 2:
        late_s = total_months - 1
    by_s = {row["switch_month"]: row for row in schedules}

    comparison_tiers = [
        {"tier": "immediate_mil", **by_s[0]},
        {"tier": "optimal_mil_days", **best_mil_days},
        {"tier": "optimal_peak_mils", **best_peak_mils},
        {"tier": "halfway", **by_s[half_s]},
        {"tier": "late_switch", **by_s[late_s]},
    ]

    key_milestones = [
        {
            "id": "industrial_civ_to_mil_switch",
            "label": (
                f"Switch construction civ->mil (month {best_mil_days['switch_month']}, "
                f"est. {best_mil_days['mil_at_war_start']} mil at war)"
            ),
            "date": best_mil_days["switch_date"],
            "category": "economy",
        }
    ]

    return {
        "available": True,
        "defines_source": bundle["source"],
        "start_date": start_dt.isoformat(),
        "target_war_date": target_dt.isoformat(),
        "total_months": total_months,
        "initial_state": {
            "civ_total": start_civ,
            "mil_total": start_mil,
            "consumer_goods_pct": round(cg_pct, 4),
            "consumer_goods_source": cg_source,
            "trade_and_other_civ": trade_other_civ,
            "avg_infra": round(avg_infra, 2),
            "avg_infra_multiplier": round(avg_infra_mult, 3),
            "civ_speed_bonus": round(civ_bonus, 4),
            "civ_speed_bonus_source": civ_bonus_src,
            "mil_speed_bonus": round(mil_bonus, 4),
            "mil_speed_bonus_source": mil_bonus_src,
            "building_costs": {"industrial_complex": int(civ_cost), "arms_factory": int(mil_cost)},
        },
        "optimal_switch_for_mil_days": dict(best_mil_days),
        "optimal_switch_for_peak_mils": dict(best_peak_mils),
        "comparison_tiers": comparison_tiers,
        "top_build_states": (eligible_build_states or build_states)[:12],
        "assumptions": assumptions,
        "key_milestones": key_milestones,
    }


def _extract_resource_balances(state, line_required_by_res):
    prd = state.get("production") if isinstance(state, dict) else {}
    res_block = prd.get("resources") if isinstance(prd, dict) else {}
    entries = (res_block.get("entries") or res_block.get("resources") or []) if isinstance(res_block, dict) else []
    scale = _as_float((res_block or {}).get("fixed_scale"), _DEFAULT_SCALE) or _DEFAULT_SCALE
    balances = {}
    type_to_name = {}
    for row in entries:
        if not isinstance(row, dict):
            continue
        rname = row.get("name") or row.get("resource")
        if not isinstance(rname, str) or not rname:
            continue
        if row.get("type") is not None:
            type_to_name[row["type"]] = rname
        bal = _as_float(row.get("balance"), None)
        if bal is None and row.get("deficit") is not None:
            bal = -abs(_as_float(row.get("deficit"), 0.0) or 0.0)
        if bal is None and any(k in row for k in ("produced_raw", "imported_raw", "reserved_for_export_raw")):
            produced = (_as_float(row.get("produced_raw"), 0.0) or 0.0) / scale
            imported = (_as_float(row.get("imported_raw"), 0.0) or 0.0) / scale
            to_export = (_as_float(row.get("reserved_for_export_raw"), 0.0) or 0.0) / scale
            req = line_required_by_res.get(rname, 0.0)
            bal = produced + imported - to_export - req
        if bal is not None:
            balances[rname] = round(bal, 2)
    return balances, type_to_name


def calculate_trade_roi(state, *, params=None, game_root=None):
    """Evaluate resource import ROI, synthetic refinery payback, and surplus cancellations.

    Compares lost military factory equivalents from resource shortfalls against
    civilian factory costs of `production.trade.offers`, computes payback days for
    `synthetic_refinery` on rubber/oil deficits, and flags redundant contracts
    whose resource balance has >= 8 surplus.
    """
    st = state if isinstance(state, dict) else {}
    p = params if isinstance(params, dict) else {}
    bundle = hoi4_defines.get_hoi4_defines(game_root)
    buildings = bundle["buildings"]
    defines = bundle["defines"]

    refinery_cost_ic = float(buildings["synthetic_refinery"]["base_cost"])
    base_speed = float(defines["BASE_FACTORY_SPEED"])
    civ_daily_ic = max(0.5, _as_float(p.get("civ_daily_ic"), base_speed * 1.4) or (base_speed * 1.4))
    rubber_per_refinery = max(0.1, _as_float(p.get("refinery_rubber_per_building"), 3.0) or 3.0)
    oil_per_refinery = max(0.1, _as_float(p.get("refinery_oil_per_building"), 2.0) or 2.0)

    prd = st.get("production") if isinstance(st.get("production"), dict) else {}
    lines = [ln for ln in (prd.get("lines") or []) if isinstance(ln, dict)]
    trade = prd.get("trade") if isinstance(prd.get("trade"), dict) else {}
    offers = [o for o in (trade.get("offers") or []) if isinstance(o, dict)]
    contracts = [c for c in (trade.get("contracts") or []) if isinstance(c, dict)]

    # Aggregate line-level shortfalls, required amounts, and lost mil equivalents.
    line_shortfall_by_res = {}
    line_required_by_res = {}
    lost_mil_by_res = {}
    affected_lines_by_res = {}

    for idx, ln in enumerate(lines):
        ra = ln.get("resource_allocation")
        if not isinstance(ra, dict) or ra.get("available") is False:
            continue
        ra_scale = _as_float(ra.get("fixed_scale"), _DEFAULT_SCALE) or _DEFAULT_SCALE
        act_fac = max(0, _as_int(ln.get("active_factories"), _as_int(ln.get("requested_factories"), 0)) or 0)
        adj_raw = _as_float(ra.get("output_factor_adjustment_raw"), None)

        line_short_entries = []
        for re_item in (ra.get("entries") or []):
            if not isinstance(re_item, dict):
                continue
            rname = re_item.get("name") or re_item.get("resource")
            if not isinstance(rname, str) or not rname:
                continue
            req = max(0.0, (_as_float(re_item.get("required_raw"), 0.0) or 0.0) / ra_scale)
            sf = max(0.0, (_as_float(re_item.get("shortfall_raw"), 0.0) or 0.0) / ra_scale)
            if req > 0.0:
                line_required_by_res[rname] = line_required_by_res.get(rname, 0.0) + req
            if sf > 0.0:
                line_shortfall_by_res[rname] = line_shortfall_by_res.get(rname, 0.0) + sf
                ratio = min(1.0, sf / req) if req > 0.0 else 1.0
                line_short_entries.append((rname, sf, ratio))
                affected_lines_by_res.setdefault(rname, []).append(
                    {"line": _as_int(ln.get("line"), idx), "equipment": ln.get("equipment"), "shortfall": round(sf, 2)}
                )

        if line_short_entries and act_fac > 0:
            if adj_raw is not None and adj_raw < 0.0:
                total_line_lost = act_fac * min(1.0, abs(adj_raw) / ra_scale)
                weight_sum = sum(ratio for _, _, ratio in line_short_entries) or 1.0
                for rname, _, ratio in line_short_entries:
                    lost_mil_by_res[rname] = lost_mil_by_res.get(rname, 0.0) + total_line_lost * (ratio / weight_sum)
            else:
                for rname, _, ratio in line_short_entries:
                    lost_mil_by_res[rname] = lost_mil_by_res.get(rname, 0.0) + act_fac * ratio

    balances, type_to_name = _extract_resource_balances(st, line_required_by_res)

    # Determine target resource set to evaluate.
    filter_res = p.get("resources")
    if isinstance(filter_res, (list, tuple, set)):
        target_resources = [str(r) for r in filter_res if str(r)]
    else:
        seen = []
        for r in list(line_shortfall_by_res.keys()) + [
            r for r, b in balances.items() if b < 0.0
        ]:
            if r not in seen:
                seen.append(r)
        target_resources = seen

    resource_evaluations = []
    refinery_analyses = []

    for rname in target_resources:
        shortfall = line_shortfall_by_res.get(rname, 0.0)
        bal = balances.get(rname)
        if shortfall <= 0.0 and isinstance(bal, (int, float)) and bal < 0.0:
            shortfall = abs(bal)
        lost_mils = lost_mil_by_res.get(rname, 0.0)
        if lost_mils <= 0.0 and shortfall > 0.0:
            # Fallback when only country-level negative balance is present without line details.
            lost_mils = shortfall * 0.5

        matching_offers = [
            o for o in offers
            if str(o.get("resource") or "") == rname
            and (_as_int(o.get("maximum_units"), _as_int(o.get("suggested_units"), 8)) or 0) > 0
        ]
        best_offer = None
        if matching_offers:
            def _offer_sort_key(o):
                step = max(1, _as_int(o.get("unit_step"), _as_int(o.get("suggested_units"), 8)) or 8)
                max_u = max(0, _as_int(o.get("maximum_units"), step) or step)
                batches = max(1, int(math.ceil(max(0.1, shortfall) / float(step))))
                buy_u = min(max_u, batches * step) if max_u > 0 else 0
                sug_u = max(1, _as_int(o.get("suggested_units"), step) or step)
                sug_cost = max(1, _as_int(o.get("factory_cost_for_suggestion"), 1) or 1)
                cost_per_unit = sug_cost / float(sug_u)
                return (-min(buy_u, max(1, int(math.ceil(shortfall)))), cost_per_unit, _as_int(o.get("id"), 0) or 0)

            matching_offers.sort(key=_offer_sort_key)
            o0 = matching_offers[0]
            step = max(1, _as_int(o0.get("unit_step"), _as_int(o0.get("suggested_units"), 8)) or 8)
            max_u = max(0, _as_int(o0.get("maximum_units"), _as_int(o0.get("suggested_units"), step)) or step)
            batches = max(1, int(math.ceil(max(0.1, shortfall) / float(step)))) if shortfall > 0.0 else 1
            import_units = min(max_u, batches * step) if max_u > 0 else 0
            sug_u = max(1, _as_int(o0.get("suggested_units"), step) or step)
            sug_cost = max(1, _as_int(o0.get("factory_cost_for_suggestion"), 1) or 1)
            civ_cost = max(1, int(math.ceil((import_units / float(sug_u)) * sug_cost))) if import_units > 0 else 0
            coverage = min(1.0, import_units / max(1e-6, shortfall)) if shortfall > 0.0 else 1.0
            mil_saved = lost_mils * coverage
            mil_saved_per_civ = (mil_saved / float(civ_cost)) if civ_cost > 0 else 0.0

            if mil_saved_per_civ >= _VERDICT_IMPORT_THRESHOLD:
                verdict = "import_recommended"
            elif mil_saved_per_civ >= _VERDICT_MARGINAL_THRESHOLD:
                verdict = "marginal"
            else:
                verdict = "tolerate_deficit"

            best_offer = {
                "offer_id": o0.get("id"),
                "seller_tag": o0.get("seller_tag") or o0.get("country_tag"),
                "import_units": import_units,
                "civ_cost": civ_cost,
                "mil_saved": round(mil_saved, 2),
                "mil_saved_per_civ": round(mil_saved_per_civ, 3),
                "suggested_action": {
                    "operation": "trade.import",
                    "parameter": o0.get("id"),
                    "secondary": import_units,
                },
            }
        else:
            verdict = "no_offer_available" if shortfall > 0.0 else "no_deficit"
            mil_saved_per_civ = 0.0

        eval_row = {
            "resource": rname,
            "shortfall": round(shortfall, 2),
            "balance": bal,
            "lost_mil_equivalents": round(lost_mils, 2),
            "affected_lines": affected_lines_by_res.get(rname, []),
            "verdict": verdict,
            "best_offer": best_offer,
        }
        resource_evaluations.append(eval_row)

        if rname in ("rubber", "oil") and (shortfall > 0.0 or (isinstance(bal, (int, float)) and bal < 0.0)):
            out_per_bldg = rubber_per_refinery if rname == "rubber" else oil_per_refinery
            civ_saved = out_per_bldg / 8.0
            payback_days = round(refinery_cost_ic / (civ_saved * civ_daily_ic), 1)
            refinery_analyses.append({
                "resource": rname,
                "refinery_cost_ic": int(refinery_cost_ic),
                "output_per_building": out_per_bldg,
                "civ_saved_per_refinery": round(civ_saved, 3),
                "civ_daily_ic": round(civ_daily_ic, 2),
                "payback_days": payback_days,
                "vs_import_summary": (
                    f"1 synthetic_refinery ({int(refinery_cost_ic)} IC) yields {out_per_bldg} {rname} "
                    f"(saving {civ_saved:.3f} civ, payback ~{payback_days:.0f} days); "
                    "importing 8 units for 1 civ pays off immediately if trade routes are secure."
                ),
            })

    # Analyze existing contracts for (a) exporter trade-law shrinkage / under-allocation
    # and (b) redundant surplus over-import (precise trade.modify shrink vs full trade.cancel).
    contract_diag = analyze_trade_contracts(
        st,
        balances=balances,
        type_to_name=type_to_name,
        line_shortfall_by_res=line_shortfall_by_res,
    )

    return {
        "available": True,
        "defines_source": bundle["source"],
        "civ_daily_ic": round(civ_daily_ic, 2),
        "resource_evaluations": resource_evaluations,
        "refinery_roi": refinery_analyses,
        "cancel_candidates": contract_diag["cancel_candidates"],
        "modify_down_candidates": contract_diag["modify_down_candidates"],
        "shrunk_contracts": contract_diag["shrunk_contracts"],
    }


def analyze_trade_contracts(state, *, balances=None, type_to_name=None, line_shortfall_by_res=None):
    """Inspect active trade contracts for exporter trade-law shrinkage and redundant over-import."""
    st = state if isinstance(state, dict) else {}
    prd = st.get("production") if isinstance(st.get("production"), dict) else {}
    trade = prd.get("trade") if isinstance(prd.get("trade"), dict) else {}
    contracts = [c for c in (trade.get("contracts") or []) if isinstance(c, dict)]
    offers = [o for o in (trade.get("offers") or []) if isinstance(o, dict)]
    if not contracts:
        return {"cancel_candidates": [], "modify_down_candidates": [], "shrunk_contracts": []}

    if balances is None or type_to_name is None or line_shortfall_by_res is None:
        lines = [ln for ln in (prd.get("lines") or []) if isinstance(ln, dict)]
        req_by_res = {}
        sf_by_res = {}
        for ln in lines:
            ra = ln.get("resource_allocation")
            if not isinstance(ra, dict) or ra.get("available") is False:
                continue
            ra_scale = _as_float(ra.get("fixed_scale"), _DEFAULT_SCALE) or _DEFAULT_SCALE
            for re_item in (ra.get("entries") or []):
                if not isinstance(re_item, dict):
                    continue
                rname = re_item.get("name") or re_item.get("resource")
                if not isinstance(rname, str) or not rname:
                    continue
                req = max(0.0, (_as_float(re_item.get("required_raw"), 0.0) or 0.0) / ra_scale)
                sf = max(0.0, (_as_float(re_item.get("shortfall_raw"), 0.0) or 0.0) / ra_scale)
                if req > 0.0:
                    req_by_res[rname] = req_by_res.get(rname, 0.0) + req
                if sf > 0.0:
                    sf_by_res[rname] = sf_by_res.get(rname, 0.0) + sf
        calc_bal, calc_map = _extract_resource_balances(st, req_by_res)
        if balances is None:
            balances = calc_bal
        if type_to_name is None:
            type_to_name = calc_map
        if line_shortfall_by_res is None:
            line_shortfall_by_res = sf_by_res

    def _best_replacement_offer(res_name, exclude_seller_tag, needed_units):
        cands = [
            o for o in offers
            if str(o.get("resource") or "") == res_name
            and str(o.get("seller_tag") or o.get("country_tag") or "") != str(exclude_seller_tag or "")
            and (_as_int(o.get("maximum_units"), 0) or 0) > 0
            and (_as_int(o.get("unit_step"), 0) or 0) >= 1
        ]
        if not cands:
            return None
        cands.sort(
            key=lambda o: (
                0 if (_as_int(o.get("maximum_units"), 0) or 0) >= needed_units else 1,
                -(_as_int(o.get("maximum_units"), 0) or 0),
                _as_int(o.get("factory_cost_for_suggestion"), 99) or 99,
                _as_int(o.get("id"), 0) or 0,
            )
        )
        o0 = cands[0]
        step_o = max(1, _as_int(o0.get("unit_step"), 8) or 8)
        max_o = max(1, _as_int(o0.get("maximum_units"), step_o) or step_o)
        want_u = min(max_o, max(step_o, int(math.ceil(max(1, needed_units) / float(step_o))) * step_o))
        if want_u % step_o != 0 and want_u != max_o:
            want_u = max_o
        return {
            "offer_id": o0.get("id"),
            "seller_tag": o0.get("seller_tag") or o0.get("country_tag"),
            "maximum_units": max_o,
            "suggested_action": {
                "operation": "trade.import",
                "parameter": o0.get("id"),
                "secondary": want_u,
            },
        }

    cancel_candidates = []
    modify_down_candidates = []
    shrunk_contracts = []

    for c in contracts:
        cid = c.get("id")
        if cid is None:
            continue
        res = c.get("resource")
        if not res and c.get("resource_type") is not None:
            res = type_to_name.get(c["resource_type"])
        if not res:
            continue

        step_raw = c.get("unit_step")
        step = int(step_raw) if isinstance(step_raw, int) and step_raw >= 1 else 8
        req_fac = max(0, _as_int(c.get("requested_factories"), 0) or 0)
        alloc_fac = max(0, _as_int(c.get("allocated_factories"), req_fac) or 0)
        desired_raw = _as_float(c.get("desired_resource_raw"), None)
        desired_units = (
            int(round(desired_raw / _DEFAULT_SCALE))
            if (desired_raw is not None and desired_raw > 0.0)
            else (req_fac * step)
        )
        has_max_field = "maximum_units" in c and c.get("maximum_units") is not None
        max_units = max(0, _as_int(c.get("maximum_units"), 0) or 0) if has_max_field else None
        can_modify = (
            c.get("modify_available") is True
            and isinstance(step_raw, int)
            and step_raw >= 1
            and max_units is not None
            and max_units >= 1
        )
        can_cancel = c.get("cancel_available", True) is True

        # 1. Detect exporter trade-law shrinkage or under-allocated factory delivery.
        exporter_shrunk = (
            desired_units > 0
            and max_units is not None
            and max_units < desired_units
            and (max_units == 0 or (desired_units - max_units) >= max(2, step // 2))
        )
        factory_short = req_fac > 0 and "allocated_factories" in c and alloc_fac < req_fac
        if exporter_shrunk or factory_short:
            shortfall_units = max(0, desired_units - (max_units if max_units is not None else alloc_fac * step))
            if can_modify and max_units is not None and max_units >= step:
                reduced_units = (max_units // step) * step
                primary_action = {
                    "operation": "trade.modify",
                    "parameter": cid,
                    "secondary": reduced_units,
                }
                action_type = "modify_down_and_switch" if shortfall_units > 0 else "modify_down"
            elif can_cancel:
                reduced_units = 0
                primary_action = {
                    "operation": "trade.cancel",
                    "parameter": cid,
                    "secondary": 0,
                }
                action_type = "cancel_and_switch"
            else:
                reduced_units = 0
                primary_action = None
                action_type = "inspect_trade"

            replacement = _best_replacement_offer(res, c.get("seller_tag"), max(step, shortfall_units or desired_units))
            shrunk_contracts.append({
                "contract_id": cid,
                "resource": res,
                "seller_tag": c.get("seller_tag"),
                "desired_units": desired_units,
                "exporter_max_units": max_units,
                "requested_factories": req_fac,
                "allocated_factories": alloc_fac,
                "shortfall_units": shortfall_units,
                "action_type": action_type,
                "recommended_units": reduced_units,
                **({"suggested_action": primary_action} if primary_action else {}),
                **({"replacement_offer": replacement} if replacement else {}),
                "reason": (
                    "Exporter likely tightened trade law or lost resource states; "
                    f"contract requests {desired_units} {res} ({req_fac} civs) but exporter can now supply at most "
                    f"{max_units if max_units is not None else alloc_fac * step}."
                ),
            })

        # 2. Detect redundant over-import when current resource balance has >= 1 trade step surplus.
        bal = balances.get(res)
        if isinstance(bal, (int, float)) and bal >= float(step) and line_shortfall_by_res.get(res, 0.0) <= 0.0:
            reducible_steps = int(bal // step)
            reducible_units = reducible_steps * step
            can_shrink_cleanly = (
                can_modify
                and desired_units > step
                and reducible_units < desired_units
                and (desired_units - reducible_units) <= (max_units or 0)
            )
            if can_shrink_cleanly:
                new_units = max(step, ((desired_units - reducible_units) // step) * step)
                if new_units < desired_units and new_units <= (max_units or 0):
                    shrink_entry = {
                        "contract_id": cid,
                        "resource": res,
                        "seller_tag": c.get("seller_tag"),
                        "surplus": bal,
                        "desired_units": desired_units,
                        "recommended_units": new_units,
                        "civ_freed": max(1, (desired_units - new_units) // step),
                        "action_type": "modify",
                        "suggested_action": {
                            "operation": "trade.modify",
                            "parameter": cid,
                            "secondary": new_units,
                        },
                    }
                    modify_down_candidates.append(shrink_entry)
                    cancel_candidates.append(shrink_entry)
                    continue

            civ_freed = _as_int(c.get("allocated_factories"), _as_int(c.get("requested_factories"), 1)) or 1
            cancel_candidates.append({
                "contract_id": cid,
                "resource": res,
                "seller_tag": c.get("seller_tag"),
                "surplus": bal,
                "desired_units": desired_units,
                "recommended_units": 0,
                "civ_freed": civ_freed,
                "action_type": "cancel",
                "suggested_action": {
                    "operation": "trade.cancel",
                    "parameter": cid,
                    "secondary": 0,
                },
            })

    return {
        "cancel_candidates": cancel_candidates,
        "modify_down_candidates": modify_down_candidates,
        "shrunk_contracts": shrunk_contracts,
    }

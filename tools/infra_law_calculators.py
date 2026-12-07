"""Pure live-runtime infrastructure, conversion ROI, and law tradeoff calculators.

100% pure Python stdlib and live runtime memory (`data_source="live_runtime_memory"`):
never scans game files on disk (`game_root` is always ignored).

1. `calculate_infrastructure_and_conversion_roi`:
   - Module A: Per-state infrastructure upgrade ROI (construction speed break-even
     and +20%/level strategic resource amplification valued at 8 units = 1 CIV = 10,800 IC).
   - Module B: Civ-to-Mil conversion vs building new MILs over `[current_date .. target_war_date]`
     via day-by-day simulation across horizons and conversion start windows.
   - Module C: Multi-building slot priority across `arms_factory`, `industrial_complex`,
     `dockyard`, and `synthetic_refinery`.

2. `calculate_law_tradeoff_calculator`:
   - Module A: Trade law 3-dimensional ledger (effective CIVs, effective MILs, research
     slot-days, and extra import CIV penalty under live resource balances).
   - Module B: Conscription law timing (`days_until_manpower_exhaustion`, `latest_switch_date`)
     and premature `-10%` industrial penalty guard for `service_by_requirement`.
   - Module C: Economy law consumer-goods CIV payback and `tot_economic_mobilisation`
     `-3.0%` recruitable population manpower-wipeout audit.
"""

from datetime import date, timedelta
import math
import re

try:
    import hoi4_defines
except ImportError:  # pragma: no cover - package import fallback
    from . import hoi4_defines


_DEFAULT_SCALE = 100000.0
_DAYS_PER_MONTH = 30.0
_MAX_FACTORIES_PER_SLOT = 15
_INFRA_BASE_COST = 6000.0
_INFRA_PER_LEVEL = 0.20
_INFRA_MAX_LEVEL = 5
_CIV_COST = 10800.0
_MIL_COST = 7200.0
_DOCKYARD_COST = 6400.0
_REFINERY_COST = 14500.0
_CONV_BASE_COST = 4000.0
_CONV_WAR_ECON_COST = 2800.0  # -30% conversion discount under war_economy / tot_economic_mobilisation
_UNITS_PER_IMPORT_CIV = 8.0
_MOBILIZATION_LEAD_DAYS = 120  # BASE_MOBILIZATION_SPEED = 0.01 (~90-150 days ramp)
_RE_ISO_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
_RE_PARADOX_ESC = re.compile(r"(?:\x11[!A-Za-z0-9]?|\x12(?:[A-Z][A-Z0-9]{2})?|\xa7[!A-Za-z0-9])")

_BUILDING_BASE_COSTS = {
    "arms_factory": _MIL_COST,
    "industrial_complex": _CIV_COST,
    "dockyard": _DOCKYARD_COST,
    "synthetic_refinery": _REFINERY_COST,
    "infrastructure": _INFRA_BASE_COST,
}

_TRADE_LAWS = (
    {"name": "free_trade", "export_pct": 0.80, "output": 0.15, "build": 0.15, "research": 0.10},
    {"name": "export_focus", "export_pct": 0.50, "output": 0.10, "build": 0.10, "research": 0.05},
    {"name": "limited_exports", "export_pct": 0.25, "output": 0.05, "build": 0.05, "research": 0.01},
    {"name": "closed_economy", "export_pct": 0.00, "output": 0.00, "build": 0.00, "research": 0.00},
)
_TRADE_LAW_MAP = {row["name"]: row for row in _TRADE_LAWS}

_CONSCRIPTION_LAWS = (
    {"name": "disarmed_nation", "recruitable_pct": 0.010, "mil_output": 0.00, "build_speed": 0.00, "training_time": 0.00},
    {"name": "volunteer_only", "recruitable_pct": 0.015, "mil_output": 0.00, "build_speed": 0.00, "training_time": 0.00},
    {"name": "limited_conscription", "recruitable_pct": 0.025, "mil_output": 0.00, "build_speed": 0.00, "training_time": 0.00},
    {"name": "extensive_conscription", "recruitable_pct": 0.050, "mil_output": 0.00, "build_speed": 0.00, "training_time": 0.00},
    {"name": "service_by_requirement", "recruitable_pct": 0.100, "mil_output": -0.10, "build_speed": -0.10, "training_time": 0.10},
    {"name": "all_adults_serve", "recruitable_pct": 0.200, "mil_output": -0.30, "build_speed": -0.30, "training_time": 0.20},
    {"name": "scraping_the_barrel", "recruitable_pct": 0.250, "mil_output": -0.40, "build_speed": -0.40, "training_time": 0.25},
)
_CONSCRIPTION_LAW_MAP = {row["name"]: row for row in _CONSCRIPTION_LAWS}

_ECONOMY_LAWS = (
    {"name": "undisturbed_isolation", "cg": 0.50, "civ_speed": -0.50, "mil_speed": -0.50, "rec_pop_delta": 0.00, "conv_discount": 0.00},
    {"name": "isolation", "cg": 0.45, "civ_speed": -0.40, "mil_speed": -0.40, "rec_pop_delta": 0.00, "conv_discount": 0.00},
    {"name": "civilian_economy", "cg": 0.35, "civ_speed": -0.30, "mil_speed": -0.30, "rec_pop_delta": 0.00, "conv_discount": 0.00},
    {"name": "low_economic_mobilisation", "cg": 0.30, "civ_speed": 0.00, "mil_speed": -0.10, "rec_pop_delta": 0.00, "conv_discount": 0.00},
    {"name": "partial_economic_mobilisation", "cg": 0.25, "civ_speed": 0.00, "mil_speed": 0.10, "rec_pop_delta": 0.00, "conv_discount": 0.00},
    {"name": "war_economy", "cg": 0.20, "civ_speed": 0.00, "mil_speed": 0.20, "rec_pop_delta": 0.00, "conv_discount": 0.30},
    {"name": "tot_economic_mobilisation", "cg": 0.15, "civ_speed": 0.00, "mil_speed": 0.30, "rec_pop_delta": -0.03, "conv_discount": 0.30},
)
_ECONOMY_LAW_ALIASES = {"early_mobilization": "low_economic_mobilisation"}
_ECONOMY_LAW_MAP = {row["name"]: row for row in _ECONOMY_LAWS}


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
    return default if fv is None else int(round(fv))


def _clean_text(text):
    if not isinstance(text, str):
        return ""
    return _RE_PARADOX_ESC.sub("", text).strip()


def _parse_iso_date(val):
    if not isinstance(val, str):
        return None
    m = _RE_ISO_DATE.match(val.strip())
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def _add_months(dt, months):
    total_m = (dt.year * 12 + (dt.month - 1)) + int(months)
    y = total_m // 12
    m = (total_m % 12) + 1
    max_day = 28 if m == 2 else (30 if m in (4, 6, 9, 11) else 31)
    return date(y, m, min(dt.day, max_day))


def _extract_current_date(state):
    snap = _dict(state.get("snapshot"))
    d = _dict(_dict(snap.get("state")).get("date"))
    y, m, day = _as_int(d.get("year")), _as_int(d.get("month")), _as_int(d.get("day"))
    if y and m and day:
        try:
            return date(y, m, day)
        except ValueError:
            pass
    return date(1936, 1, 1)


def _extract_target_war_date(state, params, start_dt):
    explicit = _parse_iso_date(params.get("target_war_date"))
    if explicit is not None:
        return explicit, "params"

    war_entries = []
    sp = _dict(state.get("strategic_plan"))
    cur = _dict(sp.get("current_plan"))
    war_entries.extend(_list(cur.get("war_plan")))
    war_entries.extend(_list(state.get("war_plan")))

    dates = []
    for entry in war_entries:
        if isinstance(entry, dict):
            dt = _parse_iso_date(entry.get("not_before"))
            if dt is not None:
                dates.append(dt)
    if dates:
        return min(dates), "war_plan"
    return _add_months(start_dt, 24), "default_24_months"


def _extract_law_entries(state):
    pol = _dict(state.get("politics"))
    scale = _as_float(pol.get("fixed_scale"), _DEFAULT_SCALE) or _DEFAULT_SCALE
    laws = []
    for raw in _list(pol.get("laws")):
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("name") or "").strip().lower()
        canonical = _ECONOMY_LAW_ALIASES.get(name, name)
        pp_cost = _as_float(raw.get("pp_cost"), None)
        if pp_cost is None:
            pp_cost = _as_float(raw.get("cost"), None)
        if pp_cost is None and raw.get("cost_raw") is not None:
            pp_cost = (_as_float(raw.get("cost_raw"), 0.0) or 0.0) / scale
        laws.append({
            "id": _as_int(raw.get("id"), None),
            "name": name,
            "canonical": canonical,
            "group": str(raw.get("group") or "").strip().lower(),
            "installed": bool(raw.get("installed")),
            "can_select": bool(raw.get("can_select")),
            "allowed": raw.get("allowed") is not False,
            "pp_cost": 150.0 if pp_cost is None else pp_cost,
        })
    return laws


def _find_installed_law(laws, group_map, default_name):
    for row in laws:
        if row["installed"] and row["canonical"] in group_map:
            return row["canonical"]
    return default_name


def _extract_politics_scalars(state):
    pol = _dict(state.get("politics"))
    scale = _as_float(pol.get("fixed_scale"), _DEFAULT_SCALE) or _DEFAULT_SCALE

    pp = _as_float(pol.get("pp"), None)
    if pp is None and pol.get("political_power_raw") is not None:
        pp = (_as_float(pol.get("political_power_raw"), 0.0) or 0.0) / scale

    def _pct(pct_key, raw_key, default_val):
        v = _as_float(pol.get(pct_key), None)
        if v is not None:
            return v
        raw = _as_float(pol.get(raw_key), None)
        if raw is None:
            return default_val
        if abs(raw) <= 1.5:
            return raw * 100.0
        return raw / (scale / 100.0)

    return {
        "pp": 0.0 if pp is None else pp,
        "stability_pct": _pct("stability_pct", "stability_raw", 50.0),
        "war_support_pct": _pct("war_support_pct", "war_support_raw", 50.0),
    }


def _extract_factory_summary(state, installed_econ_name):
    con = _dict(state.get("construction"))
    prd = _dict(state.get("production"))
    fa = _dict(con.get("factory_allocation"))
    fa_ok = fa.get("available") is True

    civ_total = _as_int(fa.get("effective_total") if fa_ok else None, None)
    if civ_total is None:
        civ_total = _as_int(con.get("civilian_factories"), None)
    if civ_total is None:
        civ_total = 0

    mil_total = _as_int(con.get("military_factories"), None)
    if mil_total is None:
        mil_total = _as_int(prd.get("military_factories"), 0) or 0

    econ_cg = _ECONOMY_LAW_MAP.get(installed_econ_name, _ECONOMY_LAW_MAP["partial_economic_mobilisation"])["cg"]
    if fa_ok and civ_total > 0 and fa.get("consumer_goods") is not None:
        cg_pct = max(0.0, min(0.95, (_as_float(fa.get("consumer_goods"), 0.0) or 0.0) / float(civ_total)))
    else:
        cg_pct = econ_cg

    trade_imports = _as_int(fa.get("trade_imports"), 0) or 0 if fa_ok else 0
    trade_other = 0
    if fa_ok:
        trade_other = sum(
            max(0, _as_int(fa.get(k), 0) or 0)
            for k in ("trade_imports", "special_projects", "licensed_production", "contract_payments")
        )

    eff_civ = None
    if fa_ok and (fa.get("construction") is not None or fa.get("unallocated") is not None):
        eff_civ = max(0, (_as_int(fa.get("construction"), 0) or 0) + (_as_int(fa.get("unallocated"), 0) or 0))
    if eff_civ is None:
        eff_civ = _as_int(con.get("available_civilian_factories"), None)
    if eff_civ is None:
        eff_civ = max(0.0, civ_total * (1.0 - cg_pct) - trade_other)

    trade_exports = None
    if fa_ok:
        for key in ("trade_exports", "exports", "foreign_trade_civs"):
            if fa.get(key) is not None:
                trade_exports = max(0, _as_int(fa.get(key), 0) or 0)
                break

    return {
        "civ_total": max(0, civ_total),
        "mil_total": max(0, mil_total),
        "eff_civ": float(max(0.0, eff_civ)),
        "cg_pct": cg_pct,
        "trade_imports": trade_imports,
        "trade_other": trade_other,
        "trade_exports": trade_exports,
    }


def _extract_resource_ledger(state, cur_export_pct):
    """Extract live resource balances, deficits, and production/consumption per resource."""
    prd = _dict(state.get("production"))
    res_block = _dict(prd.get("resources"))
    scale = _as_float(res_block.get("fixed_scale"), _DEFAULT_SCALE) or _DEFAULT_SCALE

    line_req = {}
    line_shortfall = {}
    for ln in _list(prd.get("lines")):
        if not isinstance(ln, dict):
            continue
        ra = _dict(ln.get("resource_allocation"))
        if not ra or ra.get("available") is False:
            continue
        ra_scale = _as_float(ra.get("fixed_scale"), _DEFAULT_SCALE) or _DEFAULT_SCALE
        for item in _list(ra.get("entries")):
            if not isinstance(item, dict):
                continue
            rname = str(item.get("name") or item.get("resource") or "").strip().lower()
            if not rname:
                continue
            req = max(0.0, (_as_float(item.get("required_raw"), 0.0) or 0.0) / ra_scale)
            sf = max(0.0, (_as_float(item.get("shortfall_raw"), 0.0) or 0.0) / ra_scale)
            if req > 0.0:
                line_req[rname] = line_req.get(rname, 0.0) + req
            if sf > 0.0:
                line_shortfall[rname] = line_shortfall.get(rname, 0.0) + sf

    deficits = {}
    raw_deficits = _dict(prd.get("resource_deficits"))
    for k, v in raw_deficits.items():
        rname = str(k or "").strip().lower()
        fv = _as_float(v, None)
        if rname and fv is not None and fv != 0.0:
            deficits[rname] = abs(fv)

    entries = _list(res_block.get("entries") or res_block.get("resources"))
    ledger = {}
    for row in entries:
        if not isinstance(row, dict):
            continue
        rname = str(row.get("name") or row.get("resource") or "").strip().lower()
        if not rname:
            continue
        produced = _as_float(row.get("produced"), None)
        if produced is None and row.get("produced_raw") is not None:
            produced = (_as_float(row.get("produced_raw"), 0.0) or 0.0) / scale

        imported = _as_float(row.get("imported"), None)
        if imported is None and row.get("imported_raw") is not None:
            imported = (_as_float(row.get("imported_raw"), 0.0) or 0.0) / scale
        imported = max(0.0, imported or 0.0)

        exported = _as_float(row.get("reserved_for_export"), None)
        if exported is None and row.get("reserved_for_export_raw") is not None:
            exported = (_as_float(row.get("reserved_for_export_raw"), 0.0) or 0.0) / scale

        consumed = _as_float(row.get("consumed"), _as_float(row.get("needed"), line_req.get(rname)))
        bal = _as_float(row.get("balance"), None)
        if bal is None and row.get("deficit") is not None:
            bal = -abs(_as_float(row.get("deficit"), 0.0) or 0.0)

        if produced is not None and exported is None:
            exported = produced * cur_export_pct
        if bal is None and produced is not None:
            bal = produced + imported - (exported or 0.0) - (consumed or 0.0)
        if produced is None and bal is not None:
            # Infer domestic production when only balance + consumed are supplied.
            need = (consumed or 0.0) + max(0.0, bal) - imported
            produced = max(0.0, need / max(0.05, 1.0 - cur_export_pct))
            if exported is None:
                exported = produced * cur_export_pct
        if consumed is None and produced is not None and bal is not None:
            consumed = max(0.0, produced + imported - (exported or 0.0) - bal)

        if bal is not None and bal < 0.0:
            deficits[rname] = max(deficits.get(rname, 0.0), abs(bal))

        ledger[rname] = {
            "produced": round(max(0.0, produced or 0.0), 3),
            "imported": round(imported, 3),
            "exported": round(max(0.0, exported or 0.0), 3),
            "consumed": round(max(0.0, consumed or 0.0), 3),
            "balance": round(0.0 if bal is None else bal, 3),
        }

    for rname, sf in line_shortfall.items():
        deficits[rname] = max(deficits.get(rname, 0.0), sf)
        if rname not in ledger:
            req = line_req.get(rname, sf)
            ledger[rname] = {
                "produced": 0.0,
                "imported": 0.0,
                "exported": 0.0,
                "consumed": round(req, 3),
                "balance": round(-sf, 3),
            }

    for rname, dval in deficits.items():
        if rname not in ledger:
            ledger[rname] = {
                "produced": 0.0,
                "imported": 0.0,
                "exported": 0.0,
                "consumed": round(dval, 3),
                "balance": round(-dval, 3),
            }

    has_ledger = bool(raw_deficits or entries or line_req or line_shortfall)
    return ledger, deficits, has_ledger


def _parse_location_resources(loc, map_state_res):
    raw = loc.get("resources")
    if raw is None:
        raw = map_state_res
    out = {}
    if isinstance(raw, dict):
        for k, v in raw.items():
            rname = str(k or "").strip().lower()
            fv = _as_float(v, 0.0) or 0.0
            if rname and fv > 0.0:
                out[rname] = fv
    elif isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue
            rname = str(item.get("name") or item.get("resource") or "").strip().lower()
            fv = _as_float(item.get("amount") or item.get("produced") or item.get("value"), 0.0) or 0.0
            if rname and fv > 0.0:
                out[rname] = out.get(rname, 0.0) + fv
    return out


def _can_queue_building(loc, bname, building_types, construction):
    token = building_types.get(bname)
    if token is None:
        if bname == "industrial_complex":
            token = construction.get("civilian_type")
        elif bname == "arms_factory":
            token = construction.get("military_type")

    can_types = loc.get("can_queue_types")
    if isinstance(can_types, list):
        if bname in can_types:
            return True
        if token is not None and token in can_types:
            return True
        # When explicit token/name list exists and does not match, respect it unless tokens are unknown.
        if token is not None or any(isinstance(x, str) for x in can_types):
            return False

    if bname == "industrial_complex" and "can_queue_civilian" in loc:
        return bool(loc.get("can_queue_civilian"))
    if bname == "arms_factory" and "can_queue_military" in loc:
        return bool(loc.get("can_queue_military"))
    if bname == "dockyard" and "can_queue_dockyard" in loc:
        return bool(loc.get("can_queue_dockyard"))
    if bname == "infrastructure" and "can_queue_infrastructure" in loc:
        return bool(loc.get("can_queue_infrastructure"))
    return True


def _extract_live_locations(state):
    con = _dict(state.get("construction"))
    building_types = _dict(con.get("building_types"))
    map_states_res = {}
    for ms in _list(_dict(state.get("map")).get("states")):
        if isinstance(ms, dict) and ms.get("id") is not None and ms.get("resources") is not None:
            map_states_res[_as_int(ms.get("id"))] = ms.get("resources")

    rows = []
    for loc in _list(con.get("locations")):
        if not isinstance(loc, dict):
            continue
        sid = _as_int(loc.get("id"), None)
        if sid is None:
            continue
        di = _dict(loc.get("decision_info"))
        shared = _dict(di.get("shared_slots"))
        free_slots = _as_int(shared.get("free"), None)
        if free_slots is None:
            free_slots = _as_int(loc.get("shared_slots_free"), None)
        if free_slots is None:
            free_slots = _as_int(loc.get("free_slots"), 0) or 0

        infra = None
        for b in _list(di.get("buildings")):
            if isinstance(b, dict) and str(b.get("name") or "").lower() == "infrastructure":
                infra = _as_int(b.get("level"), 0)
                break
        if infra is None:
            infra = _as_int(loc.get("infrastructure"), 0) or 0
        infra = max(0, min(_INFRA_MAX_LEVEL, infra))

        name = _clean_text(str(di.get("state_name") or loc.get("name") or f"State {sid}")) or f"State {sid}"
        resources = _parse_location_resources(loc, map_states_res.get(sid))
        rows.append({
            "state_id": sid,
            "name": name,
            "infrastructure": infra,
            "free_slots": max(0, free_slots),
            "resources": resources,
            "can_queue_infra": _can_queue_building(loc, "infrastructure", building_types, con),
            "can_queue_by_type": {
                bname: _can_queue_building(loc, bname, building_types, con)
                for bname in ("arms_factory", "industrial_complex", "dockyard", "synthetic_refinery")
            },
            "raw_loc": loc,
        })
    return rows, building_types


def _simulate_conversion_schedule(
    *,
    total_days,
    convert_last_days,
    start_civ,
    start_mil,
    cg_pct,
    trade_other_civ,
    mil_daily_per_fac,
    new_mil_cost,
    conv_cost,
    min_civ_floor,
):
    """Day-by-day simulation of building new MILs then converting CIV->MIL in the final window."""
    civ = float(start_civ)
    mil = float(start_mil)
    cum_mil_days = 0.0
    switch_day = max(0, total_days - max(0, convert_last_days))
    new_mil_slots = []
    conv_slots = []
    mils_built_new = 0
    civs_converted = 0

    for day_idx in range(total_days):
        cum_mil_days += mil
        avail_civ = max(0.0, civ * (1.0 - cg_pct) - float(trade_other_civ))
        if avail_civ <= 1e-9:
            continue

        in_conv_window = (convert_last_days > 0) and (day_idx >= switch_day) and (civ > min_civ_floor)
        slots = conv_slots if in_conv_window else new_mil_slots
        cost = conv_cost if in_conv_window else new_mil_cost

        needed_slots = max(1, int(math.ceil(avail_civ / float(_MAX_FACTORIES_PER_SLOT))))
        while len(slots) < needed_slots:
            slots.append(0.0)

        rem = avail_civ
        completed = 0
        next_slots = []
        for prog in slots:
            assigned = min(float(_MAX_FACTORIES_PER_SLOT), rem)
            rem = max(0.0, rem - assigned)
            if assigned > 0.0:
                prog += assigned * mil_daily_per_fac
            while prog >= cost - 1e-9:
                completed += 1
                prog -= cost
            if prog > 1e-9:
                next_slots.append(prog)
        slots[:] = next_slots

        if completed:
            if in_conv_window:
                actual_conv = min(completed, max(0, int(civ) - min_civ_floor))
                civ -= actual_conv
                mil += actual_conv
                civs_converted += actual_conv
            else:
                mil += completed
                mils_built_new += completed

    return {
        "mil_at_war": int(round(mil)),
        "civ_at_war": int(round(civ)),
        "cumulative_mil_days": round(cum_mil_days, 1),
        "mils_built_new": mils_built_new,
        "civs_converted": civs_converted,
    }


def _evaluate_state_infra(loc_row, *, planned_cost, deficits, ledger, has_ledger, resource_weights, infra_token):
    sid = loc_row["state_id"]
    lvl = loc_row["infrastructure"]
    free_slots = loc_row["free_slots"]
    resources = loc_row["resources"]

    m0 = 1.0 + _INFRA_PER_LEVEL * lvl
    if lvl < _INFRA_MAX_LEVEL:
        m1 = 1.0 + _INFRA_PER_LEVEL * (lvl + 1)
        infra_ic_cost = _INFRA_BASE_COST / m0
        savings_per_building = planned_cost * (1.0 / m0 - 1.0 / m1)
        break_even_buildings = int(math.ceil((infra_ic_cost / savings_per_building) - 1e-9))
        worth_speed = free_slots >= break_even_buildings
        build_speed_ic_saved = free_slots * savings_per_building
    else:
        infra_ic_cost = 0.0
        savings_per_building = 0.0
        break_even_buildings = None
        worth_speed = False
        build_speed_ic_saved = 0.0

    eq_civs_saved = 0.0
    resource_deltas = {}
    for rname, base_res in resources.items():
        delta_res = (0.20 * base_res) if lvl < _INFRA_MAX_LEVEL else 0.0
        if rname in resource_weights:
            weight = float(resource_weights[rname])
        elif deficits.get(rname, 0.0) > 0.0:
            weight = 1.0
        elif has_ledger and ledger.get(rname, {}).get("balance", 0.0) >= 0.0:
            weight = 0.2
        else:
            weight = 1.0

        civ_equiv = (delta_res / _UNITS_PER_IMPORT_CIV) * weight
        eq_civs_saved += civ_equiv
        resource_deltas[rname] = {
            "base_units": round(base_res, 1),
            "delta_units": round(delta_res, 2),
            "weight": round(weight, 2),
            "equivalent_civs_saved": round(civ_equiv, 3),
        }

    resource_ic_equivalent = eq_civs_saved * _CIV_COST
    total_ic_return = build_speed_ic_saved + resource_ic_equivalent
    net_roi_ratio = (total_ic_return / infra_ic_cost) if infra_ic_cost > 0.0 else 0.0

    if lvl >= _INFRA_MAX_LEVEL:
        verdict = "build_factories_directly"
    elif resource_ic_equivalent >= infra_ic_cost or (net_roi_ratio >= 1.0 and resource_ic_equivalent > build_speed_ic_saved):
        verdict = "upgrade_infra_first_resource_jackpot"
    elif worth_speed:
        verdict = "upgrade_infra_first_build_slots"
    else:
        verdict = "build_factories_directly"

    row = {
        "state_id": sid,
        "name": loc_row["name"],
        "infrastructure": lvl,
        "free_slots": free_slots,
        "speed_multiplier": round(m0, 2),
        "infra_raw_cost_ic": int(_INFRA_BASE_COST),
        "infra_effective_cost_ic": round(infra_ic_cost, 1),
        "break_even_buildings": break_even_buildings,
        "worth_for_build_speed_alone": worth_speed,
        "build_speed_ic_saved": round(build_speed_ic_saved, 1),
        "resources": dict(resources),
        "resource_deltas": resource_deltas,
        "equivalent_civs_saved": round(eq_civs_saved, 3),
        "resource_ic_equivalent": round(resource_ic_equivalent, 1),
        "total_ic_return": round(total_ic_return, 1),
        "net_roi_ratio": round(net_roi_ratio, 3),
        "verdict": verdict,
        "can_queue_infra": loc_row["can_queue_infra"],
    }
    if verdict.startswith("upgrade_infra_first") and loc_row["can_queue_infra"] and infra_token is not None:
        row["ready_action"] = {
            "operation": "construction.queue",
            "parameter": sid,
            "secondary": infra_token,
            "building_type": "infrastructure",
        }
    return row


def calculate_infrastructure_and_conversion_roi(state, *, params=None, game_root=None):
    """Evaluate per-state infrastructure ROI, Civ->Mil conversion timing, and slot priority."""
    del game_root  # Strictly pure live runtime memory; never scan disk.
    st = _dict(state)
    p = _dict(params)

    # Ensure hoi4_defines pure in-memory constants remain referenced cleanly.
    _ = hoi4_defines.DEFAULT_BUILDINGS

    start_dt = _extract_current_date(st)
    target_dt, target_src = _extract_target_war_date(st, p, start_dt)
    total_days = max(1, (target_dt - start_dt).days)
    total_months = max(1, int(round(total_days / _DAYS_PER_MONTH)))

    planned_type = str(p.get("planned_building_type") or "arms_factory").strip().lower()
    if planned_type not in ("arms_factory", "industrial_complex", "dockyard"):
        planned_type = "arms_factory"
    planned_cost = _BUILDING_BASE_COSTS[planned_type]

    raw_weights = _dict(p.get("resource_weights"))
    resource_weights = {
        str(k).strip().lower(): _as_float(v, 1.0) or 0.0
        for k, v in raw_weights.items()
        if str(k).strip()
    }
    max_states = max(1, _as_int(p.get("max_states"), 10) or 10)

    laws = _extract_law_entries(st)
    installed_econ = _find_installed_law(laws, _ECONOMY_LAW_MAP, "partial_economic_mobilisation")
    installed_trade = _find_installed_law(laws, _TRADE_LAW_MAP, "export_focus")
    econ_info = _ECONOMY_LAW_MAP[installed_econ]
    trade_info = _TRADE_LAW_MAP[installed_trade]

    ledger, deficits, has_ledger = _extract_resource_ledger(st, trade_info["export_pct"])
    locations, building_types = _extract_live_locations(st)
    infra_token = building_types.get("infrastructure")

    # Module A: Per-State Infrastructure ROI
    state_rankings = [
        _evaluate_state_infra(
            loc,
            planned_cost=planned_cost,
            deficits=deficits,
            ledger=ledger,
            has_ledger=has_ledger,
            resource_weights=resource_weights,
            infra_token=infra_token,
        )
        for loc in locations
    ]
    state_rankings.sort(
        key=lambda r: (
            0 if r["verdict"].startswith("upgrade_infra_first") else 1,
            -r["net_roi_ratio"],
            -r["total_ic_return"],
            -r["free_slots"],
            r["state_id"],
        )
    )
    top_infra_states = state_rankings[:max_states]

    # Module B: Civ-to-Mil Conversion vs Building New MILs
    fac = _extract_factory_summary(st, installed_econ)
    start_civ = fac["civ_total"] if fac["civ_total"] > 0 else max(0, _as_int(p.get("civ_total"), 20) or 20)
    start_mil = fac["mil_total"] if fac["mil_total"] > 0 else max(0, _as_int(p.get("mil_total"), 10) or 10)
    cg_pct = fac["cg_pct"]
    trade_other = fac["trade_other"]

    buildable = [r for r in locations if r["free_slots"] > 0]
    if buildable:
        tot_free = sum(r["free_slots"] for r in buildable)
        avg_infra = sum(r["infrastructure"] * r["free_slots"] for r in buildable) / float(tot_free)
    else:
        avg_infra = 3.0
    avg_infra_mult = 1.0 + _INFRA_PER_LEVEL * avg_infra
    base_speed = float(hoi4_defines.DEFAULT_DEFINES.get("BASE_FACTORY_SPEED", 4.0))
    mil_speed_bonus = econ_info["mil_speed"] + trade_info["build"]
    mil_daily_per_fac = max(0.2, base_speed * avg_infra_mult * max(0.1, 1.0 + mil_speed_bonus))

    conv_discount = econ_info["conv_discount"]
    conv_cost = _as_float(p.get("conversion_cost_ic"), _CONV_BASE_COST * (1.0 - conv_discount))
    min_civ_floor = max(trade_other, 0)

    new_mil_only = _simulate_conversion_schedule(
        total_days=total_days,
        convert_last_days=0,
        start_civ=start_civ,
        start_mil=start_mil,
        cg_pct=cg_pct,
        trade_other_civ=trade_other,
        mil_daily_per_fac=mil_daily_per_fac,
        new_mil_cost=_MIL_COST,
        conv_cost=conv_cost,
        min_civ_floor=min_civ_floor,
    )

    convert_immediately = _simulate_conversion_schedule(
        total_days=total_days,
        convert_last_days=total_days,
        start_civ=start_civ,
        start_mil=start_mil,
        cg_pct=cg_pct,
        trade_other_civ=trade_other,
        mil_daily_per_fac=mil_daily_per_fac,
        new_mil_cost=_MIL_COST,
        conv_cost=conv_cost,
        min_civ_floor=min_civ_floor,
    )

    candidate_windows = [3, 6, 9, 12, 18]
    window_results = []
    for n_months in candidate_windows:
        eff_days = min(total_days, int(round(n_months * _DAYS_PER_MONTH)))
        sim = _simulate_conversion_schedule(
            total_days=total_days,
            convert_last_days=eff_days,
            start_civ=start_civ,
            start_mil=start_mil,
            cg_pct=cg_pct,
            trade_other_civ=trade_other,
            mil_daily_per_fac=mil_daily_per_fac,
            new_mil_cost=_MIL_COST,
            conv_cost=conv_cost,
            min_civ_floor=min_civ_floor,
        )
        window_results.append({
            "convert_last_months": n_months,
            "applicable": n_months <= total_months,
            "conversion_start_date": (target_dt - timedelta(days=eff_days)).isoformat(),
            **sim,
        })

    # Days needed for 1 preserved CIV to earn back the IC difference (new_mil_cost - conv_cost).
    ic_saved_by_conv = max(0.0, _MIL_COST - conv_cost)
    daily_ic_per_civ = max(0.05, (1.0 - cg_pct) * mil_daily_per_fac)
    civ_payback_days = round(ic_saved_by_conv / daily_ic_per_civ, 1)

    applicable_windows = [w for w in window_results if w["applicable"]] or window_results
    best_window = max(
        applicable_windows,
        key=lambda w: (w["cumulative_mil_days"], w["mil_at_war"], w["civ_at_war"], -w["convert_last_months"]),
    )

    # Optimal start months before war (if converting outperforms pure new_mil_only)
    if best_window["cumulative_mil_days"] > new_mil_only["cumulative_mil_days"]:
        optimal_months = best_window["convert_last_months"]
    else:
        optimal_months = 0

    warnings = []
    if total_months > 24:
        warnings.append(
            f"Long horizon ({total_months} months > 24m; CIV payback ~{int(round(civ_payback_days))} days): "
            "early Civ->Mil conversion destroys long-term CIV compounding base. Keep CIVs and build new MILs now; "
            "defer conversion until the final pre-war window."
        )

    convert_now_winner = (
        "convert_civ_to_mil"
        if (total_days <= civ_payback_days or total_months <= optimal_months)
        and convert_immediately["cumulative_mil_days"] > new_mil_only["cumulative_mil_days"]
        and convert_immediately["mil_at_war"] >= new_mil_only["mil_at_war"]
        else "build_new_mils"
    )
    if total_months > 24:
        recommended_strategy = "keep_civs_and_build_new_mils"
    elif convert_now_winner == "convert_civ_to_mil":
        recommended_strategy = "convert_civ_to_mil_now"
    else:
        recommended_strategy = "build_new_mils_until_conversion_window"

    conversion_vs_new_mil = {
        "installed_economy_law": installed_econ,
        "installed_trade_law": installed_trade,
        "start_civ": start_civ,
        "start_mil": start_mil,
        "new_mil_cost_ic": int(_MIL_COST),
        "conversion_cost_ic": int(round(conv_cost)),
        "conversion_discount_pct": round(conv_discount * 100.0, 1),
        "mil_daily_ic_per_factory": round(mil_daily_per_fac, 3),
        "civ_vs_conversion_payback_days": civ_payback_days,
        "new_mil_only": new_mil_only,
        "convert_immediately": convert_immediately,
        "convert_last_N_months": window_results,
        "optimal_conversion_start_months_before_war": optimal_months,
        "optimal_conversion_start_date": (
            (target_dt - timedelta(days=int(round(optimal_months * _DAYS_PER_MONTH)))).isoformat()
            if optimal_months > 0 else None
        ),
        "convert_now_vs_new_mil": {
            "winner": convert_now_winner,
            "delta_mil_at_war": convert_immediately["mil_at_war"] - new_mil_only["mil_at_war"],
            "delta_cumulative_mil_days": round(
                convert_immediately["cumulative_mil_days"] - new_mil_only["cumulative_mil_days"], 1
            ),
            "delta_civ_at_war": convert_immediately["civ_at_war"] - new_mil_only["civ_at_war"],
        },
        "recommended_strategy": recommended_strategy,
        "warnings": warnings,
    }

    # Module C: Multi-Building Slot Priority
    slot_priority = {}
    for btype in ("arms_factory", "industrial_complex", "dockyard", "synthetic_refinery"):
        bcost = _BUILDING_BASE_COSTS[btype]
        btoken = building_types.get(btype)
        if btoken is None and btype == "industrial_complex":
            btoken = _dict(st.get("construction")).get("civilian_type")
        elif btoken is None and btype == "arms_factory":
            btoken = _dict(st.get("construction")).get("military_type")

        eligible = [
            loc for loc in locations
            if loc["free_slots"] > 0 and loc["can_queue_by_type"].get(btype, True)
        ]
        eligible.sort(key=lambda r: (-r["infrastructure"], -r["free_slots"], r["state_id"]))
        top_list = []
        for loc in eligible[:max_states]:
            mult = 1.0 + _INFRA_PER_LEVEL * loc["infrastructure"]
            item = {
                "state_id": loc["state_id"],
                "name": loc["name"],
                "infrastructure": loc["infrastructure"],
                "speed_multiplier": round(mult, 2),
                "free_slots": loc["free_slots"],
                "effective_cost_ic": round(bcost / mult, 1),
            }
            if btoken is not None:
                item["ready_action"] = {
                    "operation": "construction.queue",
                    "parameter": loc["state_id"],
                    "secondary": btoken,
                    "building_type": btype,
                }
            top_list.append(item)
        slot_priority[btype] = {
            "base_cost_ic": int(bcost),
            "eligible_state_count": len(eligible),
            "top_states": top_list,
        }

    return {
        "available": True,
        "data_source": "live_runtime_memory",
        "start_date": start_dt.isoformat(),
        "target_war_date": target_dt.isoformat(),
        "target_war_date_source": target_src,
        "horizon_days": total_days,
        "horizon_months": total_months,
        "planned_building_type": planned_type,
        "resource_deficits_detected": {k: round(v, 2) for k, v in sorted(deficits.items())},
        "state_infra_rankings": top_infra_states,
        "conversion_vs_new_mil": conversion_vs_new_mil,
        "multi_building_slot_priority": slot_priority,
    }


def _build_law_action(law_row):
    if law_row is None or law_row.get("id") is None:
        return None
    if not law_row.get("can_select") or law_row.get("installed"):
        return None
    return {
        "operation": "politics.select_law",
        "parameter": law_row["id"],
        "secondary": 0,
        "law_name": law_row["name"],
        "pp_cost": law_row["pp_cost"],
    }


def _evaluate_trade_laws(laws, law_by_canon, fac, ledger, research_slots, foreign_export_civs, pp_avail):
    cur_name = _find_installed_law(laws, _TRADE_LAW_MAP, "export_focus")
    cur_law = _TRADE_LAW_MAP[cur_name]
    eff_civ = fac["eff_civ"]
    mil_total = float(fac["mil_total"])

    comparisons = []
    for cand in _TRADE_LAWS:
        cname = cand["name"]
        delta_exp = cand["export_pct"] - cur_law["export_pct"]
        delta_out = cand["output"] - cur_law["output"]
        delta_bld = cand["build"] - cur_law["build"]
        delta_res = cand["research"] - cur_law["research"]

        extra_import_civs = 0
        recovered_import_civs = 0
        resource_impacts = {}

        for rname, rinfo in sorted(ledger.items()):
            prod = rinfo["produced"]
            bal = rinfo["balance"]
            imp = rinfo["imported"]
            cur_def = max(0.0, -bal)
            delta_exported = delta_exp * prod
            proj_bal = bal - delta_exported
            proj_def = max(0.0, -proj_bal)

            if delta_exp > 0.0:
                new_def = max(0.0, proj_def - cur_def)
                add_civs = int(math.ceil(new_def / _UNITS_PER_IMPORT_CIV)) if new_def > 1e-6 else 0
                extra_import_civs += add_civs
            elif delta_exp < 0.0:
                # Lowering export % reduces existing deficits or frees current import CIVs.
                freed_units = min(imp, abs(delta_exported))
                rec_civs = int(freed_units // _UNITS_PER_IMPORT_CIV)
                recovered_import_civs += rec_civs
                add_civs = 0
            else:
                add_civs = 0

            resource_impacts[rname] = {
                "current_balance": round(bal, 2),
                "projected_balance": round(proj_bal, 2),
                "extra_import_civs": add_civs,
            }

        export_civ_loss = 0.0
        if cname == "closed_economy" and cur_law["export_pct"] > 0.0:
            export_civ_loss = float(foreign_export_civs)
        elif delta_exp < 0.0 and cur_law["export_pct"] > 0.0:
            export_civ_loss = float(foreign_export_civs) * abs(delta_exp) / cur_law["export_pct"]

        net_civ_change = eff_civ * delta_bld - float(extra_import_civs) + float(recovered_import_civs) - export_civ_loss
        net_mil_change = mil_total * delta_out
        slot_days_gained = float(research_slots) * delta_res * 365.0

        # If extra imports exceed available civilian factories, unmet deficits directly throttle MIL lines.
        unpayable_imports = max(0.0, float(extra_import_civs) - eff_civ)
        score = net_civ_change + net_mil_change + (slot_days_gained / 365.0) * 1.25 - unpayable_imports * 2.0

        meta = law_by_canon.get(cname)
        comparisons.append({
            "law": cname,
            "is_installed": cname == cur_name,
            "can_select": bool(meta["can_select"]) if meta else None,
            "pp_cost": meta["pp_cost"] if meta else 150.0,
            "export_pct": cand["export_pct"],
            "delta_output_pct": round(delta_out * 100.0, 1),
            "delta_build_speed_pct": round(delta_bld * 100.0, 1),
            "delta_research_speed_pct": round(delta_res * 100.0, 1),
            "extra_import_civs": extra_import_civs,
            "recovered_import_civs": recovered_import_civs,
            "foreign_export_civ_loss": round(export_civ_loss, 2),
            "net_effective_civ_change": round(net_civ_change, 2),
            "net_effective_mil_change": round(net_mil_change, 2),
            "research_slot_days_gained_per_year": round(slot_days_gained, 1),
            "unpayable_import_civs": round(unpayable_imports, 2),
            "composite_score": round(score, 3),
            "resource_impacts": resource_impacts,
        })

    # Prefer selectable laws or installed law when picking recommendation.
    eligible = [
        row for row in comparisons
        if row["is_installed"] or row["can_select"] is True or (row["can_select"] is None)
    ]
    best = max(eligible or comparisons, key=lambda r: (r["composite_score"], 1 if r["is_installed"] else 0))

    rec_name = best["law"]
    rec_meta = law_by_canon.get(rec_name)
    ready_action = None
    if rec_name != cur_name and rec_meta and rec_meta["can_select"] and pp_avail >= rec_meta["pp_cost"]:
        ready_action = _build_law_action(rec_meta)

    return {
        "installed_trade_law": cur_name,
        "recommended_trade_law": rec_name,
        "foreign_resource_export_civs": foreign_export_civs,
        "research_slot_count": research_slots,
        "trade_law_comparison": comparisons,
        "ready_action": ready_action,
    }


def _infer_at_war_and_divisions(state):
    snap_state = _dict(_dict(state.get("snapshot")).get("state"))
    dip = _dict(state.get("diplomacy"))
    pol = _dict(state.get("politics"))
    pol_dip = _dict(pol.get("diplomacy"))
    mil = _dict(state.get("military"))

    has_pol_war = any(
        isinstance(t, dict) and t.get("at_war") is True
        for t in _list(pol_dip.get("targets"))
    )
    at_war = bool(
        snap_state.get("at_war")
        or pol.get("at_war")
        or _list(dip.get("wars"))
        or has_pol_war
        or _dict(mil.get("war_context")).get("at_war") is True
        or bool(_list(mil.get("battles")))
    )
    land = _dict(mil.get("land"))
    div_count = _as_int(land.get("unit_count"), None)
    if div_count is None and isinstance(land.get("units"), list):
        div_count = len(land["units"])
    if div_count is None and isinstance(mil.get("units"), list):
        div_count = len(mil["units"])
    if div_count is None:
        div_count = _as_int(mil.get("division_count"), None)
    if div_count is None:
        div_count = _as_int(snap_state.get("division_count"), 0) or 0
    return at_war, max(0, div_count)


def _evaluate_conscription(state, params, laws, law_by_canon, fac, current_dt, pp_avail):
    cur_name = _find_installed_law(laws, _CONSCRIPTION_LAW_MAP, "volunteer_only")
    cur_law = _CONSCRIPTION_LAW_MAP[cur_name]

    trn = _dict(_dict(state.get("military")).get("training"))
    free_mp = _as_float(trn.get("free_manpower"), None)
    if free_mp is None:
        free_mp = _as_float(_dict(state.get("politics")).get("manpower"), 0.0) or 0.0
    free_mp = max(0.0, free_mp)
    queued_mp = max(0.0, _as_float(trn.get("queued_manpower"), 0.0) or 0.0)

    templates = [t for t in _list(trn.get("templates")) if isinstance(t, dict)]
    mp_per_div = 10000.0
    if templates:
        mp_per_div = max(1000.0, _as_float(templates[0].get("required_manpower") or templates[0].get("manpower"), 10000.0) or 10000.0)

    target_divs = max(0, _as_int(params.get("target_divisions_to_raise"), 0) or 0)
    planned_training_mp = float(target_divs) * mp_per_div

    at_war, div_count = _infer_at_war_and_divisions(state)
    if params.get("monthly_manpower_burn") is not None:
        monthly_burn = max(0.0, _as_float(params.get("monthly_manpower_burn"), 0.0) or 0.0)
        burn_source = "params"
    elif at_war:
        monthly_burn = float(max(1, div_count)) * 3000.0 if div_count > 0 else 15000.0
        burn_source = "inferred_wartime"
    elif target_divs > 0:
        monthly_burn = planned_training_mp / 3.0
        burn_source = "inferred_peacetime_expansion"
    else:
        monthly_burn = 0.0
        burn_source = "peacetime_zero_burn"

    eff_free_mp = max(0.0, free_mp - planned_training_mp)
    daily_burn = monthly_burn / _DAYS_PER_MONTH
    if daily_burn > 1e-6:
        days_exhaustion = int(round(eff_free_mp / daily_burn))
        switch_in_days = max(0, days_exhaustion - _MOBILIZATION_LEAD_DAYS)
        latest_switch_date = (current_dt + timedelta(days=switch_in_days)).isoformat()
    else:
        days_exhaustion = None
        latest_switch_date = None

    service_law_meta = law_by_canon.get("service_by_requirement")
    ample_manpower = (days_exhaustion is None and eff_free_mp >= 50000.0) or (
        days_exhaustion is not None and days_exhaustion > 180
    )

    warnings = []
    premature_penalty_warning = None
    if ample_manpower and cur_name in ("disarmed_nation", "volunteer_only", "limited_conscription", "extensive_conscription"):
        lost_mil = round(fac["mil_total"] * 0.10, 2)
        lost_civ = round(fac["eff_civ"] * 0.10, 2)
        premature_penalty_warning = (
            f"Do NOT switch prematurely to service_by_requirement: free_manpower ({int(free_mp):,}) is ample "
            f"({f'{days_exhaustion}d until exhaustion' if days_exhaustion is not None else 'no active burn'}). "
            f"Switching early wastes -10% factory output (~-{lost_mil} MIL), -10% build speed (~-{lost_civ} CIV), "
            "and +10% training time unnecessarily."
        )
        warnings.append(premature_penalty_warning)

    tiers = []
    for row in _CONSCRIPTION_LAWS:
        meta = law_by_canon.get(row["name"])
        tiers.append({
            "law": row["name"],
            "recruitable_pct": round(row["recruitable_pct"] * 100.0, 2),
            "mil_output_penalty_pct": round(row["mil_output"] * 100.0, 1),
            "build_speed_penalty_pct": round(row["build_speed"] * 100.0, 1),
            "training_time_penalty_pct": round(row["training_time"] * 100.0, 1),
            "is_installed": row["name"] == cur_name,
            "can_select": bool(meta["can_select"]) if meta else None,
            "pp_cost": meta["pp_cost"] if meta else 150.0,
        })

    need_upgrade_soon = (days_exhaustion is not None and days_exhaustion <= _MOBILIZATION_LEAD_DAYS + 30) or eff_free_mp < 20000.0
    recommended_law = cur_name
    ready_action = None
    if need_upgrade_soon:
        cur_idx = next((i for i, r in enumerate(_CONSCRIPTION_LAWS) if r["name"] == cur_name), 1)
        for cand in _CONSCRIPTION_LAWS[cur_idx + 1:]:
            meta = law_by_canon.get(cand["name"])
            # Prefer penalty-free extensive_conscription first; only take service_by_requirement when urgent.
            if meta is None or meta["can_select"]:
                recommended_law = cand["name"]
                if meta and meta["can_select"] and pp_avail >= meta["pp_cost"]:
                    ready_action = _build_law_action(meta)
                break

    return {
        "installed_conscription_law": cur_name,
        "installed_recruitable_pct": round(cur_law["recruitable_pct"] * 100.0, 2),
        "free_manpower": int(round(free_mp)),
        "queued_manpower": int(round(queued_mp)),
        "planned_training_divisions": target_divs,
        "planned_training_manpower": int(round(planned_training_mp)),
        "effective_free_manpower": int(round(eff_free_mp)),
        "monthly_manpower_burn": round(monthly_burn, 1),
        "burn_source": burn_source,
        "days_until_manpower_exhaustion": days_exhaustion,
        "mobilization_lead_days": _MOBILIZATION_LEAD_DAYS,
        "latest_switch_date": latest_switch_date,
        "ample_manpower": ample_manpower,
        "premature_service_by_requirement_warning": premature_penalty_warning,
        "service_by_requirement_selectable": bool(service_law_meta["can_select"]) if service_law_meta else False,
        "recommended_conscription_law": recommended_law,
        "tiers": tiers,
        "warnings": warnings,
        "ready_action": ready_action,
    }


def _has_women_in_workforce(state):
    pol = _dict(state.get("politics"))
    for src_key in ("ideas", "laws", "decisions"):
        for item in _list(pol.get(src_key)):
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or item.get("key") or "").strip().lower()
            if "women_in_the_workforce" in name and (item.get("installed") or item.get("active")):
                return True
    return False


def _evaluate_economy_laws(state, laws, law_by_canon, fac, conscription_info, pp_avail):
    cur_name = _find_installed_law(laws, _ECONOMY_LAW_MAP, "civilian_economy")
    cur_law = _ECONOMY_LAW_MAP[cur_name]
    cur_idx = next((i for i, r in enumerate(_ECONOMY_LAWS) if r["name"] == cur_name), 2)

    cur_conscr_pct = conscription_info["installed_recruitable_pct"] / 100.0
    women_active = _has_women_in_workforce(state)
    civ_total = float(fac["civ_total"])
    daily_pp_base = float(hoi4_defines.DEFAULT_DEFINES.get("BASE_POLITICAL_POWER_INCREASE", 2.0))

    tiers = []
    warnings = []
    tot_audit = None

    for idx, cand in enumerate(_ECONOMY_LAWS):
        if idx <= cur_idx and cand["name"] != cur_name:
            continue
        cname = cand["name"]
        delta_cg = cur_law["cg"] - cand["cg"]
        civs_freed = max(0.0, civ_total * delta_cg)
        meta = law_by_canon.get(cname)
        pp_cost = meta["pp_cost"] if meta else 150.0

        pp_days = round(pp_cost / daily_pp_base, 1)
        ic_payback_days = (
            round(_CIV_COST / max(0.5, civs_freed * 4.0 * 1.4), 1)
            if civs_freed > 0.0 else None
        )

        row = {
            "law": cname,
            "is_installed": cname == cur_name,
            "can_select": bool(meta["can_select"]) if meta else None,
            "pp_cost": pp_cost,
            "consumer_goods_pct": round(cand["cg"] * 100.0, 1),
            "delta_consumer_goods_pct": round(-delta_cg * 100.0, 1),
            "civs_freed": round(civs_freed, 2),
            "mil_speed_bonus_pct": round(cand["mil_speed"] * 100.0, 1),
            "pp_accumulation_days": pp_days,
            "ic_payback_days": ic_payback_days,
            "recruitable_pop_delta_pct": round(cand["rec_pop_delta"] * 100.0, 1),
        }

        if cname == "tot_economic_mobilisation":
            eff_rec_after = cur_conscr_pct + (0.03 if women_active else 0.0) + cand["rec_pop_delta"]
            wipeout_risk = eff_rec_after <= 0.0001
            tight_risk = (not wipeout_risk) and eff_rec_after < 0.02 and conscription_info["free_manpower"] < 100000
            tot_audit = {
                "current_conscription_law": conscription_info["installed_conscription_law"],
                "current_recruitable_pct": round(cur_conscr_pct * 100.0, 2),
                "women_in_the_workforce_active": women_active,
                "tot_mob_penalty_pct": -3.0,
                "projected_recruitable_pct": round(max(0.0, eff_rec_after) * 100.0, 2),
                "manpower_wipeout_risk": wipeout_risk,
                "safe_for_manpower": not wipeout_risk and not tight_risk,
                "mitigation": (
                    "Switch to extensive_conscription (5.0%) or enact Women in the Workforce (+3.0%) "
                    "before selecting tot_economic_mobilisation."
                    if wipeout_risk else "Sufficient conscription headroom to absorb -3.0% recruitable pop."
                ),
            }
            row["total_mobilization_audit"] = tot_audit
            if wipeout_risk:
                # Check if Women in the Workforce decision is currently selectable for a chained combo!
                women_dec = next(
                    (
                        d for d in _list(_dict(_dict(state.get("politics")).get("decisions")).get("decisions"))
                        if isinstance(d, dict) and "women_in_the_workforce" in str(d.get("key") or "").lower()
                        and d.get("can_select") is True
                    ),
                    None,
                )
                if women_dec:
                    tot_audit["chained_women_decision"] = {
                        "decision_id": women_dec.get("id"),
                        "decision_key": women_dec.get("key"),
                        "sequence": [
                            {"operation": "decisions.select", "parameter": women_dec.get("id"), "secondary": 0},
                            {"operation": "politics.select_law", "parameter": meta["id"] if meta else 0, "secondary": 0},
                        ],
                        "note": "Enact Women in the Workforce (+3.0% recruitable pop) first to cancel Total Mob -3.0% penalty cleanly!",
                    }
                warnings.append(
                    f"MANPOWER WIPEOUT RISK: tot_economic_mobilisation applies -3.0% recruitable population; "
                    f"under {conscription_info['installed_conscription_law']} ({cur_conscr_pct * 100:.1f}%), "
                    "effective recruitable population drops to 0.0% and zeroes your manpower!"
                )

        tiers.append(row)

    # Pick best safe selectable upgrade
    safe_upgrades = []
    for row in tiers:
        if row["is_installed"] or row["can_select"] is False:
            continue
        if row["law"] == "tot_economic_mobilisation" and tot_audit and tot_audit["manpower_wipeout_risk"]:
            continue
        safe_upgrades.append(row)

    recommended = None
    ready_action = None
    if safe_upgrades:
        recommended = max(
            safe_upgrades,
            key=lambda r: (r["civs_freed"], r["mil_speed_bonus_pct"], -r["pp_cost"]),
        )
        rec_meta = law_by_canon.get(recommended["law"])
        if rec_meta and rec_meta["can_select"] and pp_avail >= rec_meta["pp_cost"]:
            ready_action = _build_law_action(rec_meta)

    return {
        "installed_economy_law": cur_name,
        "installed_consumer_goods_pct": round(cur_law["cg"] * 100.0, 1),
        "civ_total": fac["civ_total"],
        "tier_comparisons": tiers,
        "total_mobilization_manpower_audit": tot_audit,
        "recommended_economy_law": recommended["law"] if recommended else cur_name,
        "warnings": warnings,
        "ready_action": ready_action,
    }


def calculate_law_tradeoff_calculator(state, *, params=None, game_root=None):
    """Evaluate Trade, Conscription, and Economy law tradeoffs from live runtime state."""
    del game_root  # Strictly pure live runtime memory; never scan disk.
    st = _dict(state)
    p = _dict(params)

    current_dt = _extract_current_date(st)
    pol_scalars = _extract_politics_scalars(st)
    laws = _extract_law_entries(st)
    law_by_canon = {row["canonical"]: row for row in laws if row["canonical"]}

    installed_econ = _find_installed_law(laws, _ECONOMY_LAW_MAP, "partial_economic_mobilisation")
    installed_trade = _find_installed_law(laws, _TRADE_LAW_MAP, "export_focus")
    trade_info = _TRADE_LAW_MAP[installed_trade]

    fac = _extract_factory_summary(st, installed_econ)
    ledger, _, _ = _extract_resource_ledger(st, trade_info["export_pct"])

    res_block = _dict(st.get("research"))
    research_slots = _as_int(res_block.get("slot_count"), None)
    if research_slots is None:
        research_slots = len(_list(res_block.get("slots"))) or 3

    if p.get("foreign_resource_export_civs") is not None:
        foreign_export_civs = max(0, _as_int(p.get("foreign_resource_export_civs"), 0) or 0)
    elif fac["trade_exports"] is not None:
        foreign_export_civs = fac["trade_exports"]
    else:
        foreign_export_civs = 0

    trade_analysis = _evaluate_trade_laws(
        laws, law_by_canon, fac, ledger, research_slots, foreign_export_civs, pol_scalars["pp"]
    )
    conscription_analysis = _evaluate_conscription(
        st, p, laws, law_by_canon, fac, current_dt, pol_scalars["pp"]
    )
    economy_analysis = _evaluate_economy_laws(
        st, laws, law_by_canon, fac, conscription_analysis, pol_scalars["pp"]
    )

    ready_actions = [
        act for act in (
            economy_analysis.get("ready_action"),
            trade_analysis.get("ready_action"),
            conscription_analysis.get("ready_action"),
        )
        if act is not None
    ]

    return {
        "available": True,
        "data_source": "live_runtime_memory",
        "current_date": current_dt.isoformat(),
        "politics_summary": {
            "pp": round(pol_scalars["pp"], 2),
            "stability_pct": round(pol_scalars["stability_pct"], 1),
            "war_support_pct": round(pol_scalars["war_support_pct"], 1),
        },
        "trade_law_analysis": trade_analysis,
        "conscription_analysis": conscription_analysis,
        "economy_law_analysis": economy_analysis,
        "ready_actions": ready_actions,
    }

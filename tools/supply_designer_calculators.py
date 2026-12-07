"""Pure runtime-memory supply logistics planner (#18) and equipment designer optimizer (#19).

Zero disk scanning: `game_root` is always ignored and every calculation reads
strictly from live structured state (`military`, `inventory`, `construction`,
`production`, `map`, `research`, `world_live`) paired with verified in-memory
1.20.1.0 HOI4 formulas (`hoi4_defines`).
"""

from collections import deque
import math
import re

try:
    import hoi4_defines
except ImportError:
    from . import hoi4_defines


_DEFAULT_SCALE = 100000.0
_PARADOX_CONTROL_RE = re.compile(r"(?:\x11[!A-Za-z0-9]?|\x12(?:[A-Z][A-Z0-9]{2})?|§[!A-Za-z0-9])")
_PARADOX_WS_ESCAPE_RE = re.compile(r"\\[ntr]")
_MULTI_SPACE_RE = re.compile(r"\s+")

_TRUCK_PER_MOTORIZATION_STEP = 40
_TRUCK_IC_COST = 2.5
_INFRA_IC_COST = 6000.0
_PORT_IC_COST = 5000.0
_SUPPLY_HUB_IC_COST = 20000.0
_MAX_CIV_PER_PROJECT = 15
_CIV_BASE_IC_PER_DAY = 5.0


def _dict(val):
    return val if isinstance(val, dict) else {}


def _list(val):
    return val if isinstance(val, list) else []


def _as_float(val, default=None):
    if val is None or isinstance(val, bool):
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _as_int(val, default=None):
    if val is None or isinstance(val, bool):
        return default
    try:
        return int(round(float(val)))
    except (TypeError, ValueError):
        return default


def _clean_text(val):
    if not isinstance(val, str):
        return ""
    cleaned = _PARADOX_WS_ESCAPE_RE.sub(" ", _PARADOX_CONTROL_RE.sub("", val))
    return _MULTI_SPACE_RE.sub(" ", cleaned).strip()


def _extract_unit_supply_pct(unit):
    """Extract unit supply level on a 0..200% scale from live runtime unit dict."""
    if not isinstance(unit, dict):
        return None
    log = unit.get("logistics")
    if isinstance(log, dict) and log.get("available") is not False:
        sup = log.get("supply")
        if isinstance(sup, dict):
            if sup.get("has_supply_requirement") is False:
                return 100.0
            raw = sup.get("native_status_ratio_raw")
            if raw is not None:
                scale = _as_float(sup.get("scale"), _DEFAULT_SCALE) or _DEFAULT_SCALE
                val = _as_float(raw, None)
                if val is not None:
                    return round(max(0.0, min(200.0, val * 100.0 / max(1.0, scale))), 1)
    direct = _as_float(unit.get("supply_pct"), None)
    if direct is not None:
        return round(max(0.0, min(200.0, direct)), 1)
    return None


def _extract_player_identity(state):
    snap = _dict(_dict(state.get("snapshot")).get("state"))
    pc = _dict(snap.get("player_country"))
    mp = _dict(state.get("map"))
    res = _dict(state.get("research"))
    res_c = _dict(res.get("country"))
    tag = str(pc.get("tag") or mp.get("own_tag") or res_c.get("tag") or "").strip().upper()
    cid = _as_int(pc.get("id") or mp.get("own_country_id") or res_c.get("id"), 0) or 0
    return cid, tag


def _inspect_equipment_stockpile(state, prefixes):
    """Uniformly inspect stockpile, deficit, need, and daily output for an equipment family."""
    inv = _dict(state.get("inventory"))
    if not inv or inv.get("available") is False:
        return {
            "known": False,
            "stockpile": 0.0,
            "need": 0.0,
            "deficit": 0.0,
            "daily_production": 0.0,
            "daily_balance": 0.0,
        }

    pref_l = tuple(p.lower() for p in prefixes)
    known = False
    stockpile = 0.0
    need = 0.0
    deficit = 0.0
    daily_prod = 0.0
    daily_bal = 0.0

    def _matches(name):
        low = str(name or "").strip().lower()
        return any(low == p or low.startswith(p) for p in pref_l)

    sh = _dict(inv.get("shortages"))
    if sh and sh.get("available") is not False:
        scale = _as_float(sh.get("fixed_scale"), _DEFAULT_SCALE) or _DEFAULT_SCALE
        for row in _list(sh.get("entries")):
            if not isinstance(row, dict):
                continue
            arch = row.get("archetype") or row.get("equipment")
            if _matches(arch):
                known = True
                sp = _as_float(row.get("stockpile"), None)
                if sp is None and row.get("stockpile_raw") is not None:
                    sp = (_as_float(row.get("stockpile_raw"), 0.0) or 0.0) / scale
                if sp is not None:
                    stockpile = max(stockpile, max(0.0, sp))
                nd = _as_float(row.get("need"), None)
                if nd is None and row.get("need_raw") is not None:
                    nd = (_as_float(row.get("need_raw"), 0.0) or 0.0) / scale
                if nd is not None:
                    need = max(need, max(0.0, nd))
                df = _as_float(row.get("deficit"), None)
                if df is None and row.get("deficit_raw") is not None:
                    df = (_as_float(row.get("deficit_raw"), 0.0) or 0.0) / scale
                if df is None and row.get("balance") is not None:
                    df = max(0.0, -(_as_float(row.get("balance"), 0.0) or 0.0))
                if df is None and row.get("balance_raw") is not None:
                    df = max(0.0, -((_as_float(row.get("balance_raw"), 0.0) or 0.0) / scale))
                if df is not None:
                    deficit = max(deficit, max(0.0, df))
                dp = _as_float(row.get("daily_production"), None)
                if dp is None and row.get("daily_production_raw") is not None:
                    dp = (_as_float(row.get("daily_production_raw"), 0.0) or 0.0) / scale
                if dp is not None:
                    daily_prod = max(daily_prod, max(0.0, dp))
                db = _as_float(row.get("daily_balance"), None)
                if db is None and row.get("daily_balance_raw") is not None:
                    db = (_as_float(row.get("daily_balance_raw"), 0.0) or 0.0) / scale
                if db is not None:
                    daily_bal = db

    raw_scale = _as_float(inv.get("raw_per_equipment_unit"), _DEFAULT_SCALE) or _DEFAULT_SCALE
    entries = inv.get("entries")
    if isinstance(entries, list):
        entry_qty = 0.0
        matched = False
        for row in entries:
            if not isinstance(row, dict):
                continue
            if _matches(row.get("equipment")) or _matches(row.get("archetype")):
                matched = True
                q = _as_float(row.get("quantity"), None)
                if q is None and row.get("amount_raw") is not None:
                    q = (_as_float(row.get("amount_raw"), 0.0) or 0.0) / raw_scale
                if q is not None:
                    entry_qty += max(0.0, q)
        if matched:
            known = True
            stockpile = max(stockpile, entry_qty)
        elif inv.get("entries_complete") is True:
            known = True

    nonzero = inv.get("nonzero")
    if isinstance(nonzero, list):
        nz_qty = 0.0
        matched = False
        for item in nonzero:
            if isinstance(item, (list, tuple)) and len(item) >= 2 and _matches(item[0]):
                matched = True
                nz_qty += max(0.0, _as_float(item[1], 0.0) or 0.0)
            elif isinstance(item, dict) and (_matches(item.get("equipment")) or _matches(item.get("archetype"))):
                matched = True
                nz_qty += max(0.0, _as_float(item.get("quantity"), 0.0) or 0.0)
        if matched:
            known = True
            stockpile = max(stockpile, nz_qty)
        elif inv.get("entries_complete") is True:
            known = True

    sp_map = inv.get("stockpile")
    if isinstance(sp_map, dict):
        sp_qty = 0.0
        matched = False
        for k, v in sp_map.items():
            if _matches(k):
                matched = True
                sp_qty += max(0.0, _as_float(v, 0.0) or 0.0)
        if matched:
            known = True
            stockpile = max(stockpile, sp_qty)

    for p in prefixes:
        direct = inv.get(p)
        if direct is not None and not isinstance(direct, dict):
            known = True
            stockpile = max(stockpile, max(0.0, _as_float(direct, 0.0) or 0.0))
        elif isinstance(direct, dict):
            known = True
            q = _as_float(direct.get("stockpile"), _as_float(direct.get("quantity"), _as_float(direct.get("available"), 0.0)))
            stockpile = max(stockpile, max(0.0, q or 0.0))
            df = _as_float(direct.get("deficit"), 0.0) or 0.0
            deficit = max(deficit, max(0.0, df))

    return {
        "known": known,
        "stockpile": round(stockpile, 1),
        "need": round(need, 1),
        "deficit": round(deficit, 1),
        "daily_production": round(daily_prod, 2),
        "daily_balance": round(daily_bal, 2),
    }


def _extract_resource_status(state):
    """Extract live resource balances and line shortfalls strictly from state['production']."""
    prd = _dict(state.get("production"))
    lines = [ln for ln in _list(prd.get("lines")) if isinstance(ln, dict)]

    required_by_res = {}
    shortfall_by_res = {}
    producing_equipments = []
    for ln in lines:
        eq = str(ln.get("equipment") or ln.get("archetype") or "").strip().lower()
        act_fac = _as_int(ln.get("active_factories"), _as_int(ln.get("requested_factories"), 0)) or 0
        if eq:
            producing_equipments.append({"equipment": eq, "active_factories": act_fac})
        ra = _dict(ln.get("resource_allocation"))
        if not ra or ra.get("available") is False:
            continue
        scale = _as_float(ra.get("fixed_scale"), _DEFAULT_SCALE) or _DEFAULT_SCALE
        for entry in _list(ra.get("entries")):
            if not isinstance(entry, dict):
                continue
            rname = str(entry.get("name") or entry.get("resource") or "").strip().lower()
            if not rname:
                continue
            req = max(0.0, (_as_float(entry.get("required_raw"), 0.0) or 0.0) / scale)
            sf = max(0.0, (_as_float(entry.get("shortfall_raw"), 0.0) or 0.0) / scale)
            if req <= 0.0 and entry.get("required") is not None:
                req = max(0.0, _as_float(entry.get("required"), 0.0) or 0.0)
            if sf <= 0.0 and entry.get("shortfall") is not None:
                sf = max(0.0, _as_float(entry.get("shortfall"), 0.0) or 0.0)
            required_by_res[rname] = required_by_res.get(rname, 0.0) + req
            shortfall_by_res[rname] = shortfall_by_res.get(rname, 0.0) + sf

    res_block = _dict(prd.get("resources"))
    scale = _as_float(res_block.get("fixed_scale"), _DEFAULT_SCALE) or _DEFAULT_SCALE
    balances = {}
    for row in _list(res_block.get("entries") or res_block.get("resources")):
        if not isinstance(row, dict):
            continue
        rname = str(row.get("name") or row.get("resource") or "").strip().lower()
        if not rname:
            continue
        bal = _as_float(row.get("balance"), None)
        if bal is None and row.get("deficit") is not None:
            bal = -abs(_as_float(row.get("deficit"), 0.0) or 0.0)
        if bal is None and any(k in row for k in ("produced_raw", "imported_raw", "reserved_for_export_raw")):
            produced = (_as_float(row.get("produced_raw"), 0.0) or 0.0) / scale
            imported = (_as_float(row.get("imported_raw"), 0.0) or 0.0) / scale
            exported = (_as_float(row.get("reserved_for_export_raw"), 0.0) or 0.0) / scale
            bal = produced + imported - exported - required_by_res.get(rname, 0.0)
        if bal is not None:
            balances[rname] = round(bal, 2)

    return {
        "balances": balances,
        "shortfalls": {k: round(v, 2) for k, v in shortfall_by_res.items()},
        "required": {k: round(v, 2) for k, v in required_by_res.items()},
        "producing_equipments": producing_equipments,
    }


def _build_runtime_map_index(state):
    """Build pure in-memory province graph, state map, ports, coasts, and coords from state['map']."""
    mp = _dict(state.get("map"))
    own_cid, _ = _extract_player_identity(state)
    provs_raw = mp.get("provinces")
    provs = {}
    if isinstance(provs_raw, list):
        for row in provs_raw:
            if isinstance(row, dict) and isinstance(row.get("id"), int):
                provs[row["id"]] = row
    elif isinstance(provs_raw, dict):
        for k, row in provs_raw.items():
            pid = _as_int(k, None)
            if pid and isinstance(row, dict):
                provs[pid] = {"id": pid, **row}

    adj = {}
    prov_to_state = {}
    coastal_provs = set()
    port_provs = set()
    coastal_states = set()
    coords = {}
    capital_pid = _as_int(mp.get("capital_province") or mp.get("capital"), None)
    own_provs = set()

    for p in _list(mp.get("ports")):
        if isinstance(p, int):
            port_provs.add(p)
            coastal_provs.add(p)
        elif isinstance(p, dict) and isinstance(p.get("province"), int):
            port_provs.add(p["province"])
            coastal_provs.add(p["province"])
    for p in _list(mp.get("coasts")):
        if isinstance(p, int):
            coastal_provs.add(p)
        elif isinstance(p, dict) and isinstance(p.get("province"), int):
            coastal_provs.add(p["province"])

    for pid, row in provs.items():
        sid = _as_int(row.get("s") or row.get("state_id"), None)
        if sid and sid > 0:
            prov_to_state[pid] = sid
        if row.get("coastal") is True or row.get("is_coastal") is True:
            coastal_provs.add(pid)
            if sid:
                coastal_states.add(sid)
        nb = _as_int(row.get("naval_base") or row.get("port"), 0) or 0
        if nb > 0:
            port_provs.add(pid)
            coastal_provs.add(pid)
            if sid:
                coastal_states.add(sid)
        if row.get("x") is not None and row.get("z") is not None:
            x, z = _as_float(row.get("x")), _as_float(row.get("z"))
            if x is not None and z is not None:
                coords[pid] = (x, z)
        ctrl = _as_int(row.get("c") or row.get("controller"), 0) or 0
        if own_cid and ctrl == own_cid:
            own_provs.add(pid)
        nbrs = adj.setdefault(pid, set())
        for edge in _list(row.get("e") or row.get("edges")):
            if isinstance(edge, (list, tuple)) and edge:
                dst = _as_int(edge[0], None)
                if dst and dst > 0:
                    nbrs.add(dst)
                    adj.setdefault(dst, set()).add(pid)
            elif isinstance(edge, int) and edge > 0:
                nbrs.add(edge)
                adj.setdefault(edge, set()).add(pid)

    explicit_distances = {}
    raw_dists = mp.get("distances")
    if isinstance(raw_dists, dict):
        for k, v in raw_dists.items():
            d_val = _as_float(v, None)
            if d_val is not None and isinstance(k, str) and "-" in k:
                a, b = k.split("-", 1)
                pa, pb = _as_int(a), _as_int(b)
                if pa and pb:
                    explicit_distances[(pa, pb)] = d_val
                    explicit_distances[(pb, pa)] = d_val

    # Connected own land components to infer overseas provinces purely from live map graph.
    home_provs = set()
    if own_provs:
        visited = set()
        comps = []
        for start in sorted(own_provs):
            if start in visited:
                continue
            comp = set()
            vp_sum = 0
            q = deque([start])
            visited.add(start)
            while q:
                cur = q.popleft()
                comp.add(cur)
                vp_sum += max(0, _as_int((provs.get(cur) or {}).get("vp"), 0) or 0)
                for nxt in adj.get(cur, ()):
                    if nxt in own_provs and nxt not in visited:
                        visited.add(nxt)
                        q.append(nxt)
            has_cap = capital_pid in comp if capital_pid else False
            comps.append((1 if has_cap else 0, vp_sum, len(comp), comp))
        comps.sort(key=lambda c: (c[0], c[1], c[2]), reverse=True)
        home_provs = comps[0][3]

    return {
        "provs": provs,
        "adj": adj,
        "prov_to_state": prov_to_state,
        "coastal_provs": coastal_provs,
        "port_provs": port_provs,
        "coastal_states": coastal_states,
        "coords": coords,
        "explicit_distances": explicit_distances,
        "own_provs": own_provs,
        "home_provs": home_provs,
    }


def _extract_construction_info(state, map_idx):
    con = _dict(state.get("construction"))
    fa = _dict(con.get("factory_allocation"))
    active_con_civs = _as_int(fa.get("construction"), None)
    if active_con_civs is None:
        active_con_civs = _as_int(con.get("available_civilian_factories"), None)
    if active_con_civs is None:
        active_con_civs = _as_int(con.get("civilian_factories"), 0)
    active_con_civs = max(0, active_con_civs or 0)
    effective_civs = min(_MAX_CIV_PER_PROJECT, active_con_civs) if active_con_civs > 0 else _MAX_CIV_PER_PROJECT

    states = {}
    for loc in _list(con.get("locations")):
        if not isinstance(loc, dict):
            continue
        sid = _as_int(loc.get("id") or loc.get("state_id"), None)
        if not sid or sid <= 0:
            continue
        di = _dict(loc.get("decision_info"))
        sname = _clean_text(di.get("state_name") or loc.get("state_name") or "") or f"State {sid}"
        shared = _dict(di.get("shared_slots"))
        infra = _as_int(loc.get("infrastructure"), None)
        port_lvl = _as_int(loc.get("naval_base"), None)
        for b in _list(di.get("buildings")):
            if not isinstance(b, dict):
                continue
            bname = str(b.get("name") or "").strip().lower()
            blvl = _as_int(b.get("level"), 0) or 0
            if bname == "infrastructure" and infra is None:
                infra = blvl
            elif bname == "naval_base" and port_lvl is None:
                port_lvl = blvl
        is_coastal = bool(
            loc.get("coastal")
            or di.get("coastal")
            or port_lvl is not None
            or sid in map_idx["coastal_states"]
        )
        states[sid] = {
            "state_id": sid,
            "state_name": sname,
            "infra_level": max(0, infra if infra is not None else 3),
            "naval_base_level": max(0, port_lvl or 0),
            "free_slots": _as_int(shared.get("free"), _as_int(loc.get("free_slots"), None)),
            "is_coastal": is_coastal,
        }
    return {
        "active_construction_civs": active_con_civs,
        "effective_project_civs": effective_civs,
        "states": states,
    }


def _bfs_hop_distances(adj, start_prov, max_hops=5):
    dists = {start_prov: 0}
    q = deque([(start_prov, 0)])
    while q:
        cur, d = q.popleft()
        if d >= max_hops:
            continue
        for nxt in adj.get(cur, ()):
            if nxt not in dists:
                dists[nxt] = d + 1
                q.append((nxt, d + 1))
    return dists


def _build_days(ic_cost, effective_civs, infra_level=3):
    infra_mult = 1.0 + 0.2 * max(0, min(5, int(infra_level)))
    daily_ic = max(1.0, float(effective_civs) * _CIV_BASE_IC_PER_DAY * infra_mult)
    return int(math.ceil(float(ic_cost) / daily_ic))


def calculate_supply_logistics_planner(state, *, params=None, game_root=None):
    """Pure-runtime logistics budget, prioritized hub motorization, and low-supply cure planner (#18)."""
    del game_root  # Never scan disk game files; strictly pure live runtime memory.
    if not isinstance(state, dict):
        return {"available": False, "reason": "INVALID_STATE", "data_source": "live_runtime_memory"}

    p = _dict(params)
    truck_reserve_floor = max(0, _as_int(p.get("truck_reserve_floor"), 40) or 0)
    max_recommendations = max(1, _as_int(p.get("max_recommendations"), 8) or 8)
    horizon_days = max(1, _as_int(p.get("horizon_days"), 120) or 120)
    overseas_override = _as_int(p.get("overseas_divisions"), None)

    mil = _dict(state.get("military"))
    prd = _dict(state.get("production"))
    map_idx = _build_runtime_map_index(state)
    con_info = _extract_construction_info(state, map_idx)

    # 1. Module A — Truck, Train & Convoy Hard Budget
    trucks = _inspect_equipment_stockpile(state, ("motorized_equipment", "truck"))
    trains = _inspect_equipment_stockpile(state, ("train_equipment", "train"))
    convoys = _inspect_equipment_stockpile(state, ("convoy",))

    trucks_avail = trucks["stockpile"]
    trains_avail = trains["stockpile"]
    train_deficit = trains["deficit"]
    convoys_avail = convoys["stockpile"]

    trucks_spendable = max(0.0, trucks_avail - float(truck_reserve_floor))
    max_motor_upgrades = max(0, int(trucks_spendable // _TRUCK_PER_MOTORIZATION_STEP))

    # Active trade convoy demand
    trade_contracts = _list(_dict(prd.get("trade")).get("contracts"))
    trade_convoy_demand = 0
    for c in trade_contracts:
        if not isinstance(c, dict):
            continue
        if c.get("convoys") is not None:
            trade_convoy_demand += max(0, _as_int(c.get("convoys"), 0) or 0)
        elif c.get("convoy_cost") is not None:
            trade_convoy_demand += max(0, _as_int(c.get("convoy_cost"), 0) or 0)
        elif c.get("land_route") is True or c.get("overseas") is False:
            continue
        else:
            units = _as_int(c.get("units"), None)
            if units is None:
                units = (_as_int(c.get("allocated_factories"), 1) or 1) * 8
            trade_convoy_demand += max(0, units)

    # Units, combat context & overseas division count
    units = [u for u in _list(mil.get("units")) if isinstance(u, dict)]
    combat_provinces = set()
    for b in _list(_dict(mil.get("combat_context")).get("battles")):
        if isinstance(b, dict) and isinstance(b.get("province"), int):
            combat_provinces.add(b["province"])

    unit_records = []
    inferred_overseas = 0
    for u in units:
        prov = _as_int(u.get("province"), None)
        sp = _extract_unit_supply_pct(u)
        cmb = _dict(u.get("combat"))
        in_combat = bool(
            (_as_int(cmb.get("memberships"), 0) or 0) > 0
            or (prov is not None and prov in combat_provinces)
        )
        if in_combat and prov is not None:
            combat_provinces.add(prov)
        sid = _as_int(u.get("state_id"), None) or (map_idx["prov_to_state"].get(prov) if prov else None)
        is_overseas = bool(u.get("overseas")) or bool(
            prov is not None and map_idx["home_provs"] and prov in map_idx["own_provs"] and prov not in map_idx["home_provs"]
        )
        if is_overseas:
            inferred_overseas += 1
        unit_records.append({
            "id": u.get("id"),
            "province": prov,
            "state_id": sid,
            "supply_pct": sp if sp is not None else 100.0,
            "in_combat": in_combat,
            "overseas": is_overseas,
        })

    overseas_divs = max(0, overseas_override) if overseas_override is not None else inferred_overseas
    overseas_convoy_demand = overseas_divs * 2
    total_convoy_demand = trade_convoy_demand + overseas_convoy_demand
    convoy_margin = round(convoys_avail - total_convoy_demand, 1)

    train_shortage_warning = bool(train_deficit > 0.0 or (trains["known"] and trains_avail <= 0.0))
    convoy_shortage_warning = bool(convoys["deficit"] > 0.0 or convoy_margin < 20.0)

    budget_warnings = []
    if train_shortage_warning:
        budget_warnings.append(
            f"TRAIN_DEFICIT: train_deficit={train_deficit:.0f}, trains_available={trains_avail:.0f}. "
            "Train shortages degrade national supply fulfillment across all rail-connected hubs; prioritize train_equipment production."
        )
    if trucks_avail <= float(truck_reserve_floor):
        budget_warnings.append(
            f"TRUCK_RESERVE_FLOOR_HIT: trucks_available={trucks_avail:.0f} <= reserve_floor={truck_reserve_floor}; "
            "0 hub motorization upgrades affordable."
        )
    if convoy_shortage_warning:
        budget_warnings.append(
            f"CONVOY_MARGIN_LOW: convoys_available={convoys_avail:.0f}, demand={total_convoy_demand}, "
            f"safety_margin={convoy_margin:.1f}."
        )

    logistics_stockpile_audit = {
        "trucks_available": trucks_avail,
        "truck_deficit": trucks["deficit"],
        "truck_reserve_floor": truck_reserve_floor,
        "trucks_spendable": round(trucks_spendable, 1),
        "truck_cost_step_0_to_1": _TRUCK_PER_MOTORIZATION_STEP,
        "truck_cost_step_1_to_2_extra": _TRUCK_PER_MOTORIZATION_STEP,
        "truck_cost_total_level_2": _TRUCK_PER_MOTORIZATION_STEP * 2,
        "max_motorization_upgrades_affordable": max_motor_upgrades,
        "trains_available": trains_avail,
        "train_deficit": train_deficit,
        "train_shortage_warning": train_shortage_warning,
        "convoys_available": convoys_avail,
        "convoy_deficit": convoys["deficit"],
        "convoy_demand": {
            "trade_imports": trade_convoy_demand,
            "overseas_divisions": overseas_divs,
            "overseas_supply": overseas_convoy_demand,
            "total": total_convoy_demand,
        },
        "convoy_safety_margin": convoy_margin,
        "convoy_shortage_warning": convoy_shortage_warning,
        "warnings": budget_warnings,
    }

    # 2. Module B — Prioritized Hub Motorization Queue
    sn_obj = _dict(mil.get("supply_nodes"))
    raw_nodes = _list(sn_obj.get("nodes"))
    all_hub_provs = set()
    all_hub_states = set()
    hub_bfs_cache = {}
    ranked_hubs = []

    for node in raw_nodes:
        if not isinstance(node, dict):
            continue
        prov = _as_int(node.get("province"), None)
        if not prov or prov <= 0:
            continue
        all_hub_provs.add(prov)
        pub = _dict(node.get("public_context"))
        sid = _as_int(node.get("state_id") or pub.get("state_id"), None) or map_idx["prov_to_state"].get(prov)
        if sid:
            all_hub_states.add(sid)

    for node in raw_nodes:
        if not isinstance(node, dict):
            continue
        prov = _as_int(node.get("province"), None)
        if not prov or prov <= 0:
            continue
        cur_lvl = max(0, _as_int(node.get("motorization_level"), 0) or 0)
        can_set = node.get("can_set_motorization") is True
        if not can_set or cur_lvl >= 2:
            continue
        pub = _dict(node.get("public_context"))
        sid = _as_int(node.get("state_id") or pub.get("state_id"), None) or map_idx["prov_to_state"].get(prov)
        sname = _clean_text(pub.get("state_name") or _dict(con_info["states"].get(sid)).get("state_name") or "")
        if not sname and sid:
            sname = f"State {sid}"

        hop_dists = hub_bfs_cache.get(prov)
        if hop_dists is None:
            hop_dists = _bfs_hop_distances(map_idx["adj"], prov, max_hops=4)
            hub_bfs_cache[prov] = hop_dists

        low_sup_units = 0
        crit_sup_units = 0
        combat_low_sup_units = 0
        combat_units = 0
        nearby_supply_vals = []
        severity_sum = 0.0
        min_hop = None

        for ur in unit_records:
            u_prov = ur["province"]
            weight = 0.0
            hop = None
            if u_prov == prov:
                hop = 0
                weight = 3.0
            elif u_prov is not None and u_prov in hop_dists:
                hop = hop_dists[u_prov]
                weight = max(0.5, 3.0 - 0.6 * hop)
            elif u_prov is not None and (prov, u_prov) in map_idx["explicit_distances"]:
                dist = map_idx["explicit_distances"][(prov, u_prov)]
                if dist <= 150.0:
                    hop = max(1, int(round(dist / 40.0)))
                    weight = max(0.5, 2.5 - dist / 100.0)
            elif sid is not None and ur["state_id"] == sid:
                hop = 2
                weight = 1.5
            elif u_prov in map_idx["coords"] and prov in map_idx["coords"]:
                x1, z1 = map_idx["coords"][prov]
                x2, z2 = map_idx["coords"][u_prov]
                edist = math.hypot(x2 - x1, z2 - z1)
                if edist <= 120.0:
                    hop = max(1, int(round(edist / 40.0)))
                    weight = max(0.4, 2.0 - edist / 80.0)

            if weight <= 0.0:
                continue
            if hop is not None:
                min_hop = hop if min_hop is None else min(min_hop, hop)

            sp = ur["supply_pct"]
            nearby_supply_vals.append(sp)
            if sp < 80.0:
                low_sup_units += 1
                severity_sum += weight * ((80.0 - sp) / 20.0)
                if sp < 60.0:
                    crit_sup_units += 1
                if ur["in_combat"]:
                    combat_low_sup_units += 1
            if ur["in_combat"]:
                combat_units += 1

        combat_prov_nearby = any(cp == prov or cp in hop_dists for cp in combat_provinces)
        score = (
            combat_low_sup_units * 120.0
            + severity_sum * 30.0
            + combat_units * 25.0
            + (20.0 if combat_prov_nearby else 0.0)
            + low_sup_units * 15.0
            + (2.0 if cur_lvl == 0 else 0.0)
            + (1.0 / (1.0 + min_hop) if min_hop is not None else 0.0)
        )
        next_lvl = cur_lvl + 1
        ranked_hubs.append({
            "province": prov,
            "state_id": sid,
            "state_name": sname or None,
            "current_level": cur_lvl,
            "next_level": next_lvl,
            "trucks_required": _TRUCK_PER_MOTORIZATION_STEP,
            "low_supply_units_nearby": low_sup_units,
            "critical_supply_units_nearby": crit_sup_units,
            "combat_units_nearby": combat_units,
            "combat_low_supply_overlap": combat_low_sup_units,
            "avg_nearby_supply_pct": round(sum(nearby_supply_vals) / len(nearby_supply_vals), 1) if nearby_supply_vals else None,
            "min_hop_distance": min_hop,
            "priority_score": round(score, 2),
        })

    ranked_hubs.sort(
        key=lambda h: (
            -h["priority_score"],
            -h["combat_low_supply_overlap"],
            -h["low_supply_units_nearby"],
            h["current_level"],
            h["province"],
        )
    )

    action_cap = min(max_recommendations, max_motor_upgrades)
    ready_actions = []
    for idx, hub in enumerate(ranked_hubs):
        selected = idx < action_cap
        hub["affordable"] = idx < max_motor_upgrades
        hub["selected_for_action"] = selected
        if selected:
            reason = (
                "low_supply_combat_hub"
                if hub["combat_low_supply_overlap"] > 0
                else ("low_supply_hub" if hub["low_supply_units_nearby"] > 0 else "preventive_hub_upgrade")
            )
            ready_actions.append({
                "operation": "supply.set_motorization",
                "parameter": hub["province"],
                "secondary": hub["next_level"],
                "province": hub["province"],
                "state_name": hub["state_name"],
                "current_level": hub["current_level"],
                "next_level": hub["next_level"],
                "trucks_cost": _TRUCK_PER_MOTORIZATION_STEP,
                "priority_score": hub["priority_score"],
                "reason": reason,
            })

    hub_motorization_plan = {
        "available": bool(sn_obj.get("available") is True or raw_nodes),
        "upgradeable_hub_count": len(ranked_hubs),
        "max_upgrades_affordable": max_motor_upgrades,
        "recommended_upgrade_count": len(ready_actions),
        "ranked_hubs": ranked_hubs[: max(max_recommendations, len(ranked_hubs))],
        "note": (
            "No motorization ready_actions emitted: trucks at or below reserve floor."
            if max_motor_upgrades == 0 and ranked_hubs
            else None
        ),
    }

    # 3. Module C — Low-Supply Cure Cost Comparison
    low_units = [ur for ur in unit_records if ur["supply_pct"] < 75.0]
    pockets_map = {}
    for ur in low_units:
        key = ("state", ur["state_id"]) if ur["state_id"] else ("prov", ur["province"] or 0)
        pockets_map.setdefault(key, []).append(ur)

    eff_civs = con_info["effective_project_civs"]
    low_supply_pockets = []
    for (kind, key_id), group in pockets_map.items():
        sid = key_id if kind == "state" else None
        st_meta = _dict(con_info["states"].get(sid)) if sid else {}
        provs_in_pocket = sorted({u["province"] for u in group if u["province"]})
        avg_sp = round(sum(u["supply_pct"] for u in group) / len(group), 1)
        min_sp = round(min(u["supply_pct"] for u in group), 1)
        in_combat_cnt = sum(1 for u in group if u["in_combat"])
        is_coastal = bool(
            st_meta.get("is_coastal")
            or any(pr in map_idx["coastal_provs"] for pr in provs_in_pocket)
            or any(u["overseas"] for u in group)
        )
        nearby_hubs = 0
        upgradeable_nearby = 0
        if sid and sid in all_hub_states:
            nearby_hubs += sum(1 for n in raw_nodes if (_as_int(_dict(n.get("public_context")).get("state_id") or n.get("state_id")) == sid))
        for pr in provs_in_pocket:
            hd = _bfs_hop_distances(map_idx["adj"], pr, max_hops=3)
            for hp in all_hub_provs:
                if hp == pr or hp in hd:
                    nearby_hubs += 1
        for rh in ranked_hubs:
            if (sid and rh["state_id"] == sid) or rh["province"] in provs_in_pocket:
                upgradeable_nearby += 1
        nearby_hubs = max(nearby_hubs, upgradeable_nearby)

        infra_lvl = _as_int(st_meta.get("infra_level"), 3) or 3
        infra_days = _build_days(_INFRA_IC_COST, eff_civs, infra_lvl)
        port_days = _build_days(_PORT_IC_COST, eff_civs, infra_lvl)
        hub_days = _build_days(_SUPPLY_HUB_IC_COST, eff_civs, infra_lvl)

        moto_feasible = max_motor_upgrades > 0 and upgradeable_nearby > 0
        hub_last_resort_ok = nearby_hubs == 0 and horizon_days > 180
        preferred_remedy = (
            "hub_motorization"
            if moto_feasible
            else ("pull_excess_divisions" if len(group) >= 2 else ("upgrade_coastal_port" if is_coastal else "upgrade_infrastructure"))
        )

        low_supply_pockets.append({
            "state_id": sid,
            "state_name": st_meta.get("state_name") or (f"State {sid}" if sid else f"Province {provs_in_pocket[0] if provs_in_pocket else 'unknown'}"),
            "provinces": provs_in_pocket,
            "unit_count": len(group),
            "combat_units": in_combat_cnt,
            "avg_supply_pct": avg_sp,
            "min_supply_pct": min_sp,
            "is_coastal": is_coastal,
            "nearby_hubs_count": nearby_hubs,
            "upgradeable_nearby_hubs": upgradeable_nearby,
            "preferred_remedy": preferred_remedy,
            "remedies": _build_remedy_comparison(
                moto_feasible=moto_feasible,
                is_coastal=is_coastal,
                nearby_hubs=nearby_hubs,
                horizon_days=horizon_days,
                infra_days=infra_days,
                port_days=port_days,
                hub_days=hub_days,
                hub_last_resort_ok=hub_last_resort_ok,
            ),
        })

    low_supply_pockets.sort(key=lambda x: (x["avg_supply_pct"], -x["unit_count"]))

    default_infra_days = _build_days(_INFRA_IC_COST, eff_civs, 3)
    default_port_days = _build_days(_PORT_IC_COST, eff_civs, 3)
    default_hub_days = _build_days(_SUPPLY_HUB_IC_COST, eff_civs, 3)
    any_coastal = any(pk["is_coastal"] for pk in low_supply_pockets) or overseas_divs > 0
    min_nearby_hubs = min((pk["nearby_hubs_count"] for pk in low_supply_pockets), default=len(all_hub_provs))

    remedy_cost_comparison = _build_remedy_comparison(
        moto_feasible=max_motor_upgrades > 0 and len(ranked_hubs) > 0,
        is_coastal=any_coastal,
        nearby_hubs=min_nearby_hubs,
        horizon_days=horizon_days,
        infra_days=default_infra_days,
        port_days=default_port_days,
        hub_days=default_hub_days,
        hub_last_resort_ok=(min_nearby_hubs == 0 and horizon_days > 180),
    )

    non_motorization_recommendations = []
    if low_supply_pockets:
        if max_motor_upgrades == 0:
            non_motorization_recommendations.append({
                "remedy": "pull_excess_divisions",
                "operation_hint": "military.pull_reserve",
                "build_time_days": 0,
                "ic_cost": 0,
                "reason": "0 motorization upgrades affordable; pull excess divisions via military.pull_reserve to restore local supply immediately.",
            })
        if any_coastal:
            con_locs = _list(_dict(state.get("construction")).get("locations"))
            port_type_supported = any(
                isinstance(l, dict) and any("naval_base" in str(b.get("name") or "").lower() for b in _list(_dict(l.get("decision_info")).get("buildings")))
                for l in con_locs
            )
            non_motorization_recommendations.append({
                "remedy": "upgrade_coastal_port" if port_type_supported else "air_supply_or_infrastructure",
                "operation_hint": "construction.queue" if port_type_supported else "air.mission_enable",
                "building_type": "naval_base" if port_type_supported else "infrastructure",
                "build_time_days": default_port_days if port_type_supported else default_infra_days,
                "ic_cost": int(_PORT_IC_COST if port_type_supported else _INFRA_IC_COST),
                "reason": (
                    "Coastal/overseas supply pressure detected; upgrading naval_base (5,000 IC) improves overseas throughput."
                    if port_type_supported
                    else "Coastal/overseas supply pressure detected; upgrade state infrastructure or assign transport planes to air_supply (bit 1024)."
                ),
            })
        non_motorization_recommendations.append({
            "remedy": "upgrade_infrastructure",
            "operation_hint": "construction.queue",
            "building_type": "infrastructure",
            "build_time_days": default_infra_days,
            "ic_cost": int(_INFRA_IC_COST),
            "reason": "Upgrading infrastructure (6,000 IC) raises local supply by +20% and improves troop speed.",
        })

    supply_cure_options = {
        "low_supply_unit_count": len(low_units),
        "low_supply_pockets": low_supply_pockets,
        "remedy_cost_comparison": remedy_cost_comparison,
        "non_motorization_recommendations": non_motorization_recommendations,
        "horizon_days": horizon_days,
        "effective_construction_civs": eff_civs,
        "supply_hub_warning": "extremely_expensive_last_resort",
    }

    inv_caps = _dict(_dict(state.get("military")).get("invasion_capacities"))
    naval_invasion_prep_audit = None
    if inv_caps.get("available") is True:
        plan_cap = max(1, _as_int(inv_caps.get("naval_plan_cap"), 2) or 2)
        div_cap = max(1, _as_int(inv_caps.get("naval_division_cap"), 6) or 6)
        total_cap = max(div_cap, _as_int(inv_caps.get("naval_total_cap"), plan_cap * div_cap) or (plan_cap * div_cap))
        blob_days = div_cap * 7
        staggered_days = 7
        naval_invasion_prep_audit = {
            "naval_plan_cap": plan_cap,
            "naval_division_cap": div_cap,
            "naval_total_cap": total_cap,
            "single_order_full_blob_days": blob_days,
            "one_div_split_prep_days": staggered_days,
            "days_saved_by_splitting": max(0, blob_days - staggered_days),
            "tip": (
                f"Splitting invasions into {plan_cap} separate 1-div orders prepares in {staggered_days}d instead of {blob_days}d "
                "for a full blob — also pulls AI frontline divisions away via coastal diversion."
            ),
        }

    _, own_tag = _extract_player_identity(state)
    return {
        "available": True,
        "calculator": "supply_logistics_planner",
        "data_source": "live_runtime_memory",
        "player_tag": own_tag or None,
        "logistics_stockpile_audit": logistics_stockpile_audit,
        "hub_motorization_plan": hub_motorization_plan,
        "supply_cure_options": supply_cure_options,
        **({"naval_invasion_prep_audit": naval_invasion_prep_audit} if naval_invasion_prep_audit else {}),
        "ready_actions": ready_actions,
    }


def _build_remedy_comparison(
    *,
    moto_feasible,
    is_coastal,
    nearby_hubs,
    horizon_days,
    infra_days,
    port_days,
    hub_days,
    hub_last_resort_ok,
):
    moto_ic = int(_TRUCK_PER_MOTORIZATION_STEP * _TRUCK_IC_COST)  # 40 trucks = 100 IC eq
    return [
        {
            "rank": 1,
            "remedy": "hub_motorization",
            "action_hint": "supply.set_motorization",
            "build_time_days": 0,
            "ic_cost": moto_ic,
            "trucks_cost": _TRUCK_PER_MOTORIZATION_STEP,
            "estimated_supply_gain": 15.0,
            "ic_per_supply_point": round(moto_ic / 15.0, 2),
            "feasible": moto_feasible,
            "recommended": moto_feasible,
            "notes": "0 days, 40 trucks (100 IC eq) for +50% hub range & capacity.",
        },
        {
            "rank": 2,
            "remedy": "pull_excess_divisions",
            "action_hint": "military.pull_reserve",
            "build_time_days": 0,
            "ic_cost": 0,
            "estimated_supply_gain": 15.0,
            "ic_per_supply_point": 0.0,
            "feasible": True,
            "recommended": not moto_feasible,
            "notes": "0 days, 0 IC; relieves overloaded sector immediately via military.pull_reserve.",
        },
        {
            "rank": 3,
            "remedy": "upgrade_coastal_port" if is_coastal else "upgrade_infrastructure",
            "action_hint": "construction.queue",
            "building_type": "naval_base" if is_coastal else "infrastructure",
            "build_time_days": port_days if is_coastal else infra_days,
            "ic_cost": int(_PORT_IC_COST if is_coastal else _INFRA_IC_COST),
            "estimated_supply_gain": 10.0 if is_coastal else 8.0,
            "ic_per_supply_point": round((_PORT_IC_COST / 10.0) if is_coastal else (_INFRA_IC_COST / 8.0), 1),
            "infrastructure_option": {
                "building_type": "infrastructure",
                "ic_cost": int(_INFRA_IC_COST),
                "build_time_days": infra_days,
                "ic_per_supply_point": round(_INFRA_IC_COST / 8.0, 1),
                "effect": "+20% local supply + movement/build speed",
            },
            "coastal_port_option": {
                "building_type": "naval_base",
                "ic_cost": int(_PORT_IC_COST),
                "build_time_days": port_days,
                "ic_per_supply_point": round(_PORT_IC_COST / 10.0, 1),
                "applicable": is_coastal,
                "effect": "Increases overseas naval supply throughput",
            },
            "feasible": True,
            "recommended": True,
            "notes": "Infrastructure (6,000 IC, +20% local supply) or Coastal Port naval_base (5,000 IC for overseas supply).",
        },
        {
            "rank": 4,
            "remedy": "build_supply_hub",
            "action_hint": "construction.queue",
            "building_type": "supply_node",
            "build_time_days": hub_days,
            "ic_cost": int(_SUPPLY_HUB_IC_COST),
            "estimated_supply_gain": 20.0,
            "ic_per_supply_point": round(_SUPPLY_HUB_IC_COST / 20.0, 1),
            "feasible": True,
            "recommended": hub_last_resort_ok,
            "warning": "extremely_expensive_last_resort",
            "last_resort_conditions_met": hub_last_resort_ok,
            "notes": (
                f"20,000 IC; extremely_expensive_last_resort (nearby_hubs={nearby_hubs}, horizon_days={horizon_days}). "
                "Only consider when zero hubs exist nearby and horizon > 180 days."
            ),
        },
    ]


# ---------------------------------------------------------------------------
# Calculator 2: Equipment Designer Optimizer (#19)
# ---------------------------------------------------------------------------

def _extract_researched_techs(state):
    done = set()
    res = _dict(state.get("research"))
    for tk in _list(res.get("completed_techs")) + _list(res.get("researched_technologies")):
        if tk:
            done.add(str(tk).strip().lower())
    cid, tag = _extract_player_identity(state)
    for wc in _list(_dict(state.get("world_live")).get("countries")):
        if not isinstance(wc, dict):
            continue
        w_tag = str(wc.get("tag") or "").strip().upper()
        w_cid = _as_int(wc.get("country_id") or wc.get("id"), 0) or 0
        if wc.get("is_player") is True or (tag and w_tag == tag) or (cid and w_cid == cid):
            for tk in _list(wc.get("researched_technologies")):
                if tk:
                    done.add(str(tk).strip().lower())
    return done


def _infer_domain_eras(done_techs):
    def _has_any(keys):
        return any(k in done_techs for k in keys)

    if _has_any(("advanced_medium_tank_chassis", "advanced_heavy_tank_chassis", "advanced_light_tank_chassis", "armor_tech_4", "engine_tech_4")):
        tank_era = 1942
    elif _has_any(("improved_medium_tank_chassis", "improved_heavy_tank_chassis", "improved_light_tank_chassis", "armor_tech_3", "engine_tech_3", "artillery2", "antitank2")):
        tank_era = 1940
    elif _has_any(("basic_medium_tank_chassis", "basic_heavy_tank_chassis", "basic_light_tank_chassis", "armor_tech_2", "engine_tech_2", "artillery1", "antitank1")):
        tank_era = 1938
    else:
        tank_era = 1936

    if _has_any(("advanced_small_airframe", "advanced_medium_airframe", "advanced_large_airframe", "engines_4")):
        air_era = 1942
    elif _has_any(("improved_small_airframe", "improved_medium_airframe", "improved_large_airframe", "engines_3", "range_improvements")):
        air_era = 1940
    elif _has_any(("basic_small_airframe", "engines_2", "heavy_mg", "aa_cannon_1")):
        air_era = 1938
    else:
        air_era = 1936

    if _has_any(("advanced_ship_hull_light", "advanced_ship_hull_cruiser", "advanced_ship_hull_carrier", "advanced_ship_hull_submarine", "improved_submarine_snorkel")):
        navy_era = 1942
    elif _has_any(("improved_ship_hull_light", "improved_ship_hull_cruiser", "improved_ship_hull_carrier", "improved_ship_hull_submarine", "basic_submarine_snorkel")):
        navy_era = 1940
    elif _has_any(("basic_ship_hull_light", "basic_ship_hull_cruiser", "basic_ship_hull_carrier", "basic_ship_hull_submarine")):
        navy_era = 1938
    else:
        navy_era = 1936

    return {"tank": tank_era, "air": air_era, "navy": navy_era}


def _solve_tank_blueprint(tank_role, tank_era, enemy_expected_piercing, resource_info):
    era_scale = {1936: 0.85, 1938: 1.00, 1940: 1.18, 1942: 1.35}[tank_era]
    speed_floor = 8.0 if tank_role == "medium_breakthrough" else (4.0 if tank_role == "infantry_support" else 6.0)
    reliability_floor = 80.0

    chassis_opts = {
        "light_tank_chassis": {"base_ic": 2.5, "base_speed": 8.0, "base_armor": 12.0, "base_rel": 84.0, "steel": 1, "chromium": 0},
        "medium_tank_chassis": {"base_ic": 4.2, "base_speed": 6.4, "base_armor": 30.0, "base_rel": 82.0, "steel": 2, "chromium": 0},
        "heavy_tank_chassis": {"base_ic": 7.5, "base_speed": 4.2, "base_armor": 58.0, "base_rel": 78.0, "steel": 2, "chromium": 2},
    }
    turret_opts = {
        "fixed_superstructure": {"ic": 0.4, "bt": 2.0, "rel": 2.0},
        "two_man_turret": {"ic": 1.0, "bt": 9.0, "rel": 0.0},
        "three_man_turret": {"ic": 1.6, "bt": 15.0, "rel": 0.0},
    }
    gun_opts = {
        "close_support_gun": {"ic": 1.4, "sa": 22.0, "ha": 5.0, "pierce": 18.0, "bt": 4.0, "tungsten": 0, "chromium": 0},
        "medium_cannon": {"ic": 2.2, "sa": 21.0, "ha": 14.0, "pierce": 42.0, "bt": 6.0, "tungsten": 1, "chromium": 0},
        "medium_howitzer": {"ic": 2.4, "sa": 34.0, "ha": 6.0, "pierce": 22.0, "bt": 6.0, "tungsten": 1, "chromium": 0},
        "high_velocity_cannon": {"ic": 2.8, "sa": 14.0, "ha": 28.0, "pierce": 78.0, "bt": 5.0, "tungsten": 2, "chromium": 1},
    }
    armor_opts = {
        "riveted_armor": {"ic_mult": 1.00, "armor_mult": 1.00, "rel": 0.0},
        "welded_armor": {"ic_mult": 1.08, "armor_mult": 1.25, "rel": -1.0},
        "cast_armor": {"ic_mult": 1.15, "armor_mult": 1.35, "rel": -2.0},
    }
    susp_opts = {
        "bogie": {"ic": 0.2, "speed": 0.0, "rel": 3.0},
        "christie": {"ic": 0.6, "speed": 1.4, "rel": 0.0},
        "torsion_bar": {"ic": 0.5, "speed": 0.5, "rel": 6.0},
    }
    engine_opts = {
        "gasoline": {"ic": 0.3, "speed": 0.6, "rel": 0.0},
        "diesel": {"ic": 0.4, "speed": 0.1, "rel": 6.0},
    }

    role_chassis = {
        "infantry_support": ("medium_tank_chassis", "heavy_tank_chassis"),
        "medium_breakthrough": ("medium_tank_chassis",),
        "cheap_td": ("light_tank_chassis", "medium_tank_chassis"),
    }[tank_role]
    role_turrets = ("fixed_superstructure",) if tank_role == "cheap_td" else ("two_man_turret", "three_man_turret")
    role_guns = (
        ("high_velocity_cannon", "medium_cannon")
        if tank_role == "cheap_td"
        else ("medium_howitzer", "close_support_gun", "medium_cannon")
    )

    best = None
    for ch_name in role_chassis:
        ch = chassis_opts[ch_name]
        for tu_name in role_turrets:
            tu = turret_opts[tu_name]
            for gu_name in role_guns:
                gu = gun_opts[gu_name]
                for ar_name, ar in armor_opts.items():
                    for su_name, su in susp_opts.items():
                        for en_name, en in engine_opts.items():
                            # Special modules: always radio; add sloped_armor & wet_ammo if needed
                            for use_sloped in (False, True):
                                for use_wet in (False, True):
                                    for a_clicks in range(0, 13, 2):
                                        for e_clicks in range(0, 13, 2):
                                            speed = ch["base_speed"] + su["speed"] + en["speed"] + 0.45 * e_clicks - 0.10 * a_clicks
                                            if speed < speed_floor:
                                                continue
                                            rel = (
                                                ch["base_rel"] + tu["rel"] + ar["rel"] + su["rel"] + en["rel"]
                                                + (12.0 if use_wet else 0.0)
                                                - 1.5 * a_clicks - 1.5 * e_clicks
                                            )
                                            if rel < reliability_floor:
                                                continue

                                            armor = (ch["base_armor"] * era_scale + 4.5 * a_clicks) * ar["armor_mult"] * (1.25 if use_sloped else 1.0)
                                            sa = gu["sa"] * era_scale
                                            ha = gu["ha"] * era_scale
                                            piercing = gu["pierce"] * era_scale
                                            bt = (tu["bt"] + gu["bt"] + 4.0) * era_scale

                                            ic = (
                                                ch["base_ic"] + tu["ic"] + gu["ic"] + su["ic"] + en["ic"]
                                                + 0.4  # radio
                                                + (0.7 if use_sloped else 0.0)
                                                + (0.4 if use_wet else 0.0)
                                                + 0.28 * a_clicks
                                                + 0.22 * e_clicks
                                            ) * ar["ic_mult"]

                                            dmg_mult = hoi4_defines.piercing_damage_multiplier(enemy_expected_piercing, armor)
                                            unpierced_bonus = dmg_mult <= 0.50

                                            if tank_role == "cheap_td":
                                                if piercing < max(enemy_expected_piercing * 1.4, 45.0):
                                                    continue
                                                obj = (ha * 1.5 + piercing * 0.6) / ic
                                            else:
                                                armor_score = 1.6 if dmg_mult <= 0.50 else (1.25 if dmg_mult < 1.0 else 0.75)
                                                obj = ((sa + 0.75 * bt) / ic) * armor_score

                                            if best is None or obj > best["_obj"]:
                                                mods = ["radio"]
                                                if use_sloped:
                                                    mods.append("sloped_armor")
                                                if use_wet:
                                                    mods.append("wet_ammunition_storage")
                                                best = {
                                                    "_obj": obj,
                                                    "role": tank_role,
                                                    "tech_era": tank_era,
                                                    "chassis": ch_name,
                                                    "turret": tu_name,
                                                    "main_gun": gu_name,
                                                    "armor_type": ar_name,
                                                    "suspension": su_name,
                                                    "engine": en_name,
                                                    "special_modules": mods,
                                                    "armor_clicks": a_clicks,
                                                    "engine_clicks": e_clicks,
                                                    "stats": {
                                                        "ic_cost": round(ic, 2),
                                                        "speed_kmh": round(speed, 2),
                                                        "reliability_pct": round(min(100.0, rel), 1),
                                                        "armor": round(armor, 1),
                                                        "piercing": round(piercing, 1),
                                                        "soft_attack": round(sa, 1),
                                                        "hard_attack": round(ha, 1),
                                                        "breakthrough": round(bt, 1),
                                                        "soft_attack_per_ic": round(sa / ic, 2),
                                                        "breakthrough_per_ic": round(bt / ic, 2),
                                                    },
                                                    "armor_vs_enemy": {
                                                        "enemy_expected_piercing": round(enemy_expected_piercing, 1),
                                                        "damage_taken_multiplier": dmg_mult,
                                                        "unpierced_05x_bonus": unpierced_bonus,
                                                        "partial_armor_advantage": dmg_mult < 1.0,
                                                    },
                                                    "constraints": {
                                                        "speed_floor_kmh": speed_floor,
                                                        "reliability_floor_pct": reliability_floor,
                                                        "attrition_trap_threshold_pct": 75.0,
                                                        "attrition_trap_flagged": rel < 75.0,
                                                    },
                                                    "resource_cost_per_line": {
                                                        "steel": ch["steel"],
                                                        "tungsten": gu["tungsten"],
                                                        "chromium": ch["chromium"] + gu["chromium"],
                                                    },
                                                }

    res_warnings = []
    if best:
        best.pop("_obj", None)
        balances = resource_info["balances"]
        shortfalls = resource_info["shortfalls"]
        for rname, need in best["resource_cost_per_line"].items():
            if need > 0 and (shortfalls.get(rname, 0.0) > 0.0 or (rname in balances and balances[rname] <= 0.0)):
                res_warnings.append(
                    f"{rname}_bottleneck: blueprint requires {need} {rname}, live balance={balances.get(rname, 0.0)}, shortfall={shortfalls.get(rname, 0.0)}."
                )
        best["resource_warnings"] = res_warnings
    return best


def _solve_air_blueprint(air_role, air_era, target_range_km, resource_info):
    base_range = {1936: 520, 1938: 620, 1940: 700, 1942: 780}[air_era]
    era_scale = {1936: 0.80, 1938: 1.00, 1940: 1.25, 1942: 1.45}[air_era]

    loadouts = {
        "air_superiority": ("4x_heavy_mg", {"ic": 26.0, "air_attack": 32.0 * era_scale, "air_defense": 18.0 * era_scale, "agility": 58.0 * era_scale, "ground_attack": 0.0, "naval_attack": 0.0}),
        "cas": ("2x_small_bomb_bay_cannon", {"ic": 27.5, "air_attack": 8.0 * era_scale, "air_defense": 14.0 * era_scale, "agility": 42.0 * era_scale, "ground_attack": 28.0 * era_scale, "naval_attack": 4.0}),
        "naval_bomber": ("torpedo_mounting_radar", {"ic": 28.0, "air_attack": 6.0 * era_scale, "air_defense": 14.0 * era_scale, "agility": 38.0 * era_scale, "ground_attack": 2.0, "naval_attack": 30.0 * era_scale}),
    }
    weapon_name, base = loadouts[air_role]

    rubber_bal = resource_info["balances"].get("rubber")
    rubber_short = resource_info["shortfalls"].get("rubber", 0.0) > 0.0 or (rubber_bal is not None and rubber_bal <= 0.0)

    candidates = []
    airframe_opts = (
        ("small_airframe", base_range, 1.0, 0.0),
        ("medium_airframe", base_range + 650, 1.55, -10.0),
    )
    for af_name, af_range, af_ic_mult, af_agility_delta in airframe_opts:
        for use_drop_tanks in (False, True):
            for use_extra_fuel in (False, True):
                for surv_mod in ("self_sealing_fuel_tanks", "armor_plates"):
                    rng = af_range + (280 if use_drop_tanks else 0) + (340 if use_extra_fuel else 0)
                    if rng < target_range_km:
                        continue
                    ic = base["ic"] * af_ic_mult + (1.2 if use_drop_tanks else 0.0) + (1.6 if use_extra_fuel else 0.0) + (1.5 if surv_mod == "self_sealing_fuel_tanks" else 1.2)
                    air_def = base["air_defense"] + (6.0 if surv_mod == "self_sealing_fuel_tanks" else 4.0) - (2.0 if use_extra_fuel else 0.0)
                    agility = max(15.0, base["agility"] + af_agility_delta - (2.0 if surv_mod == "armor_plates" else 0.0) - (1.5 if use_extra_fuel else 0.0))
                    air_atk = base["air_attack"]
                    grd_atk = base["ground_attack"]
                    nav_atk = base["naval_attack"]

                    if air_role == "air_superiority":
                        agility_factor = agility / 50.0
                        score = (air_atk * air_def * agility_factor) / ic
                    elif air_role == "cas":
                        score = grd_atk / ic
                    else:
                        score = nav_atk / ic

                    # Slight preference for drop_tanks over extra_fuel_tanks / medium airframe if range already satisfied
                    if af_name == "medium_airframe":
                        score *= 0.85
                    if use_extra_fuel:
                        score *= 0.96

                    modules = [weapon_name, surv_mod]
                    if use_drop_tanks:
                        modules.append("drop_tanks")
                    if use_extra_fuel:
                        modules.append("extra_fuel_tanks")

                    candidates.append({
                        "_score": score,
                        "role": air_role,
                        "tech_era": air_era,
                        "airframe": af_name,
                        "engine": f"single_engine_{ {1936: 1, 1938: 2, 1940: 3, 1942: 4}[air_era] }" if af_name == "small_airframe" else f"twin_engine_{ {1936: 1, 1938: 2, 1940: 3, 1942: 4}[air_era] }",
                        "modules": modules,
                        "uses_drop_tanks": use_drop_tanks,
                        "uses_self_sealing_fuel_tanks": surv_mod == "self_sealing_fuel_tanks",
                        "target_air_range_km": target_range_km,
                        "stats": {
                            "ic_cost": round(ic, 2),
                            "range_km": rng,
                            "air_attack": round(air_atk, 1),
                            "air_defense": round(air_def, 1),
                            "agility": round(agility, 1),
                            "ground_attack": round(grd_atk, 1),
                            "naval_attack": round(nav_atk, 1),
                            "efficiency_metric": round(score, 2),
                        },
                        "resource_cost_per_line": {
                            "aluminium": 2 if af_name == "small_airframe" else 3,
                            "rubber": 2 if surv_mod == "self_sealing_fuel_tanks" else 1,
                        },
                        "rubber_shortage_note": "Rubber is 0 or in deficit; self-sealing fuel tanks increase rubber strain." if (rubber_short and surv_mod == "self_sealing_fuel_tanks") else None,
                    })

    candidates.sort(key=lambda c: -c["_score"])
    best = candidates[0]
    best.pop("_score", None)
    return best


def _audit_air_wings(state, resource_info):
    air = _dict(_dict(state.get("military")).get("air"))
    wings = [w for w in _list(air.get("wings")) if isinstance(w, dict)]
    total_aircraft = 0
    idle_wings = 0
    training_wings = 0
    active_wings = 0

    for w in wings:
        cnt = _as_int(w.get("aircraft_count"), _as_int(w.get("aircraft"), 0)) or 0
        total_aircraft += max(0, cnt)
        is_train = bool(w.get("training"))
        region = _as_int(w.get("assigned_region"), _as_int(w.get("region"), 0)) or 0
        mm = _as_int(w.get("mission_mask"), 0) or 0
        sup_on = bool(_dict(w.get("air_superiority")).get("enabled"))
        int_on = bool(_dict(w.get("interception")).get("enabled"))
        has_mission = mm > 0 or sup_on or int_on or region > 0
        if is_train:
            training_wings += 1
        elif has_mission:
            active_wings += 1
        else:
            idle_wings += 1

    producing_planes = any(
        any(tok in row["equipment"] for tok in ("plane", "fighter", "bomber", "cas", "airframe"))
        and row["active_factories"] > 0
        for row in resource_info["producing_equipments"]
    )
    balances = resource_info["balances"]
    shortfalls = resource_info["shortfalls"]
    warnings = []

    rub_bal = balances.get("rubber")
    alu_bal = balances.get("aluminium")
    if (producing_planes or wings) and (shortfalls.get("rubber", 0.0) > 0.0 or (rub_bal is not None and rub_bal <= 0.0)):
        warnings.append(
            f"RUBBER_SHORTAGE_AIR: rubber balance={rub_bal}, shortfall={shortfalls.get('rubber', 0.0)}; "
            "producing planes with 0 rubber severely penalizes aircraft factory output."
        )
    if (producing_planes or wings) and (shortfalls.get("aluminium", 0.0) > 0.0 or (alu_bal is not None and alu_bal <= 0.0)):
        warnings.append(
            f"ALUMINIUM_SHORTAGE_AIR: aluminium balance={alu_bal}, shortfall={shortfalls.get('aluminium', 0.0)}; "
            "aircraft production output is throttled."
        )

    # Airbase overcrowding check (200 planes per air_base level)
    airbase_lvl_by_state = {}
    for loc in _list(_dict(state.get("construction")).get("locations")):
        if not isinstance(loc, dict):
            continue
        sid = _as_int(loc.get("id") or loc.get("state_id"), 0) or 0
        for b in _list(_dict(loc.get("decision_info")).get("buildings")):
            if isinstance(b, dict) and str(b.get("name") or "").lower() == "air_base":
                airbase_lvl_by_state[sid] = _as_int(b.get("level"), 0) or 0
    planes_by_state = {}
    for w in wings:
        bs = _as_int(w.get("base_state"), 0) or 0
        if bs > 0:
            planes_by_state[bs] = planes_by_state.get(bs, 0) + max(0, _as_int(w.get("aircraft_count") or w.get("aircraft"), 0) or 0)
    overcrowded_airbases = []
    for bs, pcnt in sorted(planes_by_state.items()):
        cap = airbase_lvl_by_state.get(bs, 0) * 200
        if cap > 0 and pcnt > cap:
            overcrowded_airbases.append({"state_id": bs, "planes": pcnt, "capacity": cap, "excess": pcnt - cap})
            warnings.append(
                f"AIRBASE_OVERCROWDING: state {bs} has {pcnt}/{cap} planes (+{pcnt - cap} excess -> severe mission efficiency penalty)."
            )

    return {
        "available": bool(air.get("available") is True or wings),
        "wing_count": len(wings),
        "total_aircraft": total_aircraft,
        "active_wings": active_wings,
        "training_wings": training_wings,
        "idle_wings": idle_wings,
        "producing_aircraft": producing_planes,
        "rubber_balance": rub_bal,
        "aluminium_balance": alu_bal,
        "overcrowded_airbases": overcrowded_airbases,
        "warnings": warnings,
    }


def _solve_navy_blueprints(navy_role, navy_era, done_techs):
    era_scale = {1936: 0.90, 1938: 1.00, 1940: 1.15, 1942: 1.30}[navy_era]
    has_snorkel = "basic_submarine_snorkel" in done_techs or "improved_submarine_snorkel" in done_techs or navy_era >= 1940
    all_roles = {
        "screen_dd": {
            "role": "screen_dd",
            "tech_era": navy_era,
            "hull": f"ship_hull_light_{ {1936: 1, 1938: 2, 1940: 3, 1942: 4}[navy_era] }",
            "modules": ["light_battery_1", "torpedo_launcher_1", "depth_charge_thrower", "sonar_1", "max_light_engine"],
            "stats": {
                "dockyard_ic": round(1150.0, 1),
                "speed_knots": round(36.5 * (1.0 + 0.03 * (navy_era - 1936) / 2), 1),
                "surface_visibility": 10.0,
                "torpedo_attack": round(28.0 * era_scale, 1),
                "sub_attack": round(16.0 * era_scale, 1),
            },
            "doctrine_note": "Cheap high-speed low-visibility screen & ASW destroyer; maintain >= 4 screens per capital ship.",
        },
        "light_cruiser_screen_killer": {
            "role": "light_cruiser_screen_killer",
            "tech_era": navy_era,
            "hull": f"ship_hull_cruiser_{ {1936: 1, 1938: 2, 1940: 3, 1942: 4}[navy_era] }",
            "modules": ["4x_light_cruiser_battery", "fire_control_system", "radar_or_sonar", "cruiser_armor_2", "cruiser_engine"],
            "stats": {
                "dockyard_ic": round(3600.0, 1),
                "speed_knots": 32.0,
                "light_attack": round(38.0 * era_scale, 1),
                "light_attack_per_1k_ic": round((38.0 * era_scale) / 3.6, 2),
                "armor": round(8.0 * era_scale, 1),
            },
            "doctrine_note": "Maximizes light attack per Dockyard IC with armored belt to shred enemy screens.",
        },
        "carrier_strike": {
            "role": "carrier_strike",
            "tech_era": navy_era,
            "hull": f"ship_hull_carrier_{ {1936: 1, 1938: 2, 1940: 3, 1942: 4}[navy_era] }",
            "modules": ["4x_deck_space_hangar", "carrier_armor_deck", "heavy_aa_battery", "carrier_engine"],
            "stats": {
                "dockyard_ic": round(8200.0, 1),
                "deck_space_aircraft": 60 if navy_era <= 1938 else (80 if navy_era == 1940 else 100),
                "speed_knots": 30.0,
                "max_carriers_per_task_force": 4,
            },
            "overcrowding_warning": "Strictly <= 4 carriers per task force to avoid the -20% per excess carrier sortie overcrowding penalty.",
        },
        "convoy_raider_sub": {
            "role": "convoy_raider_sub",
            "tech_era": navy_era,
            "hull": f"ship_hull_submarine_{ {1936: 1, 1938: 2, 1940: 3, 1942: 4}[navy_era] }",
            "modules": ["2x_torpedo_tubes", "sub_engine", "submarine_snorkel" if has_snorkel else "radar_warning_or_snorkel_pending"],
            "stats": {
                "dockyard_ic": round(720.0, 1),
                "sub_visibility": 0.9 if has_snorkel else 1.4,
                "torpedo_attack": round(32.0 * era_scale, 1),
                "snorkel_equipped": has_snorkel,
            },
            "doctrine_note": "Minimize surface/sub visibility with snorkel + torpedoes for convoy raiding.",
        },
    }
    return all_roles[navy_role], all_roles


def _classify_ship(ship):
    """Classify a ship entry from live navy task_forces into carrier, capital, screen, or submarine."""
    if isinstance(ship, str):
        tok = ship.strip().lower()
        role_hint = ""
    elif isinstance(ship, dict):
        tok = str(
            ship.get("type_key")
            or ship.get("hull")
            or ship.get("ship_type")
            or ship.get("equipment")
            or ship.get("type")
            or ship.get("name")
            or ""
        ).strip().lower()
        role_hint = str(ship.get("category") or ship.get("role") or "").strip().lower()
    else:
        return "unknown"

    combined = f"{tok} {role_hint}".strip()
    if any(k in combined for k in ("submarine", "ship_hull_submarine", "sub_", "u_boat", "ss_")):
        return "submarine"
    if any(k in combined for k in ("carrier", "ship_hull_carrier", "cv_")):
        return "carrier"
    if any(k in combined for k in ("battleship", "battle_cruiser", "battlecruiser", "heavy_cruiser", "super_heavy", "shbb", "ship_hull_heavy", "ship_hull_super_heavy", "pocket_battleship", "bb_", "bc_", "ca_")):
        return "capital"
    if any(k in combined for k in ("destroyer", "light_cruiser", "ship_hull_light", "screen", "corvette", "frigate", "torpedo_boat", "dd_", "cl_")):
        return "screen"
    if "cruiser" in combined:
        return "capital" if "heavy" in combined else "screen"
    return "unknown"


def _audit_live_fleets(state):
    navy = _dict(_dict(state.get("military")).get("navy"))
    fleets = [f for f in _list(navy.get("fleets")) if isinstance(f, dict)]

    tf_audits = []
    screening_deficit_tfs = []
    overcrowded_carrier_tfs = []
    total_ships = 0
    total_capitals = 0
    total_screens = 0
    total_carriers = 0
    total_subs = 0

    for fleet in fleets:
        fid = fleet.get("id")
        fname = _clean_text(fleet.get("name") or "") or str(fid or "fleet")
        for tf in _list(fleet.get("task_forces")):
            if not isinstance(tf, dict):
                continue
            tf_id = tf.get("id")
            raw_ships = tf.get("ships")
            counts = {"carrier": 0, "capital": 0, "screen": 0, "submarine": 0, "unknown": 0}
            if isinstance(raw_ships, list):
                for s in raw_ships:
                    cls = _classify_ship(s)
                    counts[cls] = counts.get(cls, 0) + 1
            elif isinstance(tf.get("composition"), dict):
                for k, v in tf["composition"].items():
                    cls = _classify_ship(str(k))
                    counts[cls] = counts.get(cls, 0) + max(0, _as_int(v, 0) or 0)
            elif isinstance(raw_ships, int):
                counts["unknown"] = max(0, raw_ships)

            carriers = counts["carrier"]
            capitals_total = counts["capital"] + carriers
            screens = counts["screen"]
            subs = counts["submarine"]
            ship_total = sum(counts.values())

            total_ships += ship_total
            total_capitals += capitals_total
            total_screens += screens
            total_carriers += carriers
            total_subs += subs

            ratio = round(screens / capitals_total, 2) if capitals_total > 0 else None
            screening_deficit = bool(capitals_total > 0 and screens < 4 * capitals_total)
            carrier_overcrowding = bool(carriers > 4)

            tf_warnings = []
            if screening_deficit:
                tf_warnings.append(
                    f"screening_deficit: {screens} screens vs {capitals_total} capitals (ratio {ratio:.2f}:1 < 4:1; torpedo vulnerability!)"
                )
                screening_deficit_tfs.append(tf_id)
            if carrier_overcrowding:
                tf_warnings.append(
                    f"carrier_overcrowding: {carriers} carriers (> 4 max per task force; severe sortie overcrowding penalty!)"
                )
                overcrowded_carrier_tfs.append(tf_id)

            tf_audits.append({
                "fleet_id": fid,
                "fleet_name": fname,
                "task_force_id": tf_id,
                "total_ships": ship_total,
                "screens": screens,
                "capitals": capitals_total,
                "carriers": carriers,
                "submarines": subs,
                "screen_to_capital_ratio": ratio,
                "screening_deficit": screening_deficit,
                "carrier_overcrowding": carrier_overcrowding,
                "warnings": tf_warnings,
            })

    fleet_warnings = []
    if screening_deficit_tfs:
        fleet_warnings.append(
            f"SCREENING_DEFICIT: {len(screening_deficit_tfs)} task force(s) below 4:1 screen-to-capital ratio (torpedo vulnerability)."
        )
    if overcrowded_carrier_tfs:
        fleet_warnings.append(
            f"CARRIER_OVERCROWDING: {len(overcrowded_carrier_tfs)} task force(s) exceed 4 carriers (>4 carrier sortie penalty)."
        )

    return {
        "available": bool(navy.get("available") is True or fleets),
        "fleet_count": len(fleets),
        "task_force_count": len(tf_audits),
        "total_ships": total_ships,
        "total_screens": total_screens,
        "total_capitals": total_capitals,
        "total_carriers": total_carriers,
        "total_submarines": total_subs,
        "screening_deficit_count": len(screening_deficit_tfs),
        "carrier_overcrowding_count": len(overcrowded_carrier_tfs),
        "task_forces": tf_audits,
        "warnings": fleet_warnings,
    }


def calculate_equipment_designer_optimizer(state, *, params=None, game_root=None):
    """Pure-runtime NSB/BBA/MTG designer math solver and live air/fleet audit (#19)."""
    del game_root  # Never scan disk game files; strictly pure live runtime memory.
    if not isinstance(state, dict):
        return {"available": False, "reason": "INVALID_STATE", "data_source": "live_runtime_memory"}

    try:
        import equipment_designer_solver as eds
    except ImportError:  # pragma: no cover
        from . import equipment_designer_solver as eds

    p = _dict(params)
    domain = str(p.get("domain") or "all").strip().lower()
    if domain not in ("all", "tank", "air", "navy"):
        domain = "all"
    tank_role = str(p.get("tank_role") or "medium_breakthrough").strip().lower()
    if tank_role not in ("infantry_support", "medium_breakthrough", "cheap_td", "flame_support"):
        tank_role = "medium_breakthrough"
    air_role = str(p.get("air_role") or "air_superiority").strip().lower()
    if air_role not in ("air_superiority", "cas", "naval_bomber"):
        air_role = "air_superiority"
    target_air_range_km = max(200, _as_int(p.get("target_air_range_km"), 700) or 700)
    navy_role = str(p.get("navy_role") or "screen_dd").strip().lower()
    if navy_role not in ("screen_dd", "light_cruiser_screen_killer", "carrier_strike", "convoy_raider_sub"):
        navy_role = "screen_dd"
    enemy_expected_piercing = max(0.0, _as_float(p.get("enemy_expected_piercing"), 30.0) or 30.0)

    done_techs = _extract_researched_techs(state)
    eras = _infer_domain_eras(done_techs)
    resource_info = _extract_resource_status(state)
    _, own_tag = _extract_player_identity(state)

    des = state.get("designer") if isinstance(state.get("designer"), dict) else None
    has_live_designer = bool(des and des.get("available") is True)
    prd_dom = _dict(state.get("production"))
    native_supported = bool(has_live_designer or prd_dom.get("designer_supported") is True)

    # Extract optional days_until_war from strategic_plan.war_plan for dockyard build-time feasibility
    days_until_war = _as_int(p.get("days_until_war"), None)
    if days_until_war is None:
        try:
            from datetime import date as _d_date
            cur_d = _dict(_dict(_dict(state.get("snapshot")).get("state")).get("date"))
            wp = _dict(_dict(state.get("strategic_plan")).get("war_plan"))
            t_iso = str(wp.get("target_date") or "").strip()
            if cur_d.get("year") and len(t_iso) >= 10:
                c0 = _d_date(int(cur_d["year"]), int(cur_d["month"]), int(cur_d["day"]))
                t0 = _d_date(int(t_iso[:4]), int(t_iso[5:7]), int(t_iso[8:10]))
                days_until_war = max(0, (t0 - c0).days)
        except Exception:
            days_until_war = None

    out = {
        "available": True,
        "calculator": "equipment_designer_optimizer",
        "data_source": "live_runtime_designer_ram" if has_live_designer else "live_runtime_memory",
        "player_tag": own_tag or None,
        "domain": domain,
        "tech_eras": eras,
        "researched_tech_count": len(done_techs),
        **(
            {
                "live_designer_meta": {
                    "dlc": des.get("dlc"),
                    "xp": des.get("xp"),
                    "unlocked_module_count": len(des.get("unlocked_modules") or []),
                    "designable_type_count": len(des.get("designable_types") or []),
                    "existing_variant_count": len(des.get("existing_variants") or []),
                }
            }
            if has_live_designer
            else {}
        ),
        "native_designer_support": (
            {
                "create_equipment_variant_native": True,
                "supported": ["equipment.designer_observe", "equipment.create_variant"],
                "preview_mode_hint": "Pass parameter=1 to equipment.create_variant for zero-XP native HOI4 preview (exact XP, stats, thrust/weight), then parameter=0 to create.",
                "available_production_action": "production.create",
            }
            if native_supported
            else {
                "create_equipment_variant_native": False,
                "reason": "Native equipment designer bindings are not active on this build; blueprints are mathematical design guides.",
                "available_production_action": "production.create",
                "available_production_hint": "Existing unlocked equipment variants can be produced via production.create.",
            }
        ),
    }

    ready_actions = []
    if domain in ("all", "tank"):
        live_tank = eds.solve_live_tank_designer(des, tank_role, enemy_expected_piercing, resource_info) if has_live_designer else None
        if live_tank is not None:
            out["tank_blueprint"] = live_tank
            if isinstance(live_tank.get("ready_action"), dict):
                ready_actions.append({"domain": "tank", "role": tank_role, **live_tank["ready_action"]})
        else:
            fallback_role = "infantry_support" if tank_role == "flame_support" else tank_role
            out["tank_blueprint"] = _solve_tank_blueprint(fallback_role, eras["tank"], enemy_expected_piercing, resource_info)
    if domain in ("all", "air"):
        live_air = eds.solve_live_air_designer(des, air_role, target_air_range_km, resource_info) if has_live_designer else None
        if live_air is not None:
            out["air_blueprint"] = live_air
            if isinstance(live_air.get("ready_action"), dict):
                ready_actions.append({"domain": "air", "role": air_role, **live_air["ready_action"]})
        else:
            out["air_blueprint"] = _solve_air_blueprint(air_role, eras["air"], target_air_range_km, resource_info)
        out["air_wing_audit"] = _audit_air_wings(state, resource_info)
    if domain in ("all", "navy"):
        live_navy = eds.solve_live_navy_designer(des, navy_role, resource_info, days_until_war=days_until_war) if has_live_designer else None
        if live_navy is not None:
            primary_ship, all_ship_roles = live_navy
            out["navy_blueprint"] = primary_ship
            out["navy_role_blueprints"] = all_ship_roles
            if isinstance(primary_ship.get("ready_action"), dict):
                ready_actions.append({"domain": "navy", "role": primary_ship.get("role", navy_role), **primary_ship["ready_action"]})
        else:
            primary_ship, all_ship_roles = _solve_navy_blueprints(navy_role, eras["navy"], done_techs)
            out["navy_blueprint"] = primary_ship
            out["navy_role_blueprints"] = all_ship_roles
        out["fleet_audit"] = _audit_live_fleets(state)

    if ready_actions:
        out["ready_actions"] = ready_actions

    return out

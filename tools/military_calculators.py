"""Military frontline allocation and combat what-if calculators for HOI4-Agent-Bridge.

Pure Python stdlib, zero cheats, zero fog-of-war peeking:
- `calculate_frontline_allocator`: balances divisions across active frontline sectors and
  unguarded coastal ports with anti-gap floors, supply caps, strategic reserves, and
  supply hub motorization recommendations.
- `calculate_combat_whatif`: evaluates attacker vs user-supplied enemy profile using
  exact `hoi4_defines` combat width, terrain, river, fort, piercing, and hit-avoidance
  formulas without ever inspecting hidden enemy divisions.
"""

import math

try:
    import campaign_guards as cg
    import hoi4_defines
    import map_and_tree_intel as mti
    import template_calculator as tc
    import theater_map as tm
except ImportError:
    from . import campaign_guards as cg
    from . import hoi4_defines
    from . import map_and_tree_intel as mti
    from . import template_calculator as tc
    from . import theater_map as tm


ENEMY_PROFILES = {
    "infantry_basic": {
        "defense": 240.0,
        "soft_attack": 70.0,
        "hard_attack": 10.0,
        "breakthrough": 25.0,
        "armor": 0.0,
        "piercing": 5.0,
        "hardness": 0.0,
        "max_org": 55.0,
        "entrenchment": 0.05,
        "enemy_divs": 2,
    },
    "infantry_entrenched": {
        "defense": 280.0,
        "soft_attack": 85.0,
        "hard_attack": 14.0,
        "breakthrough": 30.0,
        "armor": 0.0,
        "piercing": 15.0,
        "hardness": 0.0,
        "max_org": 60.0,
        "entrenchment": 0.25,
        "enemy_divs": 2,
    },
    "armor_medium": {
        "defense": 180.0,
        "soft_attack": 160.0,
        "hard_attack": 85.0,
        "breakthrough": 220.0,
        "armor": 65.0,
        "piercing": 60.0,
        "hardness": 0.55,
        "max_org": 35.0,
        "entrenchment": 0.10,
        "enemy_divs": 2,
    },
    "custom": {
        "defense": 200.0,
        "soft_attack": 60.0,
        "hard_attack": 10.0,
        "breakthrough": 25.0,
        "armor": 0.0,
        "piercing": 5.0,
        "hardness": 0.0,
        "max_org": 50.0,
        "entrenchment": 0.0,
        "enemy_divs": 2,
    },
}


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


def _unit_org_ratio(unit, ratio_scale):
    if not isinstance(unit, dict):
        return None
    for key in ("readiness", "combat_readiness"):
        obj = unit.get(key)
        if isinstance(obj, dict) and obj.get("available") is not False:
            raw = obj.get("organization_ratio_raw")
            if raw is not None:
                try:
                    val = float(raw) / max(1.0, float(ratio_scale))
                    return max(0.0, min(1.0, val))
                except (TypeError, ValueError):
                    pass
    return None


def _loc_state_name(state, prov_meta, sid):
    if not isinstance(sid, int) or sid <= 0:
        return ""
    loc_entries = ((state.get("localization") or {}).get("entries") or {}) if isinstance(state, dict) else {}
    loc = loc_entries.get(f"STATE_{sid}")
    if isinstance(loc, str) and loc.strip():
        return mti.strip_paradox_escapes(loc)
    for meta in prov_meta.values():
        if meta.get("state_id") == sid and meta.get("state_name"):
            return mti.strip_paradox_escapes(meta["state_name"])
    return f"State {sid}"


def _build_real_enemy_border_sectors(state, prov_meta, parsed_map, fl_info):
    """Fallback sector builder for prewar/expected-enemy borders when wartime_front_sectors is absent."""
    if not parsed_map:
        return []
    own_cid = int(parsed_map.get("own_cid") or 0)
    rt_provs = parsed_map.get("provinces") or {}
    cid_to_tag = parsed_map.get("cid_to_tag") or {}
    enemies = cg.real_enemy_ids(state)
    if not own_cid or not enemies:
        return []

    mil = (state.get("military") or {}) if isinstance(state, dict) else {}
    units = [u for u in (mil.get("units") or []) if isinstance(u, dict)]
    armies = [a for a in ((mil.get("armies") or {}).get("targets") or []) if isinstance(a, dict)]

    holding_at = {}
    incoming_to = {}
    for u in units:
        p = u.get("province")
        d = int(u.get("destination") or 0)
        if isinstance(p, int) and p > 0 and d == 0:
            holding_at[p] = holding_at.get(p, 0) + 1
        elif d > 0:
            incoming_to[d] = incoming_to.get(d, 0) + 1

    prov_to_armies = {}
    for a in armies:
        a_idx = a.get("index")
        if a_idx is None:
            continue
        for o in ((a.get("battle_plan_tree") or {}).get("orders") or []):
            if isinstance(o, dict) and o.get("native_type") == 2 and not o.get("auxiliary") and not o.get("fallback"):
                for pid in (o.get("provinces") or []):
                    if isinstance(pid, int):
                        prov_to_armies.setdefault(pid, set()).add(a_idx)
        for r in ((a.get("frontline_roots") or {}).get("orders") or []):
            if isinstance(r, dict):
                for pid in (r.get("provinces") or []):
                    if isinstance(pid, int):
                        prov_to_armies.setdefault(pid, set()).add(a_idx)

    border_enemies = {}
    border_edges = {}
    for pid, prow in rt_provs.items():
        if int(prow.get("c") or 0) != own_cid:
            continue
        adj_e = set()
        own_nbrs = []
        for edge in (prow.get("e") or []):
            if not isinstance(edge, (list, tuple)) or not edge:
                continue
            dst = int(edge[0])
            kind = int(edge[1]) if len(edge) > 1 else 0
            if kind not in (0, 1, 2):
                continue
            dc = int((rt_provs.get(dst) or {}).get("c") or 0)
            if dc in enemies:
                adj_e.add(cid_to_tag.get(dc, f"CID_{dc}"))
            elif dc == own_cid:
                own_nbrs.append(dst)
        if adj_e:
            border_enemies[pid] = adj_e
            border_edges[pid] = own_nbrs

    visited = set()
    sectors = []
    for start_pid in sorted(border_enemies):
        if start_pid in visited:
            continue
        comp = []
        stack = [start_pid]
        visited.add(start_pid)
        while stack:
            cur = stack.pop()
            comp.append(cur)
            for nb in border_edges.get(cur, ()):
                if nb in border_enemies and nb not in visited:
                    visited.add(nb)
                    stack.append(nb)
        comp.sort()
        state_cnt = {}
        sec_enemies = set()
        sec_armies = set()
        sec_divs = 0
        for pid in comp:
            prow = rt_provs.get(pid) or {}
            sid = prow.get("s") or (prov_meta.get(pid) or {}).get("state_id") or 0
            sname = _loc_state_name(state, prov_meta, sid) or (f"State {sid}" if sid else f"Prov {pid}")
            state_cnt[sname] = state_cnt.get(sname, 0) + 1
            sec_enemies.update(border_enemies[pid])
            sec_armies.update(prov_to_armies.get(pid, ()))
            sec_divs += holding_at.get(pid, 0) + incoming_to.get(pid, 0)
        snames = [k for k, _ in sorted(state_cnt.items(), key=lambda kv: (-kv[1], kv[0]))][:6]
        sectors.append({
            "province_count": len(comp),
            "provinces": comp,
            "provinces_sample": comp[:10],
            "state_names": snames,
            "enemies": sorted(sec_enemies),
            "assigned_armies": sorted(sec_armies),
            "own_divisions": sec_divs,
        })
    return sectors


def _sector_quadrant_tags(provs_list, coords, own_centroid):
    if not coords or own_centroid is None or not provs_list:
        return set()
    pts = [coords[p] for p in provs_list if p in coords]
    if not pts:
        return set()
    cx = sum(x for x, _ in pts) / len(pts)
    cz = sum(z for _, z in pts) / len(pts)
    dx = cx - own_centroid[0]
    dz = cz - own_centroid[1]
    tags = set()
    if abs(dz) >= abs(dx) * 0.5:
        tags.add("north" if dz >= 0 else "south")
    if abs(dx) >= abs(dz) * 0.5:
        tags.add("east" if dx >= 0 else "west")
    return tags


def _match_weight_key(sector, key):
    k = str(key or "").strip().lower()
    if not k:
        return False
    if sector["kind"] == "port_garrison":
        return k in ("coastal_ports", "ports", "port_garrison", "coastal")
    if k in str(sector["name"]).lower():
        return True
    for sname in sector.get("state_names") or []:
        if k in sname.lower() or sname.lower() in k:
            return True
    for en in sector.get("enemies") or []:
        if k == en.lower():
            return True
    if k in (sector.get("quadrants") or ()):
        return True
    return False


def _inspect_truck_stockpile(state):
    """Return `(known, stockpile, has_deficit)` for motorized_equipment from state['inventory']."""
    inv = state.get("inventory") if isinstance(state, dict) else None
    if not isinstance(inv, dict) or inv.get("available") is False:
        return False, 0.0, False

    known = False
    stockpile = 0.0
    has_deficit = False

    sh = inv.get("shortages")
    if isinstance(sh, dict) and sh.get("available") is not False:
        scale = _as_float(sh.get("fixed_scale"), 100000.0) or 100000.0
        for row in (sh.get("entries") or []):
            if not isinstance(row, dict):
                continue
            arch = str(row.get("archetype") or "").strip().lower()
            if arch == "motorized_equipment":
                known = True
                if row.get("stockpile") is not None:
                    stockpile = max(stockpile, _as_float(row.get("stockpile"), 0.0) or 0.0)
                elif row.get("stockpile_raw") is not None:
                    stockpile = max(stockpile, (_as_float(row.get("stockpile_raw"), 0.0) or 0.0) / scale)
                def_v = _as_float(row.get("deficit"), None)
                if def_v is None and row.get("deficit_raw") is not None:
                    def_v = (_as_float(row.get("deficit_raw"), 0.0) or 0.0) / scale
                if def_v is None and row.get("balance_raw") is not None:
                    def_v = -((_as_float(row.get("balance_raw"), 0.0) or 0.0) / scale)
                if def_v is not None and def_v > 0.0:
                    has_deficit = True

    raw_scale = _as_float(inv.get("raw_per_equipment_unit"), 100000.0) or 100000.0
    entries = inv.get("entries")
    if isinstance(entries, list):
        matched_entries = False
        entry_qty = 0.0
        for row in entries:
            if not isinstance(row, dict):
                continue
            eq = str(row.get("equipment") or "").strip().lower()
            arch = str(row.get("archetype") or "").strip().lower()
            if eq.startswith("motorized_equipment") or arch == "motorized_equipment":
                matched_entries = True
                q = _as_float(row.get("quantity"), None)
                if q is None and row.get("amount_raw") is not None:
                    q = (_as_float(row.get("amount_raw"), 0.0) or 0.0) / raw_scale
                if q is not None:
                    entry_qty += max(0.0, q)
        if matched_entries:
            known = True
            stockpile = max(stockpile, entry_qty)
        elif inv.get("entries_complete") is True:
            known = True

    nonzero = inv.get("nonzero")
    if isinstance(nonzero, list):
        nz_qty = 0.0
        matched_nz = False
        for item in nonzero:
            if isinstance(item, (list, tuple)) and len(item) >= 2:
                eq = str(item[0] or "").strip().lower()
                if eq.startswith("motorized_equipment"):
                    matched_nz = True
                    nz_qty += max(0.0, _as_float(item[1], 0.0) or 0.0)
            elif isinstance(item, dict):
                eq = str(item.get("equipment") or "").strip().lower()
                if eq.startswith("motorized_equipment"):
                    matched_nz = True
                    nz_qty += max(0.0, _as_float(item.get("quantity"), 0.0) or 0.0)
        if matched_nz:
            known = True
            stockpile = max(stockpile, nz_qty)
        elif inv.get("entries_complete") is True:
            known = True

    sp_map = inv.get("stockpile")
    if isinstance(sp_map, dict):
        for k, v in sp_map.items():
            if str(k or "").strip().lower().startswith("motorized_equipment"):
                known = True
                stockpile = max(stockpile, _as_float(v, 0.0) or 0.0)

    if inv.get("motorized_equipment") is not None and not isinstance(inv.get("motorized_equipment"), dict):
        known = True
        stockpile = max(stockpile, _as_float(inv.get("motorized_equipment"), 0.0) or 0.0)

    return known, stockpile, has_deficit


def calculate_frontline_allocator(state, *, params=None, game_root=None):
    """Allocate land divisions across active wartime/border sectors, port garrisons, and reserve."""
    if not isinstance(state, dict):
        return {"available": False, "reason": "INVALID_STATE"}
    mil = state.get("military") if isinstance(state.get("military"), dict) else {}
    if not mil or mil.get("available") is False:
        return {"available": False, "reason": "MILITARY_DOMAIN_UNAVAILABLE"}

    p = dict(params) if isinstance(params, dict) else {}
    reserve_fraction = max(0.0, min(0.8, _as_float(p.get("reserve_fraction"), 0.0)))
    army_cap = max(1, _as_int(p.get("army_cap"), 24))
    include_port_garrison = bool(p.get("include_port_garrison", True))
    user_weights = p.get("sector_weights") if isinstance(p.get("sector_weights"), dict) else None

    root = mti._resolve_game_root(game_root)
    meta = mti.load_map_metadata(str(root) if root else "")
    prov_meta = meta["provinces"]
    parsed_map = mti._parse_runtime_map(state)
    rt_provs = (parsed_map or {}).get("provinces") or {}

    fl_info = mti.analyze_frontlines(state, game_root=game_root)
    per_army = fl_info.get("per_army") or {}
    units = [u for u in (mil.get("units") or []) if isinstance(u, dict)]
    armies = [a for a in ((mil.get("armies") or {}).get("targets") or []) if isinstance(a, dict)]

    # Count total divisions reliably from units list or unique army members.
    if units:
        total_divs = len(units)
    else:
        member_ids = set()
        for a in armies:
            member_ids.update(x for x in (a.get("members") or []) if isinstance(x, str) and x)
        total_divs = len(member_ids)

    # Optional coordinates for compass quadrant matching ("North", "East", etc.).
    coords = tm.load_province_coords(str(root) if root else "") if root else {}
    own_cid = int((parsed_map or {}).get("own_cid") or cg.own_country_id(state) or 0)
    own_pts = [
        coords[pid] for pid, prow in rt_provs.items()
        if int(prow.get("c") or 0) == own_cid and pid in coords
    ]
    own_centroid = (
        (sum(x for x, _ in own_pts) / len(own_pts), sum(z for _, z in own_pts) / len(own_pts))
        if own_pts else None
    )

    # Build frontline sectors from wartime_front_sectors, or prewar real-enemy borders, or active armies.
    raw_sectors = list(((fl_info.get("wartime_front_sectors") or {}).get("sectors") or []))
    sector_source = "wartime_front_sectors"
    if not raw_sectors:
        raw_sectors = _build_real_enemy_border_sectors(state, prov_meta, parsed_map, fl_info)
        sector_source = "prewar_enemy_borders"
    if not raw_sectors:
        sector_source = "active_armies"
        for a_idx, pstat in sorted(per_army.items()):
            if pstat.get("has_frontline"):
                snames = pstat.get("states") or [s.get("name") for s in (pstat.get("occupied_states") or []) if s.get("name")]
                provs_s = [s.get("province") for s in (pstat.get("sample_provinces") or []) if isinstance(s.get("province"), int)]
                raw_sectors.append({
                    "province_count": int(pstat.get("front_provinces") or len(provs_s) or 1),
                    "provinces_sample": provs_s,
                    "state_names": snames,
                    "enemies": [],
                    "assigned_armies": [a_idx],
                    "own_divisions": int(pstat.get("logistics", {}).get("front_divisions") or 0),
                })

    sectors = []
    frontline_state_names = set()
    for idx, rs in enumerate(raw_sectors):
        p_cnt = max(1, int(rs.get("province_count") or 1))
        snames = [s for s in (rs.get("state_names") or []) if s]
        frontline_state_names.update(s.lower() for s in snames)
        enemies = list(rs.get("enemies") or [])
        assigned = list(rs.get("assigned_armies") or [])
        provs_list = list(rs.get("provinces") or rs.get("provinces_sample") or [])

        vp_total = 0
        for pid in provs_list:
            rt_vp = int((rt_provs.get(pid) or {}).get("vp") or 0)
            st_vp = int((prov_meta.get(pid) or {}).get("vp") or 0)
            vp_total += max(rt_vp, st_vp)

        # Anti-gap floor: at least 1 division per 1-2 boundary provinces.
        min_hold = max(1, math.ceil(p_cnt / 2))

        # Supply capacity from live per_army logistics if available, else per-province estimate.
        assigned_sustained = 0
        has_overload = False
        sup_pcts = []
        for a_idx in assigned:
            log = (per_army.get(a_idx) or {}).get("logistics") or {}
            if log:
                sust = _as_int(log.get("sustained_divisions"))
                if sust is not None:
                    assigned_sustained += sust
                if log.get("over_supply_capacity"):
                    has_overload = True
                avg_sp = _as_float(log.get("avg_supply_pct"))
                if avg_sp is not None:
                    sup_pcts.append(avg_sp)

        if has_overload and assigned_sustained > 0:
            max_supply = max(1, assigned_sustained)
        else:
            est_cap = max(min_hold, p_cnt * 3)
            max_supply = max(est_cap, assigned_sustained) if assigned_sustained > 0 else est_cap

        cur_divs = int(rs.get("own_divisions") or 0)
        if cur_divs == 0 and assigned:
            for a in armies:
                if a.get("index") in assigned:
                    cur_divs += len(a.get("members") or [])

        name = " / ".join(snames[:2]) if snames else (f"Front ({','.join(enemies[:2])})" if enemies else f"Sector {idx + 1}")
        avg_sup_pct = round(sum(sup_pcts) / len(sup_pcts), 1) if sup_pcts else None

        sectors.append({
            "sector_id": f"sector_{idx + 1}",
            "name": name,
            "kind": "frontline",
            "state_names": snames,
            "enemies": enemies,
            "province_count": p_cnt,
            "vp_total": vp_total,
            "quadrants": sorted(_sector_quadrant_tags(provs_list, coords, own_centroid)),
            "assigned_armies": assigned,
            "min_hold_divs": min_hold,
            "max_supply_divs": max_supply,
            "current_divs": cur_divs,
            "supply_bottleneck": bool(has_overload or cur_divs > max_supply or (avg_sup_pct is not None and avg_sup_pct < 85.0)),
            "avg_supply_pct": avg_sup_pct,
            "auto_score": p_cnt * (1.0 + 0.05 * min(vp_total, 40)),
        })

    # Optional coastal port garrison sector (wartime unguarded / en-route ports or explicit weight).
    port_info = cg.find_unguarded_coastal_ports(state) if include_port_garrison else None
    wants_ports = bool(user_weights and any(k.lower() in ("coastal_ports", "ports", "port_garrison") for k in user_weights))
    if include_port_garrison and (port_info or wants_ports):
        unguarded_ports = (port_info or {}).get("ports") or []
        en_route_ports = (port_info or {}).get("en_route_ports") or []
        port_states = list(dict.fromkeys(
            p.get("state_name") for p in (unguarded_ports + en_route_ports) if p.get("state_name")
        ))
        port_provs = [p.get("province") for p in (unguarded_ports + en_route_ports) if isinstance(p.get("province"), int)]
        port_vp = sum(int(p.get("vp") or 0) for p in (unguarded_ports + en_route_ports))

        # Count current divisions on area_defense or en-route to those ports.
        area_def_divs = 0
        area_armies = []
        for a_idx, pstat in per_army.items():
            if pstat.get("has_area_defense"):
                area_armies.append(a_idx)
                area_def_divs += int(pstat.get("members") or 0)
        en_route_cnt = sum(int(p.get("incoming_units") or 0) for p in en_route_ports)
        port_cnt = max(1, len(unguarded_ports) + len(en_route_ports)) if (unguarded_ports or en_route_ports) else 1
        min_hold_ports = max(1, len((port_info or {}).get("recommended_area_defense_states") or []) or len(unguarded_ports) or 1)
        sectors.append({
            "sector_id": "coastal_ports",
            "name": "coastal_ports",
            "kind": "port_garrison",
            "state_names": port_states,
            "enemies": [],
            "province_count": port_cnt,
            "vp_total": port_vp,
            "quadrants": sorted(_sector_quadrant_tags(port_provs, coords, own_centroid)),
            "assigned_armies": area_armies,
            "min_hold_divs": min_hold_ports,
            "max_supply_divs": max(min_hold_ports, port_cnt * 3),
            "current_divs": area_def_divs + en_route_cnt,
            "supply_bottleneck": False,
            "avg_supply_pct": None,
            "recommended_area_defense_states": (port_info or {}).get("recommended_area_defense_states") or [],
            "auto_score": port_cnt * 1.5 + min(port_vp, 20) * 0.05,
        })

    # Compute sector weights (user override or auto border-length + VP).
    weight_source = "auto_border_and_vp"
    if sectors:
        if user_weights:
            weight_source = "user_override"
            raw_w = [0.0] * len(sectors)
            matched_flags = [False] * len(sectors)
            for ukey, uval in user_weights.items():
                wt = max(0.0, _as_float(uval, 0.0))
                if wt <= 0.0:
                    continue
                matches = [i for i, s in enumerate(sectors) if _match_weight_key(s, ukey)]
                if matches:
                    share = wt / len(matches)
                    for i in matches:
                        raw_w[i] += share
                        matched_flags[i] = True
            matched_sum = sum(raw_w)
            if matched_sum <= 0.0:
                weight_source = "auto_border_and_vp_fallback"
                tot_auto = sum(s["auto_score"] for s in sectors) or 1.0
                for s in sectors:
                    s["weight"] = round(s["auto_score"] / tot_auto, 4)
            else:
                if matched_sum < 0.99 and any(not m for m in matched_flags):
                    rem = max(0.0, 1.0 - matched_sum)
                    unmatched_auto = sum(sectors[i]["auto_score"] for i, m in enumerate(matched_flags) if not m) or 1.0
                    for i, m in enumerate(matched_flags):
                        if not m:
                            raw_w[i] = rem * (sectors[i]["auto_score"] / unmatched_auto)
                norm = sum(raw_w) or 1.0
                for i, s in enumerate(sectors):
                    s["weight"] = round(raw_w[i] / norm, 4)
        else:
            tot_auto = sum(s["auto_score"] for s in sectors) or 1.0
            for s in sectors:
                s["weight"] = round(s["auto_score"] / tot_auto, 4)

    # Integer division allocation respecting anti-gap floors and supply caps.
    if total_divs > 0 and reserve_fraction > 0.0:
        reserve_divs = min(total_divs, max(1, int(round(total_divs * reserve_fraction))))
    else:
        reserve_divs = 0
    allocatable = max(0, total_divs - reserve_divs)

    recs = [0] * len(sectors)
    if sectors and allocatable > 0:
        remaining = allocatable
        # Pass 1: satisfy anti-gap floor min(min_hold_divs, max_supply_divs) by priority.
        order = sorted(range(len(sectors)), key=lambda i: (sectors[i]["weight"], sectors[i]["min_hold_divs"]), reverse=True)
        for i in order:
            if remaining <= 0:
                break
            floor_need = min(sectors[i]["min_hold_divs"], sectors[i]["max_supply_divs"])
            give = min(remaining, floor_need)
            recs[i] = give
            remaining -= give

        # Pass 2: distribute remaining divisions proportionally toward target = allocatable * weight, capped at max_supply_divs.
        while remaining > 0:
            eligible = [i for i in range(len(sectors)) if recs[i] < sectors[i]["max_supply_divs"]]
            if not eligible:
                break
            # Pick sector most below its proportional target.
            best_i = max(
                eligible,
                key=lambda i: (allocatable * sectors[i]["weight"] - recs[i], sectors[i]["weight"], -recs[i]),
            )
            recs[best_i] += 1
            remaining -= 1

        # Excess divisions beyond all supply caps stay in strategic reserve rather than overloading fronts.
        if remaining > 0:
            reserve_divs += remaining

    allocated_divs = sum(recs)
    sector_rows = []
    bottlenecks = []
    for i, s in enumerate(sectors):
        rec_d = recs[i]
        cur_d = s["current_divs"]
        delta_d = rec_d - cur_d
        rec_armies = math.ceil(rec_d / army_cap) if rec_d > 0 else 0
        row = {
            "sector_id": s["sector_id"],
            "name": s["name"],
            "kind": s["kind"],
            "state_names": s["state_names"],
            "enemies": s["enemies"],
            "province_count": s["province_count"],
            "vp_total": s["vp_total"],
            "weight": s["weight"],
            "min_hold_divs": s["min_hold_divs"],
            "max_supply_divs": s["max_supply_divs"],
            "current_divs": cur_d,
            "recommended_divs": rec_d,
            "delta_divs": delta_d,
            "recommended_armies": rec_armies,
            "assigned_armies": s["assigned_armies"],
            "supply_bottleneck": s["supply_bottleneck"],
            **({"avg_supply_pct": s["avg_supply_pct"]} if s["avg_supply_pct"] is not None else {}),
            **({"recommended_area_defense_states": s["recommended_area_defense_states"]} if s.get("recommended_area_defense_states") else {}),
        }
        sector_rows.append(row)
        if s["supply_bottleneck"]:
            bottlenecks.append({
                "sector_id": s["sector_id"],
                "name": s["name"],
                "current_divs": cur_d,
                "max_supply_divs": s["max_supply_divs"],
                "avg_supply_pct": s["avg_supply_pct"],
                "assigned_armies": s["assigned_armies"],
            })

    # Supply node motorization recommendations.
    sn_obj = mil.get("supply_nodes") if isinstance(mil.get("supply_nodes"), dict) else {}
    moto_recs = []
    motorization_note = None
    truck_known, truck_stock, truck_deficit = _inspect_truck_stockpile(state)
    insufficient_trucks = bool(truck_known and (truck_stock <= 0.0 or (truck_deficit and truck_stock < 50.0)))
    if sn_obj.get("available") is True:
        if insufficient_trucks:
            motorization_note = "Insufficient trucks in stockpile (<50); produce motorized_equipment before motorizing supply hubs."
        else:
            bottleneck_states = {
                st_n.lower()
                for b in bottlenecks
                for s in sectors if s["sector_id"] == b["sector_id"]
                for st_n in (s.get("state_names") or [])
            }
            for node in (sn_obj.get("nodes") or []):
                if not isinstance(node, dict):
                    continue
                prov = node.get("province")
                lvl = int(node.get("motorization_level") or 0)
                if not isinstance(prov, int) or prov <= 0 or node.get("can_set_motorization") is not True or lvl >= 2:
                    continue
                pub = node.get("public_context") if isinstance(node.get("public_context"), dict) else {}
                sname = mti.strip_paradox_escapes(pub.get("state_name") or (prov_meta.get(prov) or {}).get("state_name") or "")
                in_bottleneck = bool(sname and sname.lower() in bottleneck_states)
                in_front = bool(sname and sname.lower() in frontline_state_names)
                priority = 2 if in_bottleneck else (1 if in_front else 0)
                if bottlenecks or in_front or lvl == 0:
                    target_lvl = 2
                    moto_recs.append({
                        "priority": priority,
                        "operation": "supply.set_motorization",
                        "parameter": prov,
                        "secondary": target_lvl,
                        "province": prov,
                        "state_name": sname or None,
                        "current_level": lvl,
                        "recommended_level": target_lvl,
                        "reason": (
                            "bottleneck_sector_hub" if in_bottleneck
                            else ("frontline_sector_hub" if in_front else "unmotorized_hub")
                        ),
                    })
            moto_recs.sort(key=lambda x: (-x["priority"], x["current_level"], x["province"]))

    return {
        "available": True,
        "sector_source": sector_source,
        "weight_source": weight_source,
        "summary": {
            "total_divisions": total_divs,
            "allocated_divisions": allocated_divs,
            "reserve_divisions": reserve_divs,
            "reserve_fraction_requested": round(reserve_fraction, 3),
            "army_cap": army_cap,
            "sector_count": len(sector_rows),
            "bottleneck_sector_count": len(bottlenecks),
        },
        "sectors": sector_rows,
        "supply_bottlenecks": bottlenecks,
        "motorization_recommendations": moto_recs[:8],
        **({"motorization_note": motorization_note} if motorization_note else {}),
    }


def _resolve_attacker_from_state(state, params):
    """Resolve friendly division combat_stats, supply, and org from live state (never enemy state)."""
    mil = (state or {}).get("military") or {}
    trn = mil.get("training") if isinstance(mil.get("training"), dict) else {}
    templates = [t for t in (trn.get("templates") or []) if isinstance(t, dict)]
    armies = [a for a in ((mil.get("armies") or {}).get("targets") or []) if isinstance(a, dict)]
    units = [u for u in (mil.get("units") or []) if isinstance(u, dict)]
    unit_by_id = {u.get("id"): u for u in units if u.get("id")}
    ratio_scale = float(mil.get("readiness_ratio_scale") or 100000.0)

    army_idx = _as_int(params.get("army_index"))
    tmpl_idx = _as_int(params.get("template_index"))
    avg_supply_pct = 100.0
    avg_org_ratio = 1.0
    chosen_tmpl = None
    source_desc = "template"

    if army_idx is not None:
        army = next((a for a in armies if a.get("index") == army_idx), None)
        if army is None:
            return None, f"ARMY_NOT_FOUND:{army_idx}"
        source_desc = f"army:{army_idx}"
        member_ids = [uid for uid in (army.get("members") or []) if isinstance(uid, str)]
        sup_vals = []
        org_vals = []
        tid_counts = {}
        for uid in member_ids:
            u = unit_by_id.get(uid)
            if not u:
                continue
            sp = mti.extract_unit_supply_pct(u)
            if sp is not None:
                sup_vals.append(sp)
            og = _unit_org_ratio(u, ratio_scale)
            if og is not None:
                org_vals.append(og)
            u_tid = ((u.get("logistics") or {}).get("equipment") or {}).get("template_id") or u.get("template_id")
            if u_tid:
                tid_counts[u_tid] = tid_counts.get(u_tid, 0) + 1
        if sup_vals:
            avg_supply_pct = round(sum(sup_vals) / len(sup_vals), 1)
        if org_vals:
            avg_org_ratio = round(sum(org_vals) / len(org_vals), 3)
        if tmpl_idx is None and tid_counts:
            majority_tid = max(tid_counts.items(), key=lambda kv: kv[1])[0]
            chosen_tmpl = next((t for t in templates if t.get("id") == majority_tid), None)

    if tmpl_idx is not None:
        chosen_tmpl = next((t for t in templates if t.get("index") == tmpl_idx), None)
        if chosen_tmpl is None:
            return None, f"TEMPLATE_NOT_FOUND:{tmpl_idx}"

    if chosen_tmpl is None and templates:
        # Pick highest division_count template with valid combat_stats, else index 0.
        with_stats = [t for t in templates if tc._decode_stats(t.get("combat_stats"))]
        pool = with_stats or templates
        chosen_tmpl = max(pool, key=lambda t: (int(t.get("division_count") or 0), -int(t.get("index") or 0)))

    stats = tc._decode_stats(chosen_tmpl.get("combat_stats")) if chosen_tmpl else None
    if not stats:
        return None, "FRIENDLY_COMBAT_STATS_UNAVAILABLE"

    if params.get("attacker_supply_pct") is not None:
        avg_supply_pct = max(0.0, min(200.0, _as_float(params.get("attacker_supply_pct"), avg_supply_pct)))
    if params.get("attacker_org_ratio") is not None:
        avg_org_ratio = max(0.05, min(1.0, _as_float(params.get("attacker_org_ratio"), avg_org_ratio)))

    return {
        "source": source_desc,
        "template_index": chosen_tmpl.get("index"),
        "template_name": chosen_tmpl.get("name"),
        "stats": stats,
        "supply_pct": avg_supply_pct,
        "org_ratio": avg_org_ratio,
    }, None


def _detect_target_terrain_and_crossing(state, params, prov_meta, straits, parsed_map, defines_bundle):
    """Resolve target province public terrain and river/strait crossing from map metadata."""
    target_prov = _as_int(params.get("target_province"))
    from_prov = _as_int(params.get("from_province"))
    p_info = prov_meta.get(target_prov) if target_prov else None

    raw_terrain = params.get("terrain")
    if raw_terrain:
        terrain = str(raw_terrain).strip().lower()
        terrain_source = "user_override"
    elif p_info and p_info.get("terrain"):
        terrain = str(p_info["terrain"]).strip().lower()
        terrain_source = f"map_province:{target_prov}"
    else:
        terrain = "plains"
        terrain_source = "default_plains"

    if terrain not in (defines_bundle.get("terrain") or {}):
        terrain = "plains"
        terrain_source += "_fallback_plains"

    # River / strait detection from public runtime map edges & static straits.
    raw_river = params.get("river_crossing")
    detected_crossings = []
    crossing_source = "default_none"
    river_crossing = "none"

    if raw_river is not None:
        rv = str(raw_river).strip().lower()
        river_crossing = rv if rv in ("none", "small", "large") else "none"
        crossing_source = "user_override"
    elif target_prov and parsed_map:
        own_cid = int(parsed_map.get("own_cid") or 0)
        rt_provs = parsed_map.get("provinces") or {}
        edge_kinds = []
        if from_prov and from_prov in rt_provs:
            for e in (rt_provs[from_prov].get("e") or []):
                if isinstance(e, (list, tuple)) and e and int(e[0]) == target_prov:
                    k = int(e[1]) if len(e) > 1 else 0
                    edge_kinds.append((from_prov, k))
        else:
            for pid, row in rt_provs.items():
                if own_cid and int(row.get("c") or 0) != own_cid:
                    continue
                for e in (row.get("e") or []):
                    if isinstance(e, (list, tuple)) and e and int(e[0]) == target_prov:
                        k = int(e[1]) if len(e) > 1 else 0
                        edge_kinds.append((pid, k))
        for src_p, k in edge_kinds:
            kind_name = "land" if k == 0 else ("small" if k == 1 else ("large" if k == 2 else "strait"))
            detected_crossings.append({"from": src_p, "to": target_prov, "edge_kind": k, "crossing": kind_name})
        if edge_kinds:
            kinds_only = {k for _, k in edge_kinds}
            if 0 not in kinds_only:
                if 2 in kinds_only or any(k >= 3 for k in kinds_only):
                    river_crossing = "large"
                elif 1 in kinds_only:
                    river_crossing = "small"
                crossing_source = "auto_detected_all_edges"
            else:
                # At least one dry-land approach exists; note river approaches in metadata.
                if kinds_only - {0}:
                    crossing_source = "dry_approach_available"
        elif target_prov in straits:
            strait_list = straits[target_prov]
            if from_prov is None or any(s.get("to") == from_prov for s in strait_list):
                river_crossing = "large"
                crossing_source = "auto_detected_strait"
                detected_crossings.append({"from": from_prov, "to": target_prov, "crossing": "strait"})

    return {
        "target_province": target_prov,
        "from_province": from_prov,
        "terrain": terrain,
        "terrain_source": terrain_source,
        "river_crossing": river_crossing,
        "crossing_source": crossing_source,
        "detected_crossings": detected_crossings[:8],
        "state_name": (p_info or {}).get("state_name"),
    }


def calculate_combat_whatif(state, *, params=None, game_root=None):
    """Simulate a combat engagement between our live template/army and a stated enemy profile.

    Never reads hidden enemy division attributes from `state` (zero fog-of-war peeking).
    """
    if not isinstance(state, dict):
        return {"available": False, "reason": "INVALID_STATE"}
    p = dict(params) if isinstance(params, dict) else {}

    defines_bundle = hoi4_defines.get_hoi4_defines(game_root)
    defs = defines_bundle["defines"]
    root = mti._resolve_game_root(game_root)
    meta = mti.load_map_metadata(str(root) if root else "")
    parsed_map = mti._parse_runtime_map(state)

    attacker, err = _resolve_attacker_from_state(state, p)
    if err:
        return {"available": False, "reason": err}

    geo = _detect_target_terrain_and_crossing(
        state, p, meta["provinces"], meta["straits"], parsed_map, defines_bundle
    )
    terrain = geo["terrain"]
    t_info = defines_bundle["terrain"][terrain]

    attacker_divs = max(1, _as_int(p.get("attacker_divs"), 4))
    attack_directions = max(1, _as_int(p.get("attack_directions"), 1))

    # Enemy parameters strictly from params / ENEMY_PROFILES (no fog-of-war inspection).
    profile_name = str(p.get("enemy_profile") or "infantry_basic").strip().lower()
    if profile_name not in ENEMY_PROFILES:
        profile_name = "infantry_basic"
    prof = dict(ENEMY_PROFILES[profile_name])
    enemy_def = max(0.0, _as_float(p.get("enemy_defense"), prof["defense"]))
    enemy_soft = max(0.0, _as_float(p.get("enemy_soft_attack"), prof["soft_attack"]))
    enemy_hard = max(0.0, _as_float(p.get("enemy_hard_attack"), prof["hard_attack"]))
    enemy_armor = max(0.0, _as_float(p.get("enemy_armor"), prof["armor"]))
    enemy_piercing = max(0.0, _as_float(p.get("enemy_piercing"), prof["piercing"]))
    enemy_hardness = max(0.0, min(1.0, _as_float(p.get("enemy_hardness"), prof["hardness"])))
    raw_ent = _as_float(p.get("enemy_entrenchment"), prof["entrenchment"])
    enemy_entrench = max(0.0, min(1.0, raw_ent / 100.0 if raw_ent > 1.0 else raw_ent))
    enemy_fort = max(0.0, min(10.0, _as_float(p.get("enemy_fort_level"), 0.0)))
    enemy_divs = max(1, _as_int(p.get("enemy_divs"), prof["enemy_divs"]))

    astats = attacker["stats"]
    div_width = max(0.0, float(astats.get("combat_width") or 0.0))
    atk_soft = float(astats.get("soft_attack") or 0.0)
    atk_hard = float(astats.get("hard_attack") or 0.0)
    atk_brk = float(astats.get("breakthrough") or 0.0)
    atk_armor = float(astats.get("armor_value") or 0.0)
    atk_piercing = float(astats.get("ap_attack") or 0.0)
    atk_hardness = max(0.0, min(1.0, float(astats.get("hardness") or 0.0)))

    # Combat width packing and over-width penalty.
    packing = hoi4_defines.combat_width_packing(
        div_width, terrain, directions=attack_directions, defines_bundle=defines_bundle
    )
    battle_w = packing["battle_width"]
    engaged_atk = min(attacker_divs, max(1, packing["divisions_fit"])) if div_width > 0 else attacker_divs
    reserve_atk = max(0, attacker_divs - engaged_atk)

    pen_per_pct = abs(float(defs.get("COMBAT_OVER_WIDTH_PENALTY", -1.0)))
    max_pen = abs(float(defs.get("COMBAT_OVER_WIDTH_PENALTY_MAX", -0.33)))
    if div_width > 0 and battle_w > 0:
        over_pct = max(0.0, (engaged_atk * div_width - battle_w) / battle_w)
        over_width_mod = -min(max_pen, over_pct * pen_per_pct)
    else:
        over_width_mod = 0.0

    terrain_mod = float(t_info.get("attack", 0.0))
    river_mod = (
        float(defs["RIVER_CROSSING_PENALTY_LARGE"]) if geo["river_crossing"] == "large"
        else (float(defs["RIVER_CROSSING_PENALTY"]) if geo["river_crossing"] == "small" else 0.0)
    )
    fort_mod = float(defs.get("BASE_FORT_PENALTY", -0.15)) * enemy_fort
    supply_pct = attacker["supply_pct"]
    supply_mod = -0.35 * max(0.0, (100.0 - min(100.0, supply_pct)) / 100.0)

    # High-level combat modifiers: planning bonus, general skill, air superiority / CAS, Force Attack / Last Stand CP abilities
    raw_plan = _as_float(p.get("planning_bonus"), 0.0)
    planning_mod = max(0.0, min(0.80, raw_plan / 100.0 if raw_plan > 1.0 else raw_plan))
    gen_atk_skill = max(0, min(10, _as_int(p.get("general_attack_skill"), 0)))
    gen_mod = gen_atk_skill * 0.025  # +2.5% attack/breakthrough per general Attack skill point
    air_cas_mod = max(-0.35, min(0.50, _as_float(p.get("air_support_bonus"), 0.0)))
    force_attack_on = bool(p.get("force_attack", False))
    fa_mod = 0.20 if force_attack_on else 0.0  # Force Attack grants +20% attack/breakthrough and locks org loss

    atk_mult = max(
        0.05,
        (1.0 + terrain_mod)
        * (1.0 + river_mod)
        * max(0.10, 1.0 + fort_mod)
        * (1.0 + over_width_mod)
        * (1.0 + supply_mod)
        * (1.0 + planning_mod + gen_mod + air_cas_mod + fa_mod),
    )
    def_mult = 1.0 + enemy_entrench

    # Piercing & Armor multipliers.
    atk_piercing_mult = hoi4_defines.piercing_damage_multiplier(atk_piercing, enemy_armor, defines=defs)
    def_piercing_mult = hoi4_defines.piercing_damage_multiplier(enemy_piercing, atk_armor, defines=defs)
    enemy_unpierced_by_us = atk_piercing_mult < 1.0
    us_unpierced_by_enemy = def_piercing_mult < 1.0

    # Hit avoidance (90% avoided when defended -> 10% hit; 60% avoided when undefended -> 40% hit).
    hit_def = (100.0 - float(defs.get("BASE_CHANCE_TO_AVOID_HIT", 90.0))) / 100.0
    hit_nodef = (100.0 - float(defs.get("CHANCE_TO_AVOID_HIT_AT_NO_DEF", 60.0))) / 100.0

    atk_raw_per_div = (atk_soft * (1.0 - enemy_hardness) + atk_hard * enemy_hardness) * atk_mult
    atk_brk_per_div = atk_brk * atk_mult
    def_raw_per_div = (enemy_soft * (1.0 - atk_hardness) + enemy_hard * atk_hardness) * def_mult
    def_dfn_per_div = enemy_def * def_mult

    total_atk_raw = atk_raw_per_div * engaged_atk
    total_def_cap = def_dfn_per_div * enemy_divs
    atk_blocked = min(total_atk_raw, total_def_cap)
    atk_unblocked = max(0.0, total_atk_raw - atk_blocked)
    atk_hits_base = atk_blocked * hit_def + atk_unblocked * hit_nodef

    total_def_raw = def_raw_per_div * enemy_divs
    total_atk_cap = atk_brk_per_div * engaged_atk
    def_blocked = min(total_def_raw, total_atk_cap)
    def_unblocked = max(0.0, total_def_raw - def_blocked)
    def_hits_base = def_blocked * hit_def + def_unblocked * hit_nodef

    atk_hp_firepower = atk_hits_base * atk_piercing_mult
    atk_org_firepower = atk_hp_firepower * (1.40 if us_unpierced_by_enemy else 1.0)
    def_hp_firepower = def_hits_base * def_piercing_mult
    def_org_firepower = def_hp_firepower * (1.40 if enemy_unpierced_by_us else 1.0)

    hp_exchange = round(atk_hp_firepower / max(0.01, def_hp_firepower), 3)
    org_exchange = round(atk_org_firepower / max(0.01, def_org_firepower), 3)

    reasons = []
    if terrain_mod < 0:
        reasons.append(f"{terrain} {int(round(terrain_mod * 100))}%")
    if river_mod < 0:
        reasons.append(f"{geo['river_crossing']} river {int(round(river_mod * 100))}%")
    if fort_mod < 0:
        reasons.append(f"fort lv{int(enemy_fort) if enemy_fort.is_integer() else enemy_fort} {int(round(fort_mod * 100))}%")
    if over_width_mod < -1e-4:
        reasons.append(f"over-width {round(over_width_mod * 100, 1)}%")
    if supply_mod < -1e-4:
        reasons.append(f"low supply ({supply_pct:.0f}% -> {round(supply_mod * 100, 1)}%)")
    if enemy_unpierced_by_us:
        reasons.append(
            f"unpierced enemy armor (piercing {atk_piercing:.1f} < armor {enemy_armor:.1f}, {atk_piercing_mult:.2f}x dmg & 1.4x enemy org dmg)"
        )
    if us_unpierced_by_enemy:
        reasons.append(
            f"friendly armor unpierced (armor {atk_armor:.1f} > enemy piercing {enemy_piercing:.1f}, {def_piercing_mult:.2f}x enemy dmg)"
        )
    if enemy_entrench > 0:
        reasons.append(f"enemy entrenchment +{int(round(enemy_entrench * 100))}%")
    if def_unblocked > 0 and total_atk_cap < total_def_raw:
        reasons.append("attacker breakthrough exceeded")
    if atk_unblocked > 0:
        reasons.append("attacker overwhelms enemy defense")
    if not reasons:
        reasons.append("clean plains engagement with full supply")

    if org_exchange >= 1.25 and atk_mult >= 0.45 and not (enemy_unpierced_by_us and org_exchange < 1.5):
        verdict = "favorable"
    elif org_exchange >= 0.70 and atk_mult >= 0.25:
        verdict = "marginal"
    else:
        verdict = "unfavorable"

    return {
        "available": True,
        "defines_source": defines_bundle.get("source"),
        "verdict": verdict,
        "reasons": reasons,
        "reason_summary": " + ".join(reasons),
        "geography": geo,
        "attacker": {
            "source": attacker["source"],
            "template_index": attacker["template_index"],
            "template_name": attacker["template_name"],
            "requested_divs": attacker_divs,
            "engaged_divs": engaged_atk,
            "reserve_divs": reserve_atk,
            "div_width": div_width,
            "battle_width": battle_w,
            "attack_directions": attack_directions,
            "supply_pct": supply_pct,
            "org_ratio": attacker["org_ratio"],
            "raw_firepower": round(total_atk_raw, 2),
            "effective_hp_firepower": round(atk_hp_firepower, 2),
            "effective_org_firepower": round(atk_org_firepower, 2),
            "piercing_multiplier": atk_piercing_mult,
            "unpierced_by_defender": us_unpierced_by_enemy,
            "blocked_hits_10pct": round(atk_blocked * hit_def, 2),
            "unblocked_hits_40pct": round(atk_unblocked * hit_nodef, 2),
        },
        "defender": {
            "profile": profile_name,
            "enemy_divs": enemy_divs,
            "defense_per_div": round(def_dfn_per_div, 2),
            "raw_firepower": round(total_def_raw, 2),
            "effective_hp_firepower": round(def_hp_firepower, 2),
            "effective_org_firepower": round(def_org_firepower, 2),
            "piercing_multiplier": def_piercing_mult,
            "unpierced_by_attacker": enemy_unpierced_by_us,
            "blocked_hits_10pct": round(def_blocked * hit_def, 2),
            "unblocked_hits_40pct": round(def_unblocked * hit_nodef, 2),
        },
        "modifiers": {
            "terrain_attack_mod": round(terrain_mod, 4),
            "river_mod": round(river_mod, 4),
            "fort_mod": round(fort_mod, 4),
            "over_width_mod": round(over_width_mod, 4),
            "supply_mod": round(supply_mod, 4),
            "planning_bonus_mod": round(planning_mod, 4),
            "general_skill_mod": round(gen_mod, 4),
            "air_support_mod": round(air_cas_mod, 4),
            "force_attack_mod": round(fa_mod, 4),
            "attacker_combined_multiplier": round(atk_mult, 4),
            "defender_entrenchment_multiplier": round(def_mult, 4),
            "avoid_hit_defended": float(defs.get("BASE_CHANCE_TO_AVOID_HIT", 90.0)),
            "avoid_hit_undefended": float(defs.get("CHANCE_TO_AVOID_HIT_AT_NO_DEF", 60.0)),
        },
        "cp_ability_advice": (
            "Consider Force Attack (+20% attack & org-lock, ~10-30 CP) to punch through river/fort/encirclement neck before enemy reinforces."
            if (verdict == "marginal" and not force_attack_on)
            else None
        ),
        "exchange_ratio": org_exchange,
        "hp_exchange_ratio": hp_exchange,
    }

"""Pure-text 2D ASCII theater map & directional force balance analyzer for HOI4.

Uses only static province world coordinates (`map/unitstacks.txt`) and runtime
structured observations (`state['map']`, `state['military']`, `state['politics']`).
Never uses screenshots, OCR, image recognition, or hidden enemy units.
"""

from collections import deque
from functools import lru_cache
from pathlib import Path

import campaign_guards as cg
import map_and_tree_intel as mti

VALID_SCOPES = ("auto", "war", "homeland", "all")

_LEGEND_LINE = (
    "! gap | 1-9 army (M multi) | P unguarded port / R en-route / p guarded | "
    "F fallback | D area-def | = manned front | * capital/VP>=15 | E enemy | . own"
)


@lru_cache(maxsize=2)
def load_province_coords(game_root_str):
    """Load first-seen `(world_x, world_z)` per province_id from `<game_root>/map/unitstacks.txt`."""
    coords = {}
    if not game_root_str:
        return coords
    ustacks = Path(game_root_str) / "map" / "unitstacks.txt"
    if not ustacks.is_file():
        return coords
    try:
        with ustacks.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                parts = line.strip().split(";")
                if len(parts) < 5 or not parts[0].isdigit():
                    continue
                pid = int(parts[0])
                if pid <= 0 or pid in coords:
                    continue
                try:
                    coords[pid] = (float(parts[2]), float(parts[4]))
                except (TypeError, ValueError):
                    continue
    except OSError:
        return {}
    return coords


def _resolve_coords(game_root, coords_override):
    if coords_override is not None:
        out = {}
        for k, v in coords_override.items():
            try:
                pid = int(k)
                if pid > 0 and isinstance(v, (tuple, list)) and len(v) >= 2:
                    out[pid] = (float(v[0]), float(v[1]))
            except (TypeError, ValueError):
                continue
        return out
    root = mti._resolve_game_root(game_root)
    return load_province_coords(str(root) if root else "")


def _loc_state_name(state, prov_meta, sid):
    if not isinstance(sid, int) or sid <= 0:
        return ""
    loc_entries = ((state.get("localization") or {}).get("entries") or {}) if isinstance(state, dict) else {}
    loc = loc_entries.get(f"STATE_{sid}")
    if isinstance(loc, str) and loc.strip():
        return mti.strip_paradox_escapes(loc)
    for pid_meta in prov_meta.values():
        if pid_meta.get("state_id") == sid and pid_meta.get("state_name"):
            return mti.strip_paradox_escapes(pid_meta["state_name"])
    return f"State {sid}"


def _connected_own_components(provs, own_provs, coords, capital_pid):
    """Split own-controlled provinces into connected components using runtime map edges."""
    visited = set()
    comps = []
    for start in sorted(own_provs):
        if start in visited:
            continue
        comp = []
        q = deque([start])
        visited.add(start)
        vp_total = 0
        while q:
            u = q.popleft()
            comp.append(u)
            ru = provs.get(u) or {}
            vp_total += max(0, int(ru.get("vp") or 0))
            for edge in (ru.get("e") or []):
                if isinstance(edge, (list, tuple)) and edge:
                    v = int(edge[0])
                    if v in own_provs and v not in visited:
                        visited.add(v)
                        q.append(v)
        comp.sort()
        has_cap = capital_pid is not None and capital_pid in comp
        pts = [coords[p] for p in comp if p in coords]
        bounds = (
            (min(x for x, _ in pts), max(x for x, _ in pts), min(z for _, z in pts), max(z for _, z in pts))
            if pts else None
        )
        comps.append({
            "provinces": comp,
            "province_set": set(comp),
            "vp_total": vp_total,
            "has_capital": has_cap,
            "bounds": bounds,
        })
    comps.sort(key=lambda c: (1 if c["has_capital"] else 0, c["vp_total"], len(c["provinces"])), reverse=True)
    return comps


def _bloats_bbox(base_bounds, comp_bounds):
    if base_bounds is None or comp_bounds is None:
        return False
    b_min_x, b_max_x, b_min_z, b_max_z = base_bounds
    c_min_x, c_max_x, c_min_z, c_max_z = comp_bounds
    bx = max(b_max_x - b_min_x, 1.0)
    bz = max(b_max_z - b_min_z, 1.0)
    cx = max(b_max_x, c_max_x) - min(b_min_x, c_min_x)
    cz = max(b_max_z, c_max_z) - min(b_min_z, c_min_z)
    return (cx > bx * 1.75 and (cx - bx) > 10.0) or (cz > bz * 1.75 and (cz - bz) > 10.0)


def _merge_bounds(b1, b2):
    if b1 is None:
        return b2
    if b2 is None:
        return b1
    return (min(b1[0], b2[0]), max(b1[1], b2[1]), min(b1[2], b2[2]), max(b1[3], b2[3]))


def _collect_unit_and_order_overlays(state, provs, own_provs, war_ids, real_enemies, *, impassable_provs=None):
    impassable = impassable_provs or set()
    mil = (state.get("military") or {}) if isinstance(state, dict) else {}
    units = [u for u in (mil.get("units") or []) if isinstance(u, dict)]
    armies = [a for a in ((mil.get("armies") or {}).get("targets") or []) if isinstance(a, dict)]

    present_units = {}
    incoming_units = {}
    unit_army_idx = {}
    army_by_id = {a.get("id"): a.get("index") for a in armies if a.get("id") and a.get("index") is not None}

    for a in armies:
        a_idx = a.get("index")
        if a_idx is None:
            continue
        for uid in (a.get("members") or []):
            if isinstance(uid, str) and uid:
                unit_army_idx[uid] = int(a_idx)

    for u in units:
        uid = u.get("id")
        if uid and uid not in unit_army_idx:
            aid = ((u.get("exercise") or {}).get("army") or {}).get("id")
            if aid and aid in army_by_id:
                unit_army_idx[uid] = int(army_by_id[aid])
        p = u.get("province")
        d = int(u.get("destination") or 0)
        if isinstance(p, int) and p > 0:
            present_units[p] = present_units.get(p, 0) + 1
        if d > 0 and d != p:
            incoming_units[d] = incoming_units.get(d, 0) + 1

    prov_armies = {}
    for u in units:
        uid = u.get("id")
        p = u.get("province")
        a_idx = unit_army_idx.get(uid)
        if isinstance(p, int) and p > 0 and a_idx is not None:
            prov_armies.setdefault(p, set()).add(a_idx)

    frontline_provs = set()
    fallback_provs = set()
    area_def_states = set()
    for a in armies:
        a_idx = a.get("index")
        for o in ((a.get("battle_plan_tree") or {}).get("orders") or []):
            if not isinstance(o, dict):
                continue
            nt = o.get("native_type")
            if nt == 2 and not o.get("auxiliary") and not o.get("fallback"):
                for pid in (o.get("provinces") or []):
                    if isinstance(pid, int) and pid > 0 and pid not in impassable:
                        frontline_provs.add(pid)
                        if a_idx is not None:
                            prov_armies.setdefault(pid, set()).add(int(a_idx))
            elif nt == 2 and not o.get("auxiliary") and o.get("fallback"):
                for pid in (o.get("provinces") or []):
                    if isinstance(pid, int) and pid > 0 and pid not in impassable:
                        fallback_provs.add(pid)
            elif nt == 5:
                for sid in (o.get("target_states") or []):
                    if isinstance(sid, int) and sid > 0:
                        area_def_states.add(int(sid))
        for r in ((a.get("frontline_roots") or {}).get("orders") or []):
            if isinstance(r, dict):
                for pid in (r.get("provinces") or []):
                    if isinstance(pid, int) and pid > 0 and pid not in impassable:
                        frontline_provs.add(pid)
                        if a_idx is not None:
                            prov_armies.setdefault(pid, set()).add(int(a_idx))

    area_def_provs = {
        pid for pid in own_provs
        if int((provs.get(pid) or {}).get("s") or 0) in area_def_states
    }

    critical_gaps = set()
    try:
        fi = mti.analyze_frontlines(state)
        for pstat in (fi.get("per_army") or {}).values():
            for pid in (pstat.get("critical_gaps") or []):
                if isinstance(pid, int) and pid not in impassable:
                    critical_gaps.add(pid)
    except Exception:
        pass

    enemy_border_own = {}
    enemy_adj_foreign = set()
    active_enemy_cids = set(war_ids) if war_ids else set(real_enemies)
    for pid in own_provs:
        if pid in impassable:
            continue
        ru = provs.get(pid) or {}
        adj_tags = set()
        war_adjacent = False
        for edge in (ru.get("e") or []):
            if not isinstance(edge, (list, tuple)) or not edge:
                continue
            dst = int(edge[0])
            if dst in impassable:
                continue
            kind = int(edge[1]) if len(edge) > 1 else 0
            if kind not in (0, 1, 2):
                continue
            dr = provs.get(dst)
            if not dr:
                continue
            dc = int(dr.get("c") or 0)
            if dc > 0 and dc in active_enemy_cids:
                adj_tags.add(dc)
                enemy_adj_foreign.add(dst)
                if dc in war_ids:
                    war_adjacent = True
        if adj_tags:
            enemy_border_own[pid] = adj_tags
        if war_adjacent and present_units.get(pid, 0) == 0 and incoming_units.get(pid, 0) == 0:
            critical_gaps.add(pid)

    return {
        "present_units": present_units,
        "incoming_units": incoming_units,
        "prov_armies": prov_armies,
        "frontline_provs": frontline_provs,
        "fallback_provs": fallback_provs,
        "area_def_provs": area_def_provs,
        "critical_gaps": critical_gaps,
        "enemy_border_own": enemy_border_own,
        "enemy_adj_foreign": enemy_adj_foreign,
    }


def _select_scope_clusters(scope, comps, own_provs, provs, overlays, war_ids, real_enemies, coords):
    """Select own provinces for the main grid and return `(main_own, overseas_comps)`."""
    if scope == "all":
        return set(own_provs), []

    if scope == "homeland":
        main_comp = comps[0]
        return set(main_comp["provinces"]), comps[1:]

    if scope == "war":
        focus_cids = set(war_ids) if war_ids else set(real_enemies)
        war_border_provs = {
            pid for pid in own_provs
            if any(
                int((provs.get(int(e[0])) or {}).get("c") or 0) in focus_cids
                for e in ((provs.get(pid) or {}).get("e") or [])
                if isinstance(e, (list, tuple)) and e and int(e[1] if len(e) > 1 else 0) in (0, 1, 2)
            )
        }
        if not war_border_provs:
            war_border_provs = set(overlays["frontline_provs"] & own_provs)
        if not war_border_provs:
            main_comp = comps[0]
            return set(main_comp["provinces"]), comps[1:]

        # Expand 2 hops inward from war borders to capture immediate staging/reserve depth.
        window_provs = set(war_border_provs)
        frontier = set(war_border_provs)
        for _ in range(2):
            nxt = set()
            for u in frontier:
                for edge in ((provs.get(u) or {}).get("e") or []):
                    if isinstance(edge, (list, tuple)) and edge:
                        v = int(edge[0])
                        if v in own_provs and v not in window_provs:
                            nxt.add(v)
            window_provs.update(nxt)
            frontier = nxt

        war_comps = [c for c in comps if c["province_set"] & war_border_provs]
        if not war_comps:
            war_comps = [comps[0]]
        war_comps.sort(
            key=lambda c: (
                len(c["province_set"] & war_border_provs),
                sum(overlays["present_units"].get(p, 0) for p in c["provinces"]),
                len(c["provinces"]),
            ),
            reverse=True,
        )
        primary = war_comps[0]
        main_own = set(primary["province_set"] & window_provs)
        merged_pts = [coords[p] for p in main_own if p in coords]
        merged_bounds = (
            (min(x for x, _ in merged_pts), max(x for x, _ in merged_pts), min(z for _, z in merged_pts), max(z for _, z in merged_pts))
            if merged_pts else primary["bounds"]
        )
        overseas = []
        for c in comps:
            if c is primary:
                continue
            sub_win = c["province_set"] & window_provs
            if sub_win:
                sub_pts = [coords[p] for p in sub_win if p in coords]
                sub_b = (
                    (min(x for x, _ in sub_pts), max(x for x, _ in sub_pts), min(z for _, z in sub_pts), max(z for _, z in sub_pts))
                    if sub_pts else c["bounds"]
                )
                if not _bloats_bbox(merged_bounds, sub_b):
                    main_own.update(sub_win)
                    merged_bounds = _merge_bounds(merged_bounds, sub_b)
                    continue
            overseas.append(c)
        return main_own, overseas

    # scope == "auto": anchor on capital/main cluster; keep nearby non-bloating enclaves, separate distant overseas.
    primary = comps[0]
    main_own = set(primary["provinces"])
    merged_bounds = primary["bounds"]
    overseas = []
    for c in comps[1:]:
        if not _bloats_bbox(merged_bounds, c["bounds"]):
            main_own.update(c["provinces"])
            merged_bounds = _merge_bounds(merged_bounds, c["bounds"])
        else:
            overseas.append(c)
    return main_own, overseas


def _army_glyph(armies_set):
    if not armies_set:
        return None
    if len(armies_set) > 1:
        return "M"
    idx = next(iter(armies_set))
    if 1 <= idx <= 9:
        return str(idx)
    return "+"


def _cell_priority_and_symbol(pid, is_own, capital_pid, provs, overlays):
    """Return `(priority_rank, symbol)` where smaller `priority_rank` wins."""
    if not is_own:
        return (10, "E")
    ru = provs.get(pid) or {}
    pres = overlays["present_units"].get(pid, 0)
    inc = overlays["incoming_units"].get(pid, 0)
    armies_here = overlays["prov_armies"].get(pid) or set()

    if pid in overlays["critical_gaps"]:
        return (1, "!")
    if armies_here:
        return (2, _army_glyph(armies_here))
    if ru.get("port") is True:
        if pres == 0 and inc == 0:
            return (3, "P")
        if pres == 0 and inc > 0:
            return (4, "R")
        return (5, "p")
    if pid in overlays["fallback_provs"]:
        return (6, "F")
    if pid in overlays["area_def_provs"]:
        return (7, "D")
    if pid in overlays["frontline_provs"] and pres > 0:
        return (8, "=")
    if pid == capital_pid or int(ru.get("vp") or 0) >= 15:
        return (9, "*")
    return (11, ".")


def _summarize_cluster_metrics(prov_set, provs, overlays):
    enemy_b = sum(1 for p in prov_set if p in overlays["enemy_border_own"])
    divs = sum(overlays["present_units"].get(p, 0) for p in prov_set)
    armies = sorted({a for p in prov_set for a in (overlays["prov_armies"].get(p) or ())})
    unguarded_ports = sum(
        1 for p in prov_set
        if (provs.get(p) or {}).get("port") is True
        and overlays["present_units"].get(p, 0) == 0
        and overlays["incoming_units"].get(p, 0) == 0
    )
    gaps = sum(1 for p in prov_set if p in overlays["critical_gaps"])
    return {
        "own_provinces": len(prov_set),
        "enemy_border_provinces": enemy_b,
        "own_divisions": divs,
        "army_indices": armies,
        "unguarded_ports": unguarded_ports,
        "critical_gaps": gaps,
    }


def _compute_quadrants(main_own, coords, provs, overlays, overseas_list):
    pts = [(p, coords[p]) for p in main_own if p in coords]
    quad_provs = {"North": set(), "South": set(), "East": set(), "West": set()}
    if pts:
        cx = sum(xz[0] for _, xz in pts) / len(pts)
        cz = sum(xz[1] for _, xz in pts) / len(pts)
        span_x = max(max(xz[0] for _, xz in pts) - min(xz[0] for _, xz in pts), 1e-6)
        span_z = max(max(xz[1] for _, xz in pts) - min(xz[1] for _, xz in pts), 1e-6)
        for p, (x, z) in pts:
            nx = (x - cx) / span_x
            nz = (z - cz) / span_z
            if abs(nz) >= abs(nx):
                key = "North" if nz >= 0 else "South"
            else:
                key = "East" if nx >= 0 else "West"
            quad_provs[key].add(p)
        centroid = {"x": round(cx, 2), "z": round(cz, 2)}
    else:
        centroid = None

    quadrants = {name: _summarize_cluster_metrics(pset, provs, overlays) for name, pset in quad_provs.items()}
    overseas_agg = {
        "own_provinces": sum(t["own_provinces"] for t in overseas_list),
        "enemy_border_provinces": sum(t["enemy_border_provinces"] for t in overseas_list),
        "own_divisions": sum(t["own_divisions"] for t in overseas_list),
        "army_indices": sorted({a for t in overseas_list for a in t["army_indices"]}),
        "unguarded_ports": sum(t["unguarded_ports"] for t in overseas_list),
        "critical_gaps": sum(t["critical_gaps"] for t in overseas_list),
        "theater_count": len(overseas_list),
    }
    quadrants["Overseas"] = overseas_agg

    warnings = []
    dirs = ("North", "South", "East", "West")
    heaviest = max(dirs, key=lambda d: (quadrants[d]["own_divisions"], -dirs.index(d)))
    heavy_divs = quadrants[heaviest]["own_divisions"]
    for d in dirs:
        qd = quadrants[d]
        if qd["enemy_border_provinces"] > 0 and qd["own_divisions"] == 0:
            if heavy_divs > 0 and heaviest != d:
                warnings.append(
                    f"{d} has {qd['enemy_border_provinces']} enemy border tiles with 0 divisions while {heaviest} has {heavy_divs} divisions"
                )
            else:
                warnings.append(f"{d} has {qd['enemy_border_provinces']} enemy border tiles with 0 divisions")
        elif qd["critical_gaps"] > 0:
            warnings.append(f"{d} has {qd['critical_gaps']} critical frontline gap(s)")
        if qd["unguarded_ports"] > 0:
            warnings.append(f"{d} has {qd['unguarded_ports']} unguarded coastal port(s)")
    for t in overseas_list:
        if t["enemy_border_provinces"] > 0 and t["own_divisions"] == 0:
            warnings.append(f"Overseas ({t['name']}) has {t['enemy_border_provinces']} enemy border tiles with 0 divisions")
        elif t["unguarded_ports"] > 0:
            warnings.append(f"Overseas ({t['name']}) has {t['unguarded_ports']} unguarded coastal port(s)")

    return centroid, quadrants, warnings


def build_theater_map(state, *, game_root=None, scope="auto", width=48, height=18, coords_override=None):
    """Build a pure-text 2D ASCII theater grid, directional force summary, and overseas theater list."""
    if scope not in VALID_SCOPES:
        raise ValueError(f"INVALID_THEATER_SCOPE:{scope}")
    m = state.get("map") if isinstance(state, dict) else None
    if not isinstance(m, dict) or m.get("available") is not True or not isinstance(m.get("provinces"), list):
        return {"available": False, "reason": "MAP_GRAPH_NOT_LOADED"}

    coords = _resolve_coords(game_root, coords_override)
    if not coords:
        return {"available": False, "reason": "PROVINCE_COORDS_UNAVAILABLE"}

    width = max(12, min(120, int(width)))
    height = max(6, min(60, int(height)))

    root = mti._resolve_game_root(game_root)
    meta = mti.load_map_metadata(str(root) if root else "")
    prov_meta = meta.get("provinces") or {}

    own_cid = cg.own_country_id(state)
    id_to_tag, _ = cg.country_tag_maps(state)
    own_tag = str(m.get("own_tag") or id_to_tag.get(own_cid) or "").upper() or f"CID_{own_cid}"
    terrains = [str(x) for x in (m.get("terrains") or [])] if isinstance(m.get("terrains"), list) else []
    raw_provs = {r["id"]: r for r in m["provinces"] if isinstance(r, dict) and isinstance(r.get("id"), int)}
    impassable_provs = {
        pid for pid, r in raw_provs.items()
        if mti._is_impassable_lake_province(r, terrains, prov_meta.get(pid))
    }
    provs = {}
    for pid, r in raw_provs.items():
        if pid in impassable_provs:
            continue
        if impassable_provs and r.get("e"):
            rc = dict(r)
            rc["e"] = [e for e in r["e"] if isinstance(e, (list, tuple)) and e and int(e[0]) not in impassable_provs]
            provs[pid] = rc
        else:
            provs[pid] = r
    own_provs = {pid for pid, r in provs.items() if int(r.get("c") or 0) == own_cid}
    if not own_provs:
        return {"available": False, "reason": "NO_OWN_PROVINCES"}

    cap_sid = m.get("capital_state_id")
    cap_candidates = [pid for pid in own_provs if cap_sid and (provs[pid].get("s") == cap_sid)] or list(own_provs)
    capital_pid = max(cap_candidates, key=lambda p: (int(provs[p].get("vp") or 0), -p)) if cap_candidates else None

    war_ids = cg.at_war_ids(state)
    real_enemies = cg.real_enemy_ids(state)
    is_at_war = bool(war_ids or (((state.get("military") or {}).get("war_context") or {}).get("at_war")))

    overlays = _collect_unit_and_order_overlays(
        state, provs, own_provs, war_ids, real_enemies, impassable_provs=impassable_provs
    )
    comps = _connected_own_components(provs, own_provs, coords, capital_pid)
    main_own, overseas_comps = _select_scope_clusters(
        scope, comps, own_provs, provs, overlays, war_ids, real_enemies, coords
    )

    # Include adjacent foreign enemy provinces bordering the selected main own provinces.
    main_enemy_provs = set()
    active_enemy_cids = set(war_ids) if war_ids else set(real_enemies)
    if active_enemy_cids:
        for pid in main_own:
            for edge in ((provs.get(pid) or {}).get("e") or []):
                if isinstance(edge, (list, tuple)) and edge:
                    dst = int(edge[0])
                    kind = int(edge[1]) if len(edge) > 1 else 0
                    if kind in (0, 1, 2):
                        dc = int((provs.get(dst) or {}).get("c") or 0)
                        if dc in active_enemy_cids and dst in coords:
                            main_enemy_provs.add(dst)

    plotted = [(p, True) for p in main_own if p in coords] + [(p, False) for p in main_enemy_provs if p in coords]
    if not plotted:
        return {"available": False, "reason": "NO_COORDINATES_FOR_OWN_PROVINCES"}

    xs = [coords[p][0] for p, _ in plotted]
    zs = [coords[p][1] for p, _ in plotted]
    min_x, max_x = min(xs), max(xs)
    min_z, max_z = min(zs), max(zs)
    span_x = max_x - min_x
    span_z = max_z - min_z

    grid_best = {}  # (row, col) -> (priority_rank, symbol)
    cell_armies = {}  # (row, col) -> set of army indices
    for pid, is_own in plotted:
        x, z = coords[pid]
        col = width // 2 if span_x <= 1e-9 else min(width - 1, max(0, int(round((x - min_x) / span_x * (width - 1)))))
        row = height // 2 if span_z <= 1e-9 else min(height - 1, max(0, int(round((max_z - z) / span_z * (height - 1)))))
        if is_own and overlays["prov_armies"].get(pid):
            cell_armies.setdefault((row, col), set()).update(overlays["prov_armies"][pid])
        prio, sym = _cell_priority_and_symbol(pid, is_own, capital_pid, provs, overlays)
        if prio == 2 and len(cell_armies.get((row, col), ())) > 1:
            sym = "M"
        prev = grid_best.get((row, col))
        if prev is None or prio < prev[0] or (prio == prev[0] and sym == "M"):
            grid_best[(row, col)] = (prio, sym)

    rows = [
        "".join(grid_best[(r, c)][1] if (r, c) in grid_best else " " for c in range(width))
        for r in range(height)
    ]

    merged_overseas = []
    single_state_bucket = {}
    for comp in overseas_comps:
        sids = []
        for p in comp["provinces"]:
            sid = (provs.get(p) or {}).get("s") or (prov_meta.get(p) or {}).get("state_id")
            if sid and sid not in sids:
                sids.append(sid)
        if len(sids) == 1 and sids[0] in single_state_bucket:
            bucket = single_state_bucket[sids[0]]
            bucket["provinces"] = sorted(set(bucket["provinces"]) | set(comp["provinces"]))
            bucket["province_set"] = set(bucket["provinces"])
            bucket["vp_total"] += comp["vp_total"]
        else:
            entry = {
                "provinces": list(comp["provinces"]),
                "province_set": set(comp["province_set"]),
                "vp_total": comp["vp_total"],
            }
            merged_overseas.append(entry)
            if len(sids) == 1:
                single_state_bucket[sids[0]] = entry

    overseas_theaters = []
    for idx, comp in enumerate(merged_overseas, 1):
        pset = comp["province_set"]
        metrics = _summarize_cluster_metrics(pset, provs, overlays)
        snames = []
        for p in comp["provinces"]:
            sid = (provs.get(p) or {}).get("s") or (prov_meta.get(p) or {}).get("state_id")
            sn = _loc_state_name(state, prov_meta, sid)
            if sn and sn not in snames:
                snames.append(sn)
        etags = sorted({
            id_to_tag.get(cid, f"CID_{cid}")
            for p in pset
            for cid in (overlays["enemy_border_own"].get(p) or ())
        })
        overseas_theaters.append({
            "name": snames[0] if snames else f"Overseas #{idx}",
            "states": snames[:6],
            "vp_total": comp["vp_total"],
            "enemy_tags": etags,
            "sample_provinces": comp["provinces"][:8],
            **metrics,
        })
    overseas_theaters.sort(
        key=lambda t: (-t["enemy_border_provinces"], -t["own_divisions"], -t["own_provinces"], t["name"])
    )

    centroid, quadrants, warnings = _compute_quadrants(main_own, coords, provs, overlays, overseas_theaters)
    main_metrics = _summarize_cluster_metrics(main_own, provs, overlays)
    main_states = []
    for p in sorted(main_own):
        sid = (provs.get(p) or {}).get("s") or (prov_meta.get(p) or {}).get("state_id")
        sn = _loc_state_name(state, prov_meta, sid)
        if sn and sn not in main_states:
            main_states.append(sn)

    return {
        "available": True,
        "own_tag": own_tag,
        "own_country_id": own_cid,
        "at_war": is_at_war,
        "scope": scope,
        "width": width,
        "height": height,
        "compass": "[N^ Sv W<- E->]",
        "bounds": {"min_x": min_x, "max_x": max_x, "min_z": min_z, "max_z": max_z},
        "centroid": centroid,
        "capital_province": capital_pid,
        "main_theater": {
            "name": main_states[0] if main_states else f"{own_tag} Homeland",
            "states": main_states[:8],
            "enemy_provinces_shown": len(main_enemy_provs),
            **main_metrics,
        },
        "grid_lines": rows,
        "legend": _LEGEND_LINE,
        "quadrants": quadrants,
        "overseas_theaters": overseas_theaters,
        "warnings": warnings,
        "warning": warnings[0] if warnings else None,
    }


def render_theater_map_markdown(map_data):
    """Render `build_theater_map(...)` output as compact human/LLM-readable Markdown."""
    if not isinstance(map_data, dict) or map_data.get("available") is not True:
        reason = map_data.get("reason", "UNAVAILABLE") if isinstance(map_data, dict) else "INVALID_MAP_DATA"
        return f"Theater Map Unavailable: `{reason}`"

    main = map_data.get("main_theater") or {}
    lines = [
        (
            f"# Theater Map ({map_data.get('own_tag', '?')} | scope={map_data.get('scope', 'auto')} | "
            f"{map_data.get('width')}x{map_data.get('height')})"
        ),
        (
            f"Compass: [N↑ S↓ W← E→] | Main: {main.get('name', 'Main')} "
            f"({main.get('own_provinces', 0)} own provs, {main.get('own_divisions', 0)} divs, "
            f"{main.get('enemy_border_provinces', 0)} enemy border tiles)"
        ),
        "```text",
        *(map_data.get("grid_lines") or []),
        "```",
        f"Legend: `{map_data.get('legend') or _LEGEND_LINE}`",
    ]
    warnings = map_data.get("warnings") or []
    if warnings:
        lines.append("Warnings:")
        for w in warnings[:6]:
            lines.append(f"- {w}")

    quads = map_data.get("quadrants") or {}
    lines.append("")
    lines.append("| Direction | Own Provs | Enemy Border | Divs | Armies | Unguarded Ports | Gaps |")
    lines.append("| --- | ---: | ---: | ---: | --- | ---: | ---: |")
    for d in ("North", "South", "East", "West", "Overseas"):
        q = quads.get(d)
        if not q:
            continue
        if d == "Overseas" and q.get("own_provinces", 0) == 0:
            continue
        armies_txt = ",".join(str(x) for x in (q.get("army_indices") or [])) or "-"
        lines.append(
            f"| {d} | {q.get('own_provinces', 0)} | {q.get('enemy_border_provinces', 0)} | "
            f"{q.get('own_divisions', 0)} | {armies_txt} | {q.get('unguarded_ports', 0)} | {q.get('critical_gaps', 0)} |"
        )

    overseas = map_data.get("overseas_theaters") or []
    if overseas:
        lines.append("")
        lines.append("Overseas Theaters:")
        for t in overseas[:8]:
            etags = ",".join(t.get("enemy_tags") or []) or "-"
            lines.append(
                f"- {t.get('name')}: {t.get('own_provinces', 0)} provs, {t.get('own_divisions', 0)} divs, "
                f"enemy_border={t.get('enemy_border_provinces', 0)} ({etags}), unguarded_ports={t.get('unguarded_ports', 0)}"
            )
    return "\n".join(lines)


def _format_quadrants_line(quadrants):
    if not isinstance(quadrants, dict):
        return ""
    parts = []
    for key, label in (("North", "N"), ("South", "S"), ("East", "E"), ("West", "W"), ("Overseas", "Overseas")):
        q = quadrants.get(key)
        if not isinstance(q, dict):
            continue
        if key == "Overseas" and not q.get("own_provinces"):
            continue
        seg = f"{label}:{q.get('own_divisions', 0)}d/{q.get('enemy_border_provinces', 0)}eb"
        if q.get("critical_gaps"):
            seg += f"/{q['critical_gaps']}gap"
        if q.get("unguarded_ports"):
            seg += f"/{q['unguarded_ports']}port"
        parts.append(seg)
    return " | ".join(parts)


def build_compact_spatial_snapshot(state, *, game_root=None, scope="auto", width=44, height=14, coords_override=None):
    """Build a compact 2D ASCII theater snapshot suitable for embedding in briefings and frontline inspections."""
    if not isinstance(state, dict) or (state.get("map") or {}).get("available") is not True:
        return None
    try:
        tmap = build_theater_map(
            state,
            game_root=game_root,
            scope=scope,
            width=width,
            height=height,
            coords_override=coords_override,
        )
    except Exception:
        return None
    if not isinstance(tmap, dict) or tmap.get("available") is not True:
        return None
    main = tmap.get("main_theater") or {}
    out = {
        "scope": tmap.get("scope"),
        "compass": "[N↑ S↓ W← E→]",
        "main_theater": main.get("name"),
        "quadrants_summary": _format_quadrants_line(tmap.get("quadrants")),
        "warnings": list(tmap.get("warnings") or [])[:4],
        "legend": tmap.get("legend") or _LEGEND_LINE,
        "grid_lines": tmap.get("grid_lines") or [],
    }
    overseas = tmap.get("overseas_theaters") or []
    if overseas:
        out["overseas"] = [
            {
                "name": t.get("name"),
                "divs": t.get("own_divisions", 0),
                "enemy_border": t.get("enemy_border_provinces", 0),
                "enemies": t.get("enemy_tags") or [],
                "unguarded_ports": t.get("unguarded_ports", 0),
            }
            for t in overseas[:5]
        ]
    return out


def find_spatial_imbalance_alert(state, *, game_root=None, coords_override=None):
    """During war, surface severe directional force-imbalance or undefended-quadrant warnings."""
    if not isinstance(state, dict) or not cg.at_war_ids(state):
        return None
    if (state.get("map") or {}).get("available") is not True:
        return None
    try:
        tmap = build_theater_map(state, game_root=game_root, scope="auto", width=36, height=12, coords_override=coords_override)
    except Exception:
        return None
    if not isinstance(tmap, dict) or tmap.get("available") is not True:
        return None
    severe = [
        w for w in (tmap.get("warnings") or [])
        if isinstance(w, str) and ("enemy border" in w.lower() or "critical gap" in w.lower() or "0 division" in w.lower())
    ]
    if not severe:
        return None
    return {
        "blocking": False,
        "quadrants_summary": _format_quadrants_line(tmap.get("quadrants")),
        "warnings": severe[:4],
        "hint": (
            "Severe spatial force imbalance detected across theater directions! "
            "Inspect the 2D ASCII map via hoi4_inspect_domain(domain='military', filter_id='theater_map') "
            "or read resource hoi4://map/theater before repositioning or assigning armies."
        ),
    }


def classify_provinces_direction(provinces, state, *, game_root=None, coords_override=None):
    """Classify a province list into 8-way compass direction or 'Overseas' relative to own homeland centroid."""
    if not provinces or not isinstance(state, dict):
        return None
    m = state.get("map")
    if not isinstance(m, dict) or m.get("available") is not True or not isinstance(m.get("provinces"), list):
        return None
    own_cid = cg.own_country_id(state)
    if not own_cid:
        return None
    coords = _resolve_coords(game_root, coords_override)
    if not coords:
        return None
    provs = {r["id"]: r for r in m["provinces"] if isinstance(r, dict) and isinstance(r.get("id"), int)}
    own_provs = {pid for pid, row in provs.items() if int(row.get("c") or 0) == own_cid and pid in coords}
    if not own_provs:
        return None
    cap_sid = m.get("capital_state_id")
    cap_candidates = [pid for pid in own_provs if cap_sid and (provs[pid].get("s") == cap_sid)] or list(own_provs)
    capital_pid = max(cap_candidates, key=lambda p: (int(provs[p].get("vp") or 0), -p)) if cap_candidates else None
    comps = _connected_own_components(provs, own_provs, coords, capital_pid)
    if not comps:
        return None
    main_own = set(comps[0]["province_set"])
    pts = [coords[p] for p in main_own if p in coords]
    if not pts:
        return None
    target_pts = [coords[p] for p in provinces if isinstance(p, int) and p in coords]
    if not target_pts:
        return None
    own_targets = [p for p in provinces if isinstance(p, int) and p in own_provs]
    if own_targets and not any(p in main_own for p in own_targets):
        return "Overseas"
    cx = sum(x for x, _ in pts) / len(pts)
    cz = sum(z for _, z in pts) / len(pts)
    span_x = max(max(x for x, _ in pts) - min(x for x, _ in pts), 1.0)
    span_z = max(max(z for _, z in pts) - min(z for _, z in pts), 1.0)
    tx = sum(x for x, _ in target_pts) / len(target_pts)
    tz = sum(z for _, z in target_pts) / len(target_pts)
    dx = (tx - cx) / (span_x * 0.5)
    dz = (tz - cz) / (span_z * 0.5)
    if abs(dx) > 2.2 or abs(dz) > 2.2:
        return "Overseas"
    if abs(dx) < 0.22 and abs(dz) < 0.22:
        return "Center"
    ns = "North" if dz >= 0.22 else ("South" if dz <= -0.22 else "")
    ew = "East" if dx >= 0.22 else ("West" if dx <= -0.22 else "")
    if ns and ew:
        return f"{ns}{ew.lower()}"
    return ns or ew or "Center"

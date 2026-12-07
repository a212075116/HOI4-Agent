"""Pure live-runtime encirclement ("pincer / pocket") planner for HOI4-Agent-Bridge.

Zero disk scanning and zero fog-of-war peeking: consumes exclusively live runtime
memory from `state["map"]`, `state["world_live"]`, `state["military"]`,
`state["politics"]`, and `state["localization"]` (plus optional `synthetic_override`
for unit tests), combined with `hoi4_defines` terrain normalization.
"""

from collections import deque
import heapq

try:
    import hoi4_defines
    import map_and_tree_intel as mti
except ImportError:  # pragma: no cover - package import fallback
    from . import hoi4_defines
    from . import map_and_tree_intel as mti


TERRAIN_COST_MULTIPLIERS = {
    "plains": 1.0,
    "desert": 1.05,
    "forest": 1.35,
    "urban": 1.40,
    "hills": 1.45,
    "jungle": 1.65,
    "marsh": 1.75,
    "mountain": 2.30,
}

_DEFAULT_MIN_POCKETS = {1: 1, 2: 2, 3: 4}
_MAX_FRONT1_CANDIDATES = 140
_MAX_TWO_CUT_PAIRS = 1800
_MAX_THREE_CUT_TRIPLES = 600


def _dict(obj):
    return obj if isinstance(obj, dict) else {}


def _list(obj):
    return obj if isinstance(obj, list) else []


def _as_float(val, default=None):
    if val is None or isinstance(val, bool):
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _as_int(val, default=None):
    fv = _as_float(val, None)
    return int(round(fv)) if fv is not None else default


def _norm_tag(val):
    if not isinstance(val, str):
        return ""
    return mti.strip_paradox_escapes(val).strip().upper()


def _is_impassable_terrain_text(raw_name):
    if not isinstance(raw_name, str):
        return False
    low = raw_name.strip().lower()
    return ("lake" in low) or ("\u6e56" in low) or ("impassable" in low)


def _loc_state_name(loc_entries, sid):
    if not sid:
        return "Unknown State"
    raw = loc_entries.get(f"STATE_{sid}")
    if isinstance(raw, str) and raw.strip():
        return mti.strip_paradox_escapes(raw)
    return f"State {sid}"


def _loc_prov_label(loc_entries, pid, sid):
    vp_raw = loc_entries.get(f"VICTORY_POINTS_{pid}")
    if isinstance(vp_raw, str) and vp_raw.strip():
        return mti.strip_paradox_escapes(vp_raw)
    if sid:
        st_raw = loc_entries.get(f"STATE_{sid}")
        if isinstance(st_raw, str) and st_raw.strip():
            return f"{mti.strip_paradox_escapes(st_raw)} ({pid})"
    return f"Prov {pid}"


def _extract_world_live_by_tag(state):
    wl = _dict(state.get("world_live"))
    if not isinstance(wl.get("countries"), list) or wl.get("available") is False:
        wl = _dict(state.get("world"))
        if not isinstance(wl.get("countries"), list) or wl.get("available") is False:
            return {}
    out = {}
    for c in wl["countries"]:
        if isinstance(c, dict):
            t = _norm_tag(c.get("tag"))
            if t:
                out[t] = c
    return out


def _faction_key(fac):
    if isinstance(fac, dict):
        k = mti.strip_paradox_escapes(str(fac.get("key") or "")).strip().lower()
        n = mti.strip_paradox_escapes(str(fac.get("name") or "")).strip().lower()
        return k or n
    if isinstance(fac, str):
        return mti.strip_paradox_escapes(fac).strip().lower()
    return ""


def _resolve_countries_and_sides(state, params, syn, wl_by_tag):
    """Resolve player, war allies, and enemy countries strictly from live runtime state."""
    map_obj = _dict(state.get("map"))
    snap_state = _dict(_dict(state.get("snapshot")).get("state"))
    dip = _dict(_dict(state.get("politics")).get("diplomacy"))
    mil = _dict(state.get("military"))
    wc = _dict(mil.get("war_context"))

    cid_to_tag = {}
    tag_to_cid = {}

    raw_countries = map_obj.get("countries")
    if isinstance(raw_countries, dict):
        for k, v in raw_countries.items():
            cid = _as_int(k, 0)
            tag = _norm_tag(v)
            if cid > 0 and tag:
                cid_to_tag[cid] = tag
                tag_to_cid[tag] = cid
    elif isinstance(raw_countries, list):
        for item in raw_countries:
            if isinstance(item, dict):
                cid = _as_int(item.get("id") or item.get("country_id"), 0)
                tag = _norm_tag(item.get("tag"))
                if cid > 0 and tag:
                    cid_to_tag[cid] = tag
                    tag_to_cid[tag] = cid

    for tag, c in wl_by_tag.items():
        cid = _as_int(c.get("country_id") or c.get("id"), 0)
        if cid > 0 and tag:
            cid_to_tag.setdefault(cid, tag)
            tag_to_cid.setdefault(tag, cid)

    for src in _list(dip.get("targets")) + _list(dip.get("war_opponents")) + _list(dip.get("allies_in_war")):
        if isinstance(src, dict):
            cid = _as_int(src.get("country_id") or src.get("id"), 0)
            tag = _norm_tag(src.get("tag"))
            if cid > 0 and tag:
                cid_to_tag.setdefault(cid, tag)
                tag_to_cid.setdefault(tag, cid)

    own_cid = (
        _as_int(syn.get("own_country_id"), 0)
        or _as_int(map_obj.get("own_country_id"), 0)
        or _as_int(_dict(_dict(state.get("research")).get("country")).get("id"), 0)
        or _as_int(_dict(snap_state.get("player_country")).get("id"), 0)
    )
    own_tag = (
        _norm_tag(syn.get("player_tag"))
        or _norm_tag(map_obj.get("own_tag"))
        or _norm_tag(_dict(_dict(state.get("research")).get("country")).get("tag"))
        or _norm_tag(_dict(snap_state.get("player_country")).get("tag"))
        or (cid_to_tag.get(own_cid, "") if own_cid else "")
    )
    if own_cid <= 0 and own_tag:
        own_cid = tag_to_cid.get(own_tag, 0)
    if own_cid > 0 and own_tag:
        cid_to_tag.setdefault(own_cid, own_tag)
        tag_to_cid.setdefault(own_tag, own_cid)

    explicit_target = _norm_tag(params.get("target_tag")) or _norm_tag(syn.get("target_tag"))

    active_enemy_tags = set()
    active_enemy_cids = set()

    def _add_enemy(tag_val, cid_val=0):
        t = _norm_tag(tag_val)
        c = _as_int(cid_val, 0) or (tag_to_cid.get(t, 0) if t else 0)
        if not t and c > 0:
            t = cid_to_tag.get(c, "")
        if (own_tag and t == own_tag) or (own_cid > 0 and c == own_cid):
            return
        if t:
            active_enemy_tags.add(t)
        if c > 0:
            active_enemy_cids.add(c)

    for opp in _list(dip.get("war_opponents")):
        if isinstance(opp, dict):
            _add_enemy(opp.get("tag"), opp.get("country_id") or opp.get("id"))
        else:
            _add_enemy(opp, 0)

    for row in _list(dip.get("targets")):
        if isinstance(row, dict) and row.get("at_war") is True:
            _add_enemy(row.get("tag"), row.get("country_id") or row.get("id"))

    for opp in _list(wc.get("opponents")) + _list(_dict(mil.get("war")).get("opponents")):
        if isinstance(opp, dict):
            _add_enemy(opp.get("tag"), opp.get("country_id") or opp.get("id"))
        else:
            _add_enemy(opp, 0)

    for tag, c in wl_by_tag.items():
        we_tags = {_norm_tag(x) for x in _list(c.get("war_enemy_tags")) if _norm_tag(x)}
        if own_tag and own_tag in we_tags:
            _add_enemy(tag, c.get("country_id") or c.get("id"))

    for item in _list(syn.get("war_opponents")) + _list(syn.get("enemy_tags")):
        if isinstance(item, dict):
            _add_enemy(item.get("tag"), item.get("country_id") or item.get("id"))
        else:
            _add_enemy(item, 0)

    at_war = bool(wc.get("at_war") or active_enemy_tags or active_enemy_cids)

    if explicit_target:
        enemy_tags = {explicit_target} if explicit_target != own_tag else set()
        enemy_cids = {tag_to_cid[explicit_target]} if explicit_target in tag_to_cid else set()
    else:
        enemy_tags = active_enemy_tags
        enemy_cids = active_enemy_cids

    ally_tags = set()
    ally_cids = set()

    def _add_ally(tag_val, cid_val=0):
        t = _norm_tag(tag_val)
        c = _as_int(cid_val, 0) or (tag_to_cid.get(t, 0) if t else 0)
        if not t and c > 0:
            t = cid_to_tag.get(c, "")
        if (own_tag and t == own_tag) or (own_cid > 0 and c == own_cid):
            return
        if (t and t in enemy_tags) or (c > 0 and c in enemy_cids):
            return
        if t:
            ally_tags.add(t)
        if c > 0:
            ally_cids.add(c)

    for a in _list(dip.get("allies_in_war")) + _list(syn.get("allies_in_war")):
        if isinstance(a, dict):
            _add_ally(a.get("tag"), a.get("country_id") or a.get("id"))
        else:
            _add_ally(a, 0)

    for row in _list(dip.get("targets")):
        if isinstance(row, dict) and row.get("in_same_faction") is True and row.get("at_war") is not True:
            _add_ally(row.get("tag"), row.get("country_id") or row.get("id"))

    own_fac = _faction_key(_dict(wl_by_tag.get(own_tag)).get("faction"))
    if own_fac:
        for tag, c in wl_by_tag.items():
            if _faction_key(c.get("faction")) == own_fac:
                if c.get("at_war") is True or not at_war:
                    _add_ally(tag, c.get("country_id") or c.get("id"))

    return {
        "own_cid": own_cid,
        "own_tag": own_tag or (f"CID_{own_cid}" if own_cid else ""),
        "target_tag": explicit_target,
        "at_war": at_war,
        "cid_to_tag": cid_to_tag,
        "tag_to_cid": tag_to_cid,
        "enemy_tags": enemy_tags,
        "enemy_cids": enemy_cids,
        "ally_tags": ally_tags,
        "ally_cids": ally_cids,
    }


def _build_runtime_graph(state, sides, syn):
    """Extract passable province graph, terrain weights, ports/coasts, and impassable walls."""
    map_obj = _dict(state.get("map"))
    has_syn_map = isinstance(syn.get("provinces"), (list, dict))
    has_live_map = (
        map_obj.get("available") is True
        and isinstance(map_obj.get("provinces"), list)
        and len(map_obj.get("provinces") or ()) > 0
    )
    if not has_live_map and not has_syn_map:
        return None

    terrains_raw = syn.get("terrains") if isinstance(syn.get("terrains"), list) else map_obj.get("terrains")
    terrains_list = [str(x) for x in _list(terrains_raw)]

    raw_provs = {}
    if has_live_map:
        for row in map_obj["provinces"]:
            if isinstance(row, dict):
                pid = _as_int(row.get("id"), 0)
                if pid > 0:
                    raw_provs[pid] = row

    if has_syn_map:
        syn_p = syn["provinces"]
        items = syn_p.values() if isinstance(syn_p, dict) else syn_p
        for row in items:
            if isinstance(row, dict):
                pid = _as_int(row.get("id") or row.get("province_id"), 0)
                if pid > 0:
                    raw_provs[pid] = row

    if not raw_provs:
        return None

    cid_to_tag = sides["cid_to_tag"]
    tag_to_cid = sides["tag_to_cid"]

    def _resolve_ctrl_key(row):
        raw_c = row.get("c") if row.get("c") is not None else (row.get("controller_tag") or row.get("controller"))
        if isinstance(raw_c, str):
            t = _norm_tag(raw_c)
            if not t:
                return None
            return tag_to_cid.get(t, t)
        cid = _as_int(raw_c, 0)
        if cid > 0:
            return cid
        return None

    def _ctrl_matches(ctrl_key, cid_set, tag_set):
        if ctrl_key is None:
            return False
        if isinstance(ctrl_key, int):
            if ctrl_key in cid_set:
                return True
            t = cid_to_tag.get(ctrl_key, "")
            return bool(t and t in tag_set)
        return ctrl_key in tag_set

    impassable_provs = set()
    passable_provs = set()
    prov_terrain = {}
    prov_state = {}
    prov_vp = {}
    prov_is_port = {}
    prov_is_coastal = {}
    prov_is_capital = {}
    prov_ctrl = {}

    for pid, row in raw_provs.items():
        t_idx = row.get("t")
        if isinstance(t_idx, int) and not isinstance(t_idx, bool) and 0 <= t_idx < len(terrains_list):
            raw_t = terrains_list[t_idx]
        else:
            raw_t = str(row.get("terrain") or "")

        if row.get("impassable") is True or _is_impassable_terrain_text(raw_t):
            impassable_provs.add(pid)
            continue

        passable_provs.add(pid)
        prov_terrain[pid] = hoi4_defines.normalize_runtime_terrain(raw_t)
        prov_state[pid] = _as_int(row.get("s") or row.get("state_id"), 0) or 0
        prov_vp[pid] = float(_as_float(row.get("vp"), 0.0) or 0.0)
        is_port = bool(row.get("port") or row.get("is_port"))
        prov_is_port[pid] = is_port
        prov_is_coastal[pid] = bool(row.get("coast") or row.get("coastal") or row.get("is_coastal") or is_port)
        prov_is_capital[pid] = bool(row.get("capital") or row.get("is_capital"))
        prov_ctrl[pid] = _resolve_ctrl_key(row)

    own_cid_set = {sides["own_cid"]} if sides["own_cid"] > 0 else set()
    own_tag_set = {sides["own_tag"]} if sides["own_tag"] else set()
    ally_cid_set = sides["ally_cids"]
    ally_tag_set = sides["ally_tags"]
    enemy_cid_set = sides["enemy_cids"]
    enemy_tag_set = sides["enemy_tags"]

    own_provs = set()
    ally_provs = set()
    enemy_provs = set()
    neutral_provs = set()

    for pid in passable_provs:
        ck = prov_ctrl[pid]
        if _ctrl_matches(ck, own_cid_set, own_tag_set):
            own_provs.add(pid)
        elif _ctrl_matches(ck, ally_cid_set, ally_tag_set):
            ally_provs.add(pid)
        elif _ctrl_matches(ck, enemy_cid_set, enemy_tag_set):
            enemy_provs.add(pid)
        else:
            neutral_provs.add(pid)

    land_adj = {pid: set() for pid in passable_provs}
    touches_wall = {pid: False for pid in passable_provs}

    def _add_edge(u, v, kind):
        if u == v or u not in passable_provs:
            return
        if kind >= 4 or v in impassable_provs:
            touches_wall[u] = True
            if v in passable_provs:
                touches_wall[v] = True
            return
        if kind in (0, 1, 2) and v in passable_provs:
            land_adj[u].add(v)
            land_adj[v].add(u)

    for pid in passable_provs:
        row = raw_provs[pid]
        for edge in _list(row.get("e") or row.get("edges")):
            if isinstance(edge, (list, tuple)) and edge:
                dst = _as_int(edge[0], 0)
                kind = _as_int(edge[1], 0) if len(edge) > 1 else 0
                if dst > 0:
                    _add_edge(pid, dst, kind)
            elif isinstance(edge, int) and edge > 0:
                _add_edge(pid, edge, 0)

    # Also check impassable provinces' edges in case edges were listed one-way from lake -> land.
    for pid in impassable_provs:
        row = raw_provs[pid]
        for edge in _list(row.get("e") or row.get("edges")):
            dst = _as_int(edge[0], 0) if isinstance(edge, (list, tuple)) and edge else _as_int(edge, 0)
            if dst in passable_provs:
                touches_wall[dst] = True

    for edge in _list(syn.get("edges")):
        if isinstance(edge, (list, tuple)) and len(edge) >= 2:
            u = _as_int(edge[0], 0)
            v = _as_int(edge[1], 0)
            kind = _as_int(edge[2], 0) if len(edge) >= 3 else 0
            if u > 0 and v > 0:
                _add_edge(u, v, kind)
                _add_edge(v, u, kind)

    return {
        "passable_provs": passable_provs,
        "impassable_provs": impassable_provs,
        "land_adj": {pid: sorted(nbrs) for pid, nbrs in land_adj.items()},
        "touches_wall": touches_wall,
        "prov_terrain": prov_terrain,
        "prov_state": prov_state,
        "prov_vp": prov_vp,
        "prov_is_port": prov_is_port,
        "prov_is_coastal": prov_is_coastal,
        "prov_is_capital": prov_is_capital,
        "prov_ctrl": prov_ctrl,
        "own_provs": own_provs,
        "ally_provs": ally_provs,
        "enemy_provs": enemy_provs,
        "neutral_provs": neutral_provs,
    }


def _connected_components(nodes, land_adj):
    node_set = set(nodes)
    visited = set()
    comps = []
    for start in sorted(node_set):
        if start in visited:
            continue
        comp = []
        q = deque([start])
        visited.add(start)
        while q:
            u = q.popleft()
            comp.append(u)
            for v in land_adj.get(u, ()):
                if v in node_set and v not in visited:
                    visited.add(v)
                    q.append(v)
        comps.append(comp)
    return comps


def _resolve_anchors(graph, sides, wl_by_tag, state, syn):
    """Resolve enemy capital anchors and own capital anchors with component-VP fallbacks."""
    map_obj = _dict(state.get("map"))
    prov_state = graph["prov_state"]
    prov_vp = graph["prov_vp"]
    prov_ctrl = graph["prov_ctrl"]
    prov_is_capital = graph["prov_is_capital"]
    land_adj = graph["land_adj"]
    enemy_provs = graph["enemy_provs"]
    own_provs = graph["own_provs"]

    # 1. Enemy anchors: per enemy country, passable provinces in its capital_state_id,
    #    else largest connected component's highest-VP province.
    if isinstance(syn.get("enemy_anchors"), list):
        enemy_anchors = {p for p in (_as_int(x, 0) for x in syn["enemy_anchors"]) if p in enemy_provs}
    else:
        enemy_anchors = set()
        by_ctrl = {}
        for p in enemy_provs:
            by_ctrl.setdefault(prov_ctrl[p], set()).add(p)

        for ctrl_key, c_provs in by_ctrl.items():
            tag = sides["cid_to_tag"].get(ctrl_key, "") if isinstance(ctrl_key, int) else str(ctrl_key)
            wl_rec = _dict(wl_by_tag.get(tag))
            cap_sid = _as_int(wl_rec.get("capital_state_id"), 0)

            matched = set()
            if cap_sid:
                matched = {p for p in c_provs if prov_state.get(p) == cap_sid}
            if not matched:
                matched = {p for p in c_provs if prov_is_capital.get(p)}
            if not matched:
                comps = _connected_components(c_provs, land_adj)
                if comps:
                    largest = max(comps, key=lambda c: (len(c), sum(prov_vp[x] for x in c), -min(c)))
                    best_p = max(largest, key=lambda x: (prov_vp[x], -x))
                    matched = {best_p}
            enemy_anchors.update(matched)

    # 2. Own anchors: player's capital_state_id provinces, fallback largest own component's highest-VP province.
    if isinstance(syn.get("own_anchors"), list):
        own_anchors = {p for p in (_as_int(x, 0) for x in syn["own_anchors"]) if p in own_provs}
    else:
        own_wl = _dict(wl_by_tag.get(sides["own_tag"]))
        own_cap_sid = (
            _as_int(syn.get("own_capital_state_id"), 0)
            or _as_int(map_obj.get("capital_state_id"), 0)
            or _as_int(own_wl.get("capital_state_id"), 0)
        )
        own_anchors = {p for p in own_provs if own_cap_sid and prov_state.get(p) == own_cap_sid}
        if not own_anchors:
            own_anchors = {p for p in own_provs if prov_is_capital.get(p)}
        if not own_anchors and own_provs:
            comps = _connected_components(own_provs, land_adj)
            if comps:
                largest = max(comps, key=lambda c: (len(c), sum(prov_vp[x] for x in c), -min(c)))
                best_p = max(largest, key=lambda x: (prov_vp[x], -x))
                own_anchors = {best_p}

    return enemy_anchors, own_anchors


def _extract_military_context(state):
    """Extract own division positions/readiness and public active battle provinces."""
    mil = _dict(state.get("military"))
    units = [u for u in _list(mil.get("units")) if isinstance(u, dict)]
    ratio_scale = float(_as_float(mil.get("readiness_ratio_scale"), 100000.0) or 100000.0)

    army_id_to_index = {}
    for a in _list(_dict(mil.get("armies")).get("targets")):
        if not isinstance(a, dict):
            continue
        aid = a.get("id")
        aidx = _as_int(a.get("index"), None)
        if aid is not None and aidx is not None:
            army_id_to_index[str(aid)] = aidx

    units_by_prov = {}
    total_units = 0
    for u in units:
        pid = _as_int(u.get("province"), 0)
        if pid <= 0:
            continue
        total_units += 1
        uid = str(u.get("id") or f"u_{total_units}")
        ready = _dict(u.get("readiness"))
        org_raw = _as_float(ready.get("organization_ratio_raw"), None) if ready.get("available") is not False else None
        org_ratio = max(0.0, min(1.0, org_raw / max(1.0, ratio_scale))) if org_raw is not None else 1.0

        sup_pct = mti.extract_unit_supply_pct(u)
        sup_ratio = max(0.0, min(1.0, sup_pct / 100.0)) if sup_pct is not None else 1.0

        ex_army = _dict(_dict(u.get("exercise")).get("army"))
        army_id = ex_army.get("id") or _dict(u.get("army")).get("id") or u.get("army_id")
        army_index = _as_int(ex_army.get("index") or _dict(u.get("army")).get("index") or u.get("army_index"), None)
        if army_index is None and army_id is not None:
            army_index = army_id_to_index.get(str(army_id))

        units_by_prov.setdefault(pid, []).append({
            "id": uid,
            "org_ratio": org_ratio,
            "supply_ratio": sup_ratio,
            "army_id": army_id,
            "army_index": army_index,
        })

    cc = _dict(mil.get("combat_context"))
    battle_provs = set()
    if cc.get("available") is not False:
        for b in _list(cc.get("battles")):
            if isinstance(b, dict):
                bp = _as_int(b.get("province"), 0)
                if bp > 0:
                    battle_provs.add(bp)

    return units_by_prov, battle_provs, total_units


def _tarjan_one_cuts(sub_nodes, anchors, land_adj):
    """Exact O(V+E) iterative Tarjan articulation points separating pockets from all anchors."""
    if not sub_nodes or not anchors:
        return {}
    sub_set = set(sub_nodes)
    anc_list = sorted(a for a in anchors if a in sub_set)
    if not anc_list:
        return {}

    root = -1
    adj_aug = {root: anc_list}
    for u in sub_set:
        nbrs = [v for v in land_adj.get(u, ()) if v in sub_set]
        if u in anchors:
            nbrs.append(root)
        adj_aug[u] = nbrs

    dfn = {root: 0}
    low = {root: 0}
    parent = {root: None}
    children = {root: []}
    dfs_order = [root]
    pos = {root: 0}
    end_pos = {}
    timer = 1

    stack = [[root, 0]]
    while stack:
        u, idx = stack[-1]
        nbrs = adj_aug[u]
        if idx < len(nbrs):
            stack[-1][1] = idx + 1
            v = nbrs[idx]
            if v not in dfn:
                dfn[v] = low[v] = timer
                timer += 1
                parent[v] = u
                children.setdefault(u, []).append(v)
                children.setdefault(v, [])
                pos[v] = len(dfs_order)
                dfs_order.append(v)
                stack.append([v, 0])
            elif v != parent[u]:
                if dfn[v] < low[u]:
                    low[u] = dfn[v]
        else:
            end_pos[u] = len(dfs_order)
            stack.pop()
            p = parent[u]
            if p is not None and low[u] < low[p]:
                low[p] = low[u]

    one_cuts = {}
    for u in sub_set:
        if u in anchors or u not in dfn:
            continue
        pocket = set()
        for ch in children.get(u, ()):
            if low[ch] >= dfn[u]:
                pocket.update(dfs_order[pos[ch]:end_pos[ch]])
        if pocket:
            one_cuts[u] = pocket
    return one_cuts


def _bfs_distances(seeds, allowed_set, land_adj, max_depth=None):
    dist = {}
    q = deque()
    for s in sorted(seeds):
        if s in allowed_set:
            dist[s] = 0
            q.append(s)
    while q:
        u = q.popleft()
        d = dist[u]
        if max_depth is not None and d >= max_depth:
            continue
        for v in land_adj.get(u, ()):
            if v in allowed_set and v not in dist:
                dist[v] = d + 1
                q.append(v)
    return dist


def _find_disconnected_after_cut(cut_set, sub_set, anchors, land_adj, d_anc):
    """Exact guided search returning all provinces in `sub_set \\ cut_set` isolated from `anchors`."""
    starts = set()
    for c in cut_set:
        for nb in land_adj.get(c, ()):
            if nb in sub_set and nb not in cut_set:
                starts.add(nb)

    known_safe = set(anchors)
    trapped = set()
    for s in sorted(starts):
        if s in known_safe or s in trapped:
            continue
        comp = {s}
        pq = [(d_anc.get(s, 999999), s)]
        found_anchor = False
        while pq:
            _, cur = heapq.heappop(pq)
            if cur in known_safe:
                found_anchor = True
                break
            for nb in land_adj.get(cur, ()):
                if nb not in sub_set or nb in cut_set or nb in comp:
                    continue
                if nb in known_safe:
                    found_anchor = True
                    break
                comp.add(nb)
                heapq.heappush(pq, (d_anc.get(nb, 999999), nb))
            if found_anchor:
                break
        if found_anchor:
            known_safe.update(comp)
        else:
            trapped.update(comp)
    return trapped


def _solve_already_cut_off_pockets(graph, enemy_anchors, units_by_prov, battle_provs, loc_entries):
    enemy_provs = graph["enemy_provs"]
    friendly_provs = graph["own_provs"] | graph["ally_provs"]
    land_adj = graph["land_adj"]

    main_dist = _bfs_distances(enemy_anchors, enemy_provs, land_adj)
    main_enemy_connected = set(main_dist.keys())
    disconnected = enemy_provs - main_enemy_connected
    if not disconnected:
        return main_enemy_connected, main_dist, []

    comps = _connected_components(disconnected, land_adj)
    pockets = []
    for comp in comps:
        comp_set = set(comp)
        port_provs = sorted(p for p in comp if graph["prov_is_port"][p])
        has_port = bool(port_provs)
        confirmed_combat = any(p in battle_provs for p in comp) or any(
            nb in battle_provs for p in comp for nb in land_adj.get(p, ())
        )
        adj_friendly = {nb for p in comp for nb in land_adj.get(p, ()) if nb in friendly_provs}
        nearby_divs = sum(len(units_by_prov.get(fp, ())) for fp in (adj_friendly | comp_set))
        state_ids = sorted({graph["prov_state"][p] for p in comp if graph["prov_state"][p] > 0})
        state_names = [_loc_state_name(loc_entries, sid) for sid in state_ids]
        total_vp = round(sum(graph["prov_vp"][p] for p in comp), 2)

        actionable = bool(nearby_divs > 0 or confirmed_combat or (not has_port and bool(adj_friendly)))
        pockets.append({
            "pocket_provinces": sorted(comp),
            "size": len(comp),
            "total_vp": total_vp,
            "has_port": has_port,
            "port_provinces": port_provs,
            "confirmed_combat_contact": confirmed_combat,
            "actionable": actionable,
            "status": "sealed_pocket_crush_now" if not has_port else "coastal_beachhead_seize_port",
            "states": state_names,
            "state_ids": state_ids,
            "nearby_own_divisions": nearby_divs,
        })

    pockets.sort(
        key=lambda r: (
            not r["actionable"],
            r["has_port"],
            not r["confirmed_combat_contact"],
            -(r["nearby_own_divisions"] > 0),
            -r["total_vp"],
            -r["size"],
            r["pocket_provinces"][0],
        )
    )
    return main_enemy_connected, main_dist, pockets


def _score_opportunity(
    cut,
    pocket,
    graph,
    front_dist,
    friendly_provs,
    units_by_prov,
    battle_provs,
    loc_entries,
):
    prov_terrain = graph["prov_terrain"]
    prov_state = graph["prov_state"]
    prov_vp = graph["prov_vp"]
    prov_is_port = graph["prov_is_port"]
    prov_is_coastal = graph["prov_is_coastal"]
    touches_wall = graph["touches_wall"]
    land_adj = graph["land_adj"]
    neutral_provs = graph["neutral_provs"]

    cut_list = list(cut)
    cut_difficulty = sum(
        TERRAIN_COST_MULTIPLIERS.get(prov_terrain.get(c, "plains"), 1.0)
        * (1.0 + 0.45 * max(0, front_dist.get(c, 1) - 1))
        for c in cut_list
    )

    launch_provs = sorted({nb for c in cut_list for nb in land_adj.get(c, ()) if nb in friendly_provs})
    nearby_units = [u for lp in launch_provs for u in units_by_prov.get(lp, ())]
    nearby_divs = len(nearby_units)
    launch_armies = sorted(
        {
            u["army_index"] if u["army_index"] is not None else str(u["army_id"])
            for u in nearby_units
            if u["army_index"] is not None or u["army_id"] is not None
        },
        key=lambda x: (isinstance(x, str), str(x)),
    )

    if nearby_divs > 0:
        avg_org = sum(u["org_ratio"] for u in nearby_units) / nearby_divs
        avg_sup = sum(u["supply_ratio"] for u in nearby_units) / nearby_divs
        launch_avg_org_pct = round(avg_org * 100.0, 1)
        launch_avg_supply_pct = round(avg_sup * 100.0, 1)
        health_factor = max(0.4, 0.5 * avg_org + 0.5 * avg_sup)
        launch_readiness_mult = 1.0 + min(0.40, 0.06 * nearby_divs) * health_factor
        if avg_sup < 0.65:
            launch_readiness = "low_supply_fix_first"
            launch_readiness_mult *= 0.55
        elif avg_org < 0.40:
            launch_readiness = "low_org_rest_first"
            launch_readiness_mult *= 0.55
        else:
            launch_readiness = "ready"
    else:
        launch_avg_org_pct = None
        launch_avg_supply_pct = None
        launch_readiness = "no_adjacent_own_divisions"
        launch_readiness_mult = 1.0

    pocket_sorted = sorted(pocket)
    port_provs = [p for p in pocket_sorted if prov_is_port.get(p)]
    pocket_has_port = bool(port_provs)
    pocket_vps = round(sum(prov_vp.get(p, 0.0) for p in pocket_sorted), 2)

    pocket_touches_sea = any(prov_is_coastal.get(p) or prov_is_port.get(p) for p in pocket_sorted)
    pocket_touches_wall = any(
        touches_wall.get(p) or any(nb in neutral_provs for nb in land_adj.get(p, ()))
        for p in pocket_sorted
    )

    if pocket_touches_sea:
        pattern = "coastal_pin"
    elif pocket_touches_wall:
        pattern = "wall_pin"
    elif len(cut_list) == 1:
        pattern = "single_tile_pinch"
    elif len(cut_list) == 2:
        pattern = "double_pincer"
    else:
        pattern = "corridor_pincer"

    confirmed_combat = any(p in battle_provs for p in pocket_sorted) or any(c in battle_provs for c in cut_list)
    seal_mult = 1.6 if not pocket_has_port else 1.0
    combat_mult = 1.35 if confirmed_combat else 1.0
    efficiency_score = (
        (len(pocket_sorted) * 10.0 + pocket_vps * 1.5)
        * seal_mult
        * combat_mult
        * launch_readiness_mult
        / max(0.5, cut_difficulty)
    )

    max_cut_t = max(TERRAIN_COST_MULTIPLIERS.get(prov_terrain.get(c, "plains"), 1.0) for c in cut_list)
    if pattern == "coastal_pin" and pocket_has_port:
        verdict = "coastal_pin_seize_port"
    elif cut_difficulty >= 3.2 or (max_cut_t >= 2.0 and cut_difficulty >= 2.2):
        verdict = "difficult_terrain_pincer"
    elif (not pocket_has_port) and (
        efficiency_score >= 20.0
        or (len(pocket_sorted) >= 2 and cut_difficulty <= 2.5)
        or (len(cut_list) == 1 and cut_difficulty <= 1.5)
    ):
        verdict = "prime_encirclement"
    else:
        verdict = "feasible_pincer"

    readiness_warning = None
    if verdict == "prime_encirclement" and launch_readiness in ("low_supply_fix_first", "low_org_rest_first"):
        verdict = "prime_encirclement_rest_first"
        readiness_warning = (
            f"Launch force unready ({launch_readiness}: avg_org={launch_avg_org_pct}%, "
            f"avg_supply={launch_avg_supply_pct}%); fix supply / recover org before launching pincer."
        )

    state_ids = sorted({prov_state[p] for p in pocket_sorted if prov_state.get(p, 0) > 0})
    pocket_states = [_loc_state_name(loc_entries, sid) for sid in state_ids]
    cut_labels = [_loc_prov_label(loc_entries, c, prov_state.get(c, 0)) for c in cut_list]
    cut_terrains = [prov_terrain.get(c, "plains") for c in cut_list]

    out_opp = {
        "cut_provinces": cut_list,
        "cut_size": len(cut_list),
        "cut_labels": cut_labels,
        "cut_terrains": cut_terrains,
        "pattern": pattern,
        "pocket_provinces": pocket_sorted,
        "pocket_size": len(pocket_sorted),
        "pocket_vps": pocket_vps,
        "pocket_states": pocket_states,
        "pocket_has_port": pocket_has_port,
        "port_provinces": port_provs,
        "seal_status": "sealed" if not pocket_has_port else "coastal_pin_seize_port",
        "confirmed_combat_contact": confirmed_combat,
        "cut_difficulty": round(cut_difficulty, 3),
        "nearby_own_divisions": nearby_divs,
        "launch_avg_org_pct": launch_avg_org_pct,
        "launch_avg_supply_pct": launch_avg_supply_pct,
        "launch_readiness": launch_readiness,
        "launch_provinces": launch_provs,
        "launch_armies": launch_armies,
        "efficiency_score": round(efficiency_score, 3),
        "verdict": verdict,
    }
    if readiness_warning:
        out_opp["readiness_warning"] = readiness_warning
    return out_opp


def _solve_encirclement_opportunities(
    graph,
    main_enemy_connected,
    d_anc,
    enemy_anchors,
    friendly_provs,
    units_by_prov,
    battle_provs,
    loc_entries,
    max_cut_size,
    max_front_depth,
    min_pockets,
    max_opportunities,
):
    if not main_enemy_connected or not enemy_anchors:
        return {}, []

    land_adj = graph["land_adj"]
    prov_terrain = graph["prov_terrain"]
    prov_is_coastal = graph["prov_is_coastal"]
    prov_is_port = graph["prov_is_port"]
    touches_wall = graph["touches_wall"]
    neutral_provs = graph["neutral_provs"]

    front1_seeds = {
        p for p in main_enemy_connected if any(nb in friendly_provs for nb in land_adj.get(p, ()))
    }
    if not front1_seeds:
        return {}, []

    # front_dist[p] = 1 for frontline enemy tiles, up to max_front_depth.
    raw_dist = _bfs_distances(front1_seeds, main_enemy_connected, land_adj, max_depth=max_front_depth - 1)
    front_dist = {p: d + 1 for p, d in raw_dist.items()}
    near_front = {
        p for p, fd in front_dist.items() if 1 <= fd <= max_front_depth and p not in enemy_anchors
    }
    if not near_front:
        return front_dist, []

    # 1. Exact O(V+E) 1-vertex cuts via Tarjan on G_enemy + super-anchor.
    one_cut_all = _tarjan_one_cuts(main_enemy_connected, enemy_anchors, land_adj)
    best_by_pocket = {}

    def _register_candidate(cut_tuple, pocket_set):
        opp = _score_opportunity(
            cut_tuple, pocket_set, graph, front_dist, friendly_provs, units_by_prov, battle_provs, loc_entries
        )
        pkey = frozenset(pocket_set)
        prev = best_by_pocket.get(pkey)
        if prev is None or (opp["cut_difficulty"], opp["cut_size"], opp["cut_provinces"]) < (
            prev["cut_difficulty"],
            prev["cut_size"],
            prev["cut_provinces"],
        ):
            best_by_pocket[pkey] = opp

    for u, pocket in one_cut_all.items():
        if u in near_front and len(pocket) >= min_pockets[1]:
            _register_candidate((u,), pocket)

    # 2. Exact 2-vertex cuts on nearby frontier pairs (front_dist[u] == 1, front_dist[v] <= 2, graph dist <= 4).
    if max_cut_size >= 2:
        front1_cands = sorted(
            (p for p in near_front if front_dist[p] == 1),
            key=lambda p: (TERRAIN_COST_MULTIPLIERS.get(prov_terrain.get(p, "plains"), 1.0), -len(land_adj.get(p, ())), p),
        )[:_MAX_FRONT1_CANDIDATES]

        pair_cands = []
        seen_pairs = set()
        for u in front1_cands:
            local_d = _bfs_distances({u}, main_enemy_connected, land_adj, max_depth=4)
            for v, hd in local_d.items():
                if v == u or hd > 4 or v not in near_front or front_dist[v] > 2:
                    continue
                pair = (u, v) if u < v else (v, u)
                if pair not in seen_pairs:
                    seen_pairs.add(pair)
                    score_hint = (
                        front_dist[u] + front_dist[v],
                        TERRAIN_COST_MULTIPLIERS.get(prov_terrain.get(u, "plains"), 1.0)
                        + TERRAIN_COST_MULTIPLIERS.get(prov_terrain.get(v, "plains"), 1.0),
                        hd,
                        pair,
                    )
                    pair_cands.append((score_hint, pair))

        pair_cands.sort(key=lambda x: x[0])
        for _, (u, v) in pair_cands[:_MAX_TWO_CUT_PAIRS]:
            trapped = _find_disconnected_after_cut({u, v}, main_enemy_connected, enemy_anchors, land_adj, d_anc)
            if len(trapped) < min_pockets[2]:
                continue
            already_1cut = set(one_cut_all.get(u, ())) | set(one_cut_all.get(v, ()))
            if trapped.issubset(already_1cut):
                continue
            # Order cut so frontline entry tile appears first.
            ordered_cut = (u, v) if (front_dist[u], u) <= (front_dist[v], v) else (v, u)
            _register_candidate(ordered_cut, trapped)

    # 3. Optional 3-vertex shallow corridor (u, w, v) if < max_opportunities 1/2-cuts were found.
    if max_cut_size >= 3 and len(best_by_pocket) < max_opportunities:
        def _touches_front_or_boundary(x):
            if front_dist.get(x, 99) == 1:
                return True
            if prov_is_coastal.get(x) or prov_is_port.get(x) or touches_wall.get(x):
                return True
            return any(nb in neutral_provs for nb in land_adj.get(x, ()))

        triple_cands = []
        seen_triples = set()
        for w in sorted(near_front):
            nbrs = [u for u in land_adj.get(w, ()) if u in near_front and _touches_front_or_boundary(u)]
            for i in range(len(nbrs)):
                u = nbrs[i]
                for j in range(i + 1, len(nbrs)):
                    v = nbrs[j]
                    if front_dist[u] != 1 and front_dist[w] != 1 and front_dist[v] != 1:
                        continue
                    tkey = tuple(sorted((u, w, v)))
                    if tkey in seen_triples:
                        continue
                    seen_triples.add(tkey)
                    ordered = (u, w, v) if (front_dist[u], u) <= (front_dist[v], v) else (v, w, u)
                    hint = (
                        front_dist[u] + front_dist[w] + front_dist[v],
                        sum(TERRAIN_COST_MULTIPLIERS.get(prov_terrain.get(x, "plains"), 1.0) for x in ordered),
                        ordered,
                    )
                    triple_cands.append((hint, ordered))

        triple_cands.sort(key=lambda x: x[0])
        for _, (u, w, v) in triple_cands[:_MAX_THREE_CUT_TRIPLES]:
            cut_set = {u, w, v}
            trapped = _find_disconnected_after_cut(cut_set, main_enemy_connected, enemy_anchors, land_adj, d_anc)
            if len(trapped) < min_pockets[3]:
                continue
            already_1cut = set(one_cut_all.get(u, ())) | set(one_cut_all.get(w, ())) | set(one_cut_all.get(v, ()))
            if trapped.issubset(already_1cut):
                continue
            already_2cut = set()
            for a, b in ((u, w), (w, v), (u, v)):
                already_2cut.update(_find_disconnected_after_cut({a, b}, main_enemy_connected, enemy_anchors, land_adj, d_anc))
            if trapped.issubset(already_2cut):
                continue
            _register_candidate((u, w, v), trapped)

    # Prune sub-pockets strictly dominated by a shallower/better outer cut that traps the inner cut too.
    all_opps = list(best_by_pocket.values())
    filtered_opps = []
    for b in all_opps:
        b_pocket = set(b["pocket_provinces"])
        b_cut = set(b["cut_provinces"])
        dominated = any(
            a is not b
            and b_pocket < set(a["pocket_provinces"])
            and b_cut <= set(a["pocket_provinces"])
            and (a["efficiency_score"] >= b["efficiency_score"] or a["cut_difficulty"] <= b["cut_difficulty"])
            for a in all_opps
        )
        if not dominated:
            filtered_opps.append(b)

    opportunities = sorted(
        filtered_opps,
        key=lambda o: (-o["efficiency_score"], o["cut_difficulty"], -o["pocket_size"], o["cut_provinces"]),
    )[:max_opportunities]

    for idx, opp in enumerate(opportunities, start=1):
        opp["rank"] = idx
    return front_dist, opportunities


def _solve_own_encirclement_risks(graph, own_anchors, units_by_prov, loc_entries):
    """Identify 1-tile and 2-tile frontline bottlenecks risking trapping own divisions."""
    own_provs = graph["own_provs"]
    enemy_provs = graph["enemy_provs"]
    land_adj = graph["land_adj"]
    prov_state = graph["prov_state"]
    prov_is_port = graph["prov_is_port"]

    if not own_provs or not own_anchors or not enemy_provs:
        return []

    d_anc_own = _bfs_distances(own_anchors, own_provs, land_adj)
    main_own = set(d_anc_own.keys())
    own_front = {u for u in main_own if any(nb in enemy_provs for nb in land_adj.get(u, ()))}
    if not own_front:
        return []

    one_cut_own = _tarjan_one_cuts(main_own, own_anchors, land_adj)
    best_by_q = {}

    def _record_risk(cut_nodes, trapped_q):
        at_risk_units = sorted(
            u["id"] for q in trapped_q for u in units_by_prov.get(q, ())
        )
        if not at_risk_units:
            return
        cut_list = sorted(cut_nodes)
        has_port = any(prov_is_port.get(q) for q in trapped_q)
        div_cnt = len(at_risk_units)
        cut_sz = len(cut_list)
        if (cut_sz == 1 and (not has_port or div_cnt >= 2)) or div_cnt >= 3 or (not has_port and div_cnt >= 2):
            severity = "critical"
        else:
            severity = "warning"
        labels = [_loc_prov_label(loc_entries, p, prov_state.get(p, 0)) for p in cut_list]
        escape_msg = "with port escape" if has_port else "with NO port escape"
        hint = (
            f"Reinforce bottleneck {labels} ({cut_list}): loss traps {div_cnt} own division(s) "
            f"across {len(trapped_q)} province(s) {escape_msg}."
        )
        rec = {
            "severity": severity,
            "cut_size": cut_sz,
            "bottleneck_provinces": cut_list,
            "bottleneck_labels": labels,
            "at_risk_provinces": sorted(trapped_q),
            "at_risk_division_count": div_cnt,
            "at_risk_unit_ids": at_risk_units[:8],
            "has_port_escape": has_port,
            "hint": hint,
        }
        qkey = frozenset(trapped_q)
        prev = best_by_q.get(qkey)
        if prev is None or (rec["cut_size"], -rec["at_risk_division_count"], rec["bottleneck_provinces"]) < (
            prev["cut_size"],
            -prev["at_risk_division_count"],
            prev["bottleneck_provinces"],
        ):
            best_by_q[qkey] = rec

    for u in sorted(own_front):
        if u in own_anchors:
            continue
        q_set = one_cut_own.get(u)
        if q_set:
            _record_risk((u,), q_set)

    # Check 2-tile adjacent / nearby enemy-border bottlenecks (u, v in own_front \ own_anchors, dist <= 3).
    front_cands = sorted(u for u in own_front if u not in own_anchors)
    seen_pairs = set()
    for u in front_cands:
        local_d = _bfs_distances({u}, main_own, land_adj, max_depth=3)
        for v, hd in local_d.items():
            if v == u or hd > 3 or v not in own_front or v in own_anchors:
                continue
            pair = (u, v) if u < v else (v, u)
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            trapped_q = _find_disconnected_after_cut({u, v}, main_own, own_anchors, land_adj, d_anc_own)
            if not trapped_q:
                continue
            already_1cut_q = set(one_cut_own.get(u, ())) | set(one_cut_own.get(v, ()))
            if trapped_q.issubset(already_1cut_q):
                continue
            _record_risk(pair, trapped_q)

    risks = sorted(
        best_by_q.values(),
        key=lambda r: (
            0 if r["severity"] == "critical" else 1,
            -r["at_risk_division_count"],
            r["cut_size"],
            r["has_port_escape"],
            r["bottleneck_provinces"],
        ),
    )
    return risks[:5]


def _evaluate_elastic_lure_opportunity(graph, sides, wl_by_tag, loc_entries):
    """Evaluate elastic-defense / lure-and-snipe ('引蛇出洞') opportunity strictly from live map + public ledger.

    When own homeland depth is large and enemy division density is thin, retreating 2 tiles to a concave
    `fallback_create` ring forces the enemy to advance and stretch thin, opening zero-defense corridors to
    snipe enemy core VPs rapidly.
    """
    own_provs = graph["own_provs"]
    enemy_provs = graph["enemy_provs"]
    land_adj = graph["land_adj"]
    prov_state = graph["prov_state"]
    prov_vp = graph["prov_vp"]
    prov_cap = graph["prov_is_capital"]

    own_border = {u for u in own_provs if any(nb in enemy_provs for nb in land_adj.get(u, ()))}
    if not own_border or not enemy_provs:
        return {"available": False, "recommended": False, "reason": "NO_SHARED_LAND_BORDER"}

    # Public-ledger estimate of total enemy divisions (zero fog-of-war peeking)
    enemy_divs_est = 0
    for et in sides.get("enemy_tags") or ():
        row = _dict(wl_by_tag.get(et))
        est = _as_int(row.get("estimated_divisions") or row.get("divisions") or row.get("army_divisions"), 0)
        if est <= 0:
            dr = row.get("divisions_range")
            if isinstance(dr, (list, tuple)) and len(dr) >= 2:
                est = int(round(((_as_int(dr[0], 0) or 0) + (_as_int(dr[1], 0) or 0)) / 2.0))
        enemy_divs_est += max(0, est or 0)
    if enemy_divs_est <= 0:
        enemy_divs_est = max(6, int(round(len(enemy_provs) * 0.45)))

    # BFS depth inside own_provs starting from own_border (0 = border, 1 = 1 tile deep, 2 = 2 tiles deep)
    dist = {u: 0 for u in own_border}
    q = deque(sorted(own_border))
    while q:
        u = q.popleft()
        if dist[u] >= 3:
            continue
        for nb in land_adj.get(u, ()):
            if nb in own_provs and nb not in dist:
                dist[nb] = dist[u] + 1
                q.append(nb)

    cap_states = {prov_state.get(p) for p in own_provs if prov_cap.get(p) and prov_state.get(p)}
    # Lure zone = non-capital, low-VP border + 1-hop interior provinces
    lure_provs = {
        p for p, d in dist.items()
        if d in (0, 1) and not prov_cap.get(p) and (prov_vp.get(p) or 0) < 15 and prov_state.get(p) not in cap_states
    }
    # Concave fallback line = own provinces outside lure_provs directly adjacent to lure_provs (plus protected border anchors)
    fallback_set = {
        p for p in own_provs
        if p not in lure_provs and any(nb in lure_provs or nb in enemy_provs for nb in land_adj.get(p, ()))
    }
    # Order fallback line into a contiguous chain for military.fallback_create
    ordered_fb = []
    if fallback_set:
        rem = set(fallback_set)
        # Start from an endpoint (lowest degree within fallback_set)
        start = min(rem, key=lambda p: (sum(1 for nb in land_adj.get(p, ()) if nb in rem), p))
        cur = start
        while cur is not None:
            ordered_fb.append(cur)
            rem.remove(cur)
            nbs = [nb for nb in land_adj.get(cur, ()) if nb in rem]
            cur = min(nbs) if nbs else (min(rem) if rem else None)

    cur_front = max(1, len(own_border))
    stretched_front = len(fallback_set)
    stretch_ratio = round(stretched_front / cur_front, 2) if cur_front > 0 else 1.0
    divs_before = round(enemy_divs_est / cur_front, 2)
    divs_after = round(enemy_divs_est / max(1, stretched_front), 2)
    own_states_cnt = len({prov_state[p] for p in own_provs if prov_state.get(p)})

    lure_sids = sorted({prov_state[p] for p in lure_provs if prov_state.get(p)})
    lure_state_rows = [
        {"state_id": sid, "name": loc_entries.get(f"STATE_{sid}") or f"State {sid}"}
        for sid in lure_sids[:8]
    ]

    # Rank near-border enemy VP targets for rapid post-stretch counter-blitz
    e_dist = {}
    eq = deque()
    for ep in sorted(enemy_provs):
        if any(nb in own_provs for nb in land_adj.get(ep, ())):
            e_dist[ep] = 1
            eq.append(ep)
    while eq:
        u = eq.popleft()
        if e_dist[u] >= 4:
            continue
        for nb in land_adj.get(u, ()):
            if nb in enemy_provs and nb not in e_dist:
                e_dist[nb] = e_dist[u] + 1
                eq.append(nb)
    vp_snipes = sorted(
        [
            {
                "province": ep,
                "name": loc_entries.get(f"VICTORY_POINTS_{ep}") or f"Prov {ep}",
                "vp": int(prov_vp.get(ep) or 0),
                "hops_from_border": e_dist.get(ep, 99),
            }
            for ep in enemy_provs
            if (prov_vp.get(ep) or 0) > 0 and ep in e_dist
        ],
        key=lambda r: (-r["vp"], r["hops_from_border"], r["province"]),
    )[:5]

    recommended = bool(
        len(own_provs) >= 12
        and own_states_cnt >= 3
        and len(lure_provs) >= 3
        and stretched_front >= max(3, cur_front + 2)
        and (
            (stretch_ratio >= 1.5 and divs_after <= 1.6)
            or (stretch_ratio >= 1.25 and divs_after <= 1.2)
            or divs_after <= 1.0
        )
    )

    return {
        "available": True,
        "recommended": recommended,
        "own_depth_provinces": len(own_provs),
        "own_states_count": own_states_cnt,
        "thinning_math": {
            "current_front_tiles": cur_front,
            "projected_stretched_tiles": stretched_front,
            "stretch_ratio": stretch_ratio,
            "enemy_divs_est": enemy_divs_est,
            "enemy_divs_per_tile_before": divs_before,
            "enemy_divs_per_tile_after": divs_after,
        },
        "lure_state_ids": lure_sids[:8],
        "lure_states": lure_state_rows,
        "fallback_line_provinces": ordered_fb[:20],
        "post_stretch_vp_snipe_targets": vp_snipes,
        "ready_workflow": (
            [
                f"1. Mark trap states via hoi4_plan(action='update', lure_states={lure_sids[:6]}) so territory_lost watch ignores intentional bait.",
                f"2. Draw concave interior defense via military.fallback_create(army_index, provinces={ordered_fb[:12]}) to let enemy overextend ({cur_front}->{stretched_front} tiles, {divs_before}->{divs_after} divs/tile).",
                "3. Once enemy front thins and empty border gaps appear (visible_enemy_divisions=0), blitz flank corridors & VPs via hoi4_macro('tactical_strike_or_exploit', target_provinces=[...]).",
            ]
            if recommended
            else [
                f"Direct pincers preferred over elastic retreat here (depth={len(own_provs)} provs, stretch={stretch_ratio}x, enemy density after={divs_after} divs/tile)."
            ]
        ),
    }


def calculate_encirclement_planner(state, *, params=None, game_root=None):
    """Plan optimal encirclement pincers, cut-off pocket sweeps, and anti-pocket warnings from live runtime memory."""
    del game_root  # Strictly pure live runtime memory; never scan game files on disk.
    st = _dict(state)
    p = _dict(params)
    syn = _dict(p.get("synthetic_override"))

    max_cut_size = max(1, min(3, _as_int(p.get("max_cut_size"), 2) or 2))
    max_front_depth = max(1, _as_int(p.get("max_front_depth"), 3) or 3)
    include_allies_front = bool(p.get("include_allies_front", True))
    max_opportunities = max(1, _as_int(p.get("max_opportunities"), 6) or 6)

    explicit_min_pocket = _as_int(p.get("min_pocket_size"), None)
    if explicit_min_pocket is not None:
        mval = max(1, explicit_min_pocket)
        min_pockets = {1: mval, 2: mval, 3: mval}
    else:
        min_pockets = dict(_DEFAULT_MIN_POCKETS)

    wl_by_tag = _extract_world_live_by_tag(st)
    sides = _resolve_countries_and_sides(st, p, syn, wl_by_tag)
    graph = _build_runtime_graph(st, sides, syn)
    if graph is None:
        return {
            "available": False,
            "reason": "RUNTIME_MAP_UNAVAILABLE",
            "data_source": "live_runtime_memory",
        }

    loc_entries = _dict(_dict(st.get("localization")).get("entries"))
    units_by_prov, battle_provs, total_own_divs = _extract_military_context(st)
    friendly_provs = graph["own_provs"] | (graph["ally_provs"] if include_allies_front else set())
    enemy_tags_sorted = sorted(sides["enemy_tags"])

    if not sides["enemy_tags"] and not sides["enemy_cids"]:
        return {
            "available": True,
            "data_source": "live_runtime_memory",
            "player_tag": sides["own_tag"],
            "target_tag": sides["target_tag"] or None,
            "enemy_tags": [],
            "at_war": sides["at_war"],
            "reason": "NO_ACTIVE_ENEMIES",
            "frontline_summary": {
                "own_provinces": len(graph["own_provs"]),
                "friendly_provinces": len(friendly_provs),
                "enemy_provinces": 0,
                "main_enemy_connected": 0,
                "enemy_front_provinces": 0,
                "own_front_provinces": 0,
                "impassable_lake_provinces": len(graph["impassable_provs"]),
                "active_battle_provinces": len(battle_provs),
                "own_divisions_count": total_own_divs,
            },
            "already_cut_off_pockets": [],
            "top_encirclement_opportunities": [],
            "own_encirclement_risks": [],
            "summary_headline": f"{sides['own_tag']}: no active war enemies or target_tag specified.",
        }

    enemy_anchors, own_anchors = _resolve_anchors(graph, sides, wl_by_tag, st, syn)

    main_enemy_connected, d_anc, cut_off_pockets = _solve_already_cut_off_pockets(
        graph, enemy_anchors, units_by_prov, battle_provs, loc_entries
    )

    front_dist, opportunities = _solve_encirclement_opportunities(
        graph,
        main_enemy_connected,
        d_anc,
        enemy_anchors,
        friendly_provs,
        units_by_prov,
        battle_provs,
        loc_entries,
        max_cut_size,
        max_front_depth,
        min_pockets,
        max_opportunities,
    )

    own_risks = _solve_own_encirclement_risks(graph, own_anchors, units_by_prov, loc_entries)
    elastic_lure = _evaluate_elastic_lure_opportunity(graph, sides, wl_by_tag, loc_entries)

    # Coordinate with capitulation_planner / enemy VP concentration:
    # When a single decisive enemy VP within 1-2 hops of our frontline can instantly capitulate the target,
    # downgrade harmless sealed land pockets to CONTAIN_ONLY_KNOCKOUT_VP_PRIORITY so main force rushes the knockout VP!
    knockout_vp_override = None
    rem_enemy_vp = sum(float(graph["prov_vp"].get(ep) or 0.0) for ep in graph["enemy_provs"])
    near_vps = sorted(
        [
            (float(graph["prov_vp"].get(ep) or 0.0), int(front_dist[ep]), ep)
            for ep in main_enemy_connected
            if ep in front_dist and front_dist[ep] <= 2 and float(graph["prov_vp"].get(ep) or 0.0) >= 10.0
        ],
        key=lambda x: (-x[0], x[1], x[2]),
    )
    if near_vps and rem_enemy_vp > 0.0:
        top_vp, top_hops, top_ep = near_vps[0]
        vp_share = top_vp / rem_enemy_vp
        cap_imminent = False
        cap_proj_pct = None
        try:
            import capitulation_calculator as _cc
            cap_res = _cc.calculate_capitulation_planner(
                st,
                params={"target_tag": sides["target_tag"]} if sides.get("target_tag") else {},
            )
            if isinstance(cap_res, dict) and cap_res.get("available"):
                lim = float(cap_res.get("effective_surrender_limit") or 0.80)
                cur_s = float(cap_res.get("current_surrender_progress") or 0.0)
                top_routes = cap_res.get("priority_targets") or cap_res.get("top_vp_targets") or []
                for tr in top_routes[:3]:
                    if isinstance(tr, dict) and tr.get("province") == top_ep:
                        proj = tr.get("cumulative_surrender_after") or tr.get("projected_surrender_after")
                        if isinstance(proj, (int, float)) and float(proj) >= lim:
                            cap_imminent = True
                            cap_proj_pct = round(float(proj) * 100.0, 1)
                            break
                if not cap_imminent and (cur_s + vp_share * (1.0 - cur_s)) >= lim:
                    cap_imminent = True
                    cap_proj_pct = round(min(1.0, cur_s + vp_share * (1.0 - cur_s)) * 100.0, 1)
        except Exception:
            pass
        if cap_imminent or (vp_share >= 0.45 and rem_enemy_vp <= 45.0):
            ko_name = _loc_prov_label(loc_entries, top_ep, graph["prov_state"].get(top_ep, 0))
            excess_pocket_divs = 0
            for pk in cut_off_pockets:
                if pk.get("has_port"):
                    continue
                if top_ep in (pk.get("pocket_provinces") or ()):
                    continue
                excess_here = max(0, int(pk.get("nearby_own_divisions") or 0) - int(pk.get("size") or 1))
                if excess_here > 0 or top_hops <= 1:
                    pk["status"] = "CONTAIN_ONLY_KNOCKOUT_VP_PRIORITY"
                    pk["advisory"] = (
                        f"Do NOT tie up main force reducing this sealed pocket! Leave 1 div/tile containment and "
                        f"military.redeploy {max(1, excess_here)} surplus idle division(s) straight to knockout VP "
                        f"{ko_name} ({top_ep}, {int(top_vp)} VP) for instant capitulation."
                    )
                excess_pocket_divs += excess_here
            knockout_vp_override = {
                "province": top_ep,
                "name": ko_name,
                "vp": int(top_vp),
                "hops_from_front": top_hops,
                "vp_share_of_remaining_enemy": round(vp_share, 2),
                **({"projected_surrender_pct": cap_proj_pct} if cap_proj_pct is not None else {}),
                "excess_pocket_divisions_to_redeploy": excess_pocket_divs,
                "hint": (
                    f"KNOCKOUT VP IN REACH: {ko_name} ({top_ep}, {int(top_vp)} VP, {top_hops} hop(s) from front) capitulates enemy! "
                    "Contain sealed pockets with minimal troops and rush/redeploy main force onto this VP."
                ),
            }

    enemy_front_cnt = sum(1 for fd in front_dist.values() if fd == 1)
    own_front_cnt = sum(
        1 for u in graph["own_provs"] if any(nb in graph["enemy_provs"] for nb in graph["land_adj"].get(u, ()))
    )

    actionable_pockets = sum(1 for p in cut_off_pockets if p.get("actionable"))
    pocket_txt = (
        f"{actionable_pockets} actionable/{len(cut_off_pockets)} existing pocket(s)"
        if cut_off_pockets and actionable_pockets != len(cut_off_pockets)
        else f"{len(cut_off_pockets)} existing pocket(s)"
    )
    if opportunities:
        top = opportunities[0]
        headline = (
            f"{sides['own_tag']} vs {','.join(enemy_tags_sorted) or 'ENEMY'}: "
            f"top pincer {top['pattern']} via {top['cut_provinces']} traps {top['pocket_size']} tile(s) "
            f"(score={top['efficiency_score']}, verdict={top['verdict']}); "
            f"{pocket_txt}, {len(own_risks)} own neck risk(s)."
        )
    else:
        headline = (
            f"{sides['own_tag']} vs {','.join(enemy_tags_sorted) or 'ENEMY'}: "
            f"{pocket_txt}, 0 pincer cuts <= {max_cut_size} tiles, "
            f"{len(own_risks)} own neck risk(s)."
        )

    return {
        "available": True,
        "data_source": "live_runtime_memory",
        "player_tag": sides["own_tag"],
        "target_tag": sides["target_tag"] or None,
        "enemy_tags": enemy_tags_sorted,
        "at_war": sides["at_war"],
        "params": {
            "max_cut_size": max_cut_size,
            "max_front_depth": max_front_depth,
            "include_allies_front": include_allies_front,
            "min_pocket_size": explicit_min_pocket if explicit_min_pocket is not None else min_pockets,
            "max_opportunities": max_opportunities,
        },
        "frontline_summary": {
            "own_provinces": len(graph["own_provs"]),
            "friendly_provinces": len(friendly_provs),
            "enemy_provinces": len(graph["enemy_provs"]),
            "main_enemy_connected": len(main_enemy_connected),
            "enemy_front_provinces": enemy_front_cnt,
            "own_front_provinces": own_front_cnt,
            "impassable_lake_provinces": len(graph["impassable_provs"]),
            "active_battle_provinces": len(battle_provs),
            "own_divisions_count": total_own_divs,
            "actionable_pocket_count": actionable_pockets,
        },
        "already_cut_off_pockets": cut_off_pockets,
        "top_encirclement_opportunities": opportunities,
        "own_encirclement_risks": own_risks,
        "elastic_lure_opportunity": elastic_lure,
        **({"knockout_vp_override": knockout_vp_override} if knockout_vp_override is not None else {}),
        "summary_headline": headline,
    }

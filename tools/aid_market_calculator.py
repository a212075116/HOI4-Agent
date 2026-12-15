"""Pure live-runtime Lend-Lease, Expeditionary Aid, and International Market ROI optimizer.

Zero disk scanning: consumes exclusively live runtime memory from `state`
(`events`, `world_live`, `map`, `inventory`, `production`, `construction`,
`military`, `politics`, `snapshot`) combined with `hoi4_defines` pure math baselines.
"""

from collections import deque
import math

try:
    import hoi4_defines
    import map_and_tree_intel as mti
except ImportError:  # pragma: no cover - package import fallback
    from . import hoi4_defines
    from . import map_and_tree_intel as mti


_DEFAULT_SCALE = 100000.0
_DEFAULT_INFANTRY_EQ_PER_DIV = 1000.0
_DEFAULT_MANPOWER_PER_DIV = 10000
_CONVOY_BOTTLENECK_THRESHOLD = 20
_HIGH_DONOR_SCORE_THRESHOLD = 50.0
_SELF_PRODUCE_FAST_DAYS = 90.0
_LOW_MIL_MINOR_THRESHOLD = 8

# Standard verified HOI4 base equipment IC costs.
BASE_IC_COST_BY_ARCHETYPE = {
    "infantry_equipment": 0.5,
    "support_equipment": 4.0,
    "artillery_equipment": 3.5,
    "anti_air_equipment": 4.0,
    "anti_tank_equipment": 4.0,
    "motorized_equipment": 2.5,
    "mechanized_equipment": 8.0,
    "armored_car_equipment": 4.0,
    "train_equipment": 70.0,
    "railway_gun_equipment": 800.0,
    "convoy": 70.0,
    "light_tank_chassis": 9.0,
    "medium_tank_chassis": 12.0,
    "heavy_tank_chassis": 20.0,
    "modern_tank_chassis": 26.0,
    "small_plane_airframe": 22.0,
    "fighter_equipment": 22.0,
    "cv_fighter_equipment": 24.0,
    "small_plane_cas_airframe": 22.0,
    "cas_equipment": 22.0,
    "small_plane_naval_bomber_airframe": 24.0,
    "nav_bomber_equipment": 24.0,
    "medium_plane_airframe": 36.0,
    "tac_bomber_equipment": 36.0,
    "heavy_fighter_equipment": 30.0,
    "large_plane_airframe": 60.0,
    "strat_bomber_equipment": 60.0,
}

_ARCHETYPE_COST_ALIASES = (
    ("infantry_equipment", 0.5),
    ("support_equipment", 4.0),
    ("artillery_equipment", 3.5),
    ("anti_air_equipment", 4.0),
    ("anti_tank_equipment", 4.0),
    ("motorized_equipment", 2.5),
    ("mechanized_equipment", 8.0),
    ("train_equipment", 70.0),
    ("convoy", 70.0),
    ("small_plane_airframe", 22.0),
    ("fighter_equipment", 22.0),
    ("small_plane_cas_airframe", 22.0),
    ("cas_equipment", 22.0),
    ("medium_plane_airframe", 36.0),
    ("large_plane_airframe", 60.0),
    ("light_tank", 9.0),
    ("medium_tank", 12.0),
    ("heavy_tank", 20.0),
)

_EQUIP_LINE_ALIASES = (
    ("gw_tank_equipment", "light_tank_chassis"),
    ("light_tank_equipment", "light_tank_chassis"),
    ("light_tank_chassis", "light_tank_chassis"),
    ("medium_tank_equipment", "medium_tank_chassis"),
    ("medium_tank_chassis", "medium_tank_chassis"),
    ("heavy_tank_equipment", "heavy_tank_chassis"),
    ("heavy_tank_chassis", "heavy_tank_chassis"),
    ("small_plane_cas_airframe", "small_plane_cas_airframe"),
    ("cas_equipment", "small_plane_cas_airframe"),
    ("small_plane_airframe", "small_plane_airframe"),
    ("fighter_equipment", "small_plane_airframe"),
    ("medium_plane_airframe", "medium_plane_airframe"),
    ("large_plane_airframe", "large_plane_airframe"),
    ("infantry_equipment", "infantry_equipment"),
    ("support_equipment", "support_equipment"),
    ("artillery_equipment", "artillery_equipment"),
    ("anti_air_equipment", "anti_air_equipment"),
    ("anti_tank_equipment", "anti_tank_equipment"),
    ("motorized_equipment", "motorized_equipment"),
    ("mechanized_equipment", "mechanized_equipment"),
    ("train_equipment", "train_equipment"),
    ("convoy", "convoy"),
)

_AID_POPUP_RULES = (
    ("lend_lease", ("lend_lease", "lend-lease", "lendlease", "clendleaseaction", "租借")),
    ("expeditionary_force", ("expeditionary", "csendexpeditionaryforceaction", "远征军")),
    ("volunteers", ("volunteer", "志愿军")),
    ("military_aid", ("military_aid", "military aid", "attache", "军援", "军事援助", "援助")),
)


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
    return int(round(fv)) if fv is not None else default


def _clean_text(val):
    if not isinstance(val, str):
        return ""
    return mti.strip_paradox_escapes(val).strip()


def _norm_tag(val):
    return _clean_text(val).upper() if isinstance(val, str) else ""


def _faction_key(fac):
    if isinstance(fac, dict):
        k = _clean_text(str(fac.get("key") or "")).lower()
        n = _clean_text(str(fac.get("name") or "")).lower()
        return k or n
    if isinstance(fac, str):
        return _clean_text(fac).lower()
    return ""


def _ideology_key(country_obj):
    if not isinstance(country_obj, dict):
        return ""
    for key in ("ideology_group", "ideology", "ruling_ideology"):
        val = country_obj.get(key)
        if isinstance(val, str) and val.strip():
            return _clean_text(val).lower()
    return ""


def _base_ic_cost(archetype, matching_lines=None):
    for ln in (matching_lines or ()):
        cost_raw = _as_float(ln.get("cost_raw"), None)
        if cost_raw is not None and cost_raw > 0.0:
            ic = cost_raw / _DEFAULT_SCALE
            if ic >= 0.1:
                return ic
        direct_cost = _as_float(ln.get("ic_cost") or ln.get("build_cost_ic"), None)
        if direct_cost is not None and direct_cost >= 0.1:
            return direct_cost
    low = str(archetype or "").strip().lower()
    for k, v in BASE_IC_COST_BY_ARCHETYPE.items():
        if k.lower() == low:
            return v
    for prefix, v in _ARCHETYPE_COST_ALIASES:
        if low.startswith(prefix):
            return v
    return 4.0


def _strip_tier_suffix(name):
    parts = str(name or "").rsplit("_", 1)
    if len(parts) == 2 and parts[1].isdigit():
        return parts[0]
    return str(name or "")


def _resolve_line_archetype(ln, known_archetypes):
    explicit = ln.get("archetype")
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip()
    eq = str(ln.get("equipment") or "").strip()
    if not eq:
        return "unknown"
    eq_low = eq.lower()
    best = None
    for arch in known_archetypes:
        a_low = arch.lower()
        if eq_low == a_low or eq_low.startswith(a_low + "_") or eq_low.startswith(a_low):
            if best is None or len(arch) > len(best):
                best = arch
    if best is not None:
        return best
    for prefix, canonical in _EQUIP_LINE_ALIASES:
        if eq_low.startswith(prefix):
            if prefix in ("fighter_equipment", "small_plane_airframe"):
                for cand in ("small_plane_airframe", "fighter_equipment"):
                    if cand in known_archetypes:
                        return cand
            if canonical in known_archetypes or not known_archetypes:
                return canonical
            return canonical
    return _strip_tier_suffix(eq) or eq


def _extract_player_and_world(state):
    snap = _dict(state.get("snapshot"))
    snap_state = _dict(snap.get("state"))
    map_obj = _dict(state.get("map"))
    dip = _dict(_dict(state.get("politics")).get("diplomacy"))
    mil = _dict(state.get("military"))
    wc = _dict(mil.get("war_context"))
    wl = _dict(state.get("world_live"))

    wl_by_tag = {}
    if wl.get("available") is not False and isinstance(wl.get("countries"), list):
        for c in wl["countries"]:
            if isinstance(c, dict):
                t = _norm_tag(c.get("tag"))
                if t:
                    wl_by_tag[t] = c

    cid_to_tag = {}
    tag_to_cid = {}
    raw_countries = map_obj.get("countries")
    if isinstance(raw_countries, dict):
        for k, v in raw_countries.items():
            cid = _as_int(k, 0)
            tag = _norm_tag(v)
            if cid and cid > 0 and tag:
                cid_to_tag[cid] = tag
                tag_to_cid[tag] = cid
    elif isinstance(raw_countries, list):
        for row in raw_countries:
            if isinstance(row, dict):
                cid = _as_int(row.get("id") or row.get("country_id"), 0)
                tag = _norm_tag(row.get("tag"))
                if cid and cid > 0 and tag:
                    cid_to_tag[cid] = tag
                    tag_to_cid[tag] = cid

    for tag, c in wl_by_tag.items():
        cid = _as_int(c.get("country_id") or c.get("id"), 0)
        if cid and cid > 0:
            cid_to_tag.setdefault(cid, tag)
            tag_to_cid.setdefault(tag, cid)

    for src in _list(dip.get("targets")) + _list(dip.get("war_opponents")) + _list(dip.get("allies_in_war")):
        if isinstance(src, dict):
            cid = _as_int(src.get("country_id") or src.get("id"), 0)
            tag = _norm_tag(src.get("tag"))
            if cid and cid > 0 and tag:
                cid_to_tag.setdefault(cid, tag)
                tag_to_cid.setdefault(tag, cid)

    own_cid = (
        _as_int(map_obj.get("own_country_id"), 0)
        or _as_int(_dict(snap_state.get("player_country")).get("id"), 0)
        or _as_int(_dict(_dict(state.get("research")).get("country")).get("id"), 0)
    )
    own_tag = (
        _norm_tag(_dict(snap_state.get("player_country")).get("tag"))
        or _norm_tag(map_obj.get("own_tag"))
        or _norm_tag(_dict(_dict(state.get("research")).get("country")).get("tag"))
        or (cid_to_tag.get(own_cid, "") if own_cid else "")
    )
    if (not own_cid) and own_tag:
        own_cid = tag_to_cid.get(own_tag, 0)
    if own_cid and own_tag:
        cid_to_tag.setdefault(own_cid, own_tag)
        tag_to_cid.setdefault(own_tag, own_cid)

    enemy_tags = set()

    def _add_enemy(val):
        t = _norm_tag(val)
        if t and t != own_tag:
            enemy_tags.add(t)

    own_live = _dict(wl_by_tag.get(own_tag))
    for wt in _list(own_live.get("war_enemy_tags")):
        _add_enemy(wt)
    for opp in _list(dip.get("war_opponents")) + _list(wc.get("opponents")) + _list(_dict(mil.get("war")).get("opponents")):
        _add_enemy(opp.get("tag") if isinstance(opp, dict) else opp)
    for row in _list(dip.get("targets")):
        if isinstance(row, dict) and row.get("at_war") is True:
            _add_enemy(row.get("tag"))
    for tag, c in wl_by_tag.items():
        we = {_norm_tag(x) for x in _list(c.get("war_enemy_tags")) if _norm_tag(x)}
        if own_tag and own_tag in we:
            _add_enemy(tag)

    at_war = bool(own_live.get("at_war") or wc.get("at_war") or enemy_tags)

    ally_tags = set()
    for a in _list(dip.get("allies_in_war")):
        t = _norm_tag(a.get("tag") if isinstance(a, dict) else a)
        if t and t != own_tag and t not in enemy_tags:
            ally_tags.add(t)
    for row in _list(dip.get("targets")):
        if isinstance(row, dict) and row.get("in_same_faction") is True and row.get("at_war") is not True:
            t = _norm_tag(row.get("tag"))
            if t and t != own_tag and t not in enemy_tags:
                ally_tags.add(t)

    own_faction = _faction_key(own_live.get("faction"))
    own_ideology = _ideology_key(own_live)
    if not own_ideology:
        own_ideology = _clean_text(str(_dict(state.get("politics")).get("ruling_party") or "")).lower()

    if own_faction:
        for tag, c in wl_by_tag.items():
            if tag != own_tag and tag not in enemy_tags and _faction_key(c.get("faction")) == own_faction:
                ally_tags.add(tag)

    return {
        "own_tag": own_tag,
        "own_cid": own_cid or 0,
        "own_live": own_live,
        "own_faction": own_faction,
        "own_ideology": own_ideology,
        "at_war": at_war,
        "enemy_tags": enemy_tags,
        "ally_tags": ally_tags,
        "wl_by_tag": wl_by_tag,
        "cid_to_tag": cid_to_tag,
        "tag_to_cid": tag_to_cid,
    }


def _classify_aid_popup(popup):
    kind = _clean_text(str(popup.get("kind") or ""))
    title = _clean_text(str(popup.get("title") or ""))
    desc = _clean_text(str(popup.get("description") or ""))
    source = _clean_text(str(popup.get("source") or ""))
    action = _clean_text(str(popup.get("action") or ""))
    blob = f"{kind} {title} {desc} {source} {action}".lower()
    for category, keywords in _AID_POPUP_RULES:
        if any(kw in blob for kw in keywords):
            return True, category
    return False, None


def _analyze_pending_incoming_aid(state, ctx):
    ev = _dict(state.get("events"))
    raw_popups = [p for p in _list(ev.get("popups")) if isinstance(p, dict)]
    seen_ids = set()
    aid_popups = []
    other_acceptable = []
    ready_actions = []
    cid_to_tag = ctx["cid_to_tag"]

    for idx, p in enumerate(raw_popups):
        pid = _as_int(p.get("id"), None)
        if pid is not None:
            if pid in seen_ids:
                continue
            seen_ids.add(pid)
        can_accept = p.get("can_accept") is True
        is_aid, category = _classify_aid_popup(p)
        sender_cid = _as_int(p.get("sender_country_id") or p.get("country_id"), 0) or 0
        sender_tag = _norm_tag(p.get("sender_tag") or p.get("country_tag") or cid_to_tag.get(sender_cid, ""))
        entry = {
            "id": pid if pid is not None else idx,
            "kind": _clean_text(str(p.get("kind") or "")),
            "title": _clean_text(str(p.get("title") or "")),
            "description": _clean_text(str(p.get("description") or ""))[:160],
            "source": _clean_text(str(p.get("source") or "")),
            "sender_tag": sender_tag,
            "sender_country_id": sender_cid,
            "can_accept": can_accept,
            "aid_category": category,
        }
        if can_accept and is_aid:
            aid_popups.append(entry)
            if pid is not None and pid > 0:
                reason = f"Accept incoming {category} popup #{pid}"
                if sender_tag:
                    reason += f" from {sender_tag}"
                ready_actions.append({
                    "operation": "events.accept_popup",
                    "parameter": pid,
                    "secondary": 0,
                    "popup_id": pid,
                    "aid_category": category,
                    "sender_tag": sender_tag,
                    "title": entry["title"] or entry["kind"],
                    "reason": reason,
                })
        elif can_accept:
            other_acceptable.append(entry)

    accept_avail = ev.get("accept_popup_available")
    return {
        "available": ev.get("available") is not False,
        "accept_popup_available": accept_avail if isinstance(accept_avail, bool) else None,
        "total_popups": len(raw_popups),
        "acceptable_aid_count": len(aid_popups),
        "popups": aid_popups,
        "other_acceptable_popups": other_acceptable,
    }, ready_actions


def _extract_convoy_stockpile(state):
    inv = _dict(state.get("inventory"))
    if inv.get("available") is False:
        return None
    if inv.get("convoys") is not None:
        cv = _as_float(inv.get("convoys"), None)
        if cv is not None:
            return max(0.0, cv)
    sh = _dict(inv.get("shortages"))
    scale = _as_float(sh.get("fixed_scale"), _DEFAULT_SCALE) or _DEFAULT_SCALE
    for row in _list(sh.get("entries")):
        if not isinstance(row, dict):
            continue
        arch = str(row.get("archetype") or "").strip().lower()
        if arch == "convoy":
            if row.get("stockpile_raw") is not None:
                return max(0.0, (_as_float(row.get("stockpile_raw"), 0.0) or 0.0) / scale)
            if row.get("stockpile") is not None:
                return max(0.0, _as_float(row.get("stockpile"), 0.0) or 0.0)
            if row.get("balance_raw") is not None:
                return max(0.0, (_as_float(row.get("balance_raw"), 0.0) or 0.0) / scale)
            if row.get("balance") is not None:
                return max(0.0, _as_float(row.get("balance"), 0.0) or 0.0)
    found_entry = False
    convoy_sum = 0.0
    for row in _list(inv.get("entries")):
        if not isinstance(row, dict):
            continue
        eq = str(row.get("equipment") or row.get("archetype") or "").strip().lower()
        if eq == "convoy" or eq.startswith("convoy_"):
            found_entry = True
            convoy_sum += max(0.0, _as_float(row.get("quantity"), 0.0) or 0.0)
    if found_entry:
        return convoy_sum
    if inv:
        return 0.0
    return None


def _build_map_logistics_info(state, ctx):
    map_obj = _dict(state.get("map"))
    raw_provs = [r for r in _list(map_obj.get("provinces")) if isinstance(r, dict)]
    if map_obj.get("available") is False or not raw_provs:
        return {
            "map_available": False,
            "provs_by_tag": {},
            "vp_by_tag": {},
            "land_adj": {},
            "prov_tag": {},
        }

    cid_to_tag = ctx["cid_to_tag"]
    provs_by_tag = {}
    vp_by_tag = {}
    prov_tag = {}
    valid_pids = set()

    for row in raw_provs:
        pid = _as_int(row.get("id") or row.get("province_id"), 0)
        if not pid or pid <= 0:
            continue
        if row.get("impassable") is True:
            continue
        terrain_raw = str(row.get("terrain") or "").lower()
        if "lake" in terrain_raw or "impassable" in terrain_raw:
            continue
        valid_pids.add(pid)
        raw_c = row.get("c") if row.get("c") is not None else (row.get("controller_tag") or row.get("controller"))
        tag = ""
        if isinstance(raw_c, str):
            tag = _norm_tag(raw_c)
        else:
            cid = _as_int(raw_c, 0)
            if cid and cid > 0:
                tag = cid_to_tag.get(cid, "")
        if tag:
            prov_tag[pid] = tag
            provs_by_tag.setdefault(tag, set()).add(pid)
            vp_by_tag[tag] = vp_by_tag.get(tag, 0.0) + max(0.0, _as_float(row.get("vp"), 0.0) or 0.0)

    land_adj = {pid: set() for pid in valid_pids}
    for row in raw_provs:
        pid = _as_int(row.get("id") or row.get("province_id"), 0)
        if pid not in valid_pids:
            continue
        for edge in _list(row.get("e") or row.get("edges")):
            if isinstance(edge, (list, tuple)) and edge:
                dst = _as_int(edge[0], 0)
                kind = _as_int(edge[1], 0) if len(edge) > 1 else 0
            elif isinstance(edge, int):
                dst = edge
                kind = 0
            else:
                continue
            if dst and dst != pid and dst in valid_pids and kind in (0, 1, 2):
                land_adj[pid].add(dst)
                land_adj[dst].add(pid)

    return {
        "map_available": True,
        "provs_by_tag": provs_by_tag,
        "vp_by_tag": vp_by_tag,
        "land_adj": land_adj,
        "prov_tag": prov_tag,
    }


def _check_overland_route(own_tag, donor_tag, donor_enemies, ctx, map_info):
    if not map_info["map_available"]:
        return False, "no_map_data"
    provs_by_tag = map_info["provs_by_tag"]
    own_provs = provs_by_tag.get(own_tag, set())
    donor_provs = provs_by_tag.get(donor_tag, set())
    if not own_provs or not donor_provs:
        return False, "missing_controlled_provinces"

    land_adj = map_info["land_adj"]
    prov_tag = map_info["prov_tag"]

    # 1. Direct land border check.
    for pid in own_provs:
        for nbr in land_adj.get(pid, ()):
            if nbr in donor_provs:
                return True, "direct_border"

    # 2. Overland corridor via friendly/allied or non-hostile land provinces.
    blocked_tags = set(ctx["enemy_tags"]) | set(donor_enemies)
    wl_by_tag = ctx["wl_by_tag"]
    own_fac = ctx["own_faction"]
    donor_fac = _faction_key(_dict(wl_by_tag.get(donor_tag)))

    def _is_friendly_transit(t):
        if t == own_tag or t == donor_tag:
            return True
        if not t or t in blocked_tags:
            return False
        if t in ctx["ally_tags"]:
            return True
        c_live = _dict(wl_by_tag.get(t))
        if not c_live:
            # Map-only transit buffer (e.g. minimal SIK corridor) not listed as hostile.
            return True
        c_we = {_norm_tag(x) for x in _list(c_live.get("war_enemy_tags")) if _norm_tag(x)}
        if own_tag in c_we or donor_tag in c_we:
            return False
        if (c_we & ctx["enemy_tags"]) or (c_we & donor_enemies):
            return True
        c_fac = _faction_key(c_live.get("faction"))
        if c_fac and (c_fac == own_fac or c_fac == donor_fac):
            return True
        overlord = _norm_tag(c_live.get("overlord_tag"))
        if overlord in (own_tag, donor_tag):
            return True
        # Non-enemy minor/neighbor land transit (e.g. SOV <-> CHI via SIK).
        if not c_live.get("at_war"):
            return True
        return _ideology_key(c_live) in (ctx["own_ideology"], _ideology_key(_dict(wl_by_tag.get(donor_tag))))

    visited = set(own_provs)
    queue = deque(own_provs)
    while queue:
        cur = queue.popleft()
        for nbr in land_adj.get(cur, ()):
            if nbr in donor_provs:
                return True, "friendly_land_corridor"
            if nbr in visited:
                continue
            t = prov_tag.get(nbr, "")
            if _is_friendly_transit(t):
                visited.add(nbr)
                queue.append(nbr)
    return False, "no_overland_path"


def _analyze_eligible_aid_donors(state, ctx, convoys):
    map_info = _build_map_logistics_info(state, ctx)
    wl_by_tag = ctx["wl_by_tag"]
    own_tag = ctx["own_tag"]
    own_enemies = ctx["enemy_tags"]
    own_faction = ctx["own_faction"]
    own_ideology = ctx["own_ideology"]
    dip_targets = {
        _norm_tag(r.get("tag")): r
        for r in _list(_dict(_dict(state.get("politics")).get("diplomacy")).get("targets"))
        if isinstance(r, dict) and _norm_tag(r.get("tag"))
    }

    convoy_bottleneck_global = (convoys is not None) and (convoys <= _CONVOY_BOTTLENECK_THRESHOLD)
    donors = []

    for tag, c in wl_by_tag.items():
        if not tag or tag == own_tag or tag in own_enemies:
            continue
        cand_enemies = {_norm_tag(x) for x in _list(c.get("war_enemy_tags")) if _norm_tag(x)}
        if own_tag and own_tag in cand_enemies:
            continue
        if _dict(dip_targets.get(tag)).get("at_war") is True:
            continue

        shared_enemies = sorted(own_enemies & cand_enemies)
        cand_faction = _faction_key(c.get("faction"))
        same_faction = bool(
            (own_faction and cand_faction and own_faction == cand_faction)
            or _dict(dip_targets.get(tag)).get("in_same_faction") is True
            or tag in ctx["ally_tags"]
        )
        cand_ideology = _ideology_key(c)
        same_ideology = bool(own_ideology and cand_ideology and own_ideology == cand_ideology)

        ctrl_provs = len(map_info["provs_by_tag"].get(tag, ()))
        total_vp = round(map_info["vp_by_tag"].get(tag, 0.0), 1)
        is_major = bool(c.get("is_major"))
        mil_cnt = _as_int(c.get("military_factories") or c.get("arms_factories"), 0) or 0
        civ_cnt = _as_int(c.get("civilian_factories") or c.get("industrial_complexes"), 0) or 0
        large_industrial_base = bool(
            is_major or ctrl_provs >= 15 or total_vp >= 50.0 or (mil_cnt + civ_cnt) >= 30
        )

        overland_ok, route_detail = _check_overland_route(own_tag, tag, cand_enemies, ctx, map_info)
        if overland_ok:
            route_type = "overland_zero_convoy"
            convoy_bottleneck = False
        else:
            route_type = "overseas_needs_convoys"
            convoy_bottleneck = convoy_bottleneck_global

        score = 0.0
        reasons = []
        if shared_enemies:
            score += 45.0 + min(15.0, 5.0 * (len(shared_enemies) - 1))
            reasons.append("shared_enemy")
        if same_faction:
            score += 35.0
            reasons.append("same_faction")
        if same_ideology:
            score += 15.0
            reasons.append("same_ideology")
        if overland_ok:
            score += 25.0
            reasons.append("overland_zero_convoy")
        if large_industrial_base:
            size_pts = 10.0 + min(10.0, ctrl_provs * 0.4 + total_vp * 0.08 + (mil_cnt + civ_cnt) * 0.1)
            score += size_pts
            reasons.append("large_industrial_base")
        if convoy_bottleneck:
            score -= 45.0

        if not reasons:
            # Skip unaligned minor countries with neither shared conflict, faction, ideology, nor size.
            if ctrl_provs == 0 and not is_major and not overland_ok:
                continue

        name = _clean_text(str(c.get("name") or "")) or tag
        donors.append({
            "tag": tag,
            "name": name,
            "score": round(score, 1),
            "reasons": reasons,
            "route_type": route_type,
            "route_detail": route_detail,
            "convoy_bottleneck": convoy_bottleneck,
            "valid_supply_route": not convoy_bottleneck,
            "shared_war_enemies": shared_enemies,
            "same_faction": same_faction,
            "same_ideology": same_ideology,
            "controlled_provinces": ctrl_provs,
            "total_vp": total_vp,
            "is_major": is_major,
        })

    donors.sort(
        key=lambda d: (
            -d["score"],
            int(d["convoy_bottleneck"]),
            -d["total_vp"],
            -d["controlled_provinces"],
            d["tag"],
        )
    )
    return {
        "map_available": map_info["map_available"],
        "convoy_stockpile": round(convoys, 1) if convoys is not None else None,
        "convoy_bottleneck_threshold": _CONVOY_BOTTLENECK_THRESHOLD,
        "candidate_count": len(donors),
        "top_donors": donors[:8],
    }


def _parse_shortages_and_deficits(state):
    inv = _dict(state.get("inventory"))
    sh = _dict(inv.get("shortages"))
    out = {}

    if sh and sh.get("available") is not False:
        scale = _as_float(sh.get("fixed_scale"), _DEFAULT_SCALE) or _DEFAULT_SCALE
        for row in _list(sh.get("entries")):
            if not isinstance(row, dict):
                continue
            arch = str(row.get("archetype") or "").strip()
            if not arch:
                continue
            stockpile = (
                (_as_float(row.get("stockpile_raw"), 0.0) or 0.0) / scale
                if row.get("stockpile_raw") is not None
                else (_as_float(row.get("stockpile"), 0.0) or 0.0)
            )
            need = (
                (_as_float(row.get("need_raw"), 0.0) or 0.0) / scale
                if row.get("need_raw") is not None
                else (_as_float(row.get("need"), 0.0) or 0.0)
            )
            if row.get("balance_raw") is not None:
                balance = (_as_float(row.get("balance_raw"), 0.0) or 0.0) / scale
            elif row.get("balance") is not None:
                balance = _as_float(row.get("balance"), 0.0) or 0.0
            else:
                balance = stockpile - need

            if row.get("deficit_raw") is not None:
                deficit = max(0.0, (_as_float(row.get("deficit_raw"), 0.0) or 0.0) / scale)
            elif row.get("deficit") is not None:
                deficit = max(0.0, _as_float(row.get("deficit"), 0.0) or 0.0)
            else:
                deficit = max(0.0, -balance)

            if row.get("daily_production_raw") is not None:
                daily_prod = max(0.0, (_as_float(row.get("daily_production_raw"), 0.0) or 0.0) / scale)
            else:
                daily_prod = max(0.0, _as_float(row.get("daily_production"), 0.0) or 0.0)

            if row.get("daily_balance_raw") is not None:
                daily_bal = (_as_float(row.get("daily_balance_raw"), 0.0) or 0.0) / scale
            elif row.get("daily_balance") is not None:
                daily_bal = _as_float(row.get("daily_balance"), 0.0) or 0.0
            else:
                daily_bal = daily_prod

            daily_cons = max(0.0, daily_prod - daily_bal)
            out[arch] = {
                "archetype": arch,
                "stockpile": stockpile,
                "need": need,
                "balance": balance,
                "deficit": deficit,
                "daily_production": daily_prod,
                "daily_balance": daily_bal,
                "daily_consumption": daily_cons,
            }

    for row in _list(inv.get("entries")):
        if not isinstance(row, dict):
            continue
        arch = str(row.get("archetype") or _strip_tier_suffix(row.get("equipment")) or "").strip()
        if not arch:
            continue
        qty = _as_float(row.get("quantity"), 0.0) or 0.0
        bal = _as_float(row.get("balance"), None)
        def_v = _as_float(row.get("deficit"), None)
        inferred_def = max(0.0, def_v if def_v is not None else (-bal if bal is not None and bal < 0 else (-qty if qty < 0 else 0.0)))
        if arch not in out and inferred_def > 0.0:
            out[arch] = {
                "archetype": arch,
                "stockpile": max(0.0, qty),
                "need": inferred_def,
                "balance": bal if bal is not None else -inferred_def,
                "deficit": inferred_def,
                "daily_production": 0.0,
                "daily_balance": 0.0,
                "daily_consumption": 0.0,
            }
    return out


def _extract_factory_counts(state):
    prd = _dict(state.get("production"))
    con = _dict(state.get("construction"))
    fa = _dict(con.get("factory_allocation"))
    fa_ok = fa.get("available") is True

    raw_lines = [ln for ln in _list(prd.get("lines")) if isinstance(ln, dict)]
    assigned_mil = sum(max(0, _as_int(ln.get("requested_factories") or ln.get("active_factories"), 0) or 0) for ln in raw_lines)
    free_mil = _as_int(prd.get("available_military_factories"), None)
    mil_total = _as_int(prd.get("military_factories"), None)
    if mil_total is None:
        mil_total = _as_int(con.get("military_factories"), None)
    if mil_total is None:
        mil_total = assigned_mil + (free_mil or 0)
    if free_mil is None:
        free_mil = max(0, mil_total - assigned_mil)

    civ_total = _as_int(con.get("civilian_factories"), None)
    if civ_total is None and fa_ok:
        civ_total = _as_int(fa.get("effective_total"), None)
    if civ_total is None:
        civ_total = 0

    available_civ = _as_int(con.get("available_civilian_factories"), None)
    if available_civ is None and fa_ok:
        c_alloc = _as_int(fa.get("construction"), 0) or 0
        u_alloc = _as_int(fa.get("unallocated"), 0) or 0
        available_civ = c_alloc + u_alloc
    if available_civ is None:
        available_civ = civ_total

    return {
        "mil_total": max(0, mil_total),
        "free_mil": max(0, free_mil),
        "assigned_mil": max(0, assigned_mil),
        "civ_total": max(0, civ_total),
        "available_civ": max(0, available_civ),
        "raw_lines": raw_lines,
    }


def _line_eff_ratio(ln):
    eff = _dict(ln.get("efficiency"))
    if eff and eff.get("available") is not False:
        scale = _as_float(eff.get("ratio_scale"), _DEFAULT_SCALE) or _DEFAULT_SCALE
        raw = _as_float(eff.get("ratio_raw"), None)
        if raw is not None:
            return max(0.05, min(1.5, raw / scale))
    act = _as_int(ln.get("active_factories"), 0) or 0
    return 0.50 if act > 0 else 0.10


def _line_res_factor(ln):
    ra = _dict(ln.get("resource_allocation"))
    if not ra or ra.get("available") is False:
        return 1.0
    scale = _as_float(ra.get("fixed_scale"), _DEFAULT_SCALE) or _DEFAULT_SCALE
    adj_raw = _as_float(ra.get("output_factor_adjustment_raw"), None)
    if adj_raw is not None:
        return max(0.05, min(1.5, 1.0 + (adj_raw / scale)))
    return 1.0


def _analyze_buy_vs_build(state, ctx, donors_info, params):
    bundle = hoi4_defines.get_hoi4_defines(None)
    defines = bundle["defines"]
    buildings = bundle["buildings"]
    civ_speed = float(defines.get("BASE_FACTORY_SPEED", 4.0))
    mil_speed = float(defines.get("BASE_FACTORY_SPEED_MIL", 3.5))
    start_eff = max(0.05, float(defines.get("BASE_FACTORY_START_EFFICIENCY_FACTOR", 10.0)) / 100.0)
    max_eff = max(start_eff, float(defines.get("BASE_FACTORY_MAX_EFFICIENCY_FACTOR", 50.0)) / 100.0)
    mil_build_ic = float(buildings.get("arms_factory", {}).get("base_cost", 7200))

    fac = _extract_factory_counts(state)
    civ_total = fac["civ_total"]
    available_civ = fac["available_civ"]
    mil_total = fac["mil_total"]
    free_mil = fac["free_mil"]

    raw_cap = params.get("market_civ_cap")
    if raw_cap is not None:
        market_civ_cap = max(1, _as_int(raw_cap, 1) or 1)
    else:
        market_civ_cap = max(1, available_civ or (civ_total // 3))

    markup = max(0.1, _as_float(params.get("market_price_markup"), 1.0) or 1.0)
    shortages = _parse_shortages_and_deficits(state)
    known_archs = sorted(shortages.keys(), key=len, reverse=True)

    lines_by_arch = {}
    for ln in fac["raw_lines"]:
        arch = _resolve_line_archetype(ln, known_archs)
        lines_by_arch.setdefault(arch, []).append(ln)

    target_param = params.get("target_equipment")
    if isinstance(target_param, str) and target_param.strip():
        target_archs = [target_param.strip()]
    elif isinstance(target_param, (list, tuple, set)):
        target_archs = [str(x).strip() for x in target_param if str(x).strip()]
    else:
        target_archs = [
            arch
            for arch, row in sorted(shortages.items(), key=lambda kv: (-kv[1]["deficit"], kv[0]))
            if row["deficit"] > 0.0
        ]

    has_high_score_donor = any(
        d["score"] >= _HIGH_DONOR_SCORE_THRESHOLD and d["valid_supply_route"]
        for d in donors_info["top_donors"]
    )
    has_any_civ = available_civ > 0 or civ_total > 0

    items = []
    for arch in target_archs:
        sh = shortages.get(arch) or {
            "archetype": arch,
            "deficit": 0.0,
            "daily_production": 0.0,
            "daily_balance": 0.0,
            "daily_consumption": 0.0,
        }
        deficit_units = max(0.0, sh["deficit"])
        matching_lines = lines_by_arch.get(arch, [])
        base_ic = _base_ic_cost(arch, matching_lines)
        deficit_ic = deficit_units * base_ic

        assigned_mils = sum(
            max(0, _as_int(ln.get("active_factories") or ln.get("requested_factories"), 0) or 0)
            for ln in matching_lines
        )

        # Estimate current daily output in units.
        if sh["daily_production"] > 0.0:
            daily_units = sh["daily_production"]
        elif assigned_mils > 0:
            daily_units = sum(
                max(0, _as_int(ln.get("active_factories") or ln.get("requested_factories"), 0) or 0)
                * (mil_speed / base_ic)
                * _line_eff_ratio(ln)
                * _line_res_factor(ln)
                for ln in matching_lines
            )
        else:
            daily_units = 0.0

        daily_net_units = sh["daily_balance"] if sh["daily_production"] > 0.0 else (daily_units - sh["daily_consumption"])

        if deficit_units <= 1e-6:
            self_build_days = 0.0
            self_mode = "no_deficit"
        elif assigned_mils > 0 and daily_net_units > 1e-6:
            self_build_days = round(deficit_units / daily_net_units, 1)
            self_mode = "existing_mil_lines"
        elif free_mil > 0:
            use_mils = min(hoi4_defines.max_mil_factories_per_line(state, defines=defines), free_mil)
            out100_units = use_mils * (mil_speed / base_ic)
            ramp_days = hoi4_defines.efficiency_days_to_output(
                deficit_units,
                start_eff=start_eff,
                cap_eff=max_eff,
                gain_factor=1.0,
                base_daily_output_at_100=out100_units,
                defines=defines,
                max_days=3650,
            )
            self_build_days = float(ramp_days) if ramp_days is not None else None
            self_mode = "assign_free_mil_ramp_from_10pct"
        else:
            # 0 free MILs and current MILs cannot clear deficit: build a 7,200-IC MIL then ramp from 10%.
            build_civ = max(1, available_civ or civ_total or 1)
            mil_build_days = mil_build_ic / (build_civ * civ_speed)
            out100_units = mil_speed / base_ic
            ramp_days = hoi4_defines.efficiency_days_to_output(
                deficit_units,
                start_eff=start_eff,
                cap_eff=max_eff,
                gain_factor=1.0,
                base_daily_output_at_100=out100_units,
                defines=defines,
                max_days=3650,
            )
            self_build_days = round(mil_build_days + ramp_days, 1) if ramp_days is not None else None
            self_mode = "build_7200ic_mil_then_10pct_ramp"

        market_ic_cost = round(deficit_ic * markup, 1)
        daily_civ_ic = round(market_civ_cap * civ_speed, 2)
        market_days = round(market_ic_cost / daily_civ_ic, 1) if daily_civ_ic > 0.0 else 0.0
        civ_days_cost = round(market_civ_cap * market_days, 1)

        # Economic market vs self-build comparison (independent of lend-lease).
        if deficit_units <= 1e-6:
            economic_verdict = "self_produce_cheaper"
        elif has_any_civ and (
            mil_total <= _LOW_MIL_MINOR_THRESHOLD
            or self_build_days is None
            or self_build_days > 2.0 * max(1.0, market_days)
        ):
            economic_verdict = "market_buy_strongly_favored"
        elif self_build_days is not None and self_build_days <= _SELF_PRODUCE_FAST_DAYS:
            economic_verdict = "self_produce_cheaper"
        elif has_any_civ and self_build_days > market_days:
            economic_verdict = "market_buy_strongly_favored"
        else:
            economic_verdict = "self_produce_cheaper"

        is_fast_major_self_build = (
            mil_total > _LOW_MIL_MINOR_THRESHOLD
            and self_build_days is not None
            and self_build_days <= _SELF_PRODUCE_FAST_DAYS
            and assigned_mils > 0
        )
        if ctx["at_war"] and has_high_score_donor and deficit_units > 0.0 and not is_fast_major_self_build:
            verdict = "lend_lease_preferred_zero_civ"
        else:
            verdict = economic_verdict

        items.append({
            "archetype": arch,
            "deficit_units": round(deficit_units, 1),
            "base_ic_cost": base_ic,
            "deficit_ic": round(deficit_ic, 1),
            "self_produce": {
                "assigned_mils": assigned_mils,
                "daily_output_units": round(daily_units, 2),
                "daily_net_units": round(daily_net_units, 2),
                "mode": self_mode,
                "estimated_days_to_fill": self_build_days,
            },
            "international_market": {
                "market_civ_cap": market_civ_cap,
                "market_price_markup": markup,
                "market_ic_cost": market_ic_cost,
                "daily_civ_ic_delivery": daily_civ_ic,
                "estimated_market_delivery_days": market_days,
                "civ_days_cost": civ_days_cost,
            },
            "verdict": verdict,
            "market_vs_build_verdict": economic_verdict,
        })

    if not items:
        overall_verdict = "lend_lease_preferred_zero_civ" if (ctx["at_war"] and has_high_score_donor) else "no_active_deficits"
    elif any(it["verdict"] == "lend_lease_preferred_zero_civ" for it in items):
        overall_verdict = "lend_lease_preferred_zero_civ"
    elif any(it["verdict"] == "market_buy_strongly_favored" for it in items):
        overall_verdict = "market_buy_strongly_favored"
    else:
        overall_verdict = "self_produce_cheaper"

    return {
        "industry_summary": {
            "mil_total": mil_total,
            "free_mil": free_mil,
            "civ_total": civ_total,
            "available_civ": available_civ,
            "market_civ_cap": market_civ_cap,
            "market_price_markup": markup,
            "base_civ_ic_per_factory": civ_speed,
            "base_mil_ic_per_factory": mil_speed,
            "new_mil_base_ic": mil_build_ic,
        },
        "has_valid_high_score_donor": has_high_score_donor,
        "overall_verdict": overall_verdict,
        "items": items,
    }, shortages


def _analyze_native_action_support(state):
    snap = _dict(state.get("snapshot"))
    caps = _dict(snap.get("capabilities"))
    act_caps = _dict(caps.get("actions"))
    dip = _dict(_dict(state.get("politics")).get("diplomacy"))
    dip_supported = {str(x).strip() for x in _list(dip.get("supported_actions")) if str(x).strip()}
    snap_allowed = {str(x).strip() for x in _list(act_caps.get("allowed")) if str(x).strip()}
    has_allowed = isinstance(act_caps.get("allowed"), list) or bool(dip_supported)
    allowed_ops = snap_allowed | dip_supported
    improve_allowed = ("diplomacy.improve_relations" in allowed_ops) if has_allowed else False
    lend_lease_allowed = ("diplomacy.request_lend_lease" in allowed_ops) if has_allowed else False
    market_access_allowed = ("diplomacy.request_market_access" in allowed_ops) if has_allowed else False
    market_purchase_allowed = ("market.purchase" in allowed_ops) if has_allowed else False
    market_observe_allowed = ("market.observe" in allowed_ops) if has_allowed else False

    return {
        "accept_incoming_aid_popup": True,
        "queue_training_deficit_signal": True,
        "outbound_request_lend_lease": lend_lease_allowed,
        "outbound_international_market": market_purchase_allowed,
        "outbound_market_access": market_access_allowed,
        "outbound_improve_relations": improve_allowed,
        "market_observe_available": market_observe_allowed,
        "allowed_actions_observed": sorted(allowed_ops),
        "details": {
            "accept_incoming_aid_popup": {
                "supported": True,
                "operation": "events.accept_popup",
                "in_live_allowed": ("events.accept_popup" in allowed_ops) if has_allowed else None,
            },
            "queue_training_deficit_signal": {
                "supported": True,
                "operation": "military.train",
                "in_live_allowed": ("military.train" in allowed_ops) if has_allowed else None,
            },
            "outbound_request_lend_lease": (
                {
                    "supported": True,
                    "operation": "diplomacy.request_lend_lease",
                    "in_live_allowed": True,
                }
                if lend_lease_allowed
                else {
                    "supported": False,
                    "operation": None,
                    "reason": (
                        "Not yet natively bound in HOI4-Agent-Bridge; rely on inbound AI lend-lease popups "
                        "via events.accept_popup or add native CLendLeaseAction binding."
                    ),
                }
            ),
            "outbound_international_market": (
                {
                    "supported": True,
                    "operation": "market.purchase",
                    "in_live_allowed": True,
                }
                if market_purchase_allowed
                else {
                    "supported": False,
                    "operation": None,
                    "reason": (
                        "Not yet natively bound in HOI4-Agent-Bridge; buy-vs-build analysis is advisory "
                        "until AAT market command binding is added."
                    ),
                }
            ),
            "outbound_market_access": {
                "supported": market_access_allowed,
                "operation": "diplomacy.request_market_access" if market_access_allowed else None,
                "in_live_allowed": market_access_allowed,
            },
            "outbound_improve_relations": {
                "supported": improve_allowed,
                "operation": "diplomacy.improve_relations",
                "in_live_allowed": improve_allowed,
            },
        },
    }


def _match_offer_archetype(offer):
    for raw in (offer.get("equipment_key"), offer.get("equipment_name")):
        low = _clean_text(str(raw or "")).lower()
        if not low:
            continue
        for prefix, arch in _EQUIP_LINE_ALIASES:
            if low == prefix or low.startswith(prefix):
                return arch
        stripped = _strip_tier_suffix(low)
        if stripped in BASE_IC_COST_BY_ARCHETYPE:
            return stripped
    return _strip_tier_suffix(_clean_text(str(offer.get("equipment_key") or "")).lower())


def _analyze_live_market_intel(state, shortages, buy_vs_build, native_support, params):
    mkt = _dict(state.get("market"))
    if mkt.get("available") is not True:
        return {"available": False, "reason": "MARKET_NOT_OBSERVED"}, []

    offers = [o for o in _list(mkt.get("offers")) if isinstance(o, dict)]
    ma_targets = [t for t in _list(mkt.get("market_access_targets")) if isinstance(t, dict)]
    ll_targets = [t for t in _list(mkt.get("lend_lease_targets")) if isinstance(t, dict)]
    ll_archs = [a for a in _list(mkt.get("lend_lease_archetypes")) if isinstance(a, dict)]

    needed_deficits = {}
    for arch, sh in (shortages or {}).items():
        d_val = _as_float(_dict(sh).get("deficit"), 0.0) or 0.0
        if d_val > 0.0:
            needed_deficits[arch] = d_val
    for req in _list(_dict(params).get("target_equipment")):
        rk = _strip_tier_suffix(_clean_text(str(req or "")).lower())
        if rk and rk not in needed_deficits:
            needed_deficits[rk] = 100.0

    civ_cap = max(1, min(15, _as_int(buy_vs_build.get("market_civ_cap"), 3) or 3))
    matched_offers = []
    sellers_with_needed_offers = set()
    for o in offers:
        arch = _match_offer_archetype(o)
        def_u = needed_deficits.get(arch, 0.0)
        is_needed = def_u > 0.0
        if is_needed and o.get("seller_country_id") is not None:
            sellers_with_needed_offers.add(o["seller_country_id"])
        matched_offers.append({
            "index": o.get("index"),
            "seller_country_id": o.get("seller_country_id"),
            "seller_tag": o.get("seller_tag"),
            "has_access": bool(o.get("has_access")),
            "equipment_key": o.get("equipment_key"),
            "equipment_name": _clean_text(str(o.get("equipment_name") or "")),
            "archetype": arch,
            "amount": _as_int(o.get("amount"), 0) or 0,
            "unit_ic": _as_float(o.get("unit_ic"), 0.0) or 0.0,
            "price_level": _as_int(o.get("price_level"), 1),
            "matches_deficit": is_needed,
            "deficit_units": round(def_u, 1),
        })

    matched_offers.sort(
        key=lambda r: (
            0 if r["has_access"] else 1,
            0 if r["matches_deficit"] else 1,
            r["price_level"] if r["price_level"] is not None else 1,
            r["unit_ic"],
            -(r["amount"]),
        )
    )

    ready = []
    if native_support.get("outbound_international_market") and mkt.get("purchase_supported") is True:
        purchase_pool = [r for r in matched_offers if r["has_access"] and r["amount"] > 0 and r["index"] is not None]
        needed_pool = [r for r in purchase_pool if r["matches_deficit"]]
        for o in (needed_pool or [])[:3]:
            amt = max(1, min(o["amount"], int(round(o["deficit_units"] or 100))))
            packed_sec = ((civ_cap & 0xFF) << 24) | (amt & 0xFFFFFF)
            ready.append({
                "operation": "market.purchase",
                "parameter": o["index"],
                "secondary": packed_sec,
                "civs": civ_cap,
                "amount": amt,
                "seller_tag": o["seller_tag"],
                "equipment_key": o["equipment_key"],
                "unit_ic": o["unit_ic"],
                "price_level": o["price_level"],
            })

    if native_support.get("outbound_market_access"):
        access_cands = [
            t for t in ma_targets
            if not t.get("has_access") and t.get("can_request") is True and t.get("will_accept") is True and t.get("country_id") is not None
        ]
        access_cands.sort(
            key=lambda t: (
                0 if t.get("country_id") in sellers_with_needed_offers else 1,
                -(_as_int(t.get("accept_score"), 0) or 0),
            )
        )
        for t in access_cands[:3]:
            ready.append({
                "operation": "diplomacy.request_market_access",
                "parameter": t["country_id"],
                "secondary": 0,
                "tag": t.get("tag"),
                "accept_score": t.get("accept_score"),
            })

    if native_support.get("outbound_request_lend_lease") and needed_deficits:
        ll_cands = [
            t for t in ll_targets
            if t.get("can_request") is True and t.get("will_accept") is True and t.get("country_id") is not None
        ]
        ll_cands.sort(key=lambda t: -(_as_int(t.get("accept_score"), 0) or 0))
        chosen_arch = None
        for arch_name in sorted(needed_deficits, key=lambda k: -needed_deficits[k]):
            chosen_arch = next((a for a in ll_archs if str(a.get("key") or "").lower() == arch_name.lower()), None)
            if chosen_arch is not None:
                break
        if chosen_arch is None and ll_archs:
            chosen_arch = next((a for a in ll_archs if a.get("key") == "infantry_equipment"), ll_archs[0])
        if ll_cands and chosen_arch is not None and chosen_arch.get("index") is not None:
            for t in ll_cands[:2]:
                ready.append({
                    "operation": "diplomacy.request_lend_lease",
                    "parameter": t["country_id"],
                    "secondary": chosen_arch["index"],
                    "tag": t.get("tag"),
                    "archetype": chosen_arch.get("key"),
                    "accept_score": t.get("accept_score"),
                })

    accessible_offers = [r for r in matched_offers if r["has_access"]]
    return {
        "available": True,
        "purchase_supported": bool(mkt.get("purchase_supported")),
        "active_buyer_contracts": _as_int(mkt.get("active_buyer_contracts"), 0) or 0,
        "pending_buyer_requests": _as_int(mkt.get("pending_buyer_requests"), 0) or 0,
        "offers_count": len(offers),
        "accessible_offers_count": len(accessible_offers),
        "matched_deficit_offers_count": sum(1 for r in matched_offers if r["matches_deficit"]),
        "market_access_targets_count": len(ma_targets),
        "willing_market_access_count": sum(1 for t in ma_targets if not t.get("has_access") and t.get("can_request") and t.get("will_accept")),
        "lend_lease_targets_count": len(ll_targets),
        "willing_lend_lease_count": sum(1 for t in ll_targets if t.get("can_request") and t.get("will_accept")),
        "top_offers": matched_offers[:10],
    }, ready


def _analyze_training_deficit_signal(state, ctx, donors_info, shortages, native_support, include_signal):
    if not include_signal:
        return {
            "enabled": False,
            "reason": "Disabled by params.include_training_deficit_signal=False.",
            "native_action_support": native_support,
        }

    mil = _dict(state.get("military"))
    trn = _dict(mil.get("training"))
    free_mp = _as_int(trn.get("free_manpower"), None)
    if free_mp is None:
        free_mp = _as_int(_dict(state.get("politics")).get("manpower"), None)
    if free_mp is None:
        free_mp = _as_int(ctx["own_live"].get("manpower"), 0) or 0
    free_mp = max(0, free_mp)
    queued_mp = max(0, _as_int(trn.get("queued_manpower"), 0) or 0)

    templates = [t for t in _list(trn.get("templates")) if isinstance(t, dict)]
    chosen_tmpl = None
    for t in templates:
        if t.get("native_queue_condition") is True or t.get("can_train") is True:
            chosen_tmpl = t
            break
    if chosen_tmpl is None and templates:
        chosen_tmpl = templates[0]

    tmpl_idx = _as_int(chosen_tmpl.get("index"), 0) if chosen_tmpl else 0
    tmpl_name = _clean_text(str(chosen_tmpl.get("name") or "")) if chosen_tmpl else "Infantry"
    mp_per_div = _as_int(
        chosen_tmpl.get("required_manpower") or chosen_tmpl.get("manpower"),
        _DEFAULT_MANPOWER_PER_DIV,
    ) if chosen_tmpl else _DEFAULT_MANPOWER_PER_DIV
    mp_per_div = max(1000, mp_per_div)

    reserve_mp = max(int(round(free_mp * 0.20)), 10000 if free_mp > 20000 else 0)
    usable_mp = max(0, free_mp - reserve_mp)
    max_safe_divs = usable_mp // mp_per_div

    inf_sh = shortages.get("infantry_equipment") or {}
    existing_inf_deficit = round(float(inf_sh.get("deficit") or 0.0), 1)
    high_donors = [
        d for d in donors_info["top_donors"]
        if d["score"] >= _HIGH_DONOR_SCORE_THRESHOLD and d["valid_supply_route"]
    ]

    if max_safe_divs <= 0:
        rec_divs = 0
    elif existing_inf_deficit >= 5000.0:
        # Already shows strong rifle deficit; small extra training queue amplifies AI lend-lease triggers safely.
        rec_divs = min(max_safe_divs, 4)
    elif ctx["at_war"] and high_donors:
        rec_divs = min(max_safe_divs, 8)
    else:
        rec_divs = min(max_safe_divs, 3)

    signal_eq_delta = round(rec_divs * _DEFAULT_INFANTRY_EQ_PER_DIV, 1)
    return {
        "enabled": True,
        "training_available": trn.get("available") is not False,
        "free_manpower": free_mp,
        "queued_manpower": queued_mp,
        "manpower_safety_reserve": reserve_mp,
        "usable_manpower_for_signaling": usable_mp,
        "selected_template": {
            "index": tmpl_idx,
            "name": tmpl_name or "Infantry",
            "manpower_per_division": mp_per_div,
            "can_train": bool(chosen_tmpl.get("native_queue_condition") or chosen_tmpl.get("can_train")) if chosen_tmpl else None,
        },
        "existing_infantry_deficit": existing_inf_deficit,
        "max_safe_queue_divisions": max_safe_divs,
        "recommended_queue_divisions": rec_divs,
        "estimated_additional_infantry_deficit": signal_eq_delta,
        "high_score_valid_donors": [d["tag"] for d in high_donors],
        "strategy_explanation": (
            "Queuing extra training divisions via `military.train` legally increases visible equipment demand "
            "without cheating, prompting friendly AI majors (with shared war enemies or faction) to send "
            "inbound Lend-Lease popups that can be accepted immediately via `events.accept_popup`."
        ),
        "native_action_support": native_support,
    }


def calculate_aid_and_market_optimizer(state, *, params=None, game_root=None):
    """Optimize Lend-Lease aid reception, donor ranking, and market buy-vs-build ROI.

    Pure live-runtime calculator (`data_source="live_runtime_memory"`); `game_root` is ignored
    and disk game files are never scanned.
    """
    del game_root  # Strictly live runtime memory only; never scan disk files.
    st = _dict(state)
    p = _dict(params)

    include_signal = bool(p.get("include_training_deficit_signal", True))
    ctx = _extract_player_and_world(st)
    convoys = _extract_convoy_stockpile(st)

    pending_aid, ready_actions = _analyze_pending_incoming_aid(st, ctx)
    eligible_donors = _analyze_eligible_aid_donors(st, ctx, convoys)
    buy_vs_build, shortages = _analyze_buy_vs_build(st, ctx, eligible_donors, p)
    native_support = _analyze_native_action_support(st)
    live_market_intel, market_ready_actions = _analyze_live_market_intel(
        st, shortages, buy_vs_build, native_support, p
    )
    ready_actions = list(ready_actions) + list(market_ready_actions)
    deficit_guide = _analyze_training_deficit_signal(
        st, ctx, eligible_donors, shortages, native_support, include_signal
    )

    top_donor = eligible_donors["top_donors"][0] if eligible_donors["top_donors"] else None
    headline_parts = [f"{ctx['own_tag'] or 'PLAYER'}: verdict={buy_vs_build['overall_verdict']}"]
    if pending_aid["acceptable_aid_count"] > 0:
        headline_parts.append(f"{pending_aid['acceptable_aid_count']} acceptable aid popup(s) ready")
    if top_donor:
        headline_parts.append(f"top_donor={top_donor['tag']}({top_donor['route_type']}, score={top_donor['score']})")
    headline = "; ".join(headline_parts) + "."

    milestones = []
    if ready_actions:
        milestones.append(
            f"Accept {len(ready_actions)} incoming aid popup(s) immediately via events.accept_popup."
        )
    if top_donor:
        milestones.append(
            f"Top aid partner: {top_donor['tag']} (score {top_donor['score']}, {top_donor['route_type']})."
        )
    milestones.append(f"Equipment sourcing strategy: {buy_vs_build['overall_verdict']}.")
    if deficit_guide.get("enabled") and deficit_guide.get("recommended_queue_divisions", 0) > 0:
        milestones.append(
            f"Legal deficit signal: queue {deficit_guide['recommended_queue_divisions']} division(s) via military.train."
        )

    return {
        "available": True,
        "data_source": "live_runtime_memory",
        "player_tag": ctx["own_tag"],
        "at_war": ctx["at_war"],
        "war_enemy_tags": sorted(ctx["enemy_tags"]),
        "pending_incoming_aid": pending_aid,
        "eligible_aid_donors": eligible_donors,
        "buy_vs_build_market_analysis": buy_vs_build,
        "live_market_intel": live_market_intel,
        "legal_deficit_signaling_guide": deficit_guide,
        "native_action_support": native_support,
        "ready_actions": ready_actions,
        "summary_headline": headline,
        "key_milestones": milestones,
    }

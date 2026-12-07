"""Pure live-runtime capitulation & fastest-knockout planner for HOI4-Agent-Bridge.

Zero disk scanning of game files: consumes exclusively live runtime memory from
`state["map"]` (`provinces`, `state_cores`, `terrains`, `countries`),
`state["world_live"]` (`capital_state_id`, `war_support_raw`, `ideas[].effects`,
`faction`, `overlord_tag`, `war_enemy_tags`), `state["politics"]`,
`state["events"]`, and `state["localization"]` (plus `synthetic_override` for
offline unit testing), combined with `hoi4_defines` pure math baselines.
"""

import heapq
import re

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

KOREA_STATE_IDS_1201 = (525, 527, 1028, 1029, 1030, 1031)
CHINESE_MAINLAND_TAGS = frozenset({"CHI", "PRC", "GXC", "YUN", "SHX", "XSM", "SIK", "XIC", "KHM", "GSM"})
ERITREA_SOMALILAND_STATE_IDS = (550, 559, 844)
_HISTORICAL_MAJORS = frozenset({"GER", "ENG", "FRA", "ITA", "SOV", "USA", "JAP"})

_DEFAULT_SCALE = 100000.0
_LIVE_PEACE_KW_RE = re.compile(
    r"(?:white_peace|sue_for_peace|armistice|surrender|war_escalation|defeat_italy|grand_council)",
    re.IGNORECASE,
)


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


def _resolve_player_and_target(state, params, syn):
    snap_state = _dict(_dict(state.get("snapshot")).get("state"))
    dip = _dict(_dict(state.get("politics")).get("diplomacy"))
    mil = _dict(state.get("military"))
    wc = _dict(mil.get("war_context"))
    sp = _dict(_dict(state.get("strategic_plan")).get("current_plan"))
    map_obj = _dict(state.get("map"))

    player_tag = (
        _norm_tag(syn.get("player_tag"))
        or _norm_tag(_dict(_dict(state.get("research")).get("country")).get("tag"))
        or _norm_tag(_dict(snap_state.get("player_country")).get("tag"))
        or _norm_tag(map_obj.get("own_tag"))
        or "GER"
    )

    target_tag = _norm_tag(params.get("target_tag")) or _norm_tag(syn.get("target_tag"))
    if not target_tag:
        for opp in _list(dip.get("war_opponents")):
            t = _norm_tag(opp.get("tag") if isinstance(opp, dict) else opp)
            if t:
                target_tag = t
                break
    if not target_tag:
        for row in _list(dip.get("targets")):
            if isinstance(row, dict) and row.get("at_war") is True:
                t = _norm_tag(row.get("tag"))
                if t:
                    target_tag = t
                    break
    if not target_tag:
        for opp in _list(wc.get("opponents")) or _list(_dict(mil.get("war")).get("opponents")):
            t = _norm_tag(opp.get("tag") if isinstance(opp, dict) else opp)
            if t:
                target_tag = t
                break
    if not target_tag:
        for wp in _list(sp.get("war_plan")):
            if isinstance(wp, dict):
                t = _norm_tag(wp.get("target_tag"))
                if t:
                    target_tag = t
                    break
    return player_tag, target_tag


def _extract_world_live_by_tag(state):
    wl = _dict(state.get("world_live"))
    if not isinstance(wl.get("countries"), list) or wl.get("available") is False:
        return {}
    out = {}
    for c in wl["countries"]:
        if isinstance(c, dict):
            t = _norm_tag(c.get("tag"))
            if t:
                out[t] = c
    return out


def _extract_war_support(records, syn_override=None):
    """Extract normalized war_support in [0.0, 1.0] plus provenance label."""
    if isinstance(syn_override, dict):
        if syn_override.get("war_support") is not None:
            ws = _as_float(syn_override.get("war_support"))
            if ws is not None:
                return max(0.0, min(1.0, ws)), "synthetic_override"
        if syn_override.get("war_support_pct") is not None:
            wsp = _as_float(syn_override.get("war_support_pct"))
            if wsp is not None:
                return max(0.0, min(1.0, wsp / 100.0)), "synthetic_override"

    for obj in records:
        if not isinstance(obj, dict):
            continue
        if obj.get("war_support_raw") is not None:
            raw = _as_float(obj.get("war_support_raw"))
            scale = _as_float(obj.get("fixed_scale") or obj.get("scale"), _DEFAULT_SCALE) or _DEFAULT_SCALE
            if raw is not None:
                return max(0.0, min(1.0, raw / scale)), "live_world_raw"
        if obj.get("war_support") is not None:
            ws = _as_float(obj.get("war_support"))
            if ws is not None:
                return max(0.0, min(1.0, ws / 100.0 if ws > 1.0 else ws)), "live"
        if obj.get("war_support_pct") is not None:
            wsp = _as_float(obj.get("war_support_pct"))
            if wsp is not None:
                return max(0.0, min(1.0, wsp / 100.0)), "live"
    return 0.50, "default_neutral_0.50"


def _extract_runtime_spirits(sources):
    """Extract live `surrender_limit` modifiers from runtime `world_live` ideas & synthetic overrides."""
    seen = set()
    matched = []

    def _record(key, delta):
        k = str(key or "unknown").strip()
        if not k or abs(delta) <= 1e-9 or k in seen:
            return
        seen.add(k)
        matched.append({"key": k, "surrender_limit": round(float(delta), 4)})

    for src in sources:
        if not isinstance(src, list):
            continue
        dict_items = [it for it in src if isinstance(it, dict)]
        if dict_items:
            _, runtime_rows = hoi4_defines.extract_runtime_surrender_limit_delta(dict_items)
            for row in runtime_rows:
                _record(row.get("idea"), row.get("delta") or 0.0)
            # Also support direct {"key": ..., "surrender_limit": ...} in synthetic_override
            for it in dict_items:
                explicit = _as_float(it.get("surrender_limit"))
                if explicit is not None and abs(explicit) > 1e-9:
                    _record(it.get("key") or it.get("name"), explicit)
    return matched


def _faction_key_and_name(fac):
    if isinstance(fac, dict):
        key = mti.strip_paradox_escapes(str(fac.get("key") or "")).strip().lower()
        name = mti.strip_paradox_escapes(str(fac.get("name") or "")).strip().lower()
        return key, name
    if isinstance(fac, str):
        s = mti.strip_paradox_escapes(fac).strip().lower()
        return s, s
    return "", ""


def _is_major_flag(tag, live_rec, dip_rec, syn_flag=None):
    if isinstance(syn_flag, bool):
        return syn_flag
    for obj in (live_rec, dip_rec):
        if isinstance(obj, dict):
            if isinstance(obj.get("is_major"), bool):
                return obj["is_major"]
            if isinstance(obj.get("major"), bool):
                return obj["major"]
            if obj.get("tier") == "major":
                return True
    return tag in _HISTORICAL_MAJORS


def _analyze_faction_and_allies(state, player_tag, target_tag, wl_by_tag, syn):
    """Detect target major status, enemy co-belligerent majors, and player war allies strictly from live state."""
    dip = _dict(_dict(state.get("politics")).get("diplomacy"))
    mil_wc = _dict(_dict(state.get("military")).get("war_context"))
    sp = _dict(_dict(state.get("strategic_plan")).get("current_plan"))
    dip_targets = {
        _norm_tag(t.get("tag")): t
        for t in _list(dip.get("targets"))
        if isinstance(t, dict) and _norm_tag(t.get("tag"))
    }
    target_live = _dict(wl_by_tag.get(target_tag))
    target_dip = _dict(dip_targets.get(target_tag))

    syn_major = syn.get("target_is_major")
    if syn_major is None:
        syn_major = syn.get("is_major")
    target_is_major = _is_major_flag(target_tag, target_live, target_dip, syn_major)

    enemy_tags = {target_tag}
    for opp in _list(dip.get("war_opponents")):
        t = _norm_tag(opp.get("tag") if isinstance(opp, dict) else opp)
        if t:
            enemy_tags.add(t)
    for t, row in dip_targets.items():
        if row.get("at_war") is True:
            enemy_tags.add(t)
    for opp in _list(mil_wc.get("opponents")):
        t = _norm_tag(opp.get("tag") if isinstance(opp, dict) else opp)
        if t:
            enemy_tags.add(t)

    for src in (target_live, target_dip):
        for ally_key in ("allies_in_war", "war_allies"):
            for item in _list(src.get(ally_key)):
                t = _norm_tag(item.get("tag") if isinstance(item, dict) else item)
                if t and t != player_tag:
                    enemy_tags.add(t)
        ov = _norm_tag(src.get("overlord_tag"))
        if ov and ov != player_tag:
            enemy_tags.add(ov)

    # Include countries listed in target's war_enemy_tags only if player is not on target's side;
    # if player is at war with target, anyone fighting player is an enemy co-belligerent.
    for tag, c in wl_by_tag.items():
        if tag in (player_tag, target_tag):
            continue
        we_tags = {_norm_tag(x) for x in _list(c.get("war_enemy_tags")) if _norm_tag(x)}
        if player_tag in we_tags and target_tag not in we_tags:
            enemy_tags.add(tag)

    t_fac = syn.get("faction") if syn.get("faction") is not None else (target_live.get("faction") or target_dip.get("faction"))
    t_fkey, t_fname = _faction_key_and_name(t_fac)
    if isinstance(t_fac, dict):
        for m in _list(t_fac.get("members")):
            mt = _norm_tag(m.get("tag") if isinstance(m, dict) else m)
            if mt and mt != player_tag:
                enemy_tags.add(mt)
    if t_fkey or t_fname:
        for tag, c in wl_by_tag.items():
            if tag in (player_tag, target_tag):
                continue
            ck, cn = _faction_key_and_name(c.get("faction"))
            if (t_fkey and ck == t_fkey) or (t_fname and cn == t_fname):
                if c.get("at_war") is not False:
                    enemy_tags.add(tag)

    for wp in _list(sp.get("war_plan")):
        if isinstance(wp, dict) and _norm_tag(wp.get("target_tag")) == target_tag:
            for ee in _list(wp.get("expected_enemies")):
                t = _norm_tag(ee)
                if t and t != player_tag:
                    enemy_tags.add(t)

    explicit_other_majors = []
    for item in _list(syn.get("other_enemy_majors")):
        t = _norm_tag(item.get("tag") if isinstance(item, dict) else item)
        if t and t != target_tag and t not in explicit_other_majors:
            explicit_other_majors.append(t)
            enemy_tags.add(t)
    for item in _list(syn.get("enemy_allies")) + _list(syn.get("war_allies")):
        if isinstance(item, dict):
            t = _norm_tag(item.get("tag"))
            if t and t != target_tag:
                enemy_tags.add(t)
                if item.get("is_major") is True and t not in explicit_other_majors:
                    explicit_other_majors.append(t)
        else:
            t = _norm_tag(item)
            if t and t != target_tag:
                enemy_tags.add(t)

    other_enemy_majors = list(explicit_other_majors)
    for et in sorted(enemy_tags - {target_tag, player_tag}):
        if et in other_enemy_majors:
            continue
        if _is_major_flag(et, _dict(wl_by_tag.get(et)), _dict(dip_targets.get(et))):
            other_enemy_majors.append(et)

    faction_war_warning = None
    if other_enemy_majors:
        majors_str = ", ".join(other_enemy_majors)
        if not target_is_major:
            faction_war_warning = (
                f"Capitulating minor {target_tag} alone will NOT end the war: "
                f"enemy major(s) [{majors_str}] remain active in the war/faction."
            )
        else:
            faction_war_warning = (
                f"Capitulating {target_tag} alone will NOT end the overall war: "
                f"other enemy major(s) [{majors_str}] remain active."
            )

    player_allies = set()
    for a in _list(dip.get("allies_in_war")):
        t = _norm_tag(a.get("tag") if isinstance(a, dict) else a)
        if t and t != player_tag and t not in enemy_tags:
            player_allies.add(t)
    for t, row in dip_targets.items():
        if row.get("in_same_faction") is True and t not in enemy_tags and t != player_tag:
            player_allies.add(t)
    for a in _list(syn.get("allies_in_war")):
        t = _norm_tag(a.get("tag") if isinstance(a, dict) else a)
        if t and t != player_tag and t not in enemy_tags:
            player_allies.add(t)

    fac_label = (
        mti.strip_paradox_escapes(t_fac.get("name") or t_fac.get("key"))
        if isinstance(t_fac, dict)
        else (mti.strip_paradox_escapes(t_fac) if isinstance(t_fac, str) and t_fac else None)
    )
    return {
        "target_is_major": target_is_major,
        "target_faction": fac_label,
        "other_enemy_majors": other_enemy_majors,
        "enemy_tags": sorted(enemy_tags),
        "player_allies": sorted(player_allies),
        "faction_war_warning": faction_war_warning,
    }


def _build_cid_tag_maps(state, wl_by_tag):
    rt_parsed = mti._parse_runtime_map(state)
    cid_to_tag = dict(rt_parsed["cid_to_tag"]) if rt_parsed else {}
    tag_to_cid = dict(rt_parsed["tag_to_cid"]) if rt_parsed else {}

    dip = _dict(_dict(state.get("politics")).get("diplomacy"))
    for src in _list(dip.get("targets")) + _list(dip.get("war_opponents")) + _list(dip.get("allies_in_war")):
        if isinstance(src, dict) and src.get("country_id") is not None and src.get("tag"):
            cid = _as_int(src.get("country_id"), 0)
            tag = _norm_tag(src.get("tag"))
            if cid and tag:
                cid_to_tag.setdefault(cid, tag)
                tag_to_cid.setdefault(tag, cid)

    for tag, c in wl_by_tag.items():
        cid = _as_int(c.get("country_id"), 0)
        if cid and tag:
            cid_to_tag.setdefault(cid, tag)
            tag_to_cid.setdefault(tag, cid)

    return rt_parsed, cid_to_tag, tag_to_cid


def _resolve_runtime_terrain_name(row, terrains_list):
    t_idx = row.get("t")
    if isinstance(t_idx, int) and not isinstance(t_idx, bool) and 0 <= t_idx < len(terrains_list):
        return hoi4_defines.normalize_runtime_terrain(terrains_list[t_idx])
    raw = row.get("terrain")
    if isinstance(raw, str) and raw.strip():
        return hoi4_defines.normalize_runtime_terrain(raw)
    return "plains"


def _loc_state_name(loc_entries, sid):
    raw = loc_entries.get(f"STATE_{sid}")
    if isinstance(raw, str) and raw.strip():
        return mti.strip_paradox_escapes(raw)
    return f"State {sid}"


def _loc_city_name(loc_entries, pid, vp_val, explicit_name=""):
    if isinstance(explicit_name, str) and explicit_name.strip():
        return mti.strip_paradox_escapes(explicit_name)
    raw = loc_entries.get(f"VICTORY_POINTS_{pid}")
    if isinstance(raw, str) and raw.strip():
        return mti.strip_paradox_escapes(raw)
    return f"VP {pid}" if vp_val > 0 else ""


def _resolve_map_data(state, player_tag, target_tag, wl_by_tag, syn):
    """Build province graph, cores, VPs, and state ownership strictly from live `state['map']` or `synthetic_override`."""
    rt_parsed, cid_to_tag, tag_to_cid = _build_cid_tag_maps(state, wl_by_tag)
    loc_entries = _dict(_dict(state.get("localization")).get("entries"))
    target_live = _dict(wl_by_tag.get(target_tag))
    capital_state_id = _as_int(syn.get("capital_state_id") if syn.get("capital_state_id") is not None else target_live.get("capital_state_id"), 0)

    if isinstance(syn.get("states"), (dict, list)) or isinstance(syn.get("provinces"), (dict, list)) or isinstance(syn.get("core_provinces"), list):
        rt_provs = rt_parsed["provinces"] if rt_parsed else {}
        return _build_synthetic_map_data(
            syn, player_tag, target_tag, rt_provs, cid_to_tag, loc_entries, capital_state_id
        )

    if rt_parsed is None or not rt_parsed["provinces"]:
        return None

    map_obj = _dict(state.get("map"))
    rt_provs = rt_parsed["provinces"]
    terrains_list = [str(x) for x in _list(map_obj.get("terrains"))]
    raw_state_cores = _dict(map_obj.get("state_cores"))

    own_cid = rt_parsed["own_cid"] or tag_to_cid.get(player_tag, 0)
    target_cid = tag_to_cid.get(target_tag, 0)

    # Parse live state_cores: {sid_int: [cid_int, ...]}
    state_cores_cids = {}
    for k, cids in raw_state_cores.items():
        sid = _as_int(k, 0)
        if sid and isinstance(cids, list):
            state_cores_cids[sid] = [_as_int(x, 0) for x in cids if _as_int(x, 0)]

    adj = {}
    ctrl_tag_by_pid = {}
    prov_terrain = {}
    prov_state = {}
    state_info = {}
    core_provs = {}

    for pid, rp in rt_provs.items():
        sid = _as_int(rp.get("s"), 0)
        c_id = _as_int(rp.get("c"), 0)
        o_id = _as_int(rp.get("o"), 0)
        ctag = cid_to_tag.get(c_id, "")
        if not ctag and c_id == own_cid and player_tag:
            ctag = player_tag
        otag = cid_to_tag.get(o_id, "")
        if not otag and o_id == own_cid and player_tag:
            otag = player_tag

        ctrl_tag_by_pid[pid] = ctag
        terrain = _resolve_runtime_terrain_name(rp, terrains_list)
        prov_terrain[pid] = terrain
        prov_state[pid] = sid

        nbrs = adj.setdefault(pid, [])
        for edge in _list(rp.get("e")):
            if isinstance(edge, (list, tuple)) and edge:
                dst = _as_int(edge[0], 0)
                kind = _as_int(edge[1], 0) if len(edge) > 1 else 0
                if dst > 0 and dst in rt_provs:
                    nbrs.append((dst, kind))

        if sid:
            st_rec = state_info.setdefault(
                sid,
                {
                    "state_id": sid,
                    "state_name": _loc_state_name(loc_entries, sid),
                    "owner": otag,
                    "core_cids": state_cores_cids.get(sid, []),
                    "cores": [cid_to_tag[c] for c in state_cores_cids.get(sid, []) if c in cid_to_tag],
                    "controllers": set(),
                },
            )
            if ctag:
                st_rec["controllers"].add(ctag)
            if not st_rec["owner"] and otag:
                st_rec["owner"] = otag

        # Core membership strictly from live `state_cores`, fallback to `o == target_cid` (or `c == target_cid` if `o == 0`)
        if state_cores_cids and sid in state_cores_cids:
            is_target_core = (target_cid > 0 and target_cid in state_cores_cids[sid])
        elif target_cid > 0:
            is_target_core = (o_id == target_cid) if o_id > 0 else (c_id == target_cid)
        else:
            is_target_core = (ctag == target_tag)

        if is_target_core:
            vp_val = float(_as_float(rp.get("vp"), 0.0) or 0.0)
            core_provs[pid] = {
                "province_id": pid,
                "state_id": sid,
                "state_name": _loc_state_name(loc_entries, sid) if sid else "Core",
                "vp": vp_val,
                "city_name": _loc_city_name(loc_entries, pid, vp_val, rp.get("city_name") or ""),
                "terrain": terrain,
                "is_port": bool(rp.get("port") or rp.get("is_port")),
                "is_coastal": bool(rp.get("coast")),
                "is_capital": bool(rp.get("capital")),
                "controlled_by_target": (c_id == target_cid) if target_cid > 0 else (ctag == target_tag),
                "controller_tag": ctag,
            }

    _mark_capital_from_live(core_provs, capital_state_id)
    return {
        "has_graph": any(bool(v) for v in adj.values()),
        "adj": adj,
        "ctrl_tag_by_pid": ctrl_tag_by_pid,
        "prov_terrain": prov_terrain,
        "prov_state": prov_state,
        "core_provs": core_provs,
        "state_info": state_info,
        "cid_to_tag": cid_to_tag,
        "tag_to_cid": tag_to_cid,
    }


def _parse_edge_kind(raw_kind):
    if isinstance(raw_kind, str):
        low = raw_kind.strip().lower()
        return {"land": 0, "river": 1, "large_river": 2, "sea": 3, "strait": 3, "impassable": 4}.get(low, 0)
    return _as_int(raw_kind, 0)


def _build_synthetic_map_data(syn, player_tag, target_tag, rt_provs, cid_to_tag, loc_entries, capital_state_id):
    """Build map/core/state structures from `synthetic_override` for offline unit tests."""
    syn_states_raw = syn.get("states")
    syn_states = {}
    if isinstance(syn_states_raw, dict):
        for k, v in syn_states_raw.items():
            if isinstance(v, dict):
                sid = _as_int(v.get("id", k), 0)
                if sid:
                    syn_states[sid] = v
    elif isinstance(syn_states_raw, list):
        for v in syn_states_raw:
            if isinstance(v, dict) and v.get("id") is not None:
                syn_states[int(v["id"])] = v

    syn_provs_raw = syn.get("provinces")
    syn_provs = {}
    if isinstance(syn_provs_raw, dict):
        for k, v in syn_provs_raw.items():
            if isinstance(v, dict):
                pid = _as_int(v.get("id", k), 0)
                if pid:
                    syn_provs[pid] = v
    elif isinstance(syn_provs_raw, list):
        for v in syn_provs_raw:
            if isinstance(v, dict) and (v.get("id") is not None or v.get("province_id") is not None):
                pid = _as_int(v.get("id", v.get("province_id")), 0)
                if pid:
                    syn_provs[pid] = v

    for v in _list(syn.get("core_provinces")):
        if isinstance(v, dict):
            pid = _as_int(v.get("province_id", v.get("id")), 0)
            if pid and pid not in syn_provs:
                syn_provs[pid] = {**v, "cores": v.get("cores") or [target_tag]}

    for pp in _list(syn.get("player_provinces")):
        if isinstance(pp, int) and pp > 0 and pp not in syn_provs:
            syn_provs[pp] = {"id": pp, "c": player_tag}
        elif isinstance(pp, dict):
            pid = _as_int(pp.get("province_id", pp.get("id")), 0)
            if pid and pid not in syn_provs:
                syn_provs[pid] = {**pp, "c": pp.get("c") or pp.get("controller_tag") or player_tag}

    syn_vps = _dict(syn.get("vps"))
    cap_pid = _as_int(syn.get("capital_province"), 0)
    terrains_list = [str(x) for x in _list(syn.get("terrains"))]

    prov_to_state = {}
    for sid, st in syn_states.items():
        for pid in _list(st.get("provinces")):
            prov_to_state[int(pid)] = sid

    adj = {}
    ctrl_tag_by_pid = {}
    prov_terrain = {}
    prov_state = {}

    def _resolve_ctrl(raw_c, fallback_tag=""):
        if isinstance(raw_c, str):
            return _norm_tag(raw_c)
        if isinstance(raw_c, int):
            return cid_to_tag.get(raw_c, fallback_tag)
        return fallback_tag

    for pid, sp in syn_provs.items():
        sid = _as_int(sp.get("state_id") or sp.get("s"), 0) or prov_to_state.get(pid, 0)
        st_rec = syn_states.get(sid) or {}
        raw_ctrl = (
            sp.get("controller_tag")
            if sp.get("controller_tag") is not None
            else (sp.get("controller") if sp.get("controller") is not None else sp.get("c"))
        )
        ctag = _resolve_ctrl(raw_ctrl, _norm_tag(st_rec.get("controller") or st_rec.get("owner")))
        ctrl_tag_by_pid[pid] = ctag
        if isinstance(sp.get("t"), int) and 0 <= sp["t"] < len(terrains_list):
            t_raw = terrains_list[sp["t"]]
        else:
            t_raw = sp.get("terrain") or st_rec.get("terrain") or "plains"
        prov_terrain[pid] = hoi4_defines.normalize_runtime_terrain(str(t_raw))
        prov_state[pid] = sid
        nbrs = adj.setdefault(pid, [])
        for edge in _list(sp.get("e") or sp.get("edges")):
            if isinstance(edge, (list, tuple)) and edge:
                dst = _as_int(edge[0], 0)
                kind = _parse_edge_kind(edge[1]) if len(edge) > 1 else 0
                if dst > 0:
                    nbrs.append((dst, kind))
            elif isinstance(edge, int) and edge > 0:
                nbrs.append((edge, 0))

    for edge in _list(syn.get("edges")):
        if isinstance(edge, (list, tuple)) and len(edge) >= 2:
            u, v = _as_int(edge[0], 0), _as_int(edge[1], 0)
            kind = _parse_edge_kind(edge[2]) if len(edge) >= 3 else 0
            if u > 0 and v > 0:
                adj.setdefault(u, [])
                adj.setdefault(v, [])
                if all(x[0] != v for x in adj[u]):
                    adj[u].append((v, kind))
                if all(x[0] != u for x in adj[v]):
                    adj[v].append((u, kind))

    for u, nbrs in list(adj.items()):
        for v, kind in nbrs:
            adj.setdefault(v, [])
            if all(x[0] != u for x in adj[v]):
                adj[v].append((u, kind))

    core_provs = {}
    state_info = {}
    for sid, st in syn_states.items():
        sname = str(st.get("name") or loc_entries.get(f"STATE_{sid}") or f"State {sid}")
        cores = [_norm_tag(c) for c in _list(st.get("cores"))]
        st_owner = _norm_tag(st.get("owner"))
        st_ctrl = _norm_tag(st.get("controller")) or st_owner
        if not cores and st_owner:
            cores = [st_owner]
        st_vps = _dict(st.get("victory_points") or st.get("vps"))
        p_ids = [int(p) for p in _list(st.get("provinces"))]
        controllers_in_state = set()
        for pid in p_ids:
            sp = syn_provs.get(pid) or {}
            ctag = ctrl_tag_by_pid.get(pid) or _resolve_ctrl(
                sp.get("controller") if sp.get("controller") is not None else sp.get("c"), st_ctrl
            )
            ctrl_tag_by_pid[pid] = ctag
            controllers_in_state.add(ctag)
            if pid not in prov_terrain:
                prov_terrain[pid] = hoi4_defines.normalize_runtime_terrain(str(sp.get("terrain") or st.get("terrain") or "plains"))
            prov_state[pid] = sid

            if target_tag in cores:
                vp_raw = sp.get("vp")
                if vp_raw is None:
                    vp_raw = st_vps.get(pid, st_vps.get(str(pid), syn_vps.get(pid, syn_vps.get(str(pid), 0))))
                if isinstance(vp_raw, dict):
                    city = str(vp_raw.get("city") or "")
                    vp_val = float(_as_float(vp_raw.get("vp"), 0.0) or 0.0)
                else:
                    city = str(sp.get("city_name") or sp.get("city") or "")
                    vp_val = float(_as_float(vp_raw, 0.0) or 0.0)
                city = _loc_city_name(loc_entries, pid, vp_val, city)
                core_provs[pid] = {
                    "province_id": pid,
                    "state_id": sid,
                    "state_name": sname,
                    "vp": vp_val,
                    "city_name": city,
                    "terrain": prov_terrain[pid],
                    "is_port": bool(sp.get("is_port") or sp.get("port")),
                    "is_coastal": bool(sp.get("is_coastal") or sp.get("coast") or sp.get("coastal")),
                    "is_capital": bool(sp.get("is_capital") or sp.get("capital") or (cap_pid and pid == cap_pid)),
                    "controlled_by_target": (ctag == target_tag),
                    "controller_tag": ctag,
                }
        state_info[sid] = {
            "state_id": sid,
            "state_name": sname,
            "owner": st_owner,
            "cores": cores,
            "controllers": controllers_in_state or ({st_ctrl} if st_ctrl else set()),
        }

    if not syn_states and syn_provs:
        for pid, sp in syn_provs.items():
            owner_t = _resolve_ctrl(sp.get("owner"), _resolve_ctrl(sp.get("c")))
            cores = [_norm_tag(c) for c in _list(sp.get("cores"))] or ([owner_t] if owner_t else [])
            if target_tag in cores:
                ctag = ctrl_tag_by_pid.get(pid, "")
                vp_val = float(_as_float(sp.get("vp"), 0.0) or 0.0)
                sid = _as_int(sp.get("state_id") or sp.get("s"), 0)
                core_provs[pid] = {
                    "province_id": pid,
                    "state_id": sid,
                    "state_name": str(sp.get("state_name") or (_loc_state_name(loc_entries, sid) if sid else "Core")),
                    "vp": vp_val,
                    "city_name": _loc_city_name(loc_entries, pid, vp_val, sp.get("city_name") or sp.get("city") or ""),
                    "terrain": prov_terrain.get(pid, "plains"),
                    "is_port": bool(sp.get("is_port") or sp.get("port")),
                    "is_coastal": bool(sp.get("is_coastal") or sp.get("coast") or sp.get("coastal")),
                    "is_capital": bool(sp.get("is_capital") or sp.get("capital") or (cap_pid and pid == cap_pid)),
                    "controlled_by_target": (ctag == target_tag),
                    "controller_tag": ctag,
                }
            if sid:
                st_rec = state_info.setdefault(
                    sid,
                    {
                        "state_id": sid,
                        "state_name": str(sp.get("state_name") or _loc_state_name(loc_entries, sid)),
                        "owner": owner_t,
                        "cores": cores,
                        "controllers": set(),
                    },
                )
                if ctrl_tag_by_pid.get(pid):
                    st_rec["controllers"].add(ctrl_tag_by_pid[pid])

    _mark_capital_from_live(core_provs, capital_state_id)
    return {
        "has_graph": any(bool(v) for v in adj.values()),
        "adj": adj,
        "ctrl_tag_by_pid": ctrl_tag_by_pid,
        "prov_terrain": prov_terrain,
        "prov_state": prov_state,
        "core_provs": core_provs,
        "state_info": state_info,
        "cid_to_tag": cid_to_tag,
        "tag_to_cid": {},
    }


def _mark_capital_from_live(core_provs, capital_state_id):
    if not core_provs or any(p["is_capital"] for p in core_provs.values()):
        return
    if capital_state_id:
        in_cap = [p for p in core_provs.values() if p["state_id"] == capital_state_id]
        if in_cap:
            best_cap = max(in_cap, key=lambda p: (p["vp"], -p["province_id"]))
            best_cap["is_capital"] = True
            return
    best = max(core_provs.values(), key=lambda p: (p["vp"], -p["province_id"]))
    if best["vp"] > 0:
        best["is_capital"] = True


def _step_entry_cost(pid, edge_kind, target_tag, prov_terrain, prov_state):
    terrain = prov_terrain.get(pid, "plains")
    cost = TERRAIN_COST_MULTIPLIERS.get(terrain, 1.20)
    if target_tag == "FRA" and prov_state.get(pid) == 28:
        cost += 0.5
    if edge_kind == 1:
        cost += 0.15
    elif edge_kind == 2:
        cost += 0.30
    elif edge_kind == 3:
        cost += 0.50
    return cost


def _run_dijkstra(
    seeds,
    traversable_tags,
    adj,
    ctrl_tag_by_pid,
    prov_terrain,
    prov_state,
    target_tag,
    assume_naval_capability,
    *,
    captured_zero=None,
    corridor_states=None,
):
    """Multi-source weighted Dijkstra from front seeds across enemy-controlled land provinces."""
    captured_zero = captured_zero or set()
    corridor_states = corridor_states or set()
    dist = {}
    hops = {}
    parent = {}
    pq = []
    for s in sorted(seeds):
        dist[s] = 0.0
        hops[s] = 0
        parent[s] = None
        heapq.heappush(pq, (0.0, 0, s))

    while pq:
        d, h, u = heapq.heappop(pq)
        if d > dist.get(u, float("inf")) + 1e-12:
            continue
        for v, kind in adj.get(u, ()):
            if kind >= 4:
                continue
            if kind == 3 and not assume_naval_capability:
                continue
            ctag = ctrl_tag_by_pid.get(v, "")
            is_seed_or_cap = (v in seeds) or (v in captured_zero)
            if not is_seed_or_cap and ctag not in traversable_tags:
                continue
            if is_seed_or_cap:
                step = 0.0
                nh = h
            else:
                step = _step_entry_cost(v, kind, target_tag, prov_terrain, prov_state)
                if prov_state.get(v) in corridor_states:
                    step *= 0.75
                nh = h + 1
            nd = d + step
            if nd + 1e-12 < dist.get(v, float("inf")):
                dist[v] = nd
                hops[v] = nh
                parent[v] = u
                heapq.heappush(pq, (nd, nh, v))
    return dist, hops, parent


def _reconstruct_path(pid, parent):
    path = []
    cur = pid
    seen = set()
    while cur is not None and cur not in seen:
        seen.add(cur)
        path.append(cur)
        cur = parent.get(cur)
    path.reverse()
    return path


def _dominant_terrain(path, seeds, prov_terrain):
    counts = {}
    for p in path:
        if p in seeds:
            continue
        t = prov_terrain.get(p, "plains")
        counts[t] = counts.get(t, 0) + 1
    if not counts and path:
        return prov_terrain.get(path[-1], "plains")
    return max(counts.items(), key=lambda kv: (kv[1], kv[0]))[0] if counts else "plains"


def _solve_reachability_and_route(
    map_data,
    player_tag,
    target_tag,
    faction_info,
    include_allies_front,
    assume_naval_capability,
    total_worth,
    already_lost_worth,
    required_worth,
    vp_worth_factor,
):
    """Compute Dijkstra reachability and fastest iterative VP capture corridor."""
    core_provs = map_data["core_provs"]
    adj = map_data["adj"]
    ctrl_tag_by_pid = map_data["ctrl_tag_by_pid"]
    prov_terrain = map_data["prov_terrain"]
    prov_state = map_data["prov_state"]

    target_vps = [p for p in core_provs.values() if p["controlled_by_target"] and p["vp"] > 0]
    target_vps.sort(key=lambda p: (-p["vp"], p["province_id"]))

    def _worth_of(pid):
        cp = core_provs.get(pid)
        return (1.0 + vp_worth_factor * cp["vp"]) if cp else 0.0

    seed_tags = {player_tag}
    if include_allies_front:
        seed_tags.update(faction_info["player_allies"])
    traversable_tags = set(faction_info["enemy_tags"])

    seeds = {pid for pid, ctag in ctrl_tag_by_pid.items() if ctag in seed_tags}
    if not map_data["has_graph"] or not seeds:
        overseas = [
            {
                "province_id": p["province_id"],
                "city_name": p["city_name"],
                "state_id": p["state_id"],
                "state_name": p["state_name"],
                "vp": p["vp"],
                "worth_pct": round((_worth_of(p["province_id"]) / total_worth) * 100.0, 2) if total_worth > 0 else 0.0,
                "terrain": p["terrain"],
                "is_capital": p["is_capital"],
                "is_port": p["is_port"],
                "is_coastal": p["is_coastal"],
                "reachable_by_land": False,
                "requires_naval_or_airborne_invasion": True,
                "beachhead_status": "port_available" if p["is_port"] else ("coastal_no_port" if p["is_coastal"] else "inland_requires_port_first"),
            }
            for p in target_vps
        ]
        need_more = already_lost_worth + 1e-9 < required_worth
        return {
            "map_graph_available": bool(map_data["has_graph"]),
            "land_reachable_vps": [],
            "overseas_or_unreachable_vps": overseas,
            "capture_targets": [],
            "overseas_targets": overseas[:8] if need_more else [],
            "land_vp_sufficient": not need_more,
            "naval_invasion_required_for_vp": need_more,
        }

    dist0, hops0, parent0 = _run_dijkstra(
        seeds, traversable_tags, adj, ctrl_tag_by_pid, prov_terrain, prov_state, target_tag, assume_naval_capability
    )

    land_reachable = []
    overseas_unreachable = []
    for p in target_vps:
        pid = p["province_id"]
        wpct = round((_worth_of(pid) / total_worth) * 100.0, 2) if total_worth > 0 else 0.0
        if pid in dist0:
            path = _reconstruct_path(pid, parent0)
            land_reachable.append({
                "province_id": pid,
                "city_name": p["city_name"],
                "state_id": p["state_id"],
                "state_name": p["state_name"],
                "vp": p["vp"],
                "worth_pct": wpct,
                "weighted_cost": round(dist0[pid], 3),
                "hops": hops0[pid],
                "dominant_terrain": _dominant_terrain(path, seeds, prov_terrain),
                "is_capital": p["is_capital"],
                "is_port": p["is_port"],
                "reachable_by_land": True,
                "path_preview": path[:12],
                "_full_path": path,
            })
        else:
            overseas_unreachable.append({
                "province_id": pid,
                "city_name": p["city_name"],
                "state_id": p["state_id"],
                "state_name": p["state_name"],
                "vp": p["vp"],
                "worth_pct": wpct,
                "terrain": p["terrain"],
                "is_capital": p["is_capital"],
                "is_port": p["is_port"],
                "is_coastal": p["is_coastal"],
                "reachable_by_land": False,
                "requires_naval_or_airborne_invasion": True,
                "beachhead_status": "port_available" if p["is_port"] else ("coastal_no_port" if p["is_coastal"] else "inland_requires_port_first"),
            })

    land_reachable.sort(key=lambda r: (r["weighted_cost"], -r["vp"], r["province_id"]))

    captured_provs = {pid for pid, p in core_provs.items() if not p["controlled_by_target"]}
    corridor_states = {core_provs[pid]["state_id"] for pid in captured_provs if core_provs[pid]["state_id"]}
    acc_worth = already_lost_worth
    capture_targets = []
    remaining = {r["province_id"]: r for r in land_reachable}

    cur_dist, cur_parent = dist0, parent0
    while acc_worth + 1e-9 < required_worth and remaining:
        best_choice = None
        remaining_needed = max(0.0, required_worth - acc_worth)
        for pid, info in remaining.items():
            if pid in captured_provs or pid not in cur_dist:
                continue
            path = _reconstruct_path(pid, cur_parent)
            new_core_provs = [x for x in path if x in core_provs and x not in captured_provs]
            worth_gain = sum(_worth_of(x) for x in new_core_provs)
            capped_gain = min(worth_gain, remaining_needed) if remaining_needed > 0 else worth_gain
            eff_cost = max(0.25, cur_dist[pid])
            score = capped_gain / eff_cost
            key = (score, -cur_dist[pid], info["vp"], -pid)
            if best_choice is None or key > best_choice[0]:
                best_choice = (key, pid, info, path)
        if best_choice is None:
            break

        _, pid, info, path = best_choice
        for x in path:
            if x in captured_provs:
                continue
            if x in core_provs:
                captured_provs.add(x)
                acc_worth += _worth_of(x)
                sid_x = core_provs[x]["state_id"]
                if sid_x:
                    corridor_states.add(sid_x)
                if x in remaining:
                    x_info = remaining.pop(x)
                    cum_pct = round((acc_worth / total_worth) * 100.0, 2) if total_worth > 0 else 0.0
                    capture_targets.append({
                        "rank": len(capture_targets) + 1,
                        "province_id": x,
                        "city_name": x_info["city_name"],
                        "state_id": x_info["state_id"],
                        "state_name": x_info["state_name"],
                        "vp": x_info["vp"],
                        "worth_pct": x_info["worth_pct"],
                        "cumulative_surrender_pct": cum_pct,
                        "hops_from_front": x_info["hops"],
                        "weighted_cost": x_info["weighted_cost"],
                        "dominant_terrain": x_info["dominant_terrain"],
                        "is_capital": x_info["is_capital"],
                        "is_port": x_info["is_port"],
                        "reachable_by_land": True,
                    })
                if acc_worth + 1e-9 >= required_worth:
                    break
            elif ctrl_tag_by_pid.get(x, "") in traversable_tags:
                captured_provs.add(x)

        if acc_worth + 1e-9 >= required_worth or not remaining:
            break
        if len(adj) <= 15000:
            cur_dist, _, cur_parent = _run_dijkstra(
                seeds,
                traversable_tags,
                adj,
                ctrl_tag_by_pid,
                prov_terrain,
                prov_state,
                target_tag,
                assume_naval_capability,
                captured_zero=captured_provs,
                corridor_states=corridor_states,
            )

    land_vp_sufficient = (acc_worth + 1e-9 >= required_worth) and (total_worth > 0 or required_worth == 0.0)
    public_land_vps = [{k: v for k, v in r.items() if k != "_full_path"} for r in land_reachable]
    return {
        "map_graph_available": True,
        "land_reachable_vps": public_land_vps,
        "overseas_or_unreachable_vps": overseas_unreachable,
        "capture_targets": capture_targets,
        "overseas_targets": overseas_unreachable[:8] if not land_vp_sufficient else [],
        "land_vp_sufficient": land_vp_sufficient,
        "naval_invasion_required_for_vp": not land_vp_sufficient,
    }


def _scan_live_decisions_and_events(state, target_tag, player_tag):
    """Inspect live runtime `politics.decisions` and `events.events` for visible peace/surrender items."""
    out = []
    seen = set()
    decs = _list(_dict(_dict(state.get("politics")).get("decisions")).get("decisions"))
    for d in decs:
        if not isinstance(d, dict):
            continue
        key = str(d.get("key") or d.get("name") or "").strip()
        title = mti.strip_paradox_escapes(str(d.get("title") or d.get("name") or key)).strip()
        blob = f"{key} {title}"
        if not _LIVE_PEACE_KW_RE.search(blob):
            continue
        if key in seen:
            continue
        seen.add(key)
        bypasses = "war_escalation" not in blob.lower()
        out.append({
            "id": key or f"decision_{d.get('id')}",
            "decision_id": d.get("id"),
            "source": "live_runtime_decision",
            "title": title or key,
            "can_select": bool(d.get("can_select")),
            "bypasses_vp_capitulation": bypasses,
            "avoids_naval_invasion": False,
            "feasible_by_land": True,
            "summary": f"Live decision `{key}` visible in runtime politics.decisions (can_select={bool(d.get('can_select'))}) for {player_tag} vs {target_tag}.",
        })

    evts = _list(_dict(state.get("events")).get("events"))
    for ev in evts:
        if not isinstance(ev, dict):
            continue
        key = str(ev.get("key") or ev.get("id") or "").strip()
        title = mti.strip_paradox_escapes(str(ev.get("title") or key)).strip()
        blob = f"{key} {title}"
        if not _LIVE_PEACE_KW_RE.search(blob):
            continue
        eid = f"event:{key}"
        if eid in seen:
            continue
        seen.add(eid)
        bypasses = "war_escalation" not in blob.lower()
        out.append({
            "id": key or str(ev.get("id")),
            "source": "live_runtime_event",
            "title": title or key,
            "bypasses_vp_capitulation": bypasses,
            "avoids_naval_invasion": False,
            "feasible_by_land": True,
            "summary": f"Active live event `{key}` in runtime events.events involving {player_tag} vs {target_tag}.",
        })
    return out


def _state_still_held_by(state_info, sid, holder_tags):
    st = state_info.get(sid)
    if not st:
        return False
    return bool(st.get("controllers", set()) & holder_tags)


def _state_entry(state_info, sid, default_name=""):
    st = state_info.get(sid) or {}
    return {"state_id": sid, "state_name": st.get("state_name") or default_name or f"State {sid}"}


def _evaluate_special_surrender_paths(
    state,
    player_tag,
    target_tag,
    map_data,
    route,
    faction_info,
    wl_by_tag,
    matched_spirits,
    effective_surrender_limit,
):
    """Evaluate live runtime decisions/events plus verified HOI4 1.20.1.0 runtime-state surrender rules."""
    state_info = map_data["state_info"]
    paths = _scan_live_decisions_and_events(state, target_tag, player_tag)

    # 1. JAP_sue_for_peace_CHI (wtt_japan.126)
    if target_tag == "JAP" and player_tag in CHINESE_MAINLAND_TAGS:
        jap_bloc = {"JAP", "MAN", "MEN"}
        korea_rem = [
            _state_entry(state_info, sid)
            for sid in KOREA_STATE_IDS_1201
            if _state_still_held_by(state_info, sid, jap_bloc)
        ]
        chi_mainland_rem = []
        for sid, st in sorted(state_info.items()):
            if sid == 524:
                continue
            if "CHI" in (st.get("cores") or []) and _state_still_held_by(state_info, sid, jap_bloc):
                chi_mainland_rem.append(_state_entry(state_info, sid))

        man_live = _dict(wl_by_tag.get("MAN"))
        man_has_ctrl = any(_state_still_held_by(state_info, sid, {"MAN"}) for sid in state_info)
        if man_live.get("has_capitulated") is True:
            man_status = "capitulated"
        elif not man_live and not man_has_ctrl:
            man_status = "not_present_or_liberated"
        else:
            man_status = "active_must_capitulate"

        seen_sids = set()
        rem_all = []
        for entry in korea_rem + chi_mainland_rem:
            if entry["state_id"] not in seen_sids:
                seen_sids.add(entry["state_id"])
                rem_all.append(entry)

        paths.append({
            "id": "JAP_sue_for_peace_CHI",
            "source": "runtime_state_rule",
            "event_id": "wtt_japan.126",
            "title": "Japan Sues for Peace (Mainland & Korea Liberation)",
            "bypasses_vp_capitulation": True,
            "avoids_naval_invasion": True,
            "feasible_by_land": True,
            "korea_states_expected": list(KOREA_STATE_IDS_1201),
            "korea_states_remaining": korea_rem,
            "mainland_china_states_remaining": chi_mainland_rem,
            "remaining_states_to_liberate": rem_all,
            "manchukuo_status": man_status,
            "summary": (
                f"Evict JAP/MAN/MEN from mainland China (excl. Taiwan 524) + Korea {list(KOREA_STATE_IDS_1201)} "
                f"and capitulate MAN ({man_status}) to trigger `wtt_japan.126` white peace without invading Japan."
            ),
        })

    # 2. ETH_white_peace_ITA
    if target_tag == "ITA" and player_tag == "ETH":
        eth_rem = [
            _state_entry(state_info, sid)
            for sid in ERITREA_SOMALILAND_STATE_IDS
            if _state_still_held_by(state_info, sid, {"ITA"})
        ]
        in_faction = bool(faction_info.get("target_faction"))
        paths.append({
            "id": "ETH_white_peace_ITA",
            "source": "runtime_state_rule",
            "decision_id": "ETH_defeat_italy",
            "event_id": "ETH_events.1",
            "title": "Ethiopian Victory White Peace (Horn of Africa)",
            "bypasses_vp_capitulation": True,
            "avoids_naval_invasion": True,
            "feasible_by_land": not in_faction,
            "ita_in_faction": in_faction,
            "remaining_states_to_liberate": eth_rem,
            "summary": (
                "Take full control of Eritrea (550), Somaliland (559), and Jubaland (844) while ITA is not in a faction "
                "to unlock `ETH_defeat_italy` white peace without invading Europe."
            ),
        })

    # 3. ITA_ETH_war_escalation
    if target_tag == "ETH" and player_tag == "ITA":
        key_states = [
            _state_entry(state_info, sid, name)
            for sid, name in ((271, "Addis Ababa"), (835, "Harar"))
            if sid in state_info
        ]
        paths.append({
            "id": "ITA_ETH_war_escalation",
            "source": "runtime_state_rule",
            "title": "Rapid Addis Ababa + Harar Rush Before War Escalation",
            "bypasses_vp_capitulation": False,
            "avoids_naval_invasion": True,
            "feasible_by_land": True,
            "priority_states": key_states,
            "summary": "Rush Addis Ababa and Harar before Ethiopia's war escalation triggers government-in-exile.",
        })

    # 4. FIN_moscow_armistice
    if target_tag == "FIN" and player_tag == "SOV":
        karjala_held = _state_still_held_by(state_info, 146, {"FIN"})
        paths.append({
            "id": "FIN_moscow_armistice",
            "source": "runtime_state_rule",
            "event_id": "AAT_finland_continuation_war.08",
            "title": "Moscow Peace Treaty / Armistice",
            "bypasses_vp_capitulation": True,
            "avoids_naval_invasion": True,
            "feasible_by_land": True,
            "karjala_state_id": 146,
            "karjala_still_held_by_fin": karjala_held,
            "surrender_progress_target_pct": 25.0,
            "summary": (
                "Capture Karjala (146) and push FIN surrender progress past ~25%-40% to trigger the Moscow Peace Treaty / "
                "armistice instead of conquering northern Lapland."
            ),
        })

    # 5. FRA_disjointed_government_collapse
    if target_tag == "FRA":
        has_disjointed = any(
            "disjointed_government" in str(s.get("key") or "").lower() or (s.get("surrender_limit") or 0.0) <= -0.49
            for s in matched_spirits
        )
        paths.append({
            "id": "FRA_disjointed_government_collapse",
            "source": "runtime_state_rule",
            "title": "Disjointed Government Rapid Collapse (Avoid Maginot -> Paris)",
            "bypasses_vp_capitulation": False,
            "avoids_naval_invasion": True,
            "feasible_by_land": True,
            "disjointed_government_active": has_disjointed,
            "effective_surrender_limit_pct": round(effective_surrender_limit * 100.0, 1),
            "summary": (
                f"FRA effective surrender limit is {round(effective_surrender_limit * 100.0, 1)}% "
                f"({'with' if has_disjointed else 'without'} FRA_disjointed_government); bypass Maginot (state 28) via northern plains to Paris."
            ),
        })

    # 6. ITA_grand_council_collapse
    if target_tag == "ITA":
        paths.append({
            "id": "ITA_grand_council_collapse",
            "source": "runtime_state_rule",
            "title": "Grand Council / Balance of Power Civil War Collapse",
            "bypasses_vp_capitulation": True,
            "avoids_naval_invasion": False,
            "feasible_by_land": bool(route.get("land_reachable_vps")),
            "summary": (
                "Capturing mainland Italy or Sicily core states shifts Mussolini's Balance of Power toward the Grand Council, "
                "triggering early regime collapse/civil war well before 80% VP loss."
            ),
        })

    # 7. DEN_rapid_surrender
    if target_tag == "DEN" and player_tag == "GER":
        paths.append({
            "id": "DEN_rapid_surrender",
            "source": "runtime_state_rule",
            "event_id": "denmark_occupation_event.1",
            "title": "Rapid Jutland Advance Surrender Event",
            "bypasses_vp_capitulation": True,
            "avoids_naval_invasion": True,
            "feasible_by_land": True,
            "summary": "Rapidly advancing into Jutland triggers Denmark's occupation surrender event without crossing straits to Zealand.",
        })

    return paths


def calculate_capitulation_planner(state, *, params=None, game_root=None):
    """Compute the fastest realistic capitulation or special-peace path strictly from live runtime state."""
    del game_root  # Strictly live runtime memory only; never scan game directory on disk.
    st = _dict(state)
    p = _dict(params)
    syn = _dict(p.get("synthetic_override"))

    assume_naval_capability = bool(p.get("assume_naval_capability", False))
    include_allies_front = bool(p.get("include_allies_front", True))

    player_tag, target_tag = _resolve_player_and_target(st, p, syn)
    if not target_tag:
        return {
            "available": False,
            "reason": "NO_TARGET_COUNTRY",
            "data_source": "live_runtime_memory",
            "player_tag": player_tag,
            "summary_headline": "No target country specified or active in war/plan.",
            "key_milestones": [],
        }

    # Resolve collaboration_pct from explicit param override OR live LaR intelligence RAM (`state["intelligence"]["collaborations"]`).
    live_intel = _dict(st.get("intelligence"))
    live_collab_row = None
    live_net_row = None
    if live_intel.get("available") is True:
        for cr in _list(live_intel.get("collaborations")):
            if isinstance(cr, dict) and _norm_tag(cr.get("tag")) == target_tag:
                live_collab_row = cr
                break
        for nr in _list(live_intel.get("intel_networks")):
            if isinstance(nr, dict) and _norm_tag(nr.get("tag")) == target_tag:
                live_net_row = nr
                break
    if p.get("collaboration_pct") is not None:
        collaboration_pct = max(0.0, min(100.0, _as_float(p.get("collaboration_pct"), 0.0) or 0.0))
        collab_source = "param_override"
    elif live_collab_row is not None and live_collab_row.get("collab_pct") is not None:
        collaboration_pct = max(0.0, min(100.0, _as_float(live_collab_row.get("collab_pct"), 0.0) or 0.0))
        collab_source = "live_intelligence_ram"
    else:
        collaboration_pct = 0.0
        collab_source = "default_0"

    wl_by_tag = _extract_world_live_by_tag(st)
    map_data = _resolve_map_data(st, player_tag, target_tag, wl_by_tag, syn)
    if map_data is None:
        return {
            "available": False,
            "reason": "RUNTIME_MAP_UNAVAILABLE",
            "data_source": "live_runtime_memory",
            "player_tag": player_tag,
            "target_tag": target_tag,
            "summary_headline": f"Runtime map graph unavailable for {player_tag} vs {target_tag}.",
            "key_milestones": [],
        }

    defines_bundle = hoi4_defines.get_hoi4_defines(None)
    defines = defines_bundle["defines"]
    base_limit = float(defines.get("BASE_SURRENDER_LIMIT", 0.80))
    min_limit = float(defines.get("MIN_SURRENDER_LIMIT", 0.20))
    vp_worth_factor = float(defines.get("VICTORY_POINT_WORTH_FACTOR", 10.0))

    dip = _dict(_dict(st.get("politics")).get("diplomacy"))
    dip_targets = {
        _norm_tag(t.get("tag")): t
        for t in _list(dip.get("targets"))
        if isinstance(t, dict) and _norm_tag(t.get("tag"))
    }
    dip_opps = {
        _norm_tag(t.get("tag")): t
        for t in _list(dip.get("war_opponents"))
        if isinstance(t, dict) and _norm_tag(t.get("tag"))
    }
    target_live = _dict(wl_by_tag.get(target_tag))
    target_dip = _dict(dip_targets.get(target_tag) or dip_opps.get(target_tag))

    war_support, ws_source = _extract_war_support((target_live, target_dip), syn)
    ws_delta = max(-0.30, min(0.0, -(0.50 - war_support) * 0.60)) if war_support < 0.50 else 0.0

    spirit_sources = [
        syn.get("ideas"),
        syn.get("spirits"),
        target_live.get("ideas"),
        target_live.get("spirits"),
        target_live.get("ideas_and_modifiers"),
        target_dip.get("ideas"),
        target_dip.get("spirits"),
    ]
    matched_spirits = _extract_runtime_spirits(spirit_sources)
    spirit_delta = round(sum(s["surrender_limit"] for s in matched_spirits), 6)
    collab_delta = round(-0.30 * (collaboration_pct / 100.0), 6)
    unclamped = base_limit + ws_delta + spirit_delta + collab_delta
    effective_surrender_limit = round(max(min_limit, min(1.0, unclamped)), 6)

    surrender_limit_breakdown = {
        "base": round(base_limit, 4),
        "war_support": round(war_support, 4),
        "war_support_source": ws_source,
        "war_support_delta": round(ws_delta, 4),
        "matched_spirits": matched_spirits,
        "spirit_delta": round(spirit_delta, 4),
        "collaboration_pct": round(collaboration_pct, 1),
        "collaboration_source": collab_source,
        "collaboration_delta": round(collab_delta, 4),
        "unclamped_limit": round(unclamped, 4),
        "min_surrender_limit": round(min_limit, 4),
        "effective_surrender_limit": round(effective_surrender_limit, 4),
    }

    faction_info = _analyze_faction_and_allies(st, player_tag, target_tag, wl_by_tag, syn)

    core_provs = map_data["core_provs"]
    total_core_worth = round(sum(1.0 + vp_worth_factor * p["vp"] for p in core_provs.values()), 3)
    already_lost_worth = round(
        sum(1.0 + vp_worth_factor * p["vp"] for p in core_provs.values() if not p["controlled_by_target"]),
        3,
    )
    current_surrender_progress = round((already_lost_worth / total_core_worth) if total_core_worth > 0 else 0.0, 4)
    required_worth_to_capitulate = round(total_core_worth * effective_surrender_limit, 3)
    remaining_worth_needed = round(max(0.0, required_worth_to_capitulate - already_lost_worth), 3)

    route = _solve_reachability_and_route(
        map_data,
        player_tag,
        target_tag,
        faction_info,
        include_allies_front,
        assume_naval_capability,
        total_core_worth,
        already_lost_worth,
        required_worth_to_capitulate,
        vp_worth_factor,
    )

    special_paths = _evaluate_special_surrender_paths(
        st,
        player_tag,
        target_tag,
        map_data,
        route,
        faction_info,
        wl_by_tag,
        matched_spirits,
        effective_surrender_limit,
    )

    has_feasible_special_bypass = any(
        sp.get("bypasses_vp_capitulation") and sp.get("feasible_by_land")
        for sp in special_paths
    )
    has_naval_avoiding_bypass = any(
        sp.get("bypasses_vp_capitulation") and sp.get("feasible_by_land") and sp.get("avoids_naval_invasion")
        for sp in special_paths
    )
    if has_feasible_special_bypass and (not route["land_vp_sufficient"] or has_naval_avoiding_bypass):
        recommended_strategy = "special_event_victory"
    elif route["land_vp_sufficient"]:
        recommended_strategy = "land_vp_blitz"
    else:
        recommended_strategy = "naval_invasion_required"

    lim_pct = round(effective_surrender_limit * 100.0, 1)
    prog_pct = round(current_surrender_progress * 100.0, 1)
    if recommended_strategy == "special_event_victory":
        top_sp = next(sp for sp in special_paths if sp.get("bypasses_vp_capitulation") and sp.get("feasible_by_land"))
        headline = (
            f"{player_tag} vs {target_tag}: use `{top_sp['id']}` (bypasses {lim_pct}% VP capitulation; "
            f"land VP sufficient={route['land_vp_sufficient']})."
        )
    elif recommended_strategy == "land_vp_blitz":
        top_names = ", ".join(c["city_name"] or str(c["province_id"]) for c in route["capture_targets"][:3]) or "frontier"
        headline = (
            f"{player_tag} vs {target_tag}: land VP blitz needs {lim_pct}% surrender ({prog_pct}% done) via [{top_names}]."
        )
    else:
        headline = (
            f"{player_tag} vs {target_tag}: land VPs insufficient for {lim_pct}% surrender; "
            f"naval/airborne invasion required ({len(route['overseas_targets'])} overseas VP targets)."
        )

    milestones = [
        f"Surrender threshold: {lim_pct}% ({required_worth_to_capitulate:.1f} / {total_core_worth:.1f} worth; {remaining_worth_needed:.1f} remaining)",
        f"Strategy: {recommended_strategy}",
    ]
    if faction_info["faction_war_warning"]:
        milestones.append(faction_info["faction_war_warning"])

    # La Resistance collaboration government synergy for major / deep-VP targets
    collaboration_advice = None
    intel_sup = bool(_dict(st.get("politics")).get("intelligence_supported") is True or live_intel.get("available") is True)
    if intel_sup and (faction_info["target_is_major"] or total_core_worth >= 200.0) and collaboration_pct < 90.0:
        cur_net = round(_as_float((live_net_row or {}).get("strength_pct") if (live_net_row or {}).get("strength_pct") is not None else (live_net_row or {}).get("strength"), 0.0) or 0.0, 1)
        sim_runs = []
        for runs in (1, 2, 3):
            sim_c = min(100.0, collaboration_pct + runs * 30.0)
            sim_lim = round(max(min_limit, min(1.0, base_limit + ws_delta + spirit_delta - 0.30 * (sim_c / 100.0))), 4)
            saved_worth = round(max(0.0, required_worth_to_capitulate - total_core_worth * sim_lim), 1)
            sim_runs.append({
                "extra_ops": runs,
                "projected_collab_pct": round(sim_c, 1),
                "projected_surrender_limit": sim_lim,
                "worth_saved": saved_worth,
            })
        collaboration_advice = {
            "current_collab_pct": round(collaboration_pct, 1),
            "current_network_strength": cur_net,
            "operation_key": "operation_collaboration_government",
            "projections": sim_runs,
            "hint": (
                f"Running collaboration governments on {target_tag} cuts surrender limit from {lim_pct}% down to "
                f"{round(sim_runs[-1]['projected_surrender_limit'] * 100.0, 1)}% "
                f"(saving {sim_runs[-1]['worth_saved']} core worth; requires >=50% intel network via intelligence.assign_operative_mission + intelligence.start_operation)."
            ),
        }

    return {
        "available": True,
        "data_source": "live_runtime_memory",
        "player_tag": player_tag,
        "target_tag": target_tag,
        "defines_source": defines_bundle["source"],
        "ideas_source": "world_live_runtime",
        "map_graph_available": route["map_graph_available"],
        "effective_surrender_limit": effective_surrender_limit,
        "surrender_limit_breakdown": surrender_limit_breakdown,
        **({"collaboration_advice": collaboration_advice} if collaboration_advice else {}),
        "total_core_worth": total_core_worth,
        "already_lost_worth": already_lost_worth,
        "current_surrender_progress": current_surrender_progress,
        "required_worth_to_capitulate": required_worth_to_capitulate,
        "remaining_worth_needed": remaining_worth_needed,
        "target_is_major": faction_info["target_is_major"],
        "target_faction": faction_info["target_faction"],
        "other_enemy_majors": faction_info["other_enemy_majors"],
        "faction_war_warning": faction_info["faction_war_warning"],
        "land_reachable_vps": route["land_reachable_vps"],
        "overseas_or_unreachable_vps": route["overseas_or_unreachable_vps"],
        "fastest_vp_route": {
            "capture_targets": route["capture_targets"],
            "overseas_targets": route["overseas_targets"],
            "land_vp_sufficient": route["land_vp_sufficient"],
            "naval_invasion_required_for_vp": route["naval_invasion_required_for_vp"],
        },
        "capture_targets": route["capture_targets"],
        "overseas_targets": route["overseas_targets"],
        "land_vp_sufficient": route["land_vp_sufficient"],
        "naval_invasion_required_for_vp": route["naval_invasion_required_for_vp"],
        "special_surrender_paths": special_paths,
        "recommended_strategy": recommended_strategy,
        "summary_headline": headline,
        "key_milestones": milestones,
    }

"""Pure live-runtime early war ROI & diplomatic exploitation planner for HOI4-Agent-Bridge.

Zero disk scanning of game files: consumes exclusively live runtime memory from
`state["map"]`, `state["world_live"]`, `state["politics"]["diplomacy"]`, and
`capitulation_calculator.calculate_capitulation_planner`, combined with pure math
baselines from `hoi4_defines`.
"""

try:
    import capitulation_calculator as cap_calc
    import hoi4_defines
    import map_and_tree_intel as mti
except ImportError:  # pragma: no cover - package import fallback
    from . import capitulation_calculator as cap_calc
    from . import hoi4_defines
    from . import map_and_tree_intel as mti


ORDER_66_EXILE_NOTE = (
    "HOI4 1.12+/1.20.1.0 exiles military-access troops immediately on war outbreak; "
    "classic Order 66 VP-squatting does not flip enemy VPs and risks stranding divisions. "
    "Use core-reclaim rush, faction-major snipe, guarantee bait, or staggered multi-justify below 25% WT instead."
)

DEMOCRATIC_GUARANTEE_WT_THRESHOLD = 25.0
_HISTORICAL_MAJORS = frozenset({"GER", "ENG", "FRA", "ITA", "SOV", "USA", "JAP"})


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


def _extract_tag_list(raw):
    out = []
    seen = set()
    if isinstance(raw, (list, tuple, set)):
        items = raw
    elif isinstance(raw, dict):
        items = list(raw.keys())
    else:
        return out
    for item in items:
        t = _norm_tag(item.get("tag") if isinstance(item, dict) else item)
        if t and t not in seen:
            seen.add(t)
            out.append(t)
    return out


def _extract_world_live_by_tag(state):
    wl = _dict(state.get("world_live"))
    if wl.get("available") is False or not isinstance(wl.get("countries"), list):
        return {}
    out = {}
    for c in wl["countries"]:
        if isinstance(c, dict):
            t = _norm_tag(c.get("tag"))
            if t:
                out[t] = c
    return out


def _extract_dip_targets(dip):
    raw = dip.get("targets")
    out = {}
    if isinstance(raw, list):
        for row in raw:
            if isinstance(row, dict):
                t = _norm_tag(row.get("tag"))
                if t:
                    out[t] = row
    elif isinstance(raw, dict):
        for k, v in raw.items():
            t = _norm_tag(k)
            if not t:
                continue
            if isinstance(v, dict):
                out[t] = v
            else:
                cid = _as_int(v, 0)
                out[t] = {"tag": t, "country_id": cid} if cid else {"tag": t}
    return out


def _is_major_flag(tag, live_rec, dip_rec):
    for obj in (live_rec, dip_rec):
        if isinstance(obj, dict):
            if isinstance(obj.get("is_major"), bool):
                return obj["is_major"]
            if isinstance(obj.get("major"), bool):
                return obj["major"]
            if obj.get("tier") == "major":
                return True
    return tag in _HISTORICAL_MAJORS


def _parse_faction_info(fac):
    if isinstance(fac, dict):
        key = mti.strip_paradox_escapes(str(fac.get("key") or "")).strip().lower()
        name = mti.strip_paradox_escapes(str(fac.get("name") or "")).strip()
        leader_tag = _norm_tag(fac.get("leader_tag") or fac.get("leader"))
        members = _extract_tag_list(fac.get("members"))
        return {
            "key": key or name.lower(),
            "name": name or key,
            "leader_tag": leader_tag or None,
            "members": members,
        }
    if isinstance(fac, str) and fac.strip():
        cleaned = mti.strip_paradox_escapes(fac).strip()
        return {
            "key": cleaned.lower(),
            "name": cleaned,
            "leader_tag": None,
            "members": [],
        }
    return None


def _build_faction_index(wl_by_tag, dip, dip_targets, player_tag):
    """Aggregate live faction memberships and leaders across `world_live` and `diplomacy`."""
    factions = {}

    def _register(fac_raw, member_tag=None, is_leader=False):
        parsed = _parse_faction_info(fac_raw)
        if not parsed:
            return
        fid = parsed["key"] or parsed["name"].lower()
        if not fid:
            return
        entry = factions.setdefault(
            fid,
            {
                "key": parsed["key"] or fid,
                "name": parsed["name"] or fid,
                "leader_tag": None,
                "members": [],
                "_member_set": set(),
            },
        )
        if parsed["name"] and (not entry["name"] or entry["name"] == entry["key"]):
            entry["name"] = parsed["name"]
        if parsed["leader_tag"] and not entry["leader_tag"]:
            entry["leader_tag"] = parsed["leader_tag"]
        if is_leader and member_tag and not entry["leader_tag"]:
            entry["leader_tag"] = member_tag
        for m in parsed["members"]:
            if m and m not in entry["_member_set"]:
                entry["_member_set"].add(m)
                entry["members"].append(m)
        if member_tag and member_tag not in entry["_member_set"]:
            entry["_member_set"].add(member_tag)
            entry["members"].append(member_tag)

    _register(dip.get("faction"), member_tag=player_tag)
    for tag, rec in wl_by_tag.items():
        fac = rec.get("faction")
        if fac:
            _register(fac, member_tag=tag, is_leader=bool(rec.get("is_faction_leader")))
    for tag, rec in dip_targets.items():
        fac = rec.get("faction")
        if fac:
            _register(fac, member_tag=tag, is_leader=bool(rec.get("is_faction_leader")))

    tag_to_faction = {}
    for fid, entry in factions.items():
        if not entry["leader_tag"] and entry["members"]:
            majors = [m for m in entry["members"] if _is_major_flag(m, _dict(wl_by_tag.get(m)), _dict(dip_targets.get(m)))]
            entry["leader_tag"] = majors[0] if majors else entry["members"][0]
        public = {
            "key": entry["key"],
            "name": entry["name"],
            "leader_tag": entry["leader_tag"],
            "members": list(entry["members"]),
        }
        for m in entry["members"]:
            tag_to_faction[m] = public
        factions[fid] = public
    return factions, tag_to_faction


def _resolve_player_identity(state, map_obj, wl_by_tag, dip_targets):
    snap_state = _dict(_dict(state.get("snapshot")).get("state"))
    research_c = _dict(_dict(state.get("research")).get("country"))
    player_tag = (
        _norm_tag(map_obj.get("own_tag"))
        or _norm_tag(research_c.get("tag"))
        or _norm_tag(_dict(snap_state.get("player_country")).get("tag"))
    )
    own_cid = _as_int(map_obj.get("own_country_id"), 0) or _as_int(research_c.get("id"), 0) or _as_int(
        _dict(snap_state.get("player_country")).get("id"), 0
    )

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

    for tag, rec in wl_by_tag.items():
        cid = _as_int(rec.get("country_id"), 0)
        if cid > 0 and tag:
            cid_to_tag.setdefault(cid, tag)
            tag_to_cid.setdefault(tag, cid)
    for tag, rec in dip_targets.items():
        cid = _as_int(rec.get("country_id"), 0)
        if cid > 0 and tag:
            cid_to_tag.setdefault(cid, tag)
            tag_to_cid.setdefault(tag, cid)

    if not player_tag and own_cid > 0:
        player_tag = cid_to_tag.get(own_cid, "")
    if not own_cid and player_tag:
        own_cid = tag_to_cid.get(player_tag, 0)
    if player_tag and own_cid > 0:
        cid_to_tag.setdefault(own_cid, player_tag)
        tag_to_cid.setdefault(player_tag, own_cid)

    return player_tag or "GER", own_cid, cid_to_tag, tag_to_cid


def _extract_map_country_stats(map_obj, player_tag, player_cid, cid_to_tag):
    """Extract per-country controlled provinces, states, VPs, ports, cores, and land adjacency."""
    raw_provs = _list(map_obj.get("provinces"))
    prov_by_id = {}
    for row in raw_provs:
        if isinstance(row, dict):
            pid = _as_int(row.get("id"), 0)
            if pid > 0:
                prov_by_id[pid] = row

    terrains = [str(x).lower() for x in _list(map_obj.get("terrains"))]
    impassable = set()
    for pid, row in prov_by_id.items():
        t_idx = row.get("t")
        t_name = terrains[t_idx] if isinstance(t_idx, int) and 0 <= t_idx < len(terrains) else str(row.get("terrain") or "").lower()
        if "lake" in t_name or "impassable" in t_name or row.get("impassable") is True:
            impassable.add(pid)

    raw_state_cores = _dict(map_obj.get("state_cores"))
    state_cores_cids = {}
    for k, cids in raw_state_cores.items():
        sid = _as_int(k, 0)
        if sid and isinstance(cids, list):
            state_cores_cids[sid] = {_as_int(x, 0) for x in cids if _as_int(x, 0) > 0}

    own_core_states = set()
    if player_cid > 0:
        for sid, cid_set in state_cores_cids.items():
            if player_cid in cid_set:
                own_core_states.add(sid)
    for sid in _list(map_obj.get("own_core_states")):
        s_int = _as_int(sid, 0)
        if s_int > 0:
            own_core_states.add(s_int)

    stats = {}
    ctrl_by_pid = {}
    for pid, row in prov_by_id.items():
        if pid in impassable:
            continue
        c_id = _as_int(row.get("c"), 0)
        ctag = cid_to_tag.get(c_id, "")
        if not ctag and c_id == player_cid and player_tag:
            ctag = player_tag
        if not ctag:
            continue
        ctrl_by_pid[pid] = ctag
        sid = _as_int(row.get("s"), 0)
        vp = float(_as_float(row.get("vp"), 0.0) or 0.0)
        is_port = bool(row.get("port") or row.get("is_port"))
        is_coastal = bool(row.get("coast") or row.get("is_coastal") or is_port)

        rec = stats.setdefault(
            ctag,
            {
                "province_count": 0,
                "states": set(),
                "total_vp": 0.0,
                "port_count": 0,
                "is_coastal": False,
                "is_land_neighbor": False,
                "is_strait_neighbor": False,
                "core_states": set(),
                "core_vp": 0.0,
            },
        )
        rec["province_count"] += 1
        if sid > 0:
            rec["states"].add(sid)
        rec["total_vp"] += vp
        if is_port:
            rec["port_count"] += 1
        if is_coastal:
            rec["is_coastal"] = True
        if sid > 0 and sid in own_core_states:
            rec["core_states"].add(sid)
            rec["core_vp"] += vp

    for pid, ctag in ctrl_by_pid.items():
        row = prov_by_id[pid]
        for edge in _list(row.get("e")):
            if not isinstance(edge, (list, tuple)) or not edge:
                continue
            dst = _as_int(edge[0], 0)
            kind = _as_int(edge[1], 0) if len(edge) > 1 else 0
            if dst <= 0 or dst in impassable or kind >= 4:
                continue
            dst_tag = ctrl_by_pid.get(dst, "")
            if not dst_tag or dst_tag == ctag:
                continue
            other_tag = dst_tag if ctag == player_tag else (ctag if dst_tag == player_tag else "")
            if other_tag and other_tag in stats:
                if kind < 3:
                    stats[other_tag]["is_land_neighbor"] = True
                elif kind == 3:
                    stats[other_tag]["is_strait_neighbor"] = True

    out = {}
    for tag, rec in stats.items():
        state_count = len(rec["states"])
        core_states_gained = len(rec["core_states"])
        core_share = round(core_states_gained / state_count, 4) if state_count > 0 else 0.0
        out[tag] = {
            "province_count": rec["province_count"],
            "state_count": state_count,
            "total_vp": round(rec["total_vp"], 1),
            "port_count": rec["port_count"],
            "is_coastal": rec["is_coastal"],
            "is_land_neighbor": rec["is_land_neighbor"],
            "is_strait_neighbor": rec["is_strait_neighbor"],
            "core_states_gained": core_states_gained,
            "core_vp_gained": round(rec["core_vp"], 1),
            "core_share": core_share,
        }
    return out, own_core_states


def _build_guarantees_maps(wl_by_tag, dip, dip_targets, player_tag):
    """Build symmetric `guaranteed_by` and `guarantees_given` maps from runtime state."""
    guaranteed_by = {}
    guarantees_given = {}

    def _add_pair(guarantor, target):
        g = _norm_tag(guarantor)
        t = _norm_tag(target)
        if not g or not t or g == t:
            return
        guaranteed_by.setdefault(t, set()).add(g)
        guarantees_given.setdefault(g, set()).add(t)

    for t in _extract_tag_list(dip.get("guarantees_given")):
        _add_pair(player_tag, t)
    for g in _extract_tag_list(dip.get("guaranteed_by")):
        _add_pair(g, player_tag)

    for src_map in (wl_by_tag, dip_targets):
        for tag, rec in src_map.items():
            if not isinstance(rec, dict):
                continue
            for g in _extract_tag_list(rec.get("guaranteed_by")):
                _add_pair(g, tag)
            for t in _extract_tag_list(rec.get("guarantees_given")):
                _add_pair(tag, t)

    return guaranteed_by, guarantees_given


def _build_overlord_and_subjects(wl_by_tag, dip, dip_targets, player_tag):
    overlord_of = {}
    subjects_of = {}

    p_ov = _norm_tag(_dict(dip.get("overlord")).get("tag") if isinstance(dip.get("overlord"), dict) else dip.get("overlord"))
    if p_ov:
        overlord_of[player_tag] = p_ov
        subjects_of.setdefault(p_ov, set()).add(player_tag)

    for src_map in (wl_by_tag, dip_targets):
        for tag, rec in src_map.items():
            if not isinstance(rec, dict):
                continue
            ov = _norm_tag(
                rec.get("overlord_tag")
                or (_dict(rec.get("overlord")).get("tag") if isinstance(rec.get("overlord"), dict) else rec.get("overlord"))
            )
            if ov and ov != tag:
                overlord_of.setdefault(tag, ov)
                subjects_of.setdefault(ov, set()).add(tag)

    return overlord_of, subjects_of


def _build_enemy_and_ally_sets(state, wl_by_tag, dip, dip_targets, tag_to_faction, overlord_of, subjects_of, player_tag):
    mil_wc = _dict(_dict(state.get("military")).get("war_context"))
    mil_war = _dict(_dict(state.get("military")).get("war"))

    enemies = set()
    for src in (
        _list(dip.get("war_opponents")),
        _list(mil_wc.get("opponents")),
        _list(mil_war.get("opponents")),
    ):
        for item in src:
            t = _norm_tag(item.get("tag") if isinstance(item, dict) else item)
            if t and t != player_tag:
                enemies.add(t)

    p_live = _dict(wl_by_tag.get(player_tag))
    for wt in _extract_tag_list(p_live.get("war_enemy_tags")):
        if wt != player_tag:
            enemies.add(wt)
    for tag, rec in wl_by_tag.items():
        if tag != player_tag and player_tag in _extract_tag_list(rec.get("war_enemy_tags")):
            enemies.add(tag)
    for tag, rec in dip_targets.items():
        if tag != player_tag and rec.get("at_war") is True:
            enemies.add(tag)

    allies = set()
    for t in _extract_tag_list(dip.get("allies_in_war")):
        if t != player_tag:
            allies.add(t)
    p_fac = tag_to_faction.get(player_tag)
    if p_fac:
        for m in p_fac.get("members", []):
            if m != player_tag:
                allies.add(m)
    for tag, rec in dip_targets.items():
        if tag != player_tag and rec.get("in_same_faction") is True:
            allies.add(tag)
    if player_tag in overlord_of:
        allies.add(overlord_of[player_tag])
    for sub in subjects_of.get(player_tag, set()):
        allies.add(sub)

    return enemies, allies


def _safe_capitulation_metrics(state_for_cap, target_tag):
    """Run `capitulation_calculator` safely and extract route & surrender metrics."""
    try:
        res = cap_calc.calculate_capitulation_planner(
            state_for_cap,
            params={"target_tag": target_tag},
            game_root=None,
        )
    except Exception as exc:  # pragma: no cover - defensive fallback
        return {
            "available": False,
            "error": str(exc),
            "land_vp_sufficient": None,
            "effective_surrender_limit": None,
            "recommended_strategy": None,
            "avg_route_cost": 0.0,
            "targets_needed_count": 0,
            "faction_war_warning": None,
        }

    if not isinstance(res, dict) or not res.get("available"):
        return {
            "available": False,
            "reason": _dict(res).get("reason"),
            "land_vp_sufficient": None,
            "effective_surrender_limit": None,
            "recommended_strategy": None,
            "avg_route_cost": 0.0,
            "targets_needed_count": 0,
            "faction_war_warning": None,
        }

    cap_targets = _list(res.get("capture_targets"))
    land_vps = _list(res.get("land_reachable_vps"))
    if cap_targets:
        costs = [_as_float(t.get("weighted_cost"), 0.0) or 0.0 for t in cap_targets]
        avg_cost = round(sum(costs) / len(costs), 3)
        targets_needed = len(cap_targets)
    elif land_vps:
        costs = [_as_float(t.get("weighted_cost"), 0.0) or 0.0 for t in land_vps]
        avg_cost = round(sum(costs) / len(costs), 3)
        targets_needed = 0
    else:
        avg_cost = 0.0
        targets_needed = 0

    return {
        "available": True,
        "land_vp_sufficient": res.get("land_vp_sufficient"),
        "effective_surrender_limit": res.get("effective_surrender_limit"),
        "recommended_strategy": res.get("recommended_strategy"),
        "avg_route_cost": avg_cost,
        "targets_needed_count": targets_needed,
        "faction_war_warning": res.get("faction_war_warning"),
    }


def _evaluate_candidate_target(
    tag,
    *,
    player_tag,
    state_for_cap,
    map_stats,
    wl_by_tag,
    dip_targets,
    tag_to_faction,
    overlord_of,
    subjects_of,
    guaranteed_by,
    guarantees_given,
):
    c_stats = map_stats.get(tag) or {
        "province_count": 0,
        "state_count": 0,
        "total_vp": 0.0,
        "port_count": 0,
        "is_coastal": False,
        "is_land_neighbor": False,
        "is_strait_neighbor": False,
        "core_states_gained": 0,
        "core_vp_gained": 0.0,
        "core_share": 0.0,
    }
    live_rec = _dict(wl_by_tag.get(tag))
    dip_rec = _dict(dip_targets.get(tag))

    is_major = _is_major_flag(tag, live_rec, dip_rec)
    ideology = live_rec.get("ideology_group") or dip_rec.get("ideology_group")
    if isinstance(ideology, str):
        ideology = mti.strip_paradox_escapes(ideology).strip() or None

    war_enemies = sorted(set(_extract_tag_list(live_rec.get("war_enemy_tags")) + _extract_tag_list(dip_rec.get("war_enemy_tags"))))
    at_war = bool(live_rec.get("at_war") is True or dip_rec.get("at_war") is True or war_enemies)

    faction = tag_to_faction.get(tag)
    overlord_tag = overlord_of.get(tag)
    guarantors = sorted(guaranteed_by.get(tag, set()))
    guarantees_out = sorted(guarantees_given.get(tag, set()))

    attached_rows = []
    subject_loot_bonus = 0.0
    for sub_tag in sorted(subjects_of.get(tag, set())):
        sub_m = map_stats.get(sub_tag) or {}
        s_states = int(sub_m.get("state_count", 0))
        s_provs = int(sub_m.get("province_count", 0))
        s_vp = float(sub_m.get("total_vp", 0.0))
        s_ports = int(sub_m.get("port_count", 0))
        contrib = round(s_states * 8.0 + s_vp * 1.2 + s_ports * 3.0, 2)
        subject_loot_bonus += contrib
        attached_rows.append(
            {
                "tag": sub_tag,
                "state_count": s_states,
                "province_count": s_provs,
                "total_vp": s_vp,
                "port_count": s_ports,
                "loot_contribution": contrib,
            }
        )
    subject_loot_bonus = round(subject_loot_bonus, 2)

    base_loot = (
        c_stats["state_count"] * 8.0
        + c_stats["total_vp"] * 1.2
        + c_stats["port_count"] * 3.0
    )
    loot_score = round(base_loot * (1.0 + 2.0 * c_stats["core_share"]) + subject_loot_bonus, 2)

    # Diplomatic escalation multiplier
    dip_risk = 1.0
    notes = []
    major_guarantors = [g for g in guarantors if _is_major_flag(g, _dict(wl_by_tag.get(g)), _dict(dip_targets.get(g)))]
    if major_guarantors:
        dip_risk += 1.5
        notes.append(f"Guaranteed by major(s): {', '.join(major_guarantors)} (+1.5 dip risk)")
    elif guarantors:
        dip_risk += 0.5
        notes.append(f"Guaranteed by minor(s): {', '.join(guarantors)} (+0.5 dip risk)")

    player_fac = tag_to_faction.get(player_tag)
    player_fac_key = player_fac["key"] if player_fac else ""
    in_opposing_major_faction = False
    if faction and faction["key"] != player_fac_key:
        fac_majors = [
            m for m in faction.get("members", [])
            if _is_major_flag(m, _dict(wl_by_tag.get(m)), _dict(dip_targets.get(m)))
        ]
        if fac_majors:
            in_opposing_major_faction = True
            dip_risk += 2.5
            notes.append(f"In opposing major faction '{faction['name']}' ({', '.join(fac_majors)}) (+2.5 dip risk)")
        elif len(faction.get("members", [])) >= 2:
            dip_risk += 1.0
            notes.append(f"In opposing minor faction '{faction['name']}' (+1.0 dip risk)")

    if overlord_tag:
        ov_major = _is_major_flag(overlord_tag, _dict(wl_by_tag.get(overlord_tag)), _dict(dip_targets.get(overlord_tag)))
        if ov_major:
            dip_risk += 1.0
            notes.append(f"Subject of major overlord {overlord_tag} (+1.0 dip risk)")
        else:
            dip_risk += 0.5
            notes.append(f"Subject of overlord {overlord_tag} (+0.5 dip risk)")

    dip_risk = round(dip_risk, 2)

    # Capitulation & military difficulty
    cap_info = _safe_capitulation_metrics(state_for_cap, tag)
    land_vp_ok = cap_info.get("land_vp_sufficient")
    route_cost_factor = round(min(3.0, float(cap_info.get("avg_route_cost") or 0.0) * 0.25), 3)
    military_difficulty = 1.0 + route_cost_factor
    if is_major:
        military_difficulty += 0.5
        notes.append("Target is a major power (+0.5 mil difficulty)")
    if land_vp_ok is False:
        military_difficulty += 2.5
        notes.append("Land VPs insufficient for capitulation; naval invasion required (+2.5 mil difficulty)")
    military_difficulty = round(military_difficulty, 3)

    if c_stats["core_states_gained"] > 0:
        notes.append(
            f"Reclaims {c_stats['core_states_gained']} own-core state(s) / {c_stats['core_vp_gained']} VP (up to 3.0x loot weight)"
        )
    if subject_loot_bonus > 0:
        notes.append(
            f"Overlord annexation brings {len(attached_rows)} subject(s) (+{subject_loot_bonus} loot bonus)"
        )

    net_roi_score = round(loot_score / max(0.01, dip_risk * military_difficulty), 2)

    if land_vp_ok is False:
        verdict = "requires_naval_invasion"
    elif dip_risk >= 2.5 or in_opposing_major_faction:
        verdict = "high_escalation_risk"
    elif c_stats["core_states_gained"] > 0 and c_stats["core_share"] >= 0.25:
        verdict = "high_value_core_reclaim"
    elif dip_risk <= 1.2 and net_roi_score >= 25.0:
        verdict = "prime_early_target"
    else:
        verdict = "opportunistic_target"

    return {
        "tag": tag,
        "is_major": is_major,
        "ideology_group": ideology,
        "is_land_neighbor": c_stats["is_land_neighbor"],
        "is_coastal": c_stats["is_coastal"],
        "at_war": at_war,
        "war_enemy_tags": war_enemies,
        "province_count": c_stats["province_count"],
        "state_count": c_stats["state_count"],
        "total_vp": c_stats["total_vp"],
        "port_count": c_stats["port_count"],
        "core_states_gained": c_stats["core_states_gained"],
        "core_vp_gained": c_stats["core_vp_gained"],
        "core_share": c_stats["core_share"],
        "faction": faction,
        "overlord_tag": overlord_tag,
        "subjects_attached": attached_rows,
        "subject_loot_bonus": subject_loot_bonus,
        "guaranteed_by": guarantors,
        "guarantees_given": guarantees_out,
        "capitulation": cap_info,
        "loot_score": loot_score,
        "diplomatic_risk_mult": dip_risk,
        "military_difficulty": military_difficulty,
        "net_roi_score": net_roi_score,
        "verdict": verdict,
        "notes": notes,
    }


def _find_faction_chain_opportunities(factions, player_faction_key, map_stats, wl_by_tag, dip_targets, eval_by_tag):
    """Identify factions >=2 members where knocking out the leader/weakest major collapses minors."""
    out = []
    for fid, fac in sorted(factions.items()):
        if fid == player_faction_key:
            continue
        members = fac.get("members", [])
        if len(members) < 2:
            continue
        majors = [m for m in members if _is_major_flag(m, _dict(wl_by_tag.get(m)), _dict(dip_targets.get(m)))]
        minors = [m for m in members if m not in majors]
        if not majors or not minors:
            continue

        def _major_sort_key(m):
            ev = eval_by_tag.get(m)
            diff = ev["military_difficulty"] if ev else 999.0
            vp = (map_stats.get(m) or {}).get("total_vp", 0.0)
            return (diff, vp, 0 if m == fac.get("leader_tag") else 1, m)

        snipe_major = min(majors, key=_major_sort_key)
        bonus_vp = round(sum((map_stats.get(m) or {}).get("total_vp", 0.0) for m in minors), 1)
        bonus_states = sum(int((map_stats.get(m) or {}).get("state_count", 0)) for m in minors)
        single_knockout = len(majors) == 1
        out.append(
            {
                "opportunity_type": "faction_major_snipe",
                "faction_key": fac["key"],
                "faction_name": fac["name"],
                "leader_tag": fac["leader_tag"],
                "target_major_tag": snipe_major,
                "all_majors": majors,
                "minors_knocked_out": minors,
                "member_count": len(members),
                "single_major_knockout": single_knockout,
                "bonus_vp_from_minors": bonus_vp,
                "bonus_states_from_minors": bonus_states,
                "summary": (
                    f"Capitulating {snipe_major} ({fac['name']}) knocks out {len(minors)} minor(s) "
                    f"[{', '.join(minors)}] at the peace conference (+{bonus_states} states / +{bonus_vp} VP)."
                    if single_knockout
                    else f"Faction '{fac['name']}' requires all {len(majors)} major(s) [{', '.join(majors)}] "
                    f"to capitulate (weakest/primary: {snipe_major}) to knock out {len(minors)} minor(s)."
                ),
            }
        )
    out.sort(key=lambda x: (not x["single_major_knockout"], -x["bonus_states_from_minors"], -x["bonus_vp_from_minors"], x["faction_key"]))
    return out


def _find_guarantee_bait_opportunities(
    guaranteed_by, player_tag, allies, enemies, map_stats, wl_by_tag, dip_targets, tag_to_faction
):
    """Identify minor/weaker guaranteed targets that pull in a guarantor cleanly."""
    out = []
    seen = set()
    for minor_tag, guarantors in sorted(guaranteed_by.items()):
        if minor_tag == player_tag or minor_tag in allies or minor_tag in enemies:
            continue
        minor_is_major = _is_major_flag(minor_tag, _dict(wl_by_tag.get(minor_tag)), _dict(dip_targets.get(minor_tag)))
        minor_fac = tag_to_faction.get(minor_tag)
        minor_vp = float((map_stats.get(minor_tag) or {}).get("total_vp", 0.0))
        minor_land_nbr = bool((map_stats.get(minor_tag) or {}).get("is_land_neighbor"))

        for g_tag in sorted(guarantors):
            if g_tag == player_tag or g_tag in allies:
                continue
            if (minor_tag, g_tag) in seen:
                continue
            seen.add((minor_tag, g_tag))
            g_is_major = _is_major_flag(g_tag, _dict(wl_by_tag.get(g_tag)), _dict(dip_targets.get(g_tag)))
            g_vp = float((map_stats.get(g_tag) or {}).get("total_vp", 0.0))
            if minor_is_major and not g_is_major:
                continue
            if minor_is_major and g_vp <= minor_vp:
                continue
            g_fac = tag_to_faction.get(g_tag)
            g_land_nbr = bool((map_stats.get(g_tag) or {}).get("is_land_neighbor"))
            clean_no_coalition = (g_fac is None and minor_fac is None)
            out.append(
                {
                    "opportunity_type": "guarantee_bait",
                    "bait_target_tag": minor_tag,
                    "guarantor_tag": g_tag,
                    "guarantor_is_major": g_is_major,
                    "guarantor_faction": g_fac["name"] if g_fac else None,
                    "clean_1v2_without_coalition": clean_no_coalition,
                    "bait_target_is_land_neighbor": minor_land_nbr,
                    "guarantor_is_land_neighbor": g_land_nbr,
                    "summary": (
                        f"Declaring on {minor_tag} pulls in guarantor {g_tag} cleanly without a third-party faction coalition."
                        if clean_no_coalition
                        else f"Declaring on {minor_tag} pulls in guarantor {g_tag} (faction: {(g_fac or minor_fac)['name']})."
                    ),
                }
            )
    out.sort(
        key=lambda x: (
            not x["clean_1v2_without_coalition"],
            not x["bait_target_is_land_neighbor"],
            not x["guarantor_is_major"],
            x["bait_target_tag"],
            x["guarantor_tag"],
        )
    )
    return out


def _build_multi_justify_windows(ranked_targets, justify_base_days, current_wt_pct):
    """Compute staggered parallel justification timing for top 2 unaligned/unguaranteed targets."""
    eligible = [t for t in ranked_targets if t["diplomatic_risk_mult"] <= 1.2]
    if len(eligible) < 2:
        return []

    t1, t2 = eligible[0], eligible[1]
    j1_days = max(1, int(justify_base_days))
    j2_days = int(j1_days * 1.5)
    stagger_offset = j2_days - j1_days

    daily_pp = float(hoi4_defines.DEFAULT_DEFINES.get("BASE_GENERATE_WARGOAL_DAILY_PP", 0.2))
    pp_1 = round(j1_days * daily_pp, 1)
    pp_2 = round(j2_days * daily_pp, 1)
    total_pp = round(pp_1 + pp_2, 1)
    safe_below_25 = (current_wt_pct < DEMOCRATIC_GUARANTEE_WT_THRESHOLD) if current_wt_pct is not None else None

    return [
        {
            "targets": [t1["tag"], t2["tag"]],
            "first_to_start": t2["tag"],
            "second_to_start": t1["tag"],
            "justify_1_days": j1_days,
            "justify_2_days": j2_days,
            "stagger_start_offset_days": stagger_offset,
            "simultaneous_completion_day": j2_days,
            "target_1_pp_cost": pp_1,
            "target_2_pp_cost": pp_2,
            "estimated_pp_cost": total_pp,
            "world_tension_threshold_pct": DEMOCRATIC_GUARANTEE_WT_THRESHOLD,
            "current_world_tension_pct": current_wt_pct,
            "safe_below_25_wt": safe_below_25,
            "note": (
                f"Start {t2['tag']} justification first ({j2_days}d concurrent penalty), wait {stagger_offset}d, "
                f"then start {t1['tag']} ({j1_days}d) so both wargoals complete on day {j2_days} before "
                f"25% World Tension democratic guarantees can lock the second target."
            ),
        }
    ]


def calculate_early_war_roi_planner(state, *, params=None, game_root=None):
    """Rank early expansion targets & legal diplomatic chain opportunities purely from live runtime RAM."""
    del game_root  # Never scan disk files; strictly live runtime memory.
    st = _dict(state)
    p = _dict(params)

    map_obj = st.get("map")
    if (
        not isinstance(map_obj, dict)
        or map_obj.get("available") is False
        or not isinstance(map_obj.get("provinces"), list)
        or not map_obj.get("provinces")
    ):
        return {
            "available": False,
            "reason": "RUNTIME_MAP_UNAVAILABLE",
            "data_source": "live_runtime_memory",
        }

    state_for_cap = st if map_obj.get("available") is True else {**st, "map": {**map_obj, "available": True}}

    include_overseas = bool(p.get("include_overseas", False))
    max_targets = max(1, _as_int(p.get("max_targets"), 8) or 8)
    justify_base_days = max(1, _as_int(p.get("justify_base_days"), 250) or 250)

    raw_wt = _as_float(p.get("current_world_tension_pct"), None)
    current_wt_pct = round(max(0.0, min(100.0, raw_wt)), 2) if raw_wt is not None else None
    if current_wt_pct is None:
        wt_note = (
            "current_world_tension_pct is unknown (unread from live memory); "
            "democratic nations begin guaranteeing targets once World Tension reaches 25%."
        )
    elif current_wt_pct < DEMOCRATIC_GUARANTEE_WT_THRESHOLD:
        wt_note = (
            f"World Tension {current_wt_pct}% is below the 25% democratic guarantee threshold; "
            "multi-justify stagger window is open."
        )
    else:
        wt_note = (
            f"World Tension {current_wt_pct}% is at/above the 25% democratic guarantee threshold; "
            "democracies may guarantee unaligned targets as soon as justification begins."
        )

    wl_by_tag = _extract_world_live_by_tag(st)
    dip = _dict(_dict(st.get("politics")).get("diplomacy"))
    dip_targets = _extract_dip_targets(dip)
    player_tag, player_cid, cid_to_tag, _ = _resolve_player_identity(st, map_obj, wl_by_tag, dip_targets)

    factions, tag_to_faction = _build_faction_index(wl_by_tag, dip, dip_targets, player_tag)
    map_stats, _ = _extract_map_country_stats(map_obj, player_tag, player_cid, cid_to_tag)
    guaranteed_by, guarantees_given = _build_guarantees_maps(wl_by_tag, dip, dip_targets, player_tag)
    overlord_of, subjects_of = _build_overlord_and_subjects(wl_by_tag, dip, dip_targets, player_tag)
    enemies, allies = _build_enemy_and_ally_sets(
        st, wl_by_tag, dip, dip_targets, tag_to_faction, overlord_of, subjects_of, player_tag
    )

    explicit_candidates = _extract_tag_list(p.get("candidate_tags"))
    if explicit_candidates:
        candidates = [t for t in explicit_candidates if t != player_tag]
    else:
        candidates = []
        for tag, c_stat in sorted(map_stats.items()):
            if tag == player_tag or tag in allies or tag in enemies:
                continue
            if overlord_of.get(tag) == player_tag or overlord_of.get(player_tag) == tag:
                continue
            if c_stat["is_land_neighbor"] or (include_overseas and (c_stat["is_coastal"] or c_stat["port_count"] > 0)):
                candidates.append(tag)

    evaluations = [
        _evaluate_candidate_target(
            tag,
            player_tag=player_tag,
            state_for_cap=state_for_cap,
            map_stats=map_stats,
            wl_by_tag=wl_by_tag,
            dip_targets=dip_targets,
            tag_to_faction=tag_to_faction,
            overlord_of=overlord_of,
            subjects_of=subjects_of,
            guaranteed_by=guaranteed_by,
            guarantees_given=guarantees_given,
        )
        for tag in candidates
    ]
    evaluations.sort(key=lambda r: (-r["net_roi_score"], -r["loot_score"], -r["core_states_gained"], r["tag"]))
    ranked_targets = evaluations[:max_targets]
    for idx, row in enumerate(ranked_targets, start=1):
        row["rank"] = idx

    eval_by_tag = {row["tag"]: row for row in evaluations}
    player_fac = tag_to_faction.get(player_tag)
    player_fac_key = player_fac["key"] if player_fac else ""

    faction_chains = _find_faction_chain_opportunities(
        factions, player_fac_key, map_stats, wl_by_tag, dip_targets, eval_by_tag
    )
    guarantee_baits = _find_guarantee_bait_opportunities(
        guaranteed_by, player_tag, allies, enemies, map_stats, wl_by_tag, dip_targets, tag_to_faction
    )
    multi_justify = _build_multi_justify_windows(ranked_targets, justify_base_days, current_wt_pct)

    # Active Guarantee-Baiting PP-Drain Math (at >=25% WT, ENG/FRA spend 25 PP per guarantee; 2nd/3rd escalate 50/75 PP)
    guarantor_drain_plan = []
    for gtag in ("ENG", "FRA"):
        gw = wl_by_tag.get(gtag)
        if isinstance(gw, dict) and gtag != player_tag and gtag not in allies:
            g_pp_raw = gw.get("political_power_raw")
            g_pp = round(float(g_pp_raw) / 100000.0, 1) if isinstance(g_pp_raw, (int, float)) else None
            if g_pp is not None:
                # Guarantee costs: 25, 50, 75, 100... cumulative drains PP quickly
                rem_pp = max(0.0, g_pp)
                dummies = 0
                step_cost = 25.0
                while rem_pp >= step_cost and dummies < 6:
                    rem_pp -= step_cost
                    dummies += 1
                    step_cost += 25.0
                guarantor_drain_plan.append({
                    "guarantor_tag": gtag,
                    "live_pp": g_pp,
                    "dummy_justifications_to_drain": dummies,
                    "note": f"{gtag} has {g_pp:.0f} PP (~{dummies} guarantee(s) affordable); >25% WT dummy justifications can exhaust {gtag} PP before justifying the real target.",
                })

    top_target = ranked_targets[0] if ranked_targets else None
    if top_target:
        headline = (
            f"{player_tag} top early target: {top_target['tag']} "
            f"(ROI={top_target['net_roi_score']}, verdict={top_target['verdict']}, "
            f"loot={top_target['loot_score']}, dip_risk={top_target['diplomatic_risk_mult']}x)."
        )
    else:
        headline = f"{player_tag}: no eligible early war expansion candidates found in live map."

    return {
        "available": True,
        "data_source": "live_runtime_memory",
        "player_tag": player_tag,
        "player_faction": player_fac["name"] if player_fac else None,
        "current_world_tension_pct": current_wt_pct,
        "world_tension_note": wt_note,
        "include_overseas": include_overseas,
        "justify_base_days": justify_base_days,
        "candidate_count": len(evaluations),
        "targets": ranked_targets,
        "top_target": top_target,
        "faction_chain_opportunities": faction_chains,
        "guarantee_bait_opportunities": guarantee_baits,
        **({"guarantor_pp_drain_plan": guarantor_drain_plan} if guarantor_drain_plan else {}),
        "multi_justify_windows": multi_justify,
        "mechanic_notes": [ORDER_66_EXILE_NOTE, wt_note],
        "summary_headline": headline,
    }

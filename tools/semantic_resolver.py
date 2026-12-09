"""Semantic alias resolver for HOI4-Agent-Bridge decisions.

Resolves human-readable keys, tags, localized titles, and time/preset aliases
strictly against live observed `state` catalogs into exact native integer IDs.
Pure Python 3 stdlib; never fabricates IDs and never mutates `raw_decision`.
"""

import re

_RE_DAYS = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*d(?:ays?)?\s*$", re.IGNORECASE)
_RE_HOURS = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*h(?:ours?|rs?)?\s*$", re.IGNORECASE)
_RE_DIGITS = re.compile(r"^\s*(\d+)\s*$")
_RE_STATE_LOC_KEY = re.compile(r"^STATE_(\d+)$", re.IGNORECASE)

_CONSTRUCTION_BUILDING_ALIASES = {
    "civ": "industrial_complex",
    "civilian": "industrial_complex",
    "civilian_factory": "industrial_complex",
    "civilian_factories": "industrial_complex",
    "ic": "industrial_complex",
    "industrial_complex": "industrial_complex",
    "mil": "arms_factory",
    "military": "arms_factory",
    "military_factory": "arms_factory",
    "military_factories": "arms_factory",
    "arms_factory": "arms_factory",
    "infra": "infrastructure",
    "infrastructure": "infrastructure",
    "dockyard": "dockyard",
    "dockyards": "dockyard",
    "naval_dockyard": "dockyard",
    "refinery": "synthetic_refinery",
    "synth": "synthetic_refinery",
    "synthetic": "synthetic_refinery",
    "synthetic_refinery": "synthetic_refinery",
    "fuel_silo": "fuel_silo",
    "silo": "fuel_silo",
    "silos": "fuel_silo",
    "air_base": "air_base",
    "airbase": "air_base",
    "anti_air": "anti_air_building",
    "aa": "anti_air_building",
    "antiair": "anti_air_building",
    "anti_air_building": "anti_air_building",
    "radar": "radar_station",
    "radar_station": "radar_station",
    "rocket": "rocket_site",
    "rocket_site": "rocket_site",
    "nuclear": "nuclear_reactor",
    "reactor": "nuclear_reactor",
    "nuclear_reactor": "nuclear_reactor",
}

_AREA_DEFENSE_PRESETS = {
    "ports_vp": 6,
    "ports_coast_vp": 70,
    "ports": 4,
    "vp": 2,
    "coast": 64,
    "all": 70,
}

_DIPLOMACY_COUNTRY_PARAM_OPS = frozenset({
    "diplomacy.declaration_options",
    "diplomacy.declare_war",
    "diplomacy.justification_options",
    "diplomacy.justify_state",
    "diplomacy.cancel_justification",
    "diplomacy.improve_relations",
    "diplomacy.stop_improving",
    "diplomacy.request_military_access",
    "diplomacy.call_ally",
    "diplomacy.send_attache",
    "diplomacy.request_market_access",
    "diplomacy.request_lend_lease",
})


def _is_int(val):
    return isinstance(val, int) and not isinstance(val, bool)


def _is_num(val):
    return isinstance(val, (int, float)) and not isinstance(val, bool)


def _loc_entries(state):
    loc = state.get("localization") if isinstance(state, dict) else None
    entries = loc.get("entries") if isinstance(loc, dict) else None
    return entries if isinstance(entries, dict) else {}


def _build_loc_index(loc_entries):
    low_map = {}
    for k, v in loc_entries.items():
        if isinstance(k, str) and isinstance(v, str) and v.strip():
            low_map.setdefault(k.lower(), v.strip())
    return loc_entries, low_map


def _loc_get(loc_idx, key):
    if not isinstance(key, str) or not key.strip():
        return None
    raw_map, low_map = loc_idx
    val = raw_map.get(key)
    if isinstance(val, str) and val.strip():
        return val.strip()
    return low_map.get(key.lower())


def _merge_candidates(entries):
    """Merge candidate dicts by `resolved_id` while preserving insertion order."""
    by_id = {}
    ordered = []
    for item in entries:
        rid = item.get("id")
        if not _is_int(rid):
            continue
        existing = by_id.get(rid)
        if existing is None:
            rec = {
                "id": rid,
                "keys": [],
                "titles": [],
                "preferred": bool(item.get("preferred", False)),
                "label": item.get("label") or "",
            }
            by_id[rid] = rec
            ordered.append(rec)
        else:
            rec = existing
            if item.get("preferred"):
                rec["preferred"] = True
            if not rec["label"] and item.get("label"):
                rec["label"] = item["label"]
        for k in item.get("keys") or ():
            if isinstance(k, str):
                ks = k.strip()
                if ks and ks not in rec["keys"]:
                    rec["keys"].append(ks)
        for t in item.get("titles") or ():
            if isinstance(t, str):
                ts = t.strip()
                if ts and ts not in rec["titles"]:
                    rec["titles"].append(ts)
        if not rec["label"]:
            rec["label"] = (rec["titles"] or rec["keys"] or [str(rid)])[0]
    return ordered


def _format_candidate(rec):
    key = rec["keys"][0] if rec["keys"] else None
    title = rec["titles"][0] if rec["titles"] else None
    if key and title and title.lower() != key.lower():
        return f"{rec['id']}:{key} ({title})"
    if key:
        return f"{rec['id']}:{key}"
    if title:
        return f"{rec['id']}:{title}"
    return str(rec["id"])


def _sample_candidates(candidates, limit=5):
    preferred = [c for c in candidates if c["preferred"]]
    others = [c for c in candidates if not c["preferred"]]
    ordered = preferred + others
    return [_format_candidate(c) for c in ordered[:limit]]


def _resolve_from_catalog(op, field, raw_val, candidates):
    """Resolve a string query against a merged live candidate catalog."""
    q = str(raw_val).strip()
    if not q:
        raise ValueError(
            f"SEMANTIC_RESOLVE_NOT_FOUND:{op}:{field}:{raw_val}:candidates={_sample_candidates(candidates)}"
        )

    q_low = q.lower()
    tiers = (
        [c for c in candidates if any(k == q for k in c["keys"])],
        [c for c in candidates if any(k.lower() == q_low for k in c["keys"])],
        [c for c in candidates if any(t.lower() == q_low for t in c["titles"])],
        [
            c for c in candidates
            if any(q_low in k.lower() for k in c["keys"])
            or any(q_low in t.lower() for t in c["titles"])
        ],
    )

    for tier_matches in tiers:
        if not tier_matches:
            continue
        pref_matches = [c for c in tier_matches if c["preferred"]]
        picked = pref_matches if pref_matches else tier_matches
        if len(picked) == 1:
            rec = picked[0]
            return rec["id"], rec["label"]
        matches_fmt = [_format_candidate(c) for c in picked[:8]]
        raise ValueError(
            f"SEMANTIC_RESOLVE_AMBIGUOUS:{op}:{field}:{raw_val}:matches={matches_fmt}"
        )

    if _RE_DIGITS.fullmatch(q):
        val = int(q)
        return val, q

    raise ValueError(
        f"SEMANTIC_RESOLVE_NOT_FOUND:{op}:{field}:{raw_val}:candidates={_sample_candidates(candidates)}"
    )


def _focus_candidates(state, loc_idx):
    cands = ((state.get("focus") or {}).get("candidates")) or []
    raw = []
    for c in cands:
        if not isinstance(c, dict) or not _is_int(c.get("focus")):
            continue
        name = c.get("name")
        title = c.get("title") or _loc_get(loc_idx, name)
        raw.append({
            "id": c["focus"],
            "keys": [name] if isinstance(name, str) else [],
            "titles": [title] if isinstance(title, str) else [],
            "preferred": c.get("selectable_now") is True,
            "label": title or name or str(c["focus"]),
        })
    return _merge_candidates(raw)


def _research_candidates(state, loc_idx):
    cands = ((state.get("research") or {}).get("candidates")) or []
    raw = []
    for c in cands:
        if not isinstance(c, dict) or not _is_int(c.get("id")):
            continue
        name = c.get("name")
        title = c.get("title") or _loc_get(loc_idx, name)
        raw.append({
            "id": c["id"],
            "keys": [name] if isinstance(name, str) else [],
            "titles": [title] if isinstance(title, str) else [],
            "preferred": c.get("native_start_check_passed", True) is True,
            "label": title or name or str(c["id"]),
        })
    return _merge_candidates(raw)


def _state_candidates(state, loc_idx, *, include_map_states=False):
    raw = []
    con_locs = ((state.get("construction") or {}).get("locations")) or []
    for loc in con_locs:
        if not isinstance(loc, dict) or not _is_int(loc.get("id")):
            continue
        sid = loc["id"]
        di = loc.get("decision_info") if isinstance(loc.get("decision_info"), dict) else {}
        keys = [f"STATE_{sid}"]
        titles = []
        for nm in (loc.get("name"), loc.get("state_name"), di.get("state_name"), _loc_get(loc_idx, f"STATE_{sid}")):
            if isinstance(nm, str) and nm.strip():
                titles.append(nm.strip())
                if nm.strip() not in keys:
                    keys.append(nm.strip())
        raw.append({
            "id": sid,
            "keys": keys,
            "titles": titles,
            "preferred": bool(loc.get("can_queue_civilian") or loc.get("can_queue_military") or loc.get("can_queue_types")),
            "label": titles[0] if titles else f"STATE_{sid}",
        })

    if include_map_states:
        mp = state.get("map") if isinstance(state.get("map"), dict) else {}
        map_states = mp.get("states")
        if isinstance(map_states, dict):
            for k, v in map_states.items():
                if isinstance(v, dict):
                    sid = v.get("id") if _is_int(v.get("id")) else (int(k) if str(k).isdigit() else None)
                    sname = v.get("name") or v.get("state_name")
                else:
                    sid = int(k) if str(k).isdigit() else None
                    sname = v if isinstance(v, str) else None
                if not _is_int(sid):
                    continue
                loc_t = _loc_get(loc_idx, f"STATE_{sid}")
                titles = [x for x in (sname, loc_t) if isinstance(x, str) and x.strip()]
                raw.append({
                    "id": sid,
                    "keys": [f"STATE_{sid}"] + titles,
                    "titles": titles,
                    "preferred": False,
                    "label": titles[0] if titles else f"STATE_{sid}",
                })
        elif isinstance(map_states, list):
            for st_row in map_states:
                if not isinstance(st_row, dict):
                    continue
                sid = st_row.get("id") if _is_int(st_row.get("id")) else st_row.get("state_id")
                if not _is_int(sid):
                    continue
                sname = st_row.get("name") or st_row.get("state_name")
                loc_t = _loc_get(loc_idx, f"STATE_{sid}")
                titles = [x for x in (sname, loc_t) if isinstance(x, str) and x.strip()]
                raw.append({
                    "id": sid,
                    "keys": [f"STATE_{sid}"] + titles,
                    "titles": titles,
                    "preferred": False,
                    "label": titles[0] if titles else f"STATE_{sid}",
                })
        for prov in (mp.get("provinces") or []):
            if isinstance(prov, dict) and _is_int(prov.get("s")):
                sid = prov["s"]
                loc_t = _loc_get(loc_idx, f"STATE_{sid}")
                titles = [loc_t] if loc_t else []
                raw.append({
                    "id": sid,
                    "keys": [f"STATE_{sid}"] + titles,
                    "titles": titles,
                    "preferred": False,
                    "label": loc_t or f"STATE_{sid}",
                })
        for k, v in _loc_entries(state).items():
            if not isinstance(k, str) or not isinstance(v, str) or not v.strip():
                continue
            m = _RE_STATE_LOC_KEY.fullmatch(k.strip())
            if m:
                sid = int(m.group(1))
                raw.append({
                    "id": sid,
                    "keys": [k.strip()],
                    "titles": [v.strip()],
                    "preferred": False,
                    "label": v.strip(),
                })
    return _merge_candidates(raw)


def _building_type_candidates(state, loc_idx):
    con = state.get("construction") if isinstance(state.get("construction"), dict) else {}
    raw = []
    btypes = con.get("building_types")
    if isinstance(btypes, dict):
        for name, tok in btypes.items():
            if isinstance(name, str) and _is_int(tok):
                title = _loc_get(loc_idx, name)
                raw.append({
                    "id": tok,
                    "keys": [name],
                    "titles": [title] if title else [],
                    "preferred": True,
                    "label": name,
                })
    civ_t = con.get("civilian_type")
    if _is_int(civ_t):
        raw.append({
            "id": civ_t,
            "keys": ["industrial_complex"],
            "titles": [t for t in (_loc_get(loc_idx, "industrial_complex"),) if t],
            "preferred": True,
            "label": "industrial_complex",
        })
    mil_t = con.get("military_type")
    if _is_int(mil_t):
        raw.append({
            "id": mil_t,
            "keys": ["arms_factory"],
            "titles": [t for t in (_loc_get(loc_idx, "arms_factory"),) if t],
            "preferred": True,
            "label": "arms_factory",
        })
    return _merge_candidates(raw)


def _resolve_building_type(state, loc_idx, raw_val):
    candidates = _building_type_candidates(state, loc_idx)
    q = str(raw_val).strip()
    if not q:
        raise ValueError(
            f"SEMANTIC_RESOLVE_NOT_FOUND:construction.queue:secondary:{raw_val}:candidates={_sample_candidates(candidates)}"
        )
    alias_norm = re.sub(r"[\s\-]+", "_", q.lower())
    canonical = _CONSTRUCTION_BUILDING_ALIASES.get(alias_norm)
    if canonical:
        for c in candidates:
            if any(k.lower() == canonical for k in c["keys"]):
                return c["id"], c["label"]
    return _resolve_from_catalog("construction.queue", "secondary", raw_val, candidates)


def _equipment_choice_candidates(state, loc_idx):
    choices = ((state.get("production") or {}).get("equipment_choices")) or []
    raw = []
    for c in choices:
        if not isinstance(c, dict):
            continue
        eid = c.get("equipment")
        if not _is_int(eid):
            eid = c.get("id") if _is_int(c.get("id")) else c.get("index")
        if not _is_int(eid):
            continue
        keys = [
            k for k in (c.get("equipment_key"), c.get("name"), c.get("equipment_name"))
            if isinstance(k, str) and k.strip()
        ]
        titles = []
        for k in keys:
            t = _loc_get(loc_idx, k)
            if t:
                titles.append(t)
        if isinstance(c.get("title"), str) and c["title"].strip():
            titles.append(c["title"].strip())
        mil_sup = c.get("military_line_supported", c.get("mil_supported", True)) is True
        raw.append({
            "id": eid,
            "keys": keys,
            "titles": titles,
            "preferred": mil_sup,
            "label": (titles or keys or [str(eid)])[0],
        })
    return _merge_candidates(raw)


def _production_line_candidates(state, loc_idx):
    lines = ((state.get("production") or {}).get("lines")) or []
    raw = []
    for ln in lines:
        if not isinstance(ln, dict):
            continue
        lid = ln.get("line") if _is_int(ln.get("line")) else ln.get("index")
        if not _is_int(lid):
            continue
        keys = [
            k for k in (ln.get("equipment"), ln.get("name"), ln.get("equipment_name"))
            if isinstance(k, str) and k.strip()
        ]
        titles = []
        for k in keys:
            t = _loc_get(loc_idx, k)
            if t:
                titles.append(t)
        if isinstance(ln.get("title"), str) and ln["title"].strip():
            titles.append(ln["title"].strip())
        raw.append({
            "id": lid,
            "keys": keys,
            "titles": titles,
            "preferred": True,
            "label": (titles or keys or [str(lid)])[0],
        })
    return _merge_candidates(raw)


def _law_candidates(state, loc_idx):
    laws = ((state.get("politics") or {}).get("laws")) or []
    raw = []
    for lw in laws:
        if not isinstance(lw, dict) or not _is_int(lw.get("id")):
            continue
        keys = [k for k in (lw.get("name"), lw.get("key")) if isinstance(k, str) and k.strip()]
        titles = []
        for k in keys:
            t = _loc_get(loc_idx, k)
            if t:
                titles.append(t)
        if isinstance(lw.get("title"), str) and lw["title"].strip():
            titles.append(lw["title"].strip())
        raw.append({
            "id": lw["id"],
            "keys": keys,
            "titles": titles,
            "preferred": lw.get("can_select") is True and not lw.get("installed"),
            "label": (titles or keys or [str(lw["id"])])[0],
        })
    return _merge_candidates(raw)


def _advisor_candidates(state, loc_idx):
    cands = (((state.get("politics") or {}).get("advisors") or {}).get("candidates")) or []
    raw = []
    for c in cands:
        if not isinstance(c, dict) or not _is_int(c.get("id")):
            continue
        keys = [k for k in (c.get("name"), c.get("key")) if isinstance(k, str) and k.strip()]
        titles = []
        for k in keys:
            t = _loc_get(loc_idx, k)
            if t:
                titles.append(t)
        if isinstance(c.get("title"), str) and c["title"].strip():
            titles.append(c["title"].strip())
        raw.append({
            "id": c["id"],
            "keys": keys,
            "titles": titles,
            "preferred": c.get("can_appoint") is True and not c.get("installed"),
            "label": (titles or keys or [str(c["id"])])[0],
        })
    return _merge_candidates(raw)


def _idea_candidates(state, loc_idx, *, prefer_installed=False):
    ideas = ((state.get("politics") or {}).get("ideas")) or []
    raw = []
    for it in ideas:
        if not isinstance(it, dict) or not _is_int(it.get("id")):
            continue
        keys = [k for k in (it.get("key"), it.get("name")) if isinstance(k, str) and k.strip()]
        titles = []
        for k in keys:
            t = _loc_get(loc_idx, k)
            if t:
                titles.append(t)
        if isinstance(it.get("title"), str) and it["title"].strip():
            titles.append(it["title"].strip())
        if prefer_installed:
            pref = it.get("installed") is True
        else:
            pref = it.get("can_select") is True and not it.get("installed")
        raw.append({
            "id": it["id"],
            "keys": keys,
            "titles": titles,
            "preferred": pref,
            "label": (titles or keys or [str(it["id"])])[0],
        })
    return _merge_candidates(raw)


def _decision_candidates(state, loc_idx):
    decs = (((state.get("politics") or {}).get("decisions") or {}).get("decisions")) or []
    raw = []
    for d in decs:
        if not isinstance(d, dict) or not _is_int(d.get("id")):
            continue
        keys = [k for k in (d.get("key"), d.get("name")) if isinstance(k, str) and k.strip()]
        titles = []
        for k in keys:
            t = _loc_get(loc_idx, k)
            if t:
                titles.append(t)
        if isinstance(d.get("title"), str) and d["title"].strip():
            titles.append(d["title"].strip())
        raw.append({
            "id": d["id"],
            "keys": keys,
            "titles": titles,
            "preferred": d.get("can_select") is True,
            "label": (titles or keys or [str(d["id"])])[0],
        })
    return _merge_candidates(raw)


def _lend_lease_archetype_candidates(state, loc_idx):
    archs = ((state.get("market") or {}).get("lend_lease_archetypes")) or []
    raw = []
    for item in archs:
        if not isinstance(item, dict) or not _is_int(item.get("index")):
            continue
        key = str(item.get("key") or "").strip()
        if not key:
            continue
        titles = []
        loc_t = _loc_get(loc_idx, key)
        if loc_t:
            titles.append(loc_t)
        raw.append({
            "id": item["index"],
            "keys": [key],
            "titles": titles,
            "preferred": True,
            "label": key,
        })
    return _merge_candidates(raw)


def _country_candidates(state, loc_idx, *, role="target"):
    """Build country catalog from diplomacy targets, callable_allies, and map.countries."""
    dip = ((state.get("politics") or {}).get("diplomacy")) or {}
    raw = []

    def _add(cid, tag=None, name=None, preferred=False):
        if not _is_int(cid):
            return
        keys = [tag.strip()] if isinstance(tag, str) and tag.strip() else []
        titles = []
        if isinstance(name, str) and name.strip():
            titles.append(name.strip())
        if keys:
            loc_name = _loc_get(loc_idx, keys[0])
            if loc_name:
                titles.append(loc_name)
        raw.append({
            "id": cid,
            "keys": keys,
            "titles": titles,
            "preferred": preferred,
            "label": keys[0] if keys else (titles[0] if titles else str(cid)),
        })

    for row in (dip.get("callable_allies") or []):
        if not isinstance(row, dict):
            continue
        if role == "enemy":
            _add(row.get("enemy_country_id"), row.get("enemy_tag"), row.get("enemy_name"), preferred=True)
        else:
            _add(row.get("ally_country_id"), row.get("ally_tag"), row.get("ally_name"), preferred=(role == "ally"))
            _add(row.get("enemy_country_id"), row.get("enemy_tag"), row.get("enemy_name"), preferred=False)

    for row in (dip.get("war_opponents") or []):
        if isinstance(row, dict):
            _add(row.get("country_id"), row.get("tag"), row.get("name"), preferred=(role == "enemy"))

    for row in (dip.get("targets") or []):
        if isinstance(row, dict):
            pref = row.get("at_war") is True if role == "enemy" else True
            _add(row.get("country_id"), row.get("tag"), row.get("name"), preferred=pref)

    for row in ((dip.get("military_access") or {}).get("targets") or []):
        if isinstance(row, dict):
            _add(row.get("country_id"), row.get("tag"), row.get("name"), preferred=False)

    mp_countries = ((state.get("map") or {}).get("countries"))
    if isinstance(mp_countries, dict):
        for k, v in mp_countries.items():
            cid = int(k) if str(k).isdigit() else (k if _is_int(k) else None)
            if isinstance(v, str):
                _add(cid, v, None, preferred=False)
            elif isinstance(v, dict):
                _add(cid or v.get("country_id") or v.get("id"), v.get("tag"), v.get("name"), preferred=False)
    elif isinstance(mp_countries, list):
        for row in mp_countries:
            if isinstance(row, dict):
                _add(row.get("country_id") or row.get("id"), row.get("tag"), row.get("name"), preferred=False)

    return _merge_candidates(raw)


def _justification_state_candidates(state, loc_idx):
    opts = ((state.get("war_justification_options") or {}).get("options")) or []
    raw = []
    for o in opts:
        if not isinstance(o, dict) or not _is_int(o.get("state_id")):
            continue
        sid = o["state_id"]
        keys = [f"STATE_{sid}"]
        titles = []
        for nm in (o.get("state_name"), o.get("name"), _loc_get(loc_idx, f"STATE_{sid}")):
            if isinstance(nm, str) and nm.strip():
                titles.append(nm.strip())
                if nm.strip() not in keys:
                    keys.append(nm.strip())
        raw.append({
            "id": sid,
            "keys": keys,
            "titles": titles,
            "preferred": o.get("can_start") is True,
            "label": titles[0] if titles else f"STATE_{sid}",
        })
    return _merge_candidates(raw)


def _peace_target_country_candidates(state, loc_idx):
    opts = (((state.get("politics") or {}).get("peace") or {}).get("options")) or []
    base = _country_candidates(state, loc_idx, role="target")
    by_id = {c["id"]: c for c in base}
    raw = []
    seen_cids = set()
    for o in opts:
        if not isinstance(o, dict) or o.get("type") != "take_state":
            continue
        tc = o.get("target_country")
        if not _is_int(tc) or tc in seen_cids:
            continue
        seen_cids.add(tc)
        existing = by_id.get(tc)
        keys = list(existing["keys"]) if existing else []
        titles = list(existing["titles"]) if existing else []
        tag = o.get("target_tag") or o.get("tag")
        if isinstance(tag, str) and tag.strip():
            keys.append(tag.strip())
            loc_t = _loc_get(loc_idx, tag.strip())
            if loc_t:
                titles.append(loc_t)
        raw.append({
            "id": tc,
            "keys": keys,
            "titles": titles,
            "preferred": True,
            "label": (existing["label"] if existing else None) or (titles or keys or [str(tc)])[0],
        })
    return _merge_candidates(raw) if raw else base


def _peace_state_candidates(state, loc_idx, target_country=None):
    opts = (((state.get("politics") or {}).get("peace") or {}).get("options")) or []
    raw = []
    for o in opts:
        if not isinstance(o, dict) or o.get("type") != "take_state" or not _is_int(o.get("state_id")):
            continue
        if _is_int(target_country) and target_country > 0 and o.get("target_country") != target_country:
            continue
        sid = o["state_id"]
        keys = [f"STATE_{sid}"]
        titles = []
        for nm in (o.get("state_name"), o.get("name"), _loc_get(loc_idx, f"STATE_{sid}")):
            if isinstance(nm, str) and nm.strip():
                titles.append(nm.strip())
                if nm.strip() not in keys:
                    keys.append(nm.strip())
        pref = o.get("selectable") is True and o.get("already_selected") is not True
        raw.append({
            "id": sid,
            "keys": keys,
            "titles": titles,
            "preferred": pref,
            "label": titles[0] if titles else f"STATE_{sid}",
        })
    if raw:
        return _merge_candidates(raw)
    return _state_candidates(state, loc_idx, include_map_states=True)


def _leader_assign_candidates(state, loc_idx, *, is_army_group=False):
    mil = state.get("military") or {}
    cmdr_targets = (mil.get("commanders") or {}).get("targets") or []
    cmdr_by_lid = {}
    for c in cmdr_targets:
        if isinstance(c, dict) and isinstance(c.get("leader"), dict) and c["leader"].get("id"):
            cmdr_by_lid[c["leader"]["id"]] = c["leader"]

    raw = []
    if is_army_group:
        for c in cmdr_targets:
            if not isinstance(c, dict) or not _is_int(c.get("index")):
                continue
            ldr = c.get("leader") if isinstance(c.get("leader"), dict) else {}
            keys = [k for k in (ldr.get("name"), ldr.get("key"), ldr.get("id")) if isinstance(k, str) and k.strip()]
            titles = []
            for k in keys:
                loc_t = _loc_get(loc_idx, k)
                if loc_t:
                    titles.append(loc_t)
            if isinstance(ldr.get("name"), str) and ldr["name"].strip():
                titles.append(ldr["name"].strip())
            pref = ldr.get("rank_code") == 2 and not ldr.get("assigned")
            raw.append({
                "id": c["index"],
                "keys": keys,
                "titles": titles,
                "preferred": pref,
                "label": (titles or keys or [str(c["index"])])[0],
            })
    else:
        opts = ((state.get("army_leader_options") or {}).get("options")) or []
        for o in opts:
            if not isinstance(o, dict) or not _is_int(o.get("index")):
                continue
            ldr = o.get("leader") if isinstance(o.get("leader"), dict) else {}
            lid = ldr.get("id") or o.get("leader_id")
            if lid and lid in cmdr_by_lid and not ldr.get("name"):
                ldr = {**cmdr_by_lid[lid], **ldr}
            keys = [k for k in (ldr.get("name"), ldr.get("key"), o.get("name"), lid) if isinstance(k, str) and k.strip()]
            titles = []
            for k in keys:
                loc_t = _loc_get(loc_idx, k)
                if loc_t:
                    titles.append(loc_t)
            if isinstance(ldr.get("name"), str) and ldr["name"].strip():
                titles.append(ldr["name"].strip())
            pref = o.get("eligible", True) is not False and not ldr.get("assigned")
            raw.append({
                "id": o["index"],
                "keys": keys,
                "titles": titles,
                "preferred": pref,
                "label": (titles or keys or [str(o["index"])])[0],
            })
    return _merge_candidates(raw)


def _training_template_candidates(state, loc_idx):
    tmpls = (((state.get("military") or {}).get("training") or {}).get("templates")) or []
    raw = []
    for t in tmpls:
        if not isinstance(t, dict) or not _is_int(t.get("index")):
            continue
        keys = [k for k in (t.get("name"), t.get("key")) if isinstance(k, str) and k.strip()]
        titles = []
        for k in keys:
            loc_t = _loc_get(loc_idx, k)
            if loc_t:
                titles.append(loc_t)
        if isinstance(t.get("title"), str) and t["title"].strip():
            titles.append(t["title"].strip())
        raw.append({
            "id": t["index"],
            "keys": keys,
            "titles": titles,
            "preferred": t.get("native_queue_condition", True) is True,
            "label": (titles or keys or [str(t["index"])])[0],
        })
    return _merge_candidates(raw)


def _resolve_time_parameter(op, raw_decision):
    has_days = "days" in raw_decision and raw_decision["days"] is not None
    raw_param = raw_decision.get("parameter")
    if has_days:
        days = raw_decision["days"]
        if not _is_num(days) or float(days) <= 0:
            raise ValueError(f"SEMANTIC_RESOLVE_NOT_FOUND:{op}:days:{days}:candidates=['1', '7', '14', '30']")
        if raw_param not in (None, 0, "0", ""):
            raise ValueError("CONFLICTING_DAYS_AND_PARAMETER")
        hours = int(round(float(days) * 24))
        return hours, {"field": "days", "input": days, "resolved_id": hours, "label": f"{hours}h"}

    if isinstance(raw_param, str):
        s = raw_param.strip()
        m_d = _RE_DAYS.fullmatch(s)
        if m_d:
            val = float(m_d.group(1))
            if val <= 0:
                raise ValueError(f"SEMANTIC_RESOLVE_NOT_FOUND:{op}:parameter:{raw_param}:candidates=['24h', '7d', '14d', '30d']")
            hours = int(round(val * 24))
            return hours, {"field": "parameter", "input": raw_param, "resolved_id": hours, "label": f"{hours}h"}
        m_h = _RE_HOURS.fullmatch(s)
        if m_h:
            val = float(m_h.group(1))
            if val <= 0:
                raise ValueError(f"SEMANTIC_RESOLVE_NOT_FOUND:{op}:parameter:{raw_param}:candidates=['24h', '7d', '14d', '30d']")
            hours = int(round(val))
            return hours, {"field": "parameter", "input": raw_param, "resolved_id": hours, "label": f"{hours}h"}
        m_int = _RE_DIGITS.fullmatch(s)
        if m_int:
            hours = int(m_int.group(1))
            return hours, {"field": "parameter", "input": raw_param, "resolved_id": hours, "label": f"{hours}h"}
        raise ValueError(
            f"SEMANTIC_RESOLVE_NOT_FOUND:{op}:parameter:{raw_param}:candidates=['24h', '48h', '7d', '14d', '30d']"
        )
    return raw_param, None


def resolve_decision_aliases(state, raw_decision):
    """Resolve human-readable aliases in `raw_decision` against live `state` catalogs.

    Returns `(resolved_dict, aliases_used)` without mutating `raw_decision`.
    """
    if not isinstance(raw_decision, dict):
        return raw_decision, []
    state = state if isinstance(state, dict) else {}
    loc_idx = _build_loc_index(_loc_entries(state))
    resolved = dict(raw_decision)
    aliases_used = []
    op = str(resolved.get("operation") or "")

    def _record(field, raw_in, rid, label):
        aliases_used.append({
            "field": field,
            "input": raw_in,
            "resolved_id": rid,
            "label": label,
        })

    if op in ("time.wait", "time.advance"):
        hours, alias_rec = _resolve_time_parameter(op, resolved)
        if alias_rec is not None:
            resolved["parameter"] = hours
            aliases_used.append(alias_rec)
    elif op == "focus.select":
        key_val = resolved.get("focus_key") if resolved.get("focus_key") is not None else resolved.get("key")
        param_val = resolved.get("parameter")
        if key_val is not None:
            src_field = "focus_key" if resolved.get("focus_key") is not None else "key"
            if isinstance(key_val, str):
                cands = _focus_candidates(state, loc_idx)
                rid, label = _resolve_from_catalog(op, src_field, key_val, cands)
                resolved["parameter"] = rid
                _record(src_field, key_val, rid, label)
            elif _is_int(key_val):
                resolved["parameter"] = key_val
                _record(src_field, key_val, key_val, str(key_val))
        elif isinstance(param_val, str):
            cands = _focus_candidates(state, loc_idx)
            rid, label = _resolve_from_catalog(op, "parameter", param_val, cands)
            resolved["parameter"] = rid
            _record("parameter", param_val, rid, label)
    elif op in ("research.start", "research.replace"):
        if isinstance(resolved.get("parameter"), str) and _RE_DIGITS.fullmatch(resolved["parameter"].strip()):
            p_raw = resolved["parameter"]
            resolved["parameter"] = int(p_raw.strip())
            _record("parameter", p_raw, resolved["parameter"], p_raw.strip())
        if isinstance(resolved.get("secondary"), str):
            sec_raw = resolved["secondary"]
            cands = _research_candidates(state, loc_idx)
            rid, label = _resolve_from_catalog(op, "secondary", sec_raw, cands)
            resolved["secondary"] = rid
            _record("secondary", sec_raw, rid, label)
    elif op == "construction.queue":
        if isinstance(resolved.get("parameter"), str):
            p_raw = resolved["parameter"]
            cands = _state_candidates(state, loc_idx, include_map_states=False)
            rid, label = _resolve_from_catalog(op, "parameter", p_raw, cands)
            resolved["parameter"] = rid
            _record("parameter", p_raw, rid, label)
        if isinstance(resolved.get("secondary"), str):
            s_raw = resolved["secondary"]
            rid, label = _resolve_building_type(state, loc_idx, s_raw)
            resolved["secondary"] = rid
            _record("secondary", s_raw, rid, label)
    elif op == "production.create":
        if isinstance(resolved.get("parameter"), str):
            p_raw = resolved["parameter"]
            cands = _equipment_choice_candidates(state, loc_idx)
            rid, label = _resolve_from_catalog(op, "parameter", p_raw, cands)
            resolved["parameter"] = rid
            _record("parameter", p_raw, rid, label)
    elif op == "production.assign":
        if isinstance(resolved.get("parameter"), str):
            p_raw = resolved["parameter"]
            cands = _production_line_candidates(state, loc_idx)
            rid, label = _resolve_from_catalog(op, "parameter", p_raw, cands)
            resolved["parameter"] = rid
            _record("parameter", p_raw, rid, label)
    elif op in ("politics.select_law", "politics.law"):
        if isinstance(resolved.get("parameter"), str):
            p_raw = resolved["parameter"]
            cands = _law_candidates(state, loc_idx)
            rid, label = _resolve_from_catalog(op, "parameter", p_raw, cands)
            resolved["parameter"] = rid
            _record("parameter", p_raw, rid, label)
    elif op in ("politics.appoint_advisor", "politics.advisor"):
        if isinstance(resolved.get("parameter"), str):
            p_raw = resolved["parameter"]
            cands = _advisor_candidates(state, loc_idx)
            rid, label = _resolve_from_catalog(op, "parameter", p_raw, cands)
            resolved["parameter"] = rid
            _record("parameter", p_raw, rid, label)
    elif op in ("politics.select_idea", "politics.replace_idea", "politics.idea"):
        if isinstance(resolved.get("parameter"), str):
            p_raw = resolved["parameter"]
            cands = _idea_candidates(state, loc_idx, prefer_installed=(op == "politics.replace_idea"))
            rid, label = _resolve_from_catalog(op, "parameter", p_raw, cands)
            resolved["parameter"] = rid
            _record("parameter", p_raw, rid, label)
        if op == "politics.replace_idea" and isinstance(resolved.get("secondary"), str):
            s_raw = resolved["secondary"]
            cands = _idea_candidates(state, loc_idx, prefer_installed=False)
            rid, label = _resolve_from_catalog(op, "secondary", s_raw, cands)
            resolved["secondary"] = rid
            _record("secondary", s_raw, rid, label)
    elif op in ("decisions.describe", "decisions.select"):
        if isinstance(resolved.get("parameter"), str):
            p_raw = resolved["parameter"]
            cands = _decision_candidates(state, loc_idx)
            rid, label = _resolve_from_catalog(op, "parameter", p_raw, cands)
            resolved["parameter"] = rid
            _record("parameter", p_raw, rid, label)
    elif op in _DIPLOMACY_COUNTRY_PARAM_OPS:
        if isinstance(resolved.get("parameter"), str):
            p_raw = resolved["parameter"]
            role = "ally" if op == "diplomacy.call_ally" else "target"
            cands = _country_candidates(state, loc_idx, role=role)
            rid, label = _resolve_from_catalog(op, "parameter", p_raw, cands)
            resolved["parameter"] = rid
            _record("parameter", p_raw, rid, label)
        if op == "diplomacy.call_ally" and isinstance(resolved.get("secondary"), str):
            s_raw = resolved["secondary"]
            cands = _country_candidates(state, loc_idx, role="enemy")
            rid, label = _resolve_from_catalog(op, "secondary", s_raw, cands)
            resolved["secondary"] = rid
            _record("secondary", s_raw, rid, label)
        elif op == "diplomacy.justify_state" and isinstance(resolved.get("secondary"), str):
            s_raw = resolved["secondary"]
            cands = _justification_state_candidates(state, loc_idx)
            rid, label = _resolve_from_catalog(op, "secondary", s_raw, cands)
            resolved["secondary"] = rid
            _record("secondary", s_raw, rid, label)
        elif op == "diplomacy.request_lend_lease" and isinstance(resolved.get("secondary"), str):
            s_raw = resolved["secondary"]
            s_norm = s_raw.strip().lower()
            if s_norm == "fuel":
                resolved["secondary"] = 0
                _record("secondary", s_raw, 0, "fuel")
            else:
                cands = _lend_lease_archetype_candidates(state, loc_idx)
                rid, label = _resolve_from_catalog(op, "secondary", s_raw, cands)
                resolved["secondary"] = rid
                _record("secondary", s_raw, rid, label)
        elif op == "diplomacy.send_attache" and isinstance(resolved.get("secondary"), str):
            s_raw = resolved["secondary"]
            s_norm = s_raw.strip().lower()
            if s_norm in ("send", "0"):
                resolved["secondary"] = 0
                _record("secondary", s_raw, 0, "send")
            elif s_norm in ("recall", "1"):
                resolved["secondary"] = 1
                _record("secondary", s_raw, 1, "recall")
        elif op == "diplomacy.request_market_access" and isinstance(resolved.get("secondary"), str):
            s_raw = resolved["secondary"]
            s_norm = s_raw.strip().lower()
            if s_norm in ("request", "0"):
                resolved["secondary"] = 0
                _record("secondary", s_raw, 0, "request")
            elif s_norm in ("revoke", "1"):
                resolved["secondary"] = 1
                _record("secondary", s_raw, 1, "revoke")
    elif op == "market.purchase":
        has_civs = "civs" in resolved and resolved.get("civs") is not None
        has_amount = "amount" in resolved and resolved.get("amount") is not None
        if has_civs or has_amount:
            cur_sec = resolved.get("secondary")
            if cur_sec not in (None, 0, "0", ""):
                raise ValueError("CONFLICTING_MARKET_PURCHASE_SECONDARY_AND_HELPERS")
            civs_in = resolved.get("civs")
            amount_in = resolved.get("amount")
            if has_civs and (not _is_int(civs_in) or not 1 <= civs_in <= 15):
                raise ValueError("MARKET_PURCHASE_INVALID_CIVS")
            if has_amount and (not _is_int(amount_in) or not 1 <= amount_in <= 0xffffff):
                raise ValueError("MARKET_PURCHASE_INVALID_AMOUNT")
            civs_val = int(civs_in) if has_civs else 0
            amount_val = int(amount_in) if has_amount else 0
            packed = ((civs_val & 0xff) << 24) | (amount_val & 0xffffff)
            resolved["secondary"] = packed
            _record(
                "civs/amount",
                {"civs": civs_in, "amount": amount_in},
                packed,
                f"civs={civs_val or 'default(3)'},amount={amount_val or 'default(<=100)'}",
            )
    elif op == "military.area_defense_create":
        if isinstance(resolved.get("secondary"), str):
            s_raw = resolved["secondary"]
            norm = re.sub(r"[\s\-]+", "_", s_raw.strip().lower())
            if norm in _AREA_DEFENSE_PRESETS:
                rid = _AREA_DEFENSE_PRESETS[norm]
                resolved["secondary"] = rid
                _record("secondary", s_raw, rid, norm)
            elif _RE_DIGITS.fullmatch(s_raw.strip()):
                rid = int(s_raw.strip())
                resolved["secondary"] = rid
                _record("secondary", s_raw, rid, s_raw.strip())
            else:
                raise ValueError(
                    f"SEMANTIC_RESOLVE_NOT_FOUND:{op}:secondary:{s_raw}:candidates={list(_AREA_DEFENSE_PRESETS.keys())[:5]}"
                )
        if isinstance(resolved.get("states"), list):
            st_cands = _state_candidates(state, loc_idx, include_map_states=True)
            new_states = []
            for item in resolved["states"]:
                if isinstance(item, str):
                    rid, label = _resolve_from_catalog(op, "states", item, st_cands)
                    new_states.append(rid)
                    _record("states", item, rid, label)
                else:
                    new_states.append(item)
            resolved["states"] = new_states
    elif op == "military.train":
        if isinstance(resolved.get("parameter"), str):
            p_raw = resolved["parameter"]
            cands = _training_template_candidates(state, loc_idx)
            rid, label = _resolve_from_catalog(op, "parameter", p_raw, cands)
            resolved["parameter"] = rid
            _record("parameter", p_raw, rid, label)
        raw_cnt = resolved.pop("count", None)
        raw_ser = resolved.pop("series", None)
        if raw_cnt is not None or raw_ser is not None:
            base_idx = resolved.get("parameter", 0)
            if not _is_int(base_idx) or not (0 <= base_idx <= 255):
                raise ValueError(f"TRAINING_PACK_REQUIRES_TEMPLATE_INDEX:{base_idx}")
            cnt_byte = 0
            if raw_cnt is not None:
                if not _is_int(raw_cnt) or not (1 <= raw_cnt <= 64):
                    raise ValueError(f"TRAINING_COUNT_OUT_OF_RANGE:{raw_cnt}")
                cnt_byte = int(raw_cnt)
            ser_byte = 0
            if raw_ser is not None:
                if isinstance(raw_ser, str) and raw_ser.strip().lower() in ("infinite", "inf", "0"):
                    ser_byte = 255
                elif _is_int(raw_ser) and raw_ser == 0:
                    ser_byte = 255
                elif _is_int(raw_ser) and 1 <= raw_ser <= 99:
                    ser_byte = int(raw_ser)
                else:
                    raise ValueError(f"TRAINING_SERIES_OUT_OF_RANGE:{raw_ser}")
            packed = int(base_idx) | (cnt_byte << 8) | (ser_byte << 16)
            resolved["parameter"] = packed
            _record("parameter", f"template={base_idx},count={raw_cnt},series={raw_ser}", packed, f"parallel={cnt_byte or 1},series={'inf' if ser_byte == 255 else (ser_byte or 1)}")
    elif op in ("peace.select_take_state", "peace.select_puppet"):
        opt_kind = "puppet" if op == "peace.select_puppet" else "take_state"
        peace_opts = [
            o for o in ((((state.get("politics") or {}).get("peace") or {}).get("options")) or [])
            if isinstance(o, dict) and o.get("type") == opt_kind
        ]
        if isinstance(resolved.get("parameter"), str):
            p_raw = resolved["parameter"]
            if _RE_DIGITS.fullmatch(p_raw.strip()):
                rid = int(p_raw.strip())
                resolved["parameter"] = rid
                _record("parameter", p_raw, rid, p_raw.strip())
            else:
                cands = _peace_target_country_candidates(state, loc_idx)
                rid, label = _resolve_from_catalog(op, "parameter", p_raw, cands)
                resolved["parameter"] = rid
                _record("parameter", p_raw, rid, label)
        p_cur = resolved.get("parameter")
        if isinstance(resolved.get("secondary"), str):
            s_raw = resolved["secondary"]
            if _RE_DIGITS.fullmatch(s_raw.strip()):
                rid = int(s_raw.strip())
                resolved["secondary"] = rid
                _record("secondary", s_raw, rid, s_raw.strip())
            else:
                cands = _peace_state_candidates(state, loc_idx, target_country=p_cur if _is_int(p_cur) and p_cur > 0 else None)
                rid, label = _resolve_from_catalog(op, "secondary", s_raw, cands)
                resolved["secondary"] = rid
                _record("secondary", s_raw, rid, label)
        p_int = resolved.get("parameter")
        s_int = resolved.get("secondary")
        if peace_opts:
            exact_ok = any(o.get("target_country") == p_int and o.get("state_id") == s_int for o in peace_opts)
            if not exact_ok:
                # Auto-fill missing target_country when secondary state uniquely identifies the loser.
                if (p_int is None or p_int == 0) and _is_int(s_int) and s_int > 0:
                    matches = [o for o in peace_opts if o.get("state_id") == s_int]
                    pref = [o for o in matches if o.get("selectable") is True and o.get("already_selected") is not True] or matches
                    tcs = sorted({o.get("target_country") for o in pref if _is_int(o.get("target_country"))})
                    if len(tcs) == 1:
                        resolved["parameter"] = tcs[0]
                        _record("parameter", p_int, tcs[0], f"auto_target_country_for_state:{s_int}")
                # Auto-repair swapped (state_id, target_country) or (state_id, 0) submissions.
                elif _is_int(p_int) and p_int > 0:
                    by_state = [o for o in peace_opts if o.get("state_id") == p_int]
                    if by_state:
                        if _is_int(s_int) and s_int > 0 and any(o.get("target_country") == s_int for o in by_state):
                            resolved["parameter"] = s_int
                            resolved["secondary"] = p_int
                            _record("parameter/secondary", (p_int, s_int), (s_int, p_int), "swapped_state_and_target_country")
                        elif s_int is None or s_int == 0:
                            pref = [o for o in by_state if o.get("selectable") is True and o.get("already_selected") is not True] or by_state
                            tcs = sorted({o.get("target_country") for o in pref if _is_int(o.get("target_country"))})
                            if len(tcs) == 1:
                                resolved["parameter"] = tcs[0]
                                resolved["secondary"] = p_int
                                _record("parameter/secondary", (p_int, s_int), (tcs[0], p_int), f"auto_target_country_for_state:{p_int}")
    elif op in ("military.army_leader_assign", "military.army_group_leader_assign"):
        if isinstance(resolved.get("secondary"), str):
            s_raw = resolved["secondary"]
            if _RE_DIGITS.fullmatch(s_raw.strip()):
                rid = int(s_raw.strip())
                resolved["secondary"] = rid
                _record("secondary", s_raw, rid, s_raw.strip())
            else:
                cands = _leader_assign_candidates(state, loc_idx, is_army_group=(op == "military.army_group_leader_assign"))
                rid, label = _resolve_from_catalog(op, "secondary", s_raw, cands)
                resolved["secondary"] = rid
                _record("secondary", s_raw, rid, label)
    elif op in ("occupation.set_law", "occupation.set_garrison_template"):
        occ = state.get("occupation") if isinstance(state.get("occupation"), dict) else {}
        if isinstance(resolved.get("parameter"), str):
            p_raw = resolved["parameter"].strip()
            if p_raw.lower() in ("default", "all", "0"):
                resolved["parameter"] = 0
                _record("parameter", p_raw, 0, "default")
            elif _RE_DIGITS.fullmatch(p_raw):
                rid = int(p_raw)
                resolved["parameter"] = rid
                _record("parameter", p_raw, rid, p_raw)
            else:
                oc_cands = []
                for c in (occ.get("occupied_countries") or []):
                    if isinstance(c, dict) and _is_int(c.get("country_id")):
                        tag = str(c.get("tag") or "")
                        loc_t = _loc_get(loc_idx, tag)
                        oc_cands.append({
                            "id": c["country_id"],
                            "label": tag or str(c["country_id"]),
                            "keys": [tag] if tag else [],
                            "titles": [loc_t] if loc_t else [],
                            "preferred": True,
                        })
                cands = _merge_candidates(oc_cands) if oc_cands else _country_candidates(state, loc_idx)
                rid, label = _resolve_from_catalog(op, "parameter", p_raw, cands)
                resolved["parameter"] = rid
                _record("parameter", p_raw, rid, label)
        if isinstance(resolved.get("secondary"), str):
            s_raw = resolved["secondary"].strip()
            if s_raw.lower() in ("default", "reset", "inherit", "clear"):
                resolved["secondary"] = 0xffff
                _record("secondary", s_raw, 0xffff, "reset_to_default")
            elif _RE_DIGITS.fullmatch(s_raw):
                rid = int(s_raw)
                resolved["secondary"] = rid
                _record("secondary", s_raw, rid, s_raw)
            elif op == "occupation.set_law":
                entries = []
                for l in (occ.get("laws") or []):
                    if isinstance(l, dict) and _is_int(l.get("index")):
                        k = str(l.get("key") or "")
                        loc_t = _loc_get(loc_idx, k)
                        entries.append({
                            "id": l["index"],
                            "label": k,
                            "keys": [k, k.replace("_occupation", "").replace("_garrison", "")],
                            "titles": [loc_t] if loc_t else [],
                            "preferred": True,
                        })
                cands = _merge_candidates(entries)
                rid, label = _resolve_from_catalog(op, "secondary", s_raw, cands)
                resolved["secondary"] = rid
                _record("secondary", s_raw, rid, label)
            else:
                entries = []
                for t in (occ.get("garrison_templates") or []):
                    if isinstance(t, dict) and _is_int(t.get("index")) and t.get("name"):
                        nm = str(t["name"])
                        entries.append({
                            "id": t["index"],
                            "label": nm,
                            "keys": [nm, str(t.get("id") or "")],
                            "titles": [nm],
                            "preferred": True,
                        })
                cands = _merge_candidates(entries) if entries else _training_template_candidates(state, loc_idx)
                rid, label = _resolve_from_catalog(op, "secondary", s_raw, cands)
                resolved["secondary"] = rid
                _record("secondary", s_raw, rid, label)
    elif op == "mio.unlock_trait":
        mio_st = state.get("mio") if isinstance(state.get("mio"), dict) else {}
        mios = [m for m in (mio_st.get("mios") or []) if isinstance(m, dict)]
        if isinstance(resolved.get("parameter"), str):
            p_raw = resolved["parameter"].strip()
            if _RE_DIGITS.fullmatch(p_raw):
                rid = int(p_raw)
                resolved["parameter"] = rid
                _record("parameter", p_raw, rid, p_raw)
            else:
                entries = []
                for m in mios:
                    if _is_int(m.get("index")):
                        k = str(m.get("key") or "")
                        nm = str(m.get("name") or k)
                        loc_t = _loc_get(loc_idx, k)
                        entries.append({
                            "id": m["index"],
                            "label": k or nm,
                            "keys": [x for x in (k, nm) if x],
                            "titles": [x for x in (nm, loc_t) if x],
                            "preferred": int(m.get("available_trait_points") or 0) > 0,
                        })
                rid, label = _resolve_from_catalog(op, "parameter", p_raw, _merge_candidates(entries))
                resolved["parameter"] = rid
                _record("parameter", p_raw, rid, label)
        if isinstance(resolved.get("secondary"), str):
            s_raw = resolved["secondary"].strip()
            if _RE_DIGITS.fullmatch(s_raw):
                rid = int(s_raw)
                resolved["secondary"] = rid
                _record("secondary", s_raw, rid, s_raw)
            else:
                m_idx = resolved.get("parameter")
                m_row = next((m for m in mios if m.get("index") == m_idx), None)
                entries = []
                for t in ((m_row or {}).get("traits") or []):
                    if isinstance(t, dict) and _is_int(t.get("index")):
                        tk = str(t.get("key") or "")
                        loc_t = _loc_get(loc_idx, tk)
                        entries.append({
                            "id": t["index"],
                            "label": tk,
                            "keys": [tk] if tk else [],
                            "titles": [loc_t] if loc_t else [],
                            "preferred": t.get("can_unlock") is True,
                        })
                rid, label = _resolve_from_catalog(op, "secondary", s_raw, _merge_candidates(entries))
                resolved["secondary"] = rid
                _record("secondary", s_raw, rid, label)
    elif op == "research.start_special_project":
        sp = ((state.get("research") or {}).get("special_projects") or {})
        if isinstance(resolved.get("secondary"), str):
            s_raw = resolved["secondary"].strip()
            if _RE_DIGITS.fullmatch(s_raw):
                rid = int(s_raw)
                resolved["secondary"] = rid
                _record("secondary", s_raw, rid, s_raw)
            else:
                entries = []
                for p in (sp.get("projects") or []):
                    if isinstance(p, dict) and _is_int(p.get("index")):
                        pk = str(p.get("key") or "")
                        loc_t = _loc_get(loc_idx, pk)
                        entries.append({
                            "id": p["index"],
                            "label": pk,
                            "keys": [pk] if pk else [],
                            "titles": [loc_t] if loc_t else [],
                            "preferred": p.get("can_start") is True,
                        })
                rid, label = _resolve_from_catalog(op, "secondary", s_raw, _merge_candidates(entries))
                resolved["secondary"] = rid
                _record("secondary", s_raw, rid, label)
    elif op == "intelligence.upgrade_agency":
        intel_st = state.get("intelligence") if isinstance(state.get("intelligence"), dict) else {}
        if isinstance(resolved.get("parameter"), str):
            p_raw = resolved["parameter"].strip()
            if _RE_DIGITS.fullmatch(p_raw):
                rid = int(p_raw)
                resolved["parameter"] = rid
                _record("parameter", p_raw, rid, p_raw)
            else:
                entries = []
                for u in (intel_st.get("upgrades") or []):
                    if isinstance(u, dict) and _is_int(u.get("index")):
                        uk = str(u.get("key") or "")
                        loc_t = _loc_get(loc_idx, uk)
                        entries.append({
                            "id": u["index"],
                            "label": uk,
                            "keys": [uk, uk.replace("upgrade_", "")],
                            "titles": [loc_t] if loc_t else [],
                            "preferred": u.get("can_start") is True,
                        })
                rid, label = _resolve_from_catalog(op, "parameter", p_raw, _merge_candidates(entries))
                resolved["parameter"] = rid
                _record("parameter", p_raw, rid, label)
    elif op == "intelligence.assign_operative_mission":
        _INTEL_MISSION_IDS = {
            "no_mission": 0, "none": 0, "cancel": 0, "idle": 0,
            "build_intel_network": 1, "build_network": 1, "intel_network": 1,
            "quiet_network": 2, "quiet": 2,
            "counter_intelligence": 3, "counter": 3,
            "root_out_resistance": 4, "anti_partisan": 4, "suppress_resistance": 4,
            "boost_ideology": 5, "ideology": 5,
            "control_trade": 6, "trade": 6,
            "diplomatic_pressure": 7, "diplomacy": 7,
            "propaganda": 8,
        }
        m_in = resolved.get("mission")
        t_in = resolved.get("target")
        if m_in is not None or t_in is not None:
            if isinstance(m_in, str):
                mnorm = re.sub(r"[\s\-]+", "_", m_in.strip().lower())
                if mnorm in _INTEL_MISSION_IDS:
                    m_id = _INTEL_MISSION_IDS[mnorm]
                elif _RE_DIGITS.fullmatch(m_in.strip()):
                    m_id = int(m_in.strip())
                else:
                    raise ValueError(f"SEMANTIC_RESOLVE_NOT_FOUND:{op}:mission:{m_in}:candidates={sorted(set(_INTEL_MISSION_IDS.keys()))[:6]}")
            elif _is_int(m_in):
                m_id = int(m_in)
            else:
                m_id = 0
            if isinstance(t_in, str):
                t_s = t_in.strip()
                if _RE_DIGITS.fullmatch(t_s):
                    t_id = int(t_s)
                else:
                    if m_id in (1, 2, 4):
                        cands = _state_candidates(state, loc_idx, include_map_states=True)
                    else:
                        cands = _country_candidates(state, loc_idx)
                    t_id, _ = _resolve_from_catalog(op, "target", t_s, cands)
            elif _is_int(t_in):
                t_id = int(t_in)
            else:
                t_id = 0
            packed = ((m_id & 0xff) << 24) | (t_id & 0xffffff)
            resolved["secondary"] = packed
            _record("mission/target", {"mission": m_in, "target": t_in}, packed, f"mission={m_id},target={t_id}")
    elif op == "intelligence.start_operation":
        spec = resolved.get("intel_op_spec")
        if isinstance(spec, dict) and isinstance(spec.get("target"), str):
            t_raw = spec["target"].strip()
            spec_copy = dict(spec)
            if _RE_DIGITS.fullmatch(t_raw):
                spec_copy["target"] = int(t_raw)
            else:
                cands = _country_candidates(state, loc_idx)
                rid, label = _resolve_from_catalog(op, "intel_op_spec.target", t_raw, cands)
                spec_copy["target"] = rid
                _record("intel_op_spec.target", t_raw, rid, label)
            resolved["intel_op_spec"] = spec_copy
    elif op in ("air.mission_enable", "air.mission_disable"):
        _AIR_MISSION_BITS = {
            "air_superiority": 1, "superiority": 1,
            "cas": 2, "close_air_support": 2,
            "interception": 4, "intercept": 4,
            "strategic_bomber": 8, "strategic_bombing": 8, "strat_bomb": 8,
            "naval_bomber": 16, "naval_strike": 16,
            "drop_nuke": 32, "nuke": 32, "nuclear": 32,
            "paradrop": 64, "airborne": 64,
            "naval_kamikaze": 128, "kamikaze": 128,
            "port_strike": 256,
            "attack_logistics": 512, "logistics_strike": 512, "logi_strike": 512,
            "air_supply": 1024, "supply": 1024,
            "naval_mines_planting": 4096, "mine_planting": 4096,
            "naval_mines_sweeping": 8192, "mine_sweeping": 8192,
            "recon": 16384, "air_recon": 16384,
            "naval_patrol": 32768,
            "barrage_mission": 65536, "barrage": 65536,
            "sam_mission": 131072, "sam": 131072,
        }
        if isinstance(resolved.get("secondary"), str):
            s_raw = resolved["secondary"].strip()
            norm = re.sub(r"[\s\-]+", "_", s_raw.lower())
            if norm in _AIR_MISSION_BITS:
                rid = _AIR_MISSION_BITS[norm]
                resolved["secondary"] = rid
                _record("secondary", s_raw, rid, norm)
            elif _RE_DIGITS.fullmatch(s_raw):
                rid = int(s_raw)
                resolved["secondary"] = rid
                _record("secondary", s_raw, rid, s_raw)
            else:
                raise ValueError(f"SEMANTIC_RESOLVE_NOT_FOUND:{op}:secondary:{s_raw}:candidates=['air_superiority','cas','interception','naval_strike','paradrop','air_supply']")
    elif op == "peace.select_action":
        _PEACE_STACKABLES = {
            "none": 0, "clear": 0, "0": 0,
            "demilitarized_zone": 1, "dmz": 1,
            "war_reparation": 2, "war_reparations": 2, "reparations": 2,
            "resource_rights": 3, "resources": 3,
            "dismantle_military_industry": 4, "dismantle_industry": 4, "dismantle": 4,
        }
        if isinstance(resolved.get("secondary"), str):
            s_raw = resolved["secondary"].strip()
            norm = re.sub(r"[\s\-]+", "_", s_raw.lower())
            if norm in _PEACE_STACKABLES:
                rid = _PEACE_STACKABLES[norm]
                resolved["secondary"] = rid
                _record("secondary", s_raw, rid, norm)
            elif _RE_DIGITS.fullmatch(s_raw):
                rid = int(s_raw)
                resolved["secondary"] = rid
                _record("secondary", s_raw, rid, s_raw)
            else:
                raise ValueError(f"SEMANTIC_RESOLVE_NOT_FOUND:{op}:secondary:{s_raw}:candidates=['none','demilitarized_zone','war_reparation','resource_rights','dismantle_military_industry']")
    elif op == "politics.change_subject_autonomy":
        if isinstance(resolved.get("parameter"), str):
            p_raw = resolved["parameter"].strip()
            if _RE_DIGITS.fullmatch(p_raw):
                rid = int(p_raw)
                resolved["parameter"] = rid
                _record("parameter", p_raw, rid, p_raw)
            else:
                sa = ((state.get("politics") or {}).get("subjects_autonomy") or {})
                s_entries = []
                for s in (sa.get("subjects") or []):
                    if isinstance(s, dict) and _is_int(s.get("country_id")):
                        tag = str(s.get("tag") or "")
                        loc_t = _loc_get(loc_idx, tag)
                        s_entries.append({"id": s["country_id"], "label": tag, "keys": [tag] if tag else [], "titles": [loc_t] if loc_t else [], "preferred": bool(s.get("can_lower_autonomy"))})
                cands = _merge_candidates(s_entries) if s_entries else _country_candidates(state, loc_idx)
                rid, label = _resolve_from_catalog(op, "parameter", p_raw, cands)
                resolved["parameter"] = rid
                _record("parameter", p_raw, rid, label)
        if isinstance(resolved.get("secondary"), str):
            s_raw = resolved["secondary"].strip().lower()
            if s_raw in ("lower", "reduce", "annex", "lower_or_annex", "0"):
                resolved["secondary"] = 0
                _record("secondary", s_raw, 0, "lower_or_annex")
            elif s_raw in ("raise", "promote", "free", "raise_or_free", "1"):
                resolved["secondary"] = 1
                _record("secondary", s_raw, 1, "raise_or_free")
            else:
                raise ValueError(f"SEMANTIC_RESOLVE_NOT_FOUND:{op}:secondary:{s_raw}:candidates=['lower','annex','raise','free']")
    elif op in ("intelligence.set_decryption", "intelligence.activate_decryption"):
        if isinstance(resolved.get("parameter"), str):
            p_raw = resolved["parameter"].strip()
            if _RE_DIGITS.fullmatch(p_raw):
                rid = int(p_raw)
                resolved["parameter"] = rid
                _record("parameter", p_raw, rid, p_raw)
            else:
                cands = _country_candidates(state, loc_idx)
                rid, label = _resolve_from_catalog(op, "parameter", p_raw, cands)
                resolved["parameter"] = rid
                _record("parameter", p_raw, rid, label)
        if op == "intelligence.set_decryption" and isinstance(resolved.get("secondary"), str):
            s_raw = resolved["secondary"].strip().lower()
            if s_raw in ("start", "on", "enable", "true", "1"):
                resolved["secondary"] = 1
                _record("secondary", s_raw, 1, "start")
            elif s_raw in ("stop", "off", "disable", "false", "0"):
                resolved["secondary"] = 0
                _record("secondary", s_raw, 0, "stop")
            else:
                raise ValueError(f"SEMANTIC_RESOLVE_NOT_FOUND:{op}:secondary:{s_raw}:candidates=['start','stop']")
    elif op == "navy.set_mission":
        _NAVY_MISSIONS = {
            "hold": 0, "none": 0, "0": 0,
            "patrol": 1, "1": 1,
            "strike_force": 2, "strike": 2, "2": 2,
            "convoy_raiding": 3, "raiding": 3, "3": 3,
            "convoy_escort": 4, "escort": 4, "4": 4,
            "mines_planting": 5, "mine_laying": 5, "minelaying": 5, "5": 5,
            "mines_sweeping": 6, "minesweeping": 6, "6": 6,
            "training": 7, "exercise": 7, "7": 7,
            "reserve_fleet": 8, "reserve": 8, "8": 8,
            "naval_invasion_support": 9, "invasion_support": 9, "9": 9,
        }
        if isinstance(resolved.get("secondary"), str):
            s_raw = resolved["secondary"].strip()
            norm = re.sub(r"[\s\-]+", "_", s_raw.lower())
            if norm in _NAVY_MISSIONS:
                rid = _NAVY_MISSIONS[norm]
                resolved["secondary"] = rid
                _record("secondary", s_raw, rid, norm)
            else:
                raise ValueError(f"SEMANTIC_RESOLVE_NOT_FOUND:{op}:secondary:{s_raw}:candidates=['hold','patrol','strike_force','convoy_raiding','convoy_escort','mines_planting','mines_sweeping','training','reserve_fleet','naval_invasion_support']")
    elif op == "navy.set_engagement":
        _NAVY_ENG = {
            "never": 0, "do_not_engage": 0, "0": 0,
            "low": 1, "low_risk": 1, "1": 1,
            "medium": 2, "medium_risk": 2, "2": 2,
            "high": 3, "high_risk": 3, "3": 3,
            "always": 4, "always_engage": 4, "4": 4,
        }
        if isinstance(resolved.get("secondary"), str):
            s_raw = resolved["secondary"].strip()
            norm = re.sub(r"[\s\-]+", "_", s_raw.lower())
            if norm in _NAVY_ENG:
                rid = _NAVY_ENG[norm]
                resolved["secondary"] = rid
                _record("secondary", s_raw, rid, norm)
            else:
                raise ValueError(f"SEMANTIC_RESOLVE_NOT_FOUND:{op}:secondary:{s_raw}:candidates=['never','low','medium','high','always']")
    elif op == "navy.set_repair_mode":
        _REPAIR_PRIO = {"never": 0, "none": 0, "0": 0, "low": 1, "1": 1, "medium": 2, "2": 2, "high": 3, "3": 3}
        if isinstance(resolved.get("secondary"), str):
            s_raw = resolved["secondary"].strip()
            parts = [p.strip() for p in re.split(r"[,:|+]", s_raw.lower()) if p.strip()]
            prio = _REPAIR_PRIO.get(parts[0]) if parts else None
            if prio is not None:
                split = 1 if (len(parts) > 1 and parts[1] in ("1", "true", "split", "auto_split", "auto_split_off")) else 0
                packed = (split << 8) | prio
                resolved["secondary"] = packed
                _record("secondary", s_raw, packed, f"prio={prio},split={split}")
            elif _RE_DIGITS.fullmatch(s_raw):
                resolved["secondary"] = int(s_raw)
            else:
                raise ValueError(f"SEMANTIC_RESOLVE_NOT_FOUND:{op}:secondary:{s_raw}:candidates=['never','low','medium','high','high:split']")
    elif op in ("military.activate_ability", "military.leader_learn_trait"):
        cmds = ((state.get("military") or {}).get("commanders") or {}).get("targets") or []
        armies_list = ((state.get("military") or {}).get("armies") or {}).get("targets") or []

        def _commander_for_army_index(a_idx):
            arow = next((a for a in armies_list if isinstance(a, dict) and a.get("index") == a_idx), None)
            if not arow:
                return None, None
            lref = arow.get("leader_ref") or arow.get("leader")
            if not lref or lref == "0000000000000000":
                return None, None
            for c in cmds:
                if isinstance(c, dict) and (c.get("leader") or {}).get("id") == lref and _is_int(c.get("index")):
                    return int(c["index"]), str((c.get("leader") or {}).get("name") or f"army:{a_idx}")
            return None, None

        if isinstance(resolved.get("parameter"), str):
            p_raw = resolved["parameter"].strip()
            m_army = re.fullmatch(r"army[:\s#_]?(\d+)", p_raw, flags=re.IGNORECASE)
            if m_army:
                a_idx = int(m_army.group(1))
                c_idx, c_nm = _commander_for_army_index(a_idx)
                if c_idx is not None:
                    resolved["parameter"] = c_idx
                    _record("parameter", p_raw, c_idx, f"army:{a_idx}->{c_nm}")
                else:
                    raise ValueError(f"SEMANTIC_RESOLVE_NOT_FOUND:{op}:parameter:{p_raw}:army_{a_idx}_has_no_commander")
            elif _RE_DIGITS.fullmatch(p_raw):
                resolved["parameter"] = int(p_raw)
                _record("parameter", p_raw, int(p_raw), p_raw)
            else:
                entries = []
                for c in cmds:
                    if isinstance(c, dict) and _is_int(c.get("index")):
                        ldr = c.get("leader") or {}
                        nm = str(ldr.get("name") or "")
                        entries.append({"id": c["index"], "label": nm, "keys": [nm] if nm else [], "titles": [nm] if nm else [], "preferred": bool(ldr.get("assigned_army_ref"))})
                rid, label = _resolve_from_catalog(op, "parameter", p_raw, _merge_candidates(entries))
                resolved["parameter"] = rid
                _record("parameter", p_raw, rid, label)
        elif op == "military.activate_ability" and _is_int(resolved.get("parameter")):
            # If caller passed an army_index whose matching commander_index is unassigned (no abilities), auto-map to that army's leader!
            p_int = int(resolved["parameter"])
            direct_c = next((c for c in cmds if isinstance(c, dict) and c.get("index") == p_int), None)
            direct_abs = ((direct_c or {}).get("abilities") or ((direct_c or {}).get("leader") or {}).get("abilities"))
            if not direct_abs:
                c_idx, c_nm = _commander_for_army_index(p_int)
                if c_idx is not None and c_idx != p_int:
                    resolved["parameter"] = c_idx
                    _record("parameter", p_int, c_idx, f"army_index_mapped_to_commander:{c_nm}")
        if isinstance(resolved.get("secondary"), str):
            s_raw = resolved["secondary"].strip()
            cancel_flag = 0
            lookup = s_raw
            if op == "military.activate_ability" and lookup.lower().startswith("cancel:"):
                cancel_flag = 0x10000
                lookup = lookup[7:].strip()
            if _RE_DIGITS.fullmatch(lookup):
                rid = int(lookup) | cancel_flag
                resolved["secondary"] = rid
                _record("secondary", s_raw, rid, lookup)
            else:
                crow = next((c for c in cmds if isinstance(c, dict) and c.get("index") == resolved.get("parameter")), None)
                ldr = (crow or {}).get("leader") or {}
                items = ((crow or {}).get("abilities") or ldr.get("abilities") if op == "military.activate_ability" else (crow or {}).get("learnable_traits") or ldr.get("learnable_traits")) or []
                entries = []
                for it in items:
                    if isinstance(it, dict) and _is_int(it.get("index")):
                        k = str(it.get("key") or "")
                        loc_t = _loc_get(loc_idx, k)
                        entries.append({"id": it["index"], "label": k, "keys": [k] if k else [], "titles": [loc_t] if loc_t else [], "preferred": bool(it.get("can_activate") if op == "military.activate_ability" else it.get("affordable"))})
                rid, label = _resolve_from_catalog(op, "secondary", lookup, _merge_candidates(entries))
                resolved["secondary"] = rid | cancel_flag
                _record("secondary", s_raw, rid | cancel_flag, ("cancel:" if cancel_flag else "") + label)
    elif op == "military.template_duplicate":
        if isinstance(resolved.get("parameter"), str):
            p_raw = resolved["parameter"].strip()
            if _RE_DIGITS.fullmatch(p_raw):
                resolved["parameter"] = int(p_raw)
                _record("parameter", p_raw, int(p_raw), p_raw)
            else:
                rid, label = _resolve_from_catalog(op, "parameter", p_raw, _training_template_candidates(state, loc_idx))
                resolved["parameter"] = rid
                _record("parameter", p_raw, rid, label)
    elif op == "production.swap_variant":
        if isinstance(resolved.get("parameter"), str):
            p_raw = resolved["parameter"].strip()
            if _RE_DIGITS.fullmatch(p_raw):
                resolved["parameter"] = int(p_raw)
            else:
                rid, label = _resolve_from_catalog(op, "parameter", p_raw, _production_line_candidates(state, loc_idx))
                resolved["parameter"] = rid
                _record("parameter", p_raw, rid, label)
        if isinstance(resolved.get("secondary"), str):
            s_raw = resolved["secondary"].strip()
            if _RE_DIGITS.fullmatch(s_raw):
                resolved["secondary"] = int(s_raw)
            else:
                rid, label = _resolve_from_catalog(op, "secondary", s_raw, _equipment_choice_candidates(state, loc_idx))
                resolved["secondary"] = rid
                _record("secondary", s_raw, rid, label)
    elif op == "production.set_conversion":
        if isinstance(resolved.get("parameter"), str):
            p_raw = resolved["parameter"].strip()
            if _RE_DIGITS.fullmatch(p_raw):
                resolved["parameter"] = int(p_raw)
            else:
                rid, label = _resolve_from_catalog(op, "parameter", p_raw, _production_line_candidates(state, loc_idx))
                resolved["parameter"] = rid
                _record("parameter", p_raw, rid, label)
        if isinstance(resolved.get("secondary"), str):
            s_raw = resolved["secondary"].strip().lower()
            if s_raw in ("1", "on", "enable", "true"):
                resolved["secondary"] = 1
                _record("secondary", s_raw, 1, "enable")
            elif s_raw in ("0", "off", "disable", "false"):
                resolved["secondary"] = 0
                _record("secondary", s_raw, 0, "disable")
            else:
                raise ValueError(f"SEMANTIC_RESOLVE_NOT_FOUND:{op}:secondary:{s_raw}:candidates=['enable','disable']")
    elif op in ("production.create_naval", "production.assign_dockyards"):
        prd = state.get("production") or {}
        if isinstance(resolved.get("parameter"), str):
            p_raw = resolved["parameter"].strip()
            if _RE_DIGITS.fullmatch(p_raw):
                resolved["parameter"] = int(p_raw)
            else:
                rows = prd.get("naval_choices") if op == "production.create_naval" else prd.get("naval_lines")
                entries = []
                for r in (rows or []):
                    if not isinstance(r, dict):
                        continue
                    rid_k = r.get("equipment") if op == "production.create_naval" else r.get("line")
                    nm = str(r.get("name") or r.get("equipment") or "")
                    if _is_int(rid_k) and nm:
                        entries.append({"id": rid_k, "label": nm, "keys": [nm], "titles": [_loc_get(loc_idx, nm)] if _loc_get(loc_idx, nm) else []})
                rid, label = _resolve_from_catalog(op, "parameter", p_raw, _merge_candidates(entries))
                resolved["parameter"] = rid
                _record("parameter", p_raw, rid, label)
    elif op == "mio.set_policy":
        mio_st = state.get("mio") if isinstance(state.get("mio"), dict) else {}
        mios = [m for m in (mio_st.get("mios") or []) if isinstance(m, dict)]
        if isinstance(resolved.get("parameter"), str):
            p_raw = resolved["parameter"].strip()
            if _RE_DIGITS.fullmatch(p_raw):
                resolved["parameter"] = int(p_raw)
            else:
                entries = []
                for m in mios:
                    if _is_int(m.get("index")):
                        k = str(m.get("key") or "")
                        nm = str(m.get("name") or k)
                        entries.append({"id": m["index"], "label": k or nm, "keys": [x for x in (k, nm) if x], "titles": [x for x in (nm, _loc_get(loc_idx, k)) if x]})
                rid, label = _resolve_from_catalog(op, "parameter", p_raw, _merge_candidates(entries))
                resolved["parameter"] = rid
                _record("parameter", p_raw, rid, label)
        if isinstance(resolved.get("secondary"), str):
            s_raw = resolved["secondary"].strip()
            if s_raw.lower() in ("none", "clear", "detach", "remove"):
                resolved["secondary"] = 0xffff
                _record("secondary", s_raw, 0xffff, "clear")
            elif _RE_DIGITS.fullmatch(s_raw):
                resolved["secondary"] = int(s_raw)
            else:
                m_row = next((m for m in mios if m.get("index") == resolved.get("parameter")), None)
                entries = []
                for p in ((m_row or {}).get("policies") or []):
                    if isinstance(p, dict) and _is_int(p.get("index")):
                        pk = str(p.get("key") or "")
                        entries.append({"id": p["index"], "label": pk, "keys": [pk] if pk else [], "titles": [_loc_get(loc_idx, pk)] if _loc_get(loc_idx, pk) else [], "preferred": p.get("can_attach") is True})
                rid, label = _resolve_from_catalog(op, "secondary", s_raw, _merge_candidates(entries))
                resolved["secondary"] = rid
                _record("secondary", s_raw, rid, label)
    elif op == "construction.queue_province":
        pb = (state.get("construction") or {}).get("province_building_types") or {}
        if isinstance(resolved.get("secondary"), str):
            s_raw = resolved["secondary"].strip()
            norm = re.sub(r"[\s\-]+", "_", s_raw.lower())
            _PROV_B_ALIAS = {
                "port": "naval_base", "harbor": "naval_base",
                "fort": "bunker", "land_fort": "bunker",
                "coastal_fort": "coastal_bunker",
                "hub": "supply_node", "supply_hub": "supply_node",
                "land_facility": "land_facility", "army_facility": "land_facility", "陆军设施": "land_facility", "陆军实验设施": "land_facility",
                "naval_facility": "naval_facility", "navy_facility": "naval_facility", "海军设施": "naval_facility", "海军实验设施": "naval_facility",
                "air_facility": "air_facility", "aerodynamics_facility": "air_facility", "空军设施": "air_facility", "空军实验设施": "air_facility",
                "nuclear_facility": "nuclear_facility", "nuke_facility": "nuclear_facility", "atomic_facility": "nuclear_facility", "核设施": "nuclear_facility", "核研究设施": "nuclear_facility",
            }
            key_norm = _PROV_B_ALIAS.get(norm, norm)
            if key_norm in pb and _is_int(pb[key_norm]):
                resolved["secondary"] = int(pb[key_norm])
                _record("secondary", s_raw, int(pb[key_norm]), key_norm)
            elif _RE_DIGITS.fullmatch(s_raw):
                resolved["secondary"] = int(s_raw)
            else:
                raise ValueError(f"SEMANTIC_RESOLVE_NOT_FOUND:{op}:secondary:{s_raw}:candidates={sorted(pb.keys())}")
    elif op == "diplomacy.faction_action":
        _FACTION_ACTS = {
            "invite": 0, "invite_to_faction": 0, "0": 0,
            "join": 1, "ask_to_join": 1, "ask_to_join_faction": 1, "1": 1,
            "leave": 2, "leave_faction": 2, "2": 2,
            "kick": 3, "kick_from_faction": 3, "3": 3,
            "create": 4, "create_faction": 4, "4": 4,
            "dismantle": 5, "dismantle_faction": 5, "5": 5,
            "assume_leadership": 6, "take_leadership": 6, "6": 6,
            "guarantee": 7, "7": 7,
            "revoke_guarantee": 8, "8": 8,
            "nap": 9, "non_aggression_pact": 9, "9": 9,
            "cancel_nap": 10, "cancel_non_aggression_pact": 10, "10": 10,
            "request_docking": 11, "request_docking_rights": 11, "11": 11,
            "revoke_docking": 12, "revoke_docking_rights": 12, "12": 12,
            "offer_docking": 13, "offer_docking_rights": 13, "13": 13,
            "revoke_offered_docking": 14, "revoke_offered_docking_rights": 14, "14": 14,
        }
        if isinstance(resolved.get("parameter"), str):
            p_raw = resolved["parameter"].strip()
            if p_raw.lower() in ("", "none", "self", "0"):
                resolved["parameter"] = 0
                _record("parameter", p_raw, 0, "self")
            elif _RE_DIGITS.fullmatch(p_raw):
                resolved["parameter"] = int(p_raw)
            else:
                rid, label = _resolve_from_catalog(op, "parameter", p_raw, _country_candidates(state, loc_idx))
                resolved["parameter"] = rid
                _record("parameter", p_raw, rid, label)
        if isinstance(resolved.get("secondary"), str):
            s_raw = resolved["secondary"].strip()
            norm = re.sub(r"[\s\-]+", "_", s_raw.lower())
            if norm in _FACTION_ACTS:
                rid = _FACTION_ACTS[norm]
                resolved["secondary"] = rid
                _record("secondary", s_raw, rid, norm)
            else:
                raise ValueError(f"SEMANTIC_RESOLVE_NOT_FOUND:{op}:secondary:{s_raw}:candidates=['invite','join','leave','kick','create','dismantle','assume_leadership','guarantee','revoke_guarantee','nap','cancel_nap','request_docking','offer_docking']")
    elif op in ("diplomacy.send_volunteers", "diplomacy.recall_volunteers", "diplomacy.send_lend_lease"):
        if isinstance(resolved.get("parameter"), str):
            p_raw = resolved["parameter"].strip()
            if _RE_DIGITS.fullmatch(p_raw):
                resolved["parameter"] = int(p_raw)
            else:
                rid, label = _resolve_from_catalog(op, "parameter", p_raw, _country_candidates(state, loc_idx))
                resolved["parameter"] = rid
                _record("parameter", p_raw, rid, label)
        if op == "diplomacy.send_volunteers" and isinstance(resolved.get("secondary"), str):
            s_raw = resolved["secondary"].strip().lower()
            resolved["secondary"] = 1 if s_raw in ("1", "true", "air", "air_volunteers") else 0
            _record("secondary", s_raw, resolved["secondary"], "air_volunteers" if resolved["secondary"] else "land_only")
    elif op == "market.sell":
        if isinstance(resolved.get("parameter"), str):
            p_raw = resolved["parameter"].strip()
            if _RE_DIGITS.fullmatch(p_raw):
                resolved["parameter"] = int(p_raw)
            else:
                rid, label = _resolve_from_catalog(op, "parameter", p_raw, _equipment_choice_candidates(state, loc_idx))
                resolved["parameter"] = rid
                _record("parameter", p_raw, rid, label)
        price_in = resolved.get("price")
        amt_in = resolved.get("amount")
        if price_in is not None or amt_in is not None:
            _PRICE_MODES = {"low": 0, "0": 0, "normal": 1, "1": 1, "high": 2, "2": 2, "cancel": 0xfe, "release": 0xfe, "clear_all": 0xff, "clear": 0xff}
            if isinstance(price_in, str):
                mode = _PRICE_MODES.get(re.sub(r"[\s\-]+", "_", price_in.strip().lower()))
                if mode is None:
                    raise ValueError(f"SEMANTIC_RESOLVE_NOT_FOUND:{op}:price:{price_in}:candidates=['low','normal','high','cancel','clear_all']")
            elif _is_int(price_in):
                mode = int(price_in)
            else:
                mode = 1
            qty = 0 if mode == 0xff else (int(amt_in) if _is_int(amt_in) and int(amt_in) > 0 else 100)
            packed = ((mode & 0xff) << 24) | (qty & 0xffffff)
            resolved["secondary"] = packed
            _record("price/amount", {"price": price_in, "amount": amt_in}, packed, f"mode={mode},qty={qty}")
    elif op == "politics.release_nation":
        if isinstance(resolved.get("parameter"), str):
            p_raw = resolved["parameter"].strip()
            if _RE_DIGITS.fullmatch(p_raw):
                resolved["parameter"] = int(p_raw)
            else:
                rels = (state.get("politics") or {}).get("releasable_countries") or []
                entries = []
                for r in rels:
                    if isinstance(r, dict) and _is_int(r.get("country_id")):
                        tg = str(r.get("tag") or "")
                        entries.append({"id": r["country_id"], "label": tg, "keys": [tg] if tg else [], "titles": [_loc_get(loc_idx, tg)] if _loc_get(loc_idx, tg) else [], "preferred": bool(r.get("can_release"))})
                cands = _merge_candidates(entries) if entries else _country_candidates(state, loc_idx)
                rid, label = _resolve_from_catalog(op, "parameter", p_raw, cands)
                resolved["parameter"] = rid
                _record("parameter", p_raw, rid, label)
        if isinstance(resolved.get("secondary"), str):
            _REL_MODES = {"free": 0, "independent": 0, "0": 0, "puppet": 1, "as_puppet": 1, "1": 1, "free_retain_cores": 2, "2": 2, "puppet_retain_cores": 3, "3": 3, "return": 4, "return_territory": 4, "4": 4}
            s_raw = resolved["secondary"].strip()
            norm = re.sub(r"[\s\-]+", "_", s_raw.lower())
            if norm in _REL_MODES:
                resolved["secondary"] = _REL_MODES[norm]
                _record("secondary", s_raw, _REL_MODES[norm], norm)
            else:
                raise ValueError(f"SEMANTIC_RESOLVE_NOT_FOUND:{op}:secondary:{s_raw}:candidates=['free','puppet','puppet_retain_cores','return_territory']")

    for helper_key in ("days", "focus_key", "key", "civs", "amount", "mission", "target", "price"):
        resolved.pop(helper_key, None)

    return resolved, aliases_used

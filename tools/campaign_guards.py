"""Campaign guards shared by digest alerts, pre-wait gates, and MCP receipts.

All checks are pure functions of the structured session state (no visual input):
- real enemies (at war / planned war targets / expected enemies / active justifications)
- frontlines must face real enemies; armies facing only neutral countries are flagged
- divisions inside a frontline army that have no battle-plan order (original "no orders" warning)
- armies over their commander's division cap, armies without an army group
- callable allies not yet called into our wars (native call-to-arms catalog)
- territory lost since the previous observation (frontline review gate)
- pending event choices before advancing time
"""

ZERO_REF = "0000000000000000"


def _mil(state):
    m = state.get("military") if isinstance(state, dict) else None
    return m if isinstance(m, dict) else {}


def _dip(state):
    d = ((state.get("politics") or {}).get("diplomacy") or {}) if isinstance(state, dict) else {}
    return d if isinstance(d, dict) else {}


def _plan(state):
    return (((state or {}).get("strategic_plan") or {}).get("current_plan") or {}) if isinstance(state, dict) else {}


def own_country_id(state):
    snap_cid = ((((state or {}).get("snapshot") or {}).get("state") or {}).get("player_country") or {}).get("id")
    m = (state or {}).get("map") if isinstance(state, dict) else None
    map_cid = m.get("own_country_id") if isinstance(m, dict) else None
    return int(map_cid or snap_cid or 0)


def country_tag_maps(state):
    id_to_tag = {}
    for t in (_dip(state).get("targets") or []):
        if isinstance(t, dict) and t.get("country_id") is not None and t.get("tag"):
            id_to_tag[int(t["country_id"])] = str(t["tag"]).upper()
    m = (state or {}).get("map") if isinstance(state, dict) else None
    raw = m.get("countries") if isinstance(m, dict) else None
    if isinstance(raw, dict):
        for k, v in raw.items():
            try:
                if v:
                    id_to_tag.setdefault(int(k), str(v).upper())
            except (TypeError, ValueError):
                continue
    return id_to_tag, {v: k for k, v in id_to_tag.items()}


def at_war_ids(state):
    ids = set()
    dip = _dip(state)
    for w in (dip.get("war_opponents") or []):
        if isinstance(w, dict) and w.get("country_id") is not None:
            ids.add(int(w["country_id"]))
    for t in (dip.get("targets") or []):
        if isinstance(t, dict) and t.get("at_war") is True and t.get("country_id") is not None:
            ids.add(int(t["country_id"]))
    return ids


def real_enemy_ids(state):
    """Countries the frontlines are allowed to face: at war, planned war targets/expected enemies, active justification targets."""
    ids = set(at_war_ids(state))
    _, tag_to_id = country_tag_maps(state)
    for wp in (_plan(state).get("war_plan") or []):
        if not isinstance(wp, dict):
            continue
        for tag in [wp.get("target_tag")] + list(wp.get("expected_enemies") or []):
            if tag and str(tag).upper() in tag_to_id:
                ids.add(tag_to_id[str(tag).upper()])
    prog = ((_dip(state).get("war_justification") or {}).get("progress_observation") or {})
    for j in (prog.get("active") or []):
        if isinstance(j, dict) and j.get("target_country_id") is not None:
            ids.add(int(j["target_country_id"]))
    return ids


def _map_provinces(state):
    m = (state or {}).get("map") if isinstance(state, dict) else None
    if not isinstance(m, dict) or m.get("available") is not True or not isinstance(m.get("provinces"), list):
        return None
    return {r["id"]: r for r in m["provinces"] if isinstance(r, dict) and isinstance(r.get("id"), int)}


def _front_orders(army):
    return [
        o for o in ((army.get("battle_plan_tree") or {}).get("orders") or [])
        if isinstance(o, dict) and o.get("native_type") == 2 and not o.get("auxiliary") and not o.get("fallback")
    ]


def army_frontline_facing(state):
    """Return {army_index: set(foreign controller ids adjacent to its frontline provinces)} using the runtime map graph."""
    provs = _map_provinces(state)
    if provs is None:
        return None
    own = own_country_id(state)
    out = {}
    for a in ((_mil(state).get("armies") or {}).get("targets") or []):
        if not isinstance(a, dict):
            continue
        orders = _front_orders(a)
        if not orders:
            continue
        facing = set()
        for o in orders:
            for p in (o.get("provinces") or []):
                row = provs.get(p)
                if not row:
                    continue
                for e in (row.get("e") or []):
                    if isinstance(e, (list, tuple)) and e:
                        dst = provs.get(int(e[0]))
                        c = int((dst or {}).get("c") or 0)
                        if c and c != own:
                            facing.add(c)
        out[a.get("index")] = facing
    return out


def find_neutral_frontlines(state):
    """Armies whose frontline faces only countries that are not real enemies (wasted army)."""
    facing = army_frontline_facing(state)
    if not facing:
        return []
    enemies = real_enemy_ids(state)
    id_to_tag, _ = country_tag_maps(state)
    rows = []
    for idx, ctrls in facing.items():
        if ctrls and not (ctrls & enemies):
            a = next((x for x in ((_mil(state).get("armies") or {}).get("targets") or []) if isinstance(x, dict) and x.get("index") == idx), {})
            rows.append({
                "army": idx,
                "facing": sorted(id_to_tag.get(c, f"CID_{c}") for c in ctrls),
                "front_order_ids": [o.get("id") for o in _front_orders(a)],
                "divisions": len(a.get("members") or []),
            })
    return rows


def enemy_border_exists(state):
    provs = _map_provinces(state)
    enemies = real_enemy_ids(state)
    if provs is None or not enemies:
        # Fallback for minimal wartime fixtures that set at_war without full map/diplomacy lists.
        return bool(enemies) or (provs is None and bool((_mil(state).get("war_context") or {}).get("at_war")))
    own = own_country_id(state)
    for r in provs.values():
        if int(r.get("c") or 0) != own:
            continue
        for e in (r.get("e") or []):
            if isinstance(e, (list, tuple)) and e and int((provs.get(int(e[0])) or {}).get("c") or 0) in enemies:
                return True
    return False


def army_task_summary(army):
    """Summarize an army's frontline, area defense, fallback orders, and unassigned divisions."""
    if not isinstance(army, dict):
        return {
            "members": set(),
            "member_count": 0,
            "has_frontline": False,
            "has_area_defense": False,
            "has_fallback": False,
            "has_any_order": False,
            "assigned_unit_ids": set(),
            "unassigned_unit_count": 0,
            "idle_divisions": 0,
            "tree_available": False,
        }
    members = {x for x in (army.get("members") or []) if isinstance(x, str) and x}
    roots = (army.get("frontline_roots") or {}).get("orders") or []
    tree = army.get("battle_plan_tree") if isinstance(army.get("battle_plan_tree"), dict) else {}
    tree_available = tree.get("available") is True
    orders = [o for o in (tree.get("orders") or []) if isinstance(o, dict)]
    has_frontline = bool(roots) or any(
        o.get("native_type") == 2 and not o.get("auxiliary") and not o.get("fallback")
        for o in orders
    )
    has_area_defense = any(o.get("native_type") == 5 for o in orders)
    has_fallback = any(
        o.get("native_type") == 2 and not o.get("auxiliary") and bool(o.get("fallback"))
        for o in orders
    )
    assigned_unit_ids = set()
    for o in orders:
        assigned_unit_ids.update(x for x in (o.get("assigned_units") or []) if isinstance(x, str) and x)
    for r in roots:
        if isinstance(r, dict):
            assigned_unit_ids.update(x for x in (r.get("assigned_units") or []) if isinstance(x, str) and x)
    has_any_order = has_frontline or has_area_defense or has_fallback or bool(assigned_unit_ids)
    if tree_available:
        unassigned_unit_count = len(members - assigned_unit_ids)
    elif has_any_order:
        unassigned_unit_count = 0
    else:
        unassigned_unit_count = len(members)
    if has_frontline:
        idle_divisions = 0
    elif has_area_defense or has_fallback or has_any_order:
        idle_divisions = unassigned_unit_count if unassigned_unit_count >= 2 else 0
    else:
        idle_divisions = len(members)
    return {
        "members": members,
        "member_count": len(members),
        "has_frontline": has_frontline,
        "has_area_defense": has_area_defense,
        "has_fallback": has_fallback,
        "has_any_order": has_any_order,
        "assigned_unit_ids": assigned_unit_ids,
        "unassigned_unit_count": unassigned_unit_count,
        "idle_divisions": idle_divisions,
        "tree_available": tree_available,
    }


def army_is_idle_for_frontline(army):
    """Return True if an army lacks a task or is a mixed garrison/fallback army with >=2 unassigned divisions."""
    if not isinstance(army, dict):
        return False
    summary = army_task_summary(army)
    if summary["has_frontline"]:
        return False
    if summary["has_area_defense"] or summary["has_fallback"] or summary["has_any_order"]:
        return summary["unassigned_unit_count"] >= 2
    if "members" in army:
        return summary["member_count"] >= 1
    if "member_count" in army:
        return int(army.get("member_count") or 0) >= 1
    return True


def find_armies_missing_real_frontline(state):
    """Armies lacking any task (or mixed armies with >=2 unassigned divisions) while a real enemy border exists."""
    if not enemy_border_exists(state):
        return []
    out = []
    for a in ((_mil(state).get("armies") or {}).get("targets") or []):
        if isinstance(a, dict) and a.get("index") is not None and (a.get("members") or []) and army_is_idle_for_frontline(a):
            out.append(a.get("index"))
    return out


def check_frontline_target(state, choice):
    """Reject frontline_create on non-enemy sections or over-stacking a small front while other wartime fronts sit uncovered."""
    opts = state.get("frontline_options") if isinstance(state, dict) else None
    if not isinstance(opts, dict) or not isinstance(opts.get("options"), list):
        return
    row = next((o for o in opts["options"] if isinstance(o, dict) and o.get("index") == choice), None)
    if not row:
        return
    real_ids = real_enemy_ids(state)
    ctrls = {int(c.get("country_id")) for c in (row.get("land_adjacent_controllers") or []) if isinstance(c, dict) and c.get("country_id") is not None}
    if ctrls and not (ctrls & real_ids):
        raise ValueError("FRONTLINE_TARGET_NOT_REAL_ENEMY")
    war_ids = at_war_ids(state)
    if not war_ids:
        return
    assigned_by_sec = {}
    for a in ((_mil(state).get("armies") or {}).get("targets") or []):
        if isinstance(a, dict):
            for r in ((a.get("frontline_roots") or {}).get("orders") or []):
                if isinstance(r, dict) and r.get("front_ref") is not None:
                    assigned_by_sec.setdefault((r.get("front_ref"), r.get("section")), []).append(a.get("index"))
    sec_key = (row.get("front_ref"), row.get("section"))
    cur_assigned = assigned_by_sec.get(sec_key, [])
    prov_cnt = len(row.get("provinces") or [])
    soft_cap = max(1, (prov_cnt + 7) // 8)
    def _is_wartime_opt(o):
        oc = {int(c.get("country_id")) for c in (o.get("land_adjacent_controllers") or []) if isinstance(c, dict) and c.get("country_id") is not None}
        return bool(oc & war_ids)
    uncovered_war = [
        o for o in opts["options"]
        if isinstance(o, dict) and _is_wartime_opt(o)
        and len(assigned_by_sec.get((o.get("front_ref"), o.get("section")), [])) == 0
        and (o.get("front_ref"), o.get("section")) != sec_key
    ]
    if uncovered_war and _is_wartime_opt(row) and len(cur_assigned) >= 1:
        raise ValueError("FRONTLINE_STACKED_WHILE_OTHER_FRONT_UNCOVERED")


def find_idle_armies_while_war_uncovered(state):
    """If at war and >=1 wartime front sector has 0 armies, flag staffed flat armies >=2 idle divs lacking any task."""
    if not at_war_ids(state):
        return {}
    armies_cat = _mil(state).get("armies") or {}
    if "military.frontline_create" not in (armies_cat.get("supported_actions") or []):
        return {}
    idle = []
    for a in (armies_cat.get("targets") or []):
        if not isinstance(a, dict) or a.get("index") is None:
            continue
        if (a.get("training") or {}).get("all_members_owned_flat") is False:
            continue
        if not army_is_idle_for_frontline(a):
            continue
        summary = army_task_summary(a)
        idle_divs = summary["idle_divisions"]
        if idle_divs < 2:
            continue
        entry = {"army": a.get("index"), "members": idle_divs, "idle_divisions": idle_divs}
        if summary["has_area_defense"] or summary["has_fallback"] or summary["has_any_order"]:
            entry["total_members"] = summary["member_count"]
        idle.append(entry)
    if not idle:
        return {}
    try:
        import map_and_tree_intel
        fi = map_and_tree_intel.analyze_frontlines(state)
    except Exception:
        return {}
    sectors = ((fi.get("wartime_front_sectors") or {}).get("sectors") or [])
    uncovered = [s for s in sectors if isinstance(s, dict) and not s.get("assigned_armies")]
    if not uncovered:
        return {}
    return {"idle_armies": idle, "uncovered_sectors": uncovered[:6]}


def _unit_rows(state):
    return {u.get("id"): u for u in (_mil(state).get("units") or []) if isinstance(u, dict) and u.get("id")}


def unit_stationary(u):
    if not isinstance(u, dict):
        return False
    combats = (u.get("combat") or {}).get("memberships") or 0
    return int(u.get("destination") or 0) == 0 and int(combats) == 0 and (u.get("action") or {}).get("code", 1) == 1


def _collect_divisions_missing_order(state, exempt=(), *, stationary_only=True):
    units = _unit_rows(state)
    exempt = set(exempt or ())
    rows = []
    for a in ((_mil(state).get("armies") or {}).get("targets") or []):
        if not isinstance(a, dict):
            continue
        orders = _front_orders(a)
        if not orders:
            continue
        assigned = set()
        for o in ((a.get("battle_plan_tree") or {}).get("orders") or []):
            if isinstance(o, dict):
                assigned.update(x for x in (o.get("assigned_units") or []) if isinstance(x, str))
        missing = [
            uid for uid in (a.get("members") or [])
            if isinstance(uid, str) and uid not in assigned and uid not in exempt
            and (unit_stationary(units.get(uid)) if stationary_only else not unit_stationary(units.get(uid)))
        ]
        if missing:
            rows.append({"army": a.get("index"), "front_order_id": orders[0].get("id"), "divisions": missing[:24], "count": len(missing)})
    return rows


def find_divisions_missing_order(state, exempt=()):
    """Stationary divisions in a frontline army without any battle-plan order (blocking; original 'no orders' warning)."""
    return _collect_divisions_missing_order(state, exempt=exempt, stationary_only=True)


def find_divisions_without_order_non_stationary(state, exempt=()):
    """Moving or in-combat divisions in a frontline army not yet bound to any battle-plan order (advisory until stationary)."""
    return _collect_divisions_missing_order(state, exempt=exempt, stationary_only=False)


def _commander_caps(state):
    caps = {}
    for c in ((_mil(state).get("commanders") or {}).get("targets") or []):
        ldr = (c.get("leader") if isinstance(c, dict) else None) or {}
        if ldr.get("id"):
            caps[ldr["id"]] = ldr
    return caps


def find_armies_over_cap(state):
    caps = _commander_caps(state)
    rows = []
    for a in ((_mil(state).get("armies") or {}).get("targets") or []):
        if not isinstance(a, dict):
            continue
        lid = a.get("leader_ref") if "leader_ref" in a else a.get("leader")
        ldr = caps.get(lid) or {}
        cap = ldr.get("max_divisions")
        n = len(a.get("members") or [])
        if isinstance(cap, int) and cap > 0 and n > cap:
            rows.append({"army": a.get("index"), "members": n, "max_divisions": cap, "excess": n - cap})
    return rows


def find_actionable_over_cap_armies(state):
    """Return over-cap armies that have non-combat divisions and free slots elsewhere or split/create support."""
    over = find_armies_over_cap(state)
    if not over:
        return []
    mil = _mil(state)
    armies_cat = mil.get("armies") or {}
    targets = [a for a in (armies_cat.get("targets") or []) if isinstance(a, dict)]
    sup_ops = set(armies_cat.get("supported_actions") or ())
    caps = _commander_caps(state)
    units = _unit_rows(state)
    total_free = 0
    for a in targets:
        lid = a.get("leader_ref") if "leader_ref" in a else a.get("leader")
        cap = (caps.get(lid) or {}).get("max_divisions")
        n = len(a.get("members") or [])
        if isinstance(cap, int) and cap > 0 and cap > n:
            total_free += (cap - n)
    can_split = "military.army_split_half" in sup_ops
    can_create = "military.army_create" in sup_ops
    out = []
    by_idx = {a.get("index"): a for a in targets if a.get("index") is not None}
    for row in over:
        a = by_idx.get(row["army"])
        if not a:
            continue
        movable = [
            uid for uid in (a.get("members") or [])
            if isinstance(uid, str) and int(((units.get(uid) or {}).get("combat") or {}).get("memberships") or 0) == 0
        ]
        flat = (a.get("training") or {}).get("all_members_owned_flat", a.get("eligible", True))
        if not movable:
            continue
        if total_free > 0 or ((can_split or can_create) and len(a.get("members") or []) >= 2 and flat is not False):
            out.append({
                **row,
                "movable_count": len(movable),
                "sample_units": movable[:8],
                "total_free_slots_elsewhere": total_free,
                "can_split_half": bool(can_split and flat is not False and len(a.get("members") or []) >= 2),
            })
    return out


def find_armies_without_group(state):
    """>=2 staffed armies outside any army group while a Field Marshal exists or a General can be promoted."""
    mil = _mil(state)
    groups = mil.get("army_groups") or {}
    armies = mil.get("armies") or {}
    if groups.get("available") is not True or "military.army_group_create" not in (armies.get("supported_actions") or []):
        return {}
    loose = [
        a.get("index") for a in (armies.get("targets") or [])
        if isinstance(a, dict) and (a.get("members") or [])
        and not (a.get("parent_army_group_index") or 0)
        and a.get("parent_army_group_ref") in (None, "", ZERO_REF)
    ]
    if len(loose) < 2:
        return {}
    caps = _commander_caps(state)
    group_leaders = {g.get("leader_ref") for g in (groups.get("targets") or []) if isinstance(g, dict)}
    idle_fm = [l for l in caps.values() if l.get("rank_code") == 0 and l.get("id") not in group_leaders]
    promotable = [l for l in caps.values() if l.get("rank_code") == 1 and l.get("can_promote") is True]
    if not idle_fm and not promotable:
        return {}
    return {
        "armies_without_group": loose,
        "existing_groups": [g.get("index") for g in (groups.get("targets") or []) if isinstance(g, dict)],
        "idle_field_marshals": [{"id": l.get("id"), "name": l.get("name"), "max_armies": l.get("max_armies")} for l in idle_fm][:6],
        "promotable_generals": [{"id": l.get("id"), "name": l.get("name")} for l in promotable][:6],
    }


def find_callable_allies(state):
    """Allies the native call-to-arms catalog says can be called into our current wars (excluding recent pending calls)."""
    if not at_war_ids(state):
        return []
    dip = _dip(state)
    cur_raw = int(((((state or {}).get("snapshot") or {}).get("state") or {}).get("date") or {}).get("raw") or 0)
    pending_pairs = {
        (p.get("ally_country_id"), p.get("enemy_country_id"))
        for p in (dip.get("pending_call_allies") or [])
        if isinstance(p, dict)
    }
    for rec in (((state or {}).get("strategic_plan") or {}).get("called_allies") or []):
        if isinstance(rec, dict) and rec.get("ally_country_id") is not None and rec.get("enemy_country_id") is not None:
            sent_raw = rec.get("raw")
            if not isinstance(sent_raw, int) or cur_raw < sent_raw or cur_raw - sent_raw < 48:
                pending_pairs.add((rec.get("ally_country_id"), rec.get("enemy_country_id")))
    native_rows = dip.get("callable_allies")
    if isinstance(native_rows, list) and "diplomacy.call_ally" in (dip.get("supported_actions") or []):
        return [
            {
                "ally_country_id": c.get("ally_country_id"),
                "ally_tag": c.get("ally_tag"),
                "ally_name": c.get("ally_name"),
                "enemy_country_id": c.get("enemy_country_id"),
                "enemy_tag": c.get("enemy_tag"),
                "enemy_name": c.get("enemy_name"),
            }
            for c in native_rows
            if isinstance(c, dict)
            and c.get("ally_country_id") is not None
            and c.get("enemy_country_id") is not None
            and (c.get("ally_country_id"), c.get("enemy_country_id")) not in pending_pairs
        ]
    cta = dip.get("call_to_arms") or {}
    if cta.get("available") is not True or cta.get("supported") is not True:
        return []
    war_ids = sorted(at_war_ids(state))
    default_enemy = war_ids[0] if war_ids else None
    return [
        {
            "ally_country_id": c.get("country_id"),
            "ally_tag": c.get("tag"),
            "enemy_country_id": c.get("enemy_country_id", default_enemy),
            "relation": c.get("relation"),
        }
        for c in (cta.get("candidates") or [])
        if isinstance(c, dict)
        and c.get("can_call") is True
        and c.get("already_in_our_wars") is not True
        and (c.get("country_id"), c.get("enemy_country_id", default_enemy)) not in pending_pairs
    ]


def pending_event_choices(state):
    ev = (state or {}).get("events") if isinstance(state, dict) else None
    if not isinstance(ev, dict) or ev.get("available") is False:
        return []
    return [
        {
            "id": e.get("id"),
            "title": e.get("title"),
            "options": [{"index": o.get("index"), "text": o.get("text")} for o in (e.get("options") or []) if isinstance(o, dict)],
        }
        for e in (ev.get("events") or [])
        if isinstance(e, dict) and e.get("id") is not None
    ]


def control_snapshot(state):
    provs = _map_provinces(state)
    if provs is None:
        return None
    return {pid: int(r.get("c") or 0) for pid, r in provs.items()}


def territory_changes(state, prev_control):
    """Compare the runtime map with the previous control snapshot; returns (lost, gained) province rows."""
    cur = control_snapshot(state)
    if cur is None or not prev_control:
        return [], []
    own = own_country_id(state)
    enemies = at_war_ids(state)
    id_to_tag, _ = country_tag_maps(state)
    provs = _map_provinces(state) or {}
    loc_entries = ((state.get("localization") or {}).get("entries") or {}) if isinstance(state, dict) else {}
    lost, gained = [], []
    for pid, c in cur.items():
        before = prev_control.get(pid)
        if before is None or before == c:
            continue
        row = provs.get(pid) or {}
        sid = row.get("s")
        item = {"province": pid, "state_id": sid, "vp": row.get("vp", 0)}
        sname = loc_entries.get(f"STATE_{sid}") if sid else None
        if sname:
            item["state_name"] = sname
        pname = loc_entries.get(f"VICTORY_POINTS_{pid}")
        if pname:
            item["province_name"] = pname
        if before == own and c != own and c > 0 and (not enemies or c in enemies or row.get("o") == own):
            item["now_controller"] = id_to_tag.get(c, f"CID_{c}")
            lost.append(item)
        elif c == own and before != own:
            item["from_controller"] = id_to_tag.get(before, f"CID_{before}")
            gained.append(item)
    return lost, gained


FRONTLINE_REVIEW_OPS = frozenset({
    "military.frontline_create", "military.frontline_delete", "military.plan_assign", "military.army_assign",
    "military.move", "military.redeploy", "military.attack", "military.offensive_create",
    "military.offensive_create_selected", "military.plan_enable", "military.army_fill",
    "military.fallback_create", "military.area_defense_create",
})


def find_unguarded_coastal_ports(state):
    """During war, classify own-controlled coastal ports into unguarded (needs dispatch) vs en-route (wait for arrival)."""
    if not isinstance(state, dict) or not at_war_ids(state):
        return None
    own = own_country_id(state)
    provs = _map_provinces(state)
    if not own or not provs:
        return None
    present_counts = {}
    incoming_counts = {}
    for u in (_mil(state).get("units") or []):
        if not isinstance(u, dict):
            continue
        p = u.get("province")
        d = u.get("destination")
        if isinstance(p, int) and p > 0:
            present_counts[p] = present_counts.get(p, 0) + 1
        if isinstance(d, int) and d > 0 and d != p:
            incoming_counts[d] = incoming_counts.get(d, 0) + 1
    loc_entries = (((state.get("localization") or {}).get("entries")) or {}) if isinstance(state.get("localization"), dict) else {}
    unguarded = []
    en_route = []
    states_set = []
    seen_states = set()
    for pid, row in provs.items():
        if row.get("c") != own or row.get("port") is not True:
            continue
        pres = present_counts.get(pid, 0)
        if pres > 0:
            continue
        inc = incoming_counts.get(pid, 0)
        sid = row.get("s")
        item = {
            "province": pid,
            "state_id": sid,
            "vp": int(row.get("vp") or 0),
            "present_units": 0,
            "incoming_units": inc,
        }
        sname = loc_entries.get(f"STATE_{sid}") if sid else None
        if sname:
            item["state_name"] = sname
        pname = loc_entries.get(f"VICTORY_POINTS_{pid}")
        if pname:
            item["province_name"] = pname
        if inc > 0:
            en_route.append(item)
        else:
            unguarded.append(item)
            if isinstance(sid, int) and sid > 0 and sid not in seen_states:
                seen_states.add(sid)
                states_set.append(sid)
    if not unguarded and not en_route:
        return None
    unguarded.sort(key=lambda x: (-x["vp"], x["province"]))
    en_route.sort(key=lambda x: (-x["vp"], x["province"]))
    en_route_labels = ", ".join(
        f"{p.get('province_name') or p['province']} (id={p['province']}, incoming={p['incoming_units']})"
        for p in en_route[:8]
    )
    if unguarded and en_route:
        hint = (
            "Unguarded wartime coastal port(s) detected — enemy naval invasions prioritize undefended ports! "
            "Shortcut: call hoi4_macro(macro='garrison_unguarded_ports', params={'army_index': <reserve_army>}) "
            "or military.area_defense_create(army_index, secondary=6, states=[...]) "
            "(secondary=6 guards Ports+VPs, 70 guards Ports+Coastlines+VPs). "
            f"Do NOT dispatch duplicate troops to en-route port(s) [{en_route_labels}]; reinforcements are already marching and just need time to arrive."
        )
    elif unguarded:
        hint = (
            "Unguarded wartime coastal port(s) detected — enemy naval invasions prioritize undefended ports! "
            "Shortcut: call hoi4_macro(macro='garrison_unguarded_ports', params={'army_index': <reserve_army>}) "
            "or military.area_defense_create(army_index, secondary=6, states=[...]) "
            "(secondary=6 guards Ports+VPs, 70 guards Ports+Coastlines+VPs)."
        )
    else:
        hint = (
            f"All empty wartime coastal port(s) [{en_route_labels}] already have reinforcements en route — "
            "no additional garrison dispatch needed; wait for divisions to arrive."
        )
    return {
        "blocking": False,
        "count": len(unguarded),
        "en_route_count": len(en_route),
        "ports": unguarded[:16],
        "en_route_ports": en_route[:16],
        "recommended_area_defense_states": states_set[:16],
        "hint": hint,
    }


def find_defense_plan_due(state):
    """Return monthly defense-state prompt info while at war when unconfigured or >= 30d elapsed."""
    if not isinstance(state, dict):
        return None
    import strategic_planner

    sched = strategic_planner.evaluate_plan_schedules(state)
    if not sched.get("defense_monthly_due"):
        return None
    overview = strategic_planner.build_defense_states_overview(state)
    def_plan = overview.get("defense_plan") or {}
    return {
        "reason": "monthly_due" if def_plan.get("configured") else "unconfigured_at_war",
        "interval_days": strategic_planner.DEFENSE_MONTH_DAYS,
        "due_in_days": sched.get("defense_due_in_days"),
        "capital_state_id": overview.get("capital_state_id"),
        "controlled_state_count": overview.get("controlled_state_count", 0),
        "current_guarded_state_ids": def_plan.get("guarded_state_ids") or [],
        "dropped_last": def_plan.get("dropped_states") or [],
        "candidate_states": (overview.get("controlled_states") or [])[:24],
    }

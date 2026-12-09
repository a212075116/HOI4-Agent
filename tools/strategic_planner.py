"""Dual-cadence Global Strategic Planning tracker for HOI4-Agent-Bridge sessions.

Maintains two independent, non-conflicting planning schedules:
1. Default Semi-Annual Global Planning (`SEMI_ANNUAL_HOURS = 4320`, every 180 game days),
   plus mandatory Campaign Opening Global Audit before advancing time at campaign start.
2. Optional LLM-defined Custom Planning Cadence (`custom_interval_days` and/or
   `custom_next_review_date`), which fires independently without delaying or
   disabling the default 6-month global review schedule.
"""

from collections import deque
import copy
import math
import re

SEMI_ANNUAL_DAYS = 180
SEMI_ANNUAL_HOURS = SEMI_ANNUAL_DAYS * 24
DEFENSE_MONTH_DAYS = 30
DEFENSE_MONTH_HOURS = DEFENSE_MONTH_DAYS * 24
VALID_PLAY_MODES = ("competitive_master", "feature_test")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_POPUP_ESC_RE = re.compile(r"(?:\x12[A-Z0-9]{2,4}|\x11.)")


def _clean_popup_text(text):
    if not isinstance(text, str):
        return ""
    return " ".join(_POPUP_ESC_RE.sub("", text).split())


def detect_country_defeat(state, prev_state=None):
    """Detect player country capitulation or war-loss puppet/annexation from structured state."""
    if not isinstance(state, dict):
        return None
    if isinstance(state.get("country_defeated"), dict):
        return state["country_defeated"]
    if isinstance(prev_state, dict) and isinstance(prev_state.get("country_defeated"), dict):
        return copy.deepcopy(prev_state["country_defeated"])

    mil = state.get("military") if isinstance(state.get("military"), dict) else {}
    if mil.get("available") is False:
        return None
    wc = mil.get("war_context") if isinstance(mil.get("war_context"), dict) else {}
    has_cap = bool((wc.get("capitulation") or {}).get("has_capitulated") is True)
    raw_units = mil.get("units")
    has_unit_list = isinstance(raw_units, list)
    unit_cnt = len(raw_units) if has_unit_list else None

    pol = state.get("politics") if isinstance(state.get("politics"), dict) else {}
    dip_targets = ((pol.get("diplomacy") or {}).get("targets") or [])
    cur_at_war = bool(wc.get("at_war")) or any(
        isinstance(t, dict) and t.get("at_war") is True for t in dip_targets
    )
    peace_pending = bool(((pol.get("peace") or {}).get("pending")) is True)

    prev_at_war = False
    prev_unit_cnt = 0
    if isinstance(prev_state, dict):
        pmil = prev_state.get("military") if isinstance(prev_state.get("military"), dict) else {}
        pwc = pmil.get("war_context") if isinstance(pmil.get("war_context"), dict) else {}
        pdip = (((prev_state.get("politics") or {}).get("diplomacy") or {}).get("targets") or [])
        prev_at_war = bool(pwc.get("at_war")) or any(
            isinstance(t, dict) and t.get("at_war") is True for t in pdip
        )
        punits = pmil.get("units")
        prev_unit_cnt = len(punits) if isinstance(punits, list) else 0

    tag = (
        ((state.get("research") or {}).get("country") or {}).get("tag")
        or (((state.get("snapshot") or {}).get("state") or {}).get("player_country") or {}).get("tag")
        or ""
    )
    popups = ((state.get("events") or {}).get("popups") or [])
    peace_popups = [
        p for p in popups
        if isinstance(p, dict) and p.get("kind") == "CPeaceSummaryPopUpWindow"
    ]
    own_peace_loss_popup = None
    for p in peace_popups:
        raw_desc = str(p.get("description") or "")
        low_clean = _clean_popup_text(raw_desc).lower()
        mentions_own = bool(tag and (f"\x12{tag}" in raw_desc or tag.lower() in low_clean))
        loss_word = any(w in low_clean for w in ("puppeted", "annexed", "took ", "liberated", "changed government"))
        if prev_at_war or (mentions_own and loss_word):
            own_peace_loss_popup = p
            break

    wiped_after_war = (
        prev_at_war
        and prev_unit_cnt > 0
        and not cur_at_war
        and has_unit_list
        and unit_cnt == 0
        and not peace_pending
    )
    popup_zero_army_loss = (
        own_peace_loss_popup is not None
        and not cur_at_war
        and has_unit_list
        and unit_cnt == 0
        and not peace_pending
    )
    if not (has_cap or wiped_after_war or popup_zero_army_loss):
        return None

    raw_now, iso_now = _extract_raw_and_iso(state)
    p_obj = own_peace_loss_popup or (peace_popups[0] if peace_popups else None)
    title = _clean_popup_text((p_obj or {}).get("title")) or ("Capitulated" if has_cap else "War Defeat")
    desc = _clean_popup_text((p_obj or {}).get("description"))
    if not desc:
        desc = (
            "Player country has capitulated."
            if has_cap
            else f"Player country lost the war (divisions dropped from {prev_unit_cnt} to 0 and war ended)."
        )
    return {
        "code": "CAPITULATED",
        "has_capitulated": has_cap,
        "detected_raw": raw_now,
        "detected_date": iso_now,
        "title": title,
        "summary": desc,
    }


def _extract_raw_and_iso(state):
    snap = (state or {}).get("snapshot") or {}
    d = (snap.get("state") or {}).get("date") or {}
    raw = d.get("raw")
    raw_int = int(raw) if isinstance(raw, int) else 0
    if d.get("year") and d.get("month") and d.get("day"):
        iso = f"{int(d['year']):04d}-{int(d['month']):02d}-{int(d['day']):02d}"
    else:
        iso = None
    return raw_int, iso


def _extract_pp(state):
    pol = (state or {}).get("politics") if isinstance(state, dict) else {}
    val = ((pol or {}).get("summary") or {}).get("political_power")
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return float(val)
    return None


def normalize_pp_triggers(items):
    """Validate `pp_triggers` list supplied through `hoi4_plan`."""
    if not isinstance(items, list):
        raise ValueError("PP_TRIGGERS_LIST_REQUIRED")
    out = []
    seen_pp = set()
    for raw in items[:12]:
        if isinstance(raw, (int, float)) and not isinstance(raw, bool):
            val_num = int(raw) if isinstance(raw, int) or float(raw).is_integer() else round(float(raw), 1)
            raw = {"threshold": raw, "label": f"PP {val_num}", "once": True}
        elif not isinstance(raw, dict):
            raise ValueError("PP_TRIGGER_OBJECT_REQUIRED")
        raw_pp = raw.get("pp") if "pp" in raw else raw.get("threshold")
        if not isinstance(raw_pp, (int, float)) or isinstance(raw_pp, bool):
            raise ValueError("PP_TRIGGER_THRESHOLD_NUMERIC_REQUIRED")
        pp_val = round(float(raw_pp), 1)
        if not (1.0 <= pp_val <= 2000.0):
            raise ValueError("PP_TRIGGER_THRESHOLD_MUST_BE_1_TO_2000")
        if pp_val in seen_pp:
            continue
        seen_pp.add(pp_val)
        pp_num = int(pp_val) if pp_val.is_integer() else pp_val
        purpose = str(raw.get("purpose") or raw.get("action") or raw.get("label") or "").strip()[:200]
        label = str(raw.get("label") or purpose or f"PP {pp_num}").strip()[:200]
        out.append({
            "pp": pp_val,
            "threshold": pp_num,
            "purpose": purpose,
            "label": label,
            "once": bool(raw.get("once", True)),
            "triggered": bool(raw.get("triggered", False)),
        })
    out.sort(key=lambda x: x["pp"])
    return out


def _defense_schedule_default():
    return {
        "interval_days": DEFENSE_MONTH_DAYS,
        "last_review_raw": None,
        "next_due_raw": None,
    }


def active_frontline_state_ids(state):
    """Return sorted own-controlled state IDs currently bordering an active war enemy (pure live map.observe)."""
    if not isinstance(state, dict):
        return []
    m = state.get("map") if isinstance(state.get("map"), dict) else {}
    provs = m.get("provinces") if isinstance(m.get("provinces"), list) else []
    if not provs:
        return []
    own_cid = int(
        m.get("own_country_id")
        or ((((state.get("snapshot") or {}).get("state") or {}).get("player_country") or {}).get("id") or 0)
    )
    if own_cid <= 0:
        return []
    war_ids = set()
    try:
        import campaign_guards as cg
        war_ids.update(int(x) for x in (cg.at_war_ids(state) or ()) if isinstance(x, int) and x > 0)
    except Exception:
        pass
    dip = ((state.get("politics") or {}).get("diplomacy") or {}) if isinstance(state.get("politics"), dict) else {}
    for w in (dip.get("war_opponents") or []):
        if isinstance(w, dict) and isinstance(w.get("country_id"), int) and w["country_id"] > 0:
            war_ids.add(int(w["country_id"]))
    for t in (dip.get("targets") or []):
        if isinstance(t, dict) and t.get("at_war") is True and isinstance(t.get("country_id"), int) and t["country_id"] > 0:
            war_ids.add(int(t["country_id"]))
    if not war_ids:
        return []
    prov_ctrl = {}
    for p in provs:
        if isinstance(p, dict) and isinstance(p.get("id"), int):
            prov_ctrl[p["id"]] = int(p.get("c") or 0)
    front_sids = set()
    for p in provs:
        if not isinstance(p, dict) or int(p.get("c") or 0) != own_cid:
            continue
        sid = p.get("s")
        if not isinstance(sid, int) or sid <= 0:
            continue
        for edge in (p.get("e") or []):
            if isinstance(edge, (list, tuple)) and edge:
                dst = int(edge[0])
                kind = int(edge[1]) if len(edge) > 1 else 0
                if kind not in (0, 1, 2):
                    continue
            elif isinstance(edge, int):
                dst = edge
            else:
                continue
            if prov_ctrl.get(dst, 0) in war_ids:
                front_sids.add(sid)
                break
    return sorted(front_sids)


def resolve_lure_states(state, raw_lure_states):
    """Resolve optional elastic-defense `lure_states` (state IDs or localized names) to `(labels, sorted_ids)`."""
    if not isinstance(raw_lure_states, list):
        raise ValueError("LURE_STATES_LIST_REQUIRED")
    topo = _collect_state_topology(state)
    name_to_id = {}
    for sid, nm in (topo.get("state_names") or {}).items():
        if nm:
            name_to_id[str(nm).strip().lower()] = int(sid)
    labels = []
    ids = []
    seen = set()
    for item in raw_lure_states[:24]:
        sid = None
        if isinstance(item, int) and not isinstance(item, bool) and item > 0:
            sid = int(item)
        elif isinstance(item, str):
            s = item.strip()
            if not s:
                continue
            if s.isdigit():
                sid = int(s)
            else:
                sid = name_to_id.get(s.lower())
                if sid is None:
                    for nm_l, k_sid in name_to_id.items():
                        if s.lower() in nm_l:
                            sid = k_sid
                            break
        if sid is not None and sid > 0 and sid not in seen:
            seen.add(sid)
            ids.append(sid)
            labels.append((topo.get("state_names") or {}).get(sid) or str(sid))
        elif isinstance(item, str) and item.strip():
            labels.append(item.strip())
    return labels, sorted(ids)


def _defense_plan_default():
    return {
        "configured": False,
        "updated_raw": None,
        "updated_date": None,
        "raw_selection": [],
        "guarded_state_ids": [],
        "guarded_states": [],
        "core_kept_ids": [],
        "contiguous_kept_ids": [],
        "dropped_states": [],
        "unresolved_states": [],
        "capital_state_id": None,
    }


def _collect_state_topology(state):
    """Extract state graph, localized names, controlled states, cores, capital, and frontline flags from runtime map."""
    m = (state.get("map") if isinstance(state, dict) else None) or {}
    provs = m.get("provinces") if isinstance(m.get("provinces"), list) else []
    own_cid = int(
        m.get("own_country_id")
        or ((((state.get("snapshot") or {}).get("state") or {}).get("player_country") or {}).get("id") or 0)
    ) if isinstance(state, dict) else 0
    loc_entries = (((state.get("localization") or {}).get("entries") or {}) if isinstance(state, dict) else {})
    dip = ((((state.get("politics") or {}).get("diplomacy") or {}) if isinstance(state, dict) else {}) or {})
    war_ids = {int(w["country_id"]) for w in (dip.get("war_opponents") or []) if isinstance(w, dict) and w.get("country_id") is not None}
    for t in (dip.get("targets") or []):
        if isinstance(t, dict) and t.get("at_war") is True and t.get("country_id") is not None:
            war_ids.add(int(t["country_id"]))

    state_adj = {}
    prov_state = {}
    prov_ctrl = {}
    controlled_states = set()
    owned_states = set()
    all_states = set()
    prov_count = {}
    vp_total = {}
    frontline_states = set()
    state_names = {}

    for k, v in loc_entries.items():
        if isinstance(k, str) and k.startswith("STATE_") and v:
            tail = k[6:]
            if tail.isdigit():
                state_names[int(tail)] = str(v)
    for loc in ((((state.get("construction") or {}).get("locations") or []) if isinstance(state, dict) else [])):
        if isinstance(loc, dict) and isinstance(loc.get("id"), int):
            sn = str(((loc.get("decision_info") or {}).get("state_name")) or "").strip()
            if sn and loc["id"] not in state_names:
                state_names[loc["id"]] = sn

    for p in provs:
        if not isinstance(p, dict):
            continue
        pid = p.get("id")
        sid = p.get("s")
        if not isinstance(pid, int) or not isinstance(sid, int) or sid <= 0:
            continue
        prov_state[pid] = sid
        prov_ctrl[pid] = int(p.get("c") or 0)
        all_states.add(sid)
        state_adj.setdefault(sid, set())
        if int(p.get("o") or 0) == own_cid and own_cid > 0:
            owned_states.add(sid)
        if int(p.get("c") or 0) == own_cid and own_cid > 0:
            controlled_states.add(sid)
            prov_count[sid] = prov_count.get(sid, 0) + 1
            vp_total[sid] = vp_total.get(sid, 0) + max(0, int(p.get("vp") or 0))

    for p in provs:
        if not isinstance(p, dict):
            continue
        pid = p.get("id")
        s1 = prov_state.get(pid)
        if not s1:
            continue
        c1 = prov_ctrl.get(pid, 0)
        for edge in (p.get("e") or []):
            if not isinstance(edge, (list, tuple)) or len(edge) < 2:
                continue
            nid, kind = edge[0], edge[1]
            if not isinstance(nid, int) or kind not in (0, 1, 2, 3):
                continue
            s2 = prov_state.get(nid)
            if s2 and s2 != s1:
                state_adj.setdefault(s1, set()).add(s2)
                state_adj.setdefault(s2, set()).add(s1)
            if c1 == own_cid and own_cid > 0:
                c2 = prov_ctrl.get(nid, 0)
                if c2 > 0 and c2 != own_cid and (not war_ids or c2 in war_ids):
                    frontline_states.add(s1)

    has_runtime_cores = isinstance(m.get("own_core_states"), list)
    core_states = (
        {int(s) for s in m["own_core_states"] if isinstance(s, int) and s > 0}
        if has_runtime_cores
        else set(owned_states)
    )
    cap_raw = m.get("capital_state_id")
    capital_sid = int(cap_raw) if isinstance(cap_raw, int) and cap_raw > 0 else None
    if capital_sid is None and (core_states & controlled_states):
        capital_sid = max(
            (core_states & controlled_states),
            key=lambda s: (vp_total.get(s, 0), prov_count.get(s, 0), -s),
        )

    ctrl_cores = core_states & controlled_states
    if capital_sid and capital_sid in ctrl_cores:
        homeland_cores = {capital_sid}
        q = deque([capital_sid])
        while q:
            cur = q.popleft()
            for nxt in state_adj.get(cur, ()):
                if nxt in ctrl_cores and nxt not in homeland_cores:
                    homeland_cores.add(nxt)
                    q.append(nxt)
    else:
        homeland_cores = set(ctrl_cores)

    return {
        "map_available": bool(m.get("available") is True),
        "own_cid": own_cid,
        "all_states": all_states,
        "controlled_states": controlled_states,
        "core_states": core_states,
        "capital_state_id": capital_sid,
        "homeland_cores": homeland_cores,
        "state_adj": state_adj,
        "state_names": state_names,
        "prov_count": prov_count,
        "vp_total": vp_total,
        "frontline_states": frontline_states,
    }


def resolve_guarded_states(state, raw_selection):
    """Validate LLM `guarded_states` selection: enforce contiguity from homeland, keeping disconnected cores."""
    if not isinstance(raw_selection, list):
        raise ValueError("GUARDED_STATES_LIST_REQUIRED")
    topo = _collect_state_topology(state)
    all_states = topo["all_states"]
    state_names = topo["state_names"]
    core_states = topo["core_states"]
    homeland_cores = topo["homeland_cores"]
    state_adj = topo["state_adj"]
    cap_sid = topo["capital_state_id"]
    vp_total = topo["vp_total"]

    known_universe = set(all_states) | set(state_names) | set(core_states)
    by_exact = {}
    for sid, nm in state_names.items():
        key = " ".join(nm.split()).casefold()
        if key and key not in by_exact:
            by_exact[key] = sid

    resolved_ids = []
    seen = set()
    unresolved = []
    for raw_item in raw_selection:
        if isinstance(raw_item, bool):
            raise ValueError("GUARDED_STATE_ITEM_INVALID")
        sid = None
        if isinstance(raw_item, int):
            if raw_item > 0 and (not all_states or raw_item in all_states):
                sid = raw_item
        else:
            token = str(raw_item or "").strip()
            if not token:
                continue
            up = token.upper()
            if token.isdigit():
                cand = int(token)
                if cand > 0 and (not all_states or cand in all_states):
                    sid = cand
            elif up.startswith("STATE_") and up[6:].isdigit():
                cand = int(up[6:])
                if cand > 0 and (not all_states or cand in all_states):
                    sid = cand
            else:
                low = " ".join(token.split()).casefold()
                if low in by_exact:
                    sid = by_exact[low]
                else:
                    sub_hits = [s for s, nm in state_names.items() if low in nm.casefold()]
                    if len(sub_hits) == 1:
                        sid = sub_hits[0]
        if sid is None:
            unresolved.append(raw_item)
        elif sid not in seen:
            seen.add(sid)
            resolved_ids.append(sid)

    selected_set = set(resolved_ids)
    if not selected_set:
        reachable = set()
    elif not state_adj:
        reachable = set(selected_set)
    else:
        if selected_set & homeland_cores:
            seed = set(selected_set & homeland_cores)
        elif homeland_cores:
            seed = {s for s in selected_set if state_adj.get(s, set()) & homeland_cores}
        else:
            seen_comp = set()
            comps = []
            for s in sorted(selected_set):
                if s in seen_comp:
                    continue
                comp = {s}
                seen_comp.add(s)
                cq = deque([s])
                while cq:
                    cur = cq.popleft()
                    for nxt in state_adj.get(cur, ()):
                        if nxt in selected_set and nxt not in seen_comp:
                            seen_comp.add(nxt)
                            comp.add(nxt)
                            cq.append(nxt)
                comps.append(comp)
            seed = max(comps, key=lambda c: (len(c), sum(vp_total.get(x, 0) for x in c), -min(c))) if comps else set()
        reachable = set(seed)
        bfs_q = deque(sorted(seed))
        while bfs_q:
            cur = bfs_q.popleft()
            for nxt in state_adj.get(cur, ()):
                if nxt in selected_set and nxt not in reachable:
                    reachable.add(nxt)
                    bfs_q.append(nxt)

    kept_ids = []
    guarded_rows = []
    core_kept = []
    contiguous_kept = []
    dropped = []
    for sid in resolved_ids:
        is_core = sid in core_states
        is_cap = bool(cap_sid and sid == cap_sid)
        nm = state_names.get(sid)
        if is_core or sid in reachable or (not known_universe):
            kept_ids.append(sid)
            if is_core:
                core_kept.append(sid)
            else:
                contiguous_kept.append(sid)
            guarded_rows.append({
                "state_id": sid,
                **({"state_name": nm} if nm else {}),
                "is_core": is_core,
                **({"is_capital": True} if is_cap else {}),
            })
        else:
            dropped.append({
                "state_id": sid,
                **({"state_name": nm} if nm else {}),
                "is_core": False,
                "reason": "non_contiguous_non_core",
            })

    return {
        "guarded_state_ids": kept_ids,
        "guarded_states": guarded_rows,
        "evaluated_state_ids": sorted(all_states),
        "core_kept_ids": core_kept,
        "contiguous_kept_ids": contiguous_kept,
        "dropped_states": dropped,
        "unresolved_states": unresolved,
        "capital_state_id": cap_sid,
    }


def build_defense_states_overview(state):
    """Build controlled-state inventory + current defense plan for `hoi4_inspect_domain('military', 'defense')`."""
    topo = _collect_state_topology(state)
    plan_state = ensure_strategic_plan(state)
    def_plan = plan_state.get("defense_plan") or {}
    sched = evaluate_plan_schedules(state)
    guarded_set = set(def_plan.get("guarded_state_ids") or ())
    controlled_sorted = sorted(
        topo["controlled_states"],
        key=lambda s: (
            0 if s == topo["capital_state_id"] else (1 if s in topo["frontline_states"] else 2),
            0 if s in topo["core_states"] else 1,
            -topo["vp_total"].get(s, 0),
            s,
        ),
    )
    rows = []
    for sid in controlled_sorted:
        rows.append({
            "state_id": sid,
            **({"state_name": topo["state_names"][sid]} if sid in topo["state_names"] else {}),
            "is_core": sid in topo["core_states"],
            "is_capital": bool(topo["capital_state_id"] and sid == topo["capital_state_id"]),
            "is_frontline": sid in topo["frontline_states"],
            "provinces": topo["prov_count"].get(sid, 0),
            "vp": topo["vp_total"].get(sid, 0),
            "currently_guarded": sid in guarded_set,
            "adjacent_state_ids": sorted(topo["state_adj"].get(sid, ()))[:16],
        })
    return {
        "map_available": topo["map_available"],
        "capital_state_id": topo["capital_state_id"],
        "controlled_state_count": len(rows),
        "defense_plan": def_plan,
        "schedule": {
            "defense_monthly_due": sched.get("defense_monthly_due"),
            "defense_due_in_days": sched.get("defense_due_in_days"),
            "interval_days": DEFENSE_MONTH_DAYS,
        },
        "rule": (
            "Select guarded_states monthly (30d) or proactively via hoi4_plan. Selected non-core states must form a "
            "contiguous chain from homeland without skipping intermediate states; disconnected core states are kept, "
            "while disconnected non-core states are automatically dropped."
        ),
        "controlled_states": rows,
    }


def ensure_strategic_plan(state):
    """Initialize or return the structured `strategic_plan` dict attached to `state`."""
    existing = state.get("strategic_plan") if isinstance(state, dict) else None
    if isinstance(existing, dict) and existing.get("schema") == "hoi4-strategic-plan-v1":
        existing.setdefault("current_plan", {}).setdefault("pp_triggers", [])
        existing["current_plan"].setdefault("lure_states", [])
        existing["current_plan"].setdefault("lure_state_ids", [])
        existing["current_plan"].setdefault("play_mode", None)
        existing["current_plan"].setdefault("deadline_date", None)
        existing["current_plan"].setdefault("deadline_milestones", [])
        existing.setdefault("pp_telemetry", {
            "last_raw": _extract_raw_and_iso(state)[0],
            "last_pp": _extract_pp(state),
            "pp_per_hour": 0.0833,
            "recently_triggered": [],
        })
        existing.setdefault("defense_schedule", _defense_schedule_default())
        existing.setdefault("defense_plan", _defense_plan_default())
        return existing
    raw_now, iso_now = _extract_raw_and_iso(state)
    plan_state = {
        "schema": "hoi4-strategic-plan-v1",
        "created_raw": raw_now,
        "created_date": iso_now,
        "opening_completed": False,
        "revision": 0,
        "semi_annual_schedule": {
            "interval_days": SEMI_ANNUAL_DAYS,
            "last_review_raw": None,
            "next_due_raw": raw_now,
        },
        "custom_schedule": {
            "interval_days": None,
            "last_review_raw": None,
            "next_due_raw": None,
            "next_due_date": None,
        },
        "defense_schedule": _defense_schedule_default(),
        "defense_plan": _defense_plan_default(),
        "completed_focuses": [],
        "pp_telemetry": {
            "last_raw": raw_now,
            "last_pp": _extract_pp(state),
            "pp_per_hour": 0.0833,
            "recently_triggered": [],
        },
        "current_plan": {
            "updated_raw": None,
            "updated_date": None,
            "overall_strategy": "",
            "focus_roadmap": [],
            "focus_queue": [],
            "research_priorities": [],
            "pp_spending_plan": "",
            "pp_triggers": [],
            "doctrine_and_template_plan": "",
            "industrial_plan": "",
            "military_and_frontline_plan": "",
            "diplomacy_and_war_plan": "",
            "focus_roadmap_keys": [],
            "war_plan": [],
            "lure_states": [],
            "lure_state_ids": [],
            "play_mode": None,
            "deadline_date": None,
            "deadline_milestones": [],
        },
    }
    if isinstance(state, dict):
        state["strategic_plan"] = plan_state
    return plan_state


def sync_completed_focus(prev_state, next_state):
    """Carry forward `strategic_plan` and defeat status across captures and record completed focuses + PP telemetry."""
    if not isinstance(next_state, dict):
        return None
    defeated = detect_country_defeat(next_state, prev_state=prev_state)
    if defeated is not None:
        next_state["country_defeated"] = defeated
    if isinstance(prev_state, dict) and isinstance(prev_state.get("strategic_plan"), dict):
        plan_state = copy.deepcopy(prev_state["strategic_plan"])
        plan_state.setdefault("current_plan", {}).setdefault("pp_spending_plan", "")
        plan_state.setdefault("current_plan", {}).setdefault("pp_triggers", [])
        plan_state.setdefault("current_plan", {}).setdefault("doctrine_and_template_plan", "")
        plan_state["current_plan"].setdefault("focus_roadmap_keys", [])
        plan_state["current_plan"].setdefault("focus_queue", [])
        plan_state["current_plan"].setdefault("war_plan", [])
        plan_state["current_plan"].setdefault("lure_states", [])
        plan_state["current_plan"].setdefault("lure_state_ids", [])
        plan_state.setdefault("defense_schedule", _defense_schedule_default())
        plan_state.setdefault("defense_plan", _defense_plan_default())
        plan_state.setdefault("pp_telemetry", {
            "last_raw": None,
            "last_pp": None,
            "pp_per_hour": 0.0833,
            "recently_triggered": [],
        })
        next_state["strategic_plan"] = plan_state
    else:
        plan_state = ensure_strategic_plan(next_state)

    if isinstance(prev_state, dict):
        prev_foc = (prev_state.get("focus") or {})
        next_foc = (next_state.get("focus") or {})
        prev_cur = prev_foc.get("current") if isinstance(prev_foc.get("current"), dict) else None
        next_cur = next_foc.get("current") if isinstance(next_foc.get("current"), dict) else None
        if prev_cur and prev_cur.get("name"):
            prev_name = prev_cur["name"]
            next_name = next_cur.get("name") if next_cur else None
            if prev_name != next_name:
                cand_names = {
                    c.get("name") for c in (next_foc.get("candidates") or [])
                    if isinstance(c, dict) and c.get("selectable_now")
                }
                if prev_name not in cand_names:
                    done = plan_state.setdefault("completed_focuses", [])
                    if prev_name not in done:
                        done.append(prev_name)

        prev_raw, _ = _extract_raw_and_iso(prev_state)
        next_raw, next_iso = _extract_raw_and_iso(next_state)
        prev_pp = _extract_pp(prev_state)
        next_pp = _extract_pp(next_state)
        telem = plan_state["pp_telemetry"]
        dh = next_raw - prev_raw
        if dh > 0 and prev_pp is not None and next_pp is not None:
            dpp = next_pp - prev_pp
            if dpp > 0 and (dpp / dh) <= 0.6:
                obs_rate = max(0.02, min(0.35, dpp / dh))
                old_rate = float(telem.get("pp_per_hour") or 0.0833)
                telem["pp_per_hour"] = round(0.6 * obs_rate + 0.4 * old_rate, 4)
        triggered_now = []
        if next_pp is not None:
            for trig in plan_state["current_plan"].get("pp_triggers") or []:
                if isinstance(trig, dict) and not trig.get("triggered") and next_pp >= float(trig.get("pp", 999999)):
                    trig["triggered"] = True
                    trig["triggered_date"] = next_iso
                    triggered_now.append({
                        "pp": trig["pp"],
                        "purpose": trig.get("purpose", ""),
                        "current_pp": round(next_pp, 1),
                    })
            if triggered_now:
                telem["recently_triggered"] = triggered_now
            elif dh > 0 or (prev_pp is not None and next_pp < prev_pp - 1.0):
                telem["recently_triggered"] = []
        telem["last_raw"] = next_raw
        telem["last_pp"] = next_pp
    return plan_state


def compute_pp_wait_cap(state, requested_hours):
    """Return `(capped_hours, trigger_meta)` so `time.wait` auto-pauses when crossing a planned PP trigger."""
    if not isinstance(requested_hours, int) or requested_hours <= 1 or not isinstance(state, dict):
        return requested_hours, None
    plan_state = ensure_strategic_plan(state)
    cur_pp = _extract_pp(state)
    if cur_pp is None:
        return requested_hours, None
    triggers = plan_state["current_plan"].get("pp_triggers") or []
    if not triggers:
        return requested_hours, None
    _, iso_now = _extract_raw_and_iso(state)
    telem = plan_state.get("pp_telemetry") or {}
    rate = max(0.02, min(0.5, float(telem.get("pp_per_hour") or 0.0833)))
    for trig in triggers:
        if not isinstance(trig, dict) or trig.get("triggered"):
            continue
        target_pp = float(trig.get("pp", 0))
        if cur_pp >= target_pp:
            # Acknowledge already-crossed trigger when caller explicitly chooses to advance time anyway.
            trig["triggered"] = True
            trig["triggered_date"] = iso_now
            continue
        hours_needed = max(1, int(math.ceil((target_pp - cur_pp) / rate)))
        if hours_needed < requested_hours:
            return hours_needed, {
                "pp": target_pp,
                "purpose": trig.get("purpose", ""),
                "current_pp": round(cur_pp, 1),
                "pp_per_hour": round(rate, 4),
                "requested_hours": requested_hours,
                "capped_hours": hours_needed,
            }
        break
    return requested_hours, None


def evaluate_plan_schedules(state):
    """Evaluate both default 6-month and custom LLM planning schedules without conflict."""
    plan_state = ensure_strategic_plan(state)
    raw_now, iso_now = _extract_raw_and_iso(state)
    semi = plan_state["semi_annual_schedule"]
    cust = plan_state["custom_schedule"]

    due = []
    if not plan_state.get("opening_completed"):
        due.append("opening_global_plan")
    else:
        next_semi = semi.get("next_due_raw")
        if isinstance(next_semi, int) and raw_now >= next_semi:
            due.append("semi_annual_global_plan")

    cust_due = False
    next_cust_raw = cust.get("next_due_raw")
    next_cust_date = cust.get("next_due_date")
    if isinstance(next_cust_raw, int) and raw_now >= next_cust_raw:
        cust_due = True
    if isinstance(next_cust_date, str) and iso_now and iso_now >= next_cust_date:
        cust_due = True
    if cust_due:
        due.append("custom_cadence_plan")

    semi_days_left = (
        0.0
        if not plan_state.get("opening_completed")
        else round(max(0, int(semi.get("next_due_raw") or raw_now) - raw_now) / 24.0, 1)
    )
    cust_days_left = (
        round(max(0, int(next_cust_raw) - raw_now) / 24.0, 1)
        if isinstance(next_cust_raw, int)
        else None
    )
    mil = (state.get("military") if isinstance(state, dict) else None) or {}
    wc = (mil.get("war_context") if isinstance(mil, dict) else None) or {}
    dip = ((((state.get("politics") if isinstance(state, dict) else None) or {}).get("diplomacy")) or {})
    at_war = bool(
        wc.get("at_war")
        or dip.get("war_opponents")
        or any(isinstance(t, dict) and t.get("at_war") is True for t in (dip.get("targets") or []))
    )
    rt_map = (state.get("map") if isinstance(state, dict) else None) or {}
    map_avail = bool(isinstance(rt_map, dict) and rt_map.get("available") is True)
    def_plan = plan_state.get("defense_plan") if isinstance(plan_state.get("defense_plan"), dict) else {}
    def_sched = plan_state.get("defense_schedule") if isinstance(plan_state.get("defense_schedule"), dict) else {}
    next_def_raw = def_sched.get("next_due_raw")
    def_configured = bool(def_plan.get("configured"))
    defense_monthly_due = bool(
        at_war
        and map_avail
        and (not def_configured or (isinstance(next_def_raw, int) and raw_now >= next_def_raw))
    )
    def_days_left = (
        0.0
        if defense_monthly_due
        else (round(max(0, int(next_def_raw) - raw_now) / 24.0, 1) if isinstance(next_def_raw, int) else None)
    )
    return {
        "due": due,
        "opening_completed": bool(plan_state.get("opening_completed")),
        "revision": int(plan_state.get("revision") or 0),
        "semi_annual_due_in_days": semi_days_left,
        "custom_interval_days": cust.get("interval_days"),
        "custom_due_in_days": cust_days_left,
        "custom_next_due_date": next_cust_date,
        "defense_monthly_due": defense_monthly_due,
        "defense_due_in_days": def_days_left,
        "defense_configured": def_configured,
        "guarded_states_count": len(def_plan.get("guarded_state_ids") or []),
    }


def compact_plan_meta(state):
    """Build a tiny (~150-byte) strategic plan status block for `digest.meta`."""
    plan_state = ensure_strategic_plan(state)
    sched = evaluate_plan_schedules(state)
    cur = plan_state.get("current_plan") or {}
    done_set = set(plan_state.get("completed_focuses") or ())
    next_focuses = [f for f in (cur.get("focus_roadmap") or []) if f not in done_set][:4]
    out = {
        "opening_completed": sched["opening_completed"],
        "revision": sched["revision"],
        "semi_annual_due_in_days": sched["semi_annual_due_in_days"],
    }
    if sched["custom_interval_days"] is not None:
        out["custom_interval_days"] = sched["custom_interval_days"]
        out["custom_due_in_days"] = sched["custom_due_in_days"]
    if sched["custom_next_due_date"]:
        out["custom_next_due_date"] = sched["custom_next_due_date"]
    if sched["due"]:
        out["due"] = sched["due"]
    if sched.get("defense_monthly_due"):
        out["defense_monthly_due"] = True
    elif sched.get("defense_configured"):
        out["guarded_states_count"] = sched["guarded_states_count"]
        if sched.get("defense_due_in_days") is not None:
            out["defense_due_in_days"] = sched["defense_due_in_days"]
    if cur.get("play_mode"):
        out["play_mode"] = cur["play_mode"]
    if cur.get("deadline_date"):
        out["deadline_date"] = cur["deadline_date"]
    dl_ms = [str(x).strip()[:100] for x in (cur.get("deadline_milestones") or []) if str(x).strip()]
    if dl_ms:
        out["deadline_milestones"] = dl_ms[:6]
    if cur.get("overall_strategy"):
        out["summary"] = str(cur["overall_strategy"])[:180]
    if next_focuses:
        out["focus_roadmap_next"] = next_focuses
    f_queue = [x for x in (cur.get("focus_queue") or []) if isinstance(x, str) and x.strip()]
    if f_queue:
        out["focus_queue"] = f_queue[:6]
    lure_ids = [int(x) for x in (cur.get("lure_state_ids") or []) if isinstance(x, int) and x > 0]
    if lure_ids:
        out["lure_state_ids"] = lure_ids[:8]
    if cur.get("pp_spending_plan"):
        out["pp_spending_plan"] = str(cur["pp_spending_plan"])[:140]
    pending_trigs = [
        {"pp": t.get("pp"), "purpose": str(t.get("purpose") or "")[:60]}
        for t in (cur.get("pp_triggers") or [])
        if isinstance(t, dict) and not t.get("triggered")
    ]
    if pending_trigs:
        out["next_pp_trigger"] = pending_trigs[0]
    wars = [
        f"{w.get('target_tag')}:{w.get('casus_belli')}"
        for w in (cur.get("war_plan") or []) if isinstance(w, dict)
    ]
    if wars:
        out["war_plan"] = wars
    if sched["opening_completed"]:
        missing_pillars = [
            k for k in ("pp_spending_plan", "military_and_frontline_plan", "industrial_plan")
            if not str(cur.get(k) or "").strip()
        ]
        if missing_pillars:
            out["missing_pillars"] = missing_pillars
    return out


def update_strategic_plan(
    state,
    *,
    play_mode=None,
    deadline_date=None,
    deadline_milestones=None,
    overall_strategy=None,
    focus_roadmap=None,
    focus_queue=None,
    research_priorities=None,
    pp_spending_plan=None,
    pp_triggers=None,
    doctrine_and_template_plan=None,
    industrial_plan=None,
    military_and_frontline_plan=None,
    diplomacy_and_war_plan=None,
    war_plan=None,
    guarded_states=None,
    lure_states=None,
    custom_interval_days=None,
    custom_next_review_date=None,
    review_scope="auto",
):
    """Update the strategic plan and advance due schedule timer(s) without cross-conflict."""
    if review_scope not in ("auto", "global", "custom"):
        raise ValueError(f"INVALID_REVIEW_SCOPE:{review_scope}")
    clean_play_mode = None
    if play_mode is not None:
        pm_norm = str(play_mode).strip().lower()
        if pm_norm not in VALID_PLAY_MODES:
            raise ValueError(f"INVALID_PLAY_MODE:{play_mode} (valid: {', '.join(VALID_PLAY_MODES)})")
        clean_play_mode = pm_norm
    clean_deadline_date = None
    if deadline_date is not None:
        dd_s = str(deadline_date).strip()
        if dd_s != "" and not _ISO_DATE_RE.match(dd_s):
            raise ValueError("DEADLINE_DATE_MUST_BE_YYYY_MM_DD")
        clean_deadline_date = dd_s
    clean_deadline_milestones = None
    if deadline_milestones is not None:
        if not isinstance(deadline_milestones, list):
            raise ValueError("DEADLINE_MILESTONES_LIST_REQUIRED")
        clean_deadline_milestones = [str(x).strip()[:200] for x in deadline_milestones if str(x).strip()][:12]
    def_resolved = None
    if guarded_states is not None:
        def_resolved = resolve_guarded_states(state, guarded_states)
    lure_resolved = None
    if lure_states is not None:
        lure_resolved = resolve_lure_states(state, lure_states)
    clean_war_plan = None
    if war_plan is not None:
        import plan_guard

        clean_war_plan = plan_guard.normalize_war_plan(war_plan)
    clean_pp_triggers = None
    if pp_triggers is not None:
        clean_pp_triggers = normalize_pp_triggers(pp_triggers)
    validated_roadmap = None
    validated_keys = None
    validated_unresolved = None
    if focus_roadmap is not None:
        if not isinstance(focus_roadmap, list):
            raise ValueError("FOCUS_ROADMAP_LIST_REQUIRED")
        validated_roadmap = [str(x).strip() for x in focus_roadmap if str(x).strip()][:40]
        try:
            import plan_guard

            ctx = plan_guard.load_focus_context(state)
        except Exception:
            ctx = None
        if ctx:
            import plan_guard

            validated_keys, validated_unresolved = plan_guard.validate_focus_roadmap(validated_roadmap, state, ctx=ctx)

    plan_state = ensure_strategic_plan(state)
    raw_now, iso_now = _extract_raw_and_iso(state)
    cur = plan_state["current_plan"]
    semi = plan_state["semi_annual_schedule"]
    cust = plan_state["custom_schedule"]

    if clean_play_mode is not None:
        cur["play_mode"] = clean_play_mode
    if clean_deadline_date is not None:
        cur["deadline_date"] = clean_deadline_date or None
    if clean_deadline_milestones is not None:
        cur["deadline_milestones"] = clean_deadline_milestones
    if overall_strategy is not None:
        cur["overall_strategy"] = str(overall_strategy).strip()[:1500]
    if validated_roadmap is not None:
        cur["focus_roadmap"] = validated_roadmap
        if validated_keys is not None:
            cur["focus_roadmap_keys"] = validated_keys
            plan_state["roadmap_unresolved"] = validated_unresolved or []
        else:
            cur["focus_roadmap_keys"] = []
            plan_state.pop("roadmap_unresolved", None)
    if focus_queue is not None:
        if not isinstance(focus_queue, list):
            raise ValueError("FOCUS_QUEUE_LIST_REQUIRED")
        cur["focus_queue"] = [str(x).strip() for x in focus_queue if str(x).strip()][:16]
    if clean_war_plan is not None:
        cur["war_plan"] = clean_war_plan
    if lure_resolved is not None:
        cur["lure_states"] = lure_resolved[0]
        cur["lure_state_ids"] = lure_resolved[1]
    if clean_pp_triggers is not None:
        cur["pp_triggers"] = clean_pp_triggers
        plan_state.setdefault("pp_telemetry", {})["recently_triggered"] = []
    if research_priorities is not None:
        if not isinstance(research_priorities, list):
            raise ValueError("RESEARCH_PRIORITIES_LIST_REQUIRED")
        cur["research_priorities"] = [str(x).strip() for x in research_priorities if str(x).strip()][:20]
    if pp_spending_plan is not None:
        cur["pp_spending_plan"] = str(pp_spending_plan).strip()[:1000]
    if doctrine_and_template_plan is not None:
        cur["doctrine_and_template_plan"] = str(doctrine_and_template_plan).strip()[:1000]
    if industrial_plan is not None:
        cur["industrial_plan"] = str(industrial_plan).strip()[:1000]
    if military_and_frontline_plan is not None:
        cur["military_and_frontline_plan"] = str(military_and_frontline_plan).strip()[:1000]
    if diplomacy_and_war_plan is not None:
        cur["diplomacy_and_war_plan"] = str(diplomacy_and_war_plan).strip()[:1000]

    if custom_interval_days is not None:
        if type(custom_interval_days) is not int or (custom_interval_days != 0 and not (7 <= custom_interval_days <= 720)):
            raise ValueError("CUSTOM_INTERVAL_DAYS_MUST_BE_0_OR_7_TO_720")
        if custom_interval_days == 0:
            cust["interval_days"] = None
            cust["next_due_raw"] = None
        else:
            cust["interval_days"] = custom_interval_days
            cust["last_review_raw"] = raw_now
            cust["next_due_raw"] = raw_now + custom_interval_days * 24

    if custom_next_review_date is not None:
        clean_dt = str(custom_next_review_date).strip()
        if clean_dt == "":
            cust["next_due_date"] = None
        else:
            if not _ISO_DATE_RE.match(clean_dt):
                raise ValueError("CUSTOM_NEXT_REVIEW_DATE_MUST_BE_YYYY_MM_DD")
            cust["next_due_date"] = clean_dt

    was_opening = not plan_state.get("opening_completed")
    semi_was_due = was_opening or (isinstance(semi.get("next_due_raw"), int) and raw_now >= semi["next_due_raw"])
    cust_was_due = (
        (isinstance(cust.get("next_due_raw"), int) and raw_now >= cust["next_due_raw"])
        or (isinstance(cust.get("next_due_date"), str) and iso_now and iso_now >= cust["next_due_date"])
    )

    if def_resolved is not None:
        plan_state["defense_plan"] = {
            "configured": True,
            "updated_raw": raw_now,
            "updated_date": iso_now,
            "raw_selection": list(guarded_states),
            **def_resolved,
        }
        plan_state["defense_schedule"] = {
            "interval_days": DEFENSE_MONTH_DAYS,
            "last_review_raw": raw_now,
            "next_due_raw": raw_now + DEFENSE_MONTH_HOURS,
        }

    has_strategic_fields = any(
        x is not None
        for x in (
            play_mode, deadline_date, deadline_milestones,
            overall_strategy, focus_roadmap, research_priorities, pp_spending_plan, pp_triggers,
            doctrine_and_template_plan, industrial_plan, military_and_frontline_plan,
            diplomacy_and_war_plan, war_plan, custom_interval_days, custom_next_review_date,
        )
    )
    allow_global_advance = (review_scope != "auto") or has_strategic_fields or (def_resolved is None and lure_resolved is None and focus_queue is None)

    # Advance default 6-month schedule on opening, when due, or when explicitly global —
    # NEVER advance or suppress it during a `custom`-only or `guarded_states`-only interim review!
    if allow_global_advance and (was_opening or review_scope == "global" or (review_scope == "auto" and semi_was_due)):
        plan_state["opening_completed"] = True
        semi["last_review_raw"] = raw_now
        semi["next_due_raw"] = raw_now + SEMI_ANNUAL_HOURS

    # Advance custom schedule independently when configured and either custom-reviewed or due.
    if allow_global_advance and cust.get("interval_days") and (was_opening or review_scope in ("custom", "global") or cust_was_due):
        cust["last_review_raw"] = raw_now
        cust["next_due_raw"] = raw_now + int(cust["interval_days"]) * 24
    if allow_global_advance and cust_was_due and custom_next_review_date is None and cust.get("next_due_date") and iso_now and iso_now >= cust["next_due_date"]:
        cust["next_due_date"] = None

    if has_strategic_fields or def_resolved is None:
        cur["updated_raw"] = raw_now
        cur["updated_date"] = iso_now
    plan_state["revision"] = int(plan_state.get("revision") or 0) + 1
    return plan_state

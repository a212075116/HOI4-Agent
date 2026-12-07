"""Strategic-plan guards: structured war plans, focus-route conflict detection, and plan status.

Hard gates (only when `strategic_plan.gates_enabled` is true, set by the MCP runtime):
- `diplomacy.justify_state` requires a `war_plan` entry for the target with casus_belli='justify'.
- `diplomacy.declare_war` requires any `war_plan` entry for the target.
- `focus.select` is rejected when the chosen focus is mutually exclusive with a remaining
  `focus_roadmap` focus (or with a strictly required ancestor of one) -- a full route change.
Every other deviation is reported as information only.
"""

from datetime import date, timedelta
import re

WAR_CASUS_BELLI_KINDS = ("focus", "justify", "existing", "defensive")
VALID_GUARD_MODES = ("advisory", "guided")
_TAG_RE = re.compile(r"^[A-Z0-9]{2,4}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DONE_STATUSES = ("completed", "completed_inferred")
_OPEN_STATUSES = ("selectable_now", "candidate_locked", "locked")


def normalize_guard_mode(val, default="advisory"):
    """Normalize a guard_mode value onto ('advisory', 'guided'), or return default."""
    if isinstance(val, str):
        norm = val.strip().lower()
        if norm in VALID_GUARD_MODES:
            return norm
    return default


def effective_guard_mode(state):
    """Resolve active guard mode, honoring explicit guard_mode and legacy flags."""
    if not isinstance(state, dict):
        return "advisory"
    explicit = normalize_guard_mode(state.get("guard_mode"), default=None)
    if explicit is not None:
        return explicit
    plan = _plan(state) or {}
    if state.get("enforce_setup_alerts") is True or plan.get("gates_enabled") is True:
        return "guided"
    return "advisory"


def _plan(state):
    plan = (state or {}).get("strategic_plan") if isinstance(state, dict) else None
    return plan if isinstance(plan, dict) else None


def _current(state):
    plan = _plan(state) or {}
    cur = plan.get("current_plan")
    return cur if isinstance(cur, dict) else {}


def normalize_war_plan(items):
    """Validate the structured war plan list supplied through hoi4_plan."""
    if not isinstance(items, list):
        raise ValueError("WAR_PLAN_LIST_REQUIRED")
    out = []
    for raw in items[:8]:
        if not isinstance(raw, dict):
            raise ValueError("WAR_PLAN_ENTRY_OBJECT_REQUIRED")
        tag = str(raw.get("target_tag") or "").strip().upper()
        if not _TAG_RE.match(tag):
            raise ValueError("WAR_PLAN_TARGET_TAG_INVALID")
        cb = str(raw.get("casus_belli") or "").strip().lower()
        if cb not in WAR_CASUS_BELLI_KINDS:
            raise ValueError("WAR_PLAN_CASUS_BELLI_MUST_BE_FOCUS_JUSTIFY_EXISTING_OR_DEFENSIVE")
        enemies = raw.get("expected_enemies")
        if not isinstance(enemies, list):
            raise ValueError("WAR_PLAN_EXPECTED_ENEMIES_LIST_REQUIRED")
        clean_enemies = []
        for e in enemies[:16]:
            et = str(e or "").strip().upper()
            if not _TAG_RE.match(et):
                raise ValueError("WAR_PLAN_EXPECTED_ENEMY_TAG_INVALID")
            if et not in clean_enemies:
                clean_enemies.append(et)
        entry = {"target_tag": tag, "casus_belli": cb, "expected_enemies": clean_enemies}
        focus_key = str(raw.get("focus_key") or "").strip()
        if cb == "focus" and not focus_key:
            raise ValueError("WAR_PLAN_FOCUS_KEY_REQUIRED_FOR_FOCUS_CASUS_BELLI")
        if focus_key:
            entry["focus_key"] = focus_key[:80]
        not_before = str(raw.get("not_before") or "").strip()
        if not_before:
            if not _DATE_RE.match(not_before):
                raise ValueError("WAR_PLAN_NOT_BEFORE_MUST_BE_YYYY_MM_DD")
            entry["not_before"] = not_before
        rationale = str(raw.get("rationale") or "").strip()
        if rationale:
            entry["rationale"] = rationale[:400]
        out.append(entry)
    return out


def country_tag_for_id(state, country_id):
    targets = ((((state or {}).get("politics") or {}).get("diplomacy") or {}).get("targets") or [])
    for t in targets:
        if isinstance(t, dict) and t.get("country_id") == country_id and t.get("tag"):
            return str(t["tag"]).upper()
    map_countries = (((state or {}).get("map") or {}).get("countries") or {})
    if isinstance(map_countries, dict):
        tag = map_countries.get(str(country_id)) or map_countries.get(country_id)
        if tag:
            return str(tag).upper()
    return None


def country_id_for_tag(state, tag):
    t_up = str(tag or "").strip().upper()
    if not t_up:
        return None
    targets = ((((state or {}).get("politics") or {}).get("diplomacy") or {}).get("targets") or [])
    for t in targets:
        if isinstance(t, dict) and str(t.get("tag") or "").upper() == t_up and isinstance(t.get("country_id"), int):
            return t["country_id"]
    map_countries = (((state or {}).get("map") or {}).get("countries") or {})
    if isinstance(map_countries, dict):
        for k, v in map_countries.items():
            if str(v or "").strip().upper() == t_up:
                try:
                    return int(k)
                except (TypeError, ValueError):
                    pass
    return None


def _player_tag(state):
    snap = (state or {}).get("snapshot") or {}
    return (
        (((state or {}).get("research") or {}).get("country") or {}).get("tag")
        or ((snap.get("state") or {}).get("player_country") or {}).get("tag")
        or "GER"
    )


def load_focus_context(state):
    """Return {nodes, status, ids} for the player's focus tree, or None if static files are absent."""
    try:
        import map_and_tree_intel as mt
    except Exception:
        return None
    root = mt._resolve_game_root(None)
    if not root:
        return None
    focus_state = (state or {}).get("focus") if isinstance(state, dict) else None
    focus_state = focus_state if isinstance(focus_state, dict) else {}
    live_keys_set = set()
    cur = focus_state.get("current")
    if isinstance(cur, dict):
        k = cur.get("name") or cur.get("key")
        if isinstance(k, str) and k.strip():
            live_keys_set.add(k.strip())
    elif isinstance(cur, str) and cur.strip():
        live_keys_set.add(cur.strip())
    for c in (focus_state.get("candidates") or []):
        if isinstance(c, dict):
            k = c.get("name") or c.get("key")
            if isinstance(k, str) and k.strip():
                live_keys_set.add(k.strip())
    for item in (focus_state.get("completed_focuses") or []):
        if isinstance(item, str) and item.strip():
            live_keys_set.add(item.strip())
        elif isinstance(item, dict):
            k = item.get("name") or item.get("key") or item.get("focus")
            if isinstance(k, str) and k.strip():
                live_keys_set.add(k.strip())
    live_keys = tuple(sorted(live_keys_set))
    tree = mt.load_country_focus_tree(_player_tag(state), str(root), live_keys=live_keys)
    if not tree:
        return None
    view = mt.inspect_focus_tree(state, filter_id="all")
    if not isinstance(view, dict) or not isinstance(view.get("nodes"), list):
        return None
    cols = view.get("node_cols") or []
    try:
        i_key, i_status, i_id = cols.index("key"), cols.index("status"), cols.index("focus_id")
    except ValueError:
        return None
    status = {}
    ids = {}
    for row in view["nodes"]:
        status[row[i_key]] = row[i_status]
        if row[i_id] is not None:
            ids[row[i_key]] = row[i_id]
    return {"nodes": tree["nodes"], "status": status, "ids": ids}


def resolve_roadmap(roadmap, nodes):
    """Map roadmap entries (keys or localized titles) onto focus keys."""
    by_key_low = {k.lower(): k for k in nodes}
    by_title = {}
    for k, n in nodes.items():
        title = str(n.get("title") or "").strip().casefold()
        if title and title not in by_title:
            by_title[title] = k
    keys, unresolved = [], []
    for entry in roadmap or []:
        s = str(entry or "").strip()
        if not s:
            continue
        k = s if s in nodes else by_key_low.get(s.lower()) or by_title.get(s.casefold())
        if k:
            if k not in keys:
                keys.append(k)
        else:
            unresolved.append(s)
    return keys, unresolved


def _required_ancestors(nodes, key):
    """Ancestors reachable through single-option prerequisite groups (strictly required)."""
    out = set()
    stack = [key]
    while stack:
        k = stack.pop()
        for grp in (nodes.get(k) or {}).get("prerequisites") or []:
            present = [p for p in grp if p in nodes]
            if len(present) == 1 and present[0] not in out:
                out.add(present[0])
                stack.append(present[0])
    return out


def roadmap_keys(state, ctx=None):
    cur = _current(state)
    stored = cur.get("focus_roadmap_keys")
    if isinstance(stored, list) and stored:
        return list(stored)
    ctx = ctx or load_focus_context(state)
    if not ctx:
        return []
    return resolve_roadmap(cur.get("focus_roadmap") or [], ctx["nodes"])[0]


def focus_route_conflict(state, focus_id, ctx=None):
    """Return conflict details if selecting `focus_id` abandons a planned roadmap route."""
    cands = ((state or {}).get("focus") or {}).get("candidates") or []
    sel_key = next((c.get("name") for c in cands if isinstance(c, dict) and c.get("focus") == focus_id), None)
    if not sel_key:
        return None
    ctx = ctx or load_focus_context(state)
    if not ctx or sel_key not in ctx["nodes"]:
        return None
    nodes, status = ctx["nodes"], ctx["status"]
    remaining = [k for k in roadmap_keys(state, ctx) if status.get(k) in _OPEN_STATUSES]
    if not remaining or sel_key in remaining:
        return None
    sel_xor = set(nodes[sel_key].get("mutually_exclusive") or [])
    for r in remaining:
        protected = [r] + sorted(a for a in _required_ancestors(nodes, r) if status.get(a) not in _DONE_STATUSES)
        if sel_key in protected:
            return None
    for r in remaining:
        protected = [r] + sorted(a for a in _required_ancestors(nodes, r) if status.get(a) not in _DONE_STATUSES)
        for p in protected:
            if p in sel_xor or sel_key in (nodes[p].get("mutually_exclusive") or []):
                return {
                    "selected_focus": sel_key,
                    "selected_title": nodes[sel_key].get("title"),
                    "abandons_roadmap_focus": r,
                    "abandons_title": nodes[r].get("title"),
                    "via_exclusive_focus": p,
                }
    return None


def validate_focus_roadmap(roadmap_entries, state, ctx=None):
    """Validate that `focus_roadmap` is prerequisite-complete and internally non-mutually-exclusive."""
    ctx = ctx or load_focus_context(state)
    if not ctx:
        return [], []
    nodes, status = ctx["nodes"], ctx["status"]
    keys, unresolved = resolve_roadmap(roadmap_entries, nodes)
    explicit_mode = normalize_guard_mode((state or {}).get("guard_mode") if isinstance(state, dict) else None, default=None)
    if explicit_mode == "advisory":
        return keys, unresolved
    gates_on = bool((_plan(state) or {}).get("gates_enabled") is True or explicit_mode == "guided")
    if not gates_on:
        return keys, unresolved
    if unresolved:
        raise ValueError(f"FOCUS_ROADMAP_UNKNOWN_FOCUS:{','.join(unresolved[:5])}")

    done_or_cur = {
        k for k, st in status.items()
        if st in ("completed", "completed_inferred", "in_progress")
    }
    seen_active = set(done_or_cur)
    for k in keys:
        xor_peers = set((nodes.get(k) or {}).get("mutually_exclusive") or [])
        conflicts = sorted(xor_peers & seen_active)
        if k not in done_or_cur and conflicts:
            raise ValueError(f"FOCUS_ROADMAP_MUTUALLY_EXCLUSIVE:{k}:conflicts_with={conflicts[0]}")
        seen_active.add(k)

    satisfied = set(done_or_cur)
    for k in keys:
        if k in satisfied:
            continue
        for grp in (nodes.get(k) or {}).get("prerequisites") or []:
            present = [p for p in grp if p in nodes]
            if present and not any(p in satisfied for p in present):
                raise ValueError(f"FOCUS_ROADMAP_MISSING_PREREQUISITES:{k}:needs_one_of={'|'.join(present)}")
        satisfied.add(k)
    return keys, unresolved


def _snapshot_date_obj(state):
    d = ((((state or {}).get("snapshot") or {}).get("state") or {}).get("date") or {})
    try:
        return date(int(d["year"]), int(d["month"]), int(d["day"]))
    except (KeyError, TypeError, ValueError):
        return None


def _parse_iso_date(text):
    if not isinstance(text, str) or not _DATE_RE.match(text.strip()):
        return None
    try:
        y, m, dd = text.strip().split("-")
        return date(int(y), int(m), int(dd))
    except ValueError:
        return None


def estimate_war_dates(state, ctx=None):
    """Enrich `war_plan` entries with `days_until_war` and `estimated_war_date`."""
    cur = _current(state)
    war_plan = cur.get("war_plan") or []
    if not war_plan:
        return []
    today = _snapshot_date_obj(state)
    dip_targets = ((((state or {}).get("politics") or {}).get("diplomacy") or {}).get("targets") or [])
    dip_by_tag = {
        str(t["tag"]).upper(): t
        for t in dip_targets
        if isinstance(t, dict) and t.get("tag")
    }
    focus_ctx = None
    out = []
    for w in war_plan:
        if not isinstance(w, dict) or not w.get("target_tag"):
            continue
        tag = str(w["target_tag"]).upper()
        t_dip = dip_by_tag.get(tag) or {}
        at_war = bool(t_dip.get("at_war") is True)
        if at_war:
            out.append({**w, "already_at_war": True, "days_until_war": None, "estimated_war_date": None})
            continue

        est_candidates = []
        just = t_dip.get("justification") if isinstance(t_dip.get("justification"), dict) else {}
        if just.get("completed_war_goal_against_target") is True:
            est_candidates.append(0)
        elif just.get("active_against_target") is True and isinstance(just.get("estimated_remaining_days"), (int, float)):
            est_candidates.append(max(0, int(round(float(just["estimated_remaining_days"])))))

        if w.get("casus_belli") == "focus" and w.get("focus_key"):
            if focus_ctx is None:
                focus_ctx = ctx or load_focus_context(state) or False
            if isinstance(focus_ctx, dict):
                nodes = focus_ctx["nodes"]
                status = focus_ctx["status"]
                fk_list, _ = resolve_roadmap([w["focus_key"]], nodes)
                fk = fk_list[0] if fk_list else None
                if fk and fk in nodes:
                    f_st = status.get(fk)
                    if f_st in _DONE_STATUSES:
                        est_candidates.append(0)
                    else:
                        cur_foc = (((state or {}).get("focus") or {}).get("current")) or {}
                        cur_name = cur_foc.get("name") if isinstance(cur_foc, dict) else None
                        rem_cur = 0
                        if cur_name and cur_name in nodes:
                            full_d = int(nodes[cur_name].get("days") or 70)
                            prog = cur_foc.get("progress_ratio")
                            if isinstance(prog, (int, float)):
                                rem_cur = max(1, int(round(full_d * max(0.0, 1.0 - float(prog)))))
                            else:
                                rem_cur = max(1, full_d // 2)
                        if cur_name == fk:
                            est_candidates.append(rem_cur)
                        else:
                            rk = roadmap_keys(state, focus_ctx)
                            if fk in rk:
                                acc = rem_cur if (cur_name and cur_name != fk) else 0
                                for step_k in rk:
                                    if step_k == cur_name or status.get(step_k) in _DONE_STATUSES:
                                        continue
                                    acc += int((nodes.get(step_k) or {}).get("days") or 70)
                                    if step_k == fk:
                                        break
                                est_candidates.append(acc)

        nb_days = None
        nb_obj = _parse_iso_date(w.get("not_before"))
        if nb_obj and today:
            nb_days = max(0, (nb_obj - today).days)

        days_until = None
        if est_candidates and nb_days is not None:
            days_until = max(min(est_candidates), nb_days)
        elif est_candidates:
            days_until = min(est_candidates)
        elif nb_days is not None:
            days_until = nb_days

        est_iso = (today + timedelta(days=days_until)).isoformat() if (today and days_until is not None) else w.get("not_before")
        out.append({
            **w,
            "already_at_war": False,
            "days_until_war": days_until,
            "estimated_war_date": est_iso,
        })
    return out


def _own_border_provinces_with_tag(state, target_tag):
    t_up = str(target_tag or "").strip().upper()
    if not t_up:
        return []
    m = (state or {}).get("map")
    if isinstance(m, dict) and m.get("available") is True:
        try:
            import map_and_tree_intel as mt

            g = mt.analyze_runtime_map_graph(state)
            if g.get("available"):
                b = (g.get("borders_by_tag") or {}).get(t_up)
                return list(b["own_border_provinces"]) if b else []
        except Exception:
            pass

    cid = country_id_for_tag(state, t_up)
    if cid is None:
        return []
    mil = (state or {}).get("military") if isinstance((state or {}).get("military"), dict) else {}
    own_provs = set()
    for opt in (((mil or {}).get("frontline_options") or {}).get("options") or []):
        if isinstance(opt, dict) and opt.get("country_id") == cid:
            for p in (opt.get("provinces") or []):
                if isinstance(p, int) and p > 0:
                    own_provs.add(p)
    for dopt in (((((state or {}).get("politics") or {}).get("diplomacy") or {}).get("declaration_options") or {}).get("targets") or []):
        if isinstance(dopt, dict) and dopt.get("country_id") == cid:
            for b in (((dopt.get("frontier") or {}).get("borders")) or []):
                if isinstance(b, dict):
                    for p in (b.get("own_provinces") or []):
                        if isinstance(p, int) and p > 0:
                            own_provs.add(p)
    for e in ((mil or {}).get("ordinary_movement_options") or []):
        if isinstance(e, dict) and e.get("controller") == cid and isinstance(e.get("from"), int):
            own_provs.add(e["from"])
    return sorted(own_provs)


def find_unready_prewar_borders(state):
    """Return unstaffed land borders within 0..30 days before a planned war (`PREWAR_BORDER_DEPLOYMENT_REQUIRED`)."""
    plan = _plan(state)
    explicit_mode = normalize_guard_mode((state or {}).get("guard_mode") if isinstance(state, dict) else None, default=None)
    if not plan or not plan.get("opening_completed"):
        return []
    if plan.get("gates_enabled") is not True and explicit_mode is None:
        return []
    mil = (state or {}).get("military") if isinstance((state or {}).get("military"), dict) else {}
    if not mil or mil.get("available") is False:
        return []
    armies_cat = mil.get("armies") or {}
    if armies_cat.get("available") is not True:
        return []

    staffed_front_provs = set()
    for a in (armies_cat.get("targets") or []):
        if not isinstance(a, dict) or not (a.get("members") or []):
            continue
        for o in (((a.get("battle_plan_tree") or {}).get("orders")) or []):
            if isinstance(o, dict) and o.get("native_type") == 2 and o.get("auxiliary") is False and not o.get("fallback"):
                for p in (o.get("provinces") or []):
                    if isinstance(p, int) and p > 0:
                        staffed_front_provs.add(p)

    blockers = []
    seen_border_tags = set()
    for w in estimate_war_dates(state):
        if w.get("already_at_war"):
            continue
        d_left = w.get("days_until_war")
        if not isinstance(d_left, int) or not (0 <= d_left <= 30):
            continue
        check_tags = [w["target_tag"]] + [e for e in (w.get("expected_enemies") or []) if e != w["target_tag"]]
        for etag in check_tags:
            if etag in seen_border_tags:
                continue
            border_provs = _own_border_provinces_with_tag(state, etag)
            if not border_provs:
                continue
            if not (set(border_provs) & staffed_front_provs):
                seen_border_tags.add(etag)
                blockers.append({
                    "war_target_tag": w["target_tag"],
                    "border_tag": etag,
                    "days_until_war": d_left,
                    "estimated_war_date": w.get("estimated_war_date"),
                    "own_border_province_count": len(border_provs),
                    "sample_own_border_provinces": border_provs[:16],
                })
    return blockers


def evaluate_plan_deviation(state, decision):
    """Return a non-blocking advisory dict when a war/focus decision deviates from strategic_plan, else None."""
    plan = _plan(state)
    if not plan or not isinstance(decision, dict):
        return None
    explicit_mode = normalize_guard_mode((state or {}).get("guard_mode") if isinstance(state, dict) else None, default=None)
    if plan.get("gates_enabled") is not True and explicit_mode is None and not plan.get("opening_completed"):
        return None
    op = decision.get("operation")
    param = decision.get("parameter", 0)
    if op in ("diplomacy.justify_state", "diplomacy.declare_war"):
        tag = country_tag_for_id(state, param)
        war_plan = _current(state).get("war_plan") or []
        entries = [w for w in war_plan if isinstance(w, dict) and w.get("target_tag") == tag]
        if op == "diplomacy.justify_state":
            entries = [w for w in entries if w.get("casus_belli") == "justify"]
        if not tag or not entries or not plan.get("opening_completed"):
            return {
                "code": "PLAN_DEVIATION_WAR_REQUIRES_PLAN_UPDATE",
                "advisory": True,
                "blocking": False,
                "operation": op,
                "target_tag": tag,
                "detail": {
                    "operation": op,
                    "target_tag": tag,
                    "opening_completed": bool(plan.get("opening_completed")),
                    "planned_targets": [w.get("target_tag") for w in war_plan if isinstance(w, dict)],
                },
                "hint": f"{op} against {tag or param} is outside war_plan; consider updating hoi4_plan(war_plan=...) if strategic priorities shifted.",
            }
        return None
    if op == "focus.select":
        conflict = focus_route_conflict(state, param)
        if conflict:
            return {
                "code": "PLAN_DEVIATION_FOCUS_ROUTE_CHANGE",
                "advisory": True,
                "blocking": False,
                "operation": op,
                "detail": conflict,
                "hint": f"Selected focus {conflict.get('selected_focus')} is mutually exclusive with planned roadmap focus {conflict.get('abandons_roadmap_focus')}; update focus_roadmap if pivoting.",
            }
    return None


def check_plan_deviation(state, decision):
    """Raise ValueError in guided mode when a war/route-changing action is not covered by the current plan."""
    explicit_mode = normalize_guard_mode((state or {}).get("guard_mode") if isinstance(state, dict) else None, default=None)
    if explicit_mode == "advisory":
        return None
    plan = _plan(state)
    if not plan or (explicit_mode != "guided" and plan.get("gates_enabled") is not True):
        return None
    adv = evaluate_plan_deviation(state, decision)
    if adv:
        raise ValueError(adv["code"])
    return None


def plan_status_line(state):
    """Tiny (~100-200 B) per-receipt reminder of plan progress (empty until the opening plan exists)."""
    plan = _plan(state)
    if not plan or not plan.get("opening_completed"):
        return None
    cur = _current(state)
    out = {}
    raw_now = int(((((state.get("snapshot") or {}).get("state") or {}).get("date") or {}).get("raw")) or 0)
    if isinstance(cur.get("updated_raw"), int) and raw_now:
        out["age_days"] = round(max(0, raw_now - cur["updated_raw"]) / 24.0)
    done = set(plan.get("completed_focuses") or ())
    planned = cur.get("focus_roadmap_keys") or cur.get("focus_roadmap") or []
    road = [k for k in planned if k not in done]
    if road:
        out["next_focus"] = road[0]
    focus_cur = (((state.get("focus") or {}).get("current")) or {})
    if planned and isinstance(focus_cur, dict) and focus_cur.get("name"):
        out["focus_on_plan"] = focus_cur["name"] in set(planned)
    wars = [w.get("target_tag") for w in (cur.get("war_plan") or []) if isinstance(w, dict)]
    if wars:
        out["war_targets"] = wars
    return out or None

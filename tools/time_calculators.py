"""Runtime-driven time-optimal calculators for HOI4-Agent-Bridge.

Pure Python stdlib calculators consuming structured `episode.capture()` state and
static Paradox definitions/trees from `tools/hoi4_defines.py` and
`tools/map_and_tree_intel.py` (with verified 1.20.1.0 offline fallbacks):
1. `calculate_focus_scheduler`: prerequisite closure, XOR conflict checks, and
   compounding-first topological focus scheduling.
2. `calculate_research_scheduler`: ahead-of-time penalty timing analysis and
   multi-slot parallel tech DAG scheduling.
3. `calculate_pp_scheduler`: exact permutation simulation over PP-gated laws,
   advisors, and ideas for compounding civ/PP/research gains.
4. `calculate_war_countdown_planner`: backward lead-time scheduling across
   industry, equipment, focuses, division training, war justification, and
   frontline planning bonus from a target war date.
"""

from datetime import date, timedelta
import itertools
import math
import re

try:
    import economy_calculators
    import hoi4_defines
    import map_and_tree_intel as mti
except ImportError:  # pragma: no cover - package import fallback
    from . import economy_calculators
    from . import hoi4_defines
    from . import map_and_tree_intel as mti


_DEFAULT_SCALE = 100000.0
_RE_ISO_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")

# Compounding weights for focus rewards (higher = schedule earlier).
_FOCUS_REWARD_WEIGHTS = (
    ("research_slot", 60.0),
    ("civ", 26.0),
    ("industrial_complex", 26.0),
    ("consumer_goods", 24.0),
    ("pp", 14.0),
    ("stab", 12.0),
    ("mil", 8.0),
    ("dock", 6.0),
    ("infra", 6.0),
    ("tech_bonus", 5.0),
    ("ws", 4.0),
    ("idea", 3.0),
    ("wargoal", -18.0),
    ("annex", -18.0),
    ("puppet", -12.0),
    ("claim", -8.0),
    ("core", -6.0),
)

# Fallback PP-item effect profiles when live `effects` / `trait_effects` are absent.
_FALLBACK_PP_PROFILES = {
    "silent_workhorse": {"pp_factor": 0.15},
    "backroom_backstabber": {"pp_factor": 0.05},
    "compassionate_gentleman": {"pp_factor": 0.05},
    "popular_figurehead": {"stability_factor": 0.15},
    "prince_of_terror": {"non_core_manpower": 0.02},
    "captain_of_industry": {"civ_speed": 0.10, "infra_speed": 0.10},
    "war_industrialist": {"mil_speed": 0.10, "refinery_speed": 0.10},
    "financial_expert": {"cg_delta": -0.05},
    "economist": {"cg_delta": -0.05},
    "armaments_organizer": {"civ_to_mil_cost": -0.20},
    "quartermaster_general": {"air_base_speed": 0.15},
    "undisturbed_isolation": {"cg_abs": 0.50, "civ_speed": -0.50, "mil_speed": -0.50},
    "isolation": {"cg_abs": 0.45, "civ_speed": -0.40, "mil_speed": -0.40},
    "civilian_economy": {"cg_abs": 0.35, "civ_speed": -0.30, "mil_speed": -0.30},
    "low_economic_mobilisation": {"cg_abs": 0.30, "civ_speed": 0.0, "mil_speed": -0.10},
    "partial_economic_mobilisation": {"cg_abs": 0.25, "civ_speed": 0.0, "mil_speed": 0.10},
    "war_economy": {"cg_abs": 0.20, "civ_speed": 0.0, "mil_speed": 0.20},
    "tot_economic_mobilisation": {"cg_abs": 0.15, "civ_speed": 0.0, "mil_speed": 0.30},
    "free_trade": {"research_speed": 0.10, "civ_speed": 0.15, "mil_speed": 0.15, "factory_output": 0.15},
    "export_focus": {"research_speed": 0.05, "civ_speed": 0.10, "mil_speed": 0.10, "factory_output": 0.10},
    "limited_exports": {"research_speed": 0.01, "civ_speed": 0.05, "mil_speed": 0.05, "factory_output": 0.05},
    "closed_economy": {"research_speed": 0.0, "civ_speed": 0.0, "mil_speed": 0.0, "factory_output": 0.0},
}

_LAW_GROUPS = ("economy", "trade_laws", "mobilization_laws")


def _as_float(val, default=None):
    if val is None or isinstance(val, bool):
        return default
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return default
        try:
            return float(s)
        except ValueError:
            return default
    return default


def _as_int(val, default=None):
    fv = _as_float(val, None)
    if fv is None or math.isnan(fv) or math.isinf(fv):
        return default
    return int(round(fv))


def _dict(obj):
    return obj if isinstance(obj, dict) else {}


def _list(obj):
    return obj if isinstance(obj, list) else []


def _parse_iso_date(val):
    if not isinstance(val, str):
        return None
    m = _RE_ISO_DATE.match(val.strip())
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def _extract_current_date(state):
    st = _dict(state)
    snap = _dict(st.get("snapshot"))
    d = _dict(_dict(snap.get("state")).get("date"))
    y = _as_int(d.get("year"), None)
    m = _as_int(d.get("month"), None)
    day = _as_int(d.get("day"), None)
    if y and m and day:
        try:
            return date(y, m, day)
        except ValueError:
            pass
    return date(1936, 1, 1)


def _add_months(dt, months):
    total_m = (dt.year * 12 + (dt.month - 1)) + int(months)
    y = total_m // 12
    m = (total_m % 12) + 1
    max_day = 28 if m == 2 else (30 if m in (4, 6, 9, 11) else 31)
    return date(y, m, min(dt.day, max_day))


def _earliest_war_plan_date(state, *, after_dt=None):
    st = _dict(state)
    sp = _dict(st.get("strategic_plan"))
    cur = _dict(sp.get("current_plan"))
    dates = []
    for w in _list(cur.get("war_plan")):
        if isinstance(w, dict):
            dt = _parse_iso_date(w.get("not_before"))
            if dt is not None and (after_dt is None or (dt - after_dt).days > 7):
                dates.append(dt)
    return min(dates) if dates else None


def _player_tag(state):
    st = _dict(state)
    res_c = _dict(_dict(st.get("research")).get("country"))
    snap_c = _dict(_dict(_dict(st.get("snapshot")).get("state")).get("player_country"))
    return str(res_c.get("tag") or snap_c.get("tag") or "GER").strip().upper()


def _focus_compounding_score(rewards):
    score = 0.0
    for r in (rewards or []):
        r_low = str(r or "").lower()
        mult = 1.0
        m = re.search(r"\+?(\d+)", r_low)
        if m and ("research_slot" in r_low or "civ" in r_low or "mil" in r_low or "dock" in r_low or "infra" in r_low):
            mult = max(1.0, float(int(m.group(1))))
        for token, weight in _FOCUS_REWARD_WEIGHTS:
            if token in r_low:
                score += weight * (mult if weight > 0 else 1.0)
                break
    return round(score, 2)


def _normalize_prereq_groups(raw_prereqs):
    groups = []
    for grp in (raw_prereqs or []):
        if isinstance(grp, str) and grp.strip():
            groups.append([grp.strip()])
        elif isinstance(grp, (list, tuple)):
            items = [str(x).strip() for x in grp if isinstance(x, str) and x.strip()]
            if items:
                groups.append(items)
    return groups


def _build_focus_graph(state, params, game_root):
    st = _dict(state)
    p = _dict(params)
    foc = _dict(st.get("focus"))
    cur = foc.get("current") if isinstance(foc.get("current"), dict) else None
    cur_key = cur.get("name") if cur else None
    cur_id = _as_int(cur.get("focus"), None) if cur else None

    cand_by_key = {}
    for c in _list(foc.get("candidates")):
        if isinstance(c, dict) and c.get("name"):
            cand_by_key[str(c["name"])] = c

    loc_entries = _dict(_dict(st.get("localization")).get("entries"))
    recorded_done = {
        str(k) for k in _list(_dict(st.get("strategic_plan")).get("completed_focuses")) if isinstance(k, str) and k
    } | {
        str(k) for k in _list(foc.get("completed_focuses")) if isinstance(k, str) and k
    }

    nodes = {}
    status_map = {}
    id_map = {}
    source = "live_candidates_fallback"

    override = p.get("focus_nodes_override")
    if isinstance(override, dict) and override:
        source = "focus_nodes_override"
        for raw_k, raw_n in override.items():
            if not isinstance(raw_n, dict):
                continue
            k = str(raw_n.get("key") or raw_k)
            days = _as_int(raw_n.get("days"), None)
            if days is None:
                cost = _as_float(raw_n.get("cost"), 10.0) or 10.0
                days = int(round(cost * 7.0))
            xor_raw = raw_n.get("mutually_exclusive")
            if xor_raw is None:
                xor_raw = raw_n.get("xor")
            nodes[k] = {
                "key": k,
                "title": str(loc_entries.get(k) or raw_n.get("title") or k),
                "days": max(1, days),
                "prerequisites": _normalize_prereq_groups(raw_n.get("prerequisites") or raw_n.get("prereqs")),
                "mutually_exclusive": [str(x) for x in (xor_raw or []) if x],
                "rewards": [str(r) for r in (raw_n.get("rewards") or [])],
            }
            if raw_n.get("status"):
                status_map[k] = str(raw_n["status"])
            if isinstance(raw_n.get("focus_id"), int):
                id_map[k] = raw_n["focus_id"]
            if raw_n.get("selectable_now") is True and k not in status_map:
                status_map[k] = "selectable_now"
    else:
        tag = _player_tag(st)
        live_keys = tuple(sorted(({cur_key} if cur_key else set()) | set(cand_by_key.keys())))
        root = mti._resolve_game_root(game_root)
        tree = mti.load_country_focus_tree(tag, str(root) if root else "", live_keys=live_keys)
        if tree and isinstance(tree.get("nodes"), dict):
            source = f"focus_tree:{tree.get('source_file') or tag}"
            view = mti.inspect_focus_tree(st, filter_id="all", game_root=game_root)
            cols = _list(view.get("node_cols"))
            idx_map = {col: i for i, col in enumerate(cols)} if cols else {}
            if all(c in idx_map for c in ("key", "status", "focus_id")):
                for row in _list(view.get("nodes")):
                    rk = row[idx_map["key"]]
                    status_map[rk] = row[idx_map["status"]]
                    if row[idx_map["focus_id"]] is not None:
                        id_map[rk] = row[idx_map["focus_id"]]
            for k, n in tree["nodes"].items():
                nodes[k] = {
                    "key": k,
                    "title": str(loc_entries.get(k) or n.get("title") or k),
                    "days": max(1, int(n.get("days") or 70)),
                    "prerequisites": _normalize_prereq_groups(n.get("prerequisites")),
                    "mutually_exclusive": [str(x) for x in (n.get("mutually_exclusive") or [])],
                    "rewards": [str(r) for r in (n.get("rewards") or [])],
                }
        else:
            # Offline fallback from live focus observation.
            for k in recorded_done:
                nodes[k] = {
                    "key": k,
                    "title": str(loc_entries.get(k) or k),
                    "days": 70,
                    "prerequisites": [],
                    "mutually_exclusive": [],
                    "rewards": [],
                }
                status_map[k] = "completed"
            if cur_key:
                req_raw = _as_float(cur.get("required_progress_days_raw"), None)
                c_days = int(round(req_raw / _DEFAULT_SCALE)) if req_raw and req_raw > 0 else 70
                nodes[cur_key] = {
                    "key": cur_key,
                    "title": str(loc_entries.get(cur_key) or cur_key),
                    "days": max(1, c_days),
                    "prerequisites": [],
                    "mutually_exclusive": [],
                    "rewards": [],
                }
                status_map[cur_key] = "in_progress"
                if cur_id is not None:
                    id_map[cur_key] = cur_id
            for ck, cobj in cand_by_key.items():
                req_raw = _as_float(cobj.get("required_progress_days_raw"), None)
                c_days = int(round(req_raw / _DEFAULT_SCALE)) if req_raw and req_raw > 0 else 70
                nodes[ck] = {
                    "key": ck,
                    "title": str(loc_entries.get(ck) or ck),
                    "days": max(1, c_days),
                    "prerequisites": [],
                    "mutually_exclusive": [],
                    "rewards": [],
                }
                status_map[ck] = "selectable_now" if cobj.get("selectable_now") else "candidate_locked"
                if isinstance(cobj.get("focus"), int):
                    id_map[ck] = cobj["focus"]

    # Overlay live state onto override / parsed tree consistently.
    for k in recorded_done:
        if k in nodes:
            status_map[k] = "completed"
    if cur_key and cur_key in nodes:
        status_map[cur_key] = "in_progress"
        if cur_id is not None:
            id_map[cur_key] = cur_id
    for ck, cobj in cand_by_key.items():
        if ck in nodes and status_map.get(ck) not in ("completed", "completed_inferred", "in_progress"):
            status_map[ck] = "selectable_now" if cobj.get("selectable_now") else "candidate_locked"
            if isinstance(cobj.get("focus"), int):
                id_map[ck] = cobj["focus"]

    done_set = {k for k, s in status_map.items() if s in ("completed", "completed_inferred")}
    # Infer single-parent completed ancestors for override/fallback trees as well.
    seed = ([cur_key] if cur_key in nodes else []) + [
        k for k, s in status_map.items() if s == "selectable_now"
    ]
    anc_stack = list(seed)
    seen_anc = set()
    while anc_stack:
        k = anc_stack.pop()
        if k in seen_anc or k not in nodes:
            continue
        seen_anc.add(k)
        for grp in nodes[k]["prerequisites"]:
            present = [p_k for p_k in grp if p_k in nodes]
            if len(present) == 1:
                parent = present[0]
                if parent != cur_key and parent not in cand_by_key and status_map.get(parent) != "selectable_now":
                    if parent not in done_set:
                        done_set.add(parent)
                        status_map.setdefault(parent, "completed_inferred")
                        anc_stack.append(parent)

    excluded_set = {k for k, s in status_map.items() if s == "mutually_excluded"}
    for active_k in done_set | ({cur_key} if cur_key else set()):
        if active_k in nodes:
            for peer in nodes[active_k]["mutually_exclusive"]:
                if peer in nodes and peer not in done_set and peer != cur_key:
                    excluded_set.add(peer)
                    status_map[peer] = "mutually_excluded"

    for k, n in nodes.items():
        n["compounding_score"] = _focus_compounding_score(n["rewards"])
        status_map.setdefault(k, "locked")

    return {
        "source": source,
        "nodes": nodes,
        "status": status_map,
        "ids": id_map,
        "done_set": done_set,
        "excluded_set": excluded_set,
        "cur_key": cur_key,
        "cur_obj": cur,
    }


def _current_focus_remaining_days(foc, cur_obj, cur_key, nodes):
    if not cur_obj or not cur_key:
        return 0
    cost_obs = _dict(foc.get("cost_observation"))
    scale = _as_float(cost_obs.get("fixed_scale"), None)

    req_raw = _as_float(cur_obj.get("required_progress_days_raw"), None)
    if req_raw is not None and req_raw > 0:
        total_days = req_raw / (scale or _DEFAULT_SCALE)
    elif cur_key in nodes:
        total_days = float(nodes[cur_key]["days"])
    else:
        total_days = 70.0

    prog_raw = _as_float(foc.get("progress_raw"), 0.0) or 0.0
    if scale is not None and scale > 0:
        prog_days = prog_raw / scale
    elif prog_raw > max(365.0, total_days * 2.0):
        prog_days = prog_raw / _DEFAULT_SCALE
    else:
        prog_days = prog_raw

    daily_rate = 1.0
    dp_raw = _as_float(cost_obs.get("daily_progress_raw"), None)
    if dp_raw is not None and dp_raw > 0:
        daily_rate = max(0.1, dp_raw / (scale or _DEFAULT_SCALE))

    rem = max(0.0, total_days - prog_days) / daily_rate
    return int(math.ceil(rem)) if rem > 1e-6 else 0


def _resolve_focus_targets(raw_targets, nodes, done_set, excluded_set, state):
    by_low = {k.lower(): k for k in nodes}
    by_title = {}
    for k, n in nodes.items():
        tl = str(n.get("title") or "").strip().casefold()
        if tl and tl not in by_title:
            by_title[tl] = k

    resolved = []
    unresolved = []
    for entry in (raw_targets or []):
        s = str(entry or "").strip()
        if not s:
            continue
        k = s if s in nodes else by_low.get(s.lower()) or by_title.get(s.casefold())
        if k:
            if k not in resolved:
                resolved.append(k)
        else:
            unresolved.append(s)

    if resolved or raw_targets is not None:
        return resolved, unresolved

    # Auto-select from war_plan focus keys + highest compounding/war nodes.
    sp_cur = _dict(_dict(state.get("strategic_plan")).get("current_plan"))
    war_focus_keys = [
        str(w.get("focus_key")).strip()
        for w in _list(sp_cur.get("war_plan"))
        if isinstance(w, dict) and w.get("focus_key")
    ]
    for fk in war_focus_keys:
        k = fk if fk in nodes else by_low.get(fk.lower())
        if k and k not in resolved and k not in done_set and k not in excluded_set:
            resolved.append(k)

    scored = []
    for k, n in nodes.items():
        if k in done_set or k in excluded_set or k in resolved:
            continue
        cs = n["compounding_score"]
        if cs > 0:
            scored.append((cs, -n["days"], k))
    scored.sort(reverse=True)
    for _, _, k in scored[:4]:
        resolved.append(k)
    return resolved, unresolved


def _min_closure_for_node(target_k, nodes, done_set, cur_key, cur_rem_days, fixed_chosen, blocked_set, visiting):
    """Return (cost_days, set_of_nodes) for minimum-day prerequisite closure, or None if fully blocked."""
    if target_k not in nodes:
        return 0, set()
    if target_k in done_set:
        return 0, set()
    if target_k in blocked_set and target_k not in fixed_chosen:
        return None
    if target_k in visiting:
        return None

    next_visiting = visiting | {target_k}
    selected = set() if target_k in fixed_chosen else {target_k}
    cost = 0 if target_k in fixed_chosen else (cur_rem_days if target_k == cur_key else nodes[target_k]["days"])

    # Check direct XOR against fixed_chosen.
    for peer in nodes[target_k]["mutually_exclusive"]:
        if peer in fixed_chosen or peer in selected:
            return None

    for grp in nodes[target_k]["prerequisites"]:
        present = [p for p in grp if p in nodes]
        if not present:
            continue
        # Zero-cost satisfied option if any peer is already done, in fixed_chosen, or selected.
        if any(p in done_set or p in fixed_chosen or p in selected for p in present):
            continue
        best_branch = None
        for cand in present:
            if cand in blocked_set:
                continue
            res = _min_closure_for_node(
                cand,
                nodes,
                done_set,
                cur_key,
                cur_rem_days,
                fixed_chosen | selected,
                blocked_set,
                next_visiting,
            )
            if res is None:
                continue
            c_cost, c_nodes = res
            # Tie-break: lower cost, fewer nodes, higher compounding score, deterministic name.
            rank = (c_cost, len(c_nodes), -sum(nodes[x]["compounding_score"] for x in c_nodes), cand)
            if best_branch is None or rank < best_branch[0]:
                best_branch = (rank, c_cost, c_nodes)
        if best_branch is None:
            return None
        _, b_cost, b_nodes = best_branch
        cost += b_cost
        selected |= b_nodes

    return cost, selected


def _topological_focus_order(required_nodes, nodes, done_set, cur_key, prefer_compounding):
    req_set = set(required_nodes)
    # Build DAG dependencies within req_set (picking the chosen peer from each OR group).
    parents_of = {}
    children_of = {k: set() for k in req_set}
    for k in req_set:
        deps = set()
        for grp in nodes[k]["prerequisites"]:
            present = [p for p in grp if p in nodes]
            if not present:
                continue
            if any(p in done_set for p in present):
                continue
            in_req = [p for p in present if p in req_set and p != k]
            if in_req:
                # If multiple peers somehow both exist in req_set, pick earliest/cheapest.
                chosen_p = min(in_req, key=lambda p: (nodes[p]["days"], -nodes[p]["compounding_score"], p))
                deps.add(chosen_p)
                children_of[chosen_p].add(k)
        parents_of[k] = deps

    # Compute effective downstream compounding score so prerequisites of high-value focuses inherit priority.
    eff_cache = {}

    def _eff_score(k, seen=frozenset()):
        if k in eff_cache:
            return eff_cache[k]
        if k in seen:
            return nodes[k]["compounding_score"]
        best = nodes[k]["compounding_score"]
        for ch in children_of.get(k, ()):
            best = max(best, _eff_score(ch, seen | {k}))
        eff_cache[k] = best
        return best

    indeg = {k: len(parents_of[k]) for k in req_set}
    ready = [k for k, d in indeg.items() if d == 0]
    order = []

    while ready:
        def _rank(k):
            is_cur = 0 if k == cur_key else 1
            if prefer_compounding:
                return (
                    is_cur,
                    -_eff_score(k),
                    -nodes[k]["compounding_score"],
                    nodes[k]["days"],
                    k,
                )
            return (is_cur, nodes[k]["days"], k)

        ready.sort(key=_rank)
        picked = ready.pop(0)
        order.append(picked)
        for ch in children_of.get(picked, ()):
            indeg[ch] -= 1
            if indeg[ch] == 0:
                ready.append(ch)

    if len(order) < len(req_set):
        for k in sorted(req_set - set(order)):
            order.append(k)
    return order


def calculate_focus_scheduler(state, *, params=None, game_root=None):
    """Compute minimum-day prerequisite closure, XOR conflicts, and compounding-first focus order."""
    st = _dict(state)
    p = _dict(params)
    start_dt = _extract_current_date(st)

    target_date_dt = _parse_iso_date(p.get("target_date"))
    if target_date_dt is None:
        target_date_dt = _earliest_war_plan_date(st)

    prefer_compounding = bool(p.get("prefer_compounding", True))
    graph = _build_focus_graph(st, p, game_root)
    nodes = graph["nodes"]
    status_map = graph["status"]
    id_map = graph["ids"]
    done_set = graph["done_set"]
    excluded_set = graph["excluded_set"]
    cur_key = graph["cur_key"]
    cur_obj = graph["cur_obj"]
    foc = _dict(st.get("focus"))

    cur_rem_days = _current_focus_remaining_days(foc, cur_obj, cur_key, nodes)

    raw_targets = p.get("target_focuses")
    if raw_targets is None:
        sp_cur = _dict(_dict(st.get("strategic_plan")).get("current_plan"))
        roadmap = _list(sp_cur.get("focus_roadmap")) or _list(sp_cur.get("focus_roadmap_keys"))
        raw_targets = roadmap if roadmap else None

    targets, unresolved = _resolve_focus_targets(raw_targets, nodes, done_set, excluded_set, st)

    conflicts = []
    chosen_set = set()
    blocked_set = set(excluded_set)
    # Also seed blocked_set with XOR peers of targets themselves so OR branches avoid self-conflict.
    target_xor = set()
    for tk in targets:
        if tk in nodes:
            target_xor.update(nodes[tk]["mutually_exclusive"])

    for tk in targets:
        if tk in excluded_set:
            conflicts.append({
                "type": "excluded_by_completed_or_active",
                "focus": tk,
                "reason": f"{tk} is mutually exclusive with an already completed or active focus.",
            })
            continue
        res = _min_closure_for_node(
            tk,
            nodes,
            done_set,
            cur_key,
            cur_rem_days,
            chosen_set,
            blocked_set | (target_xor - {tk}),
            frozenset(),
        )
        if res is None:
            # Retry without target_xor to identify explicit conflict.
            res_raw = _min_closure_for_node(
                tk, nodes, done_set, cur_key, cur_rem_days, chosen_set, blocked_set, frozenset()
            )
            if res_raw is None:
                conflicts.append({
                    "type": "mutually_exclusive",
                    "focus": tk,
                    "reason": f"{tk} (or its prerequisites) conflicts with another selected target.",
                })
                continue
            _, add_nodes = res_raw
        else:
            _, add_nodes = res
        for an in add_nodes:
            for peer in nodes[an]["mutually_exclusive"]:
                if peer in chosen_set or peer in add_nodes:
                    conflicts.append({
                        "type": "mutually_exclusive",
                        "focus_a": an,
                        "focus_b": peer,
                        "reason": f"{an} and {peer} are mutually exclusive.",
                    })
                blocked_set.add(peer)
        chosen_set |= add_nodes

    ordered = _topological_focus_order(chosen_set, nodes, done_set, cur_key, prefer_compounding)

    schedule = []
    # If an active focus is running and NOT in chosen_set, queued focuses wait cur_rem_days before starting.
    cursor_days = 0 if (not cur_key or cur_key in chosen_set) else cur_rem_days
    for k in ordered:
        n = nodes[k]
        d = cur_rem_days if k == cur_key else n["days"]
        s_dt = start_dt + timedelta(days=cursor_days)
        e_dt = start_dt + timedelta(days=cursor_days + d)
        cursor_days += d
        sel_now = status_map.get(k) == "selectable_now"
        schedule.append({
            "key": k,
            "title": n["title"],
            "days": d,
            "start_date": s_dt.isoformat(),
            "end_date": e_dt.isoformat(),
            "compounding_score": n["compounding_score"],
            "rewards": list(n["rewards"]),
            "selectable_now": sel_now,
            "focus_id": id_map.get(k),
        })

    total_days = cursor_days
    earliest_dt = start_dt + timedelta(days=total_days)
    slack_days = (target_date_dt - earliest_dt).days if target_date_dt is not None else None
    feasible = (slack_days >= 0) if slack_days is not None else None

    ready_next = None
    if cur_key is None and schedule:
        first = schedule[0]
        if first["selectable_now"] and isinstance(first["focus_id"], int):
            ready_next = {
                "operation": "focus.select",
                "parameter": first["focus_id"],
                "secondary": 0,
                "focus_key": first["key"],
                "title": first["title"],
            }

    target_set = set(targets)
    milestones = [
        {
            "id": row["key"],
            "label": row["title"],
            "date": row["end_date"],
            "category": "focus",
        }
        for row in schedule
        if row["key"] in target_set or row["compounding_score"] >= 20.0
    ]

    return {
        "available": True,
        "calculator": "focus_scheduler",
        "tree_source": graph["source"],
        "start_date": start_dt.isoformat(),
        "target_date": target_date_dt.isoformat() if target_date_dt is not None else None,
        "current_focus": cur_key,
        "current_focus_remaining_days": cur_rem_days,
        "total_days_required": total_days,
        "earliest_completion_date": earliest_dt.isoformat(),
        "slack_days": slack_days,
        "feasible_before_target": feasible,
        "conflicts": conflicts,
        "unresolved_targets": unresolved,
        "schedule": schedule,
        "recommended_focus_roadmap": [row["key"] for row in schedule],
        "ready_next_action": ready_next,
        "key_milestones": milestones,
    }


def _extract_modifier_map(item):
    mods = {}
    if not isinstance(item, dict):
        return mods
    for te in _list(item.get("trait_effects")):
        if not isinstance(te, dict):
            continue
        for v in _list(te.get("values")):
            if isinstance(v, dict) and v.get("key"):
                val = _as_float(v.get("value_decimal"), None)
                if val is not None:
                    mods[str(v["key"])] = mods.get(str(v["key"]), 0.0) + val
    eff = item.get("effects")
    if isinstance(eff, dict):
        vals = _list(eff.get("values")) or _list(eff.get("companies"))
        for v in vals:
            if isinstance(v, dict) and v.get("key"):
                val = _as_float(v.get("value_decimal"), None)
                if val is not None:
                    mods[str(v["key"])] = mods.get(str(v["key"]), 0.0) + val
    return mods


def _infer_research_speed_bonus(state):
    st = _dict(state)
    res = _dict(st.get("research"))
    for s in _list(res.get("slots")):
        if not isinstance(s, dict):
            continue
        di = _dict(s.get("decision_info"))
        emp = _dict(s.get("empirical_progress"))
        ahead = _as_int(di.get("calendar_days_ahead"), 0) or 0
        avg_raw = _as_float(emp.get("average_work_per_day_raw"), None)
        if emp.get("available") and avg_raw is not None and avg_raw > 0 and ahead == 0:
            return max(0.0, round((avg_raw / _DEFAULT_SCALE) - 1.0, 4)), "observed_slot_rate"

    pol = _dict(st.get("politics"))
    total_rs = 0.0
    matched = []
    for law in _list(pol.get("laws")):
        if not isinstance(law, dict) or not law.get("installed"):
            continue
        mods = _extract_modifier_map(law)
        if "research_speed_factor" in mods:
            total_rs += mods["research_speed_factor"]
            matched.append(str(law.get("name") or "law"))
        else:
            lname = str(law.get("name") or "").lower()
            prof = _FALLBACK_PP_PROFILES.get(lname)
            if prof and "research_speed" in prof:
                total_rs += prof["research_speed"]
                matched.append(lname)
    for adv in _list(_dict(pol.get("advisors")).get("candidates")):
        if isinstance(adv, dict) and adv.get("installed"):
            mods = _extract_modifier_map(adv)
            if "research_speed_factor" in mods:
                total_rs += mods["research_speed_factor"]
                matched.append(str(adv.get("name") or "advisor"))
    for idea in _list(pol.get("ideas")):
        if isinstance(idea, dict) and idea.get("installed"):
            mods = _extract_modifier_map(idea)
            if "research_speed_factor" in mods:
                total_rs += mods["research_speed_factor"]
                matched.append(str(idea.get("key") or "idea"))
    if matched:
        return max(-0.5, round(total_rs, 4)), f"inferred_from:{','.join(matched)}"
    return 0.0, "default_0.0"


def _analyze_ahead_of_time(
    tech_key,
    *,
    research_cost,
    start_year,
    current_date,
    speed_bonus,
    ahead_reduction_years,
    banked_days,
    defines,
):
    target_jan1 = date(max(1900, int(start_year)), 1, 1)
    days_until_jan1 = max(0, (target_jan1 - current_date).days)
    raw_delays = [0, 30, 60, 90, 180, 270, 365, days_until_jan1]
    delays = sorted({d for d in raw_delays if 0 <= d <= max(365, days_until_jan1)})

    sims = {}
    for d in delays:
        dt = current_date + timedelta(days=d)
        sims[d] = hoi4_defines.simulate_research_days(
            base_research_cost=research_cost,
            start_year=start_year,
            current_date=dt,
            speed_bonus=speed_bonus,
            ahead_reduction_years=ahead_reduction_years,
            banked_days=banked_days,
            defines=defines,
        )

    now_sim = sims[0]
    base_no_ahead = float(now_sim["base_days_no_ahead"] or 1.0)
    threshold = 0.15 * base_no_ahead

    best_delay = None
    for d in delays:
        if sims[d]["slot_days_lost_to_ahead"] <= threshold + 1e-9:
            best_delay = d
            break
    if best_delay is None:
        best_delay = days_until_jan1

    best_sim = sims[best_delay]
    now_comp = date.fromisoformat(now_sim["completion_date"])
    best_comp = date.fromisoformat(best_sim["completion_date"])
    waiting_saves = round(max(0.0, float(now_sim["days"] - best_sim["days"])), 1)
    comp_delay = (best_comp - now_comp).days

    if now_sim["slot_days_lost_to_ahead"] <= threshold + 1e-9:
        verdict = "start_now"
    elif now_sim["initial_years_ahead"] >= 1.5 or now_sim["slot_days_lost_to_ahead"] >= 0.75 * base_no_ahead:
        verdict = "rush_expensive"
    else:
        verdict = "wait_recommended"

    return {
        "tech": tech_key,
        "start_year": int(start_year),
        "days_until_jan1": days_until_jan1,
        "start_now_days": now_sim["days"],
        "start_now_completion": now_sim["completion_date"],
        "base_days_no_ahead": now_sim["base_days_no_ahead"],
        "initial_years_ahead": now_sim["initial_years_ahead"],
        "slot_days_lost_to_ahead": now_sim["slot_days_lost_to_ahead"],
        "best_efficiency_start_date": (current_date + timedelta(days=best_delay)).isoformat(),
        "best_efficiency_delay_days": best_delay,
        "waiting_saves_slot_days": waiting_saves,
        "completion_delay_if_wait_days": comp_delay,
        "verdict": verdict,
    }


def _tech_compounding_score(tech_key, meta):
    mods = _dict(meta.get("modifiers"))
    cats = set(meta.get("categories") or [])
    score = 0.0
    score += 120.0 * float(mods.get("research_speed_factor") or 0.0) * 10.0
    score += 40.0 * float(mods.get("industrial_capacity_factory") or 0.0) * 10.0
    score += 35.0 * float(mods.get("production_speed_buildings_factor") or 0.0) * 10.0
    score += 30.0 * float(mods.get("production_factory_max_efficiency_factor") or 0.0) * 10.0
    if "computing_tech" in cats or "electronics" in cats:
        score += 18.0
    if "construction_tech" in cats or "industry" in cats:
        score += 15.0
    if any(tok in tech_key for tok in ("computing", "electronic_mechanical")):
        score += 12.0
    if any(tok in tech_key for tok in ("construction", "machine_tools", "concentrated_industry", "dispersed_industry")):
        score += 10.0
    return round(score, 2)


def calculate_research_scheduler(state, *, params=None, game_root=None):
    """Evaluate ahead-of-time timing penalties and schedule techs across parallel research slots."""
    st = _dict(state)
    p = _dict(params)
    current_dt = _extract_current_date(st)
    defines_bundle = hoi4_defines.get_hoi4_defines(game_root)
    defines = defines_bundle["defines"]
    tech_bundle = hoi4_defines.get_tech_metadata(game_root)
    techs_db = _dict(tech_bundle.get("techs"))

    horizon_days = max(30, _as_int(p.get("horizon_days"), 730) or 730)
    ahead_red_years = max(0.0, _as_float(p.get("ahead_reduction_years"), 0.0) or 0.0)
    banked_days = max(0.0, _as_float(p.get("banked_days"), 0.0) or 0.0)

    if p.get("speed_bonus") is not None:
        speed_bonus = float(p["speed_bonus"])
        speed_src = "params_override"
    else:
        speed_bonus, speed_src = _infer_research_speed_bonus(st)

    res = _dict(st.get("research"))
    raw_slots = [s for s in _list(res.get("slots")) if isinstance(s, dict)]
    raw_cands = [c for c in _list(res.get("candidates")) if isinstance(c, dict)]

    cand_by_name = {}
    for c in raw_cands:
        cname = str(c.get("name") or "").strip()
        if cname:
            cand_by_name[cname] = c

    # Determine slot count and active slot remaining days.
    max_slots_override = _as_int(p.get("max_slots"), None)
    if max_slots_override is not None and max_slots_override > 0:
        slot_count = max_slots_override
    elif raw_slots:
        slot_count = len(raw_slots)
    else:
        slot_count = max(1, _as_int(res.get("slot_count"), 3) or 3)

    slot_rows = []
    active_techs = {}
    blocked_xor = set()
    idle_live_slots = []
    for idx in range(slot_count):
        s = raw_slots[idx] if idx < len(raw_slots) else {"slot": idx, "technology_id": 0, "technology": None}
        slot_idx = _as_int(s.get("slot"), idx)
        if slot_idx is None:
            slot_idx = idx
        tid = _as_int(s.get("technology_id"), 0) or 0
        tname = str(s.get("technology") or "").strip() or None
        if tid > 0 or tname:
            di = _dict(s.get("decision_info"))
            emp = _dict(s.get("empirical_progress"))
            meta = techs_db.get(tname or "", {})
            rc_raw = _as_float(di.get("base_research_cost_raw"), None)
            rc = (rc_raw / _DEFAULT_SCALE) if (rc_raw and rc_raw > 0) else float(meta.get("research_cost") or 1.5)
            sy = _as_int(di.get("template_start_year"), None) or int(meta.get("start_year") or current_dt.year)
            wf_raw = _as_float(di.get("work_fraction_raw"), None)
            rem_work_raw = _as_float(di.get("remaining_work_raw"), None)
            req_work_raw = _as_float(di.get("required_work_raw"), None)
            if wf_raw is not None:
                prog_frac = max(0.0, min(1.0, wf_raw / _DEFAULT_SCALE))
            elif rem_work_raw is not None and req_work_raw and req_work_raw > 0:
                prog_frac = max(0.0, min(1.0, 1.0 - (rem_work_raw / req_work_raw)))
            else:
                prog_raw = _as_float(s.get("progress_raw"), 0.0) or 0.0
                total_w = float(defines.get("BASE_TECH_COST", 110.0)) * max(0.1, rc)
                prog_frac = max(0.0, min(1.0, prog_raw / (_DEFAULT_SCALE * total_w)))

            est = _as_float(s.get("est_days"), None)
            if est is None and emp.get("available"):
                est = _as_float(emp.get("estimated_days_at_observed_rate"), None)
            if est is not None and est >= 0:
                rem_days = int(math.ceil(est))
            else:
                s_bank = max(banked_days, (_as_float(s.get("bank_raw"), 0.0) or 0.0) / _DEFAULT_SCALE)
                sim = hoi4_defines.simulate_research_days(
                    base_research_cost=rc,
                    start_year=sy,
                    current_date=current_dt,
                    speed_bonus=speed_bonus,
                    ahead_reduction_years=ahead_red_years,
                    banked_days=s_bank,
                    progress_fraction=prog_frac,
                    defines=defines,
                )
                rem_days = sim["days"]
            slot_rows.append({"slot": slot_idx, "free_day": rem_days, "active_tech": tname})
            if tname:
                active_techs[tname] = rem_days
                for x in (techs_db.get(tname, {}).get("xor") or []):
                    blocked_xor.add(x)
        else:
            slot_rows.append({"slot": slot_idx, "free_day": 0, "active_tech": None})
            idle_live_slots.append(slot_idx)

    # Determine target techs + compounding candidates.
    sp_cur = _dict(_dict(st.get("strategic_plan")).get("current_plan"))
    raw_targets = p.get("target_techs")
    if raw_targets is None:
        raw_targets = list(_list(sp_cur.get("research_priorities")))
    target_list = [str(x).strip() for x in raw_targets if str(x).strip()]
    target_set = set(target_list)

    # Determine completed/active techs from live world_live, slots, candidates, and inferred prereqs.
    done_techs = {str(x) for x in _list(res.get("completed_techs")) if x}
    snap_pc = _dict(_dict(_dict(st.get("snapshot")).get("state")).get("player_country"))
    player_tag = str(snap_pc.get("tag") or _dict(st.get("map")).get("own_tag") or _dict(res.get("country")).get("tag") or "").strip().upper()
    player_cid = _as_int(snap_pc.get("id") or _dict(st.get("map")).get("own_country_id") or _dict(res.get("country")).get("id"), None)
    for wc in _list(_dict(st.get("world_live")).get("countries")):
        if not isinstance(wc, dict):
            continue
        w_tag = str(wc.get("tag") or "").strip().upper()
        w_cid = _as_int(wc.get("country_id") or wc.get("id"), None)
        if wc.get("is_player") is True or (player_tag and w_tag == player_tag) or (player_cid is not None and w_cid == player_cid):
            for tk in _list(wc.get("researched_technologies")):
                if tk:
                    done_techs.add(str(tk).strip())
    done_techs.update(active_techs.keys())
    for cname, cobj in cand_by_name.items():
        if _dict(cobj.get("decision_info")).get("completion_threshold_reached"):
            done_techs.add(cname)

    raw_eligible_cands = {
        cname for cname, cobj in cand_by_name.items()
        if cobj.get("native_start_check_passed") is not False
        and not _dict(cobj.get("decision_info")).get("completion_threshold_reached")
    }

    def _infer_completed_prereqs(cname, seen=frozenset()):
        for pre in (techs_db.get(cname, {}).get("prerequisites") or []):
            if pre in seen:
                continue
            if pre not in raw_eligible_cands and pre not in active_techs:
                done_techs.add(pre)
                _infer_completed_prereqs(pre, seen | {pre})

    for cname in raw_eligible_cands:
        _infer_completed_prereqs(cname)

    cand_eligible_names = {c for c in raw_eligible_cands if c not in done_techs}

    # Build top compounding candidates to combine with explicit targets.
    comp_candidates = []
    for tk, meta in techs_db.items():
        if tk in target_set or tk in active_techs or tk in blocked_xor or tk in done_techs:
            continue
        cs = _tech_compounding_score(tk, meta)
        if cs >= 20.0 and int(meta.get("start_year") or 1936) <= current_dt.year + 2:
            comp_candidates.append((cs, int(meta.get("start_year") or 1936), tk))
    comp_candidates.sort(key=lambda r: (-r[0], r[1], r[2]))

    # Include live candidates that are compounding or eligible when targets are empty/small.
    seed_techs = list(target_list)
    if not seed_techs:
        for cname in cand_eligible_names:
            if cname in techs_db and _tech_compounding_score(cname, techs_db[cname]) > 0:
                seed_techs.append(cname)
        for _, _, tk in comp_candidates[:8]:
            if tk not in seed_techs:
                seed_techs.append(tk)
    else:
        for _, _, tk in comp_candidates[:4]:
            if tk not in seed_techs:
                seed_techs.append(tk)

    # Resolve prerequisites recursively from tech metadata (stopping at done, active, or live-eligible candidates).
    required_techs = {}

    def _add_with_prereqs(tk, is_explicit_target=False, seen=frozenset()):
        if tk in done_techs or tk in blocked_xor or tk in seen:
            return
        meta = techs_db.get(tk)
        if meta is None:
            # Allow live candidate even if absent from static metadata.
            if tk in cand_by_name:
                di = _dict(cand_by_name[tk].get("decision_info"))
                rc = (_as_float(di.get("base_research_cost_raw"), None) or _DEFAULT_SCALE) / _DEFAULT_SCALE
                sy = _as_int(di.get("template_start_year"), None) or current_dt.year
                required_techs[tk] = {
                    "research_cost": rc,
                    "start_year": sy,
                    "prerequisites": [],
                    "xor": [],
                    "categories": [],
                    "modifiers": {},
                    "is_target": is_explicit_target or tk in target_set,
                }
            return
        if tk in active_techs:
            return
        # Add XOR peers of explicit targets/chosen techs to blocked_xor so both aren't queued.
        for x in (meta.get("xor") or []):
            if x != tk and x not in target_set and x not in required_techs:
                blocked_xor.add(x)
        prereqs = []
        if tk not in cand_eligible_names:
            for pre in (meta.get("prerequisites") or []):
                if pre in techs_db and pre not in blocked_xor:
                    prereqs.append(pre)
                    _add_with_prereqs(pre, False, seen | {tk})
        required_techs[tk] = {
            **meta,
            "prerequisites": prereqs,
            "is_target": is_explicit_target or tk in target_set,
        }

    for tk in seed_techs:
        _add_with_prereqs(tk, tk in target_set)

    # Ahead-of-time analysis for ahead candidates and ahead targets.
    ahead_analyses = []
    seen_ahead = set()
    candidates_for_ahead = list(target_list) + [
        cname for cname in cand_by_name if cname not in target_set
    ] + [tk for tk in required_techs if tk not in target_set and tk not in cand_by_name]

    for tk in candidates_for_ahead:
        if tk in seen_ahead or tk in done_techs:
            continue
        cobj = cand_by_name.get(tk)
        di = _dict(cobj.get("decision_info")) if cobj else {}
        meta = techs_db.get(tk) or required_techs.get(tk) or {}
        sy = _as_int(di.get("template_start_year"), None) or _as_int(meta.get("start_year"), None)
        ahead_days_live = _as_int(di.get("calendar_days_ahead"), 0) or 0
        if sy is None:
            continue
        if sy > current_dt.year or ahead_days_live > 0:
            seen_ahead.add(tk)
            rc_raw = _as_float(di.get("base_research_cost_raw"), None)
            rc = (rc_raw / _DEFAULT_SCALE) if (rc_raw and rc_raw > 0) else float(meta.get("research_cost") or 1.5)
            ahead_analyses.append(
                _analyze_ahead_of_time(
                    tk,
                    research_cost=rc,
                    start_year=sy,
                    current_date=current_dt,
                    speed_bonus=speed_bonus,
                    ahead_reduction_years=ahead_red_years,
                    banked_days=banked_days,
                    defines=defines,
                )
            )

    # Simulate multi-slot parallel scheduling over [0, horizon_days].
    completed_at = dict(active_techs)
    for dt_k in done_techs:
        completed_at.setdefault(dt_k, 0)
    # Mark live candidate prerequisites that aren't in required_techs as already completed at day 0.
    for tk, info in required_techs.items():
        for pre in info["prerequisites"]:
            if pre not in required_techs and pre not in completed_at:
                completed_at[pre] = 0

    pending = set(required_techs.keys())
    slot_schedule = []
    # Track speed-bonus unlocks from completed active or scheduled research_speed_factor techs.
    bonus_events = []
    for act_k, fin_day in active_techs.items():
        rs_val = float((techs_db.get(act_k, {}).get("modifiers") or {}).get("research_speed_factor") or 0.0)
        if rs_val != 0.0:
            bonus_events.append((fin_day, rs_val))

    def _ready_day_for(tk):
        deps = required_techs[tk]["prerequisites"]
        if not deps:
            return 0
        if any(d not in completed_at for d in deps):
            return None
        return max(completed_at[d] for d in deps)

    def _effective_speed_at(day_idx):
        extra = sum(val for ev_day, val in bonus_events if ev_day <= day_idx)
        return speed_bonus + extra

    while pending:
        slot_rows.sort(key=lambda r: (r["free_day"], r["slot"]))
        cur_slot = slot_rows[0]
        s_free = cur_slot["free_day"]
        if s_free > horizon_days:
            break

        unlockable = []
        for tk in pending:
            rday = _ready_day_for(tk)
            if rday is not None:
                unlockable.append((tk, max(s_free, rday)))
        if not unlockable:
            break

        # Prefer techs ready at or near s_free, compounding/target-ordered, avoiding rush_expensive if alternatives exist.
        def _pick_rank(item):
            tk, st_day = item
            info = required_techs[tk]
            st_dt = current_dt + timedelta(days=st_day)
            yrs_ahead = max(0.0, (date(int(info["start_year"]), 1, 1) - st_dt).days / 365.0)
            rush_pen = 1 if yrs_ahead >= 1.25 else 0
            cs = _tech_compounding_score(tk, info)
            tgt_prio = target_list.index(tk) if tk in target_list else 999
            return (
                1 if st_day > s_free else 0,
                rush_pen,
                0 if info["is_target"] or cs >= 20.0 else 1,
                -cs,
                tgt_prio,
                st_day,
                info["start_year"],
                tk,
            )

        unlockable.sort(key=_pick_rank)
        chosen_tk, start_day = unlockable[0]
        if start_day > horizon_days:
            break

        info = required_techs[chosen_tk]
        start_dt = current_dt + timedelta(days=start_day)
        eff_sb = _effective_speed_at(start_day)
        sim = hoi4_defines.simulate_research_days(
            base_research_cost=info["research_cost"],
            start_year=info["start_year"],
            current_date=start_dt,
            speed_bonus=eff_sb,
            ahead_reduction_years=ahead_red_years,
            banked_days=banked_days,
            defines=defines,
        )
        end_day = start_day + sim["days"]
        cur_slot["free_day"] = end_day
        cur_slot["active_tech"] = chosen_tk
        completed_at[chosen_tk] = end_day
        pending.remove(chosen_tk)

        rs_val = float((info.get("modifiers") or {}).get("research_speed_factor") or 0.0)
        if rs_val != 0.0:
            bonus_events.append((end_day, rs_val))

        verdict = "start_now"
        if sim["slot_days_lost_to_ahead"] > 0.15 * max(1.0, sim["base_days_no_ahead"]):
            verdict = "rush_expensive" if sim["initial_years_ahead"] >= 1.5 else "wait_recommended"

        cand_id = cand_by_name[chosen_tk].get("id") if chosen_tk in cand_by_name else None
        slot_schedule.append({
            "slot": cur_slot["slot"],
            "tech": chosen_tk,
            "start_day": start_day,
            "days": sim["days"],
            "end_day": end_day,
            "start_date": start_dt.isoformat(),
            "end_date": sim["completion_date"],
            "start_year": info["start_year"],
            "ahead_verdict": verdict,
            "compounding_modifiers": dict(info.get("modifiers") or {}),
            "is_target": info["is_target"],
            "candidate_id": cand_id,
        })

    slot_schedule.sort(key=lambda r: (r["start_day"], r["slot"], r["end_day"]))

    # Ready actions for currently idle slots matching live candidates with can_start.
    ahead_verdict_by_tech = {a["tech"]: a.get("verdict") for a in ahead_analyses}
    has_on_time_cand = any(
        ahead_verdict_by_tech.get(cname) not in ("wait_recommended", "rush_expensive")
        and cname not in blocked_xor
        and isinstance(cand_by_name[cname].get("id"), int)
        for cname in cand_eligible_names
    )

    def _skip_ahead_in_ready(tk, sched_verdict=None):
        if not has_on_time_cand:
            return False
        v = ahead_verdict_by_tech.get(tk) or sched_verdict
        return v in ("wait_recommended", "rush_expensive")

    ready_actions = []
    assigned_cands = set()
    for idle_slot in idle_live_slots:
        matched = None
        for row in slot_schedule:
            tk = row["tech"]
            if (
                row["start_day"] == 0
                and tk in cand_eligible_names
                and tk not in assigned_cands
                and not _skip_ahead_in_ready(tk, row.get("ahead_verdict"))
            ):
                cobj = cand_by_name[tk]
                cid = cobj.get("id")
                if isinstance(cid, int):
                    matched = (tk, cid)
                    break
        if matched is None:
            for cname in sorted(cand_eligible_names):
                if (
                    cname not in assigned_cands
                    and cname not in blocked_xor
                    and not _skip_ahead_in_ready(cname)
                ):
                    cid = cand_by_name[cname].get("id")
                    if isinstance(cid, int):
                        matched = (cname, cid)
                        break
        if matched is not None:
            tk, cid = matched
            assigned_cands.add(tk)
            ready_actions.append({
                "operation": "research.start",
                "parameter": idle_slot,
                "secondary": cid,
                "tech": tk,
            })

    milestones = [
        {
            "id": row["tech"],
            "label": row["tech"],
            "date": row["end_date"],
            "category": "research",
        }
        for row in slot_schedule
        if row["is_target"] or row["compounding_modifiers"]
    ]

    return {
        "available": True,
        "calculator": "research_scheduler",
        "defines_source": defines_bundle["source"],
        "tech_metadata_source": tech_bundle.get("source"),
        "start_date": current_dt.isoformat(),
        "horizon_days": horizon_days,
        "slot_count": slot_count,
        "speed_bonus": round(speed_bonus, 4),
        "speed_bonus_source": speed_src,
        "active_slots": [
            {"slot": idx, "tech": tk, "estimated_remaining_days": d}
            for idx, (tk, d) in enumerate(sorted(active_techs.items()))
        ],
        "ahead_of_time_analyses": ahead_analyses,
        "slot_schedule": slot_schedule,
        "unscheduled_techs": sorted(pending),
        "ready_actions": ready_actions,
        "key_milestones": milestones,
    }


def _infer_daily_pp_gain(state, defines):
    st = _dict(state)
    pol = _dict(st.get("politics"))
    foc = _dict(st.get("focus"))
    scale = _as_float(pol.get("fixed_scale"), _DEFAULT_SCALE) or _DEFAULT_SCALE

    base_pp = float(defines.get("BASE_POLITICAL_POWER_INCREASE", 2.0))
    stab_raw = _as_float(pol.get("stability_raw"), None)
    stab_factor = 0.0
    if stab_raw is not None:
        stab = max(0.0, min(1.0, stab_raw / scale))
        stab_factor = (stab - 0.5) * 0.2

    pp_factor = 0.0
    flat_gain = 0.0
    notes = [f"base={base_pp:.2f}"]
    if abs(stab_factor) > 1e-4:
        notes.append(f"stability={stab_factor:+.3f}")

    for law in _list(pol.get("laws")):
        if isinstance(law, dict) and law.get("installed"):
            mods = _extract_modifier_map(law)
            pp_factor += mods.get("political_power_factor", 0.0)
            flat_gain += mods.get("political_power_gain", 0.0)
    for adv in _list(_dict(pol.get("advisors")).get("candidates")):
        if isinstance(adv, dict) and adv.get("installed"):
            mods = _extract_modifier_map(adv)
            if "political_power_factor" in mods or "political_power_gain" in mods:
                pp_factor += mods.get("political_power_factor", 0.0)
                flat_gain += mods.get("political_power_gain", 0.0)
            else:
                for tr in _list(adv.get("traits")):
                    prof = _FALLBACK_PP_PROFILES.get(str(tr).lower())
                    if prof:
                        pp_factor += prof.get("pp_factor", 0.0)
    for idea in _list(pol.get("ideas")):
        if isinstance(idea, dict) and idea.get("installed"):
            mods = _extract_modifier_map(idea)
            pp_factor += mods.get("political_power_factor", 0.0)
            flat_gain += mods.get("political_power_gain", 0.0)

    if abs(pp_factor) > 1e-4:
        notes.append(f"pp_factor={pp_factor:+.2f}")
    if abs(flat_gain) > 1e-4:
        notes.append(f"flat={flat_gain:+.2f}")

    focus_drain = 0.0
    if isinstance(foc.get("current"), dict) and foc["current"]:
        cost_obs = _dict(foc.get("cost_observation"))
        dp_pp_raw = _as_float(cost_obs.get("daily_political_power_raw"), None)
        if dp_pp_raw is not None:
            focus_drain = abs(dp_pp_raw / _as_float(cost_obs.get("fixed_scale"), _DEFAULT_SCALE))
        else:
            focus_drain = 1.0
        notes.append(f"focus=-{focus_drain:.2f}")

    daily = max(0.1, base_pp * max(0.1, 1.0 + stab_factor + pp_factor) + flat_gain - focus_drain)
    return round(daily, 4), "; ".join(notes)


def _extract_pp_item_profile(item, kind, installed_econ_cg, installed_econ_civ_spd, installed_econ_mil_spd):
    mods = _extract_modifier_map(item)
    name = str(item.get("name") or item.get("key") or "")
    key_low = name.lower()
    traits = [str(t).lower() for t in _list(item.get("traits"))]

    pp_factor = mods.get("political_power_factor", 0.0)
    pp_flat = mods.get("political_power_gain", 0.0)
    cg_delta = mods.get("consumer_goods_factor", 0.0) + mods.get("consumer_goods_expected_value", 0.0)
    civ_speed = mods.get("production_speed_industrial_complex_factor", 0.0) + mods.get("production_speed_buildings_factor", 0.0)
    mil_speed = mods.get("production_speed_arms_factory_factor", 0.0) + mods.get("production_speed_buildings_factor", 0.0)
    research_spd = mods.get("research_speed_factor", 0.0)

    # Apply fallback lookup when live modifiers weren't provided (e.g. compact fixtures).
    if not mods:
        for tok in [key_low] + traits:
            prof = _FALLBACK_PP_PROFILES.get(tok)
            if not prof:
                continue
            pp_factor += prof.get("pp_factor", 0.0)
            research_spd += prof.get("research_speed", 0.0)
            if "cg_abs" in prof and installed_econ_cg is not None:
                cg_delta += prof["cg_abs"] - installed_econ_cg
            elif "cg_delta" in prof:
                cg_delta += prof["cg_delta"]
            if "civ_speed" in prof:
                if kind == "law" and item.get("group") == "economy" and installed_econ_civ_spd is not None:
                    civ_speed += prof["civ_speed"] - installed_econ_civ_spd
                else:
                    civ_speed += prof["civ_speed"]
            if "mil_speed" in prof:
                if kind == "law" and item.get("group") == "economy" and installed_econ_mil_spd is not None:
                    mil_speed += prof["mil_speed"] - installed_econ_mil_spd
                else:
                    mil_speed += prof["mil_speed"]
    elif kind == "law" and item.get("group") == "economy":
        # Live law modifiers report absolute values for the new economy law (0.0 when omitted); convert to delta over installed law.
        if "consumer_goods_expected_value" in mods and installed_econ_cg is not None:
            cg_delta = mods["consumer_goods_expected_value"] - installed_econ_cg
        if installed_econ_civ_spd is not None:
            civ_speed = mods.get("production_speed_industrial_complex_factor", 0.0) - installed_econ_civ_spd
        if installed_econ_mil_spd is not None:
            mil_speed = mods.get("production_speed_arms_factory_factor", 0.0) - installed_econ_mil_spd

    parts = []
    if abs(pp_factor) > 1e-4:
        parts.append(f"PP {pp_factor:+.0%}")
    if abs(pp_flat) > 1e-4:
        parts.append(f"PP {pp_flat:+.2f}/d")
    if abs(cg_delta) > 1e-4:
        parts.append(f"CG {cg_delta:+.0%}")
    if abs(civ_speed) > 1e-4:
        parts.append(f"civ_spd {civ_speed:+.0%}")
    if abs(mil_speed) > 1e-4:
        parts.append(f"mil_spd {mil_speed:+.0%}")
    if abs(research_spd) > 1e-4:
        parts.append(f"research {research_spd:+.0%}")
    summary = ", ".join(parts) if parts else "utility/other"

    impact = (
        abs(pp_factor) * 100.0
        + abs(pp_flat) * 50.0
        + max(0.0, -cg_delta) * 140.0
        + max(0.0, civ_speed) * 60.0
        + max(0.0, mil_speed) * 50.0
        + max(0.0, research_spd) * 80.0
    )
    return {
        "pp_factor": pp_factor,
        "pp_flat": pp_flat,
        "cg_delta": cg_delta,
        "civ_speed": civ_speed,
        "mil_speed": mil_speed,
        "research_speed": research_spd,
        "impact": impact,
        "summary": summary,
    }


def _collect_pp_candidates(state, explicit_candidates):
    st = _dict(state)
    pol = _dict(st.get("politics"))
    scale = _as_float(pol.get("fixed_scale"), _DEFAULT_SCALE) or _DEFAULT_SCALE

    # Determine installed economy law baseline for relative CG/speed deltas.
    installed_econ_cg = 0.35
    installed_econ_civ_spd = -0.30
    installed_econ_mil_spd = -0.30
    for law in _list(pol.get("laws")):
        if isinstance(law, dict) and law.get("installed") and law.get("group") == "economy":
            mods = _extract_modifier_map(law)
            prof = _FALLBACK_PP_PROFILES.get(str(law.get("name") or "").lower(), {})
            if "consumer_goods_expected_value" in mods:
                installed_econ_cg = mods["consumer_goods_expected_value"]
                installed_econ_civ_spd = mods.get("production_speed_industrial_complex_factor", prof.get("civ_speed", 0.0))
                installed_econ_mil_spd = mods.get("production_speed_arms_factory_factor", prof.get("mil_speed", 0.0))
            else:
                installed_econ_cg = prof.get("cg_abs", installed_econ_cg)
                installed_econ_civ_spd = prof.get("civ_speed", installed_econ_civ_spd)
                installed_econ_mil_spd = prof.get("mil_speed", installed_econ_mil_spd)

    pool = []
    # Laws
    for law in _list(pol.get("laws")):
        if not isinstance(law, dict) or law.get("installed"):
            continue
        checks = _dict(law.get("checks"))
        eligible = bool(law.get("can_select")) or (
            checks.get("native_condition_1") is True
            and checks.get("native_condition_2") is True
            and checks.get("replacement_same_group", True) is True
        )
        if not eligible and not explicit_candidates:
            continue
        cost_raw = _as_float(law.get("expected_charge_raw"), None)
        if cost_raw is None:
            cost_raw = _as_float(law.get("cost_raw"), None)
        pp_cost = (cost_raw / scale) if cost_raw is not None else _as_float(law.get("pp_cost"), 150.0)
        prof = _extract_pp_item_profile(
            law, "law", installed_econ_cg, installed_econ_civ_spd, installed_econ_mil_spd
        )
        pool.append({
            "name": str(law.get("name") or ""),
            "kind": "law",
            "group": str(law.get("group") or "law"),
            "id": _as_int(law.get("id"), None),
            "pp_cost": max(1.0, float(pp_cost or 150.0)),
            "affordable_now": bool(law.get("can_select")),
            "operation": "politics.select_law",
            **prof,
        })

    # Advisors
    for adv in _list(_dict(pol.get("advisors")).get("candidates")):
        if not isinstance(adv, dict) or adv.get("installed"):
            continue
        eligible = bool(adv.get("can_appoint")) or bool(adv.get("eligible_except_funds"))
        if not eligible and not explicit_candidates:
            continue
        cost_raw = _as_float(adv.get("political_power_cost_raw"), None)
        pp_cost = (cost_raw / scale) if cost_raw is not None else _as_float(adv.get("pp_cost"), 150.0)
        prof = _extract_pp_item_profile(
            adv, "advisor", installed_econ_cg, installed_econ_civ_spd, installed_econ_mil_spd
        )
        pool.append({
            "name": str(adv.get("name") or adv.get("character_key") or ""),
            "kind": "advisor",
            "group": f"advisor:{adv.get('id') or adv.get('name')}",
            "id": _as_int(adv.get("id"), None),
            "pp_cost": max(1.0, float(pp_cost or 150.0)),
            "affordable_now": bool(adv.get("can_appoint")),
            "operation": "politics.appoint_advisor",
            **prof,
        })

    # Ideas (PP-priced industrial concerns / theorists / spirits)
    for idea in _list(pol.get("ideas")):
        if not isinstance(idea, dict) or idea.get("installed"):
            continue
        curr = str(idea.get("currency") or "political_power").lower()
        if "political" not in curr and curr != "pp":
            continue
        eligible = bool(idea.get("can_select")) or (
            idea.get("allowed") is True and idea.get("available") is True and idea.get("slot_free", True) is True
        )
        if not eligible and not explicit_candidates:
            continue
        pp_cost = _as_float(idea.get("cost"), None)
        if pp_cost is None:
            cr = _as_float(idea.get("cost_raw"), None)
            pp_cost = (cr / scale) if cr is not None else 150.0
        prof = _extract_pp_item_profile(
            idea, "idea", installed_econ_cg, installed_econ_civ_spd, installed_econ_mil_spd
        )
        pool.append({
            "name": str(idea.get("key") or idea.get("name") or ""),
            "kind": "idea",
            "group": str(idea.get("group") or f"idea:{idea.get('id')}"),
            "id": _as_int(idea.get("id"), None),
            "pp_cost": max(1.0, float(pp_cost or 150.0)),
            "affordable_now": bool(idea.get("can_select")),
            "operation": "politics.select_idea",
            **prof,
        })

    if explicit_candidates:
        wanted = []
        by_name = {c["name"].lower(): c for c in pool if c["name"]}
        for raw in explicit_candidates:
            if isinstance(raw, dict):
                nm = str(raw.get("name") or raw.get("key") or "")
                kind = str(raw.get("kind") or "law")
                prof = _extract_pp_item_profile(
                    raw, kind, installed_econ_cg, installed_econ_civ_spd, installed_econ_mil_spd
                )
                wanted.append({
                    "name": nm,
                    "kind": kind,
                    "group": str(raw.get("group") or nm),
                    "id": _as_int(raw.get("id"), None),
                    "pp_cost": max(1.0, float(_as_float(raw.get("pp_cost"), 150.0) or 150.0)),
                    "affordable_now": bool(raw.get("affordable_now", False)),
                    "operation": "politics.select_law" if kind == "law" else ("politics.appoint_advisor" if kind == "advisor" else "politics.select_idea"),
                    **prof,
                })
            else:
                key = str(raw or "").strip()
                if key.lower() in by_name:
                    wanted.append(by_name[key.lower()])
                elif key:
                    prof = _extract_pp_item_profile(
                        {"name": key}, "law", installed_econ_cg, installed_econ_civ_spd, installed_econ_mil_spd
                    )
                    wanted.append({
                        "name": key,
                        "kind": "law",
                        "group": key,
                        "id": None,
                        "pp_cost": 150.0,
                        "affordable_now": False,
                        "operation": "politics.select_law",
                        **prof,
                    })
        return wanted

    # Deduplicate mutually-exclusive law groups by picking highest impact option per group.
    best_by_group = {}
    others = []
    for c in pool:
        if c["kind"] == "law" and c["group"] in _LAW_GROUPS:
            prev = best_by_group.get(c["group"])
            if prev is None or (c["impact"], -c["pp_cost"]) > (prev["impact"], -prev["pp_cost"]):
                best_by_group[c["group"]] = c
        else:
            others.append(c)

    filtered = [c for c in list(best_by_group.values()) + others if c["impact"] > 0.0]
    filtered.sort(key=lambda c: (-c["impact"], c["pp_cost"], c["name"]))
    return filtered[:6]


def _simulate_pp_order(order, *, current_pp, base_daily_pp, base_pp_gain_for_factor, civ_total, horizon_days, start_dt):
    pp = float(current_pp)
    daily_pp = float(base_daily_pp)
    extra_civ_per_day = 0.0
    extra_research_per_day = 0.0
    civ_days_gained = 0.0
    research_days_gained = 0.0
    idx = 0
    unlocks = []
    n = len(order)

    for day in range(horizon_days + 1):
        # Buy as many queued items in order as affordable today.
        while idx < n and pp + 1e-9 >= order[idx]["pp_cost"]:
            item = order[idx]
            pp -= item["pp_cost"]
            # Apply compounding modifiers immediately for subsequent days.
            daily_pp = max(0.1, daily_pp + base_pp_gain_for_factor * item["pp_factor"] + item["pp_flat"])
            extra_civ_per_day += max(0.0, -item["cg_delta"]) * civ_total
            extra_civ_per_day += max(0.0, item["civ_speed"]) * civ_total * 0.25
            extra_civ_per_day += max(0.0, item["mil_speed"]) * civ_total * 0.15
            extra_research_per_day += max(0.0, item["research_speed"])
            unlocks.append({
                "name": item["name"],
                "kind": item["kind"],
                "id": item["id"],
                "pp_cost": round(item["pp_cost"], 1),
                "days_from_now": day,
                "unlock_date": (start_dt + timedelta(days=day)).isoformat(),
                "effects_summary": item["summary"],
                "affordable_now": day == 0 and item["affordable_now"],
                "operation": item["operation"],
            })
            idx += 1

        if day < horizon_days:
            pp += daily_pp
            civ_days_gained += extra_civ_per_day
            research_days_gained += extra_research_per_day

    # Extra net PP at horizon compared to never buying PP-boosting items.
    baseline_pp_at_horizon = float(current_pp) + float(base_daily_pp) * horizon_days - sum(
        u["pp_cost"] for u in unlocks
    )
    extra_net_pp = pp - baseline_pp_at_horizon
    unbought = n - len(unlocks)
    # Composite score balances civ-days gained, research speed-up, net PP gained, and completing all picks.
    composite = (
        civ_days_gained
        + research_days_gained * 6.0
        + extra_net_pp * 5.0
        - unbought * 2000.0
    )
    return {
        "order_names": [c["name"] for c in order],
        "unlocks": unlocks,
        "extra_civ_days_gained": round(civ_days_gained, 1),
        "extra_research_days_gained": round(research_days_gained, 2),
        "extra_net_pp_at_horizon": round(extra_net_pp, 1),
        "composite_score": round(composite, 2),
    }


def calculate_pp_scheduler(state, *, params=None, game_root=None):
    """Simulate exact permutations of PP laws/advisors/ideas to maximize compounding gains."""
    st = _dict(state)
    p = _dict(params)
    defines_bundle = hoi4_defines.get_hoi4_defines(game_root)
    defines = defines_bundle["defines"]

    start_dt = _extract_current_date(st)
    target_dt = _parse_iso_date(p.get("target_date"))
    if target_dt is None or (target_dt - start_dt).days <= 7:
        target_dt = _earliest_war_plan_date(st, after_dt=start_dt) or _add_months(start_dt, 18)
    horizon_days = max(1, (target_dt - start_dt).days)

    pol = _dict(st.get("politics"))
    scale = _as_float(pol.get("fixed_scale"), _DEFAULT_SCALE) or _DEFAULT_SCALE
    cur_pp = _as_float(_dict(pol.get("summary")).get("political_power"), None)
    if cur_pp is None:
        pp_raw = _as_float(pol.get("political_power_raw"), None)
        cur_pp = (pp_raw / scale) if pp_raw is not None else 0.0
    cur_pp = max(0.0, float(cur_pp))

    if p.get("daily_pp_gain") is not None:
        daily_pp = max(0.1, float(p["daily_pp_gain"]))
        daily_src = "params_override"
    else:
        daily_pp, daily_src = _infer_daily_pp_gain(st, defines)

    con = _dict(st.get("construction"))
    civ_total = max(1.0, float(_as_int(con.get("civilian_factories"), 20) or 20))
    base_pp_for_factor = float(defines.get("BASE_POLITICAL_POWER_INCREASE", 2.0))

    cands = _collect_pp_candidates(st, p.get("candidates"))
    sims = []
    if len(cands) <= 6:
        for perm in itertools.permutations(cands):
            sims.append(
                _simulate_pp_order(
                    perm,
                    current_pp=cur_pp,
                    base_daily_pp=daily_pp,
                    base_pp_gain_for_factor=base_pp_for_factor,
                    civ_total=civ_total,
                    horizon_days=horizon_days,
                    start_dt=start_dt,
                )
            )
    else:
        # Greedy fallback ordered by ROI-to-cost ratio.
        greedy = sorted(cands, key=lambda c: (-(c["impact"] / max(1.0, c["pp_cost"])), c["pp_cost"]))
        sims.append(
            _simulate_pp_order(
                greedy,
                current_pp=cur_pp,
                base_daily_pp=daily_pp,
                base_pp_gain_for_factor=base_pp_for_factor,
                civ_total=civ_total,
                horizon_days=horizon_days,
                start_dt=start_dt,
            )
        )

    sims.sort(key=lambda s: (-s["composite_score"], -s["extra_civ_days_gained"], s["order_names"]))
    best = sims[0] if sims else {
        "order_names": [],
        "unlocks": [],
        "extra_civ_days_gained": 0.0,
        "extra_net_pp_at_horizon": 0.0,
        "composite_score": 0.0,
    }

    optimal_order = best["unlocks"]
    top_orders = [
        {
            "rank": idx + 1,
            "order": s["order_names"],
            "extra_civ_days_gained": s["extra_civ_days_gained"],
            "extra_net_pp_at_horizon": s["extra_net_pp_at_horizon"],
            "composite_score": s["composite_score"],
        }
        for idx, s in enumerate(sims[:3])
    ]

    triggers = [
        {
            "pp": row["pp_cost"],
            "purpose": f"Select {row['name']} ({row['effects_summary']})",
            "unlock_date": row["unlock_date"],
        }
        for row in optimal_order
    ]

    ready_actions = []
    for row in optimal_order:
        if row["affordable_now"] and isinstance(row["id"], int):
            ready_actions.append({
                "operation": row["operation"],
                "parameter": row["id"],
                "secondary": 0,
                "name": row["name"],
                "pp_cost": row["pp_cost"],
            })

    milestones = [
        {
            "id": row["name"],
            "label": row["name"],
            "date": row["unlock_date"],
            "category": "politics",
        }
        for row in optimal_order
    ]

    return {
        "available": True,
        "calculator": "pp_scheduler",
        "start_date": start_dt.isoformat(),
        "target_date": target_dt.isoformat(),
        "horizon_days": horizon_days,
        "current_pp": round(cur_pp, 1),
        "daily_pp_gain": daily_pp,
        "daily_pp_source": daily_src,
        "optimal_order": optimal_order,
        "comparison_top_orders": top_orders,
        "recommended_pp_triggers": triggers,
        "ready_actions": ready_actions,
        "key_milestones": milestones,
    }


def _classify_deadline_status(days_until_latest, *, completed=False):
    if completed:
        return "completed"
    if days_until_latest < 0:
        return "overdue"
    if days_until_latest <= 30:
        return "due_soon"
    return "ok"


def _resolve_template_training_days(state, template_index):
    st = _dict(state)
    mil = _dict(st.get("military"))
    trn = _dict(mil.get("training")) if isinstance(mil.get("training"), dict) else _dict(st.get("training"))
    templates = [t for t in _list(trn.get("templates")) if isinstance(t, dict)]
    chosen = None
    if template_index is not None:
        for t in templates:
            if t.get("index") == template_index or t.get("id") == template_index:
                chosen = t
                break
        if chosen is None and isinstance(template_index, int) and 0 <= template_index < len(templates):
            chosen = templates[template_index]
    if chosen is None and templates:
        chosen = templates[0]
    if chosen is not None:
        td = _as_int(chosen.get("training_time_days"), None)
        if td is None:
            td = _as_int(chosen.get("training_time"), None)
        if td is None:
            td = _as_int(_dict(chosen.get("combat_stats")).get("training_time_days"), None)
        if td is not None and td > 0:
            return td, str(chosen.get("name") or f"template_{template_index or 0}")
    return 120, "fallback_120d"


def calculate_war_countdown_planner(state, *, params=None, game_root=None):
    """Backward-schedule all pre-war pipelines from a target war date."""
    st = _dict(state)
    p = _dict(params)
    defines_bundle = hoi4_defines.get_hoi4_defines(game_root)
    defines = defines_bundle["defines"]

    current_dt = _extract_current_date(st)
    target_war_dt = _parse_iso_date(p.get("target_war_date"))
    if target_war_dt is None:
        target_war_dt = _earliest_war_plan_date(st) or _add_months(current_dt, 24)
    days_until_war = (target_war_dt - current_dt).days

    planning_gain = max(0.001, float(defines.get("PLANNING_GAIN", 0.02)))
    planning_max = max(0.0, float(defines.get("PLANNING_MAX", 0.30)))
    planning_days = int(math.ceil(planning_max / planning_gain))
    redeploy_buffer = max(0, _as_int(p.get("redeployment_buffer_days"), 15) or 0)

    milestones = []

    # a) Industrial civ->mil switch deadline (latest switch preserving peak mils at war start).
    ind = economy_calculators.calculate_industrial_planner(
        st, params={"target_war_date": target_war_dt.isoformat()}, game_root=game_root
    )
    opt_peak = _dict(ind.get("optimal_switch_for_peak_mils"))
    opt_days = _dict(ind.get("optimal_switch_for_mil_days"))
    sw_dt = _parse_iso_date(opt_peak.get("switch_date")) or _parse_iso_date(opt_days.get("switch_date")) or current_dt
    ind_lead = max(0, (target_war_dt - sw_dt).days)
    ind_days_left = (sw_dt - current_dt).days
    mil_days_sw = opt_days.get("switch_date") or sw_dt.isoformat()
    milestones.append({
        "id": "industrial_civ_to_mil_switch",
        "name": "Civilian-to-Military Construction Switch",
        "category": "industry",
        "lead_days": ind_lead,
        "latest_start_date": sw_dt.isoformat(),
        "days_until_latest_start": ind_days_left,
        "status": _classify_deadline_status(ind_days_left),
        "detail": (
            f"Switch to military factories by {sw_dt.isoformat()} for peak {opt_peak.get('mil_at_war_start')} mils "
            f"(max-mil-days switch: {mil_days_sw})."
        ),
    })

    # b) Equipment deficit fill deadline.
    pa = economy_calculators.calculate_production_allocator(st)
    proj_rows = _list(pa.get("current_projection"))
    rec_rows = _list(pa.get("recommended_allocation"))
    unprod = _list(pa.get("unproduced_deficits"))
    has_deficit = any((_as_float(r.get("deficit"), 0.0) or 0.0) > 0.0 for r in proj_rows + unprod)
    fill_candidates = [
        _as_float(r.get("projected_days_to_fill"), None)
        for r in rec_rows
        if r.get("projected_days_to_fill") is not None
    ]
    if not fill_candidates:
        fill_candidates = [
            _as_float(r.get("current_days_to_fill"), None)
            for r in proj_rows
            if r.get("current_days_to_fill") is not None
        ]
    if not has_deficit:
        eq_lead = 0
        eq_latest = target_war_dt
        eq_days_left = days_until_war
        eq_status = "completed"
        eq_detail = "No active equipment stockpile deficits."
    elif fill_candidates:
        eq_lead = int(math.ceil(max(fill_candidates)))
        eq_latest = target_war_dt - timedelta(days=eq_lead)
        eq_days_left = (eq_latest - current_dt).days
        eq_status = _classify_deadline_status(eq_days_left)
        eq_detail = f"Longest projected deficit clears in ~{eq_lead} days."
    else:
        eq_lead = max(1, days_until_war + 30)
        eq_latest = target_war_dt - timedelta(days=eq_lead)
        eq_days_left = (eq_latest - current_dt).days
        eq_status = "overdue"
        eq_detail = "Active equipment deficits have non-positive daily balance; reassign/expand military lines."
    milestones.append({
        "id": "equipment_deficit_fill",
        "name": "Clear Equipment Deficits",
        "category": "production",
        "lead_days": eq_lead,
        "latest_start_date": eq_latest.isoformat(),
        "days_until_latest_start": eq_days_left,
        "status": eq_status,
        "detail": eq_detail,
    })

    # c) Focus critical path deadline.
    foc_params = {"target_date": target_war_dt.isoformat()}
    if p.get("target_focuses") is not None:
        foc_params["target_focuses"] = p["target_focuses"]
    if p.get("focus_nodes_override") is not None:
        foc_params["focus_nodes_override"] = p["focus_nodes_override"]
    foc_res = calculate_focus_scheduler(st, params=foc_params, game_root=game_root)
    foc_lead = int(foc_res.get("total_days_required") or 0)
    if foc_lead <= 0:
        foc_latest = target_war_dt
        foc_days_left = days_until_war
        foc_status = "completed"
        foc_detail = "Required national focuses are already completed."
    else:
        foc_latest = target_war_dt - timedelta(days=foc_lead)
        foc_days_left = (foc_latest - current_dt).days
        foc_status = _classify_deadline_status(foc_days_left)
        foc_detail = f"{len(foc_res.get('schedule') or [])} focuses totaling {foc_lead} days."
    milestones.append({
        "id": "focus_critical_path",
        "name": "National Focus Critical Path",
        "category": "focus",
        "lead_days": foc_lead,
        "latest_start_date": foc_latest.isoformat(),
        "days_until_latest_start": foc_days_left,
        "status": foc_status,
        "detail": foc_detail,
    })

    # d) New division training start deadline.
    target_new_divs = max(0, _as_int(p.get("target_new_divisions"), 0) or 0)
    if target_new_divs > 0:
        trn_days, tmpl_name = _resolve_template_training_days(st, p.get("training_template_index"))
        trn_lead = trn_days + planning_days + redeploy_buffer
        trn_latest = target_war_dt - timedelta(days=trn_lead)
        trn_days_left = (trn_latest - current_dt).days
        mil = _dict(st.get("military"))
        trn = _dict(mil.get("training")) if isinstance(mil.get("training"), dict) else _dict(st.get("training"))
        queued_cnt = len(_list(trn.get("queue")))
        already_queued = queued_cnt >= target_new_divs
        milestones.append({
            "id": "division_training_start",
            "name": f"Train {target_new_divs} New Divisions ({tmpl_name})",
            "category": "training",
            "lead_days": trn_lead,
            "latest_start_date": trn_latest.isoformat(),
            "days_until_latest_start": trn_days_left,
            "status": _classify_deadline_status(trn_days_left, completed=already_queued and trn_days_left >= 0),
            "detail": f"{trn_days}d training + {planning_days}d planning + {redeploy_buffer}d redeploy.",
        })

    # e) War justification start deadline.
    sp_cur = _dict(_dict(st.get("strategic_plan")).get("current_plan"))
    war_plan = [w for w in _list(sp_cur.get("war_plan")) if isinstance(w, dict)]
    dip = _dict(_dict(st.get("politics")).get("diplomacy"))
    wj_prog = _dict(_dict(dip.get("war_justification")).get("progress_observation"))
    active_just = [j for j in _list(wj_prog.get("active")) if isinstance(j, dict)]
    finished_goals = _list(wj_prog.get("finished_instances"))

    if p.get("needs_justification") is not None:
        needs_just = bool(p["needs_justification"])
    else:
        needs_just = bool(active_just) or any(w.get("casus_belli") == "justify" for w in war_plan)

    if needs_just:
        if finished_goals:
            milestones.append({
                "id": "war_justification",
                "name": "War Goal Justification",
                "category": "diplomacy",
                "lead_days": 0,
                "latest_start_date": target_war_dt.isoformat(),
                "days_until_latest_start": days_until_war,
                "status": "completed",
                "detail": "Wargoal already finished and ready for declaration.",
            })
        elif active_just:
            j0 = active_just[0]
            rem = _as_float(j0.get("estimated_remaining_days"), None)
            if rem is None:
                req_w = _as_float(j0.get("required_work_raw"), None)
                rate_w = _as_float(j0.get("daily_rate_raw"), None)
                if req_w and rate_w and rate_w > 0:
                    frac = max(0.0, min(1.0, (_as_float(j0.get("progress_raw"), 0.0) or 0.0) / _DEFAULT_SCALE))
                    rem = (req_w / rate_w) * (1.0 - frac)
            j_lead = int(math.ceil(rem)) if rem is not None else max(1, _as_int(p.get("justify_days"), 250) or 250)
            j_latest = target_war_dt - timedelta(days=j_lead)
            j_days_left = (j_latest - current_dt).days
            milestones.append({
                "id": "war_justification",
                "name": "Active War Justification Completion",
                "category": "diplomacy",
                "lead_days": j_lead,
                "latest_start_date": j_latest.isoformat(),
                "days_until_latest_start": j_days_left,
                "status": "overdue" if j_days_left < 0 else "completed",
                "detail": f"Active justification ~{j_lead} days remaining.",
            })
        else:
            j_lead = max(1, _as_int(p.get("justify_days"), 250) or 250)
            j_latest = target_war_dt - timedelta(days=j_lead)
            j_days_left = (j_latest - current_dt).days
            milestones.append({
                "id": "war_justification",
                "name": "Start War Justification",
                "category": "diplomacy",
                "lead_days": j_lead,
                "latest_start_date": j_latest.isoformat(),
                "days_until_latest_start": j_days_left,
                "status": _classify_deadline_status(j_days_left),
                "detail": f"Manual justification requires ~{j_lead} days before war.",
            })

    # f) Frontline deployment & planning bonus deadline.
    front_lead = planning_days + redeploy_buffer
    front_latest = target_war_dt - timedelta(days=front_lead)
    front_days_left = (front_latest - current_dt).days
    milestones.append({
        "id": "frontline_deployment_planning",
        "name": "Frontline Deployment & Planning Bonus",
        "category": "military",
        "lead_days": front_lead,
        "latest_start_date": front_latest.isoformat(),
        "days_until_latest_start": front_days_left,
        "status": _classify_deadline_status(front_days_left),
        "detail": f"{redeploy_buffer}d redeployment buffer + {planning_days}d planning bonus ({int(round(planning_max * 100))}% max).",
    })

    milestones.sort(key=lambda m: (m["latest_start_date"], -m["lead_days"], m["id"]))
    overdue_items = [m for m in milestones if m["status"] == "overdue"]
    due_soon_items = [m for m in milestones if m["status"] == "due_soon"]

    if overdue_items:
        overall_readiness = "overdue"
    elif due_soon_items:
        overall_readiness = "tight"
    else:
        overall_readiness = "on_track"

    key_milestones = [
        {
            "id": m["id"],
            "label": m["name"],
            "date": m["latest_start_date"],
            "category": m["category"],
        }
        for m in milestones
    ]

    return {
        "available": True,
        "calculator": "war_countdown_planner",
        "defines_source": defines_bundle["source"],
        "current_date": current_dt.isoformat(),
        "target_war_date": target_war_dt.isoformat(),
        "days_until_war": days_until_war,
        "overall_readiness": overall_readiness,
        "milestones": milestones,
        "overdue_items": overdue_items,
        "due_soon_items": due_soon_items,
        "key_milestones": key_milestones,
    }

"""Pure-text HOI4 National Focus Tree parser and Province/Frontline spatial analyzer.

Reads only static Paradox text/CSV/YAML files (never bitmaps/images or hidden enemy
units) and combines them with structured runtime observations from `episode.capture()`
to expose:
1. Complete country National Focus Trees (branches, prerequisites, XORs, rewards, status).
2. Province spatial context (state, terrain, VPs, sibling provinces, runtime edges) and
   per-army frontline chain / unguarded gap (`漏防`) detection.
"""

from collections import deque
from functools import lru_cache
from pathlib import Path
import re

import bot_strategy

_PARADOX_CONTROL_RE = re.compile(r"(?:\x11[!A-Za-z0-9]?|\x12(?:[A-Z][A-Z0-9]{2})?|§[!A-Za-z0-9])")
_PARADOX_WS_ESCAPE_RE = re.compile(r"\\[ntr]")
_MULTI_SPACE_RE = re.compile(r"\s+")
_COLOR_ESCAPE_RE = re.compile(r"(?:\x11[!A-Za-z0-9]?|\x12(?:[A-Z][A-Z0-9]{2})?|§[!A-Za-z0-9]|\\[ntr])")
_LOC_LINE_RE = re.compile(r'^\s*([A-Za-z0-9_.\-]+):\d*\s*"((?:[^"\\]|\\.)*)"')
_VAR_DEF_RE = re.compile(r"^\s*(@[A-Za-z0-9_]+)\s*=\s*([+-]?\d+(?:\.\d+)?)")
_TOKEN_RE = re.compile(r'"(?:[^"\\]|\\.)*"|[{}=<>]|[^\s{}=<>#"]+')


def strip_paradox_escapes(value):
    """Strip Paradox UI color/formatting control escapes and normalize whitespace."""
    if not isinstance(value, str):
        return value
    cleaned = _PARADOX_WS_ESCAPE_RE.sub(" ", _PARADOX_CONTROL_RE.sub("", value))
    return _MULTI_SPACE_RE.sub(" ", cleaned).strip()


def _clean_loc(text):
    if not isinstance(text, str):
        return ""
    return strip_paradox_escapes(text.replace('\\"', '"'))


def _strip_line_comments(text):
    out = []
    for line in text.splitlines():
        in_quote = False
        escaped = False
        cut = len(line)
        for idx, ch in enumerate(line):
            if escaped:
                escaped = False
                continue
            if ch == "\\":
                escaped = True
                continue
            if ch == '"':
                in_quote = not in_quote
            elif ch == "#" and not in_quote:
                cut = idx
                break
        if cut > 0:
            out.append(line[:cut])
    return "\n".join(out)


def _tokenize_clausewitz(text):
    cleaned = _strip_line_comments(text)
    constants = {}
    for line in cleaned.splitlines():
        m = _VAR_DEF_RE.match(line)
        if m:
            raw_v = m.group(2)
            constants[m.group(1)] = float(raw_v) if "." in raw_v else int(raw_v)
    tokens = _TOKEN_RE.findall(cleaned)
    return tokens, constants


def _parse_block(tokens, pos, constants):
    items = []
    n = len(tokens)
    while pos < n:
        tok = tokens[pos]
        if tok == "}":
            return items, pos + 1
        if pos + 1 < n and tokens[pos + 1] in ("=", "<", ">"):
            op = tokens[pos + 1]
            pos += 2
            if pos >= n:
                break
            if tokens[pos] == "{":
                sub, pos = _parse_block(tokens, pos + 1, constants)
                items.append((tok, op, sub))
            else:
                val = tokens[pos]
                pos += 1
                if val.startswith("@") and val in constants:
                    val = constants[val]
                elif val.startswith('"') and val.endswith('"') and len(val) >= 2:
                    val = val[1:-1]
                items.append((tok, op, val))
        elif tok == "{":
            sub, pos = _parse_block(tokens, pos + 1, constants)
            items.append((None, None, sub))
        else:
            items.append((None, None, constants.get(tok, tok)))
            pos += 1
    return items, pos


def _bare_scalars(block_items):
    vals = []
    for k, _op, v in block_items:
        if k is None and not isinstance(v, list):
            vals.append(str(v))
    return vals


def _to_number(val, default=0):
    if isinstance(val, (int, float)):
        return val
    try:
        s = str(val)
        return float(s) if "." in s else int(s)
    except (TypeError, ValueError):
        return default


@lru_cache(maxsize=4)
def _load_focus_localisation(game_root_str):
    titles = {}
    if not game_root_str:
        return titles
    loc_root = Path(game_root_str) / "localisation"
    # Load English first, then Simplified Chinese so Chinese overrides cleanly when present.
    for lang in ("english", "simp_chinese"):
        lang_dir = loc_root / lang
        if not lang_dir.is_dir():
            continue
        for yml in sorted(lang_dir.glob("*focus*.yml")):
            try:
                text = yml.read_text(encoding="utf-8-sig", errors="replace")
            except OSError:
                continue
            for line in text.splitlines():
                m = _LOC_LINE_RE.match(line)
                if not m:
                    continue
                key, val = m.group(1), m.group(2)
                if key.endswith("_desc") or key.endswith("_tt"):
                    continue
                cleaned = _clean_loc(val)
                if cleaned:
                    titles[key] = cleaned
    return titles


@lru_cache(maxsize=4)
def _index_focus_candidates(game_root_str):
    tag_weighted = {}
    default_file = None
    shared_files = []
    if not game_root_str:
        return {}, default_file, tuple(shared_files)
    nf_dir = Path(game_root_str) / "common" / "national_focus"
    if not nf_dir.is_dir():
        return {}, default_file, tuple(shared_files)
    tag_re = re.compile(r"\btag\s*=\s*([A-Z0-9]{2,4})\b")
    add_re = re.compile(r"\badd\s*=\s*(-?\d+(?:\.\d+)?)")
    default_re = re.compile(r"\bdefault\s*=\s*yes\b")
    shared_re = re.compile(r"^\s*shared_focus\s*=\s*\{", re.MULTILINE)
    for path in sorted(nf_dir.glob("*.txt")):
        try:
            head = path.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        stripped = _strip_line_comments(head[:24000])
        if default_re.search(stripped):
            default_file = str(path)
        for m in tag_re.finditer(stripped[:12000]):
            t = m.group(1)
            win = stripped[max(0, m.start() - 160):min(len(stripped), m.end() + 160)]
            adds = [float(a.group(1)) for a in add_re.finditer(win)]
            weight = max(adds) if adds else 10.0
            stem_bonus = 1 if path.stem.lower() in (t.lower(), "germany" if t == "GER" else "") else 0
            entries = tag_weighted.setdefault(t, [])
            if not any(p == str(path) for _, _, p in entries):
                entries.append((weight, stem_bonus, str(path)))
        if shared_re.search(head):
            shared_files.append(str(path))
    tag_to_files = {
        t: [p for _, _, p in sorted(rows, key=lambda x: (-x[0], -x[1], x[2]))]
        for t, rows in tag_weighted.items()
    }
    return tag_to_files, default_file, tuple(shared_files)


@lru_cache(maxsize=4)
def _index_focus_files(game_root_str):
    tag_to_files, default_file, shared_files = _index_focus_candidates(game_root_str)
    return {t: paths[0] for t, paths in tag_to_files.items() if paths}, default_file, shared_files


def _summarize_conditions(block_items, max_items=5):
    if not isinstance(block_items, list):
        return ""
    parts = []

    def _walk(items, prefix=""):
        for k, op, v in items:
            if len(parts) >= max_items:
                return
            if k in ("custom_trigger_tooltip", "hidden_trigger"):
                if isinstance(v, list):
                    _walk(v, prefix)
                continue
            if k == "tooltip":
                continue
            if k == "NOT" and isinstance(v, list):
                _walk(v, "NOT ")
                continue
            if k in ("OR", "AND") and isinstance(v, list):
                _walk(v, f"{prefix}{k}:")
                continue
            if isinstance(v, list):
                scalars = [f"{sk}{sop}{sv}" for sk, sop, sv in v if sk and not isinstance(sv, list)]
                if scalars:
                    parts.append(f"{prefix}{k}({','.join(scalars[:2])})")
            elif k is not None:
                parts.append(f"{prefix}{k}{op}{v}")

    _walk(block_items)
    return "; ".join(parts[:max_items])[:140]


def _extract_rewards(block_items):
    if not isinstance(block_items, list):
        return []
    tags = []
    civ = 0
    mil = 0
    dock = 0
    ref = 0
    infra = 0
    res_slots = 0

    def _walk(items):
        nonlocal civ, mil, dock, ref, infra, res_slots
        for k, _op, v in items:
            if k == "add_research_slot":
                res_slots += max(1, int(_to_number(v, 1)))
            elif k == "add_political_power" and not isinstance(v, list):
                tags.append(f"pp:{v}")
            elif k == "add_stability" and not isinstance(v, list):
                tags.append(f"stab:{v}")
            elif k == "add_war_support" and not isinstance(v, list):
                tags.append(f"ws:{v}")
            elif k in ("army_experience", "air_experience", "navy_experience") and not isinstance(v, list):
                tags.append(f"{k.split('_')[0]}_xp:{v}")
            elif k == "add_building_construction" and isinstance(v, list):
                btype = next(( str(sv) for sk, _, sv in v if sk == "type" ), "")
                lvl = int(_to_number(next(( sv for sk, _, sv in v if sk == "level" ), 1), 1))
                if btype == "industrial_complex":
                    civ += lvl
                elif btype == "arms_factory":
                    mil += lvl
                elif btype == "dockyard":
                    dock += lvl
                elif btype == "synthetic_refinery":
                    ref += lvl
                elif btype == "infrastructure":
                    infra += lvl
            elif k == "create_wargoal" and isinstance(v, list):
                tgt = next((str(sv) for sk, _, sv in v if sk == "target"), "?")
                tags.append(f"wargoal:{tgt}")
            elif k == "annex_country" and isinstance(v, list):
                tgt = next((str(sv) for sk, _, sv in v if sk == "target"), "?")
                tags.append(f"annex:{tgt}")
            elif k in ("puppet", "set_autonomy"):
                tags.append("puppet")
            elif k in ("add_state_core", "add_state_claim"):
                tags.append("core" if k == "add_state_core" else "claim")
            elif k == "add_tech_bonus" and isinstance(v, list):
                cat = next((str(sv) for sk, _, sv in v if sk in ("category", "name")), "tech")
                tags.append(f"tech_bonus:{cat}")
            elif k == "add_ideas":
                if isinstance(v, list):
                    for idea in _bare_scalars(v)[:2]:
                        tags.append(f"idea:{idea}")
                else:
                    tags.append(f"idea:{v}")
            elif k == "country_event":
                tags.append("event")
            elif isinstance(v, list):
                _walk(v)

    _walk(block_items)
    summary = []
    if res_slots:
        summary.append(f"+{res_slots}_research_slot")
    if civ:
        summary.append(f"+{civ}_civ_factory")
    if mil:
        summary.append(f"+{mil}_mil_factory")
    if dock:
        summary.append(f"+{dock}_dockyard")
    if ref:
        summary.append(f"+{ref}_refinery")
    if infra:
        summary.append(f"+{infra}_infra")
    seen = set(summary)
    for item in tags:
        if item not in seen:
            seen.add(item)
            summary.append(item)
        if len(summary) >= 6:
            break
    return summary


def _parse_focus_node(block_items, titles):
    fid = None
    x = 0
    y = 0
    rel_id = None
    cost = 10
    prereqs = []
    xor_peers = []
    filters = []
    avail_str = ""
    bypass_str = ""
    rewards = []

    for k, _op, v in block_items:
        if k == "id" and not isinstance(v, list):
            fid = str(v)
        elif k == "x" and not isinstance(v, list):
            x = int(_to_number(v, 0))
        elif k == "y" and not isinstance(v, list):
            y = int(_to_number(v, 0))
        elif k == "relative_position_id" and not isinstance(v, list):
            rel_id = str(v)
        elif k == "cost" and not isinstance(v, list):
            cost = _to_number(v, 10)
        elif k == "prerequisite" and isinstance(v, list):
            grp = [str(sv) for sk, _, sv in v if sk == "focus" and not isinstance(sv, list)]
            if grp:
                prereqs.append(grp)
        elif k == "mutually_exclusive" and isinstance(v, list):
            for sk, _, sv in v:
                if sk == "focus" and not isinstance(sv, list):
                    xor_peers.append(str(sv))
        elif k == "search_filters" and isinstance(v, list):
            for s in _bare_scalars(v):
                filters.append(s.replace("FOCUS_FILTER_", "").lower())
        elif k == "available" and isinstance(v, list) and not avail_str:
            avail_str = _summarize_conditions(v)
        elif k == "bypass" and isinstance(v, list) and not bypass_str:
            bypass_str = _summarize_conditions(v)
        elif k == "completion_reward" and isinstance(v, list) and not rewards:
            rewards = _extract_rewards(v)

    if not fid:
        return None
    return {
        "key": fid,
        "title": titles.get(fid, fid),
        "x": x,
        "y": y,
        "relative_position_id": rel_id,
        "cost": cost,
        "days": int(round(float(cost) * 7)),
        "prerequisites": prereqs,
        "mutually_exclusive": list(dict.fromkeys(xor_peers)),
        "filters": list(dict.fromkeys(filters)),
        "available_summary": avail_str,
        "bypass_summary": bypass_str,
        "rewards": rewards,
    }


@lru_cache(maxsize=16)
def load_country_focus_tree(tag, game_root_str, live_keys=()):
    """Parse and cache the complete National Focus Tree for `tag` (disambiguating DLC trees via live focus keys)."""
    clean_tag = str(tag or "").strip().upper()
    tag_to_files, default_file, shared_files = _index_focus_candidates(game_root_str)
    cand_paths = list(tag_to_files.get(clean_tag) or [])
    if not cand_paths and default_file:
        cand_paths = [default_file]
    cand_paths = [p for p in cand_paths if p and Path(p).is_file()]
    if not cand_paths:
        return None

    titles = _load_focus_localisation(game_root_str)
    live_set = {str(k) for k in (live_keys or ()) if k}

    def _parse_file_trees(file_path):
        text = Path(file_path).read_text(encoding="utf-8-sig", errors="replace")
        tokens, constants = _tokenize_clausewitz(text)
        top_items, _ = _parse_block(tokens, 0, constants)
        file_shared = {}
        blocks = []
        for k, _op, v in top_items:
            if k == "focus_tree" and isinstance(v, list):
                blocks.append(v)
            elif k == "shared_focus" and isinstance(v, list):
                parsed = _parse_focus_node(v, titles)
                if parsed:
                    file_shared[parsed["key"]] = parsed
        matching = [v for v in blocks if f"'{clean_tag}'" in str(v) or f'"{clean_tag}"' in str(v)]
        selected_blocks = matching or blocks[:1]
        parsed_cands = []
        for b in selected_blocks:
            nodes = dict(file_shared)
            b_tree_id = Path(file_path).stem
            b_shortcuts = []
            b_shared_roots = []
            for k, _op, v in b:
                if k == "id" and not isinstance(v, list):
                    b_tree_id = str(v)
                elif k == "shortcut" and isinstance(v, list):
                    sname = next((str(sv) for sk, _, sv in v if sk == "name"), None)
                    starget = next((str(sv) for sk, _, sv in v if sk == "target"), None)
                    if starget and not any(s["target"] == starget for s in b_shortcuts):
                        b_shortcuts.append({"name": titles.get(sname, sname or starget), "target": starget})
                elif k == "shared_focus" and not isinstance(v, list):
                    b_shared_roots.append(str(v))
                elif k in ("focus", "shared_focus") and isinstance(v, list):
                    parsed = _parse_focus_node(v, titles)
                    if parsed:
                        nodes[parsed["key"]] = parsed
            parsed_cands.append((b_tree_id, b_shortcuts, b_shared_roots, nodes, file_path))
        return parsed_cands

    best = None
    best_score = (-1, -1)
    for rank_idx, cp in enumerate(cand_paths):
        for cand in _parse_file_trees(cp):
            nodes = cand[3]
            overlap = len(live_set & set(nodes.keys())) if live_set else 0
            score = (overlap, -rank_idx)
            if best is None or score > best_score:
                best = cand
                best_score = score
        if live_set and best_score[0] >= len(live_set):
            break

    if best is None:
        return None
    tree_id, shortcuts, shared_roots, nodes_by_key, target_path = best

    if shared_roots:
        all_shared = {}
        for sf_path in shared_files:
            if sf_path == target_path:
                continue
            try:
                sf_toks, sf_consts = _tokenize_clausewitz(Path(sf_path).read_text(encoding="utf-8-sig", errors="replace"))
                sf_items, _ = _parse_block(sf_toks, 0, sf_consts)
            except OSError:
                continue
            for sk, _sop, sv in sf_items:
                if sk == "shared_focus" and isinstance(sv, list):
                    p = _parse_focus_node(sv, titles)
                    if p:
                        all_shared[p["key"]] = p
        queue = [r for r in shared_roots if r in all_shared or r in nodes_by_key]
        included = set(queue)
        for r in queue:
            if r in all_shared and r not in nodes_by_key:
                nodes_by_key[r] = all_shared[r]
        changed = True
        while changed:
            changed = False
            for skey, snode in all_shared.items():
                if skey in nodes_by_key:
                    continue
                refs = {snode.get("relative_position_id")} | {p for grp in snode["prerequisites"] for p in grp}
                if refs & included:
                    nodes_by_key[skey] = snode
                    included.add(skey)
                    changed = True

    # Resolve absolute (abs_x, abs_y) coordinates and children/root relationships.
    pos_cache = {}

    def _resolve_xy(key, seen=frozenset()):
        if key in pos_cache:
            return pos_cache[key]
        node = nodes_by_key.get(key)
        if not node or key in seen:
            return (0, 0)
        rel = node.get("relative_position_id")
        if rel and rel in nodes_by_key:
            rx, ry = _resolve_xy(rel, seen | {key})
            coords = (rx + node["x"], ry + node["y"])
        else:
            coords = (node["x"], node["y"])
        pos_cache[key] = coords
        return coords

    children_map = {k: [] for k in nodes_by_key}
    for key, node in nodes_by_key.items():
        ax, ay = _resolve_xy(key)
        node["abs_x"] = ax
        node["abs_y"] = ay
        for grp in node["prerequisites"]:
            for parent in grp:
                if parent in children_map and key not in children_map[parent]:
                    children_map[parent].append(key)

    root_cache = {}

    def _find_branch_root(key, seen=frozenset()):
        if key in root_cache:
            return root_cache[key]
        node = nodes_by_key.get(key)
        if not node or not node["prerequisites"] or key in seen:
            root_cache[key] = key
            return key
        first_parent = next((p for grp in node["prerequisites"] for p in grp if p in nodes_by_key), None)
        if not first_parent:
            root_cache[key] = key
            return key
        res = _find_branch_root(first_parent, seen | {key})
        root_cache[key] = res
        return res

    for key, node in nodes_by_key.items():
        node["children"] = children_map.get(key, [])
        node["branch_root"] = _find_branch_root(key)

    ordered_keys = sorted(nodes_by_key, key=lambda k: (nodes_by_key[k]["abs_y"], nodes_by_key[k]["abs_x"], k))
    return {
        "tree_id": tree_id,
        "country_tag": clean_tag,
        "source_file": Path(target_path).name,
        "shortcuts": shortcuts,
        "ordered_keys": ordered_keys,
        "nodes": nodes_by_key,
    }


def _resolve_game_root(game_root=None):
    if game_root:
        cand = Path(game_root)
        if cand.is_dir() and any((cand / d).is_dir() for d in ("common", "map", "history", "localisation")):
            return cand
    return bot_strategy.find_game_root(game_root)


def inspect_focus_tree(state, filter_id=None, *, game_root=None, page_size=120):
    """Cross-reference the country's complete focus tree with live `state['focus']`."""
    focus_state = state.get("focus") or {}
    snap = state.get("snapshot") or {}
    tag = (
        ((state.get("research") or {}).get("country") or {}).get("tag")
        or ((snap.get("state") or {}).get("player_country") or {}).get("tag")
        or "GER"
    )
    root = _resolve_game_root(game_root)
    cur = focus_state.get("current") if isinstance(focus_state.get("current"), dict) else None
    cur_key = cur.get("name") if cur else None
    cur_num = cur.get("focus") if cur else None
    cand_by_key = {}
    for c in (focus_state.get("candidates") or []):
        if isinstance(c, dict) and c.get("name"):
            cand_by_key[c["name"]] = c
    live_keys = tuple(sorted(({cur_key} if cur_key else set()) | set(cand_by_key.keys())))
    tree = load_country_focus_tree(tag, str(root) if root else "", live_keys=live_keys)
    loc_entries = ((state.get("localization") or {}).get("entries") or {}) if isinstance(state, dict) else {}

    if tree is None:
        # Graceful offline fallback when HOI4 installation files are absent in unit-test sandboxes.
        return {
            "available": focus_state.get("available", True),
            "tree_static_files_found": False,
            "current": cur,
            "candidates": list(cand_by_key.values()),
        }

    nodes = tree["nodes"]
    native_done = focus_state.get("completed_focuses") if isinstance(focus_state.get("completed_focuses"), list) else []
    recorded_done = set(((state.get("strategic_plan") or {}).get("completed_focuses")) or ()) | {
        str(k) for k in native_done if isinstance(k, str) and k
    }
    inferred_done = set(recorded_done)

    # Unambiguous upstream inference: if a focus is in_progress or selectable_now, any single-option
    # prerequisite group [P] where P is not itself an uncompleted candidate must already be completed/bypassed.
    seed_keys = ([cur_key] if cur_key in nodes else []) + [
        k for k, c in cand_by_key.items() if c.get("selectable_now") and k in nodes
    ]
    stack = list(seed_keys)
    visited_anc = set()
    while stack:
        k = stack.pop()
        if k in visited_anc or k not in nodes:
            continue
        visited_anc.add(k)
        for grp in nodes[k]["prerequisites"]:
            present = [p for p in grp if p in nodes]
            if len(present) == 1:
                p = present[0]
                if p != cur_key and p not in cand_by_key:
                    inferred_done.add(p)
                    stack.append(p)

    excluded = set()
    for active_k in (inferred_done | ({cur_key} if cur_key else set())):
        if active_k in nodes:
            for peer in nodes[active_k]["mutually_exclusive"]:
                if peer not in inferred_done and peer != cur_key:
                    excluded.add(peer)

    def _status_and_id(key):
        if key == cur_key:
            return "in_progress", cur_num
        if key in recorded_done:
            return "completed", None
        if key in cand_by_key:
            c = cand_by_key[key]
            return ("selectable_now" if c.get("selectable_now") else "candidate_locked"), c.get("focus")
        if key in inferred_done:
            return "completed_inferred", None
        if key in excluded:
            return "mutually_excluded", None
        return "locked", None

    def _compact_row(key):
        n = nodes[key]
        st, fid = _status_and_id(key)
        title = loc_entries.get(key) or n["title"]
        return [
            key,
            title,
            n["abs_x"],
            n["abs_y"],
            n["days"],
            n["prerequisites"],
            n["mutually_exclusive"],
            n["rewards"],
            st,
            fid,
        ]

    status_counts = {}
    branches_index = {}
    for k in tree["ordered_keys"]:
        st, _ = _status_and_id(k)
        status_counts[st] = status_counts.get(st, 0) + 1
        b_root = nodes[k]["branch_root"]
        b_entry = branches_index.setdefault(b_root, {
            "root_key": b_root,
            "title": loc_entries.get(b_root) or nodes.get(b_root, {}).get("title", b_root),
            "focus_count": 0,
            "selectable_now": [],
        })
        b_entry["focus_count"] += 1
        if st == "selectable_now":
            b_entry["selectable_now"].append(k)

    cols = ["key", "title", "x", "y", "days", "prereqs", "xor", "rewards", "status", "focus_id"]
    q = str(filter_id or "tree").strip()
    q_low = q.lower()

    if q_low in ("all", "full", "tree:all"):
        return {
            "tree_id": tree["tree_id"],
            "country": tree["country_tag"],
            "total_focuses": len(tree["ordered_keys"]),
            "status_counts": status_counts,
            "shortcuts": tree["shortcuts"],
            "branches": list(branches_index.values()),
            "node_cols": cols,
            "nodes": [_compact_row(k) for k in tree["ordered_keys"]],
        }

    if q_low in ("tree", "overview", "branches") or q_low.startswith("tree:"):
        page = 1
        if ":" in q_low:
            try:
                page = max(1, int(q_low.split(":", 1)[1]))
            except ValueError:
                page = 1
        total = len(tree["ordered_keys"])
        total_pages = max(1, (total + page_size - 1) // page_size)
        page = min(page, total_pages)
        start = (page - 1) * page_size
        chunk_keys = tree["ordered_keys"][start:start + page_size]
        return {
            "tree_id": tree["tree_id"],
            "country": tree["country_tag"],
            "total_focuses": total,
            "page": page,
            "total_pages": total_pages,
            "status_counts": status_counts,
            "current": cur,
            "shortcuts": tree["shortcuts"],
            "branches": list(branches_index.values()),
            "node_cols": cols,
            "nodes": [_compact_row(k) for k in chunk_keys],
            "navigation_hint": (
                "Pass filter_id='all' to load all focuses at once, "
                f"'tree:{min(page + 1, total_pages)}' for another page, "
                "'branch:<root_or_shortcut_target>' for one branch subtree, "
                "or '<focus_key_or_keyword>' for full prerequisites/available/rewards details."
            ),
        }

    if q_low.startswith("branch:"):
        target_q = q.split(":", 1)[1].strip().lower()
        seed = None
        for k in tree["ordered_keys"]:
            title_k = loc_entries.get(k) or nodes[k]["title"]
            if k.lower() == target_q or target_q in title_k.lower():
                seed = k
                break
        if seed is None:
            for sc in tree["shortcuts"]:
                if target_q in sc["name"].lower() or target_q in sc["target"].lower():
                    seed = sc["target"]
                    break
        if seed is None or seed not in nodes:
            return {"error": f"BRANCH_NOT_FOUND:{target_q}", "branches": list(branches_index.values())}
        subtree = []
        bfs = [seed]
        seen_sub = set()
        while bfs:
            cur_n = bfs.pop(0)
            if cur_n in seen_sub or cur_n not in nodes:
                continue
            seen_sub.add(cur_n)
            subtree.append(cur_n)
            bfs.extend(nodes[cur_n]["children"])
        subtree.sort(key=lambda k: (nodes[k]["abs_y"], nodes[k]["abs_x"], k))
        return {
            "tree_id": tree["tree_id"],
            "branch_seed": seed,
            "branch_title": loc_entries.get(seed) or nodes[seed]["title"],
            "count": len(subtree),
            "node_cols": cols,
            "nodes": [_compact_row(k) for k in subtree],
        }

    # Keyword / focus_key / numeric focus_id search with upstream ancestor chain.
    matched_keys = []
    for k in tree["ordered_keys"]:
        n = nodes[k]
        st, fid = _status_and_id(k)
        title_k = loc_entries.get(k) or n["title"]
        if (
            k.lower() == q_low
            or (fid is not None and str(fid) == q_low)
            or q_low in k.lower()
            or q_low in title_k.lower()
            or any(q_low in r.lower() for r in n["rewards"])
            or any(q_low in flt for flt in n["filters"])
        ):
            matched_keys.append(k)

    def _ancestor_chain(target_k):
        chain = []
        curr = target_k
        seen = set()
        while curr in nodes and curr not in seen and nodes[curr]["prerequisites"]:
            seen.add(curr)
            parent = next((p for grp in nodes[curr]["prerequisites"] for p in grp if p in nodes), None)
            if not parent:
                break
            chain.append(parent)
            curr = parent
        chain.reverse()
        return chain

    detailed = []
    for k in matched_keys[:24]:
        n = nodes[k]
        st, fid = _status_and_id(k)
        detailed.append({
            "key": k,
            "title": loc_entries.get(k) or n["title"],
            "focus_id": fid,
            "status": st,
            "days": n["days"],
            "coords": [n["abs_x"], n["abs_y"]],
            "prerequisites": n["prerequisites"],
            "ancestor_path": _ancestor_chain(k),
            "mutually_exclusive": n["mutually_exclusive"],
            "available_summary": n["available_summary"],
            "bypass_summary": n["bypass_summary"],
            "filters": n["filters"],
            "rewards": n["rewards"],
            "children": n["children"][:12],
        })
    return {
        "tree_id": tree["tree_id"],
        "query": q,
        "match_count": len(matched_keys),
        "matches": detailed,
    }


@lru_cache(maxsize=4)
def load_map_metadata(game_root_str):
    """Parse province terrain/coastal, strait adjacencies, and state ownership/VPs from pure text files."""
    provinces = {}
    straits = {}
    states = {}
    if not game_root_str:
        return {"provinces": provinces, "straits": straits, "states": states}

    root = Path(game_root_str)
    state_names = {}
    vp_names = {}
    for lang in ("english", "simp_chinese"):
        lang_dir = root / "localisation" / lang
        if not lang_dir.is_dir():
            continue
        for fname, target_dict in (
            (f"state_names_l_{lang}.yml", state_names),
            (f"victory_points_l_{lang}.yml", vp_names),
        ):
            fpath = lang_dir / fname
            if not fpath.is_file():
                continue
            try:
                txt = fpath.read_text(encoding="utf-8-sig", errors="replace")
            except OSError:
                continue
            for line in txt.splitlines():
                m = _LOC_LINE_RE.match(line)
                if m:
                    target_dict[m.group(1)] = _clean_loc(m.group(2))

    def_csv = root / "map" / "definition.csv"
    if def_csv.is_file():
        try:
            for line in def_csv.read_text(encoding="utf-8", errors="replace").splitlines():
                parts = line.split(";")
                if len(parts) < 7:
                    continue
                pid = int(parts[0])
                if pid <= 0:
                    continue
                provinces[pid] = {
                    "kind": parts[4],
                    "coastal": parts[5].lower() == "true",
                    "terrain": parts[6],
                }
        except (OSError, ValueError):
            pass

    adj_csv = root / "map" / "adjacencies.csv"
    if adj_csv.is_file():
        try:
            for line in adj_csv.read_text(encoding="utf-8", errors="replace").splitlines()[1:]:
                parts = line.split(";")
                if len(parts) < 9 or not parts[0].strip().isdigit() or not parts[1].strip().isdigit():
                    continue
                a, b = int(parts[0]), int(parts[1])
                rule = parts[8].strip() or parts[2].strip()
                straits.setdefault(a, []).append({"to": b, "type": rule})
                straits.setdefault(b, []).append({"to": a, "type": rule})
        except OSError:
            pass

    states_dir = root / "history" / "states"
    if states_dir.is_dir():
        id_re = re.compile(r"\bid\s*=\s*(\d+)")
        provs_re = re.compile(r"\bprovinces\s*=\s*\{([^}]*)\}", re.DOTALL)
        vp_re = re.compile(r"\bvictory_points\s*=\s*\{\s*(\d+)\s+(\d+)")
        for spath in sorted(states_dir.glob("*.txt")):
            try:
                stxt = _strip_line_comments(spath.read_text(encoding="utf-8-sig", errors="replace"))
            except OSError:
                continue
            m_id = id_re.search(stxt)
            m_provs = provs_re.search(stxt)
            if not m_id or not m_provs:
                continue
            sid = int(m_id.group(1))
            sname = state_names.get(f"STATE_{sid}", f"State {sid}")
            p_list = [int(tok) for tok in m_provs.group(1).split() if tok.isdigit()]
            vps = {int(m.group(1)): int(m.group(2)) for m in vp_re.finditer(stxt)}
            states[sid] = {
                "id": sid,
                "name": sname,
                "provinces": tuple(p_list),
                "vps": vps,
            }
            for pid in p_list:
                entry = provinces.setdefault(pid, {"kind": "land", "coastal": False, "terrain": "unknown"})
                entry["state_id"] = sid
                entry["state_name"] = sname
                vp_val = vps.get(pid, 0)
                if vp_val:
                    entry["vp"] = vp_val
                    city = vp_names.get(f"VICTORY_POINTS_{pid}")
                    if city:
                        entry["city"] = city

    return {"provinces": provinces, "straits": straits, "states": states}


def extract_unit_supply_pct(unit):
    """Return unit supply status on 0..200% scale from native `logistics.supply` (or None)."""
    if not isinstance(unit, dict):
        return None
    log = unit.get("logistics")
    if isinstance(log, dict) and log.get("available") is not False:
        sup = log.get("supply")
        if isinstance(sup, dict):
            if sup.get("has_supply_requirement") is False:
                return 100.0
            raw = sup.get("native_status_ratio_raw")
            scale = sup.get("scale") or 100000
            try:
                pct = float(raw) * 100.0 / max(1.0, float(scale))
                return round(max(0.0, min(200.0, pct)), 1)
            except (TypeError, ValueError):
                pass
    direct = unit.get("supply_pct")
    if isinstance(direct, (int, float)) and not isinstance(direct, bool):
        return round(max(0.0, min(200.0, float(direct))), 1)
    return None


def compute_watched_focuses(state, *, game_root=None):
    """Return lock/unlock telemetry for every focus in `strategic_plan.current_plan.focus_roadmap`."""
    if not isinstance(state, dict):
        return []
    cur_plan = ((state.get("strategic_plan") or {}).get("current_plan") or {})
    roadmap = cur_plan.get("focus_roadmap") or []
    if not isinstance(roadmap, list) or not roadmap:
        return []
    snap = state.get("snapshot") or {}
    tag = (
        ((state.get("research") or {}).get("country") or {}).get("tag")
        or ((snap.get("state") or {}).get("player_country") or {}).get("tag")
        or "GER"
    )
    root = _resolve_game_root(game_root)
    tree = load_country_focus_tree(tag, str(root) if root else "")
    if tree is None:
        return []
    full = inspect_focus_tree(state, filter_id="all", game_root=game_root)
    if not isinstance(full, dict) or not isinstance(full.get("nodes"), list):
        return []
    cols = full.get("node_cols") or []
    try:
        i_key, i_status, i_id = cols.index("key"), cols.index("status"), cols.index("focus_id")
    except ValueError:
        return []
    status_by_key = {}
    fid_by_key = {}
    for row in full["nodes"]:
        status_by_key[row[i_key]] = row[i_status]
        fid_by_key[row[i_key]] = row[i_id]

    nodes = tree["nodes"]
    by_key_low = {k.lower(): k for k in nodes}
    by_title = {str(n.get("title") or "").strip().casefold(): k for k, n in nodes.items() if n.get("title")}
    done_like = {k for k, st in status_by_key.items() if st in ("completed", "completed_inferred", "in_progress")}

    out = []
    seen = set()
    for raw_entry in roadmap:
        s = str(raw_entry or "").strip()
        if not s:
            continue
        k = s if s in nodes else (by_key_low.get(s.lower()) or by_title.get(s.casefold()))
        if not k or k in seen:
            continue
        seen.add(k)
        n = nodes[k]
        st = status_by_key.get(k, "locked")
        missing_prereqs = []
        for grp in n.get("prerequisites") or []:
            present = [p for p in grp if p in nodes]
            if present and not any(p in done_like for p in present):
                missing_prereqs.append(present)
        excluded_by = [
            peer for peer in (n.get("mutually_exclusive") or [])
            if peer in done_like
        ]
        item = {
            "key": k,
            "title": n.get("title", k),
            "status": st,
            "focus_id": fid_by_key.get(k),
            "days": n.get("days", 70),
        }
        if missing_prereqs:
            item["missing_prerequisites"] = missing_prereqs
        if excluded_by:
            item["mutually_excluded_by"] = excluded_by
        if n.get("available_summary"):
            item["available_summary"] = n["available_summary"][:6]
        if n.get("bypass_summary"):
            item["bypass_summary"] = n["bypass_summary"][:4]
        out.append(item)
    return out


def _is_impassable_lake_province(prov_row, terrains=None, static_info=None):
    """Return True when a province is an impassable lake/barrier tile by runtime terrain or static kind."""
    if isinstance(static_info, dict):
        if str(static_info.get("kind") or "").strip().lower() == "lake":
            return True
        st_terr = str(static_info.get("terrain") or "").strip().lower()
        if "lake" in st_terr or "湖" in st_terr or "impassable" in st_terr:
            return True
    if not isinstance(prov_row, dict):
        return False
    if str(prov_row.get("kind") or "").strip().lower() == "lake":
        return True
    t_idx = prov_row.get("t")
    if isinstance(t_idx, int) and not isinstance(t_idx, bool) and isinstance(terrains, (list, tuple)):
        if 0 <= t_idx < len(terrains):
            t_low = str(terrains[t_idx] or "").strip().lower()
            if "lake" in t_low or "湖" in t_low or "impassable" in t_low:
                return True
    return False


def _parse_runtime_map(state):
    m = (state or {}).get("map") if isinstance(state, dict) else None
    if not isinstance(m, dict) or m.get("available") is not True or not isinstance(m.get("provinces"), list):
        return None
    raw_countries = m.get("countries") or {}
    cid_to_tag = {}
    tag_to_cid = {}
    if isinstance(raw_countries, dict):
        for k, v in raw_countries.items():
            try:
                cid = int(k)
            except (TypeError, ValueError):
                continue
            tag = str(v or "").strip().upper()
            if cid > 0 and tag:
                cid_to_tag[cid] = tag
                tag_to_cid[tag] = cid
    elif isinstance(raw_countries, list):
        for item in raw_countries:
            if isinstance(item, dict) and item.get("id") and item.get("tag"):
                cid = int(item["id"])
                tag = str(item["tag"]).strip().upper()
                cid_to_tag[cid] = tag
                tag_to_cid[tag] = cid
    own_cid = int(m.get("own_country_id") or 0)
    own_tag = str(m.get("own_tag") or cid_to_tag.get(own_cid) or "").strip().upper()
    if own_cid > 0 and own_tag:
        cid_to_tag[own_cid] = own_tag
        tag_to_cid[own_tag] = own_cid
    terrains = [str(x) for x in (m.get("terrains") or [])] if isinstance(m.get("terrains"), list) else []
    all_prov_map = {}
    impassable_provs = set()
    for row in m["provinces"]:
        if isinstance(row, dict) and isinstance(row.get("id"), int) and row["id"] > 0:
            pid = row["id"]
            all_prov_map[pid] = row
            if _is_impassable_lake_province(row, terrains):
                impassable_provs.add(pid)
    prov_map = {}
    for pid, row in all_prov_map.items():
        if pid in impassable_provs:
            continue
        if impassable_provs and row.get("e"):
            cleaned_edges = [
                e for e in row["e"]
                if isinstance(e, (list, tuple)) and e and int(e[0]) not in impassable_provs
            ]
            row_copy = dict(row)
            row_copy["e"] = cleaned_edges
            prov_map[pid] = row_copy
        else:
            prov_map[pid] = row
    return {
        "own_cid": own_cid,
        "own_tag": own_tag,
        "cid_to_tag": cid_to_tag,
        "tag_to_cid": tag_to_cid,
        "terrains": terrains,
        "impassable_provinces": impassable_provs,
        "provinces": prov_map,
        "all_provinces": all_prov_map,
    }


def analyze_runtime_map_graph(state, *, game_root=None):
    """Compute homeland/enclave components and neighbor country land borders from `state['map']`."""
    parsed = _parse_runtime_map(state)
    if parsed is None:
        return {"available": False, "reason": "MAP_GRAPH_NOT_LOADED"}
    root = _resolve_game_root(game_root)
    meta = load_map_metadata(str(root) if root else "")
    prov_meta = meta["provinces"]
    own_cid = parsed["own_cid"]
    cid_to_tag = parsed["cid_to_tag"]
    terrains = parsed.get("terrains") or []
    raw_provs = parsed["provinces"]
    static_impassable = {
        pid for pid, r in raw_provs.items()
        if _is_impassable_lake_province(r, terrains, prov_meta.get(pid))
    }
    if static_impassable:
        provs = {}
        for pid, r in raw_provs.items():
            if pid in static_impassable:
                continue
            if r.get("e"):
                rc = dict(r)
                rc["e"] = [e for e in r["e"] if isinstance(e, (list, tuple)) and e and int(e[0]) not in static_impassable]
                provs[pid] = rc
            else:
                provs[pid] = r
    else:
        provs = raw_provs

    own_provs = [pid for pid, r in provs.items() if r.get("c") == own_cid]
    own_set = set(own_provs)

    # 1. Connected own-controlled land components (homeland vs enclaves like East Prussia).
    visited = set()
    components = []
    for start_p in sorted(own_provs):
        if start_p in visited:
            continue
        comp = []
        q = deque([start_p])
        visited.add(start_p)
        vp_sum = 0
        coastal = False
        state_names = []
        while q:
            u = q.popleft()
            comp.append(u)
            ru = provs[u]
            vp_sum += int(ru.get("vp") or 0)
            if ru.get("coast"):
                coastal = True
            sname = (prov_meta.get(u) or {}).get("state_name")
            if sname and sname not in state_names:
                state_names.append(sname)
            for edge in (ru.get("e") or []):
                if isinstance(edge, (list, tuple)) and len(edge) >= 2:
                    v = int(edge[0])
                    if v in own_set and v not in visited:
                        visited.add(v)
                        q.append(v)
        components.append({
            "province_count": len(comp),
            "vp_total": vp_sum,
            "coastal": coastal,
            "states": state_names[:10],
            "sample_provinces": comp[:24],
            "_all_provinces": comp,
        })
    components.sort(key=lambda c: (c["vp_total"], c["province_count"]), reverse=True)
    homeland = None
    enclaves = []
    for idx, comp in enumerate(components):
        pub = {k: v for k, v in comp.items() if k != "_all_provinces"}
        if idx == 0:
            homeland = pub
        else:
            enclaves.append(pub)

    # 2. Per-neighbor country land borders & second-line fallback tiles.
    border_accum = {}
    for u in sorted(own_provs):
        ru = provs[u]
        for edge in (ru.get("e") or []):
            if not isinstance(edge, (list, tuple)) or len(edge) < 2:
                continue
            v, kind = int(edge[0]), int(edge[1])
            rv = provs.get(v)
            if not rv:
                continue
            other_cid = int(rv.get("c") or 0)
            if other_cid <= 0 or other_cid == own_cid:
                continue
            b = border_accum.setdefault(other_cid, {
                "country_id": other_cid,
                "tag": cid_to_tag.get(other_cid, f"CID_{other_cid}"),
                "own_set": set(),
                "foreign_set": set(),
                "edge_count": 0,
                "river_edges": [],
                "strait_edges": [],
            })
            b["own_set"].add(u)
            b["foreign_set"].add(v)
            b["edge_count"] += 1
            if kind in (1, 2) and len(b["river_edges"]) < 24:
                b["river_edges"].append([u, v, kind])
            elif kind >= 3 and len(b["strait_edges"]) < 16:
                b["strait_edges"].append([u, v, kind])

    borders = []
    borders_by_tag = {}
    for cid, b in sorted(border_accum.items(), key=lambda kv: (-len(kv[1]["own_set"]), kv[1]["tag"])):
        own_b = sorted(b["own_set"])
        own_b_set = b["own_set"]
        second_line = set()
        border_states = []
        for u in own_b:
            sname = (prov_meta.get(u) or {}).get("state_name")
            if sname and sname not in border_states:
                border_states.append(sname)
            for edge in (provs[u].get("e") or []):
                if isinstance(edge, (list, tuple)) and len(edge) >= 2:
                    w = int(edge[0])
                    if w in own_set and w not in own_b_set:
                        second_line.add(w)
        entry = {
            "tag": b["tag"],
            "country_id": cid,
            "own_border_count": len(own_b),
            "foreign_border_count": len(b["foreign_set"]),
            "edge_count": b["edge_count"],
            "states": border_states[:8],
            "own_border_provinces": own_b,
            "foreign_border_provinces": sorted(b["foreign_set"]),
            "second_line_provinces": sorted(second_line)[:40],
            "river_edge_count": len(b["river_edges"]),
            **({"river_edges": b["river_edges"]} if b["river_edges"] else {}),
            **({"strait_edges": b["strait_edges"]} if b["strait_edges"] else {}),
        }
        borders.append(entry)
        borders_by_tag[b["tag"]] = entry

    return {
        "available": True,
        "own_tag": parsed["own_tag"],
        "own_country_id": own_cid,
        "land_province_count": len(provs),
        "own_province_count": len(own_provs),
        "homeland": homeland,
        "enclaves": enclaves,
        "borders": borders,
        "borders_by_tag": borders_by_tag,
    }


def shortest_land_path(state, src_prov, dst_prov, *, own_only=False):
    """BFS shortest land path across runtime `state['map']` provinces."""
    parsed = _parse_runtime_map(state)
    if parsed is None:
        return {"available": False, "reason": "MAP_GRAPH_NOT_LOADED"}
    provs = parsed["provinces"]
    own_cid = parsed["own_cid"]
    cid_to_tag = parsed["cid_to_tag"]
    if src_prov not in provs or dst_prov not in provs:
        return {"available": True, "reachable": False, "from": src_prov, "to": dst_prov, "reason": "NOT_LAND_PROVINCE"}
    if own_only and (provs[src_prov].get("c") != own_cid or provs[dst_prov].get("c") != own_cid):
        return {"available": True, "reachable": False, "from": src_prov, "to": dst_prov, "own_only": True, "reason": "ENDPOINT_NOT_OWN_CONTROLLED"}
    if src_prov == dst_prov:
        return {"available": True, "reachable": True, "from": src_prov, "to": dst_prov, "own_only": own_only, "hops": 0, "path": [src_prov]}

    prev = {src_prov: (None, 0)}
    q = deque([src_prov])
    found = False
    while q:
        u = q.popleft()
        for edge in (provs[u].get("e") or []):
            if not isinstance(edge, (list, tuple)) or len(edge) < 2:
                continue
            v, kind = int(edge[0]), int(edge[1])
            if v in prev or v not in provs:
                continue
            if own_only and provs[v].get("c") != own_cid:
                continue
            prev[v] = (u, kind)
            if v == dst_prov:
                found = True
                q.clear()
                break
            q.append(v)

    if not found:
        return {"available": True, "reachable": False, "from": src_prov, "to": dst_prov, "own_only": own_only}

    path = []
    river_crossings = []
    cur = dst_prov
    while cur is not None:
        path.append(cur)
        parent, kind = prev[cur]
        if parent is not None and kind in (1, 2):
            river_crossings.append([parent, cur, kind])
        cur = parent
    path.reverse()
    river_crossings.reverse()
    controllers = []
    for p in path:
        ct = cid_to_tag.get(int(provs[p].get("c") or 0), f"CID_{provs[p].get('c')}")
        if not controllers or controllers[-1] != ct:
            controllers.append(ct)
    return {
        "available": True,
        "reachable": True,
        "from": src_prov,
        "to": dst_prov,
        "own_only": own_only,
        "hops": len(path) - 1,
        "path": path[:80],
        "river_crossings": river_crossings[:20],
        "controller_sequence": controllers,
    }


def analyze_frontlines(state, *, game_root=None):
    """Analyze every army's frontline province chain, logistics capacity, and unguarded gaps (`漏防`)."""
    mil = state.get("military") if isinstance(state.get("military"), dict) else {}
    if not mil or mil.get("available") is False:
        return {
            "per_army": {},
            "gap_alert": None,
            "supply_overload_alert": None,
            "supply_refill_alert": None,
            "armies_detail": [],
        }

    root = _resolve_game_root(game_root)
    meta = load_map_metadata(str(root) if root else "")
    prov_meta = meta["provinces"]

    parsed_map = _parse_runtime_map(state)
    terrains = (parsed_map or {}).get("terrains") or []
    impassable_provs = set((parsed_map or {}).get("impassable_provinces") or ())
    if parsed_map:
        for pid, prow in (parsed_map.get("all_provinces") or {}).items():
            if _is_impassable_lake_province(prow, terrains, prov_meta.get(pid)):
                impassable_provs.add(pid)
    for pid, pmeta in prov_meta.items():
        if pid not in impassable_provs and _is_impassable_lake_province(None, terrains, pmeta):
            impassable_provs.add(pid)
    snap_cid = ((((state.get("snapshot") or {}).get("state") or {}).get("player_country") or {}).get("id"))
    res_cid = (((state.get("research") or {}).get("country") or {}).get("id"))
    player_cid = int((parsed_map or {}).get("own_cid") or snap_cid or res_cid or 0)
    loc_entries = ((state.get("localization") or {}).get("entries") or {}) if isinstance(state, dict) else {}

    def _loc_state_name(sid, fallback=""):
        if isinstance(sid, int) and sid > 0:
            loc = loc_entries.get(f"STATE_{sid}")
            if isinstance(loc, str) and loc.strip():
                return loc.strip()
        return _clean_loc(fallback) if fallback else ""

    war_enemy_cids = {
        int(t.get("country_id"))
        for t in (((state.get("politics") or {}).get("diplomacy") or {}).get("targets") or [])
        if isinstance(t, dict) and t.get("at_war") is True and t.get("country_id") is not None
    }
    enemy_provs = set()
    if parsed_map and player_cid > 0:
        for pid, prow in parsed_map["provinces"].items():
            if pid in impassable_provs:
                continue
            c_val = int(prow.get("c") or 0)
            if c_val > 0 and c_val != player_cid:
                enemy_provs.add(pid)

    units = [u for u in (mil.get("units") or []) if isinstance(u, dict)]
    unit_by_id = {u.get("id"): u for u in units if u.get("id")}
    holding_at = {}
    leaving_at = {}
    incoming_to = {}
    for u in units:
        uid = u.get("id")
        prov = u.get("province")
        dest = int(u.get("destination") or 0)
        if isinstance(prov, int) and prov > 0:
            if dest > 0:
                leaving_at.setdefault(prov, []).append(uid)
                incoming_to.setdefault(dest, []).append(uid)
            else:
                holding_at.setdefault(prov, []).append(uid)

    friendly_adj = {}
    enemy_adj = {}
    for e in (mil.get("movement_options") or []):
        if isinstance(e, dict) and e.get("from") and e.get("target"):
            if e["from"] in impassable_provs or e["target"] in impassable_provs:
                continue
            friendly_adj.setdefault(e["from"], set()).add(e["target"])
            friendly_adj.setdefault(e["target"], set()).add(e["from"])
    for e in (mil.get("ordinary_movement_options") or []):
        if not isinstance(e, dict) or not e.get("from") or not e.get("target"):
            continue
        src, dst = e["from"], e["target"]
        if src in impassable_provs or dst in impassable_provs:
            continue
        ctrl = e.get("controller")
        if e.get("legal_attack") or e.get("at_war_with_controller") or (player_cid > 0 and isinstance(ctrl, int) and ctrl > 0 and ctrl != player_cid):
            enemy_provs.add(dst)
        if e.get("legal_attack") or e.get("at_war_with_controller"):
            pub = e.get("public_context") if isinstance(e.get("public_context"), dict) else {}
            bucket = enemy_adj.setdefault(src, {})
            bucket[dst] = {
                "province": dst,
                "controller": ctrl,
                "at_war": bool(e.get("at_war_with_controller")),
                "state_name": _clean_loc(pub.get("state_name") or (prov_meta.get(dst) or {}).get("state_name") or ""),
                "vp": pub.get("victory_points", (prov_meta.get(dst) or {}).get("vp", 0)),
            }
        elif e.get("legal_move"):
            friendly_adj.setdefault(src, set()).add(dst)

    per_army = {}
    armies_detail = []
    gap_armies = []
    overload_armies = []
    refill_armies = []
    total_unmanned = set()
    total_critical = set()

    for a in ((mil.get("armies") or {}).get("targets") or []):
        if not isinstance(a, dict):
            continue
        a_idx = a.get("index")
        orders = (a.get("battle_plan_tree") or {}).get("orders") or []
        member_ids = [uid for uid in (a.get("members") or []) if isinstance(uid, str)]
        assigned_all = set()
        for o in orders:
            if isinstance(o, dict):
                assigned_all.update(x for x in (o.get("assigned_units") or []) if isinstance(x, str))

        state_counts = {}
        prov_counts = {}
        idle_cnt = 0
        moving_cnt = 0
        combat_cnt = 0
        unord_cnt = 0
        for uid in member_ids:
            u_obj = unit_by_id.get(uid) or {}
            p_id = u_obj.get("province")
            dest = int(u_obj.get("destination") or 0)
            in_cbt = int((u_obj.get("combat") or {}).get("memberships") or 0) > 0
            if in_cbt:
                combat_cnt += 1
            if dest > 0:
                moving_cnt += 1
            if not in_cbt and dest == 0:
                idle_cnt += 1
            if uid not in assigned_all:
                unord_cnt += 1
            if isinstance(p_id, int) and p_id > 0:
                prov_counts[p_id] = prov_counts.get(p_id, 0) + 1
                rt_row = (parsed_map or {}).get("provinces", {}).get(p_id) or {}
                sid = rt_row.get("s") or (prov_meta.get(p_id) or {}).get("state_id")
                sname = _loc_state_name(sid, (prov_meta.get(p_id) or {}).get("state_name") or "") or (f"State {sid}" if sid else f"Prov {p_id}")
                skey = (sid or 0, sname)
                state_counts[skey] = state_counts.get(skey, 0) + 1
        occupied_states = [
            {"state_id": sk[0], "name": sk[1], "divisions": cnt}
            for sk, cnt in sorted(state_counts.items(), key=lambda kv: (-kv[1], kv[0][0]))[:5]
        ]
        sample_provs = [
            {"province": pid, "divisions": cnt}
            for pid, cnt in sorted(prov_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:6]
        ]

        front_orders = [
            o for o in orders
            if isinstance(o, dict) and o.get("native_type") == 2 and not o.get("auxiliary") and not o.get("fallback") and (o.get("provinces") or [])
        ]
        fallback_orders = [
            o for o in orders
            if isinstance(o, dict) and o.get("native_type") == 2 and not o.get("auxiliary") and o.get("fallback") and (o.get("provinces") or [])
        ]
        area_defense_orders = [
            o for o in orders
            if isinstance(o, dict) and o.get("native_type") == 5
        ]
        fallback_provs = []
        for fo in fallback_orders:
            for p in (fo.get("provinces") or []):
                if isinstance(p, int) and p > 0 and p not in fallback_provs:
                    fallback_provs.append(p)
        area_states = []
        area_mask = None
        for ao in area_defense_orders:
            for sid in (ao.get("target_states") or []):
                if isinstance(sid, int) and sid > 0 and sid not in area_states:
                    area_states.append(sid)
            if ao.get("settings_mask") is not None and area_mask is None:
                area_mask = ao.get("settings_mask")
        extra_order_flags = {}
        if fallback_orders:
            extra_order_flags["has_fallback"] = True
            extra_order_flags["fallback_provinces"] = fallback_provs
        if area_defense_orders:
            extra_order_flags["has_area_defense"] = True
            extra_order_flags["area_defense_states"] = area_states
            if area_mask is not None:
                extra_order_flags["area_defense_mask"] = area_mask
        if not front_orders:
            if a_idx is not None and (member_ids or fallback_orders or area_defense_orders):
                per_army[a_idx] = {
                    "has_frontline": False,
                    "members": len(member_ids),
                    "idle": idle_cnt,
                    "moving": moving_cnt,
                    "in_combat": combat_cnt,
                    "occupied_states": occupied_states,
                    "sample_provinces": sample_provs,
                    **extra_order_flags,
                }
            continue

        seen_provs = []
        chain_adj = {}
        assigned_front_ids = []
        for fo in front_orders:
            for uid in (fo.get("assigned_units") or []):
                if isinstance(uid, str) and uid not in assigned_front_ids:
                    assigned_front_ids.append(uid)
            plist = [p for p in (fo.get("provinces") or []) if isinstance(p, int) and p > 0 and p not in impassable_provs]
            for i, p in enumerate(plist):
                if p not in seen_provs:
                    seen_provs.append(p)
                cset = chain_adj.setdefault(p, [])
                if i > 0 and plist[i - 1] not in cset:
                    cset.append(plist[i - 1])
                if i + 1 < len(plist) and plist[i + 1] not in cset:
                    cset.append(plist[i + 1])

        manned_cnt = 0
        enemy_tile_cnt = 0
        unmanned = []
        critical = []
        en_route = []
        vacating = []
        states_seen = []
        tiles = []

        for p in seen_provs:
            pm = prov_meta.get(p) or {}
            rt_p = (parsed_map or {}).get("provinces", {}).get(p) or {}
            sid = rt_p.get("s") or pm.get("state_id")
            sname = _loc_state_name(sid, pm.get("state_name") or "") or (f"State {sid}" if sid else None)
            if sname and sname not in states_seen:
                states_seen.append(sname)
            hold_u = holding_at.get(p, [])
            leave_u = leaving_at.get(p, [])
            inc_u = incoming_to.get(p, [])
            if hold_u:
                st = "manned"
                manned_cnt += 1
            elif p in enemy_provs:
                st = "enemy_controlled"
                enemy_tile_cnt += 1
            elif leave_u:
                st = "vacating_risk" if not inc_u else "rotating"
                if not inc_u:
                    vacating.append(p)
            elif inc_u:
                st = "en_route"
                unmanned.append(p)
                en_route.append(p)
                total_unmanned.add(p)
            else:
                st = "unguarded_gap"
                unmanned.append(p)
                critical.append(p)
                total_unmanned.add(p)
                total_critical.add(p)

            tiles.append({
                "province": p,
                "state_id": pm.get("state_id"),
                "state_name": sname,
                "city": pm.get("city"),
                "terrain": pm.get("terrain"),
                "vp": pm.get("vp", 0),
                "status": st,
                "holding": len(hold_u),
                "leaving": len(leave_u),
                "incoming": len(inc_u),
                "front_chain_neighbors": chain_adj.get(p, []),
                "friendly_neighbors": sorted(friendly_adj.get(p, set()))[:6],
                "enemy_neighbors": list((enemy_adj.get(p) or {}).values())[:4],
            })

        # Measurement-driven frontline supply & reserve capacity advisor (`实测驱动版`).
        member_ids = [uid for uid in (a.get("members") or []) if isinstance(uid, str)]
        front_unit_ids = list(assigned_front_ids) if assigned_front_ids else list(member_ids)
        front_set = set(front_unit_ids)
        rear_reserve_units = [uid for uid in member_ids if uid not in front_set]
        sup_rows = []
        for uid in front_unit_ids:
            u_obj = unit_by_id.get(uid)
            pct = extract_unit_supply_pct(u_obj)
            if pct is not None:
                org_raw = ((u_obj.get("combat_readiness") or {}).get("organization_ratio_raw") or 100000) if isinstance(u_obj, dict) else 100000
                sup_rows.append((uid, pct, int(org_raw)))

        front_div_count = len(front_unit_ids)
        if sup_rows:
            avg_sup = round(sum(r[1] for r in sup_rows) / len(sup_rows), 1)
            min_sup = round(min(r[1] for r in sup_rows), 1)
            low_divs = [r[0] for r in sup_rows if r[1] < 80.0]
        else:
            avg_sup = 100.0
            min_sup = 100.0
            low_divs = []

        if sup_rows and front_div_count > 1 and (avg_sup < 85.0 or len(low_divs) >= 2 or min_sup < 65.0):
            if avg_sup < 85.0:
                ratio = min(1.0, max(0.15, avg_sup / 95.0))
                sustained = max(1, min(front_div_count - 1, int(round(front_div_count * ratio))))
            else:
                sustained = max(1, front_div_count - max(1, len(low_divs) // 2))
            over_cap = front_div_count > sustained
        else:
            sustained = max(len(member_ids), front_div_count)
            over_cap = False

        excess_ids = []
        if over_cap:
            ranked_low = sorted(sup_rows, key=lambda r: (r[1], r[2], r[0]))
            excess_ids = [r[0] for r in ranked_low[: max(0, front_div_count - sustained)]]

        refill_ready = bool(sup_rows and avg_sup >= 92.0 and min_sup >= 85.0 and len(rear_reserve_units) > 0)
        logistics_status = {
            "front_divisions": front_div_count,
            "rear_reserve_divisions": len(rear_reserve_units),
            "avg_supply_pct": avg_sup,
            "min_supply_pct": min_sup,
            "low_supply_count": len(low_divs),
            "sustained_divisions": sustained,
            "over_supply_capacity": over_cap,
            "refill_ready": refill_ready,
            **({"low_supply_divisions": low_divs[:12]} if low_divs else {}),
            **({"excess_divisions_to_reserve": excess_ids[:12]} if excess_ids else {}),
            **({"rear_reserve_units": rear_reserve_units[:12]} if rear_reserve_units else {}),
        }
        if over_cap:
            overload_armies.append({
                "army": a_idx,
                "front_divisions": front_div_count,
                "sustained_divisions": sustained,
                "avg_supply_pct": avg_sup,
                "min_supply_pct": min_sup,
                "excess_divisions_to_reserve": excess_ids[:12],
            })
        if refill_ready:
            refill_armies.append({
                "army": a_idx,
                "avg_supply_pct": avg_sup,
                "rear_reserve_units": rear_reserve_units[:12],
            })

        compact_status = {
            "has_frontline": True,
            "front_provinces": len(seen_provs),
            "manned": manned_cnt,
            **({"enemy_controlled_provinces": enemy_tile_cnt} if enemy_tile_cnt else {}),
            "unmanned_provinces": unmanned,
            "states": states_seen[:5],
            "occupied_states": occupied_states,
            "sample_provinces": sample_provs,
            "idle": idle_cnt,
            "moving": moving_cnt,
            "in_combat": combat_cnt,
            **({"unassigned_to_order": unord_cnt} if unord_cnt else {}),
            "logistics": logistics_status,
            **extra_order_flags,
        }
        if critical:
            compact_status["critical_gaps"] = critical
        if en_route:
            compact_status["en_route_provinces"] = en_route
        if vacating:
            compact_status["vacating_provinces"] = vacating
        per_army[a_idx] = compact_status
        armies_detail.append({
            "army_index": a_idx,
            "army_id": a.get("id"),
            "members": len(member_ids),
            "summary": compact_status,
            "tile_cols": ["province", "state_name", "terrain", "vp", "status", "holding", "leaving", "incoming", "front_chain_neighbors", "enemy_neighbors"],
            "tiles": [
                [
                    t["province"], t["state_name"], t["terrain"], t["vp"], t["status"],
                    t["holding"], t["leaving"], t["incoming"], t["front_chain_neighbors"],
                    [e["province"] for e in t["enemy_neighbors"]],
                ]
                for t in tiles
            ],
        })
        if unmanned or vacating:
            gap_armies.append({
                "army": a_idx,
                "unmanned": unmanned,
                **({"critical_gaps": critical} if critical else {}),
                **({"en_route": en_route} if en_route else {}),
                **({"vacating": vacating} if vacating else {}),
            })

    gap_alert = None
    if gap_armies:
        gap_alert = {
            "unmanned_province_count": len(total_unmanned),
            "critical_gap_count": len(total_critical),
            "armies": gap_armies,
            "hint": (
                "Unguarded friendly frontline province(s) detected (`漏防`)! Inspect tile chain via "
                "hoi4_inspect_domain(domain='military', filter_id='frontlines'); wait for en_route divisions to arrive "
                "or assign/redeploy divisions to critical_gaps BEFORE declaring war or launching risky attacks."
            ),
        }
    supply_overload_alert = None
    if overload_armies:
        supply_overload_alert = {
            "armies": overload_armies,
            "hint": (
                "Frontline supply overload detected! Keep only `sustained_divisions` on the active frontline and pull "
                "`excess_divisions_to_reserve` back to rear supply hubs/cities as ready reserves (`准备随时填线的预备役`) "
                "via `military.redeploy` (or reassign them to a fallback/reserve army) until frontline supply recovers >= 92%."
            ),
        }
    supply_refill_alert = None
    if refill_armies:
        supply_refill_alert = {
            "armies": refill_armies,
            "hint": (
                "Frontline supply is healthy (>= 92%) while rear reserve divisions (`rear_reserve_units`) are unattached "
                "to the frontline! Attach them via `military.plan_assign(army_index, root_front_id, unit=...)` when ready."
            ),
        }
    unguarded_enemy_front = None
    wartime_front_sectors = None
    if parsed_map and player_cid > 0 and war_enemy_cids:
        rt_provs = parsed_map["provinces"]
        cid_to_tag = parsed_map.get("cid_to_tag") or {}
        prov_to_armies = {}
        for a in ((mil.get("armies") or {}).get("targets") or []):
            if not isinstance(a, dict) or a.get("index") is None:
                continue
            a_idx_val = a["index"]
            for o in ((a.get("battle_plan_tree") or {}).get("orders") or []):
                if isinstance(o, dict) and o.get("native_type") == 2 and not o.get("auxiliary") and not o.get("fallback"):
                    for pid in (o.get("provinces") or []):
                        if isinstance(pid, int):
                            prov_to_armies.setdefault(pid, set()).add(a_idx_val)
            for r in ((a.get("frontline_roots") or {}).get("orders") or []):
                if isinstance(r, dict):
                    for pid in (r.get("provinces") or []):
                        if isinstance(pid, int):
                            prov_to_armies.setdefault(pid, set()).add(a_idx_val)

        lure_state_ids = {
            int(s) for s in ((((state.get("strategic_plan") or {}).get("current_plan") or {}).get("lure_state_ids")) or ())
            if isinstance(s, int) and s > 0
        }
        by_state = {}
        total_open = 0
        border_enemies = {}
        border_edges = {}
        for pid, prow in rt_provs.items():
            if pid in impassable_provs or int(prow.get("c") or 0) != player_cid:
                continue
            adj_enemies = []
            land_nbrs = []
            for edge in (prow.get("e") or []):
                if not isinstance(edge, (list, tuple)) or not edge:
                    continue
                dst = int(edge[0])
                if dst in impassable_provs:
                    continue
                kind = int(edge[1]) if len(edge) > 1 else 0
                if kind not in (0, 1, 2):
                    continue
                dc = int((rt_provs.get(dst) or {}).get("c") or 0)
                if dc in war_enemy_cids:
                    adj_enemies.append(cid_to_tag.get(dc, f"CID_{dc}"))
                elif dc == player_cid:
                    land_nbrs.append(dst)
            if adj_enemies:
                border_enemies[pid] = set(adj_enemies)
                border_edges[pid] = land_nbrs
            if adj_enemies and not holding_at.get(pid) and not incoming_to.get(pid):
                sid = prow.get("s") or (prov_meta.get(pid) or {}).get("state_id") or 0
                if sid and sid in lure_state_ids:
                    continue
                total_open += 1
                sname = _loc_state_name(sid, (prov_meta.get(pid) or {}).get("state_name") or "") or f"State {sid}"
                bucket = by_state.setdefault((sid, sname), {"state_id": sid, "state_name": sname, "provinces": [], "enemies": set()})
                bucket["provinces"].append(pid)
                bucket["enemies"].update(adj_enemies)
        if border_enemies:
            visited = set()
            sectors = []
            for start_pid in sorted(border_enemies):
                if start_pid in visited:
                    continue
                comp = []
                stack = [start_pid]
                visited.add(start_pid)
                while stack:
                    cur = stack.pop()
                    comp.append(cur)
                    for nb in border_edges.get(cur, ()):
                        if nb in border_enemies and nb not in visited:
                            visited.add(nb)
                            stack.append(nb)
                comp.sort()
                sec_state_cnt = {}
                sec_enemies = set()
                sec_armies = set()
                sec_divs = 0
                sec_unguarded = 0
                for pid in comp:
                    prow = rt_provs.get(pid) or {}
                    sid = prow.get("s") or (prov_meta.get(pid) or {}).get("state_id") or 0
                    sname = _loc_state_name(sid, (prov_meta.get(pid) or {}).get("state_name") or "") or (f"State {sid}" if sid else f"Prov {pid}")
                    sec_state_cnt[sname] = sec_state_cnt.get(sname, 0) + 1
                    sec_enemies.update(border_enemies.get(pid, ()))
                    sec_armies.update(prov_to_armies.get(pid, ()))
                    held = len(holding_at.get(pid) or ()) + len(incoming_to.get(pid) or ())
                    sec_divs += held
                    if held == 0:
                        sec_unguarded += 1
                snames = [k for k, _ in sorted(sec_state_cnt.items(), key=lambda kv: (-kv[1], kv[0]))][:6]
                sugg = max(1, (len(comp) + 7) // 8)
                assigned = sorted(sec_armies)
                if not assigned and sec_divs == 0:
                    st_label = "UNCOVERED_DANGER"
                elif not assigned:
                    st_label = "UNASSIGNED_FRONTLINE"
                elif len(assigned) > sugg and len(comp) <= 6:
                    st_label = "OVERSTACKED"
                elif len(assigned) < sugg or sec_unguarded > 0:
                    st_label = "UNDERSTAFFED"
                else:
                    st_label = "COVERED"
                sectors.append({
                    "province_count": len(comp),
                    "provinces_sample": comp[:10],
                    "state_names": snames,
                    "enemies": sorted(sec_enemies),
                    "assigned_armies": assigned,
                    "suggested_armies": sugg,
                    "own_divisions": sec_divs,
                    "unguarded_provinces": sec_unguarded,
                    "status": st_label,
                })
            sectors.sort(key=lambda s: (0 if not s["assigned_armies"] else 1, -s["province_count"], s["provinces_sample"][0]))
            wartime_front_sectors = {
                "sector_count": len(sectors),
                "uncovered_sector_count": sum(1 for s in sectors if not s["assigned_armies"]),
                "total_border_provinces": sum(s["province_count"] for s in sectors),
                "sectors": sectors[:12],
            }
        if total_open > 0:
            rows = []
            for b in by_state.values():
                rows.append({
                    "state_id": b["state_id"],
                    "state_name": b["state_name"],
                    "count": len(b["provinces"]),
                    "provinces": sorted(b["provinces"])[:8],
                    "enemies": sorted(b["enemies"]),
                })
            rows.sort(key=lambda x: (-x["count"], x["state_id"]))
            unguarded_enemy_front = {"total_provinces": total_open, "states": rows[:10]}
    return {
        "per_army": per_army,
        "gap_alert": gap_alert,
        "supply_overload_alert": supply_overload_alert,
        "supply_refill_alert": supply_refill_alert,
        "unguarded_enemy_front": unguarded_enemy_front,
        "wartime_front_sectors": wartime_front_sectors,
        "armies_detail": armies_detail,
    }


def inspect_map_query(state, query, *, game_root=None):
    """Inspect spatial details of runtime map graph, borders, enclaves, paths, provinces, or states."""
    raw_full = str(query or "").strip()
    low_full = raw_full.lower()
    if low_full in ("map_graph", "graph"):
        g = analyze_runtime_map_graph(state, game_root=game_root)
        if not g.get("available"):
            return g
        return {
            "available": True,
            "own_tag": g["own_tag"],
            "land_province_count": g["land_province_count"],
            "own_province_count": g["own_province_count"],
            "homeland": g["homeland"],
            "enclaves": g["enclaves"],
            "borders": [
                {
                    "tag": b["tag"],
                    "country_id": b["country_id"],
                    "own_border_count": b["own_border_count"],
                    "foreign_border_count": b["foreign_border_count"],
                    "edge_count": b["edge_count"],
                    "river_edge_count": b["river_edge_count"],
                    "states": b["states"],
                    "sample_own_border_provinces": b["own_border_provinces"][:12],
                    "sample_second_line_provinces": b["second_line_provinces"][:12],
                }
                for b in g["borders"]
            ],
            "query_hints": [
                "filter_id='borders:<TAG>' for full border + second-line provinces with <TAG>",
                "filter_id='enclaves' for disconnected own territory (e.g., East Prussia)",
                "filter_id='path:<from_prov>:<to_prov>' (or 'path_own:<from>:<to>') for shortest land route",
                "filter_id='province:<id>' for full runtime neighbors & river crossings of one province",
            ],
        }
    if low_full == "enclaves":
        g = analyze_runtime_map_graph(state, game_root=game_root)
        if not g.get("available"):
            return g
        return {"available": True, "own_tag": g["own_tag"], "homeland": g["homeland"], "enclaves": g["enclaves"]}
    if low_full == "borders" or low_full.startswith("borders:"):
        g = analyze_runtime_map_graph(state, game_root=game_root)
        if not g.get("available"):
            return g
        if ":" in raw_full:
            t_tag = raw_full.split(":", 1)[1].strip().upper()
            b = g["borders_by_tag"].get(t_tag)
            if not b:
                return {"available": True, "tag": t_tag, "shares_land_border": False, "known_border_tags": [x["tag"] for x in g["borders"]]}
            return {"available": True, "shares_land_border": True, **b}
        return {"available": True, "own_tag": g["own_tag"], "borders": g["borders"]}
    if low_full.startswith("path:") or low_full.startswith("path_own:"):
        own_only = low_full.startswith("path_own:")
        parts = raw_full.split(":")
        if len(parts) == 3 and parts[1].strip().isdigit() and parts[2].strip().isdigit():
            return shortest_land_path(state, int(parts[1].strip()), int(parts[2].strip()), own_only=own_only)
        return {"error": "INVALID_PATH_QUERY_EXPECTED_path:<from_id>:<to_id>"}

    root = _resolve_game_root(game_root)
    meta = load_map_metadata(str(root) if root else "")
    provs = meta["provinces"]
    states = meta["states"]
    straits = meta["straits"]
    mil = state.get("military") if isinstance(state.get("military"), dict) else {}
    units = [u for u in (mil.get("units") or []) if isinstance(u, dict)]
    parsed_map = _parse_runtime_map(state)

    raw_q = raw_full
    query_prefix = None
    for prefix in ("province:", "prov:", "state:", "map:"):
        if raw_q.lower().startswith(prefix):
            query_prefix = prefix.rstrip(":")
            raw_q = raw_q.split(":", 1)[1].strip()
            break

    if raw_q.isdigit():
        num = int(raw_q)
        all_rt_provs = (parsed_map or {}).get("all_provinces") or (parsed_map or {}).get("provinces") or {}
        if query_prefix == "state":
            p_info = None
            rt_row = None
            s_info = states.get(num)
        else:
            p_info = provs.get(num)
            rt_row = all_rt_provs.get(num)
            sid_hint = (rt_row or {}).get("s") or (p_info or {}).get("state_id")
            if query_prefix in ("province", "prov"):
                s_info = states.get(sid_hint) if sid_hint else None
            else:
                s_info = states.get(num) or (states.get(sid_hint) if sid_hint else None)
        out = {}
        if p_info or rt_row:
            base = dict(p_info or {"kind": "land"})
            sid = (rt_row or {}).get("s") or base.get("state_id")
            if sid and "state_id" not in base:
                base["state_id"] = sid
            st_obj = states.get(sid) or {}
            rt_Block = {}
            if rt_row and parsed_map:
                cid_to_tag = parsed_map["cid_to_tag"]
                rt_provs = all_rt_provs
                terrains = parsed_map.get("terrains") or []
                rt_neighbors = []
                for edge in (rt_row.get("e") or []):
                    if isinstance(edge, (list, tuple)) and len(edge) >= 2:
                        dst, kind = int(edge[0]), int(edge[1])
                        dst_row = rt_provs.get(dst)
                        if _is_impassable_lake_province(dst_row, terrains, provs.get(dst)):
                            continue
                        dst_c = int((dst_row or {}).get("c") or 0)
                        rt_neighbors.append({
                            "to": dst,
                            "edge_kind": kind,
                            "edge_type": "land" if kind == 0 else ("river" if kind in (1, 2) else "strait"),
                            "controller_tag": cid_to_tag.get(dst_c, f"CID_{dst_c}"),
                        })
                rt_Block = {
                    "owner_tag": cid_to_tag.get(int(rt_row.get("o") or 0)),
                    "controller_tag": cid_to_tag.get(int(rt_row.get("c") or 0)),
                    "runtime_coastal": bool(rt_row.get("coast")),
                    "runtime_vp": rt_row.get("vp", 0),
                    "runtime_neighbors": rt_neighbors,
                    **({"impassable": True} if _is_impassable_lake_province(rt_row, terrains, p_info) else {}),
                }
            out["province"] = {
                "id": num,
                **base,
                **rt_Block,
                "same_state_provinces": list(st_obj.get("provinces") or ())[:30],
                "straits": straits.get(num, []),
                "own_units_here": [u.get("id") for u in units if u.get("province") == num],
                "own_units_incoming": [u.get("id") for u in units if u.get("destination") == num],
                "observed_edges": [
                    {"to": e.get("target"), "attack": e.get("legal_attack"), "move": e.get("legal_move"), "controller": e.get("controller")}
                    for e in (mil.get("ordinary_movement_options") or [])
                    if isinstance(e, dict) and e.get("from") == num
                ][:16],
            }
        if s_info:
            out["state"] = {
                "id": s_info["id"],
                "name": s_info["name"],
                "provinces": list(s_info["provinces"]),
                "vps": s_info["vps"],
                "own_units_in_state": [
                    {"id": u.get("id"), "province": u.get("province"), "destination": u.get("destination")}
                    for u in units if u.get("province") in set(s_info["provinces"])
                ][:24],
            }
        if out:
            return out

    q_low = raw_q.lower()
    matched_states = [
        {
            "id": s["id"],
            "name": s["name"],
            "provinces": list(s["provinces"])[:25],
            "vps": s["vps"],
        }
        for s in states.values()
        if q_low in s["name"].lower()
    ][:12]
    matched_cities = [
        {"province": pid, **p}
        for pid, p in provs.items()
        if p.get("city") and q_low in p["city"].lower()
    ][:12]
    return {"query": raw_q, "states": matched_states, "cities": matched_cities}

"""Filtered Opening World Intelligence (`world_intel.py`).

Parses static scenario/history files (`history/countries`, `history/states`,
`history/units`, `common/national_focus`) once at campaign/save attach to build
an opening world baseline:
- Countries stronger than (or equal to) the player country are injected into
  opening context in full detail, highlighting Major (`主要的`) and Secondary
  (`次要的`) powers, with an explicit disclaimer that all figures reflect ONLY
  initial scenario / save-start static history (NOT live fog-of-war recon).
- Countries weaker than the player are collapsed into a single one-line summary
  in opening context and remain inspectable on demand via
  `hoi4_inspect_domain(domain="world", filter_id="<TAG>|majors|all")`.
"""

from functools import lru_cache
import json
from pathlib import Path
import re

import bot_strategy
import map_and_tree_intel

OPENING_INTEL_DISCLAIMER = (
    "【重要说明】以下世界各国实力对比均源自开局/当前存档初始时刻的静态历史设定（工厂、初始陆军师、科研槽等），"
    "绝非实时侦察情报；战争迷雾下各国开局后的扩军、建厂、结盟与动员变动不包含在内。"
)

HISTORICAL_MAJORS = frozenset({"GER", "ENG", "FRA", "ITA", "SOV", "USA", "JAP"})

_OWNER_RE = re.compile(r"\bowner\s*=\s*([A-Z0-9]{2,4})\b")
_MANPOWER_RE = re.compile(r"\bmanpower\s*=\s*(\d+)")
_CIV_RE = re.compile(r"\bindustrial_complex\s*=\s*(\d+)")
_MIL_RE = re.compile(r"\barms_factory\s*=\s*(\d+)")
_DOCK_RE = re.compile(r"\bdockyard\s*=\s*(\d+)")
_DLC_NAME_RE = re.compile(r'^\s*name\s*=\s*"([^"]+)"', re.MULTILINE | re.IGNORECASE)
_CLAUSEWITZ_TOKEN_RE = re.compile(r'"([^"]*)"|(\{)|(\})|(<=|>=|!=|==|=|<|>)|([^\s{}=<>!"]+)')
_RES_SLOTS_RE = re.compile(r"\bset_research_slots\s*=\s*(\d+)")
_RULING_PARTY_RE = re.compile(r"\bruling_party\s*=\s*([A-Za-z_]+)")
_GUARANTEE_RE = re.compile(r"\bgive_guarantee\s*=\s*([A-Z0-9]{2,4})\b")
_FACTION_LEADER_RE = re.compile(r"\bcreate_faction\b")
_ADD_FACTION_RE = re.compile(r"\badd_to_faction\s*=\s*([A-Z0-9]{2,4})\b")
_DIV_RE = re.compile(r"\bdivision\s*=\s*\{")
_SHIP_RE = re.compile(r"\bship\s*=\s*\{")
_DATE_BLOCK_RE = re.compile(r"^\s*193[789]\.\d+\.\d+\s*=\s*\{", re.MULTILINE)
_MODERN_OOB_SUFFIXES = ("_nsb", "_mtg", "_bba", "_lar", "_sea", "_ww", "_toa", "_mun", "_tsr")


def _trim_before_later_bookmarks(text):
    cleaned = map_and_tree_intel._strip_line_comments(text)
    m = _DATE_BLOCK_RE.search(cleaned)
    return cleaned[:m.start()] if m else cleaned


@lru_cache(maxsize=2)
def _load_installed_dlcs(game_root_str):
    """Return lowercased installed DLC display names from `dlc/` and `integrated_dlc/`, or None if unknown."""
    if not game_root_str:
        return None
    root = Path(game_root_str)
    dlcs = set()
    for sub in ("dlc", "integrated_dlc"):
        sdir = root / sub
        if not sdir.is_dir():
            continue
        for dlc_file in sdir.rglob("*.dlc"):
            try:
                txt = dlc_file.read_text(encoding="utf-8-sig", errors="replace")
            except OSError:
                continue
            m = _DLC_NAME_RE.search(txt)
            if m:
                dlcs.add(m.group(1).strip().casefold())
    return frozenset(dlcs) if dlcs else None


def _tokenize_clausewitz(text):
    tokens = []
    for m in _CLAUSEWITZ_TOKEN_RE.finditer(text):
        if m.group(1) is not None:
            tokens.append(("STR", m.group(1)))
        elif m.group(2) is not None:
            tokens.append(("LBRACE", "{"))
        elif m.group(3) is not None:
            tokens.append(("RBRACE", "}"))
        elif m.group(4) is not None:
            tokens.append(("OP", m.group(4)))
        else:
            tokens.append(("WORD", m.group(5)))
    return tokens


def _parse_clausewitz_block(tokens, idx=0, stop_on_rbrace=False):
    items = []
    n = len(tokens)
    while idx < n:
        kind, val = tokens[idx]
        if kind == "RBRACE":
            if stop_on_rbrace:
                return items, idx + 1
            idx += 1
            continue
        if kind == "LBRACE":
            sub, idx = _parse_clausewitz_block(tokens, idx + 1, True)
            items.append(("{", None, sub))
            continue
        if idx + 1 < n and tokens[idx + 1][0] == "OP":
            op = tokens[idx + 1][1]
            if idx + 2 < n:
                vkind, vval = tokens[idx + 2]
                if vkind == "LBRACE":
                    sub, idx = _parse_clausewitz_block(tokens, idx + 3, True)
                    items.append((val.lower(), op, sub))
                    continue
                if vkind in ("STR", "WORD"):
                    items.append((val.lower(), op, vval))
                    idx += 3
                    continue
            idx += 2
            continue
        items.append((val.lower(), None, None))
        idx += 1
    return items, idx


def _eval_limit_block(items, installed_dlcs, start_date=(1936, 1, 1)):
    """Evaluate Clausewitz `limit` block in 3-valued logic (True / False / None=unknown)."""
    result = True
    for k, op, v in items:
        if k == "has_dlc" and isinstance(v, str):
            val = None if installed_dlcs is None else (v.strip().casefold() in installed_dlcs)
        elif k == "not" and isinstance(v, list):
            # In Clausewitz script, `NOT = { A B }` means NOR (true iff none of its children are true).
            has_none = False
            any_true = False
            for ck, cop, cv in v:
                cr = _eval_limit_block([(ck, cop, cv)], installed_dlcs, start_date)
                if cr is True:
                    any_true = True
                    break
                if cr is None:
                    has_none = True
            val = False if any_true else (None if has_none else True)
        elif k == "or" and isinstance(v, list):
            has_none = False
            any_true = False
            for ck, cop, cv in v:
                cr = _eval_limit_block([(ck, cop, cv)], installed_dlcs, start_date)
                if cr is True:
                    any_true = True
                    break
                if cr is None:
                    has_none = True
            val = True if any_true else (None if has_none else False)
        elif k == "and" and isinstance(v, list):
            val = _eval_limit_block(v, installed_dlcs, start_date)
        elif k == "has_start_date" and isinstance(v, str):
            parts = tuple(int(x) for x in re.findall(r"\d+", v)[:3])
            if len(parts) == 3:
                if op == "<":
                    val = start_date < parts
                elif op == ">":
                    val = start_date > parts
                elif op == "<=":
                    val = start_date <= parts
                elif op == ">=":
                    val = start_date >= parts
                elif op in ("=", "=="):
                    val = start_date == parts
                else:
                    val = None
            else:
                val = None
        else:
            val = None
        if val is False:
            return False
        if val is None:
            result = None
    return result


def _limit_specificity(items):
    if not items:
        return 0, False
    pos = 0
    neg = False
    for k, _, v in items:
        if k == "has_dlc":
            pos += 1
        elif k == "not":
            neg = True
        elif k in ("and", "or") and isinstance(v, list):
            p2, n2 = _limit_specificity(v)
            pos += p2
            neg = neg or n2
    return pos, neg


def _unpack_if_branches(if_items):
    branches = []

    def _walk(items):
        lim = []
        body = []
        tails = []
        for sk, sop, sv in items:
            if sk == "limit" and isinstance(sv, list):
                lim = sv
            elif sk in ("else_if", "else") and isinstance(sv, list):
                tails.append((sk, sv))
            else:
                body.append((sk, sop, sv))
        branches.append((lim, body, False))
        for tk, tv in tails:
            if tk == "else_if":
                _walk(tv)
            else:
                ebody = []
                sub_tails = []
                for ek, eop, ev in tv:
                    if ek in ("else_if", "else") and isinstance(ev, list):
                        sub_tails.append((ek, ev))
                    else:
                        ebody.append((ek, eop, ev))
                branches.append((None, ebody, True))
                for stk, stv in sub_tails:
                    if stk == "else_if":
                        _walk(stv)
                    else:
                        branches.append((None, stv, True))

    _walk(if_items)
    return branches


def _collect_oob_candidates(items, installed_dlcs, pos_dlcs=0, is_neg=False, out=None):
    if out is None:
        out = []
    prev_if_taken = None
    for k, _, v in items:
        if k in ("oob", "set_oob") and isinstance(v, str):
            name = v.strip()
            if name and name.lower() != "null":
                out.append(("land", name, pos_dlcs, is_neg, len(out)))
            prev_if_taken = None
        elif k == "set_naval_oob" and isinstance(v, str):
            name = v.strip()
            if name and name.lower() != "null":
                out.append(("naval", name, pos_dlcs, is_neg, len(out)))
            prev_if_taken = None
        elif k == "if" and isinstance(v, list):
            branches = _unpack_if_branches(v)
            taken_true = False
            for lim, body, is_else in branches:
                cond = True if lim is None else _eval_limit_block(lim, installed_dlcs)
                if cond is False:
                    continue
                p2, n2 = (0, True) if is_else else _limit_specificity(lim)
                _collect_oob_candidates(body, installed_dlcs, pos_dlcs + p2, is_neg or n2, out)
                if cond is True:
                    taken_true = True
                    break
            prev_if_taken = True if taken_true else (False if all(
                (False if lim is None else _eval_limit_block(lim, installed_dlcs)) is False
                for lim, _, _ in branches
            ) else None)
        elif k in ("else_if", "else") and isinstance(v, list):
            # Fallback for sibling else_if/else outside an `if` block.
            if prev_if_taken is True:
                continue
            if k == "else":
                _collect_oob_candidates(v, installed_dlcs, pos_dlcs, True, out)
                prev_if_taken = True
            else:
                branches = _unpack_if_branches(v)
                for lim, body, is_else in branches:
                    cond = True if lim is None else _eval_limit_block(lim, installed_dlcs)
                    if cond is False:
                        continue
                    p2, n2 = (0, True) if is_else else _limit_specificity(lim)
                    _collect_oob_candidates(body, installed_dlcs, pos_dlcs + p2, is_neg or n2, out)
                    if cond is True:
                        prev_if_taken = True
                        break
        elif re.fullmatch(r"1936\.\d+\.\d+", k) and isinstance(v, list):
            _collect_oob_candidates(v, installed_dlcs, pos_dlcs, is_neg, out)
            prev_if_taken = None
        else:
            prev_if_taken = None
    return out


def _pick_winning_oob(candidates, parse_oob_fn, kind, dlcs_known):
    """Select at most ONE winning OOB candidate without double-counting mutually exclusive branches."""
    if not candidates:
        return None
    scored = []
    for name, pos_dlcs, is_neg, order in candidates:
        exists, divs, ships = parse_oob_fn(name)
        count = divs if kind == "land" else ships
        low = name.lower()
        is_modern = int(any(suf in low for suf in _MODERN_OOB_SUFFIXES) and "_legacy" not in low)
        if dlcs_known:
            # When DLCs are known, mutually exclusive false branches are already pruned;
            # later valid assignment overrides earlier defaults just like HOI4 engine semantics.
            rank = (int(exists), order)
        else:
            rank = (
                int(exists),
                int(count > 0),
                int(not is_neg),
                pos_dlcs,
                is_modern,
                order,
            )
        scored.append((rank, name, exists, divs, ships))
    scored.sort(key=lambda item: item[0], reverse=True)
    _, best_name, best_exists, best_divs, best_ships = scored[0]
    if not best_exists:
        return None
    return best_name, best_divs, best_ships


def _compute_power_score(mil, civ, dock, divs, research_slots):
    return round(
        (mil or 0) * 2.5
        + (civ or 0) * 1.5
        + (dock or 0) * 1.0
        + (divs or 0) * 0.8
        + (research_slots or 0) * 4.0,
        1,
    )


def _clean_text(value):
    if not isinstance(value, str):
        return ""
    return map_and_tree_intel._clean_loc(value)


def _clean_faction_dict(faction, loc_entries):
    if isinstance(faction, dict):
        out = dict(faction)
        fkey = out.get("key")
        fname = (
            _clean_text(out.get("name"))
            or (_clean_text(loc_entries.get(fkey)) if isinstance(fkey, str) else "")
            or _clean_text(fkey)
        )
        if fname:
            out["name"] = fname
        return out
    return _clean_text(faction) or faction


def _clean_faction_name(faction, loc_entries):
    if isinstance(faction, dict):
        fkey = faction.get("key")
        return (
            _clean_text(faction.get("name"))
            or (_clean_text(loc_entries.get(fkey)) if isinstance(fkey, str) else "")
            or _clean_text(fkey)
            or None
        )
    if isinstance(faction, str):
        return _clean_text(loc_entries.get(faction)) or _clean_text(faction) or None
    return None


@lru_cache(maxsize=2)
def _load_country_names(game_root_str):
    names = {}
    if not game_root_str:
        return names
    loc_root = Path(game_root_str) / "localisation"
    for lang in ("english", "simp_chinese"):
        cfile = loc_root / lang / f"countries_l_{lang}.yml"
        if not cfile.is_file():
            continue
        try:
            txt = cfile.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        for line in txt.splitlines():
            m = map_and_tree_intel._LOC_LINE_RE.match(line)
            if not m:
                continue
            k, v = m.group(1), m.group(2)
            if re.fullmatch(r"[A-Z0-9]{2,4}", k):
                cleaned = map_and_tree_intel._clean_loc(v)
                if cleaned:
                    names[k] = cleaned
    return names


@lru_cache(maxsize=2)
def load_world_opening_catalog(game_root_str):
    """Parse initial static country power metrics from a HOI4 installation directory."""
    if not game_root_str:
        return {}
    root = Path(game_root_str)
    countries_dir = root / "history" / "countries"
    states_dir = root / "history" / "states"
    units_dir = root / "history" / "units"
    if not countries_dir.is_dir() or not states_dir.is_dir():
        return {}

    names = _load_country_names(game_root_str)
    tag_to_focus, _, _ = map_and_tree_intel._index_focus_files(game_root_str)
    installed_dlcs = _load_installed_dlcs(game_root_str)
    dlcs_known = installed_dlcs is not None

    # 1. Aggregate initial state ownership & factories (1936 baseline before 1939 blocks).
    by_tag = {}
    for spath in sorted(states_dir.glob("*.txt")):
        try:
            raw = spath.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        txt = _trim_before_later_bookmarks(raw)
        m_own = _OWNER_RE.search(txt)
        if not m_own:
            continue
        tag = m_own.group(1)
        rec = by_tag.setdefault(tag, {
            "tag": tag,
            "name": names.get(tag, tag),
            "states": 0,
            "population_k": 0,
            "civ_factories": 0,
            "mil_factories": 0,
            "dockyards": 0,
            "total_factories": 0,
            "starting_divisions": None,
            "starting_ships": None,
            "research_slots": 2,
            "ideology": "neutrality",
            "unique_focus_tree": tag in tag_to_focus,
            "initial_guarantees": [],
            "faction_leader_1936": False,
        })
        rec["states"] += 1
        m_mp = _MANPOWER_RE.search(txt)
        if m_mp:
            rec["population_k"] += round(int(m_mp.group(1)) / 1000)
        rec["civ_factories"] += sum(int(m.group(1)) for m in _CIV_RE.finditer(txt))
        rec["mil_factories"] += sum(int(m.group(1)) for m in _MIL_RE.finditer(txt))
        rec["dockyards"] += sum(int(m.group(1)) for m in _DOCK_RE.finditer(txt))

    @lru_cache(maxsize=256)
    def _parse_oob_counts(oob_name):
        if not oob_name or not units_dir.is_dir():
            return False, 0, 0
        upath = units_dir / f"{oob_name}.txt"
        if not upath.is_file():
            return False, 0, 0
        try:
            utxt = map_and_tree_intel._strip_line_comments(upath.read_text(encoding="utf-8-sig", errors="replace"))
        except OSError:
            return False, 0, 0
        return True, len(_DIV_RE.findall(utxt)), len(_SHIP_RE.findall(utxt))

    # 2. Parse country history files for 1936 OOB, research slots, ideology, guarantees, factions.
    for cpath in sorted(countries_dir.glob("*.txt")):
        m_tag = re.match(r"^([A-Z0-9]{2,4})\b", cpath.stem)
        if not m_tag:
            continue
        tag = m_tag.group(1)
        if tag not in by_tag:
            # Tag has no owned states at 1936 start (releasable tag only) — skip.
            continue
        try:
            raw = cpath.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        txt = _trim_before_later_bookmarks(raw)
        rec = by_tag[tag]
        if tag not in names and "-" in cpath.stem:
            rec["name"] = cpath.stem.split("-", 1)[1].strip()
        m_rs = _RES_SLOTS_RE.search(txt)
        if m_rs:
            rec["research_slots"] = int(m_rs.group(1))
        m_party = _RULING_PARTY_RE.search(txt)
        if m_party:
            rec["ideology"] = m_party.group(1)

        ast, _ = _parse_clausewitz_block(_tokenize_clausewitz(txt))
        oob_cands = _collect_oob_candidates(ast, installed_dlcs)
        land_cands = [(name, p, neg, order) for kind, name, p, neg, order in oob_cands if kind == "land"]
        naval_cands = [(name, p, neg, order) for kind, name, p, neg, order in oob_cands if kind == "naval"]

        land_win = _pick_winning_oob(land_cands, _parse_oob_counts, "land", dlcs_known)
        if land_win is not None:
            _, divs, land_ships = land_win
            rec["starting_divisions"] = divs
            rec["starting_ships"] = land_ships

        naval_win = _pick_winning_oob(naval_cands, _parse_oob_counts, "naval", dlcs_known)
        if naval_win is not None:
            _, _, nships = naval_win
            rec["starting_ships"] = (rec["starting_ships"] or 0) + nships

        guar = []
        for g in _GUARANTEE_RE.findall(txt):
            if g not in guar:
                guar.append(g)
        rec["initial_guarantees"] = guar[:16]
        rec["faction_leader_1936"] = bool(_FACTION_LEADER_RE.search(txt))
        rec["initial_faction_members"] = list(dict.fromkeys(_ADD_FACTION_RE.findall(txt)))[:12]

    # 3. Finalize totals, power score, and tier (`major` / `secondary` / `minor`).
    for tag, rec in by_tag.items():
        tot_f = rec["civ_factories"] + rec["mil_factories"] + rec["dockyards"]
        rec["total_factories"] = tot_f
        rec["power_score"] = _compute_power_score(
            rec["mil_factories"],
            rec["civ_factories"],
            rec["dockyards"],
            rec["starting_divisions"],
            rec["research_slots"],
        )
        if tag in HISTORICAL_MAJORS or tot_f >= 35:
            rec["tier"] = "major"
        elif tot_f >= 12 or (rec["starting_divisions"] or 0) >= 12 or rec["unique_focus_tree"]:
            rec["tier"] = "secondary"
        else:
            rec["tier"] = "minor"

    return by_tag


def _extract_world_live_map(state):
    wl = (state or {}).get("world_live") if isinstance(state, dict) else None
    if not isinstance(wl, dict) or wl.get("available") is not True:
        return {}
    return {
        str(c.get("tag")).upper(): c
        for c in (wl.get("countries") or [])
        if isinstance(c, dict) and c.get("tag")
    }


def _summarize_idea_modifiers(ideas, loc_entries):
    out = []
    for it in (ideas or []):
        if not isinstance(it, dict):
            continue
        k = it.get("key")
        if not k:
            continue
        name = _clean_text(loc_entries.get(k)) or _clean_text(it.get("name")) or _clean_text(k) or str(k)
        mods = []
        vals = ((it.get("effects") or {}).get("values") or [])
        for v in vals:
            if not isinstance(v, dict):
                continue
            mk = v.get("key") or v.get("localization_key")
            mval = v.get("value_decimal")
            if mk and mval is not None:
                mod_key = f"MODIFIER_{str(mk).upper()}"
                loc_key = v.get("localization_key") or ""
                m_loc = (
                    _clean_text(loc_entries.get(mod_key))
                    or _clean_text(loc_entries.get(loc_key))
                    or _clean_text(v.get("label"))
                    or _clean_text(mk)
                    or str(mk)
                )
                val_str = _clean_text(mval) if isinstance(mval, str) else str(mval)
                mod_text = _clean_text(f"{m_loc}: {val_str}")
                if mod_text:
                    mods.append(mod_text)
        group = _clean_text(it.get("group")) if isinstance(it.get("group"), str) else it.get("group")
        out.append({
            "key": k,
            "name": name,
            "group": group,
            **({"modifiers": mods[:8]} if mods else {}),
        })
    return out


def build_opening_world_intel(state, *, game_root=None):
    """Build filtered world intelligence from runtime world.observe + opening static history baseline."""
    root = map_and_tree_intel._resolve_game_root(game_root) or bot_strategy.find_game_root(game_root)
    catalog = load_world_opening_catalog(str(root) if root else "")
    live_map = _extract_world_live_map(state)
    loc_entries = ((state or {}).get("localization") or {}).get("entries") or {}
    snap = (state or {}).get("snapshot") or {}
    player_tag = (
        (((state or {}).get("research") or {}).get("country") or {}).get("tag")
        or ((snap.get("state") or {}).get("player_country") or {}).get("tag")
        or "GER"
    ).upper()
    d = (snap.get("state") or {}).get("date") or {}
    start_iso = (
        f"{int(d['year']):04d}-{int(d['month']):02d}-{int(d['day']):02d}"
        if d.get("year") and d.get("month") and d.get("day")
        else "1936-01-01"
    )

    if (not catalog or player_tag not in catalog) and not live_map:
        return {
            "available": False,
            "player_tag": player_tag,
            "snapshot_scope": "opening_or_save_start_static_baseline",
            "dlc_detection_source": "disk_dlc_catalog",
            "disclaimer": OPENING_INTEL_DISCLAIMER,
        }

    merged = {}
    all_tags = set(catalog.keys()) | set(live_map.keys())
    for t in all_tags:
        base = dict(catalog.get(t) or {})
        live = live_map.get(t) or {}
        if not base:
            base = {
                "tag": t,
                "name": _clean_text(loc_entries.get(t)) or _clean_text(live.get("name")) or t,
                "tier": "major" if t in HISTORICAL_MAJORS else "minor",
                "power_score": 0.0,
                "total_factories": None,
                "civ_factories": None,
                "mil_factories": None,
                "dockyards": None,
                "starting_divisions": None,
                "starting_ships": None,
                "research_slots": None,
            }
        else:
            live_name = _clean_text(loc_entries.get(t)) or _clean_text(live.get("name"))
            if live_name:
                base["name"] = live_name
            elif base.get("name"):
                base["name"] = _clean_text(base["name"]) or t
        if live:
            base["ideology"] = (
                _clean_text(live.get("ideology_name"))
                or _clean_text(loc_entries.get(live.get("ideology_group") or ""))
                or _clean_text(live.get("ideology_group"))
                or (_clean_text(base.get("ideology")) if isinstance(base.get("ideology"), str) else base.get("ideology"))
            )
            ruling_party = _clean_text(live.get("ruling_party_name"))
            if ruling_party:
                base["ruling_party"] = ruling_party
            if live.get("faction"):
                base["faction"] = _clean_faction_dict(live["faction"], loc_entries)
            if live.get("overlord_tag"):
                base["overlord_tag"] = _clean_text(live["overlord_tag"]) or live["overlord_tag"]
            base["at_war"] = bool(live.get("at_war"))
            if live.get("war_enemy_tags"):
                base["war_enemy_tags"] = [_clean_text(wt) or wt for wt in live["war_enemy_tags"]]
            base["ideas_and_modifiers"] = _summarize_idea_modifiers(live.get("ideas"), loc_entries)
            techs = live.get("researched_technologies") or []
            base["researched_tech_count"] = len(techs)
        merged[t] = base

    if player_tag not in merged:
        merged[player_tag] = {
            "tag": player_tag,
            "name": _clean_text(loc_entries.get(player_tag)) or player_tag,
            "tier": "secondary",
            "power_score": 0.0,
        }

    player = dict(merged[player_tag])
    live_mil = (state or {}).get("military") if isinstance(state, dict) else None
    live_units = live_mil.get("units") if isinstance(live_mil, dict) else None
    if isinstance(live_units, list):
        live_div_count = len(live_units)
        static_divs = player.get("starting_divisions")
        player["live_divisions"] = live_div_count
        player["live_as_of_date"] = start_iso
        if static_divs is None:
            player["divisions_source"] = "live_military_units"
            player["divisions_baseline_note"] = (
                f"开局静态OOB缺失（starting_divisions保持为未知），当前实时（截至 {start_iso}）military.units 为 {live_div_count} 师"
            )
        elif static_divs != live_div_count:
            player["divisions_source"] = "static_oob_baseline_with_live"
            player["divisions_baseline_note"] = (
                f"starting_divisions={static_divs} 为开局静态OOB基线；当前实时（截至 {start_iso}）military.units 为 {live_div_count} 师（二者分属不同时间点，不互相覆盖）"
            )
        else:
            player["divisions_source"] = "static_oob_verified_with_live"
            player["divisions_baseline_note"] = (
                f"starting_divisions={static_divs} 为开局静态OOB基线，与当前实时（截至 {start_iso}）military.units 的 {live_div_count} 师一致"
            )
    p_score = float(player.get("power_score") or 0.0)

    others = [dict(v) for k, v in merged.items() if k != player_tag]
    others.sort(key=lambda r: (-(r.get("power_score") or 0.0), r["tag"]))

    stronger = [r for r in others if (r.get("power_score") or 0.0) >= p_score] if p_score > 0 else [r for r in others if r.get("tier") in ("major", "secondary")]
    weaker = [r for r in others if r not in stronger]

    stronger_major_sec = [r for r in stronger if r.get("tier") in ("major", "secondary")]
    stronger_minors = [r for r in stronger if r.get("tier") == "minor"]

    weaker_majors = [r["tag"] for r in weaker if r.get("tier") == "major"]
    weaker_secondaries = [r["tag"] for r in weaker if r.get("tier") == "secondary"]
    sample_weaker = (weaker_majors + weaker_secondaries + [r["tag"] for r in weaker if r.get("tier") == "minor"])[:8]
    weaker_text = (
        f"{'、'.join(sample_weaker)}等共{len(weaker)}个国家总体实力弱于或未超本国（{player_tag}）"
        + (f"［含主要国家：{','.join(weaker_majors)}］" if weaker_majors else "")
        + (f"［含次要国家：{','.join(weaker_secondaries[:10])}］" if weaker_secondaries else "")
        + "；默认不展开进入上下文，可按需通过 hoi4_inspect_domain(domain='world', filter_id='<TAG>|majors|secondaries|all') 查阅。"
        if weaker
        else "无弱于本国的国家。"
    )

    def _compact_entry(r, *, include_spirits=False):
        out = {
            "tag": r["tag"],
            "name": _clean_text(r.get("name")) or r["tag"],
            "tier": r.get("tier"),
            "power_score": r.get("power_score"),
            "total_factories": r.get("total_factories"),
            "civ": r.get("civ_factories"),
            "mil": r.get("mil_factories"),
            "dock": r.get("dockyards"),
            "starting_divisions": r.get("starting_divisions"),
            "starting_ships": r.get("starting_ships"),
            "research_slots": r.get("research_slots"),
            "ideology": _clean_text(r.get("ideology")) if isinstance(r.get("ideology"), str) else r.get("ideology"),
        }
        if r.get("faction"):
            fac_name = _clean_faction_name(r["faction"], loc_entries)
            if fac_name:
                out["faction"] = fac_name
        if r.get("overlord_tag"):
            out["overlord_tag"] = r["overlord_tag"]
        if r.get("at_war"):
            out["at_war"] = True
            out["war_enemy_tags"] = r.get("war_enemy_tags") or []
        if r.get("researched_tech_count") is not None:
            out["researched_tech_count"] = r["researched_tech_count"]
        if include_spirits and r.get("ideas_and_modifiers"):
            out["ideas_and_modifiers"] = r["ideas_and_modifiers"]
        elif r.get("ideas_and_modifiers"):
            out["spirits_count"] = len(r["ideas_and_modifiers"])
        if r.get("initial_guarantees"):
            out["initial_guarantees"] = r["initial_guarantees"]
        if r.get("faction_leader_1936"):
            out["faction_leader_1936"] = True
        for extra_k in (
            "divisions_source",
            "live_divisions",
            "live_as_of_date",
            "divisions_baseline_note",
        ):
            if extra_k in r:
                out[extra_k] = r[extra_k]
        return out

    scope_str = (
        "runtime_politics_spirits_modifiers_tech_plus_opening_history_baseline"
        if live_map
        else "opening_or_save_start_static_baseline"
    )
    disclaimer_str = (
        OPENING_INTEL_DISCLAIMER
        + "（注：民族精神/修正/法案/阵营/交战与已研究科技来自游戏实时运行时读取，不含战争迷雾下的敌军部队部署与库存。）"
        if live_map
        else OPENING_INTEL_DISCLAIMER
    )
    return {
        "available": True,
        "runtime_world_available": bool(live_map),
        "snapshot_scope": scope_str,
        "baseline_date": start_iso,
        "dlc_detection_source": "disk_dlc_catalog",
        "dlc_detection_note": "DLC分支依据游戏安装目录磁盘上的 dlc/ 与 integrated_dlc/ 清单判定，而非运行时DLC勾选列表。",
        "disclaimer": disclaimer_str,
        "player": _compact_entry(player, include_spirits=True),
        "stronger_countries_count": len(stronger),
        "stronger_countries": [_compact_entry(r) for r in stronger_major_sec + stronger_minors],
        "weaker_countries_count": len(weaker),
        "weaker_countries_summary": weaker_text,
        "weaker_major_tags": weaker_majors,
        "weaker_secondary_tags": weaker_secondaries[:16],
    }


def inspect_world_domain(state, filter_id=None, *, game_root=None):
    """Read-only drill-down for `hoi4_inspect_domain(domain='world', filter_id=...)`."""
    summary = build_opening_world_intel(state, game_root=game_root)
    if not summary.get("available"):
        return summary
    root = map_and_tree_intel._resolve_game_root(game_root) or bot_strategy.find_game_root(game_root)
    catalog = load_world_opening_catalog(str(root) if root else "")
    live_map = _extract_world_live_map(state)
    loc_entries = ((state or {}).get("localization") or {}).get("entries") or {}
    q = str(filter_id or "").strip()
    if not q or q.lower() in ("summary", "opening"):
        return summary
    q_up = q.upper()
    if q_up in catalog or q_up in live_map:
        player_score = summary["player"].get("power_score") or 0.0
        rec = dict(catalog.get(q_up) or {"tag": q_up, "name": _clean_text(loc_entries.get(q_up)) or q_up, "power_score": 0.0})
        if rec.get("name"):
            rec["name"] = _clean_text(rec["name"]) or q_up
        if q_up in live_map:
            live = live_map[q_up]
            rec.update({
                "name": _clean_text(loc_entries.get(q_up)) or _clean_text(live.get("name")) or rec.get("name") or q_up,
                "ideology_group": _clean_text(live.get("ideology_group")) or live.get("ideology_group"),
                "ideology": (
                    _clean_text(live.get("ideology_name"))
                    or _clean_text(loc_entries.get(live.get("ideology_group") or ""))
                    or (_clean_text(rec.get("ideology")) if isinstance(rec.get("ideology"), str) else rec.get("ideology"))
                ),
                "ruling_party": _clean_text(live.get("ruling_party_name")) or _clean_text(live.get("ruling_party")) or None,
                "faction": _clean_faction_dict(live.get("faction"), loc_entries) if live.get("faction") else None,
                "overlord_tag": _clean_text(live.get("overlord_tag")) or live.get("overlord_tag"),
                "at_war": live.get("at_war"),
                "war_enemy_tags": [_clean_text(wt) or wt for wt in (live.get("war_enemy_tags") or [])],
                "ideas_and_modifiers": _summarize_idea_modifiers(live.get("ideas"), loc_entries),
                "researched_technologies": [
                    {
                        "key": tk,
                        **({"name": _clean_text(loc_entries[tk])} if _clean_text(loc_entries.get(tk)) else {}),
                    }
                    for tk in (live.get("researched_technologies") or [])
                ],
            })
        rec["relative_to_player"] = "stronger_or_equal" if (rec.get("power_score") or 0.0) >= player_score else "weaker"
        if q_up == summary["player"]["tag"]:
            for sync_k in (
                "starting_divisions",
                "power_score",
                "divisions_source",
                "live_divisions",
                "live_as_of_date",
                "divisions_baseline_note",
            ):
                if sync_k in summary["player"]:
                    rec[sync_k] = summary["player"][sync_k]
        return {
            "snapshot_scope": summary["snapshot_scope"],
            "dlc_detection_source": summary.get("dlc_detection_source", "disk_dlc_catalog"),
            "disclaimer": summary["disclaimer"],
            "player": summary["player"],
            "country": rec,
        }
    q_low = q.lower()
    rows = summary["stronger_countries"]
    all_tags = set(catalog.keys()) | set(live_map.keys())
    all_rows = []
    for t in all_tags:
        r = dict(catalog.get(t) or {"tag": t, "name": _clean_text(loc_entries.get(t)) or t, "tier": "minor", "power_score": 0.0, "total_factories": None, "starting_divisions": None, "research_slots": None, "ideology": None})
        if r.get("name"):
            r["name"] = _clean_text(r["name"]) or t
        if t in live_map:
            lv = live_map[t]
            r["name"] = _clean_text(loc_entries.get(t)) or _clean_text(lv.get("name")) or r.get("name") or t
            r["ideology"] = (
                _clean_text(lv.get("ideology_name"))
                or _clean_text(loc_entries.get(lv.get("ideology_group") or ""))
                or (_clean_text(r.get("ideology")) if isinstance(r.get("ideology"), str) else r.get("ideology"))
            )
            r["at_war"] = bool(lv.get("at_war"))
            r["faction"] = _clean_faction_name(lv.get("faction"), loc_entries)
        all_rows.append(r)
    all_rows.sort(key=lambda r: (-(r.get("power_score") or 0.0), r["tag"]))
    if q_low in ("majors", "major"):
        picked = [r for r in all_rows if r.get("tier") == "major"]
    elif q_low in ("secondaries", "secondary"):
        picked = [r for r in all_rows if r.get("tier") == "secondary"]
    elif q_low in ("all", "full"):
        picked = all_rows[:80]
    else:
        picked = [r for r in all_rows if q_low in str(r.get("tag", "")).lower() or q_low in str(r.get("name", "")).lower()][:20]
    return {
        "snapshot_scope": summary["snapshot_scope"],
        "disclaimer": summary["disclaimer"],
        "query": q,
        "count": len(picked),
        "countries": picked,
    }


def _fmt_world_metric(value):
    return "未知" if value is None else str(value)


def write_opening_world_files(state, out_dir, *, game_root=None):
    """Persist `<out_dir>/world_opening.md` and `world_opening.json` once at session attach."""
    summary = build_opening_world_intel(state, game_root=game_root)
    if not summary.get("available") or out_dir is None:
        return summary
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    md_path = out / "world_opening.md"
    json_path = out / "world_opening.json"

    p = summary["player"]
    div_text = _fmt_world_metric(p.get("starting_divisions"))
    if p.get("live_divisions") is not None:
        as_of = p.get("live_as_of_date") or summary.get("baseline_date")
        div_text = f"{div_text}（当前实时：{p['live_divisions']}，截至 {as_of}）"
    lines = [
        f"# 初始/运行时世界与国家情报（基准日期：{summary['baseline_date']}）",
        "",
        f"> {summary['disclaimer']}",
        "",
        f"- DLC 判定来源（`dlc_detection_source`）：`{summary.get('dlc_detection_source', 'disk_dlc_catalog')}`（依据游戏安装目录磁盘上的 `dlc/` 与 `integrated_dlc/` 清单，而非运行时 DLC 勾选列表）",
        "",
        f"## 本国基线：{p['tag']} ({p['name']}) — 等级 `{p.get('tier')}` | 综合分 `{p.get('power_score')}`",
        f"- 工厂总数：{_fmt_world_metric(p.get('total_factories'))}（民工 {_fmt_world_metric(p.get('civ'))} / 军工 {_fmt_world_metric(p.get('mil'))} / 船坞 {_fmt_world_metric(p.get('dock'))}）",
        f"- 初始陆军师：{div_text} | 初始舰船：{_fmt_world_metric(p.get('starting_ships'))} | 科研槽：{_fmt_world_metric(p.get('research_slots'))} | 意识形态：{_fmt_world_metric(p.get('ideology'))}",
        "",
    ]
    if p.get("ideas_and_modifiers"):
        lines.append("### 本国当前民族精神、法案与修正加成（运行时真实值）")
        lines.append("")
        lines.append("| 键 | 本地化名称 | 分组 | 静态修正效果 |")
        lines.append("|---|---|---|---|")
        for it in p["ideas_and_modifiers"]:
            mods = "; ".join(it.get("modifiers") or []) or "-"
            lines.append(f"| {it['key']} | {it.get('name', it['key'])} | {it.get('group') or '-'} | {mods} |")
        lines.append("")
    if p.get("researched_tech_count") is not None:
        lines.append(f"- 运行时已解锁科技数量：{p['researched_tech_count']}（完整列表见 `hoi4_inspect_domain(domain='world', filter_id='{p['tag']}')`）")
        lines.append("")
    lines += [
        f"## 综合实力强于或持平本国的国家（共 {summary['stronger_countries_count']} 国，主要展示主要/次要国家）",
        "",
    ]
    if summary["stronger_countries"]:
        lines.append("| TAG | 国家 | 等级 | 综合分 | 总工厂(民/军/船) | 初始师 | 科研槽 | 意识形态 | 阵营/交战 |")
        lines.append("|---|---|---|---|---|---|---|---|---|")
        for c in summary["stronger_countries"]:
            dip_col = (c.get("faction") or "-") + (" [AT WAR: " + ",".join(c.get("war_enemy_tags") or []) + "]" if c.get("at_war") else "")
            lines.append(
                f"| {c['tag']} | {c['name']} | {c.get('tier')} | {c.get('power_score')} | "
                f"{_fmt_world_metric(c.get('total_factories'))} ({_fmt_world_metric(c.get('civ'))}/{_fmt_world_metric(c.get('mil'))}/{_fmt_world_metric(c.get('dock'))}) | "
                f"{_fmt_world_metric(c.get('starting_divisions'))} | {_fmt_world_metric(c.get('research_slots'))} | {_fmt_world_metric(c.get('ideology'))} | {dip_col} |"
            )
    else:
        lines.append("- 开局时刻无综合实力高于本国的国家。")
    lines += [
        "",
        "## 总体实力弱于本国的国家（折叠摘要，可按需查询）",
        "",
        f"- {summary['weaker_countries_summary']}",
        "",
    ]
    md_path.write_text("\n".join(lines), encoding="utf-8")
    json_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    summary["md_path"] = str(md_path)
    summary["json_path"] = str(json_path)
    return summary

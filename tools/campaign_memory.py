"""Fact-driven campaign chronicle and structured tactical notes memory layer.

Enforces a strict two-layer boundary to prevent LLM memory hallucination:
1. `chronicle`: 100% server-verified milestones extracted from real state
   transitions and server events (never editable by the model).
2. `notes`: bounded, categorized tactical scratchpad for LLM notes across
   context compactions, with validation, expiration, resolution, and atomic JSON
   persistence. Pure Python standard library only.
"""

from datetime import date as _date
import json
import os
from pathlib import Path
import re
import tempfile


VALID_CATEGORIES = frozenset({
    "frontline",
    "economy",
    "diplomacy",
    "supply",
    "hypothesis",
    "general",
})

MAX_NOTE_TEXT_LEN = 240
MAX_ACTIVE_SCHEDULES = 32
_YMD_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:\b|\s|T|$)")


def _parse_ymd(value):
    if not isinstance(value, str):
        return None
    m = _YMD_RE.match(value.strip())
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)))


def _extract_state_date(state):
    """Return `(date_iso, date_raw)` from a standard capture or digest-like state dict."""
    if not isinstance(state, dict):
        return None, None
    snap = state.get("snapshot") if isinstance(state.get("snapshot"), dict) else {}
    snap_state = snap.get("state") if isinstance(snap.get("state"), dict) else {}
    d = snap_state.get("date") if isinstance(snap_state.get("date"), dict) else {}
    if not d and isinstance(state.get("date"), dict):
        d = state["date"]
    raw = d.get("raw") if isinstance(d.get("raw"), int) else None
    year = d.get("year")
    month = d.get("month")
    day = d.get("day")
    hour = d.get("hour")
    if isinstance(year, int) and isinstance(month, int) and isinstance(day, int) and year > 0:
        if isinstance(hour, int):
            iso = f"{year:04d}-{month:02d}-{day:02d} {hour:02d}:00"
        else:
            iso = f"{year:04d}-{month:02d}-{day:02d}"
    elif isinstance(d.get("iso"), str) and d.get("iso"):
        iso = d["iso"]
    else:
        iso = None
    return iso, raw


def _own_country_id(state):
    if not isinstance(state, dict):
        return 0
    m = state.get("map") if isinstance(state.get("map"), dict) else {}
    if isinstance(m.get("own_country_id"), int) and m["own_country_id"] > 0:
        return int(m["own_country_id"])
    snap = state.get("snapshot") if isinstance(state.get("snapshot"), dict) else {}
    pc = ((snap.get("state") or {}).get("player_country") or {}) if isinstance(snap.get("state"), dict) else {}
    if isinstance(pc.get("id"), int) and pc["id"] > 0:
        return int(pc["id"])
    rc = (state.get("research") or {}).get("country") if isinstance(state.get("research"), dict) else None
    if isinstance(rc, dict) and isinstance(rc.get("id"), int) and rc["id"] > 0:
        return int(rc["id"])
    return 0


def _loc_lookup(state, key):
    if not isinstance(state, dict) or not key:
        return None
    entries = ((state.get("localization") or {}).get("entries") or {})
    if isinstance(entries, dict):
        val = entries.get(key)
        if isinstance(val, str) and val.strip():
            return " ".join(val.split())
    return None


def _extract_war_opponents(state):
    """Return `(opponents_map, at_war_flag)` where opponents_map maps canonical_id -> label."""
    if not isinstance(state, dict):
        return {}, False
    mil = state.get("military") if isinstance(state.get("military"), dict) else {}
    wc = mil.get("war_context") if isinstance(mil.get("war_context"), dict) else {}
    pol = state.get("politics") if isinstance(state.get("politics"), dict) else {}
    dip = pol.get("diplomacy") if isinstance(pol.get("diplomacy"), dict) else {}

    opps = {}

    def _add_item(item):
        if isinstance(item, dict):
            cid = item.get("country_id") if item.get("country_id") is not None else item.get("id")
            tag = item.get("tag")
            tag_norm = str(tag).strip().upper() if isinstance(tag, str) and tag.strip() else None
            if tag_norm:
                opps[tag_norm] = tag_norm
            elif cid is not None:
                opps[f"CID_{cid}"] = f"CID_{cid}"
        elif isinstance(item, str) and item.strip():
            t = item.strip().upper()
            opps[t] = t
        elif isinstance(item, int):
            opps[f"CID_{item}"] = f"CID_{item}"

    for item in (wc.get("opponents") or []):
        _add_item(item)
    for item in (dip.get("war_opponents") or []):
        _add_item(item)
    for tgt in (dip.get("targets") or []):
        if isinstance(tgt, dict) and tgt.get("at_war") is True:
            _add_item(tgt)

    at_war = bool(wc.get("at_war")) or bool(opps)
    return opps, at_war


def _extract_completed_focuses(state):
    """Return `(has_focus_section, ordered_list_of_keys)` from `focus.completed_focuses`."""
    if not isinstance(state, dict) or not isinstance(state.get("focus"), dict):
        return False, []
    foc = state["focus"]
    raw = foc.get("completed_focuses")
    if not isinstance(raw, list):
        return True, []
    out = []
    seen = set()
    for item in raw:
        key = None
        if isinstance(item, str) and item.strip():
            key = item.strip()
        elif isinstance(item, dict):
            key = str(item.get("name") or item.get("key") or item.get("focus") or "").strip() or None
        if key and key not in seen:
            seen.add(key)
            out.append(key)
    return True, out


def _extract_installed_laws(state):
    """Return `(has_law_data, dict[slot_or_key, law_name])` from `politics.laws` / `installed_laws`."""
    if not isinstance(state, dict) or not isinstance(state.get("politics"), dict):
        return False, {}
    pol = state["politics"]
    installed = {}
    has_data = False

    raw_inst = pol.get("installed_laws")
    if isinstance(raw_inst, list):
        has_data = True
        for item in raw_inst:
            if isinstance(item, dict):
                name = str(item.get("name") or item.get("id") or "").strip()
                if not name:
                    continue
                grp = str(item.get("group") or name)
                installed[grp] = name
            elif isinstance(item, str) and item.strip():
                installed[item.strip()] = item.strip()

    raw_laws = pol.get("laws")
    if isinstance(raw_laws, list):
        has_data = True
        has_installed_flag = any(isinstance(x, dict) and "installed" in x for x in raw_laws)
        for item in raw_laws:
            if isinstance(item, dict):
                if has_installed_flag and not item.get("installed"):
                    continue
                name = str(item.get("name") or item.get("id") or "").strip()
                if not name:
                    continue
                grp = str(item.get("group") or name)
                installed[grp] = name
            elif isinstance(item, str) and item.strip():
                installed[item.strip()] = item.strip()
    elif isinstance(raw_laws, dict):
        has_data = True
        for grp, val in raw_laws.items():
            if val is not None:
                installed[str(grp)] = str(val)

    return has_data, installed


def _extract_controlled_provinces(state):
    """Return `(has_map_data, prov_set_or_None, count_or_None)`."""
    if not isinstance(state, dict):
        return False, None, None
    m = state.get("map")
    if isinstance(m, dict) and m.get("available") is not False:
        provs = m.get("provinces")
        if isinstance(provs, list):
            own_cid = _own_country_id(state)
            if own_cid > 0:
                ctrl = {
                    int(p["id"])
                    for p in provs
                    if isinstance(p, dict) and isinstance(p.get("id"), int) and int(p.get("c") or 0) == own_cid
                }
                return True, ctrl, len(ctrl)
        ctrl_raw = m.get("controlled_provinces")
        if isinstance(ctrl_raw, (list, set, tuple)):
            ctrl = {int(x) for x in ctrl_raw if isinstance(x, int)}
            return True, ctrl, len(ctrl)
        if isinstance(ctrl_raw, int) and not isinstance(ctrl_raw, bool):
            return True, None, ctrl_raw
    return False, None, None


def _extract_lost_territory_ids(state):
    terr = ((state or {}).get("strategic_plan") or {}).get("territory") if isinstance(state, dict) else None
    if not isinstance(terr, dict):
        return set()
    lost = set()
    for item in (terr.get("lost") or []):
        if isinstance(item, int):
            lost.add(item)
        elif isinstance(item, dict) and isinstance(item.get("id"), int):
            lost.add(item["id"])
    return lost


def _extract_military_counts(state):
    """Return `(has_units, div_count, has_armies, army_count)`."""
    if not isinstance(state, dict) or not isinstance(state.get("military"), dict):
        return False, 0, False, 0
    mil = state["military"]
    if mil.get("available") is False:
        return False, 0, False, 0
    units = mil.get("units")
    has_units = isinstance(units, list)
    div_cnt = len(units) if has_units else 0

    armies_obj = mil.get("armies")
    targets = armies_obj.get("targets") if isinstance(armies_obj, dict) else None
    has_armies = isinstance(targets, list)
    army_cnt = len(targets) if has_armies else 0
    return has_units, div_cnt, has_armies, army_cnt


def _extract_factory_counts(state):
    """Return `(has_data, civ, mil, total)`."""
    if not isinstance(state, dict):
        return False, None, None, None
    con = state.get("construction") if isinstance(state.get("construction"), dict) else {}
    prod = state.get("production") if isinstance(state.get("production"), dict) else {}
    civ = con.get("civilian_factories")
    mil = con.get("military_factories")
    if mil is None:
        mil = prod.get("military_factories")
    civ_ok = isinstance(civ, int) and not isinstance(civ, bool)
    mil_ok = isinstance(mil, int) and not isinstance(mil, bool)
    if not (civ_ok or mil_ok):
        return False, None, None, None
    civ_v = int(civ) if civ_ok else 0
    mil_v = int(mil) if mil_ok else 0
    return True, civ_v, mil_v, civ_v + mil_v


class CampaignMemory:
    """Two-layer campaign memory: server-only factual chronicle + LLM tactical notes."""

    def __init__(self, storage_path=None, max_chronicle=120, max_notes=40):
        max_c = int(max_chronicle)
        max_n = int(max_notes)
        if max_c < 1 or max_n < 1:
            raise ValueError("CAPACITY_MUST_BE_POSITIVE")
        self.storage_path = Path(storage_path) if storage_path is not None else None
        self.max_chronicle = max_c
        self.max_notes = max_n

        self._chronicle = []
        self._notes = []
        self._active_schedules = {}
        self._next_chronicle_seq = 1
        self._next_note_seq = 1
        self._archived_notes_count = 0
        self._seen_transition_keys = set()
        self.last_load_recovered = False

    @property
    def chronicle(self):
        """Return a shallow copy of server-verified chronicle entries."""
        return [dict(e) for e in self._chronicle]

    @property
    def active_schedules(self):
        """Return a shallow copy of bounded calculator schedule milestones."""
        return {k: dict(v) for k, v in self._active_schedules.items()}

    def _chronicle_dedup_key(self, date_raw, kind, sig):
        return (date_raw, str(kind), str(sig))

    def _append_chronicle(self, kind, summary, *, date=None, date_raw=None, details=None, dedup_sig=None):
        if dedup_sig is not None:
            dkey = self._chronicle_dedup_key(date_raw, kind, dedup_sig)
            skey = self._chronicle_dedup_key(date_raw, kind, summary)
            if dkey in self._seen_transition_keys or skey in self._seen_transition_keys:
                return None
            self._seen_transition_keys.add(dkey)
            self._seen_transition_keys.add(skey)

        entry = {
            "seq": self._next_chronicle_seq,
            "date": date,
            "date_raw": date_raw,
            "kind": str(kind),
            "summary": str(summary),
            "details": dict(details) if isinstance(details, dict) else {},
        }
        self._next_chronicle_seq += 1
        self._chronicle.append(entry)
        if len(self._chronicle) > self.max_chronicle:
            self._chronicle = self._chronicle[-self.max_chronicle:]
        return dict(entry)

    def record_event(self, kind, summary, *, date=None, date_raw=None, details=None):
        """Record a server-verified system event (e.g. session_attached, loop_detected, macro_executed)."""
        k = str(kind or "").strip()
        s = str(summary or "").strip()
        if not k or not s:
            raise ValueError("EVENT_KIND_AND_SUMMARY_REQUIRED")
        return self._append_chronicle(k, s, date=date, date_raw=date_raw, details=details)

    def record_state_transition(self, prev_state, curr_state):
        """Diff two standard capture states and append verified factual milestones (deduplicated)."""
        if not isinstance(prev_state, dict) or not isinstance(curr_state, dict):
            return []

        date_iso, date_raw = _extract_state_date(curr_state)
        added = []

        def _emit(kind, summary, details, sig):
            item = self._append_chronicle(
                kind,
                summary,
                date=date_iso,
                date_raw=date_raw,
                details=details,
                dedup_sig=sig,
            )
            if item is not None:
                added.append(item)

        # 1. war_started / war_ended
        prev_opps, prev_war = _extract_war_opponents(prev_state)
        curr_opps, curr_war = _extract_war_opponents(curr_state)
        started_keys = sorted(set(curr_opps.keys()) - set(prev_opps.keys()))
        ended_keys = sorted(set(prev_opps.keys()) - set(curr_opps.keys()))
        if started_keys:
            labels = [curr_opps[k] for k in started_keys]
            _emit(
                "war_started",
                f"War started against {', '.join(labels)}.",
                {"opponents": labels},
                f"war_started:{','.join(started_keys)}",
            )
        elif not prev_war and curr_war:
            _emit("war_started", "Country entered war.", {"opponents": []}, "war_started:__flag__")

        if ended_keys:
            labels = [prev_opps[k] for k in ended_keys]
            _emit(
                "war_ended",
                f"War ended with {', '.join(labels)}.",
                {"opponents": labels},
                f"war_ended:{','.join(ended_keys)}",
            )
        elif prev_war and not curr_war and not prev_opps and not curr_opps:
            _emit("war_ended", "War ended.", {"opponents": []}, "war_ended:__flag__")

        # 2. focus_completed
        prev_has_f, prev_focuses = _extract_completed_focuses(prev_state)
        curr_has_f, curr_focuses = _extract_completed_focuses(curr_state)
        if prev_has_f and curr_has_f:
            prev_f_set = set(prev_focuses)
            already_logged_focuses = {
                e["details"].get("focus")
                for e in self._chronicle
                if e.get("kind") == "focus_completed" and isinstance(e.get("details"), dict)
            }
            for fkey in curr_focuses:
                if fkey not in prev_f_set and fkey not in already_logged_focuses:
                    title = _loc_lookup(curr_state, fkey)
                    label = f"{title} ({fkey})" if title else fkey
                    _emit(
                        "focus_completed",
                        f"Completed national focus: {label}.",
                        {"focus": fkey, **({"title": title} if title else {})},
                        f"focus:{fkey}",
                    )

        # 3. law_changed
        prev_has_l, prev_laws = _extract_installed_laws(prev_state)
        curr_has_l, curr_laws = _extract_installed_laws(curr_state)
        if prev_has_l and curr_has_l:
            law_changes = []
            for grp in sorted(set(prev_laws.keys()) | set(curr_laws.keys())):
                old_law = prev_laws.get(grp)
                new_law = curr_laws.get(grp)
                if old_law != new_law and new_law is not None:
                    law_changes.append({"group": grp, "from": old_law, "to": new_law})
            if law_changes:
                parts = [
                    f"{c['group']}: {c['from'] or 'none'} -> {c['to']}"
                    for c in law_changes
                ]
                sig = ";".join(f"{c['group']}:{c['from']}->{c['to']}" for c in law_changes)
                _emit(
                    "law_changed",
                    f"Law changed ({'; '.join(parts)}).",
                    {"changes": law_changes},
                    f"law:{sig}",
                )

        # 4. territory_shift (single summary line for >= 3 net province delta or any newly lost provinces)
        prev_has_m, prev_provs, prev_pcnt = _extract_controlled_provinces(prev_state)
        curr_has_m, curr_provs, curr_pcnt = _extract_controlled_provinces(curr_state)
        if prev_has_m and curr_has_m and prev_pcnt is not None and curr_pcnt is not None:
            if prev_provs is not None and curr_provs is not None:
                gained = sorted(curr_provs - prev_provs)
                lost = sorted(prev_provs - curr_provs)
                delta = curr_pcnt - prev_pcnt
                if abs(delta) >= 3 or len(lost) > 0:
                    _emit(
                        "territory_shift",
                        (
                            f"Territory shift: +{len(gained)} / -{len(lost)} controlled provinces "
                            f"(total {prev_pcnt} -> {curr_pcnt})."
                        ),
                        {
                            "prev_count": prev_pcnt,
                            "curr_count": curr_pcnt,
                            "delta": delta,
                            "gained_count": len(gained),
                            "lost_count": len(lost),
                            "gained_sample": gained[:10],
                            "lost_sample": lost[:10],
                        },
                        f"terr:{prev_pcnt}->{curr_pcnt}:+{len(gained)}:-{len(lost)}",
                    )
            else:
                delta = curr_pcnt - prev_pcnt
                if abs(delta) >= 3 or delta < 0:
                    _emit(
                        "territory_shift",
                        f"Territory shift: controlled provinces {prev_pcnt} -> {curr_pcnt} (delta {delta:+d}).",
                        {"prev_count": prev_pcnt, "curr_count": curr_pcnt, "delta": delta},
                        f"terr_cnt:{prev_pcnt}->{curr_pcnt}",
                    )
        else:
            prev_lost = _extract_lost_territory_ids(prev_state)
            curr_lost = _extract_lost_territory_ids(curr_state)
            newly_lost = sorted(curr_lost - prev_lost)
            if newly_lost:
                _emit(
                    "territory_shift",
                    f"Territory lost: {len(newly_lost)} province(s) lost ({newly_lost[:6]}).",
                    {"lost_count": len(newly_lost), "lost_sample": newly_lost[:10]},
                    f"terr_lost:{','.join(str(x) for x in newly_lost[:10])}",
                )

        # 5. army_milestone
        prev_u_ok, prev_divs, prev_a_ok, prev_armies = _extract_military_counts(prev_state)
        curr_u_ok, curr_divs, curr_a_ok, curr_armies = _extract_military_counts(curr_state)
        div_trigger = prev_u_ok and curr_u_ok and abs(curr_divs - prev_divs) >= 3
        army_trigger = prev_a_ok and curr_a_ok and (
            (prev_armies == 0 and curr_armies > 0) or abs(curr_armies - prev_armies) >= 2
        )
        if div_trigger or army_trigger:
            parts = []
            if prev_u_ok and curr_u_ok:
                parts.append(f"divisions {prev_divs} -> {curr_divs}")
            if prev_a_ok and curr_a_ok:
                parts.append(f"armies {prev_armies} -> {curr_armies}")
            _emit(
                "army_milestone",
                f"Military milestone: {', '.join(parts)}.",
                {
                    "prev_divisions": prev_divs if prev_u_ok else None,
                    "curr_divisions": curr_divs if curr_u_ok else None,
                    "division_delta": (curr_divs - prev_divs) if (prev_u_ok and curr_u_ok) else None,
                    "prev_armies": prev_armies if prev_a_ok else None,
                    "curr_armies": curr_armies if curr_a_ok else None,
                    "army_delta": (curr_armies - prev_armies) if (prev_a_ok and curr_a_ok) else None,
                },
                f"army:{prev_divs}->{curr_divs}:{prev_armies}->{curr_armies}",
            )

        # 6. factory_milestone
        prev_f_ok, prev_civ, prev_mil, prev_tot = _extract_factory_counts(prev_state)
        curr_f_ok, curr_civ, curr_mil, curr_tot = _extract_factory_counts(curr_state)
        if prev_f_ok and curr_f_ok and abs(curr_tot - prev_tot) >= 3:
            _emit(
                "factory_milestone",
                (
                    f"Factory milestone: total factories {prev_tot} -> {curr_tot} "
                    f"(civ {prev_civ}->{curr_civ}, mil {prev_mil}->{curr_mil})."
                ),
                {
                    "prev_civ": prev_civ,
                    "curr_civ": curr_civ,
                    "prev_mil": prev_mil,
                    "curr_mil": curr_mil,
                    "prev_total": prev_tot,
                    "curr_total": curr_tot,
                    "delta": curr_tot - prev_tot,
                },
                f"fac:{prev_tot}->{curr_tot}:{curr_civ}:{curr_mil}",
            )

        self.reconcile_schedules(curr_state)
        return added

    # ------------------------------------------------------------------
    # Layer 2: Structured tactical notes (for LLM cross-compaction memory)
    # ------------------------------------------------------------------

    def _evict_note_if_needed(self):
        while len(self._notes) >= self.max_notes:
            resolved_idx = next(
                (i for i, n in enumerate(self._notes) if n.get("status") == "resolved"),
                None,
            )
            drop_idx = resolved_idx if resolved_idx is not None else 0
            self._notes.pop(drop_idx)
            self._archived_notes_count += 1

    def add_note(self, text, *, category="general", target_id=None, expires_date=None, date=None):
        """Add a bounded tactical note (category validated, text truncated to 240 chars)."""
        cat = str(category or "general").strip().lower()
        if cat not in VALID_CATEGORIES:
            raise ValueError(f"INVALID_NOTE_CATEGORY:{category}")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("EMPTY_NOTE_TEXT")
        cleaned = " ".join(text.split())[:MAX_NOTE_TEXT_LEN]

        norm_exp = None
        if expires_date is not None and str(expires_date).strip():
            exp_str = str(expires_date).strip()
            if _parse_ymd(exp_str) is None:
                raise ValueError(f"INVALID_EXPIRES_DATE:{expires_date}")
            norm_exp = exp_str

        self._evict_note_if_needed()
        note_id = f"N{self._next_note_seq:03d}"
        self._next_note_seq += 1
        note = {
            "id": note_id,
            "text": cleaned,
            "category": cat,
            "status": "active",
            "target_id": target_id,
            "created_date": date,
            "expires_date": norm_exp,
            "resolved_date": None,
            "resolution": None,
        }
        self._notes.append(note)
        return dict(note)

    def resolve_note(self, note_id, resolution=None, date=None):
        """Mark an existing tactical note as resolved."""
        nid = str(note_id or "").strip()
        for note in self._notes:
            if note["id"] == nid:
                note["status"] = "resolved"
                note["resolved_date"] = date
                if resolution is not None and str(resolution).strip():
                    note["resolution"] = " ".join(str(resolution).split())[:MAX_NOTE_TEXT_LEN]
                return dict(note)
        raise ValueError(f"NOTE_NOT_FOUND:{note_id}")

    @staticmethod
    def _is_note_expired(note, current_date):
        if not current_date or not note.get("expires_date"):
            return False
        cur_ymd = _parse_ymd(current_date)
        exp_ymd = _parse_ymd(note["expires_date"])
        if cur_ymd is None or exp_ymd is None:
            return False
        return cur_ymd >= exp_ymd

    def list_notes(self, include_resolved=False, category=None, current_date=None):
        """List tactical notes; excludes resolved/expired unless include_resolved=True."""
        cat = None
        if category is not None:
            cat = str(category).strip().lower()
            if cat not in VALID_CATEGORIES:
                raise ValueError(f"INVALID_NOTE_CATEGORY:{category}")

        out = []
        for note in self._notes:
            if cat is not None and note["category"] != cat:
                continue
            expired = self._is_note_expired(note, current_date)
            if not include_resolved and (note["status"] == "resolved" or expired):
                continue
            item = dict(note)
            if current_date is not None:
                item["expired"] = expired
            out.append(item)
        return out

    def search(self, query, limit=15):
        """Search both verified chronicle entries and tactical notes case-insensitively."""
        q = str(query or "").strip().lower()
        cap = max(1, int(limit))
        if not q:
            return {"query": "", "chronicle": [], "notes": [], "total": 0}

        chron_hits = []
        for e in reversed(self._chronicle):
            haystack = " ".join([
                str(e.get("date") or ""),
                str(e.get("kind") or ""),
                str(e.get("summary") or ""),
                json.dumps(e.get("details") or {}, ensure_ascii=False),
            ]).lower()
            if q in haystack:
                chron_hits.append(dict(e))

        note_hits = []
        for n in reversed(self._notes):
            haystack = " ".join([
                str(n.get("id") or ""),
                str(n.get("category") or ""),
                str(n.get("status") or ""),
                str(n.get("text") or ""),
                str(n.get("target_id") or ""),
                str(n.get("resolution") or ""),
            ]).lower()
            if q in haystack:
                note_hits.append(dict(n))

        # Respect total limit across both layers while preserving both buckets when both match.
        if len(chron_hits) + len(note_hits) > cap:
            half = max(1, cap // 2)
            c_take = min(len(chron_hits), max(half, cap - len(note_hits)))
            n_take = min(len(note_hits), cap - c_take)
            chron_hits = chron_hits[:c_take]
            note_hits = note_hits[:n_take]

        return {
            "query": str(query),
            "chronicle": chron_hits,
            "notes": note_hits,
            "total": len(chron_hits) + len(note_hits),
        }

    # ------------------------------------------------------------------
    # Calculator schedule milestones (bounded, persisted across sessions)
    # ------------------------------------------------------------------

    def record_milestones(self, source, milestones, *, current_date=None):
        """Record or update calculator key_milestones into bounded `active_schedules` (max 32)."""
        src = str(source or "calculator").strip()[:48]
        if not src or not isinstance(milestones, list):
            return []
        cur_ymd = _parse_ymd(current_date)
        cur_iso = f"{cur_ymd[0]:04d}-{cur_ymd[1]:02d}-{cur_ymd[2]:02d}" if cur_ymd else None
        recorded = []
        for m in milestones:
            if not isinstance(m, dict):
                continue
            raw_date = m.get("date") or m.get("latest_start_date")
            ymd = _parse_ymd(raw_date)
            if ymd is None:
                continue
            try:
                _date(*ymd)
            except ValueError:
                continue
            d_iso = f"{ymd[0]:04d}-{ymd[1]:02d}-{ymd[2]:02d}"
            mid = str(m.get("id") or m.get("name") or m.get("label") or "").strip()[:80]
            if not mid:
                continue
            key = f"{src}:{mid}"
            label = " ".join(str(m.get("label") or m.get("name") or mid).split())[:160]
            category = str(m.get("category") or "general").strip().lower()[:32]
            if key not in self._active_schedules and len(self._active_schedules) >= MAX_ACTIVE_SCHEDULES:
                oldest_key = next(iter(self._active_schedules))
                del self._active_schedules[oldest_key]
            entry = {
                "key": key,
                "source": src,
                "id": mid,
                "label": label,
                "date": d_iso,
                "category": category,
                **({"recorded_date": cur_iso} if cur_iso else {}),
            }
            self._active_schedules[key] = entry
            recorded.append(dict(entry))
        return recorded

    def reconcile_schedules(self, state):
        """Prune completed/installed/obsolete milestones from `active_schedules`; return pruned IDs."""
        if not isinstance(state, dict) or not self._active_schedules:
            return []

        focus_keys_low = set()
        focus_titles_low = set()
        _, completed_focuses = _extract_completed_focuses(state)
        for fk in completed_focuses:
            fk_low = fk.strip().lower()
            if fk_low:
                focus_keys_low.add(fk_low)
                title = _loc_lookup(state, fk)
                if title:
                    focus_titles_low.add(title.lower())
        foc = state.get("focus") if isinstance(state.get("focus"), dict) else {}
        cur_f = foc.get("current")
        cur_fk = None
        if isinstance(cur_f, dict):
            cur_fk = cur_f.get("name") or cur_f.get("key") or cur_f.get("focus")
        elif isinstance(cur_f, str):
            cur_fk = cur_f
        if isinstance(cur_fk, str) and cur_fk.strip():
            ck = cur_fk.strip()
            focus_keys_low.add(ck.lower())
            title = _loc_lookup(state, ck)
            if title:
                focus_titles_low.add(title.lower())

        installed_pol_low = set()
        _, inst_laws = _extract_installed_laws(state)
        for name in inst_laws.values():
            if name and str(name).strip():
                nm = str(name).strip()
                installed_pol_low.add(nm.lower())
                title = _loc_lookup(state, nm)
                if title:
                    installed_pol_low.add(title.lower())

        pol = state.get("politics") if isinstance(state.get("politics"), dict) else {}
        for row in (pol.get("laws") or []):
            if isinstance(row, dict) and row.get("installed") is True:
                for fld in ("name", "key"):
                    v = row.get(fld)
                    if isinstance(v, str) and v.strip():
                        installed_pol_low.add(v.strip().lower())
                        title = _loc_lookup(state, v.strip())
                        if title:
                            installed_pol_low.add(title.lower())

        adv_obj = pol.get("advisors")
        adv_list = (
            (adv_obj.get("candidates") or []) if isinstance(adv_obj, dict)
            else (adv_obj if isinstance(adv_obj, list) else [])
        )
        for row in adv_list:
            if isinstance(row, dict) and row.get("installed") is True:
                for fld in ("name", "key"):
                    v = row.get(fld)
                    if isinstance(v, str) and v.strip():
                        clean_v = " ".join(re.sub(r"\x11[A-Za-z!]", "", v).split()).lower()
                        if clean_v:
                            installed_pol_low.add(clean_v)
                        installed_pol_low.add(v.strip().lower())
                        title = _loc_lookup(state, v.strip())
                        if title:
                            installed_pol_low.add(title.lower())

        for row in (pol.get("ideas") or []):
            if isinstance(row, dict) and row.get("installed") is True:
                for fld in ("key", "name"):
                    v = row.get(fld)
                    if isinstance(v, str) and v.strip():
                        installed_pol_low.add(v.strip().lower())
                        title = _loc_lookup(state, v.strip())
                        if title:
                            installed_pol_low.add(title.lower())

        _, at_war = _extract_war_opponents(state)
        con = state.get("construction") if isinstance(state.get("construction"), dict) else {}
        queue = [q for q in (con.get("queue") or []) if isinstance(q, dict)]
        mil_type = con.get("military_type")
        mil_q = sum(
            1 for item in queue
            if str(item.get("building") or item.get("type_name") or "").strip().lower() in (
                "arms_factory", "military_factory", "military"
            )
            or item.get("is_military") is True
            or (mil_type is not None and item.get("type") == mil_type)
        )
        majority_mil_queue = bool(queue) and (2 * mil_q > len(queue))

        pruned_ids = []
        to_delete = []
        for sched_key, entry in self._active_schedules.items():
            mid = str(entry.get("id") or "").strip()
            mid_low = mid.lower()
            label_low = str(entry.get("label") or "").strip().lower()
            cat = str(entry.get("category") or "").strip().lower()
            src = str(entry.get("source") or "").strip().lower()

            prune = False
            if focus_keys_low:
                is_focus_sched = (cat == "focus" or src == "focus_scheduler")
                if mid_low in focus_keys_low or label_low in focus_keys_low or (is_focus_sched and label_low in focus_titles_low):
                    prune = True
                elif is_focus_sched:
                    for fk in focus_keys_low:
                        if len(fk) >= 4 and (fk in mid_low or fk in label_low):
                            prune = True
                            break

            if not prune and installed_pol_low:
                stripped_pp = mid_low[3:] if mid_low.startswith("pp_") else mid_low
                if mid_low in installed_pol_low or stripped_pp in installed_pol_low or label_low in installed_pol_low:
                    prune = True

            if not prune and mid_low == "industrial_civ_to_mil_switch":
                if at_war or majority_mil_queue:
                    prune = True

            if prune:
                to_delete.append(sched_key)
                pruned_ids.append(mid)

        for sched_key in to_delete:
            del self._active_schedules[sched_key]

        return pruned_ids

    def due_milestones(self, current_date, *, window_days=14):
        """Return sorted due/overdue schedule items within `[current_date - 30d, current_date + window_days]`."""
        cur_ymd = _parse_ymd(current_date)
        if cur_ymd is None:
            return []
        try:
            cur_dt = _date(*cur_ymd)
        except ValueError:
            return []
        win = max(0, int(window_days))
        due = []
        for entry in self._active_schedules.values():
            m_ymd = _parse_ymd(entry.get("date"))
            if m_ymd is None:
                continue
            try:
                m_dt = _date(*m_ymd)
            except ValueError:
                continue
            delta = (m_dt - cur_dt).days
            if -30 <= delta <= win:
                due.append({
                    **dict(entry),
                    "status": "overdue" if delta < 0 else "due_soon",
                    "days_delta": delta,
                })
        due.sort(key=lambda item: (item["days_delta"], item["date"], item["key"]))
        return due

    def summary(self, recent_milestones=5, max_notes=8, current_date=None):
        """Return a compact, token-efficient summary suitable for digest or MCP resource."""
        m_cap = max(0, int(recent_milestones))
        n_cap = max(0, int(max_notes))
        active_notes = self.list_notes(include_resolved=False, current_date=current_date)
        resolved_cnt = sum(1 for n in self._notes if n.get("status") == "resolved")
        recent = self._chronicle[-m_cap:] if m_cap > 0 else []
        ordered_scheds = sorted(
            self._active_schedules.values(),
            key=lambda s: (str(s.get("date") or ""), str(s.get("key") or "")),
        )
        due = self.due_milestones(current_date) if current_date is not None else []
        out = {
            "chronicle_count": len(self._chronicle),
            "recent_milestones": [
                {
                    "seq": e["seq"],
                    "date": e["date"],
                    "kind": e["kind"],
                    "summary": e["summary"],
                }
                for e in recent
            ],
            "active_note_count": len(active_notes),
            "resolved_note_count": resolved_cnt,
            "archived_note_count": self._archived_notes_count,
            "active_notes": [
                {
                    "id": n["id"],
                    "category": n["category"],
                    "text": n["text"],
                    **({"target_id": n["target_id"]} if n.get("target_id") is not None else {}),
                    **({"expires_date": n["expires_date"]} if n.get("expires_date") else {}),
                }
                for n in (active_notes[:n_cap] if n_cap > 0 else [])
            ],
            "active_schedules_count": len(self._active_schedules),
            "active_schedules": [
                {
                    "key": s["key"],
                    "source": s["source"],
                    "label": s["label"],
                    "date": s["date"],
                    "category": s["category"],
                }
                for s in ordered_scheds[:8]
            ],
        }
        if due:
            out["due_milestones"] = due[:5]
        return out

    def render_markdown(self, current_date=None):
        """Render clean Markdown separating verified chronicle facts from active tactical notes."""
        lines = ["# Campaign Memory", "", "## Campaign Chronicle (Server-Verified Facts)"]
        if not self._chronicle:
            lines.append("- (no milestones recorded yet)")
        else:
            for e in self._chronicle:
                when = e.get("date") or (f"raw:{e['date_raw']}" if e.get("date_raw") is not None else "undated")
                lines.append(f"- [{when}] `{e['kind']}`: {e['summary']}")

        lines.extend(["", "## Active Tactical Notes (LLM Scratchpad)"])
        active = self.list_notes(include_resolved=False, current_date=current_date)
        if not active:
            lines.append("- (no active tactical notes)")
        else:
            for n in active:
                meta = [n["category"]]
                if n.get("target_id") is not None:
                    meta.append(f"target={n['target_id']}")
                if n.get("expires_date"):
                    meta.append(f"expires={n['expires_date']}")
                lines.append(f"- **{n['id']}** ({', '.join(meta)}): {n['text']}")

        lines.extend(["", "## Active Calculator Schedules"])
        if not self._active_schedules:
            lines.append("- (no active calculator schedules)")
        else:
            due_map = {
                d["key"]: d for d in (self.due_milestones(current_date) if current_date is not None else [])
            }
            ordered_scheds = sorted(
                self._active_schedules.values(),
                key=lambda s: (str(s.get("date") or ""), str(s.get("key") or "")),
            )
            for s in ordered_scheds:
                tag = ""
                if s["key"] in due_map:
                    dm = due_map[s["key"]]
                    tag = f" [{dm['status'].upper()} {dm['days_delta']:+d}d]"
                lines.append(f"- [{s['date']}] `{s['source']}` ({s['category']}): {s['label']}{tag}")

        resolved_cnt = sum(1 for n in self._notes if n.get("status") == "resolved")
        if resolved_cnt or self._archived_notes_count:
            lines.extend([
                "",
                f"_Resolved notes: {resolved_cnt}; archived/evicted notes: {self._archived_notes_count}._",
            ])
        return "\n".join(lines) + "\n"

    # ------------------------------------------------------------------
    # Persistence: atomic UTF-8 JSON write + fail-safe recovery on load
    # ------------------------------------------------------------------

    def to_dict(self):
        return {
            "schema": "hoi4-campaign-memory-v1",
            "max_chronicle": self.max_chronicle,
            "max_notes": self.max_notes,
            "next_chronicle_seq": self._next_chronicle_seq,
            "next_note_seq": self._next_note_seq,
            "archived_notes_count": self._archived_notes_count,
            "chronicle": [dict(e) for e in self._chronicle],
            "notes": [dict(n) for n in self._notes],
            "active_schedules": {k: dict(v) for k, v in self._active_schedules.items()},
        }

    def save(self):
        """Atomically persist memory state as UTF-8 JSON to `storage_path`."""
        if self.storage_path is None:
            return False
        path = self.storage_path
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self.to_dict(), ensure_ascii=False, indent=2)

        tmp_path = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=str(path.parent),
                prefix=path.name + ".",
                suffix=".tmp",
                delete=False,
            ) as fh:
                tmp_path = Path(fh.name)
                fh.write(payload)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_path, path)
            tmp_path = None
            return True
        finally:
            if tmp_path is not None:
                try:
                    tmp_path.unlink()
                except OSError:
                    pass

    def _reset_empty(self):
        self._chronicle = []
        self._notes = []
        self._active_schedules = {}
        self._next_chronicle_seq = 1
        self._next_note_seq = 1
        self._archived_notes_count = 0
        self._seen_transition_keys = set()

    def load(self):
        """Load state from `storage_path`, rebuilding cleanly without raising on corruption."""
        self.last_load_recovered = False
        if self.storage_path is None or not self.storage_path.exists():
            self._reset_empty()
            return False

        try:
            raw_text = self.storage_path.read_text(encoding="utf-8")
            data = json.loads(raw_text)
            if not isinstance(data, dict):
                raise ValueError("INVALID_ROOT_TYPE")
            raw_chron = data.get("chronicle")
            raw_notes = data.get("notes")
            if not isinstance(raw_chron, list) or not isinstance(raw_notes, list):
                raise ValueError("INVALID_MEMORY_LISTS")

            chron = []
            max_c_seq = 0
            for item in raw_chron:
                if not isinstance(item, dict) or not item.get("kind") or not item.get("summary"):
                    raise ValueError("INVALID_CHRONICLE_ENTRY")
                seq = int(item.get("seq") or (max_c_seq + 1))
                max_c_seq = max(max_c_seq, seq)
                chron.append({
                    "seq": seq,
                    "date": item.get("date"),
                    "date_raw": item.get("date_raw"),
                    "kind": str(item["kind"]),
                    "summary": str(item["summary"]),
                    "details": dict(item.get("details") or {}) if isinstance(item.get("details"), dict) else {},
                })

            notes = []
            max_n_num = 0
            for item in raw_notes:
                if not isinstance(item, dict) or not item.get("id") or not item.get("text"):
                    raise ValueError("INVALID_NOTE_ENTRY")
                cat = str(item.get("category") or "general").strip().lower()
                if cat not in VALID_CATEGORIES:
                    cat = "general"
                nid = str(item["id"])
                if nid.startswith("N") and nid[1:].isdigit():
                    max_n_num = max(max_n_num, int(nid[1:]))
                notes.append({
                    "id": nid,
                    "text": str(item["text"])[:MAX_NOTE_TEXT_LEN],
                    "category": cat,
                    "status": "resolved" if item.get("status") == "resolved" else "active",
                    "target_id": item.get("target_id"),
                    "created_date": item.get("created_date"),
                    "expires_date": item.get("expires_date"),
                    "resolved_date": item.get("resolved_date"),
                    "resolution": item.get("resolution"),
                })

            raw_sched = data.get("active_schedules")
            scheds = {}
            if isinstance(raw_sched, dict):
                for raw_k, raw_v in list(raw_sched.items())[:MAX_ACTIVE_SCHEDULES]:
                    if not isinstance(raw_v, dict):
                        continue
                    ymd = _parse_ymd(raw_v.get("date"))
                    if ymd is None:
                        continue
                    d_iso = f"{ymd[0]:04d}-{ymd[1]:02d}-{ymd[2]:02d}"
                    key = str(raw_v.get("key") or raw_k).strip()
                    if not key:
                        continue
                    scheds[key] = {
                        "key": key,
                        "source": str(raw_v.get("source") or "calculator")[:48],
                        "id": str(raw_v.get("id") or key)[:80],
                        "label": str(raw_v.get("label") or key)[:160],
                        "date": d_iso,
                        "category": str(raw_v.get("category") or "general")[:32],
                        **({"recorded_date": raw_v["recorded_date"]} if raw_v.get("recorded_date") else {}),
                    }

            self._chronicle = chron[-self.max_chronicle:]
            self._notes = notes[-self.max_notes:]
            self._active_schedules = scheds
            self._next_chronicle_seq = max(int(data.get("next_chronicle_seq") or 1), max_c_seq + 1)
            self._next_note_seq = max(int(data.get("next_note_seq") or 1), max_n_num + 1)
            self._archived_notes_count = max(0, int(data.get("archived_notes_count") or 0))
            self._seen_transition_keys = {
                self._chronicle_dedup_key(e.get("date_raw"), e.get("kind"), e.get("summary"))
                for e in self._chronicle
            }
            return True
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError, TypeError):
            self._reset_empty()
            self.last_load_recovered = True
            return False

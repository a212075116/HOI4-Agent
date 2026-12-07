"""Pure stop-condition evaluation. Does not advance, pause or own the game."""
from copy import deepcopy
import re


class AttentionPolicy:
    """A world-scoped explicit watch list; no inferred or global army watches."""

    def __init__(self, state, units=(), *, research_idle=True, focus_idle=True,
                 required_events=False):
        if any(type(v) is not bool for v in (research_idle, focus_idle, required_events)):
            raise ValueError("BOOLEAN_CONDITIONS_REQUIRED")
        if not isinstance(units, (list, tuple)) or len(units) > 128:
            raise ValueError("INVALID_WATCH_LIST")
        self.identity = self._identity(state)
        self.units = {}
        for item in units:
            if not isinstance(item, dict) or set(item) != {"unit", "combat", "organization_below_raw"}:
                raise ValueError("INVALID_UNIT_WATCH")
            unit, combat, threshold = item["unit"], item["combat"], item["organization_below_raw"]
            if not isinstance(unit, str) or not re.fullmatch(r"[0-9a-f]{16}", unit) or int(unit, 16) == 0:
                raise ValueError("FULL_UNIT_ID_REQUIRED")
            if type(combat) is not bool or (threshold is not None and
                    (type(threshold) is not int or not 0 <= threshold <= 100000)):
                raise ValueError("INVALID_WATCH_CONDITION")
            if unit in self.units:
                raise ValueError("DUPLICATE_UNIT_WATCH")
            self.units[unit] = (combat, threshold)
        self.research_idle = research_idle
        self.focus_idle = focus_idle
        self.required_events = required_events
        self.previous = None
        self.initial = self.update(state)

    @staticmethod
    def _identity(state):
        snapshot = state["snapshot"]
        if snapshot.get("mode") != "singleplayer" or not snapshot.get("world") or not snapshot.get("session"):
            raise ValueError("SINGLEPLAYER_WORLD_REQUIRED")
        return deepcopy((snapshot["session"], snapshot["world"]))

    def update(self, state):
        """Return persistent blockers and newly raised reasons for this observation.

        Initial low organization/ongoing combat blocks waiting too. A repeated
        condition remains a blocker but is not re-notified until it clears.
        Focus becoming idle is not proof of completion (it could be cancelled).
        """
        if self._identity(state) != self.identity:
            raise ValueError("WATCH_WORLD_CHANGED_REARM_REQUIRED")
        blockers = []

        def add(code, **fields):
            blockers.append(dict(code=code, **fields))

        if self.focus_idle:
            focus = state.get("focus")
            if not isinstance(focus, dict) or focus.get("available") is False or "current" not in focus:
                add("FOCUS_OBSERVATION_UNAVAILABLE")
            elif focus["current"] is None:
                add("FOCUS_IDLE")
            elif not isinstance(focus["current"], dict) or type(focus["current"].get("focus")) is not int:
                add("FOCUS_OBSERVATION_UNAVAILABLE")
        if self.research_idle:
            research = state.get("research")
            slots = research.get("slots") if isinstance(research, dict) else None
            count = research.get("slot_count") if isinstance(research, dict) else None
            if (not isinstance(slots, list) or type(count) is not int or count < 0 or
                    len(slots) != count or any(not isinstance(s, dict) or
                    type(s.get("slot")) is not int or type(s.get("technology_id")) is not int or
                    s["technology_id"] < 0 for s in slots) or
                    len({s["slot"] for s in slots}) != count or
                    {s["slot"] for s in slots} != set(range(count)) or research.get("available") is False):
                add("RESEARCH_OBSERVATION_UNAVAILABLE")
            else:
                for slot in slots:
                    if slot["technology_id"] == 0:
                        add("RESEARCH_IDLE", slot=slot["slot"])
        if self.required_events:
            events = state.get("events")
            if not isinstance(events, dict) or events.get("available") is not True or events.get("complete") is not True:
                add("REQUIRED_EVENTS_UNSUPPORTED")
            else:
                rows = events.get("events")
                count = events.get("pending_count")
                if (not isinstance(rows, list) or type(count) is not int or count != len(rows) or
                        any(not isinstance(e, dict) or type(e.get("id")) is not int or e["id"] <= 0 or
                            type(e.get("requires_choice")) is not bool for e in rows) or
                        len({e["id"] for e in rows}) != count):
                    add("EVENT_OBSERVATION_INVALID")
                else:
                    for event in rows:
                        if event["requires_choice"]:
                            add("EVENT_CHOICE_REQUIRED", event=event["id"])
        if self.units:
            military = state.get("military")
            rows = military.get("units") if isinstance(military, dict) else None
            valid = isinstance(rows, list) and all(isinstance(u, dict) and isinstance(u.get("id"), str) for u in rows)
            if valid:
                valid = len({u["id"] for u in rows}) == len(rows)
            by_id = {u["id"]: u for u in rows} if valid else {}
            for unit, (combat, threshold) in self.units.items():
                if not combat and threshold is None:
                    continue
                row = by_id.get(unit)
                if row is None or military.get("available") is False:
                    add("WATCHED_UNIT_UNAVAILABLE", unit=unit)
                    continue
                if combat:
                    status = row.get("cancel", {})
                    memberships = status.get("combat_memberships") if isinstance(status, dict) else None
                    if not isinstance(status, dict) or status.get("available") is not True or type(memberships) is not int or memberships < 0:
                        add("WATCHED_COMBAT_UNAVAILABLE", unit=unit)
                    elif memberships > 0:
                        add("WATCHED_UNIT_IN_COMBAT", unit=unit)
                if threshold is not None:
                    ready = row.get("readiness", {})
                    value = ready.get("organization_ratio_raw") if isinstance(ready, dict) else None
                    if (military.get("readiness_ratio_scale") != 100000 or not isinstance(ready, dict) or
                            ready.get("available") is not True or type(value) is not int or not 0 <= value <= 100000):
                        add("WATCHED_ORGANIZATION_UNAVAILABLE", unit=unit)
                    elif value < threshold:
                        add("WATCHED_ORGANIZATION_LOW", unit=unit)
        keys = {tuple(sorted(item.items())) for item in blockers}
        raised = [item for item in blockers if self.previous is None or tuple(sorted(item.items())) not in self.previous]
        self.previous = keys
        return dict(should_stop=bool(blockers), blockers=blockers, raised=raised)


ATTENTION_PRESETS = ("standard", "combat_watch", "idle_only", "minimal")


def _select_watch_units(state, combat, organization_below_raw, limit=128):
    units = (state.get("military") or {}).get("units") or []
    ranked = []
    for u in units:
        if not isinstance(u, dict) or not isinstance(u.get("id"), str):
            continue
        uid = u["id"]
        if not re.fullmatch(r"[0-9a-f]{16}", uid) or int(uid, 16) == 0:
            continue
        c_mem = (u.get("combat") or {}).get("memberships")
        if not isinstance(c_mem, int):
            c_mem = (u.get("cancel") or {}).get("combat_memberships")
        org = (u.get("readiness") or {}).get("organization_ratio_raw")
        rank = (
            0 if (isinstance(c_mem, int) and c_mem > 0) else 1,
            org if isinstance(org, int) else 100001,
            0 if u.get("destination") else 1,
            uid,
        )
        ranked.append((rank, uid))
    ranked.sort(key=lambda item: item[0])
    return [
        {"unit": uid, "combat": combat, "organization_below_raw": organization_below_raw}
        for _, uid in ranked[:limit]
    ]


def build_attention_config(
    state,
    *,
    preset="standard",
    units=None,
    research_idle=None,
    focus_idle=None,
    required_events=None,
    combat=True,
    organization_below_raw=30000,
):
    """Build and validate a structured `time.wait` attention config from a named preset."""
    if preset not in ATTENTION_PRESETS:
        raise ValueError("UNKNOWN_ATTENTION_PRESET:" + str(preset))
    if type(combat) is not bool or (
        organization_below_raw is not None
        and (type(organization_below_raw) is not int or not 0 <= organization_below_raw <= 100000)
    ):
        raise ValueError("INVALID_WATCH_CONDITION")
    defaults = {
        "standard": (True, True, True),
        "combat_watch": (True, True, True),
        "idle_only": (True, True, False),
        "minimal": (False, False, True),
    }[preset]
    cfg = {
        "research_idle": defaults[0] if research_idle is None else research_idle,
        "focus_idle": defaults[1] if focus_idle is None else focus_idle,
        "required_events": defaults[2] if required_events is None else required_events,
    }
    if units is not None:
        if not isinstance(units, (list, tuple)) or len(units) > 128:
            raise ValueError("INVALID_WATCH_LIST")
        watch_list = []
        for entry in units:
            if isinstance(entry, str):
                watch_list.append({
                    "unit": entry,
                    "combat": combat,
                    "organization_below_raw": organization_below_raw,
                })
            elif isinstance(entry, dict):
                watch_list.append(dict(entry))
            else:
                raise ValueError("INVALID_UNIT_WATCH")
    elif preset == "combat_watch":
        watch_list = _select_watch_units(state, combat, organization_below_raw)
    else:
        watch_list = []
    # Validate identically against AttentionPolicy invariants before returning.
    AttentionPolicy(state, watch_list, **cfg)
    cfg["units"] = watch_list
    return cfg


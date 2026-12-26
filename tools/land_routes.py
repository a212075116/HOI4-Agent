"""Session-local land waypoints. Every leg is a normal quoted single-unit order."""

from dataclasses import dataclass, replace
import re

from land_route_paths import expand_paths
from order_options import validate_order_quote


@dataclass(frozen=True)
class Route:
    identity: tuple
    army: str | None
    origin: int
    path: tuple[int, ...]
    # Only explicit waypoints can authorize an attack, never an inferred transit tile.
    auto: bool
    attack_steps: tuple[bool, ...]
    min_org: float
    reclaim: bool


def _identity(state):
    snap = state["snapshot"]
    country = snap["state"]["player_country"]["id"]
    if (snap.get("mode") != "singleplayer" or (snap.get("time") or {}).get("paused") is not True
            or country != state["military"].get("country_id")):
        raise ValueError("ROUTE_NEEDS_PAUSED_OWN_WORLD")
    return snap["session"]["id"], snap["world"]["incarnation"], country


def _unit(state, uid):
    matches = [u for u in state["military"]["units"] if u.get("id") == uid]
    if len(matches) != 1:
        raise ValueError(f"ROUTE_UNIT_UNAVAILABLE:{uid}")
    return matches[0]


def _army(state, u):
    catalog = state["military"].get("armies") or {}
    ex = u.get("exercise") or {}
    if ex.get("available") is not True or "army" not in ex:
        raise ValueError("ROUTE_ARMY_UNKNOWN")
    if ex["army"] is None:
        return {}
    aid = ex["army"]["id"]
    army = next((a for a in catalog.get("targets", []) if a.get("id") == aid), None)
    if not army or u["id"] not in army["members"] or catalog.get("catalog_complete") is not True:
        raise ValueError("ROUTE_ARMY_UNKNOWN")
    training = army.get("training") or {}
    if training.get("enabled") or training.get("until_trained"):
        raise ValueError("ROUTE_ARMY_TRAINING")
    return army


def _planned(army, uid):
    tree = army.get("battle_plan_tree") or {}
    return tree.get("available") is True and any(
        uid in (o.get("assigned_units") or []) for o in tree.get("orders", [])
    )


def _select(state, params):
    ids = params.get("units")
    if "army_index" in params:
        index = params["army_index"]
        armies = state["military"].get("armies") or {}
        if ("units" in params or type(index) is not int or index <= 0
                or armies.get("catalog_complete") is not True):
            raise ValueError("ROUTE_SELECT_UNITS_OR_ONE_ARMY")
        army = next((a for a in armies["targets"] if a.get("index") == index), None)
        if not army or len(army["members"]) != army["member_count"]:
            raise ValueError("ROUTE_ARMY_INCOMPLETE")
        ids = army["members"]
    if (not isinstance(ids, list) or not 1 <= len(ids) <= 24
            or not all(isinstance(i, str) and re.fullmatch("[0-9a-f]{16}", i) and int(i, 16) for i in ids)
            or len(set(ids)) != len(ids)):
        raise ValueError("ROUTE_NEEDS_1_TO_24_UNIQUE_DIVISIONS")
    return ids


def _ready(u, min_org):
    combat, ready = u.get("combat") or {}, u.get("readiness") or {}
    if combat.get("available") is not True or combat.get("memberships") != 0:
        raise ValueError("ROUTE_COMBAT_OR_UNKNOWN")
    if ready.get("available") is not True or ready.get("organization_ratio_raw", -1) < min_org * 1000:
        raise ValueError("ROUTE_LOW_OR_UNKNOWN_ORGANIZATION")


def _standing(u, origin):
    if (u.get("province") != origin or u.get("destination") != 0
            or (u.get("action") or {}).get("code") != 1):
        raise ValueError("ROUTE_EXPECTED_IDLE_AT_ORIGIN")


def _check(state, uid, route):
    if _identity(state) != route.identity:
        raise ValueError("ROUTE_WORLD_CHANGED")
    u = _unit(state, uid)
    if _army(state, u).get("id") != route.army:
        raise ValueError("ROUTE_ARMY_CHANGED")
    return u


def _send(runtime, session, steps, uid, route, operation, target=0):
    dec = runtime._normalize_decision(
        {"operation": operation, "unit": uid, "secondary": target, "reason": "land_waypoint"},
        session.state["snapshot"],
    )
    stop, sent, rejection = runtime._step_payload_once(
        session, {"turn": session.record["actions"] + 1, "decision": dec}
    )
    steps.extend(sent)
    if (rejection or len(sent) != 1 or sent[0].get("status") != "observed"
            or (sent[0].get("receipt") or {}).get("code") != "OK"):
        raise ValueError((rejection or {}).get("reason") or "ROUTE_UNCONFIRMED_NO_RESEND")
    if stop or session.state.get("interruption"):
        raise ValueError(stop or "ROUTE_INTERRUPTED")
    return _check(session.state, uid, route)


def _issue(runtime, session, steps, uid, route):
    target = route.path[0]
    u = _check(session.state, uid, route)
    _ready(u, route.min_org)
    _standing(u, route.origin)
    u = _send(runtime, session, steps, uid, route, "military.order_options")
    _ready(u, route.min_org)
    _standing(u, route.origin)
    rows = validate_order_quote(session.state.get("ordinary_order_options"),
                                session.state["snapshot"], uid, route.origin)
    edge = next((e for e in rows if e["target"] == target), {})
    if edge.get("legal_move") is True:
        op = "military.move"
    elif edge.get("legal_attack") is True and route.attack_steps[0]:
        op = "military.attack"
    else:
        raise ValueError(f"ROUTE_NO_LEGAL_ORDER:{route.origin}->{target}")
    u = _send(runtime, session, steps, uid, route, op, target)
    if u.get("destination") != target and u.get("province") != target:
        raise ValueError("ROUTE_ORDER_NOT_OBSERVED_NO_RESEND")


def summary(session, *, full=False):
    result = {}
    for uid, r in getattr(session, "_land_routes", {}).items():
        result[uid] = {"from": r.origin, "next": r.path[0], "end": r.path[-1], "remaining": len(r.path)}
        if full:
            result[uid].update(path=list(r.path), reclaim_on_arrival=r.reclaim,
                               mode="auto" if r.auto else "move", min_org_pct=r.min_org)
    return result


def _prepare(session, params):
    state = session.state
    action = params.get("route_action", "start")
    fields = {"route_action", "units", "army_index"}
    if action in ("start", "append"):
        fields.add("waypoints")
    if action == "start":
        fields.update(("mode", "min_org_pct", "reclaim_on_arrival"))
    if action not in ("start", "append", "cancel", "status") or set(params) - fields:
        raise ValueError("ROUTE_INVALID_OR_MIXED_ARGUMENTS")
    current = getattr(session, "_land_routes", {})
    if action == "status" and not ("units" in params or "army_index" in params):
        return action, dict(current)
    ids = _select(state, params)
    if action == "start":
        if any(uid in current for uid in ids):
            raise ValueError("ROUTE_ALREADY_ACTIVE_USE_APPEND_OR_CANCEL")
        if len(ids) + len(current) > 24:
            raise ValueError("ROUTE_MAX_24_ACTIVE_DIVISIONS")
    elif any(uid not in current for uid in ids):
        raise ValueError("ROUTE_NOT_ACTIVE")
    if action in ("status", "cancel"):
        return action, {uid: current[uid] for uid in ids}
    mode = params.get("mode", "auto")
    org = params.get("min_org_pct", 30)
    reclaim = params.get("reclaim_on_arrival", False)
    if (mode not in ("auto", "move") or type(org) not in (float, int) or not 0 <= org <= 100
            or type(reclaim) is not bool):
        raise ValueError("ROUTE_INVALID_MODE_OR_LIMIT")
    identity = _identity(state)
    if (state.get("map") or {}).get("own_country_id") != identity[2]:
        raise ValueError("ROUTE_MAP_COUNTRY_MISMATCH")
    proposed = {}
    for uid in ids:
        if action == "append":
            r = current[uid]
            _check(state, uid, r)
        else:
            u = _unit(state, uid)
            _ready(u, org)
            _standing(u, u["province"])
            r = Route(identity, _army(state, u).get("id"), u["province"], (), mode == "auto", (), org, reclaim)
        proposed[uid] = r
    origins = {uid: r.path[-1] if r.path else r.origin for uid, r in proposed.items()}
    waypoints = params.get("waypoints")
    paths = expand_paths(state, origins, waypoints)
    for uid, r in proposed.items():
        path = r.path + tuple(paths[uid])
        if len(path) > 128:
            raise ValueError("ROUTE_TOO_LONG")
        # Label occurrences, not province IDs. Appending an attack through the
        # same province must never upgrade an earlier transit leg to an assault.
        goals = iter(waypoints)
        goal = next(goals)
        if goal == origins[uid]:
            goal = next(goals, None)
        attacks = list(r.attack_steps)
        for tile in paths[uid]:
            attacks.append(r.auto and tile == goal)
            if tile == goal:
                goal = next(goals, None)
        proposed[uid] = replace(r, path=path, attack_steps=tuple(attacks))
    return action, proposed


def run(runtime, params, dry_run):
    """Register routes after confirming each first leg. Never advance time here."""
    session = runtime.session
    result = {"macro": "tactical_strike_or_exploit", "dry_run": dry_run, "ok": False}
    try:
        action, proposed = _prepare(session, params)
    except ValueError as exc:
        return dict(result, error=str(exc))
    result.update(route_action=action, paths={uid: list(r.path) for uid, r in proposed.items()})
    if action == "status":
        return dict(result, ok=True, routes={k: v for k, v in summary(session, full=True).items() if k in proposed})
    if action == "start":
        result["assigned_to_plan"] = [
            uid for uid in proposed if _planned(_army(session.state, _unit(session.state, uid)), uid)
        ]
    if dry_run:
        return dict(result, ok=True, planned_steps=[
            {"unit": uid, "from": r.origin, "path": list(r.path), "native_checks": "at_dispatch"}
            for uid, r in proposed.items()
        ])
    if not hasattr(session, "_land_routes"):
        session._land_routes = {}
    steps = []
    for uid, route in proposed.items():
        if action == "cancel":
            del session._land_routes[uid]
        elif route.path:
            if action == "start":
                try:
                    _issue(runtime, session, steps, uid, route)
                except (ValueError, OSError, TimeoutError) as exc:
                    result.update(error=str(exc), failed_unit=uid, no_resend=True)
                    break
            session._land_routes[uid] = route
    result["executed_steps"] = [runtime._compact_step_entry(s) for s in steps]
    result["routes"] = summary(session)
    result["ok"] = "error" not in result
    return result


def _arrive(runtime, session, steps, uid, route, after_wait):
    """A new destination is never ours to cancel outside the actual arrival tick."""
    u = _check(session.state, uid, route)
    goal = route.path[0]
    if u["province"] == route.origin and u["destination"] == goal:
        if (u.get("action") or {}).get("code") not in (1, 2, 4, 5):
            raise ValueError("ROUTE_UNEXPECTED_MOVEMENT")
        return route
    if u["province"] != goal:
        raise ValueError("ROUTE_INTERRUPTED_OR_DIVERTED")
    if u["destination"]:
        cancel = u.get("cancel") or {}
        _ready(u, route.min_org)
        if not (after_wait and route.reclaim and _planned(_army(session.state, u), uid)
                and (u.get("action") or {}).get("code") == 4
                and cancel.get("available") is True and cancel.get("legal") is True):
            raise ValueError("ROUTE_NEW_ORDER_PRESERVED")
        u = _send(runtime, session, steps, uid, route, "military.cancel")
    _standing(u, goal)
    if len(route.path) == 1:
        return None
    following = replace(route, origin=goal, path=route.path[1:], attack_steps=route.attack_steps[1:])
    _issue(runtime, session, steps, uid, following)
    return following


def reconcile(runtime, session, steps, *, after_wait):
    """Consume only confirmed arrivals. Disarm an ambiguous leg before any I/O."""
    routes = session._land_routes
    events = runtime._last_wait_meta.setdefault("route_events", [])
    for uid in list(routes):
        route = routes.pop(uid)
        try:
            following = _arrive(runtime, session, steps, uid, route, after_wait)
        except (ValueError, OSError, TimeoutError) as exc:
            events.append({"unit": uid, "target": route.path[0], "blocked": str(exc)})
            if str(exc) == "ROUTE_WORLD_CHANGED":
                routes.clear()
            return "ROUTE_BLOCKED"
        if following is not None:
            routes[uid] = following
        else:
            events.append({"unit": uid, "arrived": route.path[0]})
    return None


def wait_limit(session, hours):
    """ETA schedules the next observation only. Slow down near a waypoint."""
    for uid, route in session._land_routes.items():
        u = _unit(session.state, uid)
        move = u.get("movement") or {}
        eta = move.get("nominal_segment_hours")
        if move.get("available") is not True or type(eta) is not int or move.get("next_province") != route.path[0]:
            eta = 1
        hours = min(hours, max(1, min(12, eta // 2)))
    return hours

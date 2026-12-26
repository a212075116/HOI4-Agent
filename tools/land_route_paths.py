"""Expand ordered waypoints using only the public runtime land graph."""

from collections import deque

from map_and_tree_intel import _parse_runtime_map


def _province_id(value):
    return type(value) is int and 1 <= value <= 100000


def _country_id(value):
    return type(value) is int and 1 <= value <= 4096


def _segment(provinces, own, start, goal, later):
    """Shortest directed path, excluding start. Only a named goal may be foreign."""
    previous = {start: None}
    queue = deque([start])
    while queue:
        current = queue.popleft()
        edges = provinces[current].get("e")
        if not isinstance(edges, list):
            continue
        neighbors = sorted(
            edge[0] for edge in edges
            if isinstance(edge, (list, tuple)) and len(edge) >= 2
            and _province_id(edge[0]) and type(edge[1]) is int and 0 <= edge[1] < 4
        )
        for target in neighbors:
            if target in previous or target not in provinces:
                continue
            if target == goal:
                path = [goal]
                while current != start:
                    path.append(current)
                    current = previous[current]
                return path[::-1]
            if target not in later and provinces[target]["c"] == own:
                previous[target] = current
                queue.append(target)
    raise ValueError(f"ROUTE_NO_SAFE_PATH:{start}->{goal}")


def expand_paths(state, origins: dict[str, int], waypoints: list[int]) -> dict[str, list[int]]:
    """Return independent lists of future adjacent targets. No game actions or disk I/O."""
    if not isinstance(waypoints, list) or not 1 <= len(waypoints) <= 32 or not all(map(_province_id, waypoints)):
        raise ValueError("ROUTE_INVALID_WAYPOINTS:1..32 province IDs required")
    if any(a == b for a, b in zip(waypoints, waypoints[1:])):
        raise ValueError("ROUTE_DUPLICATE_WAYPOINT:consecutive targets")
    if not isinstance(origins, dict) or not origins or not all(map(_province_id, origins.values())):
        raise ValueError("ROUTE_INVALID_ORIGINS:province IDs required")
    try:
        graph = _parse_runtime_map(state)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("ROUTE_MAP_INVALID:public land graph") from exc
    if not graph or not graph["provinces"] or not _country_id(state["map"].get("own_country_id")):
        raise ValueError("ROUTE_MAP_UNAVAILABLE:public land graph required")
    own = graph["own_cid"]
    provinces = {
        pid: row for pid, row in graph["provinces"].items()
        if _province_id(pid) and _country_id(row.get("o")) and _country_id(row.get("c"))
    }
    for pid in (*origins.values(), *waypoints):
        if pid not in provinces:
            raise ValueError(f"ROUTE_INVALID_LAND_PROVINCE:{pid}")

    # Once divisions meet at the first waypoint, all remaining legs are shared.
    segments = {}
    paths = {}
    for unit, start in origins.items():
        path = []
        for index, goal in enumerate(waypoints):
            if start == goal:
                continue
            key = start, index
            if key not in segments:
                segments[key] = _segment(provinces, own, start, goal, set(waypoints[index + 1:]))
            path.extend(segments[key])
            if len(path) > 128:
                raise ValueError(f"ROUTE_TOO_LONG:{unit}:128 steps maximum")
            start = goal
        paths[unit] = path
    return paths

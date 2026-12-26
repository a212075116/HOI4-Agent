"""Offline route expansion tests with public, directed province graphs."""

import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))

from land_route_paths import expand_paths


def _state(adjacency, overrides=None):
    rows = [
        {"id": pid, "o": 1, "c": 1, "e": [[target, 0] for target in targets],
         **(overrides or {}).get(pid, {})}
        for pid, targets in adjacency.items()
    ]
    return {"map": {"available": True, "own_country_id": 1,
                    "terrains": ["plains", "lake"], "provinces": rows}}


class LandRoutePathsTests(unittest.TestCase):
    def test_scattered_origins_share_waypoints_without_sharing_lists(self):
        state = _state({1: [2], 2: [3], 3: [4], 4: []}, {4: {"c": 2, "o": 2}})
        before = copy.deepcopy(state)
        result = expand_paths(state, {"a": 1, "b": 2, "c": 1}, [2, 4])
        self.assertEqual(result, {"a": [2, 3, 4], "b": [3, 4], "c": [2, 3, 4]})
        self.assertIsNot(result["a"], result["c"])
        self.assertEqual(state, before)
        self.assertEqual(expand_paths(state, {"b": 2}, [2]), {"b": []})

    def test_shortest_route_breaks_ties_by_province_id(self):
        state = _state({1: [4, 3, 2], 2: [5], 3: [6], 4: [6], 5: [6], 6: []})
        self.assertEqual(expand_paths(state, {"u": 1}, [6]), {"u": [3, 6]})
        state["map"]["provinces"][0]["e"].reverse()
        self.assertEqual(expand_paths(state, {"u": 1}, [6]), {"u": [3, 6]})

    def test_later_waypoint_cannot_be_taken_early_but_backtracking_is_valid(self):
        state = _state({1: [2, 3], 2: [4], 3: [4], 4: [2]})
        self.assertEqual(expand_paths(state, {"u": 1}, [4, 2, 4]), {"u": [3, 4, 2, 4]})
        with self.assertRaisesRegex(ValueError, "ROUTE_NO_SAFE_PATH"):
            expand_paths(_state({1: [2], 2: [3], 3: [2]}), {"u": 1}, [3, 2])

    def test_only_named_foreign_targets_and_owned_controlled_transit(self):
        state = _state({1: [2], 2: [3], 3: []}, {2: {"c": 2}, 3: {"c": 3}})
        with self.assertRaisesRegex(ValueError, "ROUTE_NO_SAFE_PATH"):
            expand_paths(state, {"u": 1}, [3])
        self.assertEqual(expand_paths(state, {"u": 1}, [2, 3]), {"u": [2, 3]})
        state["map"]["provinces"][1].update(o=2, c=1)
        self.assertEqual(expand_paths(state, {"u": 1}, [3]), {"u": [2, 3]})

    def test_unknown_ownership_lakes_and_invalid_edges_are_excluded(self):
        for row in ({"o": 0}, {"c": None}, {"c": True}, {"t": 1}, {"kind": "lake"},
                    {"e": [[3, 4], [3, -1], [3, True], [3], ["3", 0]]}):
            with self.subTest(row=row), self.assertRaisesRegex(ValueError, "ROUTE_NO_SAFE_PATH"):
                expand_paths(_state({1: [2], 2: [3], 3: []}, {2: row}), {"u": 1}, [3])
        state = _state({1: [2], 2: []}, {2: {"t": 1}})
        with self.assertRaisesRegex(ValueError, "ROUTE_INVALID_LAND_PROVINCE"):
            expand_paths(state, {"u": 1}, [2])

    def test_edges_are_directed_and_support_kinds_zero_to_three(self):
        for kind in range(4):
            state = _state({1: [], 2: []}, {1: {"e": [[2, kind]]}})
            self.assertEqual(expand_paths(state, {"u": 1}, [2]), {"u": [2]})
            with self.assertRaisesRegex(ValueError, "ROUTE_NO_SAFE_PATH"):
                expand_paths(state, {"u": 2}, [1])

    def test_invalid_input_is_not_silently_ignored(self):
        state = _state({1: [2], 2: [1]})
        for route in ([], [0], [True], [2.0], ["2"], [100001], [2, 2], [2, 1] * 17):
            with self.subTest(route=route), self.assertRaisesRegex(ValueError, "^ROUTE_"):
                expand_paths(state, {"u": 1}, route)
        self.assertEqual(len(expand_paths(state, {"u": 1}, [2, 1] * 16)["u"]), 32)
        for origins in ({}, {"u": False}, {"u": 1, "v": 9}):
            with self.subTest(origins=origins), self.assertRaisesRegex(ValueError, "^ROUTE_"):
                expand_paths(state, origins, [2])

    def test_missing_map_stops_planning(self):
        for state in (None, {}, {"map": {"available": False}}, _state({})):
            with self.assertRaisesRegex(ValueError, "ROUTE_MAP_UNAVAILABLE"):
                expand_paths(state, {"u": 1}, [2])

    def test_full_length_bound_including_expanded_legs(self):
        state = _state({i: [i + 1] for i in range(1, 131)})
        self.assertEqual(expand_paths(state, {"u": 1}, [12, 129])["u"], list(range(2, 130)))
        with self.assertRaisesRegex(ValueError, "ROUTE_TOO_LONG"):
            expand_paths(state, {"u": 1}, [12, 130])


if __name__ == "__main__":
    unittest.main()

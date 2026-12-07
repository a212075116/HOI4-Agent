"""Offline unit tests for tools/theater_map.py and tools/mcp_macros.py (unittest + pytest compatible)."""

import copy
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
TOOLS_DIR = ROOT / "tools"
TESTS_DIR = Path(__file__).resolve().parent
for p in (TOOLS_DIR, TESTS_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import mcp_macros  # noqa: E402
import theater_map  # noqa: E402

ZERO_REF = "0000000000000000"


def _base_state(*, at_war=False, own_tag="ITA", own_cid=1):
    return {
        "snapshot": {
            "session": {"id": "1-0000000000000001"},
            "world": {"incarnation": 1},
            "action_revision": 10,
            "state": {
                "player_country": {"id": own_cid, "tag": own_tag},
                "date": {"raw": 100, "year": 1936, "month": 2, "day": 1, "hour": 1},
            },
            "capabilities": {
                "actions": {"available": True, "allowed": ["military.frontline_options", "military.frontline_create"]},
                "military": {"available": True},
                "events": {"available": True},
            },
        },
        "localization": {"entries": {}},
        "politics": {
            "diplomacy": {
                "targets": [
                    {"country_id": 2, "tag": "FRA", "at_war": at_war},
                    {"country_id": 3, "tag": "ETH", "at_war": at_war},
                    {"country_id": 4, "tag": "SWI", "at_war": False},
                ],
                "war_opponents": (
                    [{"country_id": 2, "tag": "FRA"}, {"country_id": 3, "tag": "ETH"}]
                    if at_war else []
                ),
            }
        },
        "military": {
            "available": True,
            "war_context": {"at_war": at_war},
            "armies": {
                "available": True,
                "capability_catalog_version": 1,
                "catalog_complete": True,
                "supported_actions": [
                    "military.army_group_create",
                    "military.army_group_assign",
                    "military.army_group_leader_assign",
                    "military.army_leader_options",
                    "military.army_leader_assign",
                    "military.area_defense_create",
                    "military.frontline_options",
                    "military.frontline_create",
                ],
                "targets": [],
            },
            "army_groups": {"available": True, "targets": []},
            "commanders": {"available": True, "targets": []},
            "units": [],
        },
        "events": {
            "available": True,
            "popups_available": True,
            "dismiss_popup_available": True,
            "popups": [],
        },
        "map": {"available": False, "provinces": []},
    }


class _MockRuntime:
    def __init__(self, state, handler=None):
        self.session = type("Sess", (), {"state": state})()
        self.calls = []
        self._handler = handler

    def execute_action(self, operation, parameter=0, secondary=0, **extra):
        self.calls.append((operation, parameter, secondary, extra))
        if self._handler is not None:
            return self._handler(self.session.state, operation, parameter, secondary, extra)
        return {"status": "ok", "code": "OK"}


class TheaterMapTests(unittest.TestCase):
    def test_load_province_coords_from_temp_unitstacks_and_real_game_north_south(self):
        with tempfile.TemporaryDirectory() as td:
            map_dir = Path(td) / "map"
            map_dir.mkdir(parents=True)
            (map_dir / "unitstacks.txt").write_text(
                "\n".join([
                    "2;0;3429.00;9.85;1699.00;0.00;0.30",
                    "2;1;9999.00;1.00;9999.00;0.00;0.30",  # duplicate province_id -> ignored
                    "bad;line",
                    "6521;0;3010.00;9.70;1568.00;0.00;0.22",
                ]),
                encoding="utf-8",
            )
            theater_map.load_province_coords.cache_clear()
            loaded = theater_map.load_province_coords(td)
            self.assertEqual(loaded[2], (3429.0, 1699.0))
            self.assertEqual(loaded[6521], (3010.0, 1568.0))

        real_unitstacks = ROOT.parent / "map" / "unitstacks.txt"
        if real_unitstacks.is_file():
            theater_map.load_province_coords.cache_clear()
            real_coords = theater_map.load_province_coords(str(ROOT.parent))
            # Verify HOI4 z-axis points North: Berlin (6521) > Munich (692); Milan (3780) > Rome (9904)
            self.assertGreater(real_coords[6521][1], real_coords[692][1])
            self.assertGreater(real_coords[3780][1], real_coords[9904][1])
            # Verify HOI4 x-axis points East: Milan (3780) < Naples (819)
            self.assertLess(real_coords[3780][0], real_coords[819][0])

    def test_orientation_symbols_and_quadrant_imbalance_warning(self):
        st = _base_state(at_war=True, own_tag="TST", own_cid=1)
        st["localization"]["entries"] = {"STATE_10": "Northland", "STATE_11": "Southcoast"}
        # Build a cross-shaped homeland + North/East enemy borders:
        # 10 (North border, unguarded -> '!'), 11 (Center capital -> '*'),
        # 12 (West port, unguarded -> 'P'), 13 (East border with Army 1 & 2 -> 'M'),
        # 14 (South port en-route -> 'R'), 15 (South guarded port -> 'p'),
        # 16 (Fallback -> 'F'), 17 (Area def -> 'D'),
        # 20 (North enemy -> 'E'), 21 (East enemy -> 'E')
        st["map"] = {
            "available": True,
            "own_country_id": 1,
            "own_tag": "TST",
            "capital_state_id": 10,
            "countries": {"1": "TST", "2": "FRA", "4": "SWI"},
            "provinces": [
                {"id": 10, "s": 10, "o": 1, "c": 1, "vp": 1, "e": [[11, 0], [20, 0]]},
                {"id": 11, "s": 10, "o": 1, "c": 1, "vp": 30, "e": [[10, 0], [12, 0], [13, 0], [14, 0], [16, 0], [17, 0]]},
                {"id": 12, "s": 11, "o": 1, "c": 1, "vp": 5, "coast": True, "port": True, "e": [[11, 0]]},
                {"id": 13, "s": 10, "o": 1, "c": 1, "vp": 1, "e": [[11, 0], [21, 0]]},
                {"id": 14, "s": 11, "o": 1, "c": 1, "vp": 3, "coast": True, "port": True, "e": [[11, 0], [15, 0]]},
                {"id": 15, "s": 11, "o": 1, "c": 1, "vp": 3, "coast": True, "port": True, "e": [[14, 0]]},
                {"id": 16, "s": 11, "o": 1, "c": 1, "vp": 0, "e": [[11, 0]]},
                {"id": 17, "s": 12, "o": 1, "c": 1, "vp": 0, "e": [[11, 0]]},
                {"id": 20, "s": 90, "o": 2, "c": 2, "vp": 1, "e": [[10, 0]]},
                {"id": 21, "s": 91, "o": 2, "c": 2, "vp": 1, "e": [[13, 0]]},
            ],
        }
        st["military"]["armies"]["targets"] = [
            {
                "index": 1,
                "id": "a1",
                "members": ["0000000000000001"],
                "battle_plan_tree": {"available": True, "orders": [{"id": 1, "native_type": 2, "auxiliary": False, "provinces": [13], "assigned_units": ["0000000000000001"]}]},
            },
            {
                "index": 2,
                "id": "a2",
                "members": ["0000000000000002", "0000000000000003"],
                "battle_plan_tree": {
                    "available": True,
                    "orders": [
                        {"id": 2, "native_type": 2, "auxiliary": False, "provinces": [13], "assigned_units": ["0000000000000002"]},
                        {"id": 3, "native_type": 2, "auxiliary": False, "fallback": True, "provinces": [16]},
                    ],
                },
            },
            {
                "index": 3,
                "id": "a3",
                "members": [],
                "battle_plan_tree": {"available": True, "orders": [{"id": 4, "native_type": 5, "target_states": [12], "settings_mask": 6}]},
            },
        ]
        st["military"]["units"] = [
            {"id": "0000000000000001", "province": 13, "destination": 0},
            {"id": "0000000000000002", "province": 13, "destination": 0},
            {"id": "0000000000000003", "province": 13, "destination": 0},
            {"id": "0000000000000004", "province": 16, "destination": 14},  # en route to port 14
            {"id": "0000000000000005", "province": 15, "destination": 0},   # guarding port 15
        ]
        coords = {
            20: (50.0, 100.0),  # Far North enemy -> row 0
            10: (50.0, 80.0),   # North own unguarded -> '!'
            11: (50.0, 50.0),   # Center capital -> '*'
            12: (0.0, 50.0),    # Far West port -> col 0, 'P'
            13: (85.0, 50.0),   # East manned by Army 1+2 -> 'M'
            21: (100.0, 50.0),  # Far East enemy -> col width-1, 'E'
            16: (35.0, 35.0),   # Fallback -> 'F'
            17: (65.0, 35.0),   # Area-def -> 'D'
            14: (45.0, 10.0),   # En-route port -> 'R'
            15: (55.0, 0.0),    # Far South guarded port -> row height-1, 'p'
        }

        res = theater_map.build_theater_map(st, scope="auto", width=25, height=11, coords_override=coords)
        self.assertTrue(res["available"])
        grid = res["grid_lines"]
        self.assertEqual(len(grid), 11)
        self.assertTrue(all(len(row) == 25 for row in grid))
        # North enemy (20) at top row, South port (15) at bottom row
        self.assertIn("E", grid[0])
        self.assertIn("p", grid[-1])
        # West port (12) at col 0, East enemy (21) at col -1
        self.assertEqual(grid[5][0], "P")
        self.assertEqual(grid[5][-1], "E")
        joined = "\n".join(grid)
        for sym in ("!", "M", "P", "R", "p", "F", "D", "*", "E"):
            self.assertIn(sym, joined)

        # North has 1 enemy border tile with 0 divisions while East has 3 divisions!
        q = res["quadrants"]
        self.assertEqual(q["North"]["enemy_border_provinces"], 1)
        self.assertEqual(q["North"]["own_divisions"], 0)
        self.assertEqual(q["East"]["own_divisions"], 3)
        self.assertIn("North has 1 enemy border tiles with 0 divisions while East has 3 divisions", res["warnings"])

        md = theater_map.render_theater_map_markdown(res)
        self.assertIn("[N↑ S↓ W← E→]", md)
        self.assertIn("| North |", md)
        self.assertIn("Legend:", md)

    def test_overseas_separation_in_auto_homeland_vs_war_and_all(self):
        st = _base_state(at_war=True, own_tag="ITA", own_cid=1)
        st["localization"]["entries"] = {
            "STATE_1": "Lazio",
            "STATE_2": "Lombardy",
            "STATE_3": "Tripolitania",
            "STATE_4": "Eritrea",
        }
        st["map"] = {
            "available": True,
            "own_country_id": 1,
            "own_tag": "ITA",
            "capital_state_id": 1,
            "countries": {"1": "ITA", "3": "ETH"},
            "provinces": [
                # Mainland Italy cluster
                {"id": 101, "s": 2, "o": 1, "c": 1, "vp": 15, "e": [[102, 0]]},
                {"id": 102, "s": 1, "o": 1, "c": 1, "vp": 30, "e": [[101, 0], [103, 0]]},
                {"id": 103, "s": 1, "o": 1, "c": 1, "vp": 5, "coast": True, "port": True, "e": [[102, 0]]},
                # Libya enclave
                {"id": 201, "s": 3, "o": 1, "c": 1, "vp": 5, "coast": True, "port": True, "e": []},
                # East Africa enclave bordering ETH (3)
                {"id": 301, "s": 4, "o": 1, "c": 1, "vp": 2, "e": [[302, 0], [401, 0]]},
                {"id": 302, "s": 4, "o": 1, "c": 1, "vp": 1, "e": [[301, 0]]},
                {"id": 401, "s": 99, "o": 3, "c": 3, "vp": 10, "e": [[301, 0]]},
            ],
        }
        st["military"]["units"] = [{"id": "0000000000000010", "province": 301, "destination": 0}]
        coords = {
            101: (2952.0, 1425.0),
            102: (3006.0, 1360.0),
            103: (3030.0, 1341.0),
            201: (3010.0, 1185.0),
            301: (3410.0, 890.0),
            302: (3430.0, 860.0),
            401: (3406.0, 793.0),
        }

        auto_map = theater_map.build_theater_map(st, scope="auto", width=32, height=12, coords_override=coords)
        self.assertTrue(auto_map["available"])
        self.assertEqual(auto_map["main_theater"]["own_provinces"], 3)
        self.assertEqual(len(auto_map["overseas_theaters"]), 2)
        self.assertEqual(auto_map["quadrants"]["Overseas"]["own_provinces"], 3)
        self.assertEqual(auto_map["quadrants"]["Overseas"]["own_divisions"], 1)
        # Main bounds stay tight around mainland Italy rather than stretching down to East Africa
        self.assertGreaterEqual(auto_map["bounds"]["min_z"], 1300.0)

        war_map = theater_map.build_theater_map(st, scope="war", width=32, height=12, coords_override=coords)
        self.assertLess(war_map["bounds"]["max_z"], 1000.0)
        self.assertIn("E", "\n".join(war_map["grid_lines"]))

        all_map = theater_map.build_theater_map(st, scope="all", width=32, height=12, coords_override=coords)
        self.assertEqual(all_map["main_theater"]["own_provinces"], 6)
        self.assertEqual(all_map["overseas_theaters"], [])


class McpMacrosTests(unittest.TestCase):
    def test_organize_command_hierarchy_dry_run_and_execute_no_duplicate_leaders(self):
        st = _base_state(at_war=False, own_tag="GER", own_cid=1)
        st["military"]["armies"]["targets"] = [
            {"index": 1, "id": "a1", "members": ["u1"], "eligible": True, "leader_ref": ZERO_REF, "parent_army_group_index": 0, "parent_army_group_ref": ZERO_REF},
            {"index": 2, "id": "a2", "members": ["u2"], "eligible": True, "leader_ref": ZERO_REF, "parent_army_group_index": 0, "parent_army_group_ref": ZERO_REF},
        ]
        st["military"]["commanders"]["targets"] = [
            {"index": 10, "leader": {"id": "fm_sick", "name": "Sick FM", "rank_code": 2, "assigned_army_ref": ZERO_REF, "cooldown_status": "no_cooldown", "is_sick": True, "skill": 5}},
            {"index": 11, "leader": {"id": "fm_ok", "name": "Rundstedt", "rank_code": 2, "assigned_army_ref": ZERO_REF, "cooldown_status": "no_cooldown", "is_sick": False, "skill": 4, "max_armies": 5}},
        ]

        # Dry run must not mutate state or call execute_action
        rt_dry = _MockRuntime(copy.deepcopy(st))
        dry_res = mcp_macros.run_macro(rt_dry, "organize_command_hierarchy", dry_run=True)
        self.assertTrue(dry_res["dry_run"])
        self.assertTrue(dry_res["ok"])
        self.assertEqual(rt_dry.calls, [])
        ops = [s["operation"] for s in dry_res["planned_steps"]]
        self.assertIn("military.army_group_create", ops)
        self.assertIn("military.army_group_assign", ops)
        self.assertIn("military.army_group_leader_assign", ops)
        self.assertIn("military.army_leader_options", ops)

        # Live execution mock mutates state properly and serves army_leader_options per army
        def _handler(cur_st, op, param, sec, extra):
            mil = cur_st["military"]
            if op == "military.army_group_create":
                mil["army_groups"]["targets"].append({"index": 1, "id": "g1", "leader_ref": ZERO_REF, "army_count": 1, "army_indices": [param]})
                for a in mil["armies"]["targets"]:
                    if a["index"] == param:
                        a["parent_army_group_index"] = 1
                        a["parent_army_group_ref"] = "g1"
            elif op == "military.army_group_assign":
                for g in mil["army_groups"]["targets"]:
                    if g["index"] == sec:
                        g["army_count"] += 1
                        g["army_indices"].append(param)
                for a in mil["armies"]["targets"]:
                    if a["index"] == param:
                        a["parent_army_group_index"] = sec
                        a["parent_army_group_ref"] = "g1"
            elif op == "military.army_group_leader_assign":
                cmdr = next(c for c in mil["commanders"]["targets"] if c["index"] == sec)
                cmdr["leader"]["assigned_army_ref"] = "g1"
                for g in mil["army_groups"]["targets"]:
                    if g["index"] == param:
                        g["leader_ref"] = cmdr["leader"]["id"]
            elif op == "military.army_leader_options":
                cur_st["army_leader_options"] = {
                    "army_index": param,
                    "candidates": [
                        # Busy general (already assigned) -> must be skipped
                        {"index": 1, "leader": {"id": "g_busy", "name": "Busy", "rank_code": 1, "skill": 6, "assigned_army_ref": "other_army", "cooldown_status": "no_cooldown", "is_sick": False}},
                        # Cooling down general -> must be skipped
                        {"index": 2, "leader": {"id": "g_cd", "name": "Cooldown", "rank_code": 1, "skill": 5, "assigned_army_ref": ZERO_REF, "cooldown_status": "in_cooldown", "is_sick": False}},
                        # Sick general -> must be skipped
                        {"index": 3, "leader": {"id": "g_sick", "name": "Sick", "rank_code": 1, "skill": 5, "assigned_army_ref": ZERO_REF, "cooldown_status": "no_cooldown", "is_sick": True}},
                        # Valid high-skill general (even if mock doesn't flip assigned_army_ref immediately, macro tracks used_leaders)
                        {"index": 4, "leader": {"id": "g_best", "name": "Guderian", "rank_code": 1, "skill": 4, "assigned_army_ref": ZERO_REF, "cooldown_status": "no_cooldown", "is_sick": False}},
                        {"index": 5, "leader": {"id": "g_next", "name": "Manstein", "rank_code": 1, "skill": 3, "assigned_army_ref": ZERO_REF, "cooldown_status": "no_cooldown", "is_sick": False}},
                    ],
                }
            elif op == "military.army_leader_assign":
                cands = cur_st["army_leader_options"]["candidates"]
                picked = next(c for c in cands if c["index"] == sec)
                for a in mil["armies"]["targets"]:
                    if a["index"] == param:
                        a["leader_ref"] = picked["leader"]["id"]
            return {"status": "ok", "code": "OK"}

        rt = _MockRuntime(copy.deepcopy(st), handler=_handler)
        res = mcp_macros.run_macro(rt, "organize_command_hierarchy", dry_run=False)
        self.assertTrue(res["ok"])
        self.assertFalse(res["dry_run"])
        # Army 1 got Guderian (cand 4) and Army 2 got Manstein (cand 5), never duplicating Guderian!
        assigns = [(p, s) for op, p, s, _ in rt.calls if op == "military.army_leader_assign"]
        self.assertEqual(assigns, [(1, 4), (2, 5)])
        grp_leaders = [(p, s) for op, p, s, _ in rt.calls if op == "military.army_group_leader_assign"]
        self.assertEqual(grp_leaders, [(1, 11)])

    def test_garrison_unguarded_ports_guards_and_execution(self):
        st = _base_state(at_war=True, own_tag="ITA", own_cid=1)
        st["map"] = {
            "available": True,
            "own_country_id": 1,
            "provinces": [
                {"id": 10, "s": 50, "c": 1, "vp": 10, "port": True},
                {"id": 11, "s": 51, "c": 1, "vp": 3, "port": True},
                {"id": 12, "s": 52, "c": 1, "vp": 2, "port": True},  # en-route -> excluded
            ],
        }
        st["military"]["units"] = [{"id": "u_move", "province": 10, "destination": 12}]  # 10 has present=1, 12 has incoming=1, 11 is unguarded
        st["military"]["armies"]["targets"] = [
            {"index": 1, "id": "a1", "members": ["u1"], "frontline_roots": {"orders": [{"id": 9, "provinces": [10]}]}},
            {"index": 2, "id": "a2", "members": ["u2"], "frontline_roots": {"orders": []}},
        ]

        rt = _MockRuntime(copy.deepcopy(st))
        # Missing army_index -> error + candidate non-frontline army list [2]
        err_res = mcp_macros.run_macro(rt, "garrison_unguarded_ports", params={})
        self.assertFalse(err_res["ok"])
        self.assertEqual(err_res["error"], "ARMY_INDEX_REQUIRED")
        self.assertEqual([a["index"] for a in err_res["candidate_armies"]], [2])

        # Passing frontline army 1 -> refused
        refuse_res = mcp_macros.run_macro(rt, "garrison_unguarded_ports", params={"army_index": 1})
        self.assertFalse(refuse_res["ok"])
        self.assertEqual(refuse_res["error"], "ARMY_HAS_ACTIVE_FRONTLINE")
        self.assertEqual(rt.calls, [])

        # Passing garrison army 2 -> dry_run and live execution target state [51] only
        dry_res = mcp_macros.run_macro(rt, "garrison_unguarded_ports", params={"army_index": 2, "max_states": 4}, dry_run=True)
        self.assertTrue(dry_res["ok"])
        self.assertEqual(dry_res["planned_steps"][0]["states"], [51])
        self.assertEqual(rt.calls, [])

        exec_res = mcp_macros.run_macro(rt, "garrison_unguarded_ports", params={"army_index": 2, "max_states": 4}, dry_run=False)
        self.assertTrue(exec_res["ok"])
        self.assertEqual(rt.calls, [("military.area_defense_create", 2, 6, {"states": [51]})])

        # Pre-war / peacetime alignment with theater_map: 4 unguarded ports in map -> macro finds all 4 states
        st_peace = _base_state(at_war=False, own_tag="CHI", own_cid=1)
        st_peace["map"] = {
            "available": True,
            "own_country_id": 1,
            "provinces": [
                {"id": 100, "s": 608, "c": 1, "vp": 10, "port": True},
                {"id": 101, "s": 597, "c": 1, "vp": 5, "port": True},
                {"id": 102, "s": 613, "c": 1, "vp": 20, "port": True},
                {"id": 103, "s": 592, "c": 1, "vp": 15, "port": True},
            ],
        }
        st_peace["military"]["armies"]["targets"] = [
            {"index": 2, "id": "a2", "members": ["u2"], "frontline_roots": {"orders": []}},
        ]
        rt_peace = _MockRuntime(st_peace)
        peace_dry = mcp_macros.run_macro(rt_peace, "garrison_unguarded_ports", params={"army_index": 2, "max_states": 4}, dry_run=True)
        self.assertTrue(peace_dry["ok"])
        self.assertEqual(peace_dry["planned_steps"][0]["states"], [613, 592, 608, 597])

    def test_cover_wartime_frontlines_filters_neutral_and_spreads_armies(self):
        st = _base_state(at_war=True, own_tag="GER", own_cid=1)
        st["military"]["armies"]["targets"] = [
            {"index": 1, "id": "a1", "members": ["u1"], "frontline_roots": {"orders": []}},
            {"index": 2, "id": "a2", "members": ["u2"], "frontline_roots": {"orders": []}},
        ]

        def _handler(cur_st, op, param, sec, extra):
            if op == "military.frontline_options":
                cur_st["frontline_options"] = {
                    "army_index": param,
                    "can_create": True,
                    "options": [
                        # Neutral Switzerland -> MUST be filtered out!
                        {
                            "index": 1,
                            "front_ref": "f_swi",
                            "section": 0,
                            "provinces": [101, 102, 103, 104],
                            "land_adjacent_controllers": [{"country_id": 4, "edge_count": 6}],
                        },
                        # Wartime front sector A (big)
                        {
                            "index": 2,
                            "front_ref": "f_fra",
                            "section": 0,
                            "provinces": [201, 202, 203],
                            "land_adjacent_controllers": [{"country_id": 2, "edge_count": 5}],
                        },
                        # Wartime front sector B
                        {
                            "index": 3,
                            "front_ref": "f_eth",
                            "section": 0,
                            "provinces": [301, 302],
                            "land_adjacent_controllers": [{"country_id": 3, "edge_count": 3}],
                        },
                    ],
                }
            return {"status": "ok", "code": "OK"}

        rt = _MockRuntime(copy.deepcopy(st), handler=_handler)
        res = mcp_macros.run_macro(rt, "cover_wartime_frontlines", params={"army_indices": [1, 2]}, dry_run=False)
        self.assertTrue(res["ok"])
        creates = [(p, s) for op, p, s, _ in rt.calls if op == "military.frontline_create"]
        # Army 1 takes sector A (opt 2), Army 2 takes uncovered sector B (opt 3), neutral opt 1 is ignored!
        self.assertEqual(creates, [(1, 2), (2, 3)])

        # Peacetime guard
        peace_st = _base_state(at_war=False)
        peace_rt = _MockRuntime(peace_st)
        peace_res = mcp_macros.run_macro(peace_rt, "cover_wartime_frontlines", params={"army_indices": [1]})
        self.assertFalse(peace_res["ok"])
        self.assertEqual(peace_res["error"], "NOT_AT_WAR")

    def test_dismiss_non_decision_popups_dedupes_and_skips_acceptable(self):
        st = _base_state()
        st["events"]["popups"] = [
            {"id": 101, "kind": "info", "title": "Division Trained"},
            {"id": 101, "kind": "info", "title": "Division Trained"},  # duplicate
            {"id": 202, "kind": "diplomatic_offer", "title": "Non-Aggression Pact", "can_accept": True},
            {"id": 303, "kind": "news", "title": "London Treaty", "can_accept": False},
        ]

        rt = _MockRuntime(copy.deepcopy(st))
        dry = mcp_macros.run_macro(rt, "dismiss_non_decision_popups", dry_run=True)
        self.assertTrue(dry["ok"])
        self.assertEqual([s["parameter"] for s in dry["planned_steps"]], [101, 303])
        self.assertEqual(rt.calls, [])

        live = mcp_macros.run_macro(rt, "dismiss_non_decision_popups", dry_run=False)
        self.assertTrue(live["ok"])
        self.assertEqual([(op, p, s) for op, p, s, _ in rt.calls], [
            ("events.dismiss_popup", 101, 0),
            ("events.dismiss_popup", 303, 0),
        ])
        self.assertIn("kept_acceptable_diplomatic_popup:202", live["skipped_reasons"])

    def test_macro_step_result_compacts_heavy_alerts_and_overseas_islands_merge(self):
        # 1) _compact_step_result strips heavy alerts/domains from per-step receipts
        heavy = {
            "status": "ok",
            "code": "OK",
            "action_revision": 42,
            "date": {"iso": "1936-01-01 12:00"},
            "alerts": {"defense_plan_due": {"candidate_states": [{"id": i} for i in range(30)]}},
            "domains": {"military": {"units": list(range(100))}},
        }
        rec = mcp_macros._step_record("military.area_defense_create", 3, 6, result=heavy)
        self.assertEqual(rec["result"]["status"], "ok")
        self.assertEqual(rec["result"]["action_revision"], 42)
        self.assertEqual(rec["result"]["date"], "1936-01-01 12:00")
        self.assertNotIn("alerts", rec["result"])
        self.assertNotIn("domains", rec["result"])

        # 2) Disconnected island provinces sharing one overseas state_id merge into 1 entry
        st = {
            "snapshot": {"state": {"player_country": {"id": 16, "tag": "ITA"}}},
            "localization": {"entries": {"STATE_2": "Lazio", "STATE_164": "Dodecanese"}},
            "military": {"units": [], "armies": {"targets": []}, "war_context": {"at_war": False}},
            "map": {
                "available": True,
                "own_country_id": 16,
                "provinces": [
                    {"id": 1, "c": 16, "s": 2, "vp": 40, "e": [[2, 0]]},
                    {"id": 2, "c": 16, "s": 2, "vp": 5, "e": [[1, 0]]},
                    {"id": 3, "c": 16, "s": 2, "vp": 1, "e": [[2, 0]]},
                    {"id": 10007, "c": 16, "s": 164, "vp": 1, "port": True, "e": []},
                    {"id": 7003, "c": 16, "s": 164, "vp": 0, "port": True, "e": []},
                ],
            },
        }
        coords = {1: (3000.0, 1400.0), 2: (3010.0, 1400.0), 3: (3020.0, 1400.0), 10007: (3800.0, 1100.0), 7003: (3820.0, 1110.0)}
        tmap = theater_map.build_theater_map(st, scope="auto", coords_override=coords)
        dodec = [t for t in tmap["overseas_theaters"] if t["name"] == "Dodecanese"]
        self.assertEqual(len(dodec), 1)
        self.assertEqual(dodec[0]["own_provinces"], 2)

    def test_active_spatial_delivery_in_briefing_frontlines_options_alerts_and_instructions(self):
        import tempfile
        from unittest import mock
        import briefing
        import mcp_server
        import state_digest as sd

        # Construct a wartime state with North enemy border UNDEFENDED (0 divs) and East/South holding 6 divs.
        coords = {
            1: (100.0, 100.0),   # Center capital
            2: (100.0, 200.0),   # North own border (exposed to enemy 90!)
            3: (100.0, 230.0),   # North enemy 90
            4: (200.0, 100.0),   # East own interior (6 divs piled here!)
            5: (100.0, 0.0),     # South own interior
            6: (0.0, 100.0),     # West own interior
            7: (190.0, 10.0),    # Southeast own border (facing enemy 91)
            8: (210.0, 0.0),     # Southeast enemy 91
            50: (900.0, -400.0), # Overseas own enclave
        }
        state = {
            "snapshot": {
                "session": {"id": "s-map"},
                "world": {"incarnation": 1},
                "state": {
                    "date": {"raw": 60759371, "year": 1937, "month": 8, "day": 1, "hour": 12},
                    "player_country": {"id": 10, "tag": "CHI"},
                },
                "capabilities": {"actions": {"available": True, "allowed": ["time.wait", "military.frontline_create"]}},
            },
            "localization": {"entries": {"STATE_1": "Central", "STATE_2": "Shandong", "STATE_4": "Zhejiang", "STATE_50": "Overseas"}},
            "research": {"country": {"id": 10, "tag": "CHI"}, "slot_count": 2, "slots": [], "candidates": []},
            "politics": {"diplomacy": {"available": True, "targets": [{"country_id": 48, "tag": "JAP", "at_war": True}], "war_opponents": [{"country_id": 48, "tag": "JAP"}]}},
            "military": {
                "war_context": {"at_war": True, "opponents": [{"country_id": 48, "tag": "JAP"}]},
                "units": [
                    {"id": f"u{i}", "province": 4, "destination": 0, "combat": {"memberships": 0}, "army_id": "a1"}
                    for i in range(6)
                ],
                "armies": {"available": True, "targets": []},
            },
            "map": {
                "available": True,
                "own_country_id": 10,
                "provinces": [
                    {"id": 1, "c": 10, "s": 1, "vp": 30, "e": [[2, 0], [4, 0], [5, 0], [6, 0]]},
                    {"id": 2, "c": 10, "s": 2, "vp": 5, "e": [[1, 0], [3, 0]]},
                    {"id": 3, "c": 48, "s": 90, "vp": 1, "e": [[2, 0]]},
                    {"id": 4, "c": 10, "s": 4, "vp": 10, "e": [[1, 0], [7, 0]]},
                    {"id": 5, "c": 10, "s": 1, "vp": 1, "e": [[1, 0], [7, 0]]},
                    {"id": 6, "c": 10, "s": 1, "vp": 1, "e": [[1, 0]]},
                    {"id": 7, "c": 10, "s": 4, "vp": 5, "e": [[4, 0], [5, 0], [8, 0]]},
                    {"id": 8, "c": 48, "s": 91, "vp": 1, "e": [[7, 0]]},
                    {"id": 50, "c": 10, "s": 50, "vp": 1, "e": []},
                ],
            },
        }
        with mock.patch.object(theater_map, "_resolve_coords", return_value=coords):
            # 1) Compass direction tagging on frontline_options
            self.assertEqual(theater_map.classify_provinces_direction([2], state), "North")
            self.assertEqual(theater_map.classify_provinces_direction([7], state), "Southeast")
            self.assertEqual(theater_map.classify_provinces_direction([50], state), "Overseas")
            raw_opts = {
                "options": [
                    {"index": 1, "front_ref": "f1", "section": 0, "provinces": [2], "land_adjacent_controllers": [{"country_id": 48, "edge_count": 1}]},
                    {"index": 2, "front_ref": "f2", "section": 0, "provinces": [7], "land_adjacent_controllers": [{"country_id": 48, "edge_count": 1}]},
                ]
            }
            enr = sd.enrich_cached_option_payload("frontline_options", raw_opts, state)
            self.assertEqual(enr["options"][0]["compass_direction"], "North")
            self.assertEqual(enr["options"][1]["compass_direction"], "Southeast")

            # 2) Frontlines drill-down automatically embeds compact theater_map
            fl_detail = sd.extract_domain_detail(state, "military", filter_id="frontlines")
            self.assertIn("theater_map", fl_detail)
            self.assertTrue(fl_detail["theater_map"]["grid_lines"])

            # 3) Wartime digest automatically pushes spatial_imbalance alert
            dig = sd.build_digest(state, slim=True)
            self.assertIn("spatial_imbalance", dig["alerts"])
            self.assertIn("theater_map", dig["alerts"]["spatial_imbalance"]["hint"])

            # 4) Mandatory briefing (both markdown and section='summary') embeds theater_map
            with tempfile.TemporaryDirectory() as tmp:
                binfo = briefing.maybe_generate(state, tmp, force=True)
                md_text = Path(binfo["md"]).read_text(encoding="utf-8")
                self.assertIn("```text", md_text)
                self.assertIn("theater_map", md_text)
                summary_read = briefing.read_section(state, "summary")
                self.assertIn("theater_map", summary_read)
                self.assertTrue(summary_read["theater_map"]["grid_lines"])

        # 5) MCP initialize instructions advertise theater_map, hoi4_macro, hoi4_memory, delta
        rt = mcp_server.Hoi4McpRuntime()
        init_reply = mcp_server.handle_rpc_request(rt, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        instr = init_reply["result"]["instructions"]
        for tok in ("theater_map", "compass_direction", "hoi4_macro", "hoi4_memory", "detail='delta'"):
            self.assertIn(tok, instr)

    def test_apply_production_plan_decreases_before_increases_and_calculator(self):
        self.assertEqual(
            set(mcp_macros.VALID_MACROS),
            {
                "organize_command_hierarchy",
                "garrison_unguarded_ports",
                "cover_wartime_frontlines",
                "dismiss_non_decision_popups",
                "apply_production_plan",
                "prepare_border_frontline",
                "assign_air_theater",
                "tactical_strike_or_exploit",
                "resolve_peace_conference",
            },
        )

        st = _base_state()
        st["production"] = {
            "available": True,
            "military_factories": 10,
            "available_military_factories": 0,
            "lines": [
                {"line": 0, "equipment": "infantry_equipment_1", "requested_factories": 6, "active_factories": 6},
                {"line": 1, "equipment": "artillery_equipment_1", "requested_factories": 4, "active_factories": 4},
                {"line": 2, "equipment": "support_equipment_1", "requested_factories": 0, "active_factories": 0},
            ],
        }

        def _prod_handler(cur_st, op, param, sec, extra):
            self.assertEqual(op, "production.assign")
            prd = cur_st["production"]
            row = next(x for x in prd["lines"] if x["line"] == param)
            prev = row["requested_factories"]
            delta = sec - prev
            if delta > prd["available_military_factories"]:
                return {"status": "rejected", "code": "PRODUCTION_ASSIGN_INSUFFICIENT_FACTORIES"}
            row["requested_factories"] = sec
            prd["available_military_factories"] -= delta
            return {"status": "ok", "code": "OK"}

        # 1) dry_run=True with mixed line_index & equipment-name keys orders decreases first
        rt_dry = _MockRuntime(copy.deepcopy(st), handler=_prod_handler)
        dry = mcp_macros.run_macro(
            rt_dry,
            "apply_production_plan",
            params={"assignments": {"support_equipment_1": 3, 0: 2, 1: 5}},
            dry_run=True,
        )
        self.assertTrue(dry["ok"])
        self.assertEqual(rt_dry.calls, [])
        self.assertEqual(
            [(s["parameter"], s["secondary"]) for s in dry["planned_steps"]],
            [(0, 2), (1, 5), (2, 3)],
        )

        # 2) Live execution with zero free factories succeeds because (0 -> 2) runs first!
        rt_live = _MockRuntime(copy.deepcopy(st), handler=_prod_handler)
        live = mcp_macros.run_macro(
            rt_live,
            "apply_production_plan",
            params={"assignments": {"support_equipment_1": 3, "infantry_equipment_1": 2, 1: 5}},
            dry_run=False,
        )
        self.assertTrue(live["ok"])
        self.assertEqual(
            [(p, s) for _, p, s, _ in rt_live.calls],
            [(0, 2), (1, 5), (2, 3)],
        )
        self.assertEqual(rt_live.session.state["production"]["available_military_factories"], 0)

        # 3) Over-budget plan rejected before any mutation
        rt_over = _MockRuntime(copy.deepcopy(st), handler=_prod_handler)
        over = mcp_macros.run_macro(
            rt_over,
            "apply_production_plan",
            params={"assignments": {0: 8, 1: 5}},
            dry_run=False,
        )
        self.assertFalse(over["ok"])
        self.assertEqual(over["error"], "TOTAL_FACTORIES_EXCEEDED")
        self.assertEqual(rt_over.calls, [])

        # 4) use_calculator=True drives production.assign from economy_calculators
        st_calc = copy.deepcopy(st)
        st_calc["inventory"] = {
            "shortages": {
                "available": True,
                "fixed_scale": 100000,
                "entries": [
                    {"archetype": "infantry_equipment", "deficit_raw": 0, "daily_production_raw": 2700000, "daily_balance_raw": 2700000},
                    {"archetype": "support_equipment", "deficit_raw": 30000000, "daily_production_raw": 0, "daily_balance_raw": -500000},
                ],
            }
        }
        rt_calc = _MockRuntime(st_calc, handler=_prod_handler)
        dry_calc = mcp_macros.run_macro(rt_calc, "apply_production_plan", params={"use_calculator": True}, dry_run=True)
        self.assertTrue(dry_calc["ok"])
        self.assertTrue(dry_calc["planned_steps"])
        # All decreases strictly precede all increases
        deltas = [s["delta"] for s in dry_calc["planned_steps"]]
        seen_pos = False
        for d in deltas:
            if d > 0:
                seen_pos = True
            else:
                self.assertFalse(seen_pos)

        live_calc = mcp_macros.run_macro(rt_calc, "apply_production_plan", params={"use_calculator": True}, dry_run=False)
        self.assertTrue(live_calc["ok"])
        self.assertEqual(
            [(s["parameter"], s["secondary"]) for s in dry_calc["planned_steps"]],
            [(p, s) for _, p, s, _ in rt_calc.calls],
        )

    def test_prepare_border_frontline_dry_run_and_peacetime_execution(self):
        st = _base_state(at_war=False, own_tag="GER", own_cid=1)
        st["politics"]["diplomacy"]["targets"] = [
            {"country_id": 2, "tag": "POL", "at_war": False},
            {"country_id": 4, "tag": "SWI", "at_war": False},
        ]
        st["military"]["armies"]["targets"] = [
            {"index": 1, "id": "a1", "members": ["u1"], "frontline_roots": {"orders": []}},
            {"index": 2, "id": "a2", "members": ["u2"], "frontline_roots": {"orders": []}},
        ]

        def _fl_handler(cur_st, op, param, sec, extra):
            if op == "military.frontline_options":
                cur_st["frontline_options"] = {
                    "army_index": param,
                    "can_create": True,
                    "options": [
                        {
                            "index": 1,
                            "front_ref": "f_swi",
                            "section": 0,
                            "provinces": [101, 102, 103],
                            "land_adjacent_controllers": [{"country_id": 4, "edge_count": 5}],
                        },
                        {
                            "index": 2,
                            "front_ref": "f_pol_n",
                            "section": 0,
                            "provinces": [201, 202, 203],
                            "land_adjacent_controllers": [{"country_id": 2, "edge_count": 4}],
                        },
                        {
                            "index": 3,
                            "front_ref": "f_pol_s",
                            "section": 1,
                            "provinces": [204, 205],
                            "land_adjacent_controllers": [{"country_id": 2, "edge_count": 3}],
                        },
                    ],
                }
            return {"status": "ok", "code": "OK"}

        # 1) dry_run=True without cached frontline_options previews frontline_options queries
        rt_dry = _MockRuntime(copy.deepcopy(st), handler=_fl_handler)
        dry = mcp_macros.run_macro(
            rt_dry,
            "prepare_border_frontline",
            params={"target_tag": "POL", "army_indices": [1, 2]},
            dry_run=True,
        )
        self.assertTrue(dry["ok"])
        self.assertEqual(dry["target_country_id"], 2)
        self.assertEqual(rt_dry.calls, [])
        self.assertEqual(
            [(s["operation"], s["parameter"]) for s in dry["planned_steps"]],
            [("military.frontline_options", 1), ("military.frontline_options", 2)],
        )

        # 2) dry_run=True with cached frontline_options previews target frontline_create
        st_cached = copy.deepcopy(st)
        st_cached["frontline_options"] = {
            "army_index": 1,
            "can_create": True,
            "options": [
                {"index": 1, "front_ref": "f_swi", "section": 0, "provinces": [101], "land_adjacent_controllers": [{"country_id": 4, "edge_count": 5}]},
                {"index": 2, "front_ref": "f_pol_n", "section": 0, "provinces": [201], "land_adjacent_controllers": [{"country_id": 2, "edge_count": 4}]},
            ],
        }
        rt_cached = _MockRuntime(st_cached, handler=_fl_handler)
        dry_cached = mcp_macros.run_macro(
            rt_cached,
            "prepare_border_frontline",
            params={"target_tag": "POL", "army_indices": [1]},
            dry_run=True,
        )
        self.assertTrue(dry_cached["ok"])
        self.assertEqual(dry_cached["planned_steps"][0]["operation"], "military.frontline_create")
        self.assertEqual(dry_cached["planned_steps"][0]["secondary"], 2)

        # 3) Live peacetime execution spreads two armies across two Polish sectors and ignores SWI
        rt_live = _MockRuntime(copy.deepcopy(st), handler=_fl_handler)
        live = mcp_macros.run_macro(
            rt_live,
            "prepare_border_frontline",
            params={"target_tag": "POL", "army_indices": [1, 2]},
            dry_run=False,
        )
        self.assertTrue(live["ok"])
        creates = [(p, s) for op, p, s, _ in rt_live.calls if op == "military.frontline_create"]
        self.assertEqual(creates, [(1, 2), (2, 3)])

    def test_assign_air_theater_dry_run_and_execution(self):
        st = _base_state(at_war=True, own_tag="GER", own_cid=1)
        st["military"]["air"] = {
            "available": True,
            "capability_catalog_version": 1,
            "supported_actions": ["air.region_options", "air.assign_region", "air.mission_enable"],
            "wings": [
                {
                    "id": "0000000100000001",
                    "name": "JG 1",
                    "type": "fighter",
                    "assigned_region": 0,
                    "mission_mask": 0,
                    "training": False,
                    "air_superiority": {"enabled": False, "can_enable": False},
                    "interception": {"enabled": False, "can_enable": False},
                },
                {
                    "id": "0000000100000002",
                    "name": "KG 1 CAS",
                    "type": "cas",
                    "assigned_region": 0,
                    "mission_mask": 0,
                    "training": False,
                    "air_superiority": {"enabled": False, "can_enable": False},
                    "interception": {"enabled": False, "can_enable": False},
                },
                {
                    "id": "0000000100000003",
                    "name": "JG 2",
                    "type": "fighter",
                    "assigned_region": 12,
                    "mission_mask": 0,
                    "training": False,
                    "air_superiority": {"enabled": False, "can_enable": True},
                    "interception": {"enabled": False, "can_enable": True},
                },
            ],
        }

        def _air_handler(cur_st, op, param, sec, extra):
            wid = extra.get("unit")
            wings = cur_st["military"]["air"]["wings"]
            w = next(x for x in wings if x["id"] == wid)
            if op == "air.region_options":
                cur_st["air_region_options"] = {
                    "complete": True,
                    "wing_id": wid,
                    "regions": [{"id": 12, "can_assign": True}, {"id": 99, "can_assign": False}],
                }
            elif op == "air.assign_region":
                w["assigned_region"] = sec
                if w["type"] == "fighter":
                    w["air_superiority"]["can_enable"] = True
                    w["interception"]["can_enable"] = True
            elif op == "air.mission_enable":
                key = "air_superiority" if sec == 1 else "interception"
                w[key]["enabled"] = True
                w[key]["can_enable"] = False
                w["mission_mask"] = int(w.get("mission_mask") or 0) | sec
            return {"status": "ok", "code": "OK"}

        # 1) dry_run=True with "idle_fighters" excludes CAS wing and skips region assignment for wing already in region 12
        rt_dry = _MockRuntime(copy.deepcopy(st), handler=_air_handler)
        dry = mcp_macros.run_macro(
            rt_dry,
            "assign_air_theater",
            params={"region_id": 12, "wing_ids": "idle_fighters", "missions": ["air_superiority", "interception"]},
            dry_run=True,
        )
        self.assertTrue(dry["ok"])
        self.assertEqual(rt_dry.calls, [])
        self.assertEqual(
            [(s["operation"], s["secondary"], s.get("unit")) for s in dry["planned_steps"]],
            [
                ("air.region_options", 0, "0000000100000001"),
                ("air.assign_region", 12, "0000000100000001"),
                ("air.mission_enable", 1, "0000000100000001"),
                ("air.mission_enable", 4, "0000000100000001"),
                ("air.mission_enable", 1, "0000000100000003"),
                ("air.mission_enable", 4, "0000000100000003"),
            ],
        )

        # 2) Live execution with "idle_fighters"
        rt_live = _MockRuntime(copy.deepcopy(st), handler=_air_handler)
        live = mcp_macros.run_macro(
            rt_live,
            "assign_air_theater",
            params={"region_id": 12, "wing_ids": "idle_fighters", "missions": ["air_superiority", 4]},
            dry_run=False,
        )
        self.assertTrue(live["ok"])
        self.assertEqual(
            [(op, sec, ex.get("unit")) for op, _, sec, ex in rt_live.calls],
            [
                ("air.region_options", 0, "0000000100000001"),
                ("air.assign_region", 12, "0000000100000001"),
                ("air.mission_enable", 1, "0000000100000001"),
                ("air.mission_enable", 4, "0000000100000001"),
                ("air.mission_enable", 1, "0000000100000003"),
                ("air.mission_enable", 4, "0000000100000003"),
            ],
        )

        # 3) "idle_all" picks CAS wing too; CAS air_superiority is skipped as mission_not_eligible
        rt_all = _MockRuntime(copy.deepcopy(st), handler=_air_handler)
        live_all = mcp_macros.run_macro(
            rt_all,
            "assign_air_theater",
            params={"region_id": 12, "wing_ids": "idle_all"},
            dry_run=False,
        )
        self.assertTrue(live_all["ok"])
        self.assertIn("mission_not_eligible:wing=0000000100000002,mission=air_superiority", live_all["skipped_reasons"])

        # 4) Explicit wing_ids targeting ineligible region skips assign_region cleanly
        rt_bad_reg = _MockRuntime(copy.deepcopy(st), handler=_air_handler)
        res_bad = mcp_macros.run_macro(
            rt_bad_reg,
            "assign_air_theater",
            params={"region_id": 99, "wing_ids": ["0000000100000001"]},
            dry_run=False,
        )
        self.assertTrue(res_bad["ok"])
        self.assertIn("region_not_eligible:wing=0000000100000001,region=99", res_bad["skipped_reasons"])
        self.assertEqual([op for op, _, _, _ in rt_bad_reg.calls], ["air.region_options"])


if __name__ == "__main__":
    unittest.main()

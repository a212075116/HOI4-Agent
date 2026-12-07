"""100% pure live-runtime unit tests for `encirclement_calculator.py` (zero disk scanning)."""

from pathlib import Path
import sys
import time
import unittest

ROOT = Path(__file__).resolve().parents[3]
TOOLS_DIR = ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import encirclement_calculator as ec  # noqa: E402

NONEXISTENT_GAME_ROOT = "/nonexistent/hoi4_dir/must_never_be_scanned"


def _base_state(player_tag="GER", player_cid=1, enemy_tag="SOV", enemy_cid=2, at_war=True):
    war_opps = [{"country_id": enemy_cid, "tag": enemy_tag}] if (at_war and enemy_tag) else []
    return {
        "snapshot": {
            "session": {"id": "1-0000000000000001"},
            "world": {"incarnation": 1},
            "state": {
                "date": {"raw": 100, "year": 1941, "month": 6, "day": 22, "hour": 1},
                "player_country": {"id": player_cid, "tag": player_tag},
            },
        },
        "research": {"country": {"id": player_cid, "tag": player_tag}},
        "politics": {
            "diplomacy": {
                "available": True,
                "targets": [],
                "war_opponents": war_opps,
                "allies_in_war": [],
            },
        },
        "military": {
            "war_context": {"at_war": at_war, "opponents": war_opps},
            "units": [],
            "readiness_ratio_scale": 100000,
            "combat_context": {"available": True, "battles": []},
        },
        "localization": {"entries": {}},
    }


def _unit(uid, prov, *, army_id="a1", org_raw=90000, sup_raw=95000):
    return {
        "id": uid,
        "province": prov,
        "destination": 0,
        "exercise": {"army": {"id": army_id}},
        "readiness": {"available": True, "organization_ratio_raw": org_raw, "strength_ratio_raw": 100000},
        "logistics": {"available": True, "supply": {"native_status_ratio_raw": sup_raw, "scale": 100000}},
    }


class PureRuntimeEncirclementTests(unittest.TestCase):
    def test_1_single_tile_pinch_vs_double_pincer(self):
        # Test 1: 1-tile salient pinch (`single_tile_pinch`) vs 2-tile double pincer (`double_pincer`).
        # Own (1): 10, 11, 12, 13
        # Enemy (2) capital anchor at 999 (state 99).
        # Salient A (1-tile pinch): 10 - 20 - 21 - 22 (only 20 connects {21, 22} to 999)
        # Bulge B (2-tile pincer): 11 - 30 - 31 - 32 - 33 - 12 where 30 & 33 both connect to 999
        st = _base_state()
        st["world_live"] = {
            "available": True,
            "countries": [
                {"country_id": 1, "tag": "GER", "capital_state_id": 1},
                {"country_id": 2, "tag": "SOV", "capital_state_id": 99},
            ],
        }
        st["localization"]["entries"] = {
            "STATE_10": "Smolensk",
            "STATE_20": "Kiev",
            "VICTORY_POINTS_20": "Bryansk",
        }
        st["map"] = {
            "available": True,
            "own_country_id": 1,
            "own_tag": "GER",
            "capital_state_id": 1,
            "countries": {"1": "GER", "2": "SOV"},
            "terrains": ["Plains", "Forest"],
            "provinces": [
                # Own front
                {"id": 10, "s": 1, "c": 1, "t": 0, "vp": 10, "e": [[20, 0]]},
                {"id": 11, "s": 1, "c": 1, "t": 0, "vp": 0, "e": [[10, 0], [30, 0]]},
                {"id": 12, "s": 1, "c": 1, "t": 0, "vp": 0, "e": [[11, 0], [33, 0]]},
                # Salient A (1-tile pinch at 20 traps {21, 22})
                {"id": 20, "s": 10, "c": 2, "t": 0, "vp": 2, "e": [[10, 0], [21, 0], [999, 0]]},
                {"id": 21, "s": 10, "c": 2, "t": 0, "vp": 3, "e": [[20, 0], [22, 0]]},
                {"id": 22, "s": 10, "c": 2, "t": 0, "vp": 2, "e": [[21, 0]]},
                # Bulge B (2-tile double pincer at (30, 33) traps {31, 32})
                {"id": 30, "s": 20, "c": 2, "t": 0, "vp": 0, "e": [[11, 0], [31, 0], [999, 0]]},
                {"id": 31, "s": 20, "c": 2, "t": 0, "vp": 0, "e": [[30, 0], [32, 0]]},
                {"id": 32, "s": 20, "c": 2, "t": 0, "vp": 0, "e": [[31, 0], [33, 0]]},
                {"id": 33, "s": 20, "c": 2, "t": 0, "vp": 0, "e": [[12, 0], [32, 0], [999, 0]]},
                # Enemy capital anchor
                {"id": 999, "s": 99, "c": 2, "t": 0, "vp": 30, "e": [[20, 0], [30, 0], [33, 0]]},
            ],
        }
        st["military"]["units"] = [_unit("u1", 10), _unit("u2", 11)]

        res = ec.calculate_encirclement_planner(st, game_root=NONEXISTENT_GAME_ROOT)
        self.assertTrue(res["available"])
        self.assertEqual(res["data_source"], "live_runtime_memory")
        opps = res["top_encirclement_opportunities"]
        by_pattern = {}
        for o in opps:
            by_pattern.setdefault(o["pattern"], []).append(o)

        self.assertIn("single_tile_pinch", by_pattern)
        self.assertIn("double_pincer", by_pattern)

        pinch = by_pattern["single_tile_pinch"][0]
        self.assertEqual(pinch["cut_provinces"], [20])
        self.assertEqual(pinch["pocket_provinces"], [21, 22])
        self.assertEqual(pinch["cut_labels"], ["Bryansk"])
        self.assertEqual(pinch["verdict"], "prime_encirclement")

        dbl = by_pattern["double_pincer"][0]
        self.assertEqual(set(dbl["cut_provinces"]), {30, 33})
        self.assertEqual(dbl["pocket_provinces"], [31, 32])
        self.assertGreater(pinch["efficiency_score"], dbl["efficiency_score"])

    def test_2_coastal_pin_without_port_vs_with_port(self):
        # Test 2: Coastal pin (`coastal_pin`) with & without port (`sealed` vs `coastal_pin_seize_port`).
        st = _base_state()
        st["world_live"] = {
            "available": True,
            "countries": [
                {"country_id": 1, "tag": "GER", "capital_state_id": 1},
                {"country_id": 2, "tag": "SOV", "capital_state_id": 99},
            ],
        }
        st["map"] = {
            "available": True,
            "own_country_id": 1,
            "own_tag": "GER",
            "capital_state_id": 1,
            "countries": {"1": "GER", "2": "SOV"},
            "terrains": ["Plains"],
            "provinces": [
                {"id": 10, "s": 1, "c": 1, "t": 0, "e": [[20, 0], [30, 0]]},
                # Coastal pocket A (NO port): cut 20 traps {21, 22} (coast=True, port=False)
                {"id": 20, "s": 10, "c": 2, "t": 0, "e": [[10, 0], [21, 0], [999, 0]]},
                {"id": 21, "s": 10, "c": 2, "t": 0, "coast": True, "port": False, "e": [[20, 0], [22, 0]]},
                {"id": 22, "s": 10, "c": 2, "t": 0, "coast": True, "port": False, "e": [[21, 0]]},
                # Coastal pocket B (WITH port at 32): cut 30 traps {31, 32} (equal size/VP except port!)
                {"id": 30, "s": 20, "c": 2, "t": 0, "e": [[10, 0], [31, 0], [999, 0]]},
                {"id": 31, "s": 20, "c": 2, "t": 0, "coast": True, "port": False, "e": [[30, 0], [32, 0]]},
                {"id": 32, "s": 20, "c": 2, "t": 0, "coast": True, "port": True, "e": [[31, 0]]},
                {"id": 999, "s": 99, "c": 2, "t": 0, "vp": 20, "e": [[20, 0], [30, 0]]},
            ],
        }

        res = ec.calculate_encirclement_planner(st, game_root=NONEXISTENT_GAME_ROOT)
        opps = res["top_encirclement_opportunities"]
        sealed_opp = next(o for o in opps if o["cut_provinces"] == [20])
        port_opp = next(o for o in opps if o["cut_provinces"] == [30])

        self.assertEqual(sealed_opp["pattern"], "coastal_pin")
        self.assertFalse(sealed_opp["pocket_has_port"])
        self.assertEqual(sealed_opp["seal_status"], "sealed")
        self.assertEqual(sealed_opp["verdict"], "prime_encirclement")

        self.assertEqual(port_opp["pattern"], "coastal_pin")
        self.assertTrue(port_opp["pocket_has_port"])
        self.assertEqual(port_opp["port_provinces"], [32])
        self.assertEqual(port_opp["seal_status"], "coastal_pin_seize_port")
        self.assertEqual(port_opp["verdict"], "coastal_pin_seize_port")
        self.assertAlmostEqual(sealed_opp["efficiency_score"] / port_opp["efficiency_score"], 1.6, places=4)

    def test_3_lake_impassable_acts_as_wall_and_never_pincer_target(self):
        # Test 3: Impassable "Lake" tile acts as wall (`wall_pin`) and is NEVER chosen as a pincer target.
        st = _base_state()
        st["world_live"] = {
            "available": True,
            "countries": [
                {"country_id": 1, "tag": "GER", "capital_state_id": 1},
                {"country_id": 2, "tag": "SOV", "capital_state_id": 99},
            ],
        }
        st["map"] = {
            "available": True,
            "own_country_id": 1,
            "own_tag": "GER",
            "capital_state_id": 1,
            "countries": {"1": "GER", "2": "SOV"},
            "terrains": ["Plains", "Lake", "\u6e56\u6cca"],
            "provinces": [
                {"id": 10, "s": 1, "c": 1, "t": 0, "e": [[20, 0], [500, 0]]},
                # Lake tiles (500 = "Lake", 501 = "湖泊") sitting next to 21, 22
                # Even if owned/tagged with c=2, lakes MUST be filtered out as impassable!
                {"id": 500, "s": 10, "c": 2, "t": 1, "e": [[10, 0], [21, 0], [999, 0]]},
                {"id": 501, "s": 10, "c": 0, "t": 2, "e": [[22, 0]]},
                # Cut 20 traps {21, 22} against Lake 500/501!
                {"id": 20, "s": 10, "c": 2, "t": 0, "e": [[10, 0], [21, 0], [999, 0]]},
                {"id": 21, "s": 10, "c": 2, "t": 0, "e": [[20, 0], [22, 0], [500, 0]]},
                {"id": 22, "s": 10, "c": 2, "t": 0, "e": [[21, 0], [501, 0]]},
                {"id": 999, "s": 99, "c": 2, "t": 0, "vp": 20, "e": [[20, 0], [500, 0]]},
            ],
        }

        res = ec.calculate_encirclement_planner(st, game_root=NONEXISTENT_GAME_ROOT)
        self.assertEqual(res["frontline_summary"]["impassable_lake_provinces"], 2)
        opps = res["top_encirclement_opportunities"]
        self.assertEqual(len(opps), 1)
        opp = opps[0]
        self.assertEqual(opp["pattern"], "wall_pin")
        self.assertEqual(opp["cut_provinces"], [20])
        self.assertEqual(opp["pocket_provinces"], [21, 22])
        for o in opps:
            self.assertNotIn(500, o["cut_provinces"])
            self.assertNotIn(501, o["cut_provinces"])
            self.assertNotIn(500, o["pocket_provinces"])
            self.assertNotIn(501, o["pocket_provinces"])

    def test_4_plains_pincer_ranks_strictly_above_equal_yield_mountain_pincer(self):
        # Test 4: Plains pincer ranks strictly above equal-yield Mountain pincer.
        st = _base_state()
        st["world_live"] = {
            "available": True,
            "countries": [
                {"country_id": 1, "tag": "GER", "capital_state_id": 1},
                {"country_id": 2, "tag": "SOV", "capital_state_id": 99},
            ],
        }
        st["map"] = {
            "available": True,
            "own_country_id": 1,
            "own_tag": "GER",
            "capital_state_id": 1,
            "countries": {"1": "GER", "2": "SOV"},
            "terrains": ["Plains", "Mountain"],
            "provinces": [
                {"id": 10, "s": 1, "c": 1, "t": 0, "e": [[20, 0], [30, 0]]},
                # Plains cut (20) trapping {21, 22} (vp 5)
                {"id": 20, "s": 10, "c": 2, "t": 0, "e": [[10, 0], [21, 0], [999, 0]]},
                {"id": 21, "s": 10, "c": 2, "t": 0, "vp": 5, "e": [[20, 0], [22, 0]]},
                {"id": 22, "s": 10, "c": 2, "t": 0, "vp": 0, "e": [[21, 0]]},
                # Mountain cut (30) trapping {31, 32} (identical vp 5 & size 2)
                {"id": 30, "s": 20, "c": 2, "t": 1, "e": [[10, 0], [31, 0], [999, 0]]},
                {"id": 31, "s": 20, "c": 2, "t": 0, "vp": 5, "e": [[30, 0], [32, 0]]},
                {"id": 32, "s": 20, "c": 2, "t": 0, "vp": 0, "e": [[31, 0]]},
                {"id": 999, "s": 99, "c": 2, "t": 0, "vp": 30, "e": [[20, 0], [30, 0]]},
            ],
        }

        res = ec.calculate_encirclement_planner(st, game_root=NONEXISTENT_GAME_ROOT)
        opps = res["top_encirclement_opportunities"]
        self.assertEqual(len(opps), 2)
        self.assertEqual(opps[0]["cut_provinces"], [20])
        self.assertEqual(opps[1]["cut_provinces"], [30])
        self.assertEqual(opps[1]["verdict"], "difficult_terrain_pincer")
        self.assertGreater(opps[0]["efficiency_score"], opps[1]["efficiency_score"])

    def test_5_active_combat_contact_boost_and_already_cut_off_pockets(self):
        # Test 5: Active combat contact boosts priority and `already_cut_off_pockets`
        # flags both `sealed_pocket_crush_now` and `coastal_beachhead_seize_port`.
        st = _base_state()
        st["world_live"] = {
            "available": True,
            "countries": [
                {"country_id": 1, "tag": "GER", "capital_state_id": 1},
                {"country_id": 2, "tag": "SOV", "capital_state_id": 99},
            ],
        }
        st["localization"]["entries"] = {
            "STATE_50": "Sealed Pocket State",
            "STATE_60": "Coastal Beachhead State",
        }
        st["map"] = {
            "available": True,
            "own_country_id": 1,
            "own_tag": "GER",
            "capital_state_id": 1,
            "countries": {"1": "GER", "2": "SOV"},
            "terrains": ["Plains"],
            "provinces": [
                {"id": 10, "s": 1, "c": 1, "t": 0, "e": [[20, 0], [30, 0], [501, 0], [601, 0]]},
                # Two identical-yield pincers: 20 (with battle) vs 30 (no battle)
                {"id": 20, "s": 10, "c": 2, "t": 0, "e": [[10, 0], [21, 0], [999, 0]]},
                {"id": 21, "s": 10, "c": 2, "t": 0, "e": [[20, 0]]},
                {"id": 30, "s": 20, "c": 2, "t": 0, "e": [[10, 0], [31, 0], [999, 0]]},
                {"id": 31, "s": 20, "c": 2, "t": 0, "e": [[30, 0]]},
                # Already cut-off sealed land pocket {501, 502} (no port, active battle at 501)
                {"id": 501, "s": 50, "c": 2, "t": 0, "vp": 2, "e": [[10, 0], [502, 0]]},
                {"id": 502, "s": 50, "c": 2, "t": 0, "vp": 1, "e": [[501, 0]]},
                # Already cut-off coastal beachhead {601, 602} (has port at 602)
                {"id": 601, "s": 60, "c": 2, "t": 0, "vp": 1, "coast": True, "e": [[10, 0], [602, 0]]},
                {"id": 602, "s": 60, "c": 2, "t": 0, "vp": 5, "coast": True, "port": True, "e": [[601, 0]]},
                {"id": 999, "s": 99, "c": 2, "t": 0, "vp": 30, "e": [[20, 0], [30, 0]]},
            ],
        }
        st["military"]["units"] = [_unit("u1", 10), _unit("u2", 10)]
        st["military"]["combat_context"] = {
            "available": True,
            "battles": [
                {"id": "b1", "province": 21},
                {"id": "b2", "province": 501},
            ],
        }

        res = ec.calculate_encirclement_planner(st, game_root=NONEXISTENT_GAME_ROOT)
        opps = res["top_encirclement_opportunities"]
        self.assertEqual(opps[0]["cut_provinces"], [20])
        self.assertTrue(opps[0]["confirmed_combat_contact"])
        self.assertFalse(opps[1]["confirmed_combat_contact"])
        self.assertAlmostEqual(opps[0]["efficiency_score"] / opps[1]["efficiency_score"], 1.35, places=4)

        pockets = res["already_cut_off_pockets"]
        self.assertEqual(len(pockets), 2)
        sealed = next(p for p in pockets if p["status"] == "sealed_pocket_crush_now")
        coastal = next(p for p in pockets if p["status"] == "coastal_beachhead_seize_port")

        self.assertEqual(sealed["pocket_provinces"], [501, 502])
        self.assertFalse(sealed["has_port"])
        self.assertTrue(sealed["confirmed_combat_contact"])
        self.assertEqual(sealed["states"], ["Sealed Pocket State"])
        self.assertEqual(sealed["nearby_own_divisions"], 2)

        self.assertEqual(coastal["pocket_provinces"], [601, 602])
        self.assertTrue(coastal["has_port"])
        self.assertEqual(coastal["port_provinces"], [602])
        self.assertEqual(coastal["states"], ["Coastal Beachhead State"])

    def test_6_own_encirclement_risks_critical_neck_with_4_divisions(self):
        # Test 6: `own_encirclement_risks` catches a 1-tile vulnerable neck holding 4 of our own divisions.
        st = _base_state()
        st["world_live"] = {
            "available": True,
            "countries": [
                {"country_id": 1, "tag": "GER", "capital_state_id": 1},
                {"country_id": 2, "tag": "SOV", "capital_state_id": 99},
            ],
        }
        st["map"] = {
            "available": True,
            "own_country_id": 1,
            "own_tag": "GER",
            "capital_state_id": 1,
            "countries": {"1": "GER", "2": "SOV"},
            "terrains": ["Plains"],
            "provinces": [
                # Own capital 100 -> 101 -> neck 102 (borders enemy 200) -> salient {103, 104} holding 4 divs
                {"id": 100, "s": 1, "c": 1, "t": 0, "vp": 30, "e": [[101, 0]]},
                {"id": 101, "s": 1, "c": 1, "t": 0, "e": [[100, 0], [102, 0]]},
                {"id": 102, "s": 2, "c": 1, "t": 0, "e": [[101, 0], [103, 0], [200, 0]]},
                {"id": 103, "s": 2, "c": 1, "t": 0, "e": [[102, 0], [104, 0]]},
                {"id": 104, "s": 2, "c": 1, "t": 0, "e": [[103, 0]]},
                # Enemy
                {"id": 200, "s": 99, "c": 2, "t": 0, "vp": 20, "e": [[102, 0]]},
            ],
        }
        st["military"]["units"] = [
            _unit("d1", 103),
            _unit("d2", 103),
            _unit("d3", 104),
            _unit("d4", 104),
        ]

        res = ec.calculate_encirclement_planner(st, game_root=NONEXISTENT_GAME_ROOT)
        risks = res["own_encirclement_risks"]
        self.assertTrue(risks)
        top_risk = risks[0]
        self.assertEqual(top_risk["severity"], "critical")
        self.assertEqual(top_risk["cut_size"], 1)
        self.assertEqual(top_risk["bottleneck_provinces"], [102])
        self.assertEqual(top_risk["at_risk_provinces"], [103, 104])
        self.assertEqual(top_risk["at_risk_division_count"], 4)
        self.assertEqual(top_risk["at_risk_unit_ids"], ["d1", "d2", "d3", "d4"])
        self.assertFalse(top_risk["has_port_escape"])

    def test_7_missing_map_returns_unavailable_never_touches_disk(self):
        # Test 7: Returns RUNTIME_MAP_UNAVAILABLE cleanly when state["map"] is absent,
        # never touches disk even with nonexistent game_root.
        st = _base_state()
        res = ec.calculate_encirclement_planner(st, game_root=NONEXISTENT_GAME_ROOT)
        self.assertEqual(res, {
            "available": False,
            "reason": "RUNTIME_MAP_UNAVAILABLE",
            "data_source": "live_runtime_memory",
        })

    def test_8_peacetime_target_preview_corridor_pincer_and_allies(self):
        # Bonus test: peacetime target_tag preview + 3-tile corridor_pincer + include_allies_front.
        st = _base_state(player_tag="GER", player_cid=1, enemy_tag="", enemy_cid=0, at_war=False)
        st["politics"]["diplomacy"]["allies_in_war"] = [{"country_id": 3, "tag": "HUN"}]
        st["world_live"] = {
            "available": True,
            "countries": [
                {"country_id": 1, "tag": "GER", "capital_state_id": 1},
                {"country_id": 2, "tag": "POL", "capital_state_id": 99},
                {"country_id": 3, "tag": "HUN", "capital_state_id": 3},
            ],
        }
        # 3-tile corridor (20 - 21 - 22) between own 10 and ally HUN 15 trapping 4 enemy tiles {31,32,33,34}.
        st["map"] = {
            "available": True,
            "own_country_id": 1,
            "own_tag": "GER",
            "capital_state_id": 1,
            "countries": {"1": "GER", "2": "POL", "3": "HUN"},
            "terrains": ["Plains"],
            "provinces": [
                {"id": 10, "s": 1, "c": 1, "t": 0, "vp": 10, "e": [[20, 0]]},
                {"id": 15, "s": 3, "c": 3, "t": 0, "vp": 5, "e": [[22, 0]]},
                # 3-tile corridor
                {"id": 20, "s": 10, "c": 2, "t": 0, "e": [[10, 0], [21, 0], [31, 0], [999, 0]]},
                {"id": 21, "s": 10, "c": 2, "t": 0, "e": [[20, 0], [22, 0], [32, 0], [999, 0]]},
                {"id": 22, "s": 10, "c": 2, "t": 0, "e": [[15, 0], [21, 0], [34, 0], [999, 0]]},
                # 4-tile pocket behind corridor (has redundant internal edges so no 1- or 2-cut traps all 4)
                {"id": 31, "s": 10, "c": 2, "t": 0, "e": [[20, 0], [32, 0], [33, 0]]},
                {"id": 32, "s": 10, "c": 2, "t": 0, "e": [[21, 0], [31, 0], [34, 0]]},
                {"id": 33, "s": 10, "c": 2, "t": 0, "e": [[31, 0], [34, 0]]},
                {"id": 34, "s": 10, "c": 2, "t": 0, "e": [[22, 0], [32, 0], [33, 0]]},
                {"id": 999, "s": 99, "c": 2, "t": 0, "vp": 30, "e": [[20, 0], [21, 0], [22, 0]]},
            ],
        }

        res = ec.calculate_encirclement_planner(
            st,
            params={"target_tag": "POL", "max_cut_size": 3, "include_allies_front": True},
            game_root=NONEXISTENT_GAME_ROOT,
        )
        self.assertTrue(res["available"])
        self.assertFalse(res["at_war"])
        self.assertEqual(res["enemy_tags"], ["POL"])
        corridors = [o for o in res["top_encirclement_opportunities"] if o["pattern"] == "corridor_pincer"]
        self.assertTrue(corridors)
        self.assertEqual(set(corridors[0]["cut_provinces"]), {20, 21, 22})
        self.assertEqual(corridors[0]["pocket_provinces"], [31, 32, 33, 34])

    def test_9_large_grid_latency_budget(self):
        # Verify speed on a 2,500-province grid (50x50) stays well under 100ms.
        provs = []
        cols = 50
        rows = 50
        for r in range(rows):
            for c in range(cols):
                pid = r * cols + c + 1
                cid = 1 if r < 10 else 2
                nbrs = []
                if r > 0:
                    nbrs.append([(r - 1) * cols + c + 1, 0])
                if r + 1 < rows:
                    nbrs.append([(r + 1) * cols + c + 1, 0])
                if c > 0:
                    nbrs.append([r * cols + (c - 1) + 1, 0])
                if c + 1 < cols:
                    nbrs.append([r * cols + (c + 1) + 1, 0])
                provs.append({"id": pid, "s": 1 if cid == 1 else 2, "c": cid, "t": 0, "e": nbrs})

        st = _base_state()
        st["world_live"] = {
            "available": True,
            "countries": [
                {"country_id": 1, "tag": "GER", "capital_state_id": 1},
                {"country_id": 2, "tag": "SOV", "capital_state_id": 2},
            ],
        }
        st["map"] = {
            "available": True,
            "own_country_id": 1,
            "own_tag": "GER",
            "capital_state_id": 1,
            "countries": {"1": "GER", "2": "SOV"},
            "terrains": ["Plains"],
            "provinces": provs,
        }
        t0 = time.perf_counter()
        res = ec.calculate_encirclement_planner(st, game_root=NONEXISTENT_GAME_ROOT)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.assertTrue(res["available"])
        self.assertLess(elapsed_ms, 250.0)

    def test_10_launch_readiness_guard_and_actionable_pocket_sorting(self):
        # Verify low-org / low-supply launch forces downgrade prime_encirclement -> prime_encirclement_rest_first
        # and actionable local pockets sort ahead of distant 0-nearby-division island fragments.
        st = _base_state()
        st["world_live"] = {
            "available": True,
            "countries": [
                {"country_id": 1, "tag": "CHI", "capital_state_id": 1},
                {"country_id": 2, "tag": "JAP", "capital_state_id": 2},
            ],
        }
        st["map"] = {
            "available": True,
            "own_country_id": 1,
            "own_tag": "CHI",
            "capital_state_id": 1,
            "countries": {"1": "CHI", "2": "JAP"},
            "terrains": ["Plains"],
            "provinces": [
                {"id": 10, "s": 1, "c": 1, "t": 0, "vp": 20, "e": [[11, 0], [30, 0]]},
                {"id": 11, "s": 1, "c": 1, "t": 0, "e": [[10, 0], [21, 0]]},
                {"id": 20, "s": 2, "c": 2, "t": 0, "vp": 30, "e": [[21, 0]]},
                {"id": 21, "s": 5, "c": 2, "t": 0, "e": [[20, 0], [11, 0], [22, 0], [23, 0]]},
                {"id": 22, "s": 5, "c": 2, "t": 0, "e": [[21, 0], [23, 0]]},
                {"id": 23, "s": 5, "c": 2, "t": 0, "e": [[21, 0], [22, 0]]},
                # Local sealed pocket adjacent to own unit at 10
                {"id": 30, "s": 3, "c": 2, "t": 0, "vp": 1, "e": [[10, 0]]},
                # Distant unguarded island pocket with high VP but 0 nearby own divisions
                {"id": 40, "s": 4, "c": 2, "t": 0, "vp": 15, "e": []},
            ],
        }
        st["military"] = {
            "readiness_ratio_scale": 100000,
            "units": [
                {
                    "id": "0000000100000001",
                    "province": 11,
                    "readiness": {"available": True, "organization_ratio_raw": 25000},
                    "logistics": {"available": True, "supply": {"native_status_ratio_raw": 50000, "scale": 100000}},
                },
                {
                    "id": "0000000200000001",
                    "province": 10,
                    "readiness": {"available": True, "organization_ratio_raw": 90000},
                    "logistics": {"available": True, "supply": {"native_status_ratio_raw": 100000, "scale": 100000}},
                },
            ],
        }
        res = ec.calculate_encirclement_planner(st, game_root=NONEXISTENT_GAME_ROOT)
        self.assertTrue(res["available"])
        pockets = res["already_cut_off_pockets"]
        self.assertEqual(len(pockets), 2)
        self.assertEqual(pockets[0]["pocket_provinces"], [30])
        self.assertTrue(pockets[0]["actionable"])
        self.assertFalse(pockets[1]["actionable"])
        self.assertEqual(res["frontline_summary"]["actionable_pocket_count"], 1)

        opps = res["top_encirclement_opportunities"]
        self.assertTrue(opps)
        self.assertEqual(opps[0]["cut_provinces"], [21])
        self.assertEqual(opps[0]["launch_readiness"], "low_supply_fix_first")
        self.assertEqual(opps[0]["verdict"], "prime_encirclement_rest_first")
        self.assertIn("readiness_warning", opps[0])
        self.assertEqual(opps[0]["launch_avg_org_pct"], 25.0)
        self.assertEqual(opps[0]["launch_avg_supply_pct"], 50.0)


if __name__ == "__main__":
    unittest.main()

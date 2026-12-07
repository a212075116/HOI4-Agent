"""100% pure live-runtime unit tests for `early_war_calculator.py` (zero disk scanning)."""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
TOOLS_DIR = ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import early_war_calculator as ewc  # noqa: E402

NONEXISTENT_GAME_ROOT = "/nonexistent/hoi4_dir/must_never_be_scanned"


def _base_state(player_tag="GER", player_cid=1):
    return {
        "snapshot": {
            "session": {"id": "1-0000000000000001"},
            "world": {"incarnation": 1},
            "state": {
                "date": {"raw": 100, "year": 1936, "month": 1, "day": 1, "hour": 1},
                "player_country": {"id": player_cid, "tag": player_tag},
            },
        },
        "research": {"country": {"id": player_cid, "tag": player_tag}},
        "politics": {
            "diplomacy": {
                "available": True,
                "targets": [],
                "war_opponents": [],
                "allies_in_war": [],
                "guarantees_given": [],
                "guaranteed_by": [],
            },
            "decisions": {"available": True, "decisions": []},
        },
        "events": {"available": True, "events": []},
        "military": {"war_context": {"at_war": False, "opponents": []}},
        "strategic_plan": {"current_plan": {"war_plan": []}},
        "localization": {"entries": {}},
    }


class PureRuntimeEarlyWarTests(unittest.TestCase):
    def test_1_chi_vs_warlords_jap_and_sov_gxc_ranks_first(self):
        # CHI (10) borders GXC (11, own-core warlord), SHX (12, own-core warlord),
        # SOV (30, Comintern major with MON 31 & TAN 32), while JAP (20, non-core major) is overseas.
        st = _base_state(player_tag="CHI", player_cid=10)
        st["world_live"] = {
            "available": True,
            "countries": [
                {"country_id": 10, "tag": "CHI", "is_major": False, "ideology_group": "neutrality"},
                {"country_id": 11, "tag": "GXC", "is_major": False, "ideology_group": "neutrality"},
                {"country_id": 12, "tag": "SHX", "is_major": False, "ideology_group": "neutrality"},
                {"country_id": 20, "tag": "JAP", "is_major": True, "ideology_group": "fascism", "capital_state_id": 282},
                {
                    "country_id": 30,
                    "tag": "SOV",
                    "is_major": True,
                    "ideology_group": "communism",
                    "capital_state_id": 219,
                    "faction": {"key": "comintern", "name": "Comintern", "leader_tag": "SOV", "members": ["SOV", "MON", "TAN"]},
                },
                {
                    "country_id": 31,
                    "tag": "MON",
                    "is_major": False,
                    "ideology_group": "communism",
                    "faction": {"key": "comintern", "name": "Comintern", "leader_tag": "SOV", "members": ["SOV", "MON", "TAN"]},
                },
                {
                    "country_id": 32,
                    "tag": "TAN",
                    "is_major": False,
                    "ideology_group": "communism",
                    "faction": {"key": "comintern", "name": "Comintern", "leader_tag": "SOV", "members": ["SOV", "MON", "TAN"]},
                },
            ],
        }
        st["map"] = {
            "available": True,
            "own_country_id": 10,
            "own_tag": "CHI",
            "countries": {
                "10": "CHI",
                "11": "GXC",
                "12": "SHX",
                "20": "JAP",
                "30": "SOV",
                "31": "MON",
                "32": "TAN",
            },
            "terrains": ["Plains", "Hills", "Urban", "Mountain"],
            "state_cores": {
                "613": [10],
                "592": [10, 11],  # Guangdong - core of both CHI and GXC
                "594": [10, 11],  # Nanning - core of both CHI and GXC
                "615": [10, 12],  # Shanxi - core of both CHI and SHX
                "282": [20],
                "531": [20],
                "219": [30],
                "408": [30],
                "330": [31],
                "329": [32],
            },
            "provinces": [
                # CHI core mainland
                {"id": 1001, "s": 613, "o": 10, "c": 10, "vp": 20, "t": 2, "e": [[2001, 0], [2101, 0], [3001, 0]]},
                # GXC (2 own-core states, port, rich VPs, directly adjacent)
                {"id": 2001, "s": 592, "o": 11, "c": 11, "vp": 15, "coast": True, "port": True, "t": 2, "e": [[1001, 0], [2002, 0]]},
                {"id": 2002, "s": 594, "o": 11, "c": 11, "vp": 8, "t": 1, "e": [[2001, 0]]},
                # SHX (1 own-core state, smaller)
                {"id": 2101, "s": 615, "o": 12, "c": 12, "vp": 5, "t": 3, "e": [[1001, 0]]},
                # JAP (overseas island major, no land path)
                {"id": 4001, "s": 282, "o": 20, "c": 20, "vp": 50, "coast": True, "port": True, "t": 2, "e": [[4002, 0]]},
                {"id": 4002, "s": 531, "o": 20, "c": 20, "vp": 30, "coast": True, "port": True, "t": 2, "e": [[4001, 0]]},
                # SOV (adjacent major in Comintern faction + MON/TAN minors)
                {"id": 3001, "s": 408, "o": 30, "c": 30, "vp": 15, "coast": True, "port": True, "t": 1, "e": [[1001, 0], [3002, 0]]},
                {"id": 3002, "s": 219, "o": 30, "c": 30, "vp": 40, "t": 2, "e": [[3001, 0]]},
                {"id": 3101, "s": 330, "o": 31, "c": 31, "vp": 5, "t": 1, "e": []},
                {"id": 3201, "s": 329, "o": 32, "c": 32, "vp": 3, "t": 3, "e": []},
            ],
        }

        res = ewc.calculate_early_war_roi_planner(
            st,
            params={"candidate_tags": ["GXC", "SHX", "JAP", "SOV"]},
            game_root=NONEXISTENT_GAME_ROOT,
        )
        self.assertTrue(res["available"])
        self.assertEqual(res["data_source"], "live_runtime_memory")
        self.assertEqual(res["player_tag"], "CHI")
        self.assertEqual(res["targets"][0]["tag"], "GXC")
        self.assertEqual(res["targets"][0]["rank"], 1)
        self.assertEqual(res["targets"][0]["core_states_gained"], 2)
        self.assertEqual(res["targets"][0]["core_vp_gained"], 23.0)
        self.assertAlmostEqual(res["targets"][0]["core_share"], 1.0, places=4)
        self.assertEqual(res["targets"][0]["verdict"], "high_value_core_reclaim")

        by_tag = {t["tag"]: t for t in res["targets"]}
        self.assertEqual(by_tag["JAP"]["verdict"], "requires_naval_invasion")
        self.assertFalse(by_tag["JAP"]["capitulation"]["land_vp_sufficient"])
        self.assertEqual(by_tag["SOV"]["verdict"], "high_escalation_risk")
        self.assertGreaterEqual(by_tag["SOV"]["diplomatic_risk_mult"], 3.5)
        self.assertGreater(by_tag["GXC"]["net_roi_score"], by_tag["JAP"]["net_roi_score"])
        self.assertGreater(by_tag["GXC"]["net_roi_score"], by_tag["SOV"]["net_roi_score"])

    def test_2_ger_vs_hol_with_ins_subject_vs_guaranteed_fra(self):
        # GER (1) borders HOL (2, overlord of INS 3) and FRA (4, guaranteed by ENG 5 in Allies).
        st = _base_state(player_tag="GER", player_cid=1)
        st["world_live"] = {
            "available": True,
            "countries": [
                {"country_id": 1, "tag": "GER", "is_major": True, "ideology_group": "fascism"},
                {"country_id": 2, "tag": "HOL", "is_major": False, "ideology_group": "democratic", "capital_state_id": 7},
                {"country_id": 3, "tag": "INS", "is_major": False, "overlord_tag": "HOL", "ideology_group": "democratic"},
                {
                    "country_id": 4,
                    "tag": "FRA",
                    "is_major": True,
                    "ideology_group": "democratic",
                    "capital_state_id": 16,
                    "guaranteed_by": ["ENG"],
                    "faction": {"key": "allies", "name": "Allies", "leader_tag": "ENG", "members": ["ENG", "FRA"]},
                },
                {
                    "country_id": 5,
                    "tag": "ENG",
                    "is_major": True,
                    "ideology_group": "democratic",
                    "faction": {"key": "allies", "name": "Allies", "leader_tag": "ENG", "members": ["ENG", "FRA"]},
                    "guarantees_given": ["FRA"],
                },
            ],
        }
        st["map"] = {
            "available": True,
            "own_country_id": 1,
            "own_tag": "GER",
            "countries": {"1": "GER", "2": "HOL", "3": "INS", "4": "FRA", "5": "ENG"},
            "terrains": ["Plains", "Forest", "Urban"],
            "state_cores": {
                "64": [1],
                "7": [2],
                "35": [2],
                "335": [3],
                "672": [3],
                "16": [4],
                "28": [4],
                "126": [5],
            },
            "provinces": [
                # GER border touching HOL and FRA
                {"id": 101, "s": 64, "o": 1, "c": 1, "vp": 30, "t": 2, "e": [[201, 0], [401, 0]]},
                # HOL homeland (2 states, 2 ports, 25 VP)
                {"id": 201, "s": 7, "o": 2, "c": 2, "vp": 20, "coast": True, "port": True, "t": 2, "e": [[101, 0], [202, 0]]},
                {"id": 202, "s": 35, "o": 2, "c": 2, "vp": 5, "coast": True, "port": True, "t": 0, "e": [[201, 0]]},
                # INS (Dutch East Indies, overseas subject of HOL)
                {"id": 301, "s": 335, "o": 3, "c": 3, "vp": 10, "coast": True, "port": True, "t": 1, "e": [[302, 0]]},
                {"id": 302, "s": 672, "o": 3, "c": 3, "vp": 8, "coast": True, "port": True, "t": 1, "e": [[301, 0]]},
                # FRA (guaranteed by ENG & in Allies faction)
                {"id": 401, "s": 28, "o": 4, "c": 4, "vp": 5, "t": 1, "e": [[101, 0], [402, 0]]},
                {"id": 402, "s": 16, "o": 4, "c": 4, "vp": 50, "t": 2, "e": [[401, 0]]},
                # ENG (overseas)
                {"id": 501, "s": 126, "o": 5, "c": 5, "vp": 50, "coast": True, "port": True, "t": 2, "e": []},
            ],
        }

        res = ewc.calculate_early_war_roi_planner(st, game_root=NONEXISTENT_GAME_ROOT)
        self.assertTrue(res["available"])
        self.assertEqual(res["targets"][0]["tag"], "HOL")
        hol = res["targets"][0]
        self.assertEqual(hol["verdict"], "prime_early_target")
        self.assertEqual(len(hol["subjects_attached"]), 1)
        self.assertEqual(hol["subjects_attached"][0]["tag"], "INS")
        self.assertGreater(hol["subject_loot_bonus"], 0.0)

        fra = next(t for t in res["targets"] if t["tag"] == "FRA")
        self.assertEqual(fra["verdict"], "high_escalation_risk")
        self.assertIn("ENG", fra["guaranteed_by"])
        self.assertGreater(hol["net_roi_score"], fra["net_roi_score"])

    def test_3_faction_chains_guarantee_bait_multi_justify_and_order_66_note(self):
        st = _base_state(player_tag="GER", player_cid=1)
        st["politics"]["diplomacy"]["targets"] = [
            {"tag": "AUS", "country_id": 6, "guaranteed_by": ["ITA"]},
        ]
        st["world_live"] = {
            "available": True,
            "countries": [
                {"country_id": 1, "tag": "GER", "is_major": True},
                {"country_id": 2, "tag": "HOL", "is_major": False},
                {"country_id": 3, "tag": "BEL", "is_major": False},
                {"country_id": 6, "tag": "AUS", "is_major": False, "guaranteed_by": ["ITA"]},
                {"country_id": 7, "tag": "ITA", "is_major": True, "guarantees_given": ["AUS"]},
                {
                    "country_id": 30,
                    "tag": "SOV",
                    "is_major": True,
                    "faction": {"key": "comintern", "name": "Comintern", "leader_tag": "SOV", "members": ["SOV", "MON", "TAN"]},
                },
                {
                    "country_id": 31,
                    "tag": "MON",
                    "is_major": False,
                    "faction": {"key": "comintern", "name": "Comintern", "leader_tag": "SOV", "members": ["SOV", "MON", "TAN"]},
                },
                {
                    "country_id": 32,
                    "tag": "TAN",
                    "is_major": False,
                    "faction": {"key": "comintern", "name": "Comintern", "leader_tag": "SOV", "members": ["SOV", "MON", "TAN"]},
                },
            ],
        }
        st["map"] = {
            "available": True,
            "own_country_id": 1,
            "own_tag": "GER",
            "countries": {"1": "GER", "2": "HOL", "3": "BEL", "6": "AUS", "7": "ITA", "30": "SOV", "31": "MON", "32": "TAN"},
            "terrains": ["Plains", "Mountain"],
            "state_cores": {"64": [1], "7": [2], "6": [3], "4": [6], "2": [7], "219": [30], "330": [31], "329": [32]},
            "provinces": [
                {"id": 101, "s": 64, "o": 1, "c": 1, "vp": 30, "t": 0, "e": [[201, 0], [301, 0], [601, 0]]},
                {"id": 201, "s": 7, "o": 2, "c": 2, "vp": 20, "coast": True, "port": True, "t": 0, "e": [[101, 0]]},
                {"id": 301, "s": 6, "o": 3, "c": 3, "vp": 15, "coast": True, "port": True, "t": 0, "e": [[101, 0]]},
                {"id": 601, "s": 4, "o": 6, "c": 6, "vp": 15, "t": 1, "e": [[101, 0], [701, 0]]},
                {"id": 701, "s": 2, "o": 7, "c": 7, "vp": 35, "coast": True, "port": True, "t": 1, "e": [[601, 0]]},
                {"id": 3001, "s": 219, "o": 30, "c": 30, "vp": 40, "t": 0, "e": []},
                {"id": 3101, "s": 330, "o": 31, "c": 31, "vp": 5, "t": 0, "e": []},
                {"id": 3201, "s": 329, "o": 32, "c": 32, "vp": 3, "t": 1, "e": []},
            ],
        }

        res = ewc.calculate_early_war_roi_planner(
            st,
            params={"current_world_tension_pct": 12.0, "justify_base_days": 250},
            game_root=NONEXISTENT_GAME_ROOT,
        )
        self.assertTrue(res["available"])

        # Faction chain: Comintern snipe on SOV knocks out MON + TAN
        self.assertTrue(res["faction_chain_opportunities"])
        comintern = next(f for f in res["faction_chain_opportunities"] if f["faction_key"] == "comintern")
        self.assertEqual(comintern["opportunity_type"], "faction_major_snipe")
        self.assertEqual(comintern["target_major_tag"], "SOV")
        self.assertTrue(comintern["single_major_knockout"])
        self.assertEqual(set(comintern["minors_knocked_out"]), {"MON", "TAN"})

        # Guarantee bait: AUS guaranteed by unaligned ITA
        self.assertTrue(res["guarantee_bait_opportunities"])
        aus_bait = next(b for b in res["guarantee_bait_opportunities"] if b["bait_target_tag"] == "AUS")
        self.assertEqual(aus_bait["opportunity_type"], "guarantee_bait")
        self.assertEqual(aus_bait["guarantor_tag"], "ITA")
        self.assertTrue(aus_bait["clean_1v2_without_coalition"])

        # Multi-justify window: top 2 unaligned/unguaranteed targets (HOL & BEL)
        self.assertEqual(len(res["multi_justify_windows"]), 1)
        mj = res["multi_justify_windows"][0]
        self.assertEqual(mj["targets"], ["HOL", "BEL"])
        self.assertEqual(mj["justify_1_days"], 250)
        self.assertEqual(mj["justify_2_days"], 375)
        self.assertEqual(mj["stagger_start_offset_days"], 125)
        self.assertEqual(mj["estimated_pp_cost"], 125.0)
        self.assertTrue(mj["safe_below_25_wt"])

        # Order 66 1.20.1.0 mechanic note
        notes_blob = " ".join(res["mechanic_notes"])
        self.assertIn("1.20.1.0", notes_blob)
        self.assertIn("Order 66", notes_blob)
        self.assertIn("exiles", notes_blob)

    def test_4_missing_map_returns_runtime_map_unavailable_and_zero_disk_io(self):
        st_no_map = _base_state(player_tag="GER", player_cid=1)
        res1 = ewc.calculate_early_war_roi_planner(st_no_map, game_root=NONEXISTENT_GAME_ROOT)
        self.assertFalse(res1["available"])
        self.assertEqual(res1["reason"], "RUNTIME_MAP_UNAVAILABLE")
        self.assertEqual(res1["data_source"], "live_runtime_memory")

        st_false_map = _base_state(player_tag="GER", player_cid=1)
        st_false_map["map"] = {"available": False, "provinces": []}
        res2 = ewc.calculate_early_war_roi_planner(st_false_map, game_root=NONEXISTENT_GAME_ROOT)
        self.assertFalse(res2["available"])
        self.assertEqual(res2["reason"], "RUNTIME_MAP_UNAVAILABLE")
        self.assertEqual(res2["data_source"], "live_runtime_memory")

    def test_5_include_overseas_max_targets_and_world_tension_notes(self):
        st = _base_state(player_tag="GER", player_cid=1)
        st["politics"]["diplomacy"]["war_opponents"] = [{"country_id": 8, "tag": "POL"}]
        st["world_live"] = {
            "available": True,
            "countries": [
                {"country_id": 1, "tag": "GER", "is_major": True},
                {"country_id": 2, "tag": "HOL", "is_major": False},
                {"country_id": 3, "tag": "BEL", "is_major": False},
                {"country_id": 5, "tag": "ENG", "is_major": True},
                {"country_id": 8, "tag": "POL", "is_major": False, "at_war": True},
                {"country_id": 9, "tag": "SLV", "is_major": False, "overlord_tag": "GER"},
            ],
        }
        st["map"] = {
            "available": True,
            "own_country_id": 1,
            "own_tag": "GER",
            "countries": {"1": "GER", "2": "HOL", "3": "BEL", "5": "ENG", "8": "POL", "9": "SLV"},
            "terrains": ["Plains"],
            "state_cores": {"64": [1], "7": [2], "6": [3], "126": [5], "10": [8], "70": [9]},
            "provinces": [
                {"id": 101, "s": 64, "o": 1, "c": 1, "vp": 30, "t": 0, "e": [[201, 0], [301, 0], [801, 0], [901, 0]]},
                {"id": 201, "s": 7, "o": 2, "c": 2, "vp": 20, "coast": True, "port": True, "t": 0, "e": [[101, 0]]},
                {"id": 301, "s": 6, "o": 3, "c": 3, "vp": 15, "coast": True, "port": True, "t": 0, "e": [[101, 0]]},
                {"id": 501, "s": 126, "o": 5, "c": 5, "vp": 50, "coast": True, "port": True, "t": 0, "e": []},
                {"id": 801, "s": 10, "o": 8, "c": 8, "vp": 15, "t": 0, "e": [[101, 0]]},
                {"id": 901, "s": 70, "o": 9, "c": 9, "vp": 5, "t": 0, "e": [[101, 0]]},
            ],
        }

        # Default include_overseas=False excludes overseas ENG, war enemy POL, and own subject SLV
        res_land = ewc.calculate_early_war_roi_planner(st, game_root=NONEXISTENT_GAME_ROOT)
        tags_land = {t["tag"] for t in res_land["targets"]}
        self.assertEqual(tags_land, {"HOL", "BEL"})
        self.assertIsNone(res_land["current_world_tension_pct"])
        self.assertIn("25%", res_land["world_tension_note"])

        # include_overseas=True brings in coastal ENG; max_targets=2 truncates ranked list
        res_sea = ewc.calculate_early_war_roi_planner(
            st,
            params={"include_overseas": True, "max_targets": 2, "current_world_tension_pct": 30.0},
            game_root=NONEXISTENT_GAME_ROOT,
        )
        self.assertEqual(res_sea["candidate_count"], 3)
        self.assertEqual(len(res_sea["targets"]), 2)
        self.assertFalse(res_sea["multi_justify_windows"][0]["safe_below_25_wt"])


if __name__ == "__main__":
    unittest.main()

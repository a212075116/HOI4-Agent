"""100% pure live-runtime unit tests for `capitulation_calculator.py` (zero disk scanning)."""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
TOOLS_DIR = ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import capitulation_calculator as cc  # noqa: E402

NONEXISTENT_GAME_ROOT = "/nonexistent/hoi4_dir/must_never_be_scanned"


def _base_state(player_tag="GER", player_cid=1):
    return {
        "snapshot": {
            "session": {"id": "1-0000000000000001"},
            "world": {"incarnation": 1},
            "state": {
                "date": {"raw": 100, "year": 1939, "month": 9, "day": 1, "hour": 1},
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
            },
            "decisions": {"available": True, "decisions": []},
        },
        "events": {"available": True, "events": []},
        "military": {"war_context": {"at_war": True, "opponents": []}},
        "strategic_plan": {"current_plan": {"war_plan": []}},
        "localization": {"entries": {}},
    }


def _idea(key, surrender_limit_decimal):
    return {
        "key": key,
        "effects": {
            "values": [
                {
                    "key": "surrender_limit",
                    "localization_key": "MODIFIER_SURRENDER_LIMIT",
                    "value_decimal": str(surrender_limit_decimal),
                }
            ]
        },
    }


class PureRuntimeCapitulationTests(unittest.TestCase):
    def test_1_chi_vs_jap_pure_live_runtime_and_exact_korea_states(self):
        # Pure live runtime state: CHI (10) vs JAP (20) + MAN (21) + MEN (22)
        # Never touches disk even with nonexistent game_root.
        st = _base_state(player_tag="CHI", player_cid=10)
        st["politics"]["diplomacy"]["war_opponents"] = [
            {"country_id": 20, "tag": "JAP"},
            {"country_id": 21, "tag": "MAN"},
            {"country_id": 22, "tag": "MEN"},
        ]
        st["world_live"] = {
            "available": True,
            "countries": [
                {
                    "country_id": 10,
                    "tag": "CHI",
                    "is_major": False,
                    "war_support_raw": 65000,
                    "capital_state_id": 613,
                    "ideas": [],
                },
                {
                    "country_id": 20,
                    "tag": "JAP",
                    "is_major": True,
                    "war_support_raw": 70000,  # 0.70 >= 0.50 => ws_delta=0.0
                    "capital_state_id": 282,
                    "ideas": [_idea("JAP_militarism", 0.10)],
                    "at_war": True,
                },
                {
                    "country_id": 21,
                    "tag": "MAN",
                    "is_major": False,
                    "overlord_tag": "JAP",
                    "at_war": True,
                },
                {
                    "country_id": 22,
                    "tag": "MEN",
                    "is_major": False,
                    "overlord_tag": "JAP",
                    "at_war": True,
                },
            ],
        }
        st["localization"]["entries"] = {
            "STATE_282": "Kanto",
            "STATE_531": "Kansai",
            "STATE_524": "Taiwan",
            "STATE_525": "South Korea",
            "STATE_527": "North Korea",
            "STATE_1028": "Pyongan",
            "STATE_1029": "Chungcheong",
            "STATE_1030": "Gyeongsang",
            "STATE_1031": "Jeolla",
            "STATE_609": "East Hebei",
            "STATE_745": "Dalian",
            "STATE_716": "Liaoning",
            "VICTORY_POINTS_1182": "Tokyo",
            "VICTORY_POINTS_7072": "Osaka",
        }
        st["map"] = {
            "available": True,
            "own_country_id": 10,
            "own_tag": "CHI",
            "countries": {"10": "CHI", "20": "JAP", "21": "MAN", "22": "MEN"},
            "terrains": ["Plains", "Hills", "Urban", "Mountain"],
            "state_cores": {
                "282": [20],
                "531": [20],
                "524": [10, 20],
                "609": [10],
                "745": [10],
                "716": [10, 21],
                "613": [10],
            },
            "provinces": [
                # Mainland CHI & occupied mainland states (connected)
                {"id": 4001, "s": 613, "o": 10, "c": 10, "vp": 20, "t": 2, "e": [[4002, 0]]},
                {"id": 4002, "s": 609, "o": 20, "c": 20, "vp": 5, "t": 0, "e": [[4001, 0], [4003, 0]]},
                {"id": 4003, "s": 716, "o": 21, "c": 21, "vp": 10, "t": 1, "e": [[4002, 0], [4004, 0], [4005, 0]]},
                {"id": 4004, "s": 745, "o": 20, "c": 20, "vp": 5, "coast": True, "port": True, "t": 0, "e": [[4003, 0]]},
                # All 6 Korean states held by JAP (land connected from Manchuria)
                {"id": 4005, "s": 1028, "o": 20, "c": 20, "vp": 2, "t": 1, "e": [[4003, 0], [4006, 0]]},
                {"id": 4006, "s": 527, "o": 20, "c": 20, "vp": 3, "t": 1, "e": [[4005, 0], [4007, 0]]},
                {"id": 4007, "s": 525, "o": 20, "c": 20, "vp": 3, "t": 0, "e": [[4006, 0], [4008, 0]]},
                {"id": 4008, "s": 1029, "o": 20, "c": 20, "vp": 1, "t": 0, "e": [[4007, 0], [4009, 0]]},
                {"id": 4009, "s": 1031, "o": 20, "c": 20, "vp": 2, "t": 0, "e": [[4008, 0], [4010, 0]]},
                {"id": 4010, "s": 1030, "o": 20, "c": 20, "vp": 5, "coast": True, "port": True, "t": 1, "e": [[4009, 0]]},
                # Taiwan (524 - excluded from JAP_sue_for_peace_CHI mainland list, overseas)
                {"id": 7186, "s": 524, "o": 20, "c": 20, "vp": 5, "coast": True, "port": True, "t": 1, "e": []},
                # Japanese Home Islands (overseas, NO land edge from mainland)
                {"id": 1182, "s": 282, "o": 20, "c": 20, "vp": 50, "coast": True, "port": True, "t": 2, "e": [[7072, 0]]},
                {"id": 7072, "s": 531, "o": 20, "c": 20, "vp": 30, "coast": True, "port": True, "t": 2, "e": [[1182, 0]]},
            ],
        }

        res = cc.calculate_capitulation_planner(st, params={"target_tag": "JAP"}, game_root=NONEXISTENT_GAME_ROOT)
        self.assertTrue(res["available"])
        self.assertEqual(res["data_source"], "live_runtime_memory")
        self.assertAlmostEqual(res["effective_surrender_limit"], 0.90, places=4)
        self.assertEqual(res["surrender_limit_breakdown"]["matched_spirits"][0]["key"], "JAP_militarism")
        self.assertFalse(res["land_vp_sufficient"])
        self.assertTrue(res["naval_invasion_required_for_vp"])
        self.assertEqual(res["recommended_strategy"], "special_event_victory")

        overseas_ids = {t["province_id"] for t in res["overseas_or_unreachable_vps"]}
        self.assertIn(1182, overseas_ids)
        tokyo = next(t for t in res["overseas_targets"] if t["province_id"] == 1182)
        self.assertEqual(tokyo["city_name"], "Tokyo")
        self.assertTrue(tokyo["is_capital"])
        self.assertTrue(tokyo["is_port"])

        sp_by_id = {sp["id"]: sp for sp in res["special_surrender_paths"]}
        self.assertIn("JAP_sue_for_peace_CHI", sp_by_id)
        sp = sp_by_id["JAP_sue_for_peace_CHI"]
        self.assertEqual(sp["source"], "runtime_state_rule")
        self.assertEqual([x["state_id"] for x in sp["korea_states_remaining"]], [525, 527, 1028, 1029, 1030, 1031])
        mainland_rem_ids = {x["state_id"] for x in sp["mainland_china_states_remaining"]}
        self.assertEqual(mainland_rem_ids, {609, 716, 745})
        self.assertNotIn(524, mainland_rem_ids)
        self.assertEqual(sp["manchukuo_status"], "active_must_capitulate")

    def test_2_ger_vs_fra_live_world_spirit_drops_limit_to_030_and_avoids_maginot(self):
        st = _base_state(player_tag="GER", player_cid=1)
        st["politics"]["diplomacy"]["war_opponents"] = [{"country_id": 2, "tag": "FRA"}]
        st["world_live"] = {
            "available": True,
            "countries": [
                {
                    "country_id": 2,
                    "tag": "FRA",
                    "is_major": True,
                    "war_support_raw": 55000,
                    "capital_state_id": 16,
                    "ideas": [_idea("FRA_disjointed_government", -0.50)],
                    "at_war": True,
                }
            ],
        }
        st["localization"]["entries"] = {
            "STATE_29": "Nord-Pas-de-Calais",
            "STATE_785": "Picardy",
            "STATE_18": "Champagne",
            "STATE_16": "Ile-de-France",
            "STATE_28": "Alsace-Lorraine",
            "STATE_19": "Aquitaine",
            "VICTORY_POINTS_11548": "Calais",
            "VICTORY_POINTS_11483": "Lille",
            "VICTORY_POINTS_11506": "Paris",
            "VICTORY_POINTS_9559": "Strasbourg",
        }
        # Total FRA core worth = 12 provs + 220 VP * 10 = 2212.0; 30% = 663.6
        # Northern plains route (29 -> 785 -> 18 -> 16 Paris) hits >30% while avoiding fortified Maginot (state 28).
        st["map"] = {
            "available": True,
            "own_country_id": 1,
            "own_tag": "GER",
            "countries": {"1": "GER", "2": "FRA"},
            "terrains": ["Plains", "Forest", "Urban"],
            "state_cores": {"29": [2], "785": [2], "18": [2], "16": [2], "28": [2], "19": [2], "20": [2], "21": [2], "14": [2]},
            "provinces": [
                {"id": 9001, "s": 50, "o": 1, "c": 1, "vp": 0, "t": 0, "e": [[11483, 0], [549, 1]]},
                {"id": 11483, "s": 29, "o": 2, "c": 2, "vp": 10, "t": 0, "e": [[9001, 0], [11548, 0], [11420, 0]]},
                {"id": 11548, "s": 29, "o": 2, "c": 2, "vp": 15, "coast": True, "port": True, "t": 0, "e": [[11483, 0]]},
                {"id": 11420, "s": 785, "o": 2, "c": 2, "vp": 5, "t": 0, "e": [[11483, 0], [13011, 0]]},
                {"id": 13011, "s": 18, "o": 2, "c": 2, "vp": 5, "t": 0, "e": [[11420, 0], [11506, 0], [9559, 0]]},
                {"id": 11506, "s": 16, "o": 2, "c": 2, "vp": 50, "t": 2, "e": [[13011, 0], [9737, 0]]},
                # Maginot Line (state 28: river + forest + +0.5 state-28 penalty)
                {"id": 549, "s": 28, "o": 2, "c": 2, "vp": 0, "t": 1, "e": [[9001, 1], [9559, 0]]},
                {"id": 9559, "s": 28, "o": 2, "c": 2, "vp": 10, "t": 1, "e": [[549, 0], [13011, 0]]},
                # Rest of metropolitan France
                {"id": 9737, "s": 19, "o": 2, "c": 2, "vp": 20, "t": 0, "e": [[11506, 0]]},
                {"id": 6613, "s": 20, "o": 2, "c": 2, "vp": 30, "t": 0, "e": []},
                {"id": 11834, "s": 21, "o": 2, "c": 2, "vp": 30, "t": 0, "e": []},
                {"id": 3552, "s": 14, "o": 2, "c": 2, "vp": 45, "t": 0, "e": []},
            ],
        }

        res = cc.calculate_capitulation_planner(st, game_root=NONEXISTENT_GAME_ROOT)
        self.assertTrue(res["available"])
        self.assertEqual(res["data_source"], "live_runtime_memory")
        self.assertAlmostEqual(res["effective_surrender_limit"], 0.30, places=4)
        self.assertEqual(res["surrender_limit_breakdown"]["matched_spirits"][0]["key"], "FRA_disjointed_government")
        self.assertTrue(res["land_vp_sufficient"])
        self.assertEqual(res["recommended_strategy"], "land_vp_blitz")
        cap_pids = [c["province_id"] for c in res["capture_targets"]]
        self.assertIn(11506, cap_pids)
        self.assertNotIn(9559, cap_pids)  # Avoided Maginot state 28
        self.assertEqual(res["capture_targets"][0]["state_id"], 29)
        self.assertTrue(any(c["is_capital"] and c["province_id"] == 11506 for c in res["capture_targets"]))

    def test_3_dijkstra_terrain_localization_and_captured_reduction(self):
        # Also tests Chinese live terrain string normalization ("平原" vs "山地")
        st = _base_state("ATT", 1)
        st["map"] = {
            "available": True,
            "own_country_id": 1,
            "own_tag": "ATT",
            "countries": {"1": "ATT", "2": "DEF"},
            "terrains": ["平原", "山地"],
            "state_cores": {"1": [2], "2": [2], "3": [2]},
            "provinces": [
                {"id": 100, "s": 99, "o": 1, "c": 1, "t": 0, "e": [[101, 0], [201, 0]]},
                {"id": 101, "s": 1, "o": 2, "c": 2, "t": 0, "e": [[100, 0], [102, 0]]},
                {"id": 102, "s": 1, "o": 2, "c": 2, "t": 0, "e": [[101, 0], [103, 0]]},
                {"id": 103, "s": 1, "o": 2, "c": 2, "vp": 10, "t": 0, "e": [[102, 0], [301, 0]]},
                {"id": 301, "s": 1, "o": 2, "c": 2, "vp": 20, "t": 0, "capital": True, "e": [[103, 0]]},
                {"id": 201, "s": 2, "o": 2, "c": 2, "t": 1, "e": [[100, 0], [202, 0]]},
                {"id": 202, "s": 2, "o": 2, "c": 2, "t": 1, "e": [[201, 0], [203, 0]]},
                {"id": 203, "s": 2, "o": 2, "c": 2, "vp": 10, "t": 1, "e": [[202, 0]]},
                {"id": 401, "s": 3, "o": 2, "c": 2, "vp": 5, "t": 0, "e": []},
            ],
        }
        res_full = cc.calculate_capitulation_planner(st, params={"target_tag": "DEF"}, game_root=NONEXISTENT_GAME_ROOT)
        self.assertTrue(res_full["land_vp_sufficient"])
        self.assertAlmostEqual(res_full["total_core_worth"], 458.0, places=2)
        self.assertAlmostEqual(res_full["remaining_worth_needed"], 366.4, places=2)
        self.assertEqual(res_full["capture_targets"][0]["province_id"], 103)
        self.assertEqual(res_full["capture_targets"][0]["dominant_terrain"], "plains")

        by_pid = {r["province_id"]: r for r in res_full["land_reachable_vps"]}
        self.assertAlmostEqual(by_pid[103]["weighted_cost"], 3.0, places=2)
        self.assertAlmostEqual(by_pid[203]["weighted_cost"], 6.9, places=2)

        # Mark 401 captured (c=1) -> already_lost_worth=51.0, remaining_worth_needed drops
        st["map"]["provinces"][-1]["c"] = 1
        res_cap = cc.calculate_capitulation_planner(st, params={"target_tag": "DEF"}, game_root=NONEXISTENT_GAME_ROOT)
        self.assertAlmostEqual(res_cap["already_lost_worth"], 51.0, places=2)
        self.assertAlmostEqual(res_cap["remaining_worth_needed"], 315.4, places=2)
        self.assertGreater(res_cap["current_surrender_progress"], 0.11)

    def test_4_collaboration_government_reduces_limit_and_clamps_at_min(self):
        st = _base_state("GER", 1)
        st["world_live"] = {
            "available": True,
            "countries": [{"country_id": 2, "tag": "POL", "war_support_raw": 60000, "ideas": []}],
        }
        st["map"] = {
            "available": True,
            "own_country_id": 1,
            "own_tag": "GER",
            "countries": {"1": "GER", "2": "POL"},
            "terrains": ["Plains"],
            "state_cores": {"10": [2]},
            "provinces": [
                {"id": 99, "s": 99, "o": 1, "c": 1, "t": 0, "e": [[2, 0]]},
                {"id": 2, "s": 10, "o": 2, "c": 2, "vp": 10, "t": 0, "e": [[99, 0], [1, 0]]},
                {"id": 1, "s": 10, "o": 2, "c": 2, "vp": 30, "t": 0, "e": [[2, 0]]},
            ],
        }
        r0 = cc.calculate_capitulation_planner(st, params={"target_tag": "POL", "collaboration_pct": 0.0})
        self.assertAlmostEqual(r0["effective_surrender_limit"], 0.80, places=4)

        r100 = cc.calculate_capitulation_planner(st, params={"target_tag": "POL", "collaboration_pct": 100.0})
        self.assertAlmostEqual(r100["surrender_limit_breakdown"]["collaboration_delta"], -0.30, places=4)
        self.assertAlmostEqual(r100["effective_surrender_limit"], 0.50, places=4)

        # With live -0.50 spirit + 100% collab (-0.30) => 0.0 clamped to MIN_SURRENDER_LIMIT=0.20
        st["world_live"]["countries"][0]["ideas"] = [_idea("FRA_disjointed_government", -0.50)]
        r_clamp = cc.calculate_capitulation_planner(st, params={"target_tag": "POL", "collaboration_pct": 100.0})
        self.assertAlmostEqual(r_clamp["surrender_limit_breakdown"]["unclamped_limit"], 0.0, places=4)
        self.assertAlmostEqual(r_clamp["effective_surrender_limit"], 0.20, places=4)

    def test_5_faction_major_check_warns_for_minors_alongside_majors(self):
        for minor_tag, major_tag, player_tag in (("MEN", "JAP", "CHI"), ("MAN", "JAP", "CHI"), ("BEL", "FRA", "GER")):
            st = _base_state(player_tag=player_tag, player_cid=1)
            st["politics"]["diplomacy"]["war_opponents"] = [
                {"country_id": 2, "tag": minor_tag},
                {"country_id": 3, "tag": major_tag},
            ]
            st["world_live"] = {
                "available": True,
                "countries": [
                    {"country_id": 2, "tag": minor_tag, "is_major": False, "at_war": True, "faction": {"key": "enemy_fac", "name": "Coalition"}},
                    {"country_id": 3, "tag": major_tag, "is_major": True, "at_war": True, "faction": {"key": "enemy_fac", "name": "Coalition"}},
                ],
            }
            st["map"] = {
                "available": True,
                "own_country_id": 1,
                "own_tag": player_tag,
                "countries": {"1": player_tag, "2": minor_tag, "3": major_tag},
                "terrains": ["Plains"],
                "state_cores": {"1": [2]},
                "provinces": [
                    {"id": 9, "s": 9, "o": 1, "c": 1, "t": 0, "e": [[10, 0]]},
                    {"id": 10, "s": 1, "o": 2, "c": 2, "vp": 10, "t": 0, "e": [[9, 0]]},
                ],
            }
            res = cc.calculate_capitulation_planner(st, params={"target_tag": minor_tag}, game_root=NONEXISTENT_GAME_ROOT)
            self.assertFalse(res["target_is_major"])
            self.assertIn(major_tag, res["other_enemy_majors"])
            self.assertIsNotNone(res["faction_war_warning"])
            self.assertIn("NOT end", res["faction_war_warning"])

    def test_6_sov_vs_fin_eth_vs_ita_and_live_decision_event_scan(self):
        # SOV vs FIN with live FIN_sisu (+0.25) + live decision + FIN_moscow_armistice
        st_fin = _base_state("SOV", 1)
        st_fin["world_live"] = {
            "available": True,
            "countries": [
                {
                    "country_id": 2,
                    "tag": "FIN",
                    "is_major": False,
                    "war_support_raw": 70000,
                    "capital_state_id": 111,
                    "ideas": [_idea("FIN_sisu", 0.25)],
                    "at_war": True,
                }
            ],
        }
        st_fin["politics"]["decisions"]["decisions"] = [
            {"id": 501, "key": "FIN_request_an_armistice_with_moscow", "title": "Moscow Armistice", "can_select": True}
        ]
        st_fin["events"]["events"] = [
            {"id": 701, "key": "AAT_finland_winter_war_surrender", "title": "Winter War Surrender Talks"}
        ]
        st_fin["map"] = {
            "available": True,
            "own_country_id": 1,
            "own_tag": "SOV",
            "countries": {"1": "SOV", "2": "FIN"},
            "terrains": ["Forest", "Urban"],
            "state_cores": {"146": [2], "111": [2]},
            "provinces": [
                {"id": 10, "s": 195, "o": 1, "c": 1, "t": 0, "e": [[11, 0]]},
                {"id": 11, "s": 146, "o": 2, "c": 2, "t": 0, "e": [[10, 0], [12, 0]]},
                {"id": 12, "s": 146, "o": 2, "c": 2, "vp": 5, "t": 0, "e": [[11, 0], [13, 0]]},
                {"id": 13, "s": 111, "o": 2, "c": 2, "vp": 15, "t": 1, "e": [[12, 0]]},
            ],
        }
        res_fin = cc.calculate_capitulation_planner(st_fin, params={"target_tag": "FIN"}, game_root=NONEXISTENT_GAME_ROOT)
        self.assertAlmostEqual(res_fin["effective_surrender_limit"], 1.0, places=4)
        fin_sp_ids = {sp["id"] for sp in res_fin["special_surrender_paths"]}
        self.assertIn("FIN_moscow_armistice", fin_sp_ids)
        self.assertIn("FIN_request_an_armistice_with_moscow", fin_sp_ids)
        self.assertIn("AAT_finland_winter_war_surrender", fin_sp_ids)
        self.assertEqual(res_fin["recommended_strategy"], "special_event_victory")

        # ETH vs ITA -> ETH_white_peace_ITA checking live states 550, 559, 844
        st_eth = _base_state("ETH", 1)
        st_eth["world_live"] = {
            "available": True,
            "countries": [{"country_id": 2, "tag": "ITA", "is_major": True, "capital_state_id": 2, "ideas": []}],
        }
        st_eth["map"] = {
            "available": True,
            "own_country_id": 1,
            "own_tag": "ETH",
            "countries": {"1": "ETH", "2": "ITA"},
            "terrains": ["Hills", "Desert", "Urban"],
            "state_cores": {"2": [2]},
            "provinces": [
                {"id": 20, "s": 271, "o": 1, "c": 1, "t": 0, "e": [[21, 0], [22, 0], [23, 0]]},
                {"id": 21, "s": 550, "o": 2, "c": 2, "vp": 3, "t": 1, "e": [[20, 0]]},
                {"id": 22, "s": 559, "o": 2, "c": 2, "vp": 2, "t": 1, "e": [[20, 0]]},
                {"id": 23, "s": 844, "o": 2, "c": 2, "vp": 1, "t": 1, "e": [[20, 0]]},
                {"id": 200, "s": 2, "o": 2, "c": 2, "vp": 40, "coast": True, "port": True, "t": 2, "e": []},
            ],
        }
        res_eth = cc.calculate_capitulation_planner(st_eth, params={"target_tag": "ITA"}, game_root=NONEXISTENT_GAME_ROOT)
        self.assertFalse(res_eth["land_vp_sufficient"])
        eth_sp = {sp["id"]: sp for sp in res_eth["special_surrender_paths"]}
        self.assertIn("ETH_white_peace_ITA", eth_sp)
        self.assertEqual([s["state_id"] for s in eth_sp["ETH_white_peace_ITA"]["remaining_states_to_liberate"]], [550, 559, 844])
        self.assertEqual(res_eth["recommended_strategy"], "special_event_victory")

    def test_runtime_map_unavailable_and_allies_strait_modifiers(self):
        # Empty / missing state["map"] returns RUNTIME_MAP_UNAVAILABLE cleanly
        for st in ({}, None):
            r0 = cc.calculate_capitulation_planner(st)
            self.assertFalse(r0["available"])
            self.assertEqual(r0["reason"], "NO_TARGET_COUNTRY")
            self.assertEqual(r0["data_source"], "live_runtime_memory")

        st_nomap = _base_state("GER", 1)
        st_nomap["strategic_plan"]["current_plan"]["war_plan"] = [{"target_tag": "POL"}]
        r_nomap = cc.calculate_capitulation_planner(st_nomap, game_root=NONEXISTENT_GAME_ROOT)
        self.assertFalse(r_nomap["available"])
        self.assertEqual(r_nomap["reason"], "RUNTIME_MAP_UNAVAILABLE")
        self.assertEqual(r_nomap["data_source"], "live_runtime_memory")

        # Allies front & strait (kind=3) with assume_naval_capability=False vs True
        st_strait = _base_state("ENG", 1)
        st_strait["politics"]["diplomacy"]["allies_in_war"] = [{"country_id": 3, "tag": "FRA"}]
        st_strait["world_live"] = {
            "available": True,
            "countries": [{"country_id": 2, "tag": "DEN", "war_support_raw": 25000, "ideas": []}],
        }
        st_strait["map"] = {
            "available": True,
            "own_country_id": 1,
            "own_tag": "ENG",
            "countries": {"1": "ENG", "2": "DEN", "3": "FRA"},
            "terrains": ["Plains"],
            "state_cores": {"1": [2], "2": [2]},
            "provinces": [
                {"id": 10, "s": 99, "o": 3, "c": 3, "t": 0, "e": [[11, 0]]},
                {"id": 11, "s": 1, "o": 2, "c": 2, "vp": 5, "coast": True, "port": True, "t": 0, "e": [[10, 0], [12, 3]]},
                {"id": 12, "s": 2, "o": 2, "c": 2, "vp": 20, "coast": True, "port": True, "t": 0, "e": [[11, 3]]},
            ],
        }
        r_no_ally = cc.calculate_capitulation_planner(
            st_strait, params={"target_tag": "DEN", "include_allies_front": False}
        )
        self.assertAlmostEqual(r_no_ally["effective_surrender_limit"], 0.65, places=4)
        self.assertFalse(r_no_ally["land_vp_sufficient"])

        r_naval = cc.calculate_capitulation_planner(
            st_strait, params={"target_tag": "DEN", "include_allies_front": True, "assume_naval_capability": True}
        )
        self.assertTrue(r_naval["land_vp_sufficient"])
        self.assertEqual(r_naval["recommended_strategy"], "land_vp_blitz")


if __name__ == "__main__":
    unittest.main()

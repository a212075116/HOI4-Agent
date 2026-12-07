"""100% pure live-runtime unit tests for `xp_calculator.py` (zero disk scanning)."""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
TOOLS_DIR = ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import xp_calculator as xpc  # noqa: E402

NONEXISTENT_GAME_ROOT = "/nonexistent/hoi4_dir/must_never_be_scanned"


def _base_state(tag="CHI", cid=10, *, year=1936, month=1, day=1, pp=160.0, at_war=False):
    return {
        "snapshot": {
            "session": {"id": "1-0000000000000001"},
            "world": {"incarnation": 1},
            "state": {
                "date": {"raw": 100, "year": year, "month": month, "day": day, "hour": 1},
                "player_country": {"id": cid, "tag": tag},
            },
        },
        "research": {"country": {"id": cid, "tag": tag}},
        "politics": {
            "fixed_scale": 100000,
            "political_power_raw": int(pp * 100000),
            "daily_political_power_raw": 200000,
            "doctrine_xp": {"available": True, "army": 0.0, "navy": 0.0, "air": 0.0},
            "advisors": {"available": True, "candidates": []},
            "ideas_available": True,
            "ideas": [],
            "diplomacy": {"available": True, "war_opponents": []},
        },
        "military": {
            "war_context": {"at_war": at_war},
            "units": [],
            "armies": {"available": True, "supported_actions": ["military.army_training"], "targets": []},
            "training": {"templates": []},
            "air": {"available": True, "supported_actions": ["air.training"], "wings": []},
            "navy": {"available": True, "fleets": []},
        },
        "production": {
            "fuel": {
                "available": True,
                "stock_q15_raw": str(32768 * 50000),
                "capacity_q15_raw": str(32768 * 100000),
                "capacity_ratio_raw": 50000,
                "daily_net_q15_raw": str(32768 * 50),
            }
        },
        "world_live": {"available": True, "countries": []},
    }


def _make_units(count):
    return [{"id": f"00000001{i:08x}", "province": 1000 + i, "destination": 0} for i in range(1, count + 1)]


class PureRuntimeXpCalculatorTests(unittest.TestCase):
    def test_1_chi_opening_chen_jitang_plus_exercise_combo(self):
        st = _base_state("CHI", 10, pp=165.0, at_war=False)
        units = _make_units(57)
        st["military"]["units"] = units
        st["military"]["training"]["templates"] = [
            {
                "index": 0,
                "name": "Juntuang (4-bat)",
                "composition": {"available": True, "regiments": {"cells": [{"key": "infantry"}] * 4}, "support": {"cells": []}},
                "combat_stats": {"available": True, "ic_cost_raw": 220000, "scale": 1000},
            },
            {
                "index": 1,
                "name": "Elite 9-Inf",
                "composition": {"available": True, "regiments": {"cells": [{"key": "infantry"}] * 9}, "support": {"cells": [{"key": "artillery"}]}},
                "combat_stats": {"available": True, "ic_cost_raw": 540000, "scale": 1000},
            },
        ]
        st["military"]["armies"]["targets"] = [
            {
                "index": 1,
                "id": "0000000200000001",
                "members": [u["id"] for u in units[:30]],
                "training": {"enabled": False, "can_request_start": True, "can_request_stop": False},
                "battle_plan_tree": {"available": True, "orders": []},
            },
            {
                "index": 2,
                "id": "0000000200000002",
                "members": [u["id"] for u in units[30:]],
                "training": {"enabled": False, "can_request_start": True, "can_request_stop": False},
                "battle_plan_tree": {"available": True, "orders": []},
            },
        ]
        st["politics"]["advisors"]["candidates"] = [
            {
                "id": 77,
                "name": "\x11YChen Jitang\x11!",
                "category": "army_chief",
                "traits": ["army_chief_defensive_2"],
                "trait_effects": [
                    {"trait": "army_chief_defensive_2", "values": [{"key": "experience_gain_army", "value_decimal": "0.30000"}]}
                ],
                "political_power_cost_raw": "15000000",
                "installed": False,
                "can_appoint": True,
            }
        ]

        res = xpc.calculate_xp_optimizer(
            st,
            params={"target_domain": "army", "target_army_xp": 75.0},
            game_root=NONEXISTENT_GAME_ROOT,
        )
        self.assertTrue(res["available"])
        self.assertEqual(res["data_source"], "live_runtime_memory")
        army = res["army"]
        self.assertEqual(army["current_xp"], 0.0)
        self.assertEqual(army["target_xp"], 75.0)
        self.assertEqual(army["xp_needed"], 75.0)

        adv_opt = next(o for o in army["options"] if o["kind"] == "advisor")
        self.assertEqual(adv_opt["estimated_daily_attrition_ic"], 0.0)
        self.assertTrue(adv_opt["zero_attrition"])
        self.assertAlmostEqual(adv_opt["daily_xp_gain"], 0.30, places=3)

        full_ex = next(o for o in army["options"] if o["option_id"] == "full_army_exercise")
        combo = army["fastest_combo"]
        self.assertGreater(combo["combined_daily_xp"], full_ex["daily_xp_gain"] + 0.25)
        self.assertLess(combo["days_to_target"], full_ex["days_to_target_alone"] * 0.5)
        self.assertIsNotNone(combo["projected_target_date"])

        ops = [a["operation"] for a in army["ready_actions"]]
        self.assertIn("politics.appoint_advisor", ops)
        self.assertIn("military.army_training", ops)

        # prefer_zero_attrition skips rifle-draining exercise in fastest_combo
        zero_res = xpc.calculate_xp_optimizer(
            st,
            params={"target_domain": "army", "target_xp": 75.0, "prefer_zero_attrition": True},
            game_root=NONEXISTENT_GAME_ROOT,
        )
        self.assertEqual(zero_res["army"]["fastest_combo"]["estimated_daily_attrition_ic"], 0.0)
        self.assertTrue(zero_res["army"]["fastest_combo"]["zero_attrition"])
        self.assertEqual(zero_res["army"]["options"][0]["kind"], "advisor")

    def test_2_peacetime_one_div_training_only_when_not_at_war(self):
        st_peace = _base_state("CHI", 10, at_war=False)
        st_peace["military"]["units"] = _make_units(50)
        st_peace["military"]["training"]["templates"] = [
            {
                "index": 0,
                "name": "Small 4-Bat",
                "composition": {"available": True, "regiments": {"cells": [{"key": "infantry"}] * 4}, "support": {"cells": []}},
                "combat_stats": {"available": True, "ic_cost": 200.0},
            },
            {
                "index": 1,
                "name": "Large 12-Bat",
                "composition": {"available": True, "regiments": {"cells": [{"key": "infantry"}] * 12}, "support": {"cells": []}},
                "combat_stats": {"available": True, "ic_cost": 600.0},
            },
        ]

        res_peace = xpc.calculate_xp_optimizer(
            st_peace,
            params={"target_domain": "army"},
            game_root=NONEXISTENT_GAME_ROOT,
        )
        peace_ids = [o["option_id"] for o in res_peace["army"]["options"]]
        self.assertIn("full_army_exercise", peace_ids)
        self.assertIn("single_army_exercise", peace_ids)
        self.assertIn("peacetime_high_ratio_one_div_training", peace_ids)
        one_div = next(o for o in res_peace["army"]["options"] if o["option_id"] == "peacetime_high_ratio_one_div_training")
        self.assertEqual(one_div["exercising_ratio"], 1.0)
        self.assertEqual(one_div["exercising_divisions"], 1)
        self.assertGreaterEqual(one_div["attrition_reduction_vs_full_pct"], 85.0)

        # When at_war == True, peacetime_high_ratio_one_div_training MUST be suppressed!
        st_war = _base_state("CHI", 10, at_war=True)
        st_war["military"]["units"] = st_peace["military"]["units"]
        st_war["military"]["training"]["templates"] = st_peace["military"]["training"]["templates"]
        res_war = xpc.calculate_xp_optimizer(
            st_war,
            params={"target_domain": "army"},
            game_root=NONEXISTENT_GAME_ROOT,
        )
        war_ids = [o["option_id"] for o in res_war["army"]["options"]]
        self.assertNotIn("peacetime_high_ratio_one_div_training", war_ids)
        self.assertIn("at_war_peacetime_one_div_disabled", res_war["army"]["warnings"])

    def test_3_low_fuel_warning_prefers_air_and_navy_chiefs_over_exercise(self):
        st = _base_state("JAP", 20, pp=200.0, at_war=False)
        st["production"]["fuel"] = {
            "available": True,
            "stock_q15_raw": str(32768 * 1200),
            "capacity_q15_raw": str(32768 * 10000),
            "capacity_ratio_raw": 12000,  # 12% < 20% floor
            "daily_net_q15_raw": str(-32768 * 40),
        }
        st["military"]["air"]["wings"] = [
            {"id": "0000000300000001", "aircraft_count": 100, "training": False, "can_start_training": True},
            {"id": "0000000300000002", "aircraft_count": 100, "training": False, "can_start_training": True},
        ]
        st["military"]["navy"]["fleets"] = [
            {
                "id": "0000000400000001",
                "name": "Combined Fleet",
                "task_forces": [{"id": "0000000500000001", "ships": ["s1"] * 40}],
            }
        ]
        st["politics"]["advisors"]["candidates"] = [
            {
                "id": 101,
                "name": "Air Chief Reformer",
                "category": "air_chief",
                "traits": ["air_chief_ground_support_2"],
                "trait_effects": [],
                "political_power_cost_raw": "15000000",
                "installed": False,
                "can_appoint": True,
            },
            {
                "id": 102,
                "name": "Navy Chief Decisive",
                "category": "navy_chief",
                "traits": ["navy_chief_decisive_battle_3"],
                "trait_effects": [],
                "political_power_cost_raw": "15000000",
                "installed": False,
                "can_appoint": True,
            },
        ]

        res = xpc.calculate_xp_optimizer(
            st,
            params={"target_domain": "all", "target_air_xp": 50.0, "target_navy_xp": 50.0},
            game_root=NONEXISTENT_GAME_ROOT,
        )
        air = res["air"]
        navy = res["navy"]
        self.assertIn("low_fuel_prefer_chief_over_exercise", air["warnings"])
        self.assertIn("low_fuel_prefer_chief_over_exercise", navy["warnings"])
        self.assertEqual(air["fuel_safety"]["safe_exercise_days_before_20pct_fuel"], 0.0)
        self.assertEqual(air["options"][0]["kind"], "advisor")
        self.assertEqual(navy["options"][0]["kind"], "advisor")
        self.assertAlmostEqual(air["appointable_xp_advisors"][0]["daily_xp"], 0.30, places=3)
        self.assertAlmostEqual(navy["appointable_xp_advisors"][0]["daily_xp"], 0.40, places=3)
        self.assertEqual(air["fastest_combo"]["estimated_daily_fuel"], 0.0)
        self.assertEqual([a["operation"] for a in air["fastest_combo"]["actions"]], ["politics.appoint_advisor"])

        # Contrast: abundant fuel allows air.training in combo and ready_actions
        st_rich = _base_state("JAP", 20, pp=200.0, at_war=False)
        st_rich["military"]["air"]["wings"] = st["military"]["air"]["wings"]
        st_rich["politics"]["advisors"]["candidates"] = st["politics"]["advisors"]["candidates"]
        res_rich = xpc.calculate_xp_optimizer(st_rich, params={"target_domain": "air"}, game_root=NONEXISTENT_GAME_ROOT)
        self.assertNotIn("low_fuel_prefer_chief_over_exercise", res_rich["air"]["warnings"])
        self.assertGreater(res_rich["air"]["fastest_combo"]["estimated_daily_fuel"], 0.0)
        self.assertIn("air.training", [a["operation"] for a in res_rich["air"]["ready_actions"]])

    def test_4_world_live_theaters_spirits_pp_gated_and_blocked_armies(self):
        st = _base_state("CHI", 10, pp=50.0, at_war=False)
        st["world_live"] = {
            "available": True,
            "countries": [
                {"country_id": 10, "tag": "CHI", "at_war": False},
                {"country_id": 30, "tag": "ITA", "at_war": True, "war_enemy_tags": ["ETH"]},
                {"country_id": 31, "tag": "ETH", "at_war": True, "war_enemy_tags": ["ITA"]},
                {"country_id": 32, "tag": "SPR", "at_war": True},
            ],
        }
        st["politics"]["ideas"] = [
            {
                "id": 201,
                "key": "relief_of_command_spirit",
                "category": "army_spirit",
                "currency": "army_xp",
                "cost": 35,
                "installed": True,
                "effects": {
                    "values": [
                        {"key": "experience_gain_army_factor", "value_decimal": "0.10"},
                        {"key": "land_doctrine_cost_factor", "value_decimal": "-0.10"},
                    ]
                },
            }
        ]
        st["politics"]["advisors"]["candidates"] = [
            {
                "id": 88,
                "name": "Chen Cheng",
                "category": "theorist",
                "traits": ["military_theorist"],
                "trait_effects": [],
                "political_power_cost_raw": "15000000",
                "installed": False,
                "can_appoint": False,
                "eligible_except_funds": True,
            }
        ]
        st["military"]["units"] = _make_units(10)
        st["military"]["armies"]["targets"] = [
            {
                "index": 1,
                "id": "0000000200000001",
                "members": [u["id"] for u in st["military"]["units"]],
                "training": {"enabled": False, "can_request_start": False},
                "battle_plan_tree": {"available": True, "orders": [{"id": 9, "native_type": 2}]},
            }
        ]

        res = xpc.calculate_xp_optimizer(st, params={"target_domain": "army"}, game_root=NONEXISTENT_GAME_ROOT)
        self.assertEqual(res["data_source"], "live_runtime_memory")
        theaters = [t["theater"] for t in res["active_world_war_theaters"]]
        self.assertIn("ITA vs ETH", theaters)
        self.assertIn("SPR (active war)", theaters)
        self.assertEqual(len([t for t in theaters if "ITA" in t or "ETH" in t]), 1)  # deduplicated pair
        self.assertFalse(res["active_world_war_theaters"][0]["native_bridge_supported"])

        army = res["army"]
        self.assertIn("armies_have_frontline_orders_blocking_exercise", army["warnings"])
        self.assertEqual(len(army["appointable_xp_advisors"]), 1)
        theo = army["appointable_xp_advisors"][0]
        self.assertTrue(theo["eligible_except_funds"])
        self.assertFalse(theo["affordable_now"])
        self.assertAlmostEqual(theo["daily_xp"], 0.05, places=3)
        self.assertEqual(len(army["officer_corps_spirits"]), 1)
        self.assertEqual(army["fastest_combo"]["actions"][0]["status"], "wait_for_pp")


if __name__ == "__main__":
    unittest.main()

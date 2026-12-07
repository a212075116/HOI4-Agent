"""Pure-runtime unit tests for infrastructure, conversion ROI, and law tradeoff calculators."""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
TOOLS_DIR = ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import infra_law_calculators as ilc  # noqa: E402


def _base_snapshot(year=1936, month=1, day=1, at_war=False, tag="GER"):
    return {
        "session": {"id": "1-0000000000000001"},
        "world": {"incarnation": 1},
        "mode": "singleplayer",
        "action_revision": 10,
        "state": {
            "date": {"year": year, "month": month, "day": day, "hour": 1},
            "player_country": {"id": 1, "tag": tag},
            "at_war": at_war,
        },
    }


class InfraAndConversionRoiTests(unittest.TestCase):
    def test_high_resource_state_jackpot_vs_two_slot_zero_resource_state(self):
        state = {
            "snapshot": _base_snapshot(1936, 6, 1),
            "construction": {
                "civilian_factories": 32,
                "military_factories": 20,
                "building_types": {
                    "industrial_complex": 0,
                    "arms_factory": 1,
                    "infrastructure": 3,
                    "dockyard": 2,
                    "synthetic_refinery": 7,
                },
                "locations": [
                    {
                        "id": 51,
                        "name": "Rhineland",
                        "infrastructure": 3,
                        "shared_slots_free": 3,
                        "resources": {"steel": 40},
                        "can_queue_types": [0, 1, 3, 7],
                    },
                    {
                        "id": 5,
                        "name": "Ostpreussen",
                        "infrastructure": 2,
                        "free_slots": 2,
                        "resources": {},
                        "can_queue_types": [0, 1, 2, 3, 7],
                    },
                    {
                        "id": 64,
                        "name": "Brandenburg",
                        "infrastructure": 2,
                        "free_slots": 10,
                        "resources": {},
                        "can_queue_types": [0, 1, 3, 7],
                    },
                ],
            },
            "production": {
                "resource_deficits": {"steel": -8},
            },
            "politics": {
                "laws": [
                    {"id": 10, "name": "partial_economic_mobilisation", "group": "economy", "installed": True},
                    {"id": 20, "name": "export_focus", "group": "trade_laws", "installed": True},
                ]
            },
        }

        res = ilc.calculate_infrastructure_and_conversion_roi(
            state,
            params={"planned_building_type": "arms_factory"},
            game_root="Z:/nonexistent_path_must_be_ignored",
        )
        self.assertTrue(res["available"])
        self.assertEqual(res["data_source"], "live_runtime_memory")

        by_id = {row["state_id"]: row for row in res["state_infra_rankings"]}
        # State 51: 40 steel * 20% = +8 steel = 1 CIV = 10,800 IC >> 3,750 IC infra cost
        self.assertEqual(by_id[51]["verdict"], "upgrade_infra_first_resource_jackpot")
        self.assertAlmostEqual(by_id[51]["equivalent_civs_saved"], 1.0, places=3)
        self.assertAlmostEqual(by_id[51]["resource_ic_equivalent"], 10800.0, places=1)
        self.assertFalse(by_id[51]["worth_for_build_speed_alone"])
        self.assertGreater(by_id[51]["net_roi_ratio"], 2.0)
        self.assertEqual(by_id[51]["ready_action"]["operation"], "construction.queue")
        self.assertEqual(by_id[51]["ready_action"]["secondary"], 3)

        # State 5: 2 slots, 0 resources -> break-even is 7 MILs > 2 slots -> build directly
        self.assertEqual(by_id[5]["verdict"], "build_factories_directly")
        self.assertFalse(by_id[5]["worth_for_build_speed_alone"])
        self.assertEqual(by_id[5]["resource_ic_equivalent"], 0.0)
        self.assertNotIn("ready_action", by_id[5])

        # State 64: 10 slots, 0 resources, infra 2 -> break-even 7 <= 10 -> upgrade for slots
        self.assertEqual(by_id[64]["verdict"], "upgrade_infra_first_build_slots")
        self.assertTrue(by_id[64]["worth_for_build_speed_alone"])
        self.assertEqual(by_id[64]["break_even_buildings"], 7)

        # Module C covers all 4 building types with exact base costs
        slot_prio = res["multi_building_slot_priority"]
        self.assertEqual(slot_prio["arms_factory"]["base_cost_ic"], 7200)
        self.assertEqual(slot_prio["industrial_complex"]["base_cost_ic"], 10800)
        self.assertEqual(slot_prio["dockyard"]["base_cost_ic"], 6400)
        self.assertEqual(slot_prio["synthetic_refinery"]["base_cost_ic"], 14500)
        self.assertEqual(slot_prio["dockyard"]["top_states"][0]["state_id"], 5)

    def test_short_6m_war_economy_favors_conversion_vs_long_36m_horizon(self):
        base_state = {
            "snapshot": _base_snapshot(1939, 3, 1),
            "construction": {
                "civilian_factories": 30,
                "military_factories": 20,
                "factory_allocation": {
                    "available": True,
                    "effective_total": 30,
                    "consumer_goods": 6,
                    "trade_imports": 0,
                },
                "locations": [
                    {"id": 64, "name": "Brandenburg", "infrastructure": 4, "free_slots": 8},
                ],
            },
            "politics": {
                "laws": [
                    {"id": 11, "name": "war_economy", "group": "economy", "installed": True},
                    {"id": 21, "name": "export_focus", "group": "trade_laws", "installed": True},
                ]
            },
        }

        # 6-month pre-war horizon under war_economy (-30% conversion discount -> 2800 IC)
        short_res = ilc.calculate_infrastructure_and_conversion_roi(
            base_state, params={"target_war_date": "1939-09-01"}
        )
        conv_short = short_res["conversion_vs_new_mil"]
        self.assertEqual(conv_short["conversion_cost_ic"], 2800)
        self.assertEqual(conv_short["convert_now_vs_new_mil"]["winner"], "convert_civ_to_mil")
        self.assertEqual(conv_short["recommended_strategy"], "convert_civ_to_mil_now")
        self.assertGreater(
            conv_short["convert_immediately"]["cumulative_mil_days"],
            conv_short["new_mil_only"]["cumulative_mil_days"],
        )
        self.assertGreater(
            conv_short["convert_immediately"]["mil_at_war"],
            conv_short["new_mil_only"]["mil_at_war"],
        )
        self.assertGreater(conv_short["optimal_conversion_start_months_before_war"], 0)

        # 36-month long horizon (1936-01-01 -> 1939-01-01 via war_plan default)
        long_state = dict(base_state)
        long_state["snapshot"] = _base_snapshot(1936, 1, 1)
        long_state["strategic_plan"] = {
            "current_plan": {"war_plan": [{"target_tag": "POL", "not_before": "1939-01-01"}]}
        }
        long_res = ilc.calculate_infrastructure_and_conversion_roi(long_state)
        conv_long = long_res["conversion_vs_new_mil"]
        self.assertEqual(long_res["target_war_date"], "1939-01-01")
        self.assertEqual(long_res["target_war_date_source"], "war_plan")
        self.assertEqual(conv_long["convert_now_vs_new_mil"]["winner"], "build_new_mils")
        self.assertEqual(conv_long["recommended_strategy"], "keep_civs_and_build_new_mils")
        self.assertTrue(any("destroys long-term CIV" in w for w in conv_long["warnings"]))


class LawTradeoffCalculatorTests(unittest.TestCase):
    def test_industrial_major_surplus_wins_free_trade_vs_starved_minor_avoids_trap(self):
        # Industrial major (GER-like): large surplus steel, big CIV/MIL base, 4 research slots
        ger_state = {
            "snapshot": _base_snapshot(1936, 3, 1, at_war=False, tag="GER"),
            "politics": {
                "pp": 200.0,
                "stability_raw": 75000,
                "war_support_raw": 60000,
                "laws": [
                    {"id": 100, "name": "export_focus", "group": "trade_laws", "installed": True, "cost_raw": 15000000},
                    {"id": 101, "name": "free_trade", "group": "trade_laws", "installed": False, "can_select": True, "cost_raw": 15000000},
                    {"id": 102, "name": "limited_exports", "group": "trade_laws", "installed": False, "can_select": True, "cost_raw": 15000000},
                    {"id": 103, "name": "closed_economy", "group": "trade_laws", "installed": False, "can_select": False, "cost_raw": 15000000},
                    {"id": 200, "name": "partial_economic_mobilisation", "group": "economy", "installed": True},
                    {"id": 300, "name": "limited_conscription", "group": "mobilization_laws", "installed": True},
                ],
            },
            "construction": {
                "civilian_factories": 60,
                "military_factories": 40,
                "factory_allocation": {
                    "available": True,
                    "effective_total": 60,
                    "construction": 45,
                    "unallocated": 0,
                    "consumer_goods": 15,
                    "trade_exports": 3,
                },
            },
            "production": {
                "military_factories": 40,
                "resources": {
                    "available": True,
                    "entries": [
                        {"name": "steel", "produced": 120, "consumed": 20, "imported": 0, "balance": 40},
                    ],
                },
            },
            "research": {"slot_count": 4},
            "military": {"training": {"free_manpower": 400000}},
        }
        ger_res = ilc.calculate_law_tradeoff_calculator(ger_state, game_root="Z:/ignored")
        self.assertEqual(ger_res["data_source"], "live_runtime_memory")
        t_ger = ger_res["trade_law_analysis"]
        self.assertEqual(t_ger["recommended_trade_law"], "free_trade")
        free_row = next(r for r in t_ger["trade_law_comparison"] if r["law"] == "free_trade")
        self.assertEqual(free_row["extra_import_civs"], 0)
        self.assertGreater(free_row["net_effective_civ_change"], 0.0)
        self.assertGreater(free_row["net_effective_mil_change"], 0.0)
        self.assertGreater(free_row["research_slot_days_gained_per_year"], 70.0)
        self.assertEqual(t_ger["ready_action"]["parameter"], 101)

        # Resource-starved wartime minor (CHI/JAP-like): tight resources & small CIV pool
        minor_state = {
            "snapshot": _base_snapshot(1938, 6, 1, at_war=True, tag="CHI"),
            "politics": {
                "pp": 200.0,
                "stability_raw": 55000,
                "war_support_raw": 80000,
                "laws": [
                    {"id": 102, "name": "limited_exports", "group": "trade_laws", "installed": True, "cost_raw": 15000000},
                    {"id": 101, "name": "free_trade", "group": "trade_laws", "installed": False, "can_select": True, "cost_raw": 15000000},
                    {"id": 103, "name": "closed_economy", "group": "trade_laws", "installed": False, "can_select": True, "cost_raw": 15000000},
                    {"id": 201, "name": "war_economy", "group": "economy", "installed": True},
                    {"id": 301, "name": "extensive_conscription", "group": "mobilization_laws", "installed": True},
                ],
            },
            "construction": {
                "civilian_factories": 12,
                "military_factories": 18,
                "factory_allocation": {
                    "available": True,
                    "effective_total": 12,
                    "construction": 7,
                    "unallocated": 0,
                    "consumer_goods": 3,
                    "trade_imports": 2,
                },
            },
            "production": {
                "military_factories": 18,
                "resources": {
                    "available": True,
                    "entries": [
                        {"name": "steel", "produced": 32, "consumed": 26, "imported": 8, "balance": -2},
                        {"name": "tungsten", "produced": 16, "consumed": 14, "imported": 0, "balance": -2},
                        {"name": "oil", "produced": 16, "consumed": 14, "imported": 0, "balance": -2},
                    ],
                },
            },
            "research": {"slot_count": 3},
            "military": {"land": {"unit_count": 30}, "training": {"free_manpower": 500000}},
        }
        minor_res = ilc.calculate_law_tradeoff_calculator(minor_state)
        t_minor = minor_res["trade_law_analysis"]
        self.assertNotEqual(t_minor["recommended_trade_law"], "free_trade")
        minor_free = next(r for r in t_minor["trade_law_comparison"] if r["law"] == "free_trade")
        self.assertGreaterEqual(minor_free["extra_import_civs"], 6)
        self.assertLess(minor_free["net_effective_civ_change"], -4.0)

    def test_conscription_penalty_guard_and_total_mobilization_wipeout_audit(self):
        state = {
            "snapshot": _base_snapshot(1940, 2, 1, at_war=True, tag="GER"),
            "politics": {
                "pp": 220.0,
                "stability_raw": 80000,
                "war_support_raw": 85000,
                "laws": [
                    {"id": 10, "name": "limited_conscription", "group": "mobilization_laws", "installed": True},
                    {"id": 11, "name": "extensive_conscription", "group": "mobilization_laws", "installed": False, "can_select": True, "cost_raw": 15000000},
                    {"id": 12, "name": "service_by_requirement", "group": "mobilization_laws", "installed": False, "can_select": True, "cost_raw": 15000000},
                    {"id": 20, "name": "partial_economic_mobilisation", "group": "economy", "installed": True},
                    {"id": 21, "name": "war_economy", "group": "economy", "installed": False, "can_select": True, "cost_raw": 15000000},
                    {"id": 22, "name": "tot_economic_mobilisation", "group": "economy", "installed": False, "can_select": True, "cost_raw": 15000000},
                    {"id": 30, "name": "export_focus", "group": "trade_laws", "installed": True},
                ],
            },
            "construction": {
                "civilian_factories": 80,
                "military_factories": 60,
                "available_civilian_factories": 60,
            },
            "production": {"military_factories": 60},
            "research": {"slot_count": 4},
            "military": {
                "land": {"unit_count": 10},
                "training": {
                    "free_manpower": 450000,
                    "templates": [{"index": 0, "name": "Infantry", "required_manpower": 10000}],
                },
            },
        }

        res = ilc.calculate_law_tradeoff_calculator(
            state, params={"monthly_manpower_burn": 30000, "target_divisions_to_raise": 5}
        )
        con = res["conscription_analysis"]
        # 450,000 - 50,000 = 400,000 / (30,000 / 30 = 1,000/day) = 400 days
        self.assertEqual(con["effective_free_manpower"], 400000)
        self.assertEqual(con["days_until_manpower_exhaustion"], 400)
        self.assertIsNotNone(con["latest_switch_date"])
        self.assertTrue(con["ample_manpower"])
        self.assertIsNotNone(con["premature_service_by_requirement_warning"])
        self.assertIn("-10%", con["premature_service_by_requirement_warning"])
        self.assertEqual(con["recommended_conscription_law"], "limited_conscription")
        self.assertIsNone(con["ready_action"])

        # Total Mobilization audit under limited_conscription (2.5% < 3.0%) must flag wipeout risk!
        econ = res["economy_law_analysis"]
        audit = econ["total_mobilization_manpower_audit"]
        self.assertTrue(audit["manpower_wipeout_risk"])
        self.assertFalse(audit["safe_for_manpower"])
        self.assertEqual(audit["projected_recruitable_pct"], 0.0)
        self.assertTrue(any("WIPEOUT RISK" in w for w in econ["warnings"]))
        # Should pick safe war_economy (id=21) instead of suicidal tot_economic_mobilisation (id=22)
        self.assertEqual(econ["recommended_economy_law"], "war_economy")
        self.assertEqual(econ["ready_action"]["parameter"], 21)

        # Verify that switching to extensive_conscription (5.0% > 3.0%) clears wipeout risk
        safe_state = {
            **state,
            "politics": {
                **state["politics"],
                "laws": [
                    {"id": 11, "name": "extensive_conscription", "group": "mobilization_laws", "installed": True},
                    {"id": 20, "name": "war_economy", "group": "economy", "installed": True},
                    {"id": 22, "name": "tot_economic_mobilisation", "group": "economy", "installed": False, "can_select": True, "cost_raw": 15000000},
                    {"id": 30, "name": "export_focus", "group": "trade_laws", "installed": True},
                ],
            },
        }
        safe_res = ilc.calculate_law_tradeoff_calculator(safe_state)
        safe_audit = safe_res["economy_law_analysis"]["total_mobilization_manpower_audit"]
        self.assertFalse(safe_audit["manpower_wipeout_risk"])
        self.assertTrue(safe_audit["safe_for_manpower"])
        self.assertEqual(safe_audit["projected_recruitable_pct"], 2.0)
        self.assertEqual(safe_res["economy_law_analysis"]["recommended_economy_law"], "tot_economic_mobilisation")


if __name__ == "__main__":
    unittest.main()

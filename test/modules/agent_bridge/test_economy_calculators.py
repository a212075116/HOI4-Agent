"""Offline unit tests for economy, production, and trade ROI calculators."""

import copy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
TOOLS_DIR = ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import economy_calculators as ec  # noqa: E402
import episode  # noqa: E402


def _make_base_state():
    return {
        "snapshot": {
            "session": {"id": "1-0000000000000001"},
            "world": {"incarnation": 2},
            "mode": "singleplayer",
            "time": {"paused": True},
            "action_revision": 7,
            "state": {
                "date": {"raw": 100, "year": 1936, "month": 1, "day": 1, "hour": 1},
                "player_country": {"id": 1, "tag": "GER"},
            },
            "capabilities": {
                "actions": {
                    "available": True,
                    "allowed": ["time.wait", "production.assign", "trade.import", "trade.cancel"],
                }
            },
        },
        "construction": {
            "civilian_factories": 32,
            "military_factories": 20,
            "available_civilian_factories": 22,
            "factory_allocation": {
                "available": True,
                "effective_total": 32,
                "construction": 15,
                "unallocated": 7,
                "consumer_goods": 8,
                "trade_imports": 2,
                "special_projects": 0,
                "licensed_production": 0,
                "contract_payments": 0,
            },
            "locations": [
                {
                    "id": 64,
                    "can_queue_civilian": True,
                    "can_queue_military": True,
                    "decision_info": {
                        "state_name": "\x11YBrandenburg\x11!",
                        "shared_slots": {"free": 6, "total": 12},
                        "buildings": [{"name": "infrastructure", "level": 5}],
                    },
                },
                {
                    "id": 51,
                    "can_queue_civilian": True,
                    "can_queue_military": True,
                    "decision_info": {
                        "state_name": "Rhineland",
                        "shared_slots": {"free": 8, "total": 12},
                        "buildings": [{"name": "infrastructure", "level": 4}],
                    },
                },
                {
                    "id": 5,
                    "can_queue_civilian": True,
                    "can_queue_military": True,
                    "decision_info": {
                        "state_name": "Ostpreussen",
                        "shared_slots": {"free": 4, "total": 8},
                        "buildings": [{"name": "infrastructure", "level": 3}],
                    },
                },
            ],
        },
        "production": {
            "military_factories": 20,
            "available_military_factories": 0,
            "lines": [
                {
                    "line": 0,
                    "equipment": "infantry_equipment_1",
                    "requested_factories": 12,
                    "active_factories": 12,
                    "efficiency": {"available": True, "ratio_scale": 100000, "ratio_raw": 80000},
                    "resource_allocation": {
                        "available": True,
                        "fixed_scale": 100000,
                        "output_factor_adjustment_raw": 0,
                        "entries": [
                            {"name": "steel", "supplied_raw": "2400000", "shortfall_raw": "0", "required_raw": "2400000"}
                        ],
                    },
                },
                {
                    "line": 1,
                    "equipment": "artillery_equipment_1",
                    "requested_factories": 3,
                    "active_factories": 3,
                    "efficiency": {"available": True, "ratio_scale": 100000, "ratio_raw": 50000},
                    "resource_allocation": {
                        "available": True,
                        "fixed_scale": 100000,
                        "output_factor_adjustment_raw": -50000,
                        "entries": [
                            {"name": "steel", "supplied_raw": "600000", "shortfall_raw": "0", "required_raw": "600000"},
                            {"name": "tungsten", "supplied_raw": "150000", "shortfall_raw": "150000", "required_raw": "300000"},
                        ],
                    },
                },
                {
                    "line": 2,
                    "equipment": "motorized_equipment_1",
                    "requested_factories": 5,
                    "active_factories": 5,
                    "efficiency": {"available": True, "ratio_scale": 100000, "ratio_raw": 50000},
                    "resource_allocation": {
                        "available": True,
                        "fixed_scale": 100000,
                        "output_factor_adjustment_raw": -80000,
                        "entries": [
                            {"name": "rubber", "supplied_raw": "100000", "shortfall_raw": "400000", "required_raw": "500000"},
                        ],
                    },
                },
            ],
            "equipment_choices_available": True,
            "equipment_choices": [
                {"equipment": 7, "name": "support_equipment_1", "military_line_supported": True, "already_producing": False},
            ],
            "resources": {
                "available": True,
                "entries": [
                    {"name": "steel", "balance": 16},
                    {"name": "tungsten", "balance": -1.5},
                    {"name": "rubber", "balance": -4},
                ],
            },
            "trade": {
                "available": True,
                "contracts_complete": True,
                "contracts": [
                    {"id": 9001, "resource": "steel", "seller_tag": "SWE", "cancel_available": True, "allocated_factories": 1},
                ],
                "offers": [
                    {"id": 1001, "resource": "tungsten", "seller_tag": "POR", "suggested_units": 8, "unit_step": 8, "maximum_units": 24, "factory_cost_for_suggestion": 1},
                    {"id": 1002, "resource": "rubber", "seller_tag": "INS", "suggested_units": 8, "unit_step": 8, "maximum_units": 16, "factory_cost_for_suggestion": 1},
                ],
            },
        },
        "inventory": {
            "available": True,
            "shortages": {
                "available": True,
                "fixed_scale": 100000,
                "entries": [
                    {
                        "archetype": "infantry_equipment",
                        "stockpile_raw": "50000000",
                        "need_raw": "50000000",
                        "balance_raw": "0",
                        "deficit_raw": "0",
                        "daily_production_raw": "9600000",
                        "daily_balance_raw": "8000000",
                    },
                    {
                        "archetype": "artillery_equipment",
                        "stockpile_raw": "0",
                        "need_raw": "90000000",
                        "balance_raw": "-90000000",
                        "deficit_raw": "90000000",
                        "daily_production_raw": "180000",
                        "daily_balance_raw": "-120000",
                    },
                    {
                        "archetype": "motorized_equipment",
                        "stockpile_raw": "0",
                        "need_raw": "15000000",
                        "balance_raw": "-15000000",
                        "deficit_raw": "15000000",
                        "daily_production_raw": "250000",
                        "daily_balance_raw": "150000",
                    },
                    {
                        "archetype": "support_equipment",
                        "stockpile_raw": "0",
                        "need_raw": "20000000",
                        "balance_raw": "-20000000",
                        "deficit_raw": "20000000",
                        "daily_production_raw": "0",
                        "daily_balance_raw": "-50000",
                    },
                ],
            },
        },
        "politics": {
            "laws": [
                {"id": 1, "name": "partial_economic_mobilisation", "group": "economy", "installed": True},
                {"id": 2, "name": "export_focus", "group": "trade_laws", "installed": True},
            ],
        },
    }


class ProductionAllocatorTests(unittest.TestCase):
    def test_reallocates_to_clear_deficit_and_orders_actions_legally(self):
        st = _make_base_state()
        res = ec.calculate_production_allocator(st, params={"target_days": 90})
        self.assertTrue(res["available"])
        self.assertEqual(res["total_military_factories"], 20)
        self.assertEqual(res["assigned_after"], 20)

        by_line = {r["line"]: r for r in res["recommended_allocation"]}
        # Every line stays within native 0..150 bounds.
        for r in res["recommended_allocation"]:
            self.assertGreaterEqual(r["recommended_factories"], 0)
            self.assertLessEqual(r["recommended_factories"], 150)

        # Artillery had negative daily_balance and large deficit; should gain factories from surplus infantry.
        self.assertGreater(by_line[1]["recommended_factories"], 3)
        self.assertLess(by_line[0]["recommended_factories"], 12)
        self.assertIsNone(by_line[1]["current_days_to_fill"])
        self.assertIsNotNone(by_line[1]["projected_days_to_fill"])

        # Decreases must precede increases so episode.validate_decision succeeds sequentially with 0 free mil!
        actions = res["suggested_actions"]
        self.assertTrue(actions)
        seen_increase = False
        sim_state = copy.deepcopy(st)
        for act in actions:
            if act["delta"] > 0:
                seen_increase = True
            else:
                self.assertFalse(seen_increase, "Decreases must come before increases")
            dec = {
                "operation": act["operation"],
                "parameter": act["parameter"],
                "secondary": act["secondary"],
                "world": 2,
                "action_revision": 7,
                "reason": "rebalance",
            }
            episode.validate_decision(sim_state, dec)
            row = next(x for x in sim_state["production"]["lines"] if x["line"] == act["parameter"])
            prev = row["requested_factories"]
            row["requested_factories"] = act["secondary"]
            sim_state["production"]["available_military_factories"] -= act["secondary"] - prev

        # Resource delta tracks tungsten/steel/rubber changes cleanly.
        self.assertIn("tungsten", res["estimated_resource_delta"])
        self.assertGreater(res["estimated_resource_delta"]["tungsten"], 0.0)

        # Unproduced support_equipment deficit should be reported with choice hint.
        self.assertEqual(len(res["unproduced_deficits"]), 1)
        self.assertEqual(res["unproduced_deficits"][0]["archetype"], "support_equipment")
        self.assertEqual(res["unproduced_deficits"][0]["matching_choice"]["equipment_index"], 7)

    def test_priority_weights_and_efficiency_preservation_and_override(self):
        st = _make_base_state()
        # Unstarve motorized line so priority_weights directly trade off healthy motorized vs artillery lines.
        st["production"]["lines"][2]["resource_allocation"]["output_factor_adjustment_raw"] = 0
        # Give motorized huge weight vs artillery.
        w_mot = ec.calculate_production_allocator(
            st,
            params={"priority_weights": {"motorized_equipment": 8.0, "artillery_equipment": 1.0}},
        )
        w_art = ec.calculate_production_allocator(
            st,
            params={"priority_weights": {"motorized_equipment": 1.0, "artillery_equipment": 8.0}},
        )
        mot_fac_1 = next(r["recommended_factories"] for r in w_mot["recommended_allocation"] if r["line"] == 2)
        mot_fac_2 = next(r["recommended_factories"] for r in w_art["recommended_allocation"] if r["line"] == 2)
        self.assertGreater(mot_fac_1, mot_fac_2)

        # High preserve_efficiency_weight keeps more factories on 80%-efficiency line 0.
        low_pres = ec.calculate_production_allocator(st, params={"preserve_efficiency_weight": 0.0})
        high_pres = ec.calculate_production_allocator(st, params={"preserve_efficiency_weight": 1.5})
        inf_low = next(r["recommended_factories"] for r in low_pres["recommended_allocation"] if r["line"] == 0)
        inf_high = next(r["recommended_factories"] for r in high_pres["recommended_allocation"] if r["line"] == 0)
        self.assertGreaterEqual(inf_high, inf_low)

        # What-If total_mil_override caps total assigned factories.
        whatif = ec.calculate_production_allocator(st, params={"total_mil_override": 6})
        self.assertEqual(whatif["total_military_factories"], 6)
        self.assertEqual(whatif["assigned_after"], 6)

    def test_zero_active_factory_and_alias_matching(self):
        st = _make_base_state()
        st["production"]["lines"].append({
            "line": 3,
            "equipment": "gw_tank_equipment",
            "requested_factories": 0,
            "active_factories": 0,
            "efficiency": {"available": False},
        })
        st["inventory"]["shortages"]["entries"].append({
            "archetype": "light_tank_chassis",
            "stockpile_raw": "0",
            "need_raw": "5000000",
            "balance_raw": "-5000000",
            "deficit_raw": "5000000",
            "daily_production_raw": "0",
            "daily_balance_raw": "-50000",
        })
        res = ec.calculate_production_allocator(st)
        tank_proj = next(r for r in res["current_projection"] if r["line"] == 3)
        self.assertEqual(tank_proj["archetype"], "light_tank_chassis")
        self.assertEqual(tank_proj["rate_source"], "fallback_estimate")
        self.assertGreater(tank_proj["daily_prod_per_fac"], 0.0)

    def test_airframe_archetype_aliases_and_zero_rubber_starvation(self):
        # Legacy air equipment names map to small/medium/large_plane_airframe (or known legacy archetypes).
        self.assertEqual(ec._resolve_archetype({"equipment": "fighter_equipment_0"}, ["small_plane_airframe"]), "small_plane_airframe")
        self.assertEqual(ec._resolve_archetype({"equipment": "cv_fighter_equipment_1"}, ["small_plane_airframe"]), "small_plane_airframe")
        self.assertEqual(ec._resolve_archetype({"equipment": "cas_equipment_1"}, ["small_plane_airframe"]), "small_plane_airframe")
        self.assertEqual(ec._resolve_archetype({"equipment": "cv_cas_equipment_1"}, ["small_plane_airframe"]), "small_plane_airframe")
        self.assertEqual(ec._resolve_archetype({"equipment": "nav_bomber_equipment_1"}, ["small_plane_airframe"]), "small_plane_airframe")
        self.assertEqual(ec._resolve_archetype({"equipment": "cv_nav_bomber_equipment_1"}, ["small_plane_airframe"]), "small_plane_airframe")
        self.assertEqual(ec._resolve_archetype({"equipment": "tac_bomber_equipment_0"}, ["medium_plane_airframe"]), "medium_plane_airframe")
        self.assertEqual(ec._resolve_archetype({"equipment": "heavy_fighter_equipment_1"}, ["medium_plane_airframe"]), "medium_plane_airframe")
        self.assertEqual(ec._resolve_archetype({"equipment": "strat_bomber_equipment_1"}, ["large_plane_airframe"]), "large_plane_airframe")
        self.assertEqual(ec._resolve_archetype({"equipment": "fighter_equipment_0"}, ["fighter_equipment"]), "fighter_equipment")

        # Existing fighter_equipment_0 line must absorb small_plane_airframe deficit (no fake unproduced deficit)
        # AND 0-rubber starvation (res_factor <= 0.35) must trigger severe penalty + resource_starved flag.
        st = _make_base_state()
        st["production"]["military_factories"] = 10
        st["production"]["lines"] = [
            {
                "line": 0,
                "equipment": "infantry_equipment_0",
                "requested_factories": 4,
                "active_factories": 4,
                "efficiency": {"available": True, "ratio_scale": 100000, "ratio_raw": 50000},
                "resource_allocation": {"available": True, "fixed_scale": 100000, "output_factor_adjustment_raw": 0, "entries": []},
            },
            {
                "line": 1,
                "equipment": "artillery_equipment_1",
                "requested_factories": 2,
                "active_factories": 2,
                "efficiency": {"available": True, "ratio_scale": 100000, "ratio_raw": 50000},
                "resource_allocation": {"available": True, "fixed_scale": 100000, "output_factor_adjustment_raw": 0, "entries": []},
            },
            {
                "line": 2,
                "equipment": "fighter_equipment_0",
                "requested_factories": 4,
                "active_factories": 4,
                "efficiency": {"available": True, "ratio_scale": 100000, "ratio_raw": 50000},
                "resource_allocation": {
                    "available": True,
                    "fixed_scale": 100000,
                    "output_factor_adjustment_raw": -90000,  # 0 rubber -> res_factor=0.10 <= 0.35
                    "entries": [
                        {"name": "rubber", "supplied_raw": "0", "shortfall_raw": "400000", "required_raw": "400000"},
                    ],
                },
            },
        ]
        st["inventory"]["shortages"]["entries"] = [
            {
                "archetype": "infantry_equipment",
                "stockpile_raw": "0",
                "need_raw": "50000000",
                "balance_raw": "-50000000",
                "deficit_raw": "50000000",
                "daily_production_raw": "1600000",
                "daily_balance_raw": "-400000",
            },
            {
                "archetype": "artillery_equipment",
                "stockpile_raw": "0",
                "need_raw": "30000000",
                "balance_raw": "-30000000",
                "deficit_raw": "30000000",
                "daily_production_raw": "120000",
                "daily_balance_raw": "-80000",
            },
            {
                "archetype": "small_plane_airframe",
                "stockpile_raw": "0",
                "need_raw": "10000000",
                "balance_raw": "-10000000",
                "deficit_raw": "10000000",
                "daily_production_raw": "20000",
                "daily_balance_raw": "-50000",
            },
        ]
        res = ec.calculate_production_allocator(st, params={"target_days": 90})
        self.assertEqual([u for u in res["unproduced_deficits"] if u["archetype"] == "small_plane_airframe"], [])
        by_line = {r["line"]: r for r in res["recommended_allocation"]}
        self.assertEqual(by_line[2]["archetype"], "small_plane_airframe")
        self.assertTrue(by_line[2].get("resource_starved"))
        self.assertLessEqual(by_line[2]["recommended_factories"], 1)
        self.assertGreaterEqual(by_line[0]["recommended_factories"] + by_line[1]["recommended_factories"], 9)

    def test_quadratic_ramp_fill_days_vs_static_linear(self):
        # Case 1: eff == cap -> ramp_projected_days_to_fill matches static linear projected_days_to_fill.
        st_at_cap = _make_base_state()
        res_cap = ec.calculate_production_allocator(st_at_cap, params={"target_days": 90})
        art_cap = next(r for r in res_cap["recommended_allocation"] if r["line"] == 1)
        mot_cap = next(r for r in res_cap["recommended_allocation"] if r["line"] == 2)
        self.assertEqual(art_cap["ramp_projected_days_to_fill"], art_cap["projected_days_to_fill"])
        self.assertEqual(mot_cap["ramp_projected_days_to_fill"], mot_cap["projected_days_to_fill"])
        self.assertIsNone(art_cap["ramp_current_days_to_fill"])
        self.assertEqual(art_cap["ramp_days_to_90pct_cap"], 0)

        # Case 2: eff < cap -> quadratic efficiency ramp predicts strictly fewer days than linear.
        st_ramp = _make_base_state()
        st_ramp["production"]["lines"] = [
            {
                "line": 0,
                "equipment": "artillery_equipment_1",
                "requested_factories": 5,
                "active_factories": 5,
                "efficiency": {"available": True, "ratio_scale": 100000, "ratio_raw": 20000},
                "efficiency_cap": 0.80,
                "resource_allocation": {"available": True, "fixed_scale": 100000, "output_factor_adjustment_raw": 0, "entries": []},
            }
        ]
        st_ramp["production"]["military_factories"] = 5
        st_ramp["inventory"]["shortages"]["entries"] = [
            {
                "archetype": "artillery_equipment",
                "stockpile_raw": "0",
                "need_raw": "30000000",
                "balance_raw": "-30000000",
                "deficit_raw": "30000000",  # 300.0 units
                "daily_production_raw": "200000",  # 2.0 / day at 20% eff
                "daily_balance_raw": "200000",  # 0 consumption
            }
        ]
        res_ramp = ec.calculate_production_allocator(st_ramp, params={"target_days": 90})
        row = res_ramp["recommended_allocation"][0]
        proj = res_ramp["current_projection"][0]
        self.assertEqual(proj["efficiency_cap_pct"], 80.0)
        self.assertAlmostEqual(proj["base_daily_output_at_100"], 2.0, places=2)
        self.assertEqual(row["projected_days_to_fill"], 150.0)
        self.assertIsNotNone(row["ramp_projected_days_to_fill"])
        self.assertLess(row["ramp_projected_days_to_fill"], row["projected_days_to_fill"])
        self.assertGreater(row["ramp_days_to_90pct_cap"], 0)

        # Higher efficiency_gain_factor accelerates ramp and reduces fill days further.
        res_fast = ec.calculate_production_allocator(
            st_ramp,
            params={"target_days": 90, "efficiency_gain_factor": 1.5},
        )
        fast_row = res_fast["recommended_allocation"][0]
        self.assertLess(fast_row["ramp_projected_days_to_fill"], row["ramp_projected_days_to_fill"])
        self.assertLess(fast_row["ramp_days_to_90pct_cap"], row["ramp_days_to_90pct_cap"])

        # With ongoing consumption > current_prod (static linear = None) but max_cap_prod > consumption,
        # quadratic ramp predicts finite ramp_current_days_to_fill.
        st_ramp_cons = copy.deepcopy(st_ramp)
        st_ramp_cons["inventory"]["shortages"]["entries"][0]["daily_balance_raw"] = "-50000"  # consumption = 2.5/d > 2.0/d at 20%, cap=8.0/d
        res_cons = ec.calculate_production_allocator(st_ramp_cons, params={"target_days": 90})
        cons_row = res_cons["recommended_allocation"][0]
        self.assertIsNone(cons_row["current_days_to_fill"])
        self.assertIsNotNone(cons_row["ramp_current_days_to_fill"])
        self.assertGreater(cons_row["ramp_current_days_to_fill"], 0.0)

    def test_line_swap_analysis_high_vs_low_efficiency_and_verdicts(self):
        # High efficiency (80% at 80% cap) with modest +20% upgrade -> keep old line near war.
        st_high = _make_base_state()
        res_high = ec.calculate_production_allocator(st_high)
        swap_high = res_high["line_swap_analysis"]
        self.assertIsNotNone(swap_high)
        self.assertEqual(swap_high["line"], 0)
        self.assertEqual(swap_high["equipment"], "infantry_equipment_1")
        self.assertAlmostEqual(swap_high["current_eff"], 0.80, places=3)
        self.assertAlmostEqual(swap_high["swapped_start_eff"], 0.24, places=3)
        self.assertEqual(swap_high["verdict"], "keep_old_line_near_war")
        self.assertLess(swap_high["new_365d_value"], swap_high["old_365d_value"])

        # Low efficiency (20% with 50% cap) evaluated via swap_candidate -> finite breakeven <= 365d.
        st_low = _make_base_state()
        st_low["production"]["lines"][1]["efficiency"]["ratio_raw"] = 20000
        res_med = ec.calculate_production_allocator(
            st_low,
            params={
                "swap_candidate": {
                    "line": 1,
                    "value_multiplier": 1.20,
                    "retention_ratio": 0.30,
                    "efficiency_cap": 0.50,
                }
            },
        )
        swap_med = res_med["line_swap_analysis"]
        self.assertIsNotNone(swap_med)
        self.assertEqual(swap_med["line"], 1)
        self.assertAlmostEqual(swap_med["swapped_start_eff"], 0.10, places=3)
        self.assertIsNotNone(swap_med["breakeven_day"])
        self.assertGreater(swap_med["breakeven_day"], 180)
        self.assertLessEqual(swap_med["breakeven_day"], 365)
        self.assertEqual(swap_med["verdict"], "swap_profitable_medium_term")
        self.assertGreaterEqual(swap_med["new_365d_value"], swap_med["old_365d_value"])

        # Strong upgrade (+50% value, 50% retention) -> short-term profitable swap (<=180d).
        res_short = ec.calculate_production_allocator(
            st_low,
            params={
                "swap_candidate": {
                    "line": 1,
                    "value_multiplier": 1.50,
                    "retention_ratio": 0.50,
                    "efficiency_cap": 0.60,
                }
            },
        )
        swap_short = res_short["line_swap_analysis"]
        self.assertIsNotNone(swap_short["breakeven_day"])
        self.assertLessEqual(swap_short["breakeven_day"], 180)
        self.assertEqual(swap_short["verdict"], "swap_profitable_short_term")
        self.assertGreaterEqual(swap_short["new_180d_value"], swap_short["old_180d_value"])


class IndustrialPlannerTests(unittest.TestCase):
    def test_industrial_planner_compounding_and_state_ranking(self):
        st = _make_base_state()
        res = ec.calculate_industrial_planner(st, params={"target_war_date": "1939-01-01"})
        self.assertTrue(res["available"])
        self.assertEqual(res["start_date"], "1936-01-01")
        self.assertEqual(res["target_war_date"], "1939-01-01")
        self.assertEqual(res["total_months"], 36)

        init = res["initial_state"]
        self.assertEqual(init["civ_total"], 32)
        self.assertEqual(init["mil_total"], 20)
        self.assertAlmostEqual(init["consumer_goods_pct"], 0.25, places=4)
        self.assertEqual(init["trade_and_other_civ"], 2)
        # Inferred from partial_economic_mobilisation + export_focus: civ=+0.10, mil=+0.20
        self.assertAlmostEqual(init["civ_speed_bonus"], 0.10, places=4)
        self.assertAlmostEqual(init["mil_speed_bonus"], 0.20, places=4)

        tiers = {t["tier"]: t for t in res["comparison_tiers"]}
        self.assertEqual(set(tiers.keys()), {"immediate_mil", "optimal_mil_days", "optimal_peak_mils", "halfway", "late_switch"})
        self.assertGreaterEqual(
            tiers["optimal_mil_days"]["cumulative_mil_days"],
            tiers["immediate_mil"]["cumulative_mil_days"],
        )
        self.assertGreaterEqual(
            tiers["optimal_peak_mils"]["mil_at_war_start"],
            tiers["immediate_mil"]["mil_at_war_start"],
        )

        # Brandenburg (infra 5 -> 2.0x) ranks ahead of Rhineland (infra 4 -> 1.8x) and Ostpreussen (infra 3 -> 1.6x).
        top = res["top_build_states"]
        self.assertEqual([s["state_id"] for s in top], [64, 51, 5])
        self.assertEqual(top[0]["name"], "Brandenburg")
        self.assertAlmostEqual(top[0]["speed_multiplier"], 2.0, places=3)

        # key_milestones exposes optimal civ->mil switch date for campaign_memory.
        milestones = res["key_milestones"]
        self.assertEqual(len(milestones), 1)
        ms = milestones[0]
        self.assertEqual(ms["id"], "industrial_civ_to_mil_switch")
        self.assertEqual(ms["category"], "economy")
        self.assertEqual(ms["date"], res["optimal_switch_for_mil_days"]["switch_date"])
        self.assertTrue(isinstance(ms["label"], str) and len(ms["label"]) > 0)

    def test_civ_vs_mil_speed_bonus_shifts_optimal_switch(self):
        st = _make_base_state()
        fast_civ = ec.calculate_industrial_planner(
            st,
            params={"months_until_war": 60, "civ_speed_bonus": 0.40, "mil_speed_bonus": 0.0, "consumer_goods_pct": 0.15},
        )
        fast_mil = ec.calculate_industrial_planner(
            st,
            params={"months_until_war": 60, "civ_speed_bonus": -0.20, "mil_speed_bonus": 0.30, "consumer_goods_pct": 0.15},
        )
        self.assertGreater(
            fast_civ["optimal_switch_for_peak_mils"]["switch_month"],
            fast_mil["optimal_switch_for_peak_mils"]["switch_month"],
        )
        # Over a long horizon with high civ speed & low cg, compounding also beats immediate mil on cumulative_mil_days.
        long_horizon = ec.calculate_industrial_planner(
            st,
            params={"months_until_war": 108, "civ_speed_bonus": 0.50, "mil_speed_bonus": -0.20, "consumer_goods_pct": 0.10},
        )
        self.assertGreater(long_horizon["optimal_switch_for_mil_days"]["switch_month"], 0)

    def test_real_game_root_defines_loading(self):
        real_game_root = ROOT.parent
        if not (real_game_root / "common" / "buildings" / "00_buildings.txt").is_file():
            self.skipTest("Real game directory not present next to workspace")
        st = _make_base_state()
        res = ec.calculate_industrial_planner(st, game_root=str(real_game_root))
        self.assertEqual(res["defines_source"], "runtime_first_1201_baseline")
        self.assertEqual(res["initial_state"]["building_costs"]["industrial_complex"], 10800)
        self.assertEqual(res["initial_state"]["building_costs"]["arms_factory"], 7200)


class TradeRoiTests(unittest.TestCase):
    def test_trade_roi_import_refinery_and_surplus_cancel(self):
        st = _make_base_state()
        res = ec.calculate_trade_roi(st)
        self.assertTrue(res["available"])

        evals = {e["resource"]: e for e in res["resource_evaluations"]}
        self.assertIn("tungsten", evals)
        self.assertIn("rubber", evals)

        # Line 1 has 3 active factories with -50% output_factor_adjustment -> 1.5 mil lost; 1 civ buys 8 tungsten -> mil_saved_per_civ = 1.5.
        tung = evals["tungsten"]
        self.assertAlmostEqual(tung["lost_mil_equivalents"], 1.5, places=2)
        self.assertEqual(tung["verdict"], "import_recommended")
        self.assertEqual(tung["best_offer"]["civ_cost"], 1)
        self.assertAlmostEqual(tung["best_offer"]["mil_saved_per_civ"], 1.5, places=2)
        episode.validate_decision(st, {
            **tung["best_offer"]["suggested_action"],
            "world": 2,
            "action_revision": 7,
            "reason": "import tungsten",
        })

        # Line 2 has 5 active factories with -80% adjustment -> 4.0 mil lost; 1 civ buys 8 rubber -> mil_saved_per_civ = 4.0.
        rub = evals["rubber"]
        self.assertAlmostEqual(rub["lost_mil_equivalents"], 4.0, places=2)
        self.assertEqual(rub["verdict"], "import_recommended")

        # Synthetic refinery payback: 14500 / ((3/8) * 5.6) = 6904.8 days.
        ref_by_res = {r["resource"]: r for r in res["refinery_roi"]}
        self.assertIn("rubber", ref_by_res)
        self.assertAlmostEqual(ref_by_res["rubber"]["payback_days"], 6904.8, places=1)

        # Tech bonus doubling rubber output halves refinery payback days.
        res_tech = ec.calculate_trade_roi(st, params={"refinery_rubber_per_building": 6.0})
        ref_tech = {r["resource"]: r for r in res_tech["refinery_roi"]}["rubber"]
        self.assertAlmostEqual(ref_tech["payback_days"], 3452.4, places=1)

        # Steel contract (balance 16 >= 8) flagged as cancel candidate with valid trade.cancel action.
        self.assertEqual(len(res["cancel_candidates"]), 1)
        cand = res["cancel_candidates"][0]
        self.assertEqual(cand["contract_id"], 9001)
        self.assertEqual(cand["resource"], "steel")
        episode.validate_decision(st, {
            **cand["suggested_action"],
            "world": 2,
            "action_revision": 7,
            "reason": "cancel surplus steel",
        })

    def test_tolerate_deficit_and_native_pool_balance_fallback(self):
        st = _make_base_state()
        # Tiny 1-factory line with -10% penalty -> 0.10 mil saved for 1 civ -> tolerate_deficit.
        st["production"]["lines"] = [
            {
                "line": 0,
                "equipment": "artillery_equipment_1",
                "requested_factories": 1,
                "active_factories": 1,
                "resource_allocation": {
                    "available": True,
                    "fixed_scale": 100000,
                    "output_factor_adjustment_raw": -10000,
                    "entries": [
                        {"name": "tungsten", "supplied_raw": "90000", "shortfall_raw": "10000", "required_raw": "100000"}
                    ],
                },
            }
        ]
        # Native pool format without precomputed `balance`: steel produced=30 + imported=8 - to_export=10 - req=0 = 28 >= 8.
        st["production"]["resources"] = {
            "available": True,
            "fixed_scale": 100000,
            "entries": [
                {"type": 1, "name": "steel", "produced_raw": "3000000", "imported_raw": "800000", "reserved_for_export_raw": "1000000", "exported_raw": "800000"},
            ],
        }
        res = ec.calculate_trade_roi(st, params={"resources": ["tungsten"]})
        self.assertEqual(len(res["resource_evaluations"]), 1)
        self.assertEqual(res["resource_evaluations"][0]["verdict"], "tolerate_deficit")
        self.assertEqual(len(res["cancel_candidates"]), 1)
        self.assertEqual(res["cancel_candidates"][0]["surplus"], 28.0)

    def test_zero_resource_fighter_never_strips_healthy_lines_or_steals_stockpile_excess(self):
        st = _make_base_state()
        st["production"]["military_factories"] = 12
        st["production"]["lines"] = [
            {
                "line": 0,
                "equipment": "infantry_equipment_1",
                "requested_factories": 4,
                "active_factories": 4,
                "efficiency": {"available": True, "ratio_scale": 100000, "ratio_raw": 80000},
                "resource_allocation": {"available": True, "fixed_scale": 100000, "output_factor_adjustment_raw": 0, "entries": []},
            },
            {
                "line": 1,
                "equipment": "artillery_equipment_1",
                "requested_factories": 4,
                "active_factories": 4,
                "efficiency": {"available": True, "ratio_scale": 100000, "ratio_raw": 80000},
                "resource_allocation": {"available": True, "fixed_scale": 100000, "output_factor_adjustment_raw": 0, "entries": []},
            },
            {
                "line": 2,
                "equipment": "fighter_equipment_0",
                "requested_factories": 4,
                "active_factories": 4,
                "efficiency": {"available": True, "ratio_scale": 100000, "ratio_raw": 50000},
                "resource_allocation": {
                    "available": True,
                    "fixed_scale": 100000,
                    "output_factor_adjustment_raw": -95000,  # 0 rubber/aluminium -> res_factor=0.05
                    "entries": [{"name": "rubber", "supplied_raw": "0", "shortfall_raw": "400000", "required_raw": "400000"}],
                },
            },
        ]
        # Healthy infantry & artillery already have 0 deficit (surplus/stockpiling only),
        # while 0-resource fighter has a huge deficit. Excess factories must go to healthy stockpiling!
        st["inventory"]["shortages"]["entries"] = [
            {"archetype": "infantry_equipment", "stockpile_raw": "10000000", "need_raw": "10000000", "balance_raw": "0", "deficit_raw": "0", "daily_production_raw": "4000000", "daily_balance_raw": "3000000"},
            {"archetype": "artillery_equipment", "stockpile_raw": "1000000", "need_raw": "1000000", "balance_raw": "0", "deficit_raw": "0", "daily_production_raw": "400000", "daily_balance_raw": "200000"},
            {"archetype": "small_plane_airframe", "stockpile_raw": "0", "need_raw": "50000000", "balance_raw": "-50000000", "deficit_raw": "50000000", "daily_production_raw": "2000", "daily_balance_raw": "-100000"},
        ]
        res = ec.calculate_production_allocator(st, params={"target_days": 90})
        by_line = {r["line"]: r for r in res["recommended_allocation"]}
        self.assertEqual(by_line[2]["recommended_factories"], 0)
        self.assertEqual(by_line[0]["recommended_factories"] + by_line[1]["recommended_factories"], 12)

        # Moderate starvation (res_factor=0.30) is also capped at <=1 and yields to healthy stockpiling.
        st["production"]["lines"][2]["resource_allocation"]["output_factor_adjustment_raw"] = -70000
        res_mod = ec.calculate_production_allocator(st, params={"target_days": 90})
        by_line_mod = {r["line"]: r for r in res_mod["recommended_allocation"]}
        self.assertEqual(by_line_mod[2]["recommended_factories"], 0)
        self.assertEqual(by_line_mod[0]["recommended_factories"] + by_line_mod[1]["recommended_factories"], 12)


class EmptyStateSafetyTests(unittest.TestCase):
    def test_empty_and_none_states_do_not_crash(self):
        for empty in (None, {}, {"production": None, "construction": None, "inventory": None}):
            p_res = ec.calculate_production_allocator(empty)
            i_res = ec.calculate_industrial_planner(empty)
            t_res = ec.calculate_trade_roi(empty)
            self.assertTrue(p_res["available"])
            self.assertEqual(p_res["suggested_actions"], [])
            self.assertIsNone(p_res["line_swap_analysis"])
            self.assertTrue(i_res["available"])
            self.assertGreaterEqual(len(i_res["comparison_tiers"]), 5)
            self.assertEqual(len(i_res["key_milestones"]), 1)
            self.assertTrue(t_res["available"])
            self.assertEqual(t_res["resource_evaluations"], [])


if __name__ == "__main__":
    unittest.main()

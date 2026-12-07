"""Offline and real-game-dir unit tests for time-optimal calculators."""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
TOOLS_DIR = ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import time_calculators as tc  # noqa: E402


def _make_base_state(year=1936, month=1, day=1):
    return {
        "snapshot": {
            "session": {"id": "1-0000000000000001"},
            "world": {"incarnation": 1},
            "mode": "singleplayer",
            "time": {"paused": True},
            "action_revision": 10,
            "state": {
                "date": {"raw": 100, "year": year, "month": month, "day": day, "hour": 1},
                "player_country": {"id": 1, "tag": "GER"},
            },
        },
        "focus": {
            "available": True,
            "current": None,
            "progress_raw": 0,
            "completed_focuses": [],
            "candidates": [],
        },
        "research": {
            "available": True,
            "country": {"id": 1, "tag": "GER"},
            "slot_count": 3,
            "slots": [
                {"slot": 0, "technology_id": 0, "technology": None},
                {"slot": 1, "technology_id": 0, "technology": None},
                {"slot": 2, "technology_id": 0, "technology": None},
            ],
            "candidates": [],
        },
        "construction": {
            "civilian_factories": 28,
            "military_factories": 20,
            "available_civilian_factories": 20,
            "factory_allocation": {
                "available": True,
                "effective_total": 28,
                "consumer_goods": 9,
                "trade_imports": 0,
            },
            "locations": [
                {
                    "id": 64,
                    "can_queue_civilian": True,
                    "can_queue_military": True,
                    "decision_info": {
                        "state_name": "Brandenburg",
                        "shared_slots": {"free": 8, "total": 12},
                        "buildings": [{"name": "infrastructure", "level": 5}],
                    },
                }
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
                }
            ],
        },
        "inventory": {"shortages": {"available": True, "fixed_scale": 100000, "entries": []}},
        "politics": {
            "available": True,
            "fixed_scale": 100000,
            "political_power_raw": "5000000",
            "stability_raw": "50000",
            "war_support_raw": "50000",
            "laws": [
                {"id": 1, "name": "civilian_economy", "group": "economy", "installed": True, "can_select": False},
                {
                    "id": 2,
                    "name": "partial_economic_mobilisation",
                    "group": "economy",
                    "installed": False,
                    "cost_raw": "15000000",
                    "expected_charge_raw": "15000000",
                    "can_select": False,
                    "checks": {"replacement_same_group": True, "native_condition_1": True, "native_condition_2": True, "affordable": False},
                },
            ],
            "advisors": {
                "available": True,
                "candidates": [
                    {
                        "id": 10,
                        "name": "rudolf_hess",
                        "traits": ["silent_workhorse"],
                        "installed": False,
                        "eligible_except_funds": True,
                        "can_appoint": False,
                        "political_power_cost_raw": "15000000",
                        "trait_effects": [
                            {
                                "trait": "silent_workhorse",
                                "values": [{"key": "political_power_factor", "value_decimal": "0.15"}],
                            }
                        ],
                    }
                ],
            },
            "ideas": [],
            "diplomacy": {"available": True, "war_justification": {"progress_observation": {"active": [], "finished_instances": []}}},
        },
        "military": {
            "training": {
                "templates": [
                    {"index": 0, "name": "Infantry Division", "training_time_days": 120}
                ],
                "queue": [],
            }
        },
        "strategic_plan": {
            "current_plan": {
                "focus_roadmap": [],
                "research_priorities": [],
                "war_plan": [],
            }
        },
    }


def _sample_focus_dag():
    return {
        "root_short": {
            "title": "Short Path",
            "days": 35,
            "prerequisites": [],
            "mutually_exclusive": [],
            "rewards": ["pp:50"],
            "selectable_now": True,
            "focus_id": 101,
        },
        "root_long_a": {
            "title": "Long Path A",
            "days": 70,
            "prerequisites": [],
            "mutually_exclusive": [],
            "rewards": [],
            "selectable_now": True,
            "focus_id": 102,
        },
        "root_long_b": {
            "title": "Long Path B",
            "days": 70,
            "prerequisites": [["root_long_a"]],
            "mutually_exclusive": [],
            "rewards": [],
        },
        # OR-prerequisite: either root_short (35d) OR root_long_b (140d).
        "or_target": {
            "title": "OR Target",
            "days": 70,
            "prerequisites": [["root_short", "root_long_b"]],
            "mutually_exclusive": [],
            "rewards": ["+1_research_slot"],
        },
        "war_root": {
            "title": "War Root",
            "days": 35,
            "prerequisites": [],
            "mutually_exclusive": [],
            "rewards": [],
            "selectable_now": True,
            "focus_id": 103,
        },
        "war_goal": {
            "title": "Strike Neighbor",
            "days": 35,
            "prerequisites": [["war_root"]],
            "mutually_exclusive": ["peace_pact"],
            "rewards": ["wargoal:POL"],
        },
        "peace_pact": {
            "title": "Peace Pact",
            "days": 35,
            "prerequisites": [["war_root"]],
            "mutually_exclusive": ["war_goal"],
            "rewards": ["stab:0.1"],
        },
    }


class FocusSchedulerTests(unittest.TestCase):
    def test_dag_or_prereq_shortest_branch_and_compounding_order(self):
        st = _make_base_state(1936, 1, 1)
        dag = _sample_focus_dag()
        res = tc.calculate_focus_scheduler(
            st,
            params={
                "target_focuses": ["war_goal", "or_target"],
                "target_date": "1936-09-01",
                "prefer_compounding": True,
                "focus_nodes_override": dag,
            },
        )
        self.assertTrue(res["available"])
        self.assertEqual(res["conflicts"], [])
        self.assertEqual(res["unresolved_targets"], [])
        # Should pick root_short (35d) instead of root_long_a + root_long_b (140d).
        roadmap = res["recommended_focus_roadmap"]
        self.assertIn("root_short", roadmap)
        self.assertNotIn("root_long_a", roadmap)
        self.assertNotIn("root_long_b", roadmap)
        # Total days: root_short(35) + or_target(70) + war_root(35) + war_goal(35) = 175 days.
        self.assertEqual(res["total_days_required"], 175)
        self.assertEqual(res["earliest_completion_date"], "1936-06-24")
        self.assertTrue(res["feasible_before_target"])
        self.assertGreater(res["slack_days"], 0)
        # Compounding branch (root_short -> or_target (+1 research slot)) scheduled before wargoal.
        self.assertLess(roadmap.index("or_target"), roadmap.index("war_goal"))
        self.assertEqual(roadmap[0], "root_short")
        self.assertIsNotNone(res["ready_next_action"])
        self.assertEqual(res["ready_next_action"]["operation"], "focus.select")
        self.assertEqual(res["ready_next_action"]["parameter"], 101)

    def test_xor_conflicts_and_active_progress_remaining_days(self):
        st = _make_base_state(1936, 1, 1)
        st["focus"]["current"] = {"focus": 101, "name": "root_short"}
        st["focus"]["progress_raw"] = 1400000  # 14 days done out of 35 -> 21 remaining
        dag = _sample_focus_dag()
        res = tc.calculate_focus_scheduler(
            st,
            params={
                "target_focuses": ["or_target", "war_goal", "peace_pact", "nonexistent_focus"],
                "focus_nodes_override": dag,
            },
        )
        self.assertEqual(res["current_focus"], "root_short")
        self.assertEqual(res["current_focus_remaining_days"], 21)
        self.assertIsNone(res["ready_next_action"])
        self.assertEqual(res["unresolved_targets"], ["nonexistent_focus"])
        self.assertTrue(len(res["conflicts"]) >= 1)
        self.assertEqual(res["schedule"][0]["key"], "root_short")
        self.assertEqual(res["schedule"][0]["days"], 21)

    def test_real_game_root_focus_tree(self):
        real_root = ROOT.parent
        if not (real_root / "common" / "national_focus" / "germany.txt").is_file():
            self.skipTest("Real game directory not present next to workspace")
        st = _make_base_state(1936, 1, 1)
        st["focus"]["candidates"] = [
            {"focus": 1, "name": "GER_the_four_year_plan", "selectable_now": True},
            {"focus": 2, "name": "GER_remilitarize_the_rhineland", "selectable_now": True},
        ]
        res = tc.calculate_focus_scheduler(
            st,
            params={"target_focuses": ["GER_the_four_year_plan", "GER_autarky_efforts"]},
            game_root=str(real_root),
        )
        self.assertTrue(res["available"])
        self.assertTrue(res["tree_source"].startswith("focus_tree:"))
        self.assertIn("GER_the_four_year_plan", res["recommended_focus_roadmap"])
        self.assertGreater(res["total_days_required"], 0)


class ResearchSchedulerTests(unittest.TestCase):
    def test_1938_tech_rushed_in_1936_vs_delayed_and_ahead_reduction(self):
        st_1936 = _make_base_state(1936, 1, 1)
        st_1936["research"]["candidates"] = [
            {
                "id": 201,
                "name": "computing_machine",
                "native_start_check_passed": True,
                "decision_info": {
                    "template_start_year": 1938,
                    "calendar_days_ahead": 731,
                    "base_research_cost_raw": "200000",
                },
            },
            {
                "id": 202,
                "name": "basic_machine_tools",
                "native_start_check_passed": True,
                "decision_info": {
                    "template_start_year": 1936,
                    "calendar_days_ahead": 0,
                    "base_research_cost_raw": "150000",
                },
            },
        ]
        res_rush = tc.calculate_research_scheduler(
            st_1936,
            params={"target_techs": ["computing_machine", "basic_machine_tools"], "speed_bonus": 0.0},
        )
        self.assertTrue(res_rush["available"])
        analyses = {a["tech"]: a for a in res_rush["ahead_of_time_analyses"]}
        self.assertIn("computing_machine", analyses)
        cm = analyses["computing_machine"]
        self.assertEqual(cm["verdict"], "rush_expensive")
        self.assertGreater(cm["slot_days_lost_to_ahead"], 200.0)
        self.assertGreater(cm["waiting_saves_slot_days"], 200.0)
        self.assertEqual(cm["best_efficiency_start_date"], "1938-01-01")

        # With a 2.0-year ahead-of-time penalty reduction bonus, rushing in 1936 has zero penalty.
        res_bonus = tc.calculate_research_scheduler(
            st_1936,
            params={"target_techs": ["computing_machine"], "ahead_reduction_years": 2.0},
        )
        cm_bonus = {a["tech"]: a for a in res_bonus["ahead_of_time_analyses"]}["computing_machine"]
        self.assertEqual(cm_bonus["verdict"], "start_now")
        self.assertLessEqual(cm_bonus["slot_days_lost_to_ahead"], 2.0)

        # In late 1937 (only ~47 days ahead), starting immediately has <= 15% penalty -> start_now.
        st_late = _make_base_state(1937, 11, 15)
        res_late = tc.calculate_research_scheduler(
            st_late,
            params={"target_techs": ["computing_machine"]},
        )
        cm_late = {a["tech"]: a for a in res_late["ahead_of_time_analyses"]}["computing_machine"]
        self.assertEqual(cm_late["verdict"], "start_now")

    def test_wait_recommended_verdict_and_multi_slot_dag_scheduling(self):
        st = _make_base_state(1936, 5, 1)
        st["research"]["slots"] = [
            {
                "slot": 0,
                "technology_id": 11,
                "technology": "electronic_mechanical_engineering",
                "est_days": 30,
            },
            {"slot": 1, "technology_id": 0, "technology": None},
            {"slot": 2, "technology_id": 0, "technology": None},
        ]
        st["research"]["candidates"] = [
            {"id": 12, "name": "basic_machine_tools", "native_start_check_passed": True},
            {"id": 13, "name": "construction1", "native_start_check_passed": True},
            {"id": 14, "name": "improved_machine_tools", "native_start_check_passed": True},
        ]
        res = tc.calculate_research_scheduler(
            st,
            params={"target_techs": ["computing_machine", "improved_machine_tools"], "horizon_days": 900},
        )
        analyses = {a["tech"]: a for a in res["ahead_of_time_analyses"]}
        # improved_machine_tools (1937) started on 1936-05-01 (~245 days ahead) -> wait_recommended.
        self.assertEqual(analyses["improved_machine_tools"]["verdict"], "wait_recommended")

        # Prerequisite mechanical_computing must wait for slot 0 active electronic_mechanical_engineering (30d).
        by_tech = {row["tech"]: row for row in res["slot_schedule"]}
        self.assertIn("mechanical_computing", by_tech)
        self.assertGreaterEqual(by_tech["mechanical_computing"]["start_day"], 30)
        self.assertIn("computing_machine", by_tech)
        self.assertGreaterEqual(
            by_tech["computing_machine"]["start_day"], by_tech["mechanical_computing"]["end_day"]
        )
        # Idle slots 1 and 2 should yield executable ready_actions.
        self.assertEqual(len(res["ready_actions"]), 2)
        self.assertTrue(all(a["operation"] == "research.start" for a in res["ready_actions"]))

    def test_completed_techs_from_world_live_and_ready_actions_skip_wait_recommended(self):
        st = _make_base_state(1938, 5, 1)
        st["world_live"] = {
            "countries": [
                {"country_id": 2, "tag": "ENG", "is_player": False, "researched_technologies": ["construction2"]},
                {"country_id": 1, "tag": "GER", "is_player": True, "researched_technologies": ["basic_machine_tools", "concentrated_industry"]},
            ]
        }
        st["research"]["slots"] = [
            {"slot": 0, "technology_id": 11, "technology": "electronic_mechanical_engineering", "est_days": 40},
            {"slot": 1, "technology_id": 0, "technology": None},
            {"slot": 2, "technology_id": 0, "technology": None},
        ]
        # construction2 is selectable -> construction1 is inferred completed.
        # construction3 (1939) in 1938-01-01 is wait_recommended, while construction2 (1937) & infantry_weapons1 (1936) are start_now.
        st["research"]["candidates"] = [
            {"id": 21, "name": "construction2", "native_start_check_passed": True, "decision_info": {"template_start_year": 1937, "calendar_days_ahead": 0}},
            {"id": 22, "name": "construction3", "native_start_check_passed": True, "decision_info": {"template_start_year": 1939, "calendar_days_ahead": 365}},
            {"id": 23, "name": "infantry_weapons1", "native_start_check_passed": True, "decision_info": {"template_start_year": 1936, "calendar_days_ahead": 0}},
        ]
        res = tc.calculate_research_scheduler(
            st,
            params={"target_techs": ["construction3", "concentrated_industry", "basic_machine_tools"], "horizon_days": 500},
        )
        scheduled_techs = {r["tech"] for r in res["slot_schedule"]}
        self.assertNotIn("basic_machine_tools", scheduled_techs)
        self.assertNotIn("concentrated_industry", scheduled_techs)
        self.assertNotIn("electronic_mechanical_engineering", scheduled_techs)
        self.assertNotIn("construction1", scheduled_techs)

        analyses = {a["tech"]: a for a in res["ahead_of_time_analyses"]}
        self.assertEqual(analyses["construction3"]["verdict"], "wait_recommended")

        ready_techs = {a["tech"] for a in res["ready_actions"]}
        self.assertNotIn("construction3", ready_techs)
        self.assertIn("construction2", ready_techs)

    def test_real_game_root_research_metadata(self):
        real_root = ROOT.parent
        if not (real_root / "common" / "technologies").is_dir():
            self.skipTest("Real game directory not present next to workspace")
        st = _make_base_state(1936, 1, 1)
        res = tc.calculate_research_scheduler(
            st,
            params={"target_techs": ["electronic_mechanical_engineering", "mechanical_computing"]},
            game_root=str(real_root),
        )
        self.assertEqual(res["defines_source"], "runtime_first_1201_baseline")
        self.assertEqual(res["tech_metadata_source"], "runtime_first_1201_baseline")
        scheduled = {r["tech"] for r in res["slot_schedule"]}
        self.assertIn("electronic_mechanical_engineering", scheduled)


class PpSchedulerTests(unittest.TestCase):
    def test_silent_workhorse_vs_partial_mobilization_tradeoff(self):
        # Case A: Long horizon from low_economic_mobilisation with 4 PP items & moderate civs -> Silent Workhorse first.
        st_long = _make_base_state(1936, 1, 1)
        st_long["construction"]["civilian_factories"] = 16
        st_long["politics"]["laws"][0]["name"] = "low_economic_mobilisation"
        st_long["focus"]["current"] = {"focus": 1, "name": "GER_the_four_year_plan"}
        st_long["politics"]["laws"].append({
            "id": 3,
            "name": "free_trade",
            "group": "trade_laws",
            "installed": False,
            "cost_raw": "15000000",
            "can_select": False,
            "checks": {"replacement_same_group": True, "native_condition_1": True, "native_condition_2": True},
        })
        st_long["politics"]["advisors"]["candidates"].append({
            "id": 11,
            "name": "hjalmar_schacht",
            "traits": ["captain_of_industry"],
            "installed": False,
            "eligible_except_funds": True,
            "can_appoint": False,
            "political_power_cost_raw": "15000000",
        })
        res_long = tc.calculate_pp_scheduler(st_long, params={"target_date": "1939-09-01"})
        self.assertTrue(res_long["available"])
        # Active focus drains 1.0/day from 2.0 base -> 1.0/day.
        self.assertAlmostEqual(res_long["daily_pp_gain"], 1.0, places=2)
        self.assertEqual(res_long["optimal_order"][0]["name"], "rudolf_hess")
        self.assertGreater(len(res_long["comparison_top_orders"]), 1)
        self.assertGreater(res_long["comparison_top_orders"][0]["extra_net_pp_at_horizon"], 0.0)
        self.assertEqual(len(res_long["recommended_pp_triggers"]), len(res_long["optimal_order"]))

        # Case B: Large civ base (50 civs), only 2 picks (SW vs Partial Mob) -> immediate CG savings beats SW first.
        st_big = _make_base_state(1936, 1, 1)
        st_big["construction"]["civilian_factories"] = 50
        st_big["focus"]["current"] = {"focus": 1, "name": "GER_the_four_year_plan"}
        res_big = tc.calculate_pp_scheduler(st_big, params={"target_date": "1938-01-01"})
        self.assertEqual(res_big["optimal_order"][0]["name"], "partial_economic_mobilisation")

    def test_affordable_now_emits_ready_actions(self):
        st = _make_base_state(1936, 6, 1)
        st["politics"]["political_power_raw"] = "20000000"  # 200 PP
        st["politics"]["laws"][1]["can_select"] = True
        st["politics"]["advisors"]["candidates"][0]["can_appoint"] = True
        res = tc.calculate_pp_scheduler(st, params={"target_date": "1939-01-01"})
        self.assertTrue(len(res["ready_actions"]) >= 1)
        self.assertEqual(res["optimal_order"][0]["days_from_now"], 0)


class WarCountdownPlannerTests(unittest.TestCase):
    def test_on_track_vs_overdue_war_countdown(self):
        # On-track: long horizon (1940-09-01) with favorable civ speed & low CG so civ->mil switch is >30d away.
        st_ok = _make_base_state(1936, 1, 1)
        st_ok["construction"]["factory_allocation"]["consumer_goods"] = 4
        st_ok["politics"]["laws"] = [
            {"id": 1, "name": "partial_economic_mobilisation", "group": "economy", "installed": True, "can_select": False},
            {"id": 2, "name": "free_trade", "group": "trade_laws", "installed": True, "can_select": False},
        ]
        st_ok["strategic_plan"]["current_plan"]["war_plan"] = [
            {
                "target_tag": "POL",
                "casus_belli": "focus",
                "focus_key": "war_goal",
                "expected_enemies": ["POL"],
                "not_before": "1940-09-01",
            }
        ]
        res_ok = tc.calculate_war_countdown_planner(
            st_ok,
            params={
                "target_new_divisions": 6,
                "target_focuses": ["war_goal"],
                "focus_nodes_override": _sample_focus_dag(),
            },
        )
        self.assertTrue(res_ok["available"])
        self.assertEqual(res_ok["target_war_date"], "1940-09-01")
        self.assertEqual(res_ok["overall_readiness"], "on_track")
        self.assertEqual(res_ok["overdue_items"], [])
        cats = {m["category"] for m in res_ok["milestones"]}
        self.assertEqual(cats, {"industry", "production", "focus", "training", "military"})

        # Overdue: war in 60 days, 120d training + 30d plan/redeploy = 150d lead, plus 250d justify & deficit.
        st_late = _make_base_state(1939, 7, 1)
        st_late["inventory"]["shortages"]["entries"] = [
            {
                "archetype": "infantry_equipment",
                "stockpile_raw": "0",
                "need_raw": "500000000",
                "balance_raw": "-500000000",
                "deficit_raw": "500000000",
                "daily_production_raw": "5000000",
                "daily_balance_raw": "5000000",
            }
        ]
        res_late = tc.calculate_war_countdown_planner(
            st_late,
            params={
                "target_war_date": "1939-09-01",
                "target_new_divisions": 4,
                "needs_justification": True,
                "justify_days": 250,
                "target_focuses": ["or_target"],
                "focus_nodes_override": _sample_focus_dag(),
            },
        )
        self.assertEqual(res_late["overall_readiness"], "overdue")
        overdue_ids = {m["id"] for m in res_late["overdue_items"]}
        self.assertIn("war_justification", overdue_ids)
        self.assertIn("division_training_start", overdue_ids)
        self.assertIn("focus_critical_path", overdue_ids)
        self.assertIn("equipment_deficit_fill", overdue_ids)
        # Milestones are sorted chronologically by latest_start_date.
        dates = [m["latest_start_date"] for m in res_late["milestones"]]
        self.assertEqual(dates, sorted(dates))


class EmptyStateSafetyTests(unittest.TestCase):
    def test_empty_and_none_states_do_not_crash(self):
        for st in ({}, None):
            r1 = tc.calculate_focus_scheduler(st)
            r2 = tc.calculate_research_scheduler(st)
            r3 = tc.calculate_pp_scheduler(st)
            r4 = tc.calculate_war_countdown_planner(st)
            for res in (r1, r2, r3, r4):
                self.assertTrue(res["available"])
                self.assertIn("key_milestones", res)


if __name__ == "__main__":
    unittest.main()

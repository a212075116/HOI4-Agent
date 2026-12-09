"""Regression tests for Layer 1 playtest upgrades (trade shrinkage/over-import, research trap, MIO/facility alerts, primer)."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))

import act as hoi4_act_mod
import economy_calculators as ec
import episode
import mcp_schemas
import mcp_server
import semantic_resolver
import state_digest
import strategic_planner


def _sample_state() -> dict:
    return {
        "snapshot": {
            "world": {"incarnation": 1},
            "action_revision": 12,
            "state": {"date": {"year": 1937, "month": 6, "day": 1, "hour": 1}, "player_country": {"id": 1, "tag": "GER"}},
            "capabilities": {"actions": {"available": True, "allowed": ["time.wait", "trade.import", "trade.modify", "trade.cancel", "research.start", "research.replace", "production.set_mio", "research.assign_scientist"]}},
        },
        "research": {
            "available": True,
            "slot_count": 4,
            "replacement_available": True,
            "slots": [
                {"slot": 0, "technology_id": 101, "technology": "improved_small_airframe", "decision_info": {"calendar_days_ahead": 945}, "empirical_progress": {"available": True, "estimated_days_at_observed_rate": 652}},
                {"slot": 1, "technology_id": 102, "technology": "atomic_research", "decision_info": {"calendar_days_ahead": 945}, "empirical_progress": {"available": True, "estimated_days_at_observed_rate": 1001}},
                {"slot": 2, "technology_id": 103, "technology": "basic_machine_tools", "decision_info": {"calendar_days_ahead": 0}, "empirical_progress": {"available": True, "estimated_days_at_observed_rate": 90}},
                {"slot": 3, "technology_id": None, "technology": None},
            ],
            "candidates": [
                {"id": 201, "name": "atomic_research", "native_start_check_passed": True, "decision_info": {"template_start_year": 1940, "calendar_days_ahead": 945}},
                {"id": 202, "name": "concentrated_industry", "native_start_check_passed": True, "decision_info": {"template_start_year": 1936, "calendar_days_ahead": 0}},
            ],
            "special_projects": {
                "available": True,
                "facility_count": 1,
                "facilities": [
                    {"id": 1, "building": "land_facility", "state_id": 64, "specializations": ["specialization_land"], "has_active_project": False, "assigned_scientist_id": 0, "assigned_scientist_key": ""},
                ],
                "scientists": [
                    {"id": 7, "key": "ger_sci_1", "name": "Test Scientist", "assigned": False, "available": True, "specializations": [{"key": "specialization_land", "level": 2}]},
                ],
            },
        },
        "production": {
            "available": True,
            "military_factories": 28,
            "free_military_factories": 0,
            "mios_available": True,
            "mio_traits_supported": True,
            "mios": [
                {"id": 0, "mio_id": "0000000000000101", "key": "GER_mauser_organization", "name": "Mauser", "size": 2, "assigned_tasks": 0, "available_trait_points": 1, "unlocked": True, "has_capacity": True},
            ],
            "lines": [
                {"line": 0, "equipment": "infantry_equipment_1", "requested_factories": 10, "active_factories": 10, "mio_id": "0000000000000000", "mio_key": "", "mio_change_allowed": True},
            ],
            "resources": {
                "available": True,
                "fixed_scale": 100000,
                "entries": [
                    {"type": 1, "name": "steel", "balance": 10.0},
                    {"type": 2, "name": "tungsten", "balance": -12.0},
                    {"type": 3, "name": "chromium", "balance": 18.0},
                ],
            },
            "trade": {
                "available": True,
                "contracts_complete": True,
                "contracts": [
                    # Partial surplus: importing 24 steel (3 civs), balance is +10 -> shrink to 16 (trade.modify)!
                    {"id": 1001, "seller_id": 10, "seller_tag": "SWE", "resource_type": 1, "resource": "steel", "requested_factories": 3, "allocated_factories": 3, "desired_resource_raw": "2400000", "cancel_available": True, "modify_available": True, "unit_step": 8, "maximum_units": 40},
                    # Exporter tightened trade law: requested 24 tungsten (3 civs), exporter max shrunk to 8!
                    {"id": 1002, "seller_id": 11, "seller_tag": "POR", "resource_type": 2, "resource": "tungsten", "requested_factories": 3, "allocated_factories": 1, "desired_resource_raw": "2400000", "cancel_available": True, "modify_available": True, "unit_step": 8, "maximum_units": 8},
                    # Full surplus: importing 8 chromium (1 civ), balance is +18 -> full trade.cancel!
                    {"id": 1003, "seller_id": 12, "seller_tag": "TUR", "resource_type": 3, "resource": "chromium", "requested_factories": 1, "allocated_factories": 1, "desired_resource_raw": "800000", "cancel_available": True, "modify_available": True, "unit_step": 8, "maximum_units": 16},
                ],
                "offers": [
                    {"id": 2002, "seller_id": 13, "seller_tag": "SOV", "resource_type": 2, "resource": "tungsten", "suggested_units": 8, "unit_step": 8, "maximum_units": 32, "factory_cost_for_suggestion": 1},
                ],
            },
        },
    }


class TestPlaytestGuardsV3(unittest.TestCase):
    def test_trade_roi_and_alerts_detect_exporter_shrink_and_partial_modify(self):
        st = _sample_state()
        res = ec.calculate_trade_roi(st)

        # 1. Exporter shrinkage (POR tungsten shrunk from 24 to 8) detected with valid trade.modify + SOV replacement
        self.assertEqual(len(res["shrunk_contracts"]), 1)
        sh = res["shrunk_contracts"][0]
        self.assertEqual(sh["contract_id"], 1002)
        self.assertEqual(sh["suggested_action"], {"operation": "trade.modify", "parameter": 1002, "secondary": 8})
        self.assertEqual(sh["replacement_offer"]["seller_tag"], "SOV")
        episode.validate_decision(st, {**sh["suggested_action"], "world": 1, "action_revision": 12, "reason": "shrink POR"})
        episode.validate_decision(st, {**sh["replacement_offer"]["suggested_action"], "world": 1, "action_revision": 12, "reason": "buy SOV"})

        # 2. Partial surplus steel (24 imported, +10 surplus) -> trade.modify down to 16; full surplus chromium -> trade.cancel
        self.assertEqual(len(res["modify_down_candidates"]), 1)
        md = res["modify_down_candidates"][0]
        self.assertEqual(md["suggested_action"], {"operation": "trade.modify", "parameter": 1001, "secondary": 16})
        episode.validate_decision(st, {**md["suggested_action"], "world": 1, "action_revision": 12, "reason": "trim steel"})

        by_cid = {c["contract_id"]: c for c in res["cancel_candidates"]}
        self.assertEqual(by_cid[1001]["action_type"], "modify")
        self.assertEqual(by_cid[1003]["action_type"], "cancel")
        episode.validate_decision(st, {**by_cid[1003]["suggested_action"], "world": 1, "action_revision": 12, "reason": "cancel chrome"})

        # 3. Digest alerts surface both shrunk contracts and over-imports automatically
        dig = state_digest.build_digest(st, slim=True)
        alerts = dig["alerts"]
        self.assertIn("trade_contract_shortfall", alerts)
        self.assertEqual(alerts["trade_contract_shortfall"]["contracts"][0]["contract_id"], 1002)
        self.assertIn("trade_over_import", alerts)
        self.assertEqual({c["contract_id"] for c in alerts["trade_over_import"]["contracts"]}, {1001, 1003})

    def test_research_ahead_and_nuclear_trap_plus_mio_and_facility_alerts_and_primer(self):
        st = _sample_state()
        dig = state_digest.build_digest(st, slim=True)
        alerts = dig["alerts"]

        # Ahead-of-time 1940 airframe & 1940 atomic_research in 1937 both flagged; current-year basic_machine_tools is clean
        self.assertIn("research_ahead_of_time_trap", alerts)
        trapped_techs = {s["tech"] for s in alerts["research_ahead_of_time_trap"]["slots"]}
        self.assertEqual(trapped_techs, {"improved_small_airframe", "atomic_research"})
        self.assertIn("nuclear_facility", alerts["research_ahead_of_time_trap"]["fix"])

        # Idle facility hint & missing MIO on active military line both surfaced
        self.assertEqual(alerts["unassigned_research_facilities"], [1])
        self.assertIn("research.assign_scientist(1, 7)", alerts["unassigned_research_facilities_hint"])
        self.assertIn("production_lines_missing_mio", alerts)
        self.assertEqual(alerts["production_lines_missing_mio"]["lines"][0]["line"], 0)

        # Staff note fires on research.start choosing atomic_research in 1937, NOT on 1936 concentrated_industry
        rt = mcp_server.Hoi4McpRuntime(existing_pids_fn=lambda: [])
        bad_notes = rt._collect_decision_staff_notes(st, {"operation": "research.start", "parameter": 3, "secondary": 201})
        self.assertTrue(any(n.get("code") == "RESEARCH_AHEAD_OF_TIME_OR_NUCLEAR_TRAP" for n in bad_notes))
        good_notes = rt._collect_decision_staff_notes(st, {"operation": "research.start", "parameter": 3, "secondary": 202})
        self.assertFalse(any(n.get("code") == "RESEARCH_AHEAD_OF_TIME_OR_NUCLEAR_TRAP" for n in good_notes))

        # Opening prompt embeds core HOI4 1.20.1.0 primer + pre-play mode & anti-clock-running rules
        _, msgs = mcp_schemas.render_prompt("opening_grand_strategy", {"country_tag": "GER"})
        prompt_txt = msgs[0]["content"]["text"]
        self.assertIn("hoi4-gameplay-primer.md", prompt_txt)
        self.assertIn("atomic_research", prompt_txt)
        self.assertIn("Anschluss", prompt_txt)
        self.assertIn("competitive_master", prompt_txt)
        self.assertIn("feature_test", prompt_txt)
        self.assertIn("deadline_milestones", prompt_txt)
        self.assertIn("ANTI-CLOCK-RUNNING", prompt_txt)

    def test_layer2_parallel_training_facilities_doctrine_mastery_and_fragmentation_alert(self):
        st = _sample_state()
        st["snapshot"]["capabilities"]["actions"]["allowed"].extend([
            "military.train",
            "construction.queue_province",
        ])
        st["construction"] = {
            "available": True,
            "province_and_railway_supported": True,
            "province_building_types": {
                "naval_base": 1,
                "bunker": 2,
                "coastal_bunker": 3,
                "supply_node": 4,
                "land_facility": 5,
                "naval_facility": 6,
                "air_facility": 7,
                "nuclear_facility": 8,
            },
        }
        st["military"] = {
            "available": True,
            "training": {
                "available": True,
                "start_available": True,
                "parallel_series_supported": True,
                "templates": [
                    {"index": 0, "id": 10, "name": "Infanterie-Division", "can_train": True, "native_queue_condition": True, "default_province": 6521},
                    {"index": 1, "id": 11, "name": "Panzer-Division", "can_train": True, "native_queue_condition": True, "default_province": 6521},
                ],
                "queue": [
                    {"index": 0, "template_id": 10, "template": "Infanterie-Division", "series": 1, "lines": [{"line": 0}]},
                    {"index": 1, "template_id": 10, "template": "Infanterie-Division", "series": 1, "lines": [{"line": 0}]},
                    {"index": 2, "template_id": 10, "template": "Infanterie-Division", "series": 1, "lines": [{"line": 0}]},
                    {"index": 3, "template_id": 11, "template": "Panzer-Division", "series": 3, "lines": [{"line": 0}, {"line": 1}, {"line": 2}, {"line": 3}]},
                ],
            },
        }
        st["politics"] = {
            "available": True,
            "fixed_scale": 100000,
            "political_power_raw": "35000000",
            "laws": [{"id": 1, "name": "war_economy", "can_select": True, "installed": False, "cost_raw": "15000000"}],
            "doctrines": {
                "available": True,
                "tracks": [
                    {
                        "index": 0,
                        "key": "land",
                        "active_grand": "grand_battleplan",
                        "slots": [
                            {"slot": 0, "unlocked_sub_id": 1, "unlocked_sub": "mobile_infantry", "mastery_level": 2, "mastery_raw": "14500000"},
                        ],
                    }
                ],
            },
        }

        # 1. Semantic packing for military.train(count=6, series=2) & series="infinite"
        dec_pack = {"operation": "military.train", "parameter": "Infanterie-Division", "secondary": 6521, "count": 6, "series": 2}
        res_dec, aliases = semantic_resolver.resolve_decision_aliases(st, dec_pack)
        expected_packed = 0 | (6 << 8) | (2 << 16)
        self.assertEqual(res_dec["parameter"], expected_packed)
        self.assertTrue(any("parallel=6,series=2" in str(a.get("label") or "") for a in aliases))
        episode.validate_decision(st, {**res_dec, "world": 1, "action_revision": 12, "reason": "batch train"})
        snap_tr = {"world": {"incarnation": 1}, "capabilities": {"training": {"start_available": True}}}
        with self.assertRaisesRegex(ValueError, "TRAINING_UNAVAILABLE_OR_INVALID_TEMPLATE_PROVINCE"):
            hoi4_act_mod.act(ROOT, 1, "military.train", hours=(0 | (65 << 8)), technology=6521, snapshot=snap_tr)

        dec_inf = {"operation": "military.train", "parameter": 1, "secondary": 6521, "count": 4, "series": "infinite"}
        res_inf, _ = semantic_resolver.resolve_decision_aliases(st, dec_inf)
        self.assertEqual(res_inf["parameter"], 1 | (4 << 8) | (255 << 16))
        episode.validate_decision(st, {**res_inf, "world": 1, "action_revision": 12, "reason": "endless panzers"})

        with self.assertRaises(ValueError):
            semantic_resolver.resolve_decision_aliases(st, {"operation": "military.train", "parameter": 0, "secondary": 6521, "count": 65})
        with self.assertRaises(ValueError):
            semantic_resolver.resolve_decision_aliases(st, {"operation": "military.train", "parameter": 0, "secondary": 6521, "series": 100})
        rt = mcp_server.Hoi4McpRuntime(existing_pids_fn=lambda: [])
        with self.assertRaises(ValueError):
            rt._precheck_raw_decision({"operation": "focus.select", "parameter": 1, "count": 2})

        # 2. Experimental facilities accepted via construction.queue_province aliases & validator
        for alias, expected_id in (("land_facility", 5), ("naval_facility", 6), ("air_facility", 7), ("nuclear_facility", 8), ("核设施", 8)):
            fac_dec, _ = semantic_resolver.resolve_decision_aliases(
                st, {"operation": "construction.queue_province", "parameter": 6521, "secondary": alias}
            )
            self.assertEqual(fac_dec["secondary"], expected_id)
            episode.validate_decision(st, {**fac_dec, "world": 1, "action_revision": 12, "reason": f"build {alias}"})

        # 3. Digest surfaces parallel/series queue_groups, fragmented_training_queue alert, doctrines.active_mastery, severe_resource_deficit & severe PP hint
        dig = state_digest.build_digest(st, slim=True)
        alerts = dig["alerts"]
        self.assertIn("fragmented_training_queue", alerts)
        self.assertEqual(alerts["fragmented_training_queue"]["single_division_rows_by_template"].get("10"), 3)
        q_groups = dig["domains"]["military"]["training"]["queue_groups"]
        panzer_row = next(g for g in q_groups if g.get("group") == 3)
        self.assertEqual(panzer_row["parallel"], 4)
        self.assertEqual(panzer_row["series"], 3)
        self.assertEqual(panzer_row["template"], "Panzer-Division")

        active_mastery = dig["domains"]["politics"]["doctrines"]["active_mastery"]
        self.assertEqual(active_mastery[0]["sub"], "mobile_infantry")
        self.assertEqual(active_mastery[0]["mastery_level"], 2)
        self.assertAlmostEqual(active_mastery[0]["mastery"], 145.0, places=1)

        self.assertIn("severe_resource_deficit", alerts)
        self.assertIn("tungsten", alerts["severe_resource_deficit"]["deficits"])
        self.assertIn("SEVERE PP hoarding", alerts["pp_calc_hint"])
        # Regression check: surplus_trade_contracts still fires even with 0 training rows
        st_no_q = {**st, "military": {**st["military"], "training": {**st["military"]["training"], "queue": []}}}
        dig_no_q = state_digest.build_digest(st_no_q, slim=True)
        self.assertIn("surplus_trade_contracts", dig_no_q["alerts"])
        self.assertNotIn("fragmented_training_queue", dig_no_q["alerts"])

    def test_pre_play_objective_deadline_milestones_and_clock_running_audit(self):
        st = _sample_state()
        st["politics"] = {
            "available": True,
            "fixed_scale": 100000,
            "political_power_raw": "59300000",
            "laws": [{"id": 1, "name": "war_economy", "can_select": True, "installed": False, "cost_raw": "15000000"}],
        }
        strategic_planner.ensure_strategic_plan(st)

        # 1. Play mode & deadline milestones stored cleanly and surfaced in compact_plan_meta
        strategic_planner.update_strategic_plan(
            st,
            play_mode="competitive_master",
            deadline_date="1938-07-01",
            deadline_milestones=["Anschluss completed", "70+ equipped divisions", "Zero severe resource deficits"],
            overall_strategy="Early core expansion",
        )
        meta = strategic_planner.compact_plan_meta(st)
        self.assertEqual(meta["play_mode"], "competitive_master")
        self.assertEqual(meta["deadline_date"], "1938-07-01")
        self.assertEqual(meta["deadline_milestones"][0], "Anschluss completed")

        strategic_planner.update_strategic_plan(st, play_mode="feature_test")
        self.assertEqual(strategic_planner.compact_plan_meta(st)["play_mode"], "feature_test")

        with self.assertRaises(ValueError):
            strategic_planner.update_strategic_plan(st, play_mode="idle_simcity")
        with self.assertRaises(ValueError):
            strategic_planner.update_strategic_plan(st, deadline_date="1938/07/01")

        # 2. Anti-clock-running audit fires on >=7d time.wait when PP/resources/ahead-research/overdue-plan are neglected
        st["strategic_plan"]["semi_annual_schedule"]["next_due_raw"] = 0
        rt = mcp_server.Hoi4McpRuntime(existing_pids_fn=lambda: [])
        wait_notes = rt._collect_decision_staff_notes(st, {"operation": "time.wait", "parameter": 336, "secondary": 0})
        audit = next((n for n in wait_notes if n.get("code") == "CLOCK_RUNNING_RISK_AUDIT"), None)
        self.assertIsNotNone(audit)
        self.assertIn("unspent_pp=593", audit["headline"])
        self.assertIn("tungsten=-12.0", audit["headline"])
        self.assertIn("atomic_research", audit["headline"])
        self.assertIn("semi_annual_global_plan", audit["headline"])


if __name__ == "__main__":
    unittest.main()

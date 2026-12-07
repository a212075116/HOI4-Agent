import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))

import act as hoi4_act
import batch_helpers
import capitulation_calculator
import decision_feedback
import episode
import hoi4_calculators
import mcp_server
import occupation_garrison_calculator
import semantic_resolver
import state_digest


def _base_state(*, with_dlc=True):
    snap = {
        "mode": "singleplayer",
        "session": {"id": "sess-0000000000000001"},
        "world": {"incarnation": 1},
        "action_revision": 12,
        "state": {
            "date": {"raw": 60759371, "year": 1936, "month": 1, "day": 1},
            "manpower": 250000,
            "player_country": {"id": 16, "tag": "ITA"},
        },
        "capabilities": {
            "actions": {"available": True, "allowed": ["time.wait"]},
            "politics": {"available": True},
            "production": {"available": True},
            "research": {"available": True, "start_available": True},
            "events": {"available": True},
            "military": {"available": True, "full_unit_id_actions": True},
            "training": {"available": True},
        },
    }
    st = {
        "snapshot": snap,
        "politics": {
            "available": True,
            "political_power_raw": 10000000,
            "stability_raw": 65000,
            "war_support_raw": 55000,
            "laws": [],
            "occupation_supported": bool(with_dlc),
            "intelligence_supported": bool(with_dlc),
            "balance_of_power": (
                {
                    "active": True,
                    "id": "SWI_centralization_bop",
                    "value": -0.35,
                    "current_range": "SWI_canton_side_low",
                    "left_side": "SWI_canton_side",
                    "right_side": "SWI_council_side",
                }
                if with_dlc
                else {"active": False}
            ),
            "diplomacy": {
                "available": True,
                "targets": [
                    {"country_id": 10, "tag": "SOV", "at_war": False},
                    {"country_id": 22, "tag": "GRE", "at_war": False},
                    {"country_id": 25, "tag": "FRA", "at_war": False},
                ],
            },
            "peace": {
                "available": True,
                "pending": True,
                "complete": True,
                "can_act": True,
                "can_submit": True,
                "can_done": False,
                "round": 1,
                "score_available": 500,
                "capability_catalog_version": 1,
                "supported_actions": ["peace.select_take_state", "peace.select_puppet", "peace.submit", "peace.done"] if with_dlc else ["peace.select_take_state", "peace.submit", "peace.done"],
                "context": {"session": snap["session"], "world": snap["world"], "action_revision": 12},
                "options": [
                    {"type": "take_state", "target_country": 22, "target_tag": "GRE", "state_id": 164, "state_name": "Dodecanese", "price": 50, "selectable": True, "already_selected": False},
                    {"type": "puppet", "target_country": 22, "target_tag": "GRE", "state_id": 47, "state_name": "Attica", "price": 120, "selectable": True, "already_selected": False},
                ],
            },
        },
        "production": {
            "available": True,
            "mios_available": True,
            "mio_traits_supported": bool(with_dlc),
            "designer_supported": bool(with_dlc),
            "mios": [
                {"id": 0, "mio_id": "000000c40000004f", "key": "ITA_fiat_organization", "name": "FIAT", "size": 1, "available_trait_points": 1, "unlocked": True, "has_capacity": True},
            ],
            "lines": [],
            "equipment_choices": [],
        },
        "research": {
            "available": True,
            "country": {"id": 16, "tag": "ITA"},
            "slots": [],
            "candidates": [],
            "special_projects": {
                "available": True,
                "start_project_supported": bool(with_dlc),
                "facility_count": 1,
                "scientist_count": 1,
                "breakthroughs": {"specialization_land": 1.2, "specialization_air": 0.4},
                "facilities": [
                    {"id": 101, "building": "land_facility", "state_id": 2, "specializations": ["specialization_land"], "has_active_project": False, "assigned_scientist_id": 7},
                ],
                "scientists": [
                    {"id": 7, "name": "Enrico", "available": True, "assigned": True, "specializations": [{"key": "specialization_land", "level": 2}]},
                ],
                "projects": [
                    {"index": 0, "key": "sp_land_flamethrower_tank", "specialization": "specialization_land", "breakthrough_cost": 1, "completed": False, "can_start": True},
                    {"index": 1, "key": "sp_land_super_heavy_howitzer", "specialization": "specialization_land", "breakthrough_cost": 3, "completed": False, "can_start": False},
                ],
            },
        },
        "military": {
            "available": True,
            "units": [],
            "training": {
                "available": True,
                "sub_unit_catalog": [
                    {"id": 1, "key": "infantry"},
                    {"id": 2, "key": "cavalry"},
                    {"id": 3, "key": "artillery_brigade"},
                    {"id": 4, "key": "military_police"},
                ],
                "templates": [
                    {
                        "index": 1,
                        "id": "000001f900000034",
                        "name": "Divisione di Fanteria",
                        "manpower": 9500,
                        "composition": {
                            "available": True,
                            "regiments": {"cells": [{"definition_id": 1}] * 9 + [{"definition_id": 3}] * 1},
                            "support": {"cells": []},
                        },
                    },
                    {
                        "index": 5,
                        "id": "000001fd00000034",
                        "name": "Reggimento di Cavalleria",
                        "manpower": 4000,
                        "composition": {
                            "available": True,
                            "regiments": {"cells": [{"definition_id": 2}] * 4},
                            "support": {"cells": []},
                        },
                    },
                    {
                        "index": 6,
                        "id": "000001fe00000034",
                        "name": "Polizia Militare Cav",
                        "manpower": 10500,
                        "composition": {
                            "available": True,
                            "regiments": {"cells": [{"definition_id": 2}] * 10},
                            "support": {"cells": [{"definition_id": 4}]},
                        },
                    },
                ],
            },
        },
        "occupation": {
            "available": True,
            "world": 1,
            "action_revision": 12,
            "default_law": "military_governor_occupation",
            "default_garrison_template": {"id": "000001f900000034", "name": "Divisione di Fanteria"},
            "total_garrison_manpower_need": 45000,
            "laws": [
                {"index": 0, "id": 68390, "key": "missing_garrison_scaled_effect", "is_default": False, "is_starting": True},
                {"index": 1, "id": 68391, "key": "no_garrison", "is_default": False, "is_starting": False},
                {"index": 3, "id": 68393, "key": "foreign_civilian_oversight", "is_default": False, "is_starting": False},
                {"index": 4, "id": 60275, "key": "local_police_force_garrison", "is_default": False, "is_starting": False},
                {"index": 5, "id": 68394, "key": "secret_police_oversight", "is_default": False, "is_starting": False},
                {"index": 7, "id": 68396, "key": "military_governor_occupation", "is_default": True, "is_starting": False},
                {"index": 8, "id": 68397, "key": "martial_law_occupation", "is_default": False, "is_starting": False},
            ],
            "garrison_templates": [
                {"index": 0, "id": "0000001300000034", "name": "", "manpower": 1400},
                {"index": 1, "id": "000001f900000034", "name": "Divisione di Fanteria", "manpower": 9500},
                {"index": 5, "id": "000001fd00000034", "name": "Reggimento di Cavalleria", "manpower": 4000},
                {"index": 6, "id": "000001fe00000034", "name": "Polizia Militare Cav", "manpower": 10500},
            ],
            "occupied_countries": [
                {
                    "country_id": 22,
                    "tag": "GRE",
                    "avg_resistance": 2.0,
                    "avg_compliance": 70.0,
                    "override_law": None,
                    "effective_law": "military_governor_occupation",
                    "available_law_indices": [1, 3, 4, 5, 7, 8],
                    "states": [
                        {"state_id": 164, "has_resistance": True, "resistance": 2.0, "resistance_target": 5.0, "compliance": 70.0, "manpower_needed": 3750, "manpower_fulfilled": 3750, "fulfillment_pct": 100.0},
                    ],
                },
                {
                    "country_id": 79,
                    "tag": "CRO",
                    "avg_resistance": 44.0,
                    "avg_compliance": 12.0,
                    "override_law": None,
                    "effective_law": "foreign_civilian_oversight",
                    "available_law_indices": [1, 3, 4, 5, 7, 8],
                    "states": [
                        {"state_id": 163, "has_resistance": True, "resistance": 44.0, "resistance_target": 52.0, "compliance": 12.0, "manpower_needed": 5000, "manpower_fulfilled": 2500, "fulfillment_pct": 50.0},
                    ],
                },
            ],
        },
        "mio": {
            "available": True,
            "world": 1,
            "action_revision": 12,
            "mios": [
                {
                    "index": 0,
                    "mio_id": "000000c40000004f",
                    "key": "ITA_fiat_organization",
                    "name": "FIAT",
                    "size": 1,
                    "available_trait_points": 1,
                    "traits": [
                        {"index": 0, "token": 34871, "key": "ITA_mio_trait_new_industrialization_program", "unlocked": False, "can_unlock": True, "equipment_bonuses": {"production_capacity_factor": 0.1}},
                        {"index": 1, "token": 33860, "key": "generic_mio_trait_simplified_suspension", "unlocked": False, "can_unlock": False, "equipment_bonuses": {"reliability": 0.05}},
                    ],
                },
            ],
        },
        "intelligence": {
            "available": True,
            "world": 1,
            "action_revision": 12,
            "agency": {
                "created": True,
                "in_creation": False,
                "can_create": False,
                "free_operative_slots": 1,
            },
            "upgrades": [
                {"index": 6, "key": "upgrade_anti_partisan", "branch": "branch_defense", "level": 0, "max_level": 2, "civ_cost": 5, "days": 30, "can_start": True},
                {"index": 2, "key": "upgrade_army_department", "branch": "branch_intelligence", "level": 1, "max_level": 1, "civ_cost": 5, "days": 30, "can_start": False},
            ],
            "recruitable_operatives": [
                {"slot_index": 0, "name": "Marco Rossi"},
            ],
            "operatives": [
                {"id": "000000ab00000041", "name": "Elena Bianchi", "mission_type": "no_mission", "state": "on_mission"},
            ],
            "intel_networks": [
                {"country_id": 10, "tag": "SOV", "strength": 62.5},
            ],
            "collaborations": [
                {"country_id": 10, "tag": "SOV", "collab_pct": 60.0},
            ],
            "operations_catalog": [
                {"key": "operation_collaboration_government", "required_operatives": 2, "network_strength": 50},
            ],
        },
        "inventory": {"available": True, "shortages": []},
        "events": {"available": True, "events": [], "popups": []},
        "focus": {"available": True, "current": {"name": "ITA_ethiopian_war_logistics"}, "candidates": []},
        "construction": {"available": True, "civ_free": 0, "queue": [], "locations": []},
    }
    return st


class TestFullDlcBindingsAndCalculators(unittest.TestCase):
    def test_occupation_garrison_optimizer_ranking_and_laws(self):
        st = _base_state(with_dlc=True)
        res = occupation_garrison_calculator.calculate_occupation_garrison_optimizer(st)
        self.assertTrue(res["available"])
        # 10x Cav + MP (437.5 MP/supp) beats 4x Cav (500 MP/supp) beats 9x Inf+Art (1055.6 MP/supp)
        self.assertEqual(res["best_garrison_template"]["name"], "Polizia Militare Cav")
        self.assertTrue(res["template_switch_recommended"])
        self.assertGreater(res["template_mp_savings_pct"], 50.0)
        # GRE (low res 2%, high comp 70%) -> foreign_civilian_oversight; CRO (high res 44%, 50% ful) -> martial_law_occupation
        by_tag = {r["tag"]: r for r in res["country_law_recommendations"]}
        self.assertEqual(by_tag["GRE"]["recommended_law"], "foreign_civilian_oversight")
        self.assertEqual(by_tag["CRO"]["recommended_law"], "martial_law_occupation")
        # Ready actions include template switch + per-country law changes, never pseudo-laws
        ops = {(a["operation"], a["parameter"], a["secondary"]) for a in res["ready_actions"]}
        self.assertIn(("occupation.set_garrison_template", 0, 6), ops)
        self.assertIn(("occupation.set_law", 22, 3), ops)
        self.assertIn(("occupation.set_law", 79, 8), ops)
        self.assertTrue(res["anti_partisan_operative_tip"])
        self.assertIn("root_out_resistance", res["anti_partisan_operative_tip"])

    def test_occupation_calculator_registration_and_recommendation(self):
        st = _base_state(with_dlc=True)
        self.assertIn("occupation_garrison_optimizer", hoi4_calculators.VALID_CALCULATORS)
        summary = hoi4_calculators.run_calculator(st, "all_summary")
        self.assertTrue(summary["occupation_garrison_optimizer"]["available"])
        md = hoi4_calculators.render_calculators_overview_markdown(st)
        self.assertIn("## 20. Occupation & Garrison Optimizer", md)
        recs = hoi4_calculators.recommend_calculators_for_state(st, max_items=5)
        self.assertTrue(any(r["calculator"] == "occupation_garrison_optimizer" for r in recs))

    def test_capitulation_planner_links_live_intelligence_collaboration(self):
        st = _base_state(with_dlc=True)
        syn = {
            "player_tag": "ITA",
            "target_tag": "SOV",
            "war_support": 0.80,
            "is_major": True,
            "core_provinces": [
                {"id": 1001, "vp": 30, "owner": "SOV", "controller": "SOV", "state_id": 219, "city_name": "Moscow", "terrain": "urban", "neighbors": [1002]},
                {"id": 1002, "vp": 20, "owner": "SOV", "controller": "SOV", "state_id": 195, "city_name": "Leningrad", "terrain": "urban", "neighbors": [1001, 1003]},
                {"id": 1003, "vp": 10, "owner": "ITA", "controller": "ITA", "state_id": 1, "city_name": "Front", "terrain": "plains", "neighbors": [1002]},
            ],
        }
        res = capitulation_calculator.calculate_capitulation_planner(st, params={"target_tag": "SOV", "synthetic_override": syn})
        self.assertTrue(res["available"])
        bd = res["surrender_limit_breakdown"]
        self.assertEqual(bd["collaboration_source"], "live_intelligence_ram")
        self.assertEqual(bd["collaboration_pct"], 60.0)
        self.assertAlmostEqual(bd["collaboration_delta"], -0.18, places=4)
        self.assertAlmostEqual(res["effective_surrender_limit"], 0.62, places=4)
        self.assertIn("collaboration_advice", res)
        self.assertEqual(res["collaboration_advice"]["current_network_strength"], 62.5)
        # Explicit param override takes precedence over live RAM
        res2 = capitulation_calculator.calculate_capitulation_planner(st, params={"target_tag": "SOV", "collaboration_pct": 0.0, "synthetic_override": syn})
        self.assertEqual(res2["surrender_limit_breakdown"]["collaboration_source"], "param_override")
        self.assertAlmostEqual(res2["effective_surrender_limit"], 0.80, places=4)

    def test_encode_intel_operation_spec(self):
        txt = hoi4_act.encode_intel_operation_spec({
            "op": "operation_collaboration_government",
            "target": 10,
            "auto_commence": True,
            "auto_repeat": True,
            "operatives": ["000000ab00000041"],
        })
        self.assertIn("op=operation_collaboration_government\n", txt)
        self.assertIn("target=10\n", txt)
        self.assertIn("auto_commence=1\n", txt)
        self.assertIn("auto_repeat=1\n", txt)
        self.assertIn("operative=000000ab00000041\n", txt)
        with self.assertRaises(ValueError):
            hoi4_act.encode_intel_operation_spec({"op": "bad op!", "target": 10})
        with self.assertRaises(ValueError):
            hoi4_act.encode_intel_operation_spec({"op": "operation_collaboration_government", "target": 0})

    def test_episode_capabilities_fail_closed_and_validation(self):
        # Fail-closed when DLC flags are false
        st_off = _base_state(with_dlc=False)
        episode.project_snapshot_capabilities(st_off)
        allowed_off = st_off["snapshot"]["capabilities"]["actions"]["allowed"]
        for op in ("occupation.observe", "occupation.set_law", "mio.observe", "mio.unlock_trait", "research.start_special_project", "peace.select_puppet", "intelligence.observe", "intelligence.create_agency"):
            self.assertNotIn(op, allowed_off)

        # Enabled when live flags are true
        st_on = _base_state(with_dlc=True)
        episode.project_snapshot_capabilities(st_on)
        allowed_on = st_on["snapshot"]["capabilities"]["actions"]["allowed"]
        for op in (
            "occupation.observe", "occupation.set_law", "occupation.set_garrison_template",
            "mio.observe", "mio.unlock_trait", "research.start_special_project", "peace.select_puppet",
            "intelligence.observe", "intelligence.create_agency", "intelligence.upgrade_agency",
            "intelligence.recruit_operative", "intelligence.assign_operative_mission", "intelligence.start_operation",
        ):
            self.assertIn(op, allowed_on)

        # Validations
        base_ctx = {"world": 1, "action_revision": 12, "reason": "test"}
        episode.validate_decision(st_on, {**base_ctx, "operation": "occupation.set_law", "parameter": 22, "secondary": 3})
        with self.assertRaises(ValueError):
            episode.validate_decision(st_on, {**base_ctx, "operation": "occupation.set_law", "parameter": 999, "secondary": 3})
        episode.validate_decision(st_on, {**base_ctx, "operation": "mio.unlock_trait", "parameter": 0, "secondary": 0})
        with self.assertRaises(ValueError):
            episode.validate_decision(st_on, {**base_ctx, "operation": "mio.unlock_trait", "parameter": 0, "secondary": 1})
        episode.validate_decision(st_on, {**base_ctx, "operation": "research.start_special_project", "parameter": 101, "secondary": 0})
        with self.assertRaises(ValueError):
            episode.validate_decision(st_on, {**base_ctx, "operation": "research.start_special_project", "parameter": 101, "secondary": 1})
        episode.validate_decision(st_on, {**base_ctx, "operation": "peace.select_puppet", "parameter": 22, "secondary": 47})
        episode.validate_decision(st_on, {**base_ctx, "operation": "intelligence.upgrade_agency", "parameter": 6, "secondary": 0})
        with self.assertRaises(ValueError):
            episode.validate_decision(st_on, {**base_ctx, "operation": "intelligence.upgrade_agency", "parameter": 2, "secondary": 0})
        episode.validate_decision(st_on, {**base_ctx, "operation": "intelligence.assign_operative_mission", "parameter": 0, "secondary": (1 << 24) | 16, "unit": "000000ab00000041"})
        episode.validate_decision(st_on, {**base_ctx, "operation": "intelligence.start_operation", "parameter": 0, "secondary": 0, "intel_op_spec": {"op": "operation_collaboration_government", "target": 10}})
        batch_helpers.validate_decision_envelope({**base_ctx, "operation": "intelligence.start_operation", "parameter": 0, "secondary": 0, "intel_op_spec": {"op": "operation_collaboration_government", "target": 10}})

    def test_semantic_resolver_all_dlc_aliases(self):
        st = _base_state(with_dlc=True)
        r1, _ = semantic_resolver.resolve_decision_aliases(st, {"operation": "occupation.set_law", "parameter": "GRE", "secondary": "local_police_force_garrison"})
        self.assertEqual((r1["parameter"], r1["secondary"]), (22, 4))

        r2, _ = semantic_resolver.resolve_decision_aliases(st, {"operation": "occupation.set_garrison_template", "parameter": "default", "secondary": "Reggimento di Cavalleria"})
        self.assertEqual((r2["parameter"], r2["secondary"]), (0, 5))

        r3, _ = semantic_resolver.resolve_decision_aliases(st, {"operation": "mio.unlock_trait", "parameter": "ITA_fiat_organization", "secondary": "ITA_mio_trait_new_industrialization_program"})
        self.assertEqual((r3["parameter"], r3["secondary"]), (0, 0))

        r4, _ = semantic_resolver.resolve_decision_aliases(st, {"operation": "research.start_special_project", "parameter": 101, "secondary": "sp_land_flamethrower_tank"})
        self.assertEqual((r4["parameter"], r4["secondary"]), (101, 0))

        # Swapped puppet params auto-repaired!
        r5, _ = semantic_resolver.resolve_decision_aliases(st, {"operation": "peace.select_puppet", "parameter": 47, "secondary": 0})
        self.assertEqual((r5["parameter"], r5["secondary"]), (22, 47))

        r6, _ = semantic_resolver.resolve_decision_aliases(st, {"operation": "intelligence.upgrade_agency", "parameter": "anti_partisan"})
        self.assertEqual(r6["parameter"], 6)

        r7, _ = semantic_resolver.resolve_decision_aliases(st, {"operation": "intelligence.assign_operative_mission", "unit": "000000ab00000041", "mission": "build_intel_network", "target": 16})
        self.assertEqual(r7["secondary"], (1 << 24) | 16)
        self.assertNotIn("mission", r7)
        self.assertNotIn("target", r7)

        r8, _ = semantic_resolver.resolve_decision_aliases(st, {"operation": "intelligence.start_operation", "intel_op_spec": {"op": "operation_collaboration_government", "target": "SOV"}})
        self.assertEqual(r8["intel_op_spec"]["target"], 10)

    def test_digest_alerts_and_inspect_views(self):
        st = _base_state(with_dlc=True)
        episode.project_snapshot_capabilities(st)
        dig = state_digest.build_digest(st, slim=True)
        pol = dig["domains"]["politics"]
        self.assertTrue(pol["balance_of_power"]["active"])
        self.assertEqual(pol["balance_of_power"]["id"], "SWI_centralization_bop")
        sp = dig["domains"]["research"]["special_projects"]
        self.assertTrue(sp["start_project_supported"])
        self.assertEqual(sp["breakthroughs"]["specialization_land"], 1.2)
        alerts = dig["alerts"]
        self.assertIn("mio_unspent_trait_points", alerts)
        self.assertIn("special_project_startable", alerts)
        self.assertIn("occupation_resistance_alert", alerts)
        self.assertIn("free_operative_slots", alerts)

        self.assertTrue(state_digest.extract_domain_detail(st, "politics", filter_id="occupation", compact=True)["available"])
        self.assertTrue(state_digest.extract_domain_detail(st, "politics", filter_id="occupation", compact=False)["available"])
        self.assertTrue(state_digest.extract_domain_detail(st, "politics", filter_id="intelligence", compact=True)["available"])
        self.assertTrue(state_digest.extract_domain_detail(st, "politics", filter_id="bop", compact=True)["active"])
        self.assertTrue(state_digest.extract_domain_detail(st, "production", filter_id="mio_traits", compact=True)["available"])

        fb = decision_feedback.build_rejection_feedback(st, {"operation": "mio.unlock_trait"}, "MIO_TRAIT_NOT_UNLOCKABLE")
        self.assertIn("mio_traits", fb["hint"])

    def test_mcp_inspect_aliases_and_auto_refresh(self):
        st = _base_state(with_dlc=True)
        st.pop("occupation", None)
        st.pop("intelligence", None)
        st.pop("mio", None)
        episode.project_snapshot_capabilities(st)
        srv = mcp_server.Hoi4McpRuntime()
        fake_sess = mock.Mock()
        fake_sess.state = st
        fake_sess.host = str(ROOT / "test")
        fake_sess.pid = 12345
        srv.session = fake_sess

        def fake_act(host, pid, op, **kwargs):
            if op == "occupation.observe":
                return {"code": "OK", "occupation": _base_state(with_dlc=True)["occupation"]}
            if op == "mio.observe":
                return {"code": "OK", "mio": _base_state(with_dlc=True)["mio"]}
            if op == "intelligence.observe":
                return {"code": "OK", "intelligence": _base_state(with_dlc=True)["intelligence"]}
            return {"code": "NATIVE_ERROR"}

        with mock.patch.object(mcp_server.hoi4_act_mod, "act", side_effect=fake_act):
            res_occ = srv.inspect_domain("occupation")
            self.assertEqual(res_occ["domain"], "politics")
            self.assertEqual(res_occ["aliased_from"], "occupation")
            self.assertTrue(res_occ["data"]["available"])

            res_mio = srv.inspect_domain("mio_traits")
            self.assertEqual(res_mio["domain"], "production")
            self.assertTrue(res_mio["data"]["available"])

            res_intel = srv.inspect_domain("intel")
            self.assertEqual(res_intel["domain"], "politics")
            self.assertTrue(res_intel["data"]["available"])

            res_calc = srv.calculate("occupation_garrison_optimizer")
            self.assertTrue(res_calc["available"])

    def test_wave2_invasion_paradrop_air_peace_autonomy_cryptology(self):
        st = _base_state(with_dlc=True)
        st["politics"]["autonomy_supported"] = True
        st["politics"]["subjects_autonomy"] = {
            "available": True,
            "is_subject": False,
            "subjects": [
                {"country_id": 60, "tag": "MAL", "autonomy_state": "autonomy_integrated_puppet", "next_lower_state": "ANNEX", "can_lower_autonomy": True, "can_annex": True, "lower_pp_cost": 300.0},
            ],
        }
        st["politics"]["peace"]["supported_actions"].append("peace.select_action")
        st["politics"]["peace"]["options"] = [
            {"option_index": 1, "type": "take_navy", "target_country": 22, "state_id": 77, "ship_name": "Averof", "navy_share_pct": 100.0, "price": 100, "selectable": True, "already_selected": False, "can_stackables": False},
            {"option_index": 2, "type": "puppet", "target_country": 22, "state_id": 47, "price": 120, "selectable": True, "already_selected": False, "can_stackables": True, "valid_stackables": ["demilitarized_zone", "war_reparation", "resource_rights"]},
        ]
        st["politics"]["peace"]["staged_actions"] = [
            {"staged_index": 1, "type": "puppet", "target_country": 22, "state_id": 47, "price": 120, "can_stackables": True, "stackables": ["war_reparation"]},
        ]
        st["intelligence"]["cryptology"] = {
            "available": True,
            "active": True,
            "own_encryption_level": 1,
            "decryption_power": 15.0,
            "active_decrypting_count": 1,
            "targets": [
                {"country_id": 10, "tag": "SOV", "is_decrypting": False, "progress": 100.0, "required": 100.0, "progress_pct": 100.0, "fully_decrypted": True, "bonus_active": False, "remaining_bonus_days": -1, "can_activate_bonus": True},
            ],
        }
        st["military"]["armies"] = {
            "available": True,
            "supported_actions": ["military.naval_invasion_create", "military.paradrop_create"],
            "targets": [{"index": 1, "id": "0000000100000001", "members": ["000000aa00000011"]}],
        }
        st["military"]["air"] = {
            "available": True,
            "capability_catalog_version": 1,
            "supported_actions": ["air.mission_enable", "air.mission_disable"],
            "wings": [{
                "id": "000000bb00000022",
                "assigned_region": 18,
                "mission_mask": 0,
                "supported_mission_mask": 2 | 64 | 1024,
                "all_missions_supported": True,
            }],
        }
        episode.project_snapshot_capabilities(st)
        allowed = st["snapshot"]["capabilities"]["actions"]["allowed"]
        for op in (
            "military.naval_invasion_create", "military.paradrop_create", "peace.select_action",
            "politics.change_subject_autonomy", "intelligence.set_decryption", "intelligence.activate_decryption",
        ):
            self.assertIn(op, allowed)

        # Specs
        s_inv = hoi4_act.encode_invasion_spec({"targets": [575, 11548], "floating_harbor": True, "units": ["000000aa00000011"]})
        self.assertIn("target=575\n", s_inv)
        self.assertIn("target=11548\n", s_inv)
        self.assertIn("floating_harbor=1\n", s_inv)
        with self.assertRaises(ValueError):
            hoi4_act.encode_invasion_spec({"targets": [575, 11548]}, is_paradrop=True)

        # Semantic aliases + validation
        r_air, _ = semantic_resolver.resolve_decision_aliases(st, {"operation": "air.mission_enable", "unit": "000000bb00000022", "secondary": "paradrop"})
        self.assertEqual(r_air["secondary"], 64)
        base_ctx = {"world": 1, "action_revision": 12, "reason": "test"}
        episode.validate_decision(st, {**base_ctx, "operation": "air.mission_enable", "parameter": 0, "secondary": 64, "unit": "000000bb00000022"})

        r_pa, _ = semantic_resolver.resolve_decision_aliases(st, {"operation": "peace.select_action", "parameter": 2, "secondary": "war_reparation"})
        self.assertEqual(r_pa["secondary"], 2)
        episode.validate_decision(st, {**base_ctx, "operation": "peace.select_action", "parameter": 1, "secondary": 0})
        episode.validate_decision(st, {**base_ctx, "operation": "peace.select_action", "parameter": 2, "secondary": 2})
        episode.validate_decision(st, {**base_ctx, "operation": "peace.select_action", "parameter": 0x10001, "secondary": 3})

        r_aut, _ = semantic_resolver.resolve_decision_aliases(st, {"operation": "politics.change_subject_autonomy", "parameter": "MAL", "secondary": "annex"})
        self.assertEqual((r_aut["parameter"], r_aut["secondary"]), (60, 0))
        episode.validate_decision(st, {**base_ctx, "operation": "politics.change_subject_autonomy", "parameter": 60, "secondary": 0})

        r_dec, _ = semantic_resolver.resolve_decision_aliases(st, {"operation": "intelligence.set_decryption", "parameter": "SOV", "secondary": "start"})
        self.assertEqual((r_dec["parameter"], r_dec["secondary"]), (10, 1))
        episode.validate_decision(st, {**base_ctx, "operation": "intelligence.set_decryption", "parameter": 10, "secondary": 1})
        episode.validate_decision(st, {**base_ctx, "operation": "intelligence.activate_decryption", "parameter": 10, "secondary": 0})

        episode.validate_decision(st, {**base_ctx, "operation": "military.naval_invasion_create", "parameter": 1, "secondary": 9458, "invasion_spec": {"targets": [575]}})
        episode.validate_decision(st, {**base_ctx, "operation": "military.paradrop_create", "parameter": 1, "secondary": 9458, "invasion_spec": {"target": 575}})

        # Digest & alerts
        dig = state_digest.build_digest(st, slim=True)
        self.assertIn("subject_autonomy_actionable", dig["alerts"])
        self.assertIn("cryptology_bonus_ready", dig["alerts"])
        self.assertEqual(dig["domains"]["politics"]["subjects_autonomy"]["subject_count"], 1)
        self.assertTrue(state_digest.extract_domain_detail(st, "politics", filter_id="autonomy", compact=True)["available"])

    def test_calculators_21_to_24_and_upgrades(self):
        st = _base_state(with_dlc=True)
        st["politics"]["autonomy_supported"] = True
        st["politics"]["subjects_autonomy"] = {
            "available": True,
            "is_subject": False,
            "subjects": [
                {"country_id": 60, "tag": "MAL", "autonomy_state": "autonomy_integrated_puppet", "next_lower_state": "ANNEX", "points": 0.0, "min_points": 0.0, "can_lower_autonomy": True, "can_annex": True, "lower_pp_cost": 300.0},
                {"country_id": 37, "tag": "CAN", "autonomy_state": "autonomy_dominion", "next_lower_state": "autonomy_colony", "points": 4400.0, "min_points": 4000.0, "can_lower_autonomy": False, "can_annex": False, "lower_pp_cost": 50.0},
            ],
        }
        st["politics"]["peace"]["supported_actions"].append("peace.select_action")
        st["politics"]["peace"]["options"] = [
            {"option_index": 1, "type": "take_navy", "target_country": 22, "state_id": 77, "ship_name": "Averof", "navy_share_pct": 100.0, "price": 100, "selectable": True, "already_selected": False, "can_stackables": False},
            {"option_index": 2, "type": "puppet", "target_country": 22, "state_id": 47, "price": 120, "selectable": True, "already_selected": False, "can_stackables": True, "valid_stackables": ["war_reparation", "resource_rights"]},
        ]
        st["intelligence"]["cryptology"] = {
            "available": True,
            "active": True,
            "own_encryption_level": 1,
            "decryption_power": 12.5,
            "active_decrypting_count": 1,
            "targets": [
                {"country_id": 10, "tag": "SOV", "is_decrypting": False, "progress": 100.0, "required": 100.0, "progress_pct": 100.0, "fully_decrypted": True, "bonus_active": False, "remaining_bonus_days": -1, "can_activate_bonus": True},
            ],
        }

        # #21 Peace Conference Optimizer
        r21 = hoi4_calculators.run_calculator(st, "peace_conference_optimizer")
        self.assertTrue(r21["available"])
        self.assertGreaterEqual(len(r21["recommended_bids"]), 1)
        self.assertTrue(any(a["operation"] == "peace.submit" for a in r21["ready_actions"]))

        # #22 Puppet & Annex Optimizer
        r22 = hoi4_calculators.run_calculator(st, "puppet_and_annex_optimizer")
        self.assertTrue(r22["available"])
        self.assertEqual(r22["annexable_count"], 1)
        self.assertTrue(any(a["operation"] == "politics.change_subject_autonomy" and a["parameter"] == 60 for a in r22["ready_actions"]))

        # #23 Intel & Collab Planner
        r23 = hoi4_calculators.run_calculator(st, "intel_and_collab_planner", params={"target_tag": "SOV"})
        self.assertTrue(r23["available"])
        self.assertTrue(any(a["operation"] == "intelligence.activate_decryption" and a["parameter"] == 10 for a in r23["ready_actions"]))

        # #24 MIO & Special Project Planner
        r24 = hoi4_calculators.run_calculator(st, "mio_and_special_project_planner")
        self.assertTrue(r24["available"])
        self.assertTrue(any(a["operation"] == "mio.unlock_trait" for a in r24["ready_actions"]))
        self.assertTrue(any(a["operation"] == "research.start_special_project" for a in r24["ready_actions"]))

        # All summary & markdown cover all 24 calculators
        summary = hoi4_calculators.run_calculator(st, "all_summary")
        for ck in ("peace_conference_optimizer", "puppet_and_annex_optimizer", "intel_and_collab_planner", "mio_and_special_project_planner"):
            self.assertTrue(summary[ck]["available"])
        md = hoi4_calculators.render_calculators_overview_markdown(st)
        self.assertIn("## 24. MIO & Special Project Planner", md)

    def test_plan1_opcodes_127_to_151_bindings_and_aliases(self):
        # 1. Fail-closed when Plan-1 native flags are absent
        st_off = _base_state(with_dlc=False)
        episode.project_snapshot_capabilities(st_off)
        allowed_off = st_off["snapshot"]["capabilities"]["actions"]["allowed"]
        for op in (
            "production.swap_variant", "production.set_conversion", "production.create_naval", "production.assign_dockyards",
            "mio.set_policy", "construction.queue_province", "construction.build_railway",
            "diplomacy.faction_action", "diplomacy.send_volunteers", "diplomacy.recall_volunteers", "diplomacy.send_lend_lease",
            "market.sell", "politics.release_nation", "intelligence.become_spymaster",
        ):
            self.assertNotIn(op, allowed_off)

        # 2. Full Plan-1 live capability projection & validations
        st = _base_state(with_dlc=True)
        st["production"].update({
            "swap_convert_supported": True,
            "naval_production_supported": True,
            "dockyards_total": 19,
            "dockyards_free": 4,
            "lines": [
                {"line": 0, "equipment": "infantry_equipment_1", "requested_factories": 5, "active_factories": 5, "converting": False, "can_convert": True, "has_convertible_stockpile": True},
            ],
            "equipment_choices": [
                {"equipment": 0, "name": "infantry_equipment_0", "military_line_supported": True, "already_producing": False},
                {"equipment": 1, "name": "infantry_equipment_1", "military_line_supported": True, "already_producing": True},
            ],
            "naval_lines": [{"line": 0, "equipment": "convoy_1", "requested_dockyards": 3, "active_dockyards": 3, "is_refit": False}],
            "naval_choices": [{"equipment": 12, "name": "convoy_1", "max_dockyards": 15}],
        })
        st["mio"]["mios"][0].update({
            "active_policy": None,
            "policy_cooldown_days": 0,
            "policies": [{"index": 2, "key": "mio_policy_welded_armor", "pp_cost": 25, "active": False, "can_attach": True}],
        })
        st["construction"].update({
            "province_and_railway_supported": True,
            "province_building_types": {"naval_base": 12790, "bunker": 22407, "coastal_bunker": 22408, "supply_node": 19646},
        })
        st["politics"].update({
            "plan1_diplomacy_supported": True,
            "market_sell_supported": True,
            "release_nation_supported": True,
            "releasable_countries": [{"country_id": 88, "tag": "SCO", "can_release": True, "can_return_territory": False}],
        })
        st["politics"]["peace"]["supported_actions"].append("peace.pass")
        st["intelligence"]["agency"].update({"faction_spymaster_id": 0, "is_spymaster": False, "can_become_spymaster": True})
        st["military"]["armies"] = {
            "available": True,
            "supported_actions": ["military.activate_ability", "military.cancel_training", "military.template_duplicate", "military.leader_learn_trait"],
            "targets": [{"index": 1, "id": "0000000100000001", "members": ["000000aa00000011"]}],
        }
        st["military"]["training"] = {
            "available": True,
            "templates": [{"index": 0, "name": "Infantry Division"}],
        }
        st["military"]["commanders"] = {
            "available": True,
            "targets": [{
                "index": 1,
                "leader": {"id": "0000000900000001", "name": "Rodolfo Graziani", "assigned_army_ref": "0000000100000001"},
                "available_trait_slots": 1,
                "learnable_traits": [{"index": 3, "key": "infantry_expert", "affordable": True}],
                "abilities": [{"index": 8, "key": "force_attack", "cp_cost": 12.0, "can_activate": True, "active": False, "on_cooldown": False}],
            }],
        }
        st["military"]["navy"] = {
            "available": True,
            "capability_catalog_version": 1,
            "supported_actions": ["navy.set_mission", "navy.set_engagement", "navy.set_repair_mode", "navy.refit_ship"],
            "fleets": [{
                "id": "0000000f00000001",
                "name": "Home Fleet",
                "regions": [18],
                "task_forces": [{
                    "id": "0000000a00000001",
                    "mission_type": 0,
                    "all_missions_supported": True,
                    "can_request_hold": False,
                    "can_request_patrol": True,
                    "engagement_rule": 2,
                    "repair_priority": 2,
                    "auto_split_off": False,
                    "ships": [{"id": "0000000c00000001", "type_key": "ship_hull_light_1"}],
                }],
            }],
        }
        st["military"]["air"] = {
            "available": True,
            "capability_catalog_version": 1,
            "supported_actions": ["air.deploy_wing", "air.rebase_wing", "air.disband_wing"],
            "airbases": [{"id": "000000ab00000001", "state_id": 126, "base_type": 0, "max_capacity": 400, "used_capacity": 450, "overcrowded": True}],
            "wings": [{"id": "000000bb00000022", "base_state": 126, "aircraft_count": 100}],
        }

        episode.project_snapshot_capabilities(st)
        allowed = st["snapshot"]["capabilities"]["actions"]["allowed"]
        for op in (
            "military.activate_ability", "military.cancel_training", "military.template_duplicate", "military.leader_learn_trait",
            "production.swap_variant", "production.set_conversion", "production.create_naval", "production.assign_dockyards",
            "mio.set_policy", "navy.set_engagement", "navy.set_repair_mode", "navy.refit_ship",
            "air.deploy_wing", "air.rebase_wing", "air.disband_wing",
            "construction.queue_province", "construction.build_railway",
            "diplomacy.faction_action", "diplomacy.send_volunteers", "diplomacy.recall_volunteers", "diplomacy.send_lend_lease",
            "market.sell", "politics.release_nation", "intelligence.become_spymaster", "peace.pass",
        ):
            self.assertIn(op, allowed)

        # Spec encoders
        s_ll = hoi4_act.encode_send_ll_spec({"mode": "once", "equipment": "convoy_1", "amount": 50})
        self.assertIn("mode=once\nequipment=convoy_1\namount=50\n", s_ll)
        self.assertEqual(hoi4_act.encode_send_ll_spec({"mode": "cancel"}), "mode=cancel\n")
        with self.assertRaises(ValueError):
            hoi4_act.encode_send_ll_spec({"mode": "once", "amount": 0})
        self.assertEqual(hoi4_act.encode_volunteers_spec(["000000aa00000011"]), "unit=000000aa00000011\n")
        s_iop = hoi4_act.encode_intel_operation_spec({"op": "operation_rescue_operative", "target": 10, "province": 6103})
        self.assertIn("province=6103\n", s_iop)

        # Semantic aliases + validate_decision + batch_helpers envelope checks
        ctx = {"world": 1, "action_revision": 12, "reason": "test"}

        r_ab, _ = semantic_resolver.resolve_decision_aliases(st, {"operation": "military.activate_ability", "parameter": "Graziani", "secondary": "force_attack"})
        self.assertEqual((r_ab["parameter"], r_ab["secondary"]), (1, 8))
        episode.validate_decision(st, {**ctx, "operation": "military.activate_ability", "parameter": 1, "secondary": 8})

        r_lt, _ = semantic_resolver.resolve_decision_aliases(st, {"operation": "military.leader_learn_trait", "parameter": "Graziani", "secondary": "infantry_expert"})
        self.assertEqual((r_lt["parameter"], r_lt["secondary"]), (1, 3))
        episode.validate_decision(st, {**ctx, "operation": "military.leader_learn_trait", "parameter": 1, "secondary": 3})

        r_td, _ = semantic_resolver.resolve_decision_aliases(st, {"operation": "military.template_duplicate", "parameter": "Infantry Division"})
        self.assertEqual(r_td["parameter"], 0)
        episode.validate_decision(st, {**ctx, "operation": "military.template_duplicate", "parameter": 0, "secondary": 0})
        episode.validate_decision(st, {**ctx, "operation": "military.cancel_training", "parameter": 0, "secondary": 0})

        r_sw, _ = semantic_resolver.resolve_decision_aliases(st, {"operation": "production.swap_variant", "parameter": 0, "secondary": "infantry_equipment_0"})
        self.assertEqual(r_sw["secondary"], 0)
        episode.validate_decision(st, {**ctx, "operation": "production.swap_variant", "parameter": 0, "secondary": 0})
        episode.validate_decision(st, {**ctx, "operation": "production.set_conversion", "parameter": 0, "secondary": 1})
        episode.validate_decision(st, {**ctx, "operation": "production.create_naval", "parameter": 12, "secondary": 0})
        episode.validate_decision(st, {**ctx, "operation": "production.assign_dockyards", "parameter": 0, "secondary": 5})

        r_mp, _ = semantic_resolver.resolve_decision_aliases(st, {"operation": "mio.set_policy", "parameter": "ITA_fiat_organization", "secondary": "mio_policy_welded_armor"})
        self.assertEqual((r_mp["parameter"], r_mp["secondary"]), (0, 2))
        episode.validate_decision(st, {**ctx, "operation": "mio.set_policy", "parameter": 0, "secondary": 2})

        r_nm, _ = semantic_resolver.resolve_decision_aliases(st, {"operation": "navy.set_mission", "unit": "0000000a00000001", "secondary": "naval_invasion_support"})
        self.assertEqual(r_nm["secondary"], 9)
        episode.validate_decision(st, {**ctx, "operation": "navy.set_mission", "parameter": 0, "secondary": 9, "unit": "0000000a00000001"})
        r_ne, _ = semantic_resolver.resolve_decision_aliases(st, {"operation": "navy.set_engagement", "unit": "0000000a00000001", "secondary": "high"})
        self.assertEqual(r_ne["secondary"], 3)
        episode.validate_decision(st, {**ctx, "operation": "navy.set_engagement", "parameter": 0, "secondary": 3, "unit": "0000000a00000001"})
        r_nr, _ = semantic_resolver.resolve_decision_aliases(st, {"operation": "navy.set_repair_mode", "unit": "0000000a00000001", "secondary": "high:split"})
        self.assertEqual(r_nr["secondary"], (1 << 8) | 3)
        episode.validate_decision(st, {**ctx, "operation": "navy.set_repair_mode", "parameter": 0, "secondary": (1 << 8) | 3, "unit": "0000000a00000001"})
        episode.validate_decision(st, {**ctx, "operation": "navy.refit_ship", "parameter": 0, "secondary": 12, "unit": "0000000a00000001"})

        episode.validate_decision(st, {**ctx, "operation": "air.deploy_wing", "parameter": 126, "secondary": (100 << 16) | 0})
        episode.validate_decision(st, {**ctx, "operation": "air.rebase_wing", "parameter": 0, "secondary": 0, "unit": "000000bb00000022"})
        episode.validate_decision(st, {**ctx, "operation": "air.disband_wing", "parameter": 0, "secondary": 0, "unit": "000000bb00000022"})

        r_pb, _ = semantic_resolver.resolve_decision_aliases(st, {"operation": "construction.queue_province", "parameter": 6103, "secondary": "naval_base"})
        self.assertEqual(r_pb["secondary"], 12790)
        episode.validate_decision(st, {**ctx, "operation": "construction.queue_province", "parameter": 6103, "secondary": 12790})
        d_rail = {**ctx, "operation": "construction.build_railway", "parameter": 3, "secondary": 0, "provinces": [6103, 507]}
        batch_helpers.validate_decision_envelope(d_rail)
        episode.validate_decision(st, d_rail)

        r_fa, _ = semantic_resolver.resolve_decision_aliases(st, {"operation": "diplomacy.faction_action", "parameter": "SOV", "secondary": "nap"})
        self.assertEqual((r_fa["parameter"], r_fa["secondary"]), (10, 9))
        episode.validate_decision(st, {**ctx, "operation": "diplomacy.faction_action", "parameter": 10, "secondary": 9})
        d_vol = {**ctx, "operation": "diplomacy.send_volunteers", "parameter": 10, "secondary": 1, "selected_units": ["000000aa00000011"]}
        batch_helpers.validate_decision_envelope(d_vol)
        episode.validate_decision(st, d_vol)
        episode.validate_decision(st, {**ctx, "operation": "diplomacy.recall_volunteers", "parameter": 10, "secondary": 0})
        d_ll = {**ctx, "operation": "diplomacy.send_lend_lease", "parameter": 10, "secondary": 0, "send_ll_spec": {"mode": "once", "equipment": "convoy_1", "amount": 25}}
        batch_helpers.validate_decision_envelope(d_ll)
        episode.validate_decision(st, d_ll)

        r_ms, _ = semantic_resolver.resolve_decision_aliases(st, {"operation": "market.sell", "parameter": "infantry_equipment_0", "price": "high", "amount": 250})
        self.assertEqual((r_ms["parameter"], r_ms["secondary"]), (0, (2 << 24) | 250))
        episode.validate_decision(st, {**ctx, "operation": "market.sell", "parameter": 0, "secondary": (2 << 24) | 250})

        r_rel, _ = semantic_resolver.resolve_decision_aliases(st, {"operation": "politics.release_nation", "parameter": "SCO", "secondary": "puppet"})
        self.assertEqual((r_rel["parameter"], r_rel["secondary"]), (88, 1))
        episode.validate_decision(st, {**ctx, "operation": "politics.release_nation", "parameter": 88, "secondary": 1})
        episode.validate_decision(st, {**ctx, "operation": "intelligence.become_spymaster", "parameter": 0, "secondary": 0})
        episode.validate_decision(st, {**ctx, "operation": "peace.pass", "parameter": 0, "secondary": 0})

        # Digest surfaces new Plan-1 telemetry
        dig = state_digest.build_digest(st, slim=False)
        self.assertIn("naval_base", dig["domains"]["construction"]["province_building_types"])
        self.assertEqual(dig["domains"]["production"]["dockyards_free"], 4)
        self.assertEqual(dig["domains"]["politics"]["releasable_countries"], ["SCO"])
        self.assertEqual(len(dig["domains"]["military"]["air"]["overcrowded_airbases"]), 1)
        self.assertEqual(dig["domains"]["military"]["commanders"]["targets"][0]["abilities"], ["force_attack"])


if __name__ == "__main__":
    unittest.main()

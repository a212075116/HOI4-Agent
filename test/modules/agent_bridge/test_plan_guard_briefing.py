"""Offline tests for plan-level gates, army command caps, and the half-month global briefing."""
import copy
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "tools"), str(Path(__file__).resolve().parent)]

import bot_strategy  # noqa: E402
import briefing  # noqa: E402
import episode  # noqa: E402
import map_and_tree_intel as mt  # noqa: E402
import plan_guard  # noqa: E402
import state_digest as sd  # noqa: E402
import strategic_planner  # noqa: E402
from test_state_digest import make_state  # noqa: E402


def _planned_state(**kw):
    state = make_state(**kw)
    plan = strategic_planner.ensure_strategic_plan(state)
    plan["gates_enabled"] = True
    plan["opening_completed"] = True
    return state


def _decision(state, op, parameter=0, secondary=0):
    snap = state["snapshot"]
    return {
        "operation": op, "parameter": parameter, "secondary": secondary,
        "world": snap["world"]["incarnation"], "action_revision": snap["action_revision"],
    }


def _reason(state, decision):
    try:
        episode.validate_decision(state, decision)
    except ValueError as exc:
        return str(exc)
    return None


class PlanGuardTests(unittest.TestCase):
    def test_war_actions_require_war_plan_entry(self):
        state = _planned_state()
        state["politics"]["diplomacy"]["targets"] = [{"country_id": 10, "tag": "POL"}]
        justify = _decision(state, "diplomacy.justify_state", 10, 85)
        declare = _decision(state, "diplomacy.declare_war", 10, 1)
        self.assertEqual(_reason(state, justify), "PLAN_DEVIATION_WAR_REQUIRES_PLAN_UPDATE")
        self.assertEqual(_reason(state, declare), "PLAN_DEVIATION_WAR_REQUIRES_PLAN_UPDATE")

        # A focus-granted wargoal entry allows declare_war but NOT manual justification.
        strategic_planner.update_strategic_plan(state, war_plan=[{
            "target_tag": "pol", "casus_belli": "focus", "focus_key": "GER_danzig_or_war",
            "expected_enemies": ["ENG", "FRA"], "rationale": "Danzig via focus",
        }])
        self.assertEqual(state["strategic_plan"]["current_plan"]["war_plan"][0]["target_tag"], "POL")
        self.assertEqual(_reason(state, justify), "PLAN_DEVIATION_WAR_REQUIRES_PLAN_UPDATE")
        self.assertNotEqual(_reason(state, declare), "PLAN_DEVIATION_WAR_REQUIRES_PLAN_UPDATE")

        strategic_planner.update_strategic_plan(state, war_plan=[{"target_tag": "POL", "casus_belli": "justify", "expected_enemies": []}])
        self.assertNotEqual(_reason(state, justify), "PLAN_DEVIATION_WAR_REQUIRES_PLAN_UPDATE")

        with self.assertRaises(ValueError):
            plan_guard.normalize_war_plan([{"target_tag": "POL", "casus_belli": "justify"}])
        with self.assertRaises(ValueError):
            plan_guard.normalize_war_plan([{"target_tag": "POL", "casus_belli": "focus", "expected_enemies": []}])

        # Without the MCP gate flag nothing is enforced (legacy API loop).
        legacy = copy.deepcopy(state)
        legacy["strategic_plan"]["gates_enabled"] = False
        legacy["strategic_plan"]["current_plan"]["war_plan"] = []
        self.assertNotEqual(_reason(legacy, justify), "PLAN_DEVIATION_WAR_REQUIRES_PLAN_UPDATE")

    def test_focus_route_change_requires_roadmap_update(self):
        if not mt._resolve_game_root(None):
            self.skipTest("HOI4 static files unavailable")
        state = _planned_state()
        state["focus"]["candidates"] = [
            {"focus": 501, "name": "GER_prioritize_economic_growth", "selectable_now": True},
            {"focus": 502, "name": "GER_the_four_year_plan", "selectable_now": True},
        ]
        strategic_planner.update_strategic_plan(state, focus_roadmap=["GER_the_four_year_plan"])
        self.assertEqual(state["strategic_plan"]["current_plan"]["focus_roadmap_keys"], ["GER_the_four_year_plan"])
        conflict = plan_guard.focus_route_conflict(state, 501)
        self.assertEqual(conflict["abandons_roadmap_focus"], "GER_the_four_year_plan")
        self.assertEqual(_reason(state, _decision(state, "focus.select", 501)), "PLAN_DEVIATION_FOCUS_ROUTE_CHANGE")
        self.assertNotEqual(_reason(state, _decision(state, "focus.select", 502)), "PLAN_DEVIATION_FOCUS_ROUTE_CHANGE")
        line = plan_guard.plan_status_line(state)
        self.assertEqual(line["next_focus"], "GER_the_four_year_plan")

    def test_frontline_delete_accepts_area_defense_and_fallback_orders(self):
        state = _planned_state()
        state["snapshot"]["session"] = {"id": "s1"}
        state["snapshot"]["capabilities"]["actions"]["allowed"].append("military.frontline_delete")
        state["military"]["armies"] = {
            "available": True,
            "catalog_complete": True,
            "capability_catalog_version": 1,
            "supported_actions": ["military.frontline_delete"],
            "targets": [{
                "index": 1,
                "id": "a01",
                "members": ["u1"],
                "frontline_roots": {"orders": [{"id": 10}]},
                "battle_plan_tree": {
                    "available": True,
                    "orders": [
                        {"id": 10, "native_type": 2, "auxiliary": False, "fallback": False, "provinces": [100]},
                        {"id": 20, "native_type": 5, "auxiliary": False, "fallback": False, "target_states": [42]},
                        {"id": 30, "native_type": 2, "auxiliary": False, "fallback": True, "provinces": [200]},
                        {"id": 40, "native_type": 5, "auxiliary": True, "fallback": False, "target_states": [43]},
                        {"id": 50, "native_type": 2, "auxiliary": False, "fallback": False, "provinces": [300]},
                    ],
                },
            }],
        }
        self.assertIsNone(_reason(state, _decision(state, "military.frontline_delete", 1, 10)))
        self.assertIsNone(_reason(state, _decision(state, "military.frontline_delete", 1, 20)))
        self.assertIsNone(_reason(state, _decision(state, "military.frontline_delete", 1, 30)))
        self.assertEqual(_reason(state, _decision(state, "military.frontline_delete", 1, 40)), "FRONTLINE_ORDER_NOT_CURRENT_OWN_ROOT")
        self.assertEqual(_reason(state, _decision(state, "military.frontline_delete", 1, 50)), "FRONTLINE_ORDER_NOT_CURRENT_OWN_ROOT")

    def test_load_focus_context_passes_live_keys_and_resolves_chi(self):
        from unittest import mock

        captured = {}
        fake_tree = {
            "nodes": {
                "CHI_unified_industrial_planning": {"key": "CHI_unified_industrial_planning", "title": "Unified Industrial Planning", "prerequisites": [], "mutually_exclusive": [], "days": 70},
                "CHI_army_reform": {"key": "CHI_army_reform", "title": "Army Reform", "prerequisites": [], "mutually_exclusive": [], "days": 70},
            }
        }
        fake_view = {
            "node_cols": ["key", "status", "focus_id"],
            "nodes": [
                ["CHI_unified_industrial_planning", "completed", None],
                ["CHI_army_reform", "selectable_now", 309],
            ],
        }
        st = _planned_state()
        st["research"]["country"] = {"id": 1, "tag": "CHI"}
        st["focus"] = {
            "current": {"name": "CHI_expand_the_academica_sinica"},
            "candidates": [{"focus": 309, "name": "CHI_army_reform"}],
            "completed_focuses": ["CHI_unified_industrial_planning"],
        }
        with mock.patch.object(mt, "_resolve_game_root", return_value="C:/fake_hoi4"), \
             mock.patch.object(mt, "load_country_focus_tree", side_effect=lambda tag, root, live_keys=(): (captured.update({"tag": tag, "live_keys": tuple(live_keys)}), fake_tree)[1]), \
             mock.patch.object(mt, "inspect_focus_tree", return_value=fake_view):
            ctx = plan_guard.load_focus_context(st)
        self.assertEqual(captured["tag"], "CHI")
        self.assertEqual(
            set(captured["live_keys"]),
            {"CHI_expand_the_academica_sinica", "CHI_army_reform", "CHI_unified_industrial_planning"},
        )
        keys, unres = plan_guard.resolve_roadmap(["CHI_unified_industrial_planning", "CHI_army_reform"], ctx["nodes"])
        self.assertEqual(unres, [])
        self.assertEqual(keys, ["CHI_unified_industrial_planning", "CHI_army_reform"])

        if mt._resolve_game_root(None):
            real_chi = _planned_state()
            real_chi["research"]["country"] = {"id": 1, "tag": "CHI"}
            real_chi["focus"] = {
                "current": None,
                "candidates": [{"focus": 1, "name": "CHI_unified_industrial_planning", "selectable_now": True}],
                "completed_focuses": [],
            }
            real_ctx = plan_guard.load_focus_context(real_chi)
            if real_ctx:
                rkeys, runres = plan_guard.resolve_roadmap(["CHI_unified_industrial_planning", "CHI_army_reform"], real_ctx["nodes"])
                self.assertEqual(runres, [])
                self.assertEqual(rkeys, ["CHI_unified_industrial_planning", "CHI_army_reform"])

    def test_advisory_mode_plan_deviation_and_briefing_non_blocking(self):
        state = _planned_state()
        state["guard_mode"] = "advisory"
        state["snapshot"]["session"] = {"id": "s1"}
        state["snapshot"]["capabilities"]["actions"]["allowed"] = [
            "time.wait", "focus.select", "diplomacy.declaration_options", "diplomacy.declare_war",
            "diplomacy.justification_options", "diplomacy.justify_state",
        ]
        state["research"]["time_wait"] = {"capability_catalog_version": 1, "max_hours": 720, "supported_actions": ["time.wait"]}
        state["politics"]["diplomacy"] = {
            "available": True,
            "catalog_complete": True,
            "capability_catalog_version": 1,
            "declaration": {"available": True},
            "supported_actions": ["diplomacy.declaration_options", "diplomacy.declare_war", "diplomacy.justification_options", "diplomacy.justify_state"],
            "targets": [{"country_id": 10, "tag": "POL"}],
        }
        state["declaration_options"] = {
            "available": True, "complete": True, "target_country_id": 10, "at_war": False,
            "context": {"session": {"id": "s1"}, "world": {"incarnation": 2}, "action_revision": 10},
            "options": [{"index": 1, "can_declare": True}],
        }
        state["war_justification_options"] = {
            "available": True, "complete": True, "target_country_id": 10, "goal_type": "take_state",
            "context": {"session": {"id": "s1"}, "world": {"incarnation": 2}, "action_revision": 10},
            "options": [{"state_id": 85, "can_start": True}],
        }

        justify = _decision(state, "diplomacy.justify_state", 10, 85)
        declare = _decision(state, "diplomacy.declare_war", 10, 1)

        # In advisory mode, validate_decision allows war actions freely while evaluate_plan_deviation reports advisory dict.
        self.assertIsNone(_reason(state, justify))
        self.assertIsNone(_reason(state, declare))
        adv_j = plan_guard.evaluate_plan_deviation(state, justify)
        adv_d = plan_guard.evaluate_plan_deviation(state, declare)
        self.assertEqual(adv_j["code"], "PLAN_DEVIATION_WAR_REQUIRES_PLAN_UPDATE")
        self.assertTrue(adv_j["advisory"])
        self.assertFalse(adv_j["blocking"])
        self.assertEqual(adv_d["code"], "PLAN_DEVIATION_WAR_REQUIRES_PLAN_UPDATE")
        self.assertFalse(adv_d["blocking"])

        # Same evaluate_plan_deviation works in guided mode too, where check_plan_deviation raises.
        guided = copy.deepcopy(state)
        guided["guard_mode"] = "guided"
        self.assertEqual(plan_guard.evaluate_plan_deviation(guided, declare)["code"], "PLAN_DEVIATION_WAR_REQUIRES_PLAN_UPDATE")
        self.assertEqual(_reason(guided, declare), "PLAN_DEVIATION_WAR_REQUIRES_PLAN_UPDATE")

        # Briefing unread does NOT block time.wait in advisory mode, and surfaces in collect_advisory_pre_wait_notes.
        state["strategic_plan"]["briefing"] = {"unread": True, "last_period": "1936-01-01"}
        wait = _decision(state, "time.wait", 24)
        self.assertIsNone(_reason(state, wait))
        self.assertEqual(episode.collect_blocking_pre_wait_gates(state), [])
        notes = episode.collect_advisory_pre_wait_notes(state)
        brief_notes = [n for n in notes if n["code"] == "BRIEFING_UNREAD"]
        self.assertEqual(len(brief_notes), 1)
        self.assertTrue(brief_notes[0]["advisory"])
        self.assertFalse(brief_notes[0]["blocking"])

        if mt._resolve_game_root(None):
            state["focus"]["candidates"] = [
                {"focus": 501, "name": "GER_prioritize_economic_growth", "selectable_now": True},
                {"focus": 502, "name": "GER_the_four_year_plan", "selectable_now": True},
            ]
            strategic_planner.update_strategic_plan(state, focus_roadmap=["GER_the_four_year_plan"])
            sel = _decision(state, "focus.select", 501)
            self.assertIsNone(_reason(state, sel))
            adv_f = plan_guard.evaluate_plan_deviation(state, sel)
            self.assertEqual(adv_f["code"], "PLAN_DEVIATION_FOCUS_ROUTE_CHANGE")
            self.assertFalse(adv_f["blocking"])

    def test_war_declaration_and_offensive_guards_advisory_vs_guided(self):
        state = _planned_state()
        state["guard_mode"] = "advisory"
        state["snapshot"]["session"] = {"id": "s1"}
        state["snapshot"]["capabilities"]["actions"]["allowed"] = [
            "diplomacy.declare_war", "military.offensive_create", "military.plan_enable",
        ]
        state["politics"]["diplomacy"] = {
            "available": True,
            "declaration": {"available": True},
            "supported_actions": ["diplomacy.declare_war"],
            "targets": [{"country_id": 10, "tag": "POL", "at_war": False}, {"country_id": 12, "tag": "LIT", "at_war": False}],
        }
        strategic_planner.update_strategic_plan(
            state,
            war_plan=[{"target_tag": "POL", "casus_belli": "focus", "focus_key": "GER_danzig_or_war", "expected_enemies": ["ENG"]}],
        )
        state["declaration_options"] = {
            "available": True, "complete": True, "target_country_id": 10, "at_war": False,
            "context": {"session": {"id": "s1"}, "world": {"incarnation": 2}, "action_revision": 10},
            "options": [{"index": 1, "can_declare": True}],
            "frontier": {"available": True, "complete": True, "borders": [{"own_province": 100, "enemy_province": 200}]},
        }
        state["military"]["armies"] = {
            "available": True,
            "catalog_complete": True,
            "capability_catalog_version": 1,
            "supported_actions": ["military.offensive_create", "military.plan_enable"],
            "targets": [{
                "index": 1, "id": "a01", "members": ["u1"],
                "training": {"enabled": False, "all_members_owned_flat": True},
                "frontline_roots": {"orders": [{"id": 7, "execution_enabled": False}]},
                "battle_plan_tree": {
                    "available": True,
                    "orders": [
                        {"id": 7, "native_type": 2, "auxiliary": False, "execution_enabled": False, "provinces": [300], "children": [8]},
                        {"id": 8, "native_type": 1, "auxiliary": False, "execution_enabled": False, "provinces": [301], "children": []},
                    ],
                },
            }],
        }
        declare = _decision(state, "diplomacy.declare_war", 10, 1)

        # Advisory mode allows declare_war without border frontline and emits non-blocking readiness warning.
        self.assertIsNone(_reason(state, declare))
        adv_decl = episode.evaluate_war_declaration_readiness(state, declare)
        self.assertEqual(adv_decl["code"], "WAR_DECLARATION_WITHOUT_FRONTLINE")
        self.assertTrue(adv_decl["advisory"])
        self.assertFalse(adv_decl["blocking"])

        # Guided mode blocks declare_war when there is no frontline AND no fallback/area-defense,
        # but allows it once a fallback line (or area defense) is prepared.
        guided = copy.deepcopy(state)
        guided["guard_mode"] = "guided"
        self.assertEqual(_reason(guided, declare), "WAR_DECLARATION_WITHOUT_FRONTLINE")
        guided_fb = copy.deepcopy(guided)
        guided_fb["military"]["armies"]["targets"][0]["battle_plan_tree"]["orders"].append(
            {"id": 9, "native_type": 2, "auxiliary": False, "fallback": True, "provinces": [500]}
        )
        self.assertIsNone(_reason(guided_fb, declare))
        self.assertIsNone(episode.evaluate_war_declaration_readiness(guided_fb, declare))
        guided_ad = copy.deepcopy(guided)
        guided_ad["military"]["armies"]["targets"][0]["battle_plan_tree"]["orders"].append(
            {"id": 10, "native_type": 5, "auxiliary": False, "fallback": False, "target_states": [42]}
        )
        self.assertIsNone(_reason(guided_ad, declare))

        # Pre-war offensive planning arrow allowed even while at war; plan_enable on neutral target blocked only in guided mode.
        state["military"]["war_context"] = {"at_war": True}
        state["politics"]["diplomacy"]["targets"][0]["at_war"] = True
        state["offensive_options"] = {
            "army_id": "a01", "army_index": 1,
            "context": {"session": {"id": "s1"}, "world": {"incarnation": 2}, "action_revision": 10},
            "options": [{"index": 1, "province": 301, "controller": 12, "at_war_with_controller": False}],
        }
        off_create = _decision(state, "military.offensive_create", 1, 1)
        plan_en = _decision(state, "military.plan_enable", 1, 7)
        self.assertIsNone(_reason(state, off_create))
        self.assertEqual(episode.evaluate_offensive_target_advisory(state, off_create)["code"], "PREWAR_OFFENSIVE_PLANNING_ARROW")
        self.assertIsNone(_reason(state, plan_en))
        self.assertEqual(episode.evaluate_offensive_target_advisory(state, plan_en)["code"], "OFFENSIVE_TARGET_NOT_AT_WAR")

        guided_war = copy.deepcopy(state)
        guided_war["guard_mode"] = "guided"
        self.assertIsNone(_reason(guided_war, off_create))
        self.assertEqual(_reason(guided_war, plan_en), "OFFENSIVE_TARGET_NOT_AT_WAR")


class ArmyCapAndAdviceTests(unittest.TestCase):
    def test_field_marshal_over_cap_and_free_slots(self):
        state = make_state()
        armies = []
        for i in range(1, 7):
            armies.append({
                "index": i, "id": f"a{i:02d}", "members": [f"u{i}_{j}" for j in range(24 if i == 1 else 6)],
                "leader_ref": f"gen{i}", "parent_army_group_index": 1, "eligible": True,
                "training": {"enabled": False, "all_members_owned_flat": True},
            })
        cmdrs = [
            {"index": i, "leader": {"id": f"gen{i}", "name": f"G{i}", "rank": "general", "rank_code": 1, "max_divisions": 24, "max_armies": -1}}
            for i in range(1, 7)
        ] + [{"index": 7, "leader": {"id": "fm1", "name": "Kluge", "rank": "field_marshal", "rank_code": 0, "max_divisions": 24, "max_armies": 5}}]
        state["military"].update({
            "unassigned_unit_count": 0,
            "armies": {"available": True, "supported_actions": [], "targets": armies},
            "army_groups": {"available": True, "targets": [{"index": 1, "id": "g01", "name": "HG1", "leader_ref": "fm1", "army_count": 6, "army_indices": [1, 2, 3, 4, 5, 6]}]},
            "commanders": {"available": True, "targets": cmdrs},
        })
        dig = sd.build_digest(state)
        mil = dig["domains"]["military"]
        self.assertTrue(mil["army_groups"]["targets"][0]["over_cap"])
        self.assertEqual(mil["army_groups"]["targets"][0]["max_armies"], 5)
        self.assertEqual(mil["armies"]["targets"][1]["free_slots"], 18)
        self.assertIn("army_groups_over_cap", dig["alerts"])
        self.assertIn("army_imbalance", dig["alerts"])

    def test_bot_strategy_no_longer_pushes_justification(self):
        state = make_state()
        state["military"]["war_context"] = {"at_war": False}
        state["politics"]["political_power_raw"] = "20000000"
        dip = bot_strategy._diplomacy_advice(state, "peace_buildup", "GER")
        self.assertNotIn("next_step", dip)
        self.assertNotIn("ready_to_justify", dip)
        self.assertEqual(dip["planned_wars"], [])


class BriefingTests(unittest.TestCase):
    def test_half_month_generation_read_gate_and_markdown(self):
        state = _planned_state()
        state["enforce_setup_alerts"] = False
        with tempfile.TemporaryDirectory() as tmp:
            info = briefing.maybe_generate(state, tmp)
            self.assertEqual(info["period"], "1936-01-01")
            md = Path(info["md"]).read_text(encoding="utf-8")
            for i, key in enumerate(briefing.SECTION_ORDER, 1):
                self.assertIn(f"## {i}. {briefing.SECTION_TITLES[key]}", md)
            self.assertTrue(Path(info["json"]).is_file())
            self.assertIsNone(briefing.maybe_generate(state, tmp))
            self.assertEqual(sd.build_digest(state)["alerts"]["briefing_unread"], "1936-01-01")

            wait = _decision(state, "time.wait", 24)
            self.assertEqual(_reason(state, wait), "BRIEFING_UNREAD_BLOCKS_TIME_WAIT")
            summary = briefing.read_section(state, "summary")
            self.assertEqual(sorted(summary["sections"]), sorted(briefing.SUMMARY_SECTIONS))
            self.assertNotEqual(_reason(state, wait), "BRIEFING_UNREAD_BLOCKS_TIME_WAIT")

            state["snapshot"]["state"]["date"]["day"] = 16
            state["politics"]["political_power_raw"] = "30000000"
            nxt = briefing.maybe_generate(state, tmp)
            self.assertEqual(nxt["period"], "1936-01-15")
            changes = briefing.read_section(state, "changes")["sections"]["changes"]
            self.assertTrue(any(c["metric"] == "pp" for c in changes["metric_changes"]))
            full = briefing.read_section(state, "all")
            self.assertEqual(state["strategic_plan"]["briefing"]["full_read_period"], "1936-01-15")
            self.assertEqual(set(full["sections"]), set(briefing.SECTION_ORDER))
            with self.assertRaises(ValueError):
                briefing.read_section(state, "nonsense")

    def test_expected_enemies_not_flagged_in_wars_not_in_plan(self):
        state = _planned_state()
        state["politics"]["diplomacy"] = {
            "available": True,
            "war_opponents": [
                {"country_id": 10, "tag": "JAP"},
                {"country_id": 11, "tag": "MEN"},
                {"country_id": 12, "tag": "MAN"},
            ],
            "targets": [
                {"country_id": 10, "tag": "JAP", "at_war": True},
                {"country_id": 11, "tag": "MEN", "at_war": True},
                {"country_id": 12, "tag": "MAN", "at_war": True},
            ],
        }
        strategic_planner.update_strategic_plan(
            state,
            war_plan=[{"target_tag": "JAP", "casus_belli": "defensive", "expected_enemies": ["MEN", "MAN"]}],
        )
        br = briefing.build_briefing(state)
        self.assertNotIn("wars_not_in_plan", br["sections"]["plan_check"])

        # Truly unplanned enemy still flagged
        state["politics"]["diplomacy"]["war_opponents"].append({"country_id": 13, "tag": "SOV"})
        br2 = briefing.build_briefing(state)
        self.assertEqual(br2["sections"]["plan_check"]["wars_not_in_plan"], ["SOV"])

    def test_integer_pp_triggers_normalized_cleanly(self):
        state = _planned_state()
        upd = strategic_planner.update_strategic_plan(
            state,
            pp_triggers=[250, 150, {"threshold": 200, "label": "Industrial Concern", "once": True}],
        )
        trigs = upd["current_plan"]["pp_triggers"]
        self.assertEqual(len(trigs), 3)
        self.assertEqual([t["threshold"] for t in trigs], [150, 200, 250])
        self.assertEqual(trigs[0]["label"], "PP 150")
        self.assertTrue(trigs[0]["once"])
        self.assertEqual(trigs[1]["label"], "Industrial Concern")
        self.assertEqual(trigs[2]["label"], "PP 250")
        self.assertEqual(trigs[2]["pp"], 250.0)


if __name__ == "__main__":
    unittest.main()

"""Offline unit tests for Q1-Q8 + P0/P1/P2 native-backed and MCP features."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "tools"), str(Path(__file__).resolve().parent)]

import briefing  # noqa: E402
import campaign_guards  # noqa: E402
import decision_feedback  # noqa: E402
import episode  # noqa: E402
import map_and_tree_intel as mt  # noqa: E402
import mcp_server  # noqa: E402
import state_digest as sd  # noqa: E402
import strategic_planner  # noqa: E402
import world_intel  # noqa: E402
from test_mcp_server import _FakeSession  # noqa: E402
from test_state_digest import make_state  # noqa: E402


def _planned_live_state():
    state = make_state()
    state["enforce_setup_alerts"] = False
    state["focus"]["candidates"] = [
        {"focus": 101, "name": "CHI_subjugate_the_warlords", "selectable_now": True, "cost": 70},
    ]
    plan = strategic_planner.ensure_strategic_plan(state)
    plan["gates_enabled"] = True
    plan["opening_completed"] = True
    strategic_planner.update_strategic_plan(
        state,
        overall_strategy="Defend China and push JAP out",
        focus_roadmap=["GER_the_four_year_plan"],
        research_priorities=["basic_machine_tools"],
        pp_spending_plan="Partial Mob -> Inf Expert",
        doctrine_and_template_plan="Grand Battleplan + 9/0 inf",
        industrial_plan="Build mil in interior",
        military_and_frontline_plan="2 armies on Hebei-Shanxi front vs JAP",
        diplomacy_and_war_plan="Call Chinese warlords if JAP attacks",
        war_plan=[{"target_tag": "JAP", "casus_belli": "focus", "focus_key": "JAP_marco_polo", "expected_enemies": ["MEN", "MAN"], "rationale": "Hold northern front"}],
    )
    br = state["strategic_plan"].setdefault("briefing", {})
    br["unread_period"] = None
    br["last_read_period"] = "1936-01-01"
    return state


def _wait_decision(state, hours=24):
    snap = state["snapshot"]
    return {
        "operation": "time.wait",
        "parameter": hours,
        "secondary": 0,
        "world": snap["world"]["incarnation"],
        "action_revision": snap["action_revision"],
    }


class LiveFeaturesAndGuardsTests(unittest.TestCase):
    def test_q1_call_ally_gate_and_diplomacy_factions(self):
        state = _planned_live_state()
        state["enforce_setup_alerts"] = True
        state["snapshot"]["capabilities"]["actions"] = {
            "available": True,
            "allowed": ["time.wait", "diplomacy.call_ally"],
        }
        state["research"]["time_wait"] = {
            "capability_catalog_version": 1,
            "max_hours": 720,
            "supported_actions": ["time.wait"],
        }
        state["military"]["war_context"] = {"at_war": True}
        state["military"]["armies"] = {
            "available": True,
            "targets": [{
                "index": 1, "id": "a01", "members": ["u1"], "leader_ref": "gen1",
                "parent_army_group_index": 1,
                "frontline_roots": {"orders": [{"id": 7, "provinces": [100]}]},
            }],
        }
        state["military"]["army_groups"] = {
            "available": True,
            "targets": [{"index": 1, "id": "g01", "leader_ref": "fm1", "army_indices": [1]}],
        }
        state["politics"]["diplomacy"] = {
            "available": True,
            "supported_actions": ["diplomacy.call_ally"],
            "targets": [
                {"country_id": 10, "tag": "JAP", "at_war": True},
                {"country_id": 20, "tag": "GXC", "is_ally": True, "faction_member": True},
            ],
            "faction": {"id": 5, "name": "Chinese United Front", "leader_country_id": 1, "members": [1, 20]},
            "overlord": None,
            "guarantees_given": [],
            "guaranteed_by": [{"country_id": 30, "tag": "SOV"}],
            "callable_allies": [{
                "ally_country_id": 20,
                "ally_tag": "GXC",
                "ally_name": "Guangxi Clique",
                "enemy_country_id": 10,
                "enemy_tag": "JAP",
                "enemy_name": "Japan",
                "can_call": True,
            }],
        }

        allies = campaign_guards.find_callable_allies(state)
        self.assertEqual(len(allies), 1)
        self.assertEqual(allies[0]["ally_country_id"], 20)
        self.assertEqual(allies[0]["enemy_country_id"], 10)

        # Callable allies NEVER block time.wait (even in guided mode) and instead surface as a non-blocking advisory.
        gates = episode.collect_blocking_pre_wait_gates(state)
        self.assertNotIn("CALLABLE_ALLIES_NOT_CALLED_BLOCKS_TIME_WAIT", [g["code"] for g in gates])
        advisories = episode.collect_advisory_pre_wait_notes(state)
        ally_adv = [a for a in advisories if a["code"] == "CALLABLE_ALLIES_NOT_CALLED"]
        self.assertEqual(len(ally_adv), 1)
        self.assertTrue(ally_adv[0]["advisory"])
        self.assertFalse(ally_adv[0]["blocking"])
        self.assertEqual(ally_adv[0]["detail"][0]["ally_country_id"], 20)
        episode.validate_decision(state, _wait_decision(state))

        fb = decision_feedback.build_rejection_feedback(
            state, _wait_decision(state), "CALLABLE_ALLIES_NOT_CALLED_BLOCKS_TIME_WAIT",
        )
        self.assertEqual(fb["fix"], {"operation": "diplomacy.call_ally", "parameter": 20, "secondary": 10})
        self.assertIn("diplomacy.call_ally", fb["hint"])

        # Verify P0-3 MCP tool error wrapping propagates reason, hint, and fix on an active blocking gate.
        rt_q1 = mcp_server.Hoi4McpRuntime(session_cls=_FakeSession, existing_pids_fn=lambda: [])
        rt_q1.session = _FakeSession("h", 123, "out.json")
        rt_q1.session.state = copy.deepcopy(state)
        rt_q1.session.state["construction"]["available_civilian_factories"] = 2
        rt_q1.session.state["construction"]["locations"] = [{"id": 42, "can_queue_civilian": True, "can_queue_military": False}]
        rt_q1.session.state["snapshot"]["capabilities"]["actions"]["allowed"] = ["time.wait", "construction.queue", "diplomacy.call_ally"]
        orig_q1_step = rt_q1.session.step
        def _validating_step(payload):
            if "decision" in payload:
                episode.validate_decision(rt_q1.session.state, payload["decision"])
            return orig_q1_step(payload)
        rt_q1.session.step = _validating_step
        rpc_err = mcp_server.handle_rpc_request(
            rt_q1,
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "hoi4_act", "arguments": {"operation": "time.wait", "parameter": 24}}},
        )
        self.assertTrue(rpc_err["result"]["isError"])
        err_obj = json.loads(rpc_err["result"]["content"][0]["text"])
        self.assertEqual(err_obj["reason"], "UNRESOLVED_SETUP_ALERTS_BLOCK_TIME_WAIT")
        self.assertIn("hint", err_obj)

        dig = sd.build_digest(state)
        dip = dig["domains"]["politics"]["diplomacy"]
        self.assertEqual(dip["faction"]["name"], "Chinese United Front")
        self.assertEqual(dip["guaranteed_by"][0]["tag"], "SOV")
        self.assertEqual(len(dip["callable_allies"]), 1)

        # Clearing callable allies removes the advisory note as well.
        state["politics"]["diplomacy"]["callable_allies"] = []
        self.assertFalse(any(a["code"] == "CALLABLE_ALLIES_NOT_CALLED" for a in episode.collect_advisory_pre_wait_notes(state)))
        episode.validate_decision(state, _wait_decision(state))

    def test_q2_q4_runtime_localization_and_world_live_intel(self):
        state = _planned_live_state()
        state["snapshot"]["state"]["player_country"] = {"id": 1, "tag": "CHI", "name": "China"}
        state["research"]["country"] = {"id": 1, "tag": "CHI"}
        state["localization"] = {
            "available": True,
            "language": "simp_chinese",
            "entries": {
                "CHI_subjugate_the_warlords": "攘外必先安内",
                "basic_machine_tools": "基础机床",
                "mechanical_computing": "机械计算机",
                "war_economy": "战时经济",
                "infantry_equipment_1": "步兵装备 I",
                "CHI_incompetent_officers": "无能军官",
                "CHI": "中华民国",
                "JAP": "日本",
            },
        }
        state["focus"]["candidates"] = [
            {"focus": 101, "name": "CHI_subjugate_the_warlords", "selectable_now": True, "cost": 70},
        ]
        state["research"]["slots"] = [
            {"slot": 0, "technology_id": 0, "technology": None, "progress_raw": 0},
            {"slot": 1, "active": True, "technology_id": 11, "technology": "basic_machine_tools", "progress_raw": 50000},
        ]
        state["research"]["candidates"] = [
            {"id": 12, "name": "mechanical_computing", "native_start_check_passed": True, "decision_info": {"template_start_year": 1936, "calendar_days_ahead": 0}},
        ]
        state["politics"]["laws"] = [{"id": 301, "name": "war_economy", "key": "war_economy", "group": "economy", "category": "economy", "installed": False, "can_select": True, "selectable": True, "cost_pp": 150}]
        state["production"]["lines"] = [{"line": 0, "line_id": "a0", "equipment": "infantry_equipment_1", "equipment_id": "e1", "requested_factories": 4, "active_factories": 4}]
        state["world_live"] = {
            "available": True,
            "countries": [
                {
                    "country_id": 1,
                    "tag": "CHI",
                    "name": "Nationalist China",
                    "ideology_group": "neutrality",
                    "ideology_name": "Despotism",
                    "ruling_party_name": "Kuomintang",
                    "faction": {"key": "CHI_f", "name": "Chinese United Front"},
                    "ideas": [{"key": "CHI_incompetent_officers", "group": "country", "effects": {"values": [{"key": "army_org_factor", "value_decimal": -0.15}]}}],
                    "researched_technologies": ["basic_machine_tools", "infantry_weapons"],
                },
                {
                    "country_id": 10,
                    "tag": "JAP",
                    "name": "Japan",
                    "ideology_group": "fascism",
                    "ideology_name": "Rexism",
                    "ideas": [],
                    "researched_technologies": ["basic_machine_tools"],
                },
            ],
        }

        dig = sd.build_digest(
            state,
            sections=["focus", "research", "politics", "production", "world"],
            max_research_candidates=20,
        )
        self.assertEqual(dig["domains"]["focus"]["candidates"][0]["title"], "攘外必先安内")
        res_d = dig["domains"]["research"]
        self.assertEqual(res_d["slots"][1]["tech_title"], "基础机床")
        self.assertEqual(res_d["loc"]["mechanical_computing"], "机械计算机")
        self.assertIn("start_hint", res_d)
        self.assertEqual(dig["domains"]["politics"]["changeable_laws"][0]["title"], "战时经济")
        self.assertEqual(dig["domains"]["production"]["lines"][0]["title"], "步兵装备 I")

        world = world_intel.build_opening_world_intel(state)
        self.assertTrue(world["available"])
        self.assertTrue(world["runtime_world_available"])
        chi = world["player"]
        self.assertEqual(chi["name"], "中华民国")
        self.assertEqual(chi["faction"], "Chinese United Front")
        self.assertEqual(chi["researched_tech_count"], 2)
        self.assertEqual(chi["ideas_and_modifiers"][0]["name"], "无能军官")
        self.assertIn("army_org_factor: -0.15", chi["ideas_and_modifiers"][0]["modifiers"])
        self.assertNotIn("divisions", chi)
        self.assertNotIn("stockpile", chi)

        chi_query = world_intel.inspect_world_domain(state, "CHI")
        self.assertEqual(chi_query["country"]["ideology"], "Despotism")
        self.assertEqual(chi_query["country"]["ruling_party"], "Kuomintang")

    def test_p1_5_chi_dlc_focus_tree_disambiguation_and_key_select(self):
        with tempfile.TemporaryDirectory() as tmp:
            nf = Path(tmp) / "common" / "national_focus"
            nf.mkdir(parents=True)
            (nf / "china_nationalist.txt").write_text(
                "focus_tree = {\n"
                "  id = nationalist_china_focus\n"
                "  country = { factor = 0 modifier = { add = 10 tag = CHI } }\n"
                "  focus = { id = CHI_old_focus x = 0 y = 0 cost = 10 }\n"
                "}\n",
                encoding="utf-8",
            )
            (nf / "china_nationalist_sea.txt").write_text(
                "focus_tree = {\n"
                "  id = china_nationalist_sea_focus\n"
                "  country = { factor = 0 modifier = { add = 20 tag = CHI } }\n"
                "  focus = { id = CHI_sea_focus_alpha x = 0 y = 0 cost = 10 }\n"
                "  focus = { id = CHI_sea_focus_beta x = 0 y = 1 cost = 10 prerequisite = { focus = CHI_sea_focus_alpha } }\n"
                "}\n",
                encoding="utf-8",
            )
            tree = mt.load_country_focus_tree(
                "CHI", game_root_str=str(tmp), live_keys=("CHI_sea_focus_alpha",),
            )
            self.assertEqual(tree["tree_id"], "china_nationalist_sea_focus")
            self.assertIn("CHI_sea_focus_alpha", tree["nodes"])
            self.assertIn("CHI_sea_focus_beta", tree["nodes"])

        rt = mcp_server.Hoi4McpRuntime(session_cls=_FakeSession, existing_pids_fn=lambda: [])
        rt.session = _FakeSession("h", 123, "out.json")
        rt.session.state["enforce_setup_alerts"] = False
        rt.session.state["focus"] = {
            "available": True,
            "current": None,
            "candidates": [{"focus": 77, "name": "CHI_sea_focus_alpha", "selectable_now": True}],
        }
        res = rt.act_single({"operation": "focus.select", "parameter": "CHI_sea_focus_alpha"})
        self.assertEqual(res["dispatched"][0]["op"], "focus.select")
        self.assertEqual(res["dispatched"][0]["param"], 77)

    def test_q8_p0_p1_p2_mcp_runtime_and_briefing_features(self):
        # P1-3: mid-half-month briefing regeneration when war status changes.
        state = _planned_live_state()
        state["military"]["war_context"] = {"at_war": False}
        state["politics"]["diplomacy"] = {"available": True, "targets": [{"country_id": 10, "tag": "JAP", "at_war": False}]}
        with tempfile.TemporaryDirectory() as tmp:
            first = briefing.maybe_generate(state, tmp)
            self.assertIsNotNone(first)
            self.assertIsNone(briefing.maybe_generate(state, tmp))
            state["snapshot"]["state"]["date"]["day"] = 6
            state["military"]["war_context"] = {"at_war": True}
            state["politics"]["diplomacy"]["targets"][0]["at_war"] = True
            second = briefing.maybe_generate(state, tmp)
            self.assertIsNotNone(second)
            war_sec = briefing.read_section(state, "war")["sections"]["war"]
            self.assertTrue(war_sec["at_war"])

        # Q8 + P2-4 + P2-6 + P2-8 + P1-1 + P0-1 via Hoi4McpRuntime + _FakeSession.
        rt = mcp_server.Hoi4McpRuntime(session_cls=_FakeSession, existing_pids_fn=lambda: [])
        rt.session = _FakeSession("h", 123, "out.json")
        s = rt.session.state
        s["enforce_setup_alerts"] = False
        s["snapshot"]["capabilities"]["actions"] = {
            "available": True,
            "allowed": [
                "time.wait", "production.create", "military.cancel",
                "military.redeploy", "military.army_assign", "military.plan_assign",
                "map.observe", "world.observe", "localization.resolve", "focus.describe",
            ],
        }
        s["research"] = {"available": True, "slots": [], "candidates": [], "time_wait": {"capability_catalog_version": 1, "max_hours": 720, "supported_actions": ["time.wait"]}}
        s.setdefault("production", {}).update({
            "available": True,
            "military_factories": 10,
            "available_military_factories": 4,
            "equipment_choices": [{"equipment": 0, "equipment_id": "eq_inf", "name": "infantry_equipment_1"}],
            "lines": [{"line": 0, "equipment": "support_equipment_1", "equipment_id": "eq_sup", "requested_factories": 6, "active_factories": 6}],
        })
        s.setdefault("military", {})
        s["military"]["units"] = [
            {"id": "0000000000000001", "name": "1st Div", "province": 100, "destination": 101, "exercise": {}, "combat": {"memberships": 0}, "cancel": {"legal": True}},
            {"id": "0000000000000002", "name": "2nd Div", "province": 100, "destination": 0, "exercise": {"army": {"id": "a01"}}, "combat": {"memberships": 0}},
        ]
        s["military"]["armies"] = {
            "available": True,
            "targets": [{
                "index": 1, "id": "a01", "members": ["0000000000000002"], "leader_ref": "gen1",
                "parent_army_group_index": 1,
                "frontline_roots": {"orders": [{"id": 7, "provinces": [100], "assigned_units": []}]},
                "battle_plan_tree": {"available": True, "orders": [{"id": 7, "native_type": 2, "auxiliary": False, "provinces": [100], "assigned_units": []}]},
            }],
        }
        s["military"]["army_groups"] = {"available": True, "targets": [{"index": 1, "id": "g01", "leader_ref": "fm1", "army_indices": [1]}]}
        s["map"] = {
            "available": True,
            "capture_revision": 10,
            "provinces": [
                {"id": 100, "c": 1, "s": 10, "e": [[101], [102]]},
                {"id": 101, "c": 10, "s": 11, "e": [[100]]},
                {"id": 102, "c": 1, "s": 12, "e": [[100]]},
            ],
        }
        s.setdefault("politics", {})["diplomacy"] = {"available": True, "targets": [{"country_id": 10, "tag": "JAP", "at_war": True}]}
        s["military"]["war_context"] = {"at_war": True}

        orig_step = rt.session.step
        def _step_hook(payload):
            if "decision" in payload:
                d = payload["decision"]
                op = d["operation"]
                if op == "production.create":
                    s["production"]["available_military_factories"] = 3
                    s["production"]["lines"].append({
                        "line": 1, "equipment": "infantry_equipment_1", "equipment_id": "eq_inf",
                        "requested_factories": 1, "active_factories": 1,
                    })
                elif op == "military.cancel":
                    for u in s["military"]["units"]:
                        if u["id"] == d.get("unit"):
                            u["destination"] = 0
                elif op == "military.redeploy":
                    for u in s["military"]["units"]:
                        if u["id"] == d.get("unit"):
                            u["province"] = d["parameter"]
                elif op == "map.observe":
                    # Simulate enemy capturing province 100 during wartime turn.
                    s["map"]["provinces"][0]["c"] = 10
                    s["map"]["capture_revision"] = rt.session.live_revision + 1
                elif op == "time.wait":
                    b_raw = int(s["snapshot"]["state"]["date"]["raw"])
                    s["snapshot"]["state"]["date"]["raw"] = b_raw + int(d["parameter"])
                    out = orig_step(payload)
                    rt.session.record["steps"][-1]["before_raw"] = b_raw
                    rt.session.record["steps"][-1]["after_raw"] = b_raw + int(d["parameter"])
                    return out
            return orig_step(payload)

        rt.session.step = _step_hook

        # P2-6 receipt fields on production.create.
        prod_res = rt.act_single({"operation": "production.create", "parameter": 0})
        self.assertEqual(prod_res["dispatched"][0]["assigned_factories"], 1)
        self.assertEqual(prod_res["dispatched"][0]["mil_free"], 3)
        self.assertEqual(prod_res["dispatched"][0]["line_count"], 2)

        # P2-8 pull_reserve cancels moving division & redeploys to safe rear province 102.
        pull_res = rt.act_single({"operation": "military.pull_reserve", "unit": "0000000000000001"})
        pull_ops = [x["op"] for x in pull_res["dispatched"]]
        self.assertIn("military.cancel", pull_ops)
        self.assertIn("military.redeploy", pull_ops)

        # P1-1 units paging / filtering via inspect_domain.
        p0 = rt.inspect_domain("military", filter_id="units:page:0")["data"]
        self.assertEqual(len(p0["units"]), 2)
        self.assertEqual(p0["total"], 2)
        no_ord = rt.inspect_domain("military", filter_id="units:no_order")["data"]
        self.assertEqual(no_ord["total"], 1)
        self.assertEqual(no_ord["units"][0][0], "0000000000000002")

        # P2-4 time.wait > 720h auto-chunks cleanly.
        s["military"]["units"][1]["has_order"] = True
        s["military"]["armies"]["targets"] = []
        s["military"]["army_groups"]["targets"] = []
        s["military"]["war_context"] = {"at_war": False}
        s["politics"]["diplomacy"]["targets"][0]["at_war"] = False
        wait_res = rt.act_single({"operation": "time.wait", "parameter": 1500})
        wait_params = [x["param"] for x in wait_res["dispatched"] if x["op"] == "time.wait"]
        self.assertEqual(wait_params, [720, 720, 60])

        # Q8 wartime map refresh + TERRITORY_LOST_FRONTLINE_REVIEW_REQUIRED gate + P0-1 host gone.
        with tempfile.TemporaryDirectory() as tmp_host:
            host_p = Path(tmp_host)
            (host_p / "reports").mkdir()
            rt.session.host = host_p
            rt.host = str(host_p)
            rt.pid = 123
            s["snapshot"]["capabilities"]["military"] = {"available": True}
            s["military"]["war_context"] = {"at_war": True}
            s["politics"]["diplomacy"]["targets"][0]["at_war"] = True
            rt._track_territory(s)
            rt.session.live_revision += 1
            s["snapshot"]["action_revision"] = rt.session.live_revision
            new_map = copy.deepcopy(s["map"])
            new_map["provinces"][0]["c"] = 10
            from unittest import mock
            with mock.patch.object(mcp_server.hoi4_act_mod, "act", return_value={"code": "OK", "map": new_map}):
                rt._refresh_map_if_available(rt.session)
            self.assertEqual(s["map"]["provinces"][0]["c"], 10)
            self.assertTrue(((s.get("strategic_plan") or {}).get("territory") or {}).get("pending_review"))
            # Default advisory mode: pending events still block, while territory review is advisory-only.
            with self.assertRaisesRegex(ValueError, "EVENT_CHOICE_REQUIRED_BEFORE_WAIT"):
                episode.validate_decision(s, _wait_decision(s))
            s["events"] = {"available": True, "complete": True, "pending_count": 0, "events": [], "popups": []}
            s["production"]["available_military_factories"] = 0
            s.setdefault("construction", {})["available_civilian_factories"] = 0
            s["military"]["unassigned_unit_count"] = 0
            episode.validate_decision(s, _wait_decision(s))
            adv_codes = [n["code"] for n in episode.collect_advisory_pre_wait_notes(s)]
            self.assertIn("TERRITORY_LOST_FRONTLINE_REVIEW", adv_codes)
            # In guided mode, territory loss blocks time.wait until cleared.
            s["guard_mode"] = "guided"
            s["enforce_setup_alerts"] = True
            with self.assertRaisesRegex(ValueError, "TERRITORY_LOST_FRONTLINE_REVIEW_REQUIRED"):
                episode.validate_decision(s, _wait_decision(s))
            self.assertTrue(rt._clear_territory_review(rt.session, "frontline_adjusted"))
            self.assertFalse(((s.get("strategic_plan") or {}).get("territory") or {}).get("pending_review"))

            # P0-1 host gone detection.
            rt._pid_ctime = 111
            with mock.patch.object(mcp_server, "_process_creation_time", return_value=None):
                with self.assertRaisesRegex(ValueError, "HOST_PROCESS_GONE"):
                    rt.observe_digest()

    def test_q5_q6_q7_commanders_groups_neutral_frontlines_and_army_fill(self):
        state = _planned_live_state()
        state["enforce_setup_alerts"] = True
        state["events"] = {"available": True, "complete": True, "pending_count": 0, "events": [], "popups": []}
        state["construction"]["available_civilian_factories"] = 0
        state["production"]["available_military_factories"] = 0
        state["research"]["time_wait"] = {"capability_catalog_version": 1, "max_hours": 720, "supported_actions": ["time.wait"]}
        state["snapshot"]["capabilities"]["actions"] = {
            "available": True,
            "allowed": [
                "time.wait", "military.cancel", "military.army_assign", "military.plan_assign",
                "military.frontline_create", "military.army_group_create", "military.army_group_assign",
                "military.army_leader_assign", "military.army_leader_options",
            ],
        }
        state["map"] = {
            "available": True,
            "provinces": [
                {"id": 100, "c": 1, "e": [[200], [300]]},
                {"id": 200, "c": 10, "e": [[100]]},
                {"id": 300, "c": 20, "e": [[100]]},
            ],
        }
        state["politics"]["diplomacy"] = {
            "available": True,
            "targets": [
                {"country_id": 10, "tag": "JAP", "at_war": True},
                {"country_id": 20, "tag": "XIC", "at_war": False},
            ],
        }
        state["military"]["war_context"] = {"at_war": True}
        state["military"]["unassigned_unit_count"] = 0
        state["military"]["commanders"] = {
            "available": True,
            "targets": [
                {"index": 1, "leader": {"id": "gen1", "rank": "general", "rank_code": 1, "max_divisions": 24, "can_promote": False, "assigned_army_ref": "a01"}},
                {"index": 2, "leader": {"id": "gen2", "rank": "general", "rank_code": 1, "max_divisions": 24, "can_promote": True, "assigned_army_ref": "0000000000000000"}},
                {"index": 3, "leader": {"id": "fm1", "rank": "field_marshal", "rank_code": 0, "max_divisions": 24, "max_armies": 5, "assigned_army_ref": "0000000000000000"}},
            ],
        }
        # Q5: unled army first -> UNASSIGNED_COMMANDER_BLOCKS_TIME_WAIT; then led armies outside group -> ARMY_GROUP_REQUIRED_BLOCKS_TIME_WAIT.
        state["military"]["armies"] = {
            "available": True,
            "capability_catalog_version": 1,
            "catalog_complete": True,
            "supported_actions": ["military.army_group_create", "military.army_group_assign", "military.army_leader_assign", "military.army_leader_options", "military.plan_assign", "military.frontline_create"],
            "targets": [
                {
                    "index": 1, "id": "a01", "members": ["u1"], "leader_ref": "gen1", "parent_army_group_index": 0,
                    "frontline_roots": {"orders": [{"id": 7, "provinces": [100], "assigned_units": ["u1"]}]},
                    "battle_plan_tree": {"available": True, "orders": [{"id": 7, "native_type": 2, "auxiliary": False, "provinces": [100], "assigned_units": ["u1"]}]},
                },
                {
                    "index": 2, "id": "a02", "members": ["u2"], "leader_ref": "0000000000000000", "parent_army_group_index": 0,
                    "frontline_roots": {"orders": [{"id": 8, "provinces": [100], "assigned_units": ["u2"]}]},
                    "battle_plan_tree": {"available": True, "orders": [{"id": 8, "native_type": 2, "auxiliary": False, "provinces": [100], "assigned_units": ["u2"]}]},
                },
            ],
        }
        state["military"]["army_groups"] = {"available": True, "targets": []}
        with self.assertRaisesRegex(ValueError, "UNASSIGNED_COMMANDER_BLOCKS_TIME_WAIT"):
            episode.validate_decision(state, _wait_decision(state))

        state["military"]["armies"]["targets"][1]["leader_ref"] = "gen2"
        state["military"]["commanders"]["targets"][1]["leader"]["assigned_army_ref"] = "a02"
        with self.assertRaisesRegex(ValueError, "ARMY_GROUP_REQUIRED_BLOCKS_TIME_WAIT"):
            episode.validate_decision(state, _wait_decision(state))

        state["military"]["army_groups"]["targets"] = [{"index": 1, "id": "g01", "leader_ref": "fm1", "army_indices": [1, 2]}]
        state["military"]["armies"]["targets"][0]["parent_army_group_index"] = 1
        state["military"]["armies"]["targets"][1]["parent_army_group_index"] = 1

        # Q6: frontline on neutral country XIC (province 300 only, not real enemy) NEVER blocks time.wait,
        # even in guided mode, and surfaces as a non-blocking advisory note instead.
        strategic_planner.update_strategic_plan(state, guarded_states=[100])
        state["map"]["provinces"][0]["e"] = [[300]]
        self.assertEqual(len(campaign_guards.find_neutral_frontlines(state)), 2)
        gates_q6 = episode.collect_blocking_pre_wait_gates(state)
        self.assertNotIn("NEUTRAL_FRONTLINE_BLOCKS_TIME_WAIT", [g["code"] for g in gates_q6])
        adv_q6 = [a for a in episode.collect_advisory_pre_wait_notes(state) if a["code"] == "NEUTRAL_FRONTLINE"]
        self.assertEqual(len(adv_q6), 1)
        self.assertTrue(adv_q6[0]["advisory"])
        self.assertFalse(adv_q6[0]["blocking"])
        episode.validate_decision(state, _wait_decision(state))

        # Restore enemy border on province 100, and test Q7 division missing order.
        state["map"]["provinces"][0]["e"] = [[200]]
        state["military"]["armies"]["targets"][1]["frontline_roots"]["orders"] = []
        state["military"]["armies"]["targets"][1]["battle_plan_tree"] = {
            "available": True,
            "orders": [{"id": 8, "native_type": 2, "auxiliary": False, "provinces": [100], "assigned_units": []}],
        }
        state["military"]["units"] = [
            {"id": "u1", "province": 100, "destination": 0, "exercise": {"army": {"id": "a01"}}, "combat": {"memberships": 0}},
            {"id": "u2", "province": 100, "destination": 0, "exercise": {"army": {"id": "a02"}}, "combat": {"memberships": 0}},
        ]
        with self.assertRaisesRegex(ValueError, "DIVISIONS_WITHOUT_ORDERS_BLOCK_TIME_WAIT"):
            episode.validate_decision(state, _wait_decision(state))

        # Q7/P0-2: military.army_fill cancels moving unassigned division before army_assign.
        rt = mcp_server.Hoi4McpRuntime(session_cls=_FakeSession, existing_pids_fn=lambda: [])
        rt.session = _FakeSession("h", 123, "out.json")
        rs = rt.session.state
        rs["enforce_setup_alerts"] = False
        rs["snapshot"]["capabilities"]["actions"] = {
            "available": True,
            "allowed": ["military.cancel", "military.army_assign", "military.plan_assign"],
        }
        rs["military"]["units"] = [
            {"id": "0000000000000010", "province": 100, "destination": 200, "exercise": {}, "combat": {"memberships": 0}, "cancel": {"legal": True}},
        ]
        rs["military"]["armies"] = {
            "available": True,
            "supported_actions": ["military.army_assign", "military.plan_assign"],
            "targets": [{
                "index": 1, "id": "a01", "eligible": True, "can_receive_unit": True, "members": [], "leader_ref": "gen1",
                "frontline_roots": {"orders": [{"id": 7, "provinces": [100]}]},
                "battle_plan_tree": {"available": True, "orders": [{"id": 7, "native_type": 2, "auxiliary": False, "provinces": [100], "assigned_units": []}]},
            }],
        }
        orig_step = rt.session.step
        def _fill_hook(payload):
            decs = payload.get("batch") or [payload.get("decision")]
            for d in decs:
                if d["operation"] == "military.cancel":
                    rs["military"]["units"][0]["destination"] = 0
                elif d["operation"] == "military.army_assign":
                    rs["military"]["units"][0]["exercise"] = {"army": {"id": "a01"}}
                    rs["military"]["armies"]["targets"][0]["members"].append(d["unit"])
            return orig_step(payload)
        rt.session.step = _fill_hook
        fill_res = rt.act_single({"operation": "military.army_fill", "parameter": 1})
        ops_done = [x["op"] for x in fill_res["dispatched"]]
        self.assertEqual(ops_done[:2], ["military.cancel", "military.army_assign"])
        self.assertEqual(ops_done[-1], "military.plan_assign")

    def test_p0_fixes_and_wartime_province_spatial_awareness(self):
        import act as hoi4_act
        import struct

        state = _planned_live_state()
        state["enforce_setup_alerts"] = True
        state["events"] = {"available": True, "complete": True, "pending_count": 0, "events": [], "popups": []}
        state["construction"]["available_civilian_factories"] = 0
        state["production"]["available_military_factories"] = 0
        state["snapshot"]["capabilities"]["actions"] = {
            "available": True,
            "allowed": [
                "diplomacy.call_ally", "military.army_leader_options", "military.army_leader_assign",
                "military.army_group_assign", "military.redeploy", "military.cancel",
            ],
        }
        state["politics"]["diplomacy"] = {
            "available": True,
            "supported_actions": ["diplomacy.call_ally"],
            "callable_allies": [{"ally_country_id": 48, "ally_tag": "SHX", "enemy_country_id": 10, "enemy_tag": "JAP"}],
            "targets": [{"country_id": 10, "tag": "JAP", "at_war": True}, {"country_id": 48, "tag": "SHX", "at_war": False}],
        }
        state["localization"] = {
            "language": "simp_chinese",
            "entries": {"STATE_598": "江苏", "VICTORY_POINTS_1035": "南京"},
        }
        state["map"] = {
            "available": True,
            "countries": {"1": "CHI", "10": "JAP"},
            "provinces": [
                {"id": 1035, "s": 598, "o": 1, "c": 1, "vp": 15, "e": [[1034, 0]]},
                {"id": 1034, "s": 598, "o": 1, "c": 10, "vp": 5, "e": [[1035, 0]]},
                {"id": 2000, "s": 600, "o": 1, "c": 1, "vp": 3, "e": []},
            ],
        }
        state["military"]["war_context"] = {"at_war": True}
        state["military"]["unassigned_unit_count"] = 0
        state["military"]["units"] = [
            {
                "id": "00000000000000a1", "province": 2000, "destination": 0,
                "exercise": {"army": {"id": "a01"}}, "combat": {"memberships": 0}, "action": {"code": 1},
                "readiness": {"available": True, "strength_ratio_raw": 100000, "organization_ratio_raw": 80000},
            }
        ] + [
            {
                "id": f"00000000000001{i:02x}", "province": 2000, "destination": 0,
                "exercise": {"army": {"id": "a01"}}, "combat": {"memberships": 0}, "action": {"code": 1},
            }
            for i in range(90)
        ]
        state["military"]["armies"] = {
            "available": True,
            "capability_catalog_version": 1,
            "catalog_complete": True,
            "supported_actions": [
                "military.army_leader_options", "military.army_leader_assign",
                "military.army_group_assign", "military.frontline_options",
            ],
            "targets": [{
                "index": 1, "id": "a01", "eligible": False, "orders_count": 2,
                "training": {"all_members_owned_flat": True, "enabled": False},
                "members": ["00000000000000a1"],
                "leader_ref": "0000000000000000",
                "parent_army_group_index": 1,
                "frontline_roots": {"orders": []},
                "battle_plan_tree": {"available": True, "orders": []},
            }],
        }
        state["military"]["army_groups"] = {
            "available": True,
            "targets": [{"index": 1, "id": "g01", "leader_ref": "fm1", "army_indices": [1]}],
        }

        w_id = state["snapshot"]["world"]["incarnation"]
        a_rev = state["snapshot"]["action_revision"]

        # P0-A: diplomacy.call_ally is in ALLOWED and passes validate_decision.
        self.assertIn("diplomacy.call_ally", episode.ALLOWED)
        episode.validate_decision(state, {
            "operation": "diplomacy.call_ally", "parameter": 48, "secondary": 10,
            "world": w_id, "action_revision": a_rev, "reason": "call ally",
        })

        # P0-C: army_leader_options works on flat army even when eligible=False due to orders_count > 0.
        episode.validate_decision(state, {
            "operation": "military.army_leader_options", "parameter": 1, "secondary": 0,
            "world": w_id, "action_revision": a_rev, "reason": "assign leader",
        })

        # P0-D: army_group_assign(1, 0) detaches army from army group 1.
        episode.validate_decision(state, {
            "operation": "military.army_group_assign", "parameter": 1, "secondary": 0,
            "world": w_id, "action_revision": a_rev, "reason": "detach group",
        })

        # P0-B: redeploy to empty map-controlled province 1035 passes even without movement_options.
        episode.validate_decision(state, {
            "operation": "military.redeploy", "parameter": 0, "secondary": 1035,
            "unit": "00000000000000a1", "world": w_id, "action_revision": a_rev, "reason": "defend Nanjing",
        })

        # watch_territory_loss bit (8) and reason_mask 64 wire validation.
        hdr = struct.unpack("<IIIIQQ", hoi4_act.encode_wait_config(
            {"research_idle": True, "focus_idle": True, "required_events": True, "watch_territory_loss": True, "units": []},
            99, 2,
        ))
        self.assertEqual(hdr[3], 15)
        hoi4_act.validate_wait_receipt(
            {"config_version": 1, "reason_mask": 64, "unit": "0000000000000000", "hour_checks": 1, "initial_stop": False, "territory_lost_province": 1035},
            {"code": "ATTENTION_REQUIRED", "before_raw": 100, "after_raw": 101},
            24,
            {"research_idle": True, "focus_idle": True, "required_events": True, "watch_territory_loss": True, "units": []},
            {"territory_loss_watch_available": True},
        )

        # Units hint in full digest & extract_domain_detail raw units:page:0 + spatial occupied_states / unguarded_enemy_front.
        dig_full = sd.build_digest(state, prev_state=None, slim=False)["domains"]["military"]
        self.assertTrue(dig_full.get("units_truncated"))
        self.assertIn("units:page:0", dig_full.get("units_hint", ""))
        self.assertEqual(dig_full["unguarded_enemy_front"]["states"][0]["state_name"], "江苏")
        self.assertEqual(dig_full["armies"]["targets"][0]["occupied_states"][0]["divisions"], 1)
        raw_page0 = sd.extract_domain_detail(state, "military", filter_id="units:page:0", compact=False)
        self.assertEqual(raw_page0["total"], 91)

        # Runtime checks: _normalize_decision swaps redeploy param->sec, feedback hints work, hoi4_plan requires frontline inspect before clearing loss gate.
        rt = mcp_server.Hoi4McpRuntime(session_cls=_FakeSession, existing_pids_fn=lambda: [])
        rt.session = _FakeSession("h", 123, "out.json")
        rt.session.state = copy.deepcopy(state)
        rt.session.state["research"]["time_wait"] = {"capability_catalog_version": 1, "max_hours": 720, "supported_actions": ["time.wait"], "territory_loss_watch_available": True}
        norm_redeploy = rt._normalize_decision(
            {"operation": "military.redeploy", "parameter": 1035, "unit": "00000000000000a1"},
            rt.session.state["snapshot"],
        )
        self.assertEqual((norm_redeploy["parameter"], norm_redeploy["secondary"]), (0, 1035))

        wait_dec = {"operation": "time.advance", "parameter": 24, "secondary": 0}
        rt._prepare_wait_decision(rt.session, wait_dec, {})
        self.assertEqual(wait_dec["operation"], "time.wait")
        self.assertTrue(wait_dec["attention"].get("watch_territory_loss"))

        rt._track_territory(rt.session.state, forced_lost_province=1035)
        self.assertTrue(rt.session.state["strategic_plan"]["territory"]["pending_review"])
        loss_fb = decision_feedback.build_rejection_feedback(rt.session.state, {}, "TERRITORY_LOST_FRONTLINE_REVIEW_REQUIRED")
        self.assertEqual(loss_fb["lost_provinces"][0]["state_name"], "江苏")
        self.assertEqual(loss_fb["lost_provinces"][0]["province_name"], "南京")
        self.assertTrue(loss_fb.get("army_locations"))
        self.assertIn("江苏", str(loss_fb.get("unguarded_enemy_front")))

        # hoi4_plan without prior frontlines inspection keeps pending_review=True; after frontlines inspection it clears.
        plan_res1 = rt.manage_plan(action="update", military_and_frontline_plan="text only")
        self.assertIn("territory_review_still_pending", plan_res1)
        self.assertTrue(rt.session.state["strategic_plan"]["territory"]["pending_review"])
        rt.inspect_domain("military", filter_id="frontlines")
        plan_res2 = rt.manage_plan(action="update", military_and_frontline_plan="inspected and adjusted")
        self.assertNotIn("territory_review_still_pending", plan_res2)
        self.assertFalse(rt.session.state["strategic_plan"]["territory"]["pending_review"])

        obs_fb = decision_feedback.build_rejection_feedback(rt.session.state, {"operation": "military.observe"}, "UNSUPPORTED_TYPED_DECISION")
        self.assertIn("hoi4_observe_digest", obs_fb["hint"])

    def test_q1_q4_frontline_sectors_allies_overcap_and_feedback(self):
        import briefing
        import map_and_tree_intel

        state = _planned_live_state()
        state["enforce_setup_alerts"] = True
        state["events"] = {"available": True, "complete": True, "pending_count": 0, "events": [], "popups": []}
        state["construction"]["available_civilian_factories"] = 0
        state["production"]["available_military_factories"] = 0
        state["snapshot"]["capabilities"]["actions"] = {
            "available": True,
            "allowed": [
                "diplomacy.call_ally", "military.frontline_options", "military.frontline_create",
                "military.army_assign", "military.army_split_half", "military.army_create",
                "time.wait", "time.advance",
            ],
        }
        state["research"]["time_wait"] = {
            "capability_catalog_version": 1, "max_hours": 720,
            "supported_actions": ["time.wait"], "territory_loss_watch_available": True,
        }
        w_id = state["snapshot"]["world"]["incarnation"]
        a_rev = state["snapshot"]["action_revision"]
        cur_raw = int(state["snapshot"]["state"]["date"]["raw"])

        state["localization"] = {
            "language": "simp_chinese",
            "entries": {
                "STATE_596": "浙江",
                "STATE_597": "山东",
                "VICTORY_POINTS_1001": "杭州",
                "SHX": "晋系",
                "SIK": "新疆",
                "PRC": "中国共产党",
                "GXC": "桂系",
                "JAP": "日本",
            },
        }
        # Two disconnected wartime front sectors: Zhejiang pocket (covered by army 1) and Shandong front (uncovered).
        state["map"] = {
            "available": True,
            "countries": {"1": "CHI", "10": "JAP", "60": "PRC", "61": "GXC"},
            "provinces": [
                {"id": 1001, "s": 596, "o": 1, "c": 1, "vp": 5, "e": [[1002, 0], [1009, 0]]},
                {"id": 1002, "s": 596, "o": 1, "c": 1, "vp": 1, "e": [[1001, 0], [1009, 0]]},
                {"id": 1009, "s": 596, "o": 1, "c": 10, "vp": 1, "e": [[1001, 0], [1002, 0]]},
                {"id": 2001, "s": 597, "o": 1, "c": 1, "vp": 1, "e": [[2002, 0], [2009, 0]]},
                {"id": 2002, "s": 597, "o": 1, "c": 1, "vp": 1, "e": [[2001, 0], [2003, 0], [2009, 0]]},
                {"id": 2003, "s": 597, "o": 1, "c": 1, "vp": 1, "e": [[2002, 0], [2004, 0], [2009, 0]]},
                {"id": 2004, "s": 597, "o": 1, "c": 1, "vp": 1, "e": [[2003, 0], [2009, 0]]},
                {"id": 2009, "s": 597, "o": 1, "c": 10, "vp": 1, "e": [[2001, 0], [2002, 0], [2003, 0], [2004, 0]]},
                {"id": 3000, "s": 597, "o": 1, "c": 1, "vp": 1, "e": []},
            ],
        }
        state["politics"]["diplomacy"] = {
            "available": True,
            "supported_actions": ["diplomacy.call_ally"],
            "faction": {
                "name": "统一战线",
                "members": [
                    {"country_id": 1, "tag": "CHI", "in_war": True},
                    {"country_id": 60, "tag": "PRC", "in_war": True},
                    {"country_id": 61, "tag": "GXC", "in_war": False},
                ],
            },
            "allies_in_war": [{"country_id": 60, "tag": "PRC"}],
            "pending_call_allies": [{"ally_country_id": 61, "ally_tag": "GXC", "enemy_country_id": 10}],
            "callable_allies": [
                {"ally_country_id": 48, "ally_tag": "SHX", "enemy_country_id": 10, "enemy_tag": "JAP"},
                {"ally_country_id": 63, "ally_tag": "SIK", "enemy_country_id": 10, "enemy_tag": "JAP"},
                {"ally_country_id": 61, "ally_tag": "GXC", "enemy_country_id": 10, "enemy_tag": "JAP"},
            ],
            "targets": [
                {"country_id": 10, "tag": "JAP", "at_war": True, "in_same_faction": False},
                {"country_id": 60, "tag": "PRC", "at_war": False, "in_same_faction": True},
                {"country_id": 48, "tag": "SHX", "at_war": False, "in_same_faction": True},
                {"country_id": 63, "tag": "SIK", "at_war": False, "in_same_faction": True},
            ],
        }
        state["strategic_plan"]["called_allies"] = [{"ally_country_id": 63, "enemy_country_id": 10, "raw": cur_raw - 12}]

        over_units = [
            {
                "id": f"00000000000002{i:02x}", "province": 1001, "destination": 0,
                "exercise": {"army": {"id": "a01"}}, "combat": {"memberships": 0}, "action": {"code": 1},
            }
            for i in range(25)
        ]
        army2_units = [
            {
                "id": f"00000000000003{i:02x}", "province": 3000, "destination": 0,
                "exercise": {"army": {"id": "a02"}}, "combat": {"memberships": 0}, "action": {"code": 1},
            }
            for i in range(4)
        ]
        state["military"]["war_context"] = {"at_war": True, "wars": [{"war_score": 10, "attacker_score": 10, "defender_score": 0}]}
        state["military"]["unassigned_unit_count"] = 0
        state["military"]["units"] = over_units + army2_units
        state["military"]["commanders"] = {
            "available": True,
            "targets": [
                {"index": 1, "leader": {"id": "g1", "rank_code": 1, "max_divisions": 24, "assigned": True}},
                {"index": 2, "leader": {"id": "g2", "rank_code": 1, "max_divisions": 24, "assigned": True}},
                {"index": 3, "leader": {"id": "fm1", "rank_code": 0, "max_armies": 5, "assigned": True}},
            ],
        }
        state["military"]["armies"] = {
            "available": True,
            "capability_catalog_version": 1,
            "catalog_complete": True,
            "supported_actions": [
                "military.frontline_options", "military.frontline_create",
                "military.army_assign", "military.army_split_half", "military.army_create",
                "military.army_group_create", "military.army_group_assign", "military.plan_assign",
            ],
            "targets": [
                {
                    "index": 1, "id": "a01", "eligible": False, "orders_count": 1,
                    "training": {"all_members_owned_flat": True, "enabled": False},
                    "members": [u["id"] for u in over_units],
                    "leader_ref": "g1", "parent_army_group_index": 1, "parent_army_group_ref": "ag1",
                    "frontline_roots": {"orders": [{"id": "fo1", "front_ref": "f_south", "section": 0, "provinces": [1001, 1002]}]},
                    "battle_plan_tree": {"available": True, "orders": [{"id": "fo1", "native_type": 2, "auxiliary": False, "provinces": [1001, 1002], "assigned_units": [u["id"] for u in over_units]}]},
                },
                {
                    "index": 2, "id": "a02", "eligible": True, "orders_count": 0,
                    "training": {"all_members_owned_flat": False, "enabled": False},
                    "members": [u["id"] for u in army2_units],
                    "leader_ref": "g2", "parent_army_group_index": 1, "parent_army_group_ref": "ag1",
                    "frontline_roots": {"orders": []},
                    "battle_plan_tree": {"available": True, "orders": []},
                },
            ],
        }
        state["military"]["army_groups"] = {
            "available": True,
            "targets": [{"index": 1, "id": "ag1", "leader_ref": "fm1", "army_indices": [1, 2]}],
        }
        state["frontline_options"] = {
            "available": True, "capability_catalog_version": 1,
            "context": {"session": state["snapshot"]["session"], "world": state["snapshot"]["world"], "action_revision": a_rev},
            "army_id": "a02", "army_index": 2, "can_create": True,
            "options": [
                {"index": 0, "front_ref": "f_south", "section": 0, "edge_count": 2, "provinces": [1001, 1002], "land_adjacent_controllers": [{"country_id": 10, "edge_count": 2}]},
                {"index": 1, "front_ref": "f_north", "section": 0, "edge_count": 4, "provinces": [2001, 2002, 2003, 2004], "land_adjacent_controllers": [{"country_id": 10, "edge_count": 4}]},
            ],
        }

        # 1. wartime_front_sectors + uncovered_wartime_options + anti-stacking gate & feedback.
        front_intel = map_and_tree_intel.analyze_frontlines(state)
        sectors = (front_intel.get("wartime_front_sectors") or {}).get("sectors") or []
        self.assertEqual(len(sectors), 2)
        self.assertEqual(sectors[0]["state_names"], ["山东"])
        self.assertEqual(sectors[0]["status"], "UNCOVERED_DANGER")
        self.assertEqual(sectors[1]["state_names"], ["浙江"])
        self.assertEqual(sectors[1]["assigned_armies"], [1])

        enriched = sd.enrich_cached_option_payload("frontline_options", state["frontline_options"], state)
        self.assertEqual(enriched["recommended_wartime_options"][0], 1)
        self.assertEqual(enriched["uncovered_wartime_options"][0]["index"], 1)
        self.assertIn("山东", enriched["uncovered_wartime_options"][0]["states"])

        with self.assertRaisesRegex(ValueError, "FRONTLINE_STACKED_WHILE_OTHER_FRONT_UNCOVERED"):
            episode.validate_decision(state, {"operation": "military.frontline_create", "parameter": 2, "secondary": 0, "world": w_id, "action_revision": a_rev})
        stack_fb = decision_feedback.build_rejection_feedback(state, {"operation": "military.frontline_create", "parameter": 2, "secondary": 0}, "FRONTLINE_STACKED_WHILE_OTHER_FRONT_UNCOVERED")
        self.assertEqual(stack_fb["uncovered_wartime_options"][0]["index"], 1)
        self.assertTrue(stack_fb.get("wartime_front_sectors"))
        episode.validate_decision(state, {"operation": "military.frontline_create", "parameter": 2, "secondary": 1, "world": w_id, "action_revision": a_rev})

        # 2. FRONTLINE_CREATE_NOT_ALLOWED feedback includes all_members_owned_flat & orders_count.
        fc_fb = decision_feedback.build_rejection_feedback(state, {"operation": "military.frontline_create", "parameter": 2, "secondary": 0}, "FRONTLINE_CREATE_NOT_ALLOWED")
        self.assertFalse(fc_fb["legal_alternatives"][1]["all_members_owned_flat"])
        self.assertEqual(fc_fb["legal_alternatives"][0]["orders_count"], 1)

        # 3. Allies & enemies visibility + pending_call_allies + 48h dedupe.
        callable_now = campaign_guards.find_callable_allies(state)
        self.assertEqual([c["ally_tag"] for c in callable_now], ["SHX"])
        state["snapshot"]["state"]["date"]["raw"] = cur_raw + 60
        callable_after = campaign_guards.find_callable_allies(state)
        self.assertEqual([c["ally_tag"] for c in callable_after], ["SHX", "SIK"])

        dig = sd.build_digest(state, slim=True)
        self.assertEqual([x["tag"] for x in dig["domains"]["military"]["war"]["allies_in_war"]], ["PRC"])
        self.assertEqual([x["tag"] for x in dig["domains"]["politics"]["diplomacy"]["allies_in_war"]], ["PRC"])
        self.assertEqual(dig["domains"]["politics"]["diplomacy"]["pending_call_allies"][0]["ally_tag"], "GXC")
        self.assertTrue(dig["domains"]["military"].get("wartime_front_sectors"))
        brf = briefing.build_briefing(state)["sections"]
        self.assertEqual([x["tag"] for x in brf["war"]["allies_in_war"]], ["PRC"])
        self.assertTrue(brf["war"].get("wartime_front_sectors"))
        self.assertEqual(brf["diplomacy"]["pending_call_allies"][0]["ally_tag"], "GXC")

        # 4. ARMY_OVER_CAP_BLOCKS_TIME_WAIT guard & feedback + non-combat check.
        state["politics"]["diplomacy"]["callable_allies"] = []
        state["strategic_plan"]["briefing"]["unread"] = False
        over_rows = campaign_guards.find_actionable_over_cap_armies(state)
        self.assertEqual(len(over_rows), 1)
        self.assertEqual(over_rows[0]["excess"], 1)
        with self.assertRaisesRegex(ValueError, "ARMY_OVER_CAP_BLOCKS_TIME_WAIT"):
            episode.validate_decision(state, {"operation": "time.wait", "parameter": 24, "secondary": 0, "world": w_id, "action_revision": a_rev})
        over_fb = decision_feedback.build_rejection_feedback(state, {"operation": "time.wait", "parameter": 24}, "ARMY_OVER_CAP_BLOCKS_TIME_WAIT")
        self.assertEqual(over_fb["armies_over_cap"][0]["excess"], 1)
        self.assertEqual(over_fb["armies_with_free_slots"][0]["free_slots"], 20)

        # In-combat over-cap divisions are skipped so live battles are not force-pulled;
        # next guard UNASSIGNED_FRONTLINE_WHILE_WAR_SECTOR_UNCOVERED triggers once army 2 is owned flat while lacking a frontline & Shandong has 0 armies.
        for u in over_units:
            u["combat"]["memberships"] = 1
        self.assertEqual(campaign_guards.find_actionable_over_cap_armies(state), [])
        state["military"]["armies"]["targets"][1]["training"]["all_members_owned_flat"] = True
        with self.assertRaisesRegex(ValueError, "UNASSIGNED_FRONTLINE_WHILE_WAR_SECTOR_UNCOVERED"):
            episode.validate_decision(state, {"operation": "time.wait", "parameter": 24, "secondary": 0, "world": w_id, "action_revision": a_rev})
        unass_fb = decision_feedback.build_rejection_feedback(state, {"operation": "time.wait"}, "UNASSIGNED_FRONTLINE_WHILE_WAR_SECTOR_UNCOVERED")
        self.assertEqual(unass_fb["idle_armies"][0]["army"], 2)
        self.assertIn("山东", str(unass_fb["uncovered_sectors"]))

        # Once army 2 covers Shandong, initial wartime defense-state prompt fires, then after choosing guarded_states time.wait passes.
        state["military"]["armies"]["targets"][1]["frontline_roots"] = {"orders": [{"id": "fo2", "front_ref": "f_north", "section": 0, "provinces": [2001, 2002, 2003, 2004]}]}
        state["military"]["armies"]["targets"][1]["battle_plan_tree"] = {"available": True, "orders": [{"id": "fo2", "native_type": 2, "auxiliary": False, "provinces": [2001, 2002, 2003, 2004], "assigned_units": [u["id"] for u in army2_units]}]}
        with self.assertRaisesRegex(ValueError, "DEFENSE_STATE_PLAN_REQUIRED"):
            episode.validate_decision(state, {"operation": "time.wait", "parameter": 24, "secondary": 0, "world": w_id, "action_revision": a_rev})
        strategic_planner.update_strategic_plan(state, guarded_states=[596, 597])
        episode.validate_decision(state, {"operation": "time.wait", "parameter": 24, "secondary": 0, "world": w_id, "action_revision": a_rev})

        # 5. TERRITORY_LOST_FRONTLINE_REVIEW_REQUIRED two-step hint + wartime_front_sectors (without hidden 3rd briefing step).
        terr = state["strategic_plan"].setdefault("territory", {})
        terr["pending_review"] = True
        terr["lost"] = [{"province": 1001, "state_id": 596}]
        loss_fb = decision_feedback.build_rejection_feedback(state, {"operation": "time.wait"}, "TERRITORY_LOST_FRONTLINE_REVIEW_REQUIRED")
        self.assertIn("Step 1", loss_fb["hint"])
        self.assertIn("Step 2", loss_fb["hint"])
        self.assertIn("no briefing read required", loss_fb["hint"])
        self.assertTrue(loss_fb.get("wartime_front_sectors"))

    def test_leader_conflicts_cooldown_traits_idle_frontline_and_tactical_ack(self):
        state = _planned_live_state()
        state["enforce_setup_alerts"] = True
        state["localization"] = {
            "language": "simp_chinese",
            "entries": {"infantry_leader": "步兵专家", "sick": "生病"},
        }
        state["snapshot"]["capabilities"]["actions"] = {
            "available": True,
            "allowed": ["military.army_leader_options", "military.army_leader_assign", "military.army_group_leader_assign"],
        }
        w_id = state["snapshot"]["world"]["incarnation"]
        a_rev = state["snapshot"]["action_revision"]
        state["military"]["armies"] = {
            "available": True,
            "capability_catalog_version": 1,
            "catalog_complete": True,
            "supported_actions": ["military.army_leader_options", "military.army_leader_assign", "military.army_group_leader_assign"],
            "targets": [
                {"index": 1, "id": "a01", "eligible": True, "training": {"all_members_owned_flat": True, "enabled": False}, "members": ["u1"], "leader_ref": "0000000000000000"},
                {"index": 2, "id": "a02", "eligible": True, "training": {"all_members_owned_flat": True, "enabled": False}, "members": ["u2"], "leader_ref": "l_free"},
            ],
        }
        state["military"]["army_groups"] = {
            "available": True,
            "targets": [{"index": 1, "id": "ag1", "leader_ref": "l_fm_busy", "army_indices": [1, 2]}],
        }
        busy_fm = {
            "id": "l_fm_busy", "name": "薛岳", "rank": "field_marshal", "rank_code": 0, "max_divisions": 24, "max_armies": 5,
            "assigned_army_ref": "ag1", "cooldown_status": "reassigned", "in_cooldown": True, "cooldown_remaining_hours": 336,
            "sick": True, "wounded": False, "traits": ["sick", "infantry_leader"], "timed_traits": [{"key": "sick", "days_remaining": 14}],
            "attributes": [{"value": 4}],
        }
        free_gen = {
            "id": "l_free_gen", "name": "张发奎", "rank": "general", "rank_code": 1, "max_divisions": 24, "max_armies": -1,
            "assigned_army_ref": "0000000000000000", "cooldown_status": "no_cooldown", "in_cooldown": False, "cooldown_remaining_hours": 0,
            "sick": False, "wounded": False, "traits": ["infantry_leader"], "timed_traits": [], "attributes": [{"value": 3}],
        }
        state["military"]["commanders"] = {
            "available": True,
            "targets": [{"index": 1, "leader": busy_fm}, {"index": 2, "leader": free_gen}],
        }
        state["army_leader_options"] = {
            "available": True, "capability_catalog_version": 1, "army_id": "a01", "army_index": 1, "can_remove": False,
            "context": {"session": state["snapshot"]["session"], "world": state["snapshot"]["world"], "action_revision": a_rev},
            "candidates": [{"index": 1, "leader": copy.deepcopy(busy_fm)}, {"index": 2, "leader": copy.deepcopy(free_gen)}],
        }

        # 1. Enriched army_leader_options & digest commanders surface cooldown/sick/traits & reject already-assigned pick.
        enriched_opts = sd.enrich_cached_option_payload("army_leader_options", state["army_leader_options"], state)
        self.assertTrue(enriched_opts["candidates"][0]["already_assigned"])
        self.assertEqual(enriched_opts["candidates"][0]["currently_commands"], "army_group #1")
        self.assertEqual(enriched_opts["free_candidate_indices"], [2])
        self.assertEqual(enriched_opts["recommended_candidate_index"], 2)
        self.assertTrue(enriched_opts["candidates"][0]["is_sick"])
        self.assertEqual(enriched_opts["candidates"][0]["cooldown_remaining_hours"], 336)
        self.assertIn("步兵专家 (infantry_leader)", enriched_opts["candidates"][1]["traits"])

        dig = sd.build_digest(state, slim=True)
        self.assertTrue(dig["alerts"].get("commanders_status_warnings"))
        self.assertEqual(dig["alerts"]["commanders_status_warnings"][0]["assigned_to"], "army_group #1")

        # Episode blocks assigning busy Field Marshal (index 1), allows free General (index 2).
        with self.assertRaisesRegex(ValueError, "^LEADER_ALREADY_ASSIGNED$"):
            episode.validate_decision(state, {"operation": "military.army_leader_assign", "parameter": 1, "secondary": 1, "world": w_id, "action_revision": a_rev})
        self.assertIn("LEADER_ALREADY_ASSIGNED", decision_feedback.RECOVERABLE_CATALOG_REASONS)
        fb_ldr = decision_feedback.build_rejection_feedback(state, {"operation": "military.army_leader_assign", "parameter": 1, "secondary": 1}, "LEADER_ALREADY_ASSIGNED")
        self.assertEqual(fb_ldr["conflict"]["currently_commands"], "army_group #1")
        self.assertEqual([c["index"] for c in fb_ldr["free_candidates"]], [2])
        episode.validate_decision(state, {"operation": "military.army_leader_assign", "parameter": 1, "secondary": 2, "world": w_id, "action_revision": a_rev})

        # 2. ARMY_ASSIGN_UNIT_IN_COMBAT feedback gives disengage & standalone army_create paths.
        state["military"]["units"] = [{"id": "u_unass_cbt", "province": 1001, "destination": 0, "combat": {"memberships": 1}, "exercise": {"army": None}}]
        cbt_fb = decision_feedback.build_rejection_feedback(state, {"operation": "military.army_assign", "parameter": 0, "secondary": 1, "unit": "u_unass_cbt"}, "ARMY_ASSIGN_UNIT_IN_COMBAT")
        self.assertEqual(cbt_fb["fix"]["operation"], "military.army_create")
        self.assertIn("order_options", cbt_fb["hint"])

        # 3. Emergency tactical territory ack in manage_plan succeeds even when periodic briefing review is due.
        rt = mcp_server.Hoi4McpRuntime(session_cls=_FakeSession, existing_pids_fn=lambda: [])
        rt.session = _FakeSession("h", 123, "out.json")
        rt.session.state = copy.deepcopy(state)
        st = rt.session.state
        st["strategic_plan"]["semi_annual_schedule"]["next_due_raw"] = int(st["snapshot"]["state"]["date"]["raw"]) - 10
        st["strategic_plan"]["briefing"] = {"last_period": "1937-10-16", "full_read_period": "1937-10-01", "unread": False}
        st["strategic_plan"]["territory"] = {"pending_review": True, "inspected_after_loss": True, "lost": [{"province": 1001}]}
        # Strategic global update still requires full briefing first:
        with self.assertRaisesRegex(ValueError, "FULL_BRIEFING_REQUIRED_BEFORE_PLAN_REVIEW"):
            rt.manage_plan(action="update", overall_strategy="full strategy change")
        # Tactical frontline ack succeeds without failing briefing gate & preserves periodic schedule open:
        ack_res = rt.manage_plan(action="update", military_and_frontline_plan="Hold Zhejiang pocket and shift army 2 north")
        self.assertFalse(st["strategic_plan"]["territory"]["pending_review"])
        self.assertIn("periodic_briefing_note", ack_res)
        self.assertTrue(any("semi" in str(x) for x in ack_res["schedules"]["due"]))

    def test_monthly_defense_states_contiguity_core_and_filtering(self):
        state = _planned_live_state()
        state["enforce_setup_alerts"] = True
        w_id = state["snapshot"]["world"]["incarnation"]
        a_rev = state["snapshot"]["action_revision"]
        cur_raw = int(state["snapshot"]["state"]["date"]["raw"])
        state["localization"] = {
            "language": "simp_chinese",
            "entries": {
                "STATE_1": "柏林",
                "STATE_2": "波森",
                "STATE_3": "华沙",
                "STATE_4": "明斯克",
                "STATE_5": "斯摩棱斯克",
                "STATE_6": "莫斯科",
                "STATE_7": "东普鲁士",
                "VICTORY_POINTS_102": "波兹南",
                "VICTORY_POINTS_106": "莫斯科郊区",
            },
        }
        state["politics"]["diplomacy"] = {
            "available": True,
            "targets": [{"country_id": 10, "tag": "SOV", "at_war": True}],
            "war_opponents": [{"country_id": 10, "tag": "SOV"}],
        }
        state["military"]["war_context"] = {"at_war": True}
        state["military"]["units"] = []
        state["military"]["armies"] = {"available": True, "targets": []}
        state["military"]["army_groups"] = {"available": True, "targets": []}
        state["research"]["time_wait"] = {
            "available": True,
            "capability_catalog_version": 1,
            "config_version": 1,
            "supported_actions": ["time.wait"],
            "territory_loss_watch_available": True,
        }
        # Berlin(1,cap,core) - Posen(2,non-core) - Warsaw(3) - Minsk(4) - Smolensk(5) - Moscow(6) - Enemy(8:10)
        # Disconnected core exclave: East Prussia(7,core)
        state["map"] = {
            "available": True,
            "own_country_id": 1,
            "own_tag": "GER",
            "capital_state_id": 1,
            "own_core_states": [1, 7],
            "countries": {"1": "GER", "10": "SOV"},
            "provinces": [
                {"id": 101, "s": 1, "o": 1, "c": 1, "vp": 30, "coast": False, "e": [[102, 0]]},
                {"id": 102, "s": 2, "o": 10, "c": 1, "vp": 5, "coast": False, "e": [[101, 0], [103, 0]]},
                {"id": 103, "s": 3, "o": 10, "c": 1, "vp": 10, "coast": False, "e": [[102, 0], [104, 0]]},
                {"id": 104, "s": 4, "o": 10, "c": 1, "vp": 5, "coast": False, "e": [[103, 0], [105, 0]]},
                {"id": 105, "s": 5, "o": 10, "c": 1, "vp": 5, "coast": False, "e": [[104, 0], [106, 0]]},
                {"id": 106, "s": 6, "o": 10, "c": 1, "vp": 15, "coast": False, "e": [[105, 0], [108, 0]]},
                {"id": 107, "s": 7, "o": 1, "c": 1, "vp": 10, "coast": True, "e": []},
                {"id": 108, "s": 8, "o": 10, "c": 10, "vp": 20, "coast": False, "e": [[106, 0]]},
            ],
        }

        # 1. At war before configuring guarded_states -> DEFENSE_STATE_PLAN_REQUIRED + alert + feedback + inspect.
        with self.assertRaisesRegex(ValueError, "^DEFENSE_STATE_PLAN_REQUIRED$"):
            episode.validate_decision(state, {"operation": "time.wait", "parameter": 24, "secondary": 0, "world": w_id, "action_revision": a_rev})
        self.assertIn("DEFENSE_STATE_PLAN_REQUIRED", decision_feedback.RECOVERABLE_CATALOG_REASONS)
        fb = decision_feedback.build_rejection_feedback(state, {"operation": "time.wait", "parameter": 24}, "DEFENSE_STATE_PLAN_REQUIRED")
        self.assertEqual(fb["fix"]["tool"], "hoi4_plan")
        self.assertEqual(fb["inspect_call"]["arguments"]["filter_id"], "defense")
        self.assertTrue(any(c["state_id"] == 1 and c["is_capital"] for c in fb["controlled_states"]))
        dig = sd.build_digest(state, slim=True)
        self.assertTrue(dig["alerts"].get("defense_plan_due"))
        ov_raw = sd.extract_domain_detail(state, "military", filter_id="defense", compact=False)
        ov_cmp = sd.extract_domain_detail(state, "military", filter_id="defense", compact=True)
        self.assertEqual(ov_raw["controlled_state_count"], 7)
        self.assertTrue(any(r["state_id"] == 6 and r["is_frontline"] for r in ov_cmp["controlled_states"]))

        # 2. Berlin -> Moscow skipping Minsk(4): contiguous [1,2,3] kept, disconnected core [7] kept, non-core [5,6] dropped!
        rt = mcp_server.Hoi4McpRuntime(session_cls=_FakeSession, existing_pids_fn=lambda: [])
        rt.session = _FakeSession("h", 456, "out.json")
        with tempfile.TemporaryDirectory() as tmp_host:
            host_p = Path(tmp_host)
            (host_p / "reports").mkdir()
            rt.session.host = host_p
            rt.host = str(host_p)
            rt.pid = 456
            rt.session.state = state
            # Ensure defense-only manage_plan bypasses unread/due full briefing lock without disturbing semi_annual.
            state["strategic_plan"]["semi_annual_schedule"]["next_due_raw"] = cur_raw - 5
            state["strategic_plan"]["briefing"] = {"last_period": "1937-11-01", "full_read_period": "1937-10-16", "unread": False}

            upd = rt.manage_plan(action="update", guarded_states=["柏林", "波森", "华沙", "斯摩棱斯克", "莫斯科", "东普鲁士"])
            dp = upd["plan"]["defense_plan"]
            self.assertEqual(dp["guarded_state_ids"], [1, 2, 3, 7])
            self.assertEqual(dp["core_kept_ids"], [1, 7])
            self.assertEqual([d["state_id"] for d in dp["dropped_states"]], [5, 6])
            self.assertEqual([d["state_name"] for d in upd["defense_states_dropped_non_contiguous"]], ["斯摩棱斯克", "莫斯科"])
            self.assertIn("semi_annual_global_plan", upd["schedules"]["due"])

            # Clear territory review & check full contiguous chain Berlin -> Moscow passes cleanly.
            upd2 = rt.manage_plan(action="update", guarded_states=[1, 2, 3, 4, 5, 6, 7])
            self.assertEqual(upd2["plan"]["defense_plan"]["guarded_state_ids"], [1, 2, 3, 4, 5, 6, 7])
            self.assertNotIn("defense_states_dropped_non_contiguous", upd2)
            episode.validate_decision(state, {"operation": "time.wait", "parameter": 24, "secondary": 0, "world": w_id, "action_revision": a_rev})

            # Verify briefing output exposes guarded_states.
            brf_war = briefing.build_briefing(state)["sections"]["war"]
            self.assertEqual(brf_war["guarded_states"], [1, 2, 3, 4, 5, 6, 7])

            # 3. Reconfigure guarded_states=[1, 2, 3, 7] (leaving states 4,5,6 unguarded):
            # Province loss in unguarded state 6 must NOT trigger TERRITORY_LOST_FRONTLINE_REVIEW_REQUIRED!
            rt.manage_plan(action="update", guarded_states=[1, 2, 3, 7])
            wait_dec = {"operation": "time.wait", "parameter": 24, "secondary": 0}
            rt._prepare_wait_decision(rt.session, wait_dec, wait_dec)
            self.assertTrue(wait_dec["attention"]["watch_territory_loss"])
            guard_file = host_p / "reports" / "wait-guarded-states-456.txt"
            self.assertEqual(guard_file.read_text(encoding="ascii"), "1 2 3 7")

            rt._track_territory(state)
            state["map"]["provinces"][5]["c"] = 10  # lose prov 106 in unguarded state 6
            rt._track_territory(state)
            terr_blk = state["strategic_plan"]["territory"]
            self.assertFalse(terr_blk.get("pending_review", False))
            self.assertEqual(terr_blk["unguarded_lost"][0]["province"], 106)
            self.assertEqual(terr_blk["period_log"]["lost"][0]["province"], 106)
            episode.validate_decision(state, {"operation": "time.wait", "parameter": 24, "secondary": 0, "world": w_id, "action_revision": a_rev})

            # Province loss in guarded state 2 DOES trigger TERRITORY_LOST_FRONTLINE_REVIEW_REQUIRED!
            state["map"]["provinces"][1]["c"] = 10  # lose prov 102 in guarded state 2
            rt._track_territory(state)
            self.assertTrue(terr_blk["pending_review"])
            with self.assertRaisesRegex(ValueError, "^TERRITORY_LOST_FRONTLINE_REVIEW_REQUIRED$"):
                episode.validate_decision(state, {"operation": "time.wait", "parameter": 24, "secondary": 0, "world": w_id, "action_revision": a_rev})
            rt._clear_territory_review(rt.session, "adjusted")

            # Explicit empty guarded_states=[] clears watch cleanly.
            rt.manage_plan(action="update", guarded_states=[])
            wait_empty = {"operation": "time.wait", "parameter": 24, "secondary": 0}
            rt._prepare_wait_decision(rt.session, wait_empty, wait_empty)
            self.assertEqual(guard_file.read_text(encoding="ascii"), "")
            self.assertFalse((wait_empty.get("attention") or {}).get("watch_territory_loss", False))

        # 4. 30-day (720h) monthly cadence: ok at +719h, requires review at +720h.
        state["snapshot"]["state"]["date"]["raw"] = cur_raw + 719
        self.assertIsNone(campaign_guards.find_defense_plan_due(state))
        episode.validate_decision(state, {"operation": "time.wait", "parameter": 24, "secondary": 0, "world": w_id, "action_revision": a_rev})
        state["snapshot"]["state"]["date"]["raw"] = cur_raw + 720
        due_30 = campaign_guards.find_defense_plan_due(state)
        self.assertEqual(due_30["reason"], "monthly_due")
        with self.assertRaisesRegex(ValueError, "^DEFENSE_STATE_PLAN_REQUIRED$"):
            episode.validate_decision(state, {"operation": "time.wait", "parameter": 24, "secondary": 0, "world": w_id, "action_revision": a_rev})

    def test_phase1_to_phase4_new_capabilities_and_guards(self):
        import campaign_guards
        import decision_feedback
        import map_and_tree_intel

        state = _planned_live_state()
        w_id = state["snapshot"]["world"]["incarnation"]
        a_rev = state["snapshot"]["action_revision"]

        # 1. Phase 1 restricted-build projection now unlocks trade/air/navy/supply/cancel_justification!
        state["snapshot"]["capabilities"]["native_groups"] = {"bridge": False, "diag": True}
        state["snapshot"]["capabilities"]["actions"] = {"available": True, "allowed": ["time.wait", "construction.queue", "production.assign"]}
        state["military"]["air"] = {"available": True, "supported_actions": ["air.training", "air.assign_region"], "wings": []}
        state["military"]["navy"] = {"available": True, "supported_actions": ["navy.set_mission", "navy.return_home"], "fleets": []}
        state["military"]["supply_nodes"] = {"available": True, "supported_actions": ["supply.set_motorization"], "nodes": []}
        state["events"] = {
            "available": True, "complete": True, "pending_count": 0,
            "popups_available": True, "dismiss_popup_available": True, "accept_popup_available": True,
            "popups": [{"id": 77, "source": "diplomacy_request", "can_accept": True, "sender_country_id": 10, "sender_tag": "SOV", "kind": "CLendLeaseAction", "title": "Lend-Lease", "description": "Offer"}],
            "events": [],
        }
        state["construction"].update({
            "building_types": {"industrial_complex": 1, "arms_factory": 2, "dockyard": 3, "infrastructure": 4, "air_base": 5},
            "cancel_available": True,
            "factory_allocation": {"available": True, "effective_total": 10, "construction": 6, "unallocated": 1, "consumer_goods": 2, "trade_imports": 1, "special_projects": 0},
            "locations": [{"id": 101, "can_queue_civilian": True, "can_queue_military": True, "can_queue_types": [1, 2, 3, 4, 5]}],
            "queue": [{"index": 0, "location": 101, "type": 1, "type_name": "industrial_complex", "assigned_factories": 5, "progress_raw": 1000}],
        })
        state["production"].update({
            "fuel": {"available": True, "capacity_ratio_raw": 82500, "daily_net_q15_raw": -327680},
            "resources": {"available": True, "entries": [{"type": 1, "name": "steel", "produced_raw": "1000000"}]},
            "lines": [{"line": 0, "equipment": "infantry_equipment_1", "requested_factories": 3, "active_factories": 3,
                       "resource_allocation": {"available": True, "entries": [{"name": "steel", "shortfall_raw": "500000", "supplied_raw": "500000", "required_raw": "1000000"}]}}],
        })
        state["inventory"] = {
            "available": True, "total_entries": 1, "entries": [{"equipment": "infantry_equipment_1", "quantity": "0.00000"}],
            "shortages": {
                "available": True, "fixed_scale": 100000, "window_days": 30,
                "entries": [
                    {"archetype": "infantry_equipment", "stockpile_raw": "0", "need_raw": "1200000000", "balance_raw": "-1200000000", "deficit_raw": "1200000000", "daily_production_raw": "20000000", "daily_balance_raw": "10000000"},
                ],
            },
        }
        episode.project_snapshot_capabilities(state)
        allowed = state["snapshot"]["capabilities"]["actions"]["allowed"]
        for op in ("air.training", "navy.set_mission", "supply.set_motorization", "events.accept_popup", "construction.cancel"):
            self.assertIn(op, allowed)

        # 2. Expanded construction.queue (dockyard=3, infrastructure=4) + construction.cancel + events.accept_popup
        episode.validate_decision(state, {"operation": "construction.queue", "parameter": 101, "secondary": 3, "world": w_id, "action_revision": a_rev, "reason": "build dockyard"})
        episode.validate_decision(state, {"operation": "construction.cancel", "parameter": 0, "secondary": 0, "world": w_id, "action_revision": a_rev, "reason": "cancel civ"})
        episode.validate_decision(state, {"operation": "events.accept_popup", "parameter": 77, "secondary": 0, "world": w_id, "action_revision": a_rev, "reason": "accept lend lease"})

        # 3. Multi-winner & multi-round peace conference validation (round=2, 2 winners!)
        state["politics"]["peace"] = {
            "available": True, "pending": True, "complete": True, "capability_catalog_version": 1,
            "supported_actions": ["peace.select_take_state", "peace.submit", "peace.done"],
            "can_act": True, "round": 2, "score_available": 500, "winners": [1, 2], "losers": [10],
            "options": [{"type": "take_state", "target_country": 10, "state_id": 50, "price": 120, "selectable": True, "already_selected": False}],
            "context": {k: state["snapshot"][k] for k in ("session", "world", "action_revision")},
        }
        episode.validate_decision(state, {"operation": "peace.select_take_state", "parameter": 10, "secondary": 50, "world": w_id, "action_revision": a_rev, "reason": "round 2 demand"})

        # 4. Phase 3 military extra operations (disband, change_template, fallback_create, area_defense_create)
        state["military"]["units"] = [{"id": "00000000000000b1", "province": 101, "destination": 0, "exercise": {"army": {"id": "a1"}}}]
        state["military"]["training"] = {"available": True, "templates": [{"index": 0, "name": "Inf"}, {"index": 1, "name": "Mot"}], "queue": []}
        state["military"]["armies"] = {
            "available": True,
            "supported_actions": ["military.unit_disband", "military.unit_change_template", "military.fallback_create", "military.area_defense_create"],
            "targets": [{"index": 1, "id": "a1", "members": ["00000000000000b1"], "orders_count": 0}],
        }
        episode.validate_decision(state, {"operation": "military.unit_disband", "parameter": 0, "secondary": 0, "unit": "00000000000000b1", "world": w_id, "action_revision": a_rev, "reason": "disband"})
        episode.validate_decision(state, {"operation": "military.unit_change_template", "parameter": 0, "secondary": 1, "unit": "00000000000000b1", "world": w_id, "action_revision": a_rev, "reason": "upgrade template"})
        episode.validate_decision(state, {"operation": "military.fallback_create", "parameter": 1, "secondary": 0, "provinces": [101, 102], "world": w_id, "action_revision": a_rev, "reason": "river line"})
        episode.validate_decision(state, {"operation": "military.area_defense_create", "parameter": 1, "secondary": 6, "states": [1, 2], "world": w_id, "action_revision": a_rev, "reason": "guard ports"})

        # 5. Phase 4: unguarded coastal ports + equipment deficits + fuel/resources + all_blocking_gates!
        state["enforce_setup_alerts"] = True
        state["politics"]["diplomacy"] = {"available": True, "war_opponents": [{"country_id": 10, "tag": "JAP"}], "targets": [{"country_id": 10, "tag": "JAP", "at_war": True}]}
        state["map"] = {
            "available": True, "own_country_id": 1, "own_tag": "CHI",
            "provinces": [
                {"id": 101, "s": 1, "o": 1, "c": 1, "vp": 10, "coast": True, "port": True, "e": []},
                {"id": 202, "s": 2, "o": 1, "c": 1, "vp": 20, "coast": True, "port": True, "e": []},
            ],
        }
        state["construction"]["available_civilian_factories"] = 3
        state["production"]["available_military_factories"] = 2
        state["strategic_plan"]["briefing"] = {"unread": True}
        gates = episode.collect_blocking_pre_wait_gates(state)
        gate_codes = [g["code"] for g in gates]
        self.assertIn("UNRESOLVED_SETUP_ALERTS_BLOCK_TIME_WAIT", gate_codes)
        self.assertIn("BRIEFING_UNREAD_BLOCKS_TIME_WAIT", gate_codes)
        fb = decision_feedback.build_rejection_feedback(state, {"operation": "time.wait", "parameter": 24, "secondary": 0}, gate_codes[0])
        self.assertIn("all_blocking_gates", fb)
        self.assertGreaterEqual(len(fb["all_blocking_gates"]), 2)

        dig = sd.build_digest(state, prev_state=None, slim=True)
        self.assertEqual(dig["domains"]["production"]["fuel_pct"], 82.5)
        self.assertEqual(dig["domains"]["production"]["fuel_net_day"], -10.0)
        self.assertEqual(dig["domains"]["production"]["resource_deficits"]["steel"], -5.0)
        self.assertEqual(dig["domains"]["construction"]["factory_allocation"]["consumer_goods"], 2)
        self.assertEqual(dig["domains"]["inventory"]["deficits"][0]["archetype"], "infantry_equipment")
        self.assertEqual(dig["domains"]["inventory"]["deficits"][0]["deficit"], 12000.0)
        self.assertEqual(dig["domains"]["inventory"]["deficits"][0]["days_to_fill"], 120)
        self.assertEqual(dig["alerts"]["equipment_deficits"][0]["deficit"], 12000.0)
        self.assertEqual(dig["alerts"]["unguarded_coastal_ports"]["ports"][0]["province"], 202)
        self.assertTrue(dig["alerts"]["pending_popups"][0]["can_accept"])
        self.assertEqual(dig["alerts"]["pending_popups"][0]["sender_tag"], "SOV")
        self.assertIn("all_blocking_gates", dig["alerts"])

    def test_fallback_line_not_treated_as_frontline_and_area_defense_passthrough(self):
        import plan_guard

        state = _planned_live_state()
        state["enforce_setup_alerts"] = True
        state["snapshot"]["capabilities"]["actions"] = {
            "available": True,
            "allowed": ["time.wait", "military.frontline_options", "military.frontline_create", "military.plan_enable", "military.plan_assign", "diplomacy.declare_war"],
        }
        state["research"]["time_wait"] = {"capability_catalog_version": 1, "max_hours": 720, "supported_actions": ["time.wait"]}
        state["construction"]["available_civilian_factories"] = 0
        state["production"]["available_military_factories"] = 0
        state["military"]["war_context"] = {"at_war": True}
        state["politics"]["diplomacy"] = {
            "available": True,
            "declaration": {"available": True},
            "supported_actions": ["diplomacy.declaration_options", "diplomacy.declare_war"],
            "war_opponents": [{"country_id": 10, "tag": "JAP"}],
            "targets": [
                {"country_id": 10, "tag": "JAP", "at_war": True},
                {"country_id": 20, "tag": "SOV", "at_war": False},
            ],
        }
        state["map"] = {
            "available": True,
            "own_country_id": 1,
            "own_tag": "CHI",
            "countries": {"1": "CHI", "10": "JAP", "20": "SOV"},
            "provinces": [
                {"id": 100, "s": 10, "o": 1, "c": 1, "e": [[101, 0], [102, 0]]},
                {"id": 101, "s": 10, "o": 1, "c": 1, "e": [[100, 0]]},
                {"id": 102, "s": 20, "o": 20, "c": 20, "e": [[100, 0]]},
                {"id": 103, "s": 11, "o": 1, "c": 1, "e": [[104, 0]]},
                {"id": 104, "s": 30, "o": 10, "c": 10, "e": [[103, 0]]},
            ],
        }
        state["military"]["units"] = [
            {"id": "00000000000000a1", "province": 100, "destination": 0, "action": {"code": 1}, "combat": {"memberships": 0}, "exercise": {"army": {"id": "a1"}}},
            {"id": "00000000000000a2", "province": 100, "destination": 0, "action": {"code": 1}, "combat": {"memberships": 0}, "exercise": {"army": {"id": "a1"}}},
            {"id": "00000000000000b1", "province": 101, "destination": 0, "action": {"code": 1}, "combat": {"memberships": 0}, "exercise": {"army": {"id": "a2"}}},
        ]
        state["military"]["armies"] = {
            "available": True,
            "catalog_complete": True,
            "capability_catalog_version": 1,
            "supported_actions": ["military.frontline_options", "military.frontline_create", "military.plan_enable", "military.plan_assign"],
            "targets": [
                {
                    "index": 1,
                    "id": "a1",
                    "members": ["00000000000000a1", "00000000000000a2"],
                    "leader_ref": "gen1",
                    "parent_army_group_index": 1,
                    "can_receive_unit": True,
                    "training": {"enabled": False, "all_members_owned_flat": True},
                    "frontline_roots": {"orders": []},
                    "battle_plan_tree": {
                        "available": True,
                        "orders": [
                            {
                                "id": 50,
                                "native_type": 2,
                                "auxiliary": False,
                                "fallback": True,
                                "execution_enabled": False,
                                "provinces": [100, 101],
                                "assigned_units": ["00000000000000a1"],
                            }
                        ],
                    },
                },
                {
                    "index": 2,
                    "id": "a2",
                    "members": ["00000000000000b1"],
                    "leader_ref": "gen2",
                    "parent_army_group_index": 1,
                    "can_receive_unit": True,
                    "training": {"enabled": False, "all_members_owned_flat": True},
                    "frontline_roots": {"orders": []},
                    "battle_plan_tree": {
                        "available": True,
                        "orders": [
                            {
                                "id": 60,
                                "native_type": 5,
                                "auxiliary": False,
                                "fallback": False,
                                "execution_enabled": True,
                                "provinces": [],
                                "target_states": [56, 58],
                                "settings_mask": 6,
                                "assigned_units": ["00000000000000b1"],
                            }
                        ],
                    },
                },
            ],
        }
        state["military"]["army_groups"] = {"available": True, "targets": [{"index": 1, "id": "g01", "leader_ref": "fm1", "army_indices": [1, 2]}]}

        fi = mt.analyze_frontlines(state)
        self.assertFalse(fi["per_army"][1]["has_frontline"])
        self.assertTrue(fi["per_army"][1]["has_fallback"])
        self.assertEqual(fi["per_army"][1]["fallback_provinces"], [100, 101])
        self.assertIsNone(fi["gap_alert"])
        self.assertEqual(fi["wartime_front_sectors"]["uncovered_sector_count"], 1)
        self.assertEqual(fi["wartime_front_sectors"]["sectors"][0]["assigned_armies"], [])
        self.assertEqual(fi["unguarded_enemy_front"]["total_provinces"], 1)

        # Fallback line bordering neutral SOV must not trigger NEUTRAL_FRONTLINE,
        # and armies assigned to fallback/area_defense must NOT enter idle_armies or armies_missing_frontline.
        self.assertEqual(campaign_guards.find_neutral_frontlines(state), [])
        gates = episode.collect_blocking_pre_wait_gates(state)
        gate_codes = [g["code"] for g in gates]
        self.assertNotIn("NEUTRAL_FRONTLINE_BLOCKS_TIME_WAIT", gate_codes)
        self.assertNotIn("UNASSIGNED_FRONTLINE_WHILE_WAR_SECTOR_UNCOVERED", gate_codes)
        dig_assigned = sd.build_digest(state, slim=True)
        self.assertNotIn("armies_missing_frontline", dig_assigned["alerts"])

        # Fallback orders cannot be plan_assigned or plan_enabled as frontlines.
        w_id = state["snapshot"]["world"]["incarnation"]
        a_rev = state["snapshot"]["action_revision"]
        with self.assertRaisesRegex(ValueError, "PLAN_ASSIGN_CURRENT_OWN_UNIT_AND_PLAN_REQUIRED"):
            episode.validate_decision(state, {"operation": "military.plan_assign", "parameter": 0, "secondary": 50, "unit": "00000000000000a2", "world": w_id, "action_revision": a_rev})
        with self.assertRaisesRegex(ValueError, "PLAN_CURRENT_OWN_ROOT_STATE_REQUIRED"):
            episode.validate_decision(state, {"operation": "military.plan_enable", "parameter": 1, "secondary": 50, "world": w_id, "action_revision": a_rev})

        # Fallback line and area defense are valid defensive prep for WAR_DECLARATION_WITHOUT_FRONTLINE (even in guided mode),
        # while PREWAR_BORDER_DEPLOYMENT_REQUIRED still flags missing border frontlines for planned war targets.
        prewar = copy.deepcopy(state)
        prewar["military"]["war_context"] = {"at_war": False}
        prewar["military"]["armies"]["targets"][0]["battle_plan_tree"]["orders"][0]["provinces"] = [103]
        prewar["politics"]["diplomacy"]["war_opponents"] = []
        prewar["politics"]["diplomacy"]["targets"][0]["at_war"] = False
        prewar["snapshot"]["session"] = {"id": "s1"}
        prewar["declaration_options"] = {
            "available": True, "complete": True, "target_country_id": 10, "at_war": False,
            "context": {"session": {"id": "s1"}, "world": {"incarnation": w_id}, "action_revision": a_rev},
            "options": [{"index": 1, "can_declare": True, "goal_type": "take_state"}],
            "frontier": {"available": True, "complete": True, "borders": [{"own_province": 103, "enemy_province": 104}]},
        }
        decl_dec = {"operation": "diplomacy.declare_war", "parameter": 10, "secondary": 1, "world": w_id, "action_revision": a_rev}
        episode.validate_decision(prewar, decl_dec)
        self.assertIsNone(episode.evaluate_war_declaration_readiness(prewar, decl_dec))

        # Guided mode with NO frontline, NO fallback, and NO area defense must raise WAR_DECLARATION_WITHOUT_FRONTLINE.
        no_prep = copy.deepcopy(prewar)
        no_prep["military"]["armies"]["targets"][0]["battle_plan_tree"]["orders"] = []
        no_prep["military"]["armies"]["targets"][1]["battle_plan_tree"]["orders"] = []
        with self.assertRaisesRegex(ValueError, "WAR_DECLARATION_WITHOUT_FRONTLINE"):
            episode.validate_decision(no_prep, decl_dec)
        # Advisory mode allows the same declaration and emits a non-blocking readiness advisory.
        no_prep_adv = copy.deepcopy(no_prep)
        no_prep_adv["guard_mode"] = "advisory"
        episode.validate_decision(no_prep_adv, decl_dec)
        war_adv = episode.evaluate_war_declaration_readiness(no_prep_adv, decl_dec)
        self.assertEqual(war_adv["code"], "WAR_DECLARATION_WITHOUT_FRONTLINE")
        self.assertTrue(war_adv["advisory"])
        self.assertFalse(war_adv["blocking"])

        prewar["politics"]["diplomacy"]["targets"][0]["justification"] = {
            "active_against_target": True,
            "estimated_remaining_days": 10,
        }
        unready = plan_guard.find_unready_prewar_borders(prewar)
        self.assertTrue(any(u["border_tag"] == "JAP" for u in unready))

        # state_digest passthrough for fallback and area_defense (target_states + settings_mask).
        dig = sd.build_digest(state)
        armies_dig = dig["domains"]["military"]["armies"]["targets"]
        self.assertTrue(armies_dig[0]["plans"][0]["fallback"])
        self.assertFalse(armies_dig[1]["plans"][0]["fallback"])
        self.assertEqual(armies_dig[1]["plans"][0]["target_states"], [56, 58])
        self.assertEqual(armies_dig[1]["plans"][0]["settings_mask"], 6)
        self.assertFalse(armies_dig[1]["frontline_status"]["has_frontline"])
        self.assertTrue(armies_dig[1]["frontline_status"]["has_area_defense"])
        self.assertEqual(armies_dig[1]["frontline_status"]["area_defense_states"], [56, 58])
        self.assertEqual(armies_dig[1]["frontline_status"]["area_defense_mask"], 6)

    def test_area_defense_fallback_and_mixed_armies_guard_consistency(self):
        import bot_strategy

        state = _planned_live_state()
        state["enforce_setup_alerts"] = True
        state["snapshot"]["capabilities"]["actions"] = {
            "available": True,
            "allowed": ["time.wait", "military.frontline_options", "military.frontline_create"],
        }
        state["research"]["time_wait"] = {"capability_catalog_version": 1, "max_hours": 720, "supported_actions": ["time.wait"]}
        state["construction"]["available_civilian_factories"] = 0
        state["production"]["available_military_factories"] = 0
        state["strategic_plan"]["briefing"] = {"unread": False}
        strategic_planner.update_strategic_plan(state, guarded_states=[10])
        state["military"]["war_context"] = {"at_war": True}
        state["politics"]["diplomacy"] = {
            "available": True,
            "war_opponents": [{"country_id": 10, "tag": "JAP"}],
            "targets": [{"country_id": 10, "tag": "JAP", "at_war": True}],
        }
        state["map"] = {
            "available": True,
            "own_country_id": 1,
            "own_tag": "CHI",
            "countries": {"1": "CHI", "10": "JAP"},
            "provinces": [
                {"id": 100, "s": 10, "o": 1, "c": 1, "e": [[101, 0]]},
                {"id": 101, "s": 20, "o": 10, "c": 10, "e": [[100, 0]]},
            ],
        }
        state["military"]["units"] = [
            {"id": f"u{i}", "province": 100, "destination": 0, "action": {"code": 1}, "combat": {"memberships": 0}, "exercise": {"army": {"id": "a1" if i <= 3 else "a2"}}}
            for i in range(1, 7)
        ]
        state["military"]["armies"] = {
            "available": True,
            "catalog_complete": True,
            "capability_catalog_version": 1,
            "supported_actions": ["military.frontline_options", "military.frontline_create", "military.area_defense_create", "military.fallback_create"],
            "targets": [
                {
                    "index": 1,
                    "id": "a1",
                    "members": ["u1", "u2", "u3"],
                    "leader_ref": "gen1",
                    "parent_army_group_index": 1,
                    "training": {"enabled": False, "all_members_owned_flat": True},
                    "frontline_roots": {"orders": []},
                    "battle_plan_tree": {
                        "available": True,
                        "orders": [{"id": 10, "native_type": 5, "auxiliary": False, "fallback": False, "assigned_units": ["u1", "u2", "u3"]}],
                    },
                },
                {
                    "index": 2,
                    "id": "a2",
                    "members": ["u4", "u5", "u6"],
                    "leader_ref": "gen2",
                    "parent_army_group_index": 1,
                    "training": {"enabled": False, "all_members_owned_flat": True},
                    "frontline_roots": {"orders": []},
                    "battle_plan_tree": {
                        "available": True,
                        "orders": [{"id": 20, "native_type": 2, "auxiliary": False, "fallback": True, "provinces": [100], "assigned_units": ["u4", "u5"]}],
                    },
                },
            ],
        }
        state["military"]["army_groups"] = {"available": True, "targets": [{"index": 1, "id": "g1", "leader_ref": "fm1", "army_indices": [1, 2]}]}

        # 1. Pure port-defense (3/3 assigned) & fallback (2/3 assigned -> 1 unassigned < 2) must NOT block time.wait or alert.
        self.assertEqual(campaign_guards.find_idle_armies_while_war_uncovered(state), {})
        self.assertEqual(campaign_guards.find_armies_missing_real_frontline(state), [])
        episode.validate_decision(state, _wait_decision(state))
        dig = sd.build_digest(state, slim=True)
        self.assertNotIn("armies_missing_frontline", dig["alerts"])
        adv = bot_strategy.build_bot_advice(state)["military"]
        self.assertNotIn("armies_missing_frontline", adv)

        # 2. Mixed army: army 1 has 3 divisions on area_defense + 2 unassigned divisions (>=2) -> ONLY those 2 idle divs count!
        state["military"]["units"].extend([
            {"id": "u7", "province": 100, "destination": 0, "action": {"code": 1}, "combat": {"memberships": 0}, "exercise": {"army": {"id": "a1"}}},
            {"id": "u8", "province": 100, "destination": 0, "action": {"code": 1}, "combat": {"memberships": 0}, "exercise": {"army": {"id": "a1"}}},
        ])
        state["military"]["armies"]["targets"][0]["members"].extend(["u7", "u8"])
        idle_res = campaign_guards.find_idle_armies_while_war_uncovered(state)
        self.assertEqual(len(idle_res["idle_armies"]), 1)
        self.assertEqual(idle_res["idle_armies"][0]["army"], 1)
        self.assertEqual(idle_res["idle_armies"][0]["idle_divisions"], 2)
        self.assertEqual(idle_res["idle_armies"][0]["members"], 2)
        with self.assertRaisesRegex(ValueError, "^UNASSIGNED_FRONTLINE_WHILE_WAR_SECTOR_UNCOVERED$"):
            episode.validate_decision(state, _wait_decision(state))
        dig_mix = sd.build_digest(state, slim=True)
        self.assertEqual(dig_mix["alerts"]["armies_missing_frontline"]["armies"], [1])
        self.assertEqual(dig_mix["domains"]["bot_strategy"]["military"]["armies_missing_frontline"], [1])
        self.assertNotIn("frontline_create(1", dig_mix["domains"]["bot_strategy"]["military"].get("next_step", ""))

        # 3. Truly idle army 3 alongside pure port-defense army 1 -> ONLY army 3 is flagged.
        state["military"]["armies"]["targets"][0]["members"] = ["u1", "u2", "u3"]
        state["military"]["armies"]["targets"].append({
            "index": 3,
            "id": "a3",
            "members": ["u7", "u8"],
            "leader_ref": "gen3",
            "parent_army_group_index": 1,
            "training": {"enabled": False, "all_members_owned_flat": True},
            "frontline_roots": {"orders": []},
            "battle_plan_tree": {"available": True, "orders": []},
        })
        idle_res2 = campaign_guards.find_idle_armies_while_war_uncovered(state)
        self.assertEqual([x["army"] for x in idle_res2["idle_armies"]], [3])
        self.assertEqual(idle_res2["idle_armies"][0]["idle_divisions"], 2)

    def test_unguarded_coastal_ports_present_vs_incoming_three_states(self):
        state = _planned_live_state()
        state["localization"] = {"entries": {"STATE_1": "Shandong", "VICTORY_POINTS_101": "Qingdao"}}
        state["politics"]["diplomacy"] = {"available": True, "war_opponents": [{"country_id": 10, "tag": "JAP"}], "targets": [{"country_id": 10, "tag": "JAP", "at_war": True}]}
        state["map"] = {
            "available": True,
            "own_country_id": 1,
            "provinces": [{"id": 101, "s": 1, "o": 1, "c": 1, "vp": 10, "coast": True, "port": True, "e": []}],
        }

        # State 1: present=0, incoming=0 -> in ports and recommended_area_defense_states.
        state["military"]["units"] = []
        r1 = campaign_guards.find_unguarded_coastal_ports(state)
        self.assertEqual(r1["count"], 1)
        self.assertEqual(r1["en_route_count"], 0)
        self.assertEqual(r1["ports"][0]["province"], 101)
        self.assertEqual(r1["ports"][0]["present_units"], 0)
        self.assertEqual(r1["ports"][0]["incoming_units"], 0)
        self.assertEqual(r1["en_route_ports"], [])
        self.assertEqual(r1["recommended_area_defense_states"], [1])

        # State 2: present=0, incoming=3 -> moves to en_route_ports, no duplicate recommended_area_defense_states.
        state["military"]["units"] = [
            {"id": f"u{i}", "province": 99, "destination": 101}
            for i in range(1, 4)
        ]
        r2 = campaign_guards.find_unguarded_coastal_ports(state)
        self.assertEqual(r2["count"], 0)
        self.assertEqual(r2["en_route_count"], 1)
        self.assertEqual(r2["ports"], [])
        self.assertEqual(r2["en_route_ports"][0]["province"], 101)
        self.assertEqual(r2["en_route_ports"][0]["present_units"], 0)
        self.assertEqual(r2["en_route_ports"][0]["incoming_units"], 3)
        self.assertEqual(r2["en_route_ports"][0]["state_name"], "Shandong")
        self.assertEqual(r2["en_route_ports"][0]["province_name"], "Qingdao")
        self.assertEqual(r2["recommended_area_defense_states"], [])
        self.assertIn("Qingdao", r2["hint"])

        # State 3: present=1 -> fully guarded, cleared (returns None).
        state["military"]["units"] = [{"id": "u1", "province": 101, "destination": 0}]
        self.assertIsNone(campaign_guards.find_unguarded_coastal_ports(state))

    def test_active_perception_hooks_cover_all_10_p0_p1_items(self):
        import briefing
        import decision_feedback as df
        import mcp_server
        import state_digest as sd

        state = {
            "snapshot": {
                "session": {"id": "s-p0p1"},
                "world": {"incarnation": 1},
                "state": {
                    "date": {"raw": 60759371, "year": 1938, "month": 3, "day": 1, "hour": 12},
                    "player_country": {"id": 1, "tag": "GER"},
                },
                "capabilities": {"actions": {"available": True, "allowed": ["time.wait", "events.accept_popup", "trade.import", "trade.cancel", "supply.set_motorization"]}},
            },
            "research": {"country": {"id": 1, "tag": "GER"}, "slot_count": 4, "slots": [], "candidates": []},
            "focus": {
                "current": None,
                "candidates": [],
                "completed_focuses_available": True,
                "completed_focuses": ["GER_rhineland", "GER_four_year_plan", "GER_autarky"],
            },
            "construction": {
                "civilian_factories": 40,
                "military_factories": 30,
                "available_civilian_factories": 0,
                "civilian_type": 20013,
                "military_type": 20002,
                "building_types": {
                    "industrial_complex": 20013, "arms_factory": 20002, "dockyard": 19446,
                    "infrastructure": 12203, "air_base": 12214, "anti_air_building": 30427,
                    "radar_station": 30575, "synthetic_refinery": 20036, "fuel_silo": 15503,
                    "rocket_site": 13303, "nuclear_reactor": 12980,
                },
                "cancel_available": True,
                "queue": [],
                "locations": [],
            },
            "production": {
                "military_factories": 30,
                "available_military_factories": 0,
                "lines": [],
                "resources": {
                    "available": True,
                    "entries": [
                        {"name": "steel", "balance": 16},
                        {"name": "rubber", "balance": -12},
                    ],
                },
                "fuel": {
                    "available": True,
                    "capacity_ratio_raw": 15000,   # 15.0%
                    "stock_q15_raw": str(32768 * 1000),
                    "daily_net_q15_raw": str(-32768 * 100),  # -100/d -> 10 days left
                },
                "trade": {
                    "available": True,
                    "contracts": [
                        {"id": 9001, "resource": "steel", "seller_tag": "SWE"},
                    ],
                    "offers": [
                        {"id": 1001, "resource": "steel", "seller_tag": "SWE", "suggested_units": 8, "factory_cost_for_suggestion": 1},
                        {"id": 1002, "resource": "tungsten", "seller_tag": "POR", "suggested_units": 8, "factory_cost_for_suggestion": 1},
                        {"id": 1003, "resource": "chromium", "seller_tag": "TUR", "suggested_units": 8, "factory_cost_for_suggestion": 1},
                        {"id": 1004, "resource": "aluminium", "seller_tag": "HUN", "suggested_units": 8, "factory_cost_for_suggestion": 1},
                        {"id": 1005, "resource": "coal", "seller_tag": "POL", "suggested_units": 8, "factory_cost_for_suggestion": 1},
                        {"id": 1006, "resource": "oil", "seller_tag": "ROM", "suggested_units": 8, "factory_cost_for_suggestion": 1},
                        {"id": 1007, "resource": "rubber", "seller_tag": "INS", "suggested_units": 8, "factory_cost_for_suggestion": 1},
                    ],
                },
            },
            "inventory": {
                "available": True,
                "entries": [],
                "shortages": {
                    "available": True,
                    "entries": [
                        {
                            "archetype": "infantry_equipment",
                            "stockpile_raw": "0",
                            "need_raw": "600000000",
                            "balance_raw": "-600000000",
                            "deficit_raw": "600000000",
                            "daily_production_raw": "2000000",
                            "daily_balance_raw": "-1000000",
                        },
                    ],
                },
            },
            "politics": {
                "available": True,
                "political_power_raw": 5000000,
                "fixed_scale": 100000,
                "doctrines": {
                    "available": True,
                    "grand_candidates": [{"id": 1, "track_id": 1, "key": "mobile_warfare", "cost": 100, "can_unlock": True}],
                    "sub_candidates": [
                        {"action_id": 11, "track_id": 1, "slot": 0, "key": "sub_a", "cost": 100, "can_unlock": True},
                        {"action_id": 12, "track_id": 1, "slot": 1, "key": "sub_b", "cost": 100, "can_unlock": True},
                    ],
                },
                "peace": {"available": True, "pending": True, "round": 1, "score": 450, "options": [{"index": 0, "state": 85}]},
                "diplomacy": {
                    "available": True,
                    "targets": [{"country_id": 6, "tag": "POL", "at_war": True}],
                    "war_opponents": [{"country_id": 6, "tag": "POL"}],
                },
            },
            "events": {
                "available": True,
                "pending_count": 0,
                "events": [],
                "popups": [
                    {"id": 501, "kind": "CDiplomacyPopup", "title": "Call to Arms", "can_accept": True, "sender_tag": "ITA"},
                    {"id": 502, "kind": "CInfoPopup", "title": "Info Notice"},
                ],
            },
            "military": {
                "war_context": {"at_war": True, "opponents": [{"country_id": 6, "tag": "POL"}]},
                "units": [
                    {
                        "id": "u1",
                        "province": 10,
                        "destination": 0,
                        "combat": {"memberships": 0},
                        "logistics": {
                            "available": True,
                            "supply": {"native_status_ratio_raw": 40000},
                            "attrition": {"available": True, "native_current_ratio_raw": 8000},
                        },
                    }
                ],
                "armies": {"available": True, "targets": []},
                "air": {
                    "available": True,
                    "wings": [
                        {"id": "w1", "training": False, "assigned_region": 0, "mission_mask": 0},
                        {"id": "w2", "training": False, "assigned_region": 7, "mission_mask": 1},
                    ],
                },
                "navy": {
                    "available": True,
                    "fleets": [
                        {"id": "f1", "regions": [], "task_forces": [{"id": "tf1", "mission_type": 0}]},
                        {"id": "f2", "regions": [18], "task_forces": [{"id": "tf2", "mission_type": 1}]},
                    ],
                },
                "supply_nodes": {
                    "available": True,
                    "nodes": [
                        {"province": 10, "motorization_level": 0, "can_set_motorization": True},
                        {"province": 11, "motorization_level": 2, "can_set_motorization": True},
                    ],
                },
            },
            "interruption": {"code": "EVENT_REQUIRED", "reason_mask": 4},
        }

        dig = sd.build_digest(state, slim=True)
        alerts = dig["alerts"]

        # P0-1: events.accept_popup in alerts & wait blocker diagnosis
        self.assertIn("diplomatic_popups_actionable", alerts)
        self.assertIn("events.accept_popup", alerts["diplomatic_popups_actionable"]["hint"])
        diag = mcp_server.Hoi4McpRuntime._diagnose_wait_blockers(state, [])
        self.assertEqual([p["id"] for p in diag["acceptable_popups"]], [501])
        self.assertTrue(any("events.accept_popup" in h for h in diag["unblock_hints"]))
        self.assertTrue(any("dismiss_non_decision_popups" in h for h in diag["unblock_hints"]))

        # P0-2: trade top_offers prioritizes rubber deficit + trade_import_opportunity + surplus_trade_contracts
        top_offers = dig["domains"]["production"]["trade"]["top_offers"]
        self.assertEqual(top_offers[0]["resource"], "rubber")
        self.assertEqual(top_offers[0]["id"], 1007)
        self.assertIn("trade_import_opportunity", alerts)
        self.assertIn("trade.import(1007, 8)", alerts["trade_import_opportunity"]["hint"])
        self.assertIn("surplus_trade_contracts", alerts)
        self.assertEqual(alerts["surplus_trade_contracts"]["contracts"][0]["id"], 9001)

        # P0-3: wartime idle air & navy alerts + briefing active counts
        self.assertEqual(alerts["idle_air_wings"]["idle_count"], 1)
        self.assertEqual(alerts["idle_navy_fleets"]["idle_count"], 1)

        # P0-4: supply hub motorization opportunity on low supply / high attrition
        self.assertIn("supply_motorization_opportunity", alerts)
        self.assertEqual(alerts["supply_motorization_opportunity"]["upgradeable_hubs"][0]["province"], 10)
        self.assertEqual(alerts["supply_motorization_opportunity"]["high_attrition_units"], 1)

        # P0-5: low fuel warning + briefing fuel fields
        self.assertIn("low_fuel_warning", alerts)
        self.assertEqual(alerts["low_fuel_warning"]["est_days_remaining"], 10)
        brief = briefing.build_briefing(state)
        self.assertEqual(brief["sections"]["industry"]["fuel_pct"], 15.0)
        self.assertEqual(brief["sections"]["industry"]["fuel_net_day"], -100.0)
        self.assertEqual(brief["sections"]["military"]["air_active_wings"], 1)
        self.assertEqual(brief["sections"]["military"]["navy_active_fleets"], 1)

        # P0-6: peace conference guide + decision_feedback PEACE_REQUIRED
        self.assertTrue(alerts["peace_conference_pending"])
        self.assertEqual(alerts["peace_conference_guide"]["round"], 1)
        fb_peace = df.build_rejection_feedback(state, {"operation": "time.wait"}, "PEACE_REQUIRED")
        self.assertIn("peace.select_take_state", fb_peace["hint"])

        # P1-7: hoi4_macro shortcuts in commander/army-group feedback
        fb_grp = df.build_rejection_feedback(state, {"operation": "time.wait"}, "ARMY_GROUP_REQUIRED_BLOCKS_TIME_WAIT")
        self.assertIn("organize_command_hierarchy", fb_grp["hint"])
        fb_cmd = df.build_rejection_feedback(state, {"operation": "time.wait"}, "UNASSIGNED_COMMANDER_BLOCKS_TIME_WAIT")
        self.assertIn("organize_command_hierarchy", fb_cmd["hint"])

        # P1-8: unlockable doctrines alert + focus completed_count/recent_completed in slim
        self.assertEqual(alerts["doctrines_unlockable"]["unlockable_grand"], 1)
        self.assertEqual(alerts["doctrines_unlockable"]["unlockable_sub"], 2)
        self.assertEqual(dig["domains"]["focus"]["completed_count"], 3)
        self.assertEqual(dig["domains"]["focus"]["recent_completed"][-1], "GER_autarky")

        # P1-9: severe equipment deficit hint + TERRITORY_LOST fallback_create hint
        self.assertIn("severe_equipment_deficit_hint", alerts)
        self.assertIn("unit_change_template", alerts["severe_equipment_deficit_hint"])
        self.assertIn("construction.cancel", alerts["severe_equipment_deficit_hint"])
        fb_terr = df.build_rejection_feedback(state, {"operation": "time.wait"}, "TERRITORY_LOST_FRONTLINE_REVIEW_REQUIRED")
        self.assertIn("fallback_create", fb_terr["hint"])

        # P1-10: construction 11-building hint
        self.assertIn("synthetic_refinery", dig["domains"]["construction"]["building_hint"])
        self.assertIn("construction.cancel", dig["domains"]["construction"]["building_hint"])

    def test_guard_mode_advisory_vs_guided_pre_wait_gates_and_advisories(self):
        # 1. Mode normalization and legacy compatibility resolution.
        self.assertEqual(episode.VALID_GUARD_MODES, ("advisory", "guided"))
        self.assertEqual(episode.normalize_guard_mode(" GUIDED "), "guided")
        self.assertEqual(episode.normalize_guard_mode("invalid", default="advisory"), "advisory")
        self.assertEqual(episode.effective_guard_mode({}), "advisory")
        self.assertEqual(episode.effective_guard_mode({"enforce_setup_alerts": True}), "guided")
        self.assertEqual(episode.effective_guard_mode({"strategic_plan": {"gates_enabled": True}}), "guided")
        self.assertEqual(
            episode.effective_guard_mode({"guard_mode": "advisory", "enforce_setup_alerts": True, "strategic_plan": {"gates_enabled": True}}),
            "advisory",
        )
        self.assertEqual(episode.effective_guard_mode({"guard_mode": "guided"}), "guided")

        # 2. Build a rich wartime state hitting every strategic alert/condition at once.
        state = _planned_live_state()
        state["enforce_setup_alerts"] = True
        state["guard_mode"] = "advisory"
        state["research"]["time_wait"] = {"capability_catalog_version": 1, "max_hours": 720, "supported_actions": ["time.wait"]}
        state["snapshot"]["capabilities"]["actions"] = {
            "available": True,
            "allowed": [
                "time.wait", "construction.queue", "production.assign",
                "military.army_create_all", "military.army_assign", "military.army_group_create",
                "military.army_group_assign", "military.army_leader_options", "military.army_leader_assign",
                "military.frontline_options", "military.frontline_create", "military.plan_assign",
                "diplomacy.call_ally",
            ],
        }
        state["construction"].update({
            "available": True, "available_civilian_factories": 3, "civilian_type": 20013, "queue": [],
            "locations": [{"id": 42, "can_queue_civilian": True, "can_queue_military": False}],
        })
        state["production"].update({"available": True, "available_military_factories": 0})
        state["politics"]["diplomacy"] = {
            "available": True,
            "supported_actions": ["diplomacy.call_ally"],
            "targets": [{"country_id": 10, "tag": "JAP", "at_war": True}, {"country_id": 20, "tag": "GXC"}, {"country_id": 30, "tag": "XIC"}],
            "callable_allies": [{"ally_country_id": 20, "ally_tag": "GXC", "enemy_country_id": 10, "enemy_tag": "JAP"}],
        }
        state["map"] = {
            "available": True, "own_country_id": 1, "own_tag": "CHI",
            "provinces": [
                {"id": 100, "s": 1, "c": 1, "e": [[200], [300]]},
                {"id": 101, "s": 1, "c": 1, "e": [[300]]},
                {"id": 200, "s": 2, "c": 10, "e": [[100]]},
                {"id": 300, "s": 3, "c": 30, "e": [[101]]},
            ],
        }
        state["military"]["war_context"] = {"at_war": True}
        state["military"]["unassigned_unit_count"] = 2
        state["military"]["units"] = [
            {"id": "u1", "province": 100, "destination": 0, "action": {"code": 1}, "combat": {"memberships": 0}, "exercise": {"army": {"id": "a1"}}},
            {"id": "u2", "province": 101, "destination": 0, "action": {"code": 1}, "combat": {"memberships": 0}, "exercise": {"army": {"id": "a2"}}},
            {"id": "u3", "province": 101, "destination": 0, "action": {"code": 1}, "combat": {"memberships": 0}, "exercise": {"army": {"id": "a2"}}},
        ]
        state["military"]["commanders"] = {
            "available": True,
            "targets": [
                {"index": 1, "leader": {"id": "gen1", "rank_code": 1, "max_divisions": 24, "can_promote": False, "assigned_army_ref": "a1"}},
                {"index": 2, "leader": {"id": "gen2", "rank_code": 1, "max_divisions": 24, "can_promote": True, "assigned_army_ref": "0000000000000000"}},
                {"index": 3, "leader": {"id": "fm1", "rank_code": 0, "max_divisions": 24, "max_armies": 5, "assigned_army_ref": "0000000000000000"}},
            ],
        }
        state["military"]["armies"] = {
            "available": True, "capability_catalog_version": 1, "catalog_complete": True,
            "supported_actions": ["military.army_create_all", "military.army_assign", "military.army_group_create", "military.army_leader_options", "military.army_leader_assign", "military.plan_assign", "military.frontline_create"],
            "targets": [
                {
                    "index": 1, "id": "a1", "members": ["u1"], "eligible": True, "can_receive_unit": True,
                    "leader_ref": "gen1", "parent_army_group_index": 0,
                    "training": {"all_members_owned_flat": True, "enabled": False},
                    "frontline_roots": {"orders": [{"id": 50, "provinces": [101]}]},
                    "battle_plan_tree": {"available": True, "orders": [{"id": 50, "native_type": 2, "auxiliary": False, "provinces": [101], "assigned_units": []}]},
                },
                {
                    "index": 2, "id": "a2", "members": ["u2", "u3"], "eligible": True, "can_receive_unit": True,
                    "leader_ref": "0000000000000000", "parent_army_group_index": 0,
                    "training": {"all_members_owned_flat": True, "enabled": False},
                    "frontline_roots": {"orders": []},
                    "battle_plan_tree": {"available": True, "orders": []},
                },
            ],
        }
        state["military"]["army_groups"] = {"available": True, "targets": []}
        state["strategic_plan"]["territory"] = {"pending_review": True, "lost": [{"province": 100}]}
        state["strategic_plan"]["briefing"] = {"unread": True, "last_period": "1936-01-01"}

        # Advisory mode: time.wait passes freely! All soft strategic issues are non-blocking advisories.
        self.assertEqual(episode.collect_blocking_pre_wait_gates(state), [])
        episode.validate_decision(state, _wait_decision(state))
        notes = episode.collect_advisory_pre_wait_notes(state)
        note_codes = {n["code"] for n in notes}
        for expected_code in (
            "CALLABLE_ALLIES_NOT_CALLED",
            "NEUTRAL_FRONTLINE",
            "UNRESOLVED_SETUP_ALERTS",
            "UNASSIGNED_COMMANDER",
            "TERRITORY_LOST_FRONTLINE_REVIEW",
            "ARMY_GROUP_REQUIRED",
            "UNASSIGNED_FRONTLINE_WHILE_WAR_SECTOR_UNCOVERED",
            "DIVISIONS_WITHOUT_ORDERS",
            "DEFENSE_STATE_PLAN_REQUIRED",
            "BRIEFING_UNREAD",
        ):
            self.assertIn(expected_code, note_codes)
        self.assertTrue(all(n["advisory"] is True and n["blocking"] is False for n in notes))

        # Advisory mode also lifts soft-guard rails on army_create_all / frontline_create.
        w_id = state["snapshot"]["world"]["incarnation"]
        a_rev = state["snapshot"]["action_revision"]
        episode.validate_decision(state, {"operation": "military.army_create_all", "parameter": 0, "secondary": 0, "world": w_id, "action_revision": a_rev})

        # Event gate and capitulation STILL block in advisory mode (unless ignore_event_gate=True).
        state["events"] = {"available": True, "complete": True, "events": [{"id": 77, "title": "Choice", "options": [{"index": 0, "can_select": True}]}]}
        with self.assertRaisesRegex(ValueError, "EVENT_CHOICE_REQUIRED_BEFORE_WAIT"):
            episode.validate_decision(state, _wait_decision(state))
        state["ignore_event_gate"] = True
        episode.validate_decision(state, _wait_decision(state))
        del state["ignore_event_gate"]
        state["events"]["events"] = []

        cap_state = copy.deepcopy(state)
        cap_state["country_defeated"] = {"reason": "CAPITULATED"}
        with self.assertRaisesRegex(ValueError, "COUNTRY_CAPITULATED"):
            episode.validate_decision(cap_state, _wait_decision(cap_state))

        # Guided mode: blocks guided gates, NEVER blocks CALLABLE_ALLIES or NEUTRAL_FRONTLINE.
        guided = copy.deepcopy(state)
        guided["guard_mode"] = "guided"
        guided_gates = [g["code"] for g in episode.collect_blocking_pre_wait_gates(guided)]
        self.assertIn("UNRESOLVED_SETUP_ALERTS_BLOCK_TIME_WAIT", guided_gates)
        self.assertIn("BRIEFING_UNREAD_BLOCKS_TIME_WAIT", guided_gates)
        self.assertNotIn("CALLABLE_ALLIES_NOT_CALLED_BLOCKS_TIME_WAIT", guided_gates)
        self.assertNotIn("NEUTRAL_FRONTLINE_BLOCKS_TIME_WAIT", guided_gates)
        guided_notes = [n["code"] for n in episode.collect_advisory_pre_wait_notes(guided)]
        self.assertEqual(set(guided_notes), {"CALLABLE_ALLIES_NOT_CALLED", "NEUTRAL_FRONTLINE"})

    def test_prewar_offensive_planning_and_neutral_plan_enable_modes(self):
        state = _planned_live_state()
        state["guard_mode"] = "advisory"
        state["snapshot"]["session"] = {"id": "s1"}
        w_id = state["snapshot"]["world"]["incarnation"]
        a_rev = state["snapshot"]["action_revision"]
        state["snapshot"]["capabilities"]["actions"] = {
            "available": True,
            "allowed": [
                "military.offensive_create",
                "military.offensive_create_selected",
                "military.plan_enable",
            ],
        }
        state["military"]["war_context"] = {"at_war": True}
        state["politics"]["diplomacy"] = {
            "available": True,
            "targets": [
                {"country_id": 10, "tag": "JAP", "at_war": True},
                {"country_id": 12, "tag": "SOV", "at_war": False},
            ],
        }
        state["military"]["armies"] = {
            "available": True,
            "catalog_complete": True,
            "capability_catalog_version": 1,
            "supported_actions": [
                "military.offensive_create",
                "military.offensive_create_selected",
                "military.plan_enable",
            ],
            "targets": [
                {
                    "index": 1,
                    "id": "a1",
                    "members": ["00000000000000a1", "00000000000000a2"],
                    "training": {"enabled": False, "all_members_owned_flat": True},
                    "frontline_roots": {"orders": [{"id": 7, "execution_enabled": False}]},
                    "battle_plan_tree": {
                        "available": True,
                        "orders": [
                            {"id": 7, "native_type": 2, "auxiliary": False, "execution_enabled": False, "provinces": [100], "children": [8]},
                            {"id": 8, "native_type": 1, "auxiliary": False, "execution_enabled": False, "provinces": [200], "children": []},
                        ],
                    },
                }
            ],
        }
        state["offensive_options"] = {
            "army_id": "a1",
            "army_index": 1,
            "context": {"session": {"id": "s1"}, "world": {"incarnation": w_id}, "action_revision": a_rev},
            "options": [
                {
                    "index": 1,
                    "province": 200,
                    "controller": 12,
                    "controller_tag": "SOV",
                    "at_war_with_controller": False,
                    "public_context": {"state_name": "Vladivostok"},
                }
            ],
        }

        off_create = {"operation": "military.offensive_create", "parameter": 1, "secondary": 1, "world": w_id, "action_revision": a_rev}
        off_sel = {
            "operation": "military.offensive_create_selected",
            "parameter": 1,
            "secondary": 1,
            "selected_units": ["00000000000000a1"],
            "world": w_id,
            "action_revision": a_rev,
        }
        plan_en = {"operation": "military.plan_enable", "parameter": 1, "secondary": 7, "world": w_id, "action_revision": a_rev}

        # Creating a stopped offensive arrow against a non-war target is ALWAYS allowed (even in guided mode!)
        # to accumulate pre-war Planning Bonus, and emits a non-blocking advisory note.
        for mode in ("advisory", "guided"):
            st_mode = copy.deepcopy(state)
            st_mode["guard_mode"] = mode
            episode.validate_decision(st_mode, off_create)
            episode.validate_decision(st_mode, off_sel)
            adv_c = episode.evaluate_offensive_target_advisory(st_mode, off_create)
            self.assertEqual(adv_c["code"], "PREWAR_OFFENSIVE_PLANNING_ARROW")
            self.assertTrue(adv_c["advisory"])
            self.assertFalse(adv_c["blocking"])

        # military.plan_enable on a neutral target while at war: allowed in advisory (with note), blocked in guided.
        episode.validate_decision(state, plan_en)
        adv_en = episode.evaluate_offensive_target_advisory(state, plan_en)
        self.assertEqual(adv_en["code"], "OFFENSIVE_TARGET_NOT_AT_WAR")
        self.assertTrue(adv_en["advisory"])
        self.assertFalse(adv_en["blocking"])

        guided_st = copy.deepcopy(state)
        guided_st["guard_mode"] = "guided"
        with self.assertRaisesRegex(ValueError, "OFFENSIVE_TARGET_NOT_AT_WAR"):
            episode.validate_decision(guided_st, plan_en)


if __name__ == "__main__":
    unittest.main()

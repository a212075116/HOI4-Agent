import sys,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/"tools"))
import episode
class EpisodeTests(unittest.TestCase):
    def state(self):return {"snapshot":{"session":1,"world":{"incarnation":1},"action_revision":2}}
    def decision(self):return dict(operation="focus.select",parameter=1,world=1,action_revision=2)
    def test_stale(self):
        d=self.decision();d["world"]=2
        with self.assertRaisesRegex(ValueError,"CONTEXT_MISMATCH"):episode.apply_decision(None,1,self.state(),d)
    def test_arbitrary(self):
        d=self.decision();d["operation"]="console"
        with self.assertRaisesRegex(ValueError,"UNSUPPORTED"):episode.apply_decision(None,1,self.state(),d)
    def test_unknown(self):
        d=self.decision();d["address"]=1
        with self.assertRaisesRegex(ValueError,"UNKNOWN"):episode.apply_decision(None,1,self.state(),d)
    def test_budget(self):
        d=self.decision();d.update(operation="time.advance",parameter=25)
        with self.assertRaisesRegex(ValueError,"TIME_ADVANCE_HOURS_OUT_OF_RANGE"):episode.apply_decision(None,1,self.state(),d)
    def test_unpaused(self):
        with patch.object(episode,"observe",return_value={"time":{"paused":False}}):
            with self.assertRaisesRegex(ValueError,"WORLD_NOT_LOADED_OR_IN_MAIN_MENU"):episode.capture(None,1)
        with patch.object(episode,"observe",return_value={"world":{"incarnation":1},"time":{"paused":False}}):
            with self.assertRaisesRegex(ValueError,"PAUSED"):episode.capture(None,1)
    def test_version_changes(self):
        s=dict(time={"paused":True},session=1,world=1,action_revision=2);t=dict(s,action_revision=3)
        def reply(h,p,q):return dict(code="OK",**{q.split(".")[0]:{}})
        with patch.object(episode,"observe",side_effect=[s,t]),patch.object(episode,"act",side_effect=reply):
            with self.assertRaisesRegex(ValueError,"CHANGED"):episode._capture_once(None,1)
    def test_read_retry_only(self):
        with patch.object(episode,"_capture_once",side_effect=[ValueError("OBSERVATION_CONTEXT_CHANGED"),self.state()]),patch.object(episode.time,"sleep"):
            self.assertEqual(episode.capture(None,1)["capture_attempts"],2)
    def test_world_change_no_resend(self):
        after=self.state();after["snapshot"]["world"]={"incarnation":2}
        with patch.object(episode,"act",return_value={"code":"OK"}) as call,patch.object(episode,"capture",return_value=after):
            with self.assertRaisesRegex(ValueError,"DO_NOT_RETRY"):episode.apply_decision(None,1,self.state(),self.decision())
            self.assertEqual(call.call_count,1)
    def test_optional_inventory_is_not_fabricated(self):
        snap=dict(time={"paused":True},session=1,world=1,action_revision=2,capabilities={})
        def reply(h,p,q):return dict(code="OK",**{q.split(".")[0]:{}})
        with patch.object(episode,"observe",return_value=snap),patch.object(episode,"act",side_effect=reply) as call:
            state=episode.capture(None,1);self.assertFalse(state["inventory"]["available"]);self.assertNotIn("entries",state["inventory"]);self.assertEqual(call.call_count,5)
    def test_inventory_query_when_available(self):
        snap=dict(time={"paused":True},session=1,world=1,action_revision=2,capabilities={"inventory":{"available":True}})
        def reply(h,p,q):return dict(code="OK",**{q.split(".")[0]:{}})
        with patch.object(episode,"observe",return_value=snap),patch.object(episode,"act",side_effect=reply) as call:
            state=episode.capture(None,1);self.assertIn("inventory",state);self.assertEqual(call.call_count,6)
    def test_campaign_save_slot_contract(self):
        decision=self.decision();decision.update(operation="campaign.save",parameter=1,secondary=0)
        self.assertEqual(episode.validate_decision(self.state(),decision),("campaign.save",1,0))
        for value in (0,9,True,"1"):
            with self.assertRaises(ValueError):episode.validate_decision(self.state(),dict(decision,parameter=value))
        with self.assertRaises(ValueError):episode.validate_decision(self.state(),dict(decision,secondary=1))

    def test_load_transition_requires_native_receipt(self):
        before=dict(session=1,world={"incarnation":1},state={"date":{"raw":120}})
        after=dict(session=1,world={"incarnation":2},state={"date":{"raw":100}},time={"paused":True},action_revision=9)
        receipt=dict(request_id="x",status="completed",code="OK",world=2,paused=True,before_raw=120,after_raw=100,action_revision=9)
        self.assertEqual(episode.validate_load_transition(before,after,receipt)["after_world"],2)
        for key,value in [("world",3),("paused",False),("code","TIMEOUT"),("before_raw",121),("after_raw",101),("action_revision",10)]:
            with self.assertRaises(ValueError):episode.validate_load_transition(before,after,dict(receipt,**{key:value}))
        with self.assertRaises(ValueError):episode.validate_load_transition(before,dict(after,session=2),receipt)
        missing=dict(receipt);missing.pop("action_revision")
        with self.assertRaises(ValueError):episode.validate_load_transition(before,after,missing)

    def test_cancel_unit_only_parameters(self):
        decision=self.decision();decision.update(operation="military.cancel",parameter=0,secondary=0,unit="0000071000000033")
        self.assertEqual(episode.validate_decision(self.state(),decision),("military.cancel",0,0))
        with self.assertRaises(ValueError):episode.validate_decision(self.state(),dict(decision,secondary=2072))
        with self.assertRaises(ValueError):episode.validate_decision(self.state(),dict(decision,parameter=1))

    def test_project_snapshot_capabilities_restricted_1194(self):
        state = {
            "snapshot": {
                "mode": "singleplayer",
                "time": {"paused": True},
                "capabilities": {
                    "actions": {"available": True, "allowed": ["time.advance", "time.wait", "research.start", "trade.import", "politics.appoint_advisor"]},
                    "research": {"start_available": True},
                    "training": {"available": True, "start_available": True, "deploy_available": True},
                    "military": {"exercise_available": True, "full_unit_id_actions": True},
                    "native_groups": {"bridge": False, "diag": True},
                },
            },
            "research": {"replacement_available": True, "time_wait": {"available": True, "supported_actions": ["time.wait"]}},
            "military": {
                "armies": {"available": True, "supported_actions": ["military.frontline_options", "military.offensive_options"]},
                "ordinary_orders": {"available": True, "supported_actions": ["military.order_options"]},
                "supply_nodes": {"available": True, "supported_actions": ["supply.set_motorization"]},
                "air": {"available": True, "supported_actions": ["air.training"]},
                "navy": {"available": True, "supported_actions": ["navy.return_home"]},
            },
            "politics": {
                "decisions": {"available": True, "supported_actions": ["decisions.describe", "decisions.select"]},
                "diplomacy": {"available": True, "supported_actions": ["diplomacy.justification_options", "diplomacy.justify_state", "diplomacy.declaration_options", "diplomacy.declare_war", "diplomacy.request_military_access"]},
                "peace": {"available": True, "pending": False, "supported_actions": ["peace.select_take_state", "peace.submit"]},
            },
        }
        episode.project_snapshot_capabilities(state)
        allowed = state["snapshot"]["capabilities"]["actions"]["allowed"]
        for expected in ("time.wait", "trade.import", "supply.set_motorization", "air.training", "navy.return_home", "politics.appoint_advisor", "research.replace", "military.frontline_options", "military.order_options", "military.train", "military.deploy", "military.army_create", "military.exercise", "decisions.describe", "diplomacy.justify_state", "diplomacy.declare_war"):
            self.assertIn(expected, allowed)
        for blocked in ("time.advance", "diplomacy.request_military_access", "peace.select_take_state"):
            self.assertNotIn(blocked, allowed)
        state["politics"]["peace"]["pending"] = True
        episode.project_snapshot_capabilities(state)
        self.assertIn("peace.select_take_state", state["snapshot"]["capabilities"]["actions"]["allowed"])

    def test_production_assign_and_construction_queue_validation(self):
        state = self.state()
        state["production"] = {
            "available_military_factories": 3,
            "lines": [
                {"line": 0, "equipment": "infantry_equipment_1", "requested_factories": 10},
                {"line": 2, "equipment": "artillery_equipment_1", "requested_factories": 2},
            ],
        }
        state["construction"] = {
            "civilian_type": 20013,
            "military_type": 20002,
            "queue": [{"location": 64, "type": 20013}],
            "locations": [
                {"id": 64, "can_queue_civilian": True, "can_queue_military": True},
                {"id": 65, "can_queue_civilian": True, "can_queue_military": False},
            ],
        }
        base = self.decision()
        self.assertEqual(episode.validate_decision(state, dict(base, operation="production.assign", parameter=0, secondary=12)), ("production.assign", 0, 12))
        self.assertEqual(episode.validate_decision(state, dict(base, operation="production.assign", parameter=0, secondary=5)), ("production.assign", 0, 5))
        with self.assertRaisesRegex(ValueError, "PRODUCTION_ASSIGN_LINE_NOT_FOUND"):
            episode.validate_decision(state, dict(base, operation="production.assign", parameter=8, secondary=3))
        with self.assertRaisesRegex(ValueError, "PRODUCTION_ASSIGN_INSUFFICIENT_FACTORIES"):
            episode.validate_decision(state, dict(base, operation="production.assign", parameter=2, secondary=6))
        with self.assertRaisesRegex(ValueError, "PRODUCTION_ASSIGN_PARAMETERS_INVALID"):
            episode.validate_decision(state, dict(base, operation="production.assign", parameter=0, secondary=151))

        self.assertEqual(episode.validate_decision(state, dict(base, operation="construction.queue", parameter=65, secondary=20013)), ("construction.queue", 65, 20013))
        with self.assertRaisesRegex(ValueError, "CONSTRUCTION_QUEUE_INVALID_TYPE"):
            episode.validate_decision(state, dict(base, operation="construction.queue", parameter=65, secondary=99999))
        for param, sec in ((64, 20013), (65, 20002), (999, 20013)):
            with self.assertRaisesRegex(ValueError, "CONSTRUCTION_QUEUE_LOCATION_NOT_ELIGIBLE"):
                episode.validate_decision(state, dict(base, operation="construction.queue", parameter=param, secondary=sec))

    def test_snapshot_stale_transient_recovers_while_persistent_raises(self):
        with patch.object(episode,"_capture_once",side_effect=[ValueError("SNAPSHOT_STALE"),ValueError("SNAPSHOT_STALE"),self.state()]),patch.object(episode.time,"sleep"):
            self.assertEqual(episode.capture(None,1)["capture_attempts"],3)
        with patch.object(episode,"_capture_once",side_effect=ValueError("SNAPSHOT_STALE")),patch.object(episode.time,"sleep") as slp:
            with self.assertRaisesRegex(ValueError,"SNAPSHOT_STALE"):episode.capture(None,1)
            self.assertEqual(slp.call_count,59)

    def test_research_start_rejects_xor_and_completed_threshold(self):
        state = self.state()
        state["research"] = {
            "catalog_complete": True,
            "slots": [
                {
                    "slot": 0,
                    "technology_id": 345,
                    "technology": "concentrated_industry",
                    "decision_info": {"requirements": {"mutually_exclusive_peers": [{"id": 350, "name": "dispersed_industry"}]}},
                },
                {"slot": 1, "technology_id": 0, "technology": ""},
            ],
            "candidates": [
                {"id": 350, "name": "dispersed_industry", "native_start_check_passed": True, "decision_info": {"requirements": {"xor_blocked": False}}},
                {"id": 351, "name": "saturated_tech", "native_start_check_passed": True, "decision_info": {"completion_threshold_reached": True}},
                {"id": 352, "name": "valid_tech", "native_start_check_passed": True, "decision_info": {"completion_threshold_reached": False, "requirements": {"xor_blocked": False}}},
            ],
        }
        base = self.decision()
        self.assertEqual(episode.validate_decision(state, dict(base, operation="research.start", parameter=1, secondary=352)), ("research.start", 1, 352))
        with self.assertRaisesRegex(ValueError, "RESEARCH_START_SLOT_OR_TECH_INELIGIBLE"):
            episode.validate_decision(state, dict(base, operation="research.start", parameter=0, secondary=352))
        for bad_id in (350, 351, 999):
            with self.assertRaisesRegex(ValueError, "RESEARCH_START_CANDIDATE_NOT_ELIGIBLE"):
                episode.validate_decision(state, dict(base, operation="research.start", parameter=1, secondary=bad_id))

    def test_handoff(self):
        with patch.object(episode,"act",return_value={"code":"OK"}) as call,patch.object(episode,"capture",return_value=self.state()):
            self.assertEqual(episode.apply_decision(None,1,self.state(),self.decision())["receipt"]["code"],"OK")
            self.assertEqual(call.call_args.args[2],"focus.select")

    def test_research_close_screen_and_dismiss_popup_contract(self):
        state = self.state()
        state["snapshot"]["mode"] = "singleplayer"
        state["snapshot"]["time"] = {"paused": True}
        state["snapshot"]["capabilities"] = {
            "actions": {"available": True, "allowed": ["research.start"]},
            "research": {"available": True, "start_available": True},
            "events": {"available": True, "choose_available": True},
        }
        state["research"] = {"tech_screen_open": True, "close_screen_available": True}
        state["events"] = {
            "available": True,
            "popups_available": True,
            "dismiss_popup_available": True,
            "popups": [{"index": 0, "id": 123456, "source": "popup_window", "kind": "CFocusFinishedPopUpWindow", "title": "Rhineland", "description": "Done"}],
        }
        episode.project_snapshot_capabilities(state)
        allowed = state["snapshot"]["capabilities"]["actions"]["allowed"]
        self.assertIn("research.close_screen", allowed)
        self.assertIn("events.dismiss_popup", allowed)
        self.assertEqual(
            episode.validate_decision(state, dict(self.decision(), operation="research.close_screen", parameter=0, secondary=0)),
            ("research.close_screen", 0, 0),
        )
        self.assertEqual(
            episode.validate_decision(state, dict(self.decision(), operation="events.dismiss_popup", parameter=123456, secondary=0)),
            ("events.dismiss_popup", 123456, 0),
        )
        with self.assertRaisesRegex(ValueError, "POPUP_NOT_FOUND_OR_UNAVAILABLE"):
            episode.validate_decision(state, dict(self.decision(), operation="events.dismiss_popup", parameter=999999, secondary=0))
        with self.assertRaisesRegex(ValueError, "POPUP_NOT_FOUND_OR_UNAVAILABLE"):
            episode.validate_decision(state, dict(self.decision(), operation="events.dismiss_popup", parameter=123456, secondary=1))
        state["research"]["tech_screen_open"] = False
        episode.project_snapshot_capabilities(state)
        self.assertNotIn("research.close_screen", state["snapshot"]["capabilities"]["actions"]["allowed"])
        with self.assertRaisesRegex(ValueError, "RESEARCH_SCREEN_NOT_OPEN_OR_UNAVAILABLE"):
            episode.validate_decision(state, dict(self.decision(), operation="research.close_screen", parameter=0, secondary=0))

    def test_research_assign_scientist_contract(self):
        state = self.state()
        state["snapshot"]["mode"] = "singleplayer"
        state["snapshot"]["time"] = {"paused": True}
        state["snapshot"]["capabilities"] = {
            "actions": {"available": True, "allowed": ["research.start"]},
            "research": {"available": True, "start_available": True},
        }
        state["research"] = {
            "special_projects": {
                "available": True,
                "facility_count": 2,
                "facilities": [
                    {"id": 1, "building": "air_facility", "state_id": 51, "specializations": ["specialization_air"], "has_active_project": False, "assigned_scientist_id": 0, "assigned_scientist_key": ""},
                    {"id": 2, "building": "land_facility", "state_id": 64, "specializations": ["specialization_land"], "has_active_project": True, "assigned_scientist_id": 2, "assigned_scientist_key": "GER_sci_busy"},
                ],
                "scientist_count": 2,
                "scientists": [
                    {"id": 1, "key": "GER_wernher", "name": "Wernher", "assigned": False, "available": True, "specializations": [{"key": "specialization_air", "level": 3}], "traits": []},
                    {"id": 2, "key": "GER_sci_busy", "name": "Busy", "assigned": True, "available": True, "specializations": [{"key": "specialization_land", "level": 2}], "traits": []},
                ],
            }
        }
        episode.project_snapshot_capabilities(state)
        self.assertIn("research.assign_scientist", state["snapshot"]["capabilities"]["actions"]["allowed"])
        self.assertEqual(
            episode.validate_decision(state, dict(self.decision(), operation="research.assign_scientist", parameter=1, secondary=1)),
            ("research.assign_scientist", 1, 1),
        )
        with self.assertRaisesRegex(ValueError, "RESEARCH_SCIENTIST_ASSIGNMENT_NOT_ELIGIBLE"):
            episode.validate_decision(state, dict(self.decision(), operation="research.assign_scientist", parameter=2, secondary=1))
        with self.assertRaisesRegex(ValueError, "RESEARCH_SCIENTIST_ASSIGNMENT_NOT_ELIGIBLE"):
            episode.validate_decision(state, dict(self.decision(), operation="research.assign_scientist", parameter=1, secondary=2))
        with self.assertRaisesRegex(ValueError, "RESEARCH_SCIENTIST_ASSIGNMENT_NOT_ELIGIBLE"):
            episode.validate_decision(state, dict(self.decision(), operation="research.assign_scientist", parameter=1, secondary=0))

    def test_select_idea_and_officer_corps_doctrine_contract(self):
        state = self.state()
        state["snapshot"]["mode"] = "singleplayer"
        state["snapshot"]["time"] = {"paused": True}
        state["snapshot"]["capabilities"] = {
            "actions": {"available": True, "allowed": []},
            "politics": {"available": True},
        }
        state["politics"] = {
            "ideas_available": True,
            "ideas": [
                {"id": 191, "key": "porsche", "group": "tank_manufacturer", "can_select": True, "installed": False},
                {"id": 302, "key": "academy_spirit_test", "group": "academy_spirit", "can_select": True, "installed": False},
            ],
            "doctrines": {
                "available": True,
                "grand_candidates": [{"id": 3, "track_id": 0, "can_unlock": True}],
                "sub_candidates": [{"action_id": 48, "track_id": 0, "slot": 0, "can_unlock": True}],
            },
        }
        episode.project_snapshot_capabilities(state)
        allowed = state["snapshot"]["capabilities"]["actions"]["allowed"]
        for op in ("politics.select_idea", "officer_corps.unlock_grand_doctrine", "officer_corps.unlock_sub_doctrine"):
            self.assertIn(op, allowed)
        self.assertEqual(episode.validate_decision(state, dict(self.decision(), operation="politics.select_idea", parameter=191, secondary=0)), ("politics.select_idea", 191, 0))
        self.assertEqual(episode.validate_decision(state, dict(self.decision(), operation="politics.select_idea", parameter=302, secondary=0)), ("politics.select_idea", 302, 0))
        self.assertEqual(episode.validate_decision(state, dict(self.decision(), operation="officer_corps.unlock_sub_doctrine", parameter=48, secondary=0)), ("officer_corps.unlock_sub_doctrine", 48, 0))
        with self.assertRaisesRegex(ValueError, "IDEA_NOT_CURRENTLY_SELECTABLE"):
            episode.validate_decision(state, dict(self.decision(), operation="politics.select_idea", parameter=999, secondary=0))
        with self.assertRaisesRegex(ValueError, "SUB_DOCTRINE_NOT_UNLOCKABLE"):
            episode.validate_decision(state, dict(self.decision(), operation="officer_corps.unlock_sub_doctrine", parameter=99, secondary=0))

    def test_template_update_capability_projection_and_validation(self):
        state = self.state()
        state["snapshot"]["mode"] = "singleplayer"
        state["snapshot"]["time"] = {"paused": True}
        state["snapshot"]["capabilities"] = {
            "actions": {"available": True, "allowed": []},
            "training": {"available": True, "start_available": True, "deploy_available": True},
        }
        state["military"] = {
            "training": {
                "available": True,
                "template_edit_available": True,
                "army_xp_scale": 100000,
                "army_xp_raw": "2000000",
                "sub_unit_catalog": [
                    {"id": 10, "key": "infantry", "is_support": False, "category": 0, "can_design": True, "can_train": True, "unlocked": True},
                    {"id": 20, "key": "light_armor", "is_support": False, "category": 2, "can_design": True, "can_train": True, "unlocked": True},
                    {"id": 30, "key": "artillery", "is_support": True, "category": 0, "can_design": True, "can_train": True, "unlocked": True},
                    {"id": 40, "key": "locked_tank", "is_support": False, "category": 2, "can_design": True, "can_train": True, "unlocked": False},
                ],
                "templates": [
                    {
                        "index": 0,
                        "name": "Infanterie",
                        "composition": {
                            "available": True,
                            "regiments": {"width": 5, "height": 5, "cells": [{"x": 0, "y": 0, "definition_id": 10, "key": "infantry"}]},
                            "support": {"width": 1, "height": 5, "cells": []},
                        },
                    }
                ],
            }
        }
        episode.project_snapshot_capabilities(state)
        self.assertIn("military.template_update", state["snapshot"]["capabilities"]["actions"]["allowed"])
        self.assertTrue(state["snapshot"]["capabilities"]["training"]["template_edit_available"])
        self.assertEqual(
            episode.validate_decision(state, dict(self.decision(), operation="military.template_update", parameter=(0 << 16) | (0 << 12) | (0 << 4) | 1, secondary=10)),
            ("military.template_update", (0 << 16) | (0 << 12) | (0 << 4) | 1, 10),
        )
        self.assertEqual(
            episode.validate_decision(state, dict(self.decision(), operation="military.template_update", parameter=(0 << 16) | (1 << 12) | (0 << 4) | 0, secondary=30)),
            ("military.template_update", (0 << 16) | (1 << 12) | (0 << 4) | 0, 30),
        )
        with self.assertRaisesRegex(ValueError, "TEMPLATE_UPDATE_NOT_ELIGIBLE"):
            episode.validate_decision(state, dict(self.decision(), operation="military.template_update", parameter=(0 << 16) | (0 << 12) | (0 << 4) | 1, secondary=20))
        with self.assertRaisesRegex(ValueError, "TEMPLATE_UPDATE_NOT_ELIGIBLE"):
            episode.validate_decision(state, dict(self.decision(), operation="military.template_update", parameter=(0 << 16) | (0 << 12) | (0 << 4) | 0, secondary=0))
        with self.assertRaisesRegex(ValueError, "TEMPLATE_UPDATE_NOT_ELIGIBLE"):
            episode.validate_decision(state, dict(self.decision(), operation="military.template_update", parameter=(0 << 16) | (0 << 12) | (1 << 4) | 0, secondary=40))

    def test_stage3b_army_organization_capability_and_validation(self):
        state = self.state()
        state["snapshot"]["mode"] = "singleplayer"
        state["snapshot"]["capabilities"] = {"actions": {"available": True, "allowed": []}}
        ops = [
            "military.army_create_all",
            "military.army_split_half",
            "military.leader_promote",
            "military.army_group_create",
            "military.army_group_assign",
            "military.army_group_leader_assign",
        ]
        state["military"] = {
            "command_power_raw": 4500000,
            "command_power": 45.0,
            "unassigned_unit_count": 3,
            "armies": {
                "available": True,
                "catalog_complete": True,
                "capability_catalog_version": 1,
                "supported_actions": ops,
                "targets": [
                    {
                        "index": 1, "id": "a01", "member_count": 30, "members": [f"u{i:02d}" for i in range(30)],
                        "eligible": True, "leader_ref": "gen1", "parent_army_group_ref": "0000000000000000", "parent_army_group_index": 0,
                        "training": {"all_members_owned_flat": True},
                    },
                    {
                        "index": 2, "id": "a02", "member_count": 1, "members": ["u99"],
                        "eligible": True, "leader_ref": "0000000000000000", "parent_army_group_ref": "grp1", "parent_army_group_index": 1,
                        "training": {"all_members_owned_flat": True},
                    },
                ],
            },
            "army_groups": {
                "available": True,
                "targets": [{"index": 1, "id": "grp1", "name": "AG 1", "leader_ref": "0000000000000000", "army_count": 1, "army_ids": ["a02"], "army_indices": [2]}],
            },
            "commanders": {
                "available": True,
                "targets": [
                    {"index": 1, "leader": {"id": "gen1", "name": "Guderian", "rank": "general", "rank_code": 1, "max_divisions": 24, "max_armies": -1, "can_promote": True, "assigned_army_ref": "a01"}},
                    {"index": 2, "leader": {"id": "fm1", "name": "Rundstedt", "rank": "field_marshal", "rank_code": 0, "max_divisions": 24, "max_armies": 5, "can_promote": False, "assigned_army_ref": "0000000000000000"}},
                ],
            },
        }
        episode.project_snapshot_capabilities(state)
        for op in ops:
            self.assertIn(op, state["snapshot"]["capabilities"]["actions"]["allowed"])
        self.assertEqual(episode.validate_decision(state, dict(self.decision(), operation="military.army_create_all", parameter=0, secondary=0)), ("military.army_create_all", 0, 0))
        self.assertEqual(episode.validate_decision(state, dict(self.decision(), operation="military.army_split_half", parameter=1, secondary=0)), ("military.army_split_half", 1, 0))
        self.assertEqual(episode.validate_decision(state, dict(self.decision(), operation="military.leader_promote", parameter=1, secondary=0)), ("military.leader_promote", 1, 0))
        self.assertEqual(episode.validate_decision(state, dict(self.decision(), operation="military.army_group_create", parameter=1, secondary=0)), ("military.army_group_create", 1, 0))
        self.assertEqual(episode.validate_decision(state, dict(self.decision(), operation="military.army_group_assign", parameter=1, secondary=1)), ("military.army_group_assign", 1, 1))
        self.assertEqual(episode.validate_decision(state, dict(self.decision(), operation="military.army_group_leader_assign", parameter=1, secondary=2)), ("military.army_group_leader_assign", 1, 2))
        with self.assertRaisesRegex(ValueError, "ARMY_ORG_CURRENT_TARGET_REQUIRED"):
            episode.validate_decision(state, dict(self.decision(), operation="military.army_split_half", parameter=2, secondary=0))
        with self.assertRaisesRegex(ValueError, "ARMY_ORG_CURRENT_TARGET_REQUIRED"):
            episode.validate_decision(state, dict(self.decision(), operation="military.leader_promote", parameter=2, secondary=0))
        with self.assertRaisesRegex(ValueError, "ARMY_ORG_CURRENT_TARGET_REQUIRED"):
            episode.validate_decision(state, dict(self.decision(), operation="military.army_group_create", parameter=2, secondary=0))
        with self.assertRaisesRegex(ValueError, "ARMY_ORG_CURRENT_TARGET_REQUIRED"):
            episode.validate_decision(state, dict(self.decision(), operation="military.army_group_assign", parameter=2, secondary=1))
        with self.assertRaisesRegex(ValueError, "ARMY_ORG_CURRENT_TARGET_REQUIRED"):
            episode.validate_decision(state, dict(self.decision(), operation="military.army_group_leader_assign", parameter=1, secondary=1))
        with self.assertRaisesRegex(ValueError, "ARMY_ORG_CURRENT_TARGET_REQUIRED"):
            episode.validate_decision(state, dict(self.decision(), operation="military.army_group_leader_assign", parameter=1, secondary=0))

    def test_focus_and_law_candidate_validation(self):
        st = self.state()
        st["focus"] = {
            "current": None,
            "candidates": [
                {"focus": 401, "name": "rhineland", "selectable_now": True},
                {"focus": 402, "name": "locked_branch", "selectable_now": False},
            ],
        }
        self.assertEqual(episode.validate_decision(st, dict(self.decision(), parameter=401)), ("focus.select", 401, 0))
        for bad_param, sec in ((999, 0), (402, 0), (401, 1)):
            with self.subTest(bad_param=bad_param, sec=sec), self.assertRaisesRegex(ValueError, "FOCUS_NOT_CURRENTLY_SELECTABLE"):
                episode.validate_decision(st, dict(self.decision(), parameter=bad_param, secondary=sec))
        st["focus"]["current"] = {"focus": 401, "name": "rhineland"}
        with self.assertRaisesRegex(ValueError, "FOCUS_NOT_CURRENTLY_SELECTABLE"):
            episode.validate_decision(st, dict(self.decision(), parameter=401))

        st["politics"] = {
            "laws": [
                {"id": 646, "name": "war_economy", "group": "economy", "can_select": True, "installed": False},
                {"id": 645, "name": "civilian_economy", "group": "economy", "can_select": True, "installed": True},
                {"id": 647, "name": "total_mobilization", "group": "economy", "can_select": False, "installed": False},
            ]
        }
        self.assertEqual(
            episode.validate_decision(st, dict(self.decision(), operation="politics.select_law", parameter=646, secondary=0)),
            ("politics.select_law", 646, 0),
        )
        for bad_law in (645, 647, 999):
            with self.subTest(bad_law=bad_law), self.assertRaisesRegex(ValueError, "INVALID_LAW_SELECTION"):
                episode.validate_decision(st, dict(self.decision(), operation="politics.select_law", parameter=bad_law, secondary=0))


if __name__=="__main__":unittest.main()

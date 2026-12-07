"""Offline unit tests for hierarchical state digest, diffing, and attention presets."""
import copy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))

import attention_policy as ap
import state_digest as sd

UNIT_A = "0000000100000033"
UNIT_B = "0000000200000033"


def make_state(*, rev=10, raw_date=100, idle_research=True, focus_current=None, free_civ=12):
    return {
        "snapshot": {
            "session": {"id": "123-0000000000000001"},
            "world": {"incarnation": 2},
            "mode": "singleplayer",
            "time": {"paused": True},
            "action_revision": rev,
            "state": {
                "date": {"raw": raw_date, "year": 1936, "month": 1, "day": 5, "hour": 5},
                "player_country": {"id": 1, "tag": "GER"},
            },
            "capabilities": {
                "actions": {"available": True, "allowed": ["time.wait", "research.start", "focus.select"]},
            },
        },
        "research": {
            "country": {"id": 1, "tag": "GER"},
            "slot_count": 2,
            "signature": "sig_v1",
            "slots": [
                {"slot": 0, "technology_id": 0 if idle_research else 101, "technology": None if idle_research else "tech_a",
                 "progress_raw": 0, "decision_info": {"work_fraction_raw": 0, "calendar_days_ahead": 0}},
                {"slot": 1, "technology_id": 202, "technology": "tech_b",
                 "progress_raw": 50000, "decision_info": {"work_fraction_raw": 50000, "calendar_days_ahead": 0}},
            ],
            "candidates": [
                {"id": 301, "name": "future_tech", "native_start_check_passed": True,
                 "decision_info": {"template_start_year": 1939, "calendar_days_ahead": 600}},
                {"id": 101, "name": "current_tech", "native_start_check_passed": True,
                 "decision_info": {"template_start_year": 1936, "calendar_days_ahead": 0}},
            ],
        },
        "focus": {
            "current": focus_current,
            "progress_raw": 0 if focus_current is None else 200000,
            "candidates": [{"focus": 401, "name": "GER_rhineland", "selectable_now": True}],
        },
        "construction": {
            "civilian_factories": 30,
            "military_factories": 25,
            "available_civilian_factories": free_civ,
            "civilian_type": 20013,
            "military_type": 20002,
            "queue": [],
            "locations": [
                {
                    "id": 42,
                    "can_queue_civilian": True,
                    "can_queue_military": True,
                    "decision_info": {
                        "state_name": "\x11YMoselland\x11!",
                        "shared_slots": {"free": 6, "total": 12, "used_and_reserved": 6},
                        "buildings": [{"name": "industrial_complex", "level": 3}],
                    },
                },
            ],
        },
        "production": {
            "military_factories": 25,
            "available_military_factories": 2,
            "lines": [{"line": 0, "equipment": "infantry_equipment_1", "requested_factories": 10, "active_factories": 10,
                       "speed_raw": 1000, "efficiency": {"available": True, "ratio_raw": 50000}}],
        },
        "military": {
            "war_context": {"at_war": True},
            "readiness_ratio_scale": 100000,
            "units": [
                {"id": UNIT_A, "province": 6334, "destination": 0,
                 "readiness": {"available": True, "strength_ratio_raw": 100000, "organization_ratio_raw": 25000},
                 "combat": {"available": True, "memberships": 1}, "cancel": {"available": True, "legal": False}},
                {"id": UNIT_B, "province": 6400, "destination": 6401,
                 "readiness": {"available": True, "strength_ratio_raw": 95000, "organization_ratio_raw": 80000},
                 "combat": {"available": True, "memberships": 0}, "cancel": {"available": True, "legal": True}},
            ],
            "movement_options": [{"unit": UNIT_A, "from": 6334, "target": 6335}],
            "ordinary_movement_options": [{"unit": UNIT_B, "from": 6400, "target": 6401}],
            "combat_context": {
                "available": True,
                "battles": [{"id": "b1", "province": 6334, "own_side": "attacker", "own_participants": [UNIT_A],
                             "terrain_name": "Forest", "native_progress_text": "\x11RWe are losing!\x11!"}],
            },
        },
        "inventory": {"available": True, "total_entries": 2, "entries": [{"equipment": "infantry_equipment_1", "quantity": 500}]},
        "politics": {
            "fixed_scale": 100000,
            "political_power_raw": "15000000",
            "stability_raw": "65000",
            "war_support_raw": "55000",
            "laws": [
                {"id": 10, "name": "volunteer_only", "group": "conscription", "installed": True, "can_select": True},
                {"id": 11, "name": "limited_conscription", "group": "conscription", "installed": False, "can_select": True, "cost_raw": "15000000"},
            ],
            "diplomacy": {
                "available": True,
                "targets": [{"country_id": 2, "tag": "ENG"}],
                "war_justification": {"progress_observation": {"active": [], "finished_instances": []}},
            },
        },
        "events": {"available": True, "complete": True, "pending_count": 0, "events": []},
        "campaign": {"next_free_slot": 3, "occupied_count": 2, "slot_range": {"min": 1, "max": 99999999}},
    }


class StateDigestTests(unittest.TestCase):
    def test_digest_alerts_cleaning_and_sorting(self):
        state = make_state()
        digest = sd.build_digest(state)
        self.assertEqual(digest["schema"], "hoi4-agent-state-digest-v1")
        self.assertEqual(digest["alerts"]["idle_research_slots"], [0])
        self.assertTrue(digest["alerts"]["focus_idle"])
        self.assertEqual(digest["alerts"]["idle_civ_factories"], 12)
        self.assertEqual(digest["alerts"]["idle_mil_factories"], 2)
        self.assertEqual(digest["alerts"]["active_battles"], 1)
        self.assertEqual(digest["alerts"]["units_in_combat"], 1)
        self.assertEqual(digest["alerts"]["low_org_count"], 1)
        # Non-ahead tech should sort ahead of +600 ahead tech
        self.assertEqual(digest["domains"]["research"]["candidates"][0][0], 101)
        # Paradox control sequences should be cleanly stripped
        self.assertEqual(digest["domains"]["construction"]["locations"][0][1], "Moselland")
        self.assertEqual(digest["domains"]["military"]["battles"][0]["progress"], "We are losing!")
        # Fighting unit appears first
        self.assertEqual(digest["domains"]["military"]["units"][0][0], UNIT_A)

    def test_turn_diff_and_unchanged_candidate_elision(self):
        prev = make_state(rev=10, raw_date=100, idle_research=False, focus_current={"focus": 401, "name": "GER_rhineland"}, free_civ=10)
        cur = copy.deepcopy(prev)
        cur["snapshot"]["action_revision"] = 11
        cur["snapshot"]["state"]["date"]["raw"] = 112
        cur["construction"]["available_civilian_factories"] = 4
        cur["politics"]["political_power_raw"] = "17500000"
        cur["military"]["units"][1]["province"] = 6401

        digest = sd.build_digest(cur, prev)
        self.assertTrue(digest["domains"]["research"].get("candidates_unchanged"))
        self.assertTrue(digest["domains"]["focus"].get("candidates_unchanged"))
        diff = digest["diff"]
        self.assertEqual(diff["hours_elapsed"], 12)
        self.assertEqual(diff["civ_free"], {"from": 10, "to": 4})
        self.assertEqual(diff["pp"], 25.0)
        self.assertEqual(diff["military"]["moved_provinces"], [UNIT_B])

    def test_extract_domain_detail_and_cached_options(self):
        state = make_state()
        state["ordinary_order_options"] = {"unit": UNIT_A, "options": [{"target": 6335, "legal_move": True}]}
        digest = sd.build_digest(state, sections=("military", "cached_options"))
        self.assertIn("ordinary_order_options", digest["domains"]["cached_options"])
        detail = sd.extract_domain_detail(state, "military", filter_id=UNIT_A)
        self.assertEqual(detail["unit"]["id"], UNIT_A)
        self.assertEqual(len(detail["movement_options"]), 1)

    def test_attention_presets(self):
        state = make_state()
        std = ap.build_attention_config(state, preset="standard")
        self.assertEqual(std, {"research_idle": True, "focus_idle": True, "required_events": True, "units": []})
        idle = ap.build_attention_config(state, preset="idle_only")
        self.assertFalse(idle["required_events"])
        watch = ap.build_attention_config(state, preset="combat_watch", organization_below_raw=40000)
        self.assertEqual([u["unit"] for u in watch["units"]], [UNIT_A, UNIT_B])
        self.assertEqual(watch["units"][0]["organization_below_raw"], 40000)
        with self.assertRaisesRegex(ValueError, "UNKNOWN_ATTENTION_PRESET"):
            ap.build_attention_config(state, preset="bogus")

    def test_real_binding_keys_and_bounded_domain_details(self):
        state = make_state()
        state["production"]["equipment_choices_available"] = True
        state["production"]["equipment_choices"] = [
            {"equipment": 0, "name": "convoy_1", "military_line_supported": False, "already_producing": False},
            {"equipment": 1, "name": "artillery_1", "military_line_supported": True, "already_producing": True},
        ]
        state["production"]["trade"] = {
            "available": True,
            "offers": [{"id": 9, "seller_id": 2, "seller_tag": "SWE", "resource": "tungsten",
                        "suggested_units": 8, "unit_step": 8, "maximum_units": 24, "factory_cost_for_suggestion": 1}],
            "contracts": [],
        }
        state["military"]["units"][1]["cancel"]["legal"] = True
        state["military"]["movement_options"] = [{"unit": UNIT_A, "from": 6334, "target": 6335, "legal_redeploy": True}]
        state["military"]["ordinary_movement_options"] = [{"unit": UNIT_A, "from": 6334, "target": 9999, "legal_move": False, "legal_attack": True}]
        state["military"]["armies"] = {
            "available": True,
            "supported_actions": ["military.army_training"],
            "targets": [{
                "index": 1, "id": "0000000100000035", "members": [UNIT_A], "leader_ref": "0000000100000099",
                "eligible": True, "can_receive_unit": True,
                "training": {"enabled": False, "can_request_start": True, "can_request_stop": False},
                "frontline_roots": {"orders": [{"id": 1}]},
                "battle_plan_tree": {"orders": [{"id": 2, "native_type": 2, "auxiliary": False, "execution_enabled": False, "provinces": [6335], "assigned_units": [UNIT_A]}]},
            }],
        }
        state["military"]["air"] = {
            "available": True,
            "supported_actions": ["air.training"],
            "wings": [{"id": "0000000100000045", "base_state": 42, "aircraft_count": 100, "assigned_region": 12,
                       "training": False, "can_start_training": True, "can_stop_training": False,
                       "air_superiority": {"enabled": True}, "interception": {"enabled": False}}],
        }
        state["military"]["navy"] = {
            "available": True,
            "supported_actions": ["navy.set_mission"],
            "fleets": [{"id": "0000000100000055", "name": "Home Fleet", "regions": [18],
                        "task_forces": [{"id": "0000000100000056", "mission_type": 1, "province": 100,
                                         "destination": 0, "ships": [{"id": "s1"}],
                                         "can_request_hold": True, "can_request_patrol": False, "can_return_home": True}]}],
        }
        state["politics"]["decisions"] = {
            "available": True,
            "decisions": [{"id": 114, "key": "workers", "political_power_cost_raw": "10000000", "normal_select_supported": True, "can_select": True}],
        }
        state["politics"]["diplomacy"]["targets"] = [
            {"country_id": 2, "tag": "ENG", "outgoing_improve_active": True, "can_stop_improving": True},
        ]
        state["politics"]["diplomacy"]["military_access"] = {"targets": [{"country_id": 2, "explicit_access": True}]}
        state["events"]["events"] = [{
            "id": 3972, "requires_choice": True, "title": "\x11YRomania\x11!", "description": "\x11WJoins Axis",
            "options": [{"index": 1, "can_select": True, "text": "\x11GAccept", "effects_text": "\x11YAxis"}],
        }]
        state["events"]["pending_count"] = 1

        digest = sd.build_digest(state)
        prd = digest["domains"]["production"]
        self.assertEqual(prd["lines"][0]["equipment"], "infantry_equipment_1")
        self.assertNotIn("eq", prd["lines"][0])
        self.assertEqual(prd["equipment_choice_cols"], ["equipment", "name", "mil_supported", "already_producing"])
        self.assertEqual(prd["equipment_choices"][0], [0, "convoy_1", False, False])
        self.assertEqual(prd["equipment_choices"][1], [1, "artillery_1", True, True])
        self.assertEqual(prd["trade"]["offers"][0]["seller_tag"], "SWE")
        self.assertEqual(prd["trade"]["offers"][0]["suggested_units"], 8)

        mil = digest["domains"]["military"]
        self.assertEqual(mil["cancellable_units"], [UNIT_B])
        self.assertEqual(mil["redeploy_hints"], {UNIT_A: [6335]})
        self.assertEqual(mil["ordinary_hints"], {UNIT_A: [{"target": 9999, "attack": True}]})
        self.assertEqual(mil["armies"]["targets"][0]["leader"], "0000000100000099")
        self.assertTrue(mil["armies"]["targets"][0]["can_train_start"])
        self.assertEqual(mil["air"]["wings"][0]["region"], 12)
        self.assertEqual(mil["air"]["wings"][0]["aircraft"], 100)
        self.assertEqual(mil["navy"]["fleets"][0]["task_forces"][0]["mission"], 1)
        self.assertEqual(mil["navy"]["fleets"][0]["task_forces"][0]["ships"], 1)

        ev = digest["domains"]["events"]["events"][0]
        self.assertEqual(ev["title"], "Romania")
        self.assertEqual(ev["description"], "Joins Axis")
        self.assertEqual(ev["options"][0]["effects"], "Axis")
        self.assertEqual(digest["domains"]["politics"]["decisions"][0]["normal"], True)
        self.assertEqual(digest["domains"]["politics"]["diplomacy"]["active_diplomacy"][0]["tag"], "ENG")

        res_filter = sd.extract_domain_detail(state, "research", filter_id="future")
        self.assertEqual([c["id"] for c in res_filter["candidates"]], [301])
        con_filter = sd.extract_domain_detail(state, "construction", filter_id="mosel")
        self.assertEqual([loc["id"] for loc in con_filter["locations"]], [42])
        pol_filter = sd.extract_domain_detail(state, "politics", filter_id="ENG")
        self.assertEqual(pol_filter["diplomacy_targets"][0]["country_id"], 2)

    def test_merged_peace_replace_interruption_and_cancel_digest(self):
        state = make_state()
        state["research"]["replacement_available"] = True
        state["research"]["slots"][0]["empirical_progress"] = {"available": True, "estimated_days_at_observed_rate": 42}
        state["politics"]["peace"] = {
            "available": True, "pending": True, "complete": True, "can_act": True, "can_submit": False, "can_done": True,
            "round": 0, "score_available": 120, "supported_actions": ["peace.select_take_state", "peace.done"],
            "options": [{"type": "take_state", "target_country": 6, "target_tag": "POL", "state_id": 85, "state_name": "\x11YDanzig\x11!", "price": 45, "selectable": True, "already_selected": False}],
        }
        state["interruption"] = {"code": "PEACE_REQUIRED", "reason_mask": 0, "unit": "0" * 16, "requested_hours": 24, "observed_hours": 5}
        state["action_outcome"] = {"cancelled": True}

        digest = sd.build_digest(state)
        self.assertTrue(digest["domains"]["research"]["replace_available"])
        self.assertEqual(digest["domains"]["research"]["slots"][0]["est_days"], 42)
        self.assertTrue(digest["alerts"]["peace_conference_pending"])
        self.assertEqual(digest["alerts"]["interruption"], "PEACE_REQUIRED")
        self.assertEqual(digest["domains"]["politics"]["peace"]["score_available"], 120)
        self.assertEqual(digest["interruption"]["observed_hours"], 5)
        self.assertEqual(digest["action_outcome"], {"cancelled": True})

    def test_attack_hints_prioritize_legal_war_attacks(self):
        state = make_state()
        edges = [
            {
                "unit": UNIT_B, "from": 6400, "target": 6400 + i, "controller": 1,
                "at_war_with_controller": False, "legal_move": True, "legal_attack": False,
            }
            for i in range(1, 6)
        ] + [
            {
                "unit": UNIT_A, "from": 6334, "target": 6583, "controller": 6,
                "at_war_with_controller": True, "legal_move": False, "legal_attack": True,
                "public_context": {"state_name": "\x11YLuxemburg\x11!", "victory_points": 5},
            }
        ]
        state["military"]["ordinary_movement_options"] = edges
        mil = sd.build_digest(state)["domains"]["military"]
        self.assertEqual(mil["attack_hints"], [{
            "unit": UNIT_A, "from": 6334, "target": 6583, "controller": 6,
            "state_name": "Luxemburg", "vp": 5,
        }])
        self.assertEqual(mil["ordinary_hints"][UNIT_A], [{"target": 6583, "attack": True}])

    def test_cached_war_justification_options_exposes_scaled_pp_without_mutating_state(self):
        state = make_state()
        state["war_justification_options"] = {
            "available": True,
            "complete": True,
            "target_country_id": 6,
            "political_power_raw": "3177600",
            "options": [{"state_id": 8, "initial_political_power_cost_raw": "5000000", "fixed_scale": 100000, "can_start": False}],
        }
        cached = sd.build_digest(state)["domains"]["cached_options"]["war_justification_options"]
        self.assertEqual(cached["political_power"], 31.78)
        self.assertEqual(cached["options"][0]["initial_political_power_cost"], 50.0)
        self.assertNotIn("political_power", state["war_justification_options"])

    def test_war_opponents_surfaced_in_politics_and_military_digests(self):
        state = make_state()
        state["politics"]["diplomacy"]["war_opponents"] = [{"country_id": 15, "tag": "FRA"}]
        full = sd.build_digest(state)
        self.assertEqual(full["domains"]["politics"]["diplomacy"]["war_opponents"], [{"country_id": 15, "tag": "FRA"}])
        self.assertEqual(full["domains"]["military"]["war_opponents"], [{"country_id": 15, "tag": "FRA"}])

        # Also works via at_war=true on targets when filtering to military only.
        state["politics"]["diplomacy"].pop("war_opponents")
        state["politics"]["diplomacy"]["targets"] = [{"country_id": 2, "tag": "ENG", "at_war": True}]
        mil_only = sd.build_digest(state, sections=("military",))
        self.assertEqual(mil_only["domains"]["military"]["war_opponents"], [{"country_id": 2, "tag": "ENG"}])

    def test_training_template_equipment_and_research_priority_sort(self):
        state = make_state()
        state["research"]["candidates"] = [
            {"id": 7, "name": "improved_depth_charges", "native_start_check_passed": True, "decision_info": {"template_start_year": 1936, "calendar_days_ahead": 0}},
            {"id": 337, "name": "basic_machine_tools", "native_start_check_passed": True, "decision_info": {"template_start_year": 1936, "calendar_days_ahead": 0}},
        ]
        state["military"]["training"] = {
            "available": True,
            "free_manpower": 500000,
            "queued_manpower": 0,
            "templates": [{
                "index": 0,
                "name": "Infanterie-Division",
                "required_manpower": 9600,
                "native_queue_condition": True,
                "equipment_requirements": [{"equipment": "infantry_equipment", "amount_raw": "91000000"}],
            }],
            "queue": [],
        }
        dig = sd.build_digest(state)
        self.assertEqual([r[0] for r in dig["domains"]["research"]["candidates"]], [337, 7])
        self.assertEqual(dig["domains"]["military"]["training"]["templates"][0]["eq"], {"infantry_equipment": 910})

    def test_popup_and_research_screen_digest_alerts(self):
        state = make_state(idle_research=False)
        state["research"]["slots"][0]["technology_id"] = 101
        state["research"]["slots"][0]["technology"] = "tech_a"
        state["research"]["tech_screen_open"] = True
        state["research"]["close_screen_available"] = True
        state["events"] = {
            "available": True,
            "complete": True,
            "pending_count": 0,
            "popups_available": True,
            "dismiss_popup_available": True,
            "popups": [{"index": 0, "id": 777, "source": "popup_window", "kind": "CResearchFinishedPopUpWindow", "title": "Tech Done", "description": "Ready"}],
            "events": [],
        }
        dig = sd.build_digest(state)
        self.assertTrue(dig["domains"]["research"]["tech_screen_open"])
        self.assertTrue(dig["domains"]["research"]["close_screen_available"])
        self.assertTrue(dig["alerts"].get("close_research_screen"))
        self.assertEqual(dig["alerts"]["pending_popups"], [{"id": 777, "kind": "CResearchFinishedPopUpWindow", "title": "Tech Done"}])
        self.assertEqual(dig["domains"]["events"]["popup_count"], 1)

    def test_special_projects_digest_and_alert(self):
        state = make_state(idle_research=False)
        state["research"]["special_projects"] = {
            "available": True,
            "facility_count": 1,
            "facilities": [
                {"id": 1, "building": "land_facility", "state_id": 64, "specializations": ["specialization_land"], "has_active_project": False, "assigned_scientist_id": 0, "assigned_scientist_key": ""},
            ],
            "scientist_count": 1,
            "scientists": [
                {"id": 1, "key": "GER_erich_muller", "name": "Erich Muller", "assigned": False, "available": True, "specializations": [{"key": "specialization_land", "level": 2}], "traits": []},
            ],
        }
        dig = sd.build_digest(state)
        self.assertTrue(dig["domains"]["research"]["special_projects"]["available"])
        self.assertEqual(dig["alerts"].get("unassigned_research_facilities"), [1])

    def test_politics_ideas_and_officer_corps_doctrines_in_digest(self):
        state = make_state()
        state["politics"]["doctrine_xp"] = {"available": True, "army": 25.0, "navy": 0.0, "air": 5.0}
        state["politics"]["ideas_available"] = True
        state["politics"]["ideas"] = [
            {"id": 191, "key": "porsche", "group": "tank_manufacturer", "category": "research_production", "currency": "political_power", "cost": 150, "installed": False, "can_select": True, "slot_free": True, "affordable": True, "allowed": True, "available": True},
            {"id": 302, "key": "elevated_engineering_corps_spirit", "group": "academy_spirit", "category": "officer_corps", "currency": "army_xp", "cost": 20, "installed": False, "can_select": True, "slot_free": True, "affordable": True, "allowed": True, "available": True},
        ]
        state["politics"]["doctrines"] = {
            "available": True,
            "tracks": [{"track_id": 0, "key": "GFX_landdoctrine_tab_large"}],
            "grand_candidates": [{"id": 3, "track_id": 0, "key": "GRAND_DOCTRINE_MOBILE_WARFARE", "can_unlock": True}],
            "sub_candidates": [{"action_id": 48, "track_id": 0, "slot": 0, "cost": 1.0, "key": "SUBDOCTRINE_IRREGULARS", "can_unlock": True}],
        }
        dig = sd.build_digest(state)
        pol = dig["domains"]["politics"]
        self.assertEqual(pol["doctrine_xp"], {"army": 25.0, "navy": 0.0, "air": 5.0})
        self.assertEqual([i["id"] for i in pol["ideas"]], [191, 302])
        self.assertTrue(pol["doctrines"]["available"])
        self.assertEqual(pol["doctrines"]["sub_candidates"][0]["action_id"], 48)

    def test_training_template_edit_and_catalog_in_digest(self):
        state = make_state()
        state["military"]["training"] = {
            "available": True,
            "template_edit_available": True,
            "army_xp_scale": 100000,
            "army_xp_raw": "2500000",
            "free_manpower": 500000,
            "queued_manpower": 0,
            "templates": [{
                "index": 0,
                "name": "Infanterie",
                "required_manpower": 9000,
                "native_queue_condition": True,
                "equipment_requirements": [{"equipment": "infantry_equipment", "amount_raw": "91000000"}],
                "composition": {
                    "available": True,
                    "regiments": {"width": 5, "height": 5, "cells": [{"x": 0, "y": 0, "definition_id": 10, "key": "infantry"}, {"x": 0, "y": 1, "definition_id": 10, "key": "infantry"}]},
                    "support": {"width": 1, "height": 5, "cells": [{"x": 0, "y": 0, "definition_id": 31, "key": "engineer"}]},
                },
            }],
            "sub_unit_catalog": [
                {"id": 10, "key": "infantry", "is_support": False, "category": 0, "can_design": True, "can_train": True, "unlocked": True, "equipment": [{"equipment": "infantry_equipment"}]},
                {"id": 99, "key": "locked_unit", "is_support": False, "category": 2, "can_design": True, "can_train": True, "unlocked": False, "equipment": []},
            ],
            "queue": [],
        }
        dig = sd.build_digest(state)
        tr = dig["domains"]["military"]["training"]
        self.assertTrue(tr["template_edit_available"])
        self.assertEqual(tr["army_xp"], 25.0)
        self.assertEqual(tr["templates"][0]["regiments"], {"infantry": 2})
        self.assertEqual(tr["templates"][0]["support"], ["engineer"])
        self.assertEqual([s["id"] for s in tr["sub_unit_catalog"]], [10])

    def test_stage3b_army_org_projection_in_digest(self):
        state = make_state()
        state["military"].update({
            "command_power": 42.5,
            "unassigned_unit_count": 5,
            "armies": {
                "available": True,
                "supported_actions": ["military.army_create_all", "military.army_split_half"],
                "targets": [
                    {
                        "index": 1, "id": "a01", "members": [f"u{i}" for i in range(30)],
                        "leader_ref": "gen1", "parent_army_group_index": 0, "eligible": True,
                        "training": {"enabled": False, "all_members_owned_flat": True},
                    },
                ],
            },
            "army_groups": {
                "available": True,
                "targets": [{"index": 1, "id": "g01", "name": "Heeresgruppe A", "leader_ref": "fm1", "army_count": 1, "army_indices": [1]}],
            },
            "commanders": {
                "available": True,
                "targets": [
                    {"index": 1, "leader": {"id": "gen1", "name": "Manstein", "rank": "general", "rank_code": 1, "max_divisions": 24, "max_armies": -1, "can_promote": True, "assigned_army_ref": "a01", "attributes": [{"key": "atk", "value": 4}]}},
                    {"index": 2, "leader": {"id": "fm1", "name": "Rundstedt", "rank": "field_marshal", "rank_code": 0, "max_divisions": 24, "max_armies": 5, "can_promote": False, "assigned_army_ref": "g01", "attributes": [{"key": "atk", "value": 3}]}},
                ],
            },
        })
        dig = sd.build_digest(state)
        mil = dig["domains"]["military"]
        self.assertEqual(mil["command_power"], 42.5)
        self.assertEqual(mil["unassigned_unit_count"], 5)
        self.assertEqual(mil["armies"]["targets"][0]["max_divisions"], 24)
        self.assertTrue(mil["armies"]["targets"][0]["overloaded"])
        self.assertEqual(mil["army_groups"]["targets"][0]["army_indices"], [1])
        self.assertEqual(mil["commanders"]["targets"][0]["attributes"], [4])

    def test_extract_domain_detail_bot_strategy_and_filtered_research_special_projects(self):
        state = make_state()
        state["research"]["special_projects"] = {
            "available": True,
            "facility_count": 1,
            "facilities": [
                {"id": 1, "building": "land_facility", "state_id": 64, "province_id": 3499, "specializations": ["specialization_land"], "has_active_project": False, "assigned_scientist_id": 0, "assigned_scientist_key": ""},
            ],
            "scientist_count": 1,
            "scientists": [
                {"id": 4, "key": "GER_eduard_grote", "name": "Eduard Grote", "assigned": False, "available": True, "specializations": [{"key": "specialization_land", "level": 2}], "traits": []},
            ],
        }
        bs = sd.extract_domain_detail(state, "bot_strategy")
        self.assertEqual(bs["special_projects"]["recommended_assignments"][0]["scientist_id"], 4)
        res = sd.extract_domain_detail(state, "research", filter_id="tech_1")
        self.assertIn("special_projects", res)
        self.assertEqual(res["special_projects"]["facilities"][0]["province_id"], 3499)

    def test_slim_digest_and_compact_domain_inspect(self):
        state = make_state()
        state["politics"]["ideas_available"] = True
        state["politics"]["ideas"] = [
            {"id": 10, "key": "krupp", "group": "industrial_concern", "category": "research_production", "currency": "political_power", "cost": 150, "installed": False, "can_select": False, "affordable": False, "allowed": True, "available": True},
            {"id": 11, "key": "ig_farben", "group": "industrial_concern", "category": "research_production", "currency": "political_power", "cost": 150, "installed": True, "can_select": False, "affordable": False, "allowed": True, "available": True},
        ]
        state["politics"]["doctrines"] = {
            "available": True,
            "tracks": [{"track_id": 0, "key": "land"}],
            "grand_candidates": [{"id": 1, "track_id": 0, "key": "GD_A", "can_unlock": False}],
            "sub_candidates": [{"action_id": 2, "track_id": 0, "slot": 0, "cost": 50.0, "key": "SD_A", "can_unlock": False}],
        }
        state["military"]["commanders"] = {
            "available": True,
            "targets": [
                {"index": 1, "leader": {"id": "gen1", "name": "Manstein", "rank": "general", "rank_code": 1, "max_divisions": 24, "max_armies": -1, "can_promote": True, "assigned_army_ref": "a01", "attributes": [{"key": "atk", "value": 4}]}},
            ],
        }
        state["military"]["armies"] = {
            "available": True,
            "supported_actions": ["military.army_split_half"],
            "targets": [{"index": 1, "id": "a01", "members": [f"u{i}" for i in range(30)], "leader_ref": "gen1", "parent_army_group_index": 0, "eligible": True}],
        }
        slim_init = sd.build_digest(state, slim=True)
        self.assertIn("allowed_operations", slim_init["meta"])
        self.assertEqual([i["id"] for i in slim_init["domains"]["politics"]["ideas"]], [11])
        self.assertEqual(slim_init["domains"]["politics"]["doctrines"]["unlockable_grand"], 0)
        self.assertNotIn("grand_candidates", slim_init["domains"]["politics"]["doctrines"])
        self.assertTrue(slim_init["domains"]["military"]["armies"]["targets"][0]["overloaded"])
        self.assertEqual(slim_init["domains"]["production"]["lines"][0]["equipment"], "infantry_equipment_1")

        slim_delta = sd.build_digest(state, prev_state=state, slim=True)
        self.assertTrue(slim_delta["meta"].get("allowed_operations_unchanged"))
        self.assertNotIn("allowed_operations", slim_delta["meta"])

        cmdrs = sd.extract_domain_detail(state, "military", filter_id="commanders", compact=True)
        self.assertEqual(cmdrs["targets"][0]["name"], "Manstein")
        pol_ideas = sd.extract_domain_detail(state, "politics", filter_id="ideas", compact=True)
        self.assertEqual([i["id"] for i in pol_ideas["ideas"]], [10, 11])
        self.assertFalse(pol_ideas["ideas"][0]["affordable"])

        # Peacetime army exercise suppresses false-positive low_org_count while reporting exercising count.
        state["military"]["war_context"] = {"at_war": False}
        state["military"]["armies"]["targets"][0]["training"] = {"enabled": True}
        state["military"]["units"][0]["combat"] = {"available": True, "memberships": 0}
        state["military"]["units"][0]["exercise"] = {"army": {"id": "a01"}, "active": True}
        state["military"]["units"][0]["readiness"] = {"available": True, "strength_ratio_raw": 100000, "organization_ratio_raw": 20000}
        ex_dig = sd.build_digest(state, slim=True)
        self.assertEqual(ex_dig["domains"]["military"]["low_org_count"], 0)
        self.assertEqual(ex_dig["domains"]["military"]["exercising"], 1)
        self.assertNotIn("low_org_count", ex_dig["alerts"])

        # Compact advisors inspect flattens verbose trait_effects.
        state["politics"]["advisors"] = {
            "available": True,
            "candidates": [{
                "id": 7, "name": "Hjalmar Schacht", "category": "political_advisor",
                "traits": ["captain_of_industry"],
                "trait_effects": [{"key": "production_speed_industrial_complex_factor", "value_decimal": "0.10000", "scope": "base_country_modifier_template", "raw": 10000}],
                "political_power_cost_raw": 7500000, "installed": False, "can_appoint": True,
            }],
        }
        pol_adv = sd.extract_domain_detail(state, "politics", filter_id="advisors", compact=True)
        self.assertEqual(pol_adv["advisors"][0]["effects"], {"production_speed_industrial_complex_factor": "0.10000"})

    def test_full_focus_tree_and_spatial_frontline_gap_analysis(self):
        import tempfile
        import map_and_tree_intel as mti

        with tempfile.TemporaryDirectory() as tmp:
            groot = Path(tmp)
            (groot / "common" / "national_focus").mkdir(parents=True)
            (groot / "localisation" / "simp_chinese").mkdir(parents=True)
            (groot / "map").mkdir(parents=True)
            (groot / "history" / "states").mkdir(parents=True)

            (groot / "common" / "national_focus" / "germany.txt").write_text(
                "@ind_x = 4\n"
                "focus_tree = {\n"
                "  id = german_focus\n"
                "  country = { factor = 0 modifier = { add = 10 tag = GER } }\n"
                "  shortcut = { name = GER_industry_sc target = GER_four_year_plan }\n"
                "  focus = {\n"
                "    id = GER_four_year_plan\n"
                "    x = @ind_x\n"
                "    y = 0\n"
                "    cost = 10\n"
                "    completion_reward = { add_tech_bonus = { bonus = 1.0 uses = 2 category = industry } }\n"
                "  }\n"
                "  focus = {\n"
                "    id = GER_autarky\n"
                "    relative_position_id = GER_four_year_plan\n"
                "    x = 0\n"
                "    y = 1\n"
                "    cost = 10\n"
                "    prerequisite = { focus = GER_four_year_plan }\n"
                "    mutually_exclusive = { focus = GER_free_trade_path }\n"
                "    completion_reward = { add_political_power = 120 }\n"
                "  }\n"
                "  focus = {\n"
                "    id = GER_free_trade_path\n"
                "    relative_position_id = GER_four_year_plan\n"
                "    x = 2\n"
                "    y = 1\n"
                "    cost = 5\n"
                "    prerequisite = { focus = GER_four_year_plan }\n"
                "    mutually_exclusive = { focus = GER_autarky }\n"
                "    completion_reward = { add_building_construction = { type = industrial_complex level = 2 } }\n"
                "  }\n"
                "}\n",
                encoding="utf-8",
            )
            (groot / "localisation" / "simp_chinese" / "focus_l_simp_chinese.yml").write_text(
                "l_simp_chinese:\n"
                ' GER_four_year_plan:0 "四年计划"\n'
                ' GER_autarky:0 "自给自足"\n',
                encoding="utf-8-sig",
            )
            (groot / "localisation" / "simp_chinese" / "state_names_l_simp_chinese.yml").write_text(
                "l_simp_chinese:\n"
                ' STATE_5: "东普鲁士"\n',
                encoding="utf-8-sig",
            )
            (groot / "map" / "definition.csv").write_text(
                "0;0;0;0;land;false;unknown;0\n"
                "3384;10;20;30;land;true;forest;1\n"
                "281;11;20;30;land;false;plains;1\n"
                "348;12;20;30;land;false;plains;1\n"
                "11265;13;20;30;land;false;forest;1\n",
                encoding="utf-8",
            )
            (groot / "history" / "states" / "5-EastPrussia.txt").write_text(
                "state = { id = 5 name = \"STATE_5\" provinces = { 3384 281 348 11265 } history = { victory_points = { 3384 10 } } }\n",
                encoding="utf-8",
            )

            state = make_state(focus_current={"focus": 10, "name": "GER_four_year_plan"})
            state["focus"]["candidates"] = [
                {"focus": 11, "name": "GER_autarky", "selectable_now": False},
                {"focus": 12, "name": "GER_free_trade_path", "selectable_now": False},
            ]
            tree_all = mti.inspect_focus_tree(state, filter_id="all", game_root=groot)
            self.assertEqual(tree_all["total_focuses"], 3)
            self.assertEqual(tree_all["status_counts"]["in_progress"], 1)
            q_aut = mti.inspect_focus_tree(state, filter_id="GER_autarky", game_root=groot)
            self.assertEqual(q_aut["matches"][0]["title"], "自给自足")
            self.assertEqual(q_aut["matches"][0]["ancestor_path"], ["GER_four_year_plan"])
            self.assertEqual(q_aut["matches"][0]["coords"], [4, 1])

            # Frontline analysis: 3384 manned, 281 en_route, 348 vacating_risk, 11265 unguarded_gap (`漏防`).
            state["military"]["units"] = [
                {"id": "0000000100000001", "province": 3384, "destination": 0},
                {"id": "0000000100000002", "province": 999, "destination": 281},
                {"id": "0000000100000003", "province": 348, "destination": 3384},
            ]
            state["military"]["armies"] = {
                "available": True,
                "targets": [{
                    "index": 2,
                    "id": "a02",
                    "members": ["0000000100000001", "0000000100000002", "0000000100000003"],
                    "battle_plan_tree": {
                        "orders": [{"id": 1, "native_type": 2, "auxiliary": False, "provinces": [3384, 281, 348, 11265]}],
                    },
                }],
            }
            fl = mti.analyze_frontlines(state, game_root=groot)
            self.assertEqual(fl["per_army"][2]["manned"], 1)
            self.assertEqual(fl["per_army"][2]["en_route_provinces"], [281])
            self.assertEqual(fl["per_army"][2]["vacating_provinces"], [348])
            self.assertEqual(fl["per_army"][2]["critical_gaps"], [11265])
            self.assertEqual(fl["gap_alert"]["critical_gap_count"], 1)
            p_info = mti.inspect_map_query(state, "province:3384", game_root=groot)
            self.assertEqual(p_info["province"]["state_name"], "东普鲁士")
            self.assertEqual(p_info["province"]["vp"], 10)

    def test_event_choice_capability_gate_xor_and_v12_warnings(self):
        import decision_feedback as df
        import episode

        state = make_state(free_civ=4)
        # Non-empty construction queue MUST still surface idle_civ_factories when free_civ > 0!
        state["construction"]["queue"] = [{"state_id": 42, "building": "industrial_complex"}]
        state["research"]["candidates"] = [
            {"id": 345, "name": "concentrated_industry", "native_start_check_passed": True, "decision_info": {"template_start_year": 1936, "calendar_days_ahead": 0, "mutually_exclusive_peers": [{"id": 350, "name": "dispersed_industry"}]}},
            {"id": 350, "name": "dispersed_industry", "native_start_check_passed": False, "decision_info": {"template_start_year": 1936, "calendar_days_ahead": 0, "mutually_exclusive_peers": [{"id": 345, "name": "concentrated_industry"}]}},
        ]
        state["research"]["slots"][0] = {"slot": 0, "technology_id": 345, "technology": "concentrated_industry", "progress_raw": 1000, "decision_info": {"work_fraction_raw": 1000, "calendar_days_ahead": 0}}
        state["politics"]["diplomacy"]["war_justification"]["progress_observation"]["active"] = [
            {"target_country_id": 6, "target_tag": "POL", "state_id": 85, "progress_raw": 40000, "required_progress_raw": 100000, "estimated_remaining_days": 90},
        ]
        state["snapshot"]["capabilities"]["actions"] = {
            "available": False,
            "reason": "EVENT_CHOICE_ONLY",
            "allowed": ["events.choose", "events.dismiss_popup"],
        }
        state["events"]["pending_count"] = 1
        state["events"]["events"] = [{"id": 77, "title": "Anschluss", "requires_choice": True, "options": [{"index": 0, "can_select": True, "text": "OK"}]}]

        dig = sd.build_digest(state, slim=True)
        self.assertEqual(dig["digest_version"], "1.2")
        self.assertEqual(dig["alerts"]["idle_civ_factories"], 4)
        self.assertEqual(dig["alerts"]["capability_locked"]["reason"], "EVENT_CHOICE_ONLY")
        self.assertEqual(dig["domains"]["research"]["candidate_cols"], ["id", "name", "year", "ahead_days", "can_start", "xor"])
        self.assertEqual(dig["domains"]["politics"]["diplomacy"]["active_justifications"][0]["progress_pct"], 40.0)
        self.assertEqual(dig["domains"]["military"]["war"]["losing"], 1)

        # Validate that diplomacy.justification_options is caught locally under EVENT_CHOICE_ONLY instead of crashing natively!
        bad_dec = {
            "operation": "diplomacy.justification_options",
            "parameter": 6,
            "secondary": 0,
            "world": 2,
            "action_revision": 10,
            "reason": "justify",
        }
        with self.assertRaisesRegex(ValueError, "ACTION_BLOCKED_BY_CAPABILITY_GATE"):
            episode.validate_decision(state, bad_dec)
        fb = df.build_rejection_feedback(state, bad_dec, "ACTION_BLOCKED_BY_CAPABILITY_GATE")
        self.assertIn("events.choose", fb["hint"])

        xor_fb = df.build_rejection_feedback(
            state,
            {"operation": "research.start", "parameter": 1, "secondary": 350},
            "RESEARCH_START_CANDIDATE_NOT_ELIGIBLE",
        )
        self.assertIn("mutually exclusive", xor_fb["hint"])

    def test_pre_wait_setup_gate_frontline_guard_and_wartime_target_guards(self):
        import batch_helpers
        import decision_feedback as df
        import episode

        st = make_state(free_civ=10)
        st["production"]["available_military_factories"] = 3
        st["enforce_setup_alerts"] = True
        st["snapshot"]["capabilities"]["actions"]["allowed"] = [
            "time.wait",
            "construction.queue",
            "production.assign",
            "military.army_assign",
            "diplomacy.declare_war",
            "military.offensive_create",
            "military.plan_enable",
        ]
        st["research"]["time_wait"] = {"capability_catalog_version": 1, "max_hours": 720, "supported_actions": ["time.wait"]}
        st["military"]["units"][0]["combat"]["memberships"] = 0
        st["military"]["unassigned_unit_count"] = 1
        st["military"]["armies"] = {
            "available": True,
            "capability_catalog_version": 1,
            "catalog_complete": True,
            "supported_actions": [
                "military.army_assign",
                "military.frontline_options",
                "military.frontline_create",
                "military.offensive_options",
                "military.offensive_create",
                "military.plan_enable",
            ],
            "targets": [{
                "index": 1, "id": "a01", "members": [], "can_receive_unit": True, "eligible": True,
                "training": {"enabled": False, "all_members_owned_flat": True},
                "frontline_roots": {"orders": []},
                "battle_plan_tree": {"available": True, "orders": []},
            }],
        }
        w_dec = {"operation": "time.wait", "parameter": 24, "secondary": 0, "world": 2, "action_revision": 10, "reason": "wait"}
        with self.assertRaisesRegex(ValueError, "UNRESOLVED_SETUP_ALERTS_BLOCK_TIME_WAIT"):
            episode.validate_decision(st, w_dec)
        fb = df.build_rejection_feedback(st, w_dec, "UNRESOLVED_SETUP_ALERTS_BLOCK_TIME_WAIT")
        self.assertEqual(set(fb["unresolved_alerts"]), {"idle_civ_factories", "idle_mil_factories", "unassigned_divisions"})

        # Single-batch optimistic delta resolves civ + mil + unassigned_divisions before time.wait!
        cur = copy.deepcopy(st)
        for d in (
            {"operation": "construction.queue", "parameter": 42, "secondary": 20013, "world": 2, "action_revision": 10, "reason": "civ"},
            {"operation": "production.assign", "parameter": 0, "secondary": 13, "world": 2, "action_revision": 10, "reason": "mil"},
            {"operation": "military.army_assign", "parameter": 0, "secondary": 1, "unit": "0000000100000033", "world": 2, "action_revision": 10, "reason": "asg"},
            w_dec,
        ):
            episode.validate_decision(cur, d)
            if d["operation"] != "time.wait":
                batch_helpers.apply_optimistic_delta(cur, d["operation"], d["parameter"], d["secondary"], unit=d.get("unit"))

        # Non-deadlock check when no buildable locations remain despite free_civ > 0.
        st_no_loc = copy.deepcopy(cur)
        st_no_loc["construction"]["available_civilian_factories"] = 5
        st_no_loc["construction"]["locations"] = []
        episode.validate_decision(st_no_loc, w_dec)

        # Proactive armies_missing_frontline alert & WAR_DECLARATION_WITHOUT_FRONTLINE guard.
        dig_nf = sd.build_digest(cur, slim=True)
        self.assertEqual(dig_nf["alerts"]["armies_missing_frontline"], [1])
        self.assertEqual(dig_nf["domains"]["bot_strategy"]["military"]["armies_missing_frontline"], [1])
        cur["politics"]["diplomacy"] = {
            "available": True,
            "declaration": {"available": True},
            "supported_actions": ["diplomacy.declaration_options", "diplomacy.declare_war"],
            "targets": [{"country_id": 10, "tag": "POL", "at_war": False}, {"country_id": 12, "tag": "LIT", "at_war": False}],
            "war_justification": {"progress_observation": {"active": [], "finished_instances": [{"target_country_id": 10, "target": "POL"}]}},
        }
        cur["snapshot"]["session"] = {"id": "s1"}
        cur["declaration_options"] = {
            "available": True, "complete": True, "target_country_id": 10, "at_war": False,
            "context": {"session": {"id": "s1"}, "world": {"incarnation": 2}, "action_revision": 10},
            "options": [{"index": 1, "can_declare": True, "goal_type": "take_state"}],
            "frontier": {"available": True, "complete": True, "borders": [{"own_province": 11260, "enemy_province": 279}]},
        }
        decl_dec = {"operation": "diplomacy.declare_war", "parameter": 10, "secondary": 1, "world": 2, "action_revision": 10, "reason": "war"}
        with self.assertRaisesRegex(ValueError, "WAR_DECLARATION_WITHOUT_FRONTLINE"):
            episode.validate_decision(cur, decl_dec)

        # Neutral-target offensive_options enrichment + planning arrow allowed on offensive_create; OFFENSIVE_TARGET_NOT_AT_WAR on plan_enable in guided mode.
        cur["military"]["war_context"] = {"at_war": True}
        cur["politics"]["diplomacy"]["targets"][0]["at_war"] = True
        cur["military"]["armies"]["targets"][0]["frontline_roots"] = {"orders": [{"id": 7, "front_ref": "f_lit", "section": 0, "execution_enabled": False}]}
        cur["military"]["armies"]["targets"][0]["battle_plan_tree"] = {
            "available": True,
            "orders": [
                {"id": 7, "native_type": 2, "auxiliary": False, "execution_enabled": False, "provinces": [3280], "children": [8]},
                {"id": 8, "native_type": 1, "auxiliary": False, "execution_enabled": False, "provinces": [3288], "children": []},
            ],
        }
        cur["offensive_options"] = {
            "army_id": "a01", "army_index": 1,
            "context": {"session": {"id": "s1"}, "world": {"incarnation": 2}, "action_revision": 10},
            "options": [{"index": 1, "province": 3288, "controller": 12, "at_war_with_controller": False, "public_context": {"state_name": "Klaipeda", "victory_points": 3}}],
        }
        enr_off = sd.enrich_cached_option_payload("offensive_options", cur["offensive_options"], cur)
        self.assertEqual(enr_off["valid_wartime_targets"], 0)
        self.assertEqual(enr_off["warning"], "NO_TARGET_ON_CONTROLLER_AT_WAR")
        self.assertEqual(enr_off["options"][0]["controller_tag"], "LIT")
        self.assertEqual(enr_off["options"][0]["relation"], "neutral")
        off_dec = {"operation": "military.offensive_create", "parameter": 1, "secondary": 1, "world": 2, "action_revision": 10}
        episode.validate_decision(cur, off_dec)
        adv_off = episode.evaluate_offensive_target_advisory(cur, off_dec)
        self.assertEqual((adv_off or {}).get("code"), "PREWAR_OFFENSIVE_PLANNING_ARROW")
        with self.assertRaisesRegex(ValueError, "OFFENSIVE_TARGET_NOT_AT_WAR"):
            episode.validate_decision(cur, {"operation": "military.plan_enable", "parameter": 1, "secondary": 7, "world": 2, "action_revision": 10})

    def test_capitulation_detection_event_lock_clarity_and_justify_eta(self):
        import episode

        prev = make_state()
        prev["military"]["war_context"] = {"at_war": True}
        cur = make_state()
        cur["military"]["war_context"] = {"at_war": False, "capitulation": {"has_capitulated": False}}
        cur["military"]["units"] = []
        cur["events"]["popups"] = [
            {"id": 649459945, "kind": "CPeaceSummaryPopUpWindow", "title": "Treaty of Berlin", "description": "\x12GER\x11YPolish Germany\x11! was puppeted.\n"}
        ]
        cur["snapshot"]["capabilities"]["actions"] = {"available": False, "reason": "EVENT_CHOICE_ONLY", "allowed": ["events.choose"]}
        cur["production"]["resources"] = {"available": False}
        cur["military"]["air"] = {"available": False}
        dig = sd.build_digest(cur, prev_state=prev, slim=True)
        self.assertEqual(dig["alerts"]["country_capitulated"]["code"], "CAPITULATED")
        self.assertIn("Polish Germany was puppeted.", dig["domains"]["military"]["defeated_notice"])
        self.assertEqual(dig["meta"]["capability_lock_reason"], "EVENT_CHOICE_ONLY")
        self.assertIn("resources", dig["domains"]["production"]["locked_subdomains"])
        self.assertIn("air", dig["domains"]["military"]["locked_subdomains"])

        cur["country_defeated"] = dig["alerts"]["country_capitulated"]
        cur["snapshot"]["capabilities"]["actions"] = {"available": True, "allowed": ["time.wait"]}
        cur["research"]["time_wait"] = {"capability_catalog_version": 1, "max_hours": 720, "supported_actions": ["time.wait"]}
        with self.assertRaisesRegex(ValueError, "COUNTRY_CAPITULATED"):
            episode.validate_decision(cur, {"operation": "time.wait", "parameter": 24, "secondary": 0, "world": 2, "action_revision": 10})

    def test_paradox_escape_cleaning_preserves_body_text(self):
        self.assertEqual(sd.clean_text("\x12GERGermany"), "Germany")
        self.assertEqual(sd.clean_text("\x12SOV"), "")
        self.assertEqual(sd.clean_text("\x11建造"), "建造")
        self.assertEqual(sd.clean_text("\x11YMilitary Factory\x11! construction speed: 0.10000"), "Military Factory construction speed: 0.10000")
        self.assertEqual(sd.clean_text("\x12GER\x11YPolish Germany\x11! was puppeted.\n"), "Polish Germany was puppeted.")

    def test_compact_delta_alerts_trims_bulky_lists(self):
        raw_alerts = {
            "defense_plan_due": {
                "blocking": True,
                "reason": "unconfigured_at_war",
                "candidate_states": [{"state_id": i} for i in range(24)],
                "hint": "inspect defense",
            },
            "unguarded_coastal_ports": {
                "blocking": False,
                "count": 12,
                "en_route_count": 7,
                "ports": [{"province": i} for i in range(12)],
                "en_route_ports": [{"province": 100 + i} for i in range(7)],
                "recommended_area_defense_states": [117, 849],
            },
            "unassigned_division_ids": [f"u{i}" for i in range(20)],
        }
        compact = sd._compact_delta_alerts(raw_alerts)
        self.assertNotIn("candidate_states", compact["defense_plan_due"])
        self.assertEqual(compact["defense_plan_due"]["candidate_states_count"], 24)
        self.assertEqual(len(compact["unguarded_coastal_ports"]["ports"]), 5)
        self.assertTrue(compact["unguarded_coastal_ports"]["ports_truncated"])
        self.assertEqual(len(compact["unguarded_coastal_ports"]["en_route_ports"]), 5)
        self.assertTrue(compact["unguarded_coastal_ports"]["en_route_ports_truncated"])
        self.assertEqual(len(compact["unassigned_division_ids"]), 6)
        self.assertTrue(compact["unassigned_division_ids_truncated"])

    def test_pp_costs_advisor_evidence_research_info_war_scorecard_and_advisory_bot_omission(self):
        from unittest import mock

        state = make_state()
        state["politics"]["decisions"] = {
            "available": True,
            "decisions": [
                {
                    "id": 201,
                    "key": "war_bonds",
                    "political_power_cost_raw": "2500000",
                    "normal_select_supported": True,
                    "can_select": True,
                }
            ],
        }
        state["politics"]["advisors"] = {
            "available": True,
            "candidates": [
                {
                    "id": 7,
                    "name": "\x11YHjalmar Schacht\x11!",
                    "category": "political_advisor",
                    "traits": ["\x11Ycaptain_of_industry\x11!", "financial_expert", "extra_ignored"],
                    "trait_effects": [
                        {"key": "production_speed_industrial_complex_factor", "value_decimal": "0.10000"},
                        {"key": "consumer_goods_factor", "value_decimal": "-0.05"},
                        {"key": "third_effect_ignored", "value_decimal": "0.99"},
                    ],
                    "political_power_cost_raw": "15000000",
                    "installed": False,
                    "can_appoint": True,
                },
                {
                    "id": 8,
                    "name": "Rudolf Hess",
                    "category": "political_advisor",
                    "traits": ["silent_workhorse"],
                    "trait_effects": [
                        {
                            "trait": "silent_workhorse",
                            "values": [{"key": "political_power_factor", "value_decimal": "0.15"}],
                        }
                    ],
                    "political_power_cost_raw": "15000000",
                    "installed": False,
                    "can_appoint": True,
                },
            ],
        }
        state["research"]["candidates"] = [
            {"id": 10, "name": "basic_machine_tools", "native_start_check_passed": True, "decision_info": {"template_start_year": 1936, "calendar_days_ahead": 0}},
            {"id": 11, "name": "computing_machine", "native_start_check_passed": True, "decision_info": {"template_start_year": 1938, "calendar_days_ahead": 727}},
            {"id": 12, "name": "construction1", "native_start_check_passed": True, "decision_info": {"template_start_year": 1936, "calendar_days_ahead": 0}},
            {"id": 13, "name": "concentrated_industry", "native_start_check_passed": True, "decision_info": {"template_start_year": 1936, "calendar_days_ahead": 0}},
        ]
        state["localization"] = {
            "entries": {
                "VICTORY_POINTS_6334": "Berlin",
                "STATE_64": "Brandenburg",
                "STATE_65": "Saxony",
            }
        }
        state["map"] = {
            "available": True,
            "provinces": [
                {"id": 6334, "s": 64},
                {"id": 6400, "s": 65},
            ],
        }
        state["military"]["units"][1]["logistics"] = {
            "available": True,
            "supply": {"native_status_ratio_raw": 50000, "scale": 100000},
        }
        import strategic_planner
        strategic_planner.ensure_strategic_plan(state)
        state["strategic_plan"]["territory"] = {"lost": [6335, 6336], "gained": [6500]}
        state["production"]["fuel"] = {
            "available": True,
            "capacity_ratio_raw": 50000,
            "stock_q15_raw": str(32768 * 500),
            "daily_net_q15_raw": str(-32768 * 25),
        }

        state["guard_mode"] = "advisory"
        slim_adv = sd.build_digest(state, slim=True)
        full_adv = sd.build_digest(state, slim=False)

        # 1. Human-readable PP costs on changeable_laws and decisions
        slim_law = slim_adv["domains"]["politics"]["changeable_laws"][0]
        full_law = full_adv["domains"]["politics"]["changeable_laws"][0]
        self.assertEqual(slim_law["pp_cost"], 150.0)
        self.assertNotIn("cost_raw", slim_law)
        self.assertEqual(full_law["pp_cost"], 150.0)
        self.assertEqual(full_law["cost_raw"], "15000000")

        slim_dec = slim_adv["domains"]["politics"]["decisions"][0]
        full_dec = full_adv["domains"]["politics"]["decisions"][0]
        self.assertEqual(slim_dec["pp_cost"], 25.0)
        self.assertEqual(slim_dec["pp_raw"], "2500000")
        self.assertEqual(full_dec["pp_cost"], 25.0)
        self.assertEqual(full_dec["pp_raw"], "2500000")

        # 2a. Slim advisors include cleaned traits (<=2) & concise effects (<=2)
        advisors = slim_adv["domains"]["politics"]["advisors"]
        self.assertEqual(advisors[0]["traits"], ["captain_of_industry", "financial_expert"])
        self.assertEqual(
            advisors[0]["effects"],
            ["production_speed_industrial_complex_factor: +0.1", "consumer_goods_factor: -0.05"],
        )
        self.assertEqual(advisors[1]["traits"], ["silent_workhorse"])
        self.assertEqual(advisors[1]["effects"], ["political_power_factor: +0.15"])

        # 2b. Research candidates include candidate_info with est_days and modifier labels
        cinfo = slim_adv["domains"]["research"]["candidate_info"]
        self.assertEqual(cinfo["basic_machine_tools"]["effects"], ["+10% max_eff"])
        self.assertIsInstance(cinfo["basic_machine_tools"]["est_days"], int)
        self.assertGreater(cinfo["basic_machine_tools"]["est_days"], 0)
        self.assertEqual(cinfo["computing_machine"]["effects"], ["+5% research_speed"])
        self.assertEqual(cinfo["construction1"]["effects"], ["+10% build_speed"])
        self.assertEqual(cinfo["concentrated_industry"]["effects"], ["+15% factory_output"])

        # Resilient when hoi4_defines lookup raises
        with mock.patch("hoi4_defines.get_tech_metadata", side_effect=OSError("missing")):
            fallback_res = sd._digest_research(
                state["research"], None, force_candidates=True, max_candidates=12, slim=True, snapshot=state["snapshot"]
            )
            self.assertIn("candidates", fallback_res)

        # 3. prov_names & war_scorecard in military digest
        mil = slim_adv["domains"]["military"]
        self.assertEqual(mil["prov_names"][6334], "Berlin (Brandenburg)")
        self.assertEqual(mil["prov_names"][6400], "Saxony")
        self.assertLessEqual(len(mil["prov_names"]), 20)
        sc = mil["war_scorecard"]
        self.assertEqual(sc["battles_total"], 1)
        self.assertEqual(sc["battles_winning"], 0)
        self.assertEqual(sc["battles_losing"], 1)
        self.assertEqual(sc["battle_win_ratio"], 0.0)
        self.assertEqual(sc["low_org_divisions"], 1)
        self.assertEqual(sc["low_supply_divisions"], 1)
        self.assertEqual(sc["recent_lost_provinces"], 2)
        self.assertEqual(sc["recent_gained_provinces"], 1)
        self.assertEqual(sc["fuel_days_remaining"], 20)

        # Peacetime omits war_scorecard; positive fuel omits fuel_days_remaining
        state_pos_fuel = copy.deepcopy(state)
        state_pos_fuel["production"]["fuel"]["daily_net_q15_raw"] = str(32768 * 10)
        state_pos_fuel["military"]["combat_context"]["battles"] = []
        sc_pos = sd.build_digest(state_pos_fuel, slim=True)["domains"]["military"]["war_scorecard"]
        self.assertNotIn("fuel_days_remaining", sc_pos)
        self.assertIsNone(sc_pos["battle_win_ratio"])

        state_peace = copy.deepcopy(state)
        state_peace["military"]["war_context"] = {"at_war": False}
        self.assertNotIn("war_scorecard", sd.build_digest(state_peace, slim=True)["domains"]["military"])

        # 4. bot_strategy omitted in guard_mode='advisory' slim digest, kept elsewhere
        self.assertNotIn("bot_strategy", slim_adv["domains"])
        self.assertIn("bot_strategy", full_adv["domains"])
        explicit_bs = sd.build_digest(state, slim=True, sections=("bot_strategy",))
        self.assertIn("bot_strategy", explicit_bs["domains"])
        inspected_bs = sd.extract_domain_detail(state, "bot_strategy")
        self.assertEqual(inspected_bs["country"], "GER")

        state["guard_mode"] = "guided"
        slim_guided = sd.build_digest(state, slim=True)
        self.assertIn("bot_strategy", slim_guided["domains"])

    def test_day1_upcoming_politics_plan_assign_hint_and_deploy_alert_sync(self):
        state = make_state()
        state["politics"]["political_power_raw"] = "188000"  # 1.88 PP on Day 1
        state["politics"]["laws"] = [
            {"id": 10, "name": "volunteer_only", "group": "conscription", "installed": True, "can_select": False},
            {"id": 11, "name": "partial_economic_mobilisation", "group": "economy", "installed": False, "can_select": False, "allowed": True, "available": True, "cost_raw": "15000000"},
            {"id": 12, "name": "limited_conscription", "group": "conscription", "installed": False, "can_select": False, "allowed": True, "available": True, "cost_raw": "15000000"},
            {"id": 13, "name": "disallowed_law", "group": "trade", "installed": False, "can_select": False, "allowed": False, "cost_raw": "15000000"},
        ]
        state["politics"]["advisors"] = {
            "available": True,
            "candidates": [
                {"id": 1, "name": "Chen Jitang", "category": "theorist", "traits": ["military_theorist"], "trait_effects": [], "political_power_cost_raw": "15000000", "installed": False, "can_appoint": False},
                {"id": 2, "name": "Xiao Yisu", "category": "high_command", "traits": ["army_infantry_2"], "trait_effects": [], "political_power_cost_raw": "15000000", "installed": False, "can_appoint": False},
            ],
        }
        state["politics"]["decisions"] = {
            "available": True,
            "decisions": [
                {"id": 309, "key": "CHI_army_reform", "political_power_cost_raw": "0", "normal_select_supported": True, "can_select": False},
            ],
        }
        dig = sd.build_digest(state, slim=True)
        pol = dig["domains"]["politics"]
        self.assertEqual(pol["changeable_laws"], [])
        self.assertEqual([x["name"] for x in pol["upcoming_laws"]], ["partial_economic_mobilisation", "limited_conscription"])
        self.assertFalse(pol["upcoming_laws"][0]["affordable"])
        self.assertEqual([a["name"] for a in pol["advisors"]], ["Chen Jitang", "Xiao Yisu"])
        self.assertFalse(pol["advisors"][0]["affordable"])
        self.assertEqual([d["key"] for d in pol["upcoming_decisions"]], ["CHI_army_reform"])
        self.assertFalse(pol["upcoming_decisions"][0]["affordable"])

        insp_dec = sd.extract_domain_detail(state, "politics", filter_id="decisions", compact=True)
        self.assertEqual(insp_dec["upcoming_decisions"][0]["key"], "CHI_army_reform")

        # undeployed_divisions_ready must not fire when deploy_check_available=False / can_deploy=False / deploy_ready empty
        state["military"]["training"] = {
            "available": True,
            "queue": [
                {"index": 0, "lines": [{"index": 0, "deploy_check_available": False, "native_deploy_allowed": True}]},
                {"index": 1, "lines": [{"index": 0, "deploy_check_available": True, "can_deploy": False, "native_deploy_allowed": True}]},
            ],
        }
        dig_no_deploy = sd.build_digest(state, slim=True)
        self.assertNotIn("undeployed_divisions_ready", dig_no_deploy["alerts"])
        self.assertNotIn("deploy_ready", dig_no_deploy["domains"]["military"]["training"])

        state["military"]["training"]["queue"][0]["lines"][0]["deploy_check_available"] = True
        dig_ready = sd.build_digest(state, slim=True)
        self.assertEqual(dig_ready["alerts"]["undeployed_divisions_ready"], [{"group": 0, "line": 0}])
        self.assertEqual(dig_ready["domains"]["military"]["training"]["deploy_ready"], [{"group": 0, "line": 0}])

        # frontline_supply_refill_ready hint uses plan_assign(0, <order_id>, unit=<unit_id>)
        norm = sd._normalize_supply_refill_alert({
            "armies": [{"army": 1}],
            "hint": "Attach them via `military.plan_assign(army_index, root_front_id, unit=...)` when ready.",
        })
        self.assertIn("military.plan_assign(0, <order_id>, unit=<unit_id>)", norm["hint"])
        self.assertNotIn("plan_assign(army_index", norm["hint"])

    def test_eligible_except_funds_advisors_and_unaffordable_ideas_visible(self):
        state = make_state()
        state["politics"]["political_power_raw"] = "188000"  # 1.88 PP
        state["politics"]["advisors"] = {
            "available": True,
            "candidates": [
                # 5 CP-selectable non-political advisors (so len(adv_selectable) >= 4)
                {"id": 1, "name": "Chief A", "category": "army_chief", "traits": [], "trait_effects": [], "political_power_cost_raw": "0", "command_power_cost_raw": "2000000", "installed": False, "can_appoint": True},
                {"id": 2, "name": "Chief B", "category": "navy_chief", "traits": [], "trait_effects": [], "political_power_cost_raw": "0", "command_power_cost_raw": "2000000", "installed": False, "can_appoint": True},
                {"id": 3, "name": "Chief C", "category": "air_chief", "traits": [], "trait_effects": [], "political_power_cost_raw": "0", "command_power_cost_raw": "2000000", "installed": False, "can_appoint": True},
                {"id": 4, "name": "HC A", "category": "high_command", "traits": [], "trait_effects": [], "political_power_cost_raw": "0", "command_power_cost_raw": "2000000", "installed": False, "can_appoint": True},
                {"id": 5, "name": "HC B", "category": "high_command", "traits": [], "trait_effects": [], "political_power_cost_raw": "0", "command_power_cost_raw": "2000000", "installed": False, "can_appoint": True},
                # Already installed advisor
                {"id": 6, "name": "Installed Advisor", "category": "political_advisor", "traits": [], "trait_effects": [], "political_power_cost_raw": "15000000", "installed": True, "can_appoint": False},
                # Theorist eligible_except_funds before political advisors in raw order
                {"id": 7, "name": "Theorist X", "category": "theorist", "traits": [], "trait_effects": [], "political_power_cost_raw": "15000000", "installed": False, "can_appoint": False, "eligible_except_funds": True},
                # 150-PP political advisors with eligible_except_funds=True
                {"id": 8, "name": "T.V. Soong", "category": "political_advisor", "traits": ["financial_expert"], "trait_effects": [], "political_power_cost_raw": "15000000", "installed": False, "can_appoint": False, "eligible_except_funds": True},
                {"id": 9, "name": "Silent Workhorse", "category": "political_advisor", "traits": ["silent_workhorse"], "trait_effects": [], "political_power_cost_raw": "15000000", "installed": False, "can_appoint": False, "eligible_except_funds": True},
            ],
        }
        state["politics"]["ideas_available"] = True
        state["politics"]["ideas"] = [
            {"id": 50, "key": "chi_industrial_concern", "group": "industrial_concern", "category": "research_production", "currency": "political_power", "cost": 150, "installed": False, "can_select": False, "affordable": False, "allowed": True, "available": True},
        ]

        slim_dig = sd.build_digest(state, slim=True)
        slim_advs = slim_dig["domains"]["politics"]["advisors"]
        slim_names = [a["name"] for a in slim_advs]
        self.assertIn("T.V. Soong", slim_names)
        self.assertIn("Silent Workhorse", slim_names)
        # Political advisors prioritized first among upcoming even after 5 selectable CP advisors
        upcoming_rows = [a for a in slim_advs if a.get("eligible_except_funds")]
        self.assertEqual([a["name"] for a in upcoming_rows[:2]], ["T.V. Soong", "Silent Workhorse"])
        self.assertFalse(upcoming_rows[0]["affordable"])

        # Non-slim inspect surfaces all eligible_except_funds advisors and unaffordable allowed+available ideas
        insp_adv = sd.extract_domain_detail(state, "politics", filter_id="advisors", compact=True)
        by_name = {a["name"]: a for a in insp_adv["advisors"]}
        self.assertIn("T.V. Soong", by_name)
        self.assertTrue(by_name["T.V. Soong"]["eligible_except_funds"])
        self.assertFalse(by_name["T.V. Soong"]["affordable"])
        self.assertNotIn("eligible_except_funds", by_name["Installed Advisor"])
        self.assertNotIn("affordable", by_name["Installed Advisor"])

        insp_ideas = sd.extract_domain_detail(state, "politics", filter_id="ideas", compact=True)
        self.assertEqual([i["key"] for i in insp_ideas["ideas"]], ["chi_industrial_concern"])
        self.assertFalse(insp_ideas["ideas"][0]["affordable"])

    def test_impassable_lake_excluded_and_province_state_lookup_fixed(self):
        import tempfile
        import map_and_tree_intel as mti
        import theater_map

        with tempfile.TemporaryDirectory() as tmp:
            groot = Path(tmp)
            (groot / "map").mkdir(parents=True)
            (groot / "history" / "states").mkdir(parents=True)
            (groot / "map" / "definition.csv").write_text(
                "0;0;0;0;sea;false;unknown;0\n"
                "605;1;2;3;land;false;plains;1\n"
                "606;2;3;4;land;false;plains;1\n"
                "13142;3;4;5;lake;false;lakes;0\n"
                "13144;4;5;6;lake;false;lakes;0\n",
                encoding="utf-8",
            )
            # Deliberately create State 605 (wrong state colliding with province ID 605) and State 613 (actual state of province 605)
            (groot / "history" / "states" / "605-WrongState.txt").write_text(
                "state = { id = 605 provinces = { 9991 9992 } }\n", encoding="utf-8"
            )
            (groot / "history" / "states" / "613-Jiangsu.txt").write_text(
                "state = { id = 613 provinces = { 605 606 } }\n", encoding="utf-8"
            )

            state = make_state()
            state["localization"] = {"entries": {"STATE_605": "WrongState", "STATE_613": "Jiangsu"}}
            state["politics"]["diplomacy"] = {"targets": [{"country_id": 2, "tag": "JAP", "at_war": True}]}
            state["map"] = {
                "available": True,
                "own_country_id": 1,
                "own_tag": "CHI",
                "countries": {"1": "CHI", "2": "JAP"},
                "terrains": ["Plains", "Lake", "Forest"],
                "provinces": [
                    {"id": 605, "s": 613, "o": 1, "c": 1, "t": 0, "vp": 5, "e": [[606, 0], [13142, 0]]},
                    {"id": 606, "s": 613, "o": 1, "c": 2, "t": 2, "vp": 1, "e": [[605, 0], [13144, 0]]},
                    {"id": 13142, "s": 613, "o": 1, "c": 2, "t": 1, "vp": 0, "e": [[605, 0]]},
                    {"id": 13144, "s": 613, "o": 1, "c": 1, "t": 1, "vp": 0, "e": [[606, 0]]},
                ],
            }
            state["military"]["units"] = [{"id": "0000000100000001", "province": 605, "destination": 0}]
            state["military"]["armies"] = {
                "available": True,
                "targets": [{
                    "index": 1,
                    "id": "a1",
                    "members": ["0000000100000001"],
                    "battle_plan_tree": {
                        "orders": [{"id": 1, "native_type": 2, "auxiliary": False, "provinces": [605, 13142, 13144]}],
                    },
                }],
            }

            self.assertTrue(mti._is_impassable_lake_province({"t": 1}, ["Plains", "Lake"]))
            self.assertTrue(mti._is_impassable_lake_province({"t": 0}, ["太湖 (Lake)"]))
            self.assertFalse(mti._is_impassable_lake_province({"t": 0}, ["Plains", "Lake"]))

            g = mti.analyze_runtime_map_graph(state, game_root=groot)
            self.assertEqual(g["land_province_count"], 2)
            self.assertEqual(g["own_province_count"], 1)

            fl = mti.analyze_frontlines(state, game_root=groot)
            self.assertEqual(fl["per_army"][1]["front_provinces"], 1)
            self.assertNotIn("critical_gaps", fl["per_army"][1])
            self.assertIsNone(fl["gap_alert"])
            self.assertIsNone(fl["unguarded_enemy_front"])

            tmap = theater_map.build_theater_map(
                state,
                game_root=groot,
                coords_override={605: (10.0, 10.0), 606: (20.0, 10.0), 13142: (12.0, 12.0), 13144: (18.0, 12.0)},
            )
            self.assertEqual(tmap["main_theater"]["critical_gaps"], 0)
            self.assertEqual(tmap["main_theater"]["own_provinces"], 1)

            q = mti.inspect_map_query(state, "province:605", game_root=groot)
            self.assertEqual(q["province"]["state_id"], 613)
            self.assertEqual(q["state"]["id"], 613)
            self.assertEqual([n["to"] for n in q["province"]["runtime_neighbors"]], [606])

    def test_recommended_calculators_zero_spam_and_high_snr_hooks(self):
        import hoi4_calculators

        # 1) Clean peacetime state with 100% supply, 0 idle civs, PP < 140, healthy fleet, active war_plan -> ZERO spam
        quiet_state = make_state(idle_research=False, focus_current={"focus": 401, "name": "GER_rhineland"}, free_civ=0)
        quiet_state["snapshot"]["state"]["date"] = {"raw": 20000, "year": 1938, "month": 6, "day": 1, "hour": 1}
        quiet_state["production"]["available_military_factories"] = 0
        quiet_state["politics"]["political_power_raw"] = "8000000"  # 80 PP < 140
        quiet_state["politics"]["laws"] = [
            {"id": 10, "name": "volunteer_only", "group": "conscription", "installed": True, "can_select": False},
            {"id": 11, "name": "export_focus", "group": "trade", "installed": True, "can_select": False},
            {"id": 12, "name": "partial_economic_mobilisation", "group": "economy", "installed": True, "can_select": False},
        ]
        quiet_state["military"] = {
            "war_context": {"at_war": False},
            "units": [{"id": UNIT_A, "province": 100, "logistics": {"available": True, "supply": {"native_status_ratio_raw": 100000, "scale": 100000}}}],
            "supply_nodes": {"available": True, "nodes": [{"province": 100, "state_id": 42, "motorization_level": 0, "can_set_motorization": True}]},
            "navy": {"available": True, "fleets": [{"id": "f1", "task_forces": [{"id": "tf1", "ships": ["destroyer_1", "destroyer_1", "destroyer_1", "destroyer_1", "battleship_1"]}]}]},
            "air": {"available": True, "wings": []},
            "training": {"available": True, "army_xp_raw": 1000000, "army_xp_scale": 100000},
        }
        quiet_state["inventory"] = {
            "available": True,
            "entries": [{"equipment": "motorized_equipment_1", "quantity": 120}, {"equipment": "train_equipment_1", "quantity": 40}],
        }
        quiet_state["strategic_plan"] = {
            "current_plan": {"war_plan": [{"target_tag": "POL", "not_before": "1939-09-01", "expected_enemies": []}]}
        }
        quiet_dig = sd.build_digest(quiet_state, slim=True)
        self.assertNotIn("recommended_calculators", quiet_dig["alerts"])
        for k in list(quiet_dig["alerts"].keys()):
            self.assertFalse(k.endswith("_calc_hint") or k == "war_countdown_hint", f"Unexpected noisy alert {k}")
        self.assertNotIn("xp_calc_hint", quiet_dig["domains"]["politics"])
        self.assertEqual(hoi4_calculators.recommend_calculators_for_state(quiet_state), [])

        # 2) Wartime CHI vs JAP: encirclement_planner (98), capitulation_planner (92, JAP_sue_for_peace_CHI), combat_whatif (88)
        war_state = copy.deepcopy(quiet_state)
        war_state["snapshot"]["state"]["player_country"] = {"id": 1, "tag": "CHI"}
        war_state["research"]["country"] = {"id": 1, "tag": "CHI"}
        war_state["politics"]["diplomacy"] = {
            "available": True,
            "war_opponents": [{"country_id": 2, "tag": "JAP", "at_war": True}],
            "targets": [{"country_id": 2, "tag": "JAP", "at_war": True}],
        }
        war_state["military"]["war_context"] = {"at_war": True, "opponents": [{"tag": "JAP"}]}
        war_state["military"]["combat_context"] = {
            "available": True,
            "battles": [{"id": "b1", "province": 101, "terrain_name": "Mountain", "native_progress_text": "Losing (25%)"}],
        }
        war_state["military"]["units"] = [
            {"id": UNIT_A, "province": 101, "combat": {"memberships": 1}, "logistics": {"available": True, "supply": {"native_status_ratio_raw": 65000, "scale": 100000}}},
            {"id": UNIT_B, "province": 103, "combat": {"memberships": 0}, "logistics": {"available": True, "supply": {"native_status_ratio_raw": 100000, "scale": 100000}}},
        ]
        war_state["map"] = {
            "available": True,
            "own_country_id": 1,
            "own_tag": "CHI",
            "countries": {"1": "CHI", "2": "JAP"},
            "terrains": ["plains", "mountain"],
            "state_cores": {"608": [1], "609": [1], "282": [2], "598": [2]},
            "provinces": [
                {"id": 100, "s": 608, "o": 1, "c": 1, "vp": 20, "t": 0, "e": [[101, 0], [102, 0]]},
                {"id": 101, "s": 609, "o": 1, "c": 1, "vp": 5, "t": 1, "e": [[100, 0], [201, 0]]},
                {"id": 102, "s": 609, "o": 1, "c": 1, "vp": 1, "t": 0, "e": [[100, 0], [103, 0], [201, 0]]},
                {"id": 103, "s": 609, "o": 1, "c": 1, "vp": 1, "t": 0, "e": [[102, 0], [202, 0]]},
                {"id": 200, "s": 282, "o": 2, "c": 2, "vp": 50, "coast": True, "port": True, "t": 0, "e": [[201, 0]]},
                {"id": 201, "s": 598, "o": 2, "c": 2, "vp": 2, "t": 0, "e": [[200, 0], [101, 0], [102, 0], [202, 0]]},
                {"id": 202, "s": 598, "o": 2, "c": 2, "vp": 3, "t": 0, "e": [[201, 0], [203, 0], [103, 0]]},
                {"id": 203, "s": 598, "o": 2, "c": 2, "vp": 2, "t": 0, "e": [[202, 0]]},
                {"id": 210, "s": 598, "o": 2, "c": 2, "vp": 5, "t": 0, "e": [[100, 0]]},
            ],
        }
        war_state["world_live"] = {
            "available": True,
            "countries": [
                {"country_id": 1, "tag": "CHI", "capital_state_id": 608, "at_war": True, "war_enemy_tags": ["JAP"]},
                {"country_id": 2, "tag": "JAP", "capital_state_id": 282, "is_major": True, "at_war": True, "war_enemy_tags": ["CHI"]},
            ],
        }
        war_dig = sd.build_digest(war_state, slim=True)
        war_recs = war_dig["alerts"].get("recommended_calculators") or []
        self.assertEqual(len(war_recs), 3)
        self.assertEqual([r["calculator"] for r in war_recs], ["encirclement_planner", "capitulation_planner", "combat_whatif"])
        self.assertGreater(war_recs[0]["priority"], war_recs[1]["priority"])
        self.assertGreater(war_recs[1]["priority"], war_recs[2]["priority"])
        self.assertIn("cut-off enemy pocket", war_recs[0]["hook"])
        self.assertIn("neck risk", war_recs[0]["hook"])
        self.assertIn("JAP_sue_for_peace_CHI", war_recs[1]["hook"])
        self.assertIn("1 losing battle", war_recs[2]["hook"])
        self.assertIn("101", war_recs[2]["hook"])

        # 3) Peacetime CHI vs GXC own-core early_war_roi_planner hook (even in 1936 with a war_plan)
        chi_peace = copy.deepcopy(quiet_state)
        chi_peace["snapshot"]["state"]["date"] = {"raw": 100, "year": 1936, "month": 3, "day": 1, "hour": 1}
        chi_peace["snapshot"]["state"]["player_country"] = {"id": 1, "tag": "CHI"}
        chi_peace["research"]["country"] = {"id": 1, "tag": "CHI"}
        chi_peace["politics"]["diplomacy"] = {"available": True, "targets": [{"country_id": 2, "tag": "GXC"}]}
        chi_peace["map"] = {
            "available": True,
            "own_country_id": 1,
            "own_tag": "CHI",
            "countries": {"1": "CHI", "2": "GXC"},
            "state_cores": {"608": [1], "592": [1, 2], "593": [1, 2]},
            "provinces": [
                {"id": 100, "s": 608, "o": 1, "c": 1, "vp": 20, "e": [[101, 0]]},
                {"id": 101, "s": 592, "o": 2, "c": 2, "vp": 15, "e": [[100, 0], [102, 0]]},
                {"id": 102, "s": 593, "o": 2, "c": 2, "vp": 10, "e": [[101, 0]]},
            ],
        }
        chi_peace["world_live"] = {
            "available": True,
            "countries": [
                {"country_id": 1, "tag": "CHI", "capital_state_id": 608, "at_war": False},
                {"country_id": 2, "tag": "GXC", "capital_state_id": 592, "at_war": False},
            ],
        }
        ew_dig = sd.build_digest(chi_peace, slim=True)
        ew_recs = ew_dig["alerts"].get("recommended_calculators") or []
        self.assertTrue(any(r["calculator"] == "early_war_roi_planner" for r in ew_recs))
        ew_item = next(r for r in ew_recs if r["calculator"] == "early_war_roi_planner")
        self.assertIn("GXC", ew_item["hook"])
        self.assertIn("+2 own-core states", ew_item["hook"])

        # 4) Fleet < 4:1 screening deficit triggers equipment_designer_optimizer
        bad_fleet = copy.deepcopy(quiet_state)
        bad_fleet["military"]["navy"] = {
            "available": True,
            "fleets": [{"id": "f1", "task_forces": [{"id": "tf1", "ships": ["destroyer_1", "battleship_1"]}]}],
        }
        fleet_recs = sd.build_digest(bad_fleet, slim=True)["alerts"].get("recommended_calculators") or []
        self.assertEqual([r["calculator"] for r in fleet_recs], ["equipment_designer_optimizer"])
        self.assertIn("<4:1", fleet_recs[0]["hook"])

        # 5) Low-supply division triggers supply_logistics_planner (while 100% supply does not)
        low_sup = copy.deepcopy(quiet_state)
        low_sup["military"]["units"] = [
            {"id": UNIT_A, "province": 100, "logistics": {"available": True, "supply": {"native_status_ratio_raw": 55000, "scale": 100000}}}
        ]
        sup_recs = sd.build_digest(low_sup, slim=True)["alerts"].get("recommended_calculators") or []
        self.assertEqual([r["calculator"] for r in sup_recs], ["supply_logistics_planner"])
        self.assertIn("1 low-supply div(s)", sup_recs[0]["hook"])

        # 6) Severe wartime supply crisis (>=5 low-supply divs) must NOT be crowded out of Top-3!
        crisis_war = copy.deepcopy(war_state)
        crisis_war["military"]["units"] = [
            {
                "id": f"0000000{i}00000001",
                "province": 101 if i < 3 else 103,
                "combat": {"memberships": 1 if i == 0 else 0},
                "logistics": {"available": True, "supply": {"native_status_ratio_raw": 50000, "scale": 100000}},
            }
            for i in range(6)
        ]
        crisis_recs = hoi4_calculators.recommend_calculators_for_state(crisis_war, max_items=3)
        self.assertEqual(len(crisis_recs), 3)
        self.assertIn("supply_logistics_planner", [r["calculator"] for r in crisis_recs])
        sup_item = next(r for r in crisis_recs if r["calculator"] == "supply_logistics_planner")
        self.assertEqual(sup_item["priority"], 96)


if __name__ == "__main__":
    unittest.main()

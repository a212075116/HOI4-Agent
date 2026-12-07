"""Offline unit tests for Paradox HOI4 bot strategy advisor and digest wiring."""

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
TOOLS_DIR = ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import bot_strategy  # noqa: E402
import state_digest  # noqa: E402


def _sample_state(
    *,
    tag="GER",
    year=1936,
    at_war=False,
    war_just=False,
    peace_pending=False,
    deploy_allowed=False,
    advisors_available=False,
):
    return {
        "capture_scope": "full",
        "snapshot": {
            "world": {"incarnation": 1},
            "action_revision": 4,
            "time": {"paused": True},
            "state": {
                "date": {"year": year, "month": 3, "day": 1},
                "player_country": {"tag": tag, "name": "Germany"},
            },
            "capabilities": {
                "actions": {"available": True, "allowed": ["focus.select", "research.start"]}
            },
        },
        "focus": {
            "current": 0,
            "candidates": [
                {"focus": 10, "name": "GER_construct_the_reichsautobahn", "selectable_now": True},
                {"focus": 11, "name": "GER_the_four_year_plan", "selectable_now": True},
            ],
        },
        "research": {
            "slots": [{"slot": 0, "technology_id": 0}],
            "candidates": [
                {
                    "id": 201,
                    "name": "basic_machine_tools",
                    "native_start_check_passed": True,
                    "decision_info": {"calendar_days_ahead": 0},
                },
                {
                    "id": 202,
                    "name": "advanced_computing_far_future",
                    "native_start_check_passed": True,
                    "decision_info": {"calendar_days_ahead": 2500},
                },
            ],
        },
        "construction": {"available_civilian_factories": 8},
        "production": {
            "available_military_factories": 3,
            "lines": [
                {"line": 0, "equipment": "infantry_equipment_1", "requested_factories": 2}
            ],
        },
        "military": {
            "war_context": {"at_war": at_war},
            "units": [
                {
                    "id": "0000000100000001",
                    "province": 6521,
                    "readiness": {"organization_ratio_raw": 10000},
                    "exercise": {},
                }
            ],
            "armies": {
                "targets": [
                    {
                        "index": 1,
                        "frontline_roots": {"orders": [{"id": 7}]},
                        "battle_plan_tree": {
                            "orders": [
                                {"id": 8, "native_type": 2, "auxiliary": False, "execution_enabled": False}
                            ]
                        },
                    }
                ]
            },
            "training": {
                "available": True,
                "queued_manpower": 1000,
                "queue": [{"index": 0, "lines": [{"index": 0, "native_deploy_allowed": deploy_allowed}]}],
            },
        },
        "politics": {
            "political_power_raw": "16000000",
            "fixed_scale": 100000,
            "laws": [
                {"id": 51, "name": "war_economy", "group": "economy", "can_select": True, "installed": False}
            ],
            "advisors": {
                "available": advisors_available,
                "candidates": [{"id": 99, "name": "hjalmar_schacht", "can_appoint": True, "installed": False}],
            },
            "diplomacy": {
                "war_justification": {"progress_observation": {"active": war_just, "finished_instances": []}}
            },
            "peace": {
                "pending": peace_pending,
                "score_available": 100,
                "can_submit": True,
                "can_done": False,
                "options": [
                    {
                        "target_country": 2,
                        "target_tag": "POL",
                        "state_id": 85,
                        "price": 45,
                        "selectable": True,
                        "already_selected": False,
                    }
                ],
            },
        },
    }


class BotStrategyTests(unittest.TestCase):
    def test_offline_baseline_heuristics_and_phases(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_root = Path(tmp) / "empty_hoi4"
            fake_root.mkdir()
            advice = bot_strategy.build_bot_advice(
                _sample_state(year=1936, deploy_allowed=True, advisors_available=False),
                game_root=fake_root,
            )
            self.assertEqual(advice["source"], "builtin_paradox_baseline")
            self.assertEqual(advice["phase"], "peace_buildup")
            self.assertEqual(advice["focus_priority"][0]["name"], "GER_the_four_year_plan")
            self.assertEqual(advice["research"]["recommended"][0]["id"], 201)
            self.assertEqual(len(advice["research"]["recommended"]), 1)
            self.assertEqual(advice["economy"]["queue_building"], "civilian_factory")
            self.assertEqual(advice["military"]["deployable_lines"], [{"group": 0, "line": 0}])
            self.assertEqual(advice["military"]["weak_org_units"], 1)
            self.assertNotIn("available_advisors", advice["politics"])
            self.assertEqual(advice["politics"]["priority_laws"][0]["id"], 51)

            war_advice = bot_strategy.build_bot_advice(
                _sample_state(year=1939, at_war=True, advisors_available=True),
                game_root=fake_root,
            )
            self.assertEqual(war_advice["phase"], "active_war")
            self.assertEqual(war_advice["economy"]["queue_building"], "military_factory")
            self.assertEqual(war_advice["military"]["plans_ready_to_enable"], [{"army_index": 1, "order_id": 8}])
            self.assertEqual(war_advice["politics"]["available_advisors"][0]["id"], 99)

            peace_advice = bot_strategy.build_bot_advice(
                _sample_state(peace_pending=True),
                game_root=fake_root,
            )
            self.assertEqual(peace_advice["phase"], "peace_conference")
            self.assertEqual(peace_advice["peace"]["affordable_states"][0]["state_id"], 85)

    def test_parses_paradox_common_files_when_present(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "hoi4"
            (root / "common" / "defines").mkdir(parents=True)
            (root / "common" / "ai_strategy_plans").mkdir(parents=True)
            (root / "common" / "ai_strategy").mkdir(parents=True)
            (root / "common" / "ai_focuses").mkdir(parents=True)
            (root / "common" / "defines" / "00_defines.lua").write_text(
                "NAI = {\n  ORG_UNIT_STRONG = 0.82\n  MAX_AHEAD_RESEARCH_PENALTY = 2\n}\n",
                encoding="utf-8",
            )
            (root / "common" / "ai_strategy_plans" / "GER_historical_strategy_plan.txt").write_text(
                "GER_hist = {\n  ai_national_focuses = {\n    GER_custom_first\n    GER_the_four_year_plan\n  }\n}\n",
                encoding="utf-8",
            )
            (root / "common" / "ai_strategy" / "GER.txt").write_text(
                "strat = {\n  ai_strategy = { type = equipment_production_min_factories_archetype id = support_equipment value = 9 }\n}\n",
                encoding="utf-8",
            )
            (root / "common" / "ai_focuses" / "GER.txt").write_text(
                "research = { industry = 90.0 }\n",
                encoding="utf-8",
            )
            st = _sample_state()
            st["focus"]["candidates"].append({"focus": 99, "name": "GER_custom_first", "selectable_now": True})
            advice = bot_strategy.build_bot_advice(st, game_root=root)
            self.assertEqual(advice["source"], "paradox_ai_heuristics")
            self.assertEqual(advice["thresholds"]["org_strong"], 0.82)
            self.assertEqual(advice["focus_priority"][0]["name"], "GER_custom_first")
            gaps = {g["archetype"]: g["target_fac"] for g in advice["economy"]["production_gaps"]}
            self.assertEqual(gaps["support_equipment"], 9)

    def test_state_digest_includes_bot_strategy_and_honors_section_filter(self):
        st = _sample_state()
        full = state_digest.build_digest(st)
        self.assertIn("bot_strategy", full["domains"])
        self.assertEqual(full["domains"]["bot_strategy"]["country"], "GER")
        filtered = state_digest.build_digest(st, sections=("military",))
        self.assertNotIn("bot_strategy", filtered["domains"])

    def test_upgrade_laws_chassis_aliases_army_create_and_diplomacy_advice(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "hoi4"
            (root / "common" / "defines").mkdir(parents=True)
            (root / "common" / "ai_strategy").mkdir(parents=True)
            (root / "common" / "defines" / "00_defines.lua").write_text("NAI = {}\n", encoding="utf-8")
            (root / "common" / "ai_strategy" / "GER.txt").write_text(
                "strat = {\n"
                "  ai_strategy = { type = equipment_production_min_factories_archetype id = light_tank_chassis value = 3 }\n"
                "  ai_strategy = { type = equipment_production_min_factories_archetype id = medium_tank_destroyer_chassis value = 2 }\n"
                "}\n",
                encoding="utf-8",
            )
            st = _sample_state()
            st["production"]["lines"].append({"line": 3, "equipment": "light_tank_equipment_1", "requested_factories": 2})
            st["production"]["equipment_choices"] = [
                {"equipment": 2, "name": "infantry_equipment_0", "military_line_supported": True, "already_producing": False},
                {"equipment": 19, "name": "light_tank_equipment_1", "military_line_supported": True, "already_producing": True},
            ]
            st["military"]["armies"]["targets"] = []
            st["politics"]["laws"] = [
                {"id": 633, "name": "civilian_economy", "group": "economy", "can_select": True, "installed": False},
                {"id": 635, "name": "partial_economic_mobilisation", "group": "economy", "can_select": False, "installed": True},
                {"id": 636, "name": "war_economy", "group": "economy", "can_select": True, "installed": False},
            ]
            st["politics"]["diplomacy"]["targets"] = [
                {"country_id": 2, "tag": "ENG"},
                {"country_id": 6, "tag": "LUX"},
                {"country_id": 11, "tag": "AUS"},
            ]
            advice = bot_strategy.build_bot_advice(st, game_root=root)
            gaps = {g["archetype"]: g for g in advice["economy"]["production_gaps"]}
            self.assertIn("light_tank_chassis", gaps)
            self.assertEqual(gaps["light_tank_chassis"]["line"], 3)
            self.assertEqual(gaps["light_tank_chassis"]["assign_total"], 3)
            self.assertNotIn("medium_tank_destroyer_chassis", gaps)
            self.assertEqual([lw["id"] for lw in advice["politics"]["priority_laws"]], [636])
            self.assertEqual(advice["military"]["create_army_unit"], "0000000100000001")
            # War is a plan-level choice: bot_strategy no longer pushes manual justification.
            self.assertNotIn("ready_to_justify", advice["diplomacy"])
            self.assertNotIn("next_step", advice["diplomacy"])
            self.assertEqual(advice["diplomacy"]["planned_wars"], [])

            st["politics"]["diplomacy"]["war_justification"]["progress_observation"]["finished_instances"] = [{"target": "LUX"}]
            decl_advice = bot_strategy.build_bot_advice(st, game_root=root)
            self.assertTrue(decl_advice["diplomacy"]["ready_to_declare"])

            war_st = _sample_state(year=1937, at_war=True)
            war_st["military"]["armies"]["targets"] = [
                {
                    "index": 1,
                    "frontline_roots": {"orders": [{"id": 1, "execution_enabled": False}]},
                    "battle_plan_tree": {"orders": [{"id": 1, "native_type": 2, "auxiliary": False, "execution_enabled": False}]},
                }
            ]
            war_no_off = bot_strategy.build_bot_advice(war_st, game_root=root)
            self.assertEqual(war_no_off["military"]["armies_missing_offensive"], [1])
            war_st["military"]["armies"]["targets"][0]["battle_plan_tree"]["orders"].append(
                {"id": 2, "native_type": 2, "auxiliary": True, "execution_enabled": False}
            )
            war_ready = bot_strategy.build_bot_advice(war_st, game_root=root)
            self.assertNotIn("armies_missing_offensive", war_ready["military"])
            self.assertEqual(war_ready["military"]["plans_ready_to_enable"], [{"army_index": 1, "order_id": 1}])

            # Once root is execution_enabled=True, unenabled child orders must not trigger plan_enable again.
            war_st["military"]["armies"]["targets"][0]["frontline_roots"]["orders"][0]["execution_enabled"] = True
            war_st["military"]["armies"]["targets"][0]["battle_plan_tree"]["orders"] = [
                {"id": 1, "native_type": 2, "auxiliary": False, "execution_enabled": True},
                {"id": 2, "native_type": 2, "auxiliary": True, "execution_enabled": False},
                {"id": 3, "native_type": 1, "auxiliary": False, "execution_enabled": False},
            ]
            war_exec = bot_strategy.build_bot_advice(war_st, game_root=root)
            self.assertNotIn("plans_ready_to_enable", war_exec["military"])

            army0 = war_st["military"]["armies"]["targets"][0]
            army_id = army0.setdefault("id", "0000000100000035")
            army0["members"] = [u["id"] for u in war_st["military"]["units"]]
            army0["member_count"] = len(army0["members"])
            for u in war_st["military"]["units"]:
                u.setdefault("exercise", {})["army"] = {"id": army_id}
            war_st["military"]["ordinary_movement_options"] = [
                {
                    "unit": "0000000100000033", "from": 11435, "target": 6583, "controller": 6,
                    "at_war_with_controller": True, "legal_move": False, "legal_attack": True,
                }
            ]
            war_st["military"]["units"][0]["combat"] = {"memberships": 0}
            atk_advice = bot_strategy.build_bot_advice(war_st, game_root=root)["military"]
            self.assertEqual(atk_advice["attack_targets"][0]["target"], 6583)
            self.assertIn("military.order_options", atk_advice["next_step"])
            self.assertIn("military.attack(0, 6583", atk_advice["next_step"])

            # Neutral-only offensive_options cache (e.g. BEL adjacent while fighting 1-state LUX) skips useless offensive plan.
            war_st["military"]["armies"]["targets"][0]["battle_plan_tree"]["orders"] = [
                {"id": 1, "native_type": 2, "auxiliary": False, "execution_enabled": False},
            ]
            war_st["offensive_options"] = {
                "army_index": 1,
                "options": [{"index": 1, "province": 3488, "controller": 7, "at_war_with_controller": False}],
            }
            enclave_advice = bot_strategy.build_bot_advice(war_st, game_root=root)["military"]
            self.assertIn("military.order_options", enclave_advice["next_step"])

            # Cached ordinary_order_options attack quote must take priority over offensive_options so caches never thrash.
            war_st.pop("offensive_options", None)
            war_st["military"]["units"] = [
                {"id": "0000000100000033", "province": 11435, "destination": 0, "exercise": {"army": 1}}
            ]
            war_st["ordinary_order_options"] = {
                "unit": "0000000100000033",
                "from": 11435,
                "options": [{"unit": "0000000100000033", "target": 6583, "legal_attack": True, "at_war_with_controller": True}],
            }
            quote_advice = bot_strategy.build_bot_advice(war_st, game_root=root)["military"]
            self.assertIn("military.attack(0, 6583, unit='0000000100000033')", quote_advice["next_step"])

            # Active attack or combat advances via standard time.wait rather than looping offensive_options.
            war_st.pop("ordinary_order_options", None)
            war_st["military"]["units"] = [
                {
                    "id": "0000000100000033",
                    "province": 11435,
                    "destination": 6583,
                    "action": {"code": 5, "label": "attack"},
                    "exercise": {"army": 1},
                }
            ]
            adv_advice = bot_strategy.build_bot_advice(war_st, game_root=root)["military"]
            self.assertIn("time.wait(parameter=48, attention_preset='standard')", adv_advice["next_step"])

            # War-eligible cached offensive_options points directly to offensive_create.
            war_st["military"]["units"] = [{"id": "0000000100000033", "province": 11435, "destination": 0, "exercise": {"army": 1}}]
            war_st["offensive_options"] = {
                "army_index": 1,
                "options": [{"index": 2, "province": 6583, "controller": 8, "at_war_with_controller": True}],
            }
            create_advice = bot_strategy.build_bot_advice(war_st, game_root=root)["military"]
            self.assertIn("military.offensive_create(1, 2)", create_advice["next_step"])

            low_pp_st = _sample_state(year=1936, at_war=False)
            low_pp_st["politics"]["political_power_raw"] = "3177600"
            low_pp_dip = bot_strategy.build_bot_advice(low_pp_st, game_root=root)["diplomacy"]
            self.assertNotIn("ready_to_justify", low_pp_dip)
            self.assertNotIn("next_step", low_pp_dip)
            self.assertEqual(low_pp_dip["pp"], 31.8)

            # Neutral frontline after enclave conquest redirects via frontline_options -> frontline_delete/create or reports overseas enemy.
            exile_st = _sample_state(year=1936, at_war=True)
            exile_st["politics"]["diplomacy"]["war_opponents"] = [{"country_id": 15, "tag": "FRA"}]
            exile_st["military"]["units"] = [{"id": "0000000100000033", "province": 6583, "destination": 0, "exercise": {"army": 1}}]
            exile_st["military"]["armies"]["targets"] = [
                {
                    "index": 1,
                    "frontline_roots": {"orders": [{"id": 5, "execution_enabled": False}]},
                    "battle_plan_tree": {"orders": [{"id": 5, "native_type": 2, "auxiliary": False}]},
                }
            ]
            exile_st["offensive_options"] = {
                "army_index": 1,
                "options": [{"index": 1, "province": 3488, "controller": 7, "at_war_with_controller": False}],
            }
            need_front_scan = bot_strategy.build_bot_advice(exile_st, game_root=root)["military"]
            self.assertEqual(need_front_scan["war_opponents"], [{"country_id": 15, "tag": "FRA"}])
            self.assertIn("military.frontline_options(1, 0)", need_front_scan["next_step"])

            exile_st.pop("offensive_options")
            exile_st["frontline_options"] = {
                "army_index": 1,
                "can_create": False,
                "options": [
                    {"index": 1, "land_adjacent_controllers": [{"country_id": 7, "edge_count": 3, "at_war_with_controller": False}]},
                    {"index": 2, "land_adjacent_controllers": [{"country_id": 15, "edge_count": 6, "at_war_with_controller": True}]},
                ],
            }
            del_neutral = bot_strategy.build_bot_advice(exile_st, game_root=root)["military"]
            self.assertIn("military.frontline_delete(1, 5)", del_neutral["next_step"])

            # Overseas-only war opponent (e.g. ENG across Channel) stops offensive/order loops.
            exile_st["politics"]["diplomacy"]["war_opponents"] = [{"country_id": 2, "tag": "ENG"}]
            exile_st["frontline_options"]["options"] = [
                {"index": 1, "land_adjacent_controllers": [{"country_id": 7, "edge_count": 3, "at_war_with_controller": False}]},
            ]
            no_border = bot_strategy.build_bot_advice(exile_st, game_root=root)["military"]
            self.assertIn("No land frontline borders remaining war opponent(s) (ENG)", no_border["next_step"])
            self.assertIn("do NOT loop offensive_options", no_border["next_step"])

            # Exercising army with no frontline must stop exercise before drawing frontline.
            ex_trn_st = _sample_state(year=1936, at_war=False, war_just=True)
            ex_trn_st["military"]["units"] = [{"id": "0000000100000033", "province": 6521, "exercise": {"army": 1}}]
            ex_trn_st["military"]["armies"]["targets"] = [
                {
                    "index": 1,
                    "training": {"enabled": True, "until_trained": False, "all_members_owned_flat": True},
                    "frontline_roots": {"orders": []},
                    "battle_plan_tree": {"orders": []},
                }
            ]
            trn_adv = bot_strategy.build_bot_advice(ex_trn_st, game_root=root)["military"]
            self.assertIn("military.army_training(1, 0)", trn_adv["next_step"])

            # Existing frontline already facing war enemy must NOT be deleted in a loop; prefer max-edge war option.
            keep_st = _sample_state(year=1936, at_war=True)
            keep_st["politics"]["diplomacy"]["war_opponents"] = [{"country_id": 11, "tag": "AUS"}]
            keep_st["military"]["units"] = [{"id": "0000000100000033", "province": 11260, "destination": 0, "exercise": {"army": 1}}]
            keep_st["military"]["armies"]["targets"] = [
                {
                    "index": 1,
                    "frontline_roots": {"orders": [{"id": 6, "front_ref": "0000000400000042", "section": 1, "execution_enabled": False}]},
                    "battle_plan_tree": {"orders": [{"id": 6, "native_type": 2, "auxiliary": False}]},
                }
            ]
            keep_st["frontline_options"] = {
                "army_index": 1,
                "can_create": False,
                "options": [
                    {"index": 10, "front_ref": "0000000900000042", "section": 1, "land_adjacent_controllers": [{"country_id": 11, "edge_count": 1, "at_war_with_controller": True}]},
                    {"index": 5, "front_ref": "0000000400000042", "section": 1, "land_adjacent_controllers": [{"country_id": 11, "edge_count": 14, "at_war_with_controller": True}]},
                ],
            }
            keep_adv = bot_strategy.build_bot_advice(keep_st, game_root=root)["military"]
            self.assertIn("do NOT delete/recreate it", keep_adv["next_step"])
            self.assertIn("time.wait", keep_adv["next_step"])

            # When creating a new war frontline, rank higher enemy edge_count first (option 5 over option 10).
            keep_st["military"]["armies"]["targets"][0]["frontline_roots"]["orders"] = []
            keep_st["military"]["armies"]["targets"][0]["battle_plan_tree"]["orders"] = []
            keep_st["frontline_options"]["can_create"] = True
            rank_adv = bot_strategy.build_bot_advice(keep_st, game_root=root)["military"]
            self.assertIn("military.frontline_create(1, 5)", rank_adv["next_step"])

            # XOR peers and completed-threshold techs are excluded from research recommendations and digest candidates.
            xor_st = _sample_state(year=1936)
            xor_st["research"] = {
                "slot_count": 3,
                "signature": "xor1",
                "slots": [
                    {
                        "slot": 0,
                        "technology_id": 100,
                        "technology": "doctrine_a",
                        "progress_raw": 0,
                        "decision_info": {"requirements": {"mutually_exclusive_peers": [{"id": 101, "name": "doctrine_b"}]}},
                    },
                    {"slot": 1, "technology_id": 0, "technology": "", "progress_raw": 0},
                    {"slot": 2, "technology_id": 0, "technology": "", "progress_raw": 0},
                ],
                "candidates": [
                    {"id": 101, "name": "doctrine_b", "native_start_check_passed": True, "decision_info": {"calendar_days_ahead": 0}},
                    {"id": 345, "name": "concentrated_industry", "native_start_check_passed": True, "decision_info": {"calendar_days_ahead": 0, "requirements": {"mutually_exclusive_peers": [{"id": 350, "name": "dispersed_industry"}]}}},
                    {"id": 350, "name": "dispersed_industry", "native_start_check_passed": True, "decision_info": {"calendar_days_ahead": 0, "requirements": {"mutually_exclusive_peers": [{"id": 345, "name": "concentrated_industry"}]}}},
                    {"id": 351, "name": "dispersed_industry2", "native_start_check_passed": True, "decision_info": {"calendar_days_ahead": 0, "completion_threshold_reached": True}},
                    {"id": 352, "name": "electronic_mechanical_engineering", "native_start_check_passed": True, "decision_info": {"calendar_days_ahead": 0}},
                ],
            }
            res_adv = bot_strategy.build_bot_advice(xor_st, game_root=root)["research"]
            rec_ids = [r["id"] for r in res_adv["recommended"]]
            self.assertEqual(rec_ids, [345, 352])
            res_digest = state_digest.build_digest(xor_st)["domains"]["research"]
            digest_ids = [row[0] for row in res_digest["candidates"]]
            self.assertEqual(res_digest["candidate_count"], 3)
            self.assertEqual(digest_ids, [345, 350, 352])

            # Prewar justification with existing frontline advises keeping frontline and avoids frontline_options churn.
            pre_st = _sample_state(year=1936, at_war=False, war_just=True)
            pre_st["military"]["armies"]["targets"] = [
                {
                    "index": 1,
                    "id": "0000000100000035",
                    "members": ["0000000100000001"],
                    "frontline_roots": {"orders": [{"id": 4, "execution_enabled": False}]},
                    "battle_plan_tree": {"orders": [{"id": 4, "native_type": 2, "auxiliary": False}]},
                }
            ]
            pre_st["military"]["units"] = [{"id": "0000000100000001", "province": 6521, "exercise": {"army": {"id": "0000000100000035"}}}]
            pre_adv = bot_strategy.build_bot_advice(pre_st, game_root=root)
            self.assertTrue(pre_adv["military"]["frontline_ready"])
            self.assertIn("do NOT query frontline_options", pre_adv["military"]["next_step"])
            self.assertTrue(pre_adv["diplomacy"]["frontline_ready"])
            self.assertIn("do NOT call frontline_options", pre_adv["diplomacy"]["next_step"])

            # In active war, idle frontier units spread attacks across unengaged high-VP targets even while another unit fights.
            multi_st = _sample_state(year=1937, at_war=True)
            multi_st["military"]["armies"]["targets"] = [
                {
                    "index": 1,
                    "id": "0000000100000035",
                    "frontline_roots": {"orders": [{"id": 7, "execution_enabled": True}]},
                    "battle_plan_tree": {"orders": [{"id": 7, "native_type": 2, "auxiliary": False, "execution_enabled": True}]},
                }
            ]
            multi_st["military"]["units"] = [
                {"id": "0000000100000033", "province": 673, "destination": 673, "combat": {"memberships": 1}, "exercise": {"army": {"id": "0000000100000035"}}},
                {"id": "0000000200000033", "province": 9679, "destination": 0, "combat": {"memberships": 0}, "readiness": {"organization_ratio_raw": 90000}, "exercise": {"army": {"id": "0000000100000035"}}},
                {"id": "0000000300000033", "province": 653, "destination": 0, "combat": {"memberships": 0}, "readiness": {"organization_ratio_raw": 90000}, "exercise": {"army": {"id": "0000000100000035"}}},
            ]
            multi_st["military"]["ordinary_movement_options"] = [
                {"unit": "0000000100000033", "from": 673, "target": 9633, "legal_attack": True, "at_war_with_controller": True},
                {"unit": "0000000200000033", "from": 9679, "target": 9648, "legal_attack": True, "at_war_with_controller": True, "public_context": {"victory_points": 5}},
                {"unit": "0000000300000033", "from": 653, "target": 11666, "legal_attack": True, "at_war_with_controller": True, "public_context": {"victory_points": 30}},
            ]
            multi_adv = bot_strategy.build_bot_advice(multi_st, game_root=root)["military"]
            self.assertEqual([t["unit"] for t in multi_adv["attack_targets"]], ["0000000300000033", "0000000200000033"])
            self.assertEqual(multi_adv["attack_targets"][0]["target"], 11666)
            self.assertIn("2 idle border attacker(s) ready", multi_adv["next_step"])
            multi_dig = state_digest.build_digest(multi_st)["domains"]["military"]
            self.assertEqual(multi_dig["attack_hints"][0]["unit"], "0000000300000033")

            # Production gaps only emit assign_total when free military factories are available, capped by free_mil.
            zero_mil = _sample_state(year=1936)
            zero_mil["production"]["available_military_factories"] = 0
            zero_mil["production"]["lines"].append({"line": 3, "equipment": "light_tank_equipment_1", "requested_factories": 1})
            z_gaps = {g["archetype"]: g for g in bot_strategy.build_bot_advice(zero_mil, game_root=root)["economy"]["production_gaps"]}
            self.assertNotIn("assign_total", z_gaps["light_tank_chassis"])
            one_mil = _sample_state(year=1936)
            one_mil["production"]["available_military_factories"] = 1
            one_mil["production"]["lines"].append({"line": 3, "equipment": "light_tank_equipment_1", "requested_factories": 1})
            o_gaps = {g["archetype"]: g for g in bot_strategy.build_bot_advice(one_mil, game_root=root)["economy"]["production_gaps"]}
            self.assertEqual(o_gaps["light_tank_chassis"]["assign_total"], 2)

    def test_phase1_tech_tiers_buildup_production_alignment_decisions_and_army_split(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "hoi4"
            (root / "common" / "defines").mkdir(parents=True)
            (root / "common" / "ai_focuses").mkdir(parents=True)
            (root / "common" / "defines" / "00_defines.lua").write_text("NAI = {}\n", encoding="utf-8")
            # Paradox ai_focuses sets armor=100; our tiering must still place Industry > Infantry > Armor > Air >> Navy.
            (root / "common" / "ai_focuses" / "GER.txt").write_text(
                "ai_focus_military_advancements_GER = { research = { armor = 100.0 } }\n",
                encoding="utf-8",
            )
            st = _sample_state(year=1937, at_war=False, war_just=True)
            st["research"]["slots"] = [{"slot": 0, "technology_id": 0}, {"slot": 1, "technology_id": 0}]
            st["research"]["candidates"] = [
                {"id": 5, "name": "smoke_generator", "native_start_check_passed": True, "decision_info": {"calendar_days_ahead": 0}},
                {"id": 24, "name": "basic_heavy_armor_scheme", "native_start_check_passed": True, "decision_info": {"calendar_days_ahead": 0}},
                {"id": 134, "name": "fighter1", "native_start_check_passed": True, "decision_info": {"calendar_days_ahead": 0}},
                {"id": 184, "name": "basic_medium_tank", "native_start_check_passed": True, "decision_info": {"calendar_days_ahead": 0}},
                {"id": 220, "name": "infantry_weapons1", "native_start_check_passed": True, "decision_info": {"calendar_days_ahead": 0}},
                {"id": 337, "name": "basic_machine_tools", "native_start_check_passed": True, "decision_info": {"calendar_days_ahead": 0}},
            ]
            st["military"]["training"]["templates"] = [
                {
                    "index": 0,
                    "name": "Infanterie-Division",
                    "required_manpower": 9600,
                    "native_queue_condition": True,
                    "equipment_requirements_available": True,
                    "equipment_requirements": [
                        {"equipment": "infantry_equipment", "amount_raw": "91000000"},
                        {"equipment": "support_equipment", "amount_raw": "3000000"},
                        {"equipment": "artillery_equipment", "amount_raw": "1200000"},
                    ],
                }
            ]
            st["production"]["lines"] = [
                {"line": 0, "equipment": "infantry_equipment_1", "requested_factories": 10},
                {"line": 16, "equipment": "heavy_tank_equipment_1", "requested_factories": 3},
                {"line": 18, "equipment": "transport_plane_equipment_1", "requested_factories": 1},
            ]
            st["politics"]["decisions"] = {
                "available": True,
                "decisions": [
                    {"id": 114, "key": "improved_worker_conditions", "political_power_cost_raw": "10000000", "normal_select_supported": True, "can_select": True},
                    {"id": 327, "key": "GER_cancel_mefos", "political_power_cost_raw": "0", "normal_select_supported": True, "can_select": True},
                ],
            }
            advice = bot_strategy.build_bot_advice(st, game_root=root)
            rec_names = [r["name"] for r in advice["research"]["recommended"]]
            self.assertEqual(rec_names, ["basic_machine_tools", "infantry_weapons1", "basic_medium_tank", "fighter1"])
            # 1937 prewar stays civilian_buildup rather than prematurely flipping to mils; avoids dockyards.
            self.assertEqual(advice["economy"]["buildup_stage"], "civilian_buildup")
            self.assertEqual(advice["economy"]["queue_building"], "civilian_factory")
            self.assertTrue(advice["economy"]["avoid_dockyards"])
            unused_eq = [row["equipment"] for row in advice["economy"]["unused_or_excess_lines"]]
            self.assertEqual(unused_eq, ["heavy_tank_equipment_1", "transport_plane_equipment_1"])
            self.assertEqual([d["key"] for d in advice["politics"]["priority_decisions"]], ["improved_worker_conditions"])

            # Army organization: 30 units in Army 1 -> assigns commander, splits half into Army 2.
            split_st = _sample_state(year=1936)
            split_st["military"]["units"] = [
                {"id": f"{i:08x}00000033", "province": 6521, "exercise": {"army": {"id": "0000000100000035"}}}
                for i in range(1, 31)
            ]
            split_st["military"]["armies"]["targets"] = [
                {
                    "index": 1,
                    "id": "0000000100000035",
                    "eligible": True,
                    "leader_ref": None,
                    "members": [u["id"] for u in split_st["military"]["units"]],
                }
            ]
            need_ldr = bot_strategy.build_bot_advice(split_st, game_root=root)["military"]
            self.assertIn("military.army_leader_options(1, 0)", need_ldr["next_step"])
            split_st["military"]["armies"]["targets"][0]["leader_ref"] = "0000000100000099"
            need_split = bot_strategy.build_bot_advice(split_st, game_root=root)["military"]
            self.assertIn("military.army_create(0, 0", need_split["next_step"])

            # Once Army 2 exists with 1 unit, finish half-split by moving 14 units via batched army_assign.
            moved_id = split_st["military"]["armies"]["targets"][0]["members"].pop()
            split_st["military"]["armies"]["targets"].append({
                "index": 2,
                "id": "0000000200000035",
                "eligible": True,
                "leader_ref": None,
                "members": [moved_id],
            })
            finish_split = bot_strategy.build_bot_advice(split_st, game_root=root)["military"]
            self.assertEqual(finish_split["split_target_army"], 2)
            self.assertEqual(len(finish_split["split_units_sample"]), 14)

    def test_popups_to_dismiss_and_close_research_screen_advice(self):
        st = _sample_state(year=1936)
        st["research"]["slots"] = [{"slot": 0, "technology_id": 201, "technology": "basic_machine_tools"}]
        st["research"]["tech_screen_open"] = True
        st["research"]["close_screen_available"] = True
        st["events"] = {
            "available": True,
            "popups_available": True,
            "dismiss_popup_available": True,
            "popups": [{"index": 0, "id": 4455, "source": "notification", "kind": "CLegacyMessagePopUpNotification", "title": "War Declared", "description": "ITA vs ETH"}],
        }
        advice = bot_strategy.build_bot_advice(st)
        self.assertEqual(advice["popups_to_dismiss"]["count"], 1)
        self.assertIn("events.dismiss_popup(id, 0)", advice["popups_to_dismiss"]["next_step"])
        self.assertTrue(advice["close_research_screen"]["tech_screen_open"])
        self.assertIn("research.close_screen(0, 0)", advice["close_research_screen"]["next_step"])

    def test_special_projects_scientist_matching_advice(self):
        st = _sample_state(year=1936)
        st["research"]["special_projects"] = {
            "available": True,
            "facility_count": 2,
            "facilities": [
                {"id": 1, "building": "air_facility", "state_id": 51, "specializations": ["specialization_air"], "has_active_project": False, "assigned_scientist_id": 0, "assigned_scientist_key": ""},
                {"id": 2, "building": "land_facility", "state_id": 64, "specializations": ["specialization_land"], "has_active_project": False, "assigned_scientist_id": 0, "assigned_scientist_key": ""},
            ],
            "scientist_count": 2,
            "scientists": [
                {"id": 1, "key": "GER_land_sci", "name": "Land Sci", "assigned": False, "available": True, "specializations": [{"key": "specialization_land", "level": 3}], "traits": []},
                {"id": 2, "key": "GER_air_sci", "name": "Air Sci", "assigned": False, "available": True, "specializations": [{"key": "specialization_air", "level": 2}], "traits": []},
            ],
        }
        advice = bot_strategy.build_bot_advice(st)
        recs = advice["special_projects"]["recommended_assignments"]
        self.assertEqual([(r["facility_id"], r["scientist_id"], r["matched_level"]) for r in recs], [(2, 1, 3), (1, 2, 2)])
        self.assertIn("research.assign_scientist(2, 1)", advice["special_projects"]["next_step"])

    def test_advisor_mix_scoring_and_doctrine_operations(self):
        st = _sample_state(year=1936)
        st["politics"]["political_power_raw"] = "16000000"
        st["politics"]["advisors"] = {
            "available": True,
            "candidates": [
                {"id": 10, "name": "Ernst Thalmann", "category": "political_advisor", "traits": ["communist_revolutionary"], "can_appoint": True, "installed": False},
                {"id": 11, "name": "Advisor A", "category": "political_advisor", "traits": ["backroom_backstabber"], "can_appoint": True, "installed": False},
                {"id": 12, "name": "Advisor B", "category": "political_advisor", "traits": ["ideological_crusader"], "can_appoint": True, "installed": False},
                {"id": 13, "name": "Advisor C", "category": "political_advisor", "traits": ["prince_of_terror"], "can_appoint": True, "installed": False},
                {"id": 14, "name": "Walther Funk", "category": "political_advisor", "traits": ["war_industrialist", "mefo_architect"], "can_appoint": True, "installed": False},
                {"id": 43, "name": "Ludwig Beck", "category": "army_chief", "traits": ["army_chief_offensive_2"], "can_appoint": True, "installed": False},
                {"id": 55, "name": "Heinz Guderian", "category": "high_command", "traits": ["army_armored_2"], "can_appoint": True, "installed": False},
                {"id": 61, "name": "Erich Raeder", "category": "navy_chief", "traits": ["navy_chief_decisive_battle_2"], "can_appoint": True, "installed": False},
            ],
        }
        st["politics"]["doctrines"] = {
            "available": True,
            "tracks": [{"track_id": 0, "key": "GFX_landdoctrine_tab_large"}],
            "grand_candidates": [{"id": 3, "track_id": 0, "key": "GRAND_DOCTRINE_MOBILE_WARFARE", "cost": 1.0, "xp_type": "army", "can_unlock": True}],
            "sub_candidates": [{"action_id": 48, "track_id": 0, "slot": 0, "key": "SUBDOCTRINE_IRREGULARS", "cost": 1.0, "xp_type": "army", "can_unlock": True}],
        }
        pol = bot_strategy.build_bot_advice(st)["politics"]
        adv_ids = [a["id"] for a in pol["available_advisors"]]
        self.assertEqual(len(adv_ids), 6)
        self.assertEqual(adv_ids[0], 14)
        self.assertNotIn(10, adv_ids)
        self.assertIn(43, adv_ids)
        self.assertIn(55, adv_ids)
        self.assertEqual(pol["officer_corps_doctrines"]["grand_unlocks"][0]["operation"], "officer_corps.unlock_grand_doctrine")
        self.assertEqual(pol["officer_corps_doctrines"]["sub_unlocks"][0]["operation"], "officer_corps.unlock_sub_doctrine")

    def test_template_evolution_and_future_template_production_alignment(self):
        st = _sample_state(year=1937)
        st["production"] = {
            "available_military_factories": 2,
            "lines": [
                {"line": 0, "equipment": "infantry_equipment_1", "requested_factories": 6, "active_factories": 6},
                {"line": 1, "equipment": "artillery_equipment_1", "requested_factories": 2, "active_factories": 2},
                {"line": 2, "equipment": "heavy_tank_equipment_1", "requested_factories": 2, "active_factories": 2},
            ],
            "equipment_choices": [],
        }
        st["military"]["training"] = {
            "available": True,
            "template_edit_available": True,
            "army_xp_scale": 100000,
            "army_xp_raw": "1500000",
            "sub_unit_catalog": [
                {"id": 10, "key": "infantry", "is_support": False, "category": 0, "can_design": True, "can_train": True, "unlocked": True, "equipment": [{"equipment": "infantry_equipment"}]},
                {"id": 30, "key": "artillery", "is_support": True, "category": 0, "can_design": True, "can_train": True, "unlocked": True, "equipment": [{"equipment": "artillery_equipment"}]},
                {"id": 31, "key": "engineer", "is_support": True, "category": 0, "can_design": True, "can_train": True, "unlocked": True, "equipment": [{"equipment": "support_equipment"}]},
            ],
            "templates": [{
                "index": 0,
                "name": "Infanterie",
                "equipment_requirements": [{"equipment": "infantry_equipment", "amount_raw": "60000000"}],
                "composition": {
                    "available": True,
                    "regiments": {"width": 5, "height": 5, "cells": [{"x": 0, "y": i, "definition_id": 10, "key": "infantry"} for i in range(5)] + [{"x": 1, "y": 0, "definition_id": 10, "key": "infantry"}]},
                    "support": {"width": 1, "height": 5, "cells": []},
                },
            }],
        }
        advice = bot_strategy.build_bot_advice(st)
        evo = advice["military"]["template_evolution"]
        self.assertEqual(evo["army_xp"], 15.0)
        self.assertIn("artillery_equipment", evo["planned_archetypes"])
        self.assertTrue(evo["ready_updates"])
        self.assertEqual(evo["ready_updates"][0]["operation"], "military.template_update")
        unused = [row["equipment"] for row in advice["economy"]["unused_or_excess_lines"]]
        self.assertEqual(unused, ["heavy_tank_equipment_1"])

    def test_stage3b_army_org_loop_and_marshal_assignment(self):
        ops = [
            "military.army_create_all",
            "military.army_split_half",
            "military.leader_promote",
            "military.army_group_create",
            "military.army_group_assign",
            "military.army_group_leader_assign",
        ]
        st = {
            "snapshot": {"world": {"date": "1936.01.01.12"}},
            "politics": {"war_context": {"at_war": False}, "diplomacy": {"targets": []}},
            "military": {
                "units": [],
                "unassigned_unit_count": 40,
                "armies": {"available": True, "supported_actions": ops, "targets": []},
                "army_groups": {"available": True, "targets": []},
                "commanders": {
                    "available": True,
                    "targets": [
                        {"index": 1, "leader": {"id": "gen1", "name": "Guderian", "rank": "general", "rank_code": 1, "max_divisions": 24, "max_armies": -1, "can_promote": False, "assigned_army_ref": "0000000000000000", "attributes": [{"value": 4}]}},
                        {"index": 2, "leader": {"id": "gen2", "name": "Rommel", "rank": "general", "rank_code": 1, "max_divisions": 24, "max_armies": -1, "can_promote": True, "assigned_army_ref": "0000000000000000", "attributes": [{"value": 4}]}},
                        {"index": 3, "leader": {"id": "fm1", "name": "Rundstedt", "rank": "field_marshal", "rank_code": 0, "max_divisions": 24, "max_armies": 5, "can_promote": False, "assigned_army_ref": "0000000000000000", "attributes": [{"value": 3}]}},
                    ],
                },
            },
        }
        # Step 1: select all unassigned units into one army
        a1 = bot_strategy.build_bot_advice(st)["military"]
        self.assertIn("military.army_create_all(0, 0)", a1["next_step"])

        # Step 2: 40-div army 1 missing commander -> query army_leader_options, preferring general (rank_code=1) over FM (rank_code=0)
        st["military"]["unassigned_unit_count"] = 0
        st["military"]["armies"]["targets"] = [
            {"index": 1, "id": "a1", "members": [f"u{i}" for i in range(40)], "eligible": True, "leader_ref": "0000000000000000", "parent_army_group_index": 0, "training": {"all_members_owned_flat": True}},
        ]
        st["army_leader_options"] = {
            "army_index": 1,
            "candidates": [
                {"index": 1, "leader": {"id": "fm1", "name": "Rundstedt", "rank": "field_marshal", "rank_code": 0, "attributes": [{"value": 5}]}},
                {"index": 2, "leader": {"id": "gen1", "name": "Guderian", "rank": "general", "rank_code": 1, "attributes": [{"value": 4}]}},
            ],
        }
        a2 = bot_strategy.build_bot_advice(st)["military"]
        self.assertIn("military.army_leader_assign(1, 2)", a2["next_step"])

        # Step 3: army 1 led by gen1 (40 > 24) -> half-split
        st["military"]["armies"]["targets"][0]["leader_ref"] = "gen1"
        st["military"]["commanders"]["targets"][0]["leader"]["assigned_army_ref"] = "a1"
        a3 = bot_strategy.build_bot_advice(st)["military"]
        self.assertIn("military.army_split_half(1, 0)", a3["next_step"])

        # Step 4: army 1 (20, led) and army 2 (20, unled) -> assign general to army 2, skipping already-assigned gen1
        st["military"]["armies"]["targets"] = [
            {"index": 1, "id": "a1", "members": [f"u{i}" for i in range(20)], "eligible": True, "leader_ref": "gen1", "parent_army_group_index": 0, "training": {"all_members_owned_flat": True}},
            {"index": 2, "id": "a2", "members": [f"v{i}" for i in range(20)], "eligible": True, "leader_ref": "0000000000000000", "parent_army_group_index": 0, "training": {"all_members_owned_flat": True}},
        ]
        st["army_leader_options"] = {
            "army_index": 2,
            "candidates": [
                {"index": 1, "leader": {"id": "gen1", "name": "Guderian", "rank": "general", "rank_code": 1, "assigned_army_ref": "a1", "attributes": [{"value": 6}]}},
                {"index": 2, "leader": {"id": "gen2", "name": "Rommel", "rank": "general", "rank_code": 1, "assigned_army_ref": "0000000000000000", "attributes": [{"value": 4}]}},
            ],
        }
        a4 = bot_strategy.build_bot_advice(st)["military"]
        self.assertIn("military.army_leader_assign(2, 2)", a4["next_step"])

        # Step 5: both armies led & <=24 -> create Army Group, assign army 2 to group 1, then assign FM
        st["military"]["armies"]["targets"][1]["leader_ref"] = "gen2"
        st["military"]["commanders"]["targets"][1]["leader"]["assigned_army_ref"] = "a2"
        a5 = bot_strategy.build_bot_advice(st)["military"]
        self.assertIn("military.army_group_create(1, 0)", a5["next_step"])

        st["military"]["armies"]["targets"][0]["parent_army_group_index"] = 1
        st["military"]["armies"]["targets"][0]["parent_army_group_ref"] = "grp1"
        st["military"]["army_groups"]["targets"] = [
            {"index": 1, "id": "grp1", "name": "AG 1", "leader_ref": "0000000000000000", "army_count": 1, "army_indices": [1]}
        ]
        a6 = bot_strategy.build_bot_advice(st)["military"]
        self.assertIn("military.army_group_assign(2, 1)", a6["next_step"])

        st["military"]["armies"]["targets"][1]["parent_army_group_index"] = 1
        st["military"]["armies"]["targets"][1]["parent_army_group_ref"] = "grp1"
        st["military"]["army_groups"]["targets"][0]["army_count"] = 2
        st["military"]["army_groups"]["targets"][0]["army_indices"] = [1, 2]
        a7 = bot_strategy.build_bot_advice(st)["military"]
        self.assertIn("military.army_group_leader_assign(1, 3)", a7["next_step"])

        # Step 6: no free FM, promotable general present -> leader_promote
        st["military"]["commanders"]["targets"][2]["leader"]["rank_code"] = 1
        st["military"]["commanders"]["targets"][2]["leader"]["rank"] = "general"
        st["military"]["commanders"]["targets"][2]["leader"]["can_promote"] = True
        a8 = bot_strategy.build_bot_advice(st)["military"]
        self.assertIn("military.leader_promote(3, 0)", a8["next_step"])

    def test_pp_conservation_before_minor_decisions(self):
        st = _sample_state(year=1936)
        st["politics"]["political_power_raw"] = "8000000"
        st["politics"]["advisors"] = {
            "available": True,
            "candidates": [{"id": 14, "name": "Hjalmar Schacht", "category": "political_advisor", "traits": ["captain_of_industry"], "can_appoint": True, "installed": False}],
        }
        st["politics"]["decisions"] = {
            "available": True,
            "decisions": [
                {"id": 114, "key": "improved_worker_conditions", "political_power_cost_raw": "5000000", "normal_select_supported": True, "can_select": True},
            ],
        }
        pol_low = bot_strategy.build_bot_advice(st)["politics"]
        self.assertEqual([d["key"] for d in pol_low["priority_decisions"]], ["improved_worker_conditions"])
        self.assertNotIn("decision_next_step", pol_low)
        self.assertIn("decision_hold_reason", pol_low)
        self.assertIn("save PP", pol_low["spending_guidance"])
        self.assertIn("diplomacy.improve_relations", pol_low["spending_guidance"])

        st["politics"]["decisions"]["decisions"][0]["political_power_cost_raw"] = "0"
        pol_free = bot_strategy.build_bot_advice(st)["politics"]
        self.assertIn("decision_next_step", pol_free)

        st["politics"]["political_power_raw"] = "16000000"
        st["politics"]["laws"] = [
            {"id": 645, "name": "civilian_economy", "group": "economy", "installed": True, "can_select": True},
            {"id": 646, "name": "war_economy", "group": "economy", "installed": False, "can_select": True},
        ]
        pol_law = bot_strategy.build_bot_advice(st)["politics"]
        self.assertIn("politics.select_law(646, 0)", pol_law["spending_guidance"])

        st["politics"]["laws"][1]["installed"] = True
        st["politics"]["laws"][0]["installed"] = False
        st["politics"]["laws"][1]["can_select"] = False
        pol_adv = bot_strategy.build_bot_advice(st)["politics"]
        self.assertIn("politics.appoint_advisor", pol_adv["spending_guidance"])

    def test_detect_tag_fallback_chain_generic_and_tasked_armies(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_root = Path(tmp) / "empty_hoi4"
            fake_root.mkdir()

            # 1. player_country.tag=None must NOT shadow research.country.tag.
            st_ita = _sample_state(tag=None)
            st_ita["snapshot"]["state"]["player_country"] = {"id": 16, "tag": None}
            st_ita["research"]["country"] = {"id": 16, "tag": "ITA"}
            adv_ita = bot_strategy.build_bot_advice(st_ita, game_root=fake_root)
            self.assertEqual(adv_ita["country"], "ITA")

            # 2. Fallback through focus -> politics -> military -> world_live.countries by player_country.id.
            st_wl = _sample_state(tag="")
            st_wl["snapshot"]["state"]["player_country"] = {"id": 42, "tag": ""}
            st_wl["world_live"] = {"available": True, "countries": [{"country_id": 42, "tag": "JAP"}]}
            self.assertEqual(bot_strategy._detect_tag_and_year(st_wl)[0], "JAP")

            st_mil = _sample_state(tag=None)
            st_mil["snapshot"]["state"]["player_country"] = {"id": 16, "tag": None}
            st_mil["military"]["country"] = {"tag": "SOV"}
            self.assertEqual(bot_strategy._detect_tag_and_year(st_mil)[0], "SOV")

            # 3. When all sources lack a tag, fall back to GENERIC (never GER) and skip GER focus/factory templates.
            st_gen = _sample_state(tag=None)
            st_gen["snapshot"]["state"]["player_country"] = {"id": 99, "tag": None}
            st_gen["production"]["lines"] = [
                {"line": 0, "equipment": "infantry_equipment_1", "requested_factories": 4},
                {"line": 1, "equipment": "artillery_equipment_1", "requested_factories": 2},
                {"line": 2, "equipment": "support_equipment_1", "requested_factories": 1},
            ]
            adv_gen = bot_strategy.build_bot_advice(st_gen, game_root=fake_root)
            self.assertEqual(adv_gen["country"], "GENERIC")
            self.assertIsNone(adv_gen["focus_priority"][0]["plan_rank"])
            self.assertNotIn("production_gaps", adv_gen["economy"])

            # 4. Armies on area_defense or fallback must not appear in armies_missing_frontline or frontline_create next_step.
            st_task = _sample_state(tag="ITA", at_war=True)
            st_task["military"]["units"] = [
                {"id": "u1", "province": 100, "destination": 0, "exercise": {"army": {"id": "a1"}}},
                {"id": "u2", "province": 100, "destination": 0, "exercise": {"army": {"id": "a2"}}},
            ]
            st_task["military"]["armies"]["targets"] = [
                {
                    "index": 1,
                    "id": "a1",
                    "members": ["u1"],
                    "frontline_roots": {"orders": []},
                    "battle_plan_tree": {"available": True, "orders": [{"id": 10, "native_type": 5, "assigned_units": ["u1"]}]},
                },
                {
                    "index": 2,
                    "id": "a2",
                    "members": ["u2"],
                    "frontline_roots": {"orders": []},
                    "battle_plan_tree": {"available": True, "orders": [{"id": 11, "native_type": 2, "auxiliary": False, "fallback": True, "assigned_units": ["u2"]}]},
                },
            ]
            adv_task = bot_strategy.build_bot_advice(st_task, game_root=fake_root)["military"]
            self.assertNotIn("armies_missing_frontline", adv_task)
            self.assertNotIn("frontline_create", adv_task.get("next_step", ""))


if __name__ == "__main__":
    unittest.main()

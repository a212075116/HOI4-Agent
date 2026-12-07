"""Unit tests for military & combat math calculators (template optimizer, frontline allocator, combat what-if)."""
import copy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
TOOLS_DIR = ROOT / "tools"
TESTS_DIR = Path(__file__).resolve().parent
for p in (TOOLS_DIR, TESTS_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import episode  # noqa: E402
import hoi4_defines  # noqa: E402
import map_and_tree_intel as mti  # noqa: E402
import military_calculators as mc  # noqa: E402
import strategic_planner  # noqa: E402
import template_calculator as tc  # noqa: E402
from test_player_session_batch import make_playable_state  # noqa: E402


def _make_template_state():
    st = make_playable_state()
    st["snapshot"]["state"]["country_tag"] = "GER"
    st["snapshot"]["state"]["player_country"] = {"id": 1, "tag": "GER"}
    st["inventory"] = {
        "available": True,
        "entries": [
            {"equipment": "infantry_equipment_1", "quantity": 5000},
            {"equipment": "artillery_equipment_1", "quantity": 500},
            {"equipment": "support_equipment_1", "quantity": 400},
            {"equipment": "anti_air_equipment_1", "quantity": 200},
        ],
    }
    st["military"]["training"] = {
        "available": True,
        "template_edit_available": True,
        "army_xp_scale": 100000,
        "army_xp_raw": "5500000",  # 55 XP
        "templates": [
            {
                "index": 0,
                "id": "0000000000000001",
                "name": "Infanterie-Division",
                "division_count": 12,
                "required_manpower": 9000,
                "native_queue_condition": True,
                "combat_stats": {
                    "scale": 100000,
                    "combat_width": 18.0,
                    "max_org": 52.0,
                    "max_strength": 225.0,
                    "soft_attack": 72.0,
                    "hard_attack": 10.0,
                    "defense": 220.0,
                    "breakthrough": 34.0,
                    "armor": 0.0,
                    "piercing": 4.5,
                    "hardness": 0.0,
                    "build_cost_ic": 560.0,
                    "manpower": 9000,
                },
                "composition": {
                    "available": True,
                    "regiments": {
                        "width": 5,
                        "height": 5,
                        "cells": [
                            {"x": 0, "y": y, "definition_id": 1, "key": "infantry"}
                            for y in range(5)
                        ] + [
                            {"x": 1, "y": y, "definition_id": 1, "key": "infantry"}
                            for y in range(4)
                        ],
                    },
                    "support": {"width": 1, "height": 5, "cells": []},
                },
            },
            {
                "index": 1,
                "id": "0000000000000002",
                "name": "Panzer-Division",
                "division_count": 3,
                "required_manpower": 6500,
                "native_queue_condition": True,
                "combat_stats": {
                    "scale": 100000,
                    "combat_width": 20.0,
                    "max_org": 34.0,
                    "max_strength": 160.0,
                    "soft_attack": 155.0,
                    "hard_attack": 95.0,
                    "defense": 170.0,
                    "breakthrough": 230.0,
                    "armor": 68.0,
                    "piercing": 72.0,
                    "hardness": 0.55,
                    "build_cost_ic": 2400.0,
                    "manpower": 6500,
                },
                "composition": {
                    "available": True,
                    "regiments": {
                        "width": 5,
                        "height": 5,
                        "cells": [
                            {"x": 0, "y": 0, "definition_id": 3, "key": "medium_armor"},
                            {"x": 0, "y": 1, "definition_id": 3, "key": "medium_armor"},
                            {"x": 1, "y": 0, "definition_id": 4, "key": "motorized"},
                            {"x": 1, "y": 1, "definition_id": 4, "key": "motorized"},
                        ],
                    },
                    "support": {"width": 1, "height": 5, "cells": []},
                },
            },
        ],
        "sub_unit_catalog": [
            {
                "id": 1,
                "key": "infantry",
                "is_support": False,
                "category": 0,
                "manpower": 1000,
                "can_design": True,
                "unlocked": True,
                "can_train": True,
                "equipment": [{"equipment": "infantry_equipment", "need": 100}],
                "runtime_stats": {
                    "scale": 100000,
                    "combat_width": 2.0,
                    "max_org": 60.0,
                    "soft_attack": 8.0,
                    "hard_attack": 1.1,
                    "defense": 24.0,
                    "breakthrough": 3.5,
                    "armor": 0.0,
                    "piercing": 4.5,
                    "build_cost_ic": 60.0,
                    "manpower": 1000,
                },
            },
            {
                "id": 2,
                "key": "artillery_brigade",
                "is_support": False,
                "category": 1,
                "manpower": 500,
                "can_design": True,
                "unlocked": True,
                "can_train": True,
                "equipment": [{"equipment": "artillery_equipment", "need": 36}],
                "runtime_stats": {
                    "scale": 100000,
                    "combat_width": 3.0,
                    "max_org": 0.0,
                    "soft_attack": 28.0,
                    "hard_attack": 2.0,
                    "defense": 12.0,
                    "breakthrough": 8.0,
                    "armor": 0.0,
                    "piercing": 5.0,
                    "build_cost_ic": 96.0,
                    "manpower": 500,
                },
            },
            {
                "id": 3,
                "key": "medium_armor",
                "is_support": False,
                "category": 2,
                "manpower": 500,
                "can_design": True,
                "unlocked": True,
                "can_train": True,
                "equipment": [{"equipment": "medium_tank_chassis", "need": 50}],
                "runtime_stats": {
                    "scale": 100000,
                    "combat_width": 2.0,
                    "max_org": 10.0,
                    "soft_attack": 32.0,
                    "hard_attack": 24.0,
                    "defense": 10.0,
                    "breakthrough": 48.0,
                    "armor": 85.0,
                    "piercing": 80.0,
                    "build_cost_ic": 520.0,
                    "manpower": 500,
                },
            },
            {
                "id": 4,
                "key": "motorized",
                "is_support": False,
                "category": 0,
                "manpower": 1200,
                "can_design": True,
                "unlocked": True,
                "can_train": True,
                "equipment": [{"equipment": "motorized_equipment", "need": 35}],
                "runtime_stats": {
                    "scale": 100000,
                    "combat_width": 2.0,
                    "max_org": 60.0,
                    "soft_attack": 8.0,
                    "hard_attack": 1.0,
                    "defense": 22.0,
                    "breakthrough": 8.0,
                    "armor": 0.0,
                    "piercing": 4.0,
                    "build_cost_ic": 110.0,
                    "manpower": 1200,
                },
            },
            {
                "id": 10,
                "key": "engineer",
                "is_support": True,
                "category": 9,
                "manpower": 300,
                "can_design": True,
                "unlocked": True,
                "can_train": True,
                "equipment": [{"equipment": "support_equipment", "need": 30}],
                "runtime_stats": {
                    "scale": 100000,
                    "combat_width": 0.0,
                    "max_org": 20.0,
                    "soft_attack": 3.0,
                    "defense": 14.0,
                    "breakthrough": 4.0,
                    "entrenchment": 5.0,
                    "build_cost_ic": 75.0,
                    "manpower": 300,
                },
            },
            {
                "id": 11,
                "key": "artillery",
                "is_support": True,
                "category": 9,
                "manpower": 300,
                "can_design": True,
                "unlocked": True,
                "can_train": True,
                "equipment": [{"equipment": "artillery_equipment", "need": 12}],
                "runtime_stats": {
                    "scale": 100000,
                    "combat_width": 0.0,
                    "max_org": 0.0,
                    "soft_attack": 18.0,
                    "hard_attack": 1.2,
                    "defense": 6.0,
                    "breakthrough": 4.0,
                    "build_cost_ic": 42.0,
                    "manpower": 300,
                },
            },
            {
                "id": 12,
                "key": "anti_air",
                "is_support": True,
                "category": 9,
                "manpower": 300,
                "can_design": True,
                "unlocked": True,
                "can_train": True,
                "equipment": [{"equipment": "anti_air_equipment", "need": 20}],
                "runtime_stats": {
                    "scale": 100000,
                    "combat_width": 0.0,
                    "max_org": 0.0,
                    "soft_attack": 2.0,
                    "hard_attack": 6.0,
                    "defense": 3.0,
                    "breakthrough": 1.0,
                    "ap_attack": 36.0,
                    "build_cost_ic": 80.0,
                    "manpower": 300,
                },
            },
            {
                "id": 13,
                "key": "anti_tank",
                "is_support": True,
                "category": 9,
                "manpower": 300,
                "can_design": True,
                "unlocked": True,
                "can_train": True,
                "equipment": [{"equipment": "anti_tank_equipment", "need": 24}],
                "runtime_stats": {
                    "scale": 100000,
                    "combat_width": 0.0,
                    "max_org": 0.0,
                    "soft_attack": 1.5,
                    "hard_attack": 14.0,
                    "defense": 4.0,
                    "breakthrough": 0.5,
                    "ap_attack": 55.0,
                    "build_cost_ic": 96.0,
                    "manpower": 300,
                },
            },
        ],
    }
    return st


def _make_wartime_frontline_state():
    st = _make_template_state()
    st["politics"]["diplomacy"] = {
        "available": True,
        "targets": [
            {"country_id": 2, "tag": "POL", "at_war": True},
            {"country_id": 3, "tag": "FRA", "at_war": True},
        ],
        "war_opponents": [
            {"country_id": 2, "tag": "POL"},
            {"country_id": 3, "tag": "FRA"},
        ],
    }
    st["localization"] = {
        "entries": {
            "STATE_10": "North Sector",
            "STATE_20": "East Sector",
            "STATE_30": "Coastline",
        }
    }
    # Two disconnected frontlines (North against POL, East against FRA) + 2 unguarded coastal ports.
    st["map"] = {
        "available": True,
        "own_tag": "GER",
        "own_country_id": 1,
        "countries": {1: "GER", 2: "POL", 3: "FRA"},
        "provinces": [
            {"id": 101, "o": 1, "c": 1, "s": 10, "vp": 15, "e": [[102, 0], [201, 0]]},
            {"id": 102, "o": 1, "c": 1, "s": 10, "vp": 5, "e": [[101, 0], [103, 0], [201, 0]]},
            {"id": 103, "o": 1, "c": 1, "s": 10, "vp": 0, "e": [[102, 0], [202, 0]]},
            {"id": 201, "o": 2, "c": 2, "s": 85, "vp": 10, "e": [[101, 0], [102, 0]]},
            {"id": 202, "o": 2, "c": 2, "s": 85, "vp": 0, "e": [[103, 0]]},
            {"id": 301, "o": 1, "c": 1, "s": 20, "vp": 10, "e": [[302, 0], [401, 2]]},
            {"id": 302, "o": 1, "c": 1, "s": 20, "vp": 0, "e": [[301, 0], [402, 1]]},
            {"id": 401, "o": 3, "c": 3, "s": 28, "vp": 20, "e": [[301, 2]]},
            {"id": 402, "o": 3, "c": 3, "s": 28, "vp": 5, "e": [[302, 1]]},
            {"id": 501, "o": 1, "c": 1, "s": 30, "vp": 10, "port": True, "coast": True, "e": [[502, 0]]},
            {"id": 502, "o": 1, "c": 1, "s": 30, "vp": 5, "port": True, "coast": True, "e": [[501, 0]]},
        ],
    }

    units = []
    north_ids = []
    for i in range(1, 7):
        uid = f"000000010000000{i}"
        north_ids.append(uid)
        units.append({
            "id": uid,
            "province": 101 if i <= 3 else 102,
            "destination": 0,
            "exercise": {"army": {"id": "a1"}},
            "logistics": {
                "available": True,
                "equipment": {"template_id": "0000000000000001"},
                "supply": {"native_status_ratio_raw": 95000, "scale": 100000},
            },
            "readiness": {"available": True, "organization_ratio_raw": 92000, "strength_ratio_raw": 100000},
        })

    east_ids = []
    for i in range(1, 9):
        uid = f"000000020000000{i}"
        east_ids.append(uid)
        units.append({
            "id": uid,
            "province": 301 if i <= 5 else 302,
            "destination": 0,
            "exercise": {"army": {"id": "a2"}},
            "logistics": {
                "available": True,
                "equipment": {"template_id": "0000000000000001"},
                # Low supply on East army -> triggers supply overload & bottleneck!
                "supply": {"native_status_ratio_raw": 52000, "scale": 100000},
            },
            "readiness": {"available": True, "organization_ratio_raw": 65000, "strength_ratio_raw": 98000},
        })

    st["military"]["units"] = units
    st["military"]["readiness_ratio_scale"] = 100000
    st["military"]["armies"] = {
        "available": True,
        "targets": [
            {
                "index": 1,
                "id": "a1",
                "members": north_ids,
                "battle_plan_tree": {
                    "available": True,
                    "orders": [
                        {
                            "id": 10,
                            "native_type": 2,
                            "auxiliary": False,
                            "provinces": [101, 102, 103],
                            "assigned_units": north_ids,
                        }
                    ],
                },
            },
            {
                "index": 2,
                "id": "a2",
                "members": east_ids,
                "battle_plan_tree": {
                    "available": True,
                    "orders": [
                        {
                            "id": 20,
                            "native_type": 2,
                            "auxiliary": False,
                            "provinces": [301, 302],
                            "assigned_units": east_ids,
                        }
                    ],
                },
            },
        ],
    }
    st["military"]["supply_nodes"] = {
        "available": True,
        "supported_actions": ["supply.set_motorization"],
        "nodes": [
            {"province": 301, "motorization_level": 0, "can_set_motorization": True, "public_context": {"state_id": 20, "state_name": "East Sector"}},
            {"province": 101, "motorization_level": 1, "can_set_motorization": True, "public_context": {"state_id": 10, "state_name": "North Sector"}},
            {"province": 501, "motorization_level": 2, "can_set_motorization": True, "public_context": {"state_id": 30, "state_name": "Coastline"}},
        ],
    }
    return st


class MilitaryCalculatorsTests(unittest.TestCase):
    def test_real_game_defines_and_terrain_loading(self):
        real_root = mti._resolve_game_root(None)
        if not real_root or not (Path(real_root) / "common" / "defines" / "00_defines.lua").is_file():
            self.skipTest("HOI4 game common files unavailable")
        bundle = hoi4_defines.get_hoi4_defines(real_root)
        self.assertEqual(bundle["source"], "runtime_first_1201_baseline")
        self.assertEqual(bundle["terrain"]["plains"]["combat_width"], 70)
        self.assertEqual(bundle["terrain"]["plains"]["combat_support_width"], 35)
        self.assertEqual(bundle["terrain"]["forest"]["combat_width"], 60)
        self.assertEqual(bundle["terrain"]["mountain"]["combat_width"], 50)
        self.assertAlmostEqual(bundle["terrain"]["mountain"]["attack"], -0.50, places=2)
        self.assertEqual(bundle["defines"]["BASE_CHANCE_TO_AVOID_HIT"], 90.0)
        self.assertEqual(bundle["defines"]["CHANCE_TO_AVOID_HIT_AT_NO_DEF"], 60.0)
        self.assertAlmostEqual(bundle["defines"]["RIVER_CROSSING_PENALTY"], -0.30, places=2)
        self.assertAlmostEqual(bundle["defines"]["RIVER_CROSSING_PENALTY_LARGE"], -0.60, places=2)
        self.assertAlmostEqual(bundle["defines"]["BASE_FORT_PENALTY"], -0.15, places=2)
        self.assertEqual(bundle["defines"]["PIERCING_THRESHOLDS"], (1.0, 0.75, 0.5, 0.0))
        self.assertEqual(bundle["defines"]["PIERCING_THRESHOLD_DAMAGE_VALUES"], (1.0, 0.8, 0.65, 0.5))

    def test_template_optimizer_constraints_and_legal_steps(self):
        st = _make_template_state()
        # Backward compatibility check on evaluate_templates
        legacy = tc.evaluate_templates(st, role="infantry_hold")
        self.assertTrue(legacy["available"])
        self.assertIn("infantry_hold", legacy["role_recommendations"])

        res = tc.optimize_template(
            st,
            params={
                "terrain": "mixed",
                "role": "infantry_hold",
                "min_width": 18,
                "max_width": 25,
                "min_org": 38.0,
                "max_ic": 800.0,
                "min_piercing": 16.0,
                "max_xp": 45.0,
            },
        )
        self.assertTrue(res["available"])
        self.assertEqual(res["role"], "infantry_hold")
        self.assertEqual(res["terrain"], "mixed")
        self.assertEqual(len(res["template_rankings"]), 2)
        self.assertTrue(len(res["upgrade_candidates"]) >= 1)
        self.assertLessEqual(len(res["upgrade_candidates"]), 3)

        top = res["upgrade_candidates"][0]
        self.assertTrue(top["constraints_met"], f"Expected constraints met, got {top['violations']}")
        self.assertLessEqual(top["xp_cost"], 45.0)
        self.assertGreater(top["width_efficiency"], 0.7)
        self.assertIn("1_dir", top["width_packing"])
        self.assertIn("2_dir", top["width_packing"])
        self.assertIn("3_dir", top["width_packing"])
        self.assertGreater(top["effective_per_width"]["soft_attack"], 0.0)
        self.assertGreater(top["ic_efficiency"], 0.0)
        self.assertGreaterEqual(top["after_stats"]["ap_attack"], 16.0)
        self.assertEqual(top["army_retrofit_estimate"]["matched_divisions"], 12)
        self.assertGreater(top["army_retrofit_estimate"]["total_extra_ic"], 0.0)
        self.assertTrue(len(top["army_retrofit_estimate"]["equipment_deltas"]) >= 1)

        # Every generated step must validate cleanly against episode.validate_decision sequentially!
        sim_st = copy.deepcopy(st)
        snap = sim_st["snapshot"]
        for step in top["steps"]:
            dec = {
                "operation": step["operation"],
                "parameter": step["parameter"],
                "secondary": step["secondary"],
                "world": snap["world"]["incarnation"],
                "action_revision": snap["action_revision"],
            }
            op, param, sec = episode.validate_decision(sim_st, dec)
            self.assertEqual(op, "military.template_update")
            # Apply step to sim_st so subsequent steps validate against updated composition!
            comp = sim_st["military"]["training"]["templates"][top["base_template_index"]]["composition"]
            grid = comp["support" if step["grid"] == "support" else "regiments"]
            cx, cy = step["cell"]
            if step["action"] == "add":
                grid["cells"].append({"x": cx, "y": cy, "definition_id": sec, "key": step["sub_unit_key"]})
            else:
                grid["cells"] = [c for c in grid["cells"] if not (c.get("x") == cx and c.get("y") == cy)]

    def test_template_optimizer_downsizes_overwidth_template(self):
        st = _make_template_state()
        res = tc.optimize_template(
            st,
            params={
                "terrain": "mountain",
                "role": "infantry_hold",
                "base_template_index": 0,
                "min_width": 14,
                "max_width": 16,
                "max_xp": 30.0,
            },
        )
        self.assertTrue(res["available"])
        top = res["upgrade_candidates"][0]
        self.assertTrue(top["constraints_met"])
        self.assertLessEqual(top["after_stats"]["combat_width"], 16.0)
        self.assertTrue(any(s["action"] == "remove" for s in top["steps"]))

    def test_frontline_allocator_auto_and_weighted_with_ports_and_bottleneck(self):
        st = _make_wartime_frontline_state()

        # 1. Auto border + VP weights
        auto_res = mc.calculate_frontline_allocator(st)
        self.assertTrue(auto_res["available"])
        self.assertEqual(auto_res["weight_source"], "auto_border_and_vp")
        self.assertEqual(auto_res["summary"]["total_divisions"], 14)
        self.assertEqual(auto_res["summary"]["reserve_divisions"], 0)
        self.assertTrue(len(auto_res["supply_bottlenecks"]) >= 1)
        # Bottleneck hub 301 (East Sector, motor=0) should be top motorization recommendation!
        self.assertTrue(len(auto_res["motorization_recommendations"]) >= 1)
        top_moto = auto_res["motorization_recommendations"][0]
        self.assertEqual(top_moto["operation"], "supply.set_motorization")
        self.assertEqual(top_moto["parameter"], 301)
        self.assertEqual(top_moto["secondary"], 2)

        # 2. Explicit sector_weights + reserve_fraction + coastal_ports
        weighted = mc.calculate_frontline_allocator(
            st,
            params={
                "sector_weights": {"North": 0.5, "East": 0.3, "coastal_ports": 0.2},
                "reserve_fraction": 0.2,
                "army_cap": 24,
                "include_port_garrison": True,
            },
        )
        self.assertTrue(weighted["available"])
        self.assertEqual(weighted["weight_source"], "user_override")
        self.assertEqual(
            weighted["summary"]["allocated_divisions"] + weighted["summary"]["reserve_divisions"],
            weighted["summary"]["total_divisions"],
        )
        self.assertGreaterEqual(weighted["summary"]["reserve_divisions"], 3)
        by_name = {s["name"]: s for s in weighted["sectors"]}
        self.assertIn("coastal_ports", by_name)
        for sec in weighted["sectors"]:
            expected_armies = 0 if sec["recommended_divs"] == 0 else (sec["recommended_divs"] + 23) // 24
            self.assertEqual(sec["recommended_armies"], expected_armies)
            self.assertEqual(sec["delta_divs"], sec["recommended_divs"] - sec["current_divs"])

    def test_frontline_allocator_prewar_expected_enemy_fallback(self):
        st = _make_wartime_frontline_state()
        st["politics"]["diplomacy"] = {
            "available": True,
            "targets": [{"country_id": 2, "tag": "POL", "at_war": False}],
            "war_opponents": [],
        }
        strategic_planner.update_strategic_plan(
            st, war_plan=[{"target_tag": "POL", "casus_belli": "justify", "expected_enemies": []}]
        )
        res = mc.calculate_frontline_allocator(st, params={"include_port_garrison": False})
        self.assertTrue(res["available"])
        self.assertEqual(res["sector_source"], "prewar_enemy_borders")
        self.assertEqual(len(res["sectors"]), 1)
        self.assertEqual(res["sectors"][0]["enemies"], ["POL"])

    def test_combat_whatif_exact_hit_avoidance_and_piercing_math(self):
        st = _make_wartime_frontline_state()
        # Controlled plains engagement: 1 attacker div vs 1 custom enemy div.
        # Attacker template 0: soft=72, brk=34, piercing=4.5, armor=0.
        # Enemy: def=50 (so 72 -> 50 blocked at 10% + 22 unblocked at 40% = 5.0 + 8.8 = 13.8),
        # enemy soft=60 (vs brk=34 -> 34*0.1 + 26*0.4 = 3.4 + 10.4 = 13.8).
        res = mc.calculate_combat_whatif(
            st,
            params={
                "template_index": 0,
                "terrain": "plains",
                "river_crossing": "none",
                "attacker_divs": 1,
                "enemy_profile": "custom",
                "enemy_divs": 1,
                "enemy_defense": 50.0,
                "enemy_soft_attack": 60.0,
                "enemy_armor": 0.0,
                "enemy_piercing": 0.0,
                "enemy_entrenchment": 0.0,
                "enemy_fort_level": 0,
            },
        )
        self.assertTrue(res["available"])
        self.assertAlmostEqual(res["attacker"]["blocked_hits_10pct"], 5.0, places=2)
        self.assertAlmostEqual(res["attacker"]["unblocked_hits_40pct"], 8.8, places=2)
        self.assertAlmostEqual(res["attacker"]["effective_hp_firepower"], 13.8, places=2)
        self.assertAlmostEqual(res["defender"]["blocked_hits_10pct"], 3.4, places=2)
        self.assertAlmostEqual(res["defender"]["unblocked_hits_40pct"], 10.4, places=2)
        self.assertAlmostEqual(res["defender"]["effective_hp_firepower"], 13.8, places=2)
        self.assertAlmostEqual(res["exchange_ratio"], 1.0, places=3)
        self.assertEqual(res["verdict"], "marginal")

        # Partial piercing test (ratio 0.8 -> 0.80x dmg; 0.6 -> 0.65x dmg; <0.5 -> 0.50x dmg)
        res_unpierced = mc.calculate_combat_whatif(
            st,
            params={
                "template_index": 0,
                "terrain": "plains",
                "river_crossing": "none",
                "attacker_divs": 2,
                "enemy_profile": "armor_medium",
            },
        )
        self.assertEqual(res_unpierced["attacker"]["piercing_multiplier"], 0.5)
        self.assertTrue(res_unpierced["defender"]["unpierced_by_attacker"])
        self.assertEqual(res_unpierced["verdict"], "unfavorable")
        self.assertIn("unpierced enemy armor", res_unpierced["reason_summary"])

        # Friendly armor_spearhead (template 1, piercing 72 >= enemy armor 65, armor 68 > piercing 60)
        res_armor = mc.calculate_combat_whatif(
            st,
            params={
                "template_index": 1,
                "terrain": "plains",
                "river_crossing": "none",
                "attacker_divs": 4,
                "enemy_profile": "armor_medium",
            },
        )
        self.assertEqual(res_armor["attacker"]["piercing_multiplier"], 1.0)
        self.assertTrue(res_armor["attacker"]["unpierced_by_defender"])
        self.assertEqual(res_armor["verdict"], "favorable")

    def test_combat_whatif_army_auto_lookup_and_river_fort_penalties(self):
        st = _make_wartime_frontline_state()
        # Province 401 only connects to own province 301 via edge kind 2 (large river)!
        # Army 2 has avg_supply_pct=52.0% -> supply penalty applied automatically.
        res = mc.calculate_combat_whatif(
            st,
            params={
                "army_index": 2,
                "target_province": 401,
                "terrain": "mountain",
                "enemy_profile": "infantry_entrenched",
                "enemy_fort_level": 2,
                "attacker_divs": 4,
                "attack_directions": 1,
            },
        )
        self.assertTrue(res["available"])
        self.assertEqual(res["geography"]["river_crossing"], "large")
        self.assertEqual(res["geography"]["crossing_source"], "auto_detected_all_edges")
        self.assertAlmostEqual(res["attacker"]["supply_pct"], 52.0, places=1)
        self.assertAlmostEqual(res["modifiers"]["terrain_attack_mod"], -0.50, places=2)
        self.assertAlmostEqual(res["modifiers"]["river_mod"], -0.60, places=2)
        self.assertAlmostEqual(res["modifiers"]["fort_mod"], -0.30, places=2)
        self.assertLess(res["modifiers"]["supply_mod"], 0.0)
        self.assertEqual(res["verdict"], "unfavorable")
        self.assertIn("mountain -50%", res["reason_summary"])
        self.assertIn("large river -60%", res["reason_summary"])
        self.assertIn("fort lv2 -30%", res["reason_summary"])

    def test_frontline_allocator_suppresses_motorization_with_zero_or_low_trucks(self):
        # Case 1: Explicit 0 motorized_equipment in entries -> no motorization_recommendations + note
        st_zero = _make_wartime_frontline_state()
        st_zero["inventory"]["entries"].append({"equipment": "motorized_equipment_1", "quantity": 0})
        res_zero = mc.calculate_frontline_allocator(st_zero)
        self.assertEqual(res_zero["motorization_recommendations"], [])
        self.assertIn("Insufficient trucks in stockpile (<50)", res_zero.get("motorization_note", ""))

        # Case 2: entries_complete=True without motorized_equipment -> known 0 stockpile -> suppressed
        st_comp = _make_wartime_frontline_state()
        st_comp["inventory"]["entries_complete"] = True
        res_comp = mc.calculate_frontline_allocator(st_comp)
        self.assertEqual(res_comp["motorization_recommendations"], [])
        self.assertIn("Insufficient trucks in stockpile (<50)", res_comp.get("motorization_note", ""))

        # Case 3: motorized_equipment has a deficit and stockpile < 50 (e.g. 30) -> suppressed
        st_def = _make_wartime_frontline_state()
        st_def["inventory"] = {
            "available": True,
            "entries": [{"equipment": "motorized_equipment_1", "quantity": 30}],
            "shortages": {
                "available": True,
                "fixed_scale": 100000,
                "entries": [
                    {"archetype": "motorized_equipment", "stockpile_raw": "3000000", "deficit_raw": "5000000"},
                ],
            },
        }
        res_def = mc.calculate_frontline_allocator(st_def)
        self.assertEqual(res_def["motorization_recommendations"], [])
        self.assertIn("Insufficient trucks in stockpile (<50)", res_def.get("motorization_note", ""))

        # Case 4: >= 50 trucks with no deficit -> recommendations active
        st_ok = _make_wartime_frontline_state()
        st_ok["inventory"]["entries"].append({"equipment": "motorized_equipment_1", "quantity": 120})
        res_ok = mc.calculate_frontline_allocator(st_ok)
        self.assertTrue(len(res_ok["motorization_recommendations"]) >= 1)
        self.assertNotIn("motorization_note", res_ok)


if __name__ == "__main__":
    unittest.main()

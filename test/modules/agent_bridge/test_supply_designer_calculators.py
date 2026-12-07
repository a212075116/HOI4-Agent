"""Pure-runtime unit tests for supply_designer_calculators (#18 & #19)."""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
TOOLS_DIR = ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import supply_designer_calculators as sdc  # noqa: E402


def _make_supply_state(*, trucks=80, trains=20, train_deficit=35, convoys=120):
    return {
        "snapshot": {
            "state": {
                "player_country": {"id": 1, "tag": "GER"},
            }
        },
        "map": {
            "available": True,
            "own_country_id": 1,
            "capital_province": 100,
            "provinces": [
                {"id": 100, "s": 10, "c": 1, "vp": 20, "e": [[101, 0], [201, 0]]},
                {"id": 101, "s": 10, "c": 1, "vp": 1, "e": [[100, 0], [102, 0]]},
                {"id": 102, "s": 10, "c": 1, "vp": 1, "e": [[101, 0]]},
                {"id": 201, "s": 20, "c": 1, "vp": 5, "e": [[100, 0], [202, 0]]},
                {"id": 202, "s": 20, "c": 1, "vp": 1, "e": [[201, 0]]},
                {"id": 301, "s": 30, "c": 1, "vp": 3, "coastal": True, "naval_base": 2, "e": [[302, 0]]},
                {"id": 302, "s": 30, "c": 1, "vp": 1, "e": [[301, 0]]},
            ],
            "ports": [301],
            "coasts": [301],
        },
        "military": {
            "available": True,
            "units": [
                # Rear hub 201 has full supply, no combat
                {"id": "u1", "province": 202, "combat": {"memberships": 0}, "logistics": {"available": True, "supply": {"native_status_ratio_raw": 100000, "scale": 100000}}},
                # Frontline pocket around hub 101 has severe low supply + active combat
                {"id": "u2", "province": 101, "combat": {"memberships": 1}, "logistics": {"available": True, "supply": {"native_status_ratio_raw": 42000, "scale": 100000}}},
                {"id": "u3", "province": 102, "combat": {"memberships": 1}, "logistics": {"available": True, "supply": {"native_status_ratio_raw": 55000, "scale": 100000}}},
                # Overseas low-supply unit at port 302
                {"id": "u4", "province": 302, "combat": {"memberships": 0}, "logistics": {"available": True, "supply": {"native_status_ratio_raw": 62000, "scale": 100000}}},
            ],
            "combat_context": {
                "available": True,
                "battles": [{"id": "b1", "province": 101, "own_side": "attacker", "own_participants": ["u2"]}],
            },
            "supply_nodes": {
                "available": True,
                "nodes": [
                    {"province": 201, "motorization_level": 0, "can_set_motorization": True, "public_context": {"state_id": 20, "state_name": "Hinterland"}},
                    {"province": 101, "motorization_level": 0, "can_set_motorization": True, "public_context": {"state_id": 10, "state_name": "Combat Front"}},
                    {"province": 301, "motorization_level": 1, "can_set_motorization": True, "public_context": {"state_id": 30, "state_name": "Island Port"}},
                ],
            },
        },
        "inventory": {
            "available": True,
            "shortages": {
                "available": True,
                "fixed_scale": 100000,
                "entries": [
                    {"archetype": "motorized_equipment", "stockpile_raw": str(int(trucks * 100000)), "deficit_raw": "0"},
                    {"archetype": "train_equipment", "stockpile_raw": str(int(trains * 100000)), "deficit_raw": str(int(train_deficit * 100000))},
                    {"archetype": "convoy", "stockpile_raw": str(int(convoys * 100000)), "deficit_raw": "0"},
                ],
            },
        },
        "construction": {
            "available": True,
            "civilian_factories": 20,
            "factory_allocation": {"construction": 15},
            "locations": [
                {"id": 10, "decision_info": {"state_name": "Combat Front", "buildings": [{"name": "infrastructure", "level": 3}]}},
                {"id": 20, "decision_info": {"state_name": "Hinterland", "buildings": [{"name": "infrastructure", "level": 4}]}},
                {"id": 30, "coastal": True, "decision_info": {"state_name": "Island Port", "buildings": [{"name": "infrastructure", "level": 2}, {"name": "naval_base", "level": 2}]}},
            ],
        },
        "production": {
            "available": True,
            "trade": {
                "available": True,
                "contracts": [
                    {"id": 9001, "resource": "rubber", "allocated_factories": 2, "units": 16},
                ],
            },
        },
    }


def _make_designer_state():
    return {
        "snapshot": {"state": {"player_country": {"id": 1, "tag": "GER"}}},
        "world_live": {
            "countries": [
                {
                    "country_id": 1,
                    "tag": "GER",
                    "is_player": True,
                    "researched_technologies": [
                        "basic_medium_tank_chassis",
                        "improved_medium_tank_chassis",
                        "armor_tech_3",
                        "engine_tech_3",
                        "basic_small_airframe",
                        "improved_small_airframe",
                        "engines_3",
                        "improved_ship_hull_light",
                        "improved_ship_hull_cruiser",
                        "basic_submarine_snorkel",
                    ],
                }
            ]
        },
        "production": {
            "available": True,
            "lines": [
                {"line": 1, "equipment": "small_plane_airframe_2", "active_factories": 10},
            ],
            "resources": {
                "available": True,
                "entries": [
                    {"name": "steel", "balance": 40},
                    {"name": "aluminium", "balance": 18},
                    {"name": "rubber", "balance": 0},
                    {"name": "tungsten", "balance": 12},
                    {"name": "chromium", "balance": -2},
                ],
            },
        },
        "military": {
            "available": True,
            "air": {
                "available": True,
                "wings": [
                    {"id": "w1", "aircraft_count": 100, "assigned_region": 7, "mission_mask": 1, "training": False},
                    {"id": "w2", "aircraft_count": 50, "assigned_region": 0, "mission_mask": 0, "training": False},
                ],
            },
            "navy": {
                "available": True,
                "fleets": [
                    {
                        "id": "f_main",
                        "name": "High Seas Fleet",
                        "task_forces": [
                            {
                                "id": "tf_under_screened",
                                "ships": [
                                    {"id": "s1", "type_key": "ship_hull_heavy_2_battleship"},
                                    {"id": "s2", "type_key": "ship_hull_heavy_2_battleship"},
                                    {"id": "s3", "type_key": "ship_hull_light_2_destroyer"},
                                    {"id": "s4", "type_key": "ship_hull_light_2_destroyer"},
                                    {"id": "s5", "type_key": "ship_hull_light_2_destroyer"},
                                ],
                            },
                            {
                                "id": "tf_cv_overcrowd",
                                "ships": [
                                    {"id": "c1", "type_key": "ship_hull_carrier_2"},
                                    {"id": "c2", "type_key": "ship_hull_carrier_2"},
                                    {"id": "c3", "type_key": "ship_hull_carrier_2"},
                                    {"id": "c4", "type_key": "ship_hull_carrier_2"},
                                    {"id": "c5", "type_key": "ship_hull_carrier_2"},
                                ]
                                + [{"id": f"dd{i}", "type_key": "destroyer_2"} for i in range(20)],
                            },
                        ],
                    }
                ],
            },
        },
    }


class SupplyDesignerCalculatorsTests(unittest.TestCase):
    def test_supply_planner_80_trucks_caps_to_one_upgrade_flags_trains_and_warns_hub(self):
        st = _make_supply_state(trucks=80, trains=12, train_deficit=35, convoys=120)
        res = sdc.calculate_supply_logistics_planner(
            st,
            params={"truck_reserve_floor": 40, "max_recommendations": 8},
            game_root="Z:/nonexistent_disk_path_must_be_ignored",
        )
        self.assertTrue(res["available"])
        self.assertEqual(res["data_source"], "live_runtime_memory")

        audit = res["logistics_stockpile_audit"]
        self.assertEqual(audit["trucks_available"], 80.0)
        self.assertEqual(audit["max_motorization_upgrades_affordable"], 1)
        self.assertTrue(audit["train_shortage_warning"])
        self.assertEqual(audit["train_deficit"], 35.0)
        self.assertEqual(audit["convoy_demand"]["trade_imports"], 16)
        self.assertEqual(audit["convoy_demand"]["overseas_divisions"], 1)

        # Strictly 1 upgrade action, targeting highest low-supply combat hub (province 101)
        actions = res["ready_actions"]
        self.assertEqual(len(actions), 1)
        self.assertEqual(actions[0]["operation"], "supply.set_motorization")
        self.assertEqual(actions[0]["province"], 101)
        self.assertEqual(actions[0]["secondary"], 1)

        # 20,000 IC supply hub explicitly warned as extremely_expensive_last_resort
        remedies = res["supply_cure_options"]["remedy_cost_comparison"]
        hub_remedy = next(r for r in remedies if r["remedy"] == "build_supply_hub")
        self.assertEqual(hub_remedy["ic_cost"], 20000)
        self.assertEqual(hub_remedy["warning"], "extremely_expensive_last_resort")
        self.assertFalse(hub_remedy["recommended"])

    def test_supply_planner_zero_trucks_emits_zero_motorization_and_recommends_pull_infra_port(self):
        st = _make_supply_state(trucks=0, trains=50, train_deficit=0, convoys=25)
        res = sdc.calculate_supply_logistics_planner(
            st,
            params={"truck_reserve_floor": 40, "max_recommendations": 8},
        )
        self.assertTrue(res["available"])
        self.assertEqual(res["logistics_stockpile_audit"]["max_motorization_upgrades_affordable"], 0)
        self.assertEqual(res["ready_actions"], [])
        self.assertEqual(res["hub_motorization_plan"]["recommended_upgrade_count"], 0)

        non_moto = res["supply_cure_options"]["non_motorization_recommendations"]
        remedies = {r["remedy"] for r in non_moto}
        self.assertIn("pull_excess_divisions", remedies)
        self.assertIn("upgrade_infrastructure", remedies)
        self.assertIn("upgrade_coastal_port", remedies)

    def test_tank_optimizer_enforces_reliability_speed_and_piercing_thresholds(self):
        st = _make_designer_state()
        med = sdc.calculate_equipment_designer_optimizer(
            st,
            params={
                "domain": "tank",
                "tank_role": "medium_breakthrough",
                "enemy_expected_piercing": 30.0,
            },
            game_root="Z:/nonexistent_disk_path_must_be_ignored",
        )
        self.assertTrue(med["available"])
        self.assertEqual(med["data_source"], "live_runtime_memory")
        self.assertFalse(med["native_designer_support"]["create_equipment_variant_native"])

        mb = med["tank_blueprint"]
        self.assertEqual(mb["tech_era"], 1940)
        self.assertGreaterEqual(mb["stats"]["reliability_pct"], 80.0)
        self.assertGreaterEqual(mb["stats"]["speed_kmh"], 8.0)
        self.assertFalse(mb["constraints"]["attrition_trap_flagged"])
        self.assertLessEqual(mb["armor_vs_enemy"]["damage_taken_multiplier"], 0.65)
        self.assertGreater(mb["stats"]["armor"], 30.0)

        inf = sdc.calculate_equipment_designer_optimizer(
            st,
            params={
                "domain": "tank",
                "tank_role": "infantry_support",
                "enemy_expected_piercing": 30.0,
            },
        )["tank_blueprint"]
        self.assertGreaterEqual(inf["stats"]["reliability_pct"], 80.0)
        self.assertGreaterEqual(inf["stats"]["speed_kmh"], 4.0)
        self.assertTrue(inf["armor_vs_enemy"]["unpierced_05x_bonus"])
        self.assertAlmostEqual(inf["armor_vs_enemy"]["damage_taken_multiplier"], 0.5)

        td = sdc.calculate_equipment_designer_optimizer(
            st,
            params={
                "domain": "tank",
                "tank_role": "cheap_td",
                "enemy_expected_piercing": 30.0,
            },
        )["tank_blueprint"]
        self.assertGreaterEqual(td["stats"]["reliability_pct"], 80.0)
        self.assertGreater(td["stats"]["piercing"], 45.0)
        self.assertTrue(any("chromium_bottleneck" in w for w in td["resource_warnings"]))

    def test_air_optimizer_uses_drop_tanks_above_800km_and_flags_zero_rubber(self):
        st = _make_designer_state()
        res = sdc.calculate_equipment_designer_optimizer(
            st,
            params={
                "domain": "air",
                "air_role": "air_superiority",
                "target_air_range_km": 920,
            },
        )
        bp = res["air_blueprint"]
        self.assertEqual(bp["tech_era"], 1940)
        self.assertGreaterEqual(bp["stats"]["range_km"], 920)
        self.assertTrue(bp["uses_drop_tanks"])
        self.assertIn("drop_tanks", bp["modules"])

        wing_audit = res["air_wing_audit"]
        self.assertEqual(wing_audit["wing_count"], 2)
        self.assertEqual(wing_audit["total_aircraft"], 150)
        self.assertEqual(wing_audit["idle_wings"], 1)
        self.assertTrue(any("RUBBER_SHORTAGE_AIR" in w for w in wing_audit["warnings"]))

    def test_navy_fleet_audit_detects_screening_deficit_and_carrier_overcrowding(self):
        st = _make_designer_state()
        res = sdc.calculate_equipment_designer_optimizer(
            st,
            params={
                "domain": "navy",
                "navy_role": "carrier_strike",
            },
        )
        self.assertEqual(res["navy_blueprint"]["stats"]["max_carriers_per_task_force"], 4)
        audit = res["fleet_audit"]
        self.assertEqual(audit["fleet_count"], 1)
        self.assertEqual(audit["task_force_count"], 2)
        self.assertEqual(audit["screening_deficit_count"], 1)
        self.assertEqual(audit["carrier_overcrowding_count"], 1)

        tf_by_id = {tf["task_force_id"]: tf for tf in audit["task_forces"]}
        self.assertTrue(tf_by_id["tf_under_screened"]["screening_deficit"])
        self.assertAlmostEqual(tf_by_id["tf_under_screened"]["screen_to_capital_ratio"], 1.5)
        self.assertFalse(tf_by_id["tf_under_screened"]["carrier_overcrowding"])

        self.assertTrue(tf_by_id["tf_cv_overcrowd"]["carrier_overcrowding"])
        self.assertEqual(tf_by_id["tf_cv_overcrowd"]["carriers"], 5)
        self.assertFalse(tf_by_id["tf_cv_overcrowd"]["screening_deficit"])

    def test_all_designer_roles_and_supply_hub_last_resort_horizon(self):
        st = _make_designer_state()
        full = sdc.calculate_equipment_designer_optimizer(
            st,
            params={
                "domain": "all",
                "air_role": "cas",
                "target_air_range_km": 700,
                "navy_role": "light_cruiser_screen_killer",
            },
        )
        self.assertIn("tank_blueprint", full)
        self.assertIn("air_blueprint", full)
        self.assertIn("navy_blueprint", full)
        self.assertEqual(full["air_blueprint"]["role"], "cas")
        self.assertGreater(full["air_blueprint"]["stats"]["ground_attack"], 0.0)
        self.assertEqual(full["navy_blueprint"]["role"], "light_cruiser_screen_killer")
        self.assertIn("convoy_raider_sub", full["navy_role_blueprints"])
        self.assertTrue(full["navy_role_blueprints"]["convoy_raider_sub"]["stats"]["snorkel_equipped"])

        nb = sdc.calculate_equipment_designer_optimizer(
            st, params={"domain": "air", "air_role": "naval_bomber"}
        )["air_blueprint"]
        self.assertGreater(nb["stats"]["naval_attack"], 0.0)

        # Supply hub with zero hubs nearby and horizon > 180 days
        sup = _make_supply_state(trucks=0, trains=20, train_deficit=0, convoys=100)
        sup["military"]["supply_nodes"]["nodes"] = []
        sup_long = sdc.calculate_supply_logistics_planner(sup, params={"horizon_days": 240})
        hub_opt = next(
            r for r in sup_long["supply_cure_options"]["remedy_cost_comparison"]
            if r["remedy"] == "build_supply_hub"
        )
        self.assertEqual(hub_opt["warning"], "extremely_expensive_last_resort")
        self.assertTrue(hub_opt["last_resort_conditions_met"])
        self.assertTrue(hub_opt["recommended"])

        # Invalid state guard
        bad = sdc.calculate_supply_logistics_planner(None)
        self.assertFalse(bad["available"])
        self.assertEqual(bad["data_source"], "live_runtime_memory")

    def test_7_live_ram_v2_designer_solver_tank_air_navy_and_legacy_fallback(self):
        st = _make_supply_state()
        st["production"]["designer_supported"] = True
        st["designer"] = {
            "available": True,
            "scope": "live_1201_equipment_designer",
            "country_id": 1,
            "world": 1,
            "action_revision": 10,
            "dlc": {
                "dlc_bits": 257535,
                "mtg_ship_designer": True,
                "nsb_tank_designer": True,
                "bba_air_designer": True,
                "aat_mio_market": True,
            },
            "xp": {"army": 45.0, "navy": 30.0, "air": 25.0},
            "unlocked_modules": [
                {"key": "tank_close_support_gun", "category": "tank_small_main_armament", "xp_cost": 1.0, "add_stats": {"soft_attack": 22.0, "hard_attack": 5.0, "ap_attack": 10.0, "build_cost_ic": 4.0, "reliability": -0.1}, "resources": {"steel": 1.0}},
                {"key": "tank_flamethrower", "category": "tank_flamethrower", "xp_cost": 1.0, "add_stats": {"soft_attack": 6.0, "build_cost_ic": 1.0}},
                {"key": "tank_medium_three_man_tank_turret", "category": "tank_medium_turret_type", "xp_cost": 2.0, "add_stats": {"breakthrough": 18.0, "build_cost_ic": 2.0}},
                {"key": "tank_bogie_suspension", "category": "tank_suspension_type", "xp_cost": 1.0, "add_stats": {"build_cost_ic": 0.5, "reliability": 0.05}},
                {"key": "tank_riveted_armor", "category": "tank_armor_type", "xp_cost": 1.0, "add_stats": {"defense": 2.0}, "multiply_stats": {"build_cost_ic": -0.2}},
                {"key": "tank_gasoline_engine", "category": "tank_engine_type", "xp_cost": 1.0, "add_stats": {"build_cost_ic": 1.0, "maximum_speed": 1.0}, "multiply_stats": {"maximum_speed": 0.15}},
                {"key": "tank_radio_1", "category": "tank_radio_module", "xp_cost": 1.0, "add_stats": {"build_cost_ic": 0.5}, "multiply_stats": {"breakthrough": 0.15, "defense": 0.2}},
                {"key": "light_mg_4x", "category": "fighter_weapon", "xp_cost": 2.0, "allow_mission_types": 5, "add_stats": {"air_attack": 10.0, "build_cost_ic": 2.2, "weight": 2.0}},
                {"key": "bomb_locks", "category": "cas_weapon", "xp_cost": 2.0, "allow_mission_types": 530, "add_stats": {"build_cost_ic": 1.0}, "mission_stats": [{"missions": 514, "add_stats": {"weight": 4.0, "air_ground_attack": 6.0}}]},
                {"key": "torpedo_mounting", "category": "nav_bomber_weapon", "xp_cost": 2.0, "allow_mission_types": 33040, "add_stats": {"build_cost_ic": 4.0}, "mission_stats": [{"missions": 272, "add_stats": {"weight": 5.0, "naval_strike_attack": 12.0}}]},
                {"key": "engine_2_1x", "category": "plane_engine_type", "xp_cost": 5.0, "add_stats": {"thrust": 16.0, "build_cost_ic": 14.0}},
                {"key": "heavy_engine_underpowered", "category": "plane_engine_type", "xp_cost": 5.0, "add_stats": {"thrust": 5.0, "build_cost_ic": 4.0}},
                {"key": "drop_tanks", "category": "plane_special_module_small", "xp_cost": 1.0, "add_stats": {"air_range": 250.0, "build_cost_ic": 1.0, "weight": 1.0}},
                {"key": "ship_light_battery_2", "category": "ship_light_battery", "xp_cost": 2.0, "add_stats": {"lg_attack": 5.0, "build_cost_ic": 120.0}},
                {"key": "cruiser_ship_engine_2", "category": "cruiser_ship_engine", "xp_cost": 2.0, "add_stats": {"build_cost_ic": 200.0}, "multiply_stats": {"naval_speed": 0.1}},
                {"key": "ship_armor_cruiser_2", "category": "ship_cruiser_armor", "xp_cost": 2.0, "add_stats": {"armor_value": 8.0, "build_cost_ic": 150.0}},
                {"key": "ship_fire_control_system_1", "category": "ship_fire_control_system", "xp_cost": 2.0, "add_stats": {"lg_attack": 1.0, "build_cost_ic": 60.0}},
                {"key": "ship_sonar_1", "category": "ship_sonar", "xp_cost": 2.0, "add_stats": {"sub_detection": 8.0, "build_cost_ic": 40.0}},
            ],
            "designable_types": [
                {
                    "type_key": "medium_tank_chassis_1",
                    "domain": "tank",
                    "is_designable": True,
                    "year": 1938,
                    "base_variant_id": "0000000100000046",
                    "base_stats": {"maximum_speed": 5.5, "armor_value": 30.0, "reliability": 0.85, "build_cost_ic": 4.0},
                    "base_resources": {"steel": 2.0},
                    "slots": [
                        {"slot": "main_armament_slot", "required": True, "allowed_unlocked_modules": ["tank_close_support_gun", "tank_flamethrower"]},
                        {"slot": "turret_type_slot", "required": True, "allowed_unlocked_modules": ["tank_medium_three_man_tank_turret"]},
                        {"slot": "suspension_type_slot", "required": True, "allowed_unlocked_modules": ["tank_bogie_suspension"]},
                        {"slot": "armor_type_slot", "required": True, "allowed_unlocked_modules": ["tank_riveted_armor"]},
                        {"slot": "engine_type_slot", "required": True, "allowed_unlocked_modules": ["tank_gasoline_engine"]},
                        {"slot": "special_type_slot_1", "required": False, "allowed_unlocked_modules": ["tank_radio_1"]},
                    ],
                    "upgrades": [
                        {"key": "tank_nsb_engine_upgrade", "max_level": 9, "currency": "army", "add_stats": {"maximum_speed": 0.3, "build_cost_ic": 0.1}, "multiply_stats": {"reliability": -0.015}},
                        {"key": "tank_nsb_armor_upgrade", "max_level": 4, "currency": "army", "add_stats": {"armor_value": 3.0, "breakthrough": 1.25, "build_cost_ic": 0.2}, "multiply_stats": {"reliability": -0.015}},
                    ],
                },
                {
                    "type_key": "small_plane_airframe_1",
                    "domain": "air",
                    "is_designable": True,
                    "year": 1936,
                    "base_variant_id": "0000000200000046",
                    "base_stats": {"air_range": 550.0, "air_defence": 10.0, "air_agility": 45.0, "weight": 5.0, "build_cost_ic": 5.0},
                    "base_resources": {"aluminium": 2.0, "rubber": 1.0},
                    "slots": [
                        {"slot": "fixed_main_weapon_slot", "required": True, "allowed_unlocked_modules": ["light_mg_4x", "bomb_locks", "torpedo_mounting"]},
                        {"slot": "fixed_auxiliary_weapon_slot_1", "required": False, "allowed_unlocked_modules": ["light_mg_4x", "bomb_locks", "torpedo_mounting"]},
                        {"slot": "engine_type_slot", "required": True, "allowed_unlocked_modules": ["heavy_engine_underpowered", "engine_2_1x"]},
                        {"slot": "special_type_slot_1", "required": False, "allowed_unlocked_modules": ["drop_tanks"]},
                    ],
                    "upgrades": [],
                },
                {
                    "type_key": "ship_hull_cruiser_2",
                    "domain": "navy",
                    "is_designable": True,
                    "year": 1936,
                    "base_variant_id": "0000000300000046",
                    "base_stats": {"naval_speed": 30.0, "naval_range": 3000.0, "build_cost_ic": 2000.0},
                    "base_resources": {"steel": 2.0},
                    "slots": [
                        {"slot": "fixed_ship_battery_slot", "required": True, "allowed_unlocked_modules": ["ship_light_battery_2"]},
                        {"slot": "fixed_ship_engine_slot", "required": True, "allowed_unlocked_modules": ["cruiser_ship_engine_2"]},
                        {"slot": "fixed_ship_armor_slot", "required": False, "allowed_unlocked_modules": ["ship_armor_cruiser_2"]},
                        {"slot": "fixed_ship_fire_control_system_slot", "required": False, "allowed_unlocked_modules": ["ship_fire_control_system_1", "ship_sonar_1"]},
                        {"slot": "fixed_ship_radar_slot", "required": False, "allowed_unlocked_modules": ["ship_sonar_1"]},
                    ],
                    "upgrades": [],
                },
            ],
            "existing_variants": [
                {"id": "0000000100000046", "name": "Old Med", "type_key": "medium_tank_chassis_1", "domain": "tank", "is_frame": False, "is_obsolete": False, "build_cost_ic": 8.0, "modules": {}, "upgrades": {}, "stats": {"soft_attack": 10.0, "breakthrough": 8.0}},
                {"id": "0000000200000046", "name": "Base Air", "type_key": "small_plane_airframe_1", "domain": "air", "is_frame": True, "is_obsolete": False, "build_cost_ic": 5.0, "modules": {}, "upgrades": {}, "stats": {}},
                {"id": "0000000300000046", "name": "Old CL", "type_key": "ship_hull_cruiser_2", "domain": "navy", "is_frame": False, "is_obsolete": False, "build_cost_ic": 2600.0, "modules": {"fixed_ship_engine_slot": "cruiser_ship_engine_2", "fixed_ship_armor_slot": "ship_armor_cruiser_2"}, "upgrades": {}, "stats": {"lg_attack": 4.0}},
            ],
        }

        # 1) Full live-RAM solve across all 3 domains
        res = sdc.calculate_equipment_designer_optimizer(
            st,
            params={
                "domain": "all",
                "tank_role": "infantry_support",
                "air_role": "naval_bomber",
                "target_air_range_km": 750,
                "navy_role": "light_cruiser_screen_killer",
                "days_until_war": 150,
            },
        )
        self.assertEqual(res["data_source"], "live_runtime_designer_ram")
        self.assertTrue(res["native_designer_support"]["create_equipment_variant_native"])
        self.assertEqual(len(res["ready_actions"]), 3)

        # Tank: hits close_support_gun + radio + armor clicks
        tb = res["tank_blueprint"]
        self.assertEqual(tb["main_gun"], "tank_close_support_gun")
        self.assertGreaterEqual(tb["stats"]["reliability_pct"], 80.0)
        self.assertEqual(tb["ready_action"]["operation"], "equipment.create_variant")

        # Flame support role selects tank_flamethrower
        fl = sdc.calculate_equipment_designer_optimizer(st, params={"domain": "tank", "tank_role": "flame_support"})["tank_blueprint"]
        self.assertEqual(fl["main_gun"], "tank_flamethrower")

        # Air naval_bomber: rejects underpowered engine, picks drop_tanks for 750km, and does NOT duplicate torpedo_mounting on small_plane!
        ab = res["air_blueprint"]
        self.assertTrue(ab["thrust_weight_valid"])
        self.assertEqual(ab["engine"], "engine_2_1x")
        self.assertTrue(ab["range_target_met"])
        self.assertEqual(list(ab["modules"].values()).count("torpedo_mounting"), 1)
        self.assertGreater(ab["stats"]["naval_attack"], 0.0)

        # Air CAS uses mission_stats air_ground_attack
        cas_bp = sdc.calculate_equipment_designer_optimizer(st, params={"domain": "air", "air_role": "cas", "target_air_range_km": 500})["air_blueprint"]
        self.assertGreater(cas_bp["stats"]["ground_attack"], 0.0)
        self.assertTrue(cas_bp["thrust_weight_valid"])

        # Navy CL: picks fire_control (not duplicate sonar!), flags war deadline (build_days > 150d) and cheap refit (same engine+armor)
        nb = res["navy_blueprint"]
        self.assertEqual(nb["modules"].get("fixed_ship_fire_control_system_slot"), "ship_fire_control_system_1")
        self.assertFalse(nb["stats"]["finishes_before_target_war"])
        self.assertIn("war_deadline_warning", nb)
        self.assertEqual(nb["refit_vs_new_build"]["verdict"], "cheap_refit_viable_radar_fc_aa_only")

        # 2) No-DLC fallback automatically uses legacy upgrade solver
        import copy as _copy
        st_nodlc = _copy.deepcopy(st)
        st_nodlc["designer"]["dlc"].update({"nsb_tank_designer": False, "bba_air_designer": False, "mtg_ship_designer": False})
        res_leg = sdc.calculate_equipment_designer_optimizer(st_nodlc, params={"domain": "tank", "tank_role": "infantry_support"})
        self.assertFalse(res_leg["tank_blueprint"]["dlc_designer_active"])
        self.assertEqual(res_leg["tank_blueprint"]["source"], "live_runtime_designer_ram_legacy_upgrades")
        self.assertTrue(res_leg["tank_blueprint"]["upgrades"])


if __name__ == "__main__":
    unittest.main()

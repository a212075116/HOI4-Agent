import argparse
import json
from pathlib import Path


def check(root):
    path = root / "bridge_project.json"
    if not path.is_file():
        return {"ok": False, "error": "PROJECT_CONFIG_MISSING"}
    data = json.loads(path.read_text(encoding="utf-8"))
    query_scope=[q for q in data.get("native_backend",{}).get("query_scope",[]) if q not in ("localization.resolve","focus.describe","world.observe","map.observe","military.order_options","diplomacy.declaration_options","military.offensive_options","military.frontline_options","military.army_leader_options","air.region_options","navy.fleet_region_options","decisions.describe","diplomacy.justification_options")]
    declared_actions=data.get("native_backend", {}).get("action_scope", [])
    action_scope=[action for action in declared_actions if action not in ("diplomacy.call_ally","military.leader_recruit","research.assign_scientist","research.replace","supply.set_motorization","research.close_screen","events.dismiss_popup","military.army_create_all","military.army_split_half","military.leader_promote","military.army_group_create","military.army_group_assign","military.army_group_leader_assign","military.offensive_create_selected","diplomacy.declare_war","military.plan_assign","diplomacy.cancel_justification","military.offensive_delete","military.plan_enable","military.plan_disable","military.offensive_create","military.frontline_create","military.frontline_delete","military.army_leader_assign","military.army_training","military.army_assign","time.wait","campaign.save","campaign.load","military.move","military.attack","military.cancel","politics.select_law","events.choose","politics.appoint_advisor","trade.import","trade.modify","trade.cancel","military.train","military.deploy","military.army_create","military.exercise","diplomacy.improve_relations","diplomacy.stop_improving","diplomacy.request_military_access","air.training","air.assign_region","air.mission_enable","air.mission_disable","navy.add_fleet_region","navy.set_mission","navy.return_home","decisions.select","diplomacy.justify_state")]
    required = [
        data.get("schema") == 1,
        data.get("project") == "HOI4-Agent-Bridge",
        data.get("implementation_status") in ("scaffold_only", "read_only_observation_prototype", "read_only_observation_live_basics_verified", "read_only_observation_native_reload_verified", "typed_time_actions_live_verified", "normal_research_actions_live_verified", "normal_construction_actions_live_verified", "normal_production_actions_live_verified", "focus_and_integrated_player_episode_live_verified", "own_military_observation_live_verified", "normal_military_redeploy_live_pending", "normal_military_redeploy_live_verified", "neighbor_context_live_partial_pending_retest", "normal_unoccupied_neighbor_live_verified", "structured_player_session_live_verified", "inventory_observation_live_verified", "inventory_output_live_verified", "campaign_save_load_live_verified", "military_readiness_live_verified", "ordinary_military_orders_live_verified", "military_cancel_live_verified", "manual_movement_profile_live_verified", "tactical_and_speed5_live_verified", "normal_politics_law_live_verified", "durable_campaign_storage_live_verified", "normal_event_choices_live_verified", "normal_advisor_appointment_live_verified", "research_decision_information_live_verified", "construction_levels_parent_choice_and_natural_work_live_verified", "construction_state_metadata_and_parent_economy_live_verified", "production_active_efficiency_live_verified", "own_resource_allocation_context_live_verified", "normal_trade_import_live_verified", "normal_trade_contract_management_live_verified", "normal_division_training_live_verified", "normal_division_deployment_live_verified", "full_unit_identity_live_verified", "single_unit_army_exercise_live_verified", "own_unit_logistics_live_verified", "normal_diplomacy_start_live_verified_reload_pending", "normal_diplomacy_start_live_verified", "normal_diplomacy_start_stop_live_verified", "normal_air_training_live_verified", "normal_air_region_missions_live_verified", "normal_navy_patrol_live_verified", "normal_country_fuel_live_verified", "normal_ordinary_decision_live_verified", "normal_justification_options_refusal_live_start_pending", "native_single_province_offensive_plan_live", "native_plan_assignment_live", "normal_war_declaration_live"),
        data.get("observation", {}).get("mode") == "structured_game_state",
        data.get("action", {}).get("mode") == "validated_semantic_game_actions",
    ]
    required.extend([data.get('native_backend',{}).get('ordinary_unit_order_options_implemented') is True, 'military.order_options' in data.get('native_backend',{}).get('query_scope',[]), data.get('native_backend',{}).get('ordinary_unit_order_options_scope')=='selected_own_unit_public_adjacent_native_checks'])
    required.extend([data.get('native_backend',{}).get('own_supply_map_nodes_implemented') is True,data.get('native_backend',{}).get('own_supply_map_nodes_scope')=='original_player_supply_map_own_controlled_indexed_nodes',data.get('native_backend',{}).get('full_supply_network_implemented') is False])
    required.extend([('supply.set_motorization' in declared_actions)==(data.get('native_backend',{}).get('own_supply_node_motorization_implemented') is True),data.get('native_backend',{}).get('own_supply_node_motorization_scope')=='own_controlled_indexed_nodes_original_command',data.get('native_backend',{}).get('own_supply_node_motorization_live_verified') is True,data.get('native_backend',{}).get('own_supply_node_motorization_level2_final_build_verified') is True,data.get('native_backend',{}).get('own_supply_node_motorization_player_decision_verified') is True,data.get('native_backend',{}).get('own_supply_node_motorization_effect_or_truck_cost_verified') is False,data.get('native_backend',{}).get('own_supply_node_nonzero_ally_policy_preserved_verified') is False])
    required.extend((root/name).is_file() for name in ('src/plugin/adapter/supply_motorization.inc','test/modules/agent_bridge/test_supply_motor.py','docs/supply-motorization.md'))
    required.extend([data.get('native_backend',{}).get('own_unit_supply_breakdown_implemented') is True,data.get('native_backend',{}).get('own_unit_supply_breakdown_scope')=='original_own_unit_consumer_ui_inputs_own_controlled_sources'])
    for key in ("screenshots", "ocr", "image_recognition"):
        required.append(data.get("observation", {}).get(key) is False)
    for key in ("screen_coordinates", "mouse_or_keyboard_ui_automation", "arbitrary_console_commands", "cheat_commands"):
        required.append(data.get("action", {}).get(key) is False)
    for key in ("multiplayer_actions", "automatic_save_overwrite", "force_kill_game"):
        required.append(data.get("safety", {}).get(key) is False)
    required.append(data.get("safety", {}).get("private_self_test_force_kill") is True)
    required.append(data.get("safety", {}).get("user_test_force_kill") is False)
    for key in ("singleplayer_only", "main_thread_dispatch_required", "unknown_build_fail_closed", "state_revision_required", "step_control_required"):
        required.append(data.get("safety", {}).get(key) is True)
    for key in ("deployment_enabled",):
        required.append(data.get("native_backend", {}).get(key) is False)
    required.extend((root / name).is_file() for name in ("README.md", "PROJECT_PROVENANCE.json", "docs/architecture.md", "docs/roadmap.md"))
    if data.get("native_backend", {}).get("read_only_observation_implemented") is True:
        required.append(data.get("native_backend", {}).get("read_only_observation_implemented") is True)
        required.append(isinstance(data.get("native_backend", {}).get("live_game_verified"), bool))
        required.extend((root / name).is_file() for name in ("tools/observe.py", "src/plugin/agent_bridge/observation.c", "src/plugin/agent_bridge/observation.h"))
    if data.get("native_backend", {}).get("player_country_implemented") is True:
        required.append(isinstance(data["native_backend"].get("player_country_live_verified"), bool))
        required.append(data["native_backend"].get("world_lifecycle_implemented") is False)
        required.append(data["native_backend"].get("observation_protocol") in (2,3))
        required.extend((root / name).is_file() for name in ("src/plugin/adapter/player_country.inc", "src/plugin/agent_bridge/country_binding.h"))
    if data.get("native_backend", {}).get("live_game_verified") is True:
        required.append(data["native_backend"].get("live_verification_scope") in ("isolated_singleplayer_initial_date_and_country_CHI_GER", "isolated_singleplayer_country_date_reload_and_initial_world_typed_time"))
        required.append(data["native_backend"].get("player_country_live_verified") is True)
        required.append(isinstance(data["native_backend"].get("live_time_progression_verified"),bool))
        required.append((root / "test/modules/agent_bridge/run_live_observation.py").is_file())
    if data.get("native_backend", {}).get("same_process_reload_live_verified") is True:
        required.append(data["native_backend"].get("diagnostic_save_load_implemented") is True)
        required.append(data["native_backend"].get("destroy_boundary_live_verified") is False)
        required.append(data["native_backend"].get("world_lifecycle_implemented") is False)
        required.extend((root / name).is_file() for name in ("test/modules/agent_bridge/run_live_lifecycle.py", "src/plugin/agent_bridge/lifecycle_diagnostic.inc", "docs/load-boundary.md"))
    if data.get("native_backend", {}).get("agent_api_implemented") is True:
        required.append(data["native_backend"].get("observation_protocol")==3)
        required.append(data["native_backend"].get("time_control_implemented") is True)
        required.append(action_scope in (["time.pause","time.advance"],["time.pause","time.advance","research.start"],["time.pause","time.advance","research.start","construction.queue"],["time.pause","time.advance","research.start","construction.queue","production.create","production.assign"],["time.pause","time.advance","research.start","construction.queue","production.create","production.assign","focus.select"],["time.pause","time.advance","research.start","construction.queue","production.create","production.assign","focus.select","military.redeploy"]))
        required.append(data["native_backend"].get("autonomous_play_implemented") is False)
        required.extend((root/name).is_file() for name in ("tools/act.py","src/plugin/agent_bridge/actions.inc","src/plugin/adapter/time_binding.inc","docs/time-actions.md"))
    if data.get("native_backend", {}).get("research_start_implemented") is True:
        required.append(data["native_backend"].get("research_observation_implemented") is True)
        required.append(action_scope in (["time.pause","time.advance","research.start"],["time.pause","time.advance","research.start","construction.queue"],["time.pause","time.advance","research.start","construction.queue","production.create","production.assign"],["time.pause","time.advance","research.start","construction.queue","production.create","production.assign","focus.select"],["time.pause","time.advance","research.start","construction.queue","production.create","production.assign","focus.select","military.redeploy"]))
        required.append(query_scope in (["research.observe"],["research.observe","construction.observe"],["research.observe","construction.observe","production.observe"],["research.observe","construction.observe","production.observe","focus.observe"],["research.observe","construction.observe","production.observe","focus.observe","military.observe"],["research.observe","construction.observe","production.observe","focus.observe","military.observe","inventory.observe"],["research.observe","construction.observe","production.observe","focus.observe","military.observe","inventory.observe","politics.observe"],["research.observe","construction.observe","production.observe","focus.observe","military.observe","inventory.observe","politics.observe","campaign.observe"],["research.observe","construction.observe","production.observe","focus.observe","military.observe","inventory.observe","politics.observe","campaign.observe","events.observe"]))
        required.extend((root/name).is_file() for name in ("src/plugin/adapter/research_binding.inc","docs/research-actions.md","test/modules/agent_bridge/verify_research_actions.py"))
    if data.get("native_backend", {}).get("construction_queue_implemented") is True:
        required.append(data["native_backend"].get("construction_observation_implemented") is True)
        required.extend((root/name).is_file() for name in ("src/plugin/adapter/construction_binding.inc","docs/construction-actions.md","test/modules/agent_bridge/verify_construction_actions.py"))
    if data.get("native_backend",{}).get("production_assignment_implemented") is True:
        required.append(data["native_backend"].get("production_create_implemented") is True)
        required.extend((root/name).is_file() for name in ("src/plugin/adapter/production_binding.inc","docs/production-actions.md","test/modules/agent_bridge/verify_production_actions.py"))
    required.append(("campaign.save" in declared_actions)==(data.get("native_backend",{}).get("campaign_save_implemented") is True))
    if data.get("native_backend",{}).get("campaign_save_implemented") is True:
        required.append("campaign.save" in declared_actions)
        required.append(isinstance(data["native_backend"].get("campaign_load_implemented"),bool))
        required.extend((root/name).is_file() for name in ("src/plugin/adapter/campaign_binding.inc","docs/campaign-save.md"))
    required.append(("campaign.load" in declared_actions)==(data.get("native_backend",{}).get("campaign_load_implemented") is True))
    if data.get("native_backend",{}).get("campaign_load_implemented") is True:
        required.append(data["native_backend"].get("player_session_load_rebinding_implemented") is True)
        required.append((root/"docs/campaign-load.md").is_file())
    if data.get("native_backend",{}).get("own_military_readiness_implemented") is True:
        required.extend((root/name).is_file() for name in ("src/plugin/adapter/readiness_binding.inc","docs/military-readiness.md","test/modules/agent_bridge/read_military_readiness_reference.py"))
        required.append(isinstance(data["native_backend"].get("military_attack_implemented"),bool))
        required.append(data["native_backend"].get("military_supply_observation_implemented") is False)
    if data.get("native_backend",{}).get("ordinary_military_move_implemented") is True:
        required.extend(action in declared_actions for action in ("military.move","military.attack"))
        required.extend((root/name).is_file() for name in ("src/plugin/adapter/ordinary_move_binding.inc","docs/ordinary-military-orders.md","test/modules/agent_bridge/read_ordinary_reference.py"))
        required.append(data["native_backend"].get("military_attack_implemented") is True)
        required.append(data["native_backend"].get("military_attack_victory_verified") is False)
    if data.get("native_backend",{}).get("military_cancel_implemented") is True:
        required.append("military.cancel" in declared_actions)
        required.extend((root/name).is_file() for name in ("src/plugin/adapter/cancel_binding.inc","docs/military-cancel.md","test/modules/agent_bridge/read_cancel_reference.py"))
        required.append(isinstance(data["native_backend"].get("military_retreat_live_verified"),bool))
    if data.get("native_backend",{}).get("manual_movement_profile_implemented") is True:
        required.append(data["native_backend"].get("manual_path_feasibility_check_implemented") is True)
        required.extend((root/name).is_file() for name in ("docs/manual-movement.md","test/modules/agent_bridge/run_manual_move_replay.py","test/modules/agent_bridge/verify_manual_retreat.py"))
    if data.get("native_backend",{}).get("time_advance_speed5_live_verified") is True:
        required.append(data["native_backend"].get("time_advance_default_speed")==5)
        required.append(data["native_backend"].get("time_advance_native_hour_alarm") is True)
        required.extend((root/name).is_file() for name in ("docs/tactical-observation.md","src/plugin/adapter/tactical_binding.inc","test/modules/agent_bridge/verify_speed5_actions.py"))
        required.append(data["native_backend"].get("whole_route_eta_implemented") is False)
        required.append(data["agent_runtime"].get("player_decisions_from_parent_model") is True)
    if data.get("native_backend",{}).get("politics_law_replace_implemented") is True:
        required.append("politics.select_law" in declared_actions)
        required.append("politics.observe" in data["native_backend"].get("query_scope",[]))
        required.append(data["native_backend"].get("politics_country_catalog_enforced") is True)
        required.append(isinstance(data["native_backend"].get("politics_advisors_implemented"),bool))
        required.extend((root/name).is_file() for name in ("docs/politics-actions.md","src/plugin/adapter/politics_binding.inc","test/modules/agent_bridge/read_politics_reference.py"))
    if data.get("native_backend",{}).get("politics_law_static_effects_implemented") is True:
        required.append(data["native_backend"].get("politics_law_effect_keys_complete") is False)
        required.append(data["native_backend"].get("politics_law_complete_gameplay_effects") is False)
        required.extend((root/name).is_file() for name in ("docs/law-effects.md","src/plugin/adapter/law_effects_binding.inc","test/modules/agent_bridge/read_law_effects_reference.py"))
    if data.get("native_backend",{}).get("campaign_catalog_implemented") is True:
        required.append("campaign.observe" in data["native_backend"].get("query_scope",[]))
        required.append(data["native_backend"].get("campaign_max_slot")==99999999)
        required.append(data["native_backend"].get("campaign_atomic_publish_implemented") is True)
        required.extend((root/name).is_file() for name in ("docs/campaign-storage.md","src/plugin/agent_bridge/campaign_slots.h","src/plugin/agent_bridge/campaign_storage.inc","tools/campaign_slots.py"))
    if data.get("native_backend",{}).get("events_observation_implemented") is True:
        required.append("events.observe" in data["native_backend"].get("query_scope",[]))
        required.append("events.choose" in declared_actions)
        required.append(data["native_backend"].get("events_ui_visible_only") is True)
        required.append(data["native_backend"].get("events_complete_scope_coverage") is False)
        required.append(data["native_backend"].get("events_complete_effects") is False)
        required.extend((root/name).is_file() for name in ("docs/event-choices.md","src/plugin/adapter/event_binding.inc","test/modules/agent_bridge/read_events_reference.py","test/modules/agent_bridge/test_events.py"))
    required.append(("politics.appoint_advisor" in declared_actions)==(data.get("native_backend",{}).get("politics_advisors_implemented") is True))
    if data.get("native_backend",{}).get("politics_advisors_implemented") is True:
        required.append(data["native_backend"].get("advisor_new_appointments_only") is True)
        required.append(data["native_backend"].get("advisor_replace_or_fire_implemented") is False)
        required.append(data["native_backend"].get("advisor_complete_effects") is False)
        required.append(data["native_backend"].get("advisor_foreign_characters") is False)
        required.extend((root/name).is_file() for name in ("docs/advisor-appointments.md","src/plugin/adapter/advisor_binding.inc","src/plugin/adapter/owned_text.inc","test/modules/agent_bridge/test_advisors.py","test/modules/agent_bridge/read_advisors_reference.py"))
    if data.get("native_backend",{}).get("research_decision_info_implemented") is True:
        required.append(data["native_backend"].get("research_candidate_limit")==256)
        required.append(data["native_backend"].get("research_complete_calendar_eta") is False)
        required.append(data["native_backend"].get("research_complete_start_rules") is False)
        required.extend((root/name).is_file() for name in ("docs/research-decision-info.md","src/plugin/adapter/research_cost_binding.inc","src/plugin/adapter/research_cost_math.h","test/modules/agent_bridge/read_research_cost_reference.py"))
    if data.get("native_backend",{}).get("construction_level_context_implemented") is True:
        required.extend(type(data["native_backend"].get(field)) is bool for field in ("construction_localized_names", "construction_free_slot_count"))
        required.append(data["native_backend"].get("construction_projected_cost") is False)
        required.append(data["native_backend"].get("construction_queue_placement")=="append_preserve_existing_order")
        if data["native_backend"].get("construction_localized_names") or data["native_backend"].get("construction_free_slot_count"):
            required.extend((root/name).is_file() for name in ("src/plugin/adapter/construction_state_context.inc", "src/plugin/adapter/construction_state_math.h", "test/modules/agent_bridge/construction_state_fixture.cpp"))
        required.extend((root/name).is_file() for name in ("docs/construction-decision-info.md", "src/plugin/adapter/construction_context.inc", "test/modules/agent_bridge/read_construction_context_reference.py", "test/modules/agent_bridge/construction_context_fixture.cpp"))
    if data.get("native_backend",{}).get("production_active_efficiency_implemented") is True:
        required.append(data["native_backend"].get("production_efficiency_ratio_scale")==100000)
        required.extend(data["native_backend"].get(field) is False for field in ("production_efficiency_inactive_history", "production_speed_reload_equality_guaranteed"))
        required.extend((root/name).is_file() for name in ("docs/production-efficiency.md", "src/plugin/adapter/production_efficiency.inc", "src/plugin/adapter/production_efficiency_math.h", "test/modules/agent_bridge/production_efficiency_fixture.cpp"))
    if data.get("native_backend",{}).get("production_resource_context_implemented") is True:
        required.append(data["native_backend"].get("resource_scale")==100000)
        required.append(data["native_backend"].get("resource_balance_complete") is False)
        required.append(type(data["native_backend"].get("trade_actions_implemented"))is bool)
        required.extend((root/name).is_file() for name in ("docs/resources-and-factories.md", "src/plugin/adapter/resource_context.inc", "src/plugin/adapter/resource_math.h", "test/modules/agent_bridge/read_resource_reference.py"))
    required.append(("trade.import" in declared_actions)==(data.get("native_backend",{}).get("trade_create_implemented") is True))
    if data.get("native_backend",{}).get("trade_create_implemented") is True:
        required.append("trade.import" in declared_actions)
        required.append(data["native_backend"].get("trade_actions_implemented") is True)
        required.append(type(data["native_backend"].get("trade_modify_cancel_implemented")) is bool)
        required.append(data["native_backend"].get("trade_quote_catalog_limit")==512)
        required.extend((root/name).is_file() for name in ("docs/trade-imports.md", "src/plugin/adapter/trade_binding.inc", "src/plugin/adapter/trade_math.h", "test/modules/agent_bridge/read_trade_reference.py", "test/modules/agent_bridge/test_trade.py"))
    required.append(("trade.modify"in declared_actions and "trade.cancel"in declared_actions)==(data.get("native_backend",{}).get("trade_modify_cancel_implemented")is True))
    if data.get("native_backend",{}).get("trade_modify_cancel_implemented") is True:
        required.append(data["native_backend"].get("trade_management_capability_bit")==16777216)
        required.extend((root/name).is_file() for name in ("docs/trade-contracts.md", "src/plugin/adapter/trade_contract_math.h", "test/modules/agent_bridge/test_trade_manage.py"))
    required.append(("military.train" in declared_actions)==(data.get("native_backend",{}).get("division_training_implemented") is True))
    if data.get("native_backend",{}).get("division_training_implemented") is True:
        required.append(data["native_backend"].get("division_training_capability_bit")==33554432)
        required.append(data["native_backend"].get("division_training_single_line_only") is True)
        required.extend(data["native_backend"].get(field) is False for field in ("division_training_cancel_implemented", "division_training_full_deployment_verified"))
        required.append(data["native_backend"].get("division_training_equipment_requirements") is True)
        required.extend((root/name).is_file() for name in ("docs/division-training.md", "src/plugin/adapter/training_binding.inc", "src/plugin/adapter/training_math.h", "test/modules/agent_bridge/read_training_reference.py", "test/modules/agent_bridge/test_training.py"))
    required.append(("military.deploy" in declared_actions)==(data.get("native_backend",{}).get("division_deployment_implemented") is True))
    if data.get("native_backend",{}).get("division_deployment_implemented") is True:
        required.append(data["native_backend"].get("division_deployment_capability_bit")==67108864)
        required.extend(data["native_backend"].get(field) is True for field in ("division_deployment_native_gate", "division_deployment_single_line_only"))
        required.extend(data["native_backend"].get(field) is False for field in ("division_deployment_full_training_required", "division_deployment_complete_rules_explained"))
        required.extend((root/name).is_file() for name in ("docs/division-deployment.md", "src/plugin/adapter/deployment_binding.inc", "src/plugin/adapter/deployment_math.h", "test/modules/agent_bridge/test_deployment.py"))
    if data.get("native_backend",{}).get("military_full_unit_identity_implemented") is True:
        required.append(data["native_backend"].get("military_full_unit_identity_capability_bit")==134217728)
        required.extend(data["native_backend"].get(field)==value for field,value in (("military_unit_request_version",2),("military_unit_request_bytes",72),("legacy_request_bytes",64),("action_response_version",1),("action_response_bytes",64),("readonly_query_revision_retry_bound",5)))
        required.extend((root/name).is_file() for name in ("docs/full-unit-identity.md", "test/modules/agent_bridge/test_full_unit_id.py", "test/modules/agent_bridge/full_unit_fixture.cpp", "test/modules/agent_bridge/test_capture_revision.py"))
    required.append(("military.army_create" in declared_actions)==(data.get("native_backend",{}).get("single_unit_army_create_implemented") is True))
    required.append(("military.exercise" in declared_actions)==(data.get("native_backend",{}).get("unit_exercise_implemented") is True))
    if data.get("native_backend",{}).get("unit_exercise_implemented") is True:
        required.append(data["native_backend"].get("unit_exercise_capability_bit")==268435456)
        required.append(data["native_backend"].get("unit_experience_observation_implemented") is True)
        required.extend(data["native_backend"].get(field) is False for field in ("unit_exercise_multi_unit_implemented", "unit_exercise_auto_until_trained_implemented"))
        required.extend((root/name).is_file() for name in ("docs/unit-exercise.md", "src/plugin/adapter/exercise_binding.inc", "src/plugin/adapter/exercise_math.h", "test/modules/agent_bridge/read_exercise_reference.py", "test/modules/agent_bridge/test_exercise.py"))
    if data.get("native_backend",{}).get("unit_logistics_implemented") is True:
        required.append(data["native_backend"].get("unit_logistics_capability_bit")==536870912)
        required.append(data["native_backend"].get("unit_logistics_raw_scale")==100000)
        required.extend(data["native_backend"].get(field) is True for field in ("unit_equipment_full_template_requirements", "unit_supply_native_ui_status"))
        required.extend(data["native_backend"].get(field) is False for field in ("unit_supply_network_complete", "unit_cumulative_losses_implemented", "unit_low_supply_live_verified"))
        required.extend((root/name).is_file() for name in ("docs/unit-logistics.md", "src/plugin/adapter/unit_logistics_binding.inc", "src/plugin/adapter/unit_logistics_math.h", "test/modules/agent_bridge/read_unit_logistics_reference.py", "test/modules/agent_bridge/test_unit_logistics.py"))
    required.append(("diplomacy.improve_relations" in declared_actions)==(data.get("native_backend",{}).get("diplomacy_improve_relations_implemented") is True))
    if data.get("native_backend",{}).get("diplomacy_improve_relations_implemented") is True:
        required.append(data["native_backend"].get("diplomacy_capability_bit")==1073741824)
        required.append(data["native_backend"].get("diplomacy_observation_implemented") is True)
        if data.get("implementation_status") in ("normal_diplomacy_start_live_verified","normal_diplomacy_start_stop_live_verified"):
            required.append(data["native_backend"].get("diplomacy_final_build_reload_verified") is True)
        required.extend((root/name).is_file() for name in ("docs/diplomacy-actions.md","src/plugin/adapter/diplomacy_binding.inc","test/modules/agent_bridge/read_diplomacy_reference.py","test/modules/agent_bridge/test_diplomacy.py","test/modules/agent_bridge/run_diplomacy_replay.py"))
    required.append(("diplomacy.stop_improving" in declared_actions)==(data.get("native_backend",{}).get("diplomacy_cancel_implemented") is True))
    if data.get("native_backend",{}).get("diplomacy_cancel_implemented") is True:
        required.append(data["native_backend"].get("diplomacy_stop_capability_bit")==2147483648)
        required.append(data["native_backend"].get("diplomacy_active_state_observation_implemented") is True)
    required.append(("diplomacy.request_military_access" in declared_actions)==(data.get("native_backend",{}).get("military_access_request_implemented") is True))
    if data.get("native_backend",{}).get("military_access_request_implemented") is True:
        required.append(data["native_backend"].get("diplomacy_method_catalog_version")==1)
        required.extend((root/name).is_file() for name in ("docs/military-access.md","src/plugin/adapter/military_access_binding.inc","test/modules/agent_bridge/test_military_access.py"))
    required.append(("air.training" in declared_actions)==(data.get("native_backend",{}).get("air_training_implemented") is True))
    if data.get("native_backend",{}).get("air_training_implemented") is True:
        required.append(data["native_backend"].get("air_method_catalog_version")==1)
        required.extend((root/name).is_file() for name in ("docs/air-training.md","src/plugin/adapter/air_binding.inc","test/modules/agent_bridge/test_air_training.py","test/modules/agent_bridge/read_air_reference.py"))
    for method in ("air.assign_region","air.mission_enable","air.mission_disable"):
        required.append((method in declared_actions)==(data.get("native_backend",{}).get("air_superiority_interception_implemented") is True))
    required.append(("air.region_options" in data.get("native_backend",{}).get("query_scope",[]))==(data.get("native_backend",{}).get("air_region_options_implemented") is True))
    if data.get("native_backend",{}).get("air_region_assignment_implemented") is True:
        required.extend((root/name).is_file() for name in ("docs/air-missions.md","src/plugin/adapter/air_mission_binding.inc","test/modules/agent_bridge/test_air_missions.py","test/modules/agent_bridge/run_air_mission_replay.py"))
    for method in ("navy.add_fleet_region","navy.set_mission"):
        required.append((method in declared_actions)==(data.get("native_backend",{}).get("navy_patrol_implemented") is True))
    required.append(("navy.fleet_region_options" in data.get("native_backend",{}).get("query_scope",[]))==(data.get("native_backend",{}).get("navy_region_options_implemented") is True))
    if data.get("native_backend",{}).get("navy_patrol_implemented") is True:
        required.append(data["native_backend"].get("navy_mission_catalog_version")==1)
        required.extend((root/name).is_file() for name in ("docs/navy-patrol.md","src/plugin/adapter/navy_binding.inc","test/modules/agent_bridge/test_navy.py","test/modules/agent_bridge/read_navy_reference.py","test/modules/agent_bridge/run_navy_replay.py"))
    if data.get("native_backend",{}).get("navy_ship_condition_implemented") is True:
        required.append(data["native_backend"].get("navy_ship_max_organization_independent") is False)
        required.extend((root/name).is_file() for name in ("docs/navy-condition.md","test/modules/agent_bridge/run_navy_condition_replay.py","test/modules/agent_bridge/navy_condition_fixture.cpp"))
    required.append(("navy.return_home" in declared_actions)==(data.get("native_backend",{}).get("navy_return_home_implemented") is True))
    if data.get("native_backend",{}).get("navy_return_home_implemented") is True:
        required.extend((root/name).is_file() for name in ("docs/navy-home-return.md","src/plugin/adapter/navy_port_binding.inc","test/modules/agent_bridge/test_navy_return.py","test/modules/agent_bridge/run_navy_return_replay.py"))
    if data.get("native_backend",{}).get("country_fuel_observation_implemented") is True:
        required.append(data["native_backend"].get("country_fuel_stock_scale")==32768)
        required.append(data["native_backend"].get("country_fuel_rate_scale")==100000)
        required.extend((root/name).is_file() for name in ("docs/country-fuel.md","src/plugin/adapter/fuel_binding.inc","test/modules/agent_bridge/read_fuel_reference.py","test/modules/agent_bridge/run_fuel_replay.py"))
    required.append(("decisions.select" in declared_actions)==(data.get("native_backend",{}).get("ordinary_decision_selection_implemented") is True))
    if data.get("native_backend",{}).get("ordinary_decision_selection_implemented") is True:
        required.append("decisions.describe" in data["native_backend"].get("query_scope",[]))
        required.append(data["native_backend"].get("decision_catalog_version")==1)
        required.extend((root/name).is_file() for name in ("docs/ordinary-decisions.md","src/plugin/adapter/decision_binding.inc","test/modules/agent_bridge/test_decisions.py","test/modules/agent_bridge/read_decisions_reference.py","test/modules/agent_bridge/run_decision_replay.py"))
    required.append(("diplomacy.justify_state" in declared_actions)==(data.get("native_backend",{}).get("war_justification_start_path_implemented") is True))
    if data.get("native_backend",{}).get("war_justification_options_implemented") is True:
        required.append("diplomacy.justification_options" in data["native_backend"].get("query_scope",[]))
        start_live=data["native_backend"].get("war_justification_start_live_verified")
        required.append(type(start_live)is bool)
        if start_live:
            required.append(data["native_backend"].get("war_justification_start_paid_live_verified") is True)
            required.append(data["native_backend"].get("war_justification_started_flag_live_verified") is True)
            required.append(data["native_backend"].get("war_justification_start_consequence_scope")=="paid_in_progress_only_not_finished_goal_or_declaration")
        required.extend((root/name).is_file() for name in ("docs/war-justification.md","src/plugin/adapter/war_justification_binding.inc","test/modules/agent_bridge/test_war_justification.py","test/modules/agent_bridge/read_war_justification_reference.py","test/modules/agent_bridge/run_war_justification_replay.py"))
    required.append(("time.wait" in declared_actions)==(data.get("native_backend",{}).get("native_guarded_wait_implemented") is True))
    if data.get("native_backend",{}).get("native_guarded_wait_implemented") is True:
        required.extend((root/name).is_file() for name in ("docs/native-time-wait.md","src/plugin/agent_bridge/wait_protocol.h","src/plugin/adapter/wait_binding.inc","test/modules/agent_bridge/test_guarded_wait.py","test/modules/agent_bridge/run_guarded_wait_replay.py"))
        required.append(data["native_backend"].get("native_wait_config_version")==1)
    required.append(("military.army_assign" in declared_actions)==(data.get("native_backend",{}).get("army_assignment_implemented") is True))
    if data.get("native_backend",{}).get("army_assignment_implemented") is True:
        required.extend((root/name).is_file() for name in ("docs/army-assignment.md","src/plugin/adapter/army_assignment_binding.inc","test/modules/agent_bridge/test_army_assignment.py","test/modules/agent_bridge/run_army_assignment_replay.py"))
    required.append(("military.army_training" in declared_actions)==(data.get("native_backend",{}).get("army_training_implemented") is True))
    if data.get("native_backend",{}).get("army_training_implemented") is True:
        required.extend((root/name).is_file() for name in ("docs/army-training.md","test/modules/agent_bridge/test_army_training.py","test/modules/agent_bridge/run_army_training_replay.py"))
    required.append(("military.army_leader_assign" in declared_actions)==(data.get("native_backend",{}).get("army_leaders_implemented") is True))
    if data.get("native_backend",{}).get("army_leaders_implemented") is True:
        required.append("military.army_leader_options" in data["native_backend"].get("query_scope",[]))
        required.extend((root/name).is_file() for name in ("docs/army-leaders.md","src/plugin/adapter/army_leader_binding.inc","test/modules/agent_bridge/test_army_leaders.py","test/modules/agent_bridge/run_army_leader_replay.py"))
    required.append(("military.frontline_create" in declared_actions)==(data.get("native_backend",{}).get("frontline_roots_implemented") is True))
    if data.get("native_backend",{}).get("frontline_roots_implemented") is True:
        required.extend(x in declared_actions for x in ("military.frontline_create","military.frontline_delete"))
        required.append("military.frontline_options" in data["native_backend"].get("query_scope",[]))
        required.extend((root/name).is_file() for name in ("docs/frontlines.md","src/plugin/adapter/frontline_binding.inc","test/modules/agent_bridge/test_frontlines.py","test/modules/agent_bridge/run_frontline_replay.py"))
    if data.get("implementation_status") in ("native_single_province_offensive_plan_live","native_plan_assignment_live","normal_war_declaration_live"):
        required.append(data.get("native_backend",{}).get("offensive_planning_implemented") is True)
    if data.get("native_backend",{}).get("offensive_planning_implemented") is True:
        required.append(data["native_backend"].get("offensive_planning_scope")=="own_flat_army_public_adjacent_foreign_land_single_province")
        required.append(data["native_backend"].get("plan_execution_implemented") is True)
        required.append(all(x in declared_actions for x in ("military.plan_enable","military.plan_disable","military.offensive_create")))
        required.append("military.offensive_options" in data["native_backend"].get("query_scope",[]))
        required.extend((root/name).is_file() for name in ("src/plugin/adapter/offensive_binding.inc","docs/offensive-planning.md","test/modules/agent_bridge/run_offensive_command_replay.py","test/modules/agent_bridge/test_offensive_orders.py"))
    if data.get("native_backend",{}).get("offensive_management_implemented") is True:
        required.append(data["native_backend"].get("offensive_management_scope")=="stopped_bridge_single_province_group")
        required.append(data["native_backend"].get("plan_execution_scope")=="observed_own_flat_army_roots_and_nonauxiliary_graph_orders")
        required.append("military.offensive_delete" in declared_actions)
        required.extend((root/name).is_file()for name in ("docs/plan-management.md","test/modules/agent_bridge/test_plan_management.py","test/modules/agent_bridge/run_plan_management_replay.py"))
    if data.get("native_backend",{}).get("wargoal_progress_observation_implemented") is True:
        required.append(data["native_backend"].get("wargoal_progress_catalog_version")==1)
        required.append(data["native_backend"].get("wargoal_progress_scope")=="own_timed_activities_native_work_getters")
        required.append(data["native_backend"].get("finished_war_goals_observation_scope")=="raw_own_instances_not_declaration_eligibility")
        required.append(type(data["native_backend"].get("finished_war_goals_positive_live_verified"))is bool)
        required.extend((root/name).is_file()for name in ("src/plugin/adapter/wargoal_observation_binding.inc","docs/wargoal-progress.md","test/modules/agent_bridge/run_wargoal_observation_replay.py","test/modules/agent_bridge/read_wargoal_progress_reference.py"))
    required.append(("diplomacy.cancel_justification" in declared_actions)==(data.get("native_backend",{}).get("war_justification_cancel_implemented") is True))
    if data.get("native_backend",{}).get("war_justification_cancel_implemented") is True:
        required.append(data["native_backend"].get("war_justification_cancel_scope")=="own_normal_take_state_single_state_activity")
        required.append(data["native_backend"].get("war_justification_cancel_completion_scope")=="removed_activity_and_flag_without_finished_goal_change")
        required.append(data["native_backend"].get("wargoal_progress_observation_implemented") is True)
        required.extend((root/name).is_file()for name in ("src/plugin/adapter/wargoal_cancel_binding.inc","docs/wargoal-cancel.md","test/modules/agent_bridge/test_wargoal_cancel.py","test/modules/agent_bridge/run_wargoal_cancel_replay.py"))
    required.append(("military.plan_assign" in declared_actions)==(data.get("native_backend",{}).get("plan_unit_assignment_implemented") is True))
    if data.get("native_backend",{}).get("plan_unit_assignment_implemented") is True:
        required.append(data["native_backend"].get("plan_unit_assignment_scope")=="observed_own_current_army_nonauxiliary_type2_plan")
        required.append(data["native_backend"].get("per_order_unit_observation_implemented") is True)
        required.extend((root/name).is_file() for name in ("docs/plan-assignment.md","test/modules/agent_bridge/test_plan_assignment.py","test/modules/agent_bridge/run_plan_assignment_replay.py"))
    required.append(("diplomacy.declare_war" in declared_actions)==(data.get("native_backend",{}).get("war_declaration_implemented") is True))
    if data.get("native_backend",{}).get("war_declaration_implemented") is True:
        required.append(data["native_backend"].get("war_declaration_scope")=="normal_direct_target_observed_own_finished_goal")
        required.append(data["native_backend"].get("war_declaration_completion_scope")=="bidirectional_has_war_with_and_own_war")
        required.append("diplomacy.declaration_options" in data["native_backend"].get("query_scope",[]))
        required.extend((root/name).is_file() for name in ("docs/war-declaration.md","src/plugin/adapter/declaration_binding.inc","test/modules/agent_bridge/test_declaration.py","test/modules/agent_bridge/run_declaration_replay.py"))
    if data.get("native_backend",{}).get("public_province_context_implemented") is True:
        required.append(data["native_backend"].get("public_province_context_scope")=="public_land_map_name_state_victory_points")
        required.append(data["native_backend"].get("public_province_context_hidden_enemy_units_read") is False)
        required.extend((root/name).is_file() for name in ("docs/public-province-context.md","src/plugin/adapter/public_province.inc","test/modules/agent_bridge/run_public_province_replay.py"))
    required.append(("military.offensive_create_selected" in declared_actions)==(data.get("native_backend",{}).get("selected_offensive_implemented") is True))
    if data.get("native_backend",{}).get("selected_offensive_implemented") is True:
        required.append(data["native_backend"].get("selected_offensive_scope")=="explicit_current_army_unit_list_no_whole_army_fallback")
        required.append(data["native_backend"].get("selected_offensive_unselected_plan_members_protected_at_completion") is True)
        required.extend((root/name).is_file() for name in ("docs/selected-offensive.md","src/plugin/agent_bridge/selection_protocol.h","test/modules/agent_bridge/test_selected_offensive.py","test/modules/agent_bridge/run_selected_offensive_replay.py"))
    if data.get("native_backend",{}).get("combat_context_implemented") is True:
        required.append(data["native_backend"].get("combat_context_scope")=="own_referenced_standard_land_combats_original_ui")
        required.append(data["native_backend"].get("combat_context_enemy_armies_enumerated") is False)
        required.append(data["native_backend"].get("combat_context_forecast_is_guarantee") is False)
        required.extend((root/name).is_file() for name in ("docs/combat-context.md","src/plugin/adapter/combat_context.inc","test/modules/agent_bridge/run_combat_context_replay.py"))
    return {"ok": all(required), "result": "PROJECT_READY_NO_VISION" if all(required) else "PROJECT_CONSTRAINT_FAILED", "autonomous_play_implemented": False, "declared_live_game_verified": bool(data.get("native_backend", {}).get("live_game_verified")), "checks": len(required)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    try:
        result = check(args.root.resolve())
    except (OSError, ValueError, TypeError, AttributeError) as error:
        result = {"ok": False, "error": type(error).__name__}
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    raise SystemExit(0 if result["ok"] else 1)

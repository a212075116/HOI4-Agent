"""Regression tests for live-playtest P0 improvements:
1. Slim digest payload compaction & defense_plan_due / cached_options trimming
2. Auto-resolve zero-effect single-option flavor news (incl. non-zero option index) + info popups + focus_queue auto-advance
3. Wartime front_tactical table, walkin_vp_opportunities radar, and tactical_strike_or_exploit macro
4. XP calculator air/navy/army fuel, production, and deficit gates
5. PP scheduler future-date anchoring & economy-law speed delta, law_tradeoff wartime burn,
   template_optimizer stockpile feasibility, peace_conference_optimizer action alignment,
   and military.activate_ability army:N alias + rejection feedback.
"""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))

import decision_feedback
import encirclement_calculator
import episode
import force_structure_calculator
import hoi4_calculators
import infra_law_calculators
import map_and_tree_intel
import mcp_macros
import mcp_server
import peace_and_puppet_calculators
import semantic_resolver
import state_digest
import strategic_planner
import template_calculator
import time_calculators
import xp_calculator


def _chi_like_state():
    return {
        "snapshot": {
            "session": {"id": "sess-0001"},
            "world": {"incarnation": 1},
            "action_revision": 20,
            "mode": "singleplayer",
            "time": {"paused": True},
            "state": {
                "date": {"raw": 60769000, "year": 1937, "month": 2, "day": 15, "hour": 12, "iso": "1937-02-15"},
                "player_country": {"id": 38, "tag": "CHI"},
            },
            "capabilities": {
                "actions": {
                    "available": True,
                    "allowed": [
                        "time.wait", "events.choose", "events.dismiss_popup", "focus.select",
                        "military.order_options", "military.move", "military.attack", "military.activate_ability",
                        "peace.select_action", "peace.submit", "peace.done",
                    ],
                },
                "politics": {"available": True},
                "military": {"available": True, "full_unit_id_actions": True},
                "production": {"available": True},
                "construction": {"available": True},
                "research": {"available": True},
                "focus": {"available": True, "select_available": True},
                "events": {"available": True, "choose_available": True},
            },
        },
        "strategic_plan": {
            "current_plan": {
                "overall_strategy": "Unify China before Japan strikes.",
                "focus_roadmap": ["CHI_a", "CHI_b"],
                "focus_queue": ["CHI_next_focus", "CHI_second_focus"],
                "war_plan": [
                    {"target_tag": "SND", "not_before": "1936-08-13", "casus_belli": "focus"},
                    {"target_tag": "JAP", "not_before": "1937-07-01", "casus_belli": "defensive"},
                ],
            }
        },
        "research": {
            "available": True,
            "country": {"tag": "CHI"},
            "slots": [{"slot": 0, "technology_id": 10, "technology": "construction2", "progress_raw": 50000}],
            "candidates": [{"id": i, "name": f"tech_{i}", "native_start_check_passed": True} for i in range(1, 20)],
        },
        "focus": {
            "available": True,
            "current": {"focus": 5, "name": "CHI_active_focus"},
            "candidates": [
                {"focus": 11, "name": "CHI_next_focus", "selectable_now": True},
                {"focus": 12, "name": "CHI_second_focus", "selectable_now": False},
            ],
        },
        "construction": {
            "available": True,
            "civilian_factories": 21,
            "military_factories": 15,
            "available_civilian_factories": 0,
            "queue": [],
            "locations": [],
        },
        "production": {
            "available": True,
            "military_factories": 15,
            "available_military_factories": 0,
            "naval_production_supported": True,
            "dockyards_total": 4,
            "dockyards_free": 4,
            "lines": [
                {"line": 0, "equipment": "infantry_equipment_0", "requested_factories": 15, "active_factories": 15},
            ],
            "fuel": {"available": True, "stockpile": 2000.0, "capacity": 5000.0, "ratio": 0.4, "daily_net": 5.0},
        },
        "inventory": {
            "available": True,
            "shortages": {
                "available": True,
                "fixed_scale": 100000,
                "entries": [
                    {"equipment": "infantry_equipment", "balance_raw": -29000 * 100000},
                ],
            },
        },
        "politics": {
            "available": True,
            "fixed_scale": 100000,
            "political_power_raw": 19000000,
            "laws": [
                {
                    "id": 1, "name": "civilian_economy", "group": "economy", "installed": True, "can_select": False,
                    "modifiers": [
                        {"key": "consumer_goods_expected_value", "value": 0.35},
                        {"key": "production_speed_industrial_complex_factor", "value": -0.30},
                        {"key": "production_speed_arms_factory_factor", "value": -0.30},
                    ],
                },
                {
                    "id": 2, "name": "partial_economic_mobilisation", "group": "economy", "installed": False, "can_select": False,
                    "checks": {"native_condition_1": True, "native_condition_2": True, "replacement_same_group": True},
                    "cost_raw": 15000000,
                    "modifiers": [
                        {"key": "consumer_goods_expected_value", "value": 0.25},
                        {"key": "production_speed_arms_factory_factor", "value": 0.10},
                    ],
                },
                {"id": 3, "name": "volunteer_only", "group": "mobilization_laws", "installed": True, "can_select": False},
            ],
            "advisors": {
                "candidates": [
                    {"id": 100 + i, "name": f"Advisor_{i}", "category": "political_advisor", "political_power_cost_raw": 15000000, "installed": False, "can_appoint": True, "traits": ["silent_workhorse"]}
                    for i in range(12)
                ]
            },
            "ideas": [
                {"id": 200 + i, "key": f"idea_{i}", "group": "spirit", "currency": "pp", "cost": 100, "installed": False, "can_select": True}
                for i in range(12)
            ],
            "diplomacy": {
                "available": True,
                "targets": [
                    {"country_id": 352, "tag": "HBC", "at_war": True},
                    *[{"country_id": 400 + i, "tag": f"T{i:02d}", "at_war": False} for i in range(60)],
                ],
            },
            "peace": {
                "available": True,
                "pending": True,
                "complete": True,
                "can_act": True,
                "score_available": 570,
                "round": 0,
                "supported_actions": ["peace.select_take_state", "peace.select_action", "peace.submit", "peace.done", "peace.pass"],
                "options": [
                    {"option_index": 1, "type": "take_state", "target_country": 352, "target_tag": "HBC", "state_id": 608, "state_name": "Beiping", "price": 40, "selectable": True, "already_selected": False, "can_stackables": False},
                    {"option_index": 2, "type": "take_state", "target_country": 352, "target_tag": "HBC", "state_id": 614, "state_name": "Hebei", "price": 20, "selectable": True, "already_selected": False, "can_stackables": False},
                ],
            },
        },
        "events": {"available": True, "dismiss_popup_available": True, "events": [], "popups": []},
        "map": {
            "available": True,
            "terrains": ["plains", "urban", "hills"],
            "states": [{"id": 608, "name": "Beiping"}, {"id": 614, "name": "Hebei"}],
            "provinces": [
                {"id": 4140, "s": 614, "o": 38, "c": 38, "vp": 0, "t": 0, "e": [[9843, 0]]},
                {"id": 12026, "s": 614, "o": 38, "c": 38, "vp": 3, "t": 0, "e": [[9843, 0]]},
                {"id": 9843, "s": 608, "o": 352, "c": 352, "vp": 20, "t": 1, "e": [[4140, 0], [12026, 0]]},
            ],
        },
        "military": {
            "available": True,
            "command_power": 18.5,
            "war_context": {"at_war": True},
            "battles": [],
            "units": [
                {"id": "0000000100000001", "province": 4140, "destination": 0, "combat": {"memberships": 0}, "readiness": {"available": True, "organization_ratio_raw": 85000}, "exercise": {"army": {"id": "000000aa00000002"}}},
                {"id": "0000000100000002", "province": 12026, "destination": 0, "combat": {"memberships": 0}, "readiness": {"available": True, "organization_ratio_raw": 78000}, "exercise": {"army": {"id": "000000aa00000002"}}},
            ],
            "ordinary_movement_options": [
                {"unit": "0000000100000001", "from": 4140, "target": 9843, "controller": 352, "at_war_with_controller": True, "legal_move": True, "legal_attack": True, "public_context": {"state_name": "Beiping", "victory_points": 20}},
                {"unit": "0000000100000002", "from": 12026, "target": 9843, "controller": 352, "at_war_with_controller": True, "legal_move": True, "legal_attack": True, "public_context": {"state_name": "Beiping", "victory_points": 20}},
            ],
            "armies": {
                "available": True,
                "targets": [
                    {
                        "index": 1, "id": "000000aa00000001", "leader_ref": "0000000000000000", "members": [],
                        "battle_plan_tree": {"orders": [{"id": 1, "native_type": 1, "auxiliary": False, "execution_enabled": False, "provinces": list(range(1, 60))}]},
                    },
                    {
                        "index": 2, "id": "000000aa00000002", "leader_ref": "000000bb00000004", "members": ["0000000100000001", "0000000100000002"],
                        "battle_plan_tree": {"orders": [{"id": 2, "native_type": 1, "auxiliary": False, "execution_enabled": True, "provinces": list(range(100, 160))}]},
                    },
                ],
            },
            "commanders": {
                "available": True,
                "targets": [
                    {"index": 1, "leader": {"id": "000000bb00000001", "name": "Idle General", "assigned_army_ref": "0000000000000000"}},
                    {
                        "index": 4,
                        "leader": {"id": "000000bb00000004", "name": "Hu Zongnan", "assigned_army_ref": "000000aa00000002"},
                        "abilities": [{"index": 8, "key": "force_attack", "cp_cost": 12.0, "can_activate": True, "active": False, "on_cooldown": False}],
                    },
                ],
            },
            "air": {
                "available": True,
                "supported_actions": ["air.training"],
                "wings": [{"id": "000000cc00000001", "aircraft_count": 70, "training": False, "can_start_training": True}],
            },
            "navy": {
                "available": True,
                "supported_actions": ["navy.set_mission"],
                "fleets": [{
                    "id": "000000dd00000001",
                    "task_forces": [{"id": "000000ee00000001", "mission_type": 0, "all_missions_supported": True, "ships": [{"id": "1"}, {"id": "2"}]}],
                }],
            },
            "training": {"available": True, "free_manpower": 300000, "queued_manpower": 0, "templates": [{"index": 0, "name": "Infantry", "required_manpower": 9000}]},
        },
    }


class TestLivePlaytestP0Improvements(unittest.TestCase):
    def test_slim_digest_compacts_static_tables_and_surfaces_idle_dockyards_and_walkins(self):
        st = _chi_like_state()
        dig = state_digest.build_digest(st, prev_state=copy.deepcopy(st), slim=True)
        raw_len = len(json.dumps(dig, ensure_ascii=False))
        # Slim digest stays super compact (no 44-48 KB bloat!)
        self.assertLess(raw_len, 12000)
        # Diplomacy targets in slim only include active war/justification tags (not 60 neutral tags!)
        dip_tgts = dig["domains"]["politics"]["diplomacy"].get("targets") or {}
        self.assertEqual(list(dip_tgts.keys()), ["HBC"])
        # Idle dockyards alert fires cleanly
        self.assertIn("idle_dockyards", dig["alerts"])
        self.assertEqual(dig["alerts"]["idle_dockyards"]["free_dockyards"], 4)
        # Peace conference guide mentions peace.select_action(option_index, ...)
        self.assertIn("peace.select_action(option_index", dig["alerts"]["peace_conference_guide"]["hint"])
        # Walk-in VP radar surfaces undefended Beiping (9843, 20 VP)!
        walkins = dig["domains"]["military"].get("walkin_vp_opportunities") or []
        self.assertTrue(walkins)
        self.assertEqual(walkins[0]["target"], 9843)
        self.assertEqual(walkins[0]["vp"], 20)

    def test_flavor_event_classifier_and_focus_queue_auto_resume(self):
        # Single selectable option (even non-zero index=2!) with empty effects_text -> pure flavor
        ev_flavor = {
            "id": 1200, "title": "Khotan capitulates", "requires_choice": True,
            "options": [
                {"index": 0, "can_select": False, "effects_text": ""},
                {"index": 2, "can_select": True, "text": "Interesting times", "effects_text": ""},
            ],
        }
        self.assertEqual(mcp_server.Hoi4McpRuntime._is_pure_flavor_event(ev_flavor), (True, 2))

        # Multi-option event MUST NEVER auto-resolve!
        ev_choice = {
            "id": 605, "title": "Liangguang Incident", "requires_choice": True,
            "options": [
                {"index": 0, "can_select": True, "effects_text": ""},
                {"index": 1, "can_select": True, "effects_text": ""},
            ],
        }
        self.assertEqual(mcp_server.Hoi4McpRuntime._is_pure_flavor_event(ev_choice), (False, None))

        # Single-option event WITH mechanical effect MUST NEVER auto-resolve!
        ev_effect = {
            "id": 666, "title": "Gains PP", "requires_choice": True,
            "options": [{"index": 0, "can_select": True, "effects_text": "Political Power: +50"}],
        }
        self.assertEqual(mcp_server.Hoi4McpRuntime._is_pure_flavor_event(ev_effect), (False, None))

        # Info popup vs interactive diplomatic offer popup
        self.assertTrue(mcp_server.Hoi4McpRuntime._is_auto_dismissible_popup({"id": 555, "kind": "CFocusFinishedPopUpWindow", "can_accept": False}))
        self.assertFalse(mcp_server.Hoi4McpRuntime._is_auto_dismissible_popup({"id": 777, "kind": "CLendLeaseOffer", "can_accept": True}))

        # End-to-end auto-resolve + focus_queue auto-select inside _execute_wait_chunks
        rt = mcp_server.Hoi4McpRuntime()
        st = _chi_like_state()
        strategic_planner.update_strategic_plan(st, focus_queue=["CHI_next_focus", "CHI_second_focus"])
        st["focus"]["current"] = None
        st["politics"]["peace"]["pending"] = False
        st["events"]["events"] = [ev_flavor]
        st["events"]["popups"] = [{"id": 555, "kind": "CFocusFinishedPopUpWindow", "title": "Focus Done", "can_accept": False}]

        class _FakeSess:
            def __init__(self, s):
                self.state = s
                self.record = {"actions": 0, "steps": [], "strategic_plan": s["strategic_plan"]}
            def persist(self):
                pass

        sess = _FakeSess(st)
        rt.session = sess
        dispatched_ops = []

        def _fake_step(session, payload):
            dec = payload["decision"]
            op = dec["operation"]
            dispatched_ops.append((op, dec["parameter"], dec["secondary"]))
            session.record["actions"] += 1
            raw_now = session.state["snapshot"]["state"]["date"]["raw"]
            if op == "time.wait":
                if len([x for x in dispatched_ops if x[0] == "time.wait"]) == 1:
                    session.state["snapshot"]["state"]["date"]["raw"] = raw_now + 24
                    session.state["interruption"] = {"code": "EVENT_REQUIRED", "reason_mask": 4}
                    return None, [{"operation": "time.wait", "decision": dec, "before_raw": raw_now, "after_raw": raw_now + 24}], None
                session.state["snapshot"]["state"]["date"]["raw"] = raw_now + dec["parameter"]
                session.state.pop("interruption", None)
                return None, [{"operation": "time.wait", "decision": dec, "before_raw": raw_now, "after_raw": raw_now + dec["parameter"]}], None
            if op == "events.choose":
                session.state["events"]["events"] = []
            elif op == "events.dismiss_popup":
                session.state["events"]["popups"] = []
            elif op == "focus.select":
                session.state["focus"]["current"] = {"focus": dec["parameter"], "name": "CHI_next_focus"}
            return None, [{"operation": op, "decision": dec, "before_raw": raw_now, "after_raw": raw_now}], None

        rt._step_payload_once = _fake_step
        rt._last_wait_meta = {}
        steps, chunks, sc, rej = rt._execute_wait_chunks(sess, {"operation": "time.wait", "parameter": 72}, 72, auto_resolve_flavor=True)
        self.assertIsNone(sc)
        self.assertIsNone(rej)
        self.assertEqual(
            dispatched_ops,
            [
                ("time.wait", 72, 0),
                ("events.choose", 1200, 2),
                ("events.dismiss_popup", 555, 0),
                ("focus.select", 11, 0),
                ("time.wait", 48, 0),
            ],
        )
        self.assertEqual(sess.state["strategic_plan"]["current_plan"]["focus_queue"], ["CHI_second_focus"])
        self.assertEqual(rt._last_wait_meta["auto_resolved_flavor_events"][0]["option"], 2)
        self.assertEqual(rt._last_wait_meta["auto_selected_focuses"][0]["key"], "CHI_next_focus")

    def test_front_tactical_table_and_tactical_strike_or_exploit_macro(self):
        st = _chi_like_state()
        ft = state_digest.extract_domain_detail(st, "military", filter_id="front_tactical")
        self.assertTrue(ft["available"])
        self.assertTrue(ft["at_war"])
        self.assertEqual(len(ft["front_provinces"]), 2)
        self.assertEqual(ft["front_provinces"][0]["adj_enemies"][0]["target"], 9843)
        self.assertEqual(ft["front_provinces"][0]["adj_enemies"][0]["flank_dirs"], 2)
        self.assertTrue(ft["front_provinces"][0]["adj_enemies"][0]["legal_move"])

        class _FakeRuntime:
            def __init__(self, s):
                self.session = type("S", (), {"state": s})()
                self.calls = []
            def execute_action(self, op, parameter=0, secondary=0, **extra):
                self.calls.append((op, parameter, secondary, extra.get("unit")))
                if op == "military.order_options":
                    self.session.state["ordinary_order_options"] = {
                        "options": [{"target": 9843, "legal_move": True, "legal_attack": True}]
                    }
                return {"ok": True, "status": "ok", "code": "OK"}

        rt = _FakeRuntime(copy.deepcopy(st))
        dry = mcp_macros.run_macro(rt, "tactical_strike_or_exploit", params={"target_province": 9843, "mode": "auto"}, dry_run=True)
        self.assertTrue(dry["ok"])
        self.assertEqual(dry["units_ordered"], 2)

        live = mcp_macros.run_macro(rt, "tactical_strike_or_exploit", params={"target_province": 9843, "mode": "auto"}, dry_run=False)
        self.assertTrue(live["ok"])
        self.assertEqual(live["units_ordered"], 2)
        move_ops = [c for c in rt.calls if c[0] == "military.move" and c[2] == 9843]
        self.assertEqual(len(move_ops), 2)

    def test_xp_pp_law_peace_and_ability_fixes(self):
        st = _chi_like_state()
        # 1. XP calculator blocks air.training when 0 aircraft MILs & warns on severe army rifle deficit!
        xp = xp_calculator.calculate_xp_optimizer(st, params={"target_domain": "all"})
        air_d = xp["air"]
        self.assertTrue(air_d["exercise_context"]["exercise_discouraged"])
        self.assertFalse(any(a.get("operation") == "air.training" for a in air_d["ready_actions"]))
        self.assertTrue(any("DO_NOT_TRAIN_AIR" in w for w in air_d["warnings"]))
        army_d = xp["army"]
        self.assertTrue(any("SEVERE_EQUIPMENT_DEFICIT" in w for w in army_d["warnings"]))
        # Navy sees native mission 7 available, but discourages burning fuel on 2 ships / 4 dockyards!
        navy_d = xp["navy"]
        self.assertTrue(navy_d["exercise_context"]["native_exercise_action_available"])
        self.assertTrue(navy_d["exercise_context"]["exercise_discouraged"])

        # 2. PP scheduler skips expired war_plan date (1936-08-13) and anchors to future 1937-07-01!
        pp = time_calculators.calculate_pp_scheduler(st)
        self.assertEqual(pp["target_date"], "1937-07-01")
        self.assertGreater(pp["horizon_days"], 100)
        # Economy law delta captures +30% civ speed & +40% mil speed jump and ranks partial_economic_mobilisation #1!
        self.assertEqual(pp["optimal_order"][0]["name"], "partial_economic_mobilisation")
        self.assertIn("civ_spd +30%", pp["optimal_order"][0]["effects_summary"])
        self.assertIn("mil_spd +40%", pp["optimal_order"][0]["effects_summary"])

        # 3. Law tradeoff detects live war from politics.diplomacy.targets[].at_war & military.units!
        lt = hoi4_calculators.run_calculator(st, "law_tradeoff_calculator")
        self.assertEqual(lt["conscription_analysis"]["burn_source"], "inferred_wartime")
        self.assertGreater(lt["conscription_analysis"]["monthly_manpower_burn"], 0.0)

        # 4. Peace conference optimizer consistently emits peace.select_action(option_index, 0) when supported!
        pc = peace_and_puppet_calculators.calculate_peace_conference_optimizer(st)
        self.assertTrue(pc["available"])
        self.assertEqual(pc["ready_actions"][0]["operation"], "peace.select_action")
        self.assertEqual({a["parameter"] for a in pc["ready_actions"] if a["operation"] == "peace.select_action"}, {1, 2})

        # 5. military.activate_ability maps army:2 and bare integer 2 -> commander 4 (Hu Zongnan) & returns rich feedback!
        r_str, _ = semantic_resolver.resolve_decision_aliases(st, {"operation": "military.activate_ability", "parameter": "army:2", "secondary": "force_attack"})
        self.assertEqual((r_str["parameter"], r_str["secondary"]), (4, 8))
        r_int, _ = semantic_resolver.resolve_decision_aliases(st, {"operation": "military.activate_ability", "parameter": 2, "secondary": "force_attack"})
        self.assertEqual((r_int["parameter"], r_int["secondary"]), (4, 8))
        fb = decision_feedback.build_rejection_feedback(st, {"operation": "military.activate_ability", "parameter": 1}, "MILITARY_ABILITY_NOT_ELIGIBLE")
        self.assertEqual(fb["available_commanders"][0]["commander_index"], 4)
        self.assertEqual(fb["available_commanders"][0]["army_index"], 2)

    def test_force_structure_optimizer_industrial_tiers_and_downsizing(self):
        # 1. Low-MIL overextended CHI-like army: 60 divs @ 55% str, 18,000 rifle deficit, 8 MIL -> DOWNSIZE + tier_0
        low_units = []
        for i in range(60):
            low_units.append({
                "id": f"00000001{i+1:08x}",
                "province": 4140,
                "destination": 0,
                "combat": {"memberships": 0},
                "template_name": "Juntuán",
                "readiness": {"available": True, "strength_ratio_raw": 55000, "organization_ratio_raw": 80000},
                "experience": {"ratio_raw": 5000 if i < 10 else 45000},
            })
        st_low = {
            "military": {
                "units": low_units,
                "training": {
                    "templates": [{
                        "index": 0, "name": "Juntuán", "can_train": True, "required_manpower": 6000,
                        "combat_stats": {"build_cost_ic": 300.0, "combat_width": 12, "sub_unit_count": 6},
                        "equipment_requirements": [{"equipment": "infantry_equipment", "amount": 600}],
                    }],
                },
            },
            "inventory": {"shortages": {"fixed_scale": 100000, "entries": [{"equipment": "infantry_equipment", "balance_raw": -1620000000}]}},
            "production": {"military_factories": 8, "lines": [{"equipment": "infantry_equipment_0", "active_factories": 8, "efficiency": {"ratio_raw": 50000}}]},
        }
        r_low = hoi4_calculators.run_calculator(st_low, "force_structure_optimizer", params={"front_tiles": 22, "port_garrison_divs": 4})
        self.assertTrue(r_low["available"])
        self.assertEqual(r_low["verdict"], "DOWNSIZE_AND_CONSOLIDATE")
        self.assertEqual(r_low["line_holder_plan"]["tier"], "tier_0_bare_infantry")
        self.assertTrue(r_low["consolidation_plan"]["should_downsize"])
        self.assertGreater(r_low["consolidation_plan"]["recommended_disband_count"], 15)
        self.assertGreaterEqual(r_low["consolidation_plan"]["projected_strength_pct_after_cut"], 80.0)
        # Disband picks prioritize lowest-XP idle divisions (ids 1..10 have xp_raw=5000)
        self.assertEqual(r_low["consolidation_plan"]["candidate_unit_ids"][0], "0000000100000001")
        self.assertTrue(any(a["operation"] == "military.unit_disband" for a in r_low["ready_actions"]))
        recs = hoi4_calculators.recommend_calculators_for_state(st_low, max_items=5)
        self.assertTrue(any(r["calculator"] == "force_structure_optimizer" for r in recs))

        # 2. High-MIL industrial major (45 MIL w/ art/sup/AA/armor, 0 deficit, 100% str) -> tier_2_fortified_industrial
        hi_units = [{
            "id": f"00000002{i+1:08x}", "province": 10, "destination": 0, "combat": {"memberships": 0},
            "template_name": "Infanterie", "readiness": {"available": True, "strength_ratio_raw": 100000, "organization_ratio_raw": 100000},
        } for i in range(32)]
        st_hi = {
            "military": {
                "units": hi_units,
                "training": {
                    "templates": [{
                        "index": 0, "name": "Infanterie", "can_train": True, "required_manpower": 9600,
                        "combat_stats": {"build_cost_ic": 680.0, "combat_width": 18, "sub_unit_count": 9},
                        "equipment_requirements": [{"equipment": "infantry_equipment", "amount": 900}, {"equipment": "support_equipment", "amount": 30}],
                    }],
                },
            },
            "inventory": {"entries": [{"equipment": "infantry_equipment", "quantity": 12000}], "shortages": {"entries": []}},
            "production": {
                "military_factories": 45,
                "lines": [
                    {"equipment": "infantry_equipment_1", "active_factories": 15, "efficiency": {"ratio_raw": 80000}},
                    {"equipment": "artillery_equipment_1", "active_factories": 10, "efficiency": {"ratio_raw": 80000}},
                    {"equipment": "support_equipment_1", "active_factories": 6, "efficiency": {"ratio_raw": 80000}},
                    {"equipment": "anti_air_equipment_1", "active_factories": 4, "efficiency": {"ratio_raw": 80000}},
                    {"equipment": "medium_tank_chassis_1", "active_factories": 10, "efficiency": {"ratio_raw": 80000}},
                ],
            },
        }
        r_hi = hoi4_calculators.run_calculator(st_hi, "force_structure_optimizer", params={"front_tiles": 24, "port_garrison_divs": 4})
        self.assertEqual(r_hi["line_holder_plan"]["tier"], "tier_2_fortified_industrial")
        self.assertFalse(r_hi["consolidation_plan"]["should_downsize"])
        self.assertGreaterEqual(r_hi["main_force_plan"]["recommended_divisions"], 8)

        # 3. Router all_summary & Markdown overview cover all 25 calculators
        all_sum = hoi4_calculators.run_calculator(st_low, "all_summary")
        self.assertIn("force_structure_optimizer", all_sum)
        md = hoi4_calculators.render_calculators_overview_markdown(st_low)
        self.assertIn("## 25. Force Structure & Dual-Tier Optimizer", md)

    def test_commander_trait_alert_and_legal_attack_walkin_radar(self):
        st = _chi_like_state()
        # Real HOI4 semantics: empty enemy tile has legal_attack=True, legal_move=False, visible_enemy_divisions=0;
        # defended tile has visible_enemy_divisions=3.
        st["military"]["ordinary_movement_options"] = [
            {
                "unit": "0000000100000001", "from": 4140, "target": 9843, "controller": 352,
                "at_war_with_controller": True, "legal_move": False, "legal_attack": True,
                "visible_enemy_divisions": 0,
                "public_context": {"state_name": "Beiping", "victory_points": 20},
            },
            {
                "unit": "0000000100000002", "from": 12026, "target": 9844, "controller": 352,
                "at_war_with_controller": True, "legal_move": False, "legal_attack": True,
                "visible_enemy_divisions": 3,
                "public_context": {"state_name": "Tianjin", "victory_points": 15},
            },
        ]
        # Hu Zongnan has 1 glowing '+' trait slot and affordable infantry_expert trait!
        st["military"]["commanders"]["targets"][1]["available_trait_slots"] = 1
        st["military"]["commanders"]["targets"][1]["trait_cp_cost"] = 15.0
        st["military"]["commanders"]["targets"][1]["learnable_traits"] = [
            {"index": 12, "key": "infantry_expert", "affordable": True},
            {"index": 18, "key": "organizer", "affordable": True},
        ]
        dig = state_digest.build_digest(st, prev_state=copy.deepcopy(st), slim=True)
        delta = state_digest.build_delta_digest(st, prev_state=copy.deepcopy(st))

        # Commander trait alert fires in BOTH slim and delta digests with army_index=2!
        for d in (dig, delta):
            self.assertIn("commander_trait_available", d["alerts"])
            c0 = d["alerts"]["commander_trait_available"]["commanders"][0]
            self.assertEqual(c0["commander_index"], 4)
            self.assertEqual(c0["army_index"], 2)
            self.assertEqual(c0["traits"][0]["key"], "infantry_expert")
            self.assertIn("empty_enemy_walkins", d["alerts"])
            self.assertEqual(d["alerts"]["empty_enemy_walkins"]["targets"][0]["target"], 9843)

        # walkin_vp_opportunities picks empty 9843 (legal_attack=True, visible_enemy_divisions=0) and skips defended 9844 (3 divs)!
        walkins = dig["domains"]["military"]["walkin_vp_opportunities"]
        self.assertEqual(len(walkins), 1)
        self.assertEqual(walkins[0]["target"], 9843)
        self.assertEqual(walkins[0]["op"], "military.attack")
        self.assertTrue(walkins[0]["empty_confirmed"])

        # front_tactical surfaces visible_enemy_divisions and empty_walkin flag
        ft = state_digest.extract_domain_detail(st, "military", filter_id="front_tactical")
        e9843 = next(e for row in ft["front_provinces"] for e in row["adj_enemies"] if e["target"] == 9843)
        self.assertEqual(e9843["visible_enemy_divisions"], 0)
        self.assertTrue(e9843["empty_walkin"])

    def test_tactical_strike_fast_single_capture_and_multi_target_blitz(self):
        st = _chi_like_state()
        st["map"]["provinces"].append({"id": 9844, "s": 608, "o": 352, "c": 352, "vp": 10, "t": 0, "e": [[12026, 0]]})
        st["map"]["provinces"][1]["e"].append([9844, 0])

        class _FastMockRuntime:
            def __init__(self, s):
                self.session = type("S", (), {"state": s})()
                self.fast_specs = None
            def execute_tactical_strike_fast(self, order_specs):
                self.fast_specs = list(order_specs)
                return {
                    "ok": True,
                    "captures_used": 1,
                    "skipped": [],
                    "executed": [
                        {"operation": "military.attack", "parameter": 0, "secondary": sp["target_province"], "unit": sp["unit"], "status": "ok"}
                        for sp in order_specs
                    ],
                }

        rt = _FastMockRuntime(copy.deepcopy(st))
        res = mcp_macros.run_macro(
            rt, "tactical_strike_or_exploit",
            params={"target_provinces": [9843, 9844], "max_units_per_target": 1, "mode": "auto"},
            dry_run=False,
        )
        self.assertTrue(res["ok"])
        self.assertTrue(res["fast_single_capture"])
        self.assertEqual(res["units_ordered"], 2)
        self.assertEqual({sp["target_province"] for sp in rt.fast_specs}, {9843, 9844})
        # Distinct units assigned — never double-ordered!
        self.assertEqual(len({sp["unit"] for sp in rt.fast_specs}), 2)

    def test_auto_frontline_guard_lure_states_and_elastic_lure_planner(self):
        import tempfile
        st = _chi_like_state()
        # Add newly occupied frontline state 615 (not in guarded_states) + lure state 614
        st["map"]["states"].append({"id": 615, "name": "Shandong", "owner": 38, "controller": 38})
        st["map"]["provinces"].append({"id": 4141, "s": 615, "o": 38, "c": 38, "vp": 5, "t": 0, "e": [[9843, 0]]})
        st["map"]["provinces"][2]["e"].append([4141, 0])
        st["research"] = {"time_wait": {"territory_loss_watch_available": True}}
        st["strategic_plan"]["defense_plan"] = {"configured": True, "guarded_state_ids": [614]}
        # Mark state 614 as intentional lure_states!
        strategic_planner.update_strategic_plan(st, lure_states=[614])
        self.assertEqual(st["strategic_plan"]["current_plan"]["lure_state_ids"], [614])

        # 1. unguarded_enemy_front ignores lure state 614 while still seeing unguarded state 615
        st["military"]["units"] = []
        fi = map_and_tree_intel.analyze_frontlines(st)
        unguarded_sids = {r["state_id"] for r in (fi["unguarded_enemy_front"] or {}).get("states", [])}
        self.assertNotIn(614, unguarded_sids)
        self.assertIn(615, unguarded_sids)

        # 2. _prepare_wait_decision auto-includes active frontline state 615 and excludes lure state 614!
        with tempfile.TemporaryDirectory() as td:
            rep = Path(td) / "reports"
            rep.mkdir()
            sess = type("S", (), {"state": st, "host": td, "pid": 9999})()
            rt = mcp_server.Hoi4McpRuntime()
            dec = {"operation": "time.wait", "parameter": 144, "secondary": 0}
            rt._prepare_wait_decision(sess, dec, {"operation": "time.wait", "parameter": 144})
            self.assertTrue((dec.get("attention") or {}).get("watch_territory_loss"))
            g_txt = (rep / "wait-guarded-states-9999.txt").read_text(encoding="ascii").strip()
            self.assertEqual(g_txt, "615")
            # Long wartime wait (>72h) emits non-blocking advisory staff_note
            notes = rt._collect_decision_staff_notes(st, dec, include_plan_dev=False)
            self.assertTrue(any(n.get("code") == "WARTIME_LONG_WAIT_ADVISORY" for n in notes))

        # 3. elastic_lure_opportunity in encirclement_planner recommends concave trap on deep homeland vs thin enemy
        # Build 4x5 own grid (20 tiles across 4 states, capital in deep row 4) touching a narrow 2-tile enemy border!
        syn_provs = []
        syn_edges = []
        for r in range(5):
            for c in range(4):
                pid = 100 + r * 10 + c
                sid = 10 + r
                syn_provs.append({
                    "id": pid, "state_id": sid, "controller": "CHI",
                    "vp": 20 if (r == 4 and c == 1) else 0,
                    "is_capital": (r == 4 and c == 1),
                })
                if c + 1 < 4:
                    syn_edges.append([pid, pid + 1, 0])
                if r + 1 < 5:
                    syn_edges.append([pid, pid + 10, 0])
        # Narrow 2-tile border to enemy (provs 200, 201 + rear capital 210)
        syn_provs.extend([
            {"id": 200, "state_id": 20, "controller": "HBC", "vp": 5},
            {"id": 201, "state_id": 20, "controller": "HBC", "vp": 0},
            {"id": 210, "state_id": 21, "controller": "HBC", "vp": 20, "is_capital": True},
        ])
        syn_edges.extend([[101, 200, 0], [102, 201, 0], [200, 201, 0], [200, 210, 0], [201, 210, 0]])
        enc_st = {
            "snapshot": {"state": {"player_country": {"id": 38, "tag": "CHI"}}},
            "world": {"countries": [{"tag": "HBC", "country_id": 352, "estimated_divisions": 4}]},
            "politics": {"diplomacy": {"war_opponents": [{"tag": "HBC", "country_id": 352}]}},
            "military": {"war_context": {"at_war": True}, "units": []},
        }
        enc_res = encirclement_calculator.calculate_encirclement_planner(
            enc_st, params={"synthetic_override": {"provinces": syn_provs, "edges": syn_edges, "enemy_tags": ["HBC"]}},
        )
        el = enc_res["elastic_lure_opportunity"]
        self.assertTrue(el["available"])
        self.assertTrue(el["recommended"])
        self.assertGreaterEqual(el["thinning_math"]["stretch_ratio"], 1.5)
        self.assertTrue(el["lure_state_ids"])
        self.assertTrue(el["fallback_line_provinces"])
        self.assertEqual(el["post_stretch_vp_snipe_targets"][0]["province"], 210)

    def test_run3_debrief_five_fixes(self):
        # 1. force_structure_optimizer reads real 1.20.1.0 "archetype" + string deficit_raw even when strength_ratio_raw=100000!
        units_85 = [
            {
                "id": f"00000009{i+1:08x}", "province": 4140, "destination": 0, "combat": {"memberships": 0},
                "template_name": "Juntuan",
                "readiness": {"available": True, "strength_ratio_raw": 100000, "organization_ratio_raw": 90000},
                "experience": {"ratio_raw": 1000 * (i % 5)},
            }
            for i in range(85)
        ]
        st_chi_real = {
            "military": {
                "units": units_85,
                "training": {
                    "templates": [{
                        "index": 0, "name": "Juntuan", "can_train": True, "required_manpower": 6000,
                        "combat_stats": {"build_cost_ic": 300.0, "combat_width": 12, "sub_unit_count": 6},
                        "equipment_requirements": [{"equipment": "infantry_equipment", "amount": 600}],
                    }],
                },
            },
            "inventory": {
                "shortages": {
                    "available": True,
                    "fixed_scale": 100000,
                    "entries": [
                        {
                            "archetype": "infantry_equipment",
                            "balance_raw": "-3361300000",
                            "deficit_raw": "3361300000",
                            "army_reinforce_need_raw": "3361300000",
                        },
                    ],
                },
            },
            "production": {"military_factories": 8, "lines": [{"equipment": "infantry_equipment_0", "active_factories": 8, "efficiency": {"ratio_raw": 50000}}]},
        }
        r_fso = hoi4_calculators.run_calculator(st_chi_real, "force_structure_optimizer", params={"front_tiles": 22, "port_garrison_divs": 4})
        self.assertEqual(r_fso["verdict"], "DOWNSIZE_AND_CONSOLIDATE")
        self.assertGreater(r_fso["current_army"]["infantry_equipment_deficit"], 30000.0)
        self.assertLess(r_fso["current_army"]["avg_strength_pct"], 40.0)
        self.assertTrue(r_fso["consolidation_plan"]["should_downsize"])
        self.assertGreaterEqual(r_fso["consolidation_plan"]["recommended_disband_count"], 35)

        # 2. Knockout VP (Beiping 20 VP within 1 hop) downgrades sealed southern pocket to CONTAIN_ONLY_KNOCKOUT_VP_PRIORITY!
        syn_provs = [
            {"id": 10, "state_id": 1, "controller": "CHI", "vp": 10, "is_capital": True},
            {"id": 11, "state_id": 1, "controller": "CHI", "vp": 0},
            {"id": 12, "state_id": 1, "controller": "CHI", "vp": 0},
            {"id": 20, "state_id": 2, "controller": "HBC", "vp": 20, "is_capital": True},  # Beiping (1 hop from 11!)
            {"id": 21, "state_id": 2, "controller": "HBC", "vp": 1},  # Harmless sealed southern pocket surrounded by CHI!
        ]
        syn_edges = [[10, 11, 0], [11, 12, 0], [11, 20, 0], [12, 21, 0]]
        enc_st = {
            "snapshot": {"state": {"player_country": {"id": 38, "tag": "CHI"}}},
            "politics": {"diplomacy": {"war_opponents": [{"tag": "HBC", "country_id": 352}]}},
            "military": {
                "war_context": {"at_war": True},
                "units": [{"id": f"00000001000000{i:02x}", "province": 12} for i in range(1, 12)],
            },
        }
        enc_ko = encirclement_calculator.calculate_encirclement_planner(
            enc_st, params={"synthetic_override": {"provinces": syn_provs, "edges": syn_edges, "enemy_tags": ["HBC"]}},
        )
        self.assertIn("knockout_vp_override", enc_ko)
        self.assertEqual(enc_ko["knockout_vp_override"]["province"], 20)
        self.assertEqual(enc_ko["already_cut_off_pockets"][0]["status"], "CONTAIN_ONLY_KNOCKOUT_VP_PRIORITY")
        self.assertIn("military.redeploy", enc_ko["already_cut_off_pockets"][0]["advisory"])

        # 3. FRONTLINE_OVERLAP_SUPPLY_WARNING fires when stacking Army 2 onto already-covered narrow front option!
        st_ov = _chi_like_state()
        st_ov["military"]["armies"]["targets"] = [
            {"index": 1, "id": "000000aa00000001", "members": [f"u{i}" for i in range(19)]},
            {"index": 2, "id": "000000aa00000002", "members": [f"v{i}" for i in range(20)]},
        ]
        st_ov["frontline_options"] = {
            "options": [{"index": 2, "already_assigned_armies": [1], "already_covered": True, "provinces": list(range(1, 11))}]
        }
        rt = mcp_server.Hoi4McpRuntime()
        ov_notes = rt._collect_decision_staff_notes(
            st_ov, {"operation": "military.frontline_create", "parameter": 2, "secondary": 2}, include_plan_dev=False
        )
        self.assertTrue(any(n.get("code") == "FRONTLINE_OVERLAP_SUPPLY_WARNING" for n in ov_notes))

        # 4. alerts.commander_trait_available filters out unassigned advisor general (Idle General) while keeping active Hu Zongnan!
        st_tr = _chi_like_state()
        st_tr["military"]["commanders"]["targets"][0]["available_trait_slots"] = 1
        st_tr["military"]["commanders"]["targets"][0]["learnable_traits"] = [{"index": 5, "key": "trickster", "affordable": True}]
        st_tr["military"]["commanders"]["targets"][1]["available_trait_slots"] = 1
        st_tr["military"]["commanders"]["targets"][1]["learnable_traits"] = [{"index": 12, "key": "infantry_expert", "affordable": True}]
        dig_tr = state_digest.build_digest(st_tr, slim=True)
        cmdr_alert = dig_tr["alerts"].get("commander_trait_available") or {}
        alert_idxs = [c["commander_index"] for c in cmdr_alert.get("commanders") or []]
        self.assertEqual(alert_idxs, [4])

        # 5. _execute_wait_chunks auto-resolves stop_code='ATTENTION_REQUIRED' + CFocusFinishedPopUpWindow + focus_queue and resumes!
        st_fq = _chi_like_state()
        st_fq["strategic_plan"]["schema"] = "hoi4-strategic-plan-v1"
        st_fq["politics"]["peace"] = {"pending": False}
        st_fq["events"] = {"available": True, "dismiss_popup_available": True, "events": [], "popups": [{"id": 910, "kind": "CFocusFinishedPopUpWindow", "title": "Focus Finished"}]}
        st_fq["focus"] = {"available": True, "current": None, "candidates": [{"focus": 2284, "name": "CHI_next_focus", "selectable_now": True}]}
        st_fq["snapshot"]["capabilities"]["actions"]["allowed"] = ["time.wait", "events.dismiss_popup", "focus.select"]
        st_fq["interruption"] = {"code": "ATTENTION_REQUIRED", "reason_mask": 2}

        class _ChunkSess:
            def __init__(self, s):
                self.state = s
                self.record = {"actions": 0, "steps": []}
                self.wait_calls = 0
                self.ops = []
                self.host = None
                self.pid = 0
            def persist(self): pass

        sess_fq = _ChunkSess(st_fq)
        rt_fq = mcp_server.Hoi4McpRuntime()

        def _fake_step_fq(session, payload):
            dec = payload["decision"]
            op = dec["operation"]
            session.ops.append((op, dec["parameter"]))
            session.record["actions"] += 1
            if op == "time.wait":
                session.wait_calls += 1
                if session.wait_calls == 1:
                    # Stopped early at 24h out of 72h with ATTENTION_REQUIRED (focus finished!)
                    session.state["interruption"] = {"code": "ATTENTION_REQUIRED", "reason_mask": 2}
                    return "ATTENTION_REQUIRED", [{"operation": "time.wait", "before_raw": 100, "after_raw": 124, "status": "ok"}], None
                session.state.pop("interruption", None)
                return None, [{"operation": "time.wait", "before_raw": 124, "after_raw": 172, "status": "ok"}], None
            if op == "events.dismiss_popup":
                session.state["events"]["popups"] = []
            elif op == "focus.select":
                session.state["focus"]["current"] = {"focus": dec["parameter"], "name": "CHI_next_focus"}
            return None, [{"operation": op, "parameter": dec["parameter"], "status": "ok"}], None

        rt_fq._step_payload_once = _fake_step_fq
        all_st, chunks, sc, rej = rt_fq._execute_wait_chunks(sess_fq, {"operation": "time.wait", "parameter": 72, "secondary": 0}, 72, auto_resolve_flavor=True)
        self.assertIsNone(sc)
        self.assertIsNone(rej)
        self.assertEqual(chunks, 2)
        self.assertEqual(sess_fq.ops, [("time.wait", 72), ("events.dismiss_popup", 910), ("focus.select", 2284), ("time.wait", 48)])
        self.assertEqual(sess_fq.state["strategic_plan"]["current_plan"]["focus_queue"], ["CHI_second_focus"])

    def test_latency_wave_single_capture_disband_blitz_wait_inline_tactical_and_peace_macro(self):
        import batch_helpers

        # 1. military.unit_disband & unit_change_template are no longer TERMINAL_BATCH_OPERATIONS -> 16 disbands in 1 capture!
        self.assertNotIn("military.unit_disband", batch_helpers.TERMINAL_BATCH_OPERATIONS)
        self.assertNotIn("military.unit_change_template", batch_helpers.TERMINAL_BATCH_OPERATIONS)
        st_d = _chi_like_state()
        batch_helpers.apply_optimistic_delta(st_d, "military.unit_disband", 0, 0, unit="0000000100000001")
        self.assertEqual([u["id"] for u in st_d["military"]["units"]], ["0000000100000002"])
        self.assertNotIn("0000000100000001", st_d["military"]["armies"]["targets"][1]["members"])

        # 2. Inline wartime_tactical brief returns empty_walkins + front_openings when at war, None when at peace!
        st_w = _chi_like_state()
        st_w["military"]["ordinary_movement_options"] = [
            {
                "unit": "0000000100000001", "from": 4140, "target": 9843, "controller": 352,
                "at_war_with_controller": True, "legal_move": False, "legal_attack": True,
                "visible_enemy_divisions": 0,
                "public_context": {"state_name": "Beiping", "victory_points": 20},
            }
        ]
        rt = mcp_server.Hoi4McpRuntime()
        wt = rt._build_wartime_tactical_brief(st_w)
        self.assertIsInstance(wt, dict)
        self.assertEqual(wt["empty_walkins"][0]["target"], 9843)
        self.assertEqual(wt["front_openings"][0]["prov"], 4140)
        st_peace = copy.deepcopy(st_w)
        st_peace["military"]["war_context"]["at_war"] = False
        st_peace["politics"]["diplomacy"]["targets"] = []
        self.assertIsNone(rt._build_wartime_tactical_brief(st_peace))

        # 3. tactical_strike_or_exploit supports wait_hours=48 (1-turn blitz+wait) and returns inline wait_result!
        class _BlitzWaitRt:
            def __init__(self, s):
                self.session = type("S", (), {"state": s})()
                self.waits = []
            def execute_tactical_strike_fast(self, order_specs):
                return {
                    "ok": True, "captures_used": 1, "skipped": [],
                    "executed": [{"operation": "military.attack", "parameter": 0, "secondary": sp["target_province"], "unit": sp["unit"], "status": "ok"} for sp in order_specs],
                }
            def execute_action(self, op, parameter=0, secondary=0, **extra):
                self.waits.append((op, parameter, extra.get("auto_resolve_flavor_events")))
                return {"ok": True, "status": "ok", "date": {"iso": "1937-02-17 12:00"}, "alerts": {}, "wartime_tactical": wt}

        bw_rt = _BlitzWaitRt(copy.deepcopy(st_w))
        bw_res = mcp_macros.run_macro(bw_rt, "tactical_strike_or_exploit", params={"target_province": 9843, "wait_hours": 48, "max_units": 16}, dry_run=False)
        self.assertTrue(bw_res["ok"])
        self.assertEqual(bw_res["wait_hours"], 48)
        self.assertEqual(bw_rt.waits, [("time.wait", 48, True)])
        self.assertEqual(bw_res["wait_result"]["wartime_tactical"]["empty_walkins"][0]["target"], 9843)

        # 4. organize_command_hierarchy auto-splits overloaded 30-div army before grouping/leaders!
        st_org = _chi_like_state()
        st_org["military"]["armies"]["targets"] = [
            {"index": 1, "id": "000000aa00000001", "leader_ref": "0000000000000000", "max_divisions": 24, "members": [f"u{i}" for i in range(30)]},
        ]
        st_org["military"]["army_groups"] = {"available": False, "targets": []}
        class _SplitRt:
            def __init__(self, s):
                self.session = type("S", (), {"state": s})()
                self.ops = []
            def execute_action(self, op, parameter=0, secondary=0, **extra):
                self.ops.append((op, parameter, secondary))
                if op == "military.army_split_half":
                    self.session.state["military"]["armies"]["targets"] = [
                        {"index": 1, "id": "000000aa00000001", "leader_ref": "0000000000000000", "max_divisions": 24, "members": [f"u{i}" for i in range(15)]},
                        {"index": 2, "id": "000000aa00000002", "leader_ref": "0000000000000000", "max_divisions": 24, "members": [f"u{i}" for i in range(15, 30)]},
                    ]
                return {"ok": True, "status": "ok", "code": "OK"}
        sp_rt = _SplitRt(copy.deepcopy(st_org))
        sp_res = mcp_macros.run_macro(sp_rt, "organize_command_hierarchy", params={"auto_split_overcap": True}, dry_run=False)
        self.assertTrue(any(op == "military.army_split_half" for op, _, _ in sp_rt.ops))
        self.assertEqual(len(sp_rt.session.state["military"]["armies"]["targets"]), 2)

        # 5. resolve_peace_conference (9th macro!) bids, submits, closes peace conference, and dismisses treaty popup in ONE call!
        st_pc = _chi_like_state()
        st_pc["events"] = {"available": True, "dismiss_popup_available": True, "events": [], "popups": [{"id": 777, "kind": "CTreatyPopUp", "title": "Treaty of Beiping"}]}
        class _PeaceRt:
            def __init__(self, s):
                self.session = type("S", (), {"state": s})()
                self.ops = []
            def execute_action(self, op, parameter=0, secondary=0, **extra):
                self.ops.append((op, parameter, secondary))
                if op == "peace.submit":
                    # After first round of bids, clear remaining options so next round calls peace.done!
                    self.session.state["politics"]["peace"]["options"] = []
                elif op == "peace.done":
                    self.session.state["politics"]["peace"]["pending"] = False
                elif op == "events.dismiss_popup":
                    self.session.state["events"]["popups"] = []
                return {"ok": True, "status": "ok", "code": "OK"}
        pc_rt = _PeaceRt(copy.deepcopy(st_pc))
        pc_dry = mcp_macros.run_macro(pc_rt, "resolve_peace_conference", params={"goal": "annex_all"}, dry_run=True)
        self.assertTrue(pc_dry["ok"])
        self.assertTrue(any(s["operation"] == "peace.select_action" for s in pc_dry["planned_steps"]))
        pc_live = mcp_macros.run_macro(pc_rt, "resolve_peace_conference", params={"goal": "annex_all"}, dry_run=False)
        self.assertTrue(pc_live["ok"])
        self.assertFalse(pc_live["peace_still_pending"])
        self.assertIn(("peace.submit", 0, 0), pc_rt.ops)
        self.assertIn(("peace.done", 0, 0), pc_rt.ops)
        self.assertIn(("events.dismiss_popup", 777, 0), pc_rt.ops)

    def test_run3_defensive_micro_port_frontline_exclusion_and_pull_reserve_hint(self):
        # 1. garrison_unguarded_ports excludes contested coastal land-front state (598) by default while keeping rear port state (595)!
        st = _chi_like_state()
        st["map"]["states"].extend([
            {"id": 598, "name": "Jiangsu", "owner": 38, "controller": 38},
            {"id": 595, "name": "Fujian", "owner": 38, "controller": 38},
        ])
        st["map"]["provinces"].extend([
            {"id": 1029, "s": 598, "o": 38, "c": 38, "vp": 5, "coast": True, "port": True, "t": 0, "e": [[9843, 0]]},
            {"id": 4196, "s": 595, "o": 38, "c": 38, "vp": 5, "coast": True, "port": True, "t": 0, "e": []},
        ])
        st["map"]["provinces"][2]["e"].append([1029, 0])
        # Army 3 has no frontline (eligible garrison army)
        st["military"]["armies"]["targets"].append({
            "index": 3, "id": "000000aa00000003", "leader_ref": "0000000000000000", "members": ["u_gar1"],
            "battle_plan_tree": {"orders": []},
        })
        st["military"]["armies"]["supported_actions"] = ["military.area_defense_create"]

        class _GarRt:
            def __init__(self, s):
                self.session = type("S", (), {"state": s})()
                self.calls = []
            def execute_action(self, op, parameter=0, secondary=0, **extra):
                self.calls.append((op, parameter, secondary, extra.get("states")))
                return {"ok": True, "status": "ok", "code": "OK"}

        grt = _GarRt(copy.deepcopy(st))
        res = mcp_macros.run_macro(grt, "garrison_unguarded_ports", params={"army_index": 3}, dry_run=False)
        self.assertTrue(res["ok"])
        self.assertIn(598, res.get("excluded_contested_front_states") or [])
        self.assertEqual(grt.calls[0][3], [595])

        # 2. ARMY_ASSIGN_UNIT_MOVING_CANCEL_FIRST feedback points directly to one-step military.pull_reserve!
        fb = decision_feedback.build_rejection_feedback(
            st,
            {"operation": "military.army_assign", "parameter": 0, "secondary": 3, "unit": "0000000100000001"},
            "ARMY_ASSIGN_UNIT_MOVING_CANCEL_FIRST",
        )
        self.assertEqual(fb["fix"]["operation"], "military.pull_reserve")
        self.assertEqual(fb["fix"]["parameter"], 3)
        self.assertIn("pull_reserve", fb["hint"])


if __name__ == "__main__":
    unittest.main()

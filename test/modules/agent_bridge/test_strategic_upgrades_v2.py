"""Offline unit tests for Strategic Upgrades v2 (Items 1-9, hard gates, unlimited budgets, deploy tool, Bugs #1-#7)."""
import copy
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
TOOLS_DIR = ROOT / "tools"
TESTS_DIR = Path(__file__).resolve().parent
for p in (TOOLS_DIR, TESTS_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import briefing  # noqa: E402
import decision_feedback  # noqa: E402
import deploy_real_game  # noqa: E402
import episode  # noqa: E402
import map_and_tree_intel as mt  # noqa: E402
import mcp_server  # noqa: E402
import plan_guard  # noqa: E402
import state_digest as sd  # noqa: E402
import strategic_planner  # noqa: E402
import template_calculator  # noqa: E402
import world_intel  # noqa: E402
from test_mcp_server import _FakeSession  # noqa: E402
from test_player_session_batch import make_playable_state  # noqa: E402


def _make_runtime_map_state(own_tag="GER"):
    st = make_playable_state()
    st["snapshot"]["state"]["country_tag"] = own_tag
    st["snapshot"]["state"]["player_country"] = {"id": 1, "tag": own_tag}
    st["snapshot"]["state"]["date"] = {"raw": 100, "year": 1936, "month": 1, "day": 5, "hour": 5}
    caps = st["snapshot"].setdefault("capabilities", {})
    caps["actions"] = {
        "available": True,
        "allowed": [
            "time.wait",
            "focus.select",
            "research.start",
            "military.army_create_all",
            "military.army_assign",
            "military.army_group_create",
            "military.army_group_assign",
            "military.army_leader_options",
            "military.army_leader_assign",
            "military.army_group_leader_assign",
            "military.leader_promote",
            "military.leader_recruit",
            "military.frontline_auto",
            "military.offensive_auto",
            "military.plan_enable",
            "diplomacy.justify_war",
            "diplomacy.declare_war",
        ],
    }
    caps["military"] = {"available": True}
    caps["focus"] = {"available": True}
    caps["research"] = {"available": True, "start_available": True}
    caps["politics"] = {"available": True}
    caps["training"] = {"available": True}
    caps["diplomacy"] = {"available": True}
    st["map"] = {
        "available": True,
        "own_tag": own_tag,
        "own_country_id": 1,
        "countries": [
            {"id": 1, "tag": own_tag},
            {"id": 2, "tag": "POL"},
        ],
        "provinces": [
            {"id": 101, "o": 1, "c": 1, "s": 64, "vp": 10, "e": [[102, 0]]},
            {"id": 102, "o": 1, "c": 1, "s": 64, "vp": 0, "e": [[101, 0], [201, 0], [103, 1]]},
            {"id": 103, "o": 1, "c": 1, "s": 65, "vp": 3, "e": [[102, 1], [201, 0]]},
            {"id": 201, "o": 2, "c": 2, "s": 85, "vp": 15, "e": [[102, 0], [103, 0]]},
            {"id": 301, "o": 1, "c": 1, "s": 66, "vp": 1, "e": [[201, 0]]},  # East Prussia style enclave
        ],
    }
    return st


def _make_plan_ready_state():
    st = _make_runtime_map_state()
    st["events"] = {"available": True, "complete": True, "pending_count": 0, "events": []}
    st["enforce_setup_alerts"] = True
    plan = strategic_planner.ensure_strategic_plan(st)
    plan["gates_enabled"] = True
    plan["opening_completed"] = True
    st["politics"]["political_power_raw"] = "14000000"
    st["politics"]["fixed_scale"] = 100000
    st["politics"]["summary"] = {"political_power": 140.0, "available": True}
    st["military"]["command_power"] = 25.0
    st["military"]["armies"] = {
        "available": True,
        "capability_catalog_version": 1,
        "catalog_complete": True,
        "supported_actions": [
            "military.army_leader_options",
            "military.army_leader_options",
            "military.army_leader_assign",
            "military.leader_promote",
            "military.leader_recruit",
            "military.army_create_all",
            "military.army_assign",
            "military.army_group_create",
            "military.army_group_assign",
            "military.army_group_leader_assign",
            "military.plan_enable",
            "military.frontline_options",
            "military.offensive_options",
        ],
        "targets": [],
    }
    st["military"]["army_groups"] = {"available": True, "targets": []}
    st["military"]["commanders"] = {
        "available": True,
        "can_recruit_general": True,
        "recruit_general_cp_cost": 5.0,
        "can_recruit_admiral": True,
        "recruit_admiral_cp_cost": 5.0,
        "targets": [
            {"index": 1, "leader": {"id": "g1", "name": "Rommel", "rank": "general", "rank_code": 1, "max_divisions": 24, "assigned": False}},
        ],
    }
    return st


class StrategicUpgradesV2Tests(unittest.TestCase):
    def _runtime(self, *, custom_session_cls=None):
        return mcp_server.Hoi4McpRuntime(
            session_cls=custom_session_cls or _FakeSession,
            existing_pids_fn=lambda: [],
            stage_host_fn=lambda paths, **kw: None,
            launch_fn=lambda paths, tag: type("Proc", (), {"pid": 9911})(),
            wait_ready_fn=lambda proc, timeout=120.0: {"capabilities": {"actions": {"available": True}}},
            close_proc_fn=lambda proc: None,
        )

    def test_item1_frontline_logistics_overload_and_refill_advisor(self):
        st = _make_plan_ready_state()
        units = []
        front_ids = []
        # 5 low-supply frontline divisions (45% supply -> overloaded, advise pulling excess to rear reserve)
        for i in range(1, 6):
            uid = f"000000010000000{i}"
            front_ids.append(uid)
            units.append({
                "id": uid,
                "name": f"Div {i}",
                "province": 102 if i <= 3 else 103,
                "exercise": {"army": {"id": "a1"}},
                "logistics": {"available": True, "supply": {"native_status_ratio_raw": 45000, "scale": 100000}},
                "combat_readiness": {"available": True, "organization_ratio_raw": 70000},
            })
        # Rear reserve unit already behind frontline (101)
        units.append({
            "id": "0000000100000009",
            "name": "Reserve 1",
            "province": 101,
            "exercise": {"army": {"id": "a1"}},
            "logistics": {"available": True, "supply": {"native_status_ratio_raw": 96000, "scale": 100000}},
            "combat_readiness": {"available": True, "organization_ratio_raw": 80000},
        })
        st["military"]["units"] = units
        st["military"]["armies"]["targets"] = [{
            "index": 1,
            "id": "a1",
            "eligible": True,
            "members": front_ids + ["0000000100000009"],
            "leader_ref": "g1",
            "battle_plan_tree": {
                "available": True,
                "orders": [{
                    "id": 10,
                    "native_type": 2,
                    "auxiliary": False,
                    "execution_enabled": False,
                    "provinces": [102, 103],
                    "assigned_units": front_ids,
                }],
            },
        }]
        fl = mt.analyze_frontlines(st)
        self.assertIn(1, fl["per_army"])
        arm_log = fl["per_army"][1]["logistics"]
        self.assertTrue(arm_log["over_supply_capacity"])
        self.assertTrue(arm_log["excess_divisions_to_reserve"])
        self.assertIsNotNone(fl["supply_overload_alert"])
        dig = sd.build_digest(st, prev_state=None, sections=["military"], slim=False)
        self.assertIn("frontline_supply_overload", dig["alerts"])
        self.assertGreater(fl["per_army"][1]["logistics"]["low_supply_count"], 0)

        # Now flip supply >= 94% while one reserve unit sits off-frontline -> refill ready alert!
        for u in units:
            u["logistics"]["supply"]["native_status_ratio_raw"] = 95000
        dig_ok = sd.build_digest(st, prev_state=None, sections=["military"], slim=False)
        self.assertIn("frontline_supply_refill_ready", dig_ok["alerts"])
        self.assertNotIn("frontline_supply_overload", dig_ok["alerts"])

    def test_item2_runtime_map_graph_borders_enclaves_and_paths(self):
        st = _make_runtime_map_state()
        g = mt.inspect_map_query(st, "map_graph")
        self.assertTrue(g["available"])
        self.assertTrue(any(b["tag"] == "POL" for b in g["borders"]))
        self.assertEqual(g["enclaves"][0]["sample_provinces"], [301])

        b_pol = mt.inspect_map_query(st, "borders:POL")
        self.assertTrue(b_pol["shares_land_border"])
        self.assertEqual(b_pol["tag"], "POL")
        self.assertEqual(b_pol["own_border_provinces"], [102, 103, 301])

        path = mt.inspect_map_query(st, "path:101:201")
        self.assertTrue(path["reachable"])
        self.assertEqual(path["path"], [101, 102, 201])

        path_own = mt.inspect_map_query(st, "path_own:101:301")
        self.assertFalse(path_own["reachable"])

        prov = sd.extract_domain_detail(st, "military", filter_id="province:102", compact=True)
        self.assertIn("province", prov)
        self.assertEqual(sorted(n["to"] for n in prov["province"]["runtime_neighbors"]), [101, 103, 201])

    def test_item3_pp_triggers_auto_cap_ema_and_affordability_gate(self):
        rt = self._runtime()
        rt.attach_session("h", 42, "out")
        rt.read_briefing("all")
        st = rt.session.state
        st["politics"]["political_power_raw"] = "14500000"  # 145 PP
        st["politics"]["fixed_scale"] = 100000
        st["politics"]["summary"] = {"political_power": 145.0}
        # Configure PP rate ~0.125/h (3 PP/day) via telemetry + trigger at 150 PP
        upd = rt.manage_plan(
            overall_strategy="Hit 150 PP -> War Economy",
            pp_spending_plan="Wait until 150 PP then War Economy",
            pp_triggers=[{"threshold": 150, "purpose": "war_economy", "once": True}],
        )
        self.assertEqual(upd["plan"]["current_plan"]["pp_triggers"][0]["pp"], 150.0)
        st["strategic_plan"]["pp_telemetry"]["pp_per_hour"] = 0.125

        # Wait 720h -> auto-capped well below 720h to catch 150 PP threshold!
        def _advance_step(payload):
            dec = payload["decision"]
            hrs = dec["parameter"]
            prev = copy.deepcopy(st)
            st["snapshot"]["state"]["date"]["raw"] += hrs
            new_raw = int(st["politics"]["political_power_raw"]) + hrs * 12500
            st["politics"]["political_power_raw"] = str(new_raw)
            st["politics"]["summary"] = {"political_power": round(new_raw / 100000.0, 2)}
            st["strategic_plan"] = strategic_planner.sync_completed_focus(prev, st)
            rt.session.record["actions"] += 1
            rt.session.record["steps"].append({"operation": "time.wait", "decision": dec, "status": "observed", "before_raw": 0, "after_raw": hrs})
            return None

        rt.session.step = _advance_step
        res = rt.act_single({"operation": "time.wait", "parameter": 720})
        self.assertIn("pp_trigger_cap", res)
        self.assertLess(res["pp_trigger_cap"]["capped_hours"], 720)
        self.assertEqual(res["pp_trigger_cap"]["pp"], 150.0)
        self.assertTrue(res["alerts"].get("pp_trigger_reached"))

        # Affordability gate: 180 PP with only a 250 PP advisor and no laws should NOT fire high_unspent_pp
        st["politics"]["political_power_raw"] = "18000000"
        st["politics"]["summary"] = {"political_power": 180.0}
        st["politics"]["laws"] = [{"id": 1, "name": "existing", "can_select": False, "installed": True, "cost": 150}]
        st["politics"]["advisors"] = {"available": True, "candidates": [{"id": 2, "name": "Expensive", "can_appoint": True, "installed": False, "political_power_cost_raw": 25000000}]}
        st["focus"]["candidates"] = [{"focus": 401, "name": "rhineland", "selectable_now": True}]
        dig = sd.build_digest(st, prev_state=None, slim=True)
        self.assertNotIn("high_unspent_pp", dig["alerts"])

    def test_item4_unassigned_commander_hard_gate_and_leader_recruit(self):
        st = _make_plan_ready_state()
        st["military"]["units"] = [{"id": "0000000100000001", "province": 102, "exercise": {"army": {"id": "a1"}}}]
        st["military"]["armies"]["targets"] = [{
            "index": 1,
            "id": "a1",
            "eligible": True,
            "members": ["0000000100000001"],
            "leader": None,  # unled!
            "battle_plan_tree": {"available": True, "orders": []},
        }]
        blk = episode.find_unassigned_commander_blockers(st)
        self.assertEqual([a["index"] for a in blk["unled_armies"]], [1])
        self.assertTrue(blk["can_recruit_general"])

        # Hard-blocks time.wait with UNASSIGNED_COMMANDER_BLOCKS_TIME_WAIT
        snap = st["snapshot"]
        wait_dec = {"operation": "time.wait", "parameter": 24, "secondary": 0, "world": snap["world"]["incarnation"], "action_revision": snap["action_revision"]}
        with self.assertRaises(ValueError) as ctx:
            episode.validate_decision(st, wait_dec)
        self.assertEqual(str(ctx.exception), "UNASSIGNED_COMMANDER_BLOCKS_TIME_WAIT")

        fb = decision_feedback.build_rejection_feedback(st, wait_dec, "UNASSIGNED_COMMANDER_BLOCKS_TIME_WAIT")
        self.assertIn("military.leader_recruit", fb["hint"])

        # military.leader_recruit(1, 0) validates cleanly when CP sufficient, fails when insufficient
        rec_dec = {"operation": "military.leader_recruit", "parameter": 1, "secondary": 0, "world": snap["world"]["incarnation"], "action_revision": snap["action_revision"]}
        self.assertEqual(episode.validate_decision(st, rec_dec), ("military.leader_recruit", 1, 0))
        st["military"]["commanders"]["can_recruit_general"] = False
        with self.assertRaises(ValueError) as ctx2:
            episode.validate_decision(st, rec_dec)
        self.assertEqual(str(ctx2.exception), "LEADER_RECRUIT_NOT_ELIGIBLE")

        # MCP receipt after military.army_create_all surfaces leader_assignment_required
        rt = self._runtime()
        rt.attach_session("h", 42, "out")
        rt.session.state = st
        rt.session.state["snapshot"]["capabilities"]["actions"]["allowed"].append("military.army_create_all")
        res = rt.act_single({"operation": "military.army_create_all", "parameter": 0})
        self.assertIn("leader_assignment_required", res)
        self.assertEqual([a["index"] for a in res["leader_assignment_required"]["unled_armies"]], [1])

    def test_item5_runtime_template_calculator_and_digest_preservation(self):
        st = _make_plan_ready_state()
        st["military"]["training"] = {
            "available": True,
            "army_xp_raw": "3500000",  # 35 XP
            "army_xp_scale": 100000,
            "templates": [{
                "index": 0,
                "name": "Infanterie",
                "required_manpower": 9000,
                "native_queue_condition": True,
                "combat_stats": {
                    "available": True,
                    "scale": 1000,
                    "combat_width_raw": 18000,
                    "max_organization_raw": 60000,
                    "soft_attack_raw": 100000,
                    "hard_attack_raw": 15000,
                    "defense_raw": 220000,
                    "breakthrough_raw": 30000,
                    "ic_cost_raw": 500000,
                },
                "composition": {
                    "available": True,
                    "regiments": {"width": 5, "height": 5, "cells": [{"x": 0, "y": y, "key": "infantry"} for y in range(3)]},
                    "support": {"width": 1, "height": 5, "cells": []},
                },
            }],
            "sub_unit_catalog": [
                {
                    "id": 22,
                    "key": "artillery_brigade",
                    "is_support": False,
                    "category": "artillery",
                    "can_design": True,
                    "unlocked": True,
                    "can_train": True,
                    "equipment": [{"equipment": "artillery_equipment", "need": 36}],
                    "runtime_stats": {
                        "available": True,
                        "scale": 1000,
                        "combat_width_raw": 3000,
                        "soft_attack_raw": 25000,
                        "defense_raw": 10000,
                        "breakthrough_raw": 6000,
                        "ic_cost_raw": 126000,
                    },
                }
            ],
        }
        st["inventory"] = {"available": True, "entries": [{"equipment": "artillery_equipment", "quantity": 100}]}
        ev = template_calculator.evaluate_templates(st, role="infantry_hold")
        self.assertTrue(ev["available"])
        self.assertEqual(ev["source"], "native_CDivisionDesignerModel_runtime_stats")
        self.assertIn("infantry_hold", ev["role_recommendations"])

        # state_digest preserves combat_stats & runtime_stats AND inspect_domain('military', 'template_calc:infantry_hold') works
        det = sd.extract_domain_detail(st, "military", filter_id="training", compact=True)
        self.assertEqual(det["templates"][0]["combat_stats"]["soft_attack"], 100.0)
        self.assertEqual(det["sub_unit_catalog"][0]["runtime_stats"]["soft_attack"], 25.0)
        calc = sd.extract_domain_detail(st, "military", filter_id="template_calc:infantry_hold", compact=True)
        self.assertTrue(calc["available"])
        self.assertIn("infantry_hold", calc["role_recommendations"])

        # Live C++ DesignerStatsWriteJson schema (no 'available' key, max_org/armor/piercing/build_cost_ic, numeric strings)
        live_st = {
            "inventory": {"entries": [{"equipment": "infantry_equipment_1", "quantity": "52.00000", "amount_raw": "5200000"}]},
            "production": {"lines": [{"equipment": "artillery_equipment_1", "requested_factories": 4}]},
            "military": {
                "training": {
                    "template_edit_available": True,
                    "army_xp_scale": 100000,
                    "army_xp_raw": "1500000",
                    "templates": [{
                        "index": 0, "id": 1, "name": "Infanterie-Division", "custom": True, "division_count": 24,
                        "composition": {"available": True, "regiments": {"cells": [{"x": 0, "y": 0, "key": "infantry"}] * 9}, "support": {"cells": [{"x": 0, "y": 0, "key": "artillery"}]}},
                        "combat_stats": {
                            "scale": 100000, "combat_width": 18.0, "combat_width_raw": 1800000,
                            "manpower": 9600, "training_time_days": 120, "sub_unit_count": 11,
                            "max_org": 50.91, "max_strength": 227.2, "default_morale": 0.28,
                            "soft_attack": 70.0, "hard_attack": 11.0, "defense": 227.7, "breakthrough": 36.5,
                            "armor": 0.0, "piercing": 4.45, "hardness": 0.0, "build_cost_ic": 617.0,
                        },
                    }],
                    "sub_unit_catalog": [{
                        "id": 10, "key": "anti_air", "is_support": True, "can_design": True, "unlocked": True, "can_train": True,
                        "equipment": [{"equipment": "anti_air_equipment", "available_stock_raw": "0"}],
                        "runtime_stats": {
                            "scale": 100000, "combat_width": 0.0, "max_org": 0.0, "soft_attack": 1.8, "hard_attack": 4.2,
                            "defense": 2.4, "breakthrough": 0.6, "entrenchment": 0.0, "recon": 0.0, "suppression": 0.0,
                            "armor": 0.0, "piercing": 25.0, "build_cost_ic": 96.0, "manpower": 300,
                        },
                    }, {
                        "id": 11, "key": "artillery_brigade", "is_support": False, "can_design": True, "unlocked": True, "can_train": True,
                        "equipment": [{"equipment": "artillery_equipment", "available_stock_raw": "100000"}],
                        "runtime_stats": {
                            "scale": 100000, "combat_width": 3.0, "max_org": 0.0, "soft_attack": 26.0, "hard_attack": 2.0,
                            "defense": 11.0, "breakthrough": 10.0, "armor": 0.0, "piercing": 5.0, "build_cost_ic": 84.0, "manpower": 500,
                        },
                    }],
                }
            },
        }
        ev_live = template_calculator.evaluate_templates(live_st, role="infantry_hold")
        self.assertEqual(ev_live["source"], "native_CDivisionDesignerModel_runtime_stats")
        self.assertEqual(ev_live["templates"][0]["combat_stats"]["combat_width"], 18.0)
        self.assertEqual(ev_live["templates"][0]["combat_stats"]["max_organization"], 50.91)
        det_live = sd.extract_domain_detail(live_st, "military", filter_id="training", compact=True)
        self.assertEqual(det_live["templates"][0]["combat_stats"]["combat_width"], 18.0)
        self.assertEqual(det_live["templates"][0]["combat_stats"]["ic_cost"], 617.0)

    def test_item6_focus_validation_watched_focuses_and_idle_deadlock_bypass(self):
        if not mt._resolve_game_root(None):
            self.skipTest("HOI4 static files unavailable")
        st = _make_plan_ready_state()
        with self.assertRaises(ValueError) as ctx_unk:
            plan_guard.validate_focus_roadmap(["GER_totally_fake_focus"], st)
        self.assertIn("FOCUS_ROADMAP_UNKNOWN_FOCUS", str(ctx_unk.exception))

        # Prerequisites order check: autarky_efforts needs GER_the_four_year_plan first!
        with self.assertRaises(ValueError) as ctx_pre:
            plan_guard.validate_focus_roadmap(["GER_autarky_efforts"], st)
        self.assertIn("FOCUS_ROADMAP_MISSING_PREREQUISITES", str(ctx_pre.exception))

        # Mutually exclusive check: GER_prioritize_economic_growth vs GER_the_four_year_plan
        with self.assertRaises(ValueError) as ctx_xor:
            plan_guard.validate_focus_roadmap(["GER_prioritize_economic_growth", "GER_the_four_year_plan"], st)
        self.assertIn("FOCUS_ROADMAP_MUTUALLY_EXCLUSIVE", str(ctx_xor.exception))

        # Valid order passes and populates watched_focuses when locked/queued
        strategic_planner.update_strategic_plan(st, focus_roadmap=["GER_the_four_year_plan", "GER_autarky_efforts"])
        st["focus"]["candidates"] = [{"focus": 502, "name": "GER_the_four_year_plan", "selectable_now": True}]
        wf = mt.compute_watched_focuses(st)
        self.assertTrue(any(w["key"] == "GER_autarky_efforts" and w["status"] != "available" for w in wf))

        # MCP time.wait auto-bypasses focus_idle when focus.candidates is non-empty and none are selectable_now
        rt = self._runtime()
        rt.attach_session("h", 42, "out")
        rt.session.state["focus"]["current"] = None
        rt.session.state["focus"]["candidates"] = [{"focus": 999, "name": "locked_focus", "selectable_now": False}]
        w_res = rt.act_single({"operation": "time.wait", "parameter": 24})
        self.assertEqual(w_res.get("auto_bypassed_focus_idle"), "no_selectable_focus_available")
        last_att = rt.session.record["steps"][-1]["decision"]["attention"]
        self.assertFalse(last_att["focus_idle"])

        # _diagnose_wait_blockers emits valid double-quoted JSON hints
        diag = mcp_server.Hoi4McpRuntime._diagnose_wait_blockers(
            {
                "interruption": {"code": "ATTENTION_REQUIRED", "reason_mask": 3},
                "research": {"slots": [{"slot": 0, "technology_id": 0}]},
                "focus": {"available": True, "current": None},
                "events": {"events": [], "popups": []},
            },
            [],
        )
        hints_joined = "\n".join(diag["unblock_hints"])
        self.assertIn('{"research_idle": false}', hints_joined)
        self.assertIn('{"focus_idle": false}', hints_joined)

    def test_item7_prewar_border_30_day_hard_gate(self):
        st = _make_plan_ready_state()
        st["military"]["armies"]["targets"] = [{
            "index": 1,
            "id": "a1",
            "members": ["0000000100000001"],
            "leader": {"id": "g1", "name": "Rommel", "max_divisions": 24},
            "leader_ref": "g1",
            "battle_plan_tree": {"available": True, "orders": []},  # NO frontline!
        }]
        st["military"]["units"] = [{"id": "0000000100000001", "province": 101, "exercise": {"army": {"id": "a1"}}}]
        st["politics"]["diplomacy"] = {
            "available": True,
            "targets": [{"country_id": 2, "tag": "POL", "at_war": False, "justification": {"active_against_target": True, "estimated_remaining_days": 15}}],
        }
        strategic_planner.update_strategic_plan(
            st,
            war_plan=[{"target_tag": "POL", "casus_belli": "justify", "expected_enemies": []}],
        )
        unready = plan_guard.find_unready_prewar_borders(st)
        self.assertEqual(len(unready), 1)
        self.assertEqual(unready[0]["border_tag"], "POL")

        snap = st["snapshot"]
        wait_dec = {"operation": "time.wait", "parameter": 24, "secondary": 0, "world": snap["world"]["incarnation"], "action_revision": snap["action_revision"]}
        with self.assertRaises(ValueError) as ctx:
            episode.validate_decision(st, wait_dec)
        self.assertEqual(str(ctx.exception), "PREWAR_BORDER_DEPLOYMENT_REQUIRED")

        # Covering province 102 with an army frontline order clears the hard gate!
        st["military"]["armies"]["targets"][0]["battle_plan_tree"]["orders"] = [
            {"id": 50, "native_type": 2, "auxiliary": False, "provinces": [102]}
        ]
        self.assertEqual(plan_guard.find_unready_prewar_borders(st), [])
        self.assertEqual(episode.validate_decision(st, wait_dec), ("time.wait", 24, 0))

    def test_item8_army_fill_and_anti_splinter_guard(self):
        st = _make_plan_ready_state()
        st["military"]["unassigned_unit_count"] = 2
        st["military"]["units"] = [
            {"id": "0000000100000001", "province": 102, "exercise": {}},
            {"id": "0000000100000002", "province": 103, "exercise": {}},
        ]
        st["military"]["armies"]["targets"] = [{
            "index": 1,
            "id": "a1",
            "eligible": True,
            "members": [],
            "can_receive_unit": True,
            "leader": {"id": "g1", "name": "Rommel", "max_divisions": 24},
            "leader_ref": "g1",
            "battle_plan_tree": {"available": True, "orders": []},
        }]
        snap = st["snapshot"]
        create_all = {"operation": "military.army_create_all", "parameter": 0, "secondary": 0, "world": snap["world"]["incarnation"], "action_revision": snap["action_revision"]}
        with self.assertRaises(ValueError) as ctx:
            episode.validate_decision(st, create_all)
        self.assertEqual(str(ctx.exception), "ARMY_CREATE_ALL_BLOCKED_FREE_SLOTS_EXIST")

        rt = self._runtime()
        rt.attach_session("h", 42, "out")
        rt.session.state = st
        rt.session.state["snapshot"]["capabilities"]["actions"]["allowed"].append("military.army_assign")
        res = rt.act_single({"operation": "military.army_fill", "parameter": 0})
        self.assertEqual(res["status"], "ok")
        self.assertEqual(len(res["dispatched"]), 2)
        self.assertTrue(all(step["op"] == "military.army_assign" and step["sec"] == 1 for step in res["dispatched"]))

    def test_item9_world_opening_intel_and_attach_files(self):
        if not mt._resolve_game_root(None):
            self.skipTest("HOI4 static files unavailable")
        with tempfile.TemporaryDirectory() as tmp:
            rt = self._runtime()
            st_hook = {}
            attached = rt.attach_session("h", 42, str(Path(tmp) / "out"))
            self.assertIn("world_opening", attached)
            self.assertTrue(Path(attached["world_opening"]["md_path"]).is_file())
            self.assertIn("静态", Path(attached["world_opening"]["md_path"]).read_text(encoding="utf-8"))

            w_sum = rt.inspect_domain("world", filter_id="summary")["data"]
            self.assertTrue(w_sum["available"])
            self.assertIn("weaker_countries_summary", w_sum)
            self.assertIn("stronger_countries", w_sum)

            w_eng = rt.inspect_domain("world", filter_id="ENG")["data"]
            self.assertEqual(w_eng["country"]["tag"], "ENG")

    def test_unlimited_budget_defaults_and_deploy_real_game_roundtrip(self):
        rt = self._runtime()
        attached = rt.attach_session("h", 42, "out")
        self.assertIsNone(attached["remaining"]["actions"])
        self.assertIsNone(attached["remaining"]["game_hours"])
        self.assertIsNone(attached["remaining"]["wall_seconds"])

        with tempfile.TemporaryDirectory() as tmp:
            troot = Path(tmp)
            game = troot / "fake_game"
            repo = game / "HOI4-Agent-Bridge"
            backup = troot / "backup"
            game.mkdir()
            (repo / "build" / "Release").mkdir(parents=True)
            (repo / "bindings").mkdir(parents=True)

            (game / "hoi4.exe").write_bytes(b"EXE")
            (game / "tbb.dll").write_bytes(b"ORIG_TBB")
            (game / "version_real.dll").write_bytes(b"SYS_VER_REAL")
            protected = {
                "winmm.dll": b"SYS_WINMM",
                "winhttp.dll": b"SYS_WINHTTP",
                "PDXSDK.dll": b"PDX_SDK_ORIG",
                "steam_api64.dll": b"STEAM_API_ORIG",
                "launcher-settings.json": b'{"distPlatform":"steam"}',
                "tbb.dll": b"ORIG_TBB",
                "custom_third_party_loader.dll": b"CUSTOM_LOADER_ORIG",
            }
            for k, v in protected.items():
                (game / k).write_bytes(v)
            (repo / "build" / "Release" / "version.dll").write_bytes(b"PROXY_VER")
            (repo / "build" / "Release" / "hoi4mcpagent.dll").write_bytes(b"PLUGIN_DLL")
            (repo / "bindings" / "hoi4.json").write_text("{}", encoding="utf-8")

            dep = deploy_real_game.deploy_to_real_game(game, backup, repo)
            self.assertTrue(dep["deployed_matches_release"])
            self.assertTrue(dep["bridge_cfg_present"])
            self.assertTrue(dep["bridge_cfg_valid"])
            self.assertTrue(dep["real_host_ready"])
            self.assertTrue((game / "hoi4mcpagent" / "bindings" / "hoi4.json").is_file())
            self.assertTrue((game / "hoi4mcpagent" / "bridge.cfg").is_file())
            self.assertFalse((game / "userdir.txt").exists())
            self.assertFalse((game / "hoi4plugins").exists())
            cfg_txt = (game / "hoi4mcpagent" / "bridge.cfg").read_text(encoding="utf-8")
            self.assertIn("enabled=1", cfg_txt)
            self.assertIn(f"session_dir={(repo / 'test' / 'reports' / 'real_host').resolve()}", cfg_txt)
            (repo / "bridge_project.json").write_text("{}", encoding="utf-8")
            (repo / "tools").mkdir(parents=True)
            (repo / "tools" / "act.py").write_text("", encoding="utf-8")
            import private_host_scope
            self.assertTrue(private_host_scope.private_host_allowed(repo / "test" / "reports" / "real_host", repo))
            for k, v in protected.items():
                self.assertEqual((game / k).read_bytes(), v)

            rest = deploy_real_game.restore_real_game(game, backup, repo)
            self.assertFalse(rest["active_deployment_recorded"])
            self.assertFalse(rest["bridge_cfg_present"])
            self.assertFalse((game / "version.dll").exists())
            self.assertFalse((game / "hoi4mcpagent.dll").exists())
            self.assertFalse((game / "hoi4mcpagent").exists())
            for k, v in protected.items():
                self.assertEqual((game / k).read_bytes(), v)

    def test_playtest_bugfixes_1_through_7(self):
        # Bug #1: military.plan_enable cascades child offensive orders
        rt = self._runtime()
        rt.attach_session("h", 42, "out")
        st = rt.session.state
        st["snapshot"]["capabilities"]["actions"]["allowed"].append("military.plan_enable")
        st["military"]["armies"] = {
            "available": True,
            "capability_catalog_version": 1,
            "catalog_complete": True,
            "supported_actions": ["military.plan_enable"],
            "targets": [{
                "index": 1,
                "id": "a1",
                "training": {"all_members_owned_flat": True, "enabled": False},
                "frontline_roots": {"orders": [{"id": 100, "execution_enabled": False}]},
                "battle_plan_tree": {
                    "available": True,
                    "orders": [
                        {"id": 100, "native_type": 2, "auxiliary": False, "execution_enabled": False, "children": [101, 102]},
                        {"id": 101, "native_type": 2, "auxiliary": False, "execution_enabled": False, "children": []},
                        {"id": 102, "native_type": 2, "auxiliary": True, "execution_enabled": False, "children": []},
                    ],
                },
            }],
        }
        res_en = rt.act_single({"operation": "military.plan_enable", "parameter": 1, "secondary": 100})
        self.assertEqual([(s["op"], s["sec"]) for s in res_en["dispatched"]], [("military.plan_enable", 100), ("military.plan_enable", 101)])

        # Bug #2: frontline_options ranks by planned_war_edge_count
        st_b2 = _make_plan_ready_state()
        strategic_planner.update_strategic_plan(st_b2, war_plan=[{"target_tag": "POL", "casus_belli": "justify", "expected_enemies": []}])
        st_b2["politics"]["diplomacy"] = {"targets": [{"country_id": 2, "tag": "POL"}, {"country_id": 3, "tag": "DEN"}]}
        enriched_fl = sd.enrich_cached_option_payload(
            "frontline_options",
            {
                "army_index": 1,
                "options": [
                    {"index": 1, "country_id": 3, "provinces": [401], "land_adjacent_controllers": [{"country_id": 3, "edge_count": 1}]},
                    {"index": 2, "country_id": 2, "provinces": [102, 103], "land_adjacent_controllers": [{"country_id": 2, "edge_count": 3}]},
                ],
            },
            st_b2,
        )
        self.assertEqual(enriched_fl["recommended_prewar_options"][0], 2)
        self.assertGreater(enriched_fl["options"][1]["planned_war_edge_count"], 0)

        # Bug #3: frontline_gaps excludes enemy-controlled tiles from unguarded gaps
        st_b3 = _make_runtime_map_state()
        st_b3["military"]["armies"] = {
            "available": True,
            "targets": [{
                "index": 1,
                "id": "a1",
                "members": ["u1"],
                "battle_plan_tree": {"available": True, "orders": [{"id": 1, "native_type": 2, "auxiliary": False, "provinces": [102, 201], "assigned_units": ["u1"]}]},
            }],
        }
        st_b3["military"]["units"] = [{"id": "u1", "province": 102, "exercise": {"army": {"id": "a1"}}}]
        fl3 = mt.analyze_frontlines(st_b3)
        self.assertEqual(fl3["per_army"][1]["enemy_controlled_provinces"], 1)
        self.assertEqual(fl3["per_army"][1]["unmanned_provinces"], [])
        self.assertIsNone(fl3["gap_alert"])

        # Bug #4: offensive_options with empty options=[] preserves diagnostics and suppresses false NO_TARGET_ON_CONTROLLER_AT_WAR
        st_b4 = _make_plan_ready_state()
        st_b4["military"]["war_context"] = {"at_war": True}
        enr_off = sd.enrich_cached_option_payload(
            "offensive_options",
            {
                "army_index": 1,
                "options": [],
                "diagnostics": {"frontline_root_count": 1, "enabled_root_count": 0, "auxiliary_order_present": False},
            },
            st_b4,
        )
        self.assertEqual(enr_off.get("warning"), "EMPTY_OFFENSIVE_OPTIONS")
        self.assertEqual(enr_off["diagnostics"]["frontline_root_count"], 1)

        # Bug #5: act_batch adjusts shifted military.deploy queue indices across chunks
        rt5 = self._runtime()
        rt5.attach_session("h", 42, "out")
        st5 = rt5.session.state
        st5["snapshot"]["capabilities"]["actions"]["allowed"].append("military.deploy")
        st5["snapshot"]["capabilities"]["training"] = {"available": True, "deploy_available": True}
        st5["military"]["training"] = {
            "available": True,
            "queue": [
                {"index": 0, "id": "q0", "lines": [{"index": 0, "id": "l00", "deploy_check_available": True, "native_deploy_allowed": True}]},
                {"index": 1, "id": "q1", "lines": [{"index": 0, "id": "l10", "deploy_check_available": True, "native_deploy_allowed": True}]},
            ],
        }
        orig_step5 = rt5.session.step

        def _deploy_step(payload):
            dec = payload["decision"]
            if dec["operation"] == "military.deploy":
                q = st5["military"]["training"]["queue"]
                g = next(x for x in q if x["index"] == dec["parameter"])
                del g["lines"][dec["secondary"]]
                if not g["lines"]:
                    q.remove(g)
                for gi, gobj in enumerate(q):
                    gobj["index"] = gi
                    for li, lobj in enumerate(gobj["lines"]):
                        lobj["index"] = li
            return orig_step5(payload)

        rt5.session.step = _deploy_step
        dep_batch = rt5.act_batch([
            {"operation": "military.deploy", "parameter": 0, "secondary": 0},
            {"operation": "military.deploy", "parameter": 1, "secondary": 0},
        ])
        self.assertEqual(dep_batch["status"], "ok")
        self.assertEqual(len(dep_batch["dispatched"]), 2)
        self.assertEqual(st5["military"]["training"]["queue"], [])

        # Bug #6: PLAN_DEVIATION_WAR_REQUIRES_PLAN_UPDATE distinguishes planned casus_belli='focus'
        st_b6 = _make_plan_ready_state()
        st_b6["politics"]["diplomacy"] = {"available": True, "targets": [{"country_id": 2, "tag": "POL"}]}
        strategic_planner.update_strategic_plan(
            st_b6,
            war_plan=[{"target_tag": "POL", "casus_belli": "focus", "focus_key": "GER_danzig_or_war", "expected_enemies": ["ENG"]}],
        )
        fb6 = decision_feedback.build_rejection_feedback(
            st_b6,
            {"operation": "diplomacy.justify_state", "parameter": 2, "secondary": 85},
            "PLAN_DEVIATION_WAR_REQUIRES_PLAN_UPDATE",
        )
        self.assertIn("casus_belli='focus'", fb6["hint"])

        # Bug #7: military.army_group_create with missing army raises ARMY_ORG_CURRENT_TARGET_REQUIRED cleanly
        st_b7 = _make_plan_ready_state()
        snap7 = st_b7["snapshot"]
        grp_dec = {"operation": "military.army_group_create", "parameter": 99, "secondary": 0, "world": snap7["world"]["incarnation"], "action_revision": snap7["action_revision"]}
        with self.assertRaises(ValueError) as ctx7:
            episode.validate_decision(st_b7, grp_dec)
        self.assertEqual(str(ctx7.exception), "ARMY_ORG_CURRENT_TARGET_REQUIRED")

    def test_guard_mode_advisory_focus_roadmap_and_prewar_borders_non_blocking(self):
        st = _make_plan_ready_state()
        st["guard_mode"] = "advisory"
        st["military"]["armies"]["targets"] = [{
            "index": 1,
            "id": "a1",
            "members": ["0000000100000001"],
            "leader": {"id": "g1", "name": "Rommel", "max_divisions": 24},
            "leader_ref": "g1",
            "battle_plan_tree": {"available": True, "orders": []},
        }]
        st["military"]["units"] = [{"id": "0000000100000001", "province": 101, "exercise": {"army": {"id": "a1"}}}]
        st["politics"]["diplomacy"] = {
            "available": True,
            "targets": [{"country_id": 2, "tag": "POL", "at_war": False, "justification": {"active_against_target": True, "estimated_remaining_days": 15}}],
        }
        strategic_planner.update_strategic_plan(
            st,
            war_plan=[{"target_tag": "POL", "casus_belli": "justify", "expected_enemies": []}],
        )
        snap = st["snapshot"]
        wait_dec = {"operation": "time.wait", "parameter": 24, "secondary": 0, "world": snap["world"]["incarnation"], "action_revision": snap["action_revision"]}
        # In advisory mode, PREWAR_BORDER_DEPLOYMENT_REQUIRED does NOT block time.wait and instead surfaces in advisories.
        self.assertEqual(episode.collect_blocking_pre_wait_gates(st), [])
        self.assertEqual(episode.validate_decision(st, wait_dec), ("time.wait", 24, 0))
        notes = episode.collect_advisory_pre_wait_notes(st)
        prewar_notes = [n for n in notes if n["code"] == "PREWAR_BORDER_DEPLOYMENT_REQUIRED"]
        self.assertEqual(len(prewar_notes), 1)
        self.assertTrue(prewar_notes[0]["advisory"])
        self.assertFalse(prewar_notes[0]["blocking"])

        if mt._resolve_game_root(None):
            # In advisory mode, validate_focus_roadmap does not raise on unknown/missing-prereq/XOR focuses.
            keys_unk, unres_unk = plan_guard.validate_focus_roadmap(["GER_totally_fake_focus"], st)
            self.assertEqual(keys_unk, [])
            self.assertEqual(unres_unk, ["GER_totally_fake_focus"])
            keys_xor, unres_xor = plan_guard.validate_focus_roadmap(["GER_prioritize_economic_growth", "GER_the_four_year_plan"], st)
            self.assertEqual(keys_xor, ["GER_prioritize_economic_growth", "GER_the_four_year_plan"])
            self.assertEqual(unres_xor, [])


if __name__ == "__main__":
    unittest.main()

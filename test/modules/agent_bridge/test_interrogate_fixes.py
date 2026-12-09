"""Permanent regression tests for all verified findings from pstack review (`3d26723..edf00d6`)."""

from __future__ import annotations

import io
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))

import act as hoi4_act_mod
import batch_helpers
import decision_feedback
import episode
import gen_protocol
import mcp_macros
import mcp_schemas
import mcp_server
import op_registry


class TestInterrogateFixes(unittest.TestCase):
    def test_wait_loop_preserves_non_resumable_interruption_and_honors_override(self):
        class FakeSess:
            def __init__(self):
                self.host = None
                self.pid = 42
                self.record = {"actions": 1}
                self.state = {
                    "snapshot": {
                        "world": {"incarnation": 1},
                        "action_revision": 10,
                        "capabilities": {"actions": {"allowed": ["time.wait", "events.dismiss_popup", "events.choose"]}},
                    },
                    "events": {
                        "dismiss_popup_available": True,
                        "events": [],
                        "popups": [{"id": 7, "kind": "info", "title": "Info", "can_accept": False}],
                    },
                    "focus": {"available": True, "current": 1, "candidates": []},
                    "politics": {"peace": {"pending": False}},
                    "interruption": {"code": "ATTENTION_REQUIRED", "reason_mask": 64, "territory_lost_province": 9999},
                }

        rt = mcp_server.Hoi4McpRuntime(existing_pids_fn=lambda: [])
        sess = FakeSess()
        dispatched = []
        rt._step_payload_once = lambda s, p: (dispatched.append(p["decision"]["operation"]), (None, [], None))[1]
        can_res, extra = rt._try_auto_resolve_wait_interruptions(sess, allow_flavor=True)
        self.assertFalse(can_res)
        self.assertEqual(extra, [])
        self.assertEqual(dispatched, [])
        self.assertEqual(sess.state["interruption"]["territory_lost_province"], 9999)

        # Runtime override of _is_pure_flavor_event must be honored
        sess.state["interruption"] = {"code": "EVENT_REQUIRED"}
        sess.state["events"] = {
            "dismiss_popup_available": False,
            "events": [{"id": 9, "requires_choice": True, "title": "Flavor", "options": [{"index": 0, "can_select": True, "effects_text": ""}]}],
            "popups": [],
        }
        rt._is_pure_flavor_event = lambda ev: (False, None)
        can_res2, _ = rt._try_auto_resolve_wait_interruptions(sess, allow_flavor=True)
        self.assertFalse(can_res2)
        self.assertEqual(dispatched, [])

    def test_fast_batch_zero_frontline_keeps_review_empty_tactical_skips_ipc_and_finalize_refreshes_map(self):
        cleared = []
        observed = []
        map_refreshes = []

        class FastSess:
            def __init__(self):
                self.identity = (1, 1)
                self.record = {"actions": 1}
                self.state = {"snapshot": {"world": {"incarnation": 1}, "action_revision": 5}}
                self.enforce_setup_alerts = False

            def limit_reason(self):
                return None

            def pin(self, f):
                return (1, 1)

            def _observe_fresh(self):
                observed.append(1)
                return {"world": {"incarnation": 1}, "action_revision": 5, "time": {"paused": True}}

            def _dispatch_one(self, turn, payload, dec, op, p, s, fresh):
                return {"operation": op}, {"code": "OK", "military": {"can_create": False, "options": []}}, 0, None

            def _finish_capture(self, tuples, fresh0, hrs, caches):
                self.state = {"snapshot": {"world": {"incarnation": 1}, "action_revision": 6}}

        rt = mcp_server.Hoi4McpRuntime(existing_pids_fn=lambda: [])
        rt.session = FastSess()
        rt._clear_territory_review = lambda s, tag: cleared.append(tag)
        rt._record_memory_transition = lambda a, b: None
        rt._refresh_map_if_available = lambda s: (map_refreshes.append(1), s.state.__setitem__("map", {"available": True}))
        rt._refresh_localization = lambda s: None

        res_fl = rt.execute_frontline_create_fast([0], 2, "JAP", set(), lambda *a: None, lambda *a: ())
        self.assertEqual([x["operation"] for x in res_fl["executed"]], ["military.frontline_options"])
        self.assertEqual(cleared, [])
        self.assertEqual(len(map_refreshes), 1)
        self.assertIn("map", rt.session.state)

        obs_before = len(observed)
        self.assertIsNone(rt.execute_tactical_strike_fast([]))
        self.assertEqual(len(observed), obs_before)

    def test_record_diag_never_crashes_finish_session_on_cp1252_and_resets_across_sessions(self):
        rt = mcp_server.Hoi4McpRuntime(existing_pids_fn=lambda: [])
        finished_called = []

        class S:
            state = {"snapshot": {"world": {"incarnation": 1}, "action_revision": 1}}
            record = {"actions": 0}

            def finish(self, *args, **kw):
                finished_called.append(args)
                return {"ok": True}

        rt.session = S()
        rt.last_native_failure = {"operation": "focus.select", "parameter": 99}
        rt.last_resynced_on_error = True
        cp1252_err = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
        with mock.patch.dict(os.environ, {"HOI4_MCP_DEBUG": "1"}, clear=False):
            with mock.patch.object(sys, "stderr", cp1252_err):
                with mock.patch.object(rt.memory, "save", side_effect=OSError("磁盘已满")):
                    rt.finish_session(reason="TEST")
        self.assertTrue(finished_called)
        self.assertIsNone(rt.session)
        self.assertIsNone(rt.last_native_failure)
        self.assertFalse(rt.last_resynced_on_error)

    def test_market_sell_amount_allowed_and_bounded(self):
        rt = mcp_server.Hoi4McpRuntime(existing_pids_fn=lambda: [])
        rt._precheck_raw_decision({"operation": "market.sell", "parameter": "infantry_equipment_0", "price": "high", "amount": 500})
        with self.assertRaisesRegex(ValueError, "MARKET_SELL_AMOUNT_OUT_OF_RANGE"):
            rt._precheck_raw_decision({"operation": "market.sell", "parameter": "infantry_equipment_0", "amount": 16777216})
        with self.assertRaisesRegex(ValueError, "MARKET_HELPERS_ONLY_FOR_MARKET_PURCHASE"):
            rt._precheck_raw_decision({"operation": "market.sell", "parameter": "infantry_equipment_0", "civs": 3})

    def test_protocol_ssot_strict_bools_and_market_batch_isolation(self):
        with self.assertRaisesRegex(ValueError, "PROTOCOL_SCHEMA_MUST_BE_1"):
            gen_protocol.validate_spec({"schema": True, "operations": [{"opcode": 1, "c_macro": "AA_X", "name": "a.b"}]})
        with self.assertRaisesRegex(ValueError, "NON_BOOL_FLAG"):
            gen_protocol.validate_spec({"schema": 1, "operations": [{"opcode": 1, "c_macro": "AA_X", "name": "a.b", "unit_op": "false"}]})
        with self.assertRaisesRegex(ValueError, "UNKNOWN_ROW_KEYS"):
            gen_protocol.validate_spec({"schema": 1, "operations": [{"opcode": 1, "c_macro": "AA_X", "name": "a.b", "typo_flag": True}]})
        with self.assertRaisesRegex(ValueError, "INVALID_OP_NAME"):
            gen_protocol.validate_spec({"schema": 1, "operations": [{"opcode": 1, "c_macro": "AA_X", "name": "."}]})

        self.assertIn("market.purchase", op_registry.REQUIRES_INITIAL_REVISION_OPERATIONS)
        self.assertIn("market.purchase", op_registry.TERMINAL_BATCH_OPERATIONS)
        self.assertIn("market.observe", op_registry.TERMINAL_BATCH_OPERATIONS)

        class FakeS:
            deadline = None
            record = {"actions": 0, "limits": {"actions": 100}}
            state = {"snapshot": {"world": {"incarnation": 1}, "action_revision": 10}}

        batch = [
            {"operation": "focus.select", "parameter": 1, "secondary": 0, "world": 1, "action_revision": 10, "reason": "a"},
            {"operation": "market.purchase", "parameter": 1, "secondary": 0, "world": 1, "action_revision": 10, "reason": "b"},
        ]
        with self.assertRaisesRegex(ValueError, "BATCH_SOLO_ONLY_OP"):
            batch_helpers.validate_batch_list(FakeS(), batch, 1, 10)

    def test_act_cli_target_routing_and_spec_flags(self):
        parser = hoi4_act_mod.build_cli_parser()
        # send_attache --target 5 --technology 0 must route primary=5, secondary=0 (SEND), NOT secondary=5!
        args_att = parser.parse_args(["--host", "H", "--pid", "1", "diplomacy.send_attache", "--target", "5", "--technology", "0"])
        p, s, _, _ = hoi4_act_mod.resolve_cli_act_call(args_att)
        self.assertEqual((p, s), (5, 0))
        # faction_action --target 5 --technology 2 must route primary=5, secondary=2, NOT primary=0, secondary=5!
        args_fac = parser.parse_args(["--host", "H", "--pid", "1", "diplomacy.faction_action", "--target", "5", "--technology", "2"])
        p2, s2, _, _ = hoi4_act_mod.resolve_cli_act_call(args_fac)
        self.assertEqual((p2, s2), (5, 2))
        # build_railway --provinces-json forwards provinces=[1, 2]
        with tempfile.TemporaryDirectory() as td:
            pj = Path(td) / "provs.json"
            pj.write_text("[101, 102]", encoding="utf-8")
            args_rail = parser.parse_args(["--host", "H", "--pid", "1", "construction.build_railway", "--hours", "1", "--provinces-json", str(pj)])
            _, _, _, extra = hoi4_act_mod.resolve_cli_act_call(args_rail)
            self.assertEqual(extra["provinces"], [101, 102])

    def test_peace_validation_rejects_staged_pass_overflow_unaffordable_and_missing_round(self):
        w = {"incarnation": 1}
        st = {
            "snapshot": {"mode": "singleplayer", "session": 1, "world": w, "action_revision": 10, "capabilities": {"actions": {"allowed": ["peace.pass", "peace.select_action"]}}},
            "politics": {
                "peace": {
                    "available": True,
                    "pending": True,
                    "complete": True,
                    "can_act": True,
                    "capability_catalog_version": 1,
                    "supported_actions": ["peace.pass", "peace.select_action"],
                    "context": {"session": 1, "world": w, "action_revision": 10},
                    "round": 1,
                    "score_available": 10,
                    "selected_count": 1,
                    "can_done": False,
                    "can_pass": True,
                    "staged_actions": [{"staged_index": 1, "can_stackables": True}],
                    "options": [{"option_index": 1, "selectable": True, "already_selected": False, "price": 9999}],
                }
            },
        }
        with self.assertRaisesRegex(ValueError, "PEACE_STEP_NOT_AVAILABLE"):
            episode.validate_decision(st, {"operation": "peace.pass", "parameter": 0, "secondary": 0, "world": 1, "action_revision": 10, "reason": "r"})
        with self.assertRaisesRegex(ValueError, "PEACE_OPTION_NOT_CURRENT_OR_ELIGIBLE"):
            episode.validate_decision(st, {"operation": "peace.select_action", "parameter": 0x100010001, "secondary": 1, "world": 1, "action_revision": 10, "reason": "r"})
        with self.assertRaisesRegex(ValueError, "PEACE_OPTION_NOT_CURRENT_OR_ELIGIBLE"):
            episode.validate_decision(st, {"operation": "peace.select_action", "parameter": 1, "secondary": 0, "world": 1, "action_revision": 10, "reason": "r"})
        st_nr = json.loads(json.dumps(st))
        del st_nr["politics"]["peace"]["round"]
        st_nr["politics"]["peace"]["selected_count"] = 0
        with self.assertRaisesRegex(ValueError, "PEACE_CURRENT_QUOTE_REQUIRED"):
            episode.validate_decision(st_nr, {"operation": "peace.pass", "parameter": 0, "secondary": 0, "world": 1, "action_revision": 10, "reason": "r"})

    def test_decision_feedback_moving_unit_guards_invalid_secondary_and_combat(self):
        st = {
            "military": {
                "units": [
                    {"id": "00000000000000a1", "destination": 200},
                    {"id": "00000000000000b2", "destination": 200, "combat": {"memberships": [{"battle": 1}]}},
                ],
                "armies": {"targets": [{"index": 1}]},
            }
        }
        fb_neg = decision_feedback.build_rejection_feedback(
            st, {"operation": "military.army_assign", "parameter": 0, "secondary": -5, "unit": "00000000000000a1"}, "ARMY_ASSIGN_UNIT_MOVING_CANCEL_FIRST"
        )
        self.assertEqual(fb_neg["fix"]["operation"], "military.cancel")
        fb_none = decision_feedback.build_rejection_feedback(
            st, {"operation": "military.army_assign", "parameter": 0, "secondary": True, "unit": None}, "ARMY_ASSIGN_UNIT_MOVING_CANCEL_FIRST"
        )
        self.assertNotIn("fix", fb_none)
        fb_cbt = decision_feedback.build_rejection_feedback(
            st, {"operation": "military.army_assign", "parameter": 0, "secondary": 1, "unit": "00000000000000b2"}, "ARMY_ASSIGN_UNIT_MOVING_CANCEL_FIRST"
        )
        self.assertNotIn("fix", fb_cbt)

    def test_garrison_ports_bool_parsing_and_clean_dry_run_envelope(self):
        class FakeRt:
            def __init__(self):
                self.session = mock.MagicMock()
                self.session.state = {
                    "snapshot": {"mode": "singleplayer", "world": {"incarnation": 1}, "action_revision": 10, "capabilities": {"actions": {"allowed": ["military.area_defense_create"]}}},
                    "military": {"armies": {"targets": [{"index": 2, "members": ["u1"], "orders": []}]}, "units": [{"id": "u1", "province": 999}], "war_context": {"at_war": True, "enemies": [2]}},
                    "map": {
                        "available": True,
                        "own_country_id": 1,
                        "provinces": [
                            {"id": 999, "s": 99, "c": 1, "o": 1, "port": False, "coast": False, "e": []},
                            {"id": 101, "s": 10, "c": 1, "o": 1, "port": True, "coast": True, "e": [[201, 0]]},
                            {"id": 201, "s": 20, "c": 2, "o": 2, "port": False, "coast": False, "e": [[101, 0]]},
                            {"id": 102, "s": 11, "c": 1, "o": 1, "port": True, "coast": True, "e": []},
                        ],
                    },
                }

        rt = FakeRt()
        with mock.patch("strategic_planner.active_frontline_state_ids", return_value=[10]):
            r_sf = mcp_macros.run_macro(rt, "garrison_unguarded_ports", params={"army_index": 2, "exclude_frontline_states": "false"}, dry_run=True)
            r_no = mcp_macros.run_macro(rt, "garrison_unguarded_ports", params={"army_index": 2, "exclude_frontline_states": None}, dry_run=True)
            r_bad = mcp_macros.run_macro(rt, "garrison_unguarded_ports", params={"army_index": 2, "exclude_frontline_states": "maybe"}, dry_run=True)
        self.assertEqual(r_sf["planned_steps"][0]["states"], [10, 11])
        self.assertEqual(r_no["planned_steps"][0]["states"], [11])
        self.assertEqual(r_no["excluded_contested_front_states"], [10])
        self.assertNotIn("excluded_contested_front_states", r_no["planned_steps"][0])
        self.assertFalse(r_bad["ok"])
        self.assertEqual(r_bad["error"], "INVALID_EXCLUDE_FRONTLINE_STATES_BOOL")

    def test_render_prompt_handles_whitespace_case_and_unhashable_name(self):
        _, m1 = mcp_schemas.render_prompt("opening_grand_strategy", {"country_tag": "   ", "goal": "   "})
        self.assertIn("for your country (goal: early core/claim", m1[0]["content"]["text"])
        _, m2 = mcp_schemas.render_prompt("wartime_frontline_audit", {"theater": "HOMELAND"})
        self.assertIn("theater_map:homeland", m2[0]["content"]["text"])
        with self.assertRaisesRegex(ValueError, "UNKNOWN_PROMPT"):
            mcp_schemas.render_prompt(["opening_grand_strategy"], {})

    def test_export_public_release_atomic_and_readonly_safe(self):
        if not (ROOT / "tools/export_public_release.py").is_file():
            self.skipTest("private exporter excluded in public release repo")
        import export_public_release as epr

        with tempfile.TemporaryDirectory(prefix="pstack_epr_test_") as td:
            dst = Path(td) / "pub"
            dst.mkdir()
            subprocess.check_call(["git", "init", "-b", "main"], cwd=str(dst), stdout=subprocess.DEVNULL)
            (dst / "LICENSE").write_text("VALID GPL3", encoding="utf-8")
            ro = dst / "readonly.txt"
            ro.write_text("keep", encoding="utf-8")
            subprocess.check_call(["git", "add", "-A"], cwd=str(dst), stdout=subprocess.DEVNULL)
            subprocess.check_call(["git", "commit", "-m", "init"], cwd=str(dst), stdout=subprocess.DEVNULL)
            os.chmod(ro, stat.S_IREAD)

            # Offline fetch failure must leave dst completely untouched (LICENSE still present, no leaked AGENTS.md)
            with mock.patch.object(epr, "_fetch_gpl3_text", side_effect=RuntimeError("OFFLINE")):
                with self.assertRaisesRegex(RuntimeError, "OFFLINE"):
                    epr.export_public_release(dst, init_git=True, overwrite=True)
            self.assertTrue((dst / "LICENSE").is_file())
            self.assertFalse((dst / "AGENTS.md").exists())

            # _clean_tracked_working_tree must cleanly remove read-only tracked files on Windows
            epr._clean_tracked_working_tree(dst)
            self.assertFalse(ro.exists())

    def test_standalone_repo_outside_game_dir_deploy_and_private_host_allowed(self):
        import deploy_real_game
        import private_host_scope

        with tempfile.TemporaryDirectory(prefix="hoi4_standalone_repo_") as td:
            troot = Path(td).resolve()
            game = troot / "games" / "Hearts of Iron IV"
            repo = troot / "workspace" / "HOI4-Agent"
            backup = troot / "backup"
            game.mkdir(parents=True)
            (repo / "build" / "Release").mkdir(parents=True)
            (repo / "bindings").mkdir(parents=True)
            (repo / "bridge_project.json").write_text('{"project":"HOI4-Agent-Bridge"}\n', encoding="utf-8")
            (game / "hoi4.exe").write_bytes(b"EXE")
            (game / "version_real.dll").write_bytes(b"SYS_VER_REAL")
            (repo / "build" / "Release" / "version.dll").write_bytes(b"PROXY_VER")
            (repo / "build" / "Release" / "hoi4mcpagent.dll").write_bytes(b"PLUGIN_DLL")
            (repo / "bindings" / "hoi4.symbols").write_text("schema=1\n", encoding="utf-8")

            dep = deploy_real_game.deploy_to_real_game(game, backup, repo)
            self.assertTrue(dep["deployed_matches_release"])
            real_host = repo / "test" / "reports" / "real_host"
            self.assertTrue(private_host_scope.private_host_allowed(real_host, repo))

            # Tampering bridge.cfg to point at another repo must fail closed
            other_repo = troot / "workspace" / "other"
            other_repo.mkdir(parents=True)
            cfg = game / "hoi4mcpagent" / "bridge.cfg"
            cfg.write_text(
                f"enabled=1\naction_root={other_repo}\nsession_dir={real_host}\nuserdir={troot}\n",
                encoding="utf-8",
            )
            self.assertFalse(private_host_scope.private_host_allowed(real_host, repo))


if __name__ == "__main__":
    unittest.main()

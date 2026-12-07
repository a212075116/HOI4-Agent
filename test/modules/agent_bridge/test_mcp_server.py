"""Offline unit tests for tools/mcp_server.py stdio framings, session lifecycle, and tool routing."""
from contextlib import redirect_stderr
import copy
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))

import mcp_server  # noqa: E402
from test_player_session_batch import make_playable_state  # noqa: E402


class _FakeSession:
    def __init__(self, host, pid, output, *, max_actions=None, max_hours=None, max_seconds=None, allow_campaign_load=False):
        if (max_hours is not None and max_hours > 120000) or (max_actions is not None and max_actions > 10000) or (max_seconds is not None and max_seconds > 86400):
            raise ValueError("INVALID_BUDGET")
        self.host = Path(host)
        self.pid = pid
        self.output = Path(tempfile.mkdtemp(prefix="hoi4_mcp_test_")) / Path(output).name
        self.deadline = None if max_seconds is None else 999999999.0
        self.allow_campaign_load = allow_campaign_load
        self.state = make_playable_state()
        self.state["snapshot"]["capabilities"] = {
            "actions": {"available": True, "allowed": ["research.start", "focus.select", "time.wait"]},
            "research": {"available": True, "start_available": True},
        }
        self.live_revision = 10
        self.refresh_count = 0
        self.last_stale_context = None
        self.fail_mid_batch = False
        self.record = {
            "limits": {"actions": max_actions, "hours": max_hours, "seconds": max_seconds},
            "actions": 0,
            "charged_hours": 0,
            "steps": [],
            "local_rejections": [],
        }
        self.finished_with = None

    def refresh_full(self):
        self.refresh_count += 1
        self.state["snapshot"]["action_revision"] = self.live_revision
        self.last_stale_context = None

    def step(self, payload):
        print("stdout_noise_should_go_to_stderr")
        self.last_stale_context = None
        if self.live_revision != self.state["snapshot"]["action_revision"]:
            self.last_stale_context = {
                "expected_world": 1,
                "actual_world": 1,
                "expected_action_revision": self.state["snapshot"]["action_revision"],
                "actual_action_revision": self.live_revision,
                "caught_local_rejection": {"reason": "DECISION_REVISION_MISMATCH"},
            }
            raise ValueError("OBSERVATION_STALE_NO_RESEND")
        self.record["actions"] += 1
        if "batch" in payload:
            for idx, d in enumerate(payload["batch"]):
                if self.fail_mid_batch and idx == 1:
                    self.live_revision += 1
                    raise ValueError("NATIVE_ACTION_NOT_CONFIRMED:MOCK_MID_BATCH_FAIL")
                self.record["steps"].append({"operation": d["operation"], "decision": d, "status": "completed"})
                self.live_revision += 1
                self.state["snapshot"]["action_revision"] = self.live_revision
            return None
        d = payload["decision"]
        if d.get("operation") == "time.wait" and d.get("parameter") == 719:
            self.record["steps"].append({"status": "locally_rejected", "reason": "WAIT_INTERVAL_UNSUPPORTED_BY_NATIVE_BUILD", "decision": d})
            self.record["local_rejections"].append({"reason": "WAIT_INTERVAL_UNSUPPORTED_BY_NATIVE_BUILD", "operation": "time.wait"})
            return None
        if d.get("operation") == "military.army_leader_options":
            self.state["army_leader_options"] = {"army_index": d.get("parameter"), "options": [{"leader_index": 2, "name": "Guderian"}]}
        self.record["steps"].append({"operation": d["operation"], "decision": d, "status": "completed"})
        self.live_revision += 1
        self.state["snapshot"]["action_revision"] = self.live_revision
        return None

    def finish(self, reason):
        self.finished_with = reason
        return {"reason": reason, "paused_confirmed": True, "actions": self.record["actions"]}


class McpServerTests(unittest.TestCase):
    def _runtime(self):
        self.closed_procs = []
        return mcp_server.Hoi4McpRuntime(
            session_cls=_FakeSession,
            existing_pids_fn=lambda: [],
            stage_host_fn=lambda paths, **kw: None,
            launch_fn=lambda paths, tag: type("Proc", (), {"pid": 7788})(),
            wait_ready_fn=lambda proc, timeout=120.0: {"capabilities": {"actions": {"available": True}}},
            close_proc_fn=lambda proc: (self.closed_procs.append(proc.pid) or True),
        )

    def test_stdio_jsonl_and_lsp_initialize_tools_lifecycle(self):
        rt = self._runtime()
        reqs = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "hoi4_attach_session", "arguments": {"host": "h", "pid": 42, "output_dir": "out"}},
            },
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "hoi4_act", "arguments": {"operation": "focus.select", "parameter": 401, "reason": "start"}},
            },
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {"name": "hoi4_inspect_domain", "arguments": {"domain": "military"}},
            },
            {
                "jsonrpc": "2.0",
                "id": 6,
                "method": "tools/call",
                "params": {"name": "hoi4_finish_session", "arguments": {"reason": "DONE"}},
            },
        ]
        raw_in = b"".join(json.dumps(r).encode("utf-8") + b"\n" for r in reqs)
        in_buf = io.BytesIO(raw_in)
        out_buf = io.BytesIO()
        mcp_server.serve_stdio(rt, in_buf, out_buf)
        lines = [json.loads(line) for line in out_buf.getvalue().decode("utf-8").splitlines() if line.strip()]
        self.assertEqual([x["id"] for x in lines], [1, 2, 3, 4, 5, 6])
        tool_names = [t["name"] for t in lines[1]["result"]["tools"]]
        self.assertIn("hoi4_launch_test_game", tool_names)
        self.assertIn("hoi4_act_batch", tool_names)
        attach_payload = json.loads(lines[2]["result"]["content"][0]["text"])
        self.assertEqual(attach_payload["action_revision"], 10)
        act_payload = json.loads(lines[3]["result"]["content"][0]["text"])
        self.assertEqual(act_payload["status"], "ok")
        self.assertEqual(act_payload["action_revision"], 11)
        inspect_payload = json.loads(lines[4]["result"]["content"][0]["text"])
        self.assertEqual(inspect_payload["domain"], "military")
        finish_payload = json.loads(lines[5]["result"]["content"][0]["text"])
        self.assertEqual(finish_payload["summary"]["reason"], "DONE")
        self.assertFalse(finish_payload["game_closed"])

    def test_lsp_content_length_framing_and_error_tool_result(self):
        rt = self._runtime()
        msg1 = json.dumps({"jsonrpc": "2.0", "id": 10, "method": "ping"}).encode("utf-8")
        msg2 = json.dumps({
            "jsonrpc": "2.0",
            "id": 11,
            "method": "tools/call",
            "params": {"name": "hoi4_observe_digest", "arguments": {}},
        }).encode("utf-8")
        raw = (
            f"Content-Length: {len(msg1)}\r\n\r\n".encode("ascii") + msg1 +
            f"Content-Length: {len(msg2)}\r\n\r\n".encode("ascii") + msg2
        )
        out_buf = io.BytesIO()
        mcp_server.serve_stdio(rt, io.BytesIO(raw), out_buf)
        raw_out = out_buf.getvalue()
        self.assertTrue(raw_out.startswith(b"Content-Length: "))
        # Parse both Content-Length replies
        stream = io.BytesIO(raw_out)
        r1, f1 = mcp_server._read_message(stream)
        r2, f2 = mcp_server._read_message(stream)
        self.assertEqual((f1, f2), ("lsp", "lsp"))
        self.assertEqual(r1["id"], 10)
        self.assertTrue(r2["result"]["isError"])
        self.assertIn("NO_ACTIVE_SESSION", r2["result"]["content"][0]["text"])

    def test_launch_test_game_and_close_game_lifecycle(self):
        rt = self._runtime()
        run_rel = Path("test/reports/mcp_unit_test_tmp_dir")
        run_abs = (ROOT / run_rel).resolve()
        if run_abs.exists():
            import shutil
            shutil.rmtree(run_abs)
        try:
            launched = rt.launch_test_game(str(run_rel), tag="ger", max_actions=20)
            self.assertEqual(launched["pid"], 7788)
            batch_res = rt.act_batch([
                {"operation": "focus.select", "parameter": 401, "reason": "f"},
                {"operation": "research.start", "parameter": 0, "secondary": 101, "reason": "r"},
            ])
            self.assertEqual(len(batch_res["dispatched"]), 2)
            fin = rt.finish_session(reason="UNIT_DONE", close_game=True)
            self.assertTrue(fin["game_closed"])
            self.assertEqual(self.closed_procs, [7788])
        finally:
            if run_abs.exists():
                import shutil
                shutil.rmtree(run_abs)

    def test_real_subprocess_stdio_roundtrip(self):
        import subprocess
        reqs = (
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}}) + "\n"
            + json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n"
            + json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}) + "\n"
        ).encode("utf-8")
        proc = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "mcp_server.py")],
            input=reqs,
            capture_output=True,
            timeout=15,
            check=True,
        )
        lines = [json.loads(line) for line in proc.stdout.decode("utf-8").splitlines() if line.strip()]
        self.assertEqual([x["id"] for x in lines], [1, 2])
        self.assertEqual(lines[0]["result"]["serverInfo"]["name"], "hoi4-agent-bridge")
        self.assertGreaterEqual(len(lines[1]["result"]["tools"]), 7)

    def test_attention_preset_and_tool_schema_discoverability(self):
        rt = self._runtime()
        list_rep = mcp_server.handle_rpc_request(rt, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        tools = {t["name"]: t for t in list_rep["result"]["tools"]}
        self.assertIn("SOLO-ONLY", tools["hoi4_act_batch"]["description"])
        self.assertIn("military.army_split_half", tools["hoi4_act_batch"]["description"])
        self.assertIn("decisions.select", tools["hoi4_act_batch"]["description"])
        self.assertIn("NEW TOTAL", tools["hoi4_act"]["description"])
        self.assertIn("full_refresh=true", tools["hoi4_observe_digest"]["description"])

        rt.attach_session("h", 42, "out")
        res = rt.act_single({"operation": "time.wait", "parameter": 24, "attention_preset": "combat_watch"})
        self.assertEqual(res["status"], "ok")
        last_dec = rt.session.record["steps"][-1]["decision"]
        self.assertEqual(last_dec["reason"], "mcp:time.wait")
        self.assertIn("units", last_dec["attention"])
        self.assertTrue(last_dec["attention"]["units"][0]["combat"])

        err_non_wait = mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": "hoi4_act", "arguments": {"operation": "focus.select", "parameter": 401, "attention_preset": "standard"}},
        })
        self.assertTrue(err_non_wait["result"]["isError"])
        self.assertIn("ATTENTION_PRESET_ONLY_FOR_TIME_WAIT", err_non_wait["result"]["content"][0]["text"])

    def test_stale_revision_diagnostic_and_full_refresh_recovery(self):
        rt = self._runtime()
        rt.attach_session("h", 42, "out", max_actions=50)
        # Simulate live game moving ahead without session capture.
        rt.session.live_revision = 26
        err_rep = mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0", "id": 10, "method": "tools/call",
            "params": {"name": "hoi4_act", "arguments": {"operation": "focus.select", "parameter": 401, "reason": "pick focus"}},
        })
        self.assertTrue(err_rep["result"]["isError"])
        err_obj = json.loads(err_rep["result"]["content"][0]["text"])
        self.assertEqual(err_obj["code"], "OBSERVATION_STALE_SNAPSHOT")
        self.assertEqual(err_obj["expected_action_revision"], 10)
        self.assertEqual(err_obj["actual_action_revision"], 26)
        self.assertEqual(err_obj["caught_local_rejection"]["reason"], "DECISION_REVISION_MISMATCH")
        self.assertEqual(err_obj["recovery_tool"], {"name": "hoi4_observe_digest", "arguments": {"full_refresh": True}})
        self.assertTrue(err_obj["auto_resynced"])
        self.assertEqual(err_obj["action_revision"], 26)
        self.assertEqual(rt.session.refresh_count, 1)

        # Now call hoi4_observe_digest(full_refresh=True): also works to inspect live state without resetting turn/budgets.
        obs_rep = mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0", "id": 11, "method": "tools/call",
            "params": {"name": "hoi4_observe_digest", "arguments": {"full_refresh": True}},
        })
        self.assertFalse(obs_rep["result"]["isError"])
        obs_obj = json.loads(obs_rep["result"]["content"][0]["text"])
        self.assertTrue(obs_obj["resynced"])
        self.assertEqual(obs_obj["action_revision"], 26)
        self.assertEqual(rt.session.refresh_count, 2)

        # Next action succeeds with the same session & remaining action budget.
        act_rep = rt.act_single({"operation": "focus.select", "parameter": 401, "reason": "after resync"})
        self.assertEqual(act_rep["status"], "ok")
        self.assertEqual(act_rep["action_revision"], 27)
        self.assertEqual(act_rep["remaining"]["actions"], 49)

    def test_mid_batch_error_resyncs_session_snapshot(self):
        rt = self._runtime()
        rt.attach_session("h", 42, "out")
        rt.session.fail_mid_batch = True
        err_rep = mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0", "id": 20, "method": "tools/call",
            "params": {
                "name": "hoi4_act_batch",
                "arguments": {
                    "decisions": [
                        {"operation": "focus.select", "parameter": 401, "reason": "step 0"},
                        {"operation": "research.start", "parameter": 0, "secondary": 101, "reason": "step 1 fail"},
                    ]
                },
            },
        })
        self.assertTrue(err_rep["result"]["isError"])
        err_obj = json.loads(err_rep["result"]["content"][0]["text"])
        self.assertTrue(err_obj["session_resynced"])
        self.assertEqual(err_obj["action_revision"], 12)
        self.assertEqual(rt.session.refresh_count, 1)

    def test_compact_receipts_and_auto_sequenced_batch_chunks(self):
        rt = self._runtime()
        rt.attach_session("h", 42, "out")
        rt.read_briefing("summary")
        # 1) Compact single-action receipt omits digest, stays under 1.5 KB, and exposes cached_options on *_options ops.
        opt_res = rt.act_single({"operation": "military.army_leader_options", "parameter": 1})
        self.assertNotIn("digest", opt_res)
        self.assertIn("army_leader_options", opt_res.get("cached_options", {}))
        self.assertLess(len(json.dumps(opt_res, ensure_ascii=False, separators=(",", ":"))), 1500)

        # Explicit return_mode='digest' still returns digest when requested.
        dig_res = rt.act_single({"operation": "focus.select", "parameter": 401, "return_mode": "digest"})
        self.assertIn("digest", dig_res)

        # 2) Multi-chunk auto-sequencing in act_batch across normal + TERMINAL + SOLO + options chain + early stop on rejection.
        seq_res = rt.act_batch([
            {"operation": "focus.select", "parameter": 401},
            {"operation": "research.start", "parameter": 0, "secondary": 101},
            {"operation": "military.army_create_all", "parameter": 0},
            {"operation": "military.army_leader_options", "parameter": 1},
            {"operation": "military.army_leader_assign", "parameter": 1, "secondary": 2},
            {"operation": "military.army_split_half", "parameter": 1},
            {"operation": "time.wait", "parameter": 719},  # locally rejected
            {"operation": "focus.select", "parameter": 402},  # must be skipped!
        ])
        self.assertEqual(seq_res["status"], "rejected")
        self.assertEqual(seq_res["chunks_executed"], 5)
        self.assertEqual(seq_res["skipped_remaining"], 1)
        self.assertEqual(len(seq_res["dispatched"]), 7)
        self.assertEqual(seq_res["dispatched"][-1]["status"], "locally_rejected")
        self.assertLess(len(json.dumps(seq_res, ensure_ascii=False, separators=(",", ":"))), 1600)

        # 3) If session.finish raises because host exited early, finish_session still clears active session cleanly.
        def _dead_finish(_reason):
            raise RuntimeError("HOST_EXITED")
        rt.session.finish = _dead_finish
        fin_dead = rt.finish_session(reason="CLEANUP_DEAD", close_game=True)
        self.assertTrue(fin_dead["summary"]["host_already_exited"])
        self.assertIsNone(rt.session)

    def test_launch_test_game_resolves_relative_run_dir_from_foreign_cwd(self):
        import os
        rt = self._runtime()
        run_rel = "test/reports/mcp_foreign_cwd_tmp"
        run_abs = (ROOT / run_rel).resolve()
        if run_abs.exists():
            import shutil
            shutil.rmtree(run_abs)
        old_cwd = os.getcwd()
        try:
            os.chdir(tempfile.gettempdir())
            launched = rt.launch_test_game(run_rel, tag="GER", max_actions=10)
            self.assertEqual(launched["pid"], 7788)
            rt.finish_session(reason="FOREIGN_CWD_OK", close_game=True)
        finally:
            os.chdir(old_cwd)
            if run_abs.exists():
                import shutil
                shutil.rmtree(run_abs)

    def test_plan_dual_cadence_and_zero_action_cost(self):
        rt = self._runtime()
        attached = rt.attach_session("h", 42, "out", max_actions=800, max_hours=60000, guard_mode="guided")
        self.assertEqual(attached["guard_mode"], "guided")
        self.assertIn("opening_global_plan", attached["digest"]["alerts"]["strategic_plan_due"])
        self.assertEqual(attached["remaining"]["game_hours"], 60000)

        # Scheduled reviews require reading the full half-month briefing first.
        blocked = mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0", "id": 49, "method": "tools/call",
            "params": {"name": "hoi4_plan", "arguments": {"overall_strategy": "too early"}},
        })
        self.assertTrue(blocked["result"]["isError"])
        self.assertIn("FULL_BRIEFING_REQUIRED_BEFORE_PLAN_REVIEW", blocked["result"]["content"][0]["text"])
        brief_rep = mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0", "id": 48, "method": "tools/call",
            "params": {"name": "hoi4_briefing", "arguments": {"section": "all"}},
        })
        self.assertFalse(brief_rep["result"]["isError"])

        upd_rep = mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0",
            "id": 50,
            "method": "tools/call",
            "params": {
                "name": "hoi4_plan",
                "arguments": {
                    "overall_strategy": "Build civs until 1938, then mil buildup for Danzig",
                    "focus_roadmap": ["GER_the_four_year_plan", "GER_autarky_efforts"],
                    "research_priorities": ["basic_machine_tools", "electronic_mechanical_engineering"],
                    "custom_interval_days": 60,
                },
            },
        })
        self.assertFalse(upd_rep["result"]["isError"])
        upd_obj = json.loads(upd_rep["result"]["content"][0]["text"])
        self.assertEqual(rt.session.record["actions"], 0)
        self.assertEqual(upd_obj["schedules"]["due"], [])
        self.assertEqual(upd_obj["schedules"]["semi_annual_due_in_days"], 180.0)
        self.assertEqual(upd_obj["schedules"]["custom_due_in_days"], 60.0)

        # Advance simulated clock by 65 days: custom cadence fires while 180d semi-annual has 115d left.
        rt.session.state["snapshot"]["state"]["date"]["raw"] += 65 * 24
        obs = rt.observe_digest()
        self.assertEqual(obs["digest"]["alerts"]["strategic_plan_due"], ["custom_cadence_plan"])

        # Interim custom review resets custom timer WITHOUT resetting the 180-day semi-annual schedule!
        rt.read_briefing("all")
        cust_upd = rt.manage_plan(overall_strategy="Interim check ok", review_scope="custom")
        self.assertEqual(cust_upd["schedules"]["due"], [])
        self.assertEqual(cust_upd["schedules"]["custom_due_in_days"], 60.0)
        self.assertEqual(cust_upd["schedules"]["semi_annual_due_in_days"], 115.0)

    def test_wait_noop_blocked_popup_coalescing_and_hour_budget_error(self):
        rt = self._runtime()
        rt.attach_session("h", 42, "out", max_hours=100)
        rt.session.state["events"] = {
            "available": True,
            "pending_count": 0,
            "events": [],
            "popups": [
                {"id": 9001, "kind": "CDiploPopup", "title": "War Declared"},
                {"id": 9001, "kind": "CDiploPopup", "title": "War Declared"},
            ],
        }
        rt.session.state["interruption"] = {"code": "EVENT_REQUIRED", "reason_mask": 4, "requested_hours": 24, "observed_hours": 0}
        orig_step = rt.session.step

        def _zero_hour_step(payload):
            if "decision" in payload and payload["decision"].get("operation") == "time.wait":
                d = payload["decision"]
                raw_now = rt.session.state["snapshot"]["state"]["date"]["raw"]
                rt.session.record["actions"] += 1
                rt.session.record["steps"].append({
                    "operation": "time.wait",
                    "decision": d,
                    "status": "observed",
                    "before_raw": raw_now,
                    "after_raw": raw_now,
                })
                return None
            if "decision" in payload and payload["decision"].get("operation") == "time.advance":
                raise ValueError("GAME_HOUR_BUDGET_EXCEEDED")
            return orig_step(payload)

        rt.session.step = _zero_hour_step
        wait_res = rt.act_single({"operation": "time.wait", "parameter": 24})
        self.assertEqual(wait_res["status"], "noop_blocked")
        self.assertEqual(wait_res["dispatched"][0]["advanced_hours"], 0)
        self.assertEqual(wait_res["blocked_by"]["open_popup_ids"], [9001])
        self.assertTrue(wait_res["blocked_by"]["unblock_hints"])

        # Duplicate dismiss_popup IDs in one batch are coalesced into a single native action.
        batch_res = rt.act_batch([
            {"operation": "events.dismiss_popup", "parameter": 9001},
            {"operation": "events.dismiss_popup", "parameter": 9001},
        ])
        self.assertEqual(batch_res["coalesced_popups"], 1)
        self.assertEqual(len(batch_res["dispatched"]), 1)
        self.assertEqual(batch_res.get("skipped_remaining", 0), 0)

        # GAME_HOUR_BUDGET_EXCEEDED surfaces exact allowed_hours in MCP error JSON.
        rt.session.record["charged_hours"] = 72
        err_rep = mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0",
            "id": 60,
            "method": "tools/call",
            "params": {"name": "hoi4_act", "arguments": {"operation": "time.advance", "parameter": 48}},
        })
        self.assertTrue(err_rep["result"]["isError"])
        err_obj = json.loads(err_rep["result"]["content"][0]["text"])
        self.assertEqual(err_obj["code"], "GAME_HOUR_BUDGET_EXCEEDED")
        self.assertEqual(err_obj["allowed_hours"], 28)

    def test_player_session_refresh_full_preserves_matching_cached_options(self):
        import player_session as ps
        from unittest import mock

        s0 = make_playable_state()
        s1_same_rev = make_playable_state()
        s2_next_rev = make_playable_state()
        s2_next_rev["snapshot"]["action_revision"] = s0["snapshot"]["action_revision"] + 1
        captures = [s0, s1_same_rev, s2_next_rev]

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "ps_out"
            with mock.patch.object(ps, "capture", side_effect=captures):
                sess = ps.PlayerSession("h", 42, out_dir, max_actions=2000, max_hours=80000)
                sess.state["frontline_options"] = {"army_index": 1, "options": [{"index": 1}]}
                sess.refresh_full()
                self.assertIn("frontline_options", sess.state)
                sess.refresh_full()
                self.assertNotIn("frontline_options", sess.state)

    def test_expanded_plan_pillars_justify_eta_receipt_and_capitulation_stop(self):
        rt = self._runtime()
        rt.attach_session("h", 42, "out")
        rt.read_briefing("all")
        upd = rt.manage_plan(
            overall_strategy="Civs then Danzig",
            focus_roadmap=["GER_the_four_year_plan"],
            research_priorities=["basic_machine_tools"],
            pp_spending_plan="War Economy -> Schacht -> Krupp -> keep 50 PP reserve",
            doctrine_and_template_plan="Mobile Warfare + 9/1 infantry",
            industrial_plan="Civs until 1938",
            military_and_frontline_plan="2 armies on distinct Polish border sections",
            diplomacy_and_war_plan="Justify POL Danzig in 1937",
        )
        self.assertEqual(upd["plan"]["current_plan"]["pp_spending_plan"], "War Economy -> Schacht -> Krupp -> keep 50 PP reserve")
        obs = rt.observe_digest()
        self.assertNotIn("missing_pillars", obs["digest"]["meta"]["strategic_plan"])

        # Simulate diplomacy.justify_state populating active justification and returning ETA on receipt + diff.
        rt.session.state["politics"]["diplomacy"] = {
            "available": True,
            "targets": [{"country_id": 10, "tag": "POL", "at_war": False}, {"country_id": 12, "tag": "LIT", "at_war": False}],
            "war_justification": {"progress_observation": {"active": [], "finished_instances": []}},
        }
        orig_step = rt.session.step

        def _custom_step(payload):
            d = payload["decision"]
            if d["operation"] == "diplomacy.justify_state":
                rt.session.state["politics"]["diplomacy"]["war_justification"]["progress_observation"]["active"] = [{
                    "target_country_id": 10,
                    "states": [85],
                    "progress_raw": 0,
                    "required_work_raw": 240000,
                    "daily_rate_raw": 1000,
                }]
            elif d["operation"] == "military.offensive_options":
                rt.session.state["military"]["war_context"] = {"at_war": True}
                rt.session.state["politics"]["diplomacy"]["targets"][0]["at_war"] = True
                rt.session.state["offensive_options"] = {
                    "army_index": 1,
                    "options": [{"index": 1, "province": 3288, "controller": 12, "at_war_with_controller": False, "public_context": {"state_name": "Klaipeda"}}],
                }
            elif d["operation"] == "time.wait" and d["parameter"] == 48:
                rt.session.state["military"]["war_context"] = {"at_war": False}
                rt.session.state["politics"]["diplomacy"]["targets"][0]["at_war"] = False
                rt.session.state["military"]["units"] = []
            return orig_step(payload)

        rt.session.step = _custom_step
        j_res = rt.act_single({"operation": "diplomacy.justify_state", "parameter": 10, "secondary": 85})
        self.assertEqual(j_res["dispatched"][0]["target_tag"], "POL")
        self.assertEqual(j_res["dispatched"][0]["estimated_days"], 240.0)
        self.assertEqual(j_res["dispatched"][0]["estimated_completion_date"], "1936-09-01")
        self.assertEqual(j_res["diff"]["justifications_started"][0]["estimated_days"], 240.0)

        off_res = rt.act_single({"operation": "military.offensive_options", "parameter": 1})
        off_opt = off_res["cached_options"]["offensive_options"]
        self.assertEqual(off_opt["valid_wartime_targets"], 0)
        self.assertEqual(off_opt["warning"], "NO_TARGET_ON_CONTROLLER_AT_WAR")
        self.assertEqual(off_opt["options"][0]["controller_tag"], "LIT")

        cap_res = rt.act_single({"operation": "time.wait", "parameter": 48})
        self.assertEqual(cap_res["status"], "stopped")
        self.assertEqual(cap_res["stop_code"], "CAPITULATED")
        self.assertEqual(cap_res["alerts"]["country_capitulated"]["code"], "CAPITULATED")

    def test_attach_session_real_host_auto_pid_and_errors(self):
        with tempfile.TemporaryDirectory(prefix="hoi4_real_host_test_") as tmp:
            rh = Path(tmp) / "real_host"
            (rh / "reports").mkdir(parents=True)
            (rh / "userdir.txt").write_text(str(Path(tmp) / "fake_user") + "\n", encoding="utf-8")
            (rh / "real_host.json").write_text('{"exe":"hoi4.exe","mode":"real_game"}', encoding="utf-8")

            rt = mcp_server.Hoi4McpRuntime(
                session_cls=_FakeSession,
                existing_pids_fn=lambda: [9999],
                real_host_dir=rh,
            )
            rpc = mcp_server.handle_rpc_request(
                rt,
                {"jsonrpc": "2.0", "id": 10, "method": "tools/call", "params": {"name": "hoi4_attach_session", "arguments": {}}},
            )
            self.assertFalse(rpc["result"]["isError"])
            payload = json.loads(rpc["result"]["content"][0]["text"])
            self.assertEqual(payload["pid"], 9999)
            self.assertEqual(Path(payload["host"]).resolve(), rh.resolve())
            self.assertEqual(payload["remaining"], {"actions": None, "game_hours": None, "wall_seconds": None})

            rt_none = mcp_server.Hoi4McpRuntime(session_cls=_FakeSession, existing_pids_fn=lambda: [], real_host_dir=rh)
            with self.assertRaises(RuntimeError) as e_none:
                rt_none.attach_session()
            self.assertIn("NO_RUNNING_HOI4_PROCESS_FOUND", str(e_none.exception))

            rt_multi = mcp_server.Hoi4McpRuntime(session_cls=_FakeSession, existing_pids_fn=lambda: [11, 22], real_host_dir=rh)
            with self.assertRaises(RuntimeError) as e_multi:
                rt_multi.attach_session()
            self.assertIn("MULTIPLE_HOI4_PROCESSES_FOUND", str(e_multi.exception))

    def test_finish_session_close_returns_false_retains_spawned_proc_and_reports_error(self):
        attempts = []
        proc = type("Proc", (), {"pid": 8801})()
        rt = mcp_server.Hoi4McpRuntime(
            session_cls=_FakeSession,
            existing_pids_fn=lambda: [],
            stage_host_fn=lambda paths, **kw: None,
            launch_fn=lambda paths, tag: proc,
            wait_ready_fn=lambda p, timeout=120.0: {"capabilities": {"actions": {"available": True}}},
            close_proc_fn=lambda p: (attempts.append(p.pid) and False) or False,
        )
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "test/reports/run_false"
            with mock.patch.multiple(mcp_server, ROOT=Path(tmp)), mock.patch.multiple(mcp_server.watch_llm_play, ROOT=Path(tmp)):
                rt.launch_test_game(str(run_dir), tag="GER")
        fin = rt.finish_session(reason="TIMEOUT_FALSE", close_game=True)
        self.assertFalse(fin["game_closed"])
        self.assertIn("CLOSE_PROCESS_RETURNED_FALSE", fin["close_error"])
        self.assertEqual(fin["summary"]["close_error"], fin["close_error"])
        self.assertIsNone(rt.session)
        self.assertIs(rt.spawned_proc, proc)
        self.assertEqual(attempts, [8801])

    def test_finish_session_close_exception_retains_spawned_proc_and_records_close_error(self):
        import subprocess
        proc = type("Proc", (), {"pid": 8802})()

        def _raising_close(_p):
            raise subprocess.TimeoutExpired("hoi4.exe", 45.0)

        rt = mcp_server.Hoi4McpRuntime(
            session_cls=_FakeSession,
            existing_pids_fn=lambda: [],
            stage_host_fn=lambda paths, **kw: None,
            launch_fn=lambda paths, tag: proc,
            wait_ready_fn=lambda p, timeout=120.0: {"capabilities": {"actions": {"available": True}}},
            close_proc_fn=_raising_close,
        )
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "test/reports/run_exc"
            with mock.patch.multiple(mcp_server, ROOT=Path(tmp)), mock.patch.multiple(mcp_server.watch_llm_play, ROOT=Path(tmp)):
                rt.launch_test_game(str(run_dir), tag="GER")
        fin = rt.finish_session(reason="CLOSE_TIMEOUT", close_game=True)
        self.assertFalse(fin["game_closed"])
        self.assertIn("TimeoutExpired", fin["close_error"])
        self.assertEqual(fin["summary"]["close_error"], fin["close_error"])
        self.assertIsNone(rt.session)
        self.assertIs(rt.spawned_proc, proc)

    def test_finish_session_second_call_retries_and_closes_spawned_proc(self):
        proc = type("Proc", (), {"pid": 8803})()
        outcomes = [False, True]
        calls = []

        def _flaky_close(p):
            calls.append(p.pid)
            return outcomes.pop(0)

        rt = mcp_server.Hoi4McpRuntime(
            session_cls=_FakeSession,
            existing_pids_fn=lambda: [],
            stage_host_fn=lambda paths, **kw: None,
            launch_fn=lambda paths, tag: proc,
            wait_ready_fn=lambda p, timeout=120.0: {"capabilities": {"actions": {"available": True}}},
            close_proc_fn=_flaky_close,
        )
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "test/reports/run_retry"
            with mock.patch.multiple(mcp_server, ROOT=Path(tmp)), mock.patch.multiple(mcp_server.watch_llm_play, ROOT=Path(tmp)):
                rt.launch_test_game(str(run_dir), tag="GER")

        first = rt.finish_session(reason="FIRST_TRY", close_game=True)
        self.assertFalse(first["game_closed"])
        self.assertIsNone(rt.session)
        self.assertIs(rt.spawned_proc, proc)

        # Without close_game=True while no active session, still requires active session.
        with self.assertRaisesRegex(ValueError, "NO_ACTIVE_SESSION"):
            rt.finish_session(reason="NO_CLOSE", close_game=False)

        # Second call with close_game=True retries closing the retained spawned_proc and succeeds.
        second = rt.finish_session(reason="RETRY_CLOSE", close_game=True)
        self.assertTrue(second["game_closed"])
        self.assertNotIn("close_error", second)
        self.assertIsNone(rt.spawned_proc)
        self.assertEqual(calls, [8803, 8803])

        # Once spawned_proc is closed and cleared, a subsequent call raises NO_ACTIVE_SESSION.
        with self.assertRaisesRegex(ValueError, "NO_ACTIVE_SESSION"):
            rt.finish_session(reason="THIRD_TRY", close_game=True)

    def test_cross_session_ownership_does_not_close_spawned_a_from_attached_b(self):
        proc_a = type("ProcA", (), {"pid": 8811, "poll": staticmethod(lambda: None)})()
        closed_pids = []
        rt = mcp_server.Hoi4McpRuntime(
            session_cls=_FakeSession,
            existing_pids_fn=lambda: [],
            stage_host_fn=lambda paths, **kw: None,
            launch_fn=lambda paths, tag: proc_a,
            wait_ready_fn=lambda p, timeout=120.0: {"capabilities": {"actions": {"available": True}}},
            close_proc_fn=lambda p: (closed_pids.append(p.pid) or True),
        )
        ctime_map = {8811: 1001, 9913: 2002}
        with mock.patch.object(mcp_server, "_process_creation_time", side_effect=lambda pid: ctime_map.get(pid)):
            with tempfile.TemporaryDirectory() as tmp:
                run_dir = Path(tmp) / "test/reports/run_cross_ab"
                with mock.patch.multiple(mcp_server, ROOT=Path(tmp)), mock.patch.multiple(mcp_server.watch_llm_play, ROOT=Path(tmp)):
                    launched = rt.launch_test_game(str(run_dir), tag="GER")
            self.assertEqual(launched["pid"], 8811)
            self.assertEqual(rt._spawned_pid, 8811)
            self.assertEqual(rt._spawned_ctime, 1001)

            fin_a_keep = rt.finish_session(reason="KEEP_A", close_game=False)
            self.assertFalse(fin_a_keep["game_closed"])
            self.assertIsNone(fin_a_keep["closed_pid"])
            self.assertIs(rt.spawned_proc, proc_a)
            self.assertEqual(closed_pids, [])

            # Attach session B and call finish_session(close_game=True) on B: must NOT close A!
            attached_b = rt.attach_session("host_b", 9913, "out_b")
            self.assertEqual(attached_b["pid"], 9913)
            fin_b = rt.finish_session(reason="DONE_B", close_game=True)
            self.assertEqual(fin_b["summary"]["reason"], "DONE_B")
            self.assertFalse(fin_b["game_closed"])
            self.assertIsNone(fin_b["closed_pid"])
            self.assertEqual(fin_b["close_skipped_reason"], "ATTACHED_SESSION_NOT_SPAWNED_BY_SERVER")
            self.assertEqual(closed_pids, [])
            self.assertIs(rt.spawned_proc, proc_a)

            # Even if another attached session B dies (host_gone), A's spawned_proc must remain intact.
            rt.attach_session("host_b2", 9913, "out_b2")
            ctime_map[9913] = 3003  # simulate B exited/replaced while A is still running
            fin_b_gone = rt.finish_session(reason="B_GONE", close_game=True)
            self.assertTrue(fin_b_gone["summary"]["host_already_exited"])
            self.assertFalse(fin_b_gone["game_closed"])
            self.assertIsNone(fin_b_gone["closed_pid"])
            self.assertIs(rt.spawned_proc, proc_a)
            self.assertEqual(closed_pids, [])

            # PID reuse guard: even if B reused A's PID with a different creation time, do NOT close A.
            ctime_map[8811] = 4004
            rt.attach_session("host_reused", 8811, "out_reused")
            fin_reused = rt.finish_session(reason="REUSED_PID", close_game=True)
            self.assertFalse(fin_reused["game_closed"])
            self.assertIsNone(fin_reused["closed_pid"])
            self.assertEqual(fin_reused["close_skipped_reason"], "ATTACHED_SESSION_NOT_SPAWNED_BY_SERVER")
            self.assertEqual(closed_pids, [])
            self.assertIs(rt.spawned_proc, proc_a)

            # Finally explicitly finish/retry closing A.
            fin_a_close = rt.finish_session(reason="CLOSE_A_EXPLICIT", close_game=True)
            self.assertTrue(fin_a_close["game_closed"])
            self.assertEqual(fin_a_close["closed_pid"], 8811)
            self.assertEqual(fin_a_close["summary"]["closed_pid"], 8811)
            self.assertEqual(closed_pids, [8811])
            self.assertIsNone(rt.spawned_proc)
            self.assertIsNone(rt._spawned_pid)
            self.assertIsNone(rt._spawned_ctime)

    def test_host_alive_uses_live_spawned_handle_when_ctime_lookup_fails(self):
        poll_state = {"code": None}
        proc_a = type("ProcLive", (), {"pid": 8815, "poll": staticmethod(lambda: poll_state["code"])})()
        rt = mcp_server.Hoi4McpRuntime(
            session_cls=_FakeSession,
            existing_pids_fn=lambda: [],
            stage_host_fn=lambda paths, **kw: None,
            launch_fn=lambda paths, tag: proc_a,
            wait_ready_fn=lambda p, timeout=120.0: {"capabilities": {"actions": {"available": True}}},
            close_proc_fn=lambda p: True,
        )
        ctime_val = {"v": 5555}
        with mock.patch.object(mcp_server, "_process_creation_time", side_effect=lambda _pid: ctime_val["v"]):
            with tempfile.TemporaryDirectory() as tmp:
                run_dir = Path(tmp) / "test/reports/run_ctime_fail"
                with mock.patch.multiple(mcp_server, ROOT=Path(tmp)), mock.patch.multiple(mcp_server.watch_llm_play, ROOT=Path(tmp)):
                    rt.launch_test_game(str(run_dir), tag="GER")
            self.assertEqual(rt._pid_ctime, 5555)

            # Transient ctime lookup failure while spawned_proc.poll() is None: must NOT misclassify as host_gone!
            ctime_val["v"] = None
            self.assertTrue(rt._host_alive())
            obs = rt.observe_digest()
            self.assertTrue(obs["pid_alive"])

            fin_keep = rt.finish_session(reason="STILL_ALIVE", close_game=False)
            self.assertNotIn("host_already_exited", fin_keep["summary"])
            self.assertTrue(fin_keep["summary"]["paused_confirmed"])
            self.assertIs(rt.spawned_proc, proc_a)

            # When poll() reports process exit, _host_alive() becomes False and host_gone reclaims spawned_proc.
            rt.attach_session("h_re", 8815, "out_re")
            poll_state["code"] = 0
            self.assertFalse(rt._host_alive())
            fin_gone = rt.finish_session(reason="ACTUALLY_EXITED", close_game=False)
            self.assertTrue(fin_gone["summary"]["host_already_exited"])
            self.assertFalse(fin_gone["game_closed"])
            self.assertIsNone(rt.spawned_proc)
            self.assertIsNone(rt._spawned_pid)
            self.assertIsNone(rt._spawned_ctime)

    def test_close_on_eof_surfaces_close_failures_and_exceptions_to_stderr(self):
        # 1) close_proc_fn returns False -> stderr logs pid & close_error, returns ok=False, retains spawned_proc.
        proc_false = type("ProcFalse", (), {"pid": 8817, "poll": staticmethod(lambda: None)})()
        rt_false = mcp_server.Hoi4McpRuntime(
            session_cls=_FakeSession,
            existing_pids_fn=lambda: [],
            stage_host_fn=lambda paths, **kw: None,
            launch_fn=lambda paths, tag: proc_false,
            wait_ready_fn=lambda p, timeout=120.0: {"capabilities": {"actions": {"available": True}}},
            close_proc_fn=lambda p: False,
        )
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "test/reports/run_eof_false"
            with mock.patch.multiple(mcp_server, ROOT=Path(tmp)), mock.patch.multiple(mcp_server.watch_llm_play, ROOT=Path(tmp)):
                rt_false.launch_test_game(str(run_dir), tag="GER")
        err_buf_false = io.StringIO()
        with redirect_stderr(err_buf_false):
            res_false = rt_false.close_on_eof(close_game=True)
        stderr_false = err_buf_false.getvalue()
        self.assertFalse(res_false["ok"])
        self.assertFalse(res_false["game_closed"])
        self.assertIsNone(res_false["closed_pid"])
        self.assertEqual(res_false["pid"], 8817)
        self.assertIn("CLOSE_PROCESS_RETURNED_FALSE", res_false["close_error"])
        self.assertIn("8817", stderr_false)
        self.assertIn("CLOSE_PROCESS_RETURNED_FALSE", stderr_false)
        self.assertIs(rt_false.spawned_proc, proc_false)

        # 2) close_proc_fn raises -> stderr logs pid & exception, returns ok=False, retains spawned_proc.
        proc_exc = type("ProcExc", (), {"pid": 8819, "poll": staticmethod(lambda: None)})()
        rt_exc = mcp_server.Hoi4McpRuntime(
            session_cls=_FakeSession,
            existing_pids_fn=lambda: [],
            stage_host_fn=lambda paths, **kw: None,
            launch_fn=lambda paths, tag: proc_exc,
            wait_ready_fn=lambda p, timeout=120.0: {"capabilities": {"actions": {"available": True}}},
            close_proc_fn=mock.Mock(side_effect=RuntimeError("WM_CLOSE_DENIED")),
        )
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "test/reports/run_eof_exc"
            with mock.patch.multiple(mcp_server, ROOT=Path(tmp)), mock.patch.multiple(mcp_server.watch_llm_play, ROOT=Path(tmp)):
                rt_exc.launch_test_game(str(run_dir), tag="GER")
        err_buf_exc = io.StringIO()
        with redirect_stderr(err_buf_exc):
            res_exc = rt_exc.close_on_eof(close_game=True)
        stderr_exc = err_buf_exc.getvalue()
        self.assertFalse(res_exc["ok"])
        self.assertFalse(res_exc["game_closed"])
        self.assertEqual(res_exc["pid"], 8819)
        self.assertIn("WM_CLOSE_DENIED", res_exc["close_error"])
        self.assertIn("8819", stderr_exc)
        self.assertIn("WM_CLOSE_DENIED", stderr_exc)
        self.assertIs(rt_exc.spawned_proc, proc_exc)

        # 3) finish_session itself raises -> stderr logs pid & exception, returns ok=False, retains spawned_proc.
        err_buf_fin = io.StringIO()
        with mock.patch.object(rt_exc, "finish_session", side_effect=OSError("SESSION_PERSIST_IO_ERR")):
            with redirect_stderr(err_buf_fin):
                res_fin_exc = rt_exc.close_on_eof(close_game=True)
        stderr_fin = err_buf_fin.getvalue()
        self.assertFalse(res_fin_exc["ok"])
        self.assertFalse(res_fin_exc["game_closed"])
        self.assertEqual(res_fin_exc["pid"], 8819)
        self.assertIn("SESSION_PERSIST_IO_ERR", res_fin_exc["close_error"])
        self.assertIn("8819", stderr_fin)
        self.assertIn("SESSION_PERSIST_IO_ERR", stderr_fin)
        self.assertIs(rt_exc.spawned_proc, proc_exc)

    def test_eof_close_on_exit_reclaims_spawned_a_while_attached_to_b_and_nonzero_on_failure(self):
        """Under --close-on-exit EOF: finish attached B (never close B), then reclaim own A; non-zero exit if A stays alive."""
        proc_a = mock.Mock(pid=9101)
        proc_a.poll.return_value = None
        closed_targets = []

        def fake_close_ok(proc):
            closed_targets.append(proc.pid)
            proc.poll.return_value = 0
            return True

        rt = mcp_server.Hoi4McpRuntime(
            session_cls=_FakeSession,
            stage_host_fn=lambda paths, **kw: None,
            launch_fn=lambda paths, tag: proc_a,
            wait_ready_fn=lambda proc, timeout=120.0: None,
            close_proc_fn=fake_close_ok,
            existing_pids_fn=lambda: [],
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run_a = root / "test/reports/run_eof_ab_a"
            host_b = root / "test/reports/run_eof_ab_b/host"
            host_b.mkdir(parents=True)
            out_b = root / "test/reports/run_eof_ab_b/out"
            with mock.patch.multiple(mcp_server, ROOT=root), \
                    mock.patch.multiple(mcp_server.watch_llm_play, ROOT=root), \
                    mock.patch.object(mcp_server, "_process_creation_time", side_effect=lambda p: 1001 if p == 9101 else 2002):
                rt.launch_test_game(str(run_a), tag="GER")
                # Finish A without closing A, then attach B.
                rt.finish_session(reason="KEEP_A", close_game=False)
                rt.attach_session(host=str(host_b), pid=9202, output_dir=str(out_b))
                self.assertEqual(rt.pid, 9202)
                self.assertIs(rt.spawned_proc, proc_a)

                # Simulate client EOF under --close-on-exit via main().
                in_buf = io.BytesIO(b"")
                out_buf = io.BytesIO()
                fake_stdin = mock.Mock(buffer=in_buf)
                fake_stdout = mock.Mock(buffer=out_buf)
                with mock.patch.object(mcp_server, "Hoi4McpRuntime", return_value=rt), \
                        mock.patch.object(mcp_server.sys, "stdin", fake_stdin), \
                        mock.patch.object(mcp_server.sys, "stdout", fake_stdout):
                    exit_code = mcp_server.main(["--close-on-exit"])

        self.assertEqual(exit_code, 0)
        self.assertEqual(closed_targets, [9101])
        self.assertNotIn(9202, closed_targets)
        self.assertIsNone(rt.session)
        self.assertIsNone(rt.spawned_proc)

        # Case 2: Under --close-on-exit EOF in A->B state, A fails to close after bounded retries -> stderr + non-zero exit code 1.
        proc_a_stuck = mock.Mock(pid=9303)
        proc_a_stuck.poll.return_value = None
        close_attempts = []

        def fake_close_stuck(proc):
            close_attempts.append(proc.pid)
            return False

        rt_fail = mcp_server.Hoi4McpRuntime(
            session_cls=_FakeSession,
            stage_host_fn=lambda paths, **kw: None,
            launch_fn=lambda paths, tag: proc_a_stuck,
            wait_ready_fn=lambda proc, timeout=120.0: None,
            close_proc_fn=fake_close_stuck,
            existing_pids_fn=lambda: [],
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run_a = root / "test/reports/run_eof_stuck_a"
            host_b = root / "test/reports/run_eof_stuck_b/host"
            host_b.mkdir(parents=True)
            out_b = root / "test/reports/run_eof_stuck_b/out"
            err_buf = io.StringIO()
            with mock.patch.multiple(mcp_server, ROOT=root), \
                    mock.patch.multiple(mcp_server.watch_llm_play, ROOT=root), \
                    mock.patch.object(mcp_server, "_process_creation_time", side_effect=lambda p: 3003 if p == 9303 else 4004):
                rt_fail.launch_test_game(str(run_a), tag="GER")
                rt_fail.finish_session(reason="KEEP_A", close_game=False)
                rt_fail.attach_session(host=str(host_b), pid=9404, output_dir=str(out_b))

                in_buf = io.BytesIO(b"")
                out_buf = io.BytesIO()
                fake_stdin = mock.Mock(buffer=in_buf)
                fake_stdout = mock.Mock(buffer=out_buf)
                with mock.patch.object(mcp_server, "Hoi4McpRuntime", return_value=rt_fail), \
                        mock.patch.object(mcp_server.sys, "stdin", fake_stdin), \
                        mock.patch.object(mcp_server.sys, "stdout", fake_stdout), \
                        redirect_stderr(err_buf):
                    exit_code_fail = mcp_server.main(["--close-on-exit"])

        stderr_out = err_buf.getvalue()
        self.assertEqual(exit_code_fail, 1)
        self.assertEqual(close_attempts, [9303, 9303])  # Bounded retries on A only; never touches B (9404)
        self.assertNotIn(9404, close_attempts)
        self.assertIn("9303", stderr_out)
        self.assertIn("CLOSE_PROCESS_RETURNED_FALSE", stderr_out)
        self.assertIsNone(rt_fail.session)
        self.assertIs(rt_fail.spawned_proc, proc_a_stuck)

    def test_capabilities_resources_and_prompts_protocol(self):
        rt = self._runtime()

        # 1) initialize advertises tools + resources + prompts capabilities
        init_rep = mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2024-11-05"},
        })
        caps = init_rep["result"]["capabilities"]
        self.assertEqual(caps["tools"], {"listChanged": False})
        self.assertEqual(caps["resources"], {"subscribe": False, "listChanged": False})
        self.assertEqual(caps["prompts"], {"listChanged": False})

        # 2) resources/list lists all 8 URIs; unknown URI returns -32602; no active session returns clear error
        res_list = mcp_server.handle_rpc_request(rt, {"jsonrpc": "2.0", "id": 2, "method": "resources/list"})
        uris = [r["uri"] for r in res_list["result"]["resources"]]
        expected_uris = [
            "hoi4://digest/slim",
            "hoi4://digest/delta",
            "hoi4://plan/current",
            "hoi4://briefing/latest",
            "hoi4://memory/chronicle",
            "hoi4://map/theater",
            "hoi4://world/opening",
            "hoi4://calc/overview",
        ]
        self.assertEqual(uris, expected_uris)

        bad_uri = mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "resources/read",
            "params": {"uri": "hoi4://unknown/resource"},
        })
        self.assertEqual(bad_uri["error"]["code"], -32602)

        no_sess_res = mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "resources/read",
            "params": {"uri": "hoi4://digest/slim"},
        })
        self.assertIn("error", no_sess_res)
        self.assertIn("NO_ACTIVE_SESSION", no_sess_res["error"]["message"])

        # 3) prompts/list & prompts/get cover all 4 prompts + unknown prompt returns -32602
        p_list = mcp_server.handle_rpc_request(rt, {"jsonrpc": "2.0", "id": 5, "method": "prompts/list"})
        p_names = [p["name"] for p in p_list["result"]["prompts"]]
        self.assertEqual(p_names, [
            "opening_grand_strategy",
            "wartime_frontline_audit",
            "logistics_and_deficit_triage",
            "loop_recovery_critique",
        ])
        for idx, pname in enumerate(p_names, 10):
            p_get = mcp_server.handle_rpc_request(rt, {
                "jsonrpc": "2.0",
                "id": idx,
                "method": "prompts/get",
                "params": {"name": pname, "arguments": {"country_tag": "GER", "enemy_tag": "POL"}},
            })
            self.assertIn("messages", p_get["result"])
            self.assertEqual(p_get["result"]["messages"][0]["role"], "user")
            self.assertTrue(p_get["result"]["messages"][0]["content"]["text"].strip())

        bad_prompt = mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0",
            "id": 20,
            "method": "prompts/get",
            "params": {"name": "nonexistent_prompt"},
        })
        self.assertEqual(bad_prompt["error"]["code"], -32602)

        # 4) Attach session and read all 7 resources cleanly
        rt.attach_session("h", 42, "out")
        expected_mimes = {r["uri"]: r["mimeType"] for r in res_list["result"]["resources"]}
        with mock.patch("theater_map._resolve_coords", return_value={1: (10.0, 20.0), 2: (20.0, 25.0)}):
            rt.session.state["map"] = {
                "available": True,
                "own_country_id": 1,
                "own_tag": "GER",
                "capital_state_id": 1,
                "provinces": [
                    {"id": 1, "c": 1, "s": 1, "vp": 20, "port": False, "e": [[2, 0]]},
                    {"id": 2, "c": 1, "s": 1, "vp": 5, "port": True, "e": [[1, 0]]},
                ],
            }
            for idx, uri in enumerate(expected_uris, 30):
                rep = mcp_server.handle_rpc_request(rt, {
                    "jsonrpc": "2.0",
                    "id": idx,
                    "method": "resources/read",
                    "params": {"uri": uri},
                })
                self.assertIn("result", rep, msg=f"resource failed: {uri} -> {rep}")
                contents = rep["result"]["contents"]
                self.assertEqual(len(contents), 1)
                self.assertEqual(contents[0]["uri"], uri)
                self.assertEqual(contents[0]["mimeType"], expected_mimes[uri])
                self.assertTrue(len(contents[0]["text"]) > 0)
                if expected_mimes[uri] == "application/json":
                    parsed = json.loads(contents[0]["text"])
                    self.assertIsInstance(parsed, dict)

    def test_memory_lifecycle_persistence_and_state_transition_chronicle(self):
        with tempfile.TemporaryDirectory(prefix="hoi4_mem_mcp_") as tmp:
            fixed_out = Path(tmp) / "shared_session_out"

            class _PersistentOutSession(_FakeSession):
                def __init__(self, host, pid, output, **kw):
                    super().__init__(host, pid, output, **kw)
                    self.output = fixed_out

            rt = mcp_server.Hoi4McpRuntime(session_cls=_PersistentOutSession)
            rt.attach_session("h", 42, str(fixed_out))
            self.assertTrue((fixed_out / "campaign_memory.json").is_file())

            # add_note -> read -> search -> resolve_note (zero action budget spent)
            add_rep = mcp_server.handle_rpc_request(rt, {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": "hoi4_memory",
                    "arguments": {
                        "action": "add_note",
                        "text": "Watch Danzig port before 1939 war",
                        "category": "frontline",
                        "target_id": 85,
                        "expires_date": "1940-01-01",
                    },
                },
            })
            self.assertFalse(add_rep["result"]["isError"])
            add_obj = json.loads(add_rep["result"]["content"][0]["text"])
            note_id = add_obj["note"]["id"]
            self.assertEqual(rt.session.record["actions"], 0)

            read_rep = mcp_server.handle_rpc_request(rt, {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "hoi4_memory", "arguments": {"action": "read"}},
            })
            read_obj = json.loads(read_rep["result"]["content"][0]["text"])
            self.assertTrue(any(e["kind"] == "session_attached" for e in read_obj["chronicle"]))
            self.assertEqual([n["id"] for n in read_obj["notes"]], [note_id])

            search_rep = mcp_server.handle_rpc_request(rt, {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "hoi4_memory", "arguments": {"action": "search", "query": "Danzig"}},
            })
            search_obj = json.loads(search_rep["result"]["content"][0]["text"])
            self.assertEqual(search_obj["total"], 1)

            # Simulate state transition (focus completed) detected on observe_digest
            rt.session.state["focus"]["completed_focuses"] = ["GER_rhineland"]
            obs = rt.observe_digest(detail="delta")
            self.assertIn("memory_summary", obs["digest"]["meta"])
            self.assertGreaterEqual(obs["digest"]["meta"]["memory_summary"]["chronicle_count"], 2)

            res_rep = mcp_server.handle_rpc_request(rt, {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "hoi4_memory",
                    "arguments": {"action": "resolve_note", "note_id": note_id, "resolution": "Port garrisoned"},
                },
            })
            res_obj = json.loads(res_rep["result"]["content"][0]["text"])
            self.assertEqual(res_obj["note"]["status"], "resolved")

            # finish_session saves & clears runtime memory; reattaching reloads persisted chronicle & notes
            rt.finish_session(reason="DONE")
            self.assertEqual(rt.memory.chronicle, [])

            rt2 = mcp_server.Hoi4McpRuntime(session_cls=_PersistentOutSession)
            rt2.attach_session("h", 42, str(fixed_out))
            kinds = [e["kind"] for e in rt2.memory.chronicle]
            self.assertIn("focus_completed", kinds)
            self.assertEqual(kinds.count("session_attached"), 2)
            all_notes = rt2.memory.list_notes(include_resolved=True)
            self.assertEqual(len(all_notes), 1)
            self.assertEqual(all_notes[0]["status"], "resolved")

    def test_macro_tool_dry_run_execute_and_theater_map_inspect(self):
        rt = self._runtime()
        rt.attach_session("h", 42, "out")
        rt.read_briefing("summary")

        # 1) hoi4_inspect_domain('military', 'theater_map') returns structured grid + markdown
        rt.session.state["map"] = {
            "available": True,
            "own_country_id": 1,
            "own_tag": "GER",
            "capital_state_id": 1,
            "provinces": [
                {"id": 10, "c": 1, "s": 1, "vp": 25, "port": False, "e": [[11, 0]]},
                {"id": 11, "c": 1, "s": 1, "vp": 3, "port": True, "e": [[10, 0], [12, 0]]},
                {"id": 12, "c": 2, "s": 2, "vp": 5, "port": False, "e": [[11, 0]]},
            ],
        }
        rt.session.state["military"]["war_context"] = {"at_war": True, "opponents": [{"country_id": 2, "tag": "POL"}]}
        with mock.patch("theater_map._resolve_coords", return_value={10: (0.0, 0.0), 11: (10.0, 5.0), 12: (20.0, 5.0)}):
            tmap_rep = mcp_server.handle_rpc_request(rt, {
                "jsonrpc": "2.0",
                "id": 10,
                "method": "tools/call",
                "params": {"name": "hoi4_inspect_domain", "arguments": {"domain": "military", "filter_id": "theater_map:war"}},
            })
        self.assertFalse(tmap_rep["result"]["isError"])
        tmap_data = json.loads(tmap_rep["result"]["content"][0]["text"])["data"]
        self.assertTrue(tmap_data["available"])
        self.assertEqual(tmap_data["scope"], "war")
        self.assertIn("Theater Map", tmap_data["markdown"])
        self.assertIn("grid_lines", tmap_data)

        # 2) hoi4_macro dry_run=True previews planned_steps without spending actions or recording macro_executed
        rt.session.state["events"] = {
            "available": True,
            "dismiss_popup_available": True,
            "pending_count": 0,
            "events": [],
            "popups": [
                {"id": 501, "kind": "CGenericPopup", "title": "Info Notice"},
                {"id": 502, "kind": "CDiploPopup", "title": "Lend Lease", "can_accept": True},
            ],
        }
        dry_rep = mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0",
            "id": 11,
            "method": "tools/call",
            "params": {
                "name": "hoi4_macro",
                "arguments": {"macro": "dismiss_non_decision_popups", "dry_run": True},
            },
        })
        self.assertFalse(dry_rep["result"]["isError"])
        dry_obj = json.loads(dry_rep["result"]["content"][0]["text"])
        self.assertTrue(dry_obj["ok"])
        self.assertEqual(len(dry_obj["planned_steps"]), 1)
        self.assertEqual(dry_obj["planned_steps"][0]["parameter"], 501)
        self.assertEqual(rt.session.record["actions"], 0)
        self.assertFalse(any(e["kind"] == "macro_executed" for e in rt.memory.chronicle))

        # 3) Live hoi4_macro executes via execute_action -> act_single and records macro_executed in chronicle
        exec_rep = mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0",
            "id": 12,
            "method": "tools/call",
            "params": {
                "name": "hoi4_macro",
                "arguments": {"macro": "dismiss_non_decision_popups", "dry_run": False},
            },
        })
        self.assertFalse(exec_rep["result"]["isError"])
        exec_obj = json.loads(exec_rep["result"]["content"][0]["text"])
        self.assertTrue(exec_obj["ok"])
        self.assertEqual(len(exec_obj["executed_steps"]), 1)
        self.assertEqual(rt.session.record["actions"], 1)
        self.assertTrue(any(e["kind"] == "macro_executed" for e in rt.memory.chronicle))

    def test_delta_digest_compression_and_loop_warning_intervention(self):
        rt = self._runtime()
        attached = rt.attach_session("h", 42, "out")
        rt.read_briefing("summary")

        # Populate a realistic 71-operation allowed_operations list on the live state
        ops_71 = [f"domain.op_{i:02d}" for i in range(71)]
        ops_71[:3] = ["research.start", "focus.select", "time.wait"]
        rt.session.state["snapshot"]["capabilities"]["actions"]["allowed"] = ops_71

        # First slim observation with new 71-op list includes full allowed_operations; second omits it
        slim_first = rt.observe_digest(detail="slim")
        slim_first_bytes = len(json.dumps(slim_first["digest"], ensure_ascii=False, separators=(",", ":")))
        self.assertEqual(slim_first["digest"]["meta"]["allowed_operations"], ops_71)

        slim_second = rt.observe_digest(detail="slim")
        self.assertNotIn("allowed_operations", slim_second["digest"]["meta"])
        self.assertTrue(slim_second["digest"]["meta"]["allowed_operations_unchanged"])

        # full_refresh=True restores full allowed_operations
        slim_refresh = rt.observe_digest(detail="slim", full_refresh=True)
        self.assertEqual(slim_refresh["digest"]["meta"]["allowed_operations"], ops_71)

        # detail="delta" omits domains and static 71-op list -> dramatically smaller than slim
        delta_obs = rt.observe_digest(detail="delta")
        delta_dig = delta_obs["digest"]
        delta_bytes = len(json.dumps(delta_dig, ensure_ascii=False, separators=(",", ":")))
        self.assertEqual(delta_dig["detail"], "delta")
        self.assertNotIn("domains", delta_dig)
        self.assertNotIn("allowed_operations", delta_dig["meta"])
        self.assertNotIn("allowed_operations_changed", delta_dig["meta"])
        self.assertLess(delta_bytes, slim_first_bytes * 0.55)

        # Changing allowed_operations emits allowed_operations_changed in delta mode
        rt.session.state["snapshot"]["capabilities"]["actions"]["allowed"] = ops_71 + ["diplomacy.call_ally"]
        delta_changed = rt.observe_digest(detail="delta")
        self.assertEqual(
            delta_changed["digest"]["meta"]["allowed_operations_changed"],
            {"added": ["diplomacy.call_ally"], "removed": []},
        )

        # Repeated rejections trigger loop_warning on receipt AND alerts.loop_intervention on observe_digest
        orig_step = rt.session.step

        def _rejecting_step(payload):
            dec = payload.get("decision") or {}
            if dec.get("operation") == "focus.select" and dec.get("parameter") == 9999:
                rt.session.record["actions"] += 1
                rt.session.record["steps"].append({
                    "operation": "focus.select",
                    "status": "locally_rejected",
                    "reason": "FOCUS_PREREQUISITES_NOT_MET",
                    "decision": dec,
                })
                rt.session.record["local_rejections"].append({
                    "reason": "FOCUS_PREREQUISITES_NOT_MET",
                    "operation": "focus.select",
                })
                return None
            return orig_step(payload)

        rt.session.step = _rejecting_step
        r1 = rt.act_single({"operation": "focus.select", "parameter": 9999})
        self.assertEqual(r1["status"], "rejected")
        self.assertNotIn("loop_warning", r1)

        r2 = rt.act_single({"operation": "focus.select", "parameter": 9999})
        self.assertEqual(r2["status"], "rejected")
        self.assertIn("loop_warning", r2)
        self.assertEqual(r2["loop_warning"]["code"], "REPEAT_REJECTION_LOOP")

        # Also verify RPC error payload carries loop_warning when repeated exceptions occur
        rt.session.live_revision = 99
        err_rep = mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0",
            "id": 99,
            "method": "tools/call",
            "params": {"name": "hoi4_act", "arguments": {"operation": "focus.select", "parameter": 401}},
        })
        err_obj = json.loads(err_rep["result"]["content"][0]["text"])
        self.assertIn("loop_warning", err_obj)

        # Both slim and delta observe_digest surface alerts.loop_intervention
        obs_after = rt.observe_digest(detail="delta")
        self.assertIn("loop_intervention", obs_after["digest"]["alerts"])
        self.assertEqual(obs_after["digest"]["alerts"]["loop_intervention"]["code"], "REPEAT_REJECTION_LOOP")
        self.assertIn("memory_summary", obs_after["digest"]["meta"])

        obs_slim_after = rt.observe_digest(detail="slim")
        self.assertIn("loop_intervention", obs_slim_after["digest"]["alerts"])
        self.assertIn("memory_summary", obs_slim_after["digest"]["meta"])

    def test_noop_spin_and_rpc_exception_loop_warnings(self):
        # 1) Consecutive noop_blocked time.wait triggers NOOP_TIME_WAIT_SPIN
        rt = self._runtime()
        rt.attach_session("h", 42, "out")
        rt.session.state["events"] = {
            "available": True,
            "pending_count": 0,
            "events": [],
            "popups": [{"id": 9001, "kind": "CDiploPopup", "title": "Notice"}],
        }
        rt.session.state["interruption"] = {"code": "EVENT_REQUIRED", "reason_mask": 4, "requested_hours": 24, "observed_hours": 0}

        def _zero_wait(payload):
            dec = payload.get("decision") or {}
            raw_now = rt.session.state["snapshot"]["state"]["date"]["raw"]
            rt.session.record["actions"] += 1
            rt.session.record["steps"].append({
                "operation": dec.get("operation"),
                "decision": dec,
                "status": "observed",
                "before_raw": raw_now,
                "after_raw": raw_now,
            })
            return None

        rt.session.step = _zero_wait
        w1 = rt.act_single({"operation": "time.wait", "parameter": 24})
        self.assertEqual(w1["status"], "noop_blocked")
        self.assertNotIn("loop_warning", w1)

        w2 = rt.act_single({"operation": "time.wait", "parameter": 24})
        self.assertEqual(w2["status"], "noop_blocked")
        self.assertIn("loop_warning", w2)
        self.assertEqual(w2["loop_warning"]["code"], "NOOP_TIME_WAIT_SPIN")

        # 2) Repeated RPC exceptions (e.g. stale revision) trigger loop_warning on the error JSON payload
        rt2 = self._runtime()
        rt2.attach_session("h", 42, "out")
        rt2.session.live_revision = 50
        e1 = mcp_server.handle_rpc_request(rt2, {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "hoi4_act", "arguments": {"operation": "focus.select", "parameter": 401}},
        })
        e1_obj = json.loads(e1["result"]["content"][0]["text"])
        self.assertNotIn("loop_warning", e1_obj)
        self.assertTrue(e1_obj.get("auto_resynced"))

        # Simulate live game advancing revision again before the repeated call.
        rt2.session.live_revision = 60
        e2 = mcp_server.handle_rpc_request(rt2, {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "hoi4_act", "arguments": {"operation": "focus.select", "parameter": 401}},
        })
        e2_obj = json.loads(e2["result"]["content"][0]["text"])
        self.assertIn("loop_warning", e2_obj)
        self.assertEqual(e2_obj["loop_warning"]["code"], "REPEAT_REJECTION_LOOP")

    def test_calculate_tool_overview_resource_alerts_and_briefing_baseline(self):
        rt = self._runtime()

        # 1) initialize.instructions and tools/list expose hoi4_calculate & hoi4://calc/overview
        init_rep = mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2024-11-05"},
        })
        instr = init_rep["result"]["instructions"]
        self.assertIn("hoi4_calculate", instr)
        self.assertIn("hoi4://calc/overview", instr)
        for calc_name in (
            "template_optimizer",
            "frontline_allocator",
            "combat_whatif",
            "production_allocator",
            "industrial_planner",
            "trade_roi",
            "focus_scheduler",
            "research_scheduler",
            "pp_scheduler",
            "war_countdown_planner",
            "capitulation_planner",
            "encirclement_planner",
            "early_war_roi_planner",
            "xp_optimizer",
            "aid_and_market_optimizer",
            "infrastructure_and_conversion_roi",
            "law_tradeoff_calculator",
            "supply_logistics_planner",
            "equipment_designer_optimizer",
        ):
            self.assertIn(calc_name, instr)
        self.assertIn("advisory", instr)
        self.assertIn("guided", instr)

        tools_rep = mcp_server.handle_rpc_request(rt, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        calc_tool = next(t for t in tools_rep["result"]["tools"] if t["name"] == "hoi4_calculate")
        self.assertEqual(
            calc_tool["inputSchema"]["properties"]["calculator"]["enum"],
            [
                "template_optimizer",
                "frontline_allocator",
                "combat_whatif",
                "production_allocator",
                "industrial_planner",
                "trade_roi",
                "focus_scheduler",
                "research_scheduler",
                "pp_scheduler",
                "war_countdown_planner",
                "capitulation_planner",
                "encirclement_planner",
                "early_war_roi_planner",
                "xp_optimizer",
                "aid_and_market_optimizer",
                "infrastructure_and_conversion_roi",
                "law_tradeoff_calculator",
                "supply_logistics_planner",
                "equipment_designer_optimizer",
                "occupation_garrison_optimizer",
                "peace_conference_optimizer",
                "puppet_and_annex_optimizer",
                "intel_and_collab_planner",
                "mio_and_special_project_planner",
                "force_structure_optimizer",
                "all_summary",
            ],
        )

        # 2) Attach session with rich runtime data across all 6 calculators & alerts
        rt.attach_session("h", 42, "out")
        st = rt.session.state
        st["construction"] = {
            "civilian_factories": 24,
            "military_factories": 12,
            "available_civilian_factories": 4,
            "factory_allocation": {
                "available": True,
                "effective_total": 24,
                "construction": 14,
                "unallocated": 4,
                "consumer_goods": 6,
                "trade_imports": 0,
                "special_projects": 0,
            },
            "locations": [
                {
                    "id": 64,
                    "can_queue_civilian": True,
                    "can_queue_military": True,
                    "decision_info": {
                        "state_name": "Brandenburg",
                        "shared_slots": {"free": 6, "total": 12},
                        "buildings": [{"name": "infrastructure", "level": 5}],
                    },
                }
            ],
        }
        st["production"] = {
            "military_factories": 12,
            "available_military_factories": 0,
            "lines": [
                {
                    "line": 0,
                    "equipment": "infantry_equipment_1",
                    "requested_factories": 6,
                    "active_factories": 6,
                    "efficiency_raw": 50000,
                    "efficiency_cap_raw": 100000,
                    "resource_allocation": {
                        "available": True,
                        "fixed_scale": 100000,
                        "output_factor_adjustment_raw": 0,
                        "entries": [{"name": "steel", "required_raw": 600000, "shortfall_raw": 0}],
                    },
                },
                {
                    "line": 1,
                    "equipment": "artillery_equipment_1",
                    "requested_factories": 6,
                    "active_factories": 4,
                    "efficiency_raw": 50000,
                    "efficiency_cap_raw": 100000,
                    "resource_allocation": {
                        "available": True,
                        "fixed_scale": 100000,
                        "output_factor_adjustment_raw": -25000,
                        "entries": [
                            {"name": "tungsten", "required_raw": 800000, "shortfall_raw": 400000},
                        ],
                    },
                },
            ],
            "resources": {
                "available": True,
                "entries": [
                    {"resource": "steel", "balance": 10},
                    {"resource": "tungsten", "balance": -4},
                ],
            },
            "trade": {
                "available": True,
                "offers": [
                    {
                        "id": 1007,
                        "resource": "tungsten",
                        "seller_tag": "POR",
                        "suggested_units": 8,
                        "maximum_units": 24,
                        "unit_step": 8,
                        "factory_cost_for_suggestion": 1,
                    }
                ],
                "contracts": [],
            },
        }
        st["inventory"] = {
            "available": True,
            "shortages": {
                "available": True,
                "fixed_scale": 100000,
                "entries": [
                    {
                        "archetype": "infantry_equipment",
                        "need_raw": 500000000,
                        "stockpile_raw": 200000000,
                        "deficit_raw": 300000000,
                        "daily_production_raw": 3000000,
                        "daily_consumption_raw": 4000000,
                        "daily_balance_raw": -1000000,
                    },
                    {
                        "archetype": "artillery_equipment",
                        "need_raw": 20000000,
                        "stockpile_raw": 10000000,
                        "deficit_raw": 10000000,
                        "daily_production_raw": 300000,
                        "daily_consumption_raw": 200000,
                        "daily_balance_raw": 100000,
                    },
                ],
            },
        }
        st["military"]["training"] = {
            "available": True,
            "template_edit_available": True,
            "army_xp_scale": 100000,
            "army_xp_raw": "4500000",  # 45.0 XP (>= 30.0)
            "templates": [
                {
                    "index": 0,
                    "id": "0000000000000001",
                    "name": "Infanterie",
                    "division_count": 6,
                    "native_queue_condition": True,
                    "combat_stats": {
                        "scale": 100000,
                        "combat_width": 18.0,
                        "max_org": 52.0,
                        "soft_attack": 70.0,
                        "hard_attack": 8.0,
                        "defense": 210.0,
                        "breakthrough": 30.0,
                        "armor": 0.0,
                        "piercing": 5.0,
                        "build_cost_ic": 520.0,
                        "manpower": 9000,
                    },
                    "composition": {
                        "available": True,
                        "regiments": {
                            "width": 5,
                            "height": 5,
                            "cells": [{"x": 0, "y": y, "definition_id": 1, "key": "infantry"} for y in range(5)],
                        },
                        "support": {"width": 1, "height": 5, "cells": []},
                    },
                }
            ],
            "sub_unit_catalog": [
                {
                    "id": 1,
                    "key": "infantry",
                    "is_support": False,
                    "category": "infantry",
                    "unlocked": True,
                    "can_design": True,
                    "can_train": True,
                    "runtime_stats": {
                        "scale": 100000,
                        "combat_width": 2.0,
                        "max_org": 60.0,
                        "soft_attack": 6.0,
                        "defense": 22.0,
                        "breakthrough": 3.0,
                        "ic_cost": 50.0,
                        "manpower": 1000,
                    },
                },
                {
                    "id": 2,
                    "key": "artillery",
                    "is_support": True,
                    "category": "artillery",
                    "unlocked": True,
                    "can_design": True,
                    "can_train": True,
                    "runtime_stats": {
                        "scale": 100000,
                        "combat_width": 0.0,
                        "max_org": 0.0,
                        "soft_attack": 15.0,
                        "defense": 8.0,
                        "breakthrough": 5.0,
                        "ic_cost": 42.0,
                        "manpower": 300,
                    },
                },
            ],
        }
        st["military"]["supply_nodes"] = {
            "available": True,
            "nodes": [{"province": 10, "motorization_level": 0, "can_set_motorization": True}],
        }
        st["military"]["units"][0]["logistics"] = {"attrition": {"native_current_ratio_raw": 6000}}

        # 3) Run all 10 calculators + all_summary via MCP hoi4_calculate (zero action cost)
        calls = [
            ("template_optimizer", {"terrain": "mixed", "role": "infantry_hold"}),
            ("frontline_allocator", {"reserve_fraction": 0.1}),
            ("combat_whatif", {"template_index": 0, "enemy_profile": "infantry_basic", "terrain": "plains"}),
            ("production_allocator", {"target_days": 90}),
            ("industrial_planner", {"target_war_date": "1939-09-01"}),
            ("trade_roi", {}),
            ("focus_scheduler", {}),
            ("research_scheduler", {}),
            ("pp_scheduler", {}),
            ("war_countdown_planner", {"target_war_date": "1939-09-01"}),
            ("all_summary", {}),
        ]
        for idx, (cname, cparams) in enumerate(calls, 10):
            rep = mcp_server.handle_rpc_request(rt, {
                "jsonrpc": "2.0",
                "id": idx,
                "method": "tools/call",
                "params": {"name": "hoi4_calculate", "arguments": {"calculator": cname, "params": cparams}},
            })
            self.assertFalse(rep["result"]["isError"], msg=f"{cname} failed: {rep}")
            payload = json.loads(rep["result"]["content"][0]["text"])
            self.assertTrue(payload.get("available"), msg=f"{cname} unavailable: {payload}")
            if cname == "all_summary":
                for sub_k in (
                    "production_allocator",
                    "industrial_planner",
                    "trade_roi",
                    "frontline_allocator",
                    "template_optimizer",
                    "combat_whatif",
                    "focus_scheduler",
                    "research_scheduler",
                    "pp_scheduler",
                    "war_countdown_planner",
                    "xp_optimizer",
                    "aid_and_market_optimizer",
                ):
                    self.assertIn(sub_k, payload)
        self.assertEqual(rt.session.record["actions"], 0)

        # 4) Unknown calculator raises clean error
        bad_calc = mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0",
            "id": 99,
            "method": "tools/call",
            "params": {"name": "hoi4_calculate", "arguments": {"calculator": "magic_oracle"}},
        })
        self.assertTrue(bad_calc["result"]["isError"])
        self.assertIn("UNKNOWN_CALCULATOR:magic_oracle", bad_calc["result"]["content"][0]["text"])

        # 5) resources/read("hoi4://calc/overview") returns markdown overview
        res_rep = mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0",
            "id": 100,
            "method": "resources/read",
            "params": {"uri": "hoi4://calc/overview"},
        })
        res_item = res_rep["result"]["contents"][0]
        self.assertEqual(res_item["mimeType"], "text/markdown")
        self.assertIn("production_allocator", res_item["text"])
        self.assertIn("industrial_planner", res_item["text"])
        self.assertIn("focus_scheduler", res_item["text"])
        self.assertIn("research_scheduler", res_item["text"])
        self.assertIn("pp_scheduler", res_item["text"])
        self.assertIn("war_countdown_planner", res_item["text"])
        self.assertIn("hoi4_calculate", res_item["text"])

        # 6) Proactive digest hints + alerts.army_xp_template_ready (and idle_civ_factories stays int!)
        dig = rt.observe_digest(detail="slim")["digest"]
        self.assertEqual(dig["alerts"]["idle_civ_factories"], 4)
        self.assertIsInstance(dig["alerts"]["idle_civ_factories"], int)
        self.assertIn("industrial_planner", dig["domains"]["construction"]["industrial_calc_hint"])
        self.assertIn("trade_roi", dig["alerts"]["trade_import_opportunity"]["hint"])
        self.assertIn("production_allocator", dig["alerts"]["severe_equipment_deficit_hint"])
        self.assertIn("frontline_allocator", dig["alerts"]["supply_motorization_opportunity"]["hint"])
        self.assertIn("army_xp_template_ready", dig["alerts"])
        self.assertFalse(dig["alerts"]["army_xp_template_ready"]["blocking"])
        self.assertIn("template_optimizer", dig["alerts"]["army_xp_template_ready"]["hint"])

        # Below 30 XP -> army_xp_template_ready does not trigger
        st["military"]["training"]["army_xp_raw"] = "1500000"
        dig_low_xp = rt.observe_digest(detail="slim")["digest"]
        self.assertNotIn("army_xp_template_ready", dig_low_xp["alerts"])

        # 7) Briefing includes calculator_baseline in both industry & military sections
        rt._maybe_briefing(rt.session, force=True)
        brief_all = rt.read_briefing("all")
        ind_base = brief_all["sections"]["industry"]["calculator_baseline"]
        mil_base = brief_all["sections"]["military"]["calculator_baseline"]
        self.assertIsInstance(ind_base, dict)
        self.assertIn("suggested_factory_changes", ind_base)
        self.assertIn("longest_deficit_days", ind_base)
        self.assertIsInstance(mil_base, dict)
        self.assertIn("sectors", mil_base)

    def test_advisory_default_vs_guided_mode_and_dashboard_plan_staff_notes_milestones(self):
        import episode

        # 1) Default attach uses guard_mode='advisory' and preserves it across full_refresh
        rt = self._runtime()
        attached = rt.attach_session("h", 42, "out")
        self.assertEqual(rt.guard_mode, "advisory")
        self.assertEqual(attached["guard_mode"], "advisory")
        self.assertEqual(rt.session.state["guard_mode"], "advisory")
        self.assertFalse(rt.session.state["enforce_setup_alerts"])
        self.assertFalse(rt.session.state["strategic_plan"]["gates_enabled"])

        # Add idle factories, unassigned divisions, and unread briefing -> advisory mode NEVER blocks time.wait
        st = rt.session.state
        st["snapshot"]["capabilities"]["actions"]["allowed"].append("construction.queue")
        st.setdefault("construction", {}).update({
            "civilian_type": 20013,
            "military_type": 20014,
            "available_civilian_factories": 3,
            "locations": [{"id": 42, "can_queue_civilian": True, "can_queue_military": True}],
        })
        st.setdefault("production", {})["available_military_factories"] = 2
        st.setdefault("military", {})["unassigned_unit_count"] = 1
        st["military"]["armies"] = {
            "available": True,
            "targets": [{"index": 1, "id": "a01", "members": ["u1"], "leader_ref": "0000000000000000"}],
        }
        st["strategic_plan"]["briefing"]["unread"] = True

        obs_ref = rt.observe_digest(full_refresh=True)
        self.assertEqual(obs_ref["guard_mode"], "advisory")
        self.assertEqual(rt.session.state["guard_mode"], "advisory")
        self.assertFalse(rt.session.state["enforce_setup_alerts"])
        # Advisory mode still hard-blocks EVENT_CHOICE_REQUIRED_BEFORE_WAIT when an event is pending
        self.assertEqual(
            [g["code"] for g in episode.collect_blocking_pre_wait_gates(rt.session.state)],
            ["EVENT_CHOICE_REQUIRED_BEFORE_WAIT"],
        )
        # Once events are cleared, advisory mode NEVER blocks time.wait on unread briefing / idle factories / commanders
        st["events"] = {"available": True, "complete": True, "pending_count": 0, "events": [], "popups": []}
        self.assertEqual(episode.collect_blocking_pre_wait_gates(rt.session.state), [])

        # Wrap FakeSession.step with real episode.validate_decision to verify time.wait passes in advisory mode
        orig_step = rt.session.step

        def _validating_step(payload):
            if "decision" in payload:
                episode.validate_decision(rt.session.state, payload["decision"])
            return orig_step(payload)

        rt.session.step = _validating_step
        wait_ok = rt.act_single({"operation": "time.wait", "parameter": 24})
        self.assertEqual(wait_ok["status"], "ok")
        self.assertIn("staff_notes", wait_ok)
        self.assertTrue(all(n.get("advisory") is True and n.get("blocking") is False for n in wait_ok["staff_notes"]))
        self.assertLessEqual(len(wait_ok["staff_notes"]), 4)

        # 2) hoi4_briefing(section="summary") always embeds optimal_dashboard with 8 keys
        brief_sum = rt.read_briefing("summary")
        self.assertIn("optimal_dashboard", brief_sum)
        dash = brief_sum["optimal_dashboard"]
        for dk in (
            "civ_to_mil_switch",
            "focus_path",
            "research_timing",
            "pp_next",
            "war_countdown",
            "production",
            "frontline",
            "trade",
        ):
            self.assertIn(dk, dash)

        # 3) hoi4_plan(action="update") in advisory mode does NOT raise FULL_BRIEFING_REQUIRED_BEFORE_PLAN_REVIEW
        #    and ALWAYS returns non-blocking plan_feasibility_check
        st["strategic_plan"]["briefing"]["last_period"] = "1936-01-15"
        st["strategic_plan"]["briefing"]["full_read_period"] = None
        plan_upd = rt.manage_plan(
            overall_strategy="Industrial buildup then POL",
            focus_roadmap=["GER_rhineland"],
            war_plan=[{"target_tag": "POL", "casus_belli": "justify", "expected_enemies": [], "not_before": "1937-06-01"}],
        )
        self.assertIn("periodic_briefing_note", plan_upd)
        self.assertIn("plan_feasibility_check", plan_upd)
        pfc = plan_upd["plan_feasibility_check"]
        self.assertTrue(pfc["advisory"])
        self.assertFalse(pfc["blocking"])
        self.assertIn("focus_audit", pfc)
        self.assertIn("industrial_audit", pfc)
        self.assertIn("war_countdown", pfc)

        # 4) hoi4_act emits non-blocking staff_notes for >365d ahead-of-time research without blocking the action
        st["research"]["catalog_complete"] = True
        st["research"]["slots"] = [{"slot": 0, "technology_id": 0, "technology": None}]
        st["research"]["candidates"] = [
            {
                "id": 303,
                "name": "improved_machine_tools",
                "native_start_check_passed": True,
                "decision_info": {
                    "template_start_year": 1939,
                    "calendar_days_ahead": 1096,
                    "base_research_cost_raw": 150000,
                },
            }
        ]
        res_act = rt.act_single({"operation": "research.start", "parameter": 0, "secondary": 303})
        self.assertEqual(res_act["status"], "ok")
        self.assertIn("staff_notes", res_act)
        calc_notes = [n for n in res_act["staff_notes"] if n.get("calculator") == "research_scheduler"]
        self.assertEqual(len(calc_notes), 1)
        self.assertTrue(calc_notes[0]["advisory"])
        self.assertFalse(calc_notes[0]["blocking"])
        self.assertEqual(calc_notes[0]["detail"]["calendar_days_ahead"], 1096)

        # Verify remaining build_action_advisory_note triggers (civ past switch, production cut, template width packing)
        import hoi4_calculators
        st["construction"]["civilian_type"] = 20013
        st["construction"]["building_types"] = {"industrial_complex": 20013}
        st["snapshot"]["state"]["date"] = {"raw": 10000, "year": 1937, "month": 5, "day": 20, "hour": 1}
        civ_note = hoi4_calculators.build_action_advisory_note(st, "construction.queue", 42, 20013)
        self.assertIsNotNone(civ_note)
        self.assertEqual(civ_note["calculator"], "industrial_planner")
        self.assertFalse(civ_note["blocking"])

        st["production"]["lines"] = [{"line": 0, "equipment": "infantry_equipment_1", "requested_factories": 6, "active_factories": 6, "efficiency_raw": 65000}]
        prod_note = hoi4_calculators.build_action_advisory_note(st, "production.assign", 0, 2)
        self.assertIsNotNone(prod_note)
        self.assertEqual(prod_note["calculator"], "production_allocator")
        self.assertFalse(prod_note["blocking"])
        self.assertIsNone(hoi4_calculators.build_action_advisory_note(st, "production.assign", 0, 5))

        st["military"]["training"] = {
            "templates": [{
                "index": 0,
                "name": "Infantry",
                "combat_stats": {"combat_width": 18.0},
                "composition": {"available": True, "regiments": {"width": 5, "height": 5, "cells": []}},
            }],
            "sub_unit_catalog": [{"id": 1, "runtime_stats": {"combat_width": 2.0}}],
        }
        tmpl_note = hoi4_calculators.build_action_advisory_note(st, "military.template_update", (0 << 16) | (1 << 4) | 0, 1)
        self.assertIsNotNone(tmpl_note)
        self.assertEqual(tmpl_note["calculator"], "template_optimizer")
        self.assertFalse(tmpl_note["blocking"])
        self.assertEqual(tmpl_note["detail"]["estimated_width"], 20.0)
        self.assertIn("plains", tmpl_note["detail"]["packing"])

        # 5) Calculator key_milestones auto-record into campaign_memory and surface alerts.schedule_milestones_due
        st["snapshot"]["state"]["date"] = {"raw": 1, "year": 1936, "month": 1, "day": 1, "hour": 1}
        wc_res = rt.calculate("war_countdown_planner", params={"target_war_date": "1936-01-10"})
        self.assertTrue(wc_res["key_milestones"])
        self.assertGreater(len(rt.memory.active_schedules), 0)
        dig_due = rt.observe_digest(detail="slim")["digest"]
        self.assertIn("schedule_milestones_due", dig_due["alerts"])
        self.assertFalse(dig_due["alerts"]["schedule_milestones_due"]["blocking"])
        self.assertGreater(dig_due["alerts"]["schedule_milestones_due"]["count"], 0)

        # 6) Opt-in guard_mode="guided" enforces strict gates (setup alerts & full briefing before plan review)
        rt.finish_session(reason="SWITCH_TO_GUIDED")
        rt_guided = self._runtime()
        g_att = rt_guided.attach_session("h", 42, "out", guard_mode="guided")
        self.assertEqual(g_att["guard_mode"], "guided")
        self.assertTrue(rt_guided.session.state["enforce_setup_alerts"])
        self.assertTrue(rt_guided.session.state["strategic_plan"]["gates_enabled"])
        rt_guided.session.state["events"] = {"available": True, "complete": True, "pending_count": 0, "events": [], "popups": []}
        rt_guided.session.state["snapshot"]["capabilities"]["actions"]["allowed"].append("construction.queue")
        rt_guided.session.state.setdefault("construction", {}).update({
            "civilian_type": 20013,
            "military_type": 20014,
            "available_civilian_factories": 3,
            "locations": [{"id": 42, "can_queue_civilian": True, "can_queue_military": True}],
        })
        wait_guided = {
            "operation": "time.wait",
            "parameter": 24,
            "secondary": 0,
            "world": rt_guided.session.state["snapshot"]["world"]["incarnation"],
            "action_revision": rt_guided.session.state["snapshot"]["action_revision"],
        }
        with self.assertRaisesRegex(ValueError, "UNRESOLVED_SETUP_ALERTS_BLOCK_TIME_WAIT"):
            episode.validate_decision(rt_guided.session.state, wait_guided)
        rt_guided.session.state["construction"]["available_civilian_factories"] = 0
        with self.assertRaisesRegex(ValueError, "BRIEFING_UNREAD_BLOCKS_TIME_WAIT"):
            episode.validate_decision(rt_guided.session.state, wait_guided)
        rt_guided.read_briefing("summary")
        episode.validate_decision(rt_guided.session.state, wait_guided)
        with self.assertRaisesRegex(ValueError, "FULL_BRIEFING_REQUIRED_BEFORE_PLAN_REVIEW"):
            rt_guided.manage_plan(overall_strategy="blocked in guided mode")

    def test_ergonomics_schemas_all_seven_macros_and_clean_instructions(self):
        rt = self._runtime()
        init_rep = mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2024-11-05"},
        })
        instr = init_rep["result"]["instructions"]
        self.assertNotIn("NEVER create/enable offensive plans against neutral countries", instr)
        self.assertIn("Planning Bonus", instr)
        self.assertIn("dry_run=true", instr)
        self.assertIn("auto_quote=true", instr)

        tools_rep = mcp_server.handle_rpc_request(rt, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        tools = {t["name"]: t for t in tools_rep["result"]["tools"]}

        macro_enum = tools["hoi4_macro"]["inputSchema"]["properties"]["macro"]["enum"]
        self.assertEqual(
            macro_enum,
            [
                "organize_command_hierarchy",
                "garrison_unguarded_ports",
                "cover_wartime_frontlines",
                "dismiss_non_decision_popups",
                "apply_production_plan",
                "prepare_border_frontline",
                "assign_air_theater",
                "tactical_strike_or_exploit",
                "resolve_peace_conference",
            ],
        )
        for mname in macro_enum:
            self.assertIn(mname, tools["hoi4_macro"]["description"])
            self.assertIn(mname, instr)

        act_props = tools["hoi4_act"]["inputSchema"]["properties"]
        self.assertNotIn("CALLABLE_ALLIES_NOT_CALLED_BLOCKS_TIME_WAIT", tools["hoi4_act"]["description"])
        self.assertEqual(act_props["parameter"]["type"], ["integer", "string"])
        self.assertEqual(act_props["secondary"]["type"], ["integer", "string"])
        self.assertIn("days", act_props)
        self.assertIn("focus_key", act_props)
        self.assertIn("dry_run", act_props)
        self.assertIn("auto_quote", act_props)
        self.assertEqual(act_props["auto_quote"]["default"], True)
        self.assertEqual(act_props["dry_run"]["default"], False)

        batch_props = tools["hoi4_act_batch"]["inputSchema"]["properties"]
        self.assertIn("dry_run", batch_props)
        batch_item_props = batch_props["decisions"]["items"]["properties"]
        self.assertEqual(batch_item_props["parameter"]["type"], ["integer", "string"])
        self.assertEqual(batch_item_props["secondary"]["type"], ["integer", "string"])
        self.assertIn("days", batch_item_props)
        self.assertIn("focus_key", batch_item_props)

    def test_semantic_aliases_in_act_and_batch(self):
        rt = self._runtime()
        rt.attach_session("h", 42, "out")
        st = rt.session.state
        st["focus"]["candidates"] = [
            {"focus": 401, "name": "GER_rhineland", "title": "Rhineland", "selectable_now": True}
        ]
        st["research"]["catalog_complete"] = True
        st["research"]["slots"] = [{"slot": 0, "technology_id": 0, "technology": None}]
        st["research"]["candidates"] = [
            {"id": 303, "name": "electronic_mechanical_engineering", "title": "Electronic Mechanical Engineering", "native_start_check_passed": True}
        ]
        st["construction"] = {
            "available": True,
            "civilian_type": 20013,
            "military_type": 20014,
            "building_types": {"industrial_complex": 20013, "arms_factory": 20014},
            "locations": [{"id": 64, "name": "Brandenburg", "can_queue_civilian": True, "can_queue_military": True}],
        }
        st["politics"]["laws"] = [
            {"id": 501, "key": "war_economy", "name": "War Economy", "can_select": True, "installed": False}
        ]
        st["politics"].setdefault("diplomacy", {})["targets"] = [
            {"country_id": 10, "tag": "POL", "name": "Poland", "can_start_improving": True}
        ]
        st["military"]["armies"] = {
            "available": True,
            "targets": [{"index": 1, "id": "a01", "members": ["u1"]}],
        }
        st["map"] = {
            "available": True,
            "states": {"64": {"id": 64, "name": "Brandenburg"}},
        }

        # Single act with days=2 -> 48h and focus.select missing key preserves FOCUS_KEY_NOT_CURRENTLY_AVAILABLE
        wait_days = rt.act_single({"operation": "time.wait", "days": 2})
        self.assertEqual(wait_days["status"], "ok")
        self.assertEqual(rt.session.record["steps"][-1]["decision"]["parameter"], 48)
        self.assertEqual(wait_days["resolved_aliases"][0]["resolved_id"], 48)

        # >720h via days=45 auto-chunks into [720, 360] without CONFLICTING_DAYS_AND_PARAMETER
        orig_step = rt.session.step

        def _timed_step(payload):
            res = orig_step(payload)
            st_last = rt.session.record["steps"][-1]
            dec = st_last["decision"]
            if dec["operation"] == "time.wait":
                st_last["before_raw"] = 100
                st_last["after_raw"] = 100 + dec["parameter"]
            return res

        rt.session.step = _timed_step
        wait_long = rt.act_single({"operation": "time.wait", "days": 45})
        self.assertEqual(wait_long["status"], "ok")
        self.assertEqual(wait_long["chunks_executed"], 2)
        self.assertEqual([s["decision"]["parameter"] for s in rt.session.record["steps"][-2:]], [720, 360])
        rt.session.step = orig_step

        with self.assertRaisesRegex(ValueError, "FOCUS_KEY_NOT_CURRENTLY_AVAILABLE"):
            rt.act_single({"operation": "focus.select", "focus_key": "NON_EXISTENT_FOCUS"})

        # Batch with string aliases across domains
        batch_res = rt.act_batch([
            {"operation": "time.wait", "parameter": "7d"},
            {"operation": "construction.queue", "parameter": "Brandenburg", "secondary": "civ"},
            {"operation": "research.start", "parameter": 0, "secondary": "electronic_mechanical_engineering"},
            {"operation": "politics.select_law", "parameter": "war_economy"},
            {"operation": "diplomacy.improve_relations", "parameter": "POL"},
            {"operation": "military.area_defense_create", "parameter": 1, "secondary": "ports_vp", "states": ["Brandenburg"]},
        ])
        self.assertEqual(batch_res["status"], "ok")
        self.assertIn("resolved_aliases", batch_res)
        self.assertGreaterEqual(len(batch_res["resolved_aliases"]), 6)

        steps_by_op = {s["decision"]["operation"]: s["decision"] for s in rt.session.record["steps"]}
        self.assertEqual(steps_by_op["construction.queue"]["parameter"], 64)
        self.assertEqual(steps_by_op["construction.queue"]["secondary"], 20013)
        self.assertEqual(steps_by_op["research.start"]["secondary"], 303)
        self.assertEqual(steps_by_op["politics.select_law"]["parameter"], 501)
        self.assertEqual(steps_by_op["diplomacy.improve_relations"]["parameter"], 10)
        self.assertEqual(steps_by_op["military.area_defense_create"]["secondary"], 6)
        self.assertEqual(steps_by_op["military.area_defense_create"]["states"], [64])

    def test_dry_run_act_and_batch_zero_mutation_feedback_and_staff_notes(self):
        rt = self._runtime()
        rt.attach_session("h", 42, "out")
        st = rt.session.state
        st["snapshot"]["capabilities"]["actions"]["allowed"].extend(["research.start", "military.frontline_options", "military.frontline_create"])
        st["research"]["catalog_complete"] = True
        st["research"]["slots"] = [{"slot": 0, "technology_id": 0, "technology": None}]
        st["research"]["candidates"] = [
            {
                "id": 303,
                "name": "improved_machine_tools",
                "native_start_check_passed": True,
                "decision_info": {"template_start_year": 1939, "calendar_days_ahead": 1096, "base_research_cost_raw": 150000},
            }
        ]
        st["military"]["armies"] = {
            "available": True,
            "catalog_complete": True,
            "capability_catalog_version": 1,
            "supported_actions": ["military.frontline_options", "military.frontline_create"],
            "targets": [{"index": 1, "id": "a01", "members": ["u1"], "training": {"all_members_owned_flat": True, "enabled": False}}],
        }

        actions_before = rt.session.record["actions"]
        rev_before = rt.session.state["snapshot"]["action_revision"]

        # 1) Single dry_run=True via RPC returns resolved_aliases + staff_notes with zero mutation
        dry_single_rep = mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0",
            "id": 20,
            "method": "tools/call",
            "params": {
                "name": "hoi4_act",
                "arguments": {"operation": "research.start", "parameter": 0, "secondary": "improved_machine_tools", "dry_run": True},
            },
        })
        self.assertFalse(dry_single_rep["result"]["isError"])
        dry_single = json.loads(dry_single_rep["result"]["content"][0]["text"])
        self.assertEqual(dry_single["status"], "dry_run_ok")
        self.assertTrue(dry_single["dry_run"])
        self.assertEqual(dry_single["normalized_decisions"][0]["secondary"], 303)
        self.assertEqual(dry_single["resolved_aliases"][0]["resolved_id"], 303)
        self.assertTrue(any(n.get("calculator") == "research_scheduler" for n in dry_single.get("staff_notes", [])))
        self.assertEqual(rt.session.record["actions"], actions_before)
        self.assertEqual(rt.session.state["snapshot"]["action_revision"], rev_before)

        # 2) Batch dry_run=True handles [frontline_options -> frontline_create] via depends_on_prior_step
        dry_batch_rep = mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0",
            "id": 21,
            "method": "tools/call",
            "params": {
                "name": "hoi4_act_batch",
                "arguments": {
                    "dry_run": True,
                    "decisions": [
                        {"operation": "military.frontline_options", "parameter": 1},
                        {"operation": "military.frontline_create", "parameter": 1, "secondary": 1},
                    ],
                },
            },
        })
        self.assertFalse(dry_batch_rep["result"]["isError"])
        dry_batch = json.loads(dry_batch_rep["result"]["content"][0]["text"])
        self.assertEqual(dry_batch["status"], "dry_run_ok")
        self.assertEqual(dry_batch["checks"][0]["status"], "ok")
        self.assertEqual(dry_batch["checks"][1]["status"], "depends_on_prior_step")
        self.assertEqual(dry_batch["checks"][1]["depends_on"], "military.frontline_options")
        self.assertEqual(rt.session.record["actions"], actions_before)

        # 3) Batch dry_run=True rejects invalid action with decision_feedback and zero mutation
        dry_bad = rt.act_batch([
            {"operation": "time.wait", "days": 1},
            {"operation": "research.start", "parameter": 0, "secondary": 999},
        ], dry_run=True)
        self.assertEqual(dry_bad["status"], "dry_run_rejected")
        self.assertEqual(dry_bad["checks"][1]["status"], "rejected")
        self.assertIn("RESEARCH_START_CANDIDATE_NOT_ELIGIBLE", dry_bad["checks"][1]["reason"])
        self.assertIn("feedback", dry_bad["checks"][1])
        self.assertEqual(rt.session.record["actions"], actions_before)

    def test_auto_quote_prefetch_decisions_and_air_and_fallback_on_failure(self):
        import episode

        rt = self._runtime()
        rt.attach_session("h", 42, "out")
        st = rt.session.state
        st["snapshot"]["session"] = 1
        st["snapshot"]["capabilities"]["actions"]["allowed"].extend([
            "decisions.describe",
            "decisions.select",
            "air.region_options",
            "air.assign_region",
        ])
        st["politics"]["decisions"] = {
            "available": True,
            "catalog_complete": True,
            "capability_catalog_version": 1,
            "supported_actions": ["decisions.describe", "decisions.select"],
            "decisions": [
                {"id": 701, "key": "mefo_bills_extension", "normal_select_supported": True, "can_select": True}
            ],
        }
        st["military"]["air"] = {
            "available": True,
            "capability_catalog_version": 1,
            "supported_actions": ["air.region_options", "air.assign_region"],
            "wings": [{"id": "0000000000000a01"}],
        }

        orig_step = rt.session.step

        def _quote_step(payload):
            dec = payload["decision"]
            episode.validate_decision(rt.session.state, dec)
            res = orig_step(payload)
            snap = rt.session.state["snapshot"]
            ctx = {
                "session": snap.get("session"),
                "world": copy.deepcopy(snap.get("world")),
                "action_revision": snap.get("action_revision"),
            }
            if dec["operation"] == "decisions.describe":
                rt.session.state["decision_details"] = {
                    "available": True,
                    "decision_id": dec["parameter"],
                    "key": "mefo_bills_extension",
                    "context": ctx,
                }
            elif dec["operation"] == "air.region_options":
                rt.session.state["air_region_options"] = {
                    "wing_id": dec["unit"],
                    "complete": True,
                    "can_unassign": True,
                    "regions": [{"id": 55, "can_assign": True}],
                    "context": ctx,
                }
            return res

        rt.session.step = _quote_step

        # 1) auto_quote=False fails cleanly because decision_details is missing
        with self.assertRaisesRegex(ValueError, "DECISION_DESCRIPTION_REQUIRED_OR_STALE_OR_INELIGIBLE"):
            rt.act_single({"operation": "decisions.select", "parameter": "mefo_bills_extension", "auto_quote": False})

        # 2) auto_quote=True (default) prefetches decisions.describe then selects decision cleanly
        sel_res = rt.act_single({"operation": "decisions.select", "parameter": "mefo_bills_extension"})
        self.assertEqual(sel_res["status"], "ok")
        self.assertEqual(sel_res["auto_prefetched_quote"], "decisions.describe")
        self.assertEqual([d["op"] for d in sel_res["dispatched"]], ["decisions.describe", "decisions.select"])
        self.assertEqual(sel_res["resolved_aliases"][0]["resolved_id"], 701)

        # 3) air.assign_region auto-prefetches air.region_options
        air_res = rt.act_single({"operation": "air.assign_region", "unit": "0000000000000a01", "secondary": 55})
        self.assertEqual(air_res["status"], "ok")
        self.assertEqual(air_res["auto_prefetched_quote"], "air.region_options")
        self.assertEqual([d["op"] for d in air_res["dispatched"]], ["air.region_options", "air.assign_region"])

        # 4) When prefetched quote still leaves target ineligible, normal validation rejects cleanly with decision_feedback
        err_rep = mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0",
            "id": 30,
            "method": "tools/call",
            "params": {
                "name": "hoi4_act",
                "arguments": {"operation": "air.assign_region", "unit": "0000000000000a01", "secondary": 999},
            },
        })
        self.assertTrue(err_rep["result"]["isError"])
        err_obj = json.loads(err_rep["result"]["content"][0]["text"])
        self.assertIn("AIR_REGION_OPTIONS_REQUIRED_OR_STALE", err_obj["error"])
        self.assertIn("hint", err_obj)

    def test_advisory_staff_notes_for_prewar_offensive_and_declare_war_readiness(self):
        import episode

        rt = self._runtime()
        rt.attach_session("h", 42, "out")
        st = rt.session.state
        st["snapshot"]["session"] = 1
        st["snapshot"]["capabilities"]["actions"]["allowed"].extend(["military.offensive_create", "diplomacy.declare_war"])
        st["military"]["armies"] = {
            "available": True,
            "catalog_complete": True,
            "capability_catalog_version": 1,
            "supported_actions": ["military.offensive_create"],
            "targets": [
                {
                    "index": 1,
                    "id": "a01",
                    "members": ["u1"],
                    "battle_plan_tree": {"available": True, "orders": []},
                }
            ],
        }
        snap = st["snapshot"]
        ctx = {"session": snap.get("session"), "world": copy.deepcopy(snap["world"]), "action_revision": snap["action_revision"]}
        st["offensive_options"] = {
            "army_index": 1,
            "army_id": "a01",
            "context": ctx,
            "options": [
                {
                    "index": 1,
                    "province": 333,
                    "controller": 10,
                    "controller_tag": "POL",
                    "at_war_with_controller": False,
                    "public_context": {"state_name": "Posen"},
                }
            ],
        }
        st["politics"].setdefault("diplomacy", {}).update({
            "available": True,
            "supported_actions": ["diplomacy.declaration_options", "diplomacy.declare_war"],
            "declaration": {"available": True},
            "targets": [{"country_id": 10, "tag": "POL", "name": "Poland"}],
        })
        st["declaration_options"] = {
            "available": True,
            "complete": True,
            "target_country_id": 10,
            "at_war": False,
            "context": ctx,
            "frontier": {"available": True, "complete": True, "borders": [{"own_province": 111, "enemy_province": 333}]},
            "options": [{"index": 1, "can_declare": True}],
        }

        orig_step = rt.session.step

        def _val_step(payload):
            episode.validate_decision(rt.session.state, payload["decision"])
            return orig_step(payload)

        rt.session.step = _val_step

        # 1) Pre-war offensive_create succeeds with non-blocking PREWAR_OFFENSIVE_PLANNING_ARROW in staff_notes
        off_res = rt.act_single({"operation": "military.offensive_create", "parameter": 1, "secondary": 1})
        self.assertEqual(off_res["status"], "ok")
        off_notes = [n for n in off_res.get("staff_notes", []) if n.get("code") == "PREWAR_OFFENSIVE_PLANNING_ARROW"]
        self.assertEqual(len(off_notes), 1)
        self.assertTrue(off_notes[0]["advisory"])
        self.assertFalse(off_notes[0]["blocking"])

        # Refresh declaration_options context after rev bump
        snap2 = st["snapshot"]
        st["declaration_options"]["context"] = {
            "session": snap2.get("session"),
            "world": copy.deepcopy(snap2["world"]),
            "action_revision": snap2["action_revision"],
        }

        # 2) declare_war without frontline succeeds in advisory mode with WAR_DECLARATION_WITHOUT_FRONTLINE in staff_notes
        war_res = rt.act_single({"operation": "diplomacy.declare_war", "parameter": "POL", "secondary": 1})
        self.assertEqual(war_res["status"], "ok")
        war_notes = [n for n in war_res.get("staff_notes", []) if n.get("code") == "WAR_DECLARATION_WITHOUT_FRONTLINE"]
        self.assertEqual(len(war_notes), 1)
        self.assertTrue(war_notes[0]["advisory"])
        self.assertFalse(war_notes[0]["blocking"])

    def test_capitulation_planner_wired_across_calculate_summary_overview_and_dashboard(self):
        import hoi4_calculators

        rt = self._runtime()
        rt.attach_session("h", 42, "out")
        st = rt.session.state
        st["research"]["country"] = {"tag": "CHI"}
        st["politics"]["diplomacy"] = {
            "available": True,
            "war_opponents": [{"country_id": 10, "tag": "JAP", "at_war": True}],
            "targets": [{"country_id": 10, "tag": "JAP", "at_war": True}],
        }
        st["military"]["war_context"] = {"at_war": True, "opponents": [{"tag": "JAP"}]}
        st["world_live"] = {
            "available": True,
            "countries": [
                {"tag": "CHI", "is_major": False, "war_support": 0.6},
                {"tag": "JAP", "is_major": True, "war_support": 0.7, "ideas": []},
            ],
        }
        # Synthetic map override so test stays self-contained regardless of local game install
        syn = {
            "player_tag": "CHI",
            "target_tag": "JAP",
            "core_provinces": [
                {"province_id": 1182, "city_name": "Tokyo", "state_id": 282, "state_name": "Kanto", "vp": 50, "controller_tag": "JAP", "is_capital": True, "is_port": True},
                {"province_id": 1195, "city_name": "Osaka", "state_id": 531, "state_name": "Kansai", "vp": 30, "controller_tag": "JAP", "is_port": True},
            ],
            "player_provinces": [4001],
            "edges": [(4001, 1182, "sea"), (1182, 1195, "land")],
        }
        rep = mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "hoi4_calculate", "arguments": {"calculator": "capitulation_planner", "params": {"synthetic_override": syn}}},
        })
        self.assertFalse(rep["result"]["isError"])
        cap = json.loads(rep["result"]["content"][0]["text"])
        self.assertTrue(cap["available"])
        self.assertEqual(cap["target_tag"], "JAP")
        self.assertEqual(cap["recommended_strategy"], "special_event_victory")
        self.assertAlmostEqual(cap["effective_surrender_limit"], 0.8, places=3)

        # all_summary automatically runs capitulation_planner when at war
        sum_rep = mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": "hoi4_calculate", "arguments": {"calculator": "all_summary", "params": {"capitulation_planner": {"synthetic_override": syn}}}},
        })
        self.assertFalse(sum_rep["result"]["isError"])
        all_sum = json.loads(sum_rep["result"]["content"][0]["text"])
        self.assertIn("capitulation_planner", all_sum)
        self.assertTrue(all_sum["capitulation_planner"]["available"])
        self.assertEqual(all_sum["capitulation_planner"]["target_tag"], "JAP")

        # hoi4://calc/overview renders section 11
        ov_rep = mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0", "id": 3, "method": "resources/read",
            "params": {"uri": "hoi4://calc/overview"},
        })
        self.assertIn("capitulation_planner", ov_rep["result"]["contents"][0]["text"])

        # optimal_dashboard includes `capitulation` when live runtime map + war/war_plan exist
        st["map"] = {
            "available": True,
            "own_country_id": 1,
            "own_tag": "CHI",
            "countries": {"1": "CHI", "2": "JAP"},
            "terrains": ["plains", "urban"],
            "state_cores": {"282": [2], "531": [2], "613": [1]},
            "provinces": [
                {"id": 4001, "s": 613, "o": 1, "c": 1, "vp": 20, "coast": True, "port": True, "t": 1, "e": []},
                {"id": 1182, "s": 282, "o": 2, "c": 2, "vp": 50, "coast": True, "port": True, "t": 1, "e": [[1195, 0]]},
                {"id": 1195, "s": 531, "o": 2, "c": 2, "vp": 30, "coast": True, "port": True, "t": 0, "e": [[1182, 0]]},
            ],
        }
        st["world_live"] = {
            "available": True,
            "countries": [
                {"country_id": 1, "tag": "CHI", "capital_state_id": 613, "war_support_raw": "70000", "ideas": [], "at_war": True, "war_enemy_tags": ["JAP"]},
                {"country_id": 2, "tag": "JAP", "capital_state_id": 282, "war_support_raw": "80000", "ideas": [], "at_war": True, "war_enemy_tags": ["CHI"]},
            ],
        }
        st["strategic_plan"] = {"current_plan": {"war_plan": [{"target_tag": "JAP", "casus_belli": "focus", "expected_enemies": []}]}}
        dash = hoi4_calculators.build_optimal_dashboard(st)
        self.assertIn("capitulation", dash)
        for k in ("target_tag", "recommended_strategy", "effective_surrender_limit", "current_surrender_progress", "special_events", "top_targets"):
            self.assertIn(k, dash["capitulation"])

    def test_act_batch_wait_over_720h_army_training_split_and_decisions_describe_preservation(self):
        rt = self._runtime()
        rt.attach_session("h", 42, "out", max_hours=5000)
        rt.read_briefing("summary")
        st = rt.session.state
        st["snapshot"]["capabilities"]["actions"]["allowed"].extend([
            "military.army_training", "military.army_assign", "decisions.describe",
        ])
        st["military"]["units"] = [
            {"id": "00000000000000a1", "province": 100, "destination": 0, "combat": {"memberships": 0}, "exercise": {}},
        ]
        st["military"]["armies"] = {
            "available": True,
            "catalog_complete": True,
            "capability_catalog_version": 1,
            "supported_actions": ["military.army_training", "military.army_assign"],
            "targets": [
                {
                    "index": 4, "id": "army04", "members": ["u1", "u2", "u3"], "eligible": False, "can_receive_unit": False,
                    "training": {"enabled": True, "can_request_start": False, "can_request_stop": True},
                },
            ],
        }
        st["politics"]["decisions"] = {
            "available": True, "catalog_complete": True, "capability_catalog_version": 1,
            "supported_actions": ["decisions.describe"],
            "decisions": [{"id": 101, "key": "dec_101"}, {"id": 102, "key": "dec_102"}],
        }

        dispatched_chunks = []

        def _custom_step(payload):
            dispatched_chunks.append(payload)
            decs = payload.get("batch") or [payload.get("decision")]
            rt.session.record["actions"] += len(decs)
            # Simulate PlayerSession replacing session.state["decision_details"] on each capture!
            rt.session.state.pop("decision_details", None)
            for d in decs:
                op = d["operation"]
                if op == "military.army_training":
                    if d["secondary"] == 0:
                        t4 = rt.session.state["military"]["armies"]["targets"][0]
                        t4["training"]["enabled"] = False
                        t4["can_receive_unit"] = True
                        t4["eligible"] = True
                    rt.session.record["steps"].append({"operation": op, "decision": d, "status": "completed"})
                elif op == "military.army_assign":
                    # Must validate against refreshed state AFTER army_training chunk!
                    t4 = rt.session.state["military"]["armies"]["targets"][0]
                    self.assertTrue(t4["can_receive_unit"])
                    t4["members"].append(d["unit"])
                    rt.session.record["steps"].append({"operation": op, "decision": d, "status": "completed"})
                elif op == "decisions.describe":
                    did = d["parameter"]
                    rt.session.state["decision_details"] = {"decision_id": did, "key": f"dec_{did}", "cost": 25 * did}
                    rt.session.record["steps"].append({"operation": op, "decision": d, "status": "completed"})
                elif op == "time.wait":
                    h = int(d["parameter"])
                    self.assertLessEqual(h, 720)
                    before_raw = int(rt.session.state["snapshot"]["state"]["date"]["raw"])
                    after_raw = before_raw + h
                    rt.session.state["snapshot"]["state"]["date"]["raw"] = after_raw
                    rt.session.record["charged_hours"] += h
                    rt.session.record["steps"].append({
                        "operation": op, "decision": d, "status": "observed",
                        "before_raw": before_raw, "after_raw": after_raw,
                    })
                else:
                    rt.session.record["steps"].append({"operation": op, "decision": d, "status": "completed"})
                rt.session.live_revision += 1
                rt.session.state["snapshot"]["action_revision"] = rt.session.live_revision
            return None

        rt.session.step = _custom_step

        # 1) [army_training(4, 0), army_assign(0, 4, unit=...)] splits across chunks & succeeds
        tr_res = rt.act_batch([
            {"operation": "military.army_training", "parameter": 4, "secondary": 0},
            {"operation": "military.army_assign", "parameter": 0, "secondary": 4, "unit": "00000000000000a1"},
        ])
        self.assertEqual(tr_res["status"], "ok")
        self.assertEqual(tr_res["chunks_executed"], 2)

        # 2) Consecutive decisions.describe + time.wait(days=32 -> 768h) preserves ALL decision_details & chunks >720h
        b_res = rt.act_batch([
            {"operation": "decisions.describe", "parameter": 101},
            {"operation": "decisions.describe", "parameter": 102},
            {"operation": "time.wait", "days": 32},
        ])
        self.assertEqual(b_res["status"], "ok")
        self.assertEqual(b_res["chunks_executed"], 4)  # desc(101), desc(102), wait(720), wait(48)
        self.assertEqual(rt.session.record["charged_hours"], 768)
        self.assertEqual(len(b_res.get("batch_decision_details") or []), 2)
        self.assertEqual([d["decision_id"] for d in b_res["batch_decision_details"]], [101, 102])
        self.assertEqual(b_res["cached_options"]["decision_details"]["decision_id"], 102)

    def test_army_fill_secondary_max_divisions_to_add_and_native_fields(self):
        rt = self._runtime()
        rt.attach_session("h", 42, "out")
        st = rt.session.state
        st["snapshot"]["capabilities"]["actions"]["allowed"].append("military.army_assign")
        st["military"]["units"] = [
            # Stationary unassigned units with native zero-id & non-1 action code
            {"id": "00000000000000b1", "province": 10, "destination": 0, "action": {"code": 0}, "army_id": "0000000000000000", "combat": {"memberships": 0}, "exercise": {}},
            {"id": "00000000000000b2", "province": 10, "destination": 0, "action": {"code": 2}, "combat": {"memberships": 0}, "exercise": {"army": {"id": "0000000000000000"}}},
            {"id": "00000000000000b3", "province": 10, "destination": 0, "combat": {"memberships": 0}, "exercise": {}},
        ]
        st["military"]["commanders"] = {
            "available": True,
            "targets": [{"index": 1, "leader": {"id": "gen04", "max_divisions": 24}}],
        }
        st["military"]["armies"] = {
            "available": True,
            "supported_actions": ["military.army_assign"],
            "targets": [
                {
                    "index": 4,
                    "id": "army04",
                    "members": ["u1", "u2", "u3"],
                    "member_count": 3,
                    "eligible": False,
                    "can_receive_unit": True,
                    "leader_ref": "gen04",
                }
            ],
        }
        orig_step = rt.session.step

        def _assign_step(payload):
            decs = payload.get("batch") or [payload.get("decision")]
            for d in decs:
                if d["operation"] == "military.army_assign":
                    uid = d["unit"]
                    for u in st["military"]["units"]:
                        if u["id"] == uid:
                            u["exercise"] = {"army": {"id": "army04"}}
                    st["military"]["armies"]["targets"][0]["members"].append(uid)
            return orig_step(payload)

        rt.session.step = _assign_step

        # army_fill(4, 1) adds exactly 1 division to army 4
        res1 = rt.act_single({"operation": "military.army_fill", "parameter": 4, "secondary": 1})
        self.assertEqual(res1["status"], "ok")
        self.assertEqual(len(res1["dispatched"]), 1)
        self.assertEqual(len(st["military"]["armies"]["targets"][0]["members"]), 4)

        # army_fill(4, 0) fills all remaining unassigned units up to cap
        res2 = rt.act_single({"operation": "military.army_fill", "parameter": 4, "secondary": 0})
        self.assertEqual(res2["status"], "ok")
        self.assertEqual(len(res2["dispatched"]), 2)
        self.assertEqual(len(st["military"]["armies"]["targets"][0]["members"]), 6)

    def test_build_digest_reconciles_completed_focus_and_law_milestones(self):
        rt = self._runtime()
        rt.attach_session("h", 42, "out")
        st = rt.session.state
        st["snapshot"]["state"]["date"] = {"year": 1936, "month": 3, "day": 15, "hour": 1, "raw": 1800}
        rt.memory.record_milestones(
            "focus_scheduler",
            [{"id": "focus_GER_rhineland", "label": "Start GER_rhineland", "date": "1936-03-01", "category": "focus"}],
            current_date="1936-02-01",
        )
        rt.memory.record_milestones(
            "pp_scheduler",
            [{"id": "pp_war_economy", "label": "Enact war_economy", "date": "1936-03-05", "category": "law"}],
            current_date="1936-02-01",
        )
        st["focus"]["completed_focuses"] = ["GER_rhineland"]
        st["politics"]["laws"] = [{"group": "economy", "key": "war_economy", "name": "war_economy", "installed": True}]

        dig = rt.observe_digest(detail="delta")["digest"]
        self.assertNotIn("schedule_milestones_due", dig.get("alerts", {}))
        self.assertEqual(rt.memory.active_schedules, {})

    def test_observation_stale_auto_resyncs_without_resending_for_act_and_batch(self):
        rt = self._runtime()
        rt.attach_session("h", 42, "out", max_actions=50)
        step_calls = {"count": 0}
        orig_step = rt.session.step

        def _counting_step(payload):
            step_calls["count"] += 1
            return orig_step(payload)

        rt.session.step = _counting_step

        # 1) Stale single call -> auto_resynced=True, NO resend (step_calls==1), immediate retry succeeds
        rt.session.live_revision = 31
        err1 = mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "hoi4_act", "arguments": {"operation": "focus.select", "parameter": 401}},
        })
        self.assertTrue(err1["result"]["isError"])
        e1 = json.loads(err1["result"]["content"][0]["text"])
        self.assertEqual(e1["code"], "OBSERVATION_STALE_SNAPSHOT")
        self.assertTrue(e1["auto_resynced"])
        self.assertEqual(e1["action_revision"], 31)
        self.assertEqual(step_calls["count"], 1)
        self.assertEqual(rt.session.record["actions"], 0)

        ok1 = mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": "hoi4_act", "arguments": {"operation": "focus.select", "parameter": 401}},
        })
        self.assertFalse(ok1["result"]["isError"])
        self.assertEqual(json.loads(ok1["result"]["content"][0]["text"])["status"], "ok")

        # 2) Stale batch call -> auto_resynced=True, NO resend, immediate retry succeeds
        rt.session.live_revision = 44
        before_calls = step_calls["count"]
        err2 = mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0", "id": 3, "method": "tools/call",
            "params": {"name": "hoi4_act_batch", "arguments": {"decisions": [{"operation": "focus.select", "parameter": 401}]}},
        })
        self.assertTrue(err2["result"]["isError"])
        e2 = json.loads(err2["result"]["content"][0]["text"])
        self.assertEqual(e2["code"], "OBSERVATION_STALE_SNAPSHOT")
        self.assertTrue(e2["auto_resynced"])
        self.assertEqual(e2["action_revision"], 44)
        self.assertEqual(step_calls["count"], before_calls + 1)

        ok2 = mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0", "id": 4, "method": "tools/call",
            "params": {"name": "hoi4_act_batch", "arguments": {"decisions": [{"operation": "focus.select", "parameter": 401}]}},
        })
        self.assertFalse(ok2["result"]["isError"])
        self.assertEqual(json.loads(ok2["result"]["content"][0]["text"])["status"], "ok")

    def test_macro_params_schema_and_frontline_delete_docs(self):
        rt = self._runtime()
        tools_rep = mcp_server.handle_rpc_request(rt, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        tools = {t["name"]: t for t in tools_rep["result"]["tools"]}

        macro_desc = tools["hoi4_macro"]["inputSchema"]["properties"]["params"]["description"]
        for expected in (
            "organize_command_hierarchy",
            "garrison_unguarded_ports",
            "army_index",
            "max_states",
            "settings_mask",
            "cover_wartime_frontlines",
            "army_indices",
            "dismiss_non_decision_popups",
            "apply_production_plan",
            "assignments",
            "use_calculator",
            "target_days",
            "priority_weights",
            "prepare_border_frontline",
            "target_tag",
            "target_country_id",
            "assign_air_theater",
            "region_id",
            "wing_ids",
            "idle_fighters",
            "idle_all",
            "missions",
        ):
            self.assertIn(expected, macro_desc)

        act_desc = tools["hoi4_act"]["description"]
        self.assertIn("max_divisions_to_add_or_0", act_desc)
        self.assertIn("military.frontline_delete", act_desc)
        self.assertIn("military.frontline_create", act_desc)
        self.assertIn("native_type=5", act_desc)
        self.assertIn("fallback=true", act_desc)

        calc_desc = tools["hoi4_calculate"]["description"]
        self.assertIn("capitulation_planner", calc_desc)
        self.assertIn("encirclement_planner", calc_desc)
        self.assertIn("early_war_roi_planner", calc_desc)
        self.assertIn("xp_optimizer", calc_desc)
        self.assertIn("aid_and_market_optimizer", calc_desc)
        calc_params_desc = tools["hoi4_calculate"]["inputSchema"]["properties"]["params"]["description"]
        for pkey in (
            "target_tag",
            "collaboration_pct",
            "assume_naval_capability",
            "include_allies_front",
            "max_cut_size",
            "max_front_depth",
            "min_pocket_size",
            "max_opportunities",
            "candidate_tags",
            "include_overseas",
            "max_targets",
            "current_world_tension_pct",
            "justify_base_days",
            "target_domain",
            "target_xp",
            "target_army_xp",
            "target_navy_xp",
            "target_air_xp",
            "prefer_zero_attrition",
            "target_equipment",
            "market_civ_cap",
            "market_price_markup",
            "include_training_deficit_signal",
        ):
            self.assertIn(pkey, calc_params_desc)

    def test_encirclement_planner_wired_across_calculate_summary_overview_and_dashboard(self):
        import hoi4_calculators

        rt = self._runtime()
        rt.attach_session("h", 42, "out")
        st = rt.session.state
        st["research"]["country"] = {"id": 1, "tag": "CHI"}
        st["map"] = {
            "available": True,
            "own_country_id": 1,
            "own_tag": "CHI",
            "countries": {"1": "CHI", "2": "JAP"},
            "terrains": ["plains", "hills"],
            "state_cores": {"608": [1], "609": [1], "597": [2], "598": [2]},
            "provinces": [
                # Own mainland anchor (state 608) + salient neck (102 -> 103 in state 609) at 1-tile bottleneck risk
                {"id": 100, "s": 608, "o": 1, "c": 1, "vp": 20, "coast": False, "port": False, "t": 0, "e": [[101, 0], [102, 0]]},
                {"id": 101, "s": 609, "o": 1, "c": 1, "vp": 5, "coast": False, "port": False, "t": 0, "e": [[100, 0], [201, 0]]},
                {"id": 102, "s": 609, "o": 1, "c": 1, "vp": 1, "coast": False, "port": False, "t": 0, "e": [[100, 0], [103, 0], [201, 0]]},
                {"id": 103, "s": 609, "o": 1, "c": 1, "vp": 1, "coast": False, "port": False, "t": 0, "e": [[102, 0], [202, 0]]},
                # Enemy anchor (200 in state 597) -> 1-tile pincer cut (201) -> 2-tile pocket (202, 203), plus isolated pocket (210)
                {"id": 200, "s": 597, "o": 2, "c": 2, "vp": 30, "coast": False, "port": False, "t": 0, "e": [[201, 0]]},
                {"id": 201, "s": 598, "o": 2, "c": 2, "vp": 2, "coast": False, "port": False, "t": 0, "e": [[200, 0], [101, 0], [102, 0], [202, 0]]},
                {"id": 202, "s": 598, "o": 2, "c": 2, "vp": 3, "coast": False, "port": False, "t": 0, "e": [[201, 0], [203, 0], [103, 0]]},
                {"id": 203, "s": 598, "o": 2, "c": 2, "vp": 2, "coast": False, "port": False, "t": 0, "e": [[202, 0]]},
                {"id": 210, "s": 598, "o": 2, "c": 2, "vp": 5, "coast": False, "port": False, "t": 0, "e": [[100, 0]]},
            ],
        }
        st["military"]["units"] = [
            {"id": "00000000000000a1", "province": 101, "org_ratio": 0.9, "supply_ratio": 0.9, "combat": {"memberships": 0}},
            {"id": "00000000000000a2", "province": 103, "org_ratio": 0.9, "supply_ratio": 0.9, "combat": {"memberships": 0}},
        ]

        # Peacetime: all_summary skips encirclement_planner unless explicitly requested
        peace_sum = json.loads(mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "hoi4_calculate", "arguments": {"calculator": "all_summary"}},
        })["result"]["content"][0]["text"])
        self.assertFalse(peace_sum["encirclement_planner"]["available"])
        self.assertEqual(peace_sum["encirclement_planner"]["reason"], "PEACETIME_NOT_AT_WAR")
        self.assertNotIn("encirclement", hoi4_calculators.build_optimal_dashboard(st))

        # Activate war state
        st["politics"]["diplomacy"] = {
            "available": True,
            "war_opponents": [{"country_id": 2, "tag": "JAP", "at_war": True}],
            "targets": [{"country_id": 2, "tag": "JAP", "at_war": True}],
        }
        st["military"]["war_context"] = {"at_war": True, "opponents": [{"tag": "JAP"}]}
        st["world_live"] = {
            "available": True,
            "countries": [
                {"country_id": 1, "tag": "CHI", "capital_state_id": 608, "at_war": True, "war_enemy_tags": ["JAP"]},
                {"country_id": 2, "tag": "JAP", "capital_state_id": 597, "at_war": True, "war_enemy_tags": ["CHI"]},
            ],
        }

        rep = mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": "hoi4_calculate", "arguments": {"calculator": "encirclement_planner"}},
        })
        self.assertFalse(rep["result"]["isError"])
        enc = json.loads(rep["result"]["content"][0]["text"])
        self.assertTrue(enc["available"])
        self.assertEqual(enc["data_source"], "live_runtime_memory")
        self.assertEqual(len(enc["already_cut_off_pockets"]), 1)
        self.assertEqual(enc["already_cut_off_pockets"][0]["pocket_provinces"], [210])
        self.assertTrue(enc["top_encirclement_opportunities"])
        self.assertEqual(enc["top_encirclement_opportunities"][0]["cut_provinces"], [201])
        self.assertTrue(enc["own_encirclement_risks"])
        self.assertEqual(enc["own_encirclement_risks"][0]["severity"], "critical")
        self.assertEqual(rt.session.record["actions"], 0)

        # all_summary auto-runs encirclement_planner at war
        war_sum = json.loads(mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0", "id": 3, "method": "tools/call",
            "params": {"name": "hoi4_calculate", "arguments": {"calculator": "all_summary"}},
        })["result"]["content"][0]["text"])
        es = war_sum["encirclement_planner"]
        self.assertTrue(es["available"])
        self.assertEqual(es["already_cut_off_count"], 1)
        self.assertEqual(es["top_opportunity"]["cut_provinces"], [201])
        self.assertEqual(es["own_risks_count"], 1)
        self.assertEqual(es["critical_own_risk"]["bottleneck_provinces"], [102])

        # hoi4://calc/overview renders section 12
        ov_rep = mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0", "id": 4, "method": "resources/read",
            "params": {"uri": "hoi4://calc/overview"},
        })
        ov_md = ov_rep["result"]["contents"][0]["text"]
        self.assertIn("## 12. Encirclement & Anti-Pocket Planner (`encirclement_planner`)", ov_md)

        # optimal_dashboard includes `encirclement` when at_war=True
        dash = hoi4_calculators.build_optimal_dashboard(st)
        self.assertIn("encirclement", dash)
        self.assertEqual(dash["encirclement"]["already_cut_off_count"], 1)
        self.assertEqual(dash["encirclement"]["top_opportunity"]["cut_provinces"], [201])
        self.assertEqual(dash["encirclement"]["own_risks_count"], 1)
        self.assertEqual(dash["encirclement"]["critical_own_risk"]["bottleneck_provinces"], [102])

    def test_army_fill_on_fallback_and_area_defense_armies_without_plan_assign(self):
        rt = self._runtime()
        rt.attach_session("h", 42, "out")
        st = rt.session.state
        st["snapshot"]["capabilities"]["actions"]["allowed"].extend(["military.army_assign", "military.plan_assign"])
        st["military"]["units"] = [
            {"id": "00000000000000f1", "province": 10, "destination": 0, "combat": {"memberships": 0}, "exercise": {}},
            {"id": "00000000000000f2", "province": 10, "destination": 0, "combat": {"memberships": 0}, "exercise": {}},
            {"id": "00000000000000f3", "province": 10, "destination": 0, "combat": {"memberships": 0}, "exercise": {}},
        ]
        st["military"]["commanders"] = {
            "available": True,
            "targets": [{"index": 1, "leader": {"id": "gen01", "max_divisions": 24}}],
        }
        st["military"]["armies"] = {
            "available": True,
            "supported_actions": ["military.army_assign", "military.plan_assign"],
            "targets": [
                {
                    "index": 1,
                    "id": "army_fallback",
                    "members": ["u_fb"],
                    "member_count": 1,
                    "eligible": False,
                    "can_receive_unit": True,
                    "leader_ref": "gen01",
                    "frontline_roots": {"available": True, "orders": []},
                    "battle_plan_tree": {
                        "available": True,
                        "orders": [{"id": 501, "native_type": 2, "auxiliary": False, "fallback": True, "assigned_units": ["u_fb"]}],
                    },
                },
                {
                    "index": 2,
                    "id": "army_areadef",
                    "members": ["u_ad"],
                    "member_count": 1,
                    "eligible": False,
                    # Omit can_receive_unit to verify fallback/area-defense allowance when eligible=False
                    "training": {"enabled": False, "until_trained": False, "all_members_owned_flat": True},
                    "frontline_roots": {"available": True, "orders": []},
                    "battle_plan_tree": {
                        "available": True,
                        "orders": [{"id": 502, "native_type": 5, "auxiliary": False, "fallback": False, "assigned_units": ["u_ad"]}],
                    },
                },
                {
                    "index": 3,
                    "id": "army_front",
                    "members": ["u_fr"],
                    "member_count": 1,
                    "eligible": False,
                    "can_receive_unit": True,
                    "frontline_roots": {"available": True, "orders": [{"id": 77, "provinces": [10]}]},
                    "battle_plan_tree": {
                        "available": True,
                        "orders": [{"id": 77, "native_type": 2, "auxiliary": False, "fallback": False, "assigned_units": ["u_fr"]}],
                    },
                },
            ],
        }
        orig_step = rt.session.step

        def _fill_step(payload):
            decs = payload.get("batch") or [payload.get("decision")]
            for d in decs:
                if d["operation"] == "military.army_assign":
                    uid = d["unit"]
                    tgt = next(t for t in st["military"]["armies"]["targets"] if t["index"] == d["secondary"])
                    tgt["members"].append(uid)
                    for u in st["military"]["units"]:
                        if u["id"] == uid:
                            u["exercise"] = {"army": {"id": tgt["id"]}}
            return orig_step(payload)

        rt.session.step = _fill_step

        # 1) Fallback army fills without military.plan_assign
        res_fb = rt.act_single({"operation": "military.army_fill", "parameter": 1, "secondary": 1})
        self.assertEqual(res_fb["status"], "ok")
        self.assertEqual([d["op"] for d in res_fb["dispatched"]], ["military.army_assign"])
        self.assertIn("00000000000000f1", st["military"]["armies"]["targets"][0]["members"])

        # 2) Area-defense army fills without military.plan_assign
        res_ad = rt.act_single({"operation": "military.army_fill", "parameter": 2, "secondary": 1})
        self.assertEqual(res_ad["status"], "ok")
        self.assertEqual([d["op"] for d in res_ad["dispatched"]], ["military.army_assign"])
        self.assertIn("00000000000000f2", st["military"]["armies"]["targets"][1]["members"])

        # 3) Standard frontline_roots army still attaches via military.plan_assign
        res_fr = rt.act_single({"operation": "military.army_fill", "parameter": 3, "secondary": 1})
        self.assertEqual(res_fr["status"], "ok")
        self.assertEqual([d["op"] for d in res_fr["dispatched"]], ["military.army_assign", "military.plan_assign"])
        self.assertEqual(res_fr["dispatched"][1]["sec"], 77)

    def test_auto_quote_prefetch_frontline_options_before_frontline_create(self):
        import episode

        rt = self._runtime()
        rt.attach_session("h", 42, "out")
        st = rt.session.state
        st["snapshot"]["session"] = 1
        st["snapshot"]["capabilities"]["actions"]["allowed"].extend([
            "military.frontline_options",
            "military.frontline_create",
        ])
        st["military"]["armies"] = {
            "available": True,
            "catalog_complete": True,
            "capability_catalog_version": 1,
            "supported_actions": ["military.frontline_options", "military.frontline_create"],
            "targets": [
                {"index": 1, "id": "0000000000000a11", "members": ["u1"], "eligible": True},
            ],
        }
        orig_step = rt.session.step

        def _front_step(payload):
            dec = payload["decision"]
            episode.validate_decision(rt.session.state, dec)
            res = orig_step(payload)
            snap = rt.session.state["snapshot"]
            ctx = {
                "session": snap.get("session"),
                "world": copy.deepcopy(snap.get("world")),
                "action_revision": snap.get("action_revision"),
            }
            if dec["operation"] == "military.frontline_options":
                rt.session.state["frontline_options"] = {
                    "available": True,
                    "army_index": dec["parameter"],
                    "army_id": "0000000000000a11",
                    "can_create": True,
                    "options": [{"index": 1, "provinces": [101], "land_adjacent_controllers": []}],
                    "context": ctx,
                }
            elif dec["operation"] == "military.frontline_create":
                rt.session.state["military"]["armies"]["targets"][0]["frontline_roots"] = {
                    "available": True,
                    "orders": [{"id": 91, "provinces": [101]}],
                }
            return res

        rt.session.step = _front_step

        # 1) auto_quote=False fails because frontline_options is missing
        with self.assertRaisesRegex(ValueError, "FRONTLINE_OPTIONS_REQUIRED_OR_STALE"):
            rt.act_single({"operation": "military.frontline_create", "parameter": 1, "secondary": 1, "auto_quote": False})

        # 2) Stale frontline_options on prior revision is auto-refreshed when auto_quote=True
        st["frontline_options"] = {
            "available": True,
            "army_index": 1,
            "army_id": "0000000000000a11",
            "can_create": True,
            "options": [{"index": 1}],
            "context": {"session": 1, "world": {"incarnation": 1}, "action_revision": 0},
        }
        ok_res = rt.act_single({"operation": "military.frontline_create", "parameter": 1, "secondary": 1})
        self.assertEqual(ok_res["status"], "ok")
        self.assertEqual(ok_res["auto_prefetched_quote"], "military.frontline_options")
        self.assertEqual([d["op"] for d in ok_res["dispatched"]], ["military.frontline_options", "military.frontline_create"])

    def test_partition_mcp_chunks_splits_consecutive_context_shifting_ops(self):
        chunks = mcp_server._partition_mcp_chunks([
            {"operation": "military.deploy", "parameter": 0, "secondary": 0},
            {"operation": "military.deploy", "parameter": 1, "secondary": 0},
            {"operation": "events.accept_popup", "parameter": 11, "secondary": 0},
            {"operation": "events.accept_popup", "parameter": 12, "secondary": 0},
            {"operation": "military.redeploy", "parameter": 0, "secondary": 201, "unit": "00000000000000a1"},
            {"operation": "military.redeploy", "parameter": 0, "secondary": 202, "unit": "00000000000000a2"},
        ])
        self.assertEqual([[d["operation"] for d in c] for c in chunks], [
            ["military.deploy"],
            ["military.deploy"],
            ["events.accept_popup"],
            ["events.accept_popup"],
            ["military.redeploy"],
            ["military.redeploy"],
        ])

        # Verify consecutive events.accept_popup + military.redeploy run cleanly across refreshed revisions
        rt = self._runtime()
        rt.attach_session("h", 42, "out")
        st = rt.session.state
        st["snapshot"]["capabilities"]["actions"]["allowed"].extend([
            "events.accept_popup", "military.redeploy",
        ])
        st["events"] = {
            "available": True,
            "popups_available": True,
            "accept_popup_available": True,
            "popups": [{"id": 11, "can_accept": True}, {"id": 12, "can_accept": True}],
        }
        st["military"]["units"] = [
            {"id": "00000000000000a1", "province": 100, "destination": 0},
            {"id": "00000000000000a2", "province": 100, "destination": 0},
        ]
        st["map"] = {
            "available": True,
            "own_country_id": 1,
            "provinces": [{"id": 201, "c": 1}, {"id": 202, "c": 1}],
        }
        seen_batch_lens = []
        orig_step = rt.session.step

        def _chunk_step(payload):
            decs = payload.get("batch") or [payload.get("decision")]
            seen_batch_lens.append(len(decs))
            return orig_step(payload)

        rt.session.step = _chunk_step
        res = rt.act_batch([
            {"operation": "events.accept_popup", "parameter": 11},
            {"operation": "events.accept_popup", "parameter": 12},
            {"operation": "military.redeploy", "parameter": 0, "secondary": 201, "unit": "00000000000000a1"},
            {"operation": "military.redeploy", "parameter": 0, "secondary": 202, "unit": "00000000000000a2"},
        ])
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["chunks_executed"], 4)
        self.assertEqual(seen_batch_lens, [1, 1, 1, 1])

    def test_early_war_xp_and_aid_market_wired_across_mcp_digest_overview_and_dashboard(self):
        import hoi4_calculators

        rt = self._runtime()
        rt.attach_session("h", 42, "out")
        st = rt.session.state
        st["research"]["country"] = {"id": 1, "tag": "CHI"}
        st["snapshot"]["state"]["player_country"] = {"id": 1, "tag": "CHI"}
        st["construction"] = {
            "civilian_factories": 10,
            "military_factories": 6,
            "available_civilian_factories": 4,
            "locations": [],
        }
        st["production"] = {
            "military_factories": 6,
            "available_military_factories": 0,
            "lines": [{"line": 0, "equipment": "infantry_equipment_1", "requested_factories": 6, "active_factories": 6, "speed_raw": 1000}],
            "fuel": {"stock_q15_raw": 32768000, "daily_net_q15_raw": 0, "capacity_q15_raw": 65536000},
        }
        st["inventory"] = {
            "available": True,
            "shortages": {
                "available": True,
                "fixed_scale": 100000,
                "entries": [{"archetype": "infantry_equipment", "deficit_raw": 150000000, "stockpile_raw": 0}],
            },
        }
        st["politics"] = {
            "fixed_scale": 100000,
            "political_power_raw": "16000000",
            "daily_political_power_raw": "200000",
            "doctrine_xp": {"available": True, "army": 12.5, "navy": 0.0, "air": 0.0},
            "advisors": {
                "available": True,
                "candidates": [
                    {
                        "id": 901,
                        "name": "Alexander von Falkenhausen",
                        "category": "army_chief",
                        "traits": ["army_chief_offensive_2"],
                        "political_power_cost_raw": 15000000,
                        "can_appoint": True,
                        "installed": False,
                    }
                ],
            },
            "diplomacy": {
                "available": True,
                "targets": [{"country_id": 2, "tag": "SHX"}, {"country_id": 3, "tag": "SOV"}],
            },
        }
        st["military"] = {
            "training": {
                "available": True,
                "army_xp_raw": 1250000,
                "army_xp_scale": 100000,
                "free_manpower": 250000,
                "templates": [{"index": 0, "name": "Infantry", "can_train": True, "required_manpower": 10000}],
            },
            "armies": {"targets": [{"index": 0, "id": "0000000000000a00", "members": ["00000000000000a1"], "exercising": False}]},
            "units": [{"id": "00000000000000a1", "province": 100, "destination": 0, "exercise": {"army": {"id": "0000000000000a00"}}}],
        }
        st["events"] = {
            "available": True,
            "popups_available": True,
            "accept_popup_available": True,
            "popups": [
                {"id": 55, "kind": "CLendLeaseAction", "title": "SOV offers Lend-Lease", "sender_tag": "SOV", "sender_country_id": 3, "can_accept": True}
            ],
        }
        st["map"] = {
            "available": True,
            "own_country_id": 1,
            "own_tag": "CHI",
            "countries": {"1": "CHI", "2": "SHX", "3": "SOV"},
            "state_cores": {"608": [1], "615": [1, 2]},
            "provinces": [
                {"id": 100, "s": 608, "o": 1, "c": 1, "vp": 20, "coast": False, "port": False, "e": [[101, 0]]},
                {"id": 101, "s": 615, "o": 2, "c": 2, "vp": 10, "coast": False, "port": False, "e": [[100, 0]]},
            ],
        }
        st["world_live"] = {
            "available": True,
            "countries": [
                {"country_id": 1, "tag": "CHI", "capital_state_id": 608, "at_war": False},
                {"country_id": 2, "tag": "SHX", "capital_state_id": 615, "at_war": False},
                {"country_id": 3, "tag": "SOV", "is_major": True, "at_war": False},
            ],
        }

        # 1) Direct MCP hoi4_calculate calls for all 3 Wave 1 calculators (zero action cost)
        ew = json.loads(mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "hoi4_calculate", "arguments": {"calculator": "early_war_roi_planner", "params": {"current_world_tension_pct": 5.0}}},
        })["result"]["content"][0]["text"])
        self.assertTrue(ew["available"])
        self.assertEqual(ew["data_source"], "live_runtime_memory")
        self.assertEqual(ew["top_target"]["tag"], "SHX")

        xp = json.loads(mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": "hoi4_calculate", "arguments": {"calculator": "xp_optimizer", "params": {"target_army_xp": 50}}},
        })["result"]["content"][0]["text"])
        self.assertTrue(xp["available"])
        self.assertEqual(xp["data_source"], "live_runtime_memory")
        self.assertIn("army", xp)

        am = json.loads(mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0", "id": 3, "method": "tools/call",
            "params": {"name": "hoi4_calculate", "arguments": {"calculator": "aid_and_market_optimizer", "params": {"market_civ_cap": 3}}},
        })["result"]["content"][0]["text"])
        self.assertTrue(am["available"])
        self.assertEqual(am["data_source"], "live_runtime_memory")
        self.assertEqual(am["pending_incoming_aid"]["acceptable_aid_count"], 1)
        self.assertEqual(rt.session.record["actions"], 0)

        # 2) all_summary includes all 3 calculators in peacetime
        all_sum = json.loads(mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0", "id": 4, "method": "tools/call",
            "params": {"name": "hoi4_calculate", "arguments": {"calculator": "all_summary"}},
        })["result"]["content"][0]["text"])
        self.assertTrue(all_sum["early_war_roi_planner"]["available"])
        self.assertEqual(all_sum["early_war_roi_planner"]["top_target_tag"], "SHX")
        self.assertTrue(all_sum["xp_optimizer"]["available"])
        self.assertAlmostEqual(all_sum["xp_optimizer"]["army_xp"], 12.5, places=1)
        self.assertTrue(all_sum["aid_and_market_optimizer"]["available"])
        self.assertEqual(all_sum["aid_and_market_optimizer"]["pending_aid_count"], 1)
        self.assertGreaterEqual(all_sum["aid_and_market_optimizer"]["market_favored_count"], 1)

        # 3) hoi4://calc/overview renders sections 13, 14, 15
        ov_md = mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0", "id": 5, "method": "resources/read",
            "params": {"uri": "hoi4://calc/overview"},
        })["result"]["contents"][0]["text"]
        self.assertIn("## 13. Early War ROI & Diplomatic Exploitation Planner (`early_war_roi_planner`)", ov_md)
        self.assertIn("## 14. Army / Navy / Air XP Optimizer (`xp_optimizer`)", ov_md)
        self.assertIn("## 15. Lend-Lease Aid & Market ROI Optimizer (`aid_and_market_optimizer`)", ov_md)

        # 4) build_optimal_dashboard includes xp, aid_market, and peacetime early_war
        dash = hoi4_calculators.build_optimal_dashboard(st)
        self.assertEqual(dash["xp"]["army_xp"], 12.5)
        self.assertIn("fastest_days_to_target", dash["xp"])
        self.assertEqual(dash["aid_market"]["pending_aid_count"], 1)
        self.assertIn("top_donor_tag", dash["aid_market"])
        self.assertGreaterEqual(dash["aid_market"]["market_favored_count"], 1)
        self.assertEqual(dash["early_war"]["top_target_tag"], "SHX")
        self.assertIn("verdict", dash["early_war"])
        self.assertIn("net_roi_score", dash["early_war"])

        # 5) state_digest emits high-SNR Top-3 alerts.recommended_calculators (zero noisy alert spam)
        dig = rt.observe_digest(detail="slim")["digest"]
        self.assertIn("xp_optimizer", dig["domains"]["politics"]["xp_calc_hint"])
        rec_list = dig["alerts"].get("recommended_calculators") or []
        self.assertLessEqual(len(rec_list), 3)
        rec_names = [r["calculator"] for r in rec_list]
        self.assertEqual(rec_names, ["aid_and_market_optimizer", "early_war_roi_planner", "xp_optimizer"])
        for _old_k in ("xp_calc_hint", "aid_market_calc_hint", "early_war_calc_hint"):
            self.assertNotIn(_old_k, dig["alerts"])

        # 6) Wartime omits early_war from dashboard and marks WARTIME_ALREADY_AT_WAR in all_summary
        st["military"]["war_context"] = {"at_war": True, "opponents": [{"tag": "SHX"}]}
        war_sum = hoi4_calculators.run_calculator(st, "all_summary")
        self.assertFalse(war_sum["early_war_roi_planner"]["available"])
        self.assertEqual(war_sum["early_war_roi_planner"]["reason"], "WARTIME_ALREADY_AT_WAR")
        war_dash = hoi4_calculators.build_optimal_dashboard(st)
        self.assertNotIn("early_war", war_dash)
        self.assertIn("xp", war_dash)
        self.assertIn("aid_market", war_dash)

    def test_wave2_calculators_16_to_19_and_market_diplomacy_integration(self):
        import tempfile
        import act as hoi4_act_mod
        import episode
        import hoi4_calculators

        rt = self._runtime()
        rt.attach_session("h", 42, "out")
        st = rt.session.state
        st["snapshot"]["session"] = 1
        st["snapshot"]["world"] = {"incarnation": 1}
        st["snapshot"]["action_revision"] = 10
        st["snapshot"]["mode"] = "singleplayer"
        st["snapshot"]["time"] = {"paused": True}
        st["snapshot"]["capabilities"] = {
            "actions": {"available": True, "allowed": ["time.advance", "time.wait", "research.start"]},
            "politics": {"available": True},
            "diplomacy": {"available": True, "improve_available": False, "stop_available": False},
            "native_groups": {"bridge": False, "diag": True},
        }
        st["research"] = {"country": {"id": 1, "tag": "CHI"}, "slot_count": 3, "slots": []}
        st["snapshot"]["state"]["player_country"] = {"id": 1, "tag": "CHI"}
        st["construction"] = {
            "civilian_factories": 15,
            "military_factories": 8,
            "available_civilian_factories": 5,
            "civilian_type": 1,
            "military_type": 2,
            "building_types": {"industrial_complex": 1, "arms_factory": 2, "infrastructure": 3},
            "locations": [
                {"id": 608, "can_queue_civilian": True, "can_queue_military": True, "decision_info": {"state_name": "Beijing", "shared_slots": {"free": 4, "total": 8}, "buildings": [{"name": "infrastructure", "level": 3}]}},
                {"id": 613, "can_queue_civilian": True, "can_queue_military": True, "decision_info": {"state_name": "Nanjing", "shared_slots": {"free": 5, "total": 10}, "buildings": [{"name": "infrastructure", "level": 4}]}},
            ],
        }
        st["production"] = {
            "military_factories": 8,
            "available_military_factories": 0,
            "lines": [{"line": 0, "equipment": "infantry_equipment_1", "requested_factories": 8, "active_factories": 8, "speed_raw": 1000}],
            "fuel": {"stock_q15_raw": 32768000, "daily_net_q15_raw": 0, "capacity_q15_raw": 65536000},
        }
        st["inventory"] = {
            "available": True,
            "entries": [
                {"equipment": "motorized_equipment_1", "quantity": 120},
                {"equipment": "train_equipment_1", "quantity": 25},
                {"equipment": "convoy_1", "quantity": 40},
            ],
            "shortages": {
                "available": True,
                "fixed_scale": 100000,
                "entries": [{"archetype": "infantry_equipment", "deficit_raw": 150000000, "stockpile_raw": 0}],
            },
        }
        st["politics"] = {
            "fixed_scale": 100000,
            "political_power_raw": "16000000",
            "daily_political_power_raw": "200000",
            "laws": [
                {"id": 10, "name": "civilian_economy", "group": "economy", "installed": True, "can_select": False},
                {"id": 11, "name": "war_economy", "group": "economy", "installed": False, "can_select": True, "cost_raw": "15000000"},
            ],
            "diplomacy": {
                "available": True,
                "catalog_complete": True,
                "capability_catalog_version": 1,
                "supported_actions": [
                    "diplomacy.improve_relations",
                    "diplomacy.stop_improving",
                    "diplomacy.request_military_access",
                    "diplomacy.send_attache",
                    "diplomacy.request_market_access",
                    "diplomacy.request_lend_lease",
                    "market.observe",
                    "market.purchase",
                ],
                "targets": [
                    {"country_id": 2, "tag": "SOV", "at_war": False, "outgoing_improve_active": False},
                    {"country_id": 3, "tag": "SPR", "at_war": False, "outgoing_improve_active": True},
                ],
            },
        }
        st["military"] = {
            "units": [{"id": "00000000000000a1", "province": 100}],
            "supply_nodes": {"available": True, "nodes": [{"province": 100, "state_id": 608, "motorization_level": 0, "can_set_motorization": True}]},
            "air": {"available": True, "wings": [{"id": "0000000000000b01", "aircraft_count": 50}]},
            "navy": {"available": True, "fleets": [{"id": "0000000000000c01", "name": "Fleet", "task_forces": [{"id": "0000000000000d01", "ships": ["destroyer_1", "battleship_1"]}]}]},
            "training": {"available": True, "free_manpower": 250000, "templates": [{"index": 0, "name": "Infantry", "required_manpower": 10000}]},
        }

        # 1) project_snapshot_capabilities keeps 1.20.1.0 unlocked + new diplomacy/market ops while blocking time.advance
        episode.project_snapshot_capabilities({"snapshot": st["snapshot"], "politics": st["politics"], "military": st["military"], "research": st["research"]})
        allowed = st["snapshot"]["capabilities"]["actions"]["allowed"]
        self.assertNotIn("time.advance", allowed)
        for op in (
            "diplomacy.improve_relations",
            "diplomacy.stop_improving",
            "diplomacy.request_military_access",
            "diplomacy.send_attache",
            "diplomacy.request_market_access",
            "diplomacy.request_lend_lease",
            "market.observe",
            "market.purchase",
        ):
            self.assertIn(op, allowed)

        # 2) All 4 new calculators (#16-#19) via hoi4_calculate, all_summary, overview, dashboard, & digest hints
        for cname in (
            "infrastructure_and_conversion_roi",
            "law_tradeoff_calculator",
            "supply_logistics_planner",
            "equipment_designer_optimizer",
        ):
            res = json.loads(mcp_server.handle_rpc_request(rt, {
                "jsonrpc": "2.0", "id": 100, "method": "tools/call",
                "params": {"name": "hoi4_calculate", "arguments": {"calculator": cname}},
            })["result"]["content"][0]["text"])
            self.assertTrue(res["available"], cname)
            self.assertEqual(res["data_source"], "live_runtime_memory")

        all_sum = hoi4_calculators.run_calculator(st, "all_summary")
        for cname in (
            "infrastructure_and_conversion_roi",
            "law_tradeoff_calculator",
            "supply_logistics_planner",
            "equipment_designer_optimizer",
        ):
            self.assertTrue(all_sum[cname]["available"])

        ov_md = mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0", "id": 101, "method": "resources/read",
            "params": {"uri": "hoi4://calc/overview"},
        })["result"]["contents"][0]["text"]
        self.assertIn("## 16. Infrastructure & Civ-to-Mil Conversion ROI (`infrastructure_and_conversion_roi`)", ov_md)
        self.assertIn("## 17. Trade, Conscription & Economy Law Tradeoffs (`law_tradeoff_calculator`)", ov_md)
        self.assertIn("## 18. Supply Logistics & Hub Motorization Planner (`supply_logistics_planner`)", ov_md)
        self.assertIn("## 19. Equipment Designer Optimizer & Fleet Audit (`equipment_designer_optimizer`)", ov_md)

        dash = hoi4_calculators.build_optimal_dashboard(st)
        for key in ("infra_conversion", "laws", "logistics", "fleet_audit"):
            self.assertIn(key, dash)
            self.assertTrue(dash[key]["available"])

        dig = rt.observe_digest(detail="slim")["digest"]
        for _noisy_k in (
            "infra_conversion_calc_hint",
            "law_tradeoff_calc_hint",
            "supply_logistics_calc_hint",
            "equipment_designer_calc_hint",
        ):
            self.assertNotIn(_noisy_k, dig["alerts"])
        rec_calcs = dig["alerts"].get("recommended_calculators") or []
        self.assertLessEqual(len(rec_calcs), 3)
        rec_names = [r["calculator"] for r in rec_calcs]
        self.assertEqual(
            rec_names,
            ["aid_and_market_optimizer", "law_tradeoff_calculator", "infrastructure_and_conversion_roi"],
        )
        all_recs = [r["calculator"] for r in hoi4_calculators.recommend_calculators_for_state(st, max_items=5)]
        self.assertIn("equipment_designer_optimizer", all_recs)

        # 3) _refresh_market_if_available on hoi4_inspect_domain('politics', 'market'), xp_optimizer, aid_and_market_optimizer, and market.purchase auto_quote
        mock_market_payload = {
            "available": True,
            "purchase_supported": True,
            "world": 1,
            "action_revision": 10,
            "active_buyer_contracts": 0,
            "pending_buyer_requests": 0,
            "market_access_targets": [{"country_id": 2, "tag": "SOV", "has_access": True, "can_request": False, "will_accept": True, "accept_score": 40}],
            "offers": [{"index": 1, "seller_country_id": 2, "seller_tag": "SOV", "has_access": True, "amount": 200, "unit_ic": 0.5, "price_level": 1, "equipment_key": "infantry_equipment_1", "equipment_name": "Infantry Equipment I"}],
            "lend_lease_archetypes": [{"index": 1, "key": "infantry_equipment"}],
            "lend_lease_targets": [{"country_id": 2, "tag": "SOV", "can_request": True, "will_accept": True, "accept_score": 50}],
            "attache_targets": [{"country_id": 3, "tag": "SPR", "has_attache": False, "can_send": True, "will_accept": True, "accept_score": 30, "pp_cost_raw": "10000000", "cp_cost_raw": "5000000"}],
        }

        with mock.patch.object(hoi4_act_mod, "act", return_value={"code": "OK", "status": "completed", "market": copy.deepcopy(mock_market_payload)}) as mock_act:
            insp = rt.inspect_domain("politics", filter_id="market")
            self.assertEqual(insp["data"]["offers"][0]["seller_tag"], "SOV")
            self.assertEqual(mock_act.call_count, 1)

            xp_res = rt.calculate("xp_optimizer")
            self.assertIn("diplomacy.send_attache", xp_res["native_action_support"]["supported"])
            self.assertTrue(any(a["operation"] == "diplomacy.send_attache" and a["parameter"] == 3 for a in xp_res["ready_actions"]))

            # Clear market and verify market.purchase auto_quote=True refreshes market.observe and packs civs/amount!
            st.pop("market", None)
            orig_step = rt.session.step

            def _validated_step(payload):
                episode.validate_decision(rt.session.state, payload["decision"])
                return orig_step(payload)

            rt.session.step = _validated_step
            buy_res = rt.act_single({"operation": "market.purchase", "parameter": 1, "civs": 4, "amount": 150})
            self.assertEqual(buy_res["status"], "ok")
            self.assertEqual(buy_res["auto_prefetched_quote"], "market.observe")
            self.assertEqual(buy_res["dispatched"][0]["op"], "market.purchase")
            self.assertEqual(buy_res["dispatched"][0]["sec"], (4 << 24) | 150)

        # 4) episode.validate_decision & act.act opcode packing (101..105) + 1.20.1.0 unlocked diplomacy validation
        base_dec = {"world": 1, "action_revision": 10, "reason": "test"}
        st["snapshot"]["action_revision"] = 10
        st["market"]["action_revision"] = 10
        self.assertEqual(episode.validate_decision(st, {**base_dec, "operation": "diplomacy.improve_relations", "parameter": 2, "secondary": 0}), ("diplomacy.improve_relations", 2, 0))
        self.assertEqual(episode.validate_decision(st, {**base_dec, "operation": "diplomacy.stop_improving", "parameter": 3, "secondary": 0}), ("diplomacy.stop_improving", 3, 0))
        self.assertEqual(episode.validate_decision(st, {**base_dec, "operation": "diplomacy.request_military_access", "parameter": 2, "secondary": 0}), ("diplomacy.request_military_access", 2, 0))
        self.assertEqual(episode.validate_decision(st, {**base_dec, "operation": "diplomacy.send_attache", "parameter": 3, "secondary": 0}), ("diplomacy.send_attache", 3, 0))
        self.assertEqual(episode.validate_decision(st, {**base_dec, "operation": "diplomacy.request_market_access", "parameter": 2, "secondary": 0}), ("diplomacy.request_market_access", 2, 0))
        self.assertEqual(episode.validate_decision(st, {**base_dec, "operation": "diplomacy.request_lend_lease", "parameter": 2, "secondary": 1}), ("diplomacy.request_lend_lease", 2, 1))
        self.assertEqual(episode.validate_decision(st, {**base_dec, "operation": "market.observe", "parameter": 0, "secondary": 0}), ("market.observe", 0, 0))

        with tempfile.TemporaryDirectory() as tmp_dir:
            host = Path(tmp_dir)
            (host / "reports").mkdir()
            snap_1201 = {
                "session": {"id": "1-0000000000000001"},
                "world": {"incarnation": 1},
                "action_revision": 10,
                "capabilities": {
                    "actions": {"available": True},
                    "politics": {"available": True},
                    "diplomacy": {"available": True, "improve_available": False, "stop_available": False},
                },
            }

            def _fake_exchange(h, pid, payload, timeout=125):
                _, _, _, opcode, req_id, _, world_id, rev, _, hours, tech = hoi4_act_mod.REQUEST.unpack(payload)
                rcpt = host / "reports" / f"action-{pid}-{req_id:016x}.response"
                if opcode == 104:
                    (host / "reports" / f"market-{pid}-{req_id:016x}.json").write_text(
                        json.dumps(mock_market_payload), encoding="utf-8"
                    )
                return {
                    "request_id": str(req_id),
                    "status": "completed",
                    "code": "OK",
                    "world": world_id,
                    "action_revision": rev,
                    "paused": True,
                    "before_raw": 100,
                    "after_raw": 100,
                    "done_ms": 1,
                    "receipt_path": str(rcpt),
                    "_opcode": opcode,
                    "_hours": hours,
                    "_tech": tech,
                }

            with mock.patch.object(hoi4_act_mod, "private_host_allowed", return_value=True), \
                 mock.patch.object(hoi4_act_mod, "exchange", side_effect=_fake_exchange), \
                 mock.patch.object(hoi4_act_mod, "observe", return_value=snap_1201), \
                 mock.patch.object(hoi4_act_mod, "require_native_method", return_value={"capability_catalog_version": 1, "supported_actions": st["politics"]["diplomacy"]["supported_actions"]}):
                obs_res = hoi4_act_mod.act(host, 42, "market.observe", snapshot=snap_1201)
                self.assertEqual(obs_res["_opcode"], 104)
                self.assertEqual(obs_res["market"]["offers"][0]["seller_tag"], "SOV")

                for op, param, sec, exp_code in (
                    ("diplomacy.send_attache", 3, 0, 101),
                    ("diplomacy.request_market_access", 2, 1, 102),
                    ("diplomacy.request_lend_lease", 2, 1, 103),
                    ("market.purchase", 1, (3 << 24) | 50, 105),
                    ("diplomacy.improve_relations", 2, 0, 33),
                ):
                    r = hoi4_act_mod.act(host, 42, op, param, snapshot=snap_1201, technology=sec)
                    self.assertEqual((r["_opcode"], r["_hours"], r["_tech"]), (exp_code, param, sec))

    def test_context_aware_dashboard_modes_and_new_action_staff_notes(self):
        import hoi4_calculators

        rt = self._runtime()
        rt.attach_session("h", 42, "out")
        st = rt.session.state
        st["snapshot"]["session"] = 1
        st["snapshot"]["world"] = {"incarnation": 1}
        st["snapshot"]["action_revision"] = 10
        st["snapshot"]["mode"] = "singleplayer"
        st["snapshot"]["time"] = {"paused": True}
        st["snapshot"]["capabilities"] = {
            "actions": {"available": True, "allowed": ["time.wait", "politics.select_law", "military.attack"]},
            "politics": {"available": True},
            "construction": {"available": True, "queue_available": True},
            "military": {"available": True, "ordinary_orders_available": True, "full_unit_id_actions": True},
        }
        st["snapshot"]["state"]["player_country"] = {"id": 1, "tag": "CHI"}
        st["research"] = {"country": {"id": 1, "tag": "CHI"}, "slot_count": 3, "slots": []}
        st["politics"] = {
            "fixed_scale": 100000,
            "political_power_raw": "20000000",
            "daily_political_power_raw": "200000",
            "laws": [
                {"id": 1, "name": "volunteer_only", "group": "conscription", "installed": True, "can_select": False},
                {"id": 2, "name": "service_by_requirement", "group": "conscription", "installed": False, "can_select": True, "cost_raw": "15000000"},
                {"id": 3, "name": "partial_economic_mobilisation", "group": "economy", "installed": True, "can_select": False},
                {"id": 4, "name": "tot_economic_mobilisation", "group": "economy", "installed": False, "can_select": True, "cost_raw": "15000000"},
                {"id": 5, "name": "export_focus", "group": "trade", "installed": True, "can_select": False},
                {"id": 6, "name": "closed_economy", "group": "trade", "installed": False, "can_select": True, "cost_raw": "15000000"},
            ],
            "diplomacy": {"available": True, "targets": [{"country_id": 2, "tag": "GXC"}]},
        }
        st["construction"] = {
            "civilian_factories": 12,
            "military_factories": 6,
            "available_civilian_factories": 4,
            "civilian_type": 1,
            "military_type": 2,
            "building_types": {"industrial_complex": 1, "arms_factory": 2, "infrastructure": 3},
            "locations": [
                {
                    "id": 605,
                    "can_queue_civilian": True,
                    "can_queue_military": True,
                    "can_queue_infrastructure": True,
                    "resources": {"tungsten": 40, "steel": 24},
                    "decision_info": {
                        "state_name": "Sichuan",
                        "shared_slots": {"free": 4, "total": 8},
                        "buildings": [{"name": "infrastructure", "level": 2}],
                    },
                }
            ],
        }
        st["production"] = {
            "military_factories": 6,
            "available_military_factories": 0,
            "lines": [{"line": 0, "equipment": "infantry_equipment_1", "requested_factories": 6, "active_factories": 6}],
            "resources": {"fixed_scale": 100000, "entries": [{"name": "tungsten", "balance": -12.0}, {"name": "steel", "balance": -8.0}]},
        }
        st["inventory"] = {"available": True, "entries": [{"equipment": "infantry_equipment_1", "quantity": 100}]}
        st["military"] = {
            "training": {"available": True, "free_manpower": 500000, "templates": [{"index": 0, "name": "Infantry", "required_manpower": 10000}]},
            "units": [{"id": "00000000000000a1", "province": 100}],
            "navy": {"available": True, "fleets": [{"id": "f1", "task_forces": [{"id": "tf1", "ships": ["destroyer_1", "destroyer_1", "destroyer_1", "destroyer_1", "battleship_1"]}]}]},
            "air": {"available": True, "wings": []},
        }
        st["map"] = {
            "available": True,
            "own_country_id": 1,
            "own_tag": "CHI",
            "countries": {"1": "CHI", "2": "GXC"},
            "terrains": ["plains", "mountain", "marsh"],
            "state_cores": {"605": [1], "592": [1, 2]},
            "provinces": [
                {"id": 100, "s": 605, "o": 1, "c": 1, "vp": 10, "t": 0, "e": [[101, 0], [102, 0]]},
                {"id": 101, "s": 592, "o": 2, "c": 2, "vp": 15, "t": 1, "e": [[100, 0]]},
                {"id": 102, "s": 592, "o": 2, "c": 2, "vp": 5, "t": 2, "e": [[100, 0]]},
            ],
        }
        st["world_live"] = {
            "available": True,
            "countries": [
                {"country_id": 1, "tag": "CHI", "capital_state_id": 605, "at_war": False},
                {"country_id": 2, "tag": "GXC", "capital_state_id": 592, "at_war": False},
            ],
        }

        # 1) Peacetime dashboard prioritizes early_war / civ_to_mil_switch, omits encirclement & healthy fleet_audit
        p_dash = hoi4_calculators.build_optimal_dashboard(st)
        self.assertEqual(p_dash["mode"], "peacetime")
        self.assertLessEqual(len(p_dash["top_recommended"]), 3)
        self.assertIn("early_war", p_dash)
        self.assertIn("civ_to_mil_switch", p_dash)
        self.assertNotIn("encirclement", p_dash)
        self.assertNotIn("fleet_audit", p_dash)
        p_keys = list(p_dash.keys())
        self.assertEqual(p_keys[:2], ["mode", "top_recommended"])
        self.assertLess(p_keys.index("early_war"), p_keys.index("production"))

        # 2) Wartime dashboard prioritizes capitulation / encirclement, omits early_war & civ_to_mil_switch
        st_war = copy.deepcopy(st)
        st_war["military"]["war_context"] = {"at_war": True, "opponents": [{"tag": "GXC"}]}
        st_war["politics"]["diplomacy"]["war_opponents"] = [{"country_id": 2, "tag": "GXC", "at_war": True}]
        st_war["politics"]["diplomacy"]["targets"] = [{"country_id": 2, "tag": "GXC", "at_war": True}]
        w_dash = hoi4_calculators.build_optimal_dashboard(st_war)
        self.assertEqual(w_dash["mode"], "wartime")
        self.assertLessEqual(len(w_dash["top_recommended"]), 3)
        self.assertIn("capitulation", w_dash)
        self.assertIn("encirclement", w_dash)
        self.assertNotIn("early_war", w_dash)
        self.assertNotIn("civ_to_mil_switch", w_dash)
        w_keys = list(w_dash.keys())
        self.assertEqual(w_keys[:2], ["mode", "top_recommended"])
        self.assertLess(w_keys.index("capitulation"), w_keys.index("focus_path"))
        self.assertLess(w_keys.index("encirclement"), w_keys.index("research_timing"))

        # 3) Non-blocking staff_notes for politics.select_law (Total Mob wipeout, premature service_by_requirement, trade gap)
        tot_note = hoi4_calculators.build_action_advisory_note(st, "politics.select_law", 4, 0)
        self.assertIsNotNone(tot_note)
        self.assertTrue(tot_note["advisory"])
        self.assertFalse(tot_note["blocking"])
        self.assertEqual(tot_note["calculator"], "law_tradeoff_calculator")
        self.assertIn("WIPEOUT", tot_note["headline"])

        # Also verify RPC dry_run surfaces non-blocking staff_notes on politics.select_law
        dry_law = rt.act_single({"operation": "politics.select_law", "parameter": 4, "secondary": 0}, dry_run=True)
        self.assertEqual(dry_law["status"], "dry_run_ok")
        self.assertTrue(any(n.get("calculator") == "law_tradeoff_calculator" and not n.get("blocking") for n in dry_law.get("staff_notes", [])))

        sbr_note = hoi4_calculators.build_action_advisory_note(st, "politics.select_law", 2, 0)
        self.assertIsNotNone(sbr_note)
        self.assertEqual(sbr_note["calculator"], "law_tradeoff_calculator")
        self.assertFalse(sbr_note["blocking"])

        trd_note = hoi4_calculators.build_action_advisory_note(st, "politics.select_law", 6, 0)
        self.assertIsNotNone(trd_note)
        self.assertEqual(trd_note["calculator"], "law_tradeoff_calculator")

        # 4) Non-blocking staff_notes for military.attack & military.offensive_create into mountain/marsh terrain
        mtn_note = hoi4_calculators.build_action_advisory_note(st, "military.attack", 0, 101)
        self.assertIsNotNone(mtn_note)
        self.assertFalse(mtn_note["blocking"])
        self.assertEqual(mtn_note["calculator"], "combat_whatif")
        self.assertIn("mountain", mtn_note["headline"])
        self.assertIn("encirclement_planner", mtn_note["headline"])

        st["offensive_options"] = {"army_index": 1, "options": [{"index": 7, "province": 102}]}
        marsh_note = hoi4_calculators.build_action_advisory_note(st, "military.offensive_create", 1, 7)
        self.assertIsNotNone(marsh_note)
        self.assertIn("marsh", marsh_note["headline"])
        self.assertIsNone(hoi4_calculators.build_action_advisory_note(st, "military.attack", 0, 100))

        # 5) Non-blocking staff_notes for construction.queue on upgrade_infra_first_resource_jackpot state
        jackpot_note = hoi4_calculators.build_action_advisory_note(st, "construction.queue", 605, 2)
        self.assertIsNotNone(jackpot_note)
        self.assertFalse(jackpot_note["blocking"])
        self.assertEqual(jackpot_note["calculator"], "infrastructure_and_conversion_roi")
        self.assertIn("resource_jackpot", jackpot_note["headline"])

    def test_round3_polish_auto_quote_batch_aliases_peace_and_native_failure_diagnostics(self):
        import decision_feedback
        import episode

        rt = mcp_server.Hoi4McpRuntime()
        sess = _FakeSession("host", 1234, "out")
        rt.session = sess
        rt.pid = 1234
        rt.host_path = Path("host")
        st = sess.state
        u1 = "0000000100000033"
        u2 = "0000000200000033"
        st["snapshot"]["capabilities"]["actions"]["allowed"] = [
            "military.order_options", "military.move", "military.attack",
            "military.cancel", "military.redeploy", "peace.select_take_state",
            "peace.submit", "peace.done", "time.wait",
        ]
        st["military"]["ordinary_orders"] = {
            "available": True,
            "capability_catalog_version": 1,
            "supported_actions": ["military.order_options", "military.move", "military.attack"],
        }
        st["military"]["units"] = [
            {"id": u1, "province": 100, "destination": 0, "combat": {"memberships": 0}, "cancel": {"available": True, "legal": False}},
            {"id": u2, "province": 101, "destination": 0, "combat": {"memberships": 1}, "cancel": {"available": True, "legal": True}},
        ]
        st["military"]["combat_context"] = {"available": True, "battles": [{"province": 101}]}
        st["map"] = {
            "available": True,
            "own_country_id": 1,
            "provinces": [
                {"id": 100, "c": 1, "s": 1, "e": [[101, 0], [102, 0]]},
                {"id": 101, "c": 1, "s": 1, "e": [[100, 0]]},
                {"id": 102, "c": 1, "s": 1, "e": [[100, 0]]},
            ],
        }
        st["politics"]["peace"] = {
            "available": True,
            "pending": True,
            "complete": True,
            "can_act": True,
            "can_submit": False,
            "can_done": True,
            "score_available": 400,
            "options": [
                {"type": "take_state", "target_country": 82, "state_id": 615, "state_name": "Shanxi", "price": 120, "selectable": True, "already_selected": False},
            ],
        }

        # 1) Peace feedback shows exact (target_country, state_id) signature & take_state_calls (no more option_index!)
        p_fb = decision_feedback.build_rejection_feedback(st, {"operation": "peace.select_take_state", "parameter": 0, "secondary": 0}, "PEACE_OPTION_NOT_CURRENT_OR_ELIGIBLE")
        self.assertIn("target_country", p_fb["hint"])
        self.assertEqual(p_fb["fix"], {"operation": "peace.select_take_state", "parameter": 82, "secondary": 615})
        self.assertEqual(p_fb["legal_alternatives"]["take_state_calls"][0]["parameter"], 82)
        self.assertEqual(p_fb["legal_alternatives"]["take_state_calls"][0]["secondary"], 615)

        # 2) UNSUPPORTED_TYPED_DECISION gives did_you_mean + explicit army_group_leader_options guidance
        u_fb = decision_feedback.build_rejection_feedback(st, {"operation": "military.army_group_leader_options"}, "UNSUPPORTED_TYPED_DECISION")
        self.assertIn("military.army_group_leader_assign", u_fb["hint"])
        self.assertIn("military.army_group_leader_assign", u_fb["legal_alternatives"]["did_you_mean"])

        # 3) REDEPLOY_UNIT_IN_COMBAT and REDEPLOY_TARGET_IN_COMBAT caught before native C++
        base_dec = {"world": 1, "action_revision": 10, "reason": "test"}
        with self.assertRaisesRegex(ValueError, "REDEPLOY_UNIT_IN_COMBAT"):
            episode.validate_decision(st, {**base_dec, "operation": "military.redeploy", "parameter": 0, "secondary": 102, "unit": u2})
        with self.assertRaisesRegex(ValueError, "REDEPLOY_TARGET_IN_COMBAT"):
            episode.validate_decision(st, {**base_dec, "operation": "military.redeploy", "parameter": 0, "secondary": 101, "unit": u1})

        # 4) dry_run catches CANCEL_NOT_CURRENTLY_LEGAL identically to live session
        dry_cancel = rt.act_batch([{"operation": "military.cancel", "unit": u1}], dry_run=True)
        self.assertEqual(dry_cancel["status"], "dry_run_rejected")
        self.assertEqual(dry_cancel["checks"][0]["reason"], "CANCEL_NOT_CURRENTLY_LEGAL")

        # 5) Unknown tool -32601 suggests closest real tool; inspect_domain aliases units/diplomacy/map
        unk_resp = mcp_server.handle_rpc_request(rt, {"jsonrpc": "2.0", "id": 91, "method": "tools/call", "params": {"name": "hoi4_observe", "arguments": {}}})
        self.assertEqual(unk_resp["error"]["code"], -32601)
        self.assertIn("hoi4_observe_digest", unk_resp["error"]["message"])
        unk_adv = mcp_server.handle_rpc_request(rt, {"jsonrpc": "2.0", "id": 92, "method": "tools/call", "params": {"name": "hoi4_advance", "arguments": {}}})
        self.assertIn("time.wait", unk_adv["error"]["message"])

        insp_u = rt.inspect_domain("units")
        self.assertEqual(insp_u["domain"], "military")
        self.assertEqual(insp_u["aliased_from"], "units")
        self.assertEqual(insp_u["filter_id"], "units")
        insp_d = rt.inspect_domain("diplomacy")
        self.assertEqual(insp_d["domain"], "world")
        self.assertEqual(insp_d["aliased_from"], "diplomacy")
        with self.assertRaisesRegex(ValueError, "UNKNOWN_INSPECT_DOMAIN:bogus.*valid:"):
            rt.inspect_domain("bogus")

        # 6) auto_quote=True for military.attack inside hoi4_act_batch + ops/op aliases
        orig_step = sess.step

        def _order_step(payload):
            dec = payload.get("decision") or (payload.get("batch") or [None])[0]
            if isinstance(dec, dict) and dec.get("operation") == "military.order_options":
                res = orig_step(payload)
                snap = sess.state["snapshot"]
                sess.state["ordinary_order_options"] = {
                    "available": True,
                    "complete": True,
                    "capability_catalog_version": 1,
                    "unit": dec.get("unit"),
                    "from": 100,
                    "context": {"session": snap["session"], "world": snap["world"], "action_revision": snap["action_revision"]},
                    "options": [{"unit": dec.get("unit"), "from": 100, "target": 102, "legal_move": True, "legal_attack": True}],
                }
                return res
            return orig_step(payload)

        sess.step = _order_step
        rpc_batch = mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0",
            "id": 93,
            "method": "tools/call",
            "params": {
                "name": "hoi4_act_batch",
                "arguments": {"ops": [{"op": "military.attack", "unit": u1, "secondary": 102}]},
            },
        })
        self.assertFalse(rpc_batch["result"]["isError"])
        batch_data = json.loads(rpc_batch["result"]["content"][0]["text"])
        self.assertEqual(batch_data["status"], "ok")
        self.assertEqual(batch_data["auto_prefetched_quote"], "military.order_options")
        self.assertEqual([d["op"] for d in batch_data["dispatched"]], ["military.order_options", "military.attack"])

        # 6b) Explicit [order_options, attack] in batch triggers ZERO duplicate auto_quote prefetch
        rpc_explicit = mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0",
            "id": 931,
            "method": "tools/call",
            "params": {
                "name": "hoi4_act_batch",
                "arguments": {
                    "decisions": [
                        {"operation": "military.order_options", "unit": u1},
                        {"operation": "military.attack", "unit": u1, "secondary": 102},
                    ],
                },
            },
        })
        self.assertFalse(rpc_explicit["result"]["isError"])
        exp_data = json.loads(rpc_explicit["result"]["content"][0]["text"])
        self.assertNotIn("auto_prefetched_quote", exp_data)
        self.assertEqual([d["op"] for d in exp_data["dispatched"]], ["military.order_options", "military.attack"])

        # 7) Native CONTEXT_UNAVAILABLE in batch surfaces failed_decision, failed_index, completed_in_batch & op-specific hint
        def _fail_redeploy_step(payload):
            dec = payload.get("decision") or (payload.get("batch") or [None])[0]
            if isinstance(dec, dict) and dec.get("operation") == "military.redeploy":
                sess.last_native_failure = {
                    "operation": "military.redeploy",
                    "parameter": 0,
                    "secondary": 102,
                    "unit": u1,
                    "code": "CONTEXT_UNAVAILABLE",
                    "batch_index": 0,
                    "completed_in_batch": 0,
                }
                raise ValueError("NATIVE_ACTION_NOT_CONFIRMED:CONTEXT_UNAVAILABLE")
            return orig_step(payload)

        sess.step = _fail_redeploy_step
        fail_resp = mcp_server.handle_rpc_request(rt, {
            "jsonrpc": "2.0",
            "id": 94,
            "method": "tools/call",
            "params": {
                "name": "hoi4_act_batch",
                "arguments": {
                    "decisions": [
                        {"operation": "time.wait", "parameter": 24},
                        {"operation": "military.redeploy", "unit": u1, "secondary": 102},
                    ],
                },
            },
        })
        self.assertTrue(fail_resp["result"]["isError"])
        err_data = json.loads(fail_resp["result"]["content"][0]["text"])
        self.assertEqual(err_data["failed_decision"]["operation"], "military.redeploy")
        self.assertEqual(err_data["failed_decision"]["unit"], u1)
        self.assertEqual(err_data["failed_index"], 1)
        self.assertEqual(err_data["completed_in_batch"], 1)
        self.assertIn("military.redeploy", err_data["hint"])

    def test_v2_equipment_designer_native_observe_validate_auto_quote_and_inspect(self):
        import act as hoi4_act_mod
        import episode

        rt = mcp_server.Hoi4McpRuntime()
        sess = _FakeSession("host", 1234, "out")
        rt.session = sess
        rt.pid = 1234
        rt.host_path = Path("host")
        st = sess.state
        st["production"] = {"available": True, "designer_supported": True, "lines": [], "equipment_choices": []}
        st["snapshot"]["capabilities"]["production"] = {"available": True}
        st["snapshot"]["capabilities"]["actions"]["allowed"] = ["equipment.designer_observe", "equipment.create_variant", "time.wait"]

        mock_designer = {
            "available": True,
            "scope": "live_1201_equipment_designer",
            "country_id": 1,
            "world": 1,
            "action_revision": 10,
            "dlc": {"mtg_ship_designer": True, "nsb_tank_designer": True, "bba_air_designer": True, "aat_mio_market": True},
            "xp": {"army": 30.0, "navy": 20.0, "air": 20.0},
            "unlocked_modules": [
                {"key": "tank_small_cannon", "category": "tank_small_main_armament", "xp_cost": 1.0, "add_stats": {"soft_attack": 10.0, "build_cost_ic": 1.5}},
                {"key": "tank_gasoline_engine", "category": "tank_engine_type", "xp_cost": 1.0, "add_stats": {"maximum_speed": 1.0, "build_cost_ic": 1.0}},
            ],
            "designable_types": [
                {
                    "type_key": "light_tank_chassis_1",
                    "domain": "tank",
                    "is_designable": True,
                    "year": 1936,
                    "base_variant_id": "0000001000000046",
                    "base_stats": {"maximum_speed": 6.0, "armor_value": 15.0, "reliability": 0.85, "build_cost_ic": 3.0},
                    "base_resources": {"steel": 1.0},
                    "slots": [
                        {"slot": "main_armament_slot", "required": True, "allowed_unlocked_modules": ["tank_small_cannon"]},
                        {"slot": "engine_type_slot", "required": True, "allowed_unlocked_modules": ["tank_gasoline_engine"]},
                    ],
                    "upgrades": [
                        {"key": "tank_nsb_armor_upgrade", "max_level": 4, "currency": "army", "add_stats": {"armor_value": 2.5}},
                    ],
                },
            ],
            "existing_variants": [
                {"id": "0000001000000046", "equipment_index": 0, "name": "Base LT", "type_key": "light_tank_chassis_1", "domain": "tank", "is_frame": False, "is_obsolete": False, "build_cost_ic": 5.5, "modules": {}, "upgrades": {}, "stats": {"soft_attack": 8.0}},
            ],
        }

        with mock.patch.object(hoi4_act_mod, "act", return_value={"code": "OK", "status": "completed", "designer": copy.deepcopy(mock_designer)}) as mock_act:
            # 1) hoi4_inspect_domain('designer') aliases to production/designer and auto-refreshes live RAM designer
            insp = rt.inspect_domain("designer")
            self.assertEqual(insp["domain"], "production")
            self.assertEqual(insp["aliased_from"], "designer")
            self.assertTrue(insp["data"]["available"])
            self.assertEqual(insp["data"]["designable_types"][0]["type_key"], "light_tank_chassis_1")
            self.assertEqual(mock_act.call_count, 1)

            # 2) hoi4_calculate('equipment_designer_optimizer') emits live-RAM blueprint + ready_actions
            calc = rt.calculate("equipment_designer_optimizer", params={"domain": "tank", "tank_role": "infantry_support"})
            self.assertEqual(calc["data_source"], "live_runtime_designer_ram")
            self.assertTrue(calc["native_designer_support"]["create_equipment_variant_native"])
            self.assertEqual(calc["ready_actions"][0]["operation"], "equipment.create_variant")

            # 3) Local validation catches locked module, wrong slot, and excessive upgrade level
            base_dec = {"operation": "equipment.create_variant", "parameter": 0, "secondary": 0, "world": 1, "action_revision": 10, "reason": "test"}
            with self.assertRaisesRegex(ValueError, "DESIGNER_MODULE_NOT_UNLOCKED"):
                episode.validate_decision(st, {**base_dec, "designer_spec": {"type": "light_tank_chassis_1", "modules": {"main_armament_slot": "locked_heavy_howitzer"}}})
            with self.assertRaisesRegex(ValueError, "DESIGNER_MODULE_NOT_ALLOWED_IN_SLOT"):
                episode.validate_decision(st, {**base_dec, "designer_spec": {"type": "light_tank_chassis_1", "modules": {"main_armament_slot": "tank_gasoline_engine"}}})
            with self.assertRaisesRegex(ValueError, "DESIGNER_UPGRADE_EXCEEDS_MAX"):
                episode.validate_decision(st, {**base_dec, "designer_spec": {"type": "light_tank_chassis_1", "upgrades": {"tank_nsb_armor_upgrade": 9}}})

            # 4) auto_quote=True refreshes equipment.designer_observe before equipment.create_variant
            st.pop("designer", None)
            orig_step = sess.step

            def _validated_step(payload):
                episode.validate_decision(sess.state, payload["decision"])
                return orig_step(payload)

            sess.step = _validated_step
            ok_create = rt.act_single({
                "operation": "equipment.create_variant",
                "parameter": 0,
                "designer_spec": {
                    "base_variant": "0000001000000046",
                    "type": "light_tank_chassis_1",
                    "name": "Test Tank Mk2",
                    "modules": {"main_armament_slot": "tank_small_cannon", "engine_type_slot": "tank_gasoline_engine"},
                    "upgrades": {"tank_nsb_armor_upgrade": 2},
                },
            })
            self.assertEqual(ok_create["status"], "ok")
            self.assertEqual(ok_create["auto_prefetched_quote"], "equipment.designer_observe")

        # 5) encode_designer_spec serializes clean ASCII key=value lines
        spec_txt = hoi4_act_mod.encode_designer_spec({
            "base_variant": "0000001000000046",
            "type": "light_tank_chassis_1",
            "name": "Test Mk2",
            "modules": {"main_armament_slot": "tank_small_cannon", "special_type_slot_1": None},
            "upgrades": {"tank_nsb_armor_upgrade": 3},
            "mark_obsolete": True,
            "replace_lines": False,
        })
        self.assertIn("base_variant=0000001000000046\n", spec_txt)
        self.assertIn("module=special_type_slot_1:empty\n", spec_txt)
        self.assertIn("upgrade=tank_nsb_armor_upgrade:3\n", spec_txt)

        # 6) Non-1.20.1.0 build without designer_supported fails closed
        st["production"]["designer_supported"] = False
        episode.project_snapshot_capabilities(st)
        self.assertNotIn("equipment.create_variant", st["snapshot"]["capabilities"]["actions"]["allowed"])
        self.assertNotIn("equipment.designer_observe", st["snapshot"]["capabilities"]["actions"]["allowed"])

    def test_mcp_schema_module_parity_and_25_calc_description(self):
        import mcp_schemas

        self.assertIs(mcp_server.TOOL_SPECS, mcp_schemas.TOOL_SPECS)
        self.assertIs(mcp_server.RESOURCE_SPECS, mcp_schemas.RESOURCE_SPECS)
        self.assertIs(mcp_server.PROMPT_SPECS, mcp_schemas.PROMPT_SPECS)
        self.assertIs(mcp_server._RESOURCE_BY_URI, mcp_schemas._RESOURCE_BY_URI)
        self.assertIs(mcp_server._PROMPT_BY_NAME, mcp_schemas._PROMPT_BY_NAME)
        self.assertIs(mcp_server._render_prompt, mcp_schemas.render_prompt)
        calc_res = mcp_schemas._RESOURCE_BY_URI["hoi4://calc/overview"]
        self.assertIn("25 pure-runtime calculators", calc_res["description"])

    def test_runtime_diagnostics_record_without_stdout_pollution(self):
        import io
        import os

        rt = self._runtime()
        rt.attach_session("h", 42, "out")
        out_buf = io.StringIO()
        err_buf = io.StringIO()

        # Default mode (HOI4_MCP_DEBUG unset): records in ring buffer, writes NOTHING to stdout or stderr
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("HOI4_MCP_DEBUG", None)
            with mock.patch.object(sys, "stdout", out_buf), mock.patch.object(sys, "stderr", err_buf):
                with mock.patch.object(rt.memory, "save", side_effect=OSError("simulated_disk_full")):
                    rt.finish_session(reason="TEST_DIAG")
        self.assertEqual(out_buf.getvalue(), "")
        self.assertEqual(err_buf.getvalue(), "")
        diags = rt.recent_diagnostics()
        self.assertTrue(any(d["context"] == "finish_session.memory_save" and d["type"] == "OSError" for d in diags))

        # Debug mode (HOI4_MCP_DEBUG=1): emits diagnostic strictly to stderr, NEVER stdout, and caps ring buffer at 50
        out_buf2 = io.StringIO()
        err_buf2 = io.StringIO()
        with mock.patch.dict(os.environ, {"HOI4_MCP_DEBUG": "1"}, clear=False):
            with mock.patch.object(sys, "stdout", out_buf2), mock.patch.object(sys, "stderr", err_buf2):
                for idx in range(60):
                    rt._record_diag(f"test.burst.{idx}", RuntimeError(f"boom_{idx}"))
        self.assertEqual(out_buf2.getvalue(), "")
        self.assertIn("[hoi4-mcp-diag] test.burst.59: RuntimeError: boom_59", err_buf2.getvalue())
        self.assertEqual(len(rt._diag_warnings), 50)
        self.assertEqual(rt.recent_diagnostics(limit=2)[-1]["context"], "test.burst.59")

    def test_stdio_subprocess_jsonrpc_zero_stdout_noise_under_debug(self):
        import os
        import subprocess

        reqs = "\n".join(json.dumps(r) for r in (
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            {"jsonrpc": "2.0", "id": 3, "method": "resources/list", "params": {}},
            {"jsonrpc": "2.0", "id": 4, "method": "prompts/list", "params": {}},
        )) + "\n"
        env = dict(os.environ, HOI4_MCP_DEBUG="1")
        proc = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "mcp_server.py")],
            input=reqs,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        out_lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
        self.assertEqual(len(out_lines), 4, msg=f"Unexpected stdout: {proc.stdout!r}")
        replies = [json.loads(ln) for ln in out_lines]
        self.assertEqual([r["id"] for r in replies], [1, 2, 3, 4])
        self.assertEqual(len(replies[1]["result"]["tools"]), 12)
        self.assertEqual(len(replies[2]["result"]["resources"]), 8)
        self.assertEqual(len(replies[3]["result"]["prompts"]), 4)


if __name__ == "__main__":
    unittest.main()

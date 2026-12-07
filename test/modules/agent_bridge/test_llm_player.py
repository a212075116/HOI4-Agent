"""Offline end-to-end tests for closed-loop LLM player driver and OpenAI-compatible client."""
import copy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))

import decision_feedback
import llm_player as lp
import player_session as ps
import watch_llm_play as wl
from test_player_session_batch import UNIT_A, make_playable_state


class LLMPlayerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.state = make_playable_state()
        self.calls = []
        self.patches = [
            patch.object(ps, "capture", side_effect=lambda *args: copy.deepcopy(self.state)),
            patch.object(ps, "observe", side_effect=lambda pid: copy.deepcopy(self.state["snapshot"])),
            patch.object(ps, "act", side_effect=self._act),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.temp.cleanup()

    def _act(self, host, pid, op, param=0, **kw):
        self.calls.append((op, param, kw.get("technology", 0), kw.get("attention")))
        cb = kw.get("on_request")
        if cb:
            cb(dict(request_id=str(len(self.calls)), request_hex="00" * 64, phase="prepared_before_exchange"))
        if op == "research.start":
            self.state["research"]["slots"][param]["technology_id"] = kw.get("technology", 0)
        elif op == "focus.select":
            self.state["focus"]["current"] = {"focus": param}
        elif op == "time.wait":
            self.state["snapshot"]["state"]["date"]["raw"] += param
        self.state["snapshot"]["action_revision"] += 1
        return dict(request_id=str(len(self.calls)), status="completed", code="OK")

    def test_extract_json_and_normalize_attention_preset(self):
        fenced = 'Sure!\n```json\n{"turn": 1, "stop": "ready"}\n```'
        self.assertEqual(lp.extract_json_object(fenced), {"turn": 1, "stop": "ready"})
        with self.assertRaises(ValueError):
            lp.extract_json_object('{"turn": 1, "turn": 2}')

        msg = {
            "turn": 1,
            "decision": {
                "operation": "time.wait",
                "parameter": 6,
                "secondary": 0,
                "world": 1,
                "action_revision": 10,
                "attention_preset": "combat_watch",
                "reason": "wait with watch preset",
            },
        }
        norm = lp.normalize_model_message(self.state, msg)
        self.assertNotIn("attention_preset", norm["decision"])
        self.assertEqual(norm["decision"]["attention"]["units"][0]["unit"], UNIT_A)

        conflict = copy.deepcopy(msg)
        conflict["decision"]["attention"] = {"research_idle": True, "focus_idle": True, "required_events": True, "units": []}
        with self.assertRaisesRegex(ValueError, "CONFLICTING_ATTENTION_AND_PRESET"):
            lp.normalize_model_message(self.state, conflict)

    def test_closed_loop_inspect_batch_recovery_and_stop(self):
        self.state["events"] = {"available": True, "complete": True, "pending_count": 0, "events": []}
        out = Path(self.temp.name) / "llm_run"
        turns_seen = []

        def fake_model(ctx):
            ev = ctx["event"]
            turns_seen.append((ev["turn"], "requested_inspection" in ctx["user_prompt"], "previous_rejection" in ev))
            user_obj = json.loads(ctx["user_prompt"])
            w = ev["world"]
            rev = ev["action_revision"]
            if ev["turn"] == 1 and "requested_inspection" not in user_obj:
                return json.dumps({"turn": 1, "inspect": {"domain": "military", "filter_id": UNIT_A}})
            if ev["turn"] == 1:
                self.assertEqual(user_obj["requested_inspection"]["unit"]["id"], UNIT_A)
                return json.dumps({
                    "turn": 1,
                    "batch": [
                        {"operation": "research.start", "parameter": 0, "secondary": 101, "world": w, "action_revision": rev, "reason": "slot 0"},
                        {"operation": "focus.select", "parameter": 401, "secondary": 0, "world": w, "action_revision": rev, "reason": "rhineland"},
                        {"operation": "time.wait", "parameter": 4, "secondary": 0, "world": w, "action_revision": rev, "attention_preset": "standard", "reason": "advance 4h"},
                    ],
                })
            if ev["turn"] == 4:
                return json.dumps({
                    "turn": 4,
                    "decision": {"operation": "politics.appoint_advisor", "parameter": 999, "secondary": 0, "world": w, "action_revision": rev, "reason": "bad id"},
                })
            self.assertEqual(ev["turn"], 5)
            self.assertEqual(ev["previous_rejection"]["legal_alternatives"], [{"id": 12, "name": "schacht"}])
            return {"raw_text": json.dumps({"turn": 5, "stop": "goal reached"}), "usage": {"total_tokens": 120}}

        summary = lp.run_llm_session(Path(self.temp.name), 555, out, fake_model, goal="Start setup cleanly", max_actions=10)
        self.assertEqual(summary["reason"], "MODEL_STOP")
        self.assertTrue(summary["paused_confirmed"])
        self.assertEqual(summary["actions"], 4)  # 3 in batch + 1 local reject + stop (0 actions)
        self.assertEqual(summary["observed_hours"], 4)
        self.assertEqual([c[0] for c in self.calls], ["research.start", "focus.select", "time.wait"])
        # Confirm inspect ran without incrementing action counter
        self.assertEqual(turns_seen[0][0], 1)
        self.assertEqual(turns_seen[1][0], 1)
        transcript = [json.loads(line) for line in (out / "llm-transcript.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(transcript[0]["mode"], "inspect")
        self.assertEqual(transcript[-1]["usage"], {"total_tokens": 120})

    def test_openai_client_security_and_roundtrip(self):
        with self.assertRaisesRegex(ValueError, "INSECURE_NON_LOOPBACK_HTTP_URL"):
            lp.OpenAICompatibleClient("http://example.com/v1", "gpt-test")

        received = {}

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                received["path"] = self.path
                received["auth"] = self.headers.get("Authorization")
                received["body"] = json.loads(self.rfile.read(length).decode("utf-8"))
                resp = json.dumps({
                    "choices": [{"message": {"content": '{"turn": 1, "stop": "ok"}'}}],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 5},
                }).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(resp)))
                self.end_headers()
                self.wfile.write(resp)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            client = lp.OpenAICompatibleClient(f"http://127.0.0.1:{port}/v1", "local-model", api_key="secret-token")
            reply = client({"system_prompt": "sys", "user_prompt": "usr", "remaining_seconds": 30})
            self.assertEqual(received["path"], "/v1/chat/completions")
            self.assertEqual(received["auth"], "Bearer secret-token")
            self.assertEqual(received["body"]["model"], "local-model")
            self.assertEqual(json.loads(reply["raw_text"]), {"turn": 1, "stop": "ok"})
            self.assertEqual(reply["usage"]["prompt_tokens"], 10)
        finally:
            server.shutdown()
            server.server_close()

    def test_format_error_recovery_and_no_json_mode_http_snippet(self):
        out = Path(self.temp.name) / "fmt_retry"
        prompts = []
        extra_msgs = []

        def flaky_model(ctx):
            prompts.append(json.loads(ctx["user_prompt"]))
            extra_msgs.append(ctx.get("extra_messages"))
            if len(prompts) == 1:
                return "I forgot JSON braces!"
            return json.dumps({"turn": ctx["event"]["turn"], "stop": "recovered format"})

        summary = lp.run_llm_session(Path(self.temp.name), 555, out, flaky_model, max_actions=4)
        self.assertEqual(summary["reason"], "MODEL_STOP")
        self.assertIn("format_error", prompts[1])
        self.assertIsNone(extra_msgs[0])
        self.assertEqual(extra_msgs[1][0], {"role": "assistant", "content": "I forgot JSON braces!"})
        self.assertEqual(extra_msgs[1][1]["role"], "user")

        out_fail = Path(self.temp.name) / "fmt_fail"
        bad_summary = lp.run_llm_session(
            Path(self.temp.name), 555, out_fail, lambda ctx: "not json", max_actions=4, max_format_retries=1,
        )
        self.assertTrue(bad_summary["reason"].startswith("ERROR:"))

        seen_bodies = []

        class ErrorHandler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                seen_bodies.append(json.loads(self.rfile.read(length).decode("utf-8")))
                err = b'{"error":"bad_param"}'
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(err)))
                self.end_headers()
                self.wfile.write(err)

        server = ThreadingHTTPServer(("127.0.0.1", 0), ErrorHandler)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            client = lp.OpenAICompatibleClient(f"http://127.0.0.1:{port}/v1", "m", json_mode=False)
            with self.assertRaisesRegex(RuntimeError, r'LLM_HTTP_ERROR:400:\{"error":"bad_param"\}'):
                client({"system_prompt": "s", "user_prompt": "u", "remaining_seconds": 10, "extra_messages": [{"role": "assistant", "content": "bad"}]})
            self.assertNotIn("response_format", seen_bodies[0])
            self.assertEqual(len(seen_bodies[0]["messages"]), 3)
        finally:
            server.shutdown()
            server.server_close()

    def test_extra_field_and_empty_truncated_completion_recover_via_format_retry(self):
        out = Path(self.temp.name) / "extra_field_retry"
        prompts = []
        w = self.state["snapshot"]["world"]["incarnation"]
        rev = self.state["snapshot"]["action_revision"]

        def extra_field_model(ctx):
            prompts.append(json.loads(ctx["user_prompt"]))
            if len(prompts) == 1:
                return json.dumps({
                    "turn": ctx["event"]["turn"],
                    "batch": [{
                        "operation": "research.start",
                        "parameter": 0,
                        "secondary": 101,
                        "secondary_note": "extra_note",
                        "world": w,
                        "action_revision": rev,
                        "reason": "slot 0",
                    }],
                })
            return json.dumps({"turn": ctx["event"]["turn"], "stop": "clean envelope"})

        summary = lp.run_llm_session(Path(self.temp.name), 555, out, extra_field_model, max_actions=4)
        self.assertEqual(summary["reason"], "MODEL_STOP")
        self.assertEqual(summary["actions"], 0)
        self.assertIn("UNKNOWN_DECISION_FIELD:secondary_note", prompts[1]["format_error"])

        calls = {"n": 0, "bodies": []}

        class EmptyOnceHandler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                pass

            def do_POST(self):
                calls["n"] += 1
                length = int(self.headers.get("Content-Length", "0"))
                calls["bodies"].append(json.loads(self.rfile.read(length).decode("utf-8")))
                if calls["n"] == 1:
                    payload = {"choices": [{"finish_reason": "length", "message": {"content": ""}}]}
                else:
                    payload = {"choices": [{"finish_reason": "stop", "message": {"content": '{"turn": 1, "stop": "ok after retry"}'}}]}
                resp = json.dumps(payload).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(resp)))
                self.end_headers()
                self.wfile.write(resp)

        server = ThreadingHTTPServer(("127.0.0.1", 0), EmptyOnceHandler)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            client = lp.OpenAICompatibleClient(f"http://127.0.0.1:{port}/v1", "m", reasoning_effort="low")
            self.assertEqual(client.max_tokens, 8192)
            out_http = Path(self.temp.name) / "empty_http_retry"
            http_summary = lp.run_llm_session(Path(self.temp.name), 555, out_http, client, max_actions=4)
            self.assertEqual(http_summary["reason"], "MODEL_STOP")
            self.assertEqual(calls["n"], 2)
            self.assertEqual(calls["bodies"][0]["reasoning_effort"], "low")
        finally:
            server.shutdown()
            server.server_close()

        norm_focus = lp.normalize_model_message(self.state, {
            "turn": 1,
            "decision": {"operation": "focus.select", "parameter": 401, "world": w, "action_revision": rev, "reason": "pick focus"},
        })
        self.assertEqual(norm_focus["decision"]["secondary"], 0)
        norm_cancel = lp.normalize_model_message(self.state, {
            "turn": 1,
            "decision": {"operation": "military.cancel", "unit": UNIT_A, "world": w, "action_revision": rev, "reason": "cancel order"},
        })
        self.assertEqual((norm_cancel["decision"]["parameter"], norm_cancel["decision"]["secondary"]), (0, 0))
        norm_all = lp.normalize_model_message(self.state, {
            "turn": 1,
            "decision": {"operation": "military.army_create_all", "world": w, "action_revision": rev, "reason": "group all"},
        })
        self.assertEqual((norm_all["decision"]["parameter"], norm_all["decision"]["secondary"]), (0, 0))
        with self.assertRaisesRegex(ValueError, "INTEGER_PARAM_REQUIRED:op=focus.select"):
            lp.normalize_model_message(self.state, {
                "turn": 1,
                "decision": {"operation": "focus.select", "parameter": None, "world": w, "action_revision": rev, "reason": "null param"},
            })

    def test_system_prompt_watch_stream_and_launcher_helpers(self):
        prompt = lp.build_system_prompt("Win war")
        for token in (
            "bot_strategy",
            "allowed_operations",
            "equipment_choices",
            "events.dismiss_popup",
            "research.close_screen",
            "military.army_create_all",
            "military.army_split_half",
            "military.army_group_create",
            "politics.select_idea",
            "officer_corps.unlock_grand_doctrine",
            "production.set_mio",
            "military.template_update",
        ):
            self.assertIn(token, prompt)

        w = self.state["snapshot"]["world"]["incarnation"]
        rev = self.state["snapshot"]["action_revision"]
        buf = io.StringIO()
        reply = json.dumps({
            "turn": 1,
            "decision": {
                "operation": "research.start", "parameter": 0, "secondary": 101,
                "world": w, "action_revision": rev, "reason": "watch test",
            },
        })
        replies = [reply, json.dumps({"turn": 2, "stop": "done"})]
        out_dir = Path(self.temp.name) / "watch_out"
        summary = lp.run_llm_session(
            Path(self.temp.name), 1, out_dir,
            lambda _ctx: replies.pop(0),
            max_actions=5, user_watch=True, watch_stream=buf,
        )
        self.assertEqual(summary["reason"], "MODEL_STOP")
        feed_text = buf.getvalue()
        self.assertIn("Turn 001", feed_text)
        self.assertIn("research.start(0,101)", feed_text)
        self.assertIn("watch test", feed_text)
        self.assertTrue((out_dir / "watch-feed.jsonl").is_file())
        self.assertTrue((out_dir / "watch-feed.log").is_file())

        run_dir = ROOT / "test" / "reports" / "_unit_test_watch_run"
        paths = wl.resolve_run_paths(run_dir)
        self.assertEqual(paths["host"], run_dir.resolve() / "host")
        with self.assertRaisesRegex(ValueError, "RUN_DIR_MUST_BE_FRESH_SUBDIR_OF_TEST_REPORTS"):
            wl.resolve_run_paths(ROOT / "test" / "reports")
        env = wl.build_launch_env(ROOT, run_dir)
        self.assertEqual(env["HOI4_AGENT_BRIDGE_READONLY"], "1")
        self.assertEqual(env["SteamAppId"], "394360")
        args = wl.build_arg_parser().parse_args(["--run-dir", str(run_dir), "--keep-open", "--tag", "GER", "--user-watch"])
        self.assertTrue(args.keep_open)
        self.assertTrue(args.user_watch)
        self.assertEqual(args.tag, "GER")

    def test_solo_only_ops_raise_unambiguous_error_in_multi_batch(self):
        w = self.state["snapshot"]["world"]["incarnation"]
        rev = self.state["snapshot"]["action_revision"]
        ev = {"turn": 1, "world": w, "action_revision": rev, "remaining": {"actions": 10, "hours": 100}}
        msg = {
            "turn": 1,
            "batch": [
                {"operation": "production.assign", "parameter": 0, "secondary": 1, "world": w, "action_revision": rev, "reason": "a"},
                {"operation": "military.frontline_create", "parameter": 1, "secondary": 1, "world": w, "action_revision": rev, "reason": "b"},
            ],
        }
        with self.assertRaisesRegex(ValueError, "BATCH_SOLO_ONLY_OP:military.frontline_create"):
            lp._validate_turn_message_context(ev, msg)

    def test_unit_required_validation_and_watch_at_war(self):
        w = self.state["snapshot"]["world"]["incarnation"]
        rev = self.state["snapshot"]["action_revision"]
        bad = {"operation": "military.attack", "parameter": 0, "secondary": 6583, "world": w, "action_revision": rev, "reason": "attack"}
        with self.assertRaisesRegex(ValueError, "UNIT_ID_REQUIRED:military.attack"):
            lp._validate_decision_shape(bad)
        good = dict(bad, unit="0000000100000033")
        lp._validate_decision_shape(good)

        fb = decision_feedback.build_rejection_feedback(
            {"military": {"units": [{"id": "0000000100000033"}]}},
            bad,
            "UNIT_ID_REQUIRED",
        )
        self.assertEqual(fb["legal_alternatives"], ["0000000100000033"])

        rec = lp.build_watch_record(
            {
                "turn": 1,
                "world": w,
                "action_revision": rev,
                "digest": {
                    "meta": {"time": {"date": "1936.08.22.12"}, "total_hours": 100},
                    "domains": {"military": {"at_war": True}},
                },
            },
            {"decision": good},
            [{"result": {"status": "ok"}, "op": "military.attack"}],
            None,
        )
        self.assertTrue(rec["at_war"])

        # Insufficient PP justification rejection gives concrete PP numbers + time.wait instead of looping options.
        snap = self.state["snapshot"]
        j_state = {
            "snapshot": snap,
            "military": {"armies": {"targets": [{"index": 1, "id": "0000000100000035", "eligible": False}]}},
            "war_justification_options": {
                "available": True,
                "complete": True,
                "target_country_id": 6,
                "political_power_raw": "3177600",
                "options": [
                    {"state_id": 8, "state_name": "Luxembourg", "initial_political_power_cost_raw": "5000000", "fixed_scale": 100000, "can_start": False}
                ],
                "context": {"session": snap["session"], "world": snap["world"], "action_revision": snap["action_revision"]},
            },
        }
        j_fb = decision_feedback.build_rejection_feedback(
            j_state,
            {"operation": "diplomacy.justify_state", "parameter": 6, "secondary": 8},
            "WAR_JUSTIFICATION_OPTIONS_REQUIRED_OR_STALE_OR_INELIGIBLE",
        )
        self.assertIn("31.78 PP < 50.00 PP", j_fb["hint"])
        self.assertIn("time.wait", j_fb["hint"])

        l_fb = decision_feedback.build_rejection_feedback(
            j_state,
            {"operation": "military.army_leader_options", "parameter": 1, "secondary": 0},
            "ARMY_LEADER_CURRENT_TARGET_REQUIRED",
        )
        self.assertIn("do NOT retry army_leader_options", l_fb["hint"])

        j_state["military"]["armies"]["targets"][0]["training"] = {
            "enabled": False, "can_request_start": False, "can_request_stop": False,
        }
        t_fb = decision_feedback.build_rejection_feedback(
            j_state,
            {"operation": "military.army_training", "parameter": 1, "secondary": 1},
            "ARMY_TRAINING_CURRENT_SCOPE_REQUIRED",
        )
        self.assertIn("can_request_start=true", t_fb["hint"])
        self.assertEqual(t_fb["legal_alternatives"], {"can_start_armies": [], "can_stop_armies": []})

        f_state = {
            "military": {
                "armies": {
                    "targets": [{
                        "index": 1,
                        "id": "0000000100000035",
                        "training": {"enabled": True, "until_trained": False, "all_members_owned_flat": True},
                        "frontline_roots": {"orders": []},
                    }]
                }
            },
            "frontline_options": {"can_create": False},
        }
        f_fb = decision_feedback.build_rejection_feedback(
            f_state,
            {"operation": "military.frontline_create", "parameter": 1, "secondary": 9},
            "FRONTLINE_CREATE_NOT_ALLOWED",
        )
        self.assertIn("military.army_training(1, 0)", f_fb["hint"])

    def test_openai_client_retries_transient_remote_disconnect(self):
        attempts = {"n": 0}

        class FlakySocketHandler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                _ = self.rfile.read(length)
                attempts["n"] += 1
                if attempts["n"] == 1:
                    self.connection.close()
                    return
                resp = json.dumps({"choices": [{"message": {"content": '{"turn": 1, "stop": "reconnected"}'}}]}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(resp)))
                self.end_headers()
                self.wfile.write(resp)

        server = ThreadingHTTPServer(("127.0.0.1", 0), FlakySocketHandler)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            client = lp.OpenAICompatibleClient(f"http://127.0.0.1:{port}/v1", "m")
            with patch.object(lp.time, "sleep"):
                reply = client({"system_prompt": "s", "user_prompt": "u", "remaining_seconds": 30})
            self.assertEqual(attempts["n"], 2)
            self.assertEqual(json.loads(reply["raw_text"]), {"turn": 1, "stop": "reconnected"})
        finally:
            server.shutdown()
            server.server_close()

    def test_event_observable_accepts_popups_and_rejects_mismatched_counts(self):
        base_ev = {
            "snapshot": {"capabilities": {"events": {"available": True, "choose_available": False, "dismiss_popup_available": True}}},
            "events": {
                "available": True,
                "complete": True,
                "pending_count": 0,
                "events": [],
                "popups_available": True,
                "dismiss_popup_available": True,
                "popups": [{"id": 12345, "source": "notification", "kind": "CWarDeclared", "title": "War"}],
            },
        }
        self.assertTrue(ps._event_observable(base_ev))
        empty_popups = copy.deepcopy(base_ev)
        empty_popups["events"]["popups"] = []
        self.assertFalse(ps._event_observable(empty_popups))
        mismatch = copy.deepcopy(base_ev)
        mismatch["events"]["pending_count"] = 1
        self.assertFalse(ps._event_observable(mismatch))
        incomplete = copy.deepcopy(base_ev)
        incomplete["events"]["complete"] = False
        self.assertFalse(ps._event_observable(incomplete))

    def test_focus_feedback_and_prompt_rules(self):
        st = copy.deepcopy(self.state)
        st["focus"] = {
            "current": None,
            "candidates": [
                {"focus": 401, "name": "rhineland", "selectable_now": True},
                {"focus": 402, "name": "blocked", "selectable_now": False},
            ],
        }
        fb1 = decision_feedback.build_rejection_feedback(st, {"operation": "focus.select", "parameter": 999, "secondary": 0}, "FOCUS_NOT_CURRENTLY_SELECTABLE")
        self.assertIn("selectable_now=true", fb1["hint"])
        self.assertEqual([x["focus"] for x in fb1["legal_alternatives"]], [401])

        st["focus"]["current"] = {"focus": 401, "name": "rhineland"}
        fb2 = decision_feedback.build_rejection_feedback(st, {"operation": "focus.select", "parameter": 401, "secondary": 0}, "FOCUS_NOT_CURRENTLY_SELECTABLE")
        self.assertIn("already in progress", fb2["hint"])

        idea_fb = decision_feedback.build_rejection_feedback(st, {"operation": "politics.select_idea", "parameter": 999, "secondary": 0}, "IDEA_NOT_CURRENTLY_SELECTABLE")
        self.assertIn("politics.appoint_advisor", idea_fb["hint"])

        st["production"] = {"available_military_factories": 0, "lines": [{"line": 5, "requested_factories": 4}]}
        prod_fb = decision_feedback.build_rejection_feedback(st, {"operation": "production.assign", "parameter": 5, "secondary": 8}, "PRODUCTION_ASSIGN_INSUFFICIENT_FACTORIES")
        self.assertIn("NEW TOTAL", prod_fb["hint"])

        prompt = lp.build_system_prompt()
        self.assertIn("politics.appoint_advisor", prompt)
        self.assertIn("diplomacy.improve_relations", prompt)


if __name__ == "__main__":
    unittest.main()

"""Regression tests for the recoverable player entrypoint; no game or GUI."""
import copy
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
import player_session as base
import player_session_recoverable as recoverable

UNIT = "0000000400000033"


def fixture_state():
    return {
        "snapshot": {"session": {"id": "70616-0000000000000001"},
                     "world": {"incarnation": 2}, "mode": "singleplayer",
                     "time": {"paused": True}, "action_revision": 7,
                     "state": {"date": {"raw": 100}}},
        "military": {"units": [{"id": UNIT, "cancel": {"available": True, "legal": False}}]},
        "research": {"time_wait": {"capability_catalog_version": 1, "max_hours": 720,
                                   "supported_actions": ["time.wait"]}},
    }


def cancel(turn=1):
    return {"turn": turn, "decision": {"operation": "military.cancel", "parameter": 0,
            "secondary": 0, "unit": UNIT, "world": 2, "action_revision": 7,
            "reason": "attempt an ineligible cancellation"}}


def wait(turn=2):
    return {"turn": turn, "decision": {"operation": "time.wait", "parameter": 2,
            "secondary": 0, "world": 2, "action_revision": 7,
            "reason": "choose a different legal action"}}


class RecoverableEntrypointTests(unittest.TestCase):
    def run_session(self, messages, *, state=None, fresh=None, max_actions=6, reject_native=False):
        state = copy.deepcopy(state or fixture_state())
        calls = []
        source = io.StringIO("".join(json.dumps(x) + "\n" for x in messages))
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "session"
            argv = ["player_session_recoverable", "--host", tmp, "--pid", "70616",
                    "--output", str(path), "--emit", "reference", "--max-seconds", "300",
                    "--max-actions", str(max_actions), "--max-hours", "24"]
            def capture(*args):
                return copy.deepcopy(state)
            def observe(*args):
                return copy.deepcopy(fresh if fresh is not None else state["snapshot"])
            def act(host, pid, op, parameter=0, **kwargs):
                calls.append(op)
                if op == "time.pause":
                    return {"status": "completed", "code": "OK", "request_id": "pause"}
                if reject_native:
                    return {"status": "rejected", "code": "CONTEXT_UNAVAILABLE", "request_id": "no"}
                self.assertEqual(op, "time.wait")
                before = state["snapshot"]["state"]["date"]["raw"]
                callback = kwargs.get("on_request")
                if callback:
                    callback({"request_id": "ok", "phase": "prepared_before_exchange"})
                state["snapshot"]["state"]["date"]["raw"] += parameter
                state["snapshot"]["action_revision"] += 1
                return {"status": "completed", "code": "OK", "request_id": "ok",
                        "before_raw": before, "after_raw": before + parameter,
                        "world": 2, "paused": True, "wait": {"hour_checks": parameter}}
            with patch.object(sys, "argv", argv), patch.object(sys, "stdin", source), \
                 patch.object(sys, "stdout", output), patch.object(base, "capture", side_effect=capture), \
                 patch.object(base, "observe", side_effect=observe), patch.object(base, "act", side_effect=act):
                code = recoverable.main()
            events = [json.loads(line) for line in output.getvalue().splitlines()]
            record = json.loads((path / "session.json").read_text(encoding="utf8"))
            files = {p.name for p in path.iterdir()}
        return code, events, record, calls, files

    def test_rejected_cancel_then_new_legal_decision(self):
        code, events, record, calls, files = self.run_session([cancel(), wait(), {"turn": 3, "stop": "done"}])
        self.assertEqual(code, 0)
        self.assertEqual([e["event"] for e in events], ["observation", "observation", "observation", "stopped"])
        self.assertEqual([e["turn"] for e in events[:3]], [1, 2, 3])
        self.assertEqual(events[1]["previous_rejection"]["reason"], "CANCEL_NOT_CURRENTLY_LEGAL")
        self.assertEqual(calls, ["time.wait"])
        self.assertEqual(record["actions"], 2)
        self.assertEqual(record["observed_hours"], 2)
        self.assertEqual(record["steps"][0]["status"], "locally_rejected")
        self.assertNotIn("native-request-0001.json", files)
        self.assertIn("native-request-0002.json", files)
        self.assertIn("model-input-0001.txt", files)

    def test_wrong_revision_unitless_action_gets_fresh_decision_not_replay(self):
        bad = wait(1)
        bad["decision"]["action_revision"] = 6
        code, events, record, calls, files = self.run_session([bad, wait(2), {"turn": 3, "stop": "done"}])
        self.assertEqual(code, 0)
        self.assertEqual(events[1]["previous_rejection"]["reason"], "DECISION_REVISION_MISMATCH")
        self.assertEqual(events[1]["previous_rejection"]["expected_action_revision"], 7)
        self.assertEqual(calls, ["time.wait"])
        self.assertEqual(record["observed_hours"], 2)
        self.assertNotIn("native-request-0001.json", files)
        self.assertIn("native-request-0002.json", files)

    def test_wrong_world_or_unit_bearing_revision_remains_fail_closed(self):
        wrong_world = wait(1)
        wrong_world["decision"]["world"] = 3
        code, events, record, calls, _ = self.run_session([wrong_world])
        self.assertEqual(code, 1)
        self.assertEqual(events[-1]["reason"], "ERROR:DECISION_CONTEXT_MISMATCH")
        self.assertEqual(calls, [])
        unit_stale = cancel()
        unit_stale["decision"]["action_revision"] = 6
        code, events, record, calls, _ = self.run_session([unit_stale])
        self.assertEqual(code, 1)
        self.assertEqual(events[-1]["reason"], "ERROR:DECISION_CONTEXT_MISMATCH")
        self.assertEqual(calls, [])

    def test_revision_recovery_does_not_treat_missing_unit_as_valid(self):
        malformed = cancel()
        malformed["decision"].pop("unit")
        malformed["decision"]["action_revision"] = 6
        code, events, record, calls, _ = self.run_session([malformed])
        self.assertEqual(code, 1)
        self.assertEqual(events[-1]["reason"], "ERROR:DECISION_CONTEXT_MISMATCH")
        self.assertEqual(record["actions"], 0)
        self.assertEqual(calls, [])

    def test_wrong_revision_with_fresh_state_change_still_stops(self):
        bad = wait(1)
        bad["decision"]["action_revision"] = 6
        fresh = fixture_state()["snapshot"]
        fresh["action_revision"] = 8
        code, events, record, calls, _ = self.run_session([bad], fresh=fresh)
        self.assertEqual(code, 1)
        self.assertEqual(events[-1]["reason"], "ERROR:OBSERVATION_STALE_NO_RESEND")
        self.assertEqual(calls, [])
        self.assertEqual(record["actions"], 0)

    def test_rejections_use_the_existing_action_budget(self):
        code, events, record, calls, _ = self.run_session([cancel(1), cancel(2), cancel(3)], max_actions=3)
        self.assertEqual(code, 0)
        self.assertEqual(events[-1]["reason"], "ACTION_BUDGET_EXHAUSTED")
        self.assertEqual(events[-1]["previous_rejection"]["reason"], "CANCEL_NOT_CURRENTLY_LEGAL")
        self.assertEqual(record["actions"], 3)
        self.assertEqual(len(record["local_rejections"]), 3)
        self.assertEqual(calls, [])

    def test_stale_revision_and_changed_world_fail_closed(self):
        for key in ("revision", "world"):
            fresh = fixture_state()["snapshot"]
            if key == "revision":
                fresh["action_revision"] += 1
                expected = "ERROR:OBSERVATION_STALE_NO_RESEND"
            else:
                fresh["world"]["incarnation"] += 1
                expected = "ERROR:SESSION_WORLD_CHANGED"
            code, events, record, calls, _ = self.run_session([cancel()], fresh=fresh)
            self.assertEqual(code, 1)
            self.assertEqual(events[-1]["reason"], expected)
            self.assertEqual(calls, [])
            self.assertEqual(record["actions"], 0)

    def test_unpaused_session_still_uses_base_safety_pause(self):
        fresh = fixture_state()["snapshot"]
        fresh["time"]["paused"] = False
        code, events, record, calls, _ = self.run_session([cancel()], fresh=fresh)
        self.assertEqual(code, 1)
        self.assertEqual(events[-1]["reason"], "ERROR:EXTERNAL_UNPAUSE")
        self.assertEqual(calls, ["time.pause"])
        self.assertEqual(record["actions"], 0)

    def test_native_rejection_is_not_replayed_or_recategorized(self):
        state = fixture_state()
        state["military"]["units"][0]["cancel"]["legal"] = True
        code, events, record, calls, _ = self.run_session([cancel()], state=state, reject_native=True)
        self.assertEqual(code, 1)
        self.assertEqual(events[-1]["reason"], "ERROR:NATIVE_ACTION_NOT_CONFIRMED:CONTEXT_UNAVAILABLE")
        self.assertEqual(calls, ["military.cancel"])
        self.assertEqual(record["steps"][0]["status"], "failed_no_resend")

    def test_malformed_decision_is_not_treated_as_recoverable(self):
        bad = cancel()
        bad["decision"]["reason"] = ""
        code, events, record, calls, _ = self.run_session([bad])
        self.assertEqual(code, 1)
        self.assertEqual(events[-1]["reason"], "ERROR:DECISION_REASON_REQUIRED")
        self.assertEqual(record["actions"], 0)
        self.assertEqual(calls, [])

    def test_single_research_start_xor_recovers_without_calling_act(self):
        state = fixture_state()
        state["research"] = {
            "catalog_complete": True,
            "time_wait": {"available": True, "capability_catalog_version": 1, "supported_actions": ["time.wait"], "max_hours": 24},
            "slots": [
                {"slot": 0, "technology_id": 345, "technology": "concentrated_industry", "decision_info": {"requirements": {"mutually_exclusive_peers": [{"id": 350, "name": "dispersed_industry"}]}}},
                {"slot": 1, "technology_id": 0, "technology": ""},
            ],
            "candidates": [
                {"id": 350, "name": "dispersed_industry", "native_start_check_passed": True},
                {"id": 351, "name": "saturated_tech", "native_start_check_passed": True, "decision_info": {"completion_threshold_reached": True}},
                {"id": 352, "name": "electronic_mechanical_engineering", "native_start_check_passed": True},
            ],
        }
        msg = {"turn": 1, "decision": {"operation": "research.start", "parameter": 1, "secondary": 350, "world": 2, "action_revision": 7, "reason": "xor peer"}}
        code, events, record, calls, _ = self.run_session([msg], state=state)
        self.assertEqual(code, 0)
        self.assertEqual(calls, [])
        self.assertEqual(record["actions"], 1)
        self.assertEqual(events[1]["previous_rejection"]["reason"], "RESEARCH_START_CANDIDATE_NOT_ELIGIBLE")
        self.assertEqual(events[1]["previous_rejection"]["legal_alternatives"], {"slots": [1], "candidates": [352]})

    def test_order_options_wrong_unit_recovers_with_quoted_unit_hint(self):
        state = fixture_state()
        state["military"]["units"].append({"id": "0000000200000033", "province": 673, "destination": 0})
        state["ordinary_order_options"] = {
            "available": True,
            "complete": True,
            "capability_catalog_version": 1,
            "context": {"session": {"id": "70616-0000000000000001"}, "world": {"incarnation": 2}, "action_revision": 7},
            "unit": "0000000200000033",
            "from": 673,
            "options": [{"unit": "0000000200000033", "from": 673, "target": 9648, "legal_move": False, "legal_attack": True}],
        }
        msg = {
            "turn": 1,
            "decision": {
                "operation": "military.attack",
                "parameter": 0,
                "secondary": 9648,
                "unit": state["military"]["units"][0]["id"],
                "world": 2,
                "action_revision": 7,
                "reason": "stale wrong unit attack",
            },
        }
        code, events, record, calls, _ = self.run_session([msg], state=state)
        self.assertEqual(code, 0)
        self.assertEqual(calls, [])
        rej = events[1]["previous_rejection"]
        self.assertEqual(rej["reason"], "ORDER_OPTIONS_REQUIRED_OR_STALE_OR_WRONG_UNIT")
        self.assertEqual(rej["legal_alternatives"], {"quoted_unit": "0000000200000033", "targets": [9648]})

    def test_missing_cancel_observation_does_not_fabricate_a_local_rejection(self):
        state = fixture_state()
        state["military"]["units"][0]["cancel"]["available"] = False
        code, events, record, calls, _ = self.run_session([cancel()], state=state, reject_native=True)
        self.assertEqual(code, 1)
        self.assertEqual(calls, ["military.cancel"])
        self.assertEqual(record["local_rejections"], [])

    def test_stale_local_rejection_records_expected_actual_and_caught_reason(self):
        state = copy.deepcopy(fixture_state())
        fresh = copy.deepcopy(state["snapshot"])
        fresh["action_revision"] = 12
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(base, "capture", side_effect=lambda *a: copy.deepcopy(state)), \
                 patch.object(base, "observe", side_effect=lambda *a: copy.deepcopy(fresh)):
                s = recoverable.RecoverablePlayerSession(tmp, 70616, Path(tmp) / "out", max_actions=6, max_hours=24, max_seconds=300)
                bad = cancel(1)
                bad["decision"]["action_revision"] = 7
                with self.assertRaisesRegex(ValueError, "^OBSERVATION_STALE_NO_RESEND$"):
                    s.step(bad)
                self.assertEqual(s.last_stale_context["expected_action_revision"], 7)
                self.assertEqual(s.last_stale_context["actual_action_revision"], 12)
                self.assertEqual(s.last_stale_context["caught_local_rejection"]["reason"], "CANCEL_NOT_CURRENTLY_LEGAL")
                # refresh_full resynchronizes and clears last_stale_context.
                state["snapshot"]["action_revision"] = 12
                s.refresh_full()
                self.assertEqual(s.state["snapshot"]["action_revision"], 12)
                self.assertIsNone(s.last_stale_context)

    def test_batch_substep_illegal_cancel_recovers_locally_without_native_crash(self):
        state = copy.deepcopy(fixture_state())
        u_ok = "0000071000000033"
        u_bad = "0000071100000033"
        state["military"]["units"] = [
            {"id": u_ok, "province": 100, "destination": 101, "cancel": {"available": True, "legal": True}},
            {"id": u_bad, "province": 102, "destination": 0, "cancel": {"available": True, "legal": False}},
        ]
        state["snapshot"].setdefault("capabilities", {}).setdefault("actions", {})["allowed"] = ["military.cancel", "time.advance"]
        state["snapshot"]["capabilities"]["actions"]["available"] = True
        rev = [state["snapshot"]["action_revision"]]
        dispatched = []

        def fake_act(host, pid, op, param, *, snapshot, **kw):
            dispatched.append((op, kw.get("unit")))
            rev[0] += 1
            return {
                "status": "completed",
                "code": "OK",
                "world": snapshot["world"]["incarnation"],
                "action_revision": rev[0],
                "before_raw": snapshot["state"]["date"]["raw"],
                "after_raw": snapshot["state"]["date"]["raw"],
                "paused": True,
            }

        def fake_obs(pid):
            s = copy.deepcopy(state["snapshot"])
            s["action_revision"] = rev[0]
            return s

        def fake_cap(host, pid):
            st = copy.deepcopy(state)
            st["snapshot"]["action_revision"] = rev[0]
            return st

        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(base, "capture", side_effect=fake_cap), \
                 patch.object(base, "observe", side_effect=fake_obs), \
                 patch.object(base, "act", side_effect=fake_act):
                s = recoverable.RecoverablePlayerSession(tmp, 70616, Path(tmp) / "out", max_actions=6, max_hours=24, max_seconds=300)
                w_id = state["snapshot"]["world"]["incarnation"]
                r_id = state["snapshot"]["action_revision"]
                batch_msg = {
                    "turn": 1,
                    "batch": [
                        {"operation": "military.cancel", "parameter": 0, "secondary": 0, "unit": u_ok, "world": w_id, "action_revision": r_id, "reason": "cancel ok"},
                        {"operation": "military.cancel", "parameter": 0, "secondary": 0, "unit": u_bad, "world": w_id, "action_revision": r_id, "reason": "cancel bad"},
                    ],
                }
                s.step(batch_msg)
                self.assertEqual(dispatched, [("military.cancel", u_ok)])
                self.assertEqual(s.record["local_rejections"][-1]["reason"], "CANCEL_NOT_CURRENTLY_LEGAL")
                self.assertEqual(s.record["local_rejections"][-1]["batch_index"], 1)
                self.assertEqual(s.record["local_rejections"][-1]["completed_in_batch"], 1)


if __name__ == "__main__":
    unittest.main()

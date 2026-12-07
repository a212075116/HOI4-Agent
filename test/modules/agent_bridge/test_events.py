"""Typed event client/policy and partial time accounting. No game ABI mock claim."""
import copy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
import act
import episode
import observe
from attention_policy import AttentionPolicy
import test_player_session as fixtures


class ClientTests(unittest.TestCase):
    def snapshot(self):
        return dict(session=dict(id="1-0000000000000001"), world=dict(incarnation=1), action_revision=2,
                    capabilities=dict(events=dict(available=True, choose_available=True)))

    def test_select_payload(self):
        sent = []
        with patch.object(act, "ticks", return_value=0), patch.object(act, "exchange", side_effect=lambda h, p, b: sent.append(b) or dict(code="OK", status="completed")):
            act.act(Path.cwd(), 1, "events.choose", 77, technology=1, snapshot=self.snapshot())
        wire = act.REQUEST.unpack(sent[0]); self.assertEqual((wire[3], wire[-2], wire[-1]), (24, 77, 1))

    def test_invalid_input_never_sent(self):
        for event, option in [(0, 0), (-1, 0), (0x80000000, 0), (77, 128), (77, -1), (True, 1), (77, True)]:
            with self.subTest(event=event, option=option), patch.object(act, "exchange") as send, self.assertRaises(ValueError):
                act.act(Path.cwd(), 1, "events.choose", event, technology=option, snapshot=self.snapshot())
            send.assert_not_called()

    def test_missing_capability_refused(self):
        s = self.snapshot(); s["capabilities"] = {}
        with self.assertRaises(ValueError): act.act(Path.cwd(), 1, "events.choose", 77, technology=1, snapshot=s)

    def test_model_only_offered_allowed_option(self):
        s = dict(snapshot=self.snapshot(), events=dict(available=True, complete=True, events=[dict(id=77, options=[dict(index=0, can_select=False), dict(index=1, can_select=True)])]))
        d = dict(operation="events.choose", parameter=77, secondary=1, world=1, action_revision=2)
        self.assertEqual(episode.validate_decision(s, d), ("events.choose", 77, 1))
        for event, option in [(77, 0), (78, 1), (77, 2)]:
            d.update(parameter=event, secondary=option)
            with self.assertRaises(ValueError): episode.validate_decision(s, d)

    def test_malformed_event_domain_is_not_empty(self):
        base = dict(snapshot=dict(mode="singleplayer", session=dict(id="x"), world=dict(incarnation=1)))
        for events in (dict(available=False, complete=False, pending_count=0, events=[]),
                       dict(available=True, complete=True, pending_count=1, events=[]),
                       dict(available=True, complete=True, pending_count=1, events=[dict(id=True, requires_choice=True)])):
            state = dict(base, events=events)
            self.assertTrue(AttentionPolicy(state, [], research_idle=False, focus_idle=False, required_events=True).initial["should_stop"])

    def test_new_flag_and_old_absence(self):
        values = [0x314F4148, 3, 112, 123, 456, 1, 10000, 88, 255, 0, 15, 1000, 1936, 1, 1, 12, 42, 0, 0, 1, 1, 0, 5]
        self.assertFalse(observe.decode(observe.WIRE.pack(*values), 123, 456, 10100)["capabilities"]["events"]["available"])
        values[8] |= 2097152
        s = observe.decode(observe.WIRE.pack(*values), 123, 456, 10100)
        self.assertIn("events.choose", s["capabilities"]["actions"]["allowed"])
        self.assertIn("events.observe", s["capabilities"]["actions"]["queries"])

    def test_global_choice_not_army_watch(self):
        s = dict(snapshot=dict(mode="singleplayer", session=dict(id="x"), world=dict(incarnation=1)),
                 events=dict(available=True, complete=True, pending_count=1, events=[dict(id=77, requires_choice=True)]))
        p = AttentionPolicy(s, [], research_idle=False, focus_idle=False, required_events=True)
        self.assertEqual(p.initial["raised"], [dict(code="EVENT_CHOICE_REQUIRED", event=77)])


class InterruptTests(unittest.TestCase):
    setUp = fixtures.SessionTests.setUp
    tearDown = fixtures.SessionTests.tearDown
    act = fixtures.SessionTests.act
    session = fixtures.SessionTests.session
    message = fixtures.SessionTests.message

    def interrupt(self, delta=2, status="completed", receipt_delta=None):
        def execute(*args, **kwargs):
            before = self.state["snapshot"]["state"]["date"]["raw"]
            self.state["snapshot"]["state"]["date"]["raw"] += delta
            self.state["snapshot"]["action_revision"] += 1
            return dict(request_id="interrupt", status=status, code="EVENT_REQUIRED", paused=True, world=1,
                        before_raw=before, after_raw=before + (delta if receipt_delta is None else receipt_delta))
        return execute

    def test_partial_progress_refunds_only_confirmed_unused_hours(self):
        s = self.session(max_hours=10)
        with patch.object(fixtures.ps, "act", side_effect=self.interrupt()):
            self.assertEqual(s.step(self.message(s, param=5)), "EVENT_REQUIRED")
        self.assertEqual((s.record["charged_hours"], s.record["observed_hours"]), (2, 2))
        self.assertEqual(s.record["steps"][0]["released_unused_hours"], 3)
        self.assertTrue(s.record["steps"][0]["interrupted"])
        self.assertTrue((s.output / "receipt-0001.json").exists())

    def test_preflight_refusal_can_return_zero_progress(self):
        s = self.session()
        with patch.object(fixtures.ps, "act", side_effect=self.interrupt(0, "rejected")):
            self.assertEqual(s.step(self.message(s, param=5)), "EVENT_REQUIRED")
        self.assertEqual(s.record["observed_hours"], 0)
        self.assertEqual(s.record["charged_hours"], 0)
        self.assertEqual(s.record["steps"][0]["released_unused_hours"], 5)

    def test_overshoot_not_hidden_by_interruption(self):
        s = self.session()
        with patch.object(fixtures.ps, "act", side_effect=self.interrupt(6)), self.assertRaisesRegex(ValueError, "UNEXPECTED_GAME_TIME_DELTA"):
            s.step(self.message(s, param=5))
        self.assertEqual(s.record["steps"][0]["status"], "failed_no_resend")
        self.assertEqual(s.record["charged_hours"], 5)

    def test_receipt_must_match_observed_delta(self):
        s = self.session()
        with patch.object(fixtures.ps, "act", side_effect=self.interrupt(2, receipt_delta=1)), self.assertRaisesRegex(ValueError, "INTERRUPTION_RECEIPT_MISMATCH"):
            s.step(self.message(s, param=5))
        self.assertEqual(s.record["charged_hours"], 5)

    def test_one_late_hour_requires_matching_post_frame_proof(self):
        session = self.session(max_hours=10)
        execute = self.interrupt(2, receipt_delta=1)
        def reconcile(*args, **kwargs):
            receipt = execute(*args, **kwargs)
            receipt["done_ms"] = 100
            receipt["post_time_frame"] = dict(request_id=receipt["request_id"],native_after_raw=receipt["after_raw"],observed_after_raw=receipt["after_raw"]+1,published_ms=101,scope="bounded_interruption_post_receipt_hour")
            return receipt
        with patch.object(fixtures.ps, "act", side_effect=reconcile):
            self.assertEqual(session.step(self.message(session, param=5)), "EVENT_REQUIRED")
        step=session.record["steps"][0]
        self.assertEqual((session.record["charged_hours"],session.record["observed_hours"]),(2,2))
        self.assertEqual(step["released_unused_hours"],3)
        self.assertEqual(step["receipt"]["after_raw"]+1,step["after_raw"])
        self.assertEqual(step["stop_reconciliation"]["additional_observed_hours"],1)



if __name__ == "__main__":
    unittest.main()

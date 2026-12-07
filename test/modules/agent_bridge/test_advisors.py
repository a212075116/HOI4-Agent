"""Typed appointment client/decision checks, not native ABI acceptance."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
import act
import episode
import observe
import test_player_session as fixtures


class ClientTests(unittest.TestCase):
    def snapshot(self):
        return dict(session=dict(id="1-0000000000000001"), world=dict(incarnation=1), action_revision=2,
                    capabilities=dict(politics=dict(available=True, advisors_available=True)))

    def state(self):
        return dict(snapshot=self.snapshot(), politics=dict(advisors=dict(available=True, candidates=[dict(id=7, can_appoint=True, installed=False)])))

    def decision(self):
        return dict(operation="politics.appoint_advisor", parameter=7, secondary=0, world=1, action_revision=2)

    def test_payload(self):
        sent = []
        with patch.object(act, "ticks", return_value=0), patch.object(act, "exchange", side_effect=lambda h, p, b: sent.append(b) or dict(code="OK", status="completed")):
            act.act(Path.cwd(), 1, "politics.appoint_advisor", 7, snapshot=self.snapshot())
        v = act.REQUEST.unpack(sent[0]); self.assertEqual((v[3], v[-2], v[-1]), (25, 7, 0))

    def test_invalid_ids(self):
        for value in (0, -1, 4097, True, 1.5):
            with self.subTest(value=value), patch.object(act, "exchange") as send, self.assertRaises(ValueError):
                act.act(Path.cwd(), 1, "politics.appoint_advisor", value, snapshot=self.snapshot())
            send.assert_not_called()

    def test_no_secondary_override(self):
        for secondary in (1, True, False, 0.0):
            with self.subTest(secondary=secondary), patch.object(act, "exchange") as send, self.assertRaises(ValueError):
                act.act(Path.cwd(), 1, "politics.appoint_advisor", 7, technology=secondary, snapshot=self.snapshot())
            send.assert_not_called()

    def test_missing_capability(self):
        s = self.snapshot(); s["capabilities"]["politics"]["advisors_available"] = False
        with self.assertRaises(ValueError): act.act(Path.cwd(), 1, "politics.appoint_advisor", 7, snapshot=s)

    def test_model_only_current_eligible_id(self):
        self.assertEqual(episode.validate_decision(self.state(), self.decision()), ("politics.appoint_advisor", 7, 0))
        for field, value in (("can_appoint", False), ("can_appoint", "true"), ("installed", True)):
            s = self.state(); s["politics"]["advisors"]["candidates"][0][field] = value
            with self.assertRaises(ValueError): episode.validate_decision(s, self.decision())

    def test_hidden_or_unknown_id(self):
        d = self.decision(); d["parameter"] = 8
        with self.assertRaises(ValueError): episode.validate_decision(self.state(), d)

    def test_stale_context(self):
        d = self.decision(); d["world"] = 2
        with self.assertRaises(ValueError): episode.validate_decision(self.state(), d)

    def test_advisor_absence_does_not_disable_law_decision(self):
        s = self.state(); s["politics"]["advisors"]["available"] = False
        d = self.decision(); d.update(operation="politics.select_law", parameter=0)
        self.assertEqual(episode.validate_decision(s, d), ("politics.select_law", 0, 0))

    def test_new_flag_requires_politics(self):
        v = [0x314F4148, 3, 112, 123, 456, 1, 10000, 88, 255 | 4194304, 0, 15, 1000, 1936, 1, 1, 12, 42, 0, 0, 1, 1, 0, 5]
        with self.assertRaises(ValueError): observe.decode(observe.WIRE.pack(*v), 123, 456, 10100)
        v[8] |= 524288
        s = observe.decode(observe.WIRE.pack(*v), 123, 456, 10100)
        self.assertTrue(s["capabilities"]["politics"]["advisors_available"])
        self.assertIn("politics.appoint_advisor", s["capabilities"]["actions"]["allowed"])


class SessionTests(unittest.TestCase):
    setUp = fixtures.SessionTests.setUp
    tearDown = fixtures.SessionTests.tearDown
    act = fixtures.SessionTests.act
    session = fixtures.SessionTests.session
    message = fixtures.SessionTests.message

    def test_zero_hour_appointment(self):
        self.state["politics"] = dict(advisors=dict(available=True, candidates=[dict(id=7, can_appoint=True, installed=False)]))
        s = self.session()
        s.step(self.message(s, "politics.appoint_advisor", 7))
        self.assertEqual((s.record["actions"], s.record["charged_hours"], s.record["observed_hours"]), (1, 0, 0))
        self.assertTrue((s.output / "receipt-0001.json").exists())


if __name__ == "__main__":
    unittest.main()

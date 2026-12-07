"""Offline integration tests for batched turns, digest emission, and enriched recovery."""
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

import player_session as ps
import player_session_recoverable as recoverable

UNIT_A = "0000000100000033"


def make_playable_state():
    return {
        "snapshot": {
            "session": {"id": "555-0000000000000001"},
            "world": {"incarnation": 1},
            "mode": "singleplayer",
            "time": {"paused": True},
            "action_revision": 10,
            "state": {"date": {"raw": 100, "year": 1936, "month": 1, "day": 5, "hour": 5},
                      "player_country": {"id": 1, "tag": "GER"}},
        },
        "research": {
            "country": {"id": 1, "tag": "GER"},
            "slot_count": 2,
            "slots": [
                {"slot": 0, "technology_id": 0, "technology": None},
                {"slot": 1, "technology_id": 0, "technology": None},
            ],
            "candidates": [{"id": 101, "name": "tech_one"}, {"id": 102, "name": "tech_two"}],
            "time_wait": {"capability_catalog_version": 1, "max_hours": 720, "supported_actions": ["time.wait"]},
        },
        "focus": {
            "current": None,
            "candidates": [{"focus": 401, "name": "rhineland", "selectable_now": True}],
        },
        "military": {
            "units": [{"id": UNIT_A, "cancel": {"available": True, "legal": False},
                       "readiness": {"available": True, "strength_ratio_raw": 100000, "organization_ratio_raw": 100000},
                       "combat": {"available": True, "memberships": 0}}],
        },
        "politics": {
            "advisors": {"available": True, "candidates": [{"id": 12, "name": "schacht", "installed": False, "can_appoint": True}]},
        },
        "events": {
            "available": True,
            "complete": True,
            "pending_count": 1,
            "events": [{"id": 77, "title": "test_event", "requires_choice": True, "options": [{"index": 0, "can_select": True}]}],
        },
    }


class BatchAndDigestTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.state = make_playable_state()
        self.calls = []
        self.capture_count = 0
        self.interrupt_wait = False
        self.patches = [
            patch.object(ps, "capture", side_effect=self._capture),
            patch.object(ps, "observe", side_effect=lambda pid: copy.deepcopy(self.state["snapshot"])),
            patch.object(ps, "act", side_effect=self._act),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.temp.cleanup()

    def _capture(self, *args):
        self.capture_count += 1
        return copy.deepcopy(self.state)

    def _act(self, host, pid, op, param=0, **kw):
        self.calls.append((op, param, kw.get("technology", 0)))
        cb = kw.get("on_request")
        if cb:
            cb(dict(request_id=str(len(self.calls)), request_hex="00" * 64, phase="prepared_before_exchange"))
        if op == "research.start":
            self.state["research"]["slots"][param]["technology_id"] = kw.get("technology", 0)
        elif op == "focus.select":
            self.state["focus"]["current"] = {"focus": param}
        elif op == "time.wait":
            before = self.state["snapshot"]["state"]["date"]["raw"]
            if self.interrupt_wait:
                self.state["snapshot"]["state"]["date"]["raw"] += min(param, 3)
                self.state["snapshot"]["action_revision"] += 1
                return dict(
                    request_id=str(len(self.calls)), status="completed", code="EVENT_REQUIRED",
                    world=1, paused=True, before_raw=before, after_raw=before + min(param, 3),
                )
            self.state["snapshot"]["state"]["date"]["raw"] += param
        self.state["snapshot"]["action_revision"] += 1
        return dict(request_id=str(len(self.calls)), status="completed", code="OK")

    def _dec(self, op, param=0, sec=0, *, rev=10, world=1, **extra):
        d = dict(operation=op, parameter=param, secondary=sec, world=world, action_revision=rev, reason="batch test")
        d.update(extra)
        return d

    def test_batch_executes_four_ops_with_single_final_capture_and_digest(self):
        out = Path(self.temp.name) / "s1"
        s = ps.PlayerSession(Path(self.temp.name), 555, out, max_actions=10, emit="digest")
        self.assertEqual(self.capture_count, 1)  # init capture only
        self.assertTrue((out / "digest-0000.json").exists())
        ev0 = s.event()
        self.assertEqual(ev0["digest"]["alerts"]["idle_research_slots"], [0, 1])

        batch = [
            self._dec("research.start", 0, 101),
            self._dec("research.start", 1, 102),
            self._dec("focus.select", 401),
            self._dec("time.wait", 6),
        ]
        stop_code = s.step({"turn": 1, "batch": batch})
        self.assertIsNone(stop_code)
        self.assertEqual(self.capture_count, 2)  # ONLY 1 extra full capture for all 4 actions
        self.assertEqual(len(self.calls), 4)
        self.assertEqual(s.record["actions"], 4)
        self.assertEqual(s.record["charged_hours"], 6)
        self.assertEqual(s.record["observed_hours"], 6)
        for i in range(1, 5):
            self.assertTrue((out / f"receipt-{i:04d}.json").exists())
            self.assertTrue((out / f"decision-{i:04d}.json").exists())
        self.assertTrue((out / "digest-0004.json").exists())
        ev1 = s.event()
        self.assertEqual(ev1["turn"], 5)
        self.assertEqual(ev1["digest"]["diff"]["hours_elapsed"], 6)
        self.assertEqual(ev1["digest"]["diff"]["focus"], {"from": None, "to": 401})

    def test_batch_validation_guards(self):
        out = Path(self.temp.name) / "guards"
        s = ps.PlayerSession(Path(self.temp.name), 555, out, max_actions=5, allow_campaign_load=True)
        # Terminal op cannot precede another action
        with self.assertRaisesRegex(ValueError, "BATCH_TERMINAL_OP_MUST_BE_LAST"):
            s.step({"turn": 1, "batch": [self._dec("time.wait", 2), self._dec("focus.select", 401)]})
        # campaign.load cannot appear in multi-item batch
        with self.assertRaisesRegex(ValueError, "CAMPAIGN_LOAD_CANNOT_BATCH"):
            s.step({"turn": 1, "batch": [self._dec("focus.select", 401), self._dec("campaign.load", 1)]})
        # Batch cannot exceed remaining action budget
        with self.assertRaisesRegex(ValueError, "ACTION_BUDGET_EXCEEDED"):
            s.step({"turn": 1, "batch": [self._dec("focus.select", 401)] * 6})
        # Conflicting decision and batch keys rejected
        with self.assertRaisesRegex(ValueError, "CONFLICTING_MESSAGE_MODE"):
            s.step({"turn": 1, "decision": self._dec("focus.select", 401), "batch": [self._dec("focus.select", 401)]})
        self.assertEqual(self.calls, [])

    def test_batch_time_wait_interruption(self):
        self.interrupt_wait = True
        out = Path(self.temp.name) / "intr"
        s = ps.PlayerSession(Path(self.temp.name), 555, out, max_actions=10)
        reason = s.step({
            "turn": 1,
            "batch": [self._dec("research.start", 0, 101), self._dec("time.wait", 10)],
        })
        self.assertEqual(reason, "EVENT_REQUIRED")
        self.assertEqual(s.record["actions"], 2)
        self.assertEqual(s.record["charged_hours"], 3)
        self.assertEqual(s.record["steps"][-1]["released_unused_hours"], 7)
        self.assertEqual(s.record["observed_hours"], 3)

    def test_recoverable_enriched_feedback_and_partial_batch_recovery(self):
        out = Path(self.temp.name) / "rec"
        s = recoverable.RecoverablePlayerSession(Path(self.temp.name), 555, out, max_actions=10, emit="digest")
        # 1) Reject bad advisor ID with hint + legal_alternatives
        bad_adv = {"turn": 1, "decision": self._dec("politics.appoint_advisor", 999)}
        self.assertIsNone(s.step(bad_adv))
        ev1 = s.event()
        self.assertEqual(ev1["previous_rejection"]["reason"], "ADVISOR_NOT_CURRENTLY_APPOINTABLE")
        self.assertEqual(ev1["previous_rejection"]["legal_alternatives"], [{"id": 12, "name": "schacht"}])
        self.assertEqual(self.calls, [])

        # 2) Mid-batch recovery: step 0 (research.start) succeeds natively, step 1 (events.choose bad option) recovers!
        batch_msg = {
            "turn": 2,
            "batch": [
                self._dec("research.start", 0, 101),
                self._dec("events.choose", 77, 9),  # option 9 invalid
                self._dec("focus.select", 401),
            ],
        }
        self.assertIsNone(s.step(batch_msg))
        self.assertEqual(self.calls, [("research.start", 0, 101)])
        ev2 = s.event()
        rej = ev2["previous_rejection"]
        self.assertEqual(rej["reason"], "EVENT_CHOICE_NOT_AVAILABLE")
        self.assertEqual(rej["batch_index"], 1)
        self.assertEqual(rej["completed_in_batch"], 1)
        self.assertEqual(rej["skipped_remaining"], 1)
        self.assertEqual(rej["legal_alternatives"], [{"event_id": 77, "options": [0]}])
        # Slot 0 mutation persisted in fresh post-batch capture
        self.assertEqual(s.state["research"]["slots"][0]["technology_id"], 101)

        # Duplicate advisor appointment inside one batch is stopped locally before second dispatch
        out2 = Path(self.temp.name) / "dup_adv"
        s2 = recoverable.RecoverablePlayerSession(Path(self.temp.name), 555, out2, max_actions=10)
        rev2 = s2.state["snapshot"]["action_revision"]
        self.assertIsNone(s2.step({"turn": 1, "batch": [self._dec("politics.appoint_advisor", 12, rev=rev2), self._dec("politics.appoint_advisor", 12, rev=rev2)]}))
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(s2.event()["previous_rejection"]["reason"], "ADVISOR_NOT_CURRENTLY_APPOINTABLE")
        self.assertEqual(s2.event()["previous_rejection"]["completed_in_batch"], 1)
        self.assertEqual(s2.event()["previous_rejection"]["batch_index"], 1)

        # Mixed-world batch remains strictly fail-closed even if batch[0] only has stale revision
        out3 = Path(self.temp.name) / "mixed_world"
        s3 = recoverable.RecoverablePlayerSession(Path(self.temp.name), 555, out3, max_actions=10)
        rev3 = s3.state["snapshot"]["action_revision"]
        with self.assertRaisesRegex(ValueError, "BATCH_WORLD_MISMATCH"):
            s3.step({"turn": 1, "batch": [self._dec("focus.select", 401, rev=rev3 - 1), self._dec("focus.select", 401, rev=rev3, world=99)]})

        # Quote-dependent action (decisions.select) cannot sit at idx > 0 cleanly (recoverably blocked BEFORE idx 0 runs)
        calls_before = len(self.calls)
        self.assertIsNone(s3.step({
            "turn": 1,
            "batch": [self._dec("focus.select", 401, rev=rev3), self._dec("decisions.select", 8, rev=rev3)],
        }))
        self.assertEqual(len(self.calls), calls_before)
        self.assertEqual(s3.event()["previous_rejection"]["reason"], "BATCH_OPTION_DEPENDENT_OP_MUST_BE_FIRST")

        # Missing decision_details for standalone decisions.select recovers with decisions.describe guidance
        self.state["politics"]["decisions"] = {
            "available": True, "catalog_complete": True, "capability_catalog_version": 1,
            "supported_actions": ["decisions.describe", "decisions.select"],
            "decisions": [{"id": 8, "key": "workers", "normal_select_supported": True, "can_select": True}],
        }
        out4 = Path(self.temp.name) / "dec_rec"
        s4 = recoverable.RecoverablePlayerSession(Path(self.temp.name), 555, out4, max_actions=10)
        rev4 = s4.state["snapshot"]["action_revision"]
        self.assertIsNone(s4.step({"turn": 1, "decision": self._dec("decisions.select", 8, rev=rev4)}))
        rej4 = s4.event()["previous_rejection"]
        self.assertEqual(rej4["reason"], "DECISION_DESCRIPTION_REQUIRED_OR_STALE_OR_INELIGIBLE")
        self.assertEqual(rej4["legal_alternatives"], [{"id": 8, "key": "workers"}])

        # military.deploy and production.create are terminal in batches because line indices shift/appear only on capture
        s_dep = ps.PlayerSession(Path(self.temp.name), 555, Path(self.temp.name) / "dep_term", max_actions=5)
        rev_dep = s_dep.state["snapshot"]["action_revision"]
        with self.assertRaisesRegex(ValueError, "BATCH_TERMINAL_OP_MUST_BE_LAST"):
            s_dep.step({
                "turn": 1,
                "batch": [self._dec("military.deploy", 0, 0, rev=rev_dep), self._dec("focus.select", 401, rev=rev_dep)],
            })
        with self.assertRaisesRegex(ValueError, "BATCH_TERMINAL_OP_MUST_BE_LAST"):
            s_dep.step({
                "turn": 1,
                "batch": [self._dec("production.create", 16, 0, rev=rev_dep), self._dec("production.assign", 8, 3, rev=rev_dep)],
            })

    def test_cli_emit_digest(self):
        out = Path(self.temp.name) / "cli"
        stdin_text = json.dumps({"turn": 1, "stop": "done"}) + "\n"
        stdout = io.StringIO()
        argv = ["player_session", "--host", self.temp.name, "--pid", "555", "--output", str(out), "--emit", "digest"]
        with patch.object(sys, "argv", argv), patch.object(sys, "stdin", io.StringIO(stdin_text)), patch.object(sys, "stdout", stdout):
            rc = recoverable.main()
        self.assertEqual(rc, 0)
        lines = [json.loads(line) for line in stdout.getvalue().splitlines()]
        self.assertEqual(lines[0]["event"], "observation")
        self.assertIn("digest", lines[0])
        self.assertNotIn("observation", lines[0])

    def test_batch_preserves_derived_production_create_capability_across_substeps(self):
        self.state["snapshot"]["capabilities"] = {
            "production": {"available": True, "assign_available": True},
            "research": {"start_available": True},
            "actions": {"allowed": ["production.assign", "research.start"]},
        }
        self.state["production"] = {
            "create_capability_version": 1,
            "equipment_choices_available": True,
            "equipment_choices": [{
                "equipment": 16,
                "equipment_id": "0000053300000046",
                "name": "anti_air_equipment_1",
                "military_line_supported": True,
                "already_producing": False,
            }],
            "lines": [{"line": 0, "requested_factories": 5}],
        }
        from episode import project_snapshot_capabilities
        project_snapshot_capabilities(self.state)

        calls = []
        raw_snap = copy.deepcopy(self.state["snapshot"])
        # Raw observe() returns native capabilities WITHOUT derived create_available=True
        raw_snap["capabilities"]["production"].pop("create_available", None)

        def fake_capture(*args):
            return copy.deepcopy(self.state)

        def fake_observe(pid):
            s = copy.deepcopy(raw_snap)
            s["action_revision"] = self.state["snapshot"]["action_revision"]
            return s

        def fake_act(host, pid, op, param=0, **kw):
            calls.append((op, param, kw.get("technology", 0)))
            self.state["snapshot"]["action_revision"] += 1
            return dict(request_id="req", status="completed", code="OK")

        out = Path(self.temp.name) / "batch_prod_create"
        with patch.object(ps, "capture", side_effect=fake_capture), patch.object(ps, "observe", side_effect=fake_observe), patch.object(ps, "act", side_effect=fake_act):
            session = ps.PlayerSession(Path(self.temp.name), 555, out, max_actions=5)
            rev = session.state["snapshot"]["action_revision"]
            stop = session.step({
                "turn": 1,
                "batch": [
                    self._dec("production.assign", 0, 6, rev=rev),
                    self._dec("production.create", 16, 0, rev=rev),
                ],
            })
        self.assertIsNone(stop)
        self.assertEqual(calls, [("production.assign", 0, 6), ("production.create", 16, 0)])

    def test_batch_production_assign_budget_construction_and_army_recovery(self):
        self.state["production"] = {
            "available_military_factories": 3,
            "lines": [
                {"line": 0, "equipment": "infantry_equipment_1", "requested_factories": 10, "active_factories": 10},
                {"line": 2, "equipment": "artillery_equipment_1", "requested_factories": 2, "active_factories": 2},
            ],
        }
        self.state["construction"] = {
            "civilian_type": 20013,
            "military_type": 20002,
            "queue": [],
            "locations": [{"id": 64, "can_queue_civilian": True, "can_queue_military": True}],
        }
        self.state["military"]["units"] = [{
            "id": UNIT_A,
            "cancel": {"available": True, "legal": False},
            "readiness": {"available": True, "strength_ratio_raw": 100000, "organization_ratio_raw": 100000},
            "combat": {"available": True, "memberships": 0},
            "exercise": {"available": True, "can_create_army": True, "army": None},
        }]
        self.state["military"]["armies"] = {
            "available": True,
            "catalog_complete": True,
            "capability_catalog_version": 1,
            "supported_actions": ["military.army_assign"],
            "targets": [{"index": 1, "id": "000001b100000035", "members": [], "eligible": True, "can_receive_unit": True}],
        }

        s = recoverable.RecoverablePlayerSession(Path(self.temp.name), 555, Path(self.temp.name) / "prod_rec", max_actions=10)
        rev = s.state["snapshot"]["action_revision"]
        # Mirrors live Turn 57-58: 3 free factories, +2 on line 0 leaves 1, +2 on line 2 exceeds budget locally.
        self.assertIsNone(s.step({
            "turn": 1,
            "batch": [
                self._dec("production.assign", 0, 12, rev=rev),
                self._dec("production.assign", 2, 4, rev=rev),
            ],
        }))
        self.assertEqual(self.calls, [("production.assign", 0, 12)])
        rej = s.event()["previous_rejection"]
        self.assertEqual(rej["reason"], "PRODUCTION_ASSIGN_INSUFFICIENT_FACTORIES")
        self.assertEqual(rej["batch_index"], 1)
        self.assertEqual(rej["completed_in_batch"], 1)
        self.assertEqual(rej["legal_alternatives"]["available_military_factories"], 1)

        # Duplicate construction.queue in one batch is blocked locally at substep 1.
        rev = s.state["snapshot"]["action_revision"]
        self.assertIsNone(s.step({
            "turn": 3,
            "batch": [
                self._dec("construction.queue", 64, 20013, rev=rev),
                self._dec("construction.queue", 64, 20013, rev=rev),
            ],
        }))
        self.assertEqual(self.calls[-1], ("construction.queue", 64, 20013))
        self.assertEqual(s.event()["previous_rejection"]["reason"], "CONSTRUCTION_QUEUE_LOCATION_NOT_ELIGIBLE")

        # Duplicate military.army_assign for same unit in one batch recovers with target/unit guidance.
        rev = s.state["snapshot"]["action_revision"]
        self.assertIsNone(s.step({
            "turn": 5,
            "batch": [
                dict(self._dec("military.army_assign", 0, 1, rev=rev), unit=UNIT_A),
                dict(self._dec("military.army_assign", 0, 1, rev=rev), unit=UNIT_A),
            ],
        }))
        rej_army = s.event()["previous_rejection"]
        self.assertEqual(rej_army["reason"], "ARMY_ASSIGN_CURRENT_TARGET_REQUIRED")
        self.assertEqual(rej_army["completed_in_batch"], 1)
        self.assertEqual(rej_army["legal_alternatives"]["targets"][0]["index"], 1)

        # military.army_create must be terminal in a batch.
        rev = s.state["snapshot"]["action_revision"]
        self.assertIsNone(s.step({
            "turn": 7,
            "batch": [
                dict(self._dec("military.army_create", 0, 0, rev=rev), unit=UNIT_A),
                dict(self._dec("military.army_assign", 0, 1, rev=rev), unit=UNIT_A),
            ],
        }))
        self.assertEqual(s.event()["previous_rejection"]["reason"], "BATCH_TERMINAL_OP_MUST_BE_LAST")

        # military.plan_enable / military.plan_disable / military.frontline_create must be terminal in a batch.
        rev = s.state["snapshot"]["action_revision"]
        self.assertIsNone(s.step({
            "turn": s.event()["turn"],
            "batch": [
                self._dec("military.plan_enable", 1, 13, rev=rev),
                self._dec("military.plan_enable", 1, 15, rev=rev),
            ],
        }))
        self.assertEqual(s.event()["previous_rejection"]["reason"], "BATCH_TERMINAL_OP_MUST_BE_LAST")
        self.assertIsNone(s.step({
            "turn": s.event()["turn"],
            "batch": [
                self._dec("military.frontline_create", 1, 3, rev=rev),
                self._dec("military.army_leader_options", 1, 0, rev=rev),
            ],
        }))
        self.assertEqual(s.event()["previous_rejection"]["reason"], "BATCH_SOLO_ONLY_OP")

    def test_observe_fresh_retries_transient_stale_and_raises_when_persistent(self):
        s = recoverable.RecoverablePlayerSession(Path(self.temp.name), 555, Path(self.temp.name) / "stale_rec", max_actions=5)
        snap = copy.deepcopy(self.state["snapshot"])
        with patch.object(ps, "observe", side_effect=[ValueError("SNAPSHOT_STALE"), ValueError("SNAPSHOT_STALE"), snap]), patch.object(ps.time, "sleep") as slp:
            self.assertEqual(s._observe_fresh()["action_revision"], snap["action_revision"])
            self.assertEqual(slp.call_count, 2)
        with patch.object(ps, "observe", side_effect=ValueError("SNAPSHOT_STALE")), patch.object(ps.time, "sleep") as slp:
            with self.assertRaisesRegex(ValueError, "SNAPSHOT_STALE"):
                s._observe_fresh(max_stale_attempts=4)
            self.assertEqual(slp.call_count, 3)

    def test_batch_research_start_xor_recovers_second_substep(self):
        self.state["research"] = {
            "catalog_complete": True,
            "time_wait": {"available": True, "capability_catalog_version": 1, "supported_actions": ["time.wait"], "max_hours": 24},
            "slots": [
                {"slot": 0, "technology_id": 0, "technology": ""},
                {"slot": 1, "technology_id": 0, "technology": ""},
            ],
            "candidates": [
                {"id": 345, "name": "concentrated_industry", "native_start_check_passed": True, "decision_info": {"requirements": {"mutually_exclusive_peers": [{"id": 350, "name": "dispersed_industry"}]}}},
                {"id": 350, "name": "dispersed_industry", "native_start_check_passed": True, "decision_info": {"requirements": {"mutually_exclusive_peers": [{"id": 345, "name": "concentrated_industry"}]}}},
                {"id": 352, "name": "electronic_mechanical_engineering", "native_start_check_passed": True},
            ],
        }
        s = recoverable.RecoverablePlayerSession(Path(self.temp.name), 555, Path(self.temp.name) / "xor_rec", max_actions=5)
        rev = s.state["snapshot"]["action_revision"]
        self.assertIsNone(s.step({
            "turn": 1,
            "batch": [
                self._dec("research.start", 0, 345, rev=rev),
                self._dec("research.start", 1, 350, rev=rev),
            ],
        }))
        self.assertEqual(self.calls, [("research.start", 0, 345)])
        rej = s.event()["previous_rejection"]
        self.assertEqual(rej["reason"], "RESEARCH_START_CANDIDATE_NOT_ELIGIBLE")
        self.assertEqual(rej["completed_in_batch"], 1)
        self.assertEqual(rej["legal_alternatives"], {"slots": [1], "candidates": [352]})

    def test_batch_research_start_and_close_screen_plus_dismiss_popup(self):
        self.state["research"]["tech_screen_open"] = True
        self.state["research"]["close_screen_available"] = True
        self.state["research"]["candidates"] = [
            {"id": 101, "name": "tech_one", "native_start_check_passed": True},
            {"id": 102, "name": "tech_two", "native_start_check_passed": True},
        ]
        self.state["events"] = {
            "available": True,
            "complete": True,
            "pending_count": 0,
            "popups_available": True,
            "dismiss_popup_available": True,
            "popups": [
                {"index": 0, "id": 111, "source": "popup_window", "kind": "CFocusFinishedPopUpWindow", "title": "F", "description": "D"},
                {"index": 1, "id": 222, "source": "notification", "kind": "CLegacyMessagePopUpNotification", "title": "W", "description": "D"},
            ],
            "events": [],
        }
        s = recoverable.RecoverablePlayerSession(Path(self.temp.name), 555, Path(self.temp.name) / "popup_close_rec", max_actions=6)
        rev = s.state["snapshot"]["action_revision"]
        self.assertIsNone(s.step({
            "turn": 1,
            "batch": [
                self._dec("events.dismiss_popup", 111, 0, rev=rev),
                self._dec("events.dismiss_popup", 222, 0, rev=rev),
                self._dec("research.start", 0, 101, rev=rev),
                self._dec("research.close_screen", 0, 0, rev=rev),
            ],
        }))
        self.assertEqual(
            self.calls,
            [("events.dismiss_popup", 111, 0), ("events.dismiss_popup", 222, 0), ("research.start", 0, 101), ("research.close_screen", 0, 0)],
        )

    def test_batch_research_assign_scientist_and_auto_close_full_slots(self):
        self.state["research"]["tech_screen_open"] = True
        self.state["research"]["close_screen_available"] = True
        self.state["research"]["candidates"] = [
            {"id": 101, "name": "tech_one", "native_start_check_passed": True},
            {"id": 102, "name": "tech_two", "native_start_check_passed": True},
        ]
        self.state["research"]["special_projects"] = {
            "available": True,
            "facility_count": 2,
            "facilities": [
                {"id": 1, "building": "air_facility", "state_id": 51, "specializations": ["specialization_air"], "has_active_project": False, "assigned_scientist_id": 0, "assigned_scientist_key": ""},
                {"id": 2, "building": "land_facility", "state_id": 64, "specializations": ["specialization_land"], "has_active_project": False, "assigned_scientist_id": 0, "assigned_scientist_key": ""},
            ],
            "scientist_count": 2,
            "scientists": [
                {"id": 1, "key": "GER_s1", "name": "S1", "assigned": False, "available": True, "specializations": [{"key": "specialization_air", "level": 2}], "traits": []},
                {"id": 2, "key": "GER_s2", "name": "S2", "assigned": False, "available": True, "specializations": [{"key": "specialization_land", "level": 3}], "traits": []},
            ],
        }
        s = recoverable.RecoverablePlayerSession(Path(self.temp.name), 555, Path(self.temp.name) / "sp_batch_rec", max_actions=6)
        rev = s.state["snapshot"]["action_revision"]
        self.assertIsNone(s.step({
            "turn": 1,
            "batch": [
                self._dec("research.assign_scientist", 1, 1, rev=rev),
                self._dec("research.assign_scientist", 2, 2, rev=rev),
                self._dec("research.start", 0, 101, rev=rev),
                self._dec("research.start", 1, 102, rev=rev),
                self._dec("research.close_screen", 0, 0, rev=rev),
            ],
        }))
        self.assertEqual(
            self.calls,
            [("research.assign_scientist", 1, 1), ("research.assign_scientist", 2, 2), ("research.start", 0, 101), ("research.start", 1, 102)],
        )
        self.assertEqual(s.record["local_rejections"][-1]["reason"], "RESEARCH_SCREEN_NOT_OPEN_OR_UNAVAILABLE")

    def test_batch_politics_select_idea_and_unlock_sub_doctrine(self):
        self.state["politics"] = {
            "political_power_raw": "20000000",
            "ideas_available": True,
            "ideas": [
                {"id": 191, "key": "porsche", "group": "tank_manufacturer", "cost": 150, "can_select": True, "installed": False, "slot_free": True, "allowed": True, "available": True},
                {"id": 302, "key": "spirit_test", "group": "academy_spirit", "cost": 20, "can_select": True, "installed": False, "slot_free": True, "allowed": True, "available": True},
            ],
            "doctrines": {
                "available": True,
                "grand_candidates": [],
                "sub_candidates": [
                    {"action_id": 48, "track_id": 0, "slot": 0, "key": "SUBDOCTRINE_IRREGULARS", "cost": 1.0, "can_unlock": True},
                ],
            },
        }
        s = recoverable.RecoverablePlayerSession(Path(self.temp.name), 555, Path(self.temp.name) / "idea_doc_rec", max_actions=6)
        rev = s.state["snapshot"]["action_revision"]
        self.assertIsNone(s.step({
            "turn": 1,
            "batch": [
                self._dec("politics.select_idea", 191, 0, rev=rev),
                self._dec("politics.select_idea", 302, 0, rev=rev),
                self._dec("officer_corps.unlock_sub_doctrine", 48, 0, rev=rev),
            ],
        }))
        self.assertEqual(
            self.calls,
            [("politics.select_idea", 191, 0), ("politics.select_idea", 302, 0), ("officer_corps.unlock_sub_doctrine", 48, 0)],
        )

    def test_batch_terminal_template_update_and_recoverable_hint(self):
        self.state["military"]["training"] = {
            "available": True,
            "template_edit_available": True,
            "army_xp_scale": 100000,
            "army_xp_raw": "2000000",
            "sub_unit_catalog": [
                {"id": 10, "key": "infantry", "is_support": False, "category": 0, "can_design": True, "can_train": True, "unlocked": True},
                {"id": 30, "key": "artillery", "is_support": True, "category": 0, "can_design": True, "can_train": True, "unlocked": True},
            ],
            "templates": [{
                "index": 0,
                "name": "Infanterie",
                "composition": {
                    "available": True,
                    "regiments": {"width": 5, "height": 5, "cells": [{"x": 0, "y": 0, "definition_id": 10, "key": "infantry"}]},
                    "support": {"width": 1, "height": 5, "cells": []},
                },
            }],
        }
        s = recoverable.RecoverablePlayerSession(Path(self.temp.name), 555, Path(self.temp.name) / "tmpl_rec", max_actions=6)
        rev = s.state["snapshot"]["action_revision"]
        bad_param = (0 << 16) | (1 << 12) | 0
        self.assertIsNone(s.step({"turn": 1, "decision": self._dec("military.template_update", bad_param, 10, rev=rev)}))
        rej = s.event()["previous_rejection"]
        self.assertEqual(rej["reason"], "TEMPLATE_UPDATE_NOT_ELIGIBLE")
        self.assertIn("sub_units", rej["legal_alternatives"])
        self.assertIsNone(s.step({"turn": 2, "batch": [self._dec("military.template_update", bad_param, 30, rev=rev), self._dec("focus.select", 401, 0, rev=rev)]}))
        self.assertEqual(s.event()["previous_rejection"]["reason"], "BATCH_TERMINAL_OP_MUST_BE_LAST")
        self.assertIsNone(s.step({"turn": 3, "batch": [self._dec("focus.select", 401, 0, rev=rev), self._dec("military.template_update", bad_param, 30, rev=rev)]}))
        self.assertEqual(self.calls, [("focus.select", 401, 0), ("military.template_update", bad_param, 30)])

    def test_batch_terminal_stage3b_army_org_and_recoverable_hint(self):
        self.state["military"] = {
            "command_power": 50.0,
            "unassigned_unit_count": 10,
            "armies": {
                "available": True,
                "catalog_complete": True,
                "capability_catalog_version": 1,
                "supported_actions": [
                    "military.army_create_all",
                    "military.army_split_half",
                    "military.leader_promote",
                    "military.army_group_create",
                    "military.army_group_assign",
                    "military.army_group_leader_assign",
                ],
                "targets": [
                    {"index": 1, "id": "a01", "member_count": 30, "members": [f"u{i}" for i in range(30)], "eligible": True, "parent_army_group_index": 0, "training": {"all_members_owned_flat": True}},
                ],
            },
            "army_groups": {"available": True, "targets": []},
            "commanders": {"available": True, "targets": [{"index": 1, "leader": {"id": "g1", "name": "Model", "rank": "general", "rank_code": 1, "max_divisions": 24, "can_promote": True}}]},
        }
        s = recoverable.RecoverablePlayerSession(Path(self.temp.name), 555, Path(self.temp.name) / "org_rec", max_actions=6)
        rev = s.state["snapshot"]["action_revision"]
        self.assertIsNone(s.step({"turn": 1, "decision": self._dec("military.army_split_half", 9, 0, rev=rev)}))
        rej = s.event()["previous_rejection"]
        self.assertEqual(rej["reason"], "ARMY_ORG_CURRENT_TARGET_REQUIRED")
        self.assertEqual(rej["legal_alternatives"]["unassigned_unit_count"], 10)
        self.assertIsNone(s.step({"turn": 2, "batch": [self._dec("military.army_create_all", 0, 0, rev=rev), self._dec("focus.select", 401, 0, rev=rev)]}))
        self.assertEqual(s.event()["previous_rejection"]["reason"], "BATCH_TERMINAL_OP_MUST_BE_LAST")
        self.assertIsNone(s.step({"turn": 3, "batch": [self._dec("focus.select", 401, 0, rev=rev), self._dec("military.army_create_all", 0, 0, rev=rev)]}))
        self.assertEqual(self.calls, [("focus.select", 401, 0), ("military.army_create_all", 0, 0)])


if __name__ == "__main__":
    unittest.main()

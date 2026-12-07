"""Offline unit tests for tools/loop_detector.py and tools/campaign_memory.py."""

import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

from campaign_memory import CampaignMemory, MAX_ACTIVE_SCHEDULES, VALID_CATEGORIES  # noqa: E402
from loop_detector import LoopDetector  # noqa: E402


def _make_state(
    *,
    raw_date=100,
    year=1936,
    month=1,
    day=5,
    hour=12,
    own_cid=1,
    own_tag="GER",
    war_opponents=None,
    at_war=False,
    completed_focuses=None,
    installed_laws=None,
    own_provinces=None,
    unit_count=10,
    army_count=1,
    civ_factories=30,
    mil_factories=20,
    loc_entries=None,
):
    provs = []
    if own_provinces is not None:
        for pid in own_provinces:
            provs.append({"id": pid, "c": own_cid, "o": own_cid, "s": 1})
        provs.append({"id": 9999, "c": 99, "o": 99, "s": 99})

    all_laws = []
    for grp, name in (installed_laws or {}).items():
        all_laws.append({"id": len(all_laws) + 1, "name": name, "group": grp, "installed": True})
    all_laws.append({"id": 999, "name": "unused_law", "group": "other", "installed": False})

    state = {
        "snapshot": {
            "world": {"incarnation": 1},
            "action_revision": 10,
            "state": {
                "date": {"raw": raw_date, "year": year, "month": month, "day": day, "hour": hour},
                "player_country": {"id": own_cid, "tag": own_tag},
            },
        },
        "focus": {
            "completed_focuses": list(completed_focuses or []),
        },
        "politics": {
            "laws": all_laws,
            "diplomacy": {
                "war_opponents": list(war_opponents or []),
                "targets": [],
            },
        },
        "construction": {
            "civilian_factories": civ_factories,
            "military_factories": mil_factories,
        },
        "production": {
            "military_factories": mil_factories,
        },
        "military": {
            "war_context": {
                "at_war": bool(at_war or war_opponents),
                "opponents": list(war_opponents or []),
            },
            "units": [{"id": f"0000{i:04x}00000001", "province": 100 + i} for i in range(unit_count)],
            "armies": {
                "targets": [{"index": idx, "members": []} for idx in range(army_count)],
            },
        },
        "localization": {
            "entries": dict(loc_entries or {}),
        },
    }
    if own_provinces is not None:
        state["map"] = {
            "available": True,
            "own_country_id": own_cid,
            "provinces": provs,
        }
    return state


class LoopDetectorTests(unittest.TestCase):
    def test_clean_attempts_return_none_and_stats(self):
        det = LoopDetector(window_size=16)
        self.assertIsNone(det.analyze())
        det.record_attempt(operation="research.start", parameter=0, secondary=101, status="ok", date_raw=100)
        det.record_attempt(operation="focus.select", parameter=401, status="ok", date_raw=100)
        det.record_attempt(operation="time.wait", parameter=24, status="ok", date_raw=124, observed_hours=24)
        self.assertIsNone(det.analyze())
        snap = det.to_dict()
        self.assertEqual(snap["total_attempts"], 3)
        self.assertEqual(snap["total_rejections"], 0)
        self.assertIsNone(snap["active_warning"])

    def test_repeat_rejection_loop_warning_critical_and_resolution(self):
        det = LoopDetector()
        det.record_attempt(
            operation="military.army_leader_assign",
            parameter=1,
            secondary=5,
            status="rejected",
            code="LEADER_ALREADY_ASSIGNED",
            date_raw=100,
        )
        self.assertIsNone(det.analyze())

        det.record_attempt(
            operation="military.army_leader_assign",
            parameter=1,
            secondary=5,
            status="rejected",
            code="LEADER_ALREADY_ASSIGNED",
            date_raw=100,
        )
        warn = det.analyze()
        self.assertIsNotNone(warn)
        self.assertEqual(warn["code"], "REPEAT_REJECTION_LOOP")
        self.assertEqual(warn["severity"], "warning")
        self.assertEqual(warn["count"], 2)
        self.assertIn("assigned_army_ref", warn["critique_hint"])
        self.assertIn("REPEAT_REJECTION_LOOP", warn["detected_patterns"])

        # 3rd identical rejection escalates to critical.
        det.record_attempt(
            operation="military.army_leader_assign",
            parameter=1,
            secondary=5,
            status="locally_rejected",
            code="LEADER_ALREADY_ASSIGNED",
            date_raw=100,
        )
        crit = det.analyze()
        self.assertEqual(crit["code"], "REPEAT_REJECTION_LOOP")
        self.assertEqual(crit["severity"], "critical")
        self.assertEqual(crit["count"], 3)
        self.assertEqual(crit["detected_patterns"], ["REPEAT_REJECTION_LOOP"])

        # Succeeding with the same key clears the active loop.
        det.record_attempt(
            operation="military.army_leader_assign",
            parameter=1,
            secondary=5,
            status="ok",
            date_raw=100,
        )
        self.assertIsNone(det.analyze())

    def test_repeat_rejection_distinguishes_units_and_parameters(self):
        det = LoopDetector()
        det.record_attempt(operation="military.move", parameter=10, unit="U1", status="rejected", date_raw=100)
        det.record_attempt(operation="military.move", parameter=10, unit="U2", status="rejected", date_raw=100)
        det.record_attempt(operation="military.move", parameter=11, unit="U1", status="rejected", date_raw=100)
        self.assertIsNone(det.analyze())

    def test_noop_time_wait_spin_detection_and_recovery(self):
        det = LoopDetector()
        det.record_attempt(operation="time.wait", parameter=24, status="noop_blocked", date_raw=100, observed_hours=0)
        self.assertIsNone(det.analyze())

        det.record_attempt(operation="time.wait", parameter=48, status="noop_blocked", date_raw=100, observed_hours=0)
        res = det.analyze()
        self.assertIsNotNone(res)
        self.assertEqual(res["code"], "NOOP_TIME_WAIT_SPIN")
        self.assertEqual(res["severity"], "warning")
        self.assertEqual(res["count"], 2)
        self.assertIn("all_blocking_gates", res["critique_hint"])

        det.record_attempt(operation="time.advance", parameter=12, status="rejected", date_raw=100, observed_hours=0)
        res2 = det.analyze()
        self.assertEqual(res2["code"], "NOOP_TIME_WAIT_SPIN")
        self.assertEqual(res2["severity"], "critical")
        self.assertEqual(res2["count"], 3)

        # Advancing time clears the spin.
        det.record_attempt(operation="time.wait", parameter=24, status="ok", date_raw=124, observed_hours=24)
        self.assertIsNone(det.analyze())

    def test_noop_wait_interleaved_with_ok_fix_does_not_false_trigger(self):
        det = LoopDetector()
        det.record_attempt(operation="time.wait", parameter=24, status="noop_blocked", date_raw=100, observed_hours=0)
        det.record_attempt(operation="focus.select", parameter=401, status="ok", date_raw=100)
        det.record_attempt(operation="time.wait", parameter=24, status="noop_blocked", date_raw=100, observed_hours=0)
        self.assertIsNone(det.analyze())

    def test_commander_and_factory_thrashing(self):
        det_cmd = LoopDetector()
        for leader_id in (10, 11, 10):
            det_cmd.record_attempt(
                operation="military.army_leader_assign",
                parameter=1,
                secondary=leader_id,
                status="ok",
                date_raw=100,
            )
        res_cmd = det_cmd.analyze()
        self.assertIsNotNone(res_cmd)
        self.assertEqual(res_cmd["code"], "COMMANDER_OR_FACTORY_THRASHING")
        self.assertEqual(res_cmd["severity"], "warning")
        self.assertEqual(res_cmd["count"], 3)
        self.assertIn("14-day", res_cmd["critique_hint"])

        det_fac = LoopDetector()
        for qty in (4, 8, 6, 9):
            det_fac.record_attempt(
                operation="production.assign",
                parameter=0,
                secondary=qty,
                status="ok",
                date_raw=100,
            )
        res_fac = det_fac.analyze()
        self.assertIsNotNone(res_fac)
        self.assertEqual(res_fac["code"], "COMMANDER_OR_FACTORY_THRASHING")
        self.assertEqual(res_fac["severity"], "critical")
        self.assertEqual(res_fac["count"], 4)
        self.assertIn("efficiency", res_fac["critique_hint"])

        # Army group leader assign thrashing on same parameter triggers; distinct lines do not.
        det_ag = LoopDetector()
        for marshal_id in (20, 21, 22):
            det_ag.record_attempt(
                operation="military.army_group_leader_assign",
                parameter=0,
                secondary=marshal_id,
                status="ok",
                date_raw=100,
            )
        self.assertEqual(det_ag.analyze()["code"], "COMMANDER_OR_FACTORY_THRASHING")

        det_distinct = LoopDetector()
        for line_idx in (0, 1, 2):
            det_distinct.record_attempt(
                operation="production.assign",
                parameter=line_idx,
                secondary=5,
                status="ok",
                date_raw=100,
            )
        self.assertIsNone(det_distinct.analyze())

    def test_stagnation_at_same_date_and_reset(self):
        det = LoopDetector(window_size=32)
        for i in range(7):
            det.record_attempt(
                operation="construction.queue",
                parameter=42 + i,
                secondary=20013,
                status="rejected",
                code="NO_FREE_SLOTS",
                date_raw=200,
            )
        # No single key repeated >= 2, and count < 8 -> no alert yet.
        self.assertIsNone(det.analyze())

        det.record_attempt(
            operation="construction.queue",
            parameter=99,
            secondary=20013,
            status="rejected",
            code="NO_FREE_SLOTS",
            date_raw=200,
        )
        res = det.analyze()
        self.assertIsNotNone(res)
        self.assertEqual(res["code"], "STAGNATION_AT_SAME_DATE")
        self.assertEqual(res["severity"], "critical")
        self.assertEqual(res["count"], 8)
        self.assertIn("hoi4_observe_digest(full_refresh=True)", res["critique_hint"])
        self.assertIn("loop_recovery_critique", res["critique_hint"])

        det.reset()
        self.assertIsNone(det.analyze())
        self.assertEqual(det.to_dict()["total_attempts"], 0)
        self.assertEqual(det.to_dict()["total_rejections"], 0)

    def test_invalid_inputs_raise_value_error(self):
        with self.assertRaises(ValueError):
            LoopDetector(window_size=0)
        det = LoopDetector()
        with self.assertRaises(ValueError):
            det.record_attempt(operation="   ")


class CampaignMemoryTests(unittest.TestCase):
    def test_state_transition_milestones_and_deduplication(self):
        mem = CampaignMemory()
        s0 = _make_state(
            raw_date=100,
            year=1936,
            month=1,
            day=5,
            hour=12,
            war_opponents=[],
            completed_focuses=[],
            installed_laws={"trade_laws": "limited_exports"},
            own_provinces=list(range(1, 21)),
            unit_count=10,
            army_count=0,
            civ_factories=30,
            mil_factories=20,
        )
        s1 = _make_state(
            raw_date=124,
            year=1936,
            month=1,
            day=6,
            hour=12,
            war_opponents=[{"country_id": 45, "tag": "ETH"}],
            completed_focuses=["GER_rhineland"],
            installed_laws={"trade_laws": "export_focus"},
            own_provinces=list(range(1, 24)),  # +3 gained
            unit_count=13,                     # +3 divisions
            army_count=1,                      # 0 -> 1 army created
            civ_factories=32,
            mil_factories=21,                  # +3 factories total
            loc_entries={"GER_rhineland": "Rhineland"},
        )

        added = mem.record_state_transition(s0, s1)
        kinds = [e["kind"] for e in added]
        self.assertIn("war_started", kinds)
        self.assertIn("focus_completed", kinds)
        self.assertIn("law_changed", kinds)
        self.assertIn("territory_shift", kinds)
        self.assertIn("army_milestone", kinds)
        self.assertIn("factory_milestone", kinds)

        # Calling with identical transition must deduplicate cleanly.
        self.assertEqual(mem.record_state_transition(s0, s1), [])

        # War end + 1 lost province triggers war_ended and territory_shift summary.
        s2 = copy.deepcopy(s1)
        s2["snapshot"]["state"]["date"]["raw"] = 200
        s2["snapshot"]["state"]["date"]["day"] = 9
        s2["military"]["war_context"]["at_war"] = False
        s2["military"]["war_context"]["opponents"] = []
        s2["politics"]["diplomacy"]["war_opponents"] = []
        s2["map"]["provinces"] = [p for p in s2["map"]["provinces"] if p["id"] != 1]  # 1 lost province
        added2 = mem.record_state_transition(s1, s2)
        kinds2 = [e["kind"] for e in added2]
        self.assertEqual(sorted(kinds2), ["territory_shift", "war_ended"])

    def test_small_deltas_and_missing_map_do_not_spam_chronicle(self):
        mem = CampaignMemory()
        s0 = _make_state(own_provinces=[1, 2, 3], unit_count=10, army_count=1, civ_factories=30, mil_factories=20)
        # +1 province (no loss), +1 division, +1 factory -> none cross threshold.
        s1 = _make_state(raw_date=105, own_provinces=[1, 2, 3, 4], unit_count=11, army_count=1, civ_factories=31, mil_factories=20)
        self.assertEqual(mem.record_state_transition(s0, s1), [])

        # Missing map in prev_state should not generate fake territory shift when map appears in curr_state.
        s_nomap = _make_state(own_provinces=None)
        s_withmap = _make_state(raw_date=106, own_provinces=list(range(1, 50)))
        self.assertEqual(mem.record_state_transition(s_nomap, s_withmap), [])

        # Alternative shapes: installed_laws, diplomacy.targets at_war=True, and strategic_plan.territory.lost.
        s_alt0 = {
            "snapshot": {"state": {"date": {"raw": 200, "year": 1936, "month": 2, "day": 1, "hour": 1}}},
            "politics": {"installed_laws": [{"group": "economy", "name": "civilian_economy"}], "diplomacy": {"targets": []}},
            "strategic_plan": {"territory": {"lost": []}},
        }
        s_alt1 = {
            "snapshot": {"state": {"date": {"raw": 201, "year": 1936, "month": 2, "day": 1, "hour": 2}}},
            "politics": {
                "installed_laws": [{"group": "economy", "name": "partial_economic_mobilisation"}],
                "diplomacy": {"targets": [{"country_id": 12, "tag": "POL", "at_war": True}]},
            },
            "strategic_plan": {"territory": {"lost": [501, 502]}},
        }
        alt_events = mem.record_state_transition(s_alt0, s_alt1)
        self.assertEqual(sorted(e["kind"] for e in alt_events), ["law_changed", "territory_shift", "war_started"])

    def test_chronicle_and_notes_isolation_and_record_event(self):
        mem = CampaignMemory(max_chronicle=3)
        mem.add_note("Watch northern Alpine pass", category="frontline")
        self.assertEqual(mem.chronicle, [])

        for i in range(4):
            mem.record_event("macro_executed", f"Step {i}", date="1936-01-05 12:00", date_raw=100 + i)
        self.assertEqual(len(mem.chronicle), 3)
        self.assertEqual([e["summary"] for e in mem.chronicle], ["Step 1", "Step 2", "Step 3"])

        # Mutating returned copy must not affect internal chronicle.
        leak = mem.chronicle
        leak[0]["summary"] = "FORGED"
        self.assertEqual(mem.chronicle[0]["summary"], "Step 1")

    def test_notes_validation_truncation_resolution_expiration_and_eviction(self):
        mem = CampaignMemory(max_notes=3)
        for cat in VALID_CATEGORIES:
            self.assertIn(cat, VALID_CATEGORIES)
        with self.assertRaises(ValueError):
            mem.add_note("bad category", category="bogus")
        with self.assertRaises(ValueError):
            mem.add_note("   ", category="general")
        with self.assertRaises(ValueError):
            mem.add_note("bad expiry", expires_date="not-a-date")

        long_text = "A" * 300
        n1 = mem.add_note(long_text, category="economy", target_id=42, expires_date="1936-02-01", date="1936-01-01")
        self.assertEqual(n1["id"], "N001")
        self.assertEqual(len(n1["text"]), 240)

        n2 = mem.add_note("Hold Ethiopian mountain line", category="frontline", target_id=1, date="1936-01-02")
        self.assertEqual(n2["id"], "N002")
        mem.resolve_note("N002", resolution="Frontline stabilized", date="1936-01-10")

        n3 = mem.add_note("Import rubber from ENG", category="supply", date="1936-01-03")
        self.assertEqual(n3["id"], "N003")

        # Adding 4th note when max_notes=3 must evict the oldest resolved note (N002) first!
        n4 = mem.add_note("Justify on YUG later", category="diplomacy", date="1936-01-04")
        self.assertEqual(n4["id"], "N004")

        active_before_exp = mem.list_notes(current_date="1936-01-20")
        self.assertEqual([n["id"] for n in active_before_exp], ["N001", "N003", "N004"])

        # After 1936-02-01, N001 is expired and hidden unless include_resolved=True.
        active_after_exp = mem.list_notes(current_date="1936-02-01")
        self.assertEqual([n["id"] for n in active_after_exp], ["N003", "N004"])

        all_with_flags = mem.list_notes(include_resolved=True, current_date="1936-02-02")
        by_id = {n["id"]: n for n in all_with_flags}
        self.assertTrue(by_id["N001"]["expired"])
        self.assertFalse(by_id["N003"]["expired"])

        with self.assertRaises(ValueError):
            mem.resolve_note("N999")

        # Category filter and all-active eviction when max_notes is reached without resolved notes.
        self.assertEqual([n["id"] for n in mem.list_notes(category="supply")], ["N003"])
        n5 = mem.add_note("Extra active note", category="general", date="1936-01-05")
        self.assertEqual(n5["id"], "N005")
        self.assertEqual(len(mem.list_notes(include_resolved=True)), 3)

    def test_search_summary_and_markdown(self):
        mem = CampaignMemory()
        mem.record_event("session_attached", "Attached GER 1936 campaign", date="1936-01-01 12:00", date_raw=1)
        mem.record_event("loop_detected", "Detected NOOP_TIME_WAIT_SPIN", date="1936-01-02 12:00", date_raw=25)
        mem.add_note("Build civs in Moselland before mid-1937", category="economy", target_id=42, date="1936-01-01")
        mem.add_note("Test hypothesis about rubber trade / 补给线测试", category="hypothesis", date="1936-01-02")

        hits = mem.search("1936", limit=10)
        self.assertGreaterEqual(hits["total"], 2)
        self.assertEqual(len(hits["chronicle"]), 2)

        utf8_hits = mem.search("补给线", limit=5)
        self.assertEqual(utf8_hits["total"], 1)
        self.assertEqual(utf8_hits["notes"][0]["category"], "hypothesis")

        hits_limited = mem.search("1936", limit=1)
        self.assertEqual(hits_limited["total"], 1)

        summ = mem.summary(recent_milestones=1, max_notes=1)
        self.assertEqual(summ["chronicle_count"], 2)
        self.assertEqual(len(summ["recent_milestones"]), 1)
        self.assertEqual(summ["active_note_count"], 2)
        self.assertEqual(len(summ["active_notes"]), 1)

        md = mem.render_markdown()
        self.assertIn("Campaign Chronicle (Server-Verified Facts)", md)
        self.assertIn("Active Tactical Notes (LLM Scratchpad)", md)
        self.assertIn("Moselland", md)
        self.assertIn("N001", md)

    def test_atomic_save_load_and_corrupt_file_recovery(self):
        with tempfile.TemporaryDirectory(prefix="hoi4_mem_test_") as tmp:
            path = Path(tmp) / "campaign_memory.json"
            mem = CampaignMemory(storage_path=path)
            s0 = _make_state(raw_date=100, completed_focuses=[])
            s1 = _make_state(raw_date=124, completed_focuses=["GER_rhineland"])
            mem.record_state_transition(s0, s1)
            mem.add_note("Keep reserve in Berlin", category="frontline", target_id=64, date="1936-01-06")
            self.assertTrue(mem.save())
            self.assertTrue(path.exists())
            # No leftover .tmp files
            self.assertEqual([p.name for p in Path(tmp).iterdir()], ["campaign_memory.json"])

            mem2 = CampaignMemory(storage_path=path)
            self.assertTrue(mem2.load())
            self.assertFalse(mem2.last_load_recovered)
            self.assertEqual(len(mem2.chronicle), 1)
            # Replaying the exact same transition after reload must not duplicate.
            self.assertEqual(mem2.record_state_transition(s0, s1), [])
            n2 = mem2.add_note("Next note", category="general")
            self.assertEqual(n2["id"], "N002")

            # Corrupt JSON recovery must not crash.
            path.write_text("{corrupt json", encoding="utf-8")
            self.assertFalse(mem2.load())
            self.assertTrue(mem2.last_load_recovered)
            self.assertEqual(mem2.chronicle, [])
            self.assertEqual(mem2.list_notes(), [])

            # Invalid UTF-8 recovery must not crash.
            path.write_bytes(b"\xff\xfe\x00\x80")
            self.assertFalse(mem2.load())
            self.assertTrue(mem2.last_load_recovered)

            # Wrong JSON root type recovery must not crash.
            path.write_text(json.dumps([1, 2, 3]), encoding="utf-8")
            self.assertFalse(mem2.load())
            self.assertTrue(mem2.last_load_recovered)

    def test_active_schedules_milestones_due_window_and_legacy_compat(self):
        with tempfile.TemporaryDirectory(prefix="hoi4_sched_test_") as tmp:
            path = Path(tmp) / "campaign_memory.json"
            mem = CampaignMemory(storage_path=path)
            recorded = mem.record_milestones(
                "war_countdown_planner",
                [
                    {"id": "overdue_m", "label": "Past deadline", "date": "1936-02-05", "category": "industry"},
                    {"id": "soon_m", "label": "Upcoming deadline", "date": "1936-02-20", "category": "diplomacy"},
                    {"id": "far_m", "label": "Far future", "date": "1936-06-01", "category": "focus"},
                    {"id": "ancient_m", "label": "Too old (>30d)", "date": "1935-12-15", "category": "economy"},
                ],
                current_date="1936-02-10",
            )
            self.assertEqual(len(recorded), 4)

            due = mem.due_milestones("1936-02-10", window_days=14)
            self.assertEqual([d["id"] for d in due], ["overdue_m", "soon_m"])
            self.assertEqual(due[0]["status"], "overdue")
            self.assertEqual(due[0]["days_delta"], -5)
            self.assertEqual(due[1]["status"], "due_soon")
            self.assertEqual(due[1]["days_delta"], 10)

            summ = mem.summary(current_date="1936-02-10")
            self.assertEqual(summ["active_schedules_count"], 4)
            self.assertEqual(len(summ["due_milestones"]), 2)
            md = mem.render_markdown(current_date="1936-02-10")
            self.assertIn("Active Calculator Schedules", md)
            self.assertIn("OVERDUE", md)
            self.assertIn("DUE_SOON", md)

            # Bounded to MAX_ACTIVE_SCHEDULES (32) and persisted across save/load
            many = [
                {"id": f"m_{i}", "label": f"Milestone {i}", "date": f"1937-01-{(i % 28) + 1:02d}", "category": "focus"}
                for i in range(40)
            ]
            mem.record_milestones("focus_scheduler", many, current_date="1936-02-10")
            self.assertEqual(len(mem.active_schedules), MAX_ACTIVE_SCHEDULES)
            self.assertTrue(mem.save())

            mem2 = CampaignMemory(storage_path=path)
            self.assertTrue(mem2.load())
            self.assertEqual(len(mem2.active_schedules), MAX_ACTIVE_SCHEDULES)

            # Backward-compatible load of legacy JSON lacking active_schedules
            legacy_payload = {
                "schema": "hoi4-campaign-memory-v1",
                "max_chronicle": 120,
                "max_notes": 40,
                "next_chronicle_seq": 2,
                "next_note_seq": 1,
                "archived_notes_count": 0,
                "chronicle": [{"seq": 1, "date": "1936-01-01", "date_raw": 1, "kind": "session_attached", "summary": "Attached"}],
                "notes": [],
            }
            path.write_text(json.dumps(legacy_payload), encoding="utf-8")
            mem_legacy = CampaignMemory(storage_path=path)
            self.assertTrue(mem_legacy.load())
            self.assertEqual(mem_legacy.active_schedules, {})
            self.assertEqual(len(mem_legacy.chronicle), 1)

    def test_reconcile_schedules_prunes_completed_installed_and_obsolete(self):
        mem = CampaignMemory()
        mem.record_milestones(
            "focus_scheduler",
            [
                {"id": "CHI_unified_industrial_planning", "label": "Unified Industrial Planning", "date": "1936-03-11", "category": "focus"},
                {"id": "CHI_army_reform", "label": "Army Reform", "date": "1936-05-20", "category": "focus"},
                {"id": "CHI_foreign_threats", "label": "Foreign Threats", "date": "1936-09-01", "category": "focus"},
            ],
            current_date="1936-01-01",
        )
        mem.record_milestones(
            "pp_scheduler",
            [
                {"id": "pp_partial_economic_mobilisation", "label": "partial_economic_mobilisation", "date": "1936-06-01", "category": "politics"},
                {"id": "chen_jitang", "label": "Chen Jitang", "date": "1936-04-01", "category": "politics"},
                {"id": "war_bonds_idea", "label": "war_bonds_idea", "date": "1936-08-01", "category": "politics"},
                {"id": "uninstalled_advisor", "label": "Xiao Yisu", "date": "1937-08-01", "category": "politics"},
            ],
            current_date="1936-01-01",
        )
        mem.record_milestones(
            "industrial_planner",
            [{"id": "industrial_civ_to_mil_switch", "label": "Civ->Mil Switch", "date": "1936-10-01", "category": "economy"}],
            current_date="1936-01-01",
        )

        st = _make_state(
            raw_date=5000,
            year=1937,
            month=7,
            day=10,
            at_war=True,
            war_opponents=[{"country_id": 2, "tag": "JAP"}],
            completed_focuses=["CHI_unified_industrial_planning"],
            installed_laws={"economy": "partial_economic_mobilisation"},
        )
        st["focus"]["current"] = {"name": "CHI_army_reform"}
        st["politics"]["advisors"] = {
            "available": True,
            "candidates": [
                {"id": 1, "name": "Chen Jitang", "installed": True},
                {"id": 2, "name": "Xiao Yisu", "installed": False},
            ],
        }
        st["politics"]["ideas"] = [
            {"id": 10, "key": "war_bonds_idea", "installed": True},
        ]

        pruned = mem.reconcile_schedules(st)
        self.assertEqual(
            set(pruned),
            {
                "CHI_unified_industrial_planning",
                "CHI_army_reform",
                "pp_partial_economic_mobilisation",
                "chen_jitang",
                "war_bonds_idea",
                "industrial_civ_to_mil_switch",
            },
        )
        remaining_ids = {v["id"] for v in mem.active_schedules.values()}
        self.assertEqual(remaining_ids, {"CHI_foreign_threats", "uninstalled_advisor"})
        self.assertEqual([d["id"] for d in mem.due_milestones("1937-08-01")], ["uninstalled_advisor"])

        # Majority-mil construction queue also prunes industrial_civ_to_mil_switch even in peacetime
        mem2 = CampaignMemory()
        mem2.record_milestones(
            "industrial_planner",
            [{"id": "industrial_civ_to_mil_switch", "label": "Civ->Mil Switch", "date": "1936-10-01", "category": "economy"}],
        )
        st_peace = _make_state(at_war=False)
        st_peace["construction"]["military_type"] = 20002
        st_peace["construction"]["queue"] = [
            {"type": 20002},
            {"type": 20002},
            {"type": 20013},
        ]
        self.assertEqual(mem2.reconcile_schedules(st_peace), ["industrial_civ_to_mil_switch"])
        self.assertEqual(mem2.active_schedules, {})


if __name__ == "__main__":
    unittest.main()

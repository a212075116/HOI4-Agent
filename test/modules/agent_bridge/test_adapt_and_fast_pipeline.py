"""Offline unit tests for adapt_game_version, data-driven .vprofile format, and parallel runners."""

from __future__ import annotations

from pathlib import Path
import sys
import threading
import unittest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

import adapt_game_version
import brute_force_test
import capability_audit
import verify_all


class TestAdaptGameVersionAndProfile(unittest.TestCase):
    def test_x64_rip_and_struct_disp32_normalizer(self):
        # 1.20.1 vs 1.20.2 leaf function bytes with +8B struct disp shifts (0x3f0->0x3f8, 0x600->0x608)
        b1 = bytes.fromhex("488b8188000000488b90f0030000488b8200060000488bc8")
        b2 = bytes.fromhex("488b8188000000488b90f8030000488b8208060000488bc8")
        n1, _ = adapt_game_version.normalize_code(b1, 0xFF65A0, len(b1))
        n2, _ = adapt_game_version.normalize_code(b2, 0xFF8A70, len(b2))
        self.assertNotEqual(n1, n2)
        sa1, _ = adapt_game_version.normalize_code(b1, 0xFF65A0, len(b1), mask_disp32=True)
        sa2, _ = adapt_game_version.normalize_code(b2, 0xFF8A70, len(b2), mask_disp32=True)
        self.assertEqual(sa1, sa2)

    def test_shipped_1202_profile_integrity(self):
        sha = "7c0be4eabf7dff4b9f0196850587325668f383180ae27a6d50623ce307683ecf"
        pf = ROOT / "bindings" / f"{sha}.vprofile"
        self.assertTrue(pf.is_file(), "1.20.2.0 data-driven .vprofile must exist in bindings/")
        parsed = adapt_game_version.load_profile_file(pf)
        self.assertEqual(parsed["meta"]["schema"], "1")
        self.assertEqual(parsed["meta"]["contract"], "version_profile_v1")
        self.assertEqual(parsed["meta"]["image_sha256"], sha)
        self.assertEqual(parsed["meta"]["family"], "120x")
        self.assertEqual(parsed["meta"]["eq_stat_shift"], "8")
        self.assertEqual(parsed["meta"]["eq_stat_count"], "79")
        self.assertEqual(parsed["meta"]["combat_ctx_call1"], "0xbf8")
        self.assertEqual(parsed["meta"]["combat_ctx_call2"], "0xc11")
        self.assertEqual(len(parsed["rva_map"]), 1126)
        self.assertEqual(len(parsed["event_witness"]), 7)
        for idx, (rva, raw) in enumerate(parsed["event_witness"]):
            self.assertEqual(len(raw), 32, f"event_witness.{idx} at {hex(rva)} must be 32 bytes")
        self.assertEqual(len(parsed["ui_witness"]), 20)
        vp_cpp = (ROOT / "src" / "plugin" / "adapter" / "version_profile.inc").read_text(encoding="ascii")
        self.assertIn("ProfileParseWitness(v, false, 32u, w)", vp_cpp)

    def test_verify_all_rva_and_profile_gate(self):
        ok, msg = verify_all.check_rva_1201_hygiene()
        self.assertTrue(ok, msg)
        self.assertIn("profiles=1", msg)

    def test_thread_safe_audit_and_bruteforce_ledgers(self):
        a_ledger = capability_audit.AuditLedger(game_version="1.20.2.0")
        b_ledger = brute_force_test.BruteForceLedger(game_version="1.20.2.0")

        def worker(tid: int) -> None:
            for i in range(25):
                a_ledger.record_op("time.pause", "PASS", f"stage{tid}", f"ok-{i}", 1.0)
                b_ledger.record_step("sc", f"c{tid}", "time.pause", "PASS", f"step-{i}", 1.0)
                b_ledger.oracle.assert_check("L1_raw_fidelity", f"chk-{tid}-{i}", True, "ok")

        threads = [threading.Thread(target=worker, args=(t,)) for t in range(4)]
        for th in threads:
            th.start()
        for th in threads:
            th.join()

        self.assertTrue(a_ledger.is_passed("time.pause"))
        self.assertEqual(len(b_ledger.chains), 100)
        self.assertEqual(len(b_ledger.oracle.checks), 100)

    def test_full_event_digest_preserves_news_hidden_and_triggered_events(self):
        import state_digest

        raw = {
            "pending_count": 1,
            "events": [
                {
                    "id": 42,
                    "requires_choice": True,
                    "is_news": True,
                    "event_key": "news.25",
                    "title": "Rhineland Remilitarized",
                    "description": "Long full news description " + ("x" * 240),
                    "immediate_effects_text": "Threat +5%",
                    "immediate_hidden_effects_text": "Sets global flag rhineland_done",
                    "options": [
                        {
                            "index": 0,
                            "can_select": True,
                            "text": "Concerning",
                            "effects_text": "Triggers event 'Crisis'",
                            "hidden_effects_text": "FRA gets hidden event france.10",
                            "triggered_events": [
                                {
                                    "event_key": "france.10",
                                    "trigger_kind": "country_event",
                                    "is_news": False,
                                    "is_hidden_event": False,
                                    "from_hidden_effect": True,
                                    "delay_hours": 24,
                                    "title": "Crisis in the Rhineland",
                                    "description": "Full nested event description",
                                    "options": [
                                        {
                                            "index": 0,
                                            "text": "Stand down",
                                            "effects_text": "Lose 10 Political Power",
                                            "hidden_effects_text": "Hidden follow-up effect",
                                        }
                                    ],
                                }
                            ],
                        }
                    ],
                }
            ],
            "popups": [
                {
                    "id": 99,
                    "source": "popup_window",
                    "kind": "info",
                    "title": "Popup Title",
                    "description": "P" * 300,
                }
            ],
        }
        dig = state_digest._digest_events(raw)
        ev0 = dig["events"][0]
        self.assertTrue(ev0["is_news"])
        self.assertEqual(ev0["event_key"], "news.25")
        self.assertEqual(len(ev0["description"]), len("Long full news description ") + 240)
        self.assertEqual(ev0["immediate_hidden_effects"], "Sets global flag rhineland_done")
        opt0 = ev0["options"][0]
        self.assertEqual(opt0["hidden_effects"], "FRA gets hidden event france.10")
        self.assertEqual(opt0["triggered_events"][0]["event_key"], "france.10")
        self.assertEqual(opt0["triggered_events"][0]["options"][0]["hidden_effects"], "Hidden follow-up effect")
        self.assertEqual(len(dig["popups"][0]["description"]), 300)

    def test_training_coalesce_and_zero_factory_chunk_split(self):
        import mcp_server

        decs = [
            {"operation": "military.train", "parameter": "Infanterie-Division", "secondary": 6521},
            {"operation": "military.train", "parameter": "Infanterie-Division", "secondary": 6521, "count": 3},
            {"operation": "production.assign", "parameter": 1, "secondary": 0},
            {"operation": "production.assign", "parameter": 0, "secondary": 25},
        ]
        coalesced, n = mcp_server._coalesce_training_decisions(decs)
        self.assertEqual(n, 1)
        self.assertEqual(len(coalesced), 3)
        self.assertEqual(coalesced[0]["count"], 4)
        chunks = mcp_server._partition_mcp_chunks(coalesced)
        # military.train ends chunk 0; production.assign(..., 0) ends chunk 1; production.assign(..., 25) is chunk 2
        self.assertEqual(len(chunks), 3)

    def test_production_line_cap_is_defines_driven_not_hardcoded(self):
        import economy_calculators
        import episode
        import hoi4_defines
        import mcp_macros

        # Default vanilla define baseline is 150, while live state / per-line defines override cleanly.
        self.assertEqual(hoi4_defines.max_mil_factories_per_line(), 150)
        self.assertEqual(
            hoi4_defines.max_mil_factories_per_line({"production": {"max_mil_factories_per_line": 250}}),
            250,
        )
        self.assertEqual(
            hoi4_defines.max_mil_factories_per_line(
                {"production": {"max_mil_factories_per_line": 250}},
                line={"max_factories": 5},
            ),
            5,
        )

        # Modded cap (250) + railway-gun per-line cap (5) work end-to-end across allocator, validator, and macro.
        modded_state = {
            "snapshot": {
                "world": {"incarnation": 1},
                "action_revision": 7,
                "mode": "singleplayer",
                "time": {"paused": True},
                "capabilities": {"production": {"assign_available": True, "available": True}},
            },
            "production": {
                "military_factories": 220,
                "available_military_factories": 200,
                "max_mil_factories_per_line": 250,
                "lines": [
                    {
                        "line": 0,
                        "line_id": "0000000100000001",
                        "equipment": "infantry_equipment_1",
                        "requested_factories": 15,
                        "active_factories": 15,
                        "max_factories": 250,
                        "cost_raw": 50000,
                        "efficiency": {"available": True, "ratio_raw": 50000},
                    },
                    {
                        "line": 1,
                        "line_id": "0000000100000002",
                        "equipment": "railway_gun_equipment_1",
                        "requested_factories": 5,
                        "active_factories": 5,
                        "max_factories": 5,
                        "cost_raw": 800000,
                        "efficiency": {"available": True, "ratio_raw": 50000},
                    },
                ],
            },
            "inventory": {
                "shortages": {
                    "entries": [
                        {
                            "archetype": "infantry_equipment",
                            "deficit_raw": 250000 * 100000,
                            "daily_consumption_raw": 2000 * 100000,
                            "daily_production_raw": 100 * 100000,
                            "daily_balance_raw": -1900 * 100000,
                        },
                        {
                            "archetype": "railway_gun_equipment",
                            "deficit_raw": 500 * 100000,
                            "daily_consumption_raw": 10 * 100000,
                            "daily_production_raw": 1 * 100000,
                            "daily_balance_raw": -9 * 100000,
                        },
                    ]
                }
            },
        }
        calc = economy_calculators.calculate_production_allocator(
            modded_state,
            params={"priority_weights": {"railway_gun_equipment": 5.0}},
        )
        self.assertTrue(calc.get("available"))
        by_line = {row["line"]: row["recommended_factories"] for row in calc["recommended_allocation"]}
        self.assertEqual(by_line[0], 215)
        self.assertEqual(by_line[1], 5)

        # episode.validate_decision allows 215 on the modded 250-cap line, rejects 251, and rejects 6 on the 5-cap railway gun line.
        episode.validate_decision(
            modded_state,
            {"world": 1, "action_revision": 7, "operation": "production.assign", "parameter": 0, "secondary": 215},
        )
        with self.assertRaisesRegex(ValueError, "PRODUCTION_ASSIGN_PARAMETERS_INVALID"):
            episode.validate_decision(
                modded_state,
                {"world": 1, "action_revision": 7, "operation": "production.assign", "parameter": 0, "secondary": 251},
            )
        with self.assertRaisesRegex(ValueError, "PRODUCTION_ASSIGN_PARAMETERS_INVALID"):
            episode.validate_decision(
                modded_state,
                {"world": 1, "action_revision": 7, "operation": "production.assign", "parameter": 1, "secondary": 6},
            )

        # apply_production_plan dry_run accepts 215 on line 0 and rejects 6 on line 1 (cap 5).
        class _FakeSess:
            def __init__(self, st):
                self.state = st

        class _FakeRt:
            def __init__(self, st):
                self.session = _FakeSess(st)

        res_ok = mcp_macros.run_macro(_FakeRt(modded_state), "apply_production_plan", params={"assignments": {"0": 215}}, dry_run=True)
        self.assertTrue(res_ok.get("ok"), res_ok)
        self.assertEqual(res_ok["planned_steps"][0]["secondary"], 215)
        res_bad = mcp_macros.run_macro(_FakeRt(modded_state), "apply_production_plan", params={"assignments": {"1": 6}}, dry_run=True)
        self.assertFalse(res_bad.get("ok"), res_bad)
        self.assertEqual(res_bad.get("error"), "INVALID_FACTORY_TARGET")


if __name__ == "__main__":
    unittest.main()

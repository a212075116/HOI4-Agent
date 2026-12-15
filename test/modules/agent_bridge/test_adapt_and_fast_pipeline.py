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

    def test_production_allocator_supports_up_to_150_factories_per_line(self):
        import economy_calculators

        self.assertEqual(economy_calculators._MAX_FACTORIES_PER_LINE, 150)
        state = {
            "production": {
                "military_factories": 40,
                "available_military_factories": 25,
                "lines": [
                    {
                        "line": 0,
                        "equipment": "infantry_equipment_1",
                        "requested_factories": 15,
                        "active_factories": 15,
                        "cost_raw": 50000,
                        "efficiency": {"available": True, "ratio_raw": 50000},
                    }
                ],
            },
            "inventory": {
                "shortages": {
                    "entries": [
                        {
                            "archetype": "infantry_equipment",
                            "deficit_raw": 50000 * 100000,
                            "daily_consumption_raw": 500 * 100000,
                            "daily_production_raw": 100 * 100000,
                            "daily_balance_raw": -400 * 100000,
                        }
                    ]
                }
            },
        }
        calc = economy_calculators.calculate_production_allocator(state)
        self.assertTrue(calc.get("available"))
        self.assertEqual(calc["recommended_allocation"][0]["recommended_factories"], 40)


if __name__ == "__main__":
    unittest.main()

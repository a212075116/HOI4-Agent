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
        self.assertEqual(len(parsed["rva_map"]), 1105)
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


if __name__ == "__main__":
    unittest.main()

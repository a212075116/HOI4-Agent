"""Offline unit tests for isolated test host, Suite 1 AuditLedger, and Suite 2 BruteForceOracle."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

import brute_force_test
import capability_audit
import op_registry
import test_fixture_client


class TestIsolatedFixtureClientGuards(unittest.TestCase):
    def test_fixture_console_rejected_when_disabled(self) -> None:
        host = test_fixture_client.IsolatedTestHost("unit_guard", fixture_console=False)
        with self.assertRaises(RuntimeError) as ctx:
            host.run_console_fixture("pp", 500)
        self.assertIn("FIXTURE_CONSOLE_NOT_ENABLED", str(ctx.exception))

    def test_fixture_console_rejects_delimiter_injection(self) -> None:
        host = test_fixture_client.IsolatedTestHost("unit_inj", fixture_console=True)
        host.pid = 12345
        host.proc = type("FakeProc", (), {"poll": lambda self: None})()
        with self.assertRaises(ValueError):
            host.run_console_fixture("pp|annex", 100)
        with self.assertRaises(ValueError):
            host.run_console_fixture("pp", "100\nannex FRA")


class TestSuite1AuditLedger(unittest.TestCase):
    def test_ledger_initializes_all_150_named_opcodes(self) -> None:
        ledger = capability_audit.AuditLedger()
        self.assertEqual(len(ledger.opcodes), len(op_registry.ALL_ACT_OPERATIONS))
        self.assertEqual(len(ledger.opcodes), 150)

    def test_pass_never_downgraded_by_blocked_or_dlc(self) -> None:
        ledger = capability_audit.AuditLedger()
        ledger.record_op("time.pause", "PASS", "stage1", "code=OK", 12.5)
        ledger.record_op("time.pause", "BLOCKED_BY_SCENARIO", "stage3", "fallback")
        ledger.record_op("time.pause", "DLC_NOT_ACTIVE", "stage3", "dlc")
        self.assertEqual(ledger.opcodes["time.pause"]["status"], "PASS")
        self.assertTrue(ledger.is_passed("time.pause"))

    def test_markdown_render_includes_all_sections(self) -> None:
        ledger = capability_audit.AuditLedger()
        ledger.dlc_info = {"dlc_bits": 0x18, "lar_intelligence_active": False, "aat_mio_market_active": False}
        ledger.record_op("time.pause", "PASS", "stage1", "code=OK", 5.0)
        ledger.record_op("mio.observe", "DLC_NOT_ACTIVE", "stage1", "AAT not loaded", 4.0)
        ledger.record_calc("economy_roi", "PASS", "keys=['ok']", 1.2)
        ledger.record_macro("macro_demo", "PASS", "steps=2", 0.5)
        ledger.record_negative("bad_op", "EXPECTED_REJECT", "local_reject")
        md = ledger.render_markdown()
        self.assertIn("Suite 1", md)
        self.assertIn("0x18", md)
        self.assertIn("`time.pause`", md)
        self.assertIn("`mio.observe`", md)
        self.assertIn("`economy_roi`", md)
        self.assertIn("probe:`bad_op`", md)


class TestSuite2BruteForceOracle(unittest.TestCase):
    def test_conservation_passes_on_valid_state_and_catches_corruption(self) -> None:
        oracle = brute_force_test.BruteForceOracle()
        good_snap = {"state": {"player_country": {"political_power": 120.5, "manpower": 500000}}}
        good_prod = {"available": True, "military_factories": 28, "free_military_factories": 4}
        good_con = {"available": True, "civilian_factories": 32, "free_civilian_factories": 10}
        self.assertTrue(oracle.check_conservation("GER", "ok", good_snap, good_prod, good_con))

        bad_prod = {"available": True, "military_factories": 28, "free_military_factories": 99}
        self.assertFalse(oracle.check_conservation("GER", "bad", good_snap, bad_prod, good_con))

    def test_physical_bounds_detects_impossible_pre1937_annexation_and_pp_cheat(self) -> None:
        oracle = brute_force_test.BruteForceOracle()
        s_snap = {"time": {"year": 1936}, "state": {"player_country": {"political_power": 50.0, "total_factories": 60}}}
        e_snap_ok = {"time": {"year": 1936}, "state": {"player_country": {"political_power": 180.0, "total_factories": 68}}}
        world_ok = {"countries": [{"tag": t, "states": 10} for t in ("GER", "FRA", "POL", "SOV", "ENG", "USA")]}
        self.assertTrue(
            oracle.check_physical_upper_bounds("GER", start_snap=s_snap, end_snap=e_snap_ok, start_world=world_ok, end_world=world_ok, elapsed_days=90.0)
        )

        # Simulate impossible cheat: France vanished in 1936 AND PP jumped +5000
        e_snap_cheat = {"time": {"year": 1936}, "state": {"player_country": {"political_power": 5050.0, "total_factories": 150}}}
        world_cheat = {"countries": [{"tag": t, "states": 10} for t in ("GER", "POL", "SOV", "ENG", "USA")]}
        self.assertFalse(
            oracle.check_physical_upper_bounds("GER", start_snap=s_snap, end_snap=e_snap_cheat, start_world=world_ok, end_world=world_cheat, elapsed_days=90.0)
        )

    def test_ledger_summary_and_markdown(self) -> None:
        ledger = brute_force_test.BruteForceLedger(mods=["mod/example.mod"])
        ledger.record_step("1936_GER", "chain_eco", "research.start", "PASS", "code=OK", 11.0)
        ledger.oracle.assert_check("L1_raw_fidelity", "demo", True, "matched")
        ledger.scenario_metrics["1936_GER"] = {"sim_days": 90.0, "wall_s": 38.0, "days_per_sec": 2.37, "events_handled": 3, "note": "ok"}
        s = ledger.summary()
        self.assertEqual(s["overall_verdict"], "PASS")
        self.assertEqual(s["unique_ops_lit_non_cheat"], 1)
        md = ledger.render_markdown()
        self.assertIn("Suite 2", md)
        self.assertIn("mod/example.mod", md)
        self.assertIn("`PASS`", md)


if __name__ == "__main__":
    unittest.main()

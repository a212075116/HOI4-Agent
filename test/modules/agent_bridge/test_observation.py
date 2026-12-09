import argparse
import importlib.util
import os
from pathlib import Path
import struct
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
import observe

FIXTURE = ROOT / "test/reports/20261025_observation/observation_fixture.exe"
_EXPLICIT_FIXTURE = False
if "--fixture" in sys.argv:
    index = sys.argv.index("--fixture")
    FIXTURE = Path(sys.argv[index + 1]).resolve()
    del sys.argv[index:index + 2]
    _EXPLICIT_FIXTURE = True


def _fixture_is_current():
    if not FIXTURE.is_file():
        return False
    if _EXPLICIT_FIXTURE:
        return True
    src_times = [
        p.stat().st_mtime
        for p in (
            ROOT / "test/modules/agent_bridge/observation_fixture.c",
            ROOT / "src/plugin/agent_bridge/observation.c",
            ROOT / "src/plugin/agent_bridge/observation.h",
            ROOT / "src/plugin/agent_bridge/actions.inc",
        )
        if p.is_file()
    ]
    return not src_times or FIXTURE.stat().st_mtime >= max(src_times)


class ObservationTests(unittest.TestCase):
    def values(self):
        return [0x314F4148, 3, 112, 123, 456, 1, 10000, 88, 15, 0, 15, 1000, 1936, 1, 1, 12, 42, 0, 0, 0, 0, 1, 1]

    def test_decode(self):
        result = observe.decode(observe.WIRE.pack(*self.values()), 123, 456, 10100)
        self.assertEqual(result["state"]["date"]["year"], 1936)
        self.assertEqual(result["state"]["player_country"]["id"],42)
        self.assertIsNone(result["state"]["player_country"]["tag"])
        self.assertFalse(result["capabilities"]["actions"]["available"])
        self.assertEqual(result["revision_scope"], "publication")
        self.assertEqual(result["published_ms"],10000)
        self.assertEqual(result["session"]["scope"], "publisher_process")

    def test_time_world_contract(self):
        values=self.values();values[8]=255;values[19:]=[1,1,0,5]
        result=observe.decode(observe.WIRE.pack(*values),123,456,10100)
        self.assertEqual(result["world"]["incarnation"],1)
        self.assertTrue(result["time"]["paused"])
        self.assertTrue(result["capabilities"]["time_control"]["available"])
        self.assertEqual(result["action_revision"],5)
        for index,value in ((8,2097152),(19,0),(20,2),(21,1)):
            changed=values.copy();changed[index]=value
            with self.assertRaises(ValueError):observe.decode(observe.WIRE.pack(*changed),123,456,10100)

    def test_research_capability(self):
        values=self.values();values[8]=511;values[19:]=[1,1,0,5]
        result=observe.decode(observe.WIRE.pack(*values),123,456,10100)
        self.assertTrue(result["capabilities"]["research"]["available"])
        self.assertTrue(result["capabilities"]["research"]["start_available"])
        self.assertIn("research.start",result["capabilities"]["actions"]["allowed"])
        values[8]=319
        result=observe.decode(observe.WIRE.pack(*values),123,456,10100)
        self.assertTrue(result["capabilities"]["research"]["available"])
        self.assertFalse(result["capabilities"]["research"]["start_available"])
        self.assertNotIn("research.start",result["capabilities"]["actions"]["allowed"])

    def test_construction_capability(self):
        values=self.values();values[8]=1023;values[19:]=[1,1,0,5]
        result=observe.decode(observe.WIRE.pack(*values),123,456,10100)
        self.assertTrue(result["capabilities"]["construction"]["available"])
        self.assertIn("construction.queue",result["capabilities"]["actions"]["allowed"])

    def test_campaign_save_capability(self):
        values=self.values();values[8]=255|32768;values[19:]=[1,1,0,5]
        result=observe.decode(observe.WIRE.pack(*values),123,456,10100)
        self.assertTrue(result["capabilities"]["campaign"]["save_available"])
        self.assertFalse(result["capabilities"]["campaign"]["load_available"])
        self.assertIn("campaign.save",result["capabilities"]["actions"]["allowed"])
        values[8]&=~64
        with self.assertRaises(ValueError):observe.decode(observe.WIRE.pack(*values),123,456,10100)

    def test_campaign_load_capability(self):
        values=self.values();values[8]=255|65536;values[19:]=[1,1,0,5]
        result=observe.decode(observe.WIRE.pack(*values),123,456,10100)
        self.assertTrue(result["capabilities"]["campaign"]["load_available"])
        self.assertIn("campaign.load",result["capabilities"]["actions"]["allowed"])
        values[8]&=~64
        with self.assertRaises(ValueError):observe.decode(observe.WIRE.pack(*values),123,456,10100)

    def test_ordinary_military_capability(self):
        values=self.values();values[8]=255|4096|131072;values[19:]=[1,1,0,5]
        result=observe.decode(observe.WIRE.pack(*values),123,456,10100)
        self.assertTrue(result["capabilities"]["military"]["ordinary_orders_available"])
        self.assertIn("military.attack",result["capabilities"]["actions"]["allowed"])
        values[8]&=~4096
        with self.assertRaises(ValueError):observe.decode(observe.WIRE.pack(*values),123,456,10100)

    def test_cancel_capability(self):
        values=self.values();values[8]=255|4096|262144;values[19:]=[1,1,0,5]
        result=observe.decode(observe.WIRE.pack(*values),123,456,10100)
        self.assertTrue(result["capabilities"]["military"]["cancel_available"])
        self.assertIn("military.cancel",result["capabilities"]["actions"]["allowed"])
        values[8]&=~4096
        with self.assertRaises(ValueError):observe.decode(observe.WIRE.pack(*values),123,456,10100)

    def test_inventory_capability(self):
        values=self.values();values[8]=32767;values[19:]=[1,1,0,5]
        result=observe.decode(observe.WIRE.pack(*values),123,456,10100)
        self.assertTrue(result["capabilities"]["inventory"]["available"])
        self.assertIn("inventory.observe",result["capabilities"]["actions"]["queries"])

    def test_movement_capability(self):
        values=self.values();values[8]=16383;values[19:]=[1,1,0,5]
        result=observe.decode(observe.WIRE.pack(*values),123,456,10100)
        self.assertTrue(result["capabilities"]["military"]["orders_available"])
        self.assertIn("military.redeploy",result["capabilities"]["actions"]["allowed"])

    def test_military_capability(self):
        values=self.values();values[8]=8191;values[19:]=[1,1,0,5]
        result=observe.decode(observe.WIRE.pack(*values),123,456,10100)
        self.assertTrue(result["capabilities"]["military"]["available"])
        self.assertFalse(result["capabilities"]["military"]["orders_available"])

    def test_focus_capability(self):
        values=self.values();values[8]=4095;values[19:]=[1,1,0,5]
        result=observe.decode(observe.WIRE.pack(*values),123,456,10100)
        self.assertTrue(result["capabilities"]["focus"]["select_available"])
        self.assertIn("focus.select",result["capabilities"]["actions"]["allowed"])

    def test_production_capability(self):
        values=self.values();values[8]=2047;values[19:]=[1,1,0,5]
        result=observe.decode(observe.WIRE.pack(*values),123,456,10100)
        self.assertTrue(result["capabilities"]["production"]["create_available"])
        self.assertIn("production.assign",result["capabilities"]["actions"]["allowed"])

    def test_game_hour_boundary(self):
        for hour in (1,24):
            values=self.values();values[15]=hour
            result=observe.decode(observe.WIRE.pack(*values),123,456,10100)
            self.assertEqual(result["state"]["date"]["hour"],hour)
            self.assertEqual(result["state"]["date"]["hour_convention"],"game_1_to_24")
        values=self.values();values[15]=0
        with self.assertRaises(ValueError):observe.decode(observe.WIRE.pack(*values),123,456,10100)

    def test_bad_snapshots(self):
        for index, value in ((0, 0), (1, 1), (2, 80), (3, 124), (4, 457), (5, 0), (6, 11000),
                             (7, 0), (8, 8), (9, 99), (11, -1), (12, 0), (13, 13), (14, 32), (15, 25), (16, 0), (17, 99), (18, 1)):
            with self.subTest(index=index, value=value):
                values = self.values()
                values[index] = value
                with self.assertRaises(ValueError):
                    observe.decode(observe.WIRE.pack(*values), 123, 456, 10100)
        with self.assertRaisesRegex(ValueError, "STALE"):
            observe.decode(observe.WIRE.pack(*self.values()), 123, 456, 13000)
        with self.assertRaisesRegex(ValueError, "SIZE"):
            observe.decode(b"", 123, 456, 10100)

    def test_unavailable_is_explicit(self):
        for reason in range(1, 11):
            values = self.values()
            values[8], values[9], values[16], values[17] = 0, reason, 0, 1
            result = observe.decode(observe.WIRE.pack(*values), 123, 456, 10100)
            self.assertIsNone(result["state"]["date"])
            self.assertFalse(result["capabilities"]["date"]["available"])
            self.assertEqual(result["status"], observe.REASONS[reason])

    def test_unknown_mode_cannot_be_singleplayer(self):
        values = self.values()
        values[8], values[9], values[16], values[17] = 2, 2, 0, 1
        with self.assertRaisesRegex(ValueError, "MODE"):
            observe.decode(observe.WIRE.pack(*values), 123, 456, 10100)

    def test_no_stale_mapping_for_missing_process(self):
        with self.assertRaisesRegex(ValueError, "PROCESS_UNAVAILABLE"):
            observe.observe(0)

    def test_no_fallback_for_absent_bridge(self):
        with self.assertRaisesRegex(ValueError, "BRIDGE_NOT_AVAILABLE"):
            observe.observe(os.getpid())

    @unittest.skipUnless(_fixture_is_current(), "Fresh compiled observation_fixture.exe required (pass --fixture or run tools/verify_all.py --build)")
    def test_native_publisher_client(self):
        process = subprocess.Popen([str(FIXTURE), "--serve"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            ready = process.stdout.readline().strip()
            self.assertEqual(ready, "READY " + str(process.pid))
            result = observe.observe(process.pid)
            self.assertTrue(result["read_only"])
            self.assertEqual(result["session"]["pid"], process.pid)
            self.assertEqual(result["state"]["date"]["year"], 1936)
            self.assertTrue(result["capabilities"]["player_country"]["available"])
            self.assertFalse(result["capabilities"]["world_session"]["available"])
            command = [sys.executable, str(ROOT / "tools/observe.py"), "--pid", str(process.pid)]
            response = subprocess.run(command, capture_output=True, text=True, timeout=10)
            self.assertEqual(response.returncode, 0, response.stdout + response.stderr)
            self.assertIn('"id": 42', response.stdout)
        finally:
            if process.stdin:
                process.stdin.close()
            process.wait(timeout=10)
            process.stdout.close()
            process.stderr.close()
        self.assertEqual(process.returncode, 0)

    def test_group_catalog_matches_wire(self):
        import re
        catalog = (ROOT / "src/plugin/adapter/symbol_catalog.h").read_text(encoding="ascii")
        groups = tuple(re.findall(r'NATIVE_GROUP\([^,]+, "([^" ]+)"', catalog))
        self.assertEqual(groups, observe.GROUPS)

    @unittest.skipUnless(_fixture_is_current(), "Fresh compiled observation_fixture.exe required (pass --fixture or run tools/verify_all.py --build)")
    def test_bridge_cfg_mode_and_env_override(self):
        import shutil
        import tempfile
        with tempfile.TemporaryDirectory(prefix="hoi4_bridge_cfg_") as tmp:
            troot = Path(tmp).resolve()
            game = troot / "game"
            (game / "hoi4mcpagent").mkdir(parents=True)
            exe_copy = game / "observation_fixture.exe"
            shutil.copy2(FIXTURE, exe_copy)
            user = troot / "real_documents_userdir"
            user.mkdir(parents=True)

            # 1. Public repo name ("HOI4-Agent") and arbitrary standalone folder outside game dir both succeed.
            for repo in (game / "HOI4-Agent", troot / "standalone_workspace" / "my_custom_hoi4_bot"):
                sess = repo / "test" / "reports" / "real_host"
                sess.mkdir(parents=True)
                (repo / "bridge_project.json").write_text('{"project":"HOI4-Agent-Bridge"}\n', encoding="utf-8")
                (game / "hoi4mcpagent" / "bridge.cfg").write_text(
                    f"enabled=1\naction_root={repo.resolve()}\nsession_dir={sess.resolve()}\nuserdir={user.resolve()}\n",
                    encoding="utf-8",
                )
                r_cfg = subprocess.run([str(exe_copy), "--bridge-cfg"], capture_output=True, text=True, timeout=15)
                self.assertEqual(r_cfg.returncode, 0, r_cfg.stdout + r_cfg.stderr)
                self.assertIn("failed=0", r_cfg.stdout)
                self.assertTrue((sess / "reports").is_dir())

                # Env-var mode (HOI4_AGENT_BRIDGE_ACTION_ROOT + SESSION_DIR) also works for arbitrary folder names.
                env_sess = repo / "test" / "reports" / "env_session"
                env_user = repo / "test" / "reports" / "env_userdir"
                env_sess.mkdir(parents=True)
                env_user.mkdir(parents=True)
                (env_sess / "userdir.txt").write_text(str(env_user.resolve()) + "\n", encoding="utf-8")
                env = dict(os.environ)
                env["HOI4_AGENT_BRIDGE_ACTION_ROOT"] = str(repo.resolve())
                env["HOI4_AGENT_BRIDGE_SESSION_DIR"] = str(env_sess.resolve())
                r_env = subprocess.run([str(exe_copy), "--env-action-root"], capture_output=True, text=True, env=env, timeout=15)
                self.assertEqual(r_env.returncode, 0, r_env.stdout + r_env.stderr)
                self.assertIn("failed=0", r_env.stdout)

            # 2. Directory lacking bridge_project.json is strictly rejected in both bridge.cfg and env modes.
            bad_repo = troot / "untrusted_dir"
            bad_sess = bad_repo / "test" / "reports" / "real_host"
            bad_sess.mkdir(parents=True)
            (bad_sess / "userdir.txt").write_text(str(bad_sess.resolve()) + "\n", encoding="utf-8")
            (game / "hoi4mcpagent" / "bridge.cfg").write_text(
                f"enabled=1\naction_root={bad_repo.resolve()}\nsession_dir={bad_sess.resolve()}\nuserdir={user.resolve()}\n",
                encoding="utf-8",
            )
            r_deny_cfg = subprocess.run([str(exe_copy), "--bridge-cfg-denied"], capture_output=True, text=True, timeout=15)
            self.assertEqual(r_deny_cfg.returncode, 0, r_deny_cfg.stdout + r_deny_cfg.stderr)
            self.assertIn("failed=0", r_deny_cfg.stdout)

            env_bad = dict(os.environ)
            env_bad["HOI4_AGENT_BRIDGE_ACTION_ROOT"] = str(bad_repo.resolve())
            env_bad["HOI4_AGENT_BRIDGE_SESSION_DIR"] = str(bad_sess.resolve())
            r_deny_env = subprocess.run([str(exe_copy), "--env-action-root-denied"], capture_output=True, text=True, env=env_bad, timeout=15)
            self.assertEqual(r_deny_env.returncode, 0, r_deny_env.stdout + r_deny_env.stderr)
            self.assertIn("failed=0", r_deny_env.stdout)

            r_dis = subprocess.run([str(exe_copy), "--disabled"], capture_output=True, text=True, timeout=15)
            self.assertEqual(r_dis.returncode, 0, r_dis.stdout + r_dis.stderr)


if __name__ == "__main__":
    unittest.main()

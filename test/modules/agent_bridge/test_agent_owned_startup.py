from contextlib import redirect_stdout
import ctypes
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
import agent_owned_startup as startup
import mcp_server
from prepare_test_host import VOLUMES, stage_host
import private_game_process as pgp


class _FakeWin32Env:
    """In-memory mock of user32/kernel32 DLLs used by HiddenGame."""

    def __init__(self, *, desktop_handle=0x1111, proc_handle=0x2222, thread_handle=0x3333,
                 pid=4321, tid=8765, create_desktop_ok=True, create_process_ok=True):
        self.desktop_handle = desktop_handle
        self.proc_handle = proc_handle
        self.thread_handle = thread_handle
        self.pid = pid
        self.tid = tid
        self.create_desktop_ok = create_desktop_ok
        self.create_process_ok = create_process_ok
        self.wait_results = []
        self.exit_code = 0
        self.terminate_ok = True
        self.calls = []
        self.create_process_args = None
        self.closed_handles = []
        self.closed_desktops = []
        self.terminated = []

        env = self

        class _User32:
            class CreateDesktopW:
                argtypes = ()
                restype = None

                def __new__(cls, name, dev, mode, flags, access, sec):
                    env.calls.append(("CreateDesktopW", name, access))
                    return env.desktop_handle if env.create_desktop_ok else 0

            class CloseDesktop:
                argtypes = ()
                restype = None

                def __new__(cls, desktop):
                    env.calls.append(("CloseDesktop", desktop))
                    env.closed_desktops.append(desktop)
                    return 1

        class _Kernel32:
            class CreateProcessW:
                argtypes = ()
                restype = None

                def __new__(cls, app, cmdline, p_attr, t_attr, inherit, flags, env_buf, cwd, si_ref, pi_ref):
                    si = si_ref._obj
                    pi = pi_ref._obj
                    env.create_process_args = {
                        "app": app,
                        "cmdline": cmdline.value if hasattr(cmdline, "value") else cmdline,
                        "inherit": inherit,
                        "flags": flags,
                        "env_bytes": bytes(env_buf) if env_buf is not None else None,
                        "cwd": cwd,
                        "cb": si.cb,
                        "lpDesktop": si.lpDesktop,
                        "dwFlags": si.dwFlags,
                        "wShowWindow": si.wShowWindow,
                    }
                    env.calls.append(("CreateProcessW", app))
                    if not env.create_process_ok:
                        return 0
                    pi.hProcess = env.proc_handle
                    pi.hThread = env.thread_handle
                    pi.dwProcessId = env.pid
                    pi.dwThreadId = env.tid
                    return 1

            class WaitForSingleObject:
                argtypes = ()
                restype = None

                def __new__(cls, handle, ms):
                    env.calls.append(("WaitForSingleObject", handle, ms))
                    if env.wait_results:
                        return env.wait_results.pop(0)
                    return pgp.WAIT_OBJECT_0

            class GetExitCodeProcess:
                argtypes = ()
                restype = None

                def __new__(cls, handle, code_ref):
                    env.calls.append(("GetExitCodeProcess", handle))
                    code_ref._obj.value = env.exit_code
                    return 1

            class TerminateProcess:
                argtypes = ()
                restype = None

                def __new__(cls, handle, code):
                    env.calls.append(("TerminateProcess", handle, code))
                    env.terminated.append((handle, code))
                    return 1 if env.terminate_ok else 0

            class CloseHandle:
                argtypes = ()
                restype = None

                def __new__(cls, handle):
                    env.calls.append(("CloseHandle", handle))
                    env.closed_handles.append(handle)
                    return 1

        self.user32 = _User32()
        self.kernel32 = _Kernel32()

    def windll(self, name, **_kwargs):
        if name == "user32":
            return self.user32
        if name == "kernel32":
            return self.kernel32
        raise AssertionError(f"Unexpected DLL: {name}")


class PrivateHostTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.game = self.root / "game"
        self.build = self.root / "build/Release"
        self.host = self.root / "test/reports/run/host"
        self.user = self.host.parent / "userdata"
        for folder in (self.game, self.build, self.root / "bindings"):
            folder.mkdir(parents=True)
        for name in ("hoi4.exe", "hoi4mcpagent.dll", "version_real.dll", "version.dll", "settings-layout.json"):
            (self.game / name).write_bytes(name.encode())
        for name in ("hoi4mcpagent.dll", "version.dll"):
            (self.build / name).write_bytes(b"built-" + name.encode())
        (self.root / "bindings/profile.symbols").write_bytes(b"binding")
        (self.game / "launcher-settings.json").write_text('{"gameDataPath":"old","keep":42}')

    def stage(self, **options):
        return stage_host(self.host, self.user, self.game, root=self.root,
                          system_version=self.root / "system.dll", **options)

    def check_failure(self, reason, **options):
        with self.assertRaisesRegex(ValueError, reason):
            self.stage(**options)
        self.assertFalse(self.host.parent.exists())

    def test_full_stage_and_manifest(self):
        (self.game / "map").mkdir()
        (self.game / "tbb_real.dll").touch()
        manifest = self.stage(carrier_build=True, nosound=True)
        self.assertEqual((self.host / "map").resolve(), self.game / "map")
        self.assertEqual(json.loads((self.host / "launcher-settings.json").read_text()),
                         {"gameDataPath": self.user.as_posix(), "keep": 42})
        self.assertEqual((self.host / "userdir.txt").read_text().strip(), self.user.as_posix())
        self.assertTrue((self.user / "save games").is_dir())
        self.assertFalse((self.host / "tbb_real.dll").exists())
        self.assertEqual((self.host / "hoi4mcpagent/bindings/profile.symbols").read_bytes(), b"binding")
        self.assertEqual((self.host / "hoi4mcpagent.dll").read_bytes(), b"built-hoi4mcpagent.dll")
        for name, value in manifest["staged_binaries"].items():
            self.assertEqual(value, hashlib.sha256((self.host / name).read_bytes()).hexdigest())
        self.assertEqual(manifest, json.loads((self.host.parent / "host-manifest.json").read_text()))
        prefs = (self.user / "settings.txt").read_text().splitlines()
        self.assertIn("ui_volume", VOLUMES)
        self.assertIn("ui_volume=0.000000", prefs)
        self.assertTrue(all(key + "=0.000000" in prefs for key in VOLUMES))

    def test_stage_host_failure_after_mkdir_leaves_no_dirty_dirs(self):
        (self.game / "map").mkdir()
        with patch("_winapi.CreateJunction", side_effect=OSError("junction_failed")):
            with self.assertRaisesRegex(OSError, "junction_failed"):
                self.stage(carrier_build=True)
        self.assertFalse(self.host.exists())
        self.assertFalse(self.user.exists())
        self.assertFalse(self.host.parent.exists())
        self.assertFalse((self.host.parent / "host-manifest.json").exists())

    def test_stage_host_race_failure_preserves_winners_dir_and_manifest(self):
        (self.game / "map").mkdir()
        winner_manifest = self.host.parent / "host-manifest.json"
        sentinel_manifest = '{"winner": true, "host": "keep-me"}'
        real_mkdir = Path.mkdir
        triggered = {"done": False}

        def _racy_mkdir(path_obj, *args, **kwargs):
            if path_obj == self.host and not triggered["done"]:
                triggered["done"] = True
                real_mkdir(self.host, parents=True)
                real_mkdir(self.user, parents=True)
                (self.host / "winner_marker.txt").write_text("winner", encoding="utf-8")
                winner_manifest.write_text(sentinel_manifest, encoding="utf-8")
            return real_mkdir(path_obj, *args, **kwargs)

        with patch.object(Path, "mkdir", autospec=True, side_effect=_racy_mkdir):
            with self.assertRaises(FileExistsError):
                self.stage(carrier_build=True)

        self.assertTrue(self.host.is_dir())
        self.assertTrue(self.user.is_dir())
        self.assertEqual((self.host / "winner_marker.txt").read_text(encoding="utf-8"), "winner")
        self.assertTrue(winner_manifest.is_file())
        self.assertEqual(winner_manifest.read_text(encoding="utf-8"), sentinel_manifest)

    def test_stage_host_unlinks_own_manifest_if_dump_fails(self):
        (self.game / "map").mkdir()
        with patch("prepare_test_host.json.dump", side_effect=OSError("disk_full")):
            with self.assertRaisesRegex(OSError, "disk_full"):
                self.stage(carrier_build=True)
        self.assertFalse((self.host.parent / "host-manifest.json").exists())
        self.assertFalse(self.host.parent.exists())

    def test_agent_entry_uses_current_game(self):
        with patch.multiple(startup, ROOT=self.root, GAME_DIR=self.game, BUILD_DIR=self.build,
                            REPORT_ROOT=self.root / "test/reports"):
            startup.copy_private_host(self.host, self.user)
        self.assertEqual((self.host / "hoi4.exe").read_bytes(), b"hoi4.exe")

    def test_missing_exe(self):
        (self.game / "hoi4.exe").unlink()
        self.check_failure("GAME_EXECUTABLE_REQUIRED")

    def test_missing_settings(self):
        (self.game / "launcher-settings.json").unlink()
        self.check_failure("PRIVATE_LAUNCHER_SETTINGS_REQUIRED")

    def test_bad_settings(self):
        for content in ("{", "[]", "{}", '{"gameDataPath":" "}', '{"gameDataPath":null}'):
            with self.subTest(content=content):
                (self.game / "launcher-settings.json").write_text(content)
                self.check_failure(".")

    def test_missing_carriers(self):
        for directory, use_build in ((self.game, False), (self.build, True)):
            for name in ("version.dll", "hoi4mcpagent.dll"):
                with self.subTest(directory=directory, name=name):
                    file = directory / name
                    original = file.read_bytes()
                    file.unlink()
                    self.check_failure("ARTIFACT_REQUIRED|CARRIER_REQUIRED", carrier_build=use_build)
                    file.write_bytes(original)

    def test_system_forwarder(self):
        (self.game / "version_real.dll").unlink()
        self.check_failure("VERSION_REAL_DLL_REQUIRED")
        (self.root / "system.dll").write_bytes(b"system forwarder")
        self.stage()
        self.assertEqual((self.host / "version_real.dll").read_bytes(), b"system forwarder")

    def test_time_selects_advertised_operation(self):
        for allowed, expected in ((["time.advance", "time.wait"], "time.wait"), (["time.advance"], "time.advance")):
            self.assertEqual(startup.time_operation({"capabilities": {"actions": {"allowed": allowed}}}), expected)
        with self.assertRaisesRegex(ValueError, "TIME_CONTROL_UNAVAILABLE"):
            startup.time_operation({"capabilities": {"actions": {"allowed": []}}})

    def test_startup_time_wait_fills_research_and_focus_and_keeps_default_attention(self):
        def make_snap(rev, raw_hour, allowed):
            return {
                "state_revision": rev,
                "state": {"date": {"raw": raw_hour}},
                "time": {"paused": True},
                "capabilities": {
                    "actions": {"available": True, "allowed": allowed},
                    "research": {"start_available": True},
                    "focus": {"select_available": True},
                },
            }

        for allowed, expected_op in ((["time.wait"], "time.wait"), (["time.advance"], "time.advance")):
            with self.subTest(expected_op=expected_op):
                calls = []
                if expected_op == "time.wait":
                    snapshots = [
                        make_snap(1, 100, allowed),
                        make_snap(2, 100, allowed),
                        make_snap(3, 100, allowed),
                        make_snap(4, 100, allowed),
                        make_snap(5, 101, allowed),
                    ]
                else:
                    snapshots = [
                        make_snap(1, 100, allowed),
                        make_snap(2, 101, allowed),
                    ]

                class _FakeProc:
                    pid = 5150
                    returncode = None
                    desktop_name = "HOI4Private_test"

                    def poll(self):
                        return self.returncode

                    def terminate(self):
                        self.returncode = 0

                    def wait(self, timeout=None):
                        return self.returncode

                def _fake_act(host, pid, op, *pos_args, **kwargs):
                    calls.append((op, pos_args, dict(kwargs)))
                    if op == "research.observe":
                        return {
                            "code": "OK",
                            "research": {
                                "slots": [
                                    {"slot": 0, "technology_id": 0},
                                    {"slot": 1, "technology_id": 0},
                                ],
                                "candidates": [
                                    {"id": 100, "native_start_check_passed": False},
                                    {
                                        "id": 101,
                                        "native_start_check_passed": True,
                                        "decision_info": {"requirements": {"mutually_exclusive_peers": [{"id": 102}]}},
                                    },
                                    {"id": 102, "native_start_check_passed": True},
                                    {"id": 103, "native_start_check_passed": True},
                                ],
                            },
                        }
                    if op == "focus.observe":
                        return {
                            "code": "OK",
                            "focus": {
                                "current": None,
                                "candidates": [
                                    {"focus": 400, "selectable_now": False},
                                    {"focus": 401, "selectable_now": True},
                                ],
                            },
                        }
                    return {"code": "OK"}

                args = startup.argparse.Namespace(
                    tag="GER",
                    advance_hours=1,
                    leave_running=False,
                    hidden_desktop=True,
                    nosound=True,
                )
                report_root = self.root / f"test/reports_{expected_op.replace('.', '_')}"
                with (
                    patch.multiple(
                        startup,
                        REPORT_ROOT=report_root,
                        copy_private_host=lambda *_a, **_kw: {},
                        launch_private_game=lambda *_a, **_kw: _FakeProc(),
                        observe=lambda _pid: snapshots.pop(0),
                        act=_fake_act,
                        close_window=lambda _pid: True,
                    ),
                    redirect_stdout(io.StringIO()),
                ):
                    with self.assertRaises(SystemExit) as ctx:
                        startup.main(args)
                self.assertEqual(ctx.exception.code, 0)
                if expected_op == "time.wait":
                    self.assertEqual(
                        [c[0] for c in calls],
                        ["research.observe", "research.start", "research.start", "focus.observe", "focus.select", "time.wait"],
                    )
                    self.assertEqual(calls[1][1], (0,))
                    self.assertEqual(calls[1][2]["technology"], 101)
                    self.assertEqual(calls[2][1], (1,))
                    self.assertEqual(calls[2][2]["technology"], 103)  # 102 skipped due to XOR with 101
                    self.assertEqual(calls[4][1], (401,))
                    time_kwargs = calls[5][2]
                    self.assertEqual(time_kwargs["hours"], 1)
                    self.assertEqual(time_kwargs["snapshot"]["state_revision"], 4)
                    self.assertNotIn("attention", time_kwargs)
                else:
                    self.assertEqual([c[0] for c in calls], ["time.advance"])
                    self.assertEqual(calls[0][2]["hours"], 1)
                    self.assertNotIn("attention", calls[0][2])

    def _run_startup_exception_injection(self, fail_stage, exc):
        fake = _FakeWin32Env()
        # Any poll() before/during terminate() returns WAIT_TIMEOUT (still running);
        # terminate() + wait() then sees WAIT_OBJECT_0 and closes handles/desktop.
        fake.wait_results = [
            pgp.WAIT_TIMEOUT,  # loop process.poll()
            pgp.WAIT_TIMEOUT,  # finally alive_before_close poll()
            pgp.WAIT_TIMEOUT,  # terminate() -> poll()
            pgp.WAIT_TIMEOUT,  # wait() -> poll()
            pgp.WAIT_OBJECT_0,  # wait() -> WaitForSingleObject
            pgp.WAIT_OBJECT_0,  # wait() -> poll()
        ]
        with patch.object(pgp.ctypes, "WinDLL", side_effect=fake.windll):
            owned_proc = pgp.HiddenGame(["game/hoi4.exe"], Path("game"), {"A": "1"})

        bystander_terminated = []
        bystander_proc = type("BystanderProc", (), {
            "pid": 99999,
            "terminate": lambda _self: bystander_terminated.append(99999),
        })()

        ready_snap = {
            "state_revision": 1,
            "state": {"date": {"raw": 100}},
            "time": {"paused": True},
            "capabilities": {
                "actions": {"available": True, "allowed": ["time.wait"]},
                "research": {"start_available": False},
                "focus": {"select_available": False},
            },
        }

        def _fake_observe(_pid):
            if fail_stage == "observe":
                raise exc
            return ready_snap

        def _fake_prep(_host, _pid, _snap):
            if fail_stage == "prepare_wait_prerequisites":
                raise exc
            return ready_snap, []

        def _fake_act(*_a, **_kw):
            if fail_stage == "act":
                raise exc
            return {"code": "OK"}

        args = startup.argparse.Namespace(
            tag="GER",
            advance_hours=1,
            leave_running=True,  # Must NOT leave unaccepted/failed process running
            hidden_desktop=True,
            nosound=True,
        )
        report_root = self.root / f"test/reports_exc_{fail_stage}"
        with (
            patch.multiple(
                startup,
                REPORT_ROOT=report_root,
                copy_private_host=lambda *_a, **_kw: {},
                launch_private_game=lambda *_a, **_kw: owned_proc,
                observe=_fake_observe,
                prepare_wait_prerequisites=_fake_prep,
                act=_fake_act,
            ),
            redirect_stdout(io.StringIO()),
        ):
            with self.assertRaises(type(exc)):
                startup.main(args)

        self.assertEqual(bystander_terminated, [])
        self.assertEqual(fake.terminated, [(fake.proc_handle, 0)])
        self.assertEqual(fake.closed_handles, [fake.thread_handle, fake.proc_handle])
        self.assertEqual(fake.closed_desktops, [fake.desktop_handle])
        self.assertIsNone(owned_proc.handle)
        self.assertIsNone(owned_proc.desktop)
        self.assertIsNotNone(bystander_proc.pid)

    def test_startup_cleanup_on_first_observe_keyboard_interrupt(self):
        self._run_startup_exception_injection("observe", KeyboardInterrupt("ctrl-c-observe"))

    def test_startup_cleanup_on_prepare_wait_prerequisites_exception(self):
        self._run_startup_exception_injection("prepare_wait_prerequisites", RuntimeError("prep_boom"))

    def test_startup_cleanup_on_act_wait_keyboard_interrupt(self):
        self._run_startup_exception_injection("act", KeyboardInterrupt("ctrl-c-act"))


class HiddenGameCtypesTests(unittest.TestCase):
    def test_no_pywin32_dependency(self):
        source = Path(pgp.__file__).read_text(encoding="utf-8")
        for mod in ("win32process", "win32event", "win32api"):
            self.assertNotIn(mod, source)

    def test_hidden_game_ctypes_startup_env_and_idempotent_lifecycle(self):
        fake = _FakeWin32Env()
        # poll() -> wait(0.05) [poll + wait] -> terminate() [poll] -> wait(1.0) [poll + wait + poll]
        fake.wait_results = [
            pgp.WAIT_TIMEOUT,
            pgp.WAIT_TIMEOUT,
            pgp.WAIT_TIMEOUT,
            pgp.WAIT_TIMEOUT,
            pgp.WAIT_TIMEOUT,
            pgp.WAIT_OBJECT_0,
            pgp.WAIT_OBJECT_0,
        ]
        fake.exit_code = 7

        with patch.object(pgp.ctypes, "WinDLL", side_effect=fake.windll):
            proc = pgp.launch_private_game(
                ["game/hoi4.exe", "-nolauncher"],
                Path("game"),
                {"z_var": "2", "A_VAR": "1", "b_var": "3"},
                hidden_desktop=True,
                nosound=True,
            )

        self.assertIsInstance(proc, pgp.HiddenGame)
        self.assertEqual(proc.pid, 4321)
        self.assertTrue(proc.desktop_name.startswith("HOI4Private_"))

        cp = fake.create_process_args
        self.assertEqual(cp["app"], "game/hoi4.exe")
        self.assertIn("-nosound", cp["cmdline"])
        self.assertEqual(cp["cb"], ctypes.sizeof(pgp.STARTUPINFOW))
        self.assertEqual(cp["lpDesktop"], f"WinSta0\\{proc.desktop_name}")
        self.assertEqual(cp["dwFlags"], pgp.STARTF_USESHOWWINDOW)
        self.assertEqual(cp["wShowWindow"], pgp.SW_HIDE)
        self.assertEqual(cp["flags"], pgp.CREATE_UNICODE_ENVIRONMENT)
        self.assertEqual(cp["flags"] & 0x08000000, 0)  # no CREATE_NO_WINDOW
        self.assertEqual(cp["env_bytes"].decode("utf-16-le"), "A_VAR=1\0b_var=3\0z_var=2\0\0")
        self.assertEqual(fake.closed_handles, [fake.thread_handle])

        self.assertIsNone(proc.poll())
        with self.assertRaises(subprocess.TimeoutExpired):
            proc.wait(timeout=0.05)

        proc.terminate()
        self.assertEqual(fake.terminated, [(fake.proc_handle, 0)])

        self.assertEqual(proc.wait(timeout=1.0), 7)
        # Idempotent subsequent poll / wait / terminate must not touch closed handles.
        self.assertEqual(proc.poll(), 7)
        self.assertEqual(proc.wait(timeout=1.0), 7)
        proc.terminate()
        self.assertEqual(fake.closed_handles, [fake.thread_handle, fake.proc_handle])
        self.assertEqual(fake.closed_desktops, [fake.desktop_handle])
        self.assertEqual(len(fake.terminated), 1)

    def test_hidden_game_cleans_desktop_on_create_process_failure(self):
        fake = _FakeWin32Env(create_process_ok=False)
        with patch.object(pgp.ctypes, "WinDLL", side_effect=fake.windll):
            with self.assertRaises(OSError):
                pgp.HiddenGame(["game/hoi4.exe"], Path("game"), {"A": "1"})
        self.assertEqual(fake.closed_desktops, [fake.desktop_handle])
        self.assertEqual(fake.closed_handles, [])

    def test_hidden_game_create_desktop_failure_does_not_close_or_launch(self):
        fake = _FakeWin32Env(create_desktop_ok=False)
        with patch.object(pgp.ctypes, "WinDLL", side_effect=fake.windll):
            with self.assertRaises(OSError):
                pgp.HiddenGame(["game/hoi4.exe"], Path("game"), {"A": "1"})
        self.assertEqual(fake.closed_desktops, [])
        self.assertIsNone(fake.create_process_args)

    def test_hidden_game_non_bmp_unicode_env_block_double_nul_terminated(self):
        env = {"EMOJI": "😀", "A_FIRST": "ok"}
        buf = pgp._build_unicode_environment_block(env)
        raw = bytes(buf)
        self.assertTrue(raw.endswith(b"\x00\x00\x00\x00"))
        self.assertEqual(raw.decode("utf-16-le"), "A_FIRST=ok\0EMOJI=😀\0\0")

        fake = _FakeWin32Env()
        with patch.object(pgp.ctypes, "WinDLL", side_effect=fake.windll):
            pgp.HiddenGame(["game/hoi4.exe"], Path("game"), env)
        env_bytes = fake.create_process_args["env_bytes"]
        self.assertTrue(env_bytes.endswith(b"\x00\x00\x00\x00"))
        self.assertEqual(env_bytes.decode("utf-16-le"), "A_FIRST=ok\0EMOJI=😀\0\0")


class McpHiddenDesktopWiringTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp_root = Path(tmp.name)

    def test_launch_test_game_forwards_hidden_desktop_and_nosound(self):
        seen = {}
        closed = []

        class _SessionStub:
            def __init__(self, host, pid, output, **_kw):
                self.host = Path(host)
                self.pid = pid
                self.output = Path(output)
                self.deadline = None
                self.state = {
                    "snapshot": {
                        "session": {"id": "555-0000000000000001"},
                        "world": {"incarnation": 1},
                        "mode": "singleplayer",
                        "time": {"paused": True},
                        "action_revision": 1,
                        "state": {
                            "date": {"raw": 100, "year": 1936, "month": 1, "day": 1, "hour": 12},
                            "player_country": {"id": 1, "tag": "GER"},
                        },
                        "capabilities": {"actions": {"available": True, "allowed": ["time.wait"]}},
                    },
                }
                self.record = {"limits": {}, "actions": 0, "charged_hours": 0, "steps": []}

            def finish(self, reason):
                return {"reason": reason, "paused_confirmed": True, "actions": 0}

        def stage_fn(paths, **kw):
            seen["stage_paths"] = dict(paths)

        def launch_fn(paths, tag):
            seen["launch_paths"] = dict(paths)
            seen["tag"] = tag
            return type("Proc", (), {"pid": 9001})()

        rt = mcp_server.Hoi4McpRuntime(
            session_cls=_SessionStub,
            existing_pids_fn=lambda: [],
            stage_host_fn=stage_fn,
            launch_fn=launch_fn,
            wait_ready_fn=lambda proc, timeout=120.0: {"capabilities": {"actions": {"available": True}}},
            close_proc_fn=lambda proc: (closed.append(proc.pid) or True),
        )
        run_dir = self.tmp_root / "test/reports/hidden_wiring"
        with patch.multiple(mcp_server, ROOT=self.tmp_root), patch.multiple(mcp_server.watch_llm_play, ROOT=self.tmp_root):
            rep = mcp_server.handle_rpc_request(rt, {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": "hoi4_launch_test_game",
                    "arguments": {
                        "run_dir": str(run_dir),
                        "tag": "GER",
                        "hidden_desktop": True,
                        "nosound": True,
                    },
                },
            })
        self.assertNotIn("error", rep)
        self.assertFalse(rep["result"].get("isError", False))
        self.assertTrue(seen["stage_paths"]["nosound"])
        self.assertTrue(seen["stage_paths"]["hidden_desktop"])
        self.assertTrue(seen["launch_paths"]["nosound"])
        self.assertTrue(seen["launch_paths"]["hidden_desktop"])
        fin = rt.finish_session(reason="TEST_DONE", close_game=True)
        self.assertTrue(fin["game_closed"])
        self.assertIsNone(rt.spawned_proc)
        self.assertEqual(closed, [9001])

    def test_launch_test_game_closes_hidden_process_on_failure(self):
        fake = _FakeWin32Env()
        # Alive during terminate() [poll], alive during wait().poll(), then exited during wait()
        fake.wait_results = [pgp.WAIT_TIMEOUT, pgp.WAIT_TIMEOUT, pgp.WAIT_OBJECT_0]

        with patch.object(pgp.ctypes, "WinDLL", side_effect=fake.windll):
            hidden_proc = pgp.HiddenGame(["game/hoi4.exe"], Path("game"), {"A": "1"})

        class _FailingSession:
            def __init__(self, *_a, **_kw):
                raise RuntimeError("ATTACH_FAILED")

        for fail_mode in ("wait_ready", "attach"):
            with self.subTest(fail_mode=fail_mode):
                fake_inner = _FakeWin32Env()
                fake_inner.wait_results = [pgp.WAIT_TIMEOUT, pgp.WAIT_TIMEOUT, pgp.WAIT_OBJECT_0]
                with patch.object(pgp.ctypes, "WinDLL", side_effect=fake_inner.windll):
                    proc_obj = pgp.HiddenGame(["game/hoi4.exe"], Path("game"), {"A": "1"})

                def _wait_ready(proc, timeout=120.0):
                    if fail_mode == "wait_ready":
                        raise TimeoutError("READY_TIMEOUT")
                    return {"capabilities": {"actions": {"available": True}}}

                rt = mcp_server.Hoi4McpRuntime(
                    session_cls=_FailingSession,
                    existing_pids_fn=lambda: [],
                    stage_host_fn=lambda paths, **kw: None,
                    launch_fn=lambda paths, tag: proc_obj,
                    wait_ready_fn=_wait_ready,
                )
                run_dir = self.tmp_root / f"test/reports/fail_{fail_mode}"
                with patch.multiple(mcp_server, ROOT=self.tmp_root), patch.multiple(mcp_server.watch_llm_play, ROOT=self.tmp_root):
                    with self.assertRaises((TimeoutError, RuntimeError)):
                        rt.launch_test_game(str(run_dir), hidden_desktop=True, nosound=True)
                self.assertIsNone(rt.spawned_proc)
                self.assertIsNone(rt.session)
                self.assertEqual(fake_inner.terminated, [(fake_inner.proc_handle, 0)])
                self.assertEqual(fake_inner.closed_handles, [fake_inner.thread_handle, fake_inner.proc_handle])
                self.assertEqual(fake_inner.closed_desktops, [fake_inner.desktop_handle])

        # Also verify direct _close_private_process on HiddenGame
        self.assertTrue(mcp_server.Hoi4McpRuntime._close_private_process(hidden_proc))
        self.assertEqual(fake.terminated, [(fake.proc_handle, 0)])
        self.assertEqual(fake.closed_handles, [fake.thread_handle, fake.proc_handle])
        self.assertEqual(fake.closed_desktops, [fake.desktop_handle])

    def test_finish_session_when_host_gone_closes_hidden_game_handles(self):
        fake = _FakeWin32Env()
        fake.wait_results = [pgp.WAIT_OBJECT_0]
        with patch.object(pgp.ctypes, "WinDLL", side_effect=fake.windll):
            hidden_proc = pgp.HiddenGame(["game/hoi4.exe"], Path("game"), {"A": "1"})

        rt = mcp_server.Hoi4McpRuntime(existing_pids_fn=lambda: [])
        rt.session = type("StubSession", (), {"record": {"actions": 0}, "persist": lambda self: None})()
        rt.pid = 4321
        rt._pid_ctime = 123456
        rt.spawned_proc = hidden_proc
        with patch.object(mcp_server, "_process_creation_time", return_value=None):
            res = rt.finish_session(reason="HOST_GONE", close_game=True)
        self.assertTrue(res["summary"]["host_already_exited"])
        self.assertIsNone(rt.spawned_proc)
        self.assertEqual(fake.closed_handles, [fake.thread_handle, fake.proc_handle])
        self.assertEqual(fake.closed_desktops, [fake.desktop_handle])

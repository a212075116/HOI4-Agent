"""Isolated test-host launcher (fast-sim & optional fixture console side-channel).

Strictly for isolated test suites under `test/reports/` — NEVER used by normal
MCP gameplay (`mcp_server.py`) or deployed to real user HOI4 installations.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
REPORT_ROOT = ROOT / "test" / "reports"
BUILD_DIR = ROOT / "build" / "Release"

from observe import observe
from prepare_test_host import stage_host
from private_game_process import launch_private_game

MIN_GRAPHICS_SETTINGS = """gui={ language="l_english" }
graphics={
\tsize={ x=640 y=480 }
\tfullScreen=no
\tborderless=no
\trefreshRate=60
\tvsync=no
\tmultisampling=0
\tshadows=no
\tdraw_terrain=no
\tdraw_water=no
\tdraw_borders=no
\tdraw_trees=no
\tdraw_rivers=no
\tdraw_postfx=no
\tdraw_sky=no
\tdraw_bloom=no
\tdraw_tooltips=no
\tdraw_hires_terrain=no
\tdraw_citysprawl=no
\tdraw_shadows=no
\tdraw_weather=no
\tdraw_3d_units=no
\tdraw_buildings=no
\twater_reflections=no
}
sound_fx_volume=0.000000
music_volume=0.000000
master_volume=0.000000
ambient_volume=0.000000
voice_volume=0.000000
dev_master_volume=0.000000
ui_volume=0.000000
"""


def _resolve_game_dir(game_dir: Path | str | None = None) -> Path:
    if game_dir:
        return Path(game_dir).resolve()
    env = os.environ.get("HOI4_GAME_DIR", "").strip()
    if env:
        return Path(env).resolve()
    return ROOT.parent.resolve()


def detect_hoi4_version(game_dir: Path | str | None = None) -> str:
    """Detect the installed HOI4 build version label from hoi4.exe SHA-256."""
    exe = _resolve_game_dir(game_dir) / "hoi4.exe"
    if not exe.is_file():
        return "1.20.2.0"
    try:
        h = hashlib.sha256()
        with exe.open("rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        digest = h.hexdigest().lower()
    except OSError:
        return "1.20.2.0"
    known = {
        "AGENT_VERSION_1202": "1.20.2.0",
        "AGENT_VERSION_1201": "1.20.1.0",
        "AGENT_VERSION_1194": "1.19.4.2",
        "AGENT_VERSION_OLD": "1.19.3",
    }
    hdr = ROOT / "src" / "plugin" / "adapter" / "agent_version.h"
    if hdr.is_file():
        txt = hdr.read_text(encoding="ascii", errors="ignore")
        for macro, ver in known.items():
            m = re.search(rf'#define\s+{macro}\s+"([0-9a-fA-F]{{64}})"', txt)
            if m and m.group(1).lower() == digest:
                return ver
    return f"unknown({digest[:12]})"


class IsolatedTestHost:
    """Context-managed isolated HOI4 1.20.x test process under `test/reports/`."""

    def __init__(
        self,
        name: str,
        *,
        tag: str = "GER",
        game_dir: Path | str | None = None,
        fast_sim: bool = True,
        no_render: bool = True,
        fixture_console: bool = False,
        hidden_desktop: bool = True,
        start_save: Path | str | None = None,
        mod_descriptors: list[str] | None = None,
        extra_args: list[str] | None = None,
        timeout_s: float = 150.0,
        keep_dir: bool = False,
    ):
        self.name = name
        self.tag = tag
        self.game_dir = _resolve_game_dir(game_dir)
        self.fast_sim = bool(fast_sim)
        self.no_render = bool(no_render or fast_sim)
        self.fixture_console = bool(fixture_console)
        self.hidden_desktop = bool(hidden_desktop)
        self.start_save = Path(start_save).resolve() if start_save else None
        self.mod_descriptors = list(mod_descriptors or [])
        self.extra_args = list(extra_args or [])
        self.timeout_s = float(timeout_s)
        self.keep_dir = bool(keep_dir)

        stamp = f"{int(time.time())}_{uuid.uuid4().hex[:6]}"
        self.report_dir = REPORT_ROOT / f"iso_{name}_{stamp}"
        self.host_dir = self.report_dir / "host"
        self.user_dir = self.report_dir / "userdata"
        self.proc = None
        self.pid: int | None = None
        self.boot_s: float = 0.0
        self.initial_snapshot: dict | None = None
        self.profile_status: str = ""
        self._fixture_seq = 0

    def _read_adapter_log_summary(self) -> tuple[str, list[str]]:
        log_path = self.host_dir / "hoi4mcpagent_function_log.log"
        prof = ""
        unavail: list[str] = []
        if not log_path.is_file():
            return prof, unavail
        try:
            for line in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
                if "adapter.version_profile" in line:
                    prof = line.strip()
                if "[function:unavailable]" in line and "GROUP_NOT_APPROVED" not in line:
                    unavail.append(line.strip())
        except OSError:
            pass
        return prof, unavail

    def start(self) -> dict:
        stage_host(
            self.host_dir,
            self.user_dir,
            self.game_dir,
            root=ROOT,
            reports_root=REPORT_ROOT,
            build_dir=BUILD_DIR,
            carrier_build=True,
            nosound=True,
        )
        if self.no_render:
            (self.user_dir / "settings.txt").write_text(MIN_GRAPHICS_SETTINGS, encoding="ascii")
        cmd = [
            str(self.host_dir / "hoi4.exe"),
            "-gdpr-compliant",
            "-nolauncher",
            "-no-plugin-console",
            "-nofilewatcher",
            "-assertsdialog=no",
            "-disableoutdatedmodwarning",
        ]
        if self.no_render:
            cmd.append("-debug_smooth=no")
        if self.start_save is not None:
            dst_save = self.user_dir / "save games" / self.start_save.name
            shutil.copy2(self.start_save, dst_save)
            cmd.append(f"-start_save={self.start_save.stem}")
        else:
            cmd.append(f"-start_tag={self.tag}")
        for mod_desc in self.mod_descriptors:
            cmd.append(f"-mod={mod_desc}")
        cmd.extend(self.extra_args)

        env = os.environ.copy()
        env.update({
            "HOI4_AGENT_BRIDGE_READONLY": "1",
            "HOI4_AGENT_BRIDGE_ACTION_ROOT": str(ROOT),
            "HOI4_AGENT_BRIDGE_DIAGNOSTIC_ROOT": str(self.report_dir),
            "SteamAppId": "394360",
            "SteamGameId": "394360",
        })
        if self.fast_sim:
            env["HOI4_AGENT_TEST_FASTSIM"] = "1"
        if self.no_render:
            env["HOI4_AGENT_TEST_NORENDER"] = "1"
        if self.fixture_console:
            env["HOI4_AGENT_TEST_FIXTURE_CONSOLE"] = "1"

        t0 = time.monotonic()
        self.proc = launch_private_game(cmd, self.host_dir, env, hidden_desktop=self.hidden_desktop, nosound=True)
        self.pid = self.proc.pid
        snap = None
        ready_blocked_since: float | None = None
        last_snap: dict | None = None
        while time.monotonic() - t0 < self.timeout_s:
            if self.proc.poll() is not None:
                raise RuntimeError(f"ISOLATED_HOST_EXITED_EARLY:{self.name}:rc={self.proc.returncode}")
            try:
                s = observe(self.pid)
                last_snap = s
                caps = s.get("capabilities") or {}
                act_ok = bool((caps.get("actions") or {}).get("available"))
                tc_ok = bool((caps.get("time_control") or {}).get("available"))
                if (
                    s.get("status") == "READY"
                    and s.get("world")
                    and act_ok
                    and tc_ok
                    and (s.get("time") or {}).get("paused") is True
                ):
                    snap = s
                    break
                if s.get("status") == "READY" and s.get("world") and not (act_ok and tc_ok):
                    now_m = time.monotonic()
                    if ready_blocked_since is None:
                        ready_blocked_since = now_m
                    elif now_m - ready_blocked_since >= 5.0:
                        self.boot_s = round(now_m - t0, 2)
                        prof_line, unavail = self._read_adapter_log_summary()
                        tc_reason = (caps.get("time_control") or {}).get("reason")
                        act_reason = (caps.get("actions") or {}).get("reason")
                        self.close()
                        raise RuntimeError(
                            f"ISOLATED_HOST_FAIL_FAST_ACTIONS_BLOCKED:{self.name}:{self.boot_s}s:"
                            f"time={tc_reason}:actions={act_reason}:profile={prof_line}:unavail={unavail[:5]}"
                        )
                else:
                    ready_blocked_since = None
            except RuntimeError:
                raise
            except Exception:
                pass
            time.sleep(0.25)
        self.boot_s = round(time.monotonic() - t0, 2)
        if snap is None:
            prof_line, unavail = self._read_adapter_log_summary()
            self.close()
            raise TimeoutError(
                f"ISOLATED_HOST_BOOT_TIMEOUT:{self.name}:{self.timeout_s}s:"
                f"last_status={(last_snap or {}).get('status')}:profile={prof_line}:unavail={unavail[:5]}"
            )
        self.profile_status, _ = self._read_adapter_log_summary()
        self.initial_snapshot = snap
        return snap

    def run_console_fixture(self, cmd_name: str, *args: str | int, timeout_s: float = 15.0) -> dict:
        """Invoke a native console command strictly on this isolated test fixture host."""
        if not self.fixture_console:
            raise RuntimeError("FIXTURE_CONSOLE_NOT_ENABLED_FOR_THIS_HOST")
        if self.pid is None or self.proc is None or self.proc.poll() is not None:
            raise RuntimeError("ISOLATED_HOST_NOT_RUNNING")
        if not cmd_name or "|" in cmd_name or "\n" in cmd_name or "\r" in cmd_name:
            raise ValueError(f"INVALID_FIXTURE_CMD:{cmd_name!r}")
        str_args = [str(a) for a in args]
        for a in str_args:
            if "|" in a or "\n" in a or "\r" in a:
                raise ValueError(f"INVALID_FIXTURE_ARG:{a!r}")

        self._fixture_seq += 1
        seq = f"{self._fixture_seq}-{uuid.uuid4().hex[:6]}"
        reports_dir = self.host_dir / "reports"
        req_path = reports_dir / f"test-fixture-{self.pid}.request"
        tmp_path = reports_dir / f"test-fixture-{self.pid}.request.tmp"
        resp_path = reports_dir / f"test-fixture-{self.pid}.response"
        if resp_path.exists():
            try:
                resp_path.unlink()
            except OSError:
                pass
        payload = "|".join([seq, cmd_name, *str_args])
        tmp_path.write_text(payload, encoding="ascii")
        os.replace(tmp_path, req_path)

        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(f"ISOLATED_HOST_CRASHED_ON_FIXTURE:{cmd_name}")
            if resp_path.is_file():
                try:
                    raw = resp_path.read_text(encoding="utf-8", errors="replace")
                    data = json.loads(raw)
                    if data.get("seq") == seq:
                        try:
                            resp_path.unlink()
                        except OSError:
                            pass
                        return data
                except (OSError, json.JSONDecodeError):
                    pass
            time.sleep(0.02)
        raise TimeoutError(f"FIXTURE_CONSOLE_TIMEOUT:{cmd_name}:{timeout_s}s")

    def close(self) -> None:
        if self.proc is not None:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=10)
            except Exception:
                pass
            self.proc = None
        if not self.keep_dir and self.report_dir.exists():
            time.sleep(0.5)
            shutil.rmtree(self.report_dir, ignore_errors=True)

    def __enter__(self) -> "IsolatedTestHost":
        self.start()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

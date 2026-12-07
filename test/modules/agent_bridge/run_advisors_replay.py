"""Replay the real C request layer with mock engine appointments, never game ABI."""
import argparse
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[3]
p = argparse.ArgumentParser()
p.add_argument("--source-root", type=Path, default=ROOT)
p.add_argument("--output", type=Path, required=True)
a = p.parse_args()
out = a.output.resolve()
if out.exists() or not out.is_relative_to(ROOT / "test/reports"):
    raise SystemExit("FRESH_PRIVATE_REPORT_REQUIRED")
out.mkdir(parents=True)
text = (ROOT / "test/modules/agent_bridge/observation_fixture.c").read_text(encoding="ascii")
text = text.replace('"../../../src/', '"' + (a.source_root.resolve() / "src").as_posix() + '/')
header = a.source_root.resolve() / "src/plugin/agent_bridge/observation.h"
if not header.is_file() or "#define AO_ADVISORS " not in header.read_text(encoding="ascii"):
    text = '#include <stdio.h>\nint main(void){puts("ADVISORS_UNAVAILABLE fixture_only=1");return 1;}\n'
(out / "fixture.c").write_text(text, encoding="ascii")


def run(command):
    x = subprocess.run(command, cwd=out, capture_output=True, timeout=180)
    return dict(command=command, exit=x.returncode, stdout=x.stdout.decode("utf-8", "replace"), stderr=x.stderr.decode("utf-8", "replace"))


vc = "C:/Program Files/Microsoft Visual Studio/2022/Community/VC/Auxiliary/Build/vcvars64.bat"
build = run('cmd /d /s /c "' + f'"{vc}" >nul && cl /nologo /TC /O2 fixture.c /Fe:fixture.exe /Fo:fixture.obj /link advapi32.lib' + '"')
result = run([str(out / "fixture.exe"), "--advisors"]) if build["exit"] == 0 else build
(out / "result.json").write_text(json.dumps(dict(build=build, result=result), indent=2), encoding="utf-8")
print(json.dumps(result))
raise SystemExit(result["exit"])

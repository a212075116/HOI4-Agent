"""Actual fixed-point helper source replay; not native ABI or game acceptance."""
import argparse
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[3]
p = argparse.ArgumentParser()
p.add_argument("--source-root", type=Path, default=ROOT)
p.add_argument("--output", type=Path, required=True)
a = p.parse_args()
source, out = a.source_root.resolve(), a.output.resolve()
if out.exists() or not out.is_relative_to(ROOT / "test/reports"):
    raise SystemExit("FRESH_PRIVATE_OUTPUT_REQUIRED")
out.mkdir(parents=True)
text = (ROOT / "test/modules/agent_bridge/full_unit_fixture.cpp").read_text(encoding="ascii")
text = text.replace('"../../../src/', '"' + (source / "src").as_posix() + '/')
if (source / 'src/plugin/agent_bridge/action_protocol.h').is_file() and 'AA_UNIT_VERSION' in (source / 'src/plugin/agent_bridge/action_protocol.h').read_text(encoding='ascii'):
    text = "#define FULL_UNIT_SOURCE_AVAILABLE\n" + text
(out / "fixture.cpp").write_text(text, encoding="ascii")


def run(command):
    result = subprocess.run(command, cwd=out, capture_output=True, timeout=180)
    return dict(command=command, exit=result.returncode,
                stdout=result.stdout.decode("utf-8", "replace"),
                stderr=result.stderr.decode("utf-8", "replace"))


vc = "C:/Program Files/Microsoft Visual Studio/2022/Community/VC/Auxiliary/Build/vcvars64.bat"
build = run('cmd /d /s /c "' + f'"{vc}" >nul && cl /nologo /EHsc /std:c++17 /O2 fixture.cpp /Fe:fixture.exe /Fo:fixture.obj' + '"')
result = run([str(out / "fixture.exe")]) if build["exit"] == 0 else build
(out / "result.json").write_text(json.dumps(dict(build=build, result=result), indent=2), encoding="utf-8")
print(json.dumps(result))
raise SystemExit(result["exit"])

import argparse
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[3]
parser = argparse.ArgumentParser(description="Synthetic native load-boundary replay; not live reload acceptance")
parser.add_argument("--source-root", type=Path, default=ROOT)
parser.add_argument("--output", type=Path, required=True)
parser.add_argument("--scenario", choices=("load", "destroy", "typed-time", "research", "construction", "production", "focus", "military", "movement", "neighbors", "inventory", "campaign-save", "campaign-load", "ordinary-move", "cancel"), default="load")
args = parser.parse_args()
root, output = args.source_root.resolve(), args.output.resolve()
output.mkdir(parents=True, exist_ok=True)
source = (ROOT / "test/modules/agent_bridge/observation_fixture.c").read_text(encoding="ascii")
source = "\n".join(line for line in source.splitlines() if "native-hour-one-based" not in line) + "\n"
source = source.replace('"../../../src/', '"' + (root / "src").as_posix() + '/')
(output / "fixture.c").write_text(source, encoding="ascii")
vc = "C:/Program Files/Microsoft Visual Studio/2022/Community/VC/Auxiliary/Build/vcvars64.bat"
command = 'cmd /d /s /c "' + f'"{vc}" >nul && cl /nologo /TC /O2 fixture.c /Fe:fixture.exe /Fo:fixture.obj /link advapi32.lib' + '"'
def run(command):
    result = subprocess.run(command, cwd=output, capture_output=True, timeout=120)
    return dict(command=command, cwd=str(output), exit=result.returncode,
                stdout=result.stdout.decode("utf-8", "replace"), stderr=result.stderr.decode("utf-8", "replace"))
build = run(command)
result = run([str(output / "fixture.exe"), "--cancel" if args.scenario=="cancel" else "--ordinary-move" if args.scenario=="ordinary-move" else "--campaign-load" if args.scenario=="campaign-load" else "--campaign-save" if args.scenario=="campaign-save" else "--inventory" if args.scenario=="inventory" else "--neighbors" if args.scenario=="neighbors" else "--movement" if args.scenario=="movement" else "--military" if args.scenario=="military" else "--focus" if args.scenario=="focus" else "--production" if args.scenario=="production" else "--construction" if args.scenario=="construction" else "--research" if args.scenario=="research" else "--typed-time" if args.scenario=="typed-time" else "--" + args.scenario + "-boundary"]) if not build["exit"] else build
(output / "result.json").write_text(json.dumps(dict(build=build, result=result, scope="Synthetic handler and state, actual observation source; no game code executed"), indent=2), encoding="utf-8")
print(json.dumps(result, indent=2))
raise SystemExit(result["exit"])

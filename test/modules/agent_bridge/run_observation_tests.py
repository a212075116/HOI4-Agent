import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
parser = argparse.ArgumentParser()
parser.add_argument("--output", type=Path, default=ROOT / "test/reports/observation")
args = parser.parse_args()
output = args.output.resolve()
output.mkdir(parents=True, exist_ok=True)
vc = "C:/Program Files/Microsoft Visual Studio/2022/Community/VC/Auxiliary/Build/vcvars64.bat"
command = 'cmd /d /s /c "' + f'"{vc}" >nul && cl /nologo /W4 /TC /O2 "{ROOT / "test/modules/agent_bridge/observation_fixture.c"}" /Fe:observation_fixture.exe /Fo:observation_fixture.obj /link advapi32.lib' + '"'


def run(command):
    result = subprocess.run(command, cwd=output, capture_output=True, timeout=120)
    return dict(command=command, cwd=str(output), exit=result.returncode,
                stdout=result.stdout.decode("utf-8", "replace"), stderr=result.stderr.decode("utf-8", "replace"))


ledger = {"build": run(command), "runs": [], "scope": "Synthetic C publisher and real local IPC only; no game launch, commands, visual input or deployment"}
if ledger["build"]["exit"] == 0:
    for arguments in ([], ["--disabled"]):
        ledger["runs"].append(run([str(output / "observation_fixture.exe")] + arguments))
    ledger["runs"].append(run([sys.executable, str(ROOT / "test/modules/agent_bridge/test_observation.py"), "--fixture", str(output / "observation_fixture.exe")]))
(output / "result.json").write_text(json.dumps(ledger, indent=2), encoding="utf-8")
for entry in [ledger["build"]] + ledger["runs"]:
    print("EXIT", entry["exit"])
    print(entry["stdout"], end="")
    print(entry["stderr"], end="")
raise SystemExit(ledger["build"]["exit"] or int(any(entry["exit"] for entry in ledger["runs"])))

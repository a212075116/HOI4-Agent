import argparse
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[3]
parser = argparse.ArgumentParser()
parser.add_argument("--image", type=Path, required=True)
parser.add_argument("--output", type=Path, required=True)
args = parser.parse_args()
image, output = args.image.resolve(), args.output.resolve()
sha = hashlib.sha256(image.read_bytes()).hexdigest()
if sha != "7dc947be34970da1e1c787bcddbe7f62b610ff258aebf8f06aa8b348f3a031d5":
    raise SystemExit("CURRENT_IMAGE_EXPECTATION_FIXTURE_ONLY")
output.mkdir(parents=True, exist_ok=True)
vc = "C:/Program Files/Microsoft Visual Studio/2022/Community/VC/Auxiliary/Build/vcvars64.bat"
profile = ROOT / "bindings" / (sha + ".symbols")
records = []


def run(command):
    result = subprocess.run(command, cwd=output, capture_output=True, timeout=120)
    row = dict(command=command, cwd=str(output), exit=result.returncode,
               stdout=result.stdout.decode("utf-8", "replace"), stderr=result.stderr.decode("utf-8", "replace"))
    records.append(row)
    print(row["stdout"], end="")
    print(row["stderr"], end="")
    return result.returncode


failed = 0
for source, name in ((ROOT / "test/modules/agent_bridge/player_country_fixture.cpp", "country"), (ROOT / "test/modules/adapter/native_symbols_fixture.cpp", "symbols")):
    command = 'cmd /d /s /c "' + f'"{vc}" >nul && cl /nologo /EHsc /std:c++17 /O2 "{source}" /Fe:{name}.exe /Fo:{name}.obj /link bcrypt.lib shell32.lib' + '"'
    code = run(command)
    if not code:
        command = [str(output / (name + ".exe")), str(image), str(profile)]
        if name == "country":
            command.append(str(output))
        code = run(command)
    failed = failed or code
(output / "result.json").write_text(json.dumps({"records": records, "exit": failed, "scope": "Actual adapter + mapped current PE + synthetic state; never executes game code"}, indent=2), encoding="utf-8")
raise SystemExit(failed)

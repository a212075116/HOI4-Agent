"""Actual eligibility and wire-shape replay; not game/ABI acceptance."""
import argparse,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
p=argparse.ArgumentParser();p.add_argument('--source-root',type=Path,default=ROOT);p.add_argument('--output',type=Path,required=True);a=p.parse_args();out=a.output.resolve()
if out.exists() or not out.is_relative_to(ROOT/'test/reports'):raise SystemExit('FRESH_PRIVATE_OUTPUT_REQUIRED')
out.mkdir(parents=True);source=a.source_root/'src/plugin/adapter/air_mission_binding.inc'
if source.exists():
 s=source.read_text(encoding='ascii');body=(a.source_root/'src/plugin/adapter/air_binding.inc').read_text(encoding='ascii').split('struct AirWingRow',1)[1].split('bool AirBindings()',1)[0];fn=s.split('bool AirMissionEligible(',1)[1].split('bool AirMissionLegal(',1)[0]
 text='#include <stdint.h>\n#include <stdio.h>\n#include "'+(a.source_root/'src/plugin/agent_bridge/action_protocol.h').as_posix()+'"\nstruct AirWingRow'+body+'bool AirMissionEligible('+fn+(ROOT/'test/modules/agent_bridge/air_mission_fixture.cpp').read_text(encoding='ascii')
else:text='#include <stdio.h>\nint main(){puts("AIR_MISSIONS_UNAVAILABLE");return 1;}\n'
(out/'fixture.cpp').write_text(text,encoding='ascii')
def run(cmd):
 p=subprocess.run(cmd,cwd=out,capture_output=True,timeout=180);return dict(command=cmd,exit=p.returncode,stdout=p.stdout.decode('utf-8','replace'),stderr=p.stderr.decode('utf-8','replace'))
vc='C:/Program Files/Microsoft Visual Studio/2022/Community/VC/Auxiliary/Build/vcvars64.bat';build=run('cmd /d /s /c "'+f'"{vc}" >nul && cl /nologo /EHsc /std:c++17 /O2 fixture.cpp /Fe:fixture.exe /Fo:fixture.obj'+'"');result=run([str(out/'fixture.exe')])if build['exit']==0 else build
(out/'result.json').write_text(json.dumps(dict(build=build,result=result),indent=2),encoding='utf-8');print(json.dumps(result));raise SystemExit(result['exit'])

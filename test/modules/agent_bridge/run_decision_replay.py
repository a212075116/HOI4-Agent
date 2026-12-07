"""Actual native eligibility and protocol replay; not game/ABI evidence."""
import argparse,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
p=argparse.ArgumentParser();p.add_argument('--source-root',type=Path,default=ROOT);p.add_argument('--output',type=Path,required=True);a=p.parse_args();out=a.output.resolve()
if out.exists() or not out.is_relative_to(ROOT/'test/reports'):raise SystemExit('FRESH_PRIVATE_OUTPUT_REQUIRED')
out.mkdir(parents=True);source=a.source_root/'src/plugin/adapter/decision_binding.inc'
if source.exists():
 body=source.read_text(encoding='ascii');normal='bool DecisionNormal('+body.split('bool DecisionNormal(',1)[1].split('void* DecisionCommand(',1)[0]
 record='void DecisionRecord('+body.split('void DecisionRecord(',1)[1].split('int DecisionSelect(',1)[0]
 world='void DecisionSetWorld('+body.split('void DecisionSetWorld(',1)[1].split('void* DecisionObserverTarget(',1)[0]
 selected='int DecisionSelected('+body.split('int DecisionSelected(',1)[1]
 globals=body.split('static bool g_decisionObserverReady',1)[1].split('bool DecisionBindings()',1)[0]
 text='#include <windows.h>\n#include <stdint.h>\n#include <stdio.h>\n#include <string>\nstatic bool g_decisionObserverReady'+globals+normal+world+record+selected+(ROOT/'test/modules/agent_bridge/decision_fixture.cpp').read_text(encoding='ascii')
else:text='#include <stdio.h>\nint main(){puts("DECISIONS_UNAVAILABLE");return 1;}\n'
(out/'fixture.cpp').write_text(text,encoding='ascii')
def run(cmd):
 p=subprocess.run(cmd,cwd=out,capture_output=True,timeout=180);return dict(command=cmd,exit=p.returncode,stdout=p.stdout.decode('utf-8','replace'),stderr=p.stderr.decode('utf-8','replace'))
vc='C:/Program Files/Microsoft Visual Studio/2022/Community/VC/Auxiliary/Build/vcvars64.bat';build=run('cmd /d /s /c "'+f'"{vc}" >nul && cl /nologo /EHsc /std:c++17 /O2 fixture.cpp /Fe:fixture.exe /Fo:fixture.obj'+'"');result=run([str(out/'fixture.exe')])if build['exit']==0 else build
(out/'result.json').write_text(json.dumps(dict(build=build,result=result),indent=2),encoding='utf-8');print(json.dumps(result));raise SystemExit(result['exit'])

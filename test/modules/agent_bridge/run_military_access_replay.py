"""Actual source ledger replay; synthetic events, not original AI/game acceptance."""
import argparse,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
p=argparse.ArgumentParser();p.add_argument('--source-root',type=Path,default=ROOT);p.add_argument('--output',type=Path,required=True);a=p.parse_args();out=a.output.resolve()
if out.exists() or not out.is_relative_to(ROOT/'test/reports'):raise SystemExit('FRESH_PRIVATE_OUTPUT_REQUIRED')
out.mkdir(parents=True);source=a.source_root/'src/plugin/adapter/military_access_binding.inc'
if source.exists():
 s=source.read_text(encoding='ascii');head='static bool g_militaryObserverReady'+s.split('static bool g_militaryObserverReady',1)[1].split('bool MilitaryAccessBasicBindings()',1)[0]
 world='void MilitaryAccessSetWorld('+s.split('void MilitaryAccessSetWorld(',1)[1].split('bool MilitaryAccessEventRead',1)[0]
 record='void MilitaryAccessEventRecord('+s.split('void MilitaryAccessEventRecord(',1)[1].split('void* MilitaryAccessObserverTarget',1)[0]
 text=(ROOT/'test/modules/agent_bridge/military_access_ledger_fixture.cpp').read_text(encoding='ascii').replace('/* ACTUAL_LEDGER */',head+world+record)
else:text='#include <stdio.h>\nint main(){puts("MILITARY_ACCESS_UNAVAILABLE");return 1;}\n'
(out/'fixture.cpp').write_text(text,encoding='ascii')
def run(cmd):
 p=subprocess.run(cmd,cwd=out,capture_output=True,timeout=180);return dict(command=cmd,exit=p.returncode,stdout=p.stdout.decode('utf-8','replace'),stderr=p.stderr.decode('utf-8','replace'))
vc='C:/Program Files/Microsoft Visual Studio/2022/Community/VC/Auxiliary/Build/vcvars64.bat'
build=run('cmd /d /s /c "'+f'"{vc}" >nul && cl /nologo /EHsc /std:c++17 /O2 fixture.cpp /Fe:fixture.exe /Fo:fixture.obj'+'"')
result=run([str(out/'fixture.exe')]) if build['exit']==0 else build
(out/'result.json').write_text(json.dumps(dict(build=build,result=result),indent=2),encoding='utf-8');print(json.dumps(result));raise SystemExit(result['exit'])

"""Replay actual military query bodies with deterministic native-boundary stubs."""
import argparse,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
p=argparse.ArgumentParser();p.add_argument('--source-root',type=Path,default=ROOT);p.add_argument('--output',type=Path,required=True);a=p.parse_args();out=a.output.resolve();source=a.source_root.resolve()
if out.exists() or not out.is_relative_to(ROOT/'test/reports'):raise SystemExit('FRESH_PRIVATE_OUTPUT_REQUIRED')
out.mkdir(parents=True)
m=(source/'src/plugin/adapter/military_binding.inc').read_text(encoding='ascii') if (source/'src/plugin/adapter/military_binding.inc').exists() else ''
e=(source/'src/plugin/adapter/exercise_binding.inc').read_text(encoding='ascii') if (source/'src/plugin/adapter/exercise_binding.inc').exists() else ''
l=(source/'src/plugin/adapter/unit_logistics_binding.inc').read_text(encoding='ascii') if (source/'src/plugin/adapter/unit_logistics_binding.inc').exists() else ''
if not m or not e or not l:
 text='#include <stdio.h>\nint main(){puts("MILITARY_QUERY_BATCH_UNAVAILABLE");return 1;}\n'
else:
 text=(ROOT/'test/modules/agent_bridge/military_batch_fixture.cpp').read_text(encoding='ascii')
 text=text.replace('/* EXERCISE_BODY */','void ExerciseUnitJson('+e.split('void ExerciseUnitJson(',1)[1].split('bool ExerciseSignature(',1)[0])
 text=text.replace('/* LOGISTICS_BODY */','void UnitLogisticsJson('+l.split('void UnitLogisticsJson(',1)[1].split('bool UnitLogisticsSignature(',1)[0])
 start=m.index('bool MilitarySignature');end=m.index('bool MovementBindings();',start)
 text=text.replace('/* SIGNATURE_BODY */',m[start:end]).replace('/* QUERY_BODY */',m[m.index('bool MilitaryJson('):])
(out/'fixture.cpp').write_text(text,encoding='ascii')
vc='C:/Program Files/Microsoft Visual Studio/2022/Community/VC/Auxiliary/Build/vcvars64.bat'
def run(cmd):
 v=subprocess.run(cmd,cwd=out,capture_output=True,timeout=180);return dict(command=cmd,exit=v.returncode,stdout=v.stdout.decode('utf8','replace'),stderr=v.stderr.decode('utf8','replace'))
build=run('cmd /d /s /c "'+f'"{vc}" >nul && cl /nologo /EHsc /std:c++17 /O2 fixture.cpp /Fe:fixture.exe /Fo:fixture.obj'+'"');v=run([str(out/'fixture.exe')]) if build['exit']==0 else build
(out/'result.json').write_text(json.dumps(dict(source_root=str(source),build=build,result=v),indent=2),encoding='utf8');print(json.dumps(v));raise SystemExit(v['exit'])
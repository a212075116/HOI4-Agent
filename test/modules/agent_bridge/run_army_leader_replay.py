"""Actual jump attestation replay; not hourly ABI or gameplay evidence."""
import argparse,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
p=argparse.ArgumentParser();p.add_argument('--source-root',type=Path,default=ROOT);p.add_argument('--output',type=Path,required=True);a=p.parse_args();out=a.output.resolve()
if out.exists() or not out.is_relative_to(ROOT/'test/reports'):raise SystemExit('FRESH_PRIVATE_OUTPUT_REQUIRED')
out.mkdir(parents=True);source=a.source_root/'src/plugin/adapter/army_leader_binding.inc'
body=source.read_text(encoding='ascii') if source.exists() else ''
if 'void* ArmyLeaderCommand(' in body:
 fn='void* ArmyLeaderCommand('+body.split('void* ArmyLeaderCommand(',1)[1].split('static uint64_t g_leaderQuoteWorld',1)[0]
 quote='bool ArmyLeaderQuoteValid('+body.split('bool ArmyLeaderQuoteValid(',1)[1].split('static uint64_t g_leaderExpectedArmy',1)[0]
 fn=fn.replace('g_base+0x1840f30','(BYTE*)Factory').replace('g_base+0x183bb90','(BYTE*)Ctor')
 owned='bool ArmyLeaderSourceOwned('+body.split('bool ArmyLeaderSourceOwned(',1)[1].split('void* ArmyLeaderCommand(',1)[0]
 owned=owned.replace('g_base+0x221f310','(BYTE*)Resolver')
 text=(ROOT/'test/modules/agent_bridge/army_leader_fixture.cpp').read_text(encoding='ascii').replace('/* ACTUAL */',fn+quote+owned)
 text=text.replace('/* PROTOCOL */','#include "'+str(a.source_root/'src/plugin/agent_bridge/action_protocol.h').replace('\\','/')+'"\n')
else:text='#include <stdio.h>\nint main(){puts("ARMY_LEADER_UNAVAILABLE");return 1;}\n'
(out/'fixture.cpp').write_text(text,encoding='ascii')
def run(cmd):
 p=subprocess.run(cmd,cwd=out,capture_output=True,timeout=180);return dict(command=cmd,exit=p.returncode,stdout=p.stdout.decode('utf-8','replace'),stderr=p.stderr.decode('utf-8','replace'))
vc='C:/Program Files/Microsoft Visual Studio/2022/Community/VC/Auxiliary/Build/vcvars64.bat';build=run('cmd /d /s /c "'+f'"{vc}" >nul && cl /nologo /EHsc /std:c++17 /O2 fixture.cpp /Fe:fixture.exe /Fo:fixture.obj'+'"');result=run([str(out/'fixture.exe')])if build['exit']==0 else build
(out/'result.json').write_text(json.dumps(dict(build=build,result=result),indent=2),encoding='utf-8');print(json.dumps(result));raise SystemExit(result['exit'])

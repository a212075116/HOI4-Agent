"""Actual native eligibility and protocol replay; not game/ABI evidence."""
import argparse,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
p=argparse.ArgumentParser();p.add_argument('--source-root',type=Path,default=ROOT);p.add_argument('--output',type=Path,required=True);a=p.parse_args();out=a.output.resolve()
if out.exists() or not out.is_relative_to(ROOT/'test/reports'):raise SystemExit('FRESH_PRIVATE_OUTPUT_REQUIRED')
out.mkdir(parents=True);source=a.source_root/'src/plugin/adapter/navy_binding.inc'
if source.exists() and 'bool NavyHealthBindings()' in source.read_text(encoding='ascii'):
 s=source.read_text(encoding='ascii');first=s.split('ship.strength>=0',1)[1].split(') {',1)[0];second=s.split('if(ship.strengthRatio>=0',1)[1].split('){ship.organizationRatio',1)[0]
 expression='ship.strength>=0'+first+'&&ship.strengthRatio>=0'+second
 for old,new in [('ship.maxStrength','maximum'),('ship.strengthRatio','ratio'),('ship.strength','strength'),('ship.maxOrganization','maxOrg'),('ship.organization','org')]:expression=expression.replace(old,new)
 fn='bool NavyConditionValid(long long strength,long long maximum,long long ratio,long long org,long long maxOrg){return '+expression+';}\n'
 text='#include <stdio.h>\n'+fn+(ROOT/'test/modules/agent_bridge/navy_condition_fixture.cpp').read_text(encoding='ascii')
else:text='#include <stdio.h>\nint main(){puts("NAVY_CONDITION_UNAVAILABLE");return 1;}\n'
(out/'fixture.cpp').write_text(text,encoding='ascii')
def run(cmd):
 p=subprocess.run(cmd,cwd=out,capture_output=True,timeout=180);return dict(command=cmd,exit=p.returncode,stdout=p.stdout.decode('utf-8','replace'),stderr=p.stderr.decode('utf-8','replace'))
vc='C:/Program Files/Microsoft Visual Studio/2022/Community/VC/Auxiliary/Build/vcvars64.bat';build=run('cmd /d /s /c "'+f'"{vc}" >nul && cl /nologo /EHsc /std:c++17 /O2 fixture.cpp /Fe:fixture.exe /Fo:fixture.obj'+'"');result=run([str(out/'fixture.exe')])if build['exit']==0 else build
(out/'result.json').write_text(json.dumps(dict(build=build,result=result),indent=2),encoding='utf-8');print(json.dumps(result));raise SystemExit(result['exit'])

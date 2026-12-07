import argparse,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
p=argparse.ArgumentParser();p.add_argument('--source-root',type=Path,default=ROOT);p.add_argument('--output',type=Path,required=True);a=p.parse_args();source=a.source_root.resolve();out=a.output.resolve()
if not out.is_relative_to(ROOT/'test/reports') or out.exists():raise SystemExit('FRESH_PRIVATE_OUTPUT_REQUIRED')
out.mkdir(parents=True);text=(ROOT/'test/modules/agent_bridge/supply_motor_fixture.cpp').read_text(encoding='ascii').replace('"../../../src/','"'+(source/'src').as_posix()+'/');binding=source/'src/plugin/adapter/supply_motorization.inc'
if binding.exists() and 'SupplyMotorWriteFields' in binding.read_text(encoding='ascii'):text='#define SUPPLY_MOTOR_AVAILABLE\n'+text
nodes=source/'src/plugin/adapter/supply_nodes.inc'
if nodes.exists() and 'SupplyMotorActionsJson(' in nodes.read_text(encoding='ascii'):text='#define SUPPLY_MOTOR_CATALOG_GATED\n'+text
(out/'fixture.cpp').write_text(text,encoding='ascii');vc='C:/Program Files/Microsoft Visual Studio/2022/Community/VC/Auxiliary/Build/vcvars64.bat'
def run(command):
 x=subprocess.run(command,cwd=out,capture_output=True,timeout=180);return dict(command=command,exit=x.returncode,stdout=x.stdout.decode('utf-8','replace'),stderr=x.stderr.decode('utf-8','replace'))
command='cmd /d /s /c "'+f'"{vc}" >nul && cl /nologo /EHsc /std:c++17 /O2 fixture.cpp /Fe:fixture.exe /Fo:fixture.obj /link bcrypt.lib shell32.lib'+'"';build=run(command);result=run([str(out/'fixture.exe')])if not build['exit']else build
(out/'result.json').write_text(json.dumps(dict(build=build,result=result,scope='Synthetic motorization command field bounds and capability-advertisement checks; native behavior requires independent live validation.'),indent=2),encoding='utf-8');print(json.dumps(result));raise SystemExit(result['exit'])

import argparse,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
p=argparse.ArgumentParser();p.add_argument('--source-root',type=Path,default=ROOT);p.add_argument('--output',type=Path,required=True);a=p.parse_args();source=a.source_root.resolve();out=a.output.resolve()
if not out.is_relative_to(ROOT/'test/reports') or out.exists():raise SystemExit('FRESH_PRIVATE_OUTPUT_REQUIRED')
out.mkdir(parents=True);text=(ROOT/'test/modules/agent_bridge/tactical_fixture.cpp').read_text(encoding='ascii').replace('"../../../src/','"'+(source/'src').as_posix()+'/');binding=source/'src/plugin/adapter/tactical_binding.inc'
if binding.exists() :text='#define TACTICAL_SOURCE_AVAILABLE\n'+text
(out/'fixture.cpp').write_text(text,encoding='ascii');vc='C:/Program Files/Microsoft Visual Studio/2022/Community/VC/Auxiliary/Build/vcvars64.bat'
def run(command):
 x=subprocess.run(command,cwd=out,capture_output=True,timeout=180);return dict(command=command,exit=x.returncode,stdout=x.stdout.decode('utf-8','replace'),stderr=x.stderr.decode('utf-8','replace'))
command='cmd /d /s /c "'+f'"{vc}" >nul && cl /nologo /EHsc /std:c++17 /O2 fixture.cpp /Fe:fixture.exe /Fo:fixture.obj /link bcrypt.lib shell32.lib'+'"';build=run(command);result=run([str(out/'fixture.exe')])if not build['exit']else build
(out/'result.json').write_text(json.dumps(dict(build=build,result=result,scope='Actual native tactical labels/value JSON and unknown binding guard; synthetic values, no game code executed.'),indent=2),encoding='utf-8')
if result['exit']==0:
 rows=result['stdout'].splitlines();first,zero,missing=[json.loads(v)for v in rows[:3]];assert first['nominal_segment_hours']==26 and first['progress_raw']=='390000';assert zero['nominal_segment_hours']is None and zero['eta_reason']=='ZERO_NATIVE_RATE';assert not missing['available']
print(json.dumps(result));raise SystemExit(result['exit'])

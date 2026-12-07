import argparse,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
p=argparse.ArgumentParser(description='Actual diagnostic source with mocked native dispatch; not game ABI acceptance')
p.add_argument('--source-root',type=Path,default=ROOT);p.add_argument('--output',type=Path,required=True);a=p.parse_args();out=a.output.resolve();source=a.source_root.resolve()
if not out.is_relative_to(ROOT/'test/reports') or out.exists():raise SystemExit('FRESH_PRIVATE_OUTPUT_REQUIRED')
out.mkdir(parents=True);(out/'reports').mkdir();(out/'userdir.txt').write_text(out.as_posix()+'\n',encoding='ascii')
text=(ROOT/'test/modules/agent_bridge/lifecycle_start_fixture.cpp').read_text(encoding='ascii');text=text.replace('"../../../src/','"'+(source/'src').as_posix()+'/');(out/'fixture.cpp').write_text(text,encoding='ascii')
vc='C:/Program Files/Microsoft Visual Studio/2022/Community/VC/Auxiliary/Build/vcvars64.bat'
command='cmd /d /s /c "'+f'"{vc}" >nul && cl /nologo /EHsc /std:c++17 /O2 fixture.cpp /Fe:fixture.exe /Fo:fixture.obj'+'"'
def run(command):
 x=subprocess.run(command,cwd=out,capture_output=True,timeout=120);return dict(command=command,exit=x.returncode,stdout=x.stdout.decode('utf-8','replace'),stderr=x.stderr.decode('utf-8','replace'))
build=run(command);result=run([str(out/'fixture.exe'),str(ROOT)]) if build['exit']==0 else build
(out/'result.json').write_text(json.dumps(dict(build=build,result=result,scope='Actual lifecycle diagnostic request source, mocked game/native adapter. No native game execution.'),indent=2),encoding='utf-8');print(json.dumps(result));raise SystemExit(result['exit'])

"""Run the actual native wait check on identical missing-unit inputs."""
import argparse
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
p = argparse.ArgumentParser()
p.add_argument('--source-root', type=Path, required=True)
p.add_argument('--output', type=Path, required=True)
a = p.parse_args()
source_root = a.source_root.resolve()
out = a.output.resolve()
out.mkdir(parents=True, exist_ok=False)
source = (source_root / 'src/plugin/adapter/wait_binding.inc').read_text(encoding='ascii')
fn = 'int WaitCheck(' + source.split('int WaitCheck(', 1)[1]
template = (ROOT / 'test/modules/agent_bridge/wait_check_fixture.cpp').read_text(encoding='ascii')
template = template.split('int main(){', 1)[0]
header = '#include "' + str(source_root / 'src/plugin/agent_bridge/wait_protocol.h').replace('\\', '/') + '"\n'
text = template.replace('/* HEADERS */', header).replace('/* ACTUAL_CHECK */', fn)
text += r'''
int main(){
 unsigned long long unit=0;NativeWaitWatch w={3,30000,1};int result=0;
 setup();result=WaitCheck(7,&w,1,&unit);printf("MISSING=%d UNIT=%llu\n",result,unit);
 setup();active[0]=0;result=WaitCheck(7,&w,1,&unit);printf("MISSING_AND_RESEARCH=%d UNIT=%llu\n",result,unit);
 setup();w.unit=1;unsigned other=2;memcpy(units[0]+0x1e0,&other,4);result=WaitCheck(7,&w,1,&unit);printf("NOT_CONTROLLED=%d UNIT=%llu\n",result,unit);
 setup();pointers[1]=pointers[0];result=WaitCheck(7,&w,1,&unit);printf("DUPLICATE=%d\n",result);
 setup();NativeWaitWatch two[2]={{1,AW_NO_ORG,1},{3,AW_NO_ORG,0}};combats[0]=1;result=WaitCheck(7,two,2,&unit);printf("EARLIER_COMBAT_THEN_MISSING=%d UNIT=%llu\n",result,unit);
 return 0;
}
'''
(out / 'fixture.cpp').write_text(text, encoding='ascii')
vc = r'C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat'
cmd = f'cmd /d /s /c ""{vc}" >nul && cl /nologo /EHsc /std:c++17 /O2 fixture.cpp /Fe:fixture.exe /Fo:fixture.obj"'
build = subprocess.run(cmd, cwd=out, capture_output=True, timeout=180)
run = subprocess.run([str(out / 'fixture.exe')], cwd=out, capture_output=True, timeout=180) if build.returncode == 0 else build
result = {'build': {'exit': build.returncode, 'stdout': build.stdout.decode('utf8','replace'), 'stderr': build.stderr.decode('utf8','replace')},
          'result': {'exit': run.returncode, 'stdout': run.stdout.decode('utf8','replace'), 'stderr': run.stderr.decode('utf8','replace')}}
(out / 'result.json').write_text(json.dumps(result, indent=2), encoding='utf8')
print(result['result']['stdout'], end='')
print(result['result']['stderr'], end='')
raise SystemExit(run.returncode)

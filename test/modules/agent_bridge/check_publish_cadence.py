"""Compile the actual publication timestamp statement against a deterministic clock."""
import argparse,json,re,subprocess
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--source',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
s=a.source.read_text(encoding='ascii');marker='static void ObservationPublishLocked(DWORD expectedThread) {'
body=s.split(marker,1)[1].split('void AgentObservation_OnGameThread',1)[0] if marker in s else s.split('void AgentObservation_OnGameThread(DWORD expectedThread) {',1)[1]
statements=re.findall(r'^    g_last = [^;]+;',body,re.M)
if len(statements)!=1:raise SystemExit('EXACT_PUBLICATION_TIMESTAMP_REQUIRED')
a.output.mkdir(parents=True,exist_ok=False)
c='''#include <stdio.h>
typedef unsigned long long ULONGLONG;
static ULONGLONG clock_ms;
static ULONGLONG GetTickCount64(void) {return clock_ms;}
int main(void) {
    const unsigned costs[]={0,162,220,503};unsigned i;
    for(i=0;i<4;++i) {
        ULONGLONG now=1000,g_last=0,cooldown;
        clock_ms=now+costs[i];
        STATEMENT
        cooldown=g_last+200>clock_ms?g_last+200-clock_ms:0;
        if(cooldown!=200) {printf("PUBLISH_COOLDOWN_TOO_SHORT duration_ms=%u cooldown_ms=%llu\\n",costs[i],cooldown);return 1;}
    }
    puts("PUBLISH_COMPLETION_COOLDOWN_OK cases=4");return 0;
}
'''.replace('STATEMENT',statements[0]);src=a.output/'fixture.c';exe=a.output/'fixture.exe';src.write_text(c,encoding='ascii')
vc=Path('C:/Program Files/Microsoft Visual Studio/2022/Community/VC/Auxiliary/Build/vcvars64.bat');bat=a.output/'compile.bat';bat.write_text('@echo off\ncall "'+str(vc)+'" >nul 2>&1\ncl /nologo /W4 /TC "'+str(src.resolve())+'" /Fe:"'+str(exe.resolve())+'" /Fo:"'+str((a.output/'fixture.obj').resolve())+'"\n',encoding='ascii')
build=subprocess.run(['cmd','/c',str(bat.resolve())],capture_output=True,text=True);record=dict(source=str(a.source.resolve()),statement=statements[0],build=dict(exit=build.returncode,stdout=build.stdout,stderr=build.stderr))
if build.returncode:result=build
else:result=subprocess.run([str(exe.resolve())],capture_output=True,text=True);record['run']=dict(exit=result.returncode,stdout=result.stdout,stderr=result.stderr)
(a.output/'result.json').write_text(json.dumps(record,indent=2));print(result.stdout,end='');print(result.stderr,end='');raise SystemExit(result.returncode)
"""Exercise the actual country capitulation flag gate and failure paths."""
import argparse
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
p = argparse.ArgumentParser()
p.add_argument('--source-root', type=Path, default=ROOT)
p.add_argument('--output', type=Path, required=True)
a = p.parse_args()
out = a.output.resolve()
out.mkdir(parents=True, exist_ok=False)
source = (a.source_root / 'src/plugin/adapter/readiness_binding.inc').read_text(encoding='ascii')
name = 'bool CapitulationRead('
if name not in source:
    text = '#include <cstdio>\nint main(){std::puts("CAPITULATION_READ_UNAVAILABLE fixture_only=1");return 1;}\n'
else:
    start = source.index(name)
    opening = source.index('{', start)
    end, depth = opening + 1, 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    body = source[start:end]
    text = r'''#include <cstdio>
#include <cstring>
#include <cstdint>
#include <string>
using BYTE=unsigned char;using DWORD=unsigned;
static BYTE country[0x1000],status[0x400],witness[]={0x0f,0xb6,0x82,0x28,0x03,0x00,0x00};
static std::string g_sha;static unsigned step=0,fail_at=0;
static bool gate(){return ++step!=fail_at;}
static bool AgentVersionNew(const char* s){return !std::strcmp(s,"new");}
static const BYTE* FileAt(DWORD rva,size_t n){return gate()&&rva==0x3f2aa9&&n==7?witness:nullptr;}
static bool ResearchBindings(){return gate();}
static bool ResearchType(DWORD& out,const char* name){if(!gate())return false;
 if(!std::strcmp(name,".?AVCHasCapitulatedTrigger@@"))out=0x2812ce0;
 else if(!std::strcmp(name,".?AVCCountry@@"))out=0x2864730;
 else if(!std::strcmp(name,".?AVCDiplomacyStatus@@"))out=0x29de5e8;
 else return false;return true;}
static DWORD ResearchFileSlot(DWORD table,unsigned slot){return gate()&&table==0x2812ce0&&slot==22?0x3f2a90:0;}
static bool ResearchObject(uintptr_t p,DWORD t){return gate()&&((p==(uintptr_t)country&&t==0x2864730)||(p==(uintptr_t)status&&t==0x29de5e8));}
static bool TimeCode(DWORD rva){return gate()&&(rva==0x3f2a90||rva==0xc07bf0);}
static DWORD ResearchCall(DWORD fn,DWORD off){return gate()&&fn==0x3f2a90&&off==0xd?0xc07bf0:0;}
static bool Ptr(const void* p,uintptr_t& out){if(!gate()||p!=country+0xf88)return false;std::memcpy(&out,p,8);return true;}
static bool Read(const void* p,void* out,size_t n){if(!gate()||p!=status+0x328||n!=1)return false;std::memcpy(out,p,n);return true;}
/* ACTUAL */
#define CHECK(x) do{if(!(x)){std::printf("FAIL line=%d step=%u fault=%u\n",__LINE__,step,fail_at);return 1;}++cases;}while(0)
int main(){int cases=0,value=-1;g_sha="new";std::memset(country,0,sizeof(country));std::memset(status,0,sizeof(status));*(uintptr_t*)(country+0xf88)=(uintptr_t)status;
 step=fail_at=0;CHECK(CapitulationRead((uintptr_t)country,value)&&value==0);unsigned total=step;
 status[0x328]=1;step=fail_at=0;value=-1;CHECK(CapitulationRead((uintptr_t)country,value)&&value==1);
 status[0x328]=2;step=fail_at=0;value=-1;CHECK(!CapitulationRead((uintptr_t)country,value)&&value==-1);status[0x328]=1;
 for(unsigned i=1;i<=total;++i){step=0;fail_at=i;value=-1;CHECK(!CapitulationRead((uintptr_t)country,value)&&value==-1);}
 g_sha="unknown";step=fail_at=0;value=-1;CHECK(!CapitulationRead((uintptr_t)country,value)&&value==-1);
 g_sha="old";step=fail_at=0;CHECK(!CapitulationRead((uintptr_t)country,value));
 std::printf("CAPITULATION_READ_GUARD_OK cases=%d fixture_only=1\n",cases);return 0;}
'''.replace('/* ACTUAL */', body)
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

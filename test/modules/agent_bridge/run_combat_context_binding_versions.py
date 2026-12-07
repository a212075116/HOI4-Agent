"""Exercise the actual version gate with fail-closed dependency injection."""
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
source = (a.source_root / 'src/plugin/adapter/combat_context.inc').read_text(encoding='ascii')
start = source.index('bool CombatContextBindings()')
opening = source.index('{', start)
end, depth = opening + 1, 1
while depth:
    depth += (source[end] == '{') - (source[end] == '}')
    end += 1
body = source[start:end]
text = r'''#include <cstdio>
#include <cstring>
#include <string>
using DWORD = unsigned long;
static std::string g_sha;
static unsigned step=0, fail_at=0;
static bool gate(){return ++step!=fail_at;}
static bool AgentVersionNew(const char* s){return !std::strcmp(s,"bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037");}
#define A1194(x) (x)
static bool CancelBindings(){return gate();}
static bool NeighborBindings(){return gate();}
static bool ResearchType(DWORD& out,const char* name){
 if(!gate())return false;bool n=AgentVersionNew(g_sha.c_str());
 if(!std::strcmp(name,".?AVCLandCombat@@"))out=n?0x2a237b8:0x29a83d8;
 else if(!std::strcmp(name,".?AVCLandCombatant@@"))out=n?0x2a236a0:0x29a82c0;
 else if(!std::strcmp(name,".?AVCTerrainType@@"))out=n?0x2a3b470:0x29c0ea0;
 else return false;return true;
}
static DWORD ResearchFileSlot(DWORD table,unsigned slot){
 if(!gate())return 0;
 if(table==0x2a237b8&&slot==25)return 0x147db50;
 if(table==0x2a236a0&&slot==13)return 0x1347960;
 if(table==0x29a83d8&&slot==25)return 0x13e1e10;
 return 0;
}
static bool FrontlineCode(DWORD rva,DWORD leaf=0){
 if(!gate())return false;
 switch(rva){
 case 0x147dc00:case 0x133a1c0:case 0x66a550:case 0xc085f0:case 0x2284870:case 0x16700e0:
 case 0x13e1ec0:case 0x13e05f0:case 0x12aa3d0:case 0x623700:case 0xb05d30:case 0x15d3f60:return leaf==0;
 case 0x1347960:return leaf==0x100;
 case 0xb58b60:return leaf==0x66;
 case 0x120530:return leaf==0x60;
 default:return false;
 }
}
static bool TimeCode(DWORD rva,DWORD length=0){return gate()&&length==5&&(rva==0x222f060||rva==0x25a0218||rva==0xce7410);}
static DWORD ResearchCall(DWORD fn,DWORD offset){
 if(!gate())return 0;
 if(fn==0x147dc00&&(offset==0xc0||offset==0xd4||offset==0xee||offset==0x102))return 0xb58b60;
 if(fn==0xb58b60&&offset==0x33)return 0xc085f0;
 if(fn==0x120530&&offset==0x3a)return 0x25a0218;
 if(fn==0x16700e0&&offset==0xbd1)return 0x147dc00;
 if(fn==0x16700e0&&offset==0xbea)return 0x120530;
 if(fn==0x15d3f60&&offset==0xbd1)return 0x13e1ec0;
 return 0;
}
/* ACTUAL */
#define CHECK(x) do{if(!(x)){std::printf("FAIL line=%d step=%u fault=%u\n",__LINE__,step,fail_at);return 1;}++cases;}while(0)
int main(){
 unsigned cases=0;
 const char* versions[]={"7dc947be34970da1e1c787bcddbe7f62b610ff258aebf8f06aa8b348f3a031d5","bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037"};
 for(const char* version:versions){
  g_sha=version;step=0;fail_at=0;CHECK(CombatContextBindings());unsigned total=step;CHECK(total>0);
  for(unsigned i=1;i<=total;++i){step=0;fail_at=i;CHECK(!CombatContextBindings());}
 }
 g_sha="unknown";step=0;fail_at=0;CHECK(!CombatContextBindings());
 std::printf("COMBAT_CONTEXT_VERSION_GATE_OK cases=%u fixture_only=1\n",cases);return 0;
}
'''.replace('/* ACTUAL */', body)
(out / 'fixture.cpp').write_text(text, encoding='ascii')
vc = r'C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat'
cmd = f'cmd /d /s /c ""{vc}" >nul && cl /nologo /EHsc /std:c++17 /W4 fixture.cpp /Fe:fixture.exe /Fo:fixture.obj"'
build = subprocess.run(cmd, cwd=out, capture_output=True, timeout=180)
run = subprocess.run([str(out / 'fixture.exe')], cwd=out, capture_output=True, timeout=180) if build.returncode == 0 else build
result = {'build': {'exit': build.returncode, 'stdout': build.stdout.decode('utf8','replace'), 'stderr': build.stderr.decode('utf8','replace')},
          'result': {'exit': run.returncode, 'stdout': run.stdout.decode('utf8','replace'), 'stderr': run.stderr.decode('utf8','replace')}}
(out / 'result.json').write_text(json.dumps(result, indent=2), encoding='utf8')
print(result['result']['stdout'], end='')
print(result['result']['stderr'], end='')
raise SystemExit(run.returncode)

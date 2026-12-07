"""Exercise actual map and unit-logistics version gates under dependency faults."""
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


def function(path, name):
    text = path.read_text(encoding='ascii')
    start = text.index(name)
    opening = text.index('{', start)
    end, depth = opening + 1, 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[start:end]


adapter = a.source_root / 'src/plugin/adapter'
actual = function(adapter / 'public_province.inc', 'bool PublicProvinceFactsBindings()') + '\n' + function(adapter / 'unit_logistics_binding.inc', 'bool UnitLogisticsBindings()')
text = r'''#include <cstdio>
#include <cstring>
#include <string>
using BYTE=unsigned char;using DWORD=unsigned;
static std::string g_sha;static unsigned step=0,fail_at=0;
static bool gate(){return ++step!=fail_at;}
static bool AgentVersionNew(const char* s){return !std::strcmp(s,"bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037");}
#define A1194(x) (x)
static bool ResourceBuild(){return g_sha=="7dc947be34970da1e1c787bcddbe7f62b610ff258aebf8f06aa8b348f3a031d5"&&gate();}
static bool NeighborBindings(){return gate();}static bool ResearchBindings(){return gate();}static bool ProductionBindings(){return gate();}
static DWORD NativeFunctionBytes(DWORD fn,DWORD){return gate()&&(fn==0xeef2e0||fn==0xe7dc20)?362:0;}
static const BYTE* FileAt(DWORD rva,unsigned n){
 static BYTE witness[]={0x8b,0x79,0x38};static BYTE divisor[7]={0x48,0x63,0x05,0,0,0,0};
 if(!gate())return nullptr;
 if((rva==0x194eb2e||rva==0x18c1fce)&&n==3)return witness;
 if(rva==0xce4ce9&&n==7){int delta=0x33e3678-0xce4cf0;std::memcpy(divisor+3,&delta,4);return divisor;}
 return nullptr;
}
static bool ResearchType(DWORD& out,const char* s){
 if(!gate())return false;
 if(!std::strcmp(s,".?AVCEquipmentVariantPool@@"))out=0x27c6ec8;
 else if(!std::strcmp(s,".?AVCReferencedDivisionTemplate@@"))out=0x29cc350;
 else if(!std::strcmp(s,".?AVCEquipmentArcheTypePool@@"))out=0x2807538;
 else return false;return true;
}
static bool TimeCode(DWORD rva,DWORD n=0){
 if(!gate())return false;
 switch(rva){
 case 0xeef2e0:case 0xe7dc20:return n==362;
 case 0xa23f00:case 0x9d91d0:return n==39;
 case 0x222f060:case 0x25a0218:case 0x748a06:case 0xce5246:return n==5;
 case 0x21c9b00:return n==16;
 case 0xce4cd0:case 0xc87ec0:return n==136;
 case 0xeeedf0:case 0x194eb00:case 0xe7d730:case 0x18c1fa0:case 0xceb320:case 0xccaca0:
 case 0x1094900:case 0xced2e0:case 0xc8e550:case 0xc6df60:case 0x100ea70:case 0xc90550:return n==0;
 default:return false;
 }
}
static DWORD ResearchCall(DWORD fn,DWORD off){
 if(!gate())return 0;
 if(fn==0x194eb00&&off==0x39)return 0xeef2e0;
 if(fn==0xeef2e0&&off==0x53)return 0xeeedf0;
 if(fn==0xeef2e0&&off==0xb1)return 0xa23f00;
 if(fn==0xeef2e0&&off==0xf6)return 0x25a0218;
 if(fn==0x18c1fa0&&off==0x39)return 0xe7dc20;
 if(fn==0x748750&&off==0x2b6)return 0x1094900;
 if(fn==0xce4fc0&&off==0x286)return 0xce4cd0;
 return 0;
}
/* ACTUAL */
#define CHECK(x) do{if(!(x)){std::printf("FAIL line=%d step=%u fault=%u\n",__LINE__,step,fail_at);return 1;}++cases;}while(0)
int main(){unsigned cases=0;const char* versions[]={"7dc947be34970da1e1c787bcddbe7f62b610ff258aebf8f06aa8b348f3a031d5","bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037"};
 for(const char* version:versions){g_sha=version;
  for(int which=0;which<2;++which){step=0;fail_at=0;CHECK(which?UnitLogisticsBindings():PublicProvinceFactsBindings());unsigned total=step;CHECK(total>0);
   for(unsigned i=1;i<=total;++i){step=0;fail_at=i;CHECK(!(which?UnitLogisticsBindings():PublicProvinceFactsBindings()));}}
 }
 g_sha="unknown";step=fail_at=0;CHECK(!PublicProvinceFactsBindings());step=fail_at=0;CHECK(!UnitLogisticsBindings());
 std::printf("MAP_LOGISTICS_VERSION_GATE_OK cases=%u fixture_only=1\n",cases);return 0;}
'''.replace('/* ACTUAL */', actual)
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

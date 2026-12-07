"""Exercise the actual per-unit signature when one unit cannot be read."""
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
source = (a.source_root / 'src/plugin/adapter/unit_logistics_binding.inc').read_text(encoding='ascii')
name = 'bool UnitLogisticsSignature('
start = source.index(name)
opening = source.index('{', start)
end, depth = opening + 1, 1
while depth:
    depth += (source[end] == '{') - (source[end] == '}')
    end += 1
body = source[start:end]
text = r'''#include <cstdio>
#include <cstdint>
#include <cstring>
#include <string>
#include <vector>
struct U{uint64_t id;};struct MilitaryView{std::vector<U> units;};
struct UnitEquipmentRequirement{uintptr_t type=0;long long need=0,have=0;};
struct UnitLogisticsView{uint64_t templateId=0;bool changing=false;uintptr_t variants=0;unsigned count=0;long long current=0,accumulator=0,maximum=0,status=0;int divisor=0;std::vector<UnitEquipmentRequirement> requirements;};
static std::string g_sha="new";static uint64_t unavailable=0,changed=0;static bool bindings=true;
static bool AgentVersionNew(const char* s){return !std::strcmp(s,"new");}
static bool UnitLogisticsBindings(){return bindings;}
static bool UnitAttritionBindings(){return false;}static bool UnitSupplyBreakdownBindings(){return false;}
static uintptr_t MilitaryUnitAddress(const MilitaryView&,uint64_t id){return (uintptr_t)(id+100);}
static bool UnitLogisticsRead(const MilitaryView&,uintptr_t unit,UnitLogisticsView& x,bool){uint64_t id=unit-100;if(id==unavailable)return false;x.templateId=id;x.current=id==changed?90000:100000;x.maximum=100000;x.divisor=1;x.requirements.push_back({uintptr_t(id),100,90});return true;}
static bool UnitSupplyBreakdownSignature(const MilitaryView&,uintptr_t,uint64_t& h,bool){h^=55;return true;}
static bool UnitAttritionRead(uintptr_t,long long&){return false;}
static bool Read(const void*,void*,size_t){return false;}static bool Ptr(const void*,uintptr_t&){return false;}
/* ACTUAL */
#define CHECK(x) do{if(!(x)){std::printf("FAIL line=%d\n",__LINE__);return 1;}++cases;}while(0)
int main(){int cases=0;MilitaryView v;v.units={{1},{2}};uint64_t a=1,b=1,c=1,d=1;
 CHECK(UnitLogisticsSignature(v,a));changed=2;CHECK(UnitLogisticsSignature(v,b)&&a!=b);changed=0;
 unavailable=1;CHECK(UnitLogisticsSignature(v,c)&&c!=a);unavailable=2;CHECK(UnitLogisticsSignature(v,d)&&d!=c);
 g_sha="old";uint64_t e=1;CHECK(!UnitLogisticsSignature(v,e));unavailable=0;e=1;CHECK(UnitLogisticsSignature(v,e));
 bindings=false;e=1;CHECK(!UnitLogisticsSignature(v,e));
 std::printf("UNIT_LOGISTICS_SIGNATURE_GUARD_OK cases=%d fixture_only=1\n",cases);return 0;}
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

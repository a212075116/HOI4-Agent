"""Compile the actual new aggregate-pool guard with malformed inputs."""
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
name = 'bool UnitLogisticsNewAggregate('
if name not in source:
    text = '#include <cstdio>\nint main(){std::puts("UNIT_AGGREGATE_GUARD_UNAVAILABLE fixture_only=1");return 1;}\n'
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
#define __fastcall
using DWORD=unsigned;
static unsigned char pool[0x40],types[3][0x600],rows[3][24];
static bool readable=true,chain=true;
static bool inside(uintptr_t p,size_t n,uintptr_t b,size_t size){return p+n>=p&&p>=b&&p+n<=b+size;}
static bool Read(const void* p,void* out,size_t n){uintptr_t a=(uintptr_t)p;if(!readable||!(inside(a,n,(uintptr_t)pool,sizeof(pool))||inside(a,n,(uintptr_t)types,sizeof(types))||inside(a,n,(uintptr_t)rows,sizeof(rows))))return false;std::memcpy(out,p,n);return true;}
static bool Ptr(const void* p,uintptr_t& out){return Read(p,&out,sizeof(out));}
static bool ResearchObject(uintptr_t p,DWORD t){return (p==(uintptr_t)types[0]||p==(uintptr_t)types[1]||p==(uintptr_t)types[2])&&*(uint64_t*)p==t;}
static bool ProductionTypeChainSafe(uintptr_t p){return chain&&ResearchObject(p,0x1234);}
/* ACTUAL */
#define CHECK(x) do{if(!(x)){std::printf("FAIL line=%d\n",__LINE__);return 1;}++cases;}while(0)
static void Reset(){std::memset(pool,0,sizeof(pool));std::memset(types,0,sizeof(types));std::memset(rows,0,sizeof(rows));readable=chain=true;
 for(unsigned i=0;i<3;++i){*(uint64_t*)types[i]=0x1234;*(unsigned*)(types[i]+0x478)=i+1;*(uintptr_t*)(types[i]+0x538)=(uintptr_t)types[i];*(uintptr_t*)rows[i]=(uintptr_t)types[i];*(long long*)(rows[i]+16)=(i+1)*10;}
 *(uintptr_t*)(pool+8)=(uintptr_t)rows;*(unsigned*)(pool+0x10)=3;*(unsigned*)(pool+0x14)=3;}
int main(){int cases=0;long long out=0;Reset();CHECK(UnitLogisticsNewAggregate((uintptr_t)pool,(uintptr_t)types[1],0x1234,out)&&out==20);
 Reset();*(unsigned*)(pool+0x14)=1;CHECK(UnitLogisticsNewAggregate((uintptr_t)pool,(uintptr_t)types[2],0x1234,out)&&out==0);
 Reset();*(unsigned*)(pool+0x14)=0;*(unsigned*)(pool+0x10)=0;*(uintptr_t*)(pool+8)=0;CHECK(UnitLogisticsNewAggregate((uintptr_t)pool,(uintptr_t)types[0],0x1234,out)&&out==0);
 Reset();*(unsigned*)(pool+0x10)=2;CHECK(!UnitLogisticsNewAggregate((uintptr_t)pool,(uintptr_t)types[0],0x1234,out));
 Reset();*(unsigned*)(pool+0x14)=257;CHECK(!UnitLogisticsNewAggregate((uintptr_t)pool,(uintptr_t)types[0],0x1234,out));
 Reset();*(unsigned*)(pool+0x10)=4097;CHECK(!UnitLogisticsNewAggregate((uintptr_t)pool,(uintptr_t)types[0],0x1234,out));
 Reset();*(uintptr_t*)(pool+8)=0;CHECK(!UnitLogisticsNewAggregate((uintptr_t)pool,(uintptr_t)types[0],0x1234,out));
 Reset();*(long long*)(rows[0]+16)=-1;CHECK(!UnitLogisticsNewAggregate((uintptr_t)pool,(uintptr_t)types[0],0x1234,out));
 Reset();*(long long*)(rows[0]+16)=1000000000001ll;CHECK(!UnitLogisticsNewAggregate((uintptr_t)pool,(uintptr_t)types[0],0x1234,out));
 Reset();*(unsigned*)(types[1]+0x478)=1;CHECK(!UnitLogisticsNewAggregate((uintptr_t)pool,(uintptr_t)types[0],0x1234,out));
 Reset();*(unsigned*)(types[1]+0x478)=0;CHECK(!UnitLogisticsNewAggregate((uintptr_t)pool,(uintptr_t)types[0],0x1234,out));
 Reset();*(uint64_t*)types[2]=0;CHECK(!UnitLogisticsNewAggregate((uintptr_t)pool,(uintptr_t)types[0],0x1234,out));
 Reset();*(uintptr_t*)(types[0]+0x538)=0;CHECK(!UnitLogisticsNewAggregate((uintptr_t)pool,(uintptr_t)types[0],0x1234,out));
 Reset();chain=false;CHECK(!UnitLogisticsNewAggregate((uintptr_t)pool,(uintptr_t)types[0],0x1234,out));
 Reset();readable=false;CHECK(!UnitLogisticsNewAggregate((uintptr_t)pool,(uintptr_t)types[0],0x1234,out));
 std::printf("UNIT_AGGREGATE_GUARD_OK cases=%d fixture_only=1\n",cases);return 0;}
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

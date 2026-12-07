"""Exercise actual new-build logistics read preflights and getter contracts."""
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


def body(name):
    start = source.index(name)
    opening = source.index('{', start)
    end, depth = opening + 1, 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[start:end]


actual = body('bool UnitLogisticsNewAggregate(') + '\n' + body('bool UnitLogisticsRead(')
actual = actual.replace('(g_base+aggregateRva)', '(uintptr_t)&NativeAggregate').replace('(g_base+statusRva)', '(uintptr_t)&NativeStatus').replace('Read(g_base+divisorRva,&out.divisor,4)', 'ReadDivisor(&out.divisor)')
text = r'''#include <cstdio>
#include <cstring>
#include <cstdint>
#include <string>
#include <vector>
#define __fastcall
using DWORD=unsigned;using BYTE=unsigned char;
struct NativeString{char data[16];uint64_t size=0,cap=15;};
struct UnitEquipmentRequirement{uintptr_t type=0;std::string name;long long need=0,have=0;};
struct UnitLogisticsView{uint64_t templateId=0;bool changing=false;uintptr_t variants=0;unsigned count=0;long long current=0,accumulator=0,maximum=0,status=0;int divisor=0;std::vector<UnitEquipmentRequirement> requirements;};
struct MilitaryView{struct{unsigned country=1;}own;};
static BYTE unit[0x700],tpl[0x300],equipment[0x600],requirements[16],aggregate[24],variants[16];
static std::string g_sha="new";static int divisor=72,aggregate_calls=0,status_calls=0,bad_return=0,bad_value=0,bad_status_return=0,bad_status_value=0;
static bool AgentVersionNew(const char* s){return !std::strcmp(s,"new");}
static bool inside(uintptr_t p,size_t n,uintptr_t b,size_t size){return p+n>=p&&p>=b&&p+n<=b+size;}
static bool Read(const void* p,void* out,size_t n){uintptr_t x=(uintptr_t)p;if(!(inside(x,n,(uintptr_t)unit,sizeof(unit))||inside(x,n,(uintptr_t)tpl,sizeof(tpl))||inside(x,n,(uintptr_t)equipment,sizeof(equipment))||inside(x,n,(uintptr_t)requirements,sizeof(requirements))||inside(x,n,(uintptr_t)aggregate,sizeof(aggregate))||inside(x,n,(uintptr_t)variants,sizeof(variants))))return false;std::memcpy(out,p,n);return true;}
static bool Ptr(const void* p,uintptr_t& out){return Read(p,&out,sizeof(out));}
static bool ResearchType(DWORD& out,const char*){out=0x29b5e20;return true;}
static bool ResearchObject(uintptr_t p,DWORD t){uint64_t v=0;return Read((void*)p,&v,8)&&v==t;}
static bool ProductionTypeChainSafe(uintptr_t p){return ResearchObject(p,0x29b5e20);}
static void* NativeString_Data(NativeString* s){return s->data;}
static bool ReadDivisor(int* out){*out=divisor;return true;}
static long long UnitSupplyStatus(long long maximum,long long current,long long accumulator,int div){if(maximum<=0||div<=0)return 0;long long mean=accumulator/div;long long value=current>mean?current:mean;return value<0?0:value>100000?100000:value;}
static void* NativeAggregate(void*,long long* out,void*){++aggregate_calls;*out=bad_value?81:80;return bad_return?nullptr:out;}
static void* NativeStatus(void*,long long* out){++status_calls;*out=bad_status_value?1:UnitSupplyStatus(7200000,50000,3600000,72);return bad_status_return?nullptr:out;}
/* ACTUAL */
#define CHECK(x) do{if(!(x)){std::printf("FAIL line=%d\n",__LINE__);return 1;}++cases;}while(0)
static void Reset(){std::memset(unit,0,sizeof(unit));std::memset(tpl,0,sizeof(tpl));std::memset(equipment,0,sizeof(equipment));std::memset(requirements,0,sizeof(requirements));std::memset(aggregate,0,sizeof(aggregate));std::memset(variants,0,sizeof(variants));divisor=72;aggregate_calls=status_calls=bad_return=bad_value=bad_status_return=bad_status_value=0;
 *(uint64_t*)(unit+0x348)=0x27c6ec8;*(uintptr_t*)(unit+0x3b8)=(uintptr_t)tpl;*(uint64_t*)tpl=0x29cc350;*(uint64_t*)(tpl+8)=42;*(unsigned*)(tpl+0x1ec)=1;*(uint64_t*)(tpl+0x120)=0x2807538;
 *(uintptr_t*)(tpl+0x128)=(uintptr_t)requirements;*(unsigned*)(tpl+0x130)=1;*(unsigned*)(tpl+0x134)=1;*(uintptr_t*)requirements=(uintptr_t)equipment;*(long long*)(requirements+8)=100;
 *(uint64_t*)equipment=0x29b5e20;*(unsigned*)(equipment+0x478)=5;*(uintptr_t*)(equipment+0x538)=(uintptr_t)equipment;
 *(uintptr_t*)(unit+0x348+8)=(uintptr_t)aggregate;*(unsigned*)(unit+0x348+0x10)=1;*(unsigned*)(unit+0x348+0x14)=1;*(uintptr_t*)aggregate=(uintptr_t)equipment;*(long long*)(aggregate+16)=80;
 *(uintptr_t*)(unit+0x348+0x20)=(uintptr_t)variants;*(unsigned*)(unit+0x348+0x28)=1;*(unsigned*)(unit+0x348+0x2c)=1;
 *(long long*)(unit+0x40)=50000;*(long long*)(unit+0x610)=3600000;*(long long*)(unit+0x600)=7200000;}
int main(){int cases=0;MilitaryView own;UnitLogisticsView x;Reset();CHECK(UnitLogisticsRead(own,(uintptr_t)unit,x,false)&&x.requirements.size()==1&&x.requirements[0].have==80&&x.status==50000&&aggregate_calls==1&&status_calls==1);
 Reset();x={};*(unsigned*)(tpl+0x130)=0;CHECK(!UnitLogisticsRead(own,(uintptr_t)unit,x,false)&&aggregate_calls==0);
 Reset();x={};*(unsigned*)(unit+0x348+0x28)=0;CHECK(!UnitLogisticsRead(own,(uintptr_t)unit,x,false)&&aggregate_calls==0);
 Reset();x={};*(uintptr_t*)(tpl+0x128)=0;CHECK(!UnitLogisticsRead(own,(uintptr_t)unit,x,false)&&aggregate_calls==0);
 Reset();x={};*(uintptr_t*)(unit+0x348+0x20)=0;CHECK(!UnitLogisticsRead(own,(uintptr_t)unit,x,false)&&aggregate_calls==0);
 Reset();x={};*(unsigned*)(unit+0x348+0x10)=0;CHECK(!UnitLogisticsRead(own,(uintptr_t)unit,x,false)&&aggregate_calls==0);
 Reset();x={};bad_value=1;CHECK(!UnitLogisticsRead(own,(uintptr_t)unit,x,false)&&aggregate_calls==1&&status_calls==0);
 Reset();x={};bad_return=1;CHECK(!UnitLogisticsRead(own,(uintptr_t)unit,x,false)&&aggregate_calls==1&&status_calls==0);
 Reset();x={};bad_status_return=1;CHECK(!UnitLogisticsRead(own,(uintptr_t)unit,x,false)&&status_calls==1);
 Reset();x={};bad_status_value=1;CHECK(!UnitLogisticsRead(own,(uintptr_t)unit,x,false)&&status_calls==1);
 Reset();x={};divisor=0;CHECK(!UnitLogisticsRead(own,(uintptr_t)unit,x,false)&&status_calls==0);
 Reset();x={};*(unsigned*)(tpl+0x1ec)=2;CHECK(!UnitLogisticsRead(own,(uintptr_t)unit,x,false)&&aggregate_calls==0);
 Reset();x={};*(long long*)(requirements+8)=-1;CHECK(!UnitLogisticsRead(own,(uintptr_t)unit,x,false)&&aggregate_calls==0);
 std::printf("UNIT_LOGISTICS_READ_GUARD_OK cases=%d fixture_only=1\n",cases);return 0;}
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

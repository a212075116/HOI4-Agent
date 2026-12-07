"""Actual nine-argument offensive command builder replay; synthetic constructor/transport only."""
import argparse,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];p=argparse.ArgumentParser();p.add_argument('--source-root',type=Path,default=ROOT);p.add_argument('--output',type=Path,required=True);a=p.parse_args();a.output.mkdir(parents=True,exist_ok=False);src=a.source_root/'src/plugin/adapter/offensive_binding.inc';s=src.read_text(encoding='ascii')if src.exists()else ''
if 'void* OffensiveCommand(' not in s:text='#include <stdio.h>\nint main(){puts("OFFENSIVE_COMMAND_UNAVAILABLE fixture_only=1");return 1;}\n'
else:
 start=s.index('void* OffensiveCommand(');opening=s.index('{',start);end=opening+1;depth=1
 while depth:depth+=(s[end]=='{')-(s[end]=='}');end+=1
 body=s[start:end];body=body.replace('(g_base+0x18406b0)','(uintptr_t)&Factory').replace('(g_base+0x1839a50)','(uintptr_t)&Ctor')
 text=r'''#include <cstdint>
#include <cstdio>
#include <cstring>
#include <array>
#include <vector>
#include <set>
#include <cstdlib>
using BYTE=unsigned char;struct MilitaryView{};struct ArmyTarget{uint64_t id;uintptr_t object;std::vector<uint64_t> units;};
struct OffensiveChoice{unsigned parent,province,controller;uintptr_t parentObject;};struct FrontNativeArray{uintptr_t* data;unsigned capacity,count;uintptr_t allocator;};
static std::array<BYTE,0x70> buffer;static uint64_t refs[3];static unsigned target;static unsigned calls=0,releases=0,fault=0;static ArmyTarget want;static OffensiveChoice choice;
static uintptr_t MilitaryUnitAddress(const MilitaryView&,uint64_t id){if(fault==12)return 0;for(size_t i=0;i<want.units.size();++i)if(want.units[i]==id)return 0x1000+i*8;return 0;}
static void* Factory(){++calls;buffer.fill(0);return fault==1?nullptr:buffer.data();}
static void* Ctor(void* p,void* army,void* provinces,void* parent,void* units,unsigned char a,unsigned char b,unsigned char c,void* selected){
 struct T{unsigned* data;unsigned capacity,count;uintptr_t allocator;};auto* t=(T*)provinces;auto* u=(FrontNativeArray*)units;
 if((uintptr_t)army!=want.object||selected!=army||(uintptr_t)parent!=choice.parentObject||a||b||c||t->count!=1||u->count!=3)abort();
 for(unsigned i=0;i<3;++i){if(u->data[i]!=0x1000+i*8)abort();refs[i]=want.units[i];}
 target=*t->data;uint64_t id=want.id;uintptr_t rs=(uintptr_t)refs,ts=(uintptr_t)&target;unsigned n=3,one=1;
 memcpy((BYTE*)p+0x28,&id,8);memcpy((BYTE*)p+0x30,&id,8);memcpy((BYTE*)p+0x38,&rs,8);memcpy((BYTE*)p+0x44,&n,4);memcpy((BYTE*)p+0x50,&ts,8);memcpy((BYTE*)p+0x5c,&one,4);memcpy((BYTE*)p+0x68,&choice.parent,4);
 if(fault>=3&&fault<=10)((BYTE*)p)[fault==3?0x28:fault==4?0x30:fault==5?0x44:fault==6?0x5c:fault==7?0x68:fault==8?0x6c:fault==9?0x6d:0x6e]^=1;
 if(fault==11)refs[2]=refs[1];if(fault==13)++target;return p;}
static bool ResearchObject(uintptr_t p,unsigned t){return p==(uintptr_t)buffer.data()&&t==0x2a0b908&&fault!=2;}
static bool Read(const void* p,void* out,size_t n){if(fault==14)return false;memcpy(out,p,n);return true;}
static bool Ptr(const void* p,uintptr_t& out){return Read(p,&out,8);}static void ConstructionRelease(void*){++releases;}
/* ACTUAL */
static void Check(bool x){if(!x)abort();}
int main(){want={0xabc0024500000035ull,0x12345678,{0x100000033ull,0x200000033ull,0x202c00001269ull}};choice={1,123,25,0x22334455};MilitaryView view;
 fault=calls=releases=0;Check(OffensiveCommand(view,want,choice)==buffer.data()&&calls==1&&!releases);
 for(fault=1;fault<=14;++fault){calls=releases=0;Check(!OffensiveCommand(view,want,choice)&&calls==(fault==12?0:1)&&releases==((fault==1||fault==12)?0:1));}
 puts("OFFENSIVE_ACTUAL_BUILDER_NINE_ARGS_OWNER_UNITS_FLAGS_OK cases=15 fixture_only=1");return 0;}
'''.replace('/* ACTUAL */',body)
(a.output/'fixture.cpp').write_text(text,encoding='ascii');vc='C:/Program Files/Microsoft Visual Studio/2022/Community/VC/Auxiliary/Build/vcvars64.bat'
def run(cmd):
 v=subprocess.run(cmd,cwd=a.output,capture_output=True);return dict(command=cmd,exit=v.returncode,stdout=v.stdout.decode('utf-8','replace'),stderr=v.stderr.decode('utf-8','replace'))
build=run('cmd /d /s /c "'+f'"{vc}" >nul && cl /nologo /EHsc /std:c++17 /W4 fixture.cpp /Fe:fixture.exe /Fo:fixture.obj'+'"');result=run([str((a.output/'fixture.exe').resolve())])if build['exit']==0 else build;(a.output/'result.json').write_text(json.dumps({'build':build,'result':result},indent=2));print(result['stdout'],end='');print(result['stderr'],end='');raise SystemExit(result['exit'])

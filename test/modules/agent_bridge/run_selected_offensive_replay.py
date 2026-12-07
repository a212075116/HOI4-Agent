"""Actual selection-aware builder, protected completion and sidecar parser. Synthetic only."""
import argparse,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
p=argparse.ArgumentParser();p.add_argument('--source-root',type=Path,default=ROOT);p.add_argument('--output',type=Path,required=True);a=p.parse_args();out=a.output.resolve();out.mkdir(parents=True,exist_ok=False)
file=a.source_root/'src/plugin/adapter/offensive_binding.inc';s=file.read_text(encoding='ascii')if file.exists()else ''
def body(name):
 start=s.index(name);opening=s.index('{',start);end=opening+1;depth=1
 while depth:depth+=(s[end]=='{')-(s[end]=='}');end+=1
 return s[start:end]
if 'g_offStrictSelection'not in s:text='#include <stdio.h>\nint main(){puts("SELECTED_OFFENSIVE_UNAVAILABLE fixture_only=1");return 1;}\n'
else:
 actual=body('void* OffensiveCommand(').replace('(g_base+0x18406b0)','(uintptr_t)&Factory').replace('(g_base+0x1839a50)','(uintptr_t)&Ctor')+'\n'+body('int OffensiveCreated(')
 text=r"""#include <cstdint>
#include <cstdio>
#include <cstring>
#include <vector>
#include <set>
#include <map>
#include <array>
#include <algorithm>
#include <cstdlib>
/* PROTOCOL */
struct MilitaryView{};struct ArmyTarget{uint64_t id=1;uintptr_t object=0x1234;std::vector<uint64_t> units;};
struct OffensiveChoice{unsigned parent=11,province=6364,controller=25;uintptr_t parentObject=0x2345;};
struct FrontNativeArray{uintptr_t* data;unsigned capacity,count;uintptr_t allocator;};
struct OffensiveNode{unsigned id=0,kind=2;bool auxiliary=false;std::vector<unsigned> provinces;std::vector<uint64_t> assigned;};
using BYTE=unsigned char;
static ArmyTarget army;static OffensiveChoice choice;static std::vector<uint64_t> intended;static std::array<BYTE,0x70> buffer;static std::vector<uint64_t> refs;static unsigned target;static int fault=0,allocations=0,releases=0;
static uintptr_t MilitaryUnitAddress(const MilitaryView&,uint64_t id){if(fault==8)return 0;for(size_t i=0;i<army.units.size();++i)if(army.units[i]==id)return 0x1000+i*8;return 0;}
static void* Factory(){if(fault==1)return nullptr;++allocations;buffer.fill(0);return buffer.data();}
static void* Ctor(void* p,void* group,void* targets,void* parent,void* units,unsigned char a,unsigned char b,unsigned char c,void* selected){
 struct T{unsigned* data;unsigned capacity,count;uintptr_t allocator;};auto* t=(T*)targets;auto* u=(FrontNativeArray*)units;
 if((uintptr_t)group!=army.object||group!=selected||(uintptr_t)parent!=choice.parentObject||a||b||c||t->count!=1||u->count!=intended.size())abort();
 for(size_t i=0;i<intended.size();++i)if(u->data[i]!=MilitaryUnitAddress(MilitaryView{},intended[i]))abort();
 refs=intended;if(fault==6&&refs.size()>1)refs.back()=refs.front();target=*t->data;
 *(uint64_t*)((BYTE*)p+0x28)=fault==2?9:army.id;*(uint64_t*)((BYTE*)p+0x30)=army.id;*(uintptr_t*)((BYTE*)p+0x38)=(uintptr_t)refs.data();*(unsigned*)((BYTE*)p+0x44)=fault==3?0:(unsigned)refs.size();*(uintptr_t*)((BYTE*)p+0x50)=(uintptr_t)&target;*(unsigned*)((BYTE*)p+0x5c)=1;*(unsigned*)((BYTE*)p+0x68)=choice.parent;((BYTE*)p)[0x6c]=fault==4?1:0;return p;
}
static bool ResearchObject(uintptr_t,unsigned){return fault!=5;}
static bool Read(const void* p,void* out,size_t n){if(fault==7)return false;memcpy(out,p,n);return true;}
static bool Ptr(const void* p,uintptr_t& out){return Read(p,&out,8);}static void ConstructionRelease(void*){++releases;}
static bool g_offStrictSelection=true;static std::set<uint64_t> g_offSelected;static std::map<unsigned,std::set<uint64_t>> g_offUnselected;
static uint64_t g_offExpectedArmy=1;static unsigned g_offTarget=6364,g_offParent=11;static std::set<unsigned> g_offBefore={1,11};static std::vector<OffensiveNode> nodes;
static bool MilitaryRead(MilitaryView&){return true;}static bool ArmyTargets(const MilitaryView&,std::vector<ArmyTarget>& out){out={army};return true;}
static bool OffensiveRead(const MilitaryView&,const ArmyTarget&,std::vector<OffensiveNode>& out){out=nodes;return true;}
/* ACTUAL */
#define CHECK(x) do{if(!(x)){printf("FAIL line=%d\n",__LINE__);return 1;}++cases;}while(0)
int main(){int cases=0;MilitaryView view;army.units={1,2,3,4,5,0x459400001269ull};std::vector<uint64_t> selected={3,4,5,0x459400001269ull};intended=selected;
 for(fault=0;fault<=8;++fault){int before=allocations;void* p=OffensiveCommand(view,army,choice,&selected);if(fault==0){CHECK(p);CHECK(*(unsigned*)((BYTE*)p+0x44)==4);ConstructionRelease(p);}else CHECK(!p);CHECK(allocations==releases);}
 fault=0;for(auto bad:std::vector<std::vector<uint64_t>>{{},{3,3},{9},{0}}){CHECK(!OffensiveCommand(view,army,choice,&bad));CHECK(allocations==releases);}
 intended=army.units;void* legacy=OffensiveCommand(view,army,choice);CHECK(legacy);CHECK(*(unsigned*)((BYTE*)legacy+0x44)==6);ConstructionRelease(legacy);
 g_offSelected={selected.begin(),selected.end()};g_offUnselected={{1,{1,2}},{11,{}}};
 nodes={{1,2,false,{11251},{1,2}},{11,2,false,{3277},selected},{12,2,true,{6364},{}},{13,2,false,{6364},selected}};
 CHECK(OffensiveCreated()==1);auto baseline=nodes;nodes[3].assigned=army.units;CHECK(OffensiveCreated()==-1);nodes=baseline;nodes[0].assigned.clear();CHECK(OffensiveCreated()==-1);nodes=baseline;nodes[1].assigned.push_back(1);CHECK(OffensiveCreated()==-1);nodes=baseline;nodes.erase(nodes.begin()+1);CHECK(OffensiveCreated()==-1);
 OsHeader h={OS_MAGIC,1,88,4,100,200,2,9,1,3};uint64_t list[4]={3,4,5,6};CHECK(OsValid(&h,list,88,100,200,2,9,1,3));
 for(int i=0;i<11;++i){auto bad=h;if(i==0)bad.magic=0;if(i==1)bad.version=2;if(i==2)bad.count=0;if(i==3)bad.count=4097;if(i==4)bad.request++;if(i==5)bad.instance++;if(i==6)bad.world++;if(i==7)bad.revision++;if(i==8)bad.army++;if(i==9)bad.choice++;if(i==10)bad.bytes--;CHECK(!OsValid(&bad,list,88,100,200,2,9,1,3));}
 CHECK(!OsValid(&h,list,89,100,200,2,9,1,3));list[0]=0;CHECK(!OsValid(&h,list,88,100,200,2,9,1,3));
 printf("SELECTED_OFFENSIVE_ACTUAL_BUILDER_PROTECTION_PROTOCOL_OK cases=%d fixture_only=1\n",cases);return 0;}
""".replace('/* ACTUAL */',actual).replace('/* PROTOCOL */','#include "'+str(a.source_root/'src/plugin/agent_bridge/selection_protocol.h').replace('\\','/')+'"\n')
(out/'fixture.cpp').write_text(text,encoding='ascii')
def run(cmd):
 v=subprocess.run(cmd,cwd=out,capture_output=True,timeout=180);return dict(command=cmd,exit=v.returncode,stdout=v.stdout.decode('utf-8','replace'),stderr=v.stderr.decode('utf-8','replace'))
vc='C:/Program Files/Microsoft Visual Studio/2022/Community/VC/Auxiliary/Build/vcvars64.bat';b=run('cmd /d /s /c "'+f'"{vc}" >nul && cl /nologo /EHsc /std:c++17 /W4 fixture.cpp /Fe:fixture.exe /Fo:fixture.obj'+'"');v=run([str(out/'fixture.exe')])if b['exit']==0 else b
(out/'result.json').write_text(json.dumps(dict(build=b,result=v),indent=2));print(v['stdout'],end='');print(v['stderr'],end='');raise SystemExit(v['exit'])

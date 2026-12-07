"""Actual own-combat collection/side checks; original getters mocked, not live ABI."""
import argparse,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
p=argparse.ArgumentParser();p.add_argument('--source-root',type=Path,default=ROOT);p.add_argument('--output',type=Path,required=True);a=p.parse_args();out=a.output.resolve();out.mkdir(parents=True,exist_ok=False)
f=a.source_root/'src/plugin/adapter/combat_context.inc';s=f.read_text(encoding='ascii')if f.exists()else ''
def body(name):
 start=s.index(name);opening=s.index('{',start);end=opening+1;depth=1
 while depth:depth+=(s[end]=='{')-(s[end]=='}');end+=1
 return s[start:end]
if 'bool CombatContextRead('not in s:text='#include <stdio.h>\nint main(){puts("COMBAT_CONTEXT_UNAVAILABLE fixture_only=1");return 1;}\n'
else:
 struct=s[s.index('struct CombatContextRow'):s.index('bool CombatContextBindings()')]
 actual='\n'.join(body(n)for n in ['bool CombatContextLimits(','bool CombatContextListSafe(','bool CombatContextSides(','bool CombatContextCountry(','bool CombatContextRead(','bool CombatContextSignature(']).replace('(g_base+containsRva)','(uintptr_t)&Contains').replace('(g_base+resolver)','(uintptr_t)&Resolve')
 text=r"""#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cstdint>
#include <algorithm>
#include <vector>
#include <map>
#include <set>
#include <string>
using BYTE=unsigned char;using DWORD=unsigned long;
static std::string g_sha="old";static bool AgentVersionNew(const char* s){return !std::strcmp(s,"new");}
#define __fastcall
struct U{uint64_t id;};struct MilitaryView{struct{unsigned country=1;}own;std::vector<U> units;};
static BYTE units[2][0x200],combat[0x80],side[2][0x100],province[0x100],geometry[0x100],terrain[8];static uintptr_t refs[2][2];static bool bound=true,readable=true,resolved=true;
static bool Read(const void* p,void* out,size_t n){if(!readable)return false;memcpy(out,p,n);return true;}static bool Ptr(const void* p,uintptr_t& out){return Read(p,&out,8);}
static bool ResearchObject(uintptr_t p,unsigned type){return p&&*(uint64_t*)p==type;}
static bool CombatContextBindings(){return bound;}
static uintptr_t MilitaryUnitAddress(const MilitaryView&,uint64_t id){return id>=1&&id<=2?(uintptr_t)units[id-1]:0;}
static bool NeighborProvince(const MilitaryView&,unsigned id,uintptr_t& out){out=(uintptr_t)province;return id==6364;}
static void* Resolve(const uint64_t* id){return resolved&&*id==0x4450000003eull?combat+0x10:nullptr;}
static unsigned char Contains(void* p,const unsigned* country){return p==side[0]+0x38&&*country==1;}
/* ACTUAL */
#define CHECK(x) do{if(!(x)){printf("FAIL line=%d\n",__LINE__);return 1;}++cases;}while(0)
static void Reset(){memset(units,0,sizeof(units));memset(combat,0,sizeof(combat));memset(side,0,sizeof(side));memset(province,0,sizeof(province));memset(geometry,0,sizeof(geometry));bound=readable=resolved=true;
 *(uint64_t*)combat=AgentVersionNew(g_sha.c_str())?0x2a237b8:0x29a83d8;*(uint64_t*)(combat+0x18)=0x4450000003eull;
 for(unsigned i=0;i<2;++i){*(uint64_t*)side[i]=AgentVersionNew(g_sha.c_str())?0x2a236a0:0x29a82c0;*(uintptr_t*)(side[i]+0x18)=(uintptr_t)combat;side[i][0xd8]=i?0:1;*(uintptr_t*)(combat+0x28+i*8)=(uintptr_t)side[i];refs[i][0]=(uintptr_t)combat;*(uintptr_t*)(units[i]+0x1a8)=(uintptr_t)refs[i];*(unsigned*)(units[i]+0x1b0)=1;*(unsigned*)(units[i]+0x1b4)=1;}
 *(uintptr_t*)(combat+0x38)=(uintptr_t)province;*(unsigned*)(province+0xa4)=6364;*(uintptr_t*)(province+0xb8)=(uintptr_t)geometry;*(uintptr_t*)(geometry+0xa8)=(uintptr_t)terrain;*(uint64_t*)terrain=AgentVersionNew(g_sha.c_str())?0x2a3b470:0x29c0ea0;}
int main(){int cases=0;for(int version=0;version<2;++version){g_sha=version?"new":"old";MilitaryView view;view.units={{1},{2}};Reset();std::vector<CombatContextRow> rows;CHECK(CombatContextRead(view,rows));CHECK(rows.size()==1&&rows[0].own.size()==2&&rows[0].province==6364&&rows[0].id==0x4450000003eull&&rows[0].side==1);
 for(int fault=0;fault<12;++fault){Reset();if(fault==0)bound=false;if(fault==1)readable=false;if(fault==2)*(unsigned*)(units[0]+0x1b4)=129;if(fault==3)*(unsigned*)(units[0]+0x1b0)=0;if(fault==4)*(uint64_t*)combat=0x999;if(fault==5)*(uintptr_t*)(side[0]+0x18)=0;if(fault==6)side[1][0xd8]=1;if(fault==7)resolved=false;if(fault==8)*(unsigned*)(province+0xa4)=1;if(fault==9)*(uint64_t*)terrain=0;if(fault==10)*(uint64_t*)(combat+0x18)=0;if(fault==11){*(unsigned*)(units[0]+0x1b0)=2;*(unsigned*)(units[0]+0x1b4)=2;refs[0][1]=(uintptr_t)combat;}rows.clear();CHECK(!CombatContextRead(view,rows));}
 Reset();*(unsigned*)(units[0]+0x1b4)=0;*(unsigned*)(units[1]+0x1b4)=0;rows.clear();CHECK(CombatContextRead(view,rows)&&rows.empty());
 CHECK(CombatContextLimits(128,128));CHECK(!CombatContextLimits(129,129));CHECK(!CombatContextLimits(2,1));
 Reset();uint64_t hash=1;CHECK(CombatContextSignature(view,hash)&&hash!=1);
 if(version){Reset();uintptr_t node[3]={1,0,0};node[2]=(uintptr_t)node;*(uintptr_t*)(side[0]+0x38)=(uintptr_t)node;rows.clear();CHECK(!CombatContextRead(view,rows));}
 }printf("COMBAT_CONTEXT_ACTUAL_OWN_COLLECTION_SIDE_ID_BOUNDS_OK cases=%d fixture_only=1\n",cases);return 0;}
""".replace('/* ACTUAL */',struct+actual)
(out/'fixture.cpp').write_text(text,encoding='ascii')
def run(cmd):
 v=subprocess.run(cmd,cwd=out,capture_output=True,timeout=180);return dict(command=cmd,exit=v.returncode,stdout=v.stdout.decode('utf-8','replace'),stderr=v.stderr.decode('utf-8','replace'))
vc='C:/Program Files/Microsoft Visual Studio/2022/Community/VC/Auxiliary/Build/vcvars64.bat';b=run('cmd /d /s /c "'+f'"{vc}" >nul && cl /nologo /EHsc /std:c++17 /W4 fixture.cpp /Fe:fixture.exe /Fo:fixture.obj'+'"');v=run([str(out/'fixture.exe')])if b['exit']==0 else b
(out/'result.json').write_text(json.dumps(dict(build=b,result=v),indent=2));print(v['stdout'],end='');print(v['stderr'],end='');raise SystemExit(v['exit'])

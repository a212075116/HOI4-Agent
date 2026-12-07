"""Actual declaration builder, choice binding and quote context; synthetic seam, not live war."""
import argparse,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
p=argparse.ArgumentParser();p.add_argument('--source-root',type=Path,default=ROOT);p.add_argument('--output',type=Path,required=True);a=p.parse_args();out=a.output.resolve();out.mkdir(parents=True,exist_ok=False)
file=a.source_root/'src/plugin/adapter/declaration_binding.inc';src=file.read_text(encoding='ascii')if file.exists()else ''
def body(name):
 start=src.index(name);opening=src.index('{',start);depth=1;end=opening+1
 while depth:depth+=(src[end]=='{')-(src[end]=='}');end+=1
 return src[start:end]
if 'void* DeclarationAction('not in src:text='#include <stdio.h>\nint main(){puts("DECLARATION_UNAVAILABLE fixture_only=1");return 1;}\n'
else:
 actual='\n'.join(body(n)for n in ['void* DeclarationAction(','bool DeclarationChoiceInput(','bool DeclarationQuoteInput(','int DeclarationCompleted('])
 actual=actual.replace('g_base+0x21c9af0','(BYTE*)&Allocate').replace('g_base+0x10f9bd0','(BYTE*)&Construct')
 text=r"""#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cstdint>
#define __fastcall
using BYTE=unsigned char;
struct ResearchView{unsigned country=1;uintptr_t owner=11;};
static BYTE* g_base;static int mode=0,allocations=0,releases=0;
void* Allocate(size_t n){if(mode==1)return nullptr;if(n!=0x88)abort();++allocations;return calloc(1,n);}
void* Construct(void* p){auto b=(BYTE*)p;*(unsigned*)(b+8)=mode==3?0:0x277f;b[0x70]=mode==4?1:0;b[0x71]=mode==5?0:1;b[0x80]=mode==6?1:0;*(uint64_t*)(b+0x78)=0;return p;}
bool ResearchObject(uintptr_t,unsigned t){return mode!=2&&t==0x298b820;}
bool Read(const void* p,void* b,size_t n){if(mode==7)return false;memcpy(b,p,n);return true;}
void ConstructionRelease(void* p){if(p){++releases;free(p);}}
static unsigned g_declaredTarget=25,g_declaredCountry=1;
static bool bound=true,forwardWar=false,reverseWar=false,anyWar=false;static unsigned currentCountry=1;
bool DeclarationBindings(){return bound;}
bool ResearchCurrent(ResearchView& out){out.country=currentCountry;out.owner=11;return true;}
bool WarCountry(const ResearchView&,unsigned target,uintptr_t& out){out=22;return target==25;}
bool DeclarationPairWar(const ResearchView& own,unsigned,bool& out){out=own.country==1?forwardWar:reverseWar;return true;}
bool WarContextRead(uintptr_t,int& out){out=anyWar?1:0;return true;}
/* ACTUAL */
#define CHECK(x) do{if(!(x)){printf("FAIL line=%d\n",__LINE__);return 1;}++cases;}while(0)
int main(){int cases=0;ResearchView own;uint64_t goal=0x1234000042ull;
 for(mode=0;mode<=7;++mode){auto p=(BYTE*)DeclarationAction(own,25,goal,60772057);if(mode==0){CHECK(p);CHECK(*(unsigned*)(p+0x14)==1&&*(unsigned*)(p+0x18)==1);CHECK(*(unsigned*)(p+0x1c)==25&&*(unsigned*)(p+0x20)==25);CHECK(*(uint64_t*)(p+0x78)==goal);CHECK(*(int*)(p+0x30)==60772057&&*(int*)(p+0x48)==60772057);CHECK(!p[0x70]&&p[0x71]==1&&!p[0x80]);ConstructionRelease(p);}else CHECK(!p);CHECK(allocations==releases);}
 mode=0;CHECK(!DeclarationAction(own,1,goal,60772057));CHECK(!DeclarationAction(own,0,goal,60772057));CHECK(!DeclarationAction(own,32768,goal,60772057));CHECK(!DeclarationAction(own,25,goal,0));own.country=0;CHECK(!DeclarationAction(own,25,goal,1));own.country=1;
 for(unsigned actor=0;actor<=2;++actor)for(unsigned target=0;target<=3;++target)for(unsigned source=0;source<=2;++source)for(unsigned victim=0;victim<=3;++victim)CHECK(DeclarationChoiceInput(actor,target,1,source,victim,goal)==(actor&&target&&actor!=target&&source==actor&&victim==target));
 CHECK(!DeclarationChoiceInput(1,25,0,1,25,goal));CHECK(!DeclarationChoiceInput(1,25,1025,1,25,goal));CHECK(!DeclarationChoiceInput(1,25,1,1,25,0));CHECK(DeclarationChoiceInput(1,25,1,1,25,goal));
 CHECK(DeclarationQuoteInput(3,3,8,8,25,25,100,100));CHECK(!DeclarationQuoteInput(3,4,8,8,25,25,100,100));CHECK(!DeclarationQuoteInput(3,3,8,9,25,25,100,100));CHECK(!DeclarationQuoteInput(3,3,8,8,25,26,100,100));CHECK(!DeclarationQuoteInput(3,3,8,8,25,25,100,101));CHECK(!DeclarationQuoteInput(0,0,8,8,25,25,100,100));
 for(int f=0;f<2;++f)for(int r=0;r<2;++r)for(int a=0;a<2;++a){forwardWar=f;reverseWar=r;anyWar=a;CHECK(DeclarationCompleted(25)==(f&&r&&a));}
 CHECK(DeclarationCompleted(26)==-1);bound=false;CHECK(DeclarationCompleted(25)==-1);bound=true;currentCountry=2;CHECK(DeclarationCompleted(25)==-1);
 printf("DECLARATION_ACTUAL_BUILD_CHOICE_QUOTE_OK cases=%d fixture_only=1\n",cases);return 0;}
""".replace('/* ACTUAL */',actual)
(out/'fixture.cpp').write_text(text,encoding='ascii')
def run(cmd):
 v=subprocess.run(cmd,cwd=out,capture_output=True,timeout=180);return dict(command=cmd,exit=v.returncode,stdout=v.stdout.decode('utf-8','replace'),stderr=v.stderr.decode('utf-8','replace'))
vc='C:/Program Files/Microsoft Visual Studio/2022/Community/VC/Auxiliary/Build/vcvars64.bat';b=run('cmd /d /s /c "'+f'"{vc}" >nul && cl /nologo /EHsc /std:c++17 /W4 fixture.cpp /Fe:fixture.exe /Fo:fixture.obj'+'"');v=run([str(out/'fixture.exe')])if b['exit']==0 else b
(out/'result.json').write_text(json.dumps(dict(build=b,result=v),indent=2));print(v['stdout'],end='');print(v['stderr'],end='');raise SystemExit(v['exit'])

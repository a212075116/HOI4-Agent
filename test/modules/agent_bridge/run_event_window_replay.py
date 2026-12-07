"""Compile actual event selection/completion bodies against a synthetic native-handler seam."""
import argparse,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];p=argparse.ArgumentParser();p.add_argument('--source-root',type=Path,default=ROOT);p.add_argument('--output',type=Path,required=True);a=p.parse_args();a.output.mkdir(parents=True,exist_ok=False)
source=a.source_root/'src/plugin/adapter/event_binding.inc';s=source.read_text(encoding='ascii')if source.exists()else ''
def body(name):
 start=s.index('int '+name+'(');opening=s.index('{',start);depth=1;end=opening+1
 while depth:
  depth+=(s[end]=='{')-(s[end]=='}');end+=1
 return s[start:end]
if 'bool EventWindowRead(' not in s:text='#include <stdio.h>\nint main(){puts("EVENT_WINDOW_LIFECYCLE_UNAVAILABLE fixture_only=1");return 1;}\n'
else:
 actual=(body('EventsChoose')+'\n'+body('EventsChosen')).replace('(g_base+0x1239aa0)','(uintptr_t)&MockHandler')
 text=r'''#include <cstdio>
#include <cstring>
#include <cstdint>
#include <vector>
#include <array>
#include <cstdlib>
struct EventRow{unsigned id=28;uintptr_t event=0x111;};
struct EventWindowRow{unsigned id=28,country=1,scope_country=1;uintptr_t object=0,event=0x111;unsigned char active=1;};
struct EventView{struct{unsigned country=1;}own;std::vector<EventRow> rows;};
static bool pending=true,allowed=true,readable=true;static unsigned calls=0;
static std::vector<EventWindowRow> windows;static std::array<unsigned char,0x1290> storage;
static bool EventsCurrent(EventView& v){if(pending)v.rows.push_back(EventRow{});return true;}
static bool EventWindowRead(std::vector<EventWindowRow>& v){v=windows;return readable;}
static bool EventOption(const EventRow&,unsigned i,uintptr_t& option,bool& can){option=0x222;can=allowed;return i==1;}
static bool Read(const void* p,void* out,size_t n){memcpy(out,p,n);return true;}
static void MockHandler(void* w,void* payload){if(((uintptr_t*)payload)[1]!=0x222)abort();++calls;pending=false;((unsigned char*)w)[0x338]=0;}
/* ACTUAL */
static void Reset(){pending=allowed=readable=true;calls=0;storage.fill(0);storage[0x338]=1;windows={EventWindowRow{28,1,1,(uintptr_t)storage.data(),0x111,1}};}
static void Check(bool x){if(!x)abort();}
int main(){
 Reset();Check(EventsChoose(28,1)==1&&calls==1&&!storage[0x338]);Check(EventsChosen(28)==0);windows.clear();Check(EventsChosen(28)==1);Check(!EventsChoose(28,1)&&calls==1);
 Reset();windows[0].country=38;Check(EventsChoose(28,1)==1&&calls==1);
 Reset();windows.clear();Check(!EventsChoose(28,1)&&!calls);
 Reset();windows[0].scope_country=2;Check(!EventsChoose(28,1)&&!calls);
 Reset();windows[0].event=0x333;Check(!EventsChoose(28,1)&&!calls);
 Reset();windows.push_back(windows[0]);Check(!EventsChoose(28,1)&&!calls);
 Reset();windows[0].active=0;Check(!EventsChoose(28,1)&&!calls);
 Reset();allowed=false;Check(!EventsChoose(28,1)&&!calls);
 Reset();readable=false;Check(!EventsChoose(28,1)&&!calls);pending=false;Check(EventsChosen(28)==-1);
 Reset();Check(!EventsChoose(29,1)&&!calls);Check(!EventsChoose(28,2)&&!calls);
 puts("EVENT_WINDOW_NATIVE_HANDLER_AND_COMPLETION_OK cases=12 fixture_only=1");return 0;
}
'''.replace('/* ACTUAL */',actual)
(a.output/'fixture.cpp').write_text(text,encoding='ascii');vc='C:/Program Files/Microsoft Visual Studio/2022/Community/VC/Auxiliary/Build/vcvars64.bat'
def run(cmd):
 v=subprocess.run(cmd,cwd=a.output,capture_output=True);return dict(command=cmd,exit=v.returncode,stdout=v.stdout.decode('utf-8',errors='replace'),stderr=v.stderr.decode('utf-8',errors='replace'))
build=run('cmd /d /s /c "'+f'"{vc}" >nul && cl /nologo /EHsc /std:c++17 /W4 fixture.cpp /Fe:fixture.exe /Fo:fixture.obj'+'"');result=run([str((a.output/'fixture.exe').resolve())])if build['exit']==0 else build;(a.output/'result.json').write_text(json.dumps(dict(build=build,result=result),indent=2));print(result['stdout'],end='');print(result['stderr'],end='');raise SystemExit(result['exit'])

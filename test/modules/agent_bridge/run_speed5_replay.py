import argparse,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
p=argparse.ArgumentParser();p.add_argument('--source-root',type=Path,default=ROOT);p.add_argument('--output',type=Path,required=True);a=p.parse_args();root=a.source_root.resolve();out=a.output.resolve()
if out.exists() or not out.is_relative_to(ROOT/'test/reports'):raise SystemExit('FRESH_PRIVATE_OUTPUT_REQUIRED')
out.mkdir(parents=True)
def function(text,name):
 start=text.index(name);start=text.rfind('\n',0,start)+1;end=text.index('{',start)+1;depth=1
 while depth:depth+=(text[end]=='{')-(text[end]=='}');end+=1
 return text[start:end]
source=(root/'src/plugin/adapter/native_adapter.cpp').read_text(encoding='ascii') if (root/'src/plugin/adapter/native_adapter.cpp').exists()else ''
available='int NativeAdapter_TimeSpeedFive('in source and 'int NativeAdapter_TimeArmHours('in source
fixture=r'''
#include <windows.h>
#include <stdio.h>
#include <stdint.h>
#include <string.h>
static bool ready=true,objectReady=true,alarmReady=true;
static unsigned calls,level,notify,alarmCalls;
static BYTE world[4096],other[4096];static uintptr_t state=(uintptr_t)world,g_timeAlarmState;
static BYTE* g_base;static DWORD g_timeAlarm;static struct {DWORD speed;}g_time;
static void __fastcall SetSpeed(void*,int s,int n){++calls;level=s;notify=n;}
static void __fastcall SetAlarm(void* s,int n){++alarmCalls;memcpy((BYTE*)s+0x928,&n,4);}
static bool TimeObject(void*& out){out=world;return objectReady;}
static bool TimeReady(void*){return ready;}
static bool TimeAlarmBindings(){return alarmReady;}
static unsigned NativeAdapter_Symbol(int){return 0;}
#define NSY_GAMESTATE 0
static bool Ptr(const void*,uintptr_t& out){out=state;return true;}
static bool Read(const void* p,void* out,size_t n){memcpy(out,p,n);return true;}
FUNCTIONS
int main(){
 unsigned checks=0;int errors=0;
 #define CHECK(x) do{++checks;if(!(x)){++errors;printf("FAIL line=%d\n",__LINE__);}}while(0)
 g_base=(BYTE*)SetSpeed;CHECK(NativeAdapter_TimeSpeedFive()==1);CHECK(calls==1 && level==4 && notify==1);
 ready=false;CHECK(!NativeAdapter_TimeSpeedFive() && calls==1);ready=true;objectReady=false;CHECK(!NativeAdapter_TimeSpeedFive() && calls==1);objectReady=true;
 g_base=(BYTE*)SetAlarm;
 CHECK(TimeArmHours(13));CHECK(alarmCalls==1 && g_timeAlarmState==state);CHECK(!TimeArmHours(1) && alarmCalls==1);
 CHECK(TimeArmHours(0));CHECK(alarmCalls==2 && !g_timeAlarmState);CHECK(TimeArmHours(0) && alarmCalls==2);
 CHECK(!TimeArmHours(25));int n=2;memcpy(world+0x928,&n,4);CHECK(!TimeArmHours(1) && alarmCalls==2);n=0;memcpy(world+0x928,&n,4);
 alarmReady=false;CHECK(!TimeArmHours(1));alarmReady=true;
 CHECK(TimeArmHours(24));state=(uintptr_t)other;CHECK(!TimeArmHours(0) && alarmCalls==3 && !g_timeAlarmState);
 printf("speed5-and-native-alarm checks=%u failed=%d native_speed_index=4 synthetic_only=1\n",checks,errors);return errors?2:0;
}
'''
if available:
 binding=(root/'src/plugin/adapter/time_binding.inc').read_text(encoding='ascii')
 fixture=fixture.replace('FUNCTIONS',function(source,'int NativeAdapter_TimeSpeedFive(')+'\n'+function(binding,'bool TimeArmHours('))
else:fixture='#include <stdio.h>\nint main(){puts("speed5-and-native-alarm unavailable=1 SOURCE_MISSING synthetic_only=1");return 1;}\n'
(out/'fixture.cpp').write_text(fixture,encoding='ascii')
def run(command):
 x=subprocess.run(command,cwd=out,capture_output=True,timeout=180);return dict(command=command,exit=x.returncode,stdout=x.stdout.decode('utf-8','replace'),stderr=x.stderr.decode('utf-8','replace'))
vc='C:/Program Files/Microsoft Visual Studio/2022/Community/VC/Auxiliary/Build/vcvars64.bat'
build=run('cmd /d /s /c "'+f'"{vc}" >nul && cl /nologo /EHsc /std:c++17 /O2 fixture.cpp /Fe:fixture.exe /Fo:fixture.obj'+'"');result=run([str(out/'fixture.exe')])if not build['exit']else build
(out/'result.json').write_text(json.dumps(dict(build=build,result=result,scope='Exact production speed setter and alarm ownership function bodies, synthetic dependencies; not a live game test'),indent=2),encoding='utf-8')
print(json.dumps(result));raise SystemExit(result['exit'])

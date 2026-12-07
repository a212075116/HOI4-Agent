import argparse
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[3]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-root", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root, output = args.source_root.resolve(), args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    source = (root / "src/plugin/SDK_RVA/gamedate/gamedate.c").read_text(encoding="ascii")
    start = source.index("int GameDate_DecodeRaw(")
    body = source.index("{", start)
    level, end = 1, body + 1
    while level:
        level += (source[end] == "{") - (source[end] == "}")
        end += 1
    calendar = re.search(r"static const int kGregorianMonthDayCounts\[12\] = \{[^;]+;", source)[0]
    base = re.search(r"#define GD_BASE_HOURS[^\n]+", source)[0]
    fixture = r'''
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdint.h>
#include <stdio.h>
#include "ADAPTER"
#include "OBSERVER_HEADER"
static unsigned char bytes[16];
static unsigned char __fastcall Single(void* object){(void)object;return 0;}
static void* table[3]={NULL,NULL,(void*)Single};
static void** network=table;
static struct{void* pad;void* network;} manager={NULL,&network};
static void* managerPointer=&manager;
int NativeAdapter_GroupReady(int group){(void)group;return 1;}
unsigned int NativeAdapter_Symbol(int symbol){(void)symbol;return (unsigned int)((uintptr_t)&managerPointer-(uintptr_t)GetModuleHandleW(NULL));}
unsigned int NativeAdapter_Field(int field){(void)field;return 8;}
int NativeMemory_IsReadable(const void* p,size_t n){return p!=NULL&&n!=0;}
unsigned char* GameDate_GameState(void){return bytes;}
int GameDate_GetRaw(void){return 60759371;}
int NativeAdapter_ReadPlayerCountry(unsigned int* country){*country=38;return APC_READY;}
void* NativeAdapter_ObservationLoadTarget(void){return NULL;}
void* NativeAdapter_ObservationDestroyTarget(void){return NULL;}
int NativeAdapter_IsCurrentApp(void* object){return object!=NULL;}
static unsigned fixturePaused=1;
int NativeAdapter_TimeRead(unsigned int* paused){*paused=fixturePaused;return 1;}
int NativeAdapter_TimePause(unsigned int paused){fixturePaused=paused;return 1;}
int NativeAdapter_TimeSpeedOne(void){return 1;}
int NativeAdapter_PoliticsSignature(unsigned long long* out){(void)out;return 0;}
int NativeAdapter_PoliticsJson(const char* path){(void)path;return 0;}
int NativeAdapter_PoliticsSelect(unsigned index){(void)index;return 0;}
int NativeAdapter_PoliticsSelected(unsigned index){(void)index;return -1;}
int NativeAdapter_TimeSpeedFive(void){return 1;}
int NativeAdapter_TimeArmHours(unsigned hours){return hours<=24;}
int NativeAdapter_TimeCanControl(void){return 1;}
int NativeAdapter_CampaignLoadReady(void){return 0;}
int NativeAdapter_CampaignLoad(unsigned slot){(void)slot;return 0;}
int NativeAdapter_CampaignResume(void){return 0;}
int NativeAdapter_CampaignSaveReady(void){return 0;}
int NativeAdapter_CampaignSave(unsigned slot){(void)slot;return 0;}
int NativeAdapter_MilitaryCancelReady(void){return 0;}
int NativeAdapter_MilitaryCancel(unsigned serial){(void)serial;return 0;}
int NativeAdapter_MilitaryCancelled(unsigned serial){(void)serial;return 0;}
int NativeAdapter_MilitaryOrdinaryReady(void){return 0;}
int NativeAdapter_MilitaryOrdinary(unsigned serial,unsigned target,unsigned attack){(void)serial;(void)target;(void)attack;return 0;}


static unsigned fixtureResearchEnabled,fixtureResearchTechnology;
static unsigned fixtureConstructionEnabled,fixtureConstructionQueued;
static unsigned fixtureInventoryEnabled;
int NativeAdapter_InventorySignature(unsigned long long* out){if(!fixtureInventoryEnabled)return 0;*out=700;return 1;}
int NativeAdapter_InventoryJson(const char* path){FILE* f=NULL;if(!fixtureInventoryEnabled||fopen_s(&f,path,"wb")||!f)return 0;fputs("{}",f);fclose(f);return 1;}
static unsigned fixtureMilitaryEnabled;
int NativeAdapter_MovementReady(void){return fixtureMilitaryEnabled;}
static unsigned fixtureRedeployTarget;
int NativeAdapter_MilitaryRedeploy(unsigned serial,unsigned target){if(!fixtureMilitaryEnabled||serial!=1||
#ifdef NATIVE_AGENT_MILITARY_CONTEXT_VERSION
(target!=2&&target!=3)
#else
 target!=2
#endif
)return 0;fixtureRedeployTarget=target;return 1;}
int NativeAdapter_MilitaryRedeployed(unsigned serial,unsigned target){return serial==1&&fixtureRedeployTarget==target;}

int NativeAdapter_MilitarySignature(unsigned long long* out){if(!fixtureMilitaryEnabled)return 0;*out=500;return 1;}
int NativeAdapter_MilitaryJson(const char* path){FILE* f=NULL;if(!fixtureMilitaryEnabled||fopen_s(&f,path,"wb")||!f)return 0;fputs("{}",f);fclose(f);return 1;}
static unsigned fixtureFocusEnabled,fixtureFocusSelected;
int NativeAdapter_FocusSignature(unsigned long long* out){if(!fixtureFocusEnabled)return 0;*out=400+fixtureFocusSelected;return 1;}
int NativeAdapter_FocusJson(const char* path){FILE* f=NULL;if(!fixtureFocusEnabled||fopen_s(&f,path,"wb")||!f)return 0;fputs("{}",f);fclose(f);return 1;}
int NativeAdapter_FocusSelect(unsigned index){if(!fixtureFocusEnabled||index!=1||fixtureFocusSelected)return 0;fixtureFocusSelected=index;return 1;}
int NativeAdapter_FocusSelected(unsigned index){return index==1&&fixtureFocusSelected==index;}
static unsigned fixtureProductionEnabled,fixtureProductionFactories,fixtureProductionCreated;
int NativeAdapter_ProductionSignature(unsigned long long* out){if(!fixtureProductionEnabled)return 0;*out=300+fixtureProductionFactories+fixtureProductionCreated;return 1;}
int NativeAdapter_ProductionJson(const char* path){FILE* file=NULL;if(!fixtureProductionEnabled||fopen_s(&file,path,"wb")||!file)return 0;fputs("{}",file);fclose(file);return 1;}
int NativeAdapter_ProductionAssign(unsigned line,unsigned factories){if(!fixtureProductionEnabled||line||factories>15)return 0;fixtureProductionFactories=factories;return 1;}
int NativeAdapter_ProductionAssigned(unsigned line,unsigned factories){return line==0&&fixtureProductionFactories==factories;}
int NativeAdapter_ProductionCreate(unsigned equipment){if(!fixtureProductionEnabled||equipment!=1||fixtureProductionCreated)return 0;fixtureProductionCreated=1;return 1;}
int NativeAdapter_ProductionCreated(unsigned equipment){return equipment==1&&fixtureProductionCreated;}
int NativeAdapter_ConstructionSignature(unsigned long long* out){if(!fixtureConstructionEnabled)return 0;*out=200+fixtureConstructionQueued;return 1;}
int NativeAdapter_ConstructionJson(const char* path){FILE* file=NULL;if(!fixtureConstructionEnabled||fopen_s(&file,path,"wb")||!file)return 0;fputs("{}",file);fclose(file);return 1;}
int NativeAdapter_ConstructionQueue(unsigned location,unsigned type){if(!fixtureConstructionEnabled||location!=1||type!=2||fixtureConstructionQueued)return 0;fixtureConstructionQueued=1;return 1;}
int NativeAdapter_ConstructionQueued(unsigned location,unsigned type){return location==1&&type==2&&fixtureConstructionQueued;}
int NativeAdapter_ResearchSignature(unsigned long long* out){if(!fixtureResearchEnabled)return 0;*out=100+fixtureResearchTechnology;return 1;}
int NativeAdapter_ResearchJson(const char* path){FILE* file=NULL;if(!fixtureResearchEnabled||fopen_s(&file,path,"wb")||!file)return 0;fputs("{}",file);fclose(file);return 1;}
int NativeAdapter_ResearchStart(unsigned slot,unsigned technology){if(!fixtureResearchEnabled||slot||technology!=7||fixtureResearchTechnology)return 0;fixtureResearchTechnology=technology;return 1;}
int NativeAdapter_ResearchSelected(unsigned slot,unsigned technology){return slot?0:fixtureResearchTechnology==technology;}
int InlineHook_Remove(void* target){(void)target;return 1;}
int InlineHook_InstallInto(void* target,void* detour,void** original){(void)target;(void)detour;(void)original;return 0;}
void NativeAdapter_Report(const char* name,int ok,const char* reason){(void)name;(void)ok;(void)reason;}
CALENDAR
BASE
DECODE
#include "OBSERVER_SOURCE"
int main(void){
 SetEnvironmentVariableW(L"HOI4_AGENT_BRIDGE_READONLY",L"1");
 AgentObservation_OnGameThread(GetCurrentThreadId());
 if(!g_view){puts("NO_SNAPSHOT");return 2;}
 printf("raw=%d observed=%d.%d.%d.%d expected_game_log=1936.1.1.12 synthetic_replay_of_live_raw=1\n",g_view->snapshot.raw,g_view->snapshot.year,g_view->snapshot.month,g_view->snapshot.day,g_view->snapshot.hour);
 return g_view->snapshot.year==1936&&g_view->snapshot.month==1&&g_view->snapshot.day==1&&g_view->snapshot.hour==12?0:1;
}
'''
    for key, value in {"ADAPTER": (root / "src/plugin/adapter/native_adapter.h").as_posix(), "OBSERVER_HEADER": (root / "src/plugin/agent_bridge/observation.h").as_posix(), "OBSERVER_SOURCE": (root / "src/plugin/agent_bridge/observation.c").as_posix(), "CALENDAR": calendar, "BASE": base, "DECODE": source[start:end]}.items():
        if key in ("CALENDAR", "BASE", "DECODE"):
            fixture = fixture.replace("\n" + key + "\n", "\n" + value + "\n")
        else:
            fixture = fixture.replace(chr(34) + key + chr(34), chr(34) + value + chr(34))
    (output / "fixture.c").write_text(fixture, encoding="ascii")
    vc = "C:/Program Files/Microsoft Visual Studio/2022/Community/VC/Auxiliary/Build/vcvars64.bat"
    command = 'cmd /d /s /c "' + f'"{vc}" >nul && cl /nologo /TC /O2 fixture.c /Fe:fixture.exe /Fo:fixture.obj /link advapi32.lib' + '"'

    def run(cmd):
        p = subprocess.run(cmd, cwd=output, capture_output=True, timeout=120)
        return dict(command=cmd, exit=p.returncode, stdout=p.stdout.decode("utf-8", "replace"), stderr=p.stderr.decode("utf-8", "replace"))

    build = run(command)
    result = run([str(output / "fixture.exe")]) if build["exit"] == 0 else build
    (output / "result.json").write_text(json.dumps({"build": build, "result": result}, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    raise SystemExit(result["exit"])


if __name__ == "__main__":
    main()

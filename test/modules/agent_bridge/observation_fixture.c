#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <string.h>
#include <stdint.h>
#include "../../../src/plugin/agent_bridge/campaign_slots.h"
#include "../../../src/plugin/adapter/native_adapter.h"
#include "../../../src/plugin/agent_bridge/observation.h"

static ULONGLONG clockValue,clockStep;
static int mode, rawReads, countryReads, checks, failed, rawOverride;
static unsigned char stateBytes[16];
static unsigned char __fastcall IsMultiplayer(void* self) { (void)self; return mode == 2; }
static void* networkTable[3] = {NULL, NULL, IsMultiplayer};
static void** networkObject = networkTable;
static struct {void* pad;void* network;} manager = {NULL, &networkObject};
static void* managerPointer = &manager;
static ULONGLONG RealClock(void) { return GetTickCount64(); }
static ULONGLONG FakeClock(void) { ULONGLONG value=clockValue;clockValue+=clockStep;return value; }
int NativeAdapter_GroupReady(int group) { (void)group; return mode != 1; }
unsigned int NativeAdapter_Symbol(int symbol) { (void)symbol; return (unsigned int)((uintptr_t)&managerPointer - (uintptr_t)GetModuleHandleW(NULL)); }
unsigned int NativeAdapter_Field(int field) { (void)field; return mode == 6 ? 0 : 8; }
int NativeMemory_IsReadable(const void* address, size_t bytes) { return address != NULL && bytes != 0; }
unsigned char* GameDate_GameState(void) { return mode == 3 ? NULL : stateBytes; }
int GameDate_GetRaw(void) { ++rawReads; if(mode == 4) return -1; return rawOverride?rawOverride:mode == 5 && rawReads > 1 ? 1001 : 1000; }
int GameDate_DecodeRaw(int raw,int* y,int* m,int* d,int* h) {
 (void)raw;if(mode == 7)RaiseException(0xC0000005,0,0,NULL);
 *y=1936;*m=1;*d=1;*h=12;return 1;
}
int NativeAdapter_ReadPlayerCountry(unsigned int* out) { ++countryReads;*out=0;if(mode==8)return APC_GETTER_CHANGED;if(mode==10)return APC_NO_COUNTRY;*out=mode==9?(unsigned int)(41+countryReads):42;return APC_READY; }
void* NativeAdapter_ObservationLoadTarget(void){return NULL;}
void* NativeAdapter_ObservationDestroyTarget(void){return NULL;}
int NativeAdapter_IsCurrentApp(void* object){return object!=NULL;}
int NativeAdapter_ObserverRestricted(void){return 0;}
int NativeAdapter_LimitedPlayerReady(void){return 1;}
int NativeAdapter_TemplateSupportDiagnosticAdd(unsigned a,unsigned b){(void)a;(void)b;return 0;}
int NativeAdapter_TemplateSupportDiagnosticAdded(unsigned a,unsigned b){(void)a;(void)b;return -1;}
int NativeAdapter_SupplyMotorSet(unsigned a,unsigned b){(void)a;(void)b;return 0;}
int NativeAdapter_SupplyMotorSelected(unsigned a,unsigned b){(void)a;(void)b;return -1;}
int NativeAdapter_OrdinaryOrderOptions(const char* p,unsigned long long id){(void)p;(void)id;return 0;}
int NativeAdapter_OffensiveCreateSelected(unsigned a,unsigned c,unsigned long long w,unsigned long long r,const unsigned long long* u,unsigned n){(void)a;(void)c;(void)w;(void)r;(void)u;(void)n;return 0;}
int NativeAdapter_PlanAssign(unsigned long long u,unsigned o){(void)u;(void)o;return 0;}
int NativeAdapter_PlanAssigned(unsigned long long u){(void)u;return -1;}
int NativeAdapter_PeacePending(void){return 0;}
int NativeAdapter_PopupsPending(void){return 0;}
int NativeAdapter_PeaceSelect(unsigned t,unsigned s,unsigned long long w,unsigned long long r){(void)t;(void)s;(void)w;(void)r;return 0;}
int NativeAdapter_PeaceSubmit(unsigned long long w,unsigned long long r){(void)w;(void)r;return 0;}
int NativeAdapter_PeaceDone(unsigned long long w,unsigned long long r){(void)w;(void)r;return 0;}
int NativeAdapter_PeaceSubmitted(void){return -1;}
int NativeAdapter_PeaceFinished(void){return -1;}
int NativeAdapter_DeclarationOptions(const char* p,unsigned t,unsigned long long w,unsigned long long r){(void)p;(void)t;(void)w;(void)r;return 0;}
int NativeAdapter_DeclareWar(unsigned t,unsigned i,unsigned long long w,unsigned long long r){(void)t;(void)i;(void)w;(void)r;return 0;}
int NativeAdapter_WarDeclared(unsigned t){(void)t;return -1;}
static unsigned fixturePaused=1;
static int fixtureCanControl=1;
int NativeAdapter_TimeRead(unsigned int* paused){*paused=fixturePaused;return 1;}
int NativeAdapter_TimePause(unsigned int paused){fixturePaused=paused;return 1;}
static unsigned fixtureMilitarySent,fixtureMilitaryConfirmed;
static unsigned fixtureDiplomacyEnabled,fixtureDiplomacyPresent,fixtureDiplomacyCalls;
static unsigned fixtureAdvisorsEnabled,fixtureAdvisorsInstalled,fixtureAdvisorsCalls;
static int fixtureAdvisorFunds=100;
int NativeAdapter_AdvisorsSignature(unsigned long long* out){if(!fixtureAdvisorsEnabled)return 0;*out=1000+fixtureAdvisorsInstalled;return 1;}
int NativeAdapter_AdvisorsAppoint(unsigned id){if(!fixtureAdvisorsEnabled||id!=7||fixtureAdvisorsInstalled||fixtureAdvisorFunds<150)return 0;fixtureAdvisorFunds-=150;++fixtureAdvisorsCalls;fixtureAdvisorsInstalled=1;return 1;}
int NativeAdapter_AdvisorsAppointed(unsigned id){return id==7&&fixtureAdvisorsInstalled?1:0;}
int NativeAdapter_PoliticsSignature(unsigned long long* out){if(!fixtureAdvisorsEnabled)return 0;*out=fixtureAdvisorFunds;return 1;}
int NativeAdapter_PoliticsJson(const char* path,unsigned long long world,unsigned long long revision){(void)path;(void)world;(void)revision;return 0;}
int NativeAdapter_PoliticsSelect(unsigned index){(void)index;return 0;}
int NativeAdapter_PoliticsSelected(unsigned index){(void)index;return -1;}
static unsigned fixtureEventsEnabled,fixtureEventsChoices;
static int fixtureEventsPending;
int NativeAdapter_EventsSignature(unsigned long long* out){if(!fixtureEventsEnabled||fixtureEventsPending<0)return 0;*out=900+fixtureEventsPending;return 1;}
int NativeAdapter_EventsPending(void){return fixtureEventsEnabled?(int)fixtureEventsPending:-1;}
int NativeAdapter_EventsJson(const char* path){FILE* f=NULL;if(!fixtureEventsEnabled||fopen_s(&f,path,"wb")||!f)return 0;fputs("{}",f);fclose(f);return 1;}
int NativeAdapter_EventsChoose(unsigned id,unsigned index){if(!fixtureEventsEnabled||!fixtureEventsPending||id!=77||index!=1)return 0;++fixtureEventsChoices;fixtureEventsPending=0;return 1;}
int NativeAdapter_EventsChosen(unsigned id){return id==77&&!fixtureEventsPending?1:0;}
int NativeAdapter_TimeSpeedFive(void){return 1;}
int NativeAdapter_TimeArmHours(unsigned hours){return hours<=24;}
int NativeAdapter_TimeCanControl(void){return fixtureCanControl;}

static unsigned fixtureResearchEnabled,fixtureResearchTechnology;
static unsigned fixtureConstructionEnabled,fixtureConstructionQueued;
static unsigned fixtureLoadEnabled,fixtureLoadCalls,fixtureResumeCalls,fixtureLoadOutsideLock;
int NativeAdapter_CampaignLoadReady(void){return fixtureLoadEnabled;}
static unsigned fixtureCampaignEnabled,fixtureCampaignCalls;
int NativeAdapter_CampaignSaveReady(void){return fixtureCampaignEnabled;}
int NativeAdapter_CampaignSave(unsigned slot){char path[80];FILE* f=NULL;++fixtureCampaignCalls;if(!fixtureCampaignEnabled)return 0;char name[16];AaCampaignName(slot,1,name,sizeof(name));sprintf_s(path,sizeof(path),"save games/%s",name);if(fopen_s(&f,path,"wb")||!f)return 0;fputs("synthetic-private-save",f);fclose(f);return 1;}
static unsigned fixtureInventoryEnabled;
int NativeAdapter_InventorySignature(unsigned long long* out){if(!fixtureInventoryEnabled)return 0;*out=700;return 1;}
int NativeAdapter_InventoryJson(const char* path){FILE* f=NULL;if(!fixtureInventoryEnabled||fopen_s(&f,path,"wb")||!f)return 0;fputs("{}",f);fclose(f);return 1;}
static unsigned fixtureCancelEnabled,fixtureCancelCalled;
int NativeAdapter_UnitLogisticsReady(void){return 0;}
int NativeAdapter_ExerciseReady(void){return 0;}
int NativeAdapter_ArmyCreate(unsigned long long id){(void)id;return 0;}
int NativeAdapter_ArmyCreated(unsigned long long id){(void)id;return -1;}
int NativeAdapter_ExerciseStart(unsigned long long id,unsigned enabled){(void)id;(void)enabled;return 0;}
int NativeAdapter_Exercised(unsigned long long id,unsigned enabled){(void)id;(void)enabled;return -1;}
int NativeAdapter_MilitaryCancelReady(void){return fixtureCancelEnabled;}
int NativeAdapter_MilitaryCancel(unsigned long long serial);
int NativeAdapter_MilitaryCancelled(unsigned long long serial);
static unsigned fixtureOrdinaryEnabled,fixtureOrdinaryEnemy,fixtureOrdinaryAttack;
int NativeAdapter_MilitaryOrdinaryReady(void){return fixtureOrdinaryEnabled;}
int NativeAdapter_MilitaryOrdinary(unsigned long long serial,unsigned target,unsigned attack);
static unsigned fixtureMilitaryEnabled;
static uint64_t fixtureExpectedUnit=0x100000033ull;
int NativeAdapter_MovementReady(void){return fixtureMilitaryEnabled;}
static unsigned fixtureRedeployTarget;
int NativeAdapter_MilitaryRedeploy(unsigned long long serial,unsigned target,unsigned long long world,unsigned long long revision){(void)world;(void)revision;if(!fixtureMilitaryEnabled||serial!=fixtureExpectedUnit||
#ifdef NATIVE_AGENT_MILITARY_CONTEXT_VERSION
(target!=2&&target!=3)
#else
 target!=2
#endif
)return 0;fixtureRedeployTarget=target;return 1;}
int NativeAdapter_MilitaryCancel(unsigned long long serial){if(!fixtureCancelEnabled||serial!=fixtureExpectedUnit||!fixtureRedeployTarget)return 0;fixtureRedeployTarget=0;++fixtureCancelCalled;return 1;}
int NativeAdapter_MilitaryCancelled(unsigned long long serial){return serial==fixtureExpectedUnit&&!fixtureRedeployTarget?1:0;}
int NativeAdapter_MilitaryOrdinary(unsigned long long serial,unsigned target,unsigned attack){if(!fixtureOrdinaryEnabled||serial!=fixtureExpectedUnit||target!=3||attack>1||attack!=fixtureOrdinaryEnemy)return 0;fixtureRedeployTarget=target;fixtureOrdinaryAttack=attack;return 1;}
int NativeAdapter_MilitaryRedeployed(unsigned long long serial,unsigned target){return serial==fixtureExpectedUnit&&fixtureRedeployTarget==target;}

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
#define GetTickCount64 FakeClock
#include "../../../src/plugin/agent_bridge/observation.c"
#undef GetTickCount64
static void Check(int condition,const char* label){++checks;if(!condition){++failed;printf("FAIL %s\n",label);}}
#ifdef AO_LOADING
static unsigned char loadResult;
static unsigned char __fastcall FixtureLoad(void* a,void* b,void* c){
 (void)a;(void)b;(void)c;
 Check(g_view->snapshot.reason==AO_LOADING && !g_view->snapshot.flags && !g_view->snapshot.country,"load-entry-tombstone");
 clockValue+=250;AgentObservation_OnGameThread(GetCurrentThreadId());
 Check(g_view->snapshot.reason==AO_LOADING && !g_view->snapshot.flags,"frame-during-load-blocked");
 return loadResult;
}
#endif
int NativeAdapter_CampaignLoad(unsigned slot){
#ifdef AO_CAMPAIGN_LOAD
 (void)slot;++fixtureLoadCalls;
 if(!TryAcquireSRWLockExclusive(&g_publishLock))return 0;
 ReleaseSRWLockExclusive(&g_publishLock);fixtureLoadOutsideLock=1;fixtureCanControl=0;
 return ObserveLoad(NULL,NULL,NULL);
#else
 (void)slot;return 0;
#endif
}
int NativeAdapter_CampaignResume(void){++fixtureResumeCalls;fixtureCanControl=1;return 1;}
#ifdef AO_WORLD_EXITED
static void* __fastcall FixtureDestroy(void* object){
 Check(g_view->snapshot.reason==AO_WORLD_EXITED&&!g_view->snapshot.flags,"destroy-entry-tombstone");return object;
}
#endif
#ifdef AO_TIME
static AaResponse FixtureAction(AaRequest request) {
 char path[256];FILE* file=NULL;AaResponse out={0};
 sprintf_s(path,sizeof(path),"actions-%lu.request",GetCurrentProcessId());fopen_s(&file,path,"wb");if(!file)return out;
 fwrite(&request,1,request.bytes,file);fclose(file);
 AcquireSRWLockExclusive(&g_publishLock);ActionsOnFrame();ReleaseSRWLockExclusive(&g_publishLock);
 sprintf_s(path,sizeof(path),"action-%lu-%016llx.response",GetCurrentProcessId(),request.id);
 if(!fopen_s(&file,path,"rb")&&file){fread(&out,1,sizeof(out),file);fclose(file);}return out;
}
static AaRequest FixtureRequest(uint64_t id) {
 AaRequest request={AA_MAGIC,AA_VERSION,AA_LEGACY_REQUEST_BYTES,AA_PAUSE};request.id=id;request.instance=g_instance;
 request.world=g_worldEpoch;request.revision=g_actionRevision;request.deadline=clockValue+10000;return request;
}
#endif
int main(int argc,char** argv){
 DWORD thread=GetCurrentThreadId();
 {int hour;for(hour=0;hour<24;++hour)Check(AgentObservation_GameHour(hour)==hour+1,"native-hour-one-based");Check(AgentObservation_GameHour(-1)==0&&AgentObservation_GameHour(24)==0,"invalid-raw-hour");}
 clockValue=RealClock();
 if(argc>1&&!strcmp(argv[1],"--disabled")){
  SetEnvironmentVariableW(L"HOI4_AGENT_BRIDGE_READONLY",L"0");AgentObservation_OnGameThread(thread);
  Check(!g_view&&g_enabled==-1,"default-disabled");
 }else if(argc>1&&!strcmp(argv[1],"--bridge-cfg")){
  SetEnvironmentVariableW(L"HOI4_AGENT_BRIDGE_READONLY",NULL);
  SetEnvironmentVariableA("HOI4_AGENT_BRIDGE_ACTION_ROOT",NULL);
  SetEnvironmentVariableA("HOI4_AGENT_BRIDGE_SESSION_DIR",NULL);
  AgentObservation_OnGameThread(thread);
  Check(g_view!=NULL&&g_enabled==1,"bridge-cfg-observation-enabled");
  Check(ActionRoot()==1,"bridge-cfg-action-root-enabled");
  Check(strstr(g_actionRoot,"\\reports")!=NULL&&g_actionUser[0]!=0,"bridge-cfg-paths-populated");
  printf("bridge-cfg checks=%d failed=%d fixture_only=1\n",checks,failed);return failed?1:0;
 }else if(argc>1&&!strcmp(argv[1],"--bridge-cfg-denied")){
  SetEnvironmentVariableW(L"HOI4_AGENT_BRIDGE_READONLY",NULL);
  SetEnvironmentVariableA("HOI4_AGENT_BRIDGE_ACTION_ROOT",NULL);
  SetEnvironmentVariableA("HOI4_AGENT_BRIDGE_SESSION_DIR",NULL);
  AgentObservation_OnGameThread(thread);
  Check(g_view!=NULL&&g_enabled==1,"bridge-cfg-denied-observation-enabled");
  Check(ActionRoot()==0,"bridge-cfg-invalid-root-denied");
  printf("bridge-cfg-denied checks=%d failed=%d fixture_only=1\n",checks,failed);return failed?1:0;
 }else if(argc>1&&!strcmp(argv[1],"--env-action-root")){
  Check(ActionRoot()==1,"env-action-root-enabled");
  Check(strstr(g_actionRoot,"\\reports")!=NULL&&g_actionUser[0]!=0,"env-action-root-paths-populated");
  printf("env-action-root checks=%d failed=%d fixture_only=1\n",checks,failed);return failed?1:0;
 }else if(argc>1&&!strcmp(argv[1],"--env-action-root-denied")){
  Check(ActionRoot()==0,"env-action-root-denied");
  printf("env-action-root-denied checks=%d failed=%d fixture_only=1\n",checks,failed);return failed?1:0;
 }else{
  int i;DWORD reasons[]={AO_OK,AO_UNSUPPORTED,AO_MULTIPLAYER,AO_WORLD_UNAVAILABLE,AO_DATE_UNAVAILABLE,AO_INCONSISTENT,AO_MODE_UNAVAILABLE,AO_NATIVE_FAULT};
  SetEnvironmentVariableW(L"HOI4_AGENT_BRIDGE_READONLY",L"1");
  AgentObservation_OnGameThread(thread+1);Check(g_view==NULL,"wrong-thread-no-map");
  AgentObservation_OnGameThread(thread);Check(g_view!=NULL,"mapping-created");
  if(!g_view)return 2;
  if(argc>1&&!strcmp(argv[1],"--military-access")){
   AaRequest request;AaResponse response;g_worldBound=1;g_canBind=0;g_worldEpoch=1;g_activeApp=(void*)(uintptr_t)0x4242;g_actionsEnabled=1;
   strcpy_s(g_actionRoot,sizeof(g_actionRoot),".");g_last=0;AgentObservation_OnGameThread(thread);
   request=FixtureRequest(1);request.operation=AA_MILITARY_ACCESS;request.hours=0;response=FixtureAction(request);Check(response.code==AA_BAD_REQUEST,"access-zero-denied");
   request=FixtureRequest(2);request.operation=AA_MILITARY_ACCESS;request.hours=32768;response=FixtureAction(request);Check(response.code==AA_BAD_REQUEST,"access-large-denied");
   request=FixtureRequest(3);request.operation=AA_MILITARY_ACCESS;request.hours=4;request.reserved=1;response=FixtureAction(request);Check(response.code==AA_BAD_REQUEST,"access-extra-denied");
   request=FixtureRequest(4);request.operation=AA_MILITARY_ACCESS;request.hours=4;request.world=9;response=FixtureAction(request);Check(response.code==AA_WORLD,"access-world-denied");
   request=FixtureRequest(5);request.operation=AA_MILITARY_ACCESS;request.hours=4;FixtureAction(request);Check(g_pendingAction.id==5&&fixtureMilitarySent==1,"access-queued-not-completed");
   ActionsOnFrame();Check(g_pendingAction.id==5,"access-still-awaiting-native-executor");fixtureMilitaryConfirmed=1;ActionsOnFrame();Check(!g_pendingAction.id,"access-native-processed-completed");
   puts("MILITARY_ACCESS_DISPATCH_OK fixture_only=1");return failed?1:0;
  }
  if(argc>1&&!strcmp(argv[1],"--diplomacy-stop")){
#ifdef AO_DIPLOMACY_STOP
   AaRequest request;AaResponse response;g_worldBound=1;g_canBind=0;g_worldEpoch=1;g_activeApp=(void*)(uintptr_t)0x4242;g_actionsEnabled=1;fixtureAdvisorsEnabled=1;fixtureDiplomacyEnabled=1;fixtureDiplomacyPresent=1;fixtureAdvisorFunds=20;
   strcpy_s(g_actionRoot,sizeof(g_actionRoot),".");g_last=0;AgentObservation_OnGameThread(thread);Check((g_view->snapshot.flags&AO_DIPLOMACY_STOP)!=0,"stop-capability-high-bit");
   request=FixtureRequest(1);request.operation=AA_DIPLOMACY_STOP;request.hours=0;response=FixtureAction(request);Check(response.code==AA_BAD_REQUEST,"stop-zero-target");
   request=FixtureRequest(2);request.operation=AA_DIPLOMACY_STOP;request.hours=32768;response=FixtureAction(request);Check(response.code==AA_BAD_REQUEST,"stop-large-target");
   request=FixtureRequest(3);request.operation=AA_DIPLOMACY_STOP;request.hours=4;request.reserved=1;response=FixtureAction(request);Check(response.code==AA_BAD_REQUEST,"stop-secondary-refused");
   request=FixtureRequest(4);request.operation=AA_DIPLOMACY_STOP;request.hours=42;response=FixtureAction(request);Check(response.code==AA_CONTEXT,"stop-nonowned-or-absent");
   request=FixtureRequest(5);request.operation=AA_DIPLOMACY_STOP;request.hours=4;request.world=99;response=FixtureAction(request);Check(response.code==AA_WORLD,"stop-world-refused");
   request=FixtureRequest(6);request.operation=AA_DIPLOMACY_STOP;request.hours=4;request.revision=0;response=FixtureAction(request);Check(response.code==AA_REVISION,"stop-stale-refused");
   mode=2;g_last=0;AgentObservation_OnGameThread(thread);request=FixtureRequest(7);request.operation=AA_DIPLOMACY_STOP;request.hours=4;response=FixtureAction(request);Check(response.code==AA_CONTEXT&&!fixtureDiplomacyCalls,"stop-multiplayer-denied");mode=0;
   fixturePaused=0;g_last=0;AgentObservation_OnGameThread(thread);request=FixtureRequest(8);request.operation=AA_DIPLOMACY_STOP;request.hours=4;response=FixtureAction(request);Check(response.code==AA_CONTEXT&&!fixtureDiplomacyCalls,"stop-unpaused-denied");fixturePaused=1;
   g_last=0;AgentObservation_OnGameThread(thread);request=FixtureRequest(9);request.operation=AA_DIPLOMACY_STOP;request.hours=4;FixtureAction(request);Check(g_pendingAction.id==9&&fixtureDiplomacyCalls==1&&fixtureAdvisorFunds==20,"stop-native-dispatch-no-charge");
   AcquireSRWLockExclusive(&g_publishLock);ActionsOnFrame();ReleaseSRWLockExclusive(&g_publishLock);Check(!g_pendingAction.id&&fixturePaused&&!fixtureDiplomacyPresent,"stop-confirmed-inactive");
   response=FixtureAction(request);Check(response.code==AA_DUPLICATE&&fixtureDiplomacyCalls==1,"stop-duplicate-id");
   request=FixtureRequest(10);request.operation=AA_DIPLOMACY_STOP;request.hours=4;response=FixtureAction(request);Check(response.code==AA_CONTEXT&&fixtureDiplomacyCalls==1&&fixtureAdvisorFunds==20,"stop-inactive-refused");
   printf("diplomacy-stop checks=%d failed=%d fixture_only=1\n",checks,failed);return failed?1:0;
#else
   puts("DIPLOMACY_STOP_UNAVAILABLE fixture_only=1");return 1;
#endif
  }
  if(argc>1&&!strcmp(argv[1],"--diplomacy")){
#ifdef AO_DIPLOMACY
   AaRequest request;AaResponse response;g_worldBound=1;g_canBind=0;g_worldEpoch=1;g_activeApp=(void*)(uintptr_t)0x4242;g_actionsEnabled=1;fixtureAdvisorsEnabled=1;fixtureDiplomacyEnabled=1;fixtureAdvisorFunds=20;
   strcpy_s(g_actionRoot,sizeof(g_actionRoot),".");g_last=0;AgentObservation_OnGameThread(thread);Check((g_view->snapshot.flags&AO_DIPLOMACY)!=0,"diplomacy-capability");
   request=FixtureRequest(1);request.operation=AA_DIPLOMACY_IMPROVE;request.hours=0;response=FixtureAction(request);Check(response.code==AA_BAD_REQUEST,"zero-target-refused");
   request=FixtureRequest(2);request.operation=AA_DIPLOMACY_IMPROVE;request.hours=32768;response=FixtureAction(request);Check(response.code==AA_BAD_REQUEST,"target-range-refused");
   request=FixtureRequest(3);request.operation=AA_DIPLOMACY_IMPROVE;request.hours=4;request.reserved=1;response=FixtureAction(request);Check(response.code==AA_BAD_REQUEST,"secondary-injection-refused");
   request=FixtureRequest(4);request.operation=AA_DIPLOMACY_IMPROVE;request.hours=42;response=FixtureAction(request);Check(response.code==AA_CONTEXT,"self-or-missing-target-refused");
   request=FixtureRequest(5);request.operation=AA_DIPLOMACY_IMPROVE;request.hours=4;request.world=99;response=FixtureAction(request);Check(response.code==AA_WORLD,"foreign-world-refused");
   request=FixtureRequest(6);request.operation=AA_DIPLOMACY_IMPROVE;request.hours=4;request.revision=0;response=FixtureAction(request);Check(response.code==AA_REVISION,"stale-refused");
   mode=2;g_last=0;AgentObservation_OnGameThread(thread);request=FixtureRequest(7);request.operation=AA_DIPLOMACY_IMPROVE;request.hours=4;response=FixtureAction(request);Check(response.code==AA_CONTEXT,"multiplayer-refused");mode=0;
   fixturePaused=0;g_last=0;AgentObservation_OnGameThread(thread);request=FixtureRequest(8);request.operation=AA_DIPLOMACY_IMPROVE;request.hours=4;response=FixtureAction(request);Check(response.code==AA_CONTEXT,"unpaused-refused");fixturePaused=1;
   fixtureAdvisorFunds=5;g_last=0;AgentObservation_OnGameThread(thread);request=FixtureRequest(9);request.operation=AA_DIPLOMACY_IMPROVE;request.hours=4;response=FixtureAction(request);Check(response.code==AA_CONTEXT&&!fixtureDiplomacyCalls,"native-guard-refused-no-call");
   fixtureAdvisorFunds=20;g_last=0;AgentObservation_OnGameThread(thread);request=FixtureRequest(10);request.operation=AA_DIPLOMACY_IMPROVE;request.hours=4;FixtureAction(request);Check(g_pendingAction.id==10&&fixtureDiplomacyCalls==1&&fixtureAdvisorFunds==10,"paid-queued-once");
   AcquireSRWLockExclusive(&g_publishLock);ActionsOnFrame();ReleaseSRWLockExclusive(&g_publishLock);Check(!g_pendingAction.id&&fixturePaused,"relation-confirmed-paused");
   response=FixtureAction(request);Check(response.code==AA_DUPLICATE&&fixtureDiplomacyCalls==1,"duplicate-id-no-replay");
   request=FixtureRequest(11);request.operation=AA_DIPLOMACY_IMPROVE;request.hours=4;response=FixtureAction(request);Check(response.code==AA_CONTEXT&&fixtureDiplomacyCalls==1&&fixtureAdvisorFunds==10,"existing-relation-no-second-charge");
   printf("diplomacy checks=%d failed=%d fixture_only=1\n",checks,failed);return failed?1:0;
#else
   puts("DIPLOMACY_UNAVAILABLE fixture_only=1");return 1;
#endif
  }
  if(argc>1&&!strcmp(argv[1],"--advisors")){
#ifdef AO_ADVISORS
   AaRequest request;AaResponse response;g_worldBound=1;g_canBind=0;g_worldEpoch=1;g_activeApp=(void*)(uintptr_t)0x4242;g_actionsEnabled=1;fixtureAdvisorsEnabled=1;
   strcpy_s(g_actionRoot,sizeof(g_actionRoot),".");g_last=0;AgentObservation_OnGameThread(thread);
   Check((g_view->snapshot.flags&AO_ADVISORS)!=0,"advisor-capability");
   request=FixtureRequest(1);request.operation=AA_ADVISORS_APPOINT;request.hours=7;response=FixtureAction(request);Check(response.code==AA_CONTEXT&&fixtureAdvisorFunds==100&&!fixtureAdvisorsCalls,"insufficient-funds-no-dispatch");
   request=FixtureRequest(2);request.operation=AA_ADVISORS_APPOINT;request.hours=0;response=FixtureAction(request);Check(response.code==AA_BAD_REQUEST,"zero-id-refused");
   request=FixtureRequest(3);request.operation=AA_ADVISORS_APPOINT;request.hours=4097;response=FixtureAction(request);Check(response.code==AA_BAD_REQUEST,"large-id-refused");
   request=FixtureRequest(4);request.operation=AA_ADVISORS_APPOINT;request.hours=7;request.reserved=1;response=FixtureAction(request);Check(response.code==AA_BAD_REQUEST,"no-secondary-role-injection");
   request=FixtureRequest(5);request.operation=AA_ADVISORS_APPOINT;request.hours=8;response=FixtureAction(request);Check(response.code==AA_CONTEXT&&!fixtureAdvisorsCalls,"foreign-or-missing-id-refused");
   fixtureAdvisorFunds=200;g_last=0;AgentObservation_OnGameThread(thread);
   request=FixtureRequest(6);request.operation=AA_ADVISORS_APPOINT;request.hours=7;request.world=2;response=FixtureAction(request);Check(response.code==AA_WORLD&&!fixtureAdvisorsCalls,"wrong-world-refused");
   request=FixtureRequest(7);request.operation=AA_ADVISORS_APPOINT;request.hours=7;request.revision=0;response=FixtureAction(request);Check(response.code==AA_REVISION&&!fixtureAdvisorsCalls,"stale-revision-refused");
   mode=2;g_last=0;AgentObservation_OnGameThread(thread);request=FixtureRequest(8);request.operation=AA_ADVISORS_APPOINT;request.hours=7;response=FixtureAction(request);Check(response.code==AA_CONTEXT&&!fixtureAdvisorsCalls,"multiplayer-refused");mode=0;
   g_last=0;AgentObservation_OnGameThread(thread);request=FixtureRequest(9);request.operation=AA_ADVISORS_APPOINT;request.hours=7;FixtureAction(request);Check(g_pendingAction.id==9&&fixtureAdvisorsCalls==1&&fixtureAdvisorFunds==50,"paid-dispatch-once");
   AcquireSRWLockExclusive(&g_publishLock);ActionsOnFrame();ReleaseSRWLockExclusive(&g_publishLock);Check(!g_pendingAction.id&&fixturePaused,"installed-confirmed-stays-paused");
   g_last=0;AgentObservation_OnGameThread(thread);request=FixtureRequest(10);request.operation=AA_ADVISORS_APPOINT;request.hours=7;response=FixtureAction(request);Check(response.code==AA_CONTEXT&&fixtureAdvisorsCalls==1&&fixtureAdvisorFunds==50,"duplicate-install-no-second-charge");
   printf("advisors checks=%d failed=%d fixture_only=1\n",checks,failed);return failed?1:0;
#else
   puts("ADVISORS_UNAVAILABLE fixture_only=1");return 1;
#endif
  }
  if(argc>1&&!strcmp(argv[1],"--events")){
#ifdef AO_EVENTS
   AaRequest request;AaResponse response;FILE* file=NULL;char path[256];
   g_worldBound=1;g_canBind=0;g_worldEpoch=1;g_activeApp=(void*)(uintptr_t)0x4242;g_actionsEnabled=1;fixtureEventsEnabled=1;
   strcpy_s(g_actionRoot,sizeof(g_actionRoot),".");g_last=0;AgentObservation_OnGameThread(thread);
   Check((g_view->snapshot.flags&AO_EVENTS)!=0,"events-capability");
   fixtureEventsPending=-2;g_last=0;AgentObservation_OnGameThread(thread);
   request=FixtureRequest(100);request.operation=AA_ADVANCE;request.hours=5;response=FixtureAction(request);
   Check(response.code==AA_CONTEXT&&fixturePaused,"unclassifiable-events-refuse-time");
   g_lastActionId=0;
   fixtureEventsPending=1;g_last=0;AgentObservation_OnGameThread(thread);
   request=FixtureRequest(1);request.operation=AA_ADVANCE;request.hours=5;response=FixtureAction(request);
   Check(response.code==AA_EVENT_REQUIRED&&fixturePaused&&!g_pendingAction.id,"pending-refuses-time-before-unpause");
   request=FixtureRequest(2);request.operation=AA_EVENTS_CHOOSE;request.hours=88;request.reserved=1;response=FixtureAction(request);
   Check(response.code==AA_CONTEXT&&!fixtureEventsChoices,"unknown-event-refused");
   request=FixtureRequest(3);request.operation=AA_EVENTS_CHOOSE;request.hours=77;request.reserved=128;response=FixtureAction(request);
   Check(response.code==AA_BAD_REQUEST,"option-out-of-range-refused");
   request=FixtureRequest(4);request.operation=AA_EVENTS_CHOOSE;request.hours=0;response=FixtureAction(request);
   Check(response.code==AA_BAD_REQUEST,"zero-event-refused");
   mode=2;g_last=0;AgentObservation_OnGameThread(thread);request=FixtureRequest(5);request.operation=AA_EVENTS_CHOOSE;request.hours=77;request.reserved=1;response=FixtureAction(request);
   Check(response.code==AA_CONTEXT&&!fixtureEventsChoices,"multiplayer-choice-refused");mode=0;g_last=0;AgentObservation_OnGameThread(thread);
   request=FixtureRequest(6);request.operation=AA_EVENTS_CHOOSE;request.hours=77;request.reserved=1;request.world=2;response=FixtureAction(request);
   Check(response.code==AA_WORLD&&!fixtureEventsChoices,"wrong-world-refused");
   request=FixtureRequest(7);request.operation=AA_EVENTS_CHOOSE;request.hours=77;request.reserved=1;FixtureAction(request);
   Check(g_pendingAction.id==7&&fixtureEventsChoices==1,"choice-dispatched");
   AcquireSRWLockExclusive(&g_publishLock);ActionsOnFrame();ReleaseSRWLockExclusive(&g_publishLock);
   Check(!g_pendingAction.id,"choice-disappearance-ack");
   g_last=0;AgentObservation_OnGameThread(thread);request=FixtureRequest(8);request.operation=AA_ADVANCE;request.hours=5;FixtureAction(request);
   Check(g_pendingAction.id==8&&!fixturePaused,"time-started-without-event");
   rawOverride=1002;fixtureEventsPending=1;
   AcquireSRWLockExclusive(&g_publishLock);ActionsOnFrame();ReleaseSRWLockExclusive(&g_publishLock);
   Check(g_pendingAction.id==8&&fixturePaused,"event-pause-retains-request-until-settled");
   clockValue+=1001;
   AcquireSRWLockExclusive(&g_publishLock);ActionsOnFrame();ReleaseSRWLockExclusive(&g_publishLock);
   sprintf_s(path,sizeof(path),"action-%lu-%016llx.response",GetCurrentProcessId(),request.id);
   if(!fopen_s(&file,path,"rb")&&file){fread(&response,1,sizeof(response),file);fclose(file);}
   Check(response.code==AA_EVENT_REQUIRED&&response.after_raw-response.before_raw==2&&fixturePaused&&!g_pendingAction.id,"event-interrupts-partial-time");
   printf("events checks=%d failed=%d fixture_only=1\n",checks,failed);return failed?1:0;
#else
   puts("EVENTS_UNAVAILABLE fixture_only=1");return 1;
#endif
  }
  if(argc>1&&!strcmp(argv[1],"--cancel")){
#ifdef AO_MILITARY_CANCEL
   AaRequest request;AaResponse response;g_worldBound=1;g_canBind=0;g_worldEpoch=1;g_activeApp=(void*)(uintptr_t)0x4242;g_actionsEnabled=1;fixtureMilitaryEnabled=1;fixtureCancelEnabled=1;fixtureRedeployTarget=3;strcpy_s(g_actionRoot,sizeof(g_actionRoot),".");g_last=0;AgentObservation_OnGameThread(thread);
   Check((g_view->snapshot.flags&AO_MILITARY_CANCEL)!=0,"cancel-capability");request=FixtureRequest(1);request.operation=AA_MILITARY_CANCEL;request.hours=1;FixtureAction(request);Check(g_pendingAction.id==1&&fixtureCancelCalled==1,"cancel-dispatch");AcquireSRWLockExclusive(&g_publishLock);ActionsOnFrame();ReleaseSRWLockExclusive(&g_publishLock);Check(!g_pendingAction.id,"cancel-observed-ack");
   request=FixtureRequest(2);request.operation=AA_MILITARY_CANCEL;request.hours=1;request.reserved=3;response=FixtureAction(request);Check(response.code==AA_BAD_REQUEST&&fixtureCancelCalled==1,"cancel-no-target");
   request=FixtureRequest(3);request.operation=AA_MILITARY_CANCEL;request.hours=0;response=FixtureAction(request);Check(response.code==AA_BAD_REQUEST,"cancel-requires-unit");
   request=FixtureRequest(4);request.operation=AA_MILITARY_CANCEL;request.hours=999;response=FixtureAction(request);Check(response.code==AA_CONTEXT&&fixtureCancelCalled==1,"cancel-not-owned");
   mode=2;g_last=0;AgentObservation_OnGameThread(thread);request=FixtureRequest(5);request.operation=AA_MILITARY_CANCEL;request.hours=1;response=FixtureAction(request);Check(response.code==AA_CONTEXT&&fixtureCancelCalled==1,"cancel-multiplayer-refused");
   printf("military-cancel checks=%d failed=%d fixture_only=1\n",checks,failed);return failed?1:0;
#else
   puts("military-cancel available=0 CANCEL_MISSING fixture_only=1");return 1;
#endif
  }
  if(argc>1&&!strcmp(argv[1],"--full-unit-id")){
#ifdef AA_UNIT_VERSION
   AaRequest request;AaResponse response;g_worldBound=1;g_canBind=0;g_worldEpoch=1;g_activeApp=(void*)(uintptr_t)0x4242;g_actionsEnabled=1;fixtureMilitaryEnabled=1;fixtureOrdinaryEnabled=1;fixtureExpectedUnit=0x202c00001269ull;strcpy_s(g_actionRoot,sizeof(g_actionRoot),".");g_last=0;AgentObservation_OnGameThread(thread);
   request=FixtureRequest(1);request.version=AA_UNIT_VERSION;request.bytes=72;request.operation=AA_MILITARY_MOVE;request.unit=fixtureExpectedUnit;request.reserved=3;FixtureAction(request);Check(g_pendingAction.unit==fixtureExpectedUnit&&fixtureRedeployTarget==3,"full64-native-dispatch");AcquireSRWLockExclusive(&g_publishLock);ActionsOnFrame();ReleaseSRWLockExclusive(&g_publishLock);Check(!g_pendingAction.id,"full64-native-ack");
   request=FixtureRequest(2);request.version=AA_UNIT_VERSION;request.bytes=72;request.operation=AA_MILITARY_MOVE;request.unit=0x202c00000033ull;request.reserved=3;response=FixtureAction(request);Check(response.code==AA_CONTEXT,"same-high-other-low-not-substituted");
   request=FixtureRequest(3);request.version=AA_UNIT_VERSION;request.bytes=72;request.operation=AA_MILITARY_MOVE;request.reserved=3;response=FixtureAction(request);Check(response.code==AA_BAD_REQUEST,"full64-null-denied");
   request=FixtureRequest(4);request.version=AA_UNIT_VERSION;request.bytes=72;request.unit=fixtureExpectedUnit;response=FixtureAction(request);Check(response.code==AA_BAD_REQUEST,"v2-not-generic-command");
   request=FixtureRequest(5);request.version=AA_UNIT_VERSION;request.bytes=72;request.operation=AA_MILITARY_MOVE;request.unit=fixtureExpectedUnit;request.reserved=3;request.hours=1;response=FixtureAction(request);Check(response.code==AA_BAD_REQUEST,"ambiguous-legacy-and-full-denied");
   request=FixtureRequest(6);request.version=AA_UNIT_VERSION;request.bytes=72;request.operation=AA_MILITARY_MOVE;request.unit=fixtureExpectedUnit;request.reserved=3;request.revision++;response=FixtureAction(request);Check(response.code==AA_REVISION,"full64-revision-check");
   mode=2;g_last=0;AgentObservation_OnGameThread(thread);request=FixtureRequest(7);request.version=AA_UNIT_VERSION;request.bytes=72;request.operation=AA_MILITARY_MOVE;request.unit=fixtureExpectedUnit;request.reserved=3;response=FixtureAction(request);Check(response.code==AA_CONTEXT,"full64-multiplayer-denied");
   printf("full64-unit-dispatch checks=%d failed=%d fixture_only=1\n",checks,failed);return failed?1:0;
#else
   puts("FULL_UNIT_IDS_UNAVAILABLE");return 1;
#endif
  }
  if(argc>1&&!strcmp(argv[1],"--ordinary-move")){
#ifdef AO_ORDINARY_MOVE
   AaRequest request;AaResponse response;g_worldBound=1;g_canBind=0;g_worldEpoch=1;g_activeApp=(void*)(uintptr_t)0x4242;g_actionsEnabled=1;fixtureMilitaryEnabled=1;fixtureOrdinaryEnabled=1;strcpy_s(g_actionRoot,sizeof(g_actionRoot),".");g_last=0;AgentObservation_OnGameThread(thread);
   Check((g_view->snapshot.flags&AO_ORDINARY_MOVE)!=0,"ordinary-capability");
   request=FixtureRequest(1);request.operation=AA_MILITARY_MOVE;request.hours=1;request.reserved=3;FixtureAction(request);Check(g_pendingAction.id==1&&!fixtureOrdinaryAttack,"normal-move-dispatch");AcquireSRWLockExclusive(&g_publishLock);ActionsOnFrame();ReleaseSRWLockExclusive(&g_publishLock);Check(!g_pendingAction.id,"normal-move-ack");
   request=FixtureRequest(2);request.operation=AA_MILITARY_ATTACK;request.hours=1;request.reserved=3;response=FixtureAction(request);Check(response.code==AA_CONTEXT,"attack-friendly-refused-by-adapter");
   fixtureOrdinaryEnemy=1;request=FixtureRequest(3);request.operation=AA_MILITARY_ATTACK;request.hours=1;request.reserved=3;FixtureAction(request);Check(g_pendingAction.id==3&&fixtureOrdinaryAttack,"attack-intent-dispatch");AcquireSRWLockExclusive(&g_publishLock);ActionsOnFrame();ReleaseSRWLockExclusive(&g_publishLock);Check(!g_pendingAction.id,"attack-ack");
   request=FixtureRequest(4);request.operation=AA_MILITARY_MOVE;request.hours=1;request.reserved=3;response=FixtureAction(request);Check(response.code==AA_CONTEXT,"friendly-move-to-enemy-refused");
   request=FixtureRequest(5);request.operation=AA_MILITARY_ATTACK;request.hours=0;request.reserved=3;response=FixtureAction(request);Check(response.code==AA_BAD_REQUEST,"no-unit-refused");
   request=FixtureRequest(6);request.operation=AA_MILITARY_ATTACK;request.hours=1;request.reserved=100001;response=FixtureAction(request);Check(response.code==AA_BAD_REQUEST,"bad-target-refused");
   printf("ordinary-move checks=%d failed=%d fixture_only=1\n",checks,failed);return failed?1:0;
#else
   puts("ordinary-move available=0 ORDINARY_MOVE_MISSING fixture_only=1");return 1;
#endif
  }
  if(argc>1&&!strcmp(argv[1],"--campaign-load")){
#ifdef AO_CAMPAIGN_LOAD
   AaRequest request;AaResponse response;FILE* f=NULL;char path[256];HANDLE writer;
   g_worldBound=1;g_canBind=0;g_worldEpoch=1;g_activeApp=(void*)(uintptr_t)0x4242;g_actionsEnabled=1;fixtureLoadEnabled=1;g_load=FixtureLoad;loadResult=1;strcpy_s(g_actionRoot,sizeof(g_actionRoot),".");strcpy_s(g_actionUser,sizeof(g_actionUser),".");CreateDirectoryA("save games",NULL);fopen_s(&f,"save games/Bridge_1.hoi4","wb");if(!f)return 2;fputs("synthetic-save",f);fclose(f);g_last=0;AgentObservation_OnGameThread(thread);
   Check((g_view->snapshot.flags&AO_CAMPAIGN_LOAD)!=0,"load-capability");
   request=FixtureRequest(1);request.operation=AA_CAMPAIGN_LOAD;request.hours=8;response=FixtureAction(request);Check(response.code==AA_NOT_FOUND&&!g_campaignLoad.id,"missing-slot-refused");
   request=FixtureRequest(2);request.operation=AA_CAMPAIGN_LOAD;request.hours=1;FixtureAction(request);Check(g_campaignLoad.id==2&&!fixtureLoadCalls,"load-deferred-before-native");
   writer=CreateFileA("save games/Bridge_1.hoi4",GENERIC_WRITE,FILE_SHARE_READ,NULL,OPEN_EXISTING,0,NULL);Check(writer==INVALID_HANDLE_VALUE&&!DeleteFileA("save games/Bridge_1.hoi4"),"load-file-pinned");if(writer!=INVALID_HANDLE_VALUE)CloseHandle(writer);
   request=FixtureRequest(3);response=FixtureAction(request);Check(response.code==AA_BUSY,"pending-load-exclusive");
   CampaignLoadOnFrame();Check(fixtureLoadCalls==1&&fixtureLoadOutsideLock&&fixtureResumeCalls==1&&g_campaignLoad.id==2,"load-hook-outside-lock-survives-invalidation");
   clockValue+=250;AgentObservation_OnGameFrame(thread,(void*)(uintptr_t)0x4242);Check(!g_campaignLoad.id&&g_worldEpoch==2&&g_worldBound,"load-new-world-completed");
   sprintf_s(path,sizeof(path),"action-%lu-%016llx.response",GetCurrentProcessId(),(uint64_t)2);fopen_s(&f,path,"rb");if(!f)return 2;fread(&response,1,sizeof(response),f);fclose(f);Check(response.status==AA_DONE&&response.code==AA_OK&&response.world==2&&response.paused==1,"load-receipt-new-world-paused");
   request=FixtureRequest(4);request.world=1;response=FixtureAction(request);Check(response.code==AA_WORLD,"old-world-action-refused");
   request=FixtureRequest(5);request.operation=AA_CAMPAIGN_LOAD;request.hours=0;response=FixtureAction(request);Check(response.code==AA_BAD_REQUEST,"invalid-load-slot-refused");
   mode=2;g_last=0;AgentObservation_OnGameThread(thread);request=FixtureRequest(6);request.operation=AA_CAMPAIGN_LOAD;request.hours=1;response=FixtureAction(request);Check(response.code==AA_CONTEXT&&fixtureLoadCalls==1,"multiplayer-load-refused");mode=0;
   g_last=0;AgentObservation_OnGameThread(thread);request=FixtureRequest(7);request.operation=AA_CAMPAIGN_LOAD;request.hours=1;FixtureAction(request);loadResult=0;CampaignLoadOnFrame();Check(!g_campaignLoad.id&&g_view->snapshot.reason==AO_LOAD_FAILED&&fixtureLoadCalls==2&&fixtureResumeCalls==1,"failed-load-stays-invalid-no-resume");
   DeleteFileA("save games/Bridge_1.hoi4");printf("campaign-load checks=%d failed=%d fixture_only=1\n",checks,failed);return failed?1:0;
#else
   puts("campaign-load available=0 CAMPAIGN_LOAD_MISSING fixture_only=1");return 1;
#endif
  }
  if(argc>1&&!strcmp(argv[1],"--campaign-save")){
#ifdef AO_CAMPAIGN_SAVE
   AaRequest request;AaResponse response;g_worldBound=1;g_canBind=0;g_worldEpoch=1;g_activeApp=(void*)(uintptr_t)0x4242;g_actionsEnabled=1;fixtureCampaignEnabled=1;strcpy_s(g_actionRoot,sizeof(g_actionRoot),".");strcpy_s(g_actionUser,sizeof(g_actionUser),".");CreateDirectoryA("save games",NULL);g_last=0;AgentObservation_OnGameThread(thread);
   Check((g_view->snapshot.flags&AO_CAMPAIGN_SAVE)!=0,"campaign-capability");
   request=FixtureRequest(1);request.operation=AA_CAMPAIGN_SAVE;request.hours=1;response=FixtureAction(request);Check(response.status==AA_DONE&&response.code==AA_OK&&fixtureCampaignCalls==1,"save-actual-private-file");
   request=FixtureRequest(2);request.operation=AA_CAMPAIGN_SAVE;request.hours=1;response=FixtureAction(request);Check(response.code==AA_EXISTS&&fixtureCampaignCalls==1,"save-overwrite-refused-before-native");
   request=FixtureRequest(3);request.operation=AA_CAMPAIGN_SAVE;request.hours=0;response=FixtureAction(request);Check(response.code==AA_BAD_REQUEST&&fixtureCampaignCalls==1,"save-slot-zero-refused");
   request=FixtureRequest(4);request.operation=AA_CAMPAIGN_SAVE;request.hours=AA_CAMPAIGN_MAX_SLOT+1;response=FixtureAction(request);Check(response.code==AA_BAD_REQUEST,"save-slot-out-of-range");
   request=FixtureRequest(5);request.operation=AA_CAMPAIGN_SAVE;request.hours=2;request.reserved=1;response=FixtureAction(request);Check(response.code==AA_BAD_REQUEST,"save-no-extra-payload");
   mode=2;g_last=0;AgentObservation_OnGameThread(thread);request=FixtureRequest(6);request.operation=AA_CAMPAIGN_SAVE;request.hours=2;response=FixtureAction(request);Check(response.code==AA_CONTEXT&&fixtureCampaignCalls==1,"save-multiplayer-refused");mode=0;
   g_last=0;AgentObservation_OnGameThread(thread);request=FixtureRequest(7);request.operation=AA_CAMPAIGN_SAVE;request.hours=2;request.world=2;response=FixtureAction(request);Check(response.code==AA_WORLD&&fixtureCampaignCalls==1,"save-world-refused");
   DeleteFileA("save games/Bridge_1.hoi4");printf("campaign-save checks=%d failed=%d fixture_only=1\n",checks,failed);return failed?1:0;
#else
   puts("campaign-save available=0 CAMPAIGN_SAVE_MISSING fixture_only=1");return 1;
#endif
  }
  if(argc>1&&!strcmp(argv[1],"--inventory")){
#ifdef AO_INVENTORY
   AaRequest request;AaResponse response;g_worldBound=1;g_canBind=0;g_worldEpoch=1;g_activeApp=(void*)(uintptr_t)0x4242;g_actionsEnabled=1;fixtureInventoryEnabled=1;strcpy_s(g_actionRoot,sizeof(g_actionRoot),".");g_last=0;AgentObservation_OnGameThread(thread);
   request=FixtureRequest(1);request.operation=AA_INVENTORY_QUERY;response=FixtureAction(request);Check(response.status==AA_DONE&&response.code==AA_OK,"inventory-query");
   request=FixtureRequest(2);request.operation=AA_INVENTORY_QUERY;request.hours=1;response=FixtureAction(request);Check(response.status==AA_REJECTED&&response.code==AA_BAD_REQUEST,"inventory-query-no-input");
   printf("inventory available=1 checks=%d failed=%d fixture_only=1\n",checks,failed);return failed?1:0;
#else
   puts("inventory available=0 INVENTORY_ENDPOINT_MISSING fixture_only=1");return 1;
#endif
  }
  if(argc>1&&!strcmp(argv[1],"--neighbors")){
#ifdef NATIVE_AGENT_MILITARY_CONTEXT_VERSION
   AaRequest request;g_worldBound=1;g_canBind=0;g_worldEpoch=1;g_activeApp=(void*)(uintptr_t)0x4242;g_actionsEnabled=1;fixtureMilitaryEnabled=1;strcpy_s(g_actionRoot,sizeof(g_actionRoot),".");g_last=0;AgentObservation_OnGameThread(thread);
   request=FixtureRequest(1);request.operation=AA_MILITARY_REDEPLOY;request.hours=1;request.reserved=3;FixtureAction(request);Check(g_pendingAction.id==1&&fixtureRedeployTarget==3,"neighbor-target-dispatch");
   AcquireSRWLockExclusive(&g_publishLock);ActionsOnFrame();ReleaseSRWLockExclusive(&g_publishLock);Check(!g_pendingAction.id,"neighbor-target-confirmation");
   printf("neighbor_context=2 checks=%d failed=%d synthetic_dispatch_only=1\n",checks,failed);return failed?1:0;
#else
   puts("neighbor_context=0 NEIGHBOR_CONTEXT_MISSING synthetic_dispatch_only=1");return 1;
#endif
  }
  if(argc>1&&!strcmp(argv[1],"--movement")){
#ifdef AO_MOVEMENT
   AaRequest request;AaResponse response;g_worldBound=1;g_canBind=0;g_worldEpoch=1;g_activeApp=(void*)(uintptr_t)0x4242;g_actionsEnabled=1;fixtureMilitaryEnabled=1;strcpy_s(g_actionRoot,sizeof(g_actionRoot),".");g_last=0;AgentObservation_OnGameThread(thread);
   request=FixtureRequest(1);request.operation=AA_MILITARY_REDEPLOY;request.hours=1;request.reserved=2;FixtureAction(request);Check(g_pendingAction.id==1&&fixtureRedeployTarget==2,"native-redeploy-queued");
   AcquireSRWLockExclusive(&g_publishLock);ActionsOnFrame();ReleaseSRWLockExclusive(&g_publishLock);Check(!g_pendingAction.id,"native-redeploy-confirmed");
   request=FixtureRequest(2);request.operation=AA_MILITARY_REDEPLOY;request.hours=1;response=FixtureAction(request);Check(response.status==AA_REJECTED&&response.code==AA_BAD_REQUEST,"target-required");
   printf("movement available=1 checks=%d failed=%d fixture_only=1\n",checks,failed);return failed?1:0;
#else
   puts("movement available=0 MOVEMENT_ENDPOINT_MISSING fixture_only=1");return 1;
#endif
  }
  if(argc>1&&!strcmp(argv[1],"--military")){
#ifdef AO_MILITARY
   AaRequest request;AaResponse response;g_worldBound=1;g_canBind=0;g_worldEpoch=1;g_activeApp=(void*)(uintptr_t)0x4242;g_actionsEnabled=1;fixtureMilitaryEnabled=1;strcpy_s(g_actionRoot,sizeof(g_actionRoot),".");g_last=0;AgentObservation_OnGameThread(thread);
   request=FixtureRequest(1);request.operation=AA_MILITARY_QUERY;response=FixtureAction(request);Check(response.status==AA_DONE&&response.code==AA_OK,"military-query");
   {uint64_t revision=g_actionRevision;g_last=0;AgentObservation_OnGameThread(thread);Check(g_actionRevision==revision,"military-paused-revision-stable");}
   request=FixtureRequest(2);request.operation=AA_MILITARY_QUERY;request.hours=1;response=FixtureAction(request);Check(response.status==AA_REJECTED&&response.code==AA_BAD_REQUEST,"military-query-no-input");
   printf("military available=1 checks=%d failed=%d fixture_only=1\n",checks,failed);return failed?1:0;
#else
   puts("military available=0 MILITARY_ENDPOINT_MISSING fixture_only=1");return 1;
#endif
  }
  if(argc>1&&!strcmp(argv[1],"--focus")){
#ifdef AO_FOCUS
   AaRequest request;AaResponse response;g_worldBound=1;g_canBind=0;g_worldEpoch=1;g_activeApp=(void*)(uintptr_t)0x4242;g_actionsEnabled=1;fixtureFocusEnabled=1;strcpy_s(g_actionRoot,sizeof(g_actionRoot),".");g_last=0;AgentObservation_OnGameThread(thread);
   request=FixtureRequest(1);request.operation=AA_FOCUS_QUERY;response=FixtureAction(request);Check(response.status==AA_DONE&&response.code==AA_OK,"focus-query");
   request=FixtureRequest(2);request.operation=AA_FOCUS_SELECT;request.hours=1;FixtureAction(request);Check(g_pendingAction.id==2&&fixtureFocusSelected==1,"normal-focus-selection");
   AcquireSRWLockExclusive(&g_publishLock);ActionsOnFrame();ReleaseSRWLockExclusive(&g_publishLock);Check(!g_pendingAction.id,"focus-confirmed");
   request=FixtureRequest(3);request.operation=AA_FOCUS_SELECT;request.hours=1;response=FixtureAction(request);Check(response.status==AA_REJECTED,"focus-replacement-denied");
   printf("focus available=1 checks=%d failed=%d fixture_only=1\n",checks,failed);return failed?1:0;
#else
   puts("focus available=0 FOCUS_ENDPOINT_MISSING fixture_only=1");return 1;
#endif
  }
  if(argc>1&&!strcmp(argv[1],"--production")){
#ifdef AO_PRODUCTION
   AaRequest request;AaResponse response;g_worldBound=1;g_canBind=0;g_worldEpoch=1;g_activeApp=(void*)(uintptr_t)0x4242;g_actionsEnabled=1;fixtureProductionEnabled=1;strcpy_s(g_actionRoot,sizeof(g_actionRoot),".");g_last=0;AgentObservation_OnGameThread(thread);
   request=FixtureRequest(1);request.operation=AA_PRODUCTION_QUERY;response=FixtureAction(request);Check(response.status==AA_DONE&&response.code==AA_OK,"production-query");
   request=FixtureRequest(2);request.operation=AA_PRODUCTION_CREATE;request.hours=1;FixtureAction(request);Check(g_pendingAction.id==2&&fixtureProductionCreated,"normal-production-create");
   AcquireSRWLockExclusive(&g_publishLock);ActionsOnFrame();ReleaseSRWLockExclusive(&g_publishLock);Check(!g_pendingAction.id,"production-create-confirmed");
   request=FixtureRequest(3);request.operation=AA_PRODUCTION_ASSIGN;request.reserved=3;FixtureAction(request);Check(g_pendingAction.id==3&&fixtureProductionFactories==3,"normal-production-assignment");
   AcquireSRWLockExclusive(&g_publishLock);ActionsOnFrame();ReleaseSRWLockExclusive(&g_publishLock);Check(!g_pendingAction.id,"production-assignment-confirmed");
   printf("production available=1 checks=%d failed=%d fixture_only=1\n",checks,failed);return failed?1:0;
#else
   puts("production available=0 PRODUCTION_ENDPOINT_MISSING fixture_only=1");return 1;
#endif
  }
  if(argc>1&&!strcmp(argv[1],"--construction")){
#ifdef AO_CONSTRUCTION
   AaRequest request;AaResponse response;g_worldBound=1;g_canBind=0;g_worldEpoch=1;g_activeApp=(void*)(uintptr_t)0x4242;g_actionsEnabled=1;fixtureConstructionEnabled=1;strcpy_s(g_actionRoot,sizeof(g_actionRoot),".");g_last=0;AgentObservation_OnGameThread(thread);
   request=FixtureRequest(1);request.operation=AA_CONSTRUCTION_QUERY;response=FixtureAction(request);Check(response.status==AA_DONE&&response.code==AA_OK,"construction-query");
   request=FixtureRequest(2);request.operation=AA_CONSTRUCTION_QUEUE;request.hours=1;request.reserved=2;FixtureAction(request);Check(g_pendingAction.id==2&&fixtureConstructionQueued,"normal-construction-queue");
   AcquireSRWLockExclusive(&g_publishLock);ActionsOnFrame();ReleaseSRWLockExclusive(&g_publishLock);Check(!g_pendingAction.id,"construction-confirmed");
   request=FixtureRequest(3);request.operation=AA_CONSTRUCTION_QUEUE;request.hours=1;request.reserved=2;response=FixtureAction(request);Check(response.status==AA_REJECTED,"duplicate-construction-denied");
   printf("construction available=1 checks=%d failed=%d fixture_only=1\n",checks,failed);return failed?1:0;
#else
   puts("construction available=0 CONSTRUCTION_ENDPOINT_MISSING fixture_only=1");return 1;
#endif
  }
  if(argc>1&&!strcmp(argv[1],"--research")){
#ifdef AO_RESEARCH
   AaRequest request;AaResponse response;uint64_t old;
   g_worldBound=1;g_canBind=0;g_worldEpoch=1;g_activeApp=(void*)(uintptr_t)0x4242;g_actionsEnabled=1;fixtureResearchEnabled=1;strcpy_s(g_actionRoot,sizeof(g_actionRoot),".");
   g_last=0;AgentObservation_OnGameThread(thread);old=g_actionRevision;
   request=FixtureRequest(1);request.operation=AA_RESEARCH_QUERY;response=FixtureAction(request);Check(response.status==AA_DONE&&response.code==AA_OK,"research-query");
   request=FixtureRequest(2);request.operation=AA_RESEARCH_START;request.reserved=7;FixtureAction(request);Check(g_pendingAction.id==2&&fixtureResearchTechnology==7,"research-native-queue-start");
   AcquireSRWLockExclusive(&g_publishLock);ActionsOnFrame();ReleaseSRWLockExclusive(&g_publishLock);
   Check(!g_pendingAction.id&&g_actionRevision>old,"research-confirmed-and-revision-changed");
   request=FixtureRequest(3);request.operation=AA_RESEARCH_START;request.reserved=7;response=FixtureAction(request);Check(response.status==AA_REJECTED&&response.code==AA_CONTEXT,"occupied-research-denied");
   printf("research available=1 checks=%d failed=%d fixture_only=1\n",checks,failed);return failed?1:0;
#else
   puts("research available=0 RESEARCH_ENDPOINT_MISSING fixture_only=1");return 1;
#endif
  }
  if(argc>1&&!strcmp(argv[1],"--typed-time")){
#ifdef AO_TIME
   AaRequest request;AaResponse response;FILE* file=NULL;char path[256];
   g_worldBound=1;g_canBind=0;g_worldEpoch=1;g_activeApp=(void*)(uintptr_t)0x4242;g_actionsEnabled=1;strcpy_s(g_actionRoot,sizeof(g_actionRoot),".");
   g_last=0;AgentObservation_OnGameThread(thread);
   request=FixtureRequest(1);response=FixtureAction(request);Check(response.status==AA_DONE&&response.code==AA_OK&&response.paused==1,"typed-pause");
   request=FixtureRequest(2);request.world++;response=FixtureAction(request);Check(response.code==AA_WORLD,"wrong-world");
   request=FixtureRequest(3);request.revision++;response=FixtureAction(request);Check(response.code==AA_REVISION,"stale-action-revision");
   request=FixtureRequest(4);request.deadline=clockValue-1;response=FixtureAction(request);Check(response.code==AA_EXPIRED,"expired-action");
   request=FixtureRequest(5);request.instance++;response=FixtureAction(request);Check(response.code==AA_SESSION,"wrong-publisher");
   request=FixtureRequest(6);request.operation=999;response=FixtureAction(request);Check(response.code==AA_BAD_REQUEST,"no-generic-operation");
   request=FixtureRequest(7);response=FixtureAction(request);response=FixtureAction(request);Check(response.code==AA_DUPLICATE,"duplicate-not-reexecuted");
   request=FixtureRequest(8);request.operation=AA_ADVANCE;request.hours=1;FixtureAction(request);Check(g_pendingAction.id==8&&fixturePaused==0,"natural-step-started");
   rawOverride=1001;clockValue+=250;AcquireSRWLockExclusive(&g_publishLock);ActionsOnFrame();ReleaseSRWLockExclusive(&g_publishLock);
   sprintf_s(path,sizeof(path),"action-%lu-%016llx.response",GetCurrentProcessId(),request.id);fopen_s(&file,path,"rb");if(file){fread(&response,1,sizeof(response),file);fclose(file);}
   Check(response.status==AA_DONE&&response.code==AA_OK&&response.after_raw-response.before_raw==1&&fixturePaused==1,"bounded-step-repaused");
   mode=2;g_last=0;AgentObservation_OnGameThread(thread);request=FixtureRequest(9);response=FixtureAction(request);Check(response.code==AA_CONTEXT&&fixturePaused==1,"multiplayer-denied");
   mode=0;fixtureCanControl=0;g_last=0;AgentObservation_OnGameThread(thread);request=FixtureRequest(10);response=FixtureAction(request);Check(response.code==AA_CONTEXT&&fixturePaused==1,"native-control-blocked");
   fixtureCanControl=1;g_last=0;AgentObservation_OnGameThread(thread);request=FixtureRequest(11);request.operation=AA_ADVANCE;request.hours=24;request.deadline=clockValue+1;FixtureAction(request);
   clockValue+=2;AcquireSRWLockExclusive(&g_publishLock);ActionsOnFrame();ReleaseSRWLockExclusive(&g_publishLock);
   sprintf_s(path,sizeof(path),"action-%lu-%016llx.response",GetCurrentProcessId(),request.id);fopen_s(&file,path,"rb");if(file){fread(&response,1,sizeof(response),file);fclose(file);}
   Check(response.code==AA_TIMEOUT&&fixturePaused==1,"timeout-repauses");
   clockStep=1;request=FixtureRequest(12);response=FixtureAction(request);clockStep=0;
   Check(response.status==AA_DONE&&response.code==AA_OK,"fresh-publish-clock-does-not-underflow");
   printf("typed_time available=1 checks=%d failed=%d fixture_only=1\n",checks,failed);return failed?1:0;
#else
   puts("typed_time available=0 TIME_ENDPOINT_MISSING fixture_only=1");return 1;
#endif
  }
  if(argc>1&&!strcmp(argv[1],"--destroy-boundary")){
#ifdef AO_WORLD_EXITED
   void* object=(void*)(uintptr_t)0x4242;g_activeApp=object;g_destroy=FixtureDestroy;
   ObserveDestroy(object);clockValue+=250;AgentObservation_OnGameThread(thread);
   Check(g_view->snapshot.reason==AO_WORLD_EXITED&&!g_view->snapshot.flags,"destroyed-world-stays-closed");
   printf("destroyed_date_available=%d reason=%u\n",!!(g_view->snapshot.flags&AO_DATE),g_view->snapshot.reason);
   AgentObservation_OnGameFrame(thread+1,object);Check(g_worldDestroyed,"wrong-thread-cannot-reenter");
   clockValue+=250;rawReads=countryReads=0;AgentObservation_OnGameFrame(thread,object);
   Check(g_view->snapshot.reason==AO_OK&&(g_view->snapshot.flags&AO_DATE),"new-native-frame-recapture");
   printf("reentered_date_available=%d checks=%d failed=%d fixture_only=1\n",!!(g_view->snapshot.flags&AO_DATE),checks,failed);return failed?1:0;
#else
   printf("destroyed_date_available=%d reason=%u\n",!!(g_view->snapshot.flags&AO_DATE),g_view->snapshot.reason);
   puts("WORLD_BOUNDARY_MISSING fixture_only=1");return 1;
#endif
  }
  if(argc>1&&!strcmp(argv[1],"--load-boundary")){
#ifdef AO_LOADING
   g_load=FixtureLoad;loadResult=0;ObserveLoad(NULL,NULL,NULL);
   clockValue+=250;AgentObservation_OnGameThread(thread);
   printf("load_failed_date_available=%d reason=%u\n",!!(g_view->snapshot.flags&AO_DATE),g_view->snapshot.reason);
   Check(g_view->snapshot.reason==AO_LOAD_FAILED&&!g_view->snapshot.flags,"failed-load-stays-closed");
   loadResult=1;ObserveLoad(NULL,NULL,NULL);
   clockValue+=250;rawReads=countryReads=0;AgentObservation_OnGameThread(thread);
   Check(g_view->snapshot.reason==AO_OK&&(g_view->snapshot.flags&AO_DATE),"success-recaptures-current-state");
   printf("load_recovered_date_available=%d reason=%u checks=%d failed=%d fixture_only=1\n",!!(g_view->snapshot.flags&AO_DATE),g_view->snapshot.reason,checks,failed);
   return failed?1:0;
#else
   printf("load_failed_date_available=%d reason=%u\n",!!(g_view->snapshot.flags&AO_DATE),g_view->snapshot.reason);
   puts("LOAD_BOUNDARY_MISSING fixture_only=1");return 1;
#endif
  }
  if(argc>1&&!strcmp(argv[1],"--serve")){
   char line[32];printf("READY %lu\n",GetCurrentProcessId());fflush(stdout);
   while(fgets(line,sizeof(line),stdin)){if(!strncmp(line,"quit",4))break;clockValue=RealClock();g_last=0;rawReads=0;AgentObservation_OnGameThread(thread);}
   return 0;
  }
  for(i=0;i<8;++i){
   mode=i;rawReads=0;clockValue+=250;AgentObservation_OnGameThread(thread);
   Check(g_view->snapshot.reason==reasons[i],"capture-reason");
   Check(g_view->snapshot.pid==GetCurrentProcessId()&&g_view->snapshot.thread==thread,"capture-identity");
   Check((g_view->sequence&1)==0&&g_view->snapshot.revision==(uint64_t)i+2,"seqlock-revision");
   Check(i==0?(g_view->snapshot.country==42&&(g_view->snapshot.flags&AO_COUNTRY)):(g_view->snapshot.country==0&&!(g_view->snapshot.flags&AO_COUNTRY)),"country-gated");
   Check(!!(g_view->snapshot.flags&AO_DATE)==(i==0),"date-gated");
   if(i==0)Check(g_view->snapshot.hour==13,"game-hour-not-zero-based");
  }
  for(i=8;i<=10;++i){mode=i;rawReads=countryReads=0;clockValue+=250;AgentObservation_OnGameThread(thread);Check((g_view->snapshot.flags&AO_DATE)&&!(g_view->snapshot.flags&AO_COUNTRY)&&g_view->snapshot.country==0,"country-failure-no-date-loss");Check(g_view->snapshot.country_reason==(unsigned)(i==8?APC_GETTER_CHANGED:i==9?APC_INCONSISTENT:APC_NO_COUNTRY),"country-failure-reason");}
  {ULONGLONG revision=g_view->snapshot.revision;AgentObservation_OnGameThread(thread);Check(g_view->snapshot.revision==revision,"rate-limit");AgentObservation_OnGameThread(thread+1);Check(g_view->snapshot.revision==revision,"wrong-thread-no-publish");}
  {wchar_t name[128];HANDLE handle;_snwprintf_s(name,_countof(name),_TRUNCATE,L"Local\\HOI4-Agent-Bridge-observation-v3-%lu",GetCurrentProcessId());handle=OpenFileMappingW(FILE_MAP_READ,FALSE,name);Check(handle!=NULL,"read-access");if(handle)CloseHandle(handle);handle=OpenFileMappingW(FILE_MAP_WRITE,FALSE,name);Check(handle==NULL,"write-access-denied");if(handle)CloseHandle(handle);}
 }
 printf("native_observation checks=%d failed=%d fixture_only=1\n",checks,failed);return failed?1:0;
}

int NativeAdapter_TradeReady(void){return 0;}
int NativeAdapter_TradeImport(unsigned id,unsigned units){(void)id;(void)units;return 0;}
int NativeAdapter_TradeImported(unsigned id,unsigned units){(void)id;(void)units;return 0;}

int NativeAdapter_TradeAdjust(unsigned id,unsigned units){(void)id;(void)units;return 0;}

int NativeAdapter_TradeManageReady(void){return 0;}

int NativeAdapter_DeploymentReady(void){return 0;}
int NativeAdapter_DeploymentStart(unsigned group,unsigned line){(void)group;(void)line;return 0;}
int NativeAdapter_DeploymentStarted(unsigned group,unsigned line){(void)group;(void)line;return 0;}
int NativeAdapter_TrainingReady(void){return 0;}
int NativeAdapter_TrainingStart(unsigned item,unsigned province){(void)item;(void)province;return 0;}
int NativeAdapter_TrainingStarted(unsigned item,unsigned province){(void)item;(void)province;return 0;}

int NativeAdapter_DiplomacyReady(void){return fixtureDiplomacyEnabled?1:0;}
int NativeAdapter_DiplomacyImprove(unsigned target){if(!fixtureDiplomacyEnabled||target!=4||fixtureDiplomacyPresent||fixtureAdvisorFunds<10)return 0;++fixtureDiplomacyCalls;fixtureAdvisorFunds-=10;fixtureDiplomacyPresent=1;return 1;}
int NativeAdapter_DiplomacyImproved(unsigned target){return target==4?(fixtureDiplomacyPresent?1:0):-1;}

int NativeAdapter_DiplomacyStopReady(void){return fixtureDiplomacyEnabled?1:0;}
int NativeAdapter_DiplomacyStop(unsigned target){if(!fixtureDiplomacyEnabled||target!=4||!fixtureDiplomacyPresent)return 0;++fixtureDiplomacyCalls;fixtureDiplomacyPresent=0;return 1;}
int NativeAdapter_DiplomacyStopped(unsigned target){return target==4?(!fixtureDiplomacyPresent?1:0):-1;}

void* NativeAdapter_DiplomaticObserverTarget(void){return NULL;}
void NativeAdapter_DiplomaticObserverReady(int ready){(void)ready;}
void NativeAdapter_DiplomacyWorld(unsigned long long world){(void)world;}
int NativeAdapter_ReadDiplomaticEvent(void* action,NativeDiplomaticEvent* event){(void)action;(void)event;return 0;}
void NativeAdapter_RecordDiplomaticEvent(const NativeDiplomaticEvent* event,unsigned long long world,int raw){(void)event;(void)world;(void)raw;}
int NativeAdapter_MilitaryAccessRequest(unsigned target,unsigned long long world){if(target!=4||world!=1)return 0;++fixtureMilitarySent;return 1;}
int NativeAdapter_MilitaryAccessRequested(unsigned target,unsigned long long world){return target==4&&world==1?(fixtureMilitaryConfirmed?1:0):-1;}

int NativeAdapter_AirTraining(unsigned long long id,unsigned enabled){(void)id;(void)enabled;return 0;}
int NativeAdapter_AirTrained(unsigned long long id,unsigned enabled){(void)id;(void)enabled;return -1;}

int NativeAdapter_AirRegionOptions(const char* path,unsigned long long id){(void)path;(void)id;return 0;}
int NativeAdapter_AirAssignRegion(unsigned long long id,unsigned region){(void)id;(void)region;return 0;}
int NativeAdapter_AirAssignedRegion(unsigned long long id,unsigned region){(void)id;(void)region;return -1;}
int NativeAdapter_AirSetMission(unsigned long long id,unsigned mission,unsigned enabled){(void)id;(void)mission;(void)enabled;return 0;}
int NativeAdapter_AirMissionSelected(unsigned long long id,unsigned mission,unsigned enabled){(void)id;(void)mission;(void)enabled;return -1;}

int NativeAdapter_NavyRegionOptions(const char* p,unsigned long long id){(void)p;(void)id;return 0;}
int NativeAdapter_NavyAddRegion(unsigned long long id,unsigned target){(void)id;(void)target;return 0;}
int NativeAdapter_NavyRegionAdded(unsigned long long id,unsigned target){(void)id;(void)target;return -1;}
int NativeAdapter_NavySetType(unsigned long long id,unsigned mission){(void)id;(void)mission;return 0;}
int NativeAdapter_NavyTypeSet(unsigned long long id,unsigned mission){(void)id;(void)mission;return -1;}

int NativeAdapter_NavyReturnHome(unsigned long long id){(void)id;return 0;}
int NativeAdapter_NavyReturnIssued(unsigned long long id){(void)id;return -1;}

void* NativeAdapter_DecisionObserverTarget(void){return NULL;}
void NativeAdapter_DecisionObserverReady(int ready){(void)ready;}
void NativeAdapter_DecisionWorld(unsigned long long world){(void)world;}
int NativeAdapter_ReadDecisionEvent(void* p,unsigned* c,unsigned long long* o){(void)p;(void)c;(void)o;return 0;}
void NativeAdapter_RecordDecisionEvent(unsigned c,unsigned long long o,unsigned long long w){(void)c;(void)o;(void)w;}
int NativeAdapter_DecisionDescribe(const char* p,unsigned id){(void)p;(void)id;return 0;}
int NativeAdapter_DecisionSelect(unsigned id,unsigned long long w){(void)id;(void)w;return 0;}
int NativeAdapter_DecisionSelected(unsigned id,unsigned long long w){(void)id;(void)w;return -1;}

int NativeAdapter_WarJustificationOptions(const char* p,unsigned t){(void)p;(void)t;return 0;}
int NativeAdapter_WarJustifyState(unsigned t,unsigned s){(void)t;(void)s;return 0;}
int NativeAdapter_WarJustificationStarted(unsigned t){(void)t;return -1;}

void* NativeAdapter_HourObserverTarget(void){return NULL;}
int NativeAdapter_HourObserverReady(void* detour){(void)detour;return 0;}

int NativeAdapter_WaitCheck(unsigned flags,const NativeWaitWatch* watches,unsigned count,unsigned long long* unit){(void)flags;(void)watches;(void)count;if(unit)*unit=0;return 0;}

int NativeAdapter_ArmyAssign(unsigned long long unit,unsigned target){(void)unit;(void)target;return 0;}
int NativeAdapter_ArmyAssigned(unsigned long long unit){(void)unit;return -1;}

int NativeAdapter_ArmyTraining(unsigned index,unsigned enabled){(void)index;(void)enabled;return 0;}
int NativeAdapter_ArmyTrainingSelected(unsigned enabled){(void)enabled;return -1;}

int NativeAdapter_ArmyLeaderOptions(const char* p,unsigned i,unsigned long long w,unsigned long long r){(void)p;(void)i;(void)w;(void)r;return 0;}
int NativeAdapter_ArmyLeaderAssign(unsigned i,unsigned l,unsigned long long w,unsigned long long r){(void)i;(void)l;(void)w;(void)r;return 0;}
int NativeAdapter_ArmyLeaderAssigned(void){return -1;}

int NativeAdapter_FrontlineOptions(const char* p,unsigned a,unsigned long long w,unsigned long long r){(void)p;(void)a;(void)w;(void)r;return 0;}
int NativeAdapter_FrontlineCreate(unsigned a,unsigned c,unsigned long long w,unsigned long long r){(void)a;(void)c;(void)w;(void)r;return 0;}
int NativeAdapter_FrontlineCreated(void){return -1;}
int NativeAdapter_FrontlineDelete(unsigned a,unsigned id){(void)a;(void)id;return 0;}
int NativeAdapter_FrontlineDeleted(void){return -1;}

int NativeAdapter_PlanSet(unsigned a,unsigned id,unsigned enabled){(void)a;(void)id;(void)enabled;return 0;}
int NativeAdapter_PlanSelected(void){return -1;}

int NativeAdapter_OffensiveOptions(const char*p,unsigned a,unsigned long long w,unsigned long long r){(void)p;(void)a;(void)w;(void)r;return 0;}
int NativeAdapter_OffensiveCreate(unsigned a,unsigned c,unsigned long long w,unsigned long long r){(void)a;(void)c;(void)w;(void)r;return 0;}
int NativeAdapter_OffensiveCreated(void){return -1;}

int NativeAdapter_OffensiveDelete(unsigned a,unsigned id){(void)a;(void)id;return 0;}
int NativeAdapter_OffensiveDeleted(void){return -1;}

int NativeAdapter_WarCancelJustification(unsigned t){(void)t;return 0;}
int NativeAdapter_WarJustificationCancelled(unsigned t){(void)t;return -1;}
int NativeAdapter_TemplateUpdate(unsigned packed,unsigned definitionId){(void)packed;(void)definitionId;return 0;}
int NativeAdapter_TemplateUpdated(unsigned packed,unsigned definitionId){(void)packed;(void)definitionId;return -1;}
int NativeAdapter_EventsDismissPopup(unsigned id){(void)id;return 0;}
int NativeAdapter_EventsDismissedPopup(unsigned id){(void)id;return -1;}
int NativeAdapter_ResearchReplace(unsigned int slot,unsigned int technology){(void)slot;(void)technology;return 0;}
int NativeAdapter_ResearchCloseScreen(void){return 0;}
int NativeAdapter_ResearchScreenClosed(void){return -1;}
int NativeAdapter_PoliticsSelectIdea(unsigned id){(void)id;return 0;}
int NativeAdapter_PoliticsIdeaSelected(unsigned id){(void)id;return -1;}
int NativeAdapter_PoliticsReplaceIdea(unsigned packed){(void)packed;return 0;}
int NativeAdapter_PoliticsIdeaReplaced(unsigned packed){(void)packed;return -1;}
int NativeAdapter_DoctrineUnlockGrand(unsigned grandId){(void)grandId;return 0;}
int NativeAdapter_DoctrineGrandUnlocked(unsigned grandId){(void)grandId;return -1;}
int NativeAdapter_DoctrineUnlockSub(unsigned packed){(void)packed;return 0;}
int NativeAdapter_DoctrineSubUnlocked(unsigned packed){(void)packed;return -1;}
int NativeAdapter_ProductionSetMio(unsigned packed){(void)packed;return 0;}
int NativeAdapter_ProductionMioApplied(unsigned packed){(void)packed;return -1;}
int NativeAdapter_ArmyCreateAll(unsigned* unassignedBefore){if(unassignedBefore)*unassignedBefore=0;return 0;}
int NativeAdapter_ArmyCreatedAll(unsigned unassignedBefore){(void)unassignedBefore;return -1;}
int NativeAdapter_ArmySplitHalf(unsigned army,unsigned* armiesBefore,unsigned* sizeBefore){(void)army;if(armiesBefore)*armiesBefore=0;if(sizeBefore)*sizeBefore=0;return 0;}
int NativeAdapter_ArmySplitCompleted(unsigned armiesBefore){(void)armiesBefore;return -1;}
int NativeAdapter_LeaderPromote(unsigned leader){(void)leader;return 0;}
int NativeAdapter_LeaderPromoted(unsigned leader){(void)leader;return -1;}
int NativeAdapter_ArmyGroupCreate(unsigned army,unsigned* groupsBefore){(void)army;if(groupsBefore)*groupsBefore=0;return 0;}
int NativeAdapter_ArmyGroupCreated(unsigned groupsBefore){(void)groupsBefore;return -1;}
int NativeAdapter_ArmyGroupAssign(unsigned army,unsigned group){(void)army;(void)group;return 0;}
int NativeAdapter_ArmyGroupAssigned(unsigned army,unsigned group){(void)army;(void)group;return -1;}
int NativeAdapter_ArmyGroupLeaderAssign(unsigned group,unsigned leader){(void)group;(void)leader;return 0;}
int NativeAdapter_ArmyGroupLeaderAssigned(unsigned group,unsigned leader){(void)group;(void)leader;return -1;}
int NativeAdapter_ResearchHasIdleSlot(void){return -1;}
int NativeAdapter_ResearchAutoClose(int onlyWhenFull){(void)onlyWhenFull;return 0;}
int NativeAdapter_ResearchAssignScientist(unsigned facility,unsigned scientist){(void)facility;(void)scientist;return 0;}
int NativeAdapter_ResearchScientistAssigned(unsigned facility,unsigned scientist){(void)facility;(void)scientist;return -1;}
int NativeAdapter_LeaderRecruit(unsigned leaderType,unsigned* countBefore){(void)leaderType;if(countBefore)*countBefore=0;return 0;}
int NativeAdapter_LeaderRecruited(unsigned leaderType,unsigned countBefore){(void)leaderType;(void)countBefore;return -1;}
int NativeAdapter_MapJson(const char* path){(void)path;return 0;}
int NativeAdapter_LocalizeJson(const char* requestPath,const char* outputPath){(void)requestPath;(void)outputPath;return 0;}
int NativeAdapter_DiplomacyCallAlly(unsigned allyCountryId,unsigned enemyCountryId){(void)allyCountryId;(void)enemyCountryId;return 0;}
int NativeAdapter_DiplomacyCallAllyConfirmed(unsigned allyCountryId,unsigned enemyCountryId){(void)allyCountryId;(void)enemyCountryId;return -1;}
int NativeAdapter_FocusDescribe(const char* path,unsigned index){(void)path;(void)index;return 0;}
int NativeAdapter_WorldJson(const char* path){(void)path;return 0;}
int NativeAdapter_TestFastSimEnabled(void){return 0;}
int NativeAdapter_TestFastSimBurst(unsigned maxHours,unsigned waitFlags,const NativeWaitWatch* watches,unsigned watchCount,unsigned maxBurstMs,unsigned* advancedOut,unsigned* stopReasonOut,unsigned long long* stopUnitOut,unsigned* lostProvOut,int* stopKindOut){(void)maxHours;(void)waitFlags;(void)watches;(void)watchCount;(void)maxBurstMs;if(advancedOut)*advancedOut=0;if(stopReasonOut)*stopReasonOut=0;if(stopUnitOut)*stopUnitOut=0;if(lostProvOut)*lostProvOut=0;if(stopKindOut)*stopKindOut=-1;return 0;}
int NativeAdapter_TestFixtureConsoleEnabled(void){return 0;}
int NativeAdapter_TestFixtureRunConsole(const char* cmdName,const char* const* argv,int argc,int* okOut,char* msgOut,unsigned msgCap){(void)cmdName;(void)argv;(void)argc;if(okOut)*okOut=0;if(msgOut&&msgCap)msgOut[0]=0;return 0;}
int NativeAdapter_NavyRefitShipCheck(void){return -1;}

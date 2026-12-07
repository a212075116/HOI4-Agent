#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <map>
#ifdef DIPLOMACY_SOURCE_AVAILABLE
struct ResearchView {unsigned country=1;};
static BYTE* g_base;static std::map<void*,int> alive;
static bool failAction,failCommand,badType,badMode,badKey,badCommandType,shapeOK,stopReady,expectStart;
static unsigned freedActions,freedCommands,doubleFree,costCalls;static long long price=1000000;
void ConstructionRelease(void* p){if(!p)return;auto it=alive.find(p);if(it==alive.end()){++doubleFree;return;}if(it->second==1)++freedActions;else ++freedCommands;alive.erase(it);free(p);}
void* __fastcall Allocate(size_t n){if(failAction)return nullptr;void* p=calloc(1,n);alive[p]=1;return p;}
void* __fastcall Construct(void* p){*(uintptr_t*)p=badType?0:0x298cb40;*((BYTE*)p+0x10)=1;*(unsigned*)((BYTE*)p+8)=badKey?0:0x2cd7;*((BYTE*)p+0x71)=badMode?0:1;return p;}
void* __fastcall ConstructMilitary(void* p){Construct(p);*(uintptr_t*)p=0x298c2c0;*(unsigned*)((BYTE*)p+8)=0x2934;*((BYTE*)p+0x10)=0;return p;}
bool DiplomacyStopBindings(){return stopReady;}
void* __fastcall Cost(void* action,long long* value,void* text){++costCalls;if(text)shapeOK=false;*value=*((BYTE*)action+0x71)?price:0;return value;}
void* __fastcall Factory(void** out,void** input){BYTE* a=(BYTE*)*input;shapeOK=shapeOK&&a[0x71]==(expectStart?1:0)&&*(unsigned*)(a+0x14)==1&&*(unsigned*)(a+0x18)==1&&*(unsigned*)(a+0x1c)==4&&*(unsigned*)(a+0x20)==4;
 if(failCommand){ConstructionRelease(*input);*out=nullptr;return out;}
 ConstructionRelease(*input);*input=nullptr;*out=calloc(1,0x30);alive[*out]=2;*(uintptr_t*)*out=badCommandType?0:0x298b708;return out;}
bool Read(const void* p,void* out,size_t n){memcpy(out,p,n);return true;}
bool ResearchObject(uintptr_t p,DWORD tag){return p&&*(uintptr_t*)p==tag;}
/* ACTUAL_COMMAND */
void Thunk(DWORD offset,void* fn){BYTE* page=g_base+(offset&~4095u);VirtualAlloc(page,4096,MEM_COMMIT,PAGE_READWRITE);BYTE code[12]={0x48,0xb8};memcpy(code+2,&fn,8);code[10]=0xff;code[11]=0xe0;memcpy(g_base+offset,code,12);DWORD old;VirtualProtect(page,4096,PAGE_EXECUTE_READ,&old);FlushInstructionCache(GetCurrentProcess(),page,4096);}
void Reset(){failAction=failCommand=badType=badMode=badKey=badCommandType=false;shapeOK=stopReady=expectStart=true;freedActions=freedCommands=doubleFree=costCalls=0;price=1000000;}
#define CHECK(x) do{++cases;if(!(x)){printf("DIPLOMACY_OWNERSHIP_FAIL case=%u double_free=%u\n",cases,doubleFree);return 2;}}while(0)
int main(){unsigned cases=0;g_base=(BYTE*)VirtualAlloc(nullptr,0x2200000,MEM_RESERVE,PAGE_NOACCESS);if(!g_base)return 3;Thunk(0x21c9af0,(void*)&Allocate);Thunk(0x10fa5d0,(void*)&Construct);Thunk(0x1126cf0,(void*)&Cost);Thunk(0x1102da0,(void*)&Factory);ResearchView own;long long cost=0;void* command;
Reset();command=DiplomacyCommand(own,4,&cost);CHECK(command&&cost==1000000&&shapeOK&&costCalls==1);ConstructionRelease(command);CHECK(freedActions==1&&freedCommands==1&&!doubleFree&&alive.empty());
Reset();failAction=true;CHECK(!DiplomacyCommand(own,4,&cost)&&alive.empty());
Reset();badType=true;CHECK(!DiplomacyCommand(own,4,&cost)&&freedActions==1&&alive.empty());
Reset();badMode=true;CHECK(!DiplomacyCommand(own,4,&cost)&&freedActions==1&&alive.empty());
Reset();badKey=true;CHECK(!DiplomacyCommand(own,4,&cost)&&freedActions==1&&alive.empty());
Reset();price=-1;CHECK(!DiplomacyCommand(own,4,&cost)&&freedActions==1&&alive.empty());
Reset();price=1000000000001ll;CHECK(!DiplomacyCommand(own,4,&cost)&&freedActions==1&&alive.empty());
Reset();failCommand=true;CHECK(!DiplomacyCommand(own,4,&cost));CHECK(freedActions==1&&!doubleFree&&alive.empty());
Reset();badCommandType=true;CHECK(!DiplomacyCommand(own,4,&cost));CHECK(freedActions==1&&freedCommands==1&&!doubleFree&&alive.empty());
Reset();command=DiplomacyCommand(own,4,nullptr);CHECK(command&&costCalls==0&&shapeOK);ConstructionRelease(command);CHECK(alive.empty()&&!doubleFree);
#ifdef DIPLOMACY_STOP_SOURCE_AVAILABLE
Reset();expectStart=false;command=DiplomacyCommand(own,4,&cost,false);CHECK(command&&cost==0&&shapeOK&&costCalls==1);ConstructionRelease(command);CHECK(alive.empty()&&!doubleFree);
Reset();expectStart=false;failCommand=true;CHECK(!DiplomacyCommand(own,4,&cost,false));CHECK(freedActions==1&&!doubleFree&&alive.empty());
Reset();expectStart=false;stopReady=false;CHECK(!DiplomacyCommand(own,4,&cost,false)&&alive.empty()&&freedActions==0);
Reset();expectStart=false;badMode=true;CHECK(!DiplomacyCommand(own,4,&cost,false)&&alive.empty()&&freedActions==1);
#endif
#ifdef DIPLOMACY_SPEC_SOURCE_AVAILABLE
Thunk(0x10fa9e0,(void*)&ConstructMilitary);Thunk(0x634170,(void*)&Cost);
Reset();price=0;{DiplomacyCommandSpec spec={0x10fa9e0,0x298c2c0,0x2934,0x634170,0};command=DiplomacyBuildCommand(own,4,&cost,spec,true);CHECK(command&&cost==0&&shapeOK);ConstructionRelease(command);CHECK(alive.empty()&&!doubleFree);spec.unilateral=1;CHECK(!DiplomacyBuildCommand(own,4,&cost,spec,true)&&alive.empty());}
#endif
VirtualFree(g_base,0,MEM_RELEASE);
printf("DIPLOMACY_COMMAND_OWNERSHIP_OK cases=%u fixture_only=1\n",cases);return 0;}
#else
int main(){puts("DIPLOMACY_COMMAND_UNAVAILABLE");return 1;}
#endif
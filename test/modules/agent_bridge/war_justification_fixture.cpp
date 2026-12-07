#include <windows.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <map>
struct ResearchView {unsigned country=1;};
static BYTE* g_base;static std::map<void*,unsigned> alive;static unsigned freedAction,freedCommand,doubleFree;static bool failAction,failCommand,badType,badKey,badForce,badSend,badState,badCommand,shape;
void ConstructionRelease(void* p){if(!p)return;auto i=alive.find(p);if(i==alive.end()){++doubleFree;return;}if(i->second==1){++freedAction;free(*(void**)((BYTE*)p+0x78));}else ++freedCommand;alive.erase(i);free(p);}
void* __fastcall Allocate(size_t n){if(failAction)return nullptr;void* p=calloc(1,n);alive[p]=1;return p;}
void* __fastcall Construct(void* p){*(uintptr_t*)p=badType?0:0x298bc60;*(unsigned*)((BYTE*)p+8)=badKey?0:0x341b;*((BYTE*)p+0x70)=badForce?1:0;*((BYTE*)p+0x71)=badSend?0:1;return p;}
void* __fastcall Insert(void* p,unsigned index,const unsigned* ids,unsigned count){shape=shape&&index==0&&count==1;*(void**)p=malloc(4);**(unsigned**)p=*ids+(badState?1:0);*(unsigned*)((BYTE*)p+8)=1;*(unsigned*)((BYTE*)p+12)=1;return p;}
void* __fastcall Factory(void** out,void** input){BYTE* p=(BYTE*)*input;shape=shape&&*(unsigned*)(p+0x14)==1&&*(unsigned*)(p+0x18)==1&&*(unsigned*)(p+0x1c)==10&&*(unsigned*)(p+0x20)==10&&*(uintptr_t*)(p+0x90)==303;ConstructionRelease(*input);*input=nullptr;if(failCommand){*out=nullptr;return out;}*out=calloc(1,0x30);alive[*out]=2;*(uintptr_t*)*out=badCommand?0:0x298b708;return out;}
bool Read(const void* p,void* out,size_t n){if(!p)return false;memcpy(out,p,n);return true;}
bool Ptr(const void* p,uintptr_t& out){return Read(p,&out,8);}
bool ResearchObject(uintptr_t p,DWORD type){return p&&*(uintptr_t*)p==type;}
/* ACTUAL_WAR_BUILDERS */
void Thunk(DWORD at,void* fn){BYTE* page=g_base+(at&~4095u);VirtualAlloc(page,4096,MEM_COMMIT,PAGE_READWRITE);BYTE code[12]={0x48,0xb8};memcpy(code+2,&fn,8);code[10]=0xff;code[11]=0xe0;memcpy(g_base+at,code,12);DWORD old;VirtualProtect(page,4096,PAGE_EXECUTE_READ,&old);}
void Reset(){failAction=failCommand=badType=badKey=badForce=badSend=badState=badCommand=false;shape=true;freedAction=freedCommand=doubleFree=0;}
#define CHECK(x) do{++cases;if(!(x)){printf("WAR_JUSTIFICATION_FAIL case=%u\n",cases);return 2;}}while(0)
int main(){unsigned cases=0;g_base=(BYTE*)VirtualAlloc(nullptr,0x2300000,MEM_RESERVE,PAGE_NOACCESS);if(!g_base)return 3;Thunk(0x21c9af0,(void*)&Allocate);Thunk(0x10fa120,(void*)&Construct);Thunk(0x1e1640,(void*)&Insert);Thunk(0x1102da0,(void*)&Factory);ResearchView own;
CHECK(WarStateInput(10,1,85));CHECK(!WarStateInput(1,1,85));CHECK(!WarStateInput(0,1,85));CHECK(!WarStateInput(10,1,0));CHECK(!WarStateInput(10,1,100001));
CHECK(WarQuoteMatches(7,7,10,10,100,100));CHECK(!WarQuoteMatches(7,8,10,10,100,100));CHECK(!WarQuoteMatches(7,7,10,11,100,100));CHECK(!WarQuoteMatches(7,7,10,10,100,101));CHECK(!WarQuoteMatches(0,0,10,10,100,100));
Reset();void* a=WarAction(own,10,85,303);CHECK(a&&alive.size()==1);void* cmd=WarWrap(a);CHECK(cmd&&shape&&freedAction==1);ConstructionRelease(cmd);CHECK(alive.empty()&&freedCommand==1&&!doubleFree);
Reset();failAction=true;CHECK(!WarAction(own,10,85,303)&&alive.empty());
Reset();badType=true;CHECK(!WarAction(own,10,85,303)&&freedAction==1&&alive.empty());
Reset();badKey=true;CHECK(!WarAction(own,10,85,303)&&freedAction==1&&alive.empty());
Reset();badForce=true;CHECK(!WarAction(own,10,85,303)&&freedAction==1&&alive.empty());
Reset();badSend=true;CHECK(!WarAction(own,10,85,303)&&freedAction==1&&alive.empty());
Reset();badState=true;CHECK(!WarAction(own,10,85,303)&&freedAction==1&&alive.empty());
Reset();a=WarAction(own,10,85,303);failCommand=true;CHECK(!WarWrap(a)&&freedAction==1&&alive.empty()&&!doubleFree);
Reset();a=WarAction(own,10,85,303);badCommand=true;CHECK(!WarWrap(a)&&freedAction==1&&freedCommand==1&&alive.empty()&&!doubleFree);
printf("WAR_JUSTIFICATION_ACTUAL_INPUT_QUOTE_OWNERSHIP_OK cases=%u fixture_only=1\n",cases);VirtualFree(g_base,0,MEM_RELEASE);return 0;}

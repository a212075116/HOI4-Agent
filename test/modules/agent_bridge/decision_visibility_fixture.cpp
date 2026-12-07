#include <windows.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
static BYTE* g_base;static unsigned constructed,destroyed,evaluated;
bool Read(const void* p,void* out,size_t n){if(!p)return false;memcpy(out,p,n);return true;}
bool Ptr(const void* p,uintptr_t& out){return Read(p,&out,8);}
bool Execute(DWORD fn){return fn==0x2000;}
DWORD ResearchFileSlot(DWORD table,unsigned slot){return table==0x1000&&slot==3?0x2000:0;}
bool ResearchObject(uintptr_t p,DWORD tag){return p&&*(uintptr_t*)p==tag;}
void* __fastcall Construct(void* p,unsigned seed){++constructed;memset(p,0,176);return seed?nullptr:p;}
void __fastcall Root(void* p,const unsigned* country,unsigned char root){if(root)*(unsigned*)p=*country;}
void __fastcall Destroy(void* p){(void)p;++destroyed;}
unsigned char __fastcall Evaluate(void* c,void* scope){++evaluated;return *(unsigned*)scope==1&&*((BYTE*)c+0x18);}
/* ACTUAL_VISIBILITY */
void Thunk(DWORD at,void* fn){BYTE* page=g_base+(at&~4095u);VirtualAlloc(page,4096,MEM_COMMIT,PAGE_READWRITE);BYTE code[12]={0x48,0xb8};memcpy(code+2,&fn,8);code[10]=0xff;code[11]=0xe0;memcpy(g_base+at,code,12);DWORD old;VirtualProtect(page,4096,PAGE_EXECUTE_READ,&old);}
#define CHECK(x) do{++cases;if(!(x)){printf("VISIBILITY_FAIL case=%u\n",cases);return 2;}}while(0)
int main(){unsigned cases=0,country=1;BYTE category[0x180]={},definition[0x200]={};g_base=(BYTE*)VirtualAlloc(nullptr,0x600000,MEM_RESERVE,PAGE_NOACCESS);if(!g_base)return 3;
Thunk(0x534fe0,(void*)&Construct);Thunk(0x53a610,(void*)&Root);Thunk(0x535820,(void*)&Destroy);Thunk(0x2000,(void*)&Evaluate);VirtualAlloc(g_base+0x1000,4096,MEM_COMMIT,PAGE_READWRITE);*(uintptr_t*)(g_base+0x1000+24)=(uintptr_t)(g_base+0x2000);
*(uintptr_t*)category=0x27eb330;*(uintptr_t*)(definition+0x170)=(uintptr_t)category;
CHECK(DecisionVisible((uintptr_t)definition,&country)==1);CHECK(constructed==1&&destroyed==1&&evaluated==0);
*(uintptr_t*)(category+0xa0)=(uintptr_t)(g_base+0x1000);*(unsigned*)(category+0xb4)=1;category[0xb8]=0;
*(uintptr_t*)(definition+0x1d0)=(uintptr_t)(g_base+0x1000);*(unsigned*)(definition+0x1e4)=1;definition[0x1e8]=1;
CHECK(DecisionVisible((uintptr_t)definition,&country)==0);CHECK(evaluated==1);
category[0xb8]=1;definition[0x1e8]=0;CHECK(DecisionVisible((uintptr_t)definition,&country)==0);CHECK(evaluated==3);
definition[0x1e8]=1;CHECK(DecisionVisible((uintptr_t)definition,&country)==1);CHECK(evaluated==5);
*(unsigned*)(definition+0x1e4)=100001;CHECK(DecisionVisible((uintptr_t)definition,&country)==-1);CHECK(constructed==destroyed);
printf("DECISION_ACTUAL_TWO_LEVEL_VISIBILITY_OK cases=%u fixture_only=1\n",cases);VirtualFree(g_base,0,MEM_RELEASE);return 0;}

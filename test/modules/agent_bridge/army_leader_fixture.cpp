#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
/* PROTOCOL */
#define __fastcall
using BYTE=unsigned char;struct ArmyTarget{uint64_t id;uintptr_t object;};
struct MilitaryView{struct{unsigned country;}own;};struct ArmyLeaderRow{uint64_t army;};
static unsigned char source[64];
static int mode,allocated,released;static BYTE* g_base;
void* Factory(){if(mode==1)return nullptr;++allocated;return calloc(1,0x40);}
void* Ctor(void* p,void* leader,void* group,unsigned char flag){BYTE* b=(BYTE*)p;*(uint64_t*)(b+0x28)=mode==2?999:leader?*(uint64_t*)leader:0;*(uint64_t*)(b+0x30)=mode==3?0:*(uint64_t*)group;b[0x38]=mode==4?1:flag;return p;}
void* Resolver(const uint64_t*){return mode==8?nullptr:source;}
bool ResearchObject(uintptr_t p,unsigned){return p&&mode!=5&&mode!=9;}bool Read(const void* p,void* out,size_t n){if(mode==6)return false;memcpy(out,p,n);return true;}void ConstructionRelease(void* p){if(p){free(p);++released;}}
/* ACTUAL */
#define CHECK(x) do{if(!(x)){printf("FAIL line=%d\n",__LINE__);return 1;}++cases;}while(0)
int main(){int cases=0;CHECK(ArmyLeaderQuoteValid(2,3,2,3));CHECK(!ArmyLeaderQuoteValid(3,3,2,3));CHECK(!ArmyLeaderQuoteValid(2,4,2,3));CHECK(!ArmyLeaderQuoteValid(0,3,0,3));
 uint64_t group=0x24500000035ull,leader=0x100000036ull;ArmyTarget t={group,(uintptr_t)&group};
 for(unsigned remove=0;remove<=1;++remove)for(mode=0;mode<=6;++mode){void* p=ArmyLeaderCommand(remove?0:(uintptr_t)&leader,remove?0:leader,t);if(mode==0){CHECK(p!=nullptr);ConstructionRelease(p);}else CHECK(p==nullptr);CHECK(allocated==released);}
 MilitaryView v={{1}};ArmyLeaderRow row={0};mode=0;CHECK(ArmyLeaderSourceOwned(v,row));row.army=1;*(unsigned*)(source+0x3c)=1;CHECK(ArmyLeaderSourceOwned(v,row));*(unsigned*)(source+0x3c)=2;CHECK(!ArmyLeaderSourceOwned(v,row));*(unsigned*)(source+0x3c)=1;mode=8;CHECK(!ArmyLeaderSourceOwned(v,row));mode=9;CHECK(!ArmyLeaderSourceOwned(v,row));mode=0;
 AaRequest q={};q.version=1;q.bytes=64;q.operation=AA_ARMY_LEADER_ASSIGN;q.hours=1;CHECK(AaRequestShapeValid(&q,64));q.operation=AA_ARMY_LEADER_OPTIONS;CHECK(AaRequestShapeValid(&q,64));q.version=2;q.bytes=72;q.unit=0x100000033ull;q.hours=0;CHECK(!AaRequestShapeValid(&q,72));
 printf("ARMY_LEADER_ACTUAL_QUOTE_COMMAND_OWNERSHIP_OK cases=%d fixture_only=1\n",cases);return 0;}

#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
/* PROTOCOL */
#define __fastcall
using BYTE=unsigned char;struct ArmyTarget{uint64_t id;uintptr_t object;};
static int mode,allocations,releases;static BYTE* g_base;
void* Factory(){if(mode==1)return nullptr;++allocations;return calloc(1,0x50);}
void* Ctor(void* p,const uint64_t* id,void* group,int order){BYTE* b=(BYTE*)p;*(uint64_t**) (b+0x28)=(uint64_t*)malloc(8);**(uint64_t**)(b+0x28)=mode==2?*id+1:*id;*(unsigned*)(b+0x34)=mode==3?2:1;*(uint64_t*)(b+0x40)=mode==4?0:*(uint64_t*)group;*(int*)(b+0x48)=order;*(BYTE*)(b+0x4c)=mode==5?1:0;return p;}
bool ResearchObject(uintptr_t,unsigned){return mode!=6;}bool Ptr(const void* p,uintptr_t& out){memcpy(&out,p,8);return true;}bool Read(const void* p,void* out,size_t n){if(mode==7)return false;memcpy(out,p,n);return true;}
void ConstructionRelease(void* p){if(!p)return;free(*(void**)((BYTE*)p+0x28));free(p);++releases;}
/* ACTUAL_BUILDERS */
#define CHECK(x) do{if(!(x)){printf("FAIL line=%d\n",__LINE__);return 1;}++cases;}while(0)
int main(){int cases=0;uint64_t group=0x24500000035ull;ArmyTarget t={group,(uintptr_t)&group};
 CHECK(ArmyAssignInput(true,false,true));CHECK(!ArmyAssignInput(false,false,true));CHECK(!ArmyAssignInput(true,true,true));CHECK(!ArmyAssignInput(true,false,false));
 #ifdef HAS_ARMY_RECEIVE
 for(int flat=0;flat<2;++flat)for(int training=0;training<2;++training)for(int until=0;until<2;++until)CHECK(ArmyReceiveInput(flat,training,until)==(flat&&!training&&!until));
 #endif
 for(mode=0;mode<=7;++mode){int before=allocations;void* p=ArmyAssignCommand(0x100000033ull,t);if(mode==0){CHECK(p!=nullptr);ConstructionRelease(p);}else CHECK(p==nullptr);CHECK(allocations==releases);CHECK(allocations==before+(mode!=1));}
 AaRequest q={};q.version=2;q.bytes=72;q.operation=AA_ARMY_ASSIGN;q.unit=0x100000033ull;CHECK(AaRequestShapeValid(&q,72));q.version=1;q.bytes=64;q.unit=0;CHECK(!AaRequestShapeValid(&q,64));q.version=2;q.bytes=72;CHECK(!AaRequestShapeValid(&q,72));
 printf("ARMY_ASSIGN_ACTUAL_BUILDERS_OWNERSHIP_PROTOCOL_OK cases=%d fixture_only=1\n",cases);return 0;}

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
/* PROTOCOL */
#define __fastcall
using BYTE=unsigned char;struct ArmyTarget{uint64_t id;uintptr_t object;};
static int mode,allocated,released;static BYTE* g_base;
void* Factory(){if(mode==1)return nullptr;++allocated;return calloc(1,0x38);}
void* Ctor(void* p,void* group,unsigned char enabled,unsigned char until){BYTE* b=(BYTE*)p;*(uint64_t*)(b+0x28)=mode==2?0:*(uint64_t*)group;b[0x30]=mode==3?2:enabled;b[0x31]=mode==4?1:until;return p;}
bool ResearchObject(uintptr_t,unsigned){return mode!=5;}bool Read(const void* p,void* out,size_t n){if(mode==6)return false;memcpy(out,p,n);return true;}
void ConstructionRelease(void* p){if(p){free(p);++released;}}
/* INPUT */
/* BUILDER */
#define CHECK(x) do{if(!(x)){printf("FAIL line=%d\n",__LINE__);return 1;}++cases;}while(0)
int main(){int cases=0;CHECK(ArmyTrainingInput(1,true,false,false,0,true));CHECK(!ArmyTrainingInput(1,false,false,false,0,true));CHECK(!ArmyTrainingInput(2,true,false,false,0,true));CHECK(!ArmyTrainingInput(1,true,true,false,0,true));CHECK(!ArmyTrainingInput(1,true,false,true,0,true));CHECK(!ArmyTrainingInput(1,true,false,false,1,true));CHECK(!ArmyTrainingInput(1,true,false,false,0,false));CHECK(ArmyTrainingInput(0,true,true,false,5,false));CHECK(ArmyTrainingInput(0,true,true,true,5,false));CHECK(!ArmyTrainingInput(0,true,false,false,0,true));CHECK(!ArmyTrainingInput(0,false,true,false,0,true));
 uint64_t group=0x24500000035ull;ArmyTarget t={group,(uintptr_t)&group};
 for(unsigned enabled=0;enabled<=1;++enabled)for(mode=0;mode<=6;++mode){void* p=ArmyTrainingCommand(t,enabled);if(mode==0){CHECK(p!=nullptr);ConstructionRelease(p);}else CHECK(p==nullptr);CHECK(allocated==released);}
 AaRequest q={};q.version=1;q.bytes=64;q.operation=AA_ARMY_TRAINING;q.hours=1;q.reserved=1;CHECK(AaRequestShapeValid(&q,64));q.version=2;q.bytes=72;q.unit=0x100000033ull;q.hours=0;CHECK(!AaRequestShapeValid(&q,72));
 printf("ARMY_TRAINING_ACTUAL_INPUT_COMMAND_OWNERSHIP_OK cases=%d fixture_only=1\n",cases);return 0;}

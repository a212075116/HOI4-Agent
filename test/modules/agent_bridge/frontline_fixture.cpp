#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <vector>
#include <map>
#include <set>
/* PROTOCOL */
#define __fastcall
using BYTE=unsigned char;struct MilitaryView{};struct ArmyTarget{uint64_t id;uintptr_t object;std::vector<uint64_t> units;};struct FrontOption{uint64_t front;unsigned section;uintptr_t object;std::vector<unsigned> provinces;std::map<unsigned,unsigned> adjacent;};
static int mode,allocated,released;static BYTE* g_base;static uint64_t fakeUnits[3]={1,2,3};
uintptr_t MilitaryUnitAddress(const MilitaryView&,uint64_t id){return mode==1?0:(uintptr_t)&fakeUnits[id-1];}
void* Factory(){if(mode==2)return nullptr;++allocated;return calloc(1,0x70);}
struct FrontNativeArray {uintptr_t* data;unsigned capacity,count;uintptr_t allocator;};
void* Ctor(void* c,void* group,void* option,long long start,long long end,void* in,unsigned char flag){BYTE* b=(BYTE*)c;auto* a=(FrontNativeArray*)in;*(uint64_t*)(b+0x28)=*(uint64_t*)group;auto* refs=(uint64_t*)malloc(a->count*8);for(unsigned i=0;i<a->count;++i)refs[i]=*(uint64_t*)a->data[i];if(mode==3)refs[0]=99;*(uint64_t**)(b+0x30)=refs;*(unsigned*)(b+0x3c)=a->count;*(uint64_t*)(b+0x48)=mode==4?0:*(uint64_t*)option;*(unsigned*)(b+0x50)=*(unsigned*)((BYTE*)option+8);*(long long*)(b+0x58)=start;*(long long*)(b+0x60)=mode==5?1:end;b[0x6c]=mode==6?1:flag;return c;}
bool ResearchObject(uintptr_t,unsigned){return mode!=7;}bool Read(const void* p,void* out,size_t n){if(mode==8)return false;memcpy(out,p,n);return true;}bool Ptr(const void* p,uintptr_t& v){memcpy(&v,p,8);return true;}void ConstructionRelease(void* p){if(p){free(*(void**)((BYTE*)p+0x30));free(p);++released;}}
/* BUILDER */
/* DIGEST */
#define CHECK(x) do{if(!(x)){printf("FAIL line=%d\n",__LINE__);return 1;}++cases;}while(0)
int main(){int cases=0;struct {uint64_t ref;unsigned section;}sec={0x200000042ull,2};uint64_t group=0x24500000035ull;ArmyTarget army={group,(uintptr_t)&group,{1,2,3}};FrontOption o={sec.ref,sec.section,(uintptr_t)&sec,{10,20},{{2,3}}};MilitaryView view;
 for(mode=0;mode<=8;++mode){void* p=FrontlineCommand(view,army,o);if(mode==0){CHECK(p!=nullptr);ConstructionRelease(p);}else CHECK(!p);CHECK(allocated==released);}
 mode=0;uint64_t h=FrontlineDigest(o);o.provinces.push_back(30);CHECK(h!=FrontlineDigest(o));o.provinces.pop_back();o.adjacent[2]++;CHECK(h!=FrontlineDigest(o));o.adjacent[2]--;CHECK(h==FrontlineDigest(o));
 AaRequest q={};q.version=1;q.bytes=64;q.operation=AA_FRONTLINE_CREATE;q.hours=1;q.reserved=1;CHECK(AaRequestShapeValid(&q,64));q.operation=AA_FRONTLINE_DELETE;CHECK(AaRequestShapeValid(&q,64));q.version=2;q.bytes=72;q.hours=0;q.unit=0x100000033;CHECK(!AaRequestShapeValid(&q,72));
 printf("FRONTLINE_ACTUAL_CONSTRUCTOR_OWNERSHIP_DIGEST_OK cases=%d fixture_only=1\n",cases);return 0;}

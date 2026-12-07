#include <stdint.h>
#include <string.h>
#include <stdio.h>
#include <map>
#include <set>
#include <vector>
using DWORD=unsigned long;
#ifndef PRODUCTION_TYPE_AVAILABLE
int main(){puts("PRODUCTION_TYPE_GUARD_UNAVAILABLE fixture_only=1");return 1;}
#else
std::map<uintptr_t,std::vector<unsigned char>> memory;
bool typeAvailable=true;DWORD typeRva=0x29b5e20;
bool Read(void* address,void* out,size_t size){uintptr_t a=(uintptr_t)address;for(auto& entry:memory){auto base=entry.first;if(a>=base && a-base<=entry.second.size() && size<=entry.second.size()-(a-base)){memcpy(out,entry.second.data()+(a-base),size);return true;}}return false;}
bool Ptr(void* address,uintptr_t& out){return Read(address,&out,sizeof(out));}
bool ResearchType(DWORD& table,const char*){table=typeRva;return typeAvailable;}
bool ResearchObject(uintptr_t p,DWORD table){uintptr_t v=0;return Read((void*)p,&v,sizeof(v))&&v==table;}
template<class T>void put(uintptr_t at,T x){for(auto& e:memory){if(at>=e.first && at-e.first+sizeof(x)<=e.second.size()){memcpy(e.second.data()+(at-e.first),&x,sizeof(x));return;}}}
void node(uintptr_t at,uintptr_t parent,uintptr_t table=0x29b5e20){memory[at]=std::vector<unsigned char>(0x600);put(at,table);put(at+0x538,parent);put<uint64_t>(at+0x5a0,1);put<uint64_t>(at+0x5a8,0);}
// @PRODUCTION_TYPE_FUNCTION@
int main(){
 const uintptr_t a=0x1000,b=0x2000,c=0x3000;
 node(a,a);if(!ProductionTypeChainSafe(a))return 1;
 node(b,a);if(!ProductionTypeChainSafe(b))return 2;
 node(c,b);if(!ProductionTypeChainSafe(c))return 3;
 put(a+0x538,b);if(ProductionTypeChainSafe(a))return 4;put(a+0x538,a);
 put(b+0x538,uintptr_t(0));if(ProductionTypeChainSafe(b))return 5;put(b+0x538,a);
 put(b,uintptr_t(0x123));if(ProductionTypeChainSafe(b))return 6;put(b,uintptr_t(0x29b5e20));
 if(ProductionTypeChainSafe(0))return 7;
 typeAvailable=false;if(ProductionTypeChainSafe(a))return 8;typeAvailable=true;
 typeRva=0x123;if(ProductionTypeChainSafe(a))return 9;typeRva=0x29b5e20;
 memory[a].resize(0x5a0);if(ProductionTypeChainSafe(a))return 10;
 memory.clear();for(unsigned i=0;i<65;++i)node(0x10000+i*0x1000,0x10000+(i+1)*0x1000);node(0x10000+65*0x1000,0x10000+65*0x1000);
 if(ProductionTypeChainSafe(0x10000))return 11;
 puts("PRODUCTION_TYPE_GUARD_OK cases=11 fixture_only=1");return 0;
}
#endif

#include <stdint.h>
#include <string.h>
#include <stdio.h>
#include <map>
#include <vector>
#include <string>
#ifndef PRODUCTION_VARIANT_BOUNDARY_AVAILABLE
int main(){puts("PRODUCTION_VARIANT_BOUNDARY_UNAVAILABLE fixture_only=1");return 1;}
#else
std::map<uintptr_t,std::vector<unsigned char>> memory;struct ProductionPlan{uintptr_t variant=7;}g_production;struct ConstructionView{uintptr_t production=0x1000;};std::string g_sha="new";bool AgentVersionNew(const char*s){return s&&!strcmp(s,"new");}
bool Read(void* p,void* out,size_t n){uintptr_t a=(uintptr_t)p;for(auto& e:memory){auto b=e.first;if(a>=b&&a-b<=e.second.size()&&n<=e.second.size()-(a-b)){memcpy(out,e.second.data()+(a-b),n);return true;}}return false;}
bool Ptr(void* p,uintptr_t& out){return Read(p,&out,sizeof(out));}bool ResearchObject(uintptr_t p,uintptr_t t){uintptr_t v=0;return Read((void*)p,&v,sizeof(v))&&v==t;}
template<class T>void put(uintptr_t a,T x){for(auto& e:memory)if(a>=e.first&&a-e.first+sizeof(x)<=e.second.size()){memcpy(e.second.data()+(a-e.first),&x,sizeof(x));return;}}
void init(){memory.clear();g_sha="new";memory[0x1000]=std::vector<unsigned char>(0x300);memory[0x3000]=std::vector<unsigned char>(0x100);memory[0x5000]=std::vector<unsigned char>(0x100);put<uintptr_t>(0x10a0,0x3000);put<unsigned>(0x10a8,1);put<unsigned>(0x10ac,1);put<uintptr_t>(0x3000,0x5000);put<uintptr_t>(0x5000,7);}
// @PRODUCTION_VARIANT_FUNCTION@
int main(){ConstructionView v;uintptr_t out=0;init();if(!ProductionVariant(v,0,out)||out!=0x5000)return 1;
 init();if(ProductionVariant(v,1,out))return 2;
 init();put<unsigned>(0x10ac,4097);if(ProductionVariant(v,0,out))return 3;
 init();put<unsigned>(0x10a8,0);if(ProductionVariant(v,0,out))return 4;
 init();put<unsigned>(0x10a8,65537);if(ProductionVariant(v,0,out))return 5;
 init();put<uintptr_t>(0x10a0,0);if(ProductionVariant(v,0,out))return 6;
 init();put<uintptr_t>(0x5000,8);if(ProductionVariant(v,0,out))return 7;
 init();put<unsigned>(0x10a8,0);g_sha="old";if(!ProductionVariant(v,0,out))return 8;
 init();memory[0x1000].resize(0xac);if(ProductionVariant(v,0,out))return 9;
 init();put<unsigned>(0x10ac,0);if(ProductionVariant(v,0,out))return 10;
 puts("PRODUCTION_VARIANT_BOUNDARY_OK cases=10 fixture_only=1");return 0;}
#endif

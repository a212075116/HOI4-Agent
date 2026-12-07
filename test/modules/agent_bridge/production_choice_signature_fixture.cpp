#include <stdint.h>
#include <string.h>
#include <stdio.h>
#include <map>
#include <set>
#include <vector>
#ifndef PRODUCTION_CHOICE_SIGNATURE_AVAILABLE
int main(){puts("PRODUCTION_CHOICE_SIGNATURE_UNAVAILABLE fixture_only=1");return 1;}
#else
std::map<uintptr_t,std::vector<unsigned char>> memory;
struct ProductionPlan {uintptr_t variant=7;} g_production;
struct ConstructionView {uintptr_t production=0x1000;};
bool createReady=true;
bool ProductionCreateBindings(){return createReady;}
bool Read(void* address,void* out,size_t size){uintptr_t a=(uintptr_t)address;for(auto& e:memory){auto base=e.first;if(a>=base && a-base<=e.second.size() && size<=e.second.size()-(a-base)){memcpy(out,e.second.data()+(a-base),size);return true;}}return false;}
bool Ptr(void* address,uintptr_t& out){return Read(address,&out,sizeof(out));}
bool ResearchObject(uintptr_t p,uintptr_t t){uintptr_t v=0;return Read((void*)p,&v,sizeof(v))&&v==t;}
template<class T>void put(uintptr_t at,T x){for(auto& e:memory){if(at>=e.first && at-e.first+sizeof(x)<=e.second.size()){memcpy(e.second.data()+(at-e.first),&x,sizeof(x));return;}}}
void init(){memory.clear();createReady=true;memory[0x1000]=std::vector<unsigned char>(0x300);memory[0x3000]=std::vector<unsigned char>(0x100);memory[0x5000]=std::vector<unsigned char>(0x500);memory[0x6000]=std::vector<unsigned char>(0x500);put<uintptr_t>(0x10a0,0x3000);put<unsigned>(0x10a8,2);put<unsigned>(0x10ac,2);put<uintptr_t>(0x3000,0x5000);put<uintptr_t>(0x3008,0x6000);put<uintptr_t>(0x5000,7);put<uintptr_t>(0x6000,7);put<uint64_t>(0x5008,101);put<uint64_t>(0x6008,102);put<uintptr_t>(0x53f0,0x7000);put<uintptr_t>(0x63f0,0x8000);}
// @PRODUCTION_SIGNATURE_FUNCTION@
int main(){ConstructionView v;uint64_t a=0,b=0;init();if(!ProductionNewChoicesSignature(v,a)||!ProductionNewChoicesSignature(v,b)||a!=b)return 1;
 put<uintptr_t>(0x3000,0x6000);put<uintptr_t>(0x3008,0x5000);if(!ProductionNewChoicesSignature(v,b)||a==b)return 2;
 init();put<uint64_t>(0x5008,103);if(!ProductionNewChoicesSignature(v,b)||a==b)return 3;
 init();put<unsigned>(0x10ac,1);if(!ProductionNewChoicesSignature(v,b)||a==b)return 4;
 init();put<unsigned>(0x10a8,1);if(ProductionNewChoicesSignature(v,b))return 5;
 init();put<unsigned>(0x10ac,4097);if(ProductionNewChoicesSignature(v,b))return 6;
 init();put<uintptr_t>(0x10a0,0);if(ProductionNewChoicesSignature(v,b))return 7;
 init();put<uint64_t>(0x5008,0);if(ProductionNewChoicesSignature(v,b))return 8;
 init();put<uintptr_t>(0x5000,8);if(ProductionNewChoicesSignature(v,b))return 9;
 init();createReady=false;if(ProductionNewChoicesSignature(v,b))return 10;
 init();put<unsigned>(0x10a8,65537);if(ProductionNewChoicesSignature(v,b))return 11;
 init();put<uintptr_t>(0x53f0,0);if(ProductionNewChoicesSignature(v,b))return 12;
 init();put<uintptr_t>(0x53f0,0x9000);if(!ProductionNewChoicesSignature(v,b)||a==b)return 13;
 init();put<uint64_t>(0x6008,101);if(ProductionNewChoicesSignature(v,b))return 14;
 init();put<uintptr_t>(0x3008,0x5000);if(ProductionNewChoicesSignature(v,b))return 15;
 puts("PRODUCTION_CHOICE_SIGNATURE_OK cases=15 fixture_only=1");return 0;}
#endif

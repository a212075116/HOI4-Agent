#include <stdint.h>
#include <string.h>
#include <stdio.h>
#include <map>
#include <set>
#include <vector>
using DWORD=unsigned long;
#ifndef PRODUCTION_LINE_TYPES_AVAILABLE
int main(){puts("PRODUCTION_LINE_TYPES_UNAVAILABLE fixture_only=1");return 1;}
#else
std::map<uintptr_t,std::vector<unsigned char>> memory;struct ConstructionView{uintptr_t production=0x1000;};struct ProductionPlan{DWORD military=7,variant=8;}g_production;bool rtti=true;DWORD naval=0x29f86a0;
bool Read(void* p,void* out,size_t n){uintptr_t a=(uintptr_t)p;for(auto& e:memory){auto b=e.first;if(a>=b&&a-b<=e.second.size()&&n<=e.second.size()-(a-b)){memcpy(out,e.second.data()+(a-b),n);return true;}}return false;}
bool Ptr(void* p,uintptr_t& out){return Read(p,&out,sizeof(out));}bool ResearchObject(uintptr_t p,DWORD t){uintptr_t v=0;return Read((void*)p,&v,sizeof(v))&&v==t;}bool ResearchType(DWORD& out,const char*){out=naval;return rtti;}
template<class T>void put(uintptr_t a,T x){for(auto& e:memory)if(a>=e.first&&a-e.first+sizeof(x)<=e.second.size()){memcpy(e.second.data()+(a-e.first),&x,sizeof(x));return;}}
void init(){memory.clear();rtti=true;naval=0x29f86a0;memory[0x1000]=std::vector<unsigned char>(0x300);memory[0x3000]=std::vector<unsigned char>(0x100);memory[0x5000]=std::vector<unsigned char>(0x100);memory[0x6000]=std::vector<unsigned char>(0x100);memory[0x7000]=std::vector<unsigned char>(0x100);put<uintptr_t>(0x1058,0x3000);put<unsigned>(0x1060,2);put<unsigned>(0x1064,2);put<uintptr_t>(0x3000,0x5000);put<uintptr_t>(0x3008,0x6000);put<uintptr_t>(0x5000,7);put<uintptr_t>(0x5088,0x7000);put<uintptr_t>(0x6000,naval);put<uintptr_t>(0x7000,8);}
// @PRODUCTION_LINE_TYPES_FUNCTION@
int main(){ConstructionView v;std::set<uintptr_t> variants;init();if(!ProductionNewLineVariants(v,variants)||variants.size()!=1||!variants.count(0x7000))return 1;
 init();put<uintptr_t>(0x6000,99);if(ProductionNewLineVariants(v,variants))return 2;
 init();put<uintptr_t>(0x3008,0x5000);if(ProductionNewLineVariants(v,variants))return 3;
 init();put<uintptr_t>(0x3008,0);if(ProductionNewLineVariants(v,variants))return 4;
 init();put<unsigned>(0x1060,1);if(ProductionNewLineVariants(v,variants))return 5;
 init();put<unsigned>(0x1060,65537);if(ProductionNewLineVariants(v,variants))return 6;
 init();put<unsigned>(0x1064,2049);if(ProductionNewLineVariants(v,variants))return 7;
 init();put<uintptr_t>(0x7000,99);if(ProductionNewLineVariants(v,variants))return 8;
 init();put<uintptr_t>(0x5088,0);if(ProductionNewLineVariants(v,variants))return 9;
 init();rtti=false;if(ProductionNewLineVariants(v,variants))return 10;
 init();naval=1;if(ProductionNewLineVariants(v,variants))return 11;
 init();put<unsigned>(0x1064,0);if(!ProductionNewLineVariants(v,variants)||!variants.empty())return 12;
 init();put<uintptr_t>(0x1058,0);if(ProductionNewLineVariants(v,variants))return 13;
 puts("PRODUCTION_LINE_TYPES_OK cases=13 fixture_only=1");return 0;}
#endif

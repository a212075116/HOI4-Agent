#include <stdint.h>
#include <string.h>
#include <stdio.h>
#include <map>
#include <set>
#include <string>
#include <vector>
#ifndef PRODUCTION_CHOICES_READ_AVAILABLE
int main(){puts("PRODUCTION_CHOICES_READ_UNAVAILABLE fixture_only=1");return 1;}
#else
std::map<uintptr_t,std::vector<unsigned char>> memory;struct ConstructionView{uintptr_t production=0x1000;};bool ready=true,nameGood=true,classGood=true;
bool ProductionCreateBindings(){return ready;}
bool Read(void* p,void* out,size_t n){uintptr_t a=(uintptr_t)p;for(auto& e:memory){auto b=e.first;if(a>=b&&a-b<=e.second.size()&&n<=e.second.size()-(a-b)){memcpy(out,e.second.data()+(a-b),n);return true;}}return false;}
bool Ptr(void* p,uintptr_t& out){return Read(p,&out,sizeof(out));}
bool ProductionName(uintptr_t p,std::string& out){if(!nameGood||!(p==0x5000||p==0x6000))return false;out=p==0x5000?"one":"two";return true;}
bool ProductionNewVariantSupported(uintptr_t p,bool& supported){if(!classGood)return false;supported=p==0x5000;return true;}
template<class T>void put(uintptr_t a,T x){for(auto& e:memory)if(a>=e.first&&a-e.first+sizeof(x)<=e.second.size()){memcpy(e.second.data()+(a-e.first),&x,sizeof(x));return;}}
void init(){memory.clear();ready=nameGood=classGood=true;memory[0x1000]=std::vector<unsigned char>(0x300);memory[0x3000]=std::vector<unsigned char>(0x100);memory[0x5000]=std::vector<unsigned char>(0x100);memory[0x6000]=std::vector<unsigned char>(0x100);put<uintptr_t>(0x10a0,0x3000);put<unsigned>(0x10a8,2);put<unsigned>(0x10ac,2);put<uintptr_t>(0x3000,0x5000);put<uintptr_t>(0x3008,0x6000);put<uint64_t>(0x5008,101);put<uint64_t>(0x6008,102);}
// @PRODUCTION_CHOICES_FUNCTION@
int main(){ConstructionView v;std::set<uintptr_t> lines={0x5000};std::vector<ProductionChoiceRow> rows;init();if(!ProductionNewChoicesRead(v,lines,rows)||rows.size()!=2||!rows[0].supported||!rows[0].already||rows[1].supported||rows[1].already)return 1;
 init();ready=false;if(ProductionNewChoicesRead(v,lines,rows)||!rows.empty())return 2;
 init();put<unsigned>(0x10a8,1);if(ProductionNewChoicesRead(v,lines,rows)||!rows.empty())return 3;
 init();put<unsigned>(0x10a8,65537);if(ProductionNewChoicesRead(v,lines,rows)||!rows.empty())return 4;
 init();put<unsigned>(0x10ac,4097);if(ProductionNewChoicesRead(v,lines,rows)||!rows.empty())return 5;
 init();put<uintptr_t>(0x10a0,0);if(ProductionNewChoicesRead(v,lines,rows)||!rows.empty())return 6;
 init();nameGood=false;if(ProductionNewChoicesRead(v,lines,rows)||!rows.empty())return 7;
 init();classGood=false;if(ProductionNewChoicesRead(v,lines,rows)||!rows.empty())return 8;
 init();put<uint64_t>(0x6008,0);if(ProductionNewChoicesRead(v,lines,rows)||!rows.empty())return 9;
 init();put<uint64_t>(0x6008,101);if(ProductionNewChoicesRead(v,lines,rows)||!rows.empty())return 10;
 init();put<uintptr_t>(0x3008,0x5000);if(ProductionNewChoicesRead(v,lines,rows)||!rows.empty())return 11;
 init();put<unsigned>(0x10ac,0);if(!ProductionNewChoicesRead(v,lines,rows)||!rows.empty())return 12;
 puts("PRODUCTION_CHOICES_READ_OK cases=12 fixture_only=1");return 0;}
#endif

#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <string>
#include <vector>
#include <set>
#include <map>
#include <assert.h>
#ifndef CONSTRUCTION_CONTEXT_SOURCE_AVAILABLE
int main(){puts("CONSTRUCTION_CONTEXT_UNAVAILABLE");return 1;}
#else
typedef unsigned long DWORD;
std::string g_sha="7dc947be34970da1e1c787bcddbe7f62b610ff258aebf8f06aa8b348f3a031d5";
std::map<uintptr_t,unsigned char> memory;
bool code=true;
bool Read(const void* p,void* out,size_t n){for(size_t i=0;i<n;++i){auto f=memory.find((uintptr_t)p+i);if(f==memory.end())return false;((unsigned char*)out)[i]=f->second;}return true;}
template<class T> void put(uintptr_t p,T v){for(size_t i=0;i<sizeof(v);++i)memory[p+i]=((unsigned char*)&v)[i];}
bool Ptr(void* p,uintptr_t& v){return Read(p,&v,8);}
bool ResearchType(DWORD& out,const char* name){out=strstr(name,"Status")?1:2;return true;}
bool ResearchObject(uintptr_t p,DWORD type){uintptr_t actual=0;return Read((void*)p,&actual,8)&&actual==type;}
bool TimeCode(unsigned){return code;}
bool ConstructionName(unsigned token,std::string& name){if(token==10)name="infrastructure";else if(token==20)name="industrial_complex";else return false;return true;}
void ResearchJsonString(FILE* f,const std::string& value){fprintf(f,"\"%s\"",value.c_str());}
void ConstructionStateJson(FILE*,uintptr_t){}
#include "../../../src/plugin/adapter/construction_context.inc"
void reset(){memory.clear();code=true;g_sha="7dc947be34970da1e1c787bcddbe7f62b610ff258aebf8f06aa8b348f3a031d5";put<uintptr_t>(0x1000,1);put<uintptr_t>(0x1038,0x2000);put<unsigned>(0x1044,2);put<uintptr_t>(0x2000,0x3000);put<uintptr_t>(0x2008,0x4000);put<uintptr_t>(0x3000,2);put<unsigned>(0x3008,10);put<short>(0x3040,5);put<uintptr_t>(0x4000,2);put<unsigned>(0x4008,20);put<short>(0x4040,3);}
bool load(){std::vector<ConstructionLevel> v;return ConstructionLevels(0x1000,v);}
int main(){
    reset();std::vector<ConstructionLevel> v;assert(ConstructionLevels(0x1000,v)&&v.size()==2&&v[0].name=="infrastructure"&&v[0].level==5);
    reset();put<unsigned>(0x1044,0);assert(load());
    reset();put<unsigned>(0x1044,257);assert(!load());
    reset();put<uintptr_t>(0x1038,0);assert(!load());
    reset();put<uintptr_t>(0x3000,7);assert(!load());
    reset();put<short>(0x3040,-1);assert(!load());
    reset();put<unsigned>(0x4008,10);assert(!load());
    reset();put<unsigned>(0x3008,999);assert(!load());
    reset();code=false;assert(!load());
    reset();g_sha="unknown";assert(!load());
    reset();memory.erase(0x3040);assert(!load());
    reset();put<uintptr_t>(0x1000,2);assert(!load());
    puts("CONSTRUCTION_LEVEL_READER_OK cases=12");return 0;
}
#endif

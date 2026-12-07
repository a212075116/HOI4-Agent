#include <stdint.h>
#include <string.h>
#include <stdio.h>
#include <string>
#include <vector>
using BYTE=unsigned char;using DWORD=unsigned long;
#ifndef PRODUCTION_CREATE_GATE_AVAILABLE
int main(){puts("PRODUCTION_CREATE_GATE_UNAVAILABLE fixture_only=1");return 1;}
#else
struct Section{DWORD flags=0,bytes=0,raw=0,rva=0;};std::vector<Section> g_sections;std::vector<BYTE> g_file;
const DWORD IMAGE_SCN_MEM_EXECUTE=0x20000000;std::string g_sha;
const char* NEW="bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037";
const char* OLD="7dc947be34970da1e1c787bcddbe7f62b610ff258aebf8f06aa8b348f3a031d5";
bool AgentVersionNew(const char*s){return s&&!strcmp(s,NEW);}bool ProductionBindings(){return g_sha==NEW||g_sha==OLD;}
#define A1194(x) (x)
DWORD slot10=0x11dc130,badCode=0;DWORD ResearchFileSlot(DWORD,unsigned i){return i==10?slot10:0x11edb10;}
DWORD ResearchFactory(DWORD,DWORD){return 0x11d8440;}DWORD ResearchCall(DWORD,DWORD){return 0x10;}
bool ResearchType(DWORD& out,const char*){out=0x2a0fbc8;return true;}DWORD ResearchFunctionRoot(DWORD){return 0;}const BYTE* FileAt(DWORD,unsigned){return nullptr;}
bool TimeCode(DWORD v,DWORD=0){return v&&v!=badCode;}
// @PRODUCTION_GATE_FUNCTION@
void init(){g_sha=NEW;slot10=0x11dc130;badCode=0;g_productionCreate={};g_productionCreate.ready=true;g_productionCreate.command=0x2a0fbc8;g_productionCreate.factory=0x11d8440;g_productionCreate.check=0x11edb10;}
int main(){
 init();if(!ProductionCreateBindings())return 1;
 init();g_productionCreate.command++;if(ProductionCreateBindings())return 2;
 init();g_productionCreate.factory++;if(ProductionCreateBindings())return 3;
 init();g_productionCreate.check++;if(ProductionCreateBindings())return 4;
 init();g_productionCreate.inplace=true;if(ProductionCreateBindings())return 5;
 init();slot10++;if(ProductionCreateBindings())return 6;
 for(DWORD fn:{0x11d8440ul,0x11edb10ul,0x11dc130ul,0xcf4fe0ul,0xcf4e10ul,0x100f620ul}){init();badCode=fn;if(ProductionCreateBindings())return 7;}
 init();g_sha="unknown";if(ProductionCreateBindings())return 8;
 init();g_sha=OLD;g_productionCreate.command=1;g_productionCreate.factory=2;g_productionCreate.check=3;if(!ProductionCreateBindings())return 9;
 puts("PRODUCTION_CREATE_GATE_OK cases=14 fixture_only=1");return 0;}
#endif

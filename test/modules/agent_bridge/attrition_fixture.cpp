#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <stdint.h>
#include <string>
#ifdef ATTRITION_SOURCE_AVAILABLE
static bool unknownBuild,badCode,badCall,badObject,badReturn,fault,nullWitness;
static unsigned calls;static DWORD nativeBytes=0x1dce;static long long rate;
static BYTE witness[]={0x41,0xb1,1};
bool ResourceBuild(){return !unknownBuild;}
bool ResearchBindings(){return true;}
const BYTE* FileAt(DWORD,size_t){return nullWitness?nullptr:witness;}
DWORD ResearchCall(DWORD,DWORD){return badCall?0:0xc75500;}
bool TimeCode(DWORD,DWORD=0){return !badCode;}
DWORD NativeFunctionBytes(DWORD,DWORD){return nativeBytes;}
bool ResearchObject(uintptr_t unit,DWORD table){return !badObject&&unit==0x1000&&table==0x295a2b0;}
void* __fastcall GetterStub(void* unit,long long* out,void* text,bool include) {++calls;if(unit!=(void*)0x1000||text||!include)return nullptr;if(fault)RaiseException(EXCEPTION_ACCESS_VIOLATION,0,0,nullptr);*out=rate;return badReturn?nullptr:out;}
static BYTE* g_base;
#include "../../../src/plugin/adapter/unit_attrition_binding.inc"
#define CHECK(x) do{++cases;if(!(x)){printf("ATTRITION_FIXTURE_FAIL case=%u\n",cases);return 2;}}while(0)
std::string Json(bool ready) {FILE* f=nullptr;fopen_s(&f,"attrition.json","w+b");UnitAttritionJson(f,0x1000,ready);fflush(f);rewind(f);char b[1024]={};fread(b,1,sizeof(b)-1,f);fclose(f);return b;}
int main(){volatile uintptr_t address=(uintptr_t)&GetterStub;g_base=(BYTE*)(address-0xc75500ull);unsigned cases=0;long long value=-1;CHECK(UnitAttritionBindings());unknownBuild=true;CHECK(!UnitAttritionBindings());unknownBuild=false;badCode=true;CHECK(!UnitAttritionBindings());badCode=false;badCall=true;CHECK(!UnitAttritionBindings());badCall=false;nullWitness=true;CHECK(!UnitAttritionBindings());nullWitness=false;nativeBytes=4096;CHECK(!UnitAttritionBindings());nativeBytes=0x1dce;
rate=0;CHECK(UnitAttritionRead(0x1000,value)&&value==0);rate=6000;CHECK(UnitAttritionRead(0x1000,value)&&value==6000);rate=100000;CHECK(UnitAttritionRead(0x1000,value)&&value==100000);CHECK(!UnitAttritionRead(0,value));badObject=true;CHECK(!UnitAttritionRead(0x1000,value));badObject=false;rate=-1;CHECK(!UnitAttritionRead(0x1000,value));rate=100000001;CHECK(!UnitAttritionRead(0x1000,value));rate=6000;badReturn=true;CHECK(!UnitAttritionRead(0x1000,value));badReturn=false;fault=true;CHECK(!UnitAttritionRead(0x1000,value));fault=false;
unsigned before=calls;CHECK(Json(false).find("NATIVE_UNIT_ATTRITION_UNAVAILABLE")!=std::string::npos);CHECK(calls==before);CHECK(Json(true).find("\"native_current_ratio_raw\":6000")!=std::string::npos);CHECK(Json(true).find("\"actual_loss_count_available\":false")!=std::string::npos);CHECK(Json(true).find("\"loss_period_projection_available\":false")!=std::string::npos);
printf("NATIVE_UNIT_ATTRITION_FIXTURE_OK cases=%u fixture_only=1\n",cases);return 0;}
#else
int main(){puts("NATIVE_UNIT_ATTRITION_UNAVAILABLE");return 1;}
#endif
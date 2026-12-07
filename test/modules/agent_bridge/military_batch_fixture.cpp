#include <stdio.h>
#include <stdint.h>
#include <string>
#include <vector>
#include <algorithm>
struct ResearchView {unsigned country=1;};
struct TacticalMovement {bool available=false;long long progress=0,required=0,rate=0;unsigned next=0;};
struct MilitaryUnit {uint64_t id=0;unsigned province=1,destination=0;long long strength=100000,organization=100000;bool readiness=true,cancellation=true,canCancel=false,retreat=false;unsigned combats=0,action=0;TacticalMovement movement;};
struct MilitaryView {ResearchView own;std::vector<MilitaryUnit> units;bool readiness=true,warAvailable=true;int atWar=0;};
struct ExerciseView {uintptr_t group=0;uint64_t groupId=0;unsigned members=0;bool single=false,enabled=false,until=false;long long manpower=1000,pool=0;int level=0;};
struct UnitEquipmentRequirement {uintptr_t type=0;std::string name;long long need=0,have=0;};
struct UnitLogisticsView {uint64_t templateId=1;bool changing=false;uintptr_t variants=0;unsigned count=0;long long current=0,accumulator=0,maximum=0,status=100000;int divisor=1;std::vector<UnitEquipmentRequirement> requirements;};
static unsigned reads,exerciseChecks,logisticsChecks,rows=31,failRead;static bool disabled,mutate;static uint64_t generation;
static void Reset(){reads=exerciseChecks=logisticsChecks=0;rows=31;failRead=0;disabled=mutate=false;generation=1;}
bool MilitaryRead(MilitaryView& v){++reads;if(reads==failRead)return false;for(unsigned i=0;i<rows;++i){MilitaryUnit u;u.id=i+1;v.units.push_back(u);}return true;}
bool ExerciseBindings(){++exerciseChecks;return !disabled;}
bool UnitAttritionBindings(){return !disabled;}
void UnitAttritionJson(FILE* f,uintptr_t,bool){fputs(",\"attrition\":{\"available\":false}",f);}
bool UnitLogisticsBindings(){++logisticsChecks;return !disabled;}
bool NeighborSignature(const MilitaryView& v,uint64_t& h){h=generation+v.units.size();return true;}
bool TrainingSignature(uint64_t& h){h^=123;return true;}
bool ExerciseSignature(const MilitaryView&,uint64_t& h){if(!ExerciseBindings())return false;h^=321;return true;}
bool UnitLogisticsSignature(const MilitaryView&,uint64_t& h){if(!UnitLogisticsBindings())return false;h^=456;return true;}
uintptr_t MilitaryUnitAddress(const MilitaryView&,uint64_t id){return (uintptr_t)id;}
bool ExerciseRead(const MilitaryView&,uintptr_t,ExerciseView&){return true;}
bool UnitLogisticsRead(const MilitaryView&,uintptr_t,UnitLogisticsView&,bool){return true;}
bool TrainingEquipmentJson(FILE*,uintptr_t,bool,unsigned,std::string* out){*out="[]";return true;}
long long UnitEquipmentFill(long long,long long){return 100000;}
long long UnitEquipmentShortfall(long long a,long long b){return a>b?a-b:0;}
void ResearchJsonString(FILE* f,const std::string& s){fprintf(f,"\"%s\"",s.c_str());}
void TacticalMovementJson(FILE* f,const TacticalMovement&){fputs("{\"available\":false}",f);}
const char* TacticalActionLabel(unsigned){return "idle";}
bool MilitaryNeighborsJson(FILE*,const MilitaryView&){return true;}
bool OrdinaryOptionsJson(FILE*,const MilitaryView&){return true;}
void TrainingJson(FILE*){if(mutate)++generation;}
bool MovementBindings(){return true;}
#define NATIVE_AGENT_MILITARY_CONTEXT_VERSION 1
/* EXERCISE_BODY */
/* LOGISTICS_BODY */
/* SIGNATURE_BODY */
/* QUERY_BODY */
static std::string Output(){FILE* f=nullptr;fopen_s(&f,"output.json","rb");std::string s;char b[4096];size_t n;while(f&&(n=fread(b,1,sizeof(b),f)))s.append(b,n);if(f)fclose(f);return s;}
#define CHECK(x) do{++cases;if(!(x)){printf("MILITARY_QUERY_BATCH_FAIL case=%u reads=%u exercise=%u logistics=%u\n",cases,reads,exerciseChecks,logisticsChecks);return 1;}}while(0)
int main(){unsigned cases=0;Reset();CHECK(MilitaryJson("output.json"));CHECK(reads==2);CHECK(exerciseChecks==3&&logisticsChecks==3);CHECK(Output().find("OWN_UNIT_LOGISTICS_UNAVAILABLE")==std::string::npos);
Reset();CHECK(MilitaryJson("output.json"));CHECK(MilitaryJson("output.json"));CHECK(reads==4&&exerciseChecks==6&&logisticsChecks==6);
Reset();disabled=true;CHECK(MilitaryJson("output.json"));CHECK(Output().find("OWN_UNIT_LOGISTICS_UNAVAILABLE")!=std::string::npos);CHECK(Output().find("EXERCISE_OR_EXPERIENCE_UNAVAILABLE")!=std::string::npos);
Reset();mutate=true;CHECK(!MilitaryJson("output.json"));Reset();failRead=1;CHECK(!MilitaryJson("output.json"));Reset();failRead=2;CHECK(!MilitaryJson("output.json"));Reset();rows=0;CHECK(MilitaryJson("output.json"));CHECK(reads==2);
printf("MILITARY_QUERY_BATCH_OK cases=%u fixture_only=1\n",cases);return 0;}

#define CHECK(x) do{++cases;if(!(x)){printf("AIR_MISSION_FAIL case=%u\n",cases);return 2;}}while(0)
int main(){unsigned cases=0;AirWingRow row;row.base=1;row.planes=50;row.region=12;row.capabilities=1|4|0x800;
CHECK(AirMissionEligible(row,1,1));CHECK(AirMissionEligible(row,4,1));CHECK(!AirMissionEligible(row,2,1));CHECK(!AirMissionEligible(row,1,2));CHECK(!AirMissionEligible(row,1,0));
row.mask=1;CHECK(AirMissionEligible(row,1,0));CHECK(!AirMissionEligible(row,1,1));row.mask=0x800;CHECK(!AirMissionEligible(row,1,1));row.mask=0;row.region=0;CHECK(!AirMissionEligible(row,1,1));row.region=12;row.capabilities=4;CHECK(!AirMissionEligible(row,1,1));row.capabilities=1;row.planes=0;CHECK(!AirMissionEligible(row,1,1));row.planes=50;row.base=0;CHECK(!AirMissionEligible(row,1,1));
AaRequest r={};r.operation=AA_AIR_ASSIGN;r.version=AA_UNIT_VERSION;r.bytes=72;r.unit=0x100000045ull;CHECK(AaRequestShapeValid(&r,72));r.version=AA_VERSION;r.bytes=64;r.unit=0;CHECK(!AaRequestShapeValid(&r,64));r.operation=AA_AIR_OPTIONS;CHECK(!AaRequestShapeValid(&r,64));
printf("AIR_MISSION_ACTUAL_ELIGIBILITY_PROTOCOL_OK cases=%u fixture_only=1\n",cases);return 0;}

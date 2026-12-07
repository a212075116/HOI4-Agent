
#define CHECK(x) do{++cases;if(!(x)){printf("NAVY_FAIL case=%u\n",cases);return 2;}}while(0)
int main(){unsigned cases=0;NavyFleetRow f;NavyTaskRow t;t.ships.push_back(NavyShipRow{});
CHECK(!NavyTypeEligible(f,t,1));f.regions.push_back(173);CHECK(NavyTypeEligible(f,t,1));CHECK(!NavyTypeEligible(f,t,0));CHECK(!NavyTypeEligible(f,t,2));t.mission=1;CHECK(NavyTypeEligible(f,t,0));CHECK(!NavyTypeEligible(f,t,1));t.ships.clear();CHECK(!NavyTypeEligible(f,t,0));
AaRequest r={};r.operation=AA_NAVY_SET_TYPE;r.version=AA_UNIT_VERSION;r.bytes=72;r.unit=0x3900000033ull;CHECK(AaRequestShapeValid(&r,72));r.version=AA_VERSION;r.bytes=64;r.unit=0;CHECK(!AaRequestShapeValid(&r,64));r.operation=AA_NAVY_ADD_REGION;CHECK(!AaRequestShapeValid(&r,64));r.operation=AA_NAVY_OPTIONS;CHECK(!AaRequestShapeValid(&r,64));
printf("NAVY_ACTUAL_ELIGIBILITY_PROTOCOL_OK cases=%u fixture_only=1\n",cases);return 0;}

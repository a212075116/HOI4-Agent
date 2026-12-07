
#define CHECK(x) do{++cases;if(!(x)){printf("NAVY_RETURN_FAIL case=%u\n",cases);return 2;}}while(0)
int main(){unsigned cases=0;NavyFleetRow f;NavyTaskRow t;f.homeAvailable=true;f.homeProvince=241;t.province=2408;t.ships.push_back(NavyShipRow{});CHECK(NavyHomeEligible(f,t));t.province=241;CHECK(!NavyHomeEligible(f,t));t.province=2408;t.destination=241;CHECK(!NavyHomeEligible(f,t));t.destination=0;t.mission=1;CHECK(!NavyHomeEligible(f,t));t.mission=0;f.homeAvailable=false;CHECK(!NavyHomeEligible(f,t));f.homeAvailable=true;f.homeProvince=0;CHECK(!NavyHomeEligible(f,t));f.homeProvince=241;t.ships.clear();CHECK(!NavyHomeEligible(f,t));
AaRequest r={};r.operation=AA_NAVY_RETURN_HOME;r.version=AA_UNIT_VERSION;r.bytes=72;r.unit=0x3900000033ull;CHECK(AaRequestShapeValid(&r,72));r.version=AA_VERSION;r.bytes=64;r.unit=0;CHECK(!AaRequestShapeValid(&r,64));
printf("NAVY_RETURN_ACTUAL_ELIGIBILITY_PROTOCOL_OK cases=%u fixture_only=1\n",cases);return 0;}

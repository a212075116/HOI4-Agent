
#define CHECK(x) do{++cases;if(!(x)){printf("AIR_FIXTURE_FAIL case=%u\n",cases);return 2;}}while(0)
int main(){unsigned cases=0;AirWingRow row;row.base=1;row.state=52;row.planes=50;row.idle=true;
CHECK(AirTrainingEligible(row,1));CHECK(!AirTrainingEligible(row,0));CHECK(!AirTrainingEligible(row,2));
row.mask=0x800;CHECK(AirTrainingEligible(row,0));CHECK(!AirTrainingEligible(row,1));row.mask=1;CHECK(!AirTrainingEligible(row,1));
row.mask=0;row.idle=false;CHECK(!AirTrainingEligible(row,1));row.idle=true;row.planes=0;CHECK(!AirTrainingEligible(row,1));row.planes=50;row.base=0;CHECK(!AirTrainingEligible(row,1));row.base=1;row.state=0;CHECK(!AirTrainingEligible(row,1));
AaRequest r={};r.operation=AA_AIR_TRAINING;r.version=AA_VERSION;r.bytes=64;r.unit=0;CHECK(!AaRequestShapeValid(&r,64));r.version=AA_UNIT_VERSION;r.bytes=72;r.unit=0x100000045ull;CHECK(AaRequestShapeValid(&r,72));r.hours=1;CHECK(!AaRequestShapeValid(&r,72));r.hours=0;r.unit=0;CHECK(!AaRequestShapeValid(&r,72));
printf("AIR_ACTUAL_ELIGIBILITY_AND_PROTOCOL_OK cases=%u fixture_only=1\n",cases);return 0;}

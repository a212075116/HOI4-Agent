#include <stdio.h>
#ifdef FULL_UNIT_SOURCE_AVAILABLE
#include "../../../src/plugin/agent_bridge/action_protocol.h"
#define CHECK(x) do{++cases;if(!(x))return 2;}while(0)
int main(){unsigned cases=0;AaRequest r={};r.version=AA_UNIT_VERSION;r.bytes=72;r.operation=AA_MILITARY_MOVE;r.unit=0x202c00001269ull;
CHECK(sizeof(r)==72);CHECK(AaRequestShapeValid(&r,72));CHECK(AaUnit(&r)==0x202c00001269ull);CHECK(AaUnit(&r)!=0x202c00000033ull);
r.hours=1;CHECK(!AaRequestShapeValid(&r,72));r.hours=0;CHECK(!AaRequestShapeValid(&r,64));r.bytes=64;CHECK(!AaRequestShapeValid(&r,72));r.bytes=72;r.unit=0;CHECK(!AaRequestShapeValid(&r,72));r.unit=1;r.operation=AA_PAUSE;CHECK(!AaRequestShapeValid(&r,72));
r.operation=AA_MILITARY_CANCEL;CHECK(AaRequestShapeValid(&r,72));r.operation=AA_MILITARY_ATTACK;CHECK(AaRequestShapeValid(&r,72));r.operation=AA_MILITARY_REDEPLOY;CHECK(AaRequestShapeValid(&r,72));
r.version=AA_VERSION;r.bytes=64;r.unit=0;r.hours=1;CHECK(AaRequestShapeValid(&r,64));CHECK(AaUnit(&r)==0x100000033ull);CHECK(!AaRequestShapeValid(&r,72));r.unit=1;CHECK(!AaRequestShapeValid(&r,64));r.unit=0;r.version=3;CHECK(!AaRequestShapeValid(&r,64));
printf("FULL_UNIT_ID_SHAPE_OK cases=%u\n",cases);return 0;}
#else
int main(){puts("FULL_UNIT_ID_ACTIONS_UNAVAILABLE");return 1;}
#endif

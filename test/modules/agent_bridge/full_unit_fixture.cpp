#include <stdio.h>
#ifdef FULL_UNIT_SOURCE_AVAILABLE
#include "../../../src/plugin/agent_bridge/division_spec.h"
#define CHECK(x) do{++cases;if(!(x))return 2;}while(0)
int main(){unsigned cases=0;AaRequest r={};r.version=AA_UNIT_VERSION;r.bytes=72;r.operation=AA_MILITARY_MOVE;r.unit=0x202c00001269ull;
CHECK(sizeof(r)==72);CHECK(AaRequestShapeValid(&r,72));CHECK(AaUnit(&r)==0x202c00001269ull);CHECK(AaUnit(&r)!=0x202c00000033ull);
r.hours=1;CHECK(!AaRequestShapeValid(&r,72));r.hours=0;CHECK(!AaRequestShapeValid(&r,64));r.bytes=64;CHECK(!AaRequestShapeValid(&r,72));r.bytes=72;r.unit=0;CHECK(!AaRequestShapeValid(&r,72));r.unit=1;r.operation=AA_PAUSE;CHECK(!AaRequestShapeValid(&r,72));
r.operation=AA_MILITARY_CANCEL;CHECK(AaRequestShapeValid(&r,72));r.operation=AA_MILITARY_ATTACK;CHECK(AaRequestShapeValid(&r,72));r.operation=AA_MILITARY_REDEPLOY;CHECK(AaRequestShapeValid(&r,72));
r.version=AA_VERSION;r.bytes=64;r.unit=0;r.hours=1;CHECK(AaRequestShapeValid(&r,64));CHECK(AaUnit(&r)==0x100000033ull);CHECK(!AaRequestShapeValid(&r,72));r.unit=1;CHECK(!AaRequestShapeValid(&r,64));r.unit=0;r.version=3;CHECK(!AaRequestShapeValid(&r,64));
r={};r.id=99;r.instance=11;r.world=2;r.revision=7;r.operation=AA_DIVISION_OPTIONS;
r.version=AA_VERSION;r.bytes=64;CHECK(!AaRequestShapeValid(&r,64));
r.version=AA_UNIT_VERSION;r.bytes=72;r.unit=0x202c00001269ull;
CHECK(AaRequestShapeValid(&r,72));CHECK(DivisionOperation(r.operation));CHECK(!DivisionWrite(r.operation));
DivisionSpec s={r.id,r.instance,r.world,r.revision,r.unit,95,0,0,0};
CHECK(!DivisionSpecValid(&r,&s,1));
r.operation=AA_UNIT_RENAME;CHECK(DivisionWrite(r.operation));CHECK(DivisionSpecValid(&r,&s,96));
CHECK(!DivisionSpecValid(&r,&s,0));CHECK(!DivisionSpecValid(&r,&s,97));
++s.unit;CHECK(!DivisionSpecValid(&r,&s,1));--s.unit;
++s.request;CHECK(!DivisionSpecValid(&r,&s,1));--s.request;
++s.instance;CHECK(!DivisionSpecValid(&r,&s,1));--s.instance;
++s.world;CHECK(!DivisionSpecValid(&r,&s,1));--s.world;
++s.revision;CHECK(!DivisionSpecValid(&r,&s,1));--s.revision;
s.quote=0;CHECK(!DivisionSpecValid(&r,&s,1));s.quote=r.id;CHECK(!DivisionSpecValid(&r,&s,1));s.quote=95;
s.entry=2;s.medal=3;s.maxCostRaw=2500000;CHECK(!DivisionSpecValid(&r,&s,1));
r.operation=AA_AWARD_MEDAL;CHECK(DivisionSpecValid(&r,&s,0));CHECK(!DivisionSpecValid(&r,&s,1));
s.entry=0;CHECK(!DivisionSpecValid(&r,&s,0));s.entry=1;
s.medal=4097;CHECK(!DivisionSpecValid(&r,&s,0));s.medal=4096;
s.maxCostRaw=-1;CHECK(!DivisionSpecValid(&r,&s,0));
s.maxCostRaw=1000000000001ll;CHECK(!DivisionSpecValid(&r,&s,0));
printf("FULL_UNIT_ID_SHAPE_OK cases=%u\n",cases);return 0;}
#else
int main(){puts("FULL_UNIT_ID_ACTIONS_UNAVAILABLE");return 1;}
#endif

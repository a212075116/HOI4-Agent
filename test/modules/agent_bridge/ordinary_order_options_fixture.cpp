#include "../../../src/plugin/adapter/native_adapter.cpp"
#ifdef OWN_ORDER_OPTIONS_AVAILABLE
#include "../../../src/plugin/agent_bridge/action_protocol.h"
#endif
int main(){
#ifdef OWN_ORDER_OPTIONS_AVAILABLE
 unsigned cases=0;MilitaryView v;v.units.resize(300);
 for(unsigned i=0;i<300;++i){v.units[i].id=((uint64_t)(i+1)<<32)|0x1269;v.units[i].province=6235;}
 for(const auto& u:v.units){if(OrdinarySelectedUnit(v,u.id)!=&u)return 2;++cases;}
 if(OrdinarySelectedUnit(v,0)||OrdinarySelectedUnit(v,0x100000033ull))return 3;++cases;
 auto last=v.units.back();v.units.push_back(last);if(OrdinarySelectedUnit(v,last.id))return 4;++cases;
 v.units.resize(4096);for(unsigned i=0;i<4096;++i)v.units[i].id=((uint64_t)(i+1)<<32)|0x1269;
 if(!OrdinarySelectedUnit(v,v.units.back().id))return 5;++cases;
 v.units.push_back(last);if(OrdinarySelectedUnit(v,last.id))return 6;++cases;
 AaRequest q={};q.version=AA_UNIT_VERSION;q.bytes=AA_UNIT_REQUEST_BYTES;q.operation=AA_ORDER_OPTIONS;q.unit=0x459400001269ull;
 if(!AaRequestShapeValid(&q,72)||AaUnit(&q)!=q.unit)return 7;++cases;
 q.version=AA_VERSION;q.bytes=64;q.unit=0;if(AaRequestShapeValid(&q,64))return 8;++cases;
 q.version=2;q.bytes=72;if(AaRequestShapeValid(&q,72))return 9;++cases;
 q.unit=0x459400001269ull;q.hours=1;if(AaRequestShapeValid(&q,72))return 10;++cases;
 q.hours=0;if(AaRequestShapeValid(&q,64))return 11;++cases;
 q.bytes=64;if(AaRequestShapeValid(&q,72))return 12;++cases;
 q.bytes=72;q.operation=999;if(AaRequestShapeValid(&q,72))return 13;++cases;
 printf("OWN_UNIT_ORDER_SELECTION_PROTOCOL_OK cases=%u fixture_only=1 native_legality_not_simulated=1\n",cases);return 0;
#else
 puts("OWN_UNIT_ORDER_OPTIONS_UNAVAILABLE fixture_only=1");return 1;
#endif
}

#include <stdio.h>
#ifdef UNIT_LOGISTICS_SOURCE_AVAILABLE
#include "../../../src/plugin/adapter/unit_logistics_math.h"
#define CHECK(x) do{++cases;if(!(x))return 2;}while(0)
int main(){unsigned cases=0;CHECK(UnitEquipmentShortfall(100,90)==10);CHECK(UnitEquipmentShortfall(100,110)==0);CHECK(UnitEquipmentShortfall(0,0)==0);CHECK(UnitEquipmentFill(100,90)==90000);CHECK(UnitEquipmentFill(100,0)==0);CHECK(UnitEquipmentFill(100,110)==100000);CHECK(UnitEquipmentFill(0,0)==100000);CHECK(UnitEquipmentFill(1000000000000ll,900000000000ll)==90000);CHECK(UnitEquipmentFill(3,2)==66666);CHECK(UnitSupplyStatus(1,50000,0,72)==50000);CHECK(UnitSupplyStatus(1,10000,7200000,72)==100000);CHECK(UnitSupplyStatus(1,0,3600000,72)==50000);CHECK(UnitSupplyStatus(1,150000,0,72)==100000);CHECK(UnitSupplyStatus(0,100000,7200000,72)==0);CHECK(UnitSupplyStatus(1,0,0,72)==0);CHECK(UnitSupplyStatus(1,-100,0,72)==0);CHECK(UnitSupplyStatus(1,0,0,0)==0);printf("OWN_UNIT_EQUIPMENT_SUPPLY_MATH_OK cases=%u\n",cases);return 0;}
#else
int main(){puts("OWN_UNIT_LOGISTICS_UNAVAILABLE");return 1;}
#endif

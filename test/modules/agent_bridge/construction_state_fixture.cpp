#include <assert.h>
#include <stdio.h>
#ifndef CONSTRUCTION_STATE_SOURCE_AVAILABLE
int main(){puts("CONSTRUCTION_STATE_CONTEXT_UNAVAILABLE");return 1;}
#else
#include "../../../src/plugin/adapter/construction_state_math.h"
int main(){
    assert(ConstructionSlotsValid(6,3,3));
    assert(ConstructionSlotsValid(6,6,0));
    assert(ConstructionSlotsValid(6,7,0));
    assert(ConstructionSlotsValid(0,0,0));
    assert(ConstructionSlotsValid(1000000,0,1000000));
    assert(!ConstructionSlotsValid(-1,0,0));
    assert(!ConstructionSlotsValid(1,-1,0));
    assert(!ConstructionSlotsValid(1000001,0,1000001));
    assert(!ConstructionSlotsValid(1,1000001,0));
    assert(!ConstructionSlotsValid(6,3,2));
    assert(!ConstructionSlotsValid(6,7,-1));
    assert(!ConstructionSlotsValid(6,7,1));
    assert(ConstructionAppendPlacement()==1);
    puts("CONSTRUCTION_SLOT_CONSISTENCY_OK cases=13");return 0;
}
#endif

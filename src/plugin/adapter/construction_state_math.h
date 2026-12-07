#ifndef HOI4_AGENT_CONSTRUCTION_STATE_MATH_H
#define HOI4_AGENT_CONSTRUCTION_STATE_MATH_H
static bool ConstructionSlotsValid(int total,int used,int free) {
    return total>=0 && total<=1000000 && used>=0 && used<=1000000 &&
        free==(total>used?total-used:0);
}
static unsigned ConstructionLineBuildingOffset(bool updated){return updated?0x78u:0x70u;}
static unsigned ConstructionLineAmountOffset(bool updated){return updated?0x80u:0x78u;}
static unsigned char ConstructionAppendPlacement(){return 1;}
#endif

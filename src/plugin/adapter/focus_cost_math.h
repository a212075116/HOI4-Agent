#ifndef HOI4_AGENT_FOCUS_COST_MATH_H
#define HOI4_AGENT_FOCUS_COST_MATH_H
#include <stdint.h>

/* Bounds keep the original signed fixed-point multiplication representable. */
static inline int FocusStartupCost(int64_t stored,int64_t limit,int64_t daily,
                                  int64_t* bank,int64_t* charge) {
    if(!bank || !charge || limit<0 || limit>1000000000ll ||
       daily<0 || daily>1000000000ll)return 0;
    *bank=stored<0?0:stored>limit?limit:stored;
    *charge=(*bank*daily)/100000;
    return 1;
}
#endif

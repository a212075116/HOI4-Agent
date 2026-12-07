#ifndef HOI4_AGENT_RESEARCH_COST_MATH_H
#define HOI4_AGENT_RESEARCH_COST_MATH_H
#include <stdint.h>
static inline int64_t ResearchLevelFixed(unsigned level) { return (int64_t)level*100000; }
static inline int ResearchWorkMeasure(int64_t cost,int64_t base,int64_t progress,
                                     int64_t* required,int64_t* remaining,int64_t* fraction) {
    if(!required||!remaining||!fraction||cost<0||cost>1000000000ll||
       base<=0||base>1000000000ll||progress<0||progress>10000000000000ll)return 0;
    *required=cost*base/100000;
    *remaining=progress<*required?*required-progress:0;
    int64_t used=progress<*required?progress:*required;
    *fraction=*required?used*100000/(*required):0;
    return 1;
}
#endif

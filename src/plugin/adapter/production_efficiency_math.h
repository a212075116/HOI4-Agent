#ifndef HOI4_AGENT_PRODUCTION_EFFICIENCY_MATH_H
#define HOI4_AGENT_PRODUCTION_EFFICIENCY_MATH_H
// Native Q15 stores percentage points: 100 percent is 100 * 32768.
static bool ProductionEfficiencyMeasure(const long long* values,unsigned count,unsigned active,long long& mean,long long& ratio,unsigned maxCount=150) {
    mean=ratio=0;
    if(count>maxCount || active>count || (active&&!values))return false;
    long long sum=0;
    for(unsigned i=0;i<active;++i) {
        if(values[i]<0 || values[i]>3276800000ll)return false;
        sum+=values[i];
    }
    if(active){mean=sum/active;ratio=mean*100000/3276800;}
    return true;
}
#endif

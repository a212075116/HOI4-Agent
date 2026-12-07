#ifndef HOI4_AGENT_RESOURCE_MATH_H
#define HOI4_AGENT_RESOURCE_MATH_H
static bool ResourceRequirement(long long supplied,long long missing,long long& total) {
    total=0;if(supplied<0||missing<0||supplied>1000000000000ll||missing>1000000000000ll)return false;
    total=supplied+missing;return true;
}
static bool CivilianAllocation(unsigned total,unsigned construction,const unsigned* consumers,unsigned count,unsigned& free) {
    free=0;if(total>1000000||construction>total||count!=5||!consumers)return false;
    unsigned used=construction;
    for(unsigned i=0;i<count;++i){if(consumers[i]>total-used)return false;used+=consumers[i];}
    free=total-used;return true;
}
#endif

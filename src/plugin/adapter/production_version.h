#pragma once
#include "agent_version.h"
static int AgentProductionShift(const char* sha,unsigned* shift) {
    if(!shift)return 0;
    if(AgentVersionOld(sha)) {*shift=0;return 1;}
    if(AgentVersionNew(sha)) {*shift=0x18;return 1;}
    return 0;
}
static int AgentFactoryCounts(long long raw,int a,int b,int allocated,int other,long long* total,long long* available) {
    if(!total || !available || raw<0 || raw>100000000000ll || a<0 || b<0 || allocated<0 || other<0)return 0;
    long long base=raw/100000;
    if((long long)a+b>base || (long long)allocated+other>base)return 0;
    *total=base-a-b;*available=base-allocated-other;return 1;
}

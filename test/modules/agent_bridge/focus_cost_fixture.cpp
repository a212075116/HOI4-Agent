#include <stdint.h>
#include <stdio.h>
#ifdef FOCUS_COST_SOURCE_AVAILABLE
#include "../../../src/plugin/adapter/focus_cost_math.h"
#endif
int main() {
#ifndef FOCUS_COST_SOURCE_AVAILABLE
    puts("FOCUS_COST_UNAVAILABLE");return 1;
#else
    int cases=0;int64_t bank=0,charge=0;
    const int64_t rows[][5]={
        {-1,1000000,100000,0,0},{0,1000000,100000,0,0},
        {500000,1000000,100000,500000,500000},
        {1000000,1000000,100000,1000000,1000000},
        {1100000,1000000,100000,1000000,1000000},
        {1000000,1000000,125000,1000000,1250000},
        {33333,1000000,123456,33333,41151},
        {1,1000000,1,1,0},{1000000,0,100000,0,0},
        {1000000,1000000,0,1000000,0},
        {1000000000,1000000000,1000000000,1000000000,10000000000000ll},
        {INT64_MAX,1000000,100000,1000000,1000000},
        {INT64_MIN,1000000,100000,0,0}};
    for(const auto& row:rows) {
        if(!FocusStartupCost(row[0],row[1],row[2],&bank,&charge) || bank!=row[3] || charge!=row[4]) {
            printf("FAIL case=%d bank=%lld charge=%lld\n",cases,(long long)bank,(long long)charge);return 2;
        }++cases;
    }
    if(FocusStartupCost(0,-1,100000,&bank,&charge) ||
       FocusStartupCost(0,1000000001,100000,&bank,&charge) ||
       FocusStartupCost(0,1000000,-1,&bank,&charge) ||
       FocusStartupCost(0,1000000,1000000001,&bank,&charge) ||
       FocusStartupCost(0,1000000,100000,nullptr,&charge) ||
       FocusStartupCost(0,1000000,100000,&bank,nullptr))return 3;
    cases+=6;printf("FOCUS_COST_MATH_OK cases=%d\n",cases);return 0;
#endif
}

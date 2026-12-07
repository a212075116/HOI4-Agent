#include <stdio.h>
#include <stdint.h>
#ifdef RESEARCH_COST_SOURCE_AVAILABLE
#include "../../../src/plugin/adapter/research_cost_math.h"
#endif
int main() {
#ifndef RESEARCH_COST_SOURCE_AVAILABLE
    puts("RESEARCH_COST_UNAVAILABLE");return 1;
#else
    int count=0;int64_t required=0,remaining=0,fraction=0;
    const int64_t cases[][6]={
        {150000,11000000,0,16500000,16500000,0},
        {150000,11000000,15139000,16500000,1361000,91751},
        {200000,11000000,15139000,22000000,6861000,68813},
        {250000,11000000,4104000,27500000,23396000,14923},
        {150000,11000000,16500000,16500000,0,100000},
        {150000,11000000,17000000,16500000,0,100000},
        {0,11000000,0,0,0,0},
        {1,100000,0,1,1,0},{1,100000,1,1,0,100000},
        {1000000000,1000000000,9999999999999ll,10000000000000ll,1,99999},
        {1000000000,1000000000,10000000000000ll,10000000000000ll,0,100000}};
    for(const auto& c:cases){++count;if(!ResearchWorkMeasure(c[0],c[1],c[2],&required,&remaining,&fraction)||required!=c[3]||remaining!=c[4]||fraction!=c[5]){printf("FAIL case=%d\n",count);return 2;}}
    const int64_t bad[][3]={{-1,1,0},{1000000001,1,0},{1,0,0},{1,1000000001,0},{1,1,-1},{1,1,10000000000001ll}};
    for(const auto& c:bad){++count;if(ResearchWorkMeasure(c[0],c[1],c[2],&required,&remaining,&fraction))return 3;}
    if(ResearchWorkMeasure(1,1,0,nullptr,&remaining,&fraction)||ResearchWorkMeasure(1,1,0,&required,nullptr,&fraction)||ResearchWorkMeasure(1,1,0,&required,&remaining,nullptr))return 4;
    count+=3;
    if(ResearchLevelFixed(0)!=0||ResearchLevelFixed(1)!=100000||ResearchLevelFixed(10000)!=1000000000)return 5;
    count+=3;printf("RESEARCH_WORK_MATH_OK cases=%d\n",count);return 0;
#endif
}

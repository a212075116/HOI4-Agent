#include <assert.h>
#include <stdio.h>
#ifndef PRODUCTION_EFFICIENCY_SOURCE_AVAILABLE
int main(){puts("PRODUCTION_EFFICIENCY_UNAVAILABLE");return 1;}
#else
#include "../../../src/plugin/adapter/production_efficiency_math.h"
unsigned cases=0;
void check(const long long* v,unsigned count,unsigned active,bool ok,long long expectedMean=0,long long expectedRatio=0){
    long long mean=-1,ratio=-1;assert(ProductionEfficiencyMeasure(v,count,active,mean,ratio)==ok);
    if(ok){assert(mean==expectedMean);assert(ratio==expectedRatio);}++cases;
}
int main(){
    long long a[]={1638400,327680,-900};long long zeros[150]={};long long negative[]={-1};
    long long maximum[]={3276800000ll};long long overflow[]={3276800001ll};long long tiny[]={1,2};
    check(a,3,1,true,1638400,50000);
    check(a,3,2,true,983040,30000);
    check(a,3,3,false);
    check(nullptr,0,0,true);
    check(nullptr,1,0,true);
    check(nullptr,1,1,false);
    check(a,1,2,false);
    check(zeros,151,0,false);
    check(zeros,150,150,true);
    check(negative,1,1,false);
    check(maximum,1,1,true,3276800000ll,100000000);
    check(overflow,1,1,false);
    check(tiny,2,2,true,1,0);
    long long ten[]={327680};check(ten,1,1,true,327680,10000);
    long long full[]={3276800};check(full,1,1,true,3276800,100000);
    long long beyond[]={6553600};check(beyond,1,1,true,6553600,200000);
    printf("ACTIVE_PRODUCTION_EFFICIENCY_OK cases=%u\n",cases);return 0;
}
#endif

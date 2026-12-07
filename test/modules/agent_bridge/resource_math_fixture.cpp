#include <assert.h>
#include <stdio.h>
#ifndef RESOURCE_MATH_SOURCE_AVAILABLE
int main(){puts("RESOURCE_ALLOCATION_UNAVAILABLE");return 1;}
#else
#include "../../../src/plugin/adapter/resource_math.h"
unsigned cases=0;
void requirement(long long a,long long b,bool ok,long long expected=0){long long total=-1;assert(ResourceRequirement(a,b,total)==ok);if(ok)assert(total==expected);++cases;}
void book(unsigned total,unsigned construction,const unsigned* values,unsigned n,bool ok,unsigned expected=0){unsigned free=99;assert(CivilianAllocation(total,construction,values,n,free)==ok);if(ok)assert(free==expected);++cases;}
int main(){
    requirement(300000,200000,true,500000);
    requirement(0,0,true,0);
    requirement(-1,1,false);
    requirement(1,-1,false);
    requirement(1000000000001ll,0,false);
    requirement(1000000000000ll,1000000000000ll,true,2000000000000ll);
    unsigned consumers[]={37,0,0,0,0};unsigned zero[5]={};unsigned mix[]={23,0,0,14,0};
    book(39,2,consumers,5,true,0);
    book(39,0,consumers,5,true,2);
    book(39,2,mix,5,true,0);
    book(0,0,zero,5,true,0);
    book(39,3,consumers,5,false);
    book(1000001,0,zero,5,false);
    book(1,2,zero,5,false);
    book(39,0,nullptr,5,false);
    book(39,0,zero,4,false);
    printf("RESOURCE_ALLOCATION_MATH_OK cases=%u\n",cases);return 0;
}
#endif

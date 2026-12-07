#include <stdio.h>
#include <stdint.h>
#ifdef RESEARCH_RESOLVER_AVAILABLE
#include "../../../src/plugin/adapter/research_cost_resolver.h"
#endif
int main() {
#ifndef RESEARCH_RESOLVER_AVAILABLE
    puts("RESEARCH_1194_RESOLVER_UNAVAILABLE fixture_only=1");return 1;
#else
    unsigned char data[]={9,1,2,3,8,1,2,4},pattern[]={1,2,3},missing[]={7,7},duplicate[]={1,2};size_t at=999;uint32_t target=0;
    if(ResearchFindUniqueBytes(data,sizeof(data),pattern,sizeof(pattern),&at)!=1||at!=1)return 2;
    if(ResearchFindUniqueBytes(data,sizeof(data),missing,sizeof(missing),&at)!=0)return 3;
    if(ResearchFindUniqueBytes(data,sizeof(data),duplicate,sizeof(duplicate),&at)!=-1)return 4;
    if(ResearchFindUniqueBytes(data,2,pattern,sizeof(pattern),&at)!=-1)return 5;
    if(ResearchFindUniqueBytes(nullptr,sizeof(data),pattern,sizeof(pattern),&at)!=-1)return 6;
    if(ResearchFindUniqueBytes(data,sizeof(data),pattern,0,&at)!=-1)return 7;
    if(ResearchFindUniqueBytes(data,sizeof(data),pattern,sizeof(pattern),nullptr)!=-1)return 8;
    unsigned char forward[]={0,0,0,0,0x20,0,0,0};
    if(!ResearchRel32Target(0x1000,forward,sizeof(forward),4,&target)||target!=0x1028)return 9;
    unsigned char back[]={0,0,0,0,0xf0,0xff,0xff,0xff};
    if(!ResearchRel32Target(0x1000,back,sizeof(back),4,&target)||target!=0xff8)return 10;
    if(ResearchRel32Target(0,back,sizeof(back),4,&target))return 11;
    if(ResearchRel32Target(0xfffffff0u,forward,sizeof(forward),4,&target))return 12;
    if(ResearchRel32Target(1,forward,sizeof(forward),5,&target))return 13;
    if(ResearchRel32Target(1,forward,sizeof(forward),4,nullptr))return 14;
    if(ResearchRel32Target(1,forward,16,4,&target))return 15;
    puts("RESEARCH_1194_RESOLVER_OK cases=14 fixture_only=1");return 0;
#endif
}

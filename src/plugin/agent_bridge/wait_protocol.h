#pragma once
#include <stdint.h>
#define AW_MAGIC 0x31575448u
#define AW_VERSION 1u
#define AW_MAX_WATCHES 128u
#define AW_NO_ORG 0xffffffffu
#define AW_REASON_UNIT_UNAVAILABLE 32u
#define AW_FLAG_TERRITORY_LOSS 8u
#define AW_REASON_TERRITORY_LOST 64u
typedef struct {uint64_t unit;uint32_t organization,combat;} NativeWaitWatch;
typedef struct {uint32_t magic,version,count,flags;uint64_t request,world;} AaWaitHeader;
static int AwValid(const AaWaitHeader* h,const NativeWaitWatch* w,unsigned bytes,uint64_t id,uint64_t world) {
    unsigned i,j;if(h->magic!=AW_MAGIC || h->version!=AW_VERSION || h->count>AW_MAX_WATCHES || h->flags>15 || h->request!=id || h->world!=world || bytes!=32+h->count*16)return 0;
    for(i=0;i<h->count;++i) {if(!w[i].unit || w[i].combat>1 || (w[i].organization>100000 && w[i].organization!=AW_NO_ORG))return 0;
        for(j=0;j<i;++j)if(w[i].unit==w[j].unit)return 0;}
    return 1;
}

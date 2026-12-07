#pragma once
#include <stdint.h>
#define OS_MAGIC 0x31534f48u
#define OS_VERSION 1u
#define OS_MAX_UNITS 4096u
#define OS_HEADER_BYTES 56u
typedef struct {uint32_t magic,version,bytes,count;uint64_t request,instance,world,revision;uint32_t army,choice;} OsHeader;
typedef char OsHeaderSize[(sizeof(OsHeader)==OS_HEADER_BYTES)?1:-1];
static int OsValid(const OsHeader* h,const uint64_t* units,unsigned bytes,uint64_t request,uint64_t instance,uint64_t world,uint64_t revision,unsigned army,unsigned choice){
    unsigned i;if(h->magic!=OS_MAGIC||h->version!=OS_VERSION||!h->count||h->count>OS_MAX_UNITS||h->bytes!=bytes||bytes!=OS_HEADER_BYTES+h->count*8u||
       !request||!instance||!world||h->request!=request||h->instance!=instance||h->world!=world||h->revision!=revision||h->army!=army||h->choice!=choice)return 0;
    for(i=0;i<h->count;++i)if(!units[i])return 0;return 1;
}

#ifndef HOI4_AGENT_WAIT_COMPLETION_POLICY_H
#define HOI4_AGENT_WAIT_COMPLETION_POLICY_H
#include <stdint.h>
static int AwFinalPending(int isWait,int before,int start,unsigned hours,unsigned checks,int last,uint64_t now,uint64_t deadline,uint64_t since) {
    int64_t elapsed=(int64_t)before-(int64_t)start;
    return isWait && elapsed>0 && elapsed==(int64_t)hours && (uint64_t)checks+1==(uint64_t)elapsed &&
        (int64_t)last+1==(int64_t)before && now<deadline && (!since || (now>=since && now-since<2000));
}
#endif

#pragma once
#include <stdint.h>
#include "campaign_slots.h"
#include "opcodes_gen.h"

#define AA_MAGIC 0x31414348u
#define AA_VERSION 1u
#define AA_UNIT_VERSION 2u
#define AA_LEGACY_REQUEST_BYTES 64u
#define AA_UNIT_REQUEST_BYTES 72u
#define AA_DONE 2u
#define AA_REJECTED 3u
#define AA_CANCELLED 4u

enum AaCode {AA_OK,AA_BAD_REQUEST,AA_DUPLICATE,AA_SESSION,AA_WORLD,AA_REVISION,AA_EXPIRED,AA_CONTEXT,AA_BUSY,AA_NATIVE,AA_TIMEOUT,AA_OVERSHOOT,AA_EXISTS,AA_NOT_FOUND,AA_EVENT_REQUIRED,AA_ATTENTION_REQUIRED,AA_PEACE_REQUIRED};
typedef struct {
    uint32_t magic,version,bytes,operation;
    uint64_t id,instance,world,revision,deadline;
    uint32_t hours,reserved;
    uint64_t unit;
} AaRequest;
typedef struct {
    uint32_t magic,version,bytes,status;
    uint64_t id,world,revision;
    uint32_t code,paused;
    int32_t before_raw,after_raw;
    uint64_t done_ms;
} AaResponse;
typedef char AaRequestSize[(sizeof(AaRequest)==72)?1:-1];
typedef char AaResponseSize[(sizeof(AaResponse)==64)?1:-1];

static int AaRequestShapeValid(const AaRequest* request,unsigned bytes) {
    if(request->version==AA_VERSION)return bytes==AA_LEGACY_REQUEST_BYTES && request->bytes==bytes && !request->unit && !AaUnitV2OnlyOperation(request->operation);
    return request->version==AA_UNIT_VERSION && bytes==AA_UNIT_REQUEST_BYTES && request->bytes==bytes &&
        AaMilitaryOperation(request->operation) && request->unit && !request->hours;
}
static uint64_t AaUnit(const AaRequest* request) {
    return request->version==AA_UNIT_VERSION?request->unit:((uint64_t)request->hours<<32)|0x33ull;
}

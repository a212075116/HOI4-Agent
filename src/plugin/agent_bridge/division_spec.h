#pragma once
#include "action_protocol.h"

// v2 requests keep the original 72-byte layout. A write carries an additional
// fixed context followed by exactly 0 (medal) or 1..96 (UTF-8 custom name) bytes.
typedef struct {
    uint64_t request, instance, world, revision, unit, quote;
    uint32_t entry, medal;
    int64_t maxCostRaw;
} DivisionSpec;
typedef char DivisionSpecSize[(sizeof(DivisionSpec)==64)?1:-1];

static int DivisionWrite(unsigned op) {
    return op==AA_UNIT_RENAME || op==AA_AWARD_MEDAL;
}
static int DivisionOperation(unsigned op) {
    return op==AA_DIVISION_OPTIONS || DivisionWrite(op);
}
static int DivisionSpecValid(const AaRequest* r,const DivisionSpec* s,unsigned nameBytes) {
    if (!AaRequestShapeValid(r,sizeof(*r)) || r->reserved || !r->unit ||
        s->request!=r->id || s->instance!=r->instance || s->world!=r->world ||
        s->revision!=r->revision || s->unit!=r->unit || !s->quote || s->quote>=r->id) return 0;
    if (r->operation==AA_UNIT_RENAME)
        return nameBytes && nameBytes<=96 && !s->entry && !s->medal && !s->maxCostRaw;
    return r->operation==AA_AWARD_MEDAL && !nameBytes && s->entry && s->entry<=4096 &&
           s->medal && s->medal<=4096 && s->maxCostRaw>=0 && s->maxCostRaw<=1000000000000ll;
}

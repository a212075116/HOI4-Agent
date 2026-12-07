#pragma once
#include <stdint.h>
#include <stddef.h>
#include <string.h>

typedef struct { uint32_t state, primary, fallback; } AgentCountryPlan;
static int AgentCountry_ParseGetter(const unsigned char* bytes, size_t count, uint32_t rva, AgentCountryPlan* out) {
    static const unsigned char ending[] = {0x00,0x0f,0x4f,0xc2,0x48,0x03,0xc1,0x48,0x83,0xc4};
    const unsigned char* tail;
    int32_t displacement;
    int64_t state;
    uint32_t repeated;
    AgentCountryPlan value;
    if (!bytes || !out || count < 35 || count > 512 || memcmp(bytes,"\x48\x83\xec",3)) return 0;
    tail = bytes + count - 35;
    if (memcmp(tail,"\x48\x8b\x0d",3) || tail[7] != 0xb8 || tail[12] != 0xba ||
        tail[17] != 0x83 || tail[18] != 0xb9 || memcmp(tail+23,ending,sizeof(ending)) ||
        tail[33] != bytes[3] || tail[34] != 0xc3) return 0;
    memcpy(&displacement,tail+3,4);memcpy(&value.fallback,tail+8,4);
    memcpy(&value.primary,tail+13,4);memcpy(&repeated,tail+19,4);
    state=(int64_t)rva+(int64_t)count-35+7+displacement;
    if (state <= 0 || state > 0xffffffffLL || !value.primary || !value.fallback ||
        value.primary > 0xffff || value.fallback > 0xffff || value.primary == value.fallback || repeated != value.primary) return 0;
    value.state=(uint32_t)state;*out=value;return 1;
}

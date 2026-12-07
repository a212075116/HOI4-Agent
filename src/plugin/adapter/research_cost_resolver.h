#ifndef HOI4_AGENT_RESEARCH_COST_RESOLVER_H
#define HOI4_AGENT_RESEARCH_COST_RESOLVER_H
#include <stddef.h>
#include <stdint.h>
#include <string.h>

// Return one only for a unique complete match, zero for none, and -1 for invalid or ambiguous input.
static inline int ResearchFindUniqueBytes(const unsigned char* data,size_t size,const unsigned char* pattern,size_t length,size_t* offset) {
    if(!data||!pattern||!offset||!length||length>size)return -1;
    size_t limit=size-length,found=0;int matches=0;
    for(size_t i=0;;++i) {
        if(data[i]==pattern[0] && !memcmp(data+i,pattern,length)) {if(++matches>1)return -1;found=i;}
        if(i==limit)break;
    }
    if(matches==1)*offset=found;return matches;
}

static inline int ResearchRel32Target(uint32_t instruction,const unsigned char* bytes,size_t length,size_t displacement,uint32_t* target) {
    if(!bytes||!target||length<4||length>15||displacement>length-4)return 0;
    int32_t delta=0;memcpy(&delta,bytes+displacement,4);
    int64_t value=(int64_t)instruction+(int64_t)length+(int64_t)delta;
    if(value<=0||value>UINT32_MAX)return 0;
    *target=(uint32_t)value;return 1;
}
#endif

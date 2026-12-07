// Resolve verified 1.19.4 research witnesses from RTTI roots and unique code anchors.
#include "research_cost_resolver.h"
struct ResearchCostNewPlan {DWORD parser=0,can=0,ahead=0,completion=0,factor=0,instant=0,xorCheck=0,anchors[8]={};};
ResearchCostNewPlan g_researchCostNew;
int g_researchCostNewState=0;
static const BYTE kResearchXorCheck[]={0x40,0x53,0x48,0x83,0xec,0x30,0x48,0x8b,0xd9,0xe8,0x72,0x3d,0xff,0xff,0x48,0x63,0x90,0xec,0x00,0x00,0x00,0x85,0xd2,0x7e,0x34,0x4c,0x8b,0x90,0xe0,0x00,0x00,0x00,0x4c,0x8b,0xca,0x33,0xd2,0x66,0x66,0x66,0x0f,0x1f,0x84,0x00,0x00,0x00,0x00,0x00,0x49,0x8b,0x0c,0xd2,0x44,0x8b,0x81,0x70,0x01,0x00,0x00,0x41,0x83,0xe8,0x04,0x41,0x83,0xf8,0x01,0x76,0x10};
static const BYTE kResearchCompletion[]={0x49,0x8b,0x88,0x60,0x01,0x00,0x00,0x48,0x8b,0x89,0xe0,0x03,0x00,0x00,0x48,0x0f,0xaf,0x0d};
static const BYTE kResearchAhead[]={0x8b,0x81,0xd8,0x03,0x00,0x00,0x8b,0xc8,0xf7,0xd9,0x0f,0x48,0xc8,0xc1,0xf8,0x1f,0x83,0xe0,0xfe,0xff,0xc0,0x0f,0xaf,0xc8,0x69,0xf9,0x38,0x22,0x00,0x00};
static const BYTE kResearchParserMax[]={0x49,0x8d,0x97,0xdc,0x03,0x00,0x00,0x49,0x8b,0xce,0xe8};
static const BYTE kResearchParserYear[]={0x49,0x8d,0x97,0xd8,0x03,0x00,0x00,0x49,0x8b,0xce,0xe8};
static const BYTE kResearchParserCost[]={0x48,0x8d,0x91,0xe0,0x03,0x00,0x00,0x49,0x8b,0xce,0xe8};
static const BYTE kResearchCanPrevious[]={0x48,0x8b,0x97,0x68,0x01,0x00,0x00,0x48,0x85,0xd2,0x74};
static const BYTE kResearchCanPathCount[]={0x8b,0x86,0x14,0x03,0x00,0x00,0x45,0x33,0xed,0x41,0x8b,0xfd,0x85,0xc0};
static const BYTE kResearchCanPathArray[]={0x48,0x8b,0x8e,0x08,0x03,0x00,0x00,0x4a,0x8b,0x14,0x39,0x48,0x83,0xc2,0x38};
static const BYTE kResearchCanDependencyCount[]={0x44,0x39,0xae,0x2c,0x03,0x00,0x00,0x7e};
static const BYTE kResearchCanDependencyArray[]={0x48,0x03,0x96,0x20,0x03,0x00,0x00,0x48,0x8b,0xc8};
struct ResearchCostPattern {const BYTE* bytes;size_t length;};
static const ResearchCostPattern kResearchCostPatterns[]={
    {kResearchParserMax,sizeof(kResearchParserMax)},{kResearchParserYear,sizeof(kResearchParserYear)},
    {kResearchParserCost,sizeof(kResearchParserCost)},{kResearchCanPrevious,sizeof(kResearchCanPrevious)},
    {kResearchCanPathCount,sizeof(kResearchCanPathCount)},{kResearchCanPathArray,sizeof(kResearchCanPathArray)},
    {kResearchCanDependencyCount,sizeof(kResearchCanDependencyCount)},{kResearchCanDependencyArray,sizeof(kResearchCanDependencyArray)}};

bool ResearchCostFindWithin(DWORD function,const BYTE* pattern,size_t length,DWORD& result) {
    DWORD bytes=NativeFunctionBytes(function,16384);const BYTE* code=bytes?FileAt(function,bytes):nullptr;size_t offset=0;
    if(!code||ResearchFindUniqueBytes(code,bytes,pattern,length,&offset)!=1||offset>MAXDWORD-function)return false;
    result=function+(DWORD)offset;return true;
}
bool ResearchCostFindExecutable(const BYTE* pattern,size_t length,DWORD& result) {
    unsigned count=0;result=0;
    for(const auto& section:g_sections)if((section.flags&IMAGE_SCN_MEM_EXECUTE) && section.bytes>=length) {
        if(!Range(section.raw,section.bytes))return false;size_t offset=0;
        int found=ResearchFindUniqueBytes(g_file.data()+section.raw,section.bytes,pattern,length,&offset);
        if(found<0 || (found && (++count>1 || offset>MAXDWORD-section.rva)))return false;
        if(found)result=section.rva+(DWORD)offset;
    }
    return count==1;
}
bool ResearchCostBuildNewPlan(ResearchCostNewPlan& out) {
    if(!AgentVersionNew(g_sha.c_str())||!ResearchBindings())return false;
    out.parser=ResearchFileSlot(g_research.definition,4);out.can=g_research.can;
    if(!out.parser||!out.can)return false;
    for(size_t i=0;i<sizeof(kResearchCostPatterns)/sizeof(kResearchCostPatterns[0]);++i)
        if(!ResearchCostFindWithin(i<3?out.parser:out.can,kResearchCostPatterns[i].bytes,kResearchCostPatterns[i].length,out.anchors[i]))return false;
    DWORD aheadAnchor=0;
    if(!ResearchCostFindExecutable(kResearchXorCheck,sizeof(kResearchXorCheck),out.xorCheck)||
       !ResearchCostFindExecutable(kResearchCompletion,sizeof(kResearchCompletion),out.completion)||out.completion<23||
       !ResearchCostFindExecutable(kResearchAhead,sizeof(kResearchAhead),aheadAnchor)||!(out.ahead=ResearchFunctionRoot(aheadAnchor)))return false;
    const BYTE* instant=FileAt(out.completion-23,23);const BYTE* factor=FileAt(out.completion+14,8);
    const BYTE* tail=FileAt(out.completion+22,27);
    uint32_t instantRva=0,factorRva=0;
    static const BYTE instantTail[]={0x00,0x74,0x0e,0xba,0xa0,0x86,0x01,0x00,0x49,0x8b,0x80,0x98,0x01,0x00,0x00,0xeb,0x3e};
    static const BYTE completionTail[]={0x49,0x8b,0xc6,0x48,0xf7,0xe9,0x48,0xc1,0xfa,0x0e,0x48,0x8b,0xc2,0x48,0xc1,0xe8,0x3f,0x48,0x03,0xd0,0x49,0x8b,0x80,0x98,0x01,0x00,0x00};
    if(!instant||!factor||!tail||instant[0]!=0x80||instant[1]!=0x3d||memcmp(instant+6,instantTail,sizeof(instantTail))||
       memcmp(tail,completionTail,sizeof(completionTail))||
       !ResearchRel32Target(out.completion-23,instant,7,2,&instantRva)||
       !ResearchRel32Target(out.completion+14,factor,8,4,&factorRva)||factorRva>UINT32_MAX-7||
       !Writable((DWORD)instantRva)||!Writable((DWORD)factorRva)||!Writable((DWORD)factorRva+7))return false;
    out.instant=(DWORD)instantRva;out.factor=(DWORD)factorRva;
    return true;
}
bool ResearchCostNewReady(ResearchCostNewPlan& out) {
    if(g_researchCostNewState==0) {ResearchCostNewPlan plan;
        if(ResearchCostBuildNewPlan(plan)){g_researchCostNew=plan;g_researchCostNewState=1;}else g_researchCostNewState=-1;}
    if(g_researchCostNewState!=1 || ResearchFileSlot(g_research.definition,4)!=g_researchCostNew.parser ||
       g_research.can!=g_researchCostNew.can || !TimeCode(g_researchCostNew.xorCheck,(DWORD)sizeof(kResearchXorCheck)) ||
       !TimeCode(g_researchCostNew.completion-23,72) || !TimeCode(g_researchCostNew.ahead))return false;
    for(size_t i=0;i<sizeof(kResearchCostPatterns)/sizeof(kResearchCostPatterns[0]);++i)
        if(!TimeCode(g_researchCostNew.anchors[i],(DWORD)kResearchCostPatterns[i].length))return false;
    out=g_researchCostNew;return true;
}

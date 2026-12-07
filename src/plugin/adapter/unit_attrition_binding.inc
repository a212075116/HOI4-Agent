// Original unit UI attrition getter; no loss counters or memory writes.
#ifndef A3
#define A3(a,b) (a)
static inline bool UnitAttritionBuildOk(){return ResourceBuild();}
#else
static inline bool UnitAttritionBuildOk(){return AgentVersionSupported(g_sha.c_str())!=0;}
#endif
bool UnitAttritionBindings() {
    DWORD witnessRva=A3(0x16a4eaf,0x174629d),getterRva=A3(0xc75500,0xcd21d0);
    const BYTE* witness=FileAt(witnessRva,22);
    return UnitAttritionBuildOk()&&ResearchBindings()&&witness&&
        witness[0]==0x41&&witness[1]==0xb1&&witness[2]==1&&
        ResearchCall(witnessRva,17)==getterRva&&TimeCode(witnessRva,22)&&
        NativeFunctionBytes(getterRva,16384)==0x1dce&&TimeCode(getterRva,0x1dce)&&
        TimeCode(A3(0xc77680,0xcd4350))&&TimeCode(A3(0xc779b0,0xcd4680));
}
bool UnitAttritionRead(uintptr_t unit,long long& value) {
    if(!unit||!ResearchObject(unit,A3(0x295a2b0,0x29d6d98)))return false;
    __try {
        typedef void* (__fastcall *Getter)(void*,long long*,void*,bool);
        value=-1;
        if(((Getter)(g_base+A3(0xc75500,0xcd21d0)))((void*)unit,&value,nullptr,true)!=&value)return false;
    }__except(EXCEPTION_EXECUTE_HANDLER) {return false;}
    return value>=0&&value<=100000000ll;
}
void UnitAttritionJson(FILE* file,uintptr_t unit,bool bindingsReady) {
    long long value=0;
    if(!bindingsReady||!UnitAttritionRead(unit,value)) {
        fprintf(file,",\"attrition\":{\"available\":false,\"reason\":\"NATIVE_UNIT_ATTRITION_UNAVAILABLE\"}");return;
    }
    fprintf(file,",\"attrition\":{\"available\":true,\"scale\":100000,\"native_current_ratio_raw\":%lld,\"scope\":\"original_unit_ui_current_conditions\",\"actual_loss_count_available\":false,\"loss_period_projection_available\":false}",value);
}

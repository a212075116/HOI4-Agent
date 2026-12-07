struct TacticalMovement {long long progress=0,required=0,rate=0;unsigned next=0;bool available=false;};
const char* TacticalActionLabel(unsigned code) {
    static const char* labels[]={"unknown","standing","defending","support","move","attack","strategic","naval_transfer","invasion","naval_transfer_intercepted","retreat","strategic_disabled","support_bombardment"};
    return code<13?labels[code]:"unknown";
}
bool TacticalBindings() {
    DWORD army=0;
    if(!ResearchBindings() || !ResearchType(army,".?AVCArmy@@")) return false;
    if(AgentVersionNew(g_sha.c_str()))
        return army==A1194(0x29d6d98) && ResearchFileSlot(army,27)==A1194(0xcdf490) && TimeCode(A1194(0xc54820)) &&
            TimeCode(A1194(0xc52370),1353) && TimeCode(A1194(0xc52250),281) && TimeCode(A1194(0xcdf490)) &&
            TimeCode(A1194(0xcdbe50)) && FileAt(A1194(0xc51530),51);
    return army==0x295a2b0 && ResearchFileSlot(army,27)==0xc82620 && TimeCode(0xbfed80) &&
        TimeCode(0xbfd530,358) && TimeCode(0xbfd140) && TimeCode(0xc82620) &&
        TimeCode(0xc7f140) && FileAt(0xbfc490,48);
}
bool TacticalEdge(uintptr_t unit,uintptr_t origin,uintptr_t target,TacticalMovement& out) {
    if(AgentVersionNew(g_sha.c_str())) {
        typedef void* (__fastcall *MetricNew)(void*,long long*,void*,void*,unsigned char,void*);
        typedef void* (__fastcall *RateNew)(void*,long long*,void*,void*);
        ((MetricNew)(g_base+A1194(0xc52250)))((void*)unit,&out.required,(void*)origin,(void*)target,0,nullptr);
        ((RateNew)(g_base+A1194(0xcdf490)))((void*)unit,&out.rate,(void*)origin,(void*)target);
    } else {
        typedef void* (__fastcall *Metric)(void*,long long*,void*,void*);
        ((Metric)(g_base+0xbfd140))((void*)unit,&out.required,(void*)origin,(void*)target);
        ((Metric)(g_base+0xc82620))((void*)unit,&out.rate,(void*)origin,(void*)target);
    }
    out.available=out.required>0 && out.required<=1000000000000ll && out.rate>=0 && out.rate<=1000000000000ll;
    return out.available;
}
unsigned TacticalAction(uintptr_t unit) {
    DWORD fn=AgentVersionNew(g_sha.c_str())?A1194(0xc54820):0xbfed80;
    unsigned code=((unsigned (__fastcall*)(void*))(g_base+fn))((void*)unit);
    return code>=1&&code<=12?code:0;
}
void TacticalMovementJson(FILE* file,const TacticalMovement& value) {
    if(!value.available) {fprintf(file,"{\"available\":false,\"reason\":\"NATIVE_SEGMENT_UNAVAILABLE\"}");return;}
    fprintf(file,"{\"available\":true,\"progress_raw\":\"%lld\",\"required_raw\":\"%lld\",\"nominal_rate_raw\":\"%lld\",\"rate_scope\":\"native_hourly_update_current_conditions\",\"next_province\":%u,\"route_eta_available\":false",value.progress,value.required,value.rate,value.next);
    if(value.rate>0) {
        long long remaining=value.required>value.progress?value.required-value.progress:0;
        fprintf(file,",\"nominal_segment_hours\":%lld",remaining/value.rate+(remaining%value.rate?1:0));
    } else fprintf(file,",\"nominal_segment_hours\":null,\"eta_reason\":\"ZERO_NATIVE_RATE\"");
    fputc('}',file);
}

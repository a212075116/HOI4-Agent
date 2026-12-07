#include "production_efficiency_math.h"
struct ProductionEfficiency {long long mean=0,ratio=0;bool available=false;};
bool ProductionEfficiencyRead(uintptr_t line,unsigned active,ProductionEfficiency& value) {
    uintptr_t data=0;unsigned count=0;long long entries[150]={};
    if(!AgentVersionSupported(g_sha.c_str()) ||
       !TimeCode(A3(0x1939760,0x19c4290))||!TimeCode(A3(0x1934260,0x19beda0))||
       !Read((void*)(line+0xcc),&count,4)||count>150||active>count||
       !Ptr((void*)(line+0xc0),data)||(active&&(!data||!Read((void*)data,entries,active*8))) ||
       !ProductionEfficiencyMeasure(entries,count,active,value.mean,value.ratio))return false;
    value.available=true;return true;
}
void ProductionEfficiencyJson(FILE* file,uintptr_t line,unsigned active) {
    ProductionEfficiency value;
    if(!ProductionEfficiencyRead(line,active,value)||!TimeCode(A3(0xf6eb40,0xff3030),64)) {
        fprintf(file,",\"efficiency\":{\"available\":false,\"reason\":\"ACTIVE_EFFICIENCY_UNAVAILABLE\"}");return;
    }
    long long original=0;
    ((void* (__fastcall*)(void*,long long*,int))(g_base+A3(0x1934260,0x19beda0)))((void*)line,&original,(int)active);
    if(original!=value.mean) {
        fprintf(file,",\"efficiency\":{\"available\":false,\"reason\":\"NATIVE_EFFICIENCY_MISMATCH\"}");return;
    }
    fprintf(file,",\"efficiency\":{\"available\":true,\"active_factory_count\":%u,\"scope\":\"active_factories_only\","
        "\"q15_per_percentage_point\":32768,\"ratio_scale\":100000,\"mean_percent_q15_raw\":",active);
    if(active)fprintf(file,"\"%lld\",\"ratio_raw\":%lld",value.mean,value.ratio);
    else fprintf(file,"null,\"ratio_raw\":null");
    fprintf(file,",\"inactive_history_included\":false}");
}

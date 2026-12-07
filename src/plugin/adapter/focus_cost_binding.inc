#include "focus_cost_math.h"
struct FocusCostView {long long stored=0,limit=0,daily=0,rate=0,bank=0,charge=0;bool idle=false;};
bool FocusCostBindings() {
    if(ResearchFileSlot(g_focus.definition,4)!=A3(0x2d7ac0,0x2f0480))return false;
    const DWORD functions[]={A3(0x2ceaf0,0x2e7470),A3(0x2c7460,0x2dff50),A3(0x6f2f70,0x73ab70),A3(0x55e360,0x5a5210),A3(0x6dada0,0x7228f0),A3(0xd3fd60,0xda44e0)};
    for(DWORD fn:functions) {
        DWORD bytes=NativeFunctionBytes(fn,16384);if(!bytes || !TimeCode(fn,bytes))return false;
    }
    return TimeCode(A3(0x2d7c19,0x2f05d9),31) && TimeCode(A3(0x1bcac0a,0x1c5d027),15) &&
        TimeCode(A3(0x2dae3f,0x2f37ef),134) && TimeCode(A3(0x2d4d1e,0x2ed68e),49);
}
bool FocusCosts(const FocusView& v,FocusCostView& out) {
    uintptr_t shared=0;
    if(!FocusCostBindings() || !Ptr((void*)(v.progress+0x18),shared) || shared ||
       !Read((void*)(v.progress+0x38),&out.stored,8) ||
       !Read(g_base+A3(0x3335368,0x33dff50),&out.limit,8))return false;
    ((void* (__fastcall*)(void*,long long*))(g_base+A3(0x6f2f70,0x73ab70)))((void*)v.own.owner,&out.daily);
    ((void* (__fastcall*)(void*,long long*))(g_base+A3(0x6dada0,0x7228f0)))((void*)v.own.owner,&out.rate);
    out.idle=v.current==0;
    return out.rate>=0 && out.rate<=1000000000ll &&
        FocusStartupCost(out.stored,out.limit,out.daily,&out.bank,&out.charge)!=0;
}
bool FocusDuration(const FocusView& v,uintptr_t item,long long& duration) {
    ((void* (__fastcall*)(void*,long long*,void*))(g_base+A3(0x2ceaf0,0x2e7470)))((void*)item,&duration,(void*)v.own.owner);
    return duration>=0 && duration<=1000000000ll;
}
void FocusCostJson(FILE* file,const FocusCostView& cost) {
    fprintf(file,",\"cost_observation\":{\"available\":true,\"fixed_scale\":100000,"
        "\"daily_political_power_raw\":\"%lld\",\"daily_progress_raw\":\"%lld\","
        "\"bank_limit_days_raw\":\"%lld\",\"banked_days_raw\":",cost.daily,cost.rate,cost.limit);
    if(cost.idle)fprintf(file,"\"%lld\"",cost.bank);else fprintf(file,"null");
    fprintf(file,",\"startup_available\":%s,\"expected_upfront_political_power_raw\":",cost.idle?"true":"false");
    if(cost.idle)fprintf(file,"\"%lld\"",cost.charge);else fprintf(file,"null");
    fprintf(file,",\"scope\":\"ordinary_focus_current_country_conditions\","
        "\"active_progress_is_not_bank\":true,\"calendar_eta_guaranteed\":false,"
        "\"scripted_start_and_completion_effects_included\":false}");
}

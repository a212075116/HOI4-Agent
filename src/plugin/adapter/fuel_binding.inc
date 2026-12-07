struct FuelView {long long stock=0,capacity=0,ratio=0,baseHour=0,stateHour=0,foreignGain=0,foreignCost=0,lendCost=0,oilRate=0,army=0,navy=0,air=0,gainDay=0,costDay=0,netDay=0;int oil=0;};
bool FuelNonnegative(long long value){return value>=0&&value<=100000000000ll;}
bool FuelStockValid(long long stock,long long capacity){return stock>=0&&capacity>=0&&stock<=capacity&&capacity<=9000000000000ll;}
long long FuelToQ15(long long value){return (value/100000)*32768+(value%100000)*32768/100000;}
bool FuelBindings() {
    DWORD type=0;return AgentVersionSupported(g_sha.c_str())&&ResearchBindings()&&ResearchType(type,".?AVCCountryFuelStatus@@")&&type==A3(0x298b3a8,0x2a07068)&&ResearchFileSlot(type,2)==A3(0x10f8710,0x117f710)&&
        TimeCode(A3(0x3ed580,0x40b340))&&TimeCode(A3(0x3ed530,0x40b2f0))&&TimeCode(A3(0x10f3570,0x117a3e0))&&TimeCode(A3(0x10f8710,0x117f710))&&TimeCode(A3(0x163cb0,0x16bd40))&&TimeCode(A3(0xcaed60,0xd0e130))&&
        TimeCode(A3(0x6cf0f0,0x716c40),8)&&TimeCode(A3(0x10f26a0,0x1179510))&&TimeCode(A3(0x10f25d0,0x1179440))&&TimeCode(A3(0xc4ca10,0xca9cc0))&&TimeCode(A3(0xd6eac0,0xdd4f40),14)&&TimeCode(A3(0xc867d0,0xce35e0),14)&&
        TimeCode(A3(0x10f3797,0x117a607),0x86)&&TimeCode(A3(0x10f38fb,0x117a76b),0x89);
}
bool FuelRead(FuelView& out) {
    ResearchView own;uintptr_t status=0,parent=0,resources=0,definitions=0,oil=0,units=0;unsigned count=0;
    if(!FuelBindings()||!ResearchCurrent(own)||!Ptr((void*)(own.owner+0x1580),status)||!ResearchObject(status,A3(0x298b3a8,0x2a07068))||!Ptr((void*)(status+0xe0),parent)||parent!=own.owner||
       !Read((void*)(status+8),&out.stock,8)||!Read((void*)(status+0x10),&out.capacity,8)||!FuelStockValid(out.stock,out.capacity)||
       !Read((void*)(status+0x18),&out.baseHour,8)||!Read((void*)(status+0x20),&out.stateHour,8)||!Read((void*)(status+0x28),&out.foreignGain,8)||
       !Read((void*)(status+0x30),&out.lendCost,8)||!Read((void*)(status+0x38),&out.foreignCost,8)||!Read((void*)(status+0x40),&out.oilRate,8)||
       !FuelNonnegative(out.baseHour)||!FuelNonnegative(out.stateHour)||!FuelNonnegative(out.foreignGain)||!FuelNonnegative(out.lendCost)||!FuelNonnegative(out.oilRate)||out.foreignCost< -100000000000ll||out.foreignCost>100000000000ll)return false;
    if(!Ptr((void*)(own.owner+0x11f8),resources)||!ResearchObject(resources,A3(0x295c4b0,0x29d8f00)))return false;
    definitions=(uintptr_t)((void* (__fastcall*)())(g_base+A3(0x163cb0,0x16bd40)))();if(!definitions||!Ptr((void*)(definitions+0x68),oil)||!ResearchObject(oil,A3(0x2951508,0x29ce150)))return false;
    out.oil=((int (__fastcall*)(void*,void*))(g_base+A3(0xcaed60,0xd0e130)))((void*)resources,(void*)oil);if(out.oil<0)out.oil=0;if(out.oil>1000000)return false;
    ((void* (__fastcall*)(void*,long long*))(g_base+A3(0x10f26a0,0x1179510)))((void*)status,&out.navy);
    ((void* (__fastcall*)(void*,long long*))(g_base+A3(0x10f25d0,0x1179440)))((void*)status,&out.air);
    units=(uintptr_t)((void* (__fastcall*)(void*))(g_base+A3(0x6cf0f0,0x716c40)))((void*)own.owner);
    uintptr_t items=0;if(!units||!Ptr((void*)units,items)||!Read((void*)(units+0xc),&count,4)||count>4096)return false;
    for(unsigned i=0;i<count;++i){uintptr_t unit=0;long long cost=0;DWORD army=0;if(!Ptr((void*)(items+i*8),unit)||!ResearchType(army,".?AVCArmy@@")||!ResearchObject(unit,army))return false;
        ((void* (__fastcall*)(void*,long long*))(g_base+A3(0xc867d0,0xce35e0)))((void*)unit,&cost);if(!FuelNonnegative(cost)||out.army>100000000000ll-cost)return false;out.army+=cost;}
    if(!FuelNonnegative(out.army)||!FuelNonnegative(out.navy)||!FuelNonnegative(out.air))return false;
    long long oilHour=out.oilRate*out.oil;long long gainFixed=(out.baseHour+out.stateHour+oilHour)*24;
    long long foreignCost=out.foreignCost>0?out.foreignCost:0;
    out.gainDay=FuelToQ15(gainFixed)+out.foreignGain*24;
    out.costDay=FuelToQ15(out.army+out.navy+out.air)+FuelToQ15(foreignCost)+out.lendCost;
    out.netDay=out.gainDay-out.costDay;out.ratio=out.capacity?out.stock*100000/out.capacity:0;return true;
}
void FuelJson(FILE* file) {
    FuelView v;if(!FuelRead(v)){fprintf(file,",\"fuel\":{\"available\":false,\"reason\":\"FUEL_BINDING_OR_CURRENT_COUNTRY_OR_VALUES_UNAVAILABLE\"}");return;}
    fprintf(file,",\"fuel\":{\"available\":true,\"scope\":\"current_country_original_ui_cached_budget\",\"stock_scale\":32768,\"rate_scale\":100000,\"ratio_scale\":100000,\"stock_q15_raw\":\"%lld\",\"capacity_q15_raw\":\"%lld\",\"capacity_ratio_raw\":%lld,\"daily_gain_q15_raw\":\"%lld\",\"daily_cost_q15_raw\":\"%lld\",\"daily_net_q15_raw\":\"%lld\",\"estimated_days_available\":false,\"forecast_complete\":false,\"components\":{\"base_hour_fixed_raw\":\"%lld\",\"states_hour_fixed_raw\":\"%lld\",\"available_oil\":%d,\"hour_per_oil_fixed_raw\":\"%lld\",\"lend_lease_gain_hour_q15_raw\":\"%lld\",\"lend_lease_cost_daily_q15_raw\":\"%lld\",\"foreign_cost_fixed_raw\":\"%lld\",\"army_daily_fixed_raw\":\"%lld\",\"navy_daily_fixed_raw\":\"%lld\",\"air_daily_fixed_raw\":\"%lld\"}}",v.stock,v.capacity,v.ratio,v.gainDay,v.costDay,v.netDay,v.baseHour,v.stateHour,v.oil,v.oilRate,v.foreignGain,v.lendCost,v.foreignCost,v.army,v.navy,v.air);
}
bool FuelSignature(uint64_t& hash) {
    FuelView v;bool available=FuelRead(v);hash=(hash^(available?1ull:0ull))*1099511628211ull;if(!available)return true;
    const long long values[]={v.stock,v.capacity,v.baseHour,v.stateHour,v.foreignGain,v.foreignCost,v.lendCost,v.oilRate,v.army,v.navy,v.air,v.oil};
    for(long long value:values)hash=(hash^(uint64_t)value)*1099511628211ull;return true;
}

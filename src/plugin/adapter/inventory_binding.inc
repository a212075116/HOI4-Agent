struct InventoryItem {uint64_t id=0;long long amount=0;std::string name;};
struct InventoryView {ResearchView own;std::vector<InventoryItem> rows;};
struct InventoryPlan {DWORD production=0,pool=0;bool ready=false;};
InventoryPlan g_inventory;
bool InventoryBindings(){
    if(AgentVersionNew(g_sha.c_str())) {
        if(!ResearchBindings() || !ResearchType(g_inventory.production,".?AVCProductionStatus@@") ||
           !ResearchType(g_inventory.pool,".?AVCEquipmentVariantPool@@") ||
           !ResearchType(g_production.variant,".?AVCEquipmentVariant@@"))return false;
        return g_inventory.production==A1194(0x29ed098) && g_inventory.pool==A1194(0x27c6ec8) && g_production.variant==A1194(0x29ce250) &&
            ResearchFileSlot(g_inventory.production,2)==A1194(0xee36d0) && ResearchFileSlot(g_inventory.pool,2)==A1194(0x1098c60) &&
            TimeCode(A1194(0xee36d0)) && TimeCode(A1194(0x1098c60)) && TimeCode(A1194(0xed0ce0));
    }
    if(!ProductionBindings())return false;
    if(!g_inventory.ready){if(!ResearchType(g_inventory.production,".?AVCProductionStatus@@")||!ResearchType(g_inventory.pool,".?AVCEquipmentVariantPool@@"))return false;g_inventory.ready=true;}
    return ResearchFileSlot(g_inventory.production,2)==0xe71cb0&&ResearchFileSlot(g_inventory.pool,2)==0x1012db0&&TimeCode(0xe71cb0)&&TimeCode(0x1012db0)&&TimeCode(0xe60070);
}
bool InventoryRead(InventoryView& view){
    if(!InventoryBindings()||!ResearchCurrent(view.own))return false;uintptr_t production=0,items=0;unsigned count=0;
    if(!Ptr((void*)(view.own.owner+0xf68),production)||!ResearchObject(production,g_inventory.production)||!ResearchObject(production+0x200,g_inventory.pool)||!Ptr((void*)(production+0x220),items)||!Read((void*)(production+0x22c),&count,4)||count>4096)return false;
    std::map<uint64_t,bool> seen;
    for(unsigned i=0;i<count;++i){uintptr_t variant=0;InventoryItem row;
        if(!Ptr((void*)(items+i*16),variant)||!ProductionName(variant,row.name)||!Read((void*)(variant+8),&row.id,8)||!row.id||!Read((void*)(items+i*16+8),&row.amount,8)||seen.count(row.id))return false;
        seen[row.id]=true;view.rows.push_back(row);
    }return true;
}
struct InventoryShortageRow {
    std::string archetype;
    long long stockpile=0,need=0,balance=0,dailyProduction=0,dailyBalance=0,armyNeed=0,airNeed=0,garrisonNeed=0;
};
bool InventoryShortagesBindings(){
    if(!AgentVersionNew(g_sha.c_str()))return false;
    DWORD dbType=0,eqType=0;
    return ResearchType(dbType,".?AVCEquipmentDatabase@@")&&dbType==A1194(0x29b5f40)&&
        ResearchType(eqType,".?AVCEquipmentType@@")&&eqType==A1194(0x29b5e20)&&
        TimeCode(A1194(0x717350),8)&&TimeCode(A1194(0x1407e60))&&TimeCode(A1194(0x1409630))&&
        TimeCode(A1194(0x1409810))&&TimeCode(A1194(0x1407c30))&&TimeCode(A1194(0x14076d0));
}
bool InventoryShortageCall(uintptr_t tracker,uintptr_t arch,int days,InventoryShortageRow& row){
    __try {
        typedef void* (__fastcall *Fn3)(void*,long long*,void*);
        typedef void* (__fastcall *FnNeed)(void*,long long*,int,void*,int);
        ((Fn3)(g_base+A1194(0x1409630)))((void*)tracker,&row.stockpile,(void*)arch);
        ((Fn3)(g_base+A1194(0x1409810)))((void*)tracker,&row.need,(void*)arch);
        ((Fn3)(g_base+A1194(0x1407c30)))((void*)tracker,&row.dailyProduction,(void*)arch);
        ((Fn3)(g_base+A1194(0x14076d0)))((void*)tracker,&row.dailyBalance,(void*)arch);
        ((FnNeed)(g_base+A1194(0x1407e60)))((void*)tracker,&row.armyNeed,1,(void*)arch,days);
        ((FnNeed)(g_base+A1194(0x1407e60)))((void*)tracker,&row.airNeed,2,(void*)arch,days);
        ((FnNeed)(g_base+A1194(0x1407e60)))((void*)tracker,&row.garrisonNeed,4,(void*)arch,days);
    } __except(EXCEPTION_EXECUTE_HANDLER) { return false; }
    const long long limit=1000000000000ll;
    auto ok=[&](long long v){return v>=-limit&&v<=limit;};
    if(!ok(row.stockpile)||!ok(row.need)||!ok(row.dailyProduction)||!ok(row.dailyBalance)||
       !ok(row.armyNeed)||!ok(row.airNeed)||!ok(row.garrisonNeed))return false;
    row.balance=row.stockpile-row.need;
    return true;
}
bool InventoryShortagesRead(const InventoryView& view,std::vector<InventoryShortageRow>& out,int& windowDays){
    out.clear();windowDays=30;
    if(!InventoryShortagesBindings())return false;
    uintptr_t tracker=0,eqDb=0,items=0;unsigned count=0;
    if(!Ptr((void*)(view.own.owner+0xf98),tracker)||!tracker||
       !Ptr(g_base+A1194(0x33dd300),eqDb)||!ResearchObject(eqDb,A1194(0x29b5f40))||
       !Ptr((void*)(eqDb+0x80),items)||!Read((void*)(eqDb+0x8c),&count,4)||count>1024||(count&&!items))return false;
    int days=0;if(Read(g_base+A1194(0x33df984),&days,4)&&days>=1&&days<=365)windowDays=days;
    std::set<std::string> seen;
    for(unsigned i=0;i<count;++i){
        uintptr_t arch=0;unsigned char isArch=0;NativeString text={};
        if(!Ptr((void*)(items+i*8),arch)||!arch||!ResearchObject(arch,A1194(0x29b5e20)))continue;
        if(!Read((void*)(arch+EQ_OFF(0x5b5)),&isArch,1)||!isArch)continue;
        if(!Read((void*)(arch+0x18),&text,sizeof(text))||!text.size||text.size>240||text.cap<text.size)continue;
        std::string key(text.size,'\0');
        if(!Read(NativeString_Data(&text),key.data(),text.size)||!seen.insert(key).second)continue;
        InventoryShortageRow row;row.archetype=std::move(key);
        if(!InventoryShortageCall(tracker,arch,windowDays,row))continue;
        if(row.stockpile||row.need||row.dailyProduction||row.dailyBalance||row.armyNeed||row.airNeed||row.garrisonNeed)
            out.push_back(std::move(row));
    }
    return true;
}
uint64_t InventoryHash(const InventoryView& view){uint64_t hash=1469598103934665603ull;auto add=[&](uint64_t x){hash^=x;hash*=1099511628211ull;};add(view.own.country);add(view.rows.size());for(const auto& r:view.rows){add(r.id);add((uint64_t)r.amount);}return hash;}
bool InventorySignature(uint64_t& out){InventoryView view;if(!InventoryRead(view))return false;out=InventoryHash(view);return true;}
std::string InventoryQuantity(long long raw){char text[64];uint64_t magnitude=raw<0?0ull-(uint64_t)raw:(uint64_t)raw;_snprintf_s(text,sizeof(text),_TRUNCATE,"%s%llu.%05llu",raw<0?"-":"",(unsigned long long)(magnitude/100000),(unsigned long long)(magnitude%100000));return text;}
bool InventoryJson(const char* path){InventoryView view;uint64_t after=0;if(!InventoryRead(view))return false;FILE* file=nullptr;if(fopen_s(&file,path,"wb")||!file)return false;
    fprintf(file,"{\"available\":true,\"inventory_context_version\":1,\"country_id\":%u,\"scope\":\"current_country_production_equipment_pool\",\"raw_per_equipment_unit\":100000,\"entries\":[",view.own.country);
    for(size_t i=0;i<view.rows.size()&&i<128;++i){const auto& row=view.rows[i];fprintf(file,"%s{\"equipment_id\":\"%016llx\",\"equipment\":",i?",":"",(unsigned long long)row.id);ResearchJsonString(file,row.name);fprintf(file,",\"amount_raw\":\"%lld\",\"quantity\":\"%s\"}",row.amount,InventoryQuantity(row.amount).c_str());}
    fprintf(file,"],\"entry_limit\":128,\"total_entries\":%llu,\"entries_complete\":%s,\"missing_stock_semantics\":\"zero_in_this_pool_only_when_complete\",\"special_pools_included\":false,\"shortages\":",(unsigned long long)view.rows.size(),view.rows.size()<=128?"true":"false");
    std::vector<InventoryShortageRow> shortages;int windowDays=30;
    if(InventoryShortagesRead(view,shortages,windowDays)){
        fprintf(file,"{\"available\":true,\"scope\":\"native_equipment_tracker_archetype_balances\",\"fixed_scale\":100000,\"window_days\":%d,\"entries\":[",windowDays);
        for(size_t i=0;i<shortages.size()&&i<128;++i){
            const auto& r=shortages[i];long long deficit=r.balance<0?-r.balance:0;
            fprintf(file,"%s{\"archetype\":",i?",":"");ResearchJsonString(file,r.archetype);
            fprintf(file,",\"stockpile_raw\":\"%lld\",\"need_raw\":\"%lld\",\"balance_raw\":\"%lld\",\"deficit_raw\":\"%lld\",\"daily_production_raw\":\"%lld\",\"daily_balance_raw\":\"%lld\",\"army_reinforce_need_raw\":\"%lld\",\"air_reinforce_need_raw\":\"%lld\",\"garrison_need_raw\":\"%lld\"}",
                r.stockpile,r.need,r.balance,deficit,r.dailyProduction,r.dailyBalance,r.armyNeed,r.airNeed,r.garrisonNeed);
        }
        fprintf(file,"]}");
    } else {
        fprintf(file,"{\"available\":false,\"reason\":\"DEMAND_GETTER_UNVERIFIED\"}");
    }
    fprintf(file,"}");bool ok=fclose(file)==0;return ok&&InventorySignature(after)&&after==InventoryHash(view);
}

bool TradeBindings();
#include "resource_math.h"
struct CivilianBook {unsigned total=0,construction=0,free=0,consumers[5]={};};
bool ResourceBuild() {return g_sha=="7dc947be34970da1e1c787bcddbe7f62b610ff258aebf8f06aa8b348f3a031d5";}
bool CivilianBookRead(const ConstructionView& view,CivilianBook& value) {
    const char* names[]={".?AVCConsumerGoodsConsumer@@",".?AVCSpecialProjectsConsumer@@",".?AVCLicensedProductionConsumer@@",".?AVCTradeConsumer@@",".?AVCContractPaymentConsumer@@"};
    const unsigned offsets[]={0x430,0x448,0x460,0x478,0x490};
    long long total=0;unsigned a=0,b=0,used=0,sum=0,shift=0;
    if(!AgentVersionSupported(g_sha.c_str())||!AgentProductionShift(g_sha.c_str(),&shift)||!TimeCode(A3(0x19fe790,0x1a904e0))||!Read((void*)(view.production+0x378+shift),&total,8)||total<0||total>100000000000ll||
       !Read((void*)(view.production+0x3c0+shift),&a,4)||!Read((void*)(view.production+0x3b8+shift),&b,4)||
       !Read((void*)(view.production+0x398+shift),&value.construction,4)||!Read((void*)(view.production+0x3b0+shift),&used,4)||
       a>(unsigned)(total/100000)||b>(unsigned)(total/100000)-a)return false;
    value.total=(unsigned)(total/100000)-a-b;
    for(unsigned i=0;i<5;++i){DWORD type=0;
        if(!ResearchType(type,names[i])||!ResearchObject(view.production+offsets[i]+shift,type)||
           !Read((void*)(view.production+offsets[i]+shift+0x10),&value.consumers[i],4)||value.consumers[i]>1000000)return false;
        sum+=value.consumers[i];}
    return sum==used && CivilianAllocation(value.total,value.construction,value.consumers,5,value.free);
}
void CivilianBookJson(FILE* file,const ConstructionView& view) {
    CivilianBook b;if(!CivilianBookRead(view,b)){fprintf(file,",\"factory_allocation\":{\"available\":false,\"reason\":\"CIVILIAN_ALLOCATION_UNAVAILABLE\"}");return;}
    fprintf(file,",\"factory_allocation\":{\"available\":true,\"effective_total\":%u,\"construction\":%u,\"unallocated\":%u,"
        "\"consumer_goods\":%u,\"special_projects\":%u,\"licensed_production\":%u,\"trade_imports\":%u,\"contract_payments\":%u,\"consumer_goods_modifier_breakdown_complete\":false}",
        b.total,b.construction,b.free,b.consumers[0],b.consumers[1],b.consumers[2],b.consumers[3],b.consumers[4]);
}
struct ResourceRow {unsigned token;std::string name;long long values[4]={};};
bool CountryResourcesRead(const ConstructionView& view,std::vector<ResourceRow>& rows) {
    uintptr_t resources=0;DWORD type=0,poolType=0;
    if(!AgentVersionSupported(g_sha.c_str())||!TimeCode(A3(0xbccaf0,0xc224a0))||!TimeCode(A3(0xcbe2d0,0xd1de50))||!ResearchType(type,".?AVCCountryResources@@")||
       !ResearchType(poolType,".?AVCStrategicResourcePool@@")||!Ptr((void*)(view.own.owner+0x11f8),resources)||!ResearchObject(resources,type))return false;
    const unsigned offsets[]={0x28,0x188,0x450,0x5b0};std::map<unsigned,ResourceRow> merged;
    for(unsigned column=0;column<4;++column){uintptr_t pool=resources+offsets[column],data=0;unsigned count=0;std::set<unsigned> seen;
        if(!ResearchObject(pool,poolType)||!Ptr((void*)(pool+8),data)||!Read((void*)(pool+0x14),&count,4)||count>32||(count&&!data))return false;
        for(unsigned i=0;i<count;++i){unsigned token=0;long long amount=0;std::string name;
            if(!Read((void*)(data+i*16),&amount,8)||!Read((void*)(data+i*16+8),&token,4)||!ConstructionName(token,name)||
               !seen.insert(token).second||amount<0||amount>1000000000000ll)return false;
            if(name=="none"){if(amount)return false;continue;}
            if(column==0){ResourceRow row={};row.token=token;row.name=name;merged.emplace(token,row);}
            auto found=merged.find(token);if(found==merged.end()||found->second.name!=name)return false;found->second.values[column]=amount;
        }
        if(seen.size()!=merged.size()+1)return false;
    }
    for(const auto& entry:merged)rows.push_back(entry.second);return true;
}
void CountryResourcesJson(FILE* file,const ConstructionView& view) {
    std::vector<ResourceRow> rows;if(!CountryResourcesRead(view,rows)){fprintf(file,",\"resources\":{\"available\":false,\"reason\":\"RESOURCE_POOLS_UNAVAILABLE\"}");return;}
    fprintf(file,",\"resources\":{\"available\":true,\"fixed_scale\":100000,\"scope\":\"current_country_native_pools\",\"balance_complete\":false,\"pool_semantics\":\"native_cached_totals_not_reload_stable\",\"trade_actions_available\":%s,\"entries\":[",TradeBindings()?"true":"false");
    bool first=true;for(const auto& row:rows){fprintf(file,"%s{\"type\":%u,\"name\":",first?"":",",row.token);ResearchJsonString(file,row.name);
        fprintf(file,",\"produced_raw\":\"%lld\",\"imported_raw\":\"%lld\",\"reserved_for_export_raw\":\"%lld\",\"exported_raw\":\"%lld\"}",row.values[0],row.values[1],row.values[2],row.values[3]);first=false;}
    fprintf(file,"]}");
}
struct LineResource {unsigned token;std::string name;long long supplied=0,missing=0,total=0;};
bool LineResourcesRead(uintptr_t line,std::vector<LineResource>& rows,long long& penalty) {
    DWORD type=0,nullType=0;uintptr_t data=0;unsigned count=0;
    if(!AgentVersionSupported(g_sha.c_str())||!TimeCode(A3(0x193a460,0x19c4f90))||!ResearchType(type,".?AVCStrategicResource@@")||!ResearchType(nullType,".?AV?$TNullObject@VCStrategicResource@@V1@@@")||
       !Ptr((void*)(line+0x58),data)||!Read((void*)(line+0x64),&count,4)||count>32||(count&&!data)||
       !Read((void*)(line+0xd8),&penalty,8)||penalty>0||penalty < -1000000000ll)return false;
    std::set<unsigned> seen;
    for(unsigned i=0;i<count;++i){uintptr_t resource=0;LineResource row={};
        if(!Ptr((void*)(data+i*32+8),resource)||!Read((void*)(data+i*32+0x10),&row.supplied,8)||!Read((void*)(data+i*32+0x18),&row.missing,8)||
           !ResourceRequirement(row.supplied,row.missing,row.total))return false;
        if(ResearchObject(resource,nullType)){if(row.total)return false;continue;}
        if(!ResearchObject(resource,type)||!Read((void*)(resource+8),&row.token,4)||!ConstructionName(row.token,row.name)||!seen.insert(row.token).second)return false;
        rows.push_back(row);
    }
    return true;
}
void LineResourcesJson(FILE* file,uintptr_t line) {
    std::vector<LineResource> rows;long long penalty=0;
    if(!LineResourcesRead(line,rows,penalty)){fprintf(file,",\"resource_allocation\":{\"available\":false,\"reason\":\"LINE_RESOURCES_UNAVAILABLE\"}");return;}
    fprintf(file,",\"resource_allocation\":{\"available\":true,\"fixed_scale\":100000,\"output_factor_adjustment_raw\":%lld,\"entries\":[",penalty);
    bool first=true;for(const auto& row:rows){fprintf(file,"%s{\"type\":%u,\"name\":",first?"":",",row.token);ResearchJsonString(file,row.name);
        fprintf(file,",\"supplied_raw\":\"%lld\",\"shortfall_raw\":\"%lld\",\"required_raw\":\"%lld\"}",row.supplied,row.missing,row.total);first=false;}
    fprintf(file,"]}");
}

#include "unit_logistics_math.h"
#include "unit_attrition_binding.inc"
#include "unit_supply_breakdown.inc"
struct UnitEquipmentRequirement {uintptr_t type=0;std::string name;long long need=0,have=0;};
struct UnitLogisticsView {uint64_t templateId=0;bool changing=false;uintptr_t variants=0;unsigned count=0;long long current=0,accumulator=0,maximum=0,status=0;int divisor=0;std::vector<UnitEquipmentRequirement> requirements;};
bool UnitLogisticsBindings() {
    if(AgentVersionNew(g_sha.c_str())) {
        DWORD pool=0,definition=0,archetype=0;const BYTE prefix[]={0x48,0x63,0x05};const BYTE* code=FileAt(A1194(0xce4cd0)+0x19,7);int displacement=0;
        if(!code||memcmp(code,prefix,sizeof(prefix)))return false;memcpy(&displacement,code+3,4);
        return ResearchBindings()&&ProductionBindings()&&ResearchType(pool,".?AVCEquipmentVariantPool@@")&&pool==A1194(0x27c6ec8)&&
            ResearchType(definition,".?AVCReferencedDivisionTemplate@@")&&definition==A1194(0x29cc350)&&
            ResearchType(archetype,".?AVCEquipmentArcheTypePool@@")&&archetype==A1194(0x2807538)&&
            TimeCode(A1194(0xceb320))&&TimeCode(A1194(0xccaca0))&&TimeCode(A1194(0x1094900))&&TimeCode(A1194(0xce4cd0),136)&&TimeCode(A1194(0xced2e0))&&
            TimeCode(A1194(0x748a06),5)&&ResearchCall(A1194(0x748750),0x2b6)==A1194(0x1094900)&&
            TimeCode(A1194(0xce5246),5)&&ResearchCall(A1194(0xce4fc0),0x286)==A1194(0xce4cd0)&&
            (long long)(A1194(0xce4cd0)+0x20)+displacement==A1194(0x33e3678);
    }
    return ResourceBuild()&&ResearchBindings()&&TimeCode(0xc8e550)&&TimeCode(0xc6df60)&&TimeCode(0x100ea70)&&TimeCode(0xc87ec0,136)&&TimeCode(0xc90550);
}
// Validate the sorted cached archetype pool before calling the native aggregate getter.
bool UnitLogisticsNewAggregate(uintptr_t pool,uintptr_t type,DWORD typeTable,long long& amount){
    uintptr_t parent=0,items=0;unsigned wanted=0,count=0,capacity=0,previous=0;bool first=true;amount=0;
    if(!ProductionTypeChainSafe(type)||!Ptr((void*)(type+EQ_OFF(0x538)),parent)||!ResearchObject(parent,typeTable)||!Read((void*)(parent+EQ_OFF(0x478)),&wanted,4)||
       !Ptr((void*)(pool+8),items)||!Read((void*)(pool+0x10),&capacity,4)||!Read((void*)(pool+0x14),&count,4)||count>256||capacity>4096||count>capacity||(count&&!items))return false;
    for(unsigned i=0;i<count;++i){uintptr_t rowType=0;unsigned key=0;long long value=0;
        if(!Ptr((void*)(items+i*24),rowType)||!ResearchObject(rowType,typeTable)||!Read((void*)(rowType+EQ_OFF(0x478)),&key,4)||
           !Read((void*)(items+i*24+16),&value,8)||value<0||value>1000000000000ll||(!first&&key<=previous))return false;
        first=false;previous=key;if(key==wanted)amount=value;
    }return true;
}
bool UnitLogisticsRead(const MilitaryView& own,uintptr_t unit,UnitLogisticsView& out,bool names) {
    DWORD equipmentType=0;if(!ResearchType(equipmentType,".?AVCEquipmentType@@"))return false;
    bool updated=AgentVersionNew(g_sha.c_str());DWORD poolType=updated?A1194(0x27c6ec8):0x2749270,templateType=updated?A1194(0x29cc350):0x294f5b0,archetypeType=updated?A1194(0x2807538):0x2789c30;
    DWORD aggregateRva=updated?A1194(0x1094900):0x100ea70,statusRva=updated?A1194(0xce4cd0):0xc87ec0,divisorRva=updated?A1194(0x33e3678):0x3331604;
    uintptr_t item=0,old=0,pool=unit+0x348,requirements=0;unsigned country=0,n=0;
    if(!ResearchObject(pool,poolType)||!Ptr((void*)(unit+0x3b8),item)||!ResearchObject(item,templateType)||
       !Read((void*)(item+0x1ec),&country,4)||country!=own.own.country||!Read((void*)(item+8),&out.templateId,8)||!out.templateId||
       !Ptr((void*)(unit+0x3c0),old)||!ResearchObject(item+0x120,archetypeType)||!Ptr((void*)(item+0x128),requirements)||!Read((void*)(item+0x134),&n,4)||n>256||
       !Ptr((void*)(pool+0x20),out.variants)||!Read((void*)(pool+0x2c),&out.count,4)||out.count>256)return false;
    if(updated){unsigned reqCapacity=0,variantCapacity=0;
        if(!Read((void*)(item+0x130),&reqCapacity,4)||reqCapacity>4096||n>reqCapacity||(n&&!requirements)||
           !Read((void*)(pool+0x28),&variantCapacity,4)||variantCapacity>4096||out.count>variantCapacity||(out.count&&!out.variants))return false;}
    out.changing=old!=0;
    struct PoolRow{unsigned key;long long value;} poolRows[256];unsigned poolCount=0;
    if(updated && n>1) {
        uintptr_t poolItems=0;unsigned poolCap=0,prevKey=0;bool firstRow=true;
        if(!Ptr((void*)(pool+8),poolItems)||!Read((void*)(pool+0x10),&poolCap,4)||!Read((void*)(pool+0x14),&poolCount,4)||poolCount>256||poolCap>4096||poolCount>poolCap||(poolCount&&!poolItems))return false;
        for(unsigned j=0;j<poolCount;++j) {uintptr_t rowType=0;unsigned key=0;long long value=0;
            if(!Ptr((void*)(poolItems+j*24),rowType)||!ResearchObject(rowType,equipmentType)||!Read((void*)(rowType+EQ_OFF(0x478)),&key,4)||
               !Read((void*)(poolItems+j*24+16),&value,8)||value<0||value>1000000000000ll||(!firstRow&&key<=prevKey))return false;
            firstRow=false;prevKey=key;poolRows[j]={key,value};
        }
    }
    for(unsigned i=0;i<n;++i){UnitEquipmentRequirement row;NativeString text={};
        if(!Ptr((void*)(requirements+i*16),row.type)||!ResearchObject(row.type,equipmentType)||!Read((void*)(requirements+i*16+8),&row.need,8)||row.need<0||row.need>1000000000000ll)return false;
        long long reference=0;
        if(updated) {
            if(n==1) {if(!UnitLogisticsNewAggregate(pool,row.type,equipmentType,reference))return false;}
            else {
                uintptr_t parent=0;unsigned wanted=0;
                if(!ProductionTypeChainSafe(row.type)||!Ptr((void*)(row.type+EQ_OFF(0x538)),parent)||!ResearchObject(parent,equipmentType)||!Read((void*)(parent+EQ_OFF(0x478)),&wanted,4))return false;
                unsigned lo=0,hi=poolCount;
                while(lo<hi){unsigned mid=lo+(hi-lo)/2;if(poolRows[mid].key<wanted)lo=mid+1;else if(poolRows[mid].key>wanted)hi=mid;else{reference=poolRows[mid].value;break;}}
            }
        }
        void* returned=((void* (__fastcall*)(void*,long long*,void*))(g_base+aggregateRva))((void*)pool,&row.have,(void*)row.type);
        if((updated&&(returned!=&row.have||row.have!=reference))||row.have<0||row.have>1000000000000ll)return false;
        if(names){if(!Read((void*)(row.type+0x18),&text,sizeof(text))||text.size>240||text.cap<text.size)return false;row.name.resize(text.size);if(text.size&&!Read(NativeString_Data(&text),row.name.data(),text.size))return false;}
        out.requirements.push_back(row);
    }
    if(!Read((void*)(unit+0x40),&out.current,8)||!Read((void*)(unit+0x610),&out.accumulator,8)||!Read((void*)(unit+0x600),&out.maximum,8)||
       !Read(g_base+divisorRva,&out.divisor,4)||out.divisor<1||out.divisor>100000||out.current<0||out.current>1000000000000ll||out.accumulator<0||out.accumulator>1000000000000ll||out.maximum<0||out.maximum>1000000000000ll)return false;
    void* returned=((void* (__fastcall*)(void*,long long*))(g_base+statusRva))((void*)unit,&out.status);
    if(updated&&returned!=&out.status)return false;
    return out.status==UnitSupplyStatus(out.maximum,out.current,out.accumulator,out.divisor);
}
void UnitLogisticsJson(FILE* file,const MilitaryView& own,const MilitaryUnit& row,bool bindingsReady,bool attritionReady) {
    uintptr_t unit=MilitaryUnitAddress(own,row.id);UnitLogisticsView x;std::string variants;
    if(!bindingsReady||!unit||!UnitLogisticsRead(own,unit,x,true)||!TrainingEquipmentJson(nullptr,unit+0x348,false,0,&variants)) {
        fprintf(file,",\"logistics\":{\"available\":false,\"reason\":\"OWN_UNIT_LOGISTICS_UNAVAILABLE\"}");return;
    }
    fprintf(file,",\"logistics\":{\"available\":true,\"scope\":\"own_unit_full_template_and_native_supply_status\",\"equipment\":{\"scale\":100000,\"template_id\":\"%016llx\",\"template_change_in_progress\":%s,\"variants\":%s,\"full_template_requirements\":[",x.templateId,x.changing?"true":"false",variants.c_str());
    long long minimum=100000;
    for(size_t i=0;i<x.requirements.size();++i){const auto& item=x.requirements[i];long long ratio=UnitEquipmentFill(item.need,item.have);if(ratio<minimum)minimum=ratio;
        fprintf(file,"%s{\"equipment\":",i?",":"");ResearchJsonString(file,item.name);fprintf(file,",\"required_raw\":\"%lld\",\"equipped_raw\":\"%lld\",\"shortfall_raw\":\"%lld\",\"surplus_raw\":\"%lld\",\"fulfillment_ratio_raw\":%lld}",item.need,item.have,UnitEquipmentShortfall(item.need,item.have),UnitEquipmentShortfall(item.have,item.need),ratio);}
    fprintf(file,"],\"minimum_fulfillment_ratio_raw\":%lld,\"reinforcement_eta_available\":false,\"cumulative_losses_available\":false},\"supply\":{\"scale\":100000,\"native_status_ratio_raw\":%lld,\"has_supply_requirement\":%s,\"native_current_factor_raw\":\"%lld\",\"native_ratio_accumulator_raw\":\"%lld\",\"native_max_supply_raw\":\"%lld\",\"native_average_divisor\":%d,\"scope\":\"original_unit_ui_status_including_native_history\",\"network_complete\":false}",minimum,x.status,x.maximum>0?"true":"false",x.current,x.accumulator,x.maximum,x.divisor);
    UnitSupplyBreakdownJson(file,own,unit,UnitSupplyBreakdownBindings());
    UnitAttritionJson(file,unit,attritionReady);fputc('}',file);
}
bool UnitLogisticsSignature(const MilitaryView& own,uint64_t& hash) {
    if(!UnitLogisticsBindings())return false;
    const bool attritionReady=UnitAttritionBindings(),supplyBreakdownReady=UnitSupplyBreakdownBindings();
    for(const auto& u:own.units){uintptr_t unit=MilitaryUnitAddress(own,u.id);UnitLogisticsView x;
        if(!unit||!UnitLogisticsRead(own,unit,x,false)){if(!AgentVersionNew(g_sha.c_str()))return false;hash=(hash^u.id^0x554e4156ull)*1099511628211ull;continue;}
        if(AgentVersionNew(g_sha.c_str()))hash=(hash^u.id^0x4c4f4749ull)*1099511628211ull;
        if(!UnitSupplyBreakdownSignature(own,unit,hash,supplyBreakdownReady))return false;
        long long attrition=0;bool attritionAvailable=attritionReady&&UnitAttritionRead(unit,attrition);
        hash=(hash^(attritionAvailable?1ull:0ull)^(attritionAvailable?(uint64_t)attrition:0ull))*1099511628211ull;
        hash=(hash^x.templateId^(uint64_t)x.current^(uint64_t)x.accumulator^(uint64_t)x.maximum^(unsigned)x.divisor^x.count^(x.changing?1ull:0ull))*1099511628211ull;
        for(const auto& item:x.requirements)hash=(hash^(uint64_t)item.need^(uint64_t)item.have^item.type)*1099511628211ull;
        for(unsigned j=0;j<x.count;++j){uintptr_t variant=0;uint64_t id=0,amount=0;if(!Ptr((void*)(x.variants+j*16),variant)||!Read((void*)(variant+8),&id,8)||!Read((void*)(x.variants+j*16+8),&amount,8))return false;hash=(hash^id^amount)*1099511628211ull;}
    }return true;
}

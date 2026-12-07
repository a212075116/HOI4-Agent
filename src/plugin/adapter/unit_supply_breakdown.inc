// Original own-unit supply-consumer tooltip inputs, not network predictions.
struct UnitSupplyContribution {unsigned province=0;long long before=0,received=0;};
struct UnitSupplyBreakdown {long long needed=0,received=0,local=0,air=0,nodeBefore=0,nodeReceived=0;std::vector<UnitSupplyContribution> sources;};
bool UnitSupplyAmountValid(long long value){return value>=0&&value<=1000000000000ll;}
bool UnitSupplyArrayValid(int count,int cap){return count>=0&&count<=256&&cap>=count&&cap<=4096;}
bool UnitSupplyAdd(long long& total,long long value){if(!UnitSupplyAmountValid(value)||!UnitSupplyAmountValid(total)||value>1000000000000ll-total)return false;total+=value;return true;}
bool UnitSupplyBreakdownBindings(){
    return SupplyNodesBindings()&&TimeCode(A3(0x1a0b720,0x1a9e410),0x34)&&TimeCode(A3(0x1a0b760,0x1a9e450),0x34)&&TimeCode(A3(0x162f2c0,0x16ce700),AgentVersionNew(g_sha.c_str())?0xcd:0x200)&&
        TimeCode(A3(0x1630fb0,0x16d03d0),0xbe)&&ResearchCall(A3(0x1630fb0,0x16d03d0),0x71)==A3(0x162f2c0,0x16ce700)&&ResearchCall(A3(0x1630fb0,0x16d03d0),0x7e)==A3(0x162fb40,0x16cef80)&&
        ResearchCall(A3(0x162f2c0,0x16ce700),0x2d)==A3(0x1a0b760,0x1a9e450)&&ResearchCall(A3(0x162f2c0,0x16ce700),0x41)==A3(0x1a0b720,0x1a9e410);
}
bool UnitSupplyBreakdownRead(const MilitaryView& own,uintptr_t unit,UnitSupplyBreakdown& out){
    uintptr_t consumer=unit+0x10,items=0;int count=0,cap=0;
    if(!ResearchObject(consumer,A3(0x295a490,0x29d6f78))||!Read((void*)(consumer+0x28),&out.needed,8)||!Read((void*)(consumer+0x40),&out.received,8)||
       !Read((void*)(consumer+0x68),&out.local,8)||!Read((void*)(consumer+0x48),&out.air,8)||!UnitSupplyAmountValid(out.needed)||
       !UnitSupplyAmountValid(out.received)||!UnitSupplyAmountValid(out.local)||!UnitSupplyAmountValid(out.air)||
       !Ptr((void*)(consumer+0x50),items)||!Read((void*)(consumer+0x5c),&count,4)||!Read((void*)(consumer+0x58),&cap,4)||!UnitSupplyArrayValid(count,cap)||(count&&!items))return false;
    for(int i=0;i<count;++i){uintptr_t at=items+(size_t)i*0x30;UnitSupplyContribution row;uintptr_t province=0;unsigned controller=0;
        // The original accumulator groups contributions by +28 provider province.
        if(!Read((void*)(at+0x28),&row.province,4)||!row.province||row.province>100000||!Read((void*)(at+0x10),&row.before,8)||
           !Read((void*)(at+0x18),&row.received,8)||!UnitSupplyAdd(out.nodeBefore,row.before)||!UnitSupplyAdd(out.nodeReceived,row.received)||
           !NeighborProvince(own,row.province,province)||!Read((void*)(province+0x188),&controller,4)||controller!=own.own.country)return false;
        out.sources.push_back(row);
    }
    long long before=0,received=0;
    if(((void* (__fastcall*)(void*,long long*))(g_base+A3(0x1a0b720,0x1a9e410)))((void*)consumer,&before)!=&before||
       ((void* (__fastcall*)(void*,long long*))(g_base+A3(0x1a0b760,0x1a9e450)))((void*)consumer,&received)!=&received)return false;
    return before==out.nodeBefore&&received==out.nodeReceived;
}
void UnitSupplyBreakdownJson(FILE* f,const MilitaryView& own,uintptr_t unit,bool ready){
    UnitSupplyBreakdown x;if(!ready||!UnitSupplyBreakdownRead(own,unit,x)){fprintf(f,",\"supply_breakdown\":{\"available\":false,\"reason\":\"OWN_CONSUMER_BINDING_OR_SOURCE_VISIBILITY_UNAVAILABLE\"}");return;}
    fprintf(f,",\"supply_breakdown\":{\"available\":true,\"scope\":\"original_own_unit_consumer_ui_inputs_own_controlled_sources\",\"scale\":100000,\"needed_raw\":\"%lld\",\"received_raw\":\"%lld\",\"from_state_raw\":\"%lld\",\"from_nodes_raw\":\"%lld\",\"node_before_flow_raw\":\"%lld\",\"from_air_drops_raw\":\"%lld\",\"node_contributions\":[",x.needed,x.received,x.local,x.nodeReceived,x.nodeBefore,x.air);
    for(size_t i=0;i<x.sources.size();++i){const auto& row=x.sources[i];fprintf(f,"%s{\"province\":%u,\"before_flow_raw\":\"%lld\",\"received_raw\":\"%lld\",\"public_context\":",i?",":"",row.province,row.before,row.received);PublicProvinceJson(f,own,row.province);fprintf(f,"}");}
    fprintf(f,"],\"route_bottlenecks_available\":false,\"network_complete\":false,\"amounts_are_original_ui_current_inputs_not_cumulative_deliveries\":true}");
}
bool UnitSupplyBreakdownSignature(const MilitaryView& own,uintptr_t unit,uint64_t& hash,bool ready){
    UnitSupplyBreakdown x;bool ok=ready&&UnitSupplyBreakdownRead(own,unit,x);hash=(hash^(ok?0x53555050ull:0x554e4156ull))*1099511628211ull;if(!ok)return true;
    for(long long n: {x.needed,x.received,x.local,x.air,x.nodeBefore,x.nodeReceived})hash=(hash^(uint64_t)n)*1099511628211ull;
    for(const auto& row:x.sources)hash=(hash^row.province^(uint64_t)row.before^(uint64_t)row.received)*1099511628211ull;return true;
}

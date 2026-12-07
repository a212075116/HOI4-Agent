// Player supply-map node catalog only; never treat all allocation records as hubs.
struct SupplyMapNode {unsigned province=0,kind=0,motor=255;int index=0;unsigned char capital=0;long long capitalSupply=0,connection=0;};
bool SupplyNodeHeaderValid(int count,int cap,int keys,int keyCap){return count>=0&&count<=8192&&cap>=count&&cap<=16384&&keys>=0&&keys<=8192&&keyCap>=keys&&keyCap<=16384;}
bool SupplyNodeKeyValid(unsigned province,int index,int count,unsigned previous){return province&&province<=100000&&index>=0&&index<count&&province>previous;}
const char* SupplyMotorActionsJson(bool ready){return ready?"\"supply.set_motorization\"":"";}
bool SupplyMotorBindings();
bool SupplyMotorLevel(const MilitaryView& view,uintptr_t row,unsigned& level){
    uintptr_t items=0,indices=0;int count=0,cap=0,index=-1;level=255;
    if(!Ptr((void*)(row+0x60),items)||!Read((void*)(row+0x6c),&count,4)||!Read((void*)(row+0x68),&cap,4)||
       count<0||count>4096||cap<count||cap>8192||(count&&!items)||!Ptr((void*)(view.own.state+0x340),indices)||!Read((void*)(indices+view.own.country*4),&index,4)||index<0||index>4096)return false;
    bool found=false;for(int i=0;i<count;++i){int owner=-1;unsigned char value=255;
        if(!Read((void*)(items+i*8),&owner,4)||!Read((void*)(items+i*8+4),&value,1)||owner<0||owner>4096||value>2)return false;
        if(owner==index){if(found)return false;found=true;level=value;}}
    return true;
}
bool SupplyNodesBindings(){
    DWORD type=0;return NeighborBindings()&&PublicProvinceFactsBindings()&&ResearchType(type,".?AVCCountrySupplySystem@@")&&type==A3(0x29a2b08,0x2a1ec78)&&
        TimeCode(A3(0x6ee6e0,0x7362c0),0x131)&&TimeCode(A3(0x14e2af0,0x157d530),AgentVersionNew(g_sha.c_str())?0x22:0x3b5)&&TimeCode(A3(0x1636c20,0x16d6050),AgentVersionNew(g_sha.c_str())?0x2cf8:0x2d5a)&&
        ResearchCall(A3(0x1636c20,0x16d6050),0x1b4)==A3(0x6ee6e0,0x7362c0);
}
bool SupplyNodesRead(const MilitaryView& view,std::vector<SupplyMapNode>& out){
    if(!SupplyNodesBindings())return false;
    uintptr_t country=(uintptr_t)((void* (__fastcall*)(void*))(g_base+A3(0x6ee6e0,0x7362c0)))((void*)view.own.owner),graph=0,items=0;int count=0,cap=0;
    if(!ResearchObject(country,A3(0x29a2b08,0x2a1ec78))||!Ptr((void*)(country+0x80),graph)||!graph||!Ptr((void*)(graph+0xb8),items)||
       !Read((void*)(graph+0xc4),&count,4)||!Read((void*)(graph+0xc0),&cap,4)||!SupplyNodeHeaderValid(count,cap,0,0))return false;
    for(unsigned offset: {0x2c0u,0x2d8u}){
        uintptr_t keys=0;int n=0,keyCap=0;unsigned previous=0;
        if(!Ptr((void*)(graph+offset),keys)||!Read((void*)(graph+offset+12),&n,4)||!Read((void*)(graph+offset+8),&keyCap,4)||!SupplyNodeHeaderValid(count,cap,n,keyCap)||(n&&!keys))return false;
        for(int i=0;i<n;++i){SupplyMapNode row;unsigned check=0;
            if(!Read((void*)(keys+i*8),&row.province,4)||!Read((void*)(keys+i*8+4),&row.index,4)||!SupplyNodeKeyValid(row.province,row.index,count,previous))return false;previous=row.province;
            uintptr_t object=items+(size_t)row.index*0xe8,province=0;
            if(!Read((void*)(object+4),&check,4)||check!=row.province||!NeighborProvince(view,row.province,province))return false;
            unsigned controller=0;if(!Read((void*)(province+0x188),&controller,4))return false;
            if(controller!=view.own.country)continue; // No enemy node values, path or unit reads.
            if(!Read((void*)(object+8),&row.kind,4)||!SupplyMotorLevel(view,object,row.motor)||!Read((void*)(object+0xc),&row.capital,1)||row.capital>1||!Read((void*)(object+0x38),&row.capitalSupply,8)||
               !Read((void*)(object+0x98),&row.connection,8)||row.capitalSupply<0||row.capitalSupply>1000000000000ll||row.connection< -100000||row.connection>1000000000000ll)return false;
            for(const auto& prior:out)if(prior.province==row.province||prior.index==row.index)return false;
            out.push_back(row);
        }
    }
    return true;
}
bool SupplyNodesSignature(const MilitaryView& view,uint64_t& hash){
    std::vector<SupplyMapNode> rows;if(!SupplyNodesRead(view,rows))return false;
    hash=(hash^rows.size())*1099511628211ull;
    for(const auto& row:rows)hash=(hash^row.province^(unsigned)row.index^row.capital^row.kind^row.motor^(uint64_t)row.capitalSupply^(uint64_t)row.connection)*1099511628211ull;
    return true;
}
void SupplyNodesJson(FILE* f,const MilitaryView& view){
    std::vector<SupplyMapNode> rows;if(!SupplyNodesRead(view,rows)){fprintf(f,",\"supply_nodes\":{\"available\":false,\"reason\":\"ORIGINAL_SUPPLY_MAP_NODE_BINDING_OR_DATA_UNAVAILABLE\"}");return;}
    bool motorReady=SupplyMotorBindings();
    fprintf(f,",\"supply_nodes\":{\"available\":true,\"complete\":true,\"scope\":\"original_player_supply_map_own_controlled_indexed_nodes\",\"enemy_node_values_read\":false,\"network_complete\":false,\"railway_bottlenecks_available\":false,\"motorization_projection_available\":false,\"scale\":100000,\"nodes\":[");
    for(size_t i=0;i<rows.size();++i){const auto& row=rows[i];fprintf(f,"%s{\"province\":%u,\"capital\":%s,\"original_ui_capital_supply_raw\":\"%lld\",\"original_ui_disconnected\":%s,\"public_context\":",i?",":"",row.province,row.capital?"true":"false",row.capitalSupply,!row.capital&&row.connection<=0?"true":"false");PublicProvinceJson(f,view,row.province);fprintf(f,",\"motorization_level\":%u,\"can_set_motorization\":%s}",row.motor,(row.kind==2||row.kind==3)&&row.motor<=2&&motorReady?"true":"false");}
    fprintf(f,"],\"capability_catalog_version\":1,\"supported_actions\":[%s],\"motorization_settings_available\":%s}",SupplyMotorActionsJson(motorReady),motorReady?"true":"false");
}

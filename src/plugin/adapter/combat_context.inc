// Only standard land combats referenced by current own controlled divisions.
// UI-equivalent text, not a synthetic win probability or an enemy-army scan.
struct CombatContextRow {uintptr_t object=0,provinceObject=0,terrain=0;uint64_t id=0;unsigned province=0,side=0;std::vector<uint64_t> own;};
bool CombatContextBindings(){
    DWORD type=0,side=0,terrain=0;
    if(AgentVersionNew(g_sha.c_str()))return CancelBindings()&&NeighborBindings()&&
        ResearchType(type,".?AVCLandCombat@@")&&type==A1194(0x2a237b8)&&ResearchFileSlot(type,25)==A1194(0x147db50)&&
        ResearchType(side,".?AVCLandCombatant@@")&&side==A1194(0x2a236a0)&&ResearchFileSlot(side,13)==A1194(0x1347960)&&
        ResearchType(terrain,".?AVCTerrainType@@")&&terrain==A1194(0x2a3b470)&&
        FrontlineCode(A1194(0x147dc00))&&FrontlineCode(A1194(0x133a1c0))&&FrontlineCode(A1194(0x1347960),0x100)&&
        FrontlineCode(A1194(0x66a550))&&FrontlineCode(A1194(0xb58b60),0x66)&&FrontlineCode(A1194(0xc085f0))&&
        FrontlineCode(A1194(0x2284870))&&FrontlineCode(A1194(0x120530),0x60)&&TimeCode(A1194(0x222f060),5)&&TimeCode(A1194(0x25a0218),5)&&
        ResearchCall(A1194(0x147dc00),0xc0)==A1194(0xb58b60)&&ResearchCall(A1194(0x147dc00),0xd4)==A1194(0xb58b60)&&
        ResearchCall(A1194(0x147dc00),0xee)==A1194(0xb58b60)&&ResearchCall(A1194(0x147dc00),0x102)==A1194(0xb58b60)&&
        ResearchCall(A1194(0xb58b60),0x33)==A1194(0xc085f0)&&ResearchCall(A1194(0x120530),0x3a)==A1194(0x25a0218)&&
        ResearchCall(A1194(0x16700e0),AgentVersion1202(g_sha.c_str())?0xbf8u:0xbd1u)==A1194(0x147dc00)&&ResearchCall(A1194(0x16700e0),AgentVersion1202(g_sha.c_str())?0xc11u:0xbeAu)==A1194(0x120530)&&FrontlineCode(A1194(0x16700e0));
    return g_sha=="7dc947be34970da1e1c787bcddbe7f62b610ff258aebf8f06aa8b348f3a031d5"&&CancelBindings()&&
        ResearchType(type,".?AVCLandCombat@@")&&type==0x29a83d8&&ResearchFileSlot(type,25)==0x13e1e10&&
        ResearchType(side,".?AVCLandCombatant@@")&&side==0x29a82c0&&ResearchType(terrain,".?AVCTerrainType@@")&&terrain==0x29c0ea0&&
        FrontlineCode(0x13e1ec0)&&FrontlineCode(0x13e05f0)&&FrontlineCode(0x12aa3d0)&&TimeCode(0xce7410,5)&&FrontlineCode(0x623700)&&FrontlineCode(0xb05d30)&&
        ResearchCall(0x15d3f60,0xbd1)==0x13e1ec0&&FrontlineCode(0x15d3f60);
}
bool CombatContextLimits(unsigned count,unsigned capacity){return count<=128&&count<=capacity;}
// Native side country sets are bounded linked lists; reject corruption before calling engine getters.
bool CombatContextListSafe(uintptr_t list){
    uintptr_t node=0,next=0;unsigned value=0;std::set<uintptr_t> seen;
    if(!Ptr((void*)list,node))return false;
    while(node){
        if(seen.size()>=2048||!seen.insert(node).second||!Read((void*)node,&value,4)||!Ptr((void*)(node+0x10),next))return false;
        node=next;
    }
    return true;
}
bool CombatContextSides(uintptr_t combat,uintptr_t& attacker,uintptr_t& defender){
    uintptr_t back=0;unsigned char flag=0;
    if(!Ptr((void*)(combat+0x28),attacker)||!Ptr((void*)(combat+0x30),defender)||attacker==defender)return false;
    bool updated=AgentVersionNew(g_sha.c_str());DWORD sideType=updated?A1194(0x2a236a0):0x29a82c0;
    for(unsigned i=0;i<2;++i){uintptr_t side=i?defender:attacker;if(!ResearchObject(side,sideType)||!Ptr((void*)(side+0x18),back)||back!=combat||!Read((void*)(side+0xd8),&flag,1)||flag!=(i?0:1))return false;
        if(updated&&(!CombatContextListSafe(side+0x38)||!CombatContextListSafe(side+0x50)))return false;}
    return true;
}
bool CombatContextCountry(uintptr_t side,unsigned country){
    DWORD containsRva=AgentVersionNew(g_sha.c_str())?A1194(0xb58b60):0xb05d30;
    const auto contains=(unsigned char (__fastcall*)(void*,const unsigned*))(g_base+containsRva);
    return contains((void*)(side+0x38),&country)!=0||contains((void*)(side+0x50),&country)!=0;
}
bool CombatContextRead(const MilitaryView& view,std::vector<CombatContextRow>& out){
    if(!CombatContextBindings())return false;std::map<uintptr_t,CombatContextRow> rows;std::set<uint64_t> ids;
    bool updated=AgentVersionNew(g_sha.c_str());DWORD landType=updated?A1194(0x2a237b8):0x29a83d8,terrainType=updated?A1194(0x2a3b470):0x29c0ea0;
    DWORD resolver=updated?A1194(0x2284870):0x221f310;
    for(const auto& own:view.units){
        uintptr_t unit=MilitaryUnitAddress(view,own.id),items=0;unsigned count=0,capacity=0;
        if(!unit||!Ptr((void*)(unit+0x1a8),items)||!Read((void*)(unit+0x1b0),&capacity,4)||!Read((void*)(unit+0x1b4),&count,4)||!CombatContextLimits(count,capacity)||(count&&!items))return false;
        for(unsigned i=0;i<count;++i){
            uintptr_t combat=0;if(!Ptr((void*)(items+i*8),combat)||!ResearchObject(combat,landType))return false;
            if(!rows.count(combat)){
                if(rows.size()>=256)return false;CombatContextRow row;row.object=combat;uintptr_t attacker=0,defender=0,geometry=0,checked=0;
                if(!Read((void*)(combat+0x18),&row.id,8)||!row.id||!ids.insert(row.id).second||
                   (uintptr_t)((void* (__fastcall*)(const uint64_t*))(g_base+resolver))(&row.id)!=combat+0x10||
                   !CombatContextSides(combat,attacker,defender)||!Ptr((void*)(combat+0x38),row.provinceObject)||!Read((void*)(row.provinceObject+0xa4),&row.province,4)||!NeighborProvince(view,row.province,checked)||checked!=row.provinceObject||
                   !Ptr((void*)(row.provinceObject+0xb8),geometry)||!geometry||!Ptr((void*)(geometry+0xa8),row.terrain)||!ResearchObject(row.terrain,terrainType))return false;
                bool a=CombatContextCountry(attacker,view.own.country),d=CombatContextCountry(defender,view.own.country);row.side=a&&!d?1:d&&!a?2:0;rows.emplace(combat,std::move(row));
            }
            auto& members=rows[combat].own;if(std::find(members.begin(),members.end(),own.id)!=members.end())return false;members.push_back(own.id);
        }
    }
    for(auto& row:rows){std::sort(row.second.own.begin(),row.second.own.end());out.push_back(std::move(row.second));}
    std::sort(out.begin(),out.end(),[](const CombatContextRow& a,const CombatContextRow& b){return a.id<b.id;});return true;
}
bool CombatContextSignature(const MilitaryView& view,uint64_t& hash){
    std::vector<CombatContextRow> rows;if(!CombatContextRead(view,rows))return false;
    for(const auto& row:rows){hash=(hash^row.id^row.province^row.side)*1099511628211ull;for(uint64_t id:row.own)hash=(hash^id)*1099511628211ull;}return true;
}
void CombatContextJson(FILE* f,const MilitaryView& view){
    std::vector<CombatContextRow> rows;if(!CombatContextRead(view,rows)){fprintf(f,",\"combat_context\":{\"available\":false,\"reason\":\"OWN_STANDARD_LAND_COMBAT_BINDING_OR_DATA_UNAVAILABLE\"}");return;}
    fprintf(f,",\"combat_context\":{\"available\":true,\"scope\":\"own_referenced_standard_land_combats_original_ui\",\"enemy_armies_enumerated\":false,\"forecast_is_guarantee\":false,\"battles\":[");
    bool updated=AgentVersionNew(g_sha.c_str());DWORD progressRva=updated?A1194(0x147dc00):0x13e1ec0,terrainRva=updated?A1194(0x66a550):0x623700;
    for(size_t i=0;i<rows.size();++i){auto& row=rows[i];NativeString text={},terrain={};text.cap=terrain.cap=15;std::string description,name;
        ((void* (__fastcall*)(void*,NativeString*,const unsigned*))(g_base+progressRva))((void*)row.object,&text,&view.own.country);
        bool described=NativeTextConsume(text,description);
        ((void* (__fastcall*)(void*,NativeString*))(g_base+terrainRva))((void*)row.terrain,&terrain);bool named=NativeTextConsume(terrain,name);
        fprintf(f,"%s{\"id\":\"%016llx\",\"identity_scope\":\"process_world_reference\",\"province\":%u,\"own_side\":\"%s\",\"own_participants\":[",i?",":"",row.id,row.province,row.side==1?"attacker":row.side==2?"defender":"undetermined");
        for(size_t j=0;j<row.own.size();++j)fprintf(f,"%s\"%016llx\"",j?",":"",row.own[j]);
        fprintf(f,"],\"province_context\":");PublicProvinceJson(f,view,row.province);
        fprintf(f,",\"terrain_name\":");if(named)ResearchJsonString(f,name);else fprintf(f,"null");
        fprintf(f,",\"native_progress_text\":");if(described)ResearchJsonString(f,description);else fprintf(f,"null");
        fprintf(f,",\"progress_text_available\":%s,\"terrain_name_available\":%s,\"enemy_participant_list_available\":false,\"combat_width_available\":false}",described?"true":"false",named?"true":"false");
    }fprintf(f,"]}");
}

// Public land-map facts only; never inspect garrisons, enemy armies or construction.
struct PublicProvinceFacts {unsigned state=0,owner=0,controller=0;int victoryPoints=0;uintptr_t object=0,stateObject=0;std::string name,stateName;unsigned nameSource=0;};
bool NativeTextConsume(NativeString&,std::string&);
bool PublicProvinceFactsBindings(){
    const BYTE expected[]={0x8b,0x79,0x38};
    if(AgentVersionNew(g_sha.c_str())){
        const BYTE* witness=FileAt(A1194(0x194eb2e),sizeof(expected));DWORD bytes=NativeFunctionBytes(A1194(0xeef2e0),4096);
        return NeighborBindings()&&bytes&&TimeCode(A1194(0xeef2e0),bytes)&&TimeCode(A1194(0xeeedf0))&&TimeCode(A1194(0x194eb00))&&TimeCode(A1194(0xa23f00),39)&&TimeCode(A1194(0x222f060),5)&&TimeCode(A1194(0x25a0218),5)&&
            ResearchCall(A1194(0x194eb00),0x39)==A1194(0xeef2e0)&&ResearchCall(A1194(0xeef2e0),0x53)==A1194(0xeeedf0)&&ResearchCall(A1194(0xeef2e0),0xb1)==A1194(0xa23f00)&&
            ResearchCall(A1194(0xeef2e0),0xf6)==A1194(0x25a0218)&&witness&&!memcmp(witness,expected,sizeof(expected));
    }
    const BYTE* witness=FileAt(0x18c1fce,sizeof(expected));
    DWORD bytes=NativeFunctionBytes(0xe7dc20,4096);
    return g_sha=="7dc947be34970da1e1c787bcddbe7f62b610ff258aebf8f06aa8b348f3a031d5"&&NeighborBindings()&&bytes&&TimeCode(0xe7dc20,bytes)&&TimeCode(0xe7d730)&&TimeCode(0x18c1fa0)&&TimeCode(0x9d91d0,39)&&TimeCode(0x21c9b00,16)&&
        ResearchCall(0x18c1fa0,0x39)==0xe7dc20&&witness&&!memcmp(witness,expected,sizeof(expected));
}
bool PublicProvinceValuesValid(unsigned state,unsigned owner,unsigned controller,int points){return state&&state<=100000&&owner&&owner<=32767&&controller&&controller<=32767&&points>=0&&points<=1000000;}
bool PublicProvinceRaw(const MilitaryView& view,unsigned id,PublicProvinceFacts& out){
    DWORD stateType=0;
    return NeighborProvince(view,id,out.object)&&Ptr((void*)(out.object+0xc0),out.stateObject)&&out.stateObject&&ResearchType(stateType,".?AVCState@@")&&ResearchObject(out.stateObject,stateType)&&
        Read((void*)(out.stateObject+0x58),&out.state,4)&&Read((void*)(out.stateObject+0xc8),&out.owner,4)&&Read((void*)(out.object+0x188),&out.controller,4)&&Read((void*)(out.object+0x38),&out.victoryPoints,4)&&
        PublicProvinceValuesValid(out.state,out.owner,out.controller,out.victoryPoints);
}
bool PublicProvinceRead(const MilitaryView& view,unsigned id,PublicProvinceFacts& out){
    if(!PublicProvinceFactsBindings()||!PublicProvinceRaw(view,id,out))return false;
    bool updated=AgentVersionNew(g_sha.c_str());DWORD stateNameRva=updated?A1194(0xa23f00):0x9d91d0,provinceNameRva=updated?A1194(0xeef2e0):0xe7dc20;
    uintptr_t borrowed=(uintptr_t)((void* (__fastcall*)(void*))(g_base+stateNameRva))((void*)out.stateObject);NativeString state={};uint64_t custom=0;
    if(!Read((void*)borrowed,&state,sizeof(state))||!state.size||state.size>4096||state.cap<state.size||state.cap>1048576||!Read((void*)(out.object+0x50),&custom,8)||custom>65536)return false;
    out.stateName.resize(state.size);if(!Read(NativeString_Data(&state),out.stateName.data(),state.size))return false;
    NativeString name={};name.cap=15;unsigned char localized=0;
    ((void* (__fastcall*)(void*,NativeString*,unsigned char*))(g_base+provinceNameRva))((void*)out.object,&name,&localized);
    bool ok=NativeTextConsume(name,out.name);if(!ok||out.name.empty()||localized>1)return false;
    out.nameSource=custom?1:(localized?2:3);return true;
}
void PublicProvinceJson(FILE* f,const MilitaryView& view,unsigned id){
    PublicProvinceFacts out;if(!PublicProvinceRead(view,id,out)){fprintf(f,"{\"available\":false,\"reason\":\"PUBLIC_LAND_MAP_BINDING_OR_DATA_UNAVAILABLE\"}");return;}
    fprintf(f,"{\"available\":true,\"scope\":\"public_land_map_name_state_victory_points\",\"state_id\":%u,\"state_name\":",out.state);ResearchJsonString(f,out.stateName);
    fprintf(f,",\"province_name\":");ResearchJsonString(f,out.name);
    fprintf(f,",\"name_source\":\"%s\",\"victory_points\":%d,\"owner\":%u,\"controller\":%u,\"enemy_units_read\":false}",out.nameSource==1?"custom_key":out.nameSource==2?"province_localization":"state_fallback",out.victoryPoints,out.owner,out.controller);
}
void PublicProvinceSignature(const MilitaryView& view,unsigned id,uint64_t& hash){
    PublicProvinceFacts out;bool valid=PublicProvinceRaw(view,id,out);hash=(hash^id^(valid?0x5055424cull:0x554e4156ull))*1099511628211ull;
    if(valid){hash=(hash^out.state^out.owner^out.controller^(uint64_t)out.victoryPoints)*1099511628211ull;}
}

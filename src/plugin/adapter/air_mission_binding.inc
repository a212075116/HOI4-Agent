struct AirRegionRow {uintptr_t address=0;unsigned id=0;std::string name;bool home=false;};
bool AirMissionBindings() {
    DWORD type=0;return AirBindings()&&ResearchType(type,".?AVCStratAirEnableMissionCommand@@")&&type==A3(0x2a1d570,0x2a96b28)&&
        ResearchFileSlot(type,9)==A3(0x19488c0,0x19d4740)&&ResearchFileSlot(type,10)==A3(0x1946880,0x19d1d00)&&TimeCode(A3(0x19413d0,0x19cc8e0))&&TimeCode(A3(0x19488c0,0x19d4740))&&
        TimeCode(A3(0x1946880,0x19d1d00),208)&&TimeCode(A3(0x1941e60,0x19cd370))&&TimeCode(A3(0x1941b10,0x19cd020))&&TimeCode(A3(0xf859d0,0x1009fa0))&&TimeCode(A3(0xe24810,0xe926f0))&&TimeCode(A3(0x1af7c30,0x1b8a330));
}
bool AirText(uintptr_t at,std::string& text) {
    NativeString value={};if(!Read((void*)at,&value,sizeof(value))||value.size>4096||value.cap<value.size||value.cap>1048576)return false;
    text.resize(value.size);return !value.size||Read(NativeString_Data(&value),text.data(),value.size);
}
bool PublicStrategicRegions(const ResearchView& own,unsigned baseState,std::vector<AirRegionRow>& rows) {
    uintptr_t items=0;unsigned count=0;if(!AgentVersionSupported(g_sha.c_str())||!TimeCode(A3(0xe24810,0xe926f0))||!Ptr((void*)(own.state+0x2e0),items)||!Read((void*)(own.state+0x2ec),&count,4)||!count||count>4096)return false;
    for(unsigned i=1;i<count;++i){AirRegionRow row;uintptr_t localized=0,provinces=0;unsigned n=0;
        if(!Ptr((void*)(items+i*8),row.address))return false;if(!row.address)continue;
        if(!ResearchObject(row.address,A3(0x296d558,0x29ea078))||!Read((void*)(row.address+0x58),&row.id,4)||row.id!=i||!AirText(row.address+0x38,row.name))return false;
        if(row.name.empty()&&(!Ptr((void*)(row.address+0x30),localized)||!localized||!AirText(localized+0x20,row.name)))return false;
        if(!Ptr((void*)(row.address+0x18),provinces)||!Read((void*)(row.address+0x24),&n,4)||n>100000)return false;
        for(unsigned j=0;baseState&&j<n;++j){uintptr_t province=0,state=0;unsigned stateId=0;if(!Ptr((void*)(provinces+j*8),province)||!ResearchObject(province,A3(0x2971b18,0x29ee358))||!Ptr((void*)(province+0xc0),state))return false;
            if(state){if(!ResearchObject(state,A3(0x2936cc0,0x29b4d58))||!Read((void*)(state+0x58),&stateId,4))return false;if(stateId==baseState){row.home=true;break;}}}
        rows.push_back(row);
    }return true;
}
bool AirRegions(const ResearchView& own,unsigned baseState,std::vector<AirRegionRow>& rows){return AirMissionBindings()&&PublicStrategicRegions(own,baseState,rows);}
void* AirRegionCommand(const AirWingRow& row,unsigned region) {
    void* command=((void* (__fastcall*)(size_t))(g_base+A3(0x21c9af0,0x25a01dc)))(0x60);if(!command)return nullptr;
    ((void* (__fastcall*)(void*,void*,unsigned,void*))(g_base+A3(0x19413d0,0x19cc8e0)))(command,(void*)row.address,region,nullptr);
    uintptr_t refs=0;uint64_t found=0;unsigned n=0,target=0,copyCount=1;
    if(!ResearchObject((uintptr_t)command,A3(0x2a1d570,0x2a96b28))||!Ptr((BYTE*)command+0x28,refs)||!Read((BYTE*)command+0x34,&n,4)||n!=1||!Read((void*)refs,&found,8)||found!=row.id||
       !Read((BYTE*)command+0x58,&target,4)||target!=region||!Read((BYTE*)command+0x4c,&copyCount,4)||copyCount){ConstructionRelease(command);return nullptr;}return command;
}
bool AirRegionLegal(const AirWingRow& row,unsigned region) {
    if(!row.base||!row.planes||row.mask==0x800||row.region==region)return false;
    void* command=AirRegionCommand(row,region);if(!command)return false;bool ok=((unsigned char (__fastcall*)(void*,void*))(g_base+A3(0x19488c0,0x19d4740)))(command,nullptr)!=0;ConstructionRelease(command);return ok;
}
static bool AirMissionBitAllowed(unsigned mission) {
    if (!mission || (mission & (mission - 1u)) != 0) return false;
    if (AgentVersion1201(g_sha.c_str())) {
        return (mission & 0x3f7ffu) != 0; // All 17 non-training EAirMission bits (1..131072 excl. 0x800 training)
    }
    return mission == 1u || mission == 4u;
}
bool AirMissionEligible(const AirWingRow& row,unsigned mission,unsigned enabled) {
    return enabled<=1&&AirMissionBitAllowed(mission)&&row.base&&row.planes&&row.region&&!(row.mask&0x800)&&
        (!enabled||(row.capabilities&mission))&&(((row.mask&mission)!=0)!=(enabled!=0));
}
bool AirMissionLegal(const AirWingRow& row,unsigned mission,unsigned enabled) {
    if(!AirMissionEligible(row,mission,enabled))return false;void* command=AirMissionCommand(row,mission,enabled);if(!command)return false;
    bool ok=((unsigned char (__fastcall*)(void*,void*))(g_base+A3(0x1948b30,0x19d4b30)))(command,nullptr)!=0;ConstructionRelease(command);return ok;
}
void AirMissionWingJson(FILE* file,const AirWingRow& row) {
    bool ready=AirMissionBindings();fprintf(file,",\"supported_mission_mask\":%u,\"assigned_region\":%u,\"mission_controls_available\":%s,\"air_superiority\":{\"enabled\":%s,\"can_enable\":%s,\"can_disable\":%s},\"interception\":{\"enabled\":%s,\"can_enable\":%s,\"can_disable\":%s}",row.capabilities,row.region,ready?"true":"false",(row.mask&1)?"true":"false",ready&&AirMissionLegal(row,1,1)?"true":"false",ready&&AirMissionLegal(row,1,0)?"true":"false",(row.mask&4)?"true":"false",ready&&AirMissionLegal(row,4,1)?"true":"false",ready&&AirMissionLegal(row,4,0)?"true":"false");
    if(AgentVersion1201(g_sha.c_str())) {
        static const struct { unsigned bit; const char* name; } kMissions[] = {
            {1u,"air_superiority"},{2u,"cas"},{4u,"interception"},{8u,"strategic_bomber"},
            {16u,"naval_bomber"},{32u,"drop_nuke"},{64u,"paradrop"},{128u,"naval_kamikaze"},
            {256u,"port_strike"},{512u,"attack_logistics"},{1024u,"air_supply"},
            {4096u,"naval_mines_planting"},{8192u,"naval_mines_sweeping"},{16384u,"recon"},
            {32768u,"naval_patrol"},{65536u,"barrage_mission"},{131072u,"sam_mission"}
        };
        fprintf(file,",\"all_missions_supported\":true,\"available_missions\":[");
        bool firstM=true;
        for(const auto& m:kMissions) {
            if(!(row.capabilities&m.bit) && !(row.mask&m.bit))continue;
            fprintf(file,"%s{\"bit\":%u,\"name\":\"%s\",\"enabled\":%s}",firstM?"":",",m.bit,m.name,(row.mask&m.bit)?"true":"false");
            firstM=false;
        }
        fprintf(file,"]");
    }
}
bool AirRegionOptions(const char* path,uint64_t id) {
    ResearchView own;std::vector<AirWingRow> wings;std::vector<AirRegionRow> regions;uint64_t before=1469598103934665603ull,after=before;
    if(!ResearchCurrent(own)||!AirRows(wings)||!AirSignature(before))return false;auto it=std::find_if(wings.begin(),wings.end(),[&](const AirWingRow& row){return row.id==id;});if(it==wings.end()||!AirRegions(own,it->state,regions))return false;
    FILE* file=nullptr;if(fopen_s(&file,path,"wb")||!file)return false;fprintf(file,"{\"available\":true,\"complete\":true,\"capability_catalog_version\":1,\"wing_id\":\"%016llx\",\"numeric_range_available\":false,\"eligibility_source\":\"original_region_command_check\",\"regions\":[",id);
    for(size_t i=0;i<regions.size();++i){const auto& region=regions[i];fprintf(file,"%s{\"id\":%u,\"name\":",i?",":"",region.id);ResearchJsonString(file,region.name);fprintf(file,",\"contains_base_state\":%s,\"can_assign\":%s}",region.home?"true":"false",AirRegionLegal(*it,region.id)?"true":"false");}
    fprintf(file,"],\"can_unassign\":%s}",AirRegionLegal(*it,0)?"true":"false");bool ok=fclose(file)==0;return ok&&AirSignature(after)&&before==after;
}
int AirAssignRegion(uint64_t id,unsigned target) {
    ResearchView own;std::vector<AirWingRow> wings;std::vector<AirRegionRow> regions;if(!NativeAdapter_TimeCanControl()||!ResearchCurrent(own)||!AirRows(wings)||!AirRegions(own,0,regions))return 0;
    auto it=std::find_if(wings.begin(),wings.end(),[&](const AirWingRow& row){return row.id==id;});if(it==wings.end()||(target&&!std::any_of(regions.begin(),regions.end(),[&](const AirRegionRow& r){return r.id==target;}))||!AirRegionLegal(*it,target))return 0;
    return ExerciseSubmit(AirRegionCommand(*it,target),A3(0x2a1d570,0x2a96b28),A3(0x19488c0,0x19d4740));
}
int AirAssignedRegion(uint64_t id,unsigned target) {std::vector<AirWingRow> rows;if(!AirRows(rows))return -1;auto it=std::find_if(rows.begin(),rows.end(),[&](const AirWingRow& r){return r.id==id;});return it==rows.end()?-1:it->region==target?1:0;}
int AirSetMission(uint64_t id,unsigned mission,unsigned enabled) {
    std::vector<AirWingRow> rows;if(!NativeAdapter_TimeCanControl()||!AirMissionBindings()||!AirRows(rows))return 0;auto it=std::find_if(rows.begin(),rows.end(),[&](const AirWingRow& r){return r.id==id;});if(it==rows.end()||!AirMissionLegal(*it,mission,enabled))return 0;
    return ExerciseSubmit(AirMissionCommand(*it,mission,enabled),A3(0x2a1d638,0x2a96be8),A3(0x1948b30,0x19d4b30));
}
int AirMissionSelected(uint64_t id,unsigned mission,unsigned enabled) {std::vector<AirWingRow> rows;if(!AirMissionBitAllowed(mission)||enabled>1||!AirRows(rows))return -1;auto it=std::find_if(rows.begin(),rows.end(),[&](const AirWingRow& r){return r.id==id;});return it==rows.end()?-1:(((it->mask&mission)!=0)==(enabled!=0)?1:0);}

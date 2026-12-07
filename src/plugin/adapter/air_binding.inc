struct AirWingRow {uintptr_t address=0,base=0;uint64_t id=0,baseId=0;unsigned state=0,planes=0,mask=0,capabilities=0,region=0;bool idle=false;};
bool AirBindings() {
    DWORD type=0;
    return AgentVersionSupported(g_sha.c_str())&&ResearchBindings()&&ResearchType(type,".?AVCStrategicAirManager@@")&&type==A3(0x29588f8,0x29d5218)&&
        ResearchType(type,".?AVCStratAirSetMissionCommand@@")&&type==A3(0x2a1d638,0x2a96be8)&&ResearchFileSlot(type,9)==A3(0x1948b30,0x19d4b30)&&ResearchFileSlot(type,10)==A3(0x1946b40,0x19d1fb0)&&
        TimeCode(A3(0x1941570,0x19cca80))&&TimeCode(A3(0x1948b30,0x19d4b30))&&TimeCode(A3(0x1946b40,0x19d1fb0))&&TimeCode(A3(0x19420e0,0x19cd5f0))&&TimeCode(A3(0x1946ea0,0x19d22f0))&&TimeCode(A3(0xf852a0,0x1009870))&&
        TimeCode(A3(0xc47e80,0xca4660))&&TimeCode(A3(0xc47940,0xca4120))&&TimeCode(A3(0xf68ff0,0xfed570))&&TimeCode(A3(0xf68b30,0xfed050))&&TimeCode(A3(0xf5aad0,0xfdf040),27)&&
        TimeCode(A3(0x12c4328,0x13549f8),18)&&(AgentVersionNew(g_sha.c_str())?TimeCode(A1194(0xa20762),7):TimeCode(0x1bc666,12));
}
bool AirRows(std::vector<AirWingRow>& rows) {
    ResearchView own;uintptr_t manager=0,items=0,air=0,pools=0,bases=0;unsigned count=0,poolCount=0,baseCount=0,country=0;
    if(!AirBindings()||!ResearchCurrent(own)||!Ptr((void*)(own.state+0x690),manager)||!ResearchObject(manager,A3(0x29588f8,0x29d5218))||
       !Ptr((void*)(manager+0x30),items)||!Read((void*)(manager+0x3c),&count,4)||count>512)return false;
    TradeRef index=TradeIndexed(own.country);if(index.index>=count||!Ptr((void*)(items+index.index*8),air)||!ResearchObject(air,A3(0x29587d8,0x29d50f8))||
       !Read((void*)(air+0x90),&country,4)||country!=own.country||!Ptr((void*)(air+0x58),pools)||!Read((void*)(air+0x64),&poolCount,4)||poolCount>4096||
       !Ptr((void*)(air+0x10),bases)||!Read((void*)(air+0x1c),&baseCount,4)||baseCount>4096)return false;
    std::map<uint64_t,uintptr_t> baseMap;
    for(unsigned i=0;i<baseCount;++i){uintptr_t base=0;uint64_t id=0;if(!Ptr((void*)(bases+i*8),base)||!ResearchObject(base,A3(0x2958780,0x29d50a0))||!Read((void*)(base+8),&id,8)||!id||!baseMap.emplace(id,base).second)return false;}
    for(unsigned i=0;i<poolCount;++i){uintptr_t pool=0,parent=0,wingItems=0;uint64_t baseId=0;unsigned wings=0;
        if(!Ptr((void*)(pools+i*8),pool)||!ResearchObject(pool,A3(0x297ae38,0x29f77d8))||!Ptr((void*)(pool+0x40),parent)||parent!=air||
           !Read((void*)(pool+0x18),&baseId,8)||!Ptr((void*)(pool+0x28),wingItems)||!Read((void*)(pool+0x34),&wings,4)||wings>8192||rows.size()+wings>8192)return false;
        for(unsigned j=0;j<wings;++j){AirWingRow row;uintptr_t parentPool=0,location=0,region=0,back=0;
            if(!Ptr((void*)(wingItems+j*8),row.address)||!ResearchObject(row.address,A3(0x297ada8,0x29f7748))||!ResearchObject(row.address+0x10,A3(0x297ade0,0x29f7780))||
               !Read((void*)(row.address+0x18),&row.id,8)||!row.id||!Ptr((void*)(row.address+0x38),parentPool)||parentPool!=pool||
               !ResearchObject(row.address+0x90,A3(0x297c8d0,0x29f9040))||!Ptr((void*)(row.address+0xb8),back)||back!=row.address||
               !Read((void*)(row.address+0x7c),&row.planes,4)||row.planes>100000||!Read((void*)(row.address+0xa0),&row.mask,4)||
               !Ptr((void*)(row.address+0xc0),region))return false;
            if(!Read((void*)(row.address+0x30),&row.capabilities,4))return false;
            if(region&&(!ResearchObject(region,A3(0x296d558,0x29ea078))||!Read((void*)(region+0x58),&row.region,4)))return false;
            row.idle=region==0;row.baseId=baseId;auto it=baseMap.find(baseId);
            if(it!=baseMap.end()){row.base=it->second;if(!Ptr((void*)(row.base+0x68),location))return false;if(location){if(!ResearchObject(location,A3(0x2936cc0,0x29b4d58))||!Read((void*)(location+0x58),&row.state,4))return false;}}
            if(std::any_of(rows.begin(),rows.end(),[&](const AirWingRow& x){return x.id==row.id;}))return false;rows.push_back(row);
        }
    }return true;
}
bool AirSignature(uint64_t& hash) {
    std::vector<AirWingRow> rows;if(!AirRows(rows))return false;
    for(const auto& row:rows)hash=(hash^row.id^row.baseId^row.state^row.planes^row.mask^row.capabilities^row.region^(row.idle?1ull:0ull))*1099511628211ull;return true;
}
void* AirMissionCommand(const AirWingRow& row,unsigned mission,unsigned enabled) {
    void* command=((void* (__fastcall*)(size_t))(g_base+A3(0x21c9af0,0x25a01dc)))(0x48);if(!command)return nullptr;
    ((void* (__fastcall*)(void*,void*,unsigned,unsigned char,unsigned char))(g_base+A3(0x1941570,0x19cca80)))(command,(void*)row.address,mission,(unsigned char)enabled,0);
    uintptr_t refs=0;uint64_t found=0;unsigned count=0,mask=0;unsigned char on=0,clear=1;
    if(!ResearchObject((uintptr_t)command,A3(0x2a1d638,0x2a96be8))||!Ptr((BYTE*)command+0x28,refs)||!Read((BYTE*)command+0x34,&count,4)||count!=1||
       !Read((void*)refs,&found,8)||found!=row.id||!Read((BYTE*)command+0x40,&mask,4)||mask!=mission||
       !Read((BYTE*)command+0x44,&on,1)||on!=enabled||!Read((BYTE*)command+0x45,&clear,1)||clear){ConstructionRelease(command);return nullptr;}
    return command;
}
void* AirTrainingCommand(const AirWingRow& row,unsigned enabled){return AirMissionCommand(row,0x800,enabled);}
bool AirTrainingEligible(const AirWingRow& row,unsigned enabled) {
    return enabled<=1&&row.base&&row.state&&row.planes&&row.idle&&(row.mask==0||row.mask==0x800)&&((row.mask==0x800)!=(enabled!=0));
}
#include "air_mission_binding.inc"
static bool AirLifecycle1201Ready();
static void AirBasesExtraJson(FILE*);
void AirJson(FILE* file) {
    std::vector<AirWingRow> rows;if(!AirRows(rows)){fprintf(file,"{\"available\":false,\"reason\":\"AIR_BINDING_OR_OWN_SCOPE_UNAVAILABLE\"}");return;}
    fprintf(file,"{\"available\":true,\"scope\":\"own_country_pool_wings_only\",\"capability_catalog_version\":1,\"supported_actions\":[\"air.training\"");
    if(AirMissionBindings())fprintf(file,",\"air.region_options\",\"air.assign_region\",\"air.mission_enable\",\"air.mission_disable\"");if(AirLifecycle1201Ready())fprintf(file,",\"air.deploy_wing\",\"air.rebase_wing\",\"air.disband_wing\"");fprintf(file,"],\"wings\":[");
    for(size_t i=0;i<rows.size();++i){const auto& row=rows[i];bool start=false,stop=false;
        for(unsigned enabled=0;enabled<2;++enabled)if(AirTrainingEligible(row,enabled)){void* command=AirTrainingCommand(row,enabled);if(command){bool ok=((unsigned char (__fastcall*)(void*,void*))(g_base+A3(0x1948b30,0x19d4b30)))(command,nullptr)!=0;ConstructionRelease(command);if(enabled)start=ok;else stop=ok;}}
        fprintf(file,"%s{\"id\":\"%016llx\",\"base_id\":\"%016llx\",\"base_state\":%u,\"aircraft_count\":%u,\"mission_mask\":%u,\"training\":%s,\"can_start_training\":%s,\"can_stop_training\":%s",i?",":"",row.id,row.baseId,row.state,row.planes,row.mask,(row.mask&0x800)?"true":"false",start?"true":"false",stop?"true":"false");AirMissionWingJson(file,row);fprintf(file,"}");
    }fprintf(file,"]");AirBasesExtraJson(file);fprintf(file,"}");
}
int AirTraining(uint64_t id,unsigned enabled) {
    std::vector<AirWingRow> rows;if(!NativeAdapter_TimeCanControl()||!AirRows(rows))return 0;
    auto it=std::find_if(rows.begin(),rows.end(),[&](const AirWingRow& row){return row.id==id;});if(it==rows.end()||!AirTrainingEligible(*it,enabled))return 0;
    return ExerciseSubmit(AirTrainingCommand(*it,enabled),A3(0x2a1d638,0x2a96be8),A3(0x1948b30,0x19d4b30));
}
int AirTrained(uint64_t id,unsigned enabled) {
    std::vector<AirWingRow> rows;if(enabled>1||!AirRows(rows))return -1;auto it=std::find_if(rows.begin(),rows.end(),[&](const AirWingRow& row){return row.id==id;});return it==rows.end()?-1:((it->mask&0x800)!=0)==(enabled!=0)?1:0;
}

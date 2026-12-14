struct NavyShipRow {uint64_t id=0;std::string key;long long strength=0,maxStrength=0,strengthRatio=0,organization=0,maxOrganization=0,organizationRatio=0;bool health=false;};
struct NavyTaskRow {uintptr_t address=0;uint64_t id=0;unsigned province=0,destination=0,mission=0;bool atHome=false;std::vector<NavyShipRow> ships;};
struct NavyFleetRow {uintptr_t address=0;uint64_t id=0;bool exclusive=true,homeAvailable=false;unsigned homeProvince=0,homeState=0;std::string name;std::vector<unsigned> regions,nearby;std::vector<NavyTaskRow> tasks;};
bool NavyPortBindings();
bool NavyHealthBindings() {
    return AgentVersionSupported(g_sha.c_str())&&TimeCode(A3(0xc3ac60,0xc91360),84)&&TimeCode(A3(0xc37e70,0xc8e570))&&TimeCode(A3(0x1f96774,0x2006bf4),15)&&TimeCode(A3(0x1f96923,0x2006d4e),25)&&TimeCode(A3(0xd58083,0xdbe461),14);
}
bool NavyBindings() {
    DWORD type=0;return AgentVersionSupported(g_sha.c_str())&&ResearchBindings()&&ResearchType(type,".?AVCNavalMissionSetTypeCommand@@")&&type==A3(0x29af430,0x2a2a808)&&ResearchFileSlot(type,9)==A3(0x1358b30,0x13ee8c0)&&ResearchFileSlot(type,10)==A3(0x1351c50,0x13e6c40)&&
        ResearchType(type,".?AVCNavalMissionSetRegionsCommand@@")&&type==A3(0x29af4f8,0x2a2a8c8)&&ResearchFileSlot(type,9)==A3(0x1358a70,0x13ee750)&&ResearchFileSlot(type,10)==A3(0x13517c0,0x13e67b0)&&
        TimeCode(A3(0x6cf6c0,0x717210),8)&&TimeCode(A3(0xd503d0,0xdb6650))&&TimeCode(A3(0xd63320,0xdc96e0))&&TimeCode(A3(0xfa9890,0x102df90))&&TimeCode(A3(0x1347990,0x13dcbc0))&&TimeCode(A3(0x1358b30,0x13ee8c0))&&TimeCode(A3(0x1351c50,0x13e6c40))&&
        TimeCode(A3(0x1346fa0,0x13dc1e0))&&TimeCode(A3(0x1358a70,0x13ee750))&&TimeCode(A3(0x13517c0,0x13e67b0))&&TimeCode(A3(0xd541d0,0xdba550))&&TimeCode(A3(0xfb6710,0x103aeb0))&&TimeCode(A3(0xe24810,0xe926f0));
}
bool NavyRegion(const ResearchView& own,unsigned id,uintptr_t& region) {
    uintptr_t items=0;unsigned count=0,found=0;if(!id||!Read((void*)(own.state+0x2ec),&count,4)||count>4096||id>=count||!Ptr((void*)(own.state+0x2e0),items)||!Ptr((void*)(items+id*8),region)||!ResearchObject(region,A3(0x296d558,0x29ea078))||!Read((void*)(region+0x58),&found,4)||found!=id)return false;return true;
}
bool NavyNearby(const ResearchView& own,uintptr_t place,std::vector<unsigned>& out) {
    uintptr_t geo=0,edges=0,items=0;unsigned count=0,provinces=0;
    if(!Ptr((void*)(place+0xb8),geo)||!geo||!Ptr((void*)(geo+0x70),edges)||!Read((void*)(geo+0x7c),&count,4)||count>128||!Read((void*)(own.state+0x2bc),&provinces,4)||provinces>100000||!Ptr((void*)(own.state+0x2b0),items))return false;
    for(unsigned j=0;j<count;++j){unsigned id=0,regionId=0;uintptr_t p=0,region=0;if(!Read((void*)(edges+j*0x30+8),&id,4)||!id||id>=provinces||!Ptr((void*)(items+id*8),p)||!ResearchObject(p,A3(0x2971b18,0x29ee358))||!Ptr((void*)(p+0xc8),region)||!ResearchObject(region,A3(0x296d558,0x29ea078))||!Read((void*)(region+0x58),&regionId,4))return false;
        if(std::find(out.begin(),out.end(),regionId)==out.end())out.push_back(regionId);
    }return true;
}
bool NavyRows(std::vector<NavyFleetRow>& fleets) {
    ResearchView own;uintptr_t items=0;unsigned count=0,totalTasks=0,totalShips=0;if(!NavyBindings()||!ResearchCurrent(own)||!Ptr((void*)(own.owner+0x278),items)||!Read((void*)(own.owner+0x284),&count,4)||count>4096)return false;
    const bool healthReady=NavyHealthBindings();
    std::vector<uint64_t> seenTasks,seenShips;
    for(unsigned i=0;i<count;++i){NavyFleetRow fleet;uintptr_t tasks=0,regions=0;unsigned n=0,rn=0;
        if(!Ptr((void*)(items+i*8),fleet.address)||!ResearchObject(fleet.address,A3(0x2962a18,0x29df3d8))||!Read((void*)(fleet.address+8),&fleet.id,8)||!fleet.id||!AirText(fleet.address+0xe0,fleet.name)||
           !Ptr((void*)(fleet.address+0xb8),tasks)||!Read((void*)(fleet.address+0xc4),&n,4)||n>4096||totalTasks+n>8192||!Ptr((void*)(fleet.address+0x48),regions)||!Read((void*)(fleet.address+0x54),&rn,4)||rn>4096)return false;totalTasks+=n;
        if(NavyPortBindings()){uintptr_t home=0,state=0;unsigned controller=0;
            if(Ptr((void*)(fleet.address+0xd8),home)&&ResearchObject(home,A3(0x2971b18,0x29ee358))&&Read((void*)(home+0xa4),&fleet.homeProvince,4)&&fleet.homeProvince&&fleet.homeProvince<100000&&
               Read((void*)(home+0x188),&controller,4)&&controller==own.country&&((unsigned char (__fastcall*)(void*))(g_base+A3(0xe7de70,0xeef530)))((void*)home)&&Ptr((void*)(home+0xc0),state)&&ResearchObject(state,A3(0x2936cc0,0x29b4d58))&&Read((void*)(state+0x58),&fleet.homeState,4))fleet.homeAvailable=true;
        }
        for(unsigned j=0;j<rn;++j){uintptr_t region=0,validated=0;unsigned id=0;if(!Ptr((void*)(regions+j*8),region)||!ResearchObject(region,A3(0x296d558,0x29ea078))||!Read((void*)(region+0x58),&id,4)||!NavyRegion(own,id,validated)||validated!=region||std::find(fleet.regions.begin(),fleet.regions.end(),id)!=fleet.regions.end())return false;fleet.regions.push_back(id);}
        for(unsigned j=0;j<n;++j){NavyTaskRow row;uintptr_t parent=0,place=0,shipItems=0,path=0,back=0;unsigned owner=0,controller=0,ships=0,pathCount=0;
            if(!Ptr((void*)(tasks+j*8),row.address)||!ResearchObject(row.address,A3(0x2962f70,0x29df900))||!Read((void*)(row.address+0x1d8),&owner,4)||!Read((void*)(row.address+0x1e0),&controller,4))return false;
            if(owner!=own.country||controller!=own.country){fleet.exclusive=false;continue;}
            if(!Read((void*)(row.address+0x18),&row.id,8)||!row.id||!Ptr((void*)(row.address+0x340),parent)||parent!=fleet.address||!ResearchObject(row.address+0x360,A3(0x297f038,0x29fb658))||!Ptr((void*)(row.address+0x368),back)||back!=row.address||
               !Read((void*)(row.address+0x374),&row.mission,4)||row.mission>9||!Ptr((void*)(row.address+0x1f0),place)||!ResearchObject(place,A3(0x2971b18,0x29ee358))||!Read((void*)(place+0xa4),&row.province,4)||!row.province||row.province>100000||!NavyNearby(own,place,fleet.nearby)||
               !Ptr((void*)(row.address+0x348),shipItems)||!Read((void*)(row.address+0x354),&ships,4)||ships>8192||totalShips+ships>16384||!Ptr((void*)(row.address+0x200),path)||!Read((void*)(row.address+0x20c),&pathCount,4)||pathCount>4096)return false;totalShips+=ships;row.atHome=fleet.homeAvailable&&row.province==fleet.homeProvince;
            if(pathCount&&(!Read((void*)(path+(pathCount-1)*4),&row.destination,4)||!row.destination||row.destination>100000))return false;
            if(std::find(seenTasks.begin(),seenTasks.end(),row.id)!=seenTasks.end())return false;seenTasks.push_back(row.id);
            for(unsigned k=0;k<ships;++k){NavyShipRow ship;uintptr_t address=0;if(!Ptr((void*)(shipItems+k*8),address)||!ResearchObject(address,A3(0x2957f28,0x29d4888))||!Read((void*)(address+8),&ship.id,8)||!ship.id||!AirText(address+0x98,ship.key)||ship.key.empty()||ship.key.size()>256||std::find(seenShips.begin(),seenShips.end(),ship.id)!=seenShips.end())return false;seenShips.push_back(ship.id);
                if(healthReady&&Read((void*)(address+EQ_OFF(0x6f8)),&ship.strength,8)&&Read((void*)(address+0x308),&ship.maxStrength,8)&&Read((void*)(address+EQ_OFF(0x700)),&ship.organization,8)&&
                   ship.strength>=0&&ship.maxStrength>=0&&ship.strength<=9000000000000ll&&ship.maxStrength<=9000000000000ll&&ship.organization>=0&&ship.organization<=9000000000000ll) {
                    ((void* (__fastcall*)(void*,long long*))(g_base+A3(0xc3ac60,0xc91360)))((void*)address,&ship.strengthRatio);
                    ((void* (__fastcall*)(void*,long long*))(g_base+A3(0xc37e70,0xc8e570)))((void*)address,&ship.maxOrganization);
                    if(ship.strengthRatio>=0&&ship.strengthRatio<=100000&&ship.maxOrganization>=100&&ship.maxOrganization<=9000000000000ll&&ship.organization<=ship.maxOrganization){ship.organizationRatio=ship.organization*100000/ship.maxOrganization;ship.health=true;}
                }row.ships.push_back(ship);}
            fleet.tasks.push_back(row);
        }
        if(std::any_of(fleets.begin(),fleets.end(),[&](const NavyFleetRow& f){return f.id==fleet.id;}))return false;fleets.push_back(fleet);
    }return true;
}
bool NavySignature(uint64_t& hash) {
    std::vector<NavyFleetRow> fleets;if(!NavyRows(fleets))return false;
    for(const auto& fleet:fleets){hash=(hash^fleet.id^fleet.homeProvince^fleet.homeState^(fleet.homeAvailable?2ull:0ull)^(fleet.exclusive?1ull:0ull))*1099511628211ull;for(unsigned region:fleet.regions)hash=(hash^region)*1099511628211ull;
        for(const auto& row:fleet.tasks){hash=(hash^row.id^row.province^row.destination^row.mission)*1099511628211ull;for(const auto& ship:row.ships){hash=(hash^ship.id^(ship.health?1ull:0ull))*1099511628211ull;if(ship.health){hash=(hash^(uint64_t)ship.strength^(uint64_t)ship.maxStrength^(uint64_t)ship.organization^(uint64_t)ship.maxOrganization)*1099511628211ull;}for(unsigned char c:ship.key)hash=(hash^c)*1099511628211ull;}}}return true;
}
void* NavyTypeCommand(const NavyTaskRow& row,unsigned mission) {
    void* command=((void* (__fastcall*)(size_t))(g_base+A3(0x21c9af0,0x25a01dc)))(0x48);if(!command)return nullptr;
    ((void* (__fastcall*)(void*,void*,unsigned))(g_base+A3(0x1347990,0x13dcbc0)))(command,(void*)row.address,mission);uintptr_t refs=0;uint64_t found=0;unsigned count=0,type=99;unsigned char a=9,b=9;
    if(!ResearchObject((uintptr_t)command,A3(0x29af430,0x2a2a808))||!Ptr((BYTE*)command+0x28,refs)||!Read((BYTE*)command+0x34,&count,4)||count!=1||!Read((void*)refs,&found,8)||found!=row.id||!Read((BYTE*)command+0x40,&type,4)||type!=mission||!Read((BYTE*)command+0x44,&a,1)||a||!Read((BYTE*)command+0x45,&b,1)||b!=1){ConstructionRelease(command);return nullptr;}return command;
}
static bool NavyExt1201Ready();
static bool NavyCanSetMission1201Pod(uintptr_t,unsigned);
static void NavyTaskExtraJson(FILE*,const NavyTaskRow&);
bool NavyTypeEligible(const NavyFleetRow& fleet,const NavyTaskRow& row,unsigned mission) {
    if(AgentVersion120x(g_sha.c_str())&&NavyExt1201Ready()) {
        if(mission>9u||row.mission==mission||row.ships.empty())return false;
        if(mission!=0u&&mission!=7u&&mission!=8u&&fleet.regions.empty())return false;
        if(mission==5u||mission==6u)return NavyCanSetMission1201Pod(row.address,mission);
        return true;
    }
    return mission<=1&&row.mission!=mission&&!row.ships.empty()&&(!mission||!fleet.regions.empty());
}
bool NavyTypeLegal(const NavyFleetRow& fleet,const NavyTaskRow& row,unsigned mission) {
    if(!NavyTypeEligible(fleet,row,mission))return false;void* command=NavyTypeCommand(row,mission);if(!command)return false;bool ok=((unsigned char (__fastcall*)(void*,void*))(g_base+A3(0x1358b30,0x13ee8c0)))(command,nullptr)!=0;ConstructionRelease(command);return ok;
}
void* NavyRegionCommand(const NavyFleetRow& fleet,const std::vector<unsigned>& ids) {
    struct NativeArray {const unsigned* data;unsigned capacity,count;uintptr_t allocator;};NativeArray array={ids.data(),(unsigned)ids.size(),(unsigned)ids.size(),0};
    void* command=((void* (__fastcall*)(size_t))(g_base+A3(0x21c9af0,0x25a01dc)))(0x48);if(!command)return nullptr;
    ((void* (__fastcall*)(void*,void*,const void*))(g_base+A3(0x1346fa0,0x13dc1e0)))(command,(void*)fleet.address,&array);uintptr_t data=0;uint64_t found=0;unsigned count=0;
    if(!ResearchObject((uintptr_t)command,A3(0x29af4f8,0x2a2a8c8))||!Read((BYTE*)command+0x28,&found,8)||found!=fleet.id||!Ptr((BYTE*)command+0x30,data)||!Read((BYTE*)command+0x3c,&count,4)||count!=ids.size()){ConstructionRelease(command);return nullptr;}
    for(unsigned i=0;i<count;++i){unsigned id=0;if(!Read((void*)(data+i*4),&id,4)||id!=ids[i]){ConstructionRelease(command);return nullptr;}}return command;
}
bool NavyAddLegal(const ResearchView& own,const NavyFleetRow& fleet,unsigned id) {
    uintptr_t region=0;long long sea=0;if(!fleet.exclusive||fleet.tasks.empty()||fleet.regions.size()>=4096||std::find(fleet.regions.begin(),fleet.regions.end(),id)!=fleet.regions.end()||!NavyRegion(own,id,region)||!Read((void*)(region+0xa0),&sea,8)||sea<=0)return false;
    auto ids=fleet.regions;ids.push_back(id);void* command=NavyRegionCommand(fleet,ids);if(!command)return false;bool ok=((unsigned char (__fastcall*)(void*,void*))(g_base+A3(0x1358a70,0x13ee750)))(command,nullptr)!=0;ConstructionRelease(command);return ok;
}
#include "navy_port_binding.inc"
void NavyJson(FILE* file) {
    std::vector<NavyFleetRow> fleets;if(!NavyRows(fleets)){fprintf(file,"{\"available\":false,\"reason\":\"NAVY_BINDING_OR_OWN_SCOPE_UNAVAILABLE\"}");return;}
    fprintf(file,"{\"available\":true,\"scope\":\"own_country_fleets_owned_controlled_task_forces_and_member_ships\",\"capability_catalog_version\":1,\"supported_actions\":[\"navy.fleet_region_options\",\"navy.add_fleet_region\",\"navy.set_mission\"");if(NavyPortBindings())fprintf(file,",\"navy.return_home\"");if(NavyExt1201Ready())fprintf(file,",\"navy.set_engagement\",\"navy.set_repair_mode\",\"navy.refit_ship\"");fprintf(file,"],\"fleets\":[");
    for(size_t i=0;i<fleets.size();++i){const auto& fleet=fleets[i];fprintf(file,"%s{\"id\":\"%016llx\",\"name\":",i?",":"",fleet.id);ResearchJsonString(file,fleet.name);NavyHomeJson(file,fleet);fprintf(file,",\"all_members_owned_controlled\":%s,\"regions\":[",fleet.exclusive?"true":"false");for(size_t j=0;j<fleet.regions.size();++j)fprintf(file,"%s%u",j?",":"",fleet.regions[j]);fprintf(file,"],\"task_forces\":[");
        for(size_t j=0;j<fleet.tasks.size();++j){const auto& row=fleet.tasks[j];fprintf(file,"%s{\"id\":\"%016llx\",\"province\":%u,\"destination\":%u,\"mission_type\":%u,\"can_request_hold\":%s,\"can_request_patrol\":%s,\"at_home_port\":%s,\"can_return_home\":%s",j?",":"",row.id,row.province,row.destination,row.mission,NavyTypeLegal(fleet,row,0)?"true":"false",NavyTypeLegal(fleet,row,1)?"true":"false",row.atHome?"true":"false",NavyReturnLegal(fleet,row)?"true":"false");NavyTaskExtraJson(file,row);fprintf(file,",\"ships\":[");
            for(size_t k=0;k<row.ships.size();++k){const auto& ship=row.ships[k];fprintf(file,"%s{\"id\":\"%016llx\",\"type_key\":",k?",":"",ship.id);ResearchJsonString(file,ship.key);fprintf(file,",\"condition\":{\"available\":%s",ship.health?"true":"false");
                if(ship.health)fprintf(file,",\"fixed_scale\":100000,\"ratio_scale\":100000,\"strength_raw\":\"%lld\",\"max_strength_raw\":\"%lld\",\"strength_ratio_raw\":%lld,\"organization_raw\":\"%lld\",\"max_organization_raw\":\"%lld\",\"organization_ratio_raw\":%lld",ship.strength,ship.maxStrength,ship.strengthRatio,ship.organization,ship.maxOrganization,ship.organizationRatio);
                else fprintf(file,",\"reason\":\"SHIP_CONDITION_BINDING_OR_VALUE_UNAVAILABLE\"");fprintf(file,"}}");}fprintf(file,"]}");}fprintf(file,"]}");}fprintf(file,"]}");
}
static uint64_t g_navyRegionFleet=0;static std::vector<unsigned> g_navyExpectedRegions;
int NavyAddRegion(uint64_t id,unsigned target) {
    ResearchView own;std::vector<NavyFleetRow> fleets;if(!NativeAdapter_TimeCanControl()||!ResearchCurrent(own)||!NavyRows(fleets))return 0;auto it=std::find_if(fleets.begin(),fleets.end(),[&](const NavyFleetRow& f){return f.id==id;});if(it==fleets.end()||!NavyAddLegal(own,*it,target))return 0;
    auto ids=it->regions;ids.push_back(target);void* command=NavyRegionCommand(*it,ids);if(!command)return 0;g_navyRegionFleet=id;g_navyExpectedRegions=ids;return ExerciseSubmit(command,A3(0x29af4f8,0x2a2a8c8),A3(0x1358a70,0x13ee750));
}
int NavyRegionAdded(uint64_t id,unsigned target) {std::vector<NavyFleetRow> fleets;if(id!=g_navyRegionFleet||!NavyRows(fleets))return -1;for(const auto& f:fleets)if(f.id==id)return std::is_permutation(f.regions.begin(),f.regions.end(),g_navyExpectedRegions.begin(),g_navyExpectedRegions.end())&&std::find(f.regions.begin(),f.regions.end(),target)!=f.regions.end()?1:0;return -1;}
int NavySetType(uint64_t id,unsigned mission) {
    std::vector<NavyFleetRow> fleets;if(!NativeAdapter_TimeCanControl()||!NavyRows(fleets))return 0;for(const auto& f:fleets)for(const auto& row:f.tasks)if(row.id==id){if(!NavyTypeLegal(f,row,mission))return 0;return ExerciseSubmit(NavyTypeCommand(row,mission),A3(0x29af430,0x2a2a808),A3(0x1358b30,0x13ee8c0));}return 0;
}
int NavyTypeSet(uint64_t id,unsigned mission) {unsigned maxM=AgentVersion120x(g_sha.c_str())?9u:1u;std::vector<NavyFleetRow> fleets;if(mission>maxM||!NavyRows(fleets))return -1;for(const auto& f:fleets)for(const auto& row:f.tasks)if(row.id==id)return row.mission==mission?1:0;return -1;}
bool NavyRegionOptions(const char* path,uint64_t id) {
    ResearchView own;std::vector<NavyFleetRow> fleets;std::vector<AirRegionRow> regions;uint64_t before=1469598103934665603ull,after=before;
    if(!ResearchCurrent(own)||!NavyRows(fleets)||!NavySignature(before)||!PublicStrategicRegions(own,0,regions))return false;auto it=std::find_if(fleets.begin(),fleets.end(),[&](const NavyFleetRow& f){return f.id==id;});if(it==fleets.end())return false;
    FILE* file=nullptr;if(fopen_s(&file,path,"wb")||!file)return false;fprintf(file,"{\"available\":true,\"complete\":true,\"fleet_id\":\"%016llx\",\"scope\":\"add_shared_fleet_region_preserving_existing_list\",\"numeric_range_available\":false,\"regions\":[",id);
    for(size_t i=0;i<regions.size();++i){const auto& region=regions[i];long long sea=0;bool known=Read((void*)(region.address+0xa0),&sea,8);if(!known){fclose(file);return false;}fprintf(file,"%s{\"id\":%u,\"name\":",i?",":"",region.id);ResearchJsonString(file,region.name);fprintf(file,",\"has_sea_area\":%s,\"adjacent_to_member_position\":%s,\"can_add\":%s}",sea>0?"true":"false",std::find(it->nearby.begin(),it->nearby.end(),region.id)!=it->nearby.end()?"true":"false",NavyAddLegal(own,*it,region.id)?"true":"false");}
    fprintf(file,"]}");bool ok=fclose(file)==0;return ok&&NavySignature(after)&&after==before;
}

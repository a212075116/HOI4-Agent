bool NavyPortBindings() {
    DWORD type=0;return NavyBindings()&&ResearchType(type,".?AVCNavalMissionMoveCommand@@")&&type==A3(0x29af750,0x2a2ab08)&&ResearchFileSlot(type,9)==A3(0x1358730,0x13ee1f0)&&ResearchFileSlot(type,10)==A3(0x1351260,0x13e6260)&&
        TimeCode(A3(0x1346da0,0x13dbfd0))&&TimeCode(A3(0x1358730,0x13ee1f0))&&TimeCode(A3(0x1351260,0x13e6260))&&TimeCode(A3(0x134b970,0x13e0d70))&&TimeCode(A3(0xe7de70,0xeef530))&&TimeCode(A3(0xd6f9d0,0xdd5e50),34)&&TimeCode(A3(0xd580d2,0xdbe4b0),25);
}
bool NavyHomeEligible(const NavyFleetRow& fleet,const NavyTaskRow& row) {
    return fleet.homeAvailable&&fleet.homeProvince&&!row.ships.empty()&&row.province!=fleet.homeProvince&&row.mission==0&&!row.destination;
}
void* NavyHomeCommand(const NavyFleetRow& fleet,const NavyTaskRow& row) {
    void* command=((void* (__fastcall*)(size_t))(g_base+A3(0x21c9af0,0x25a01dc)))(0x48);if(!command)return nullptr;
    ((void* (__fastcall*)(void*,void*,unsigned,unsigned char))(g_base+A3(0x1346da0,0x13dbfd0)))(command,(void*)row.address,fleet.homeProvince,0);
    uintptr_t refs=0;uint64_t id=0;unsigned n=0,target=0;unsigned char mode=9;
    if(!ResearchObject((uintptr_t)command,A3(0x29af750,0x2a2ab08))||!Ptr((BYTE*)command+0x28,refs)||!Read((BYTE*)command+0x34,&n,4)||n!=1||!Read((void*)refs,&id,8)||id!=row.id||
       !Read((BYTE*)command+0x44,&target,4)||target!=fleet.homeProvince||!Read((BYTE*)command+0x40,&mode,1)||mode){ConstructionRelease(command);return nullptr;}return command;
}
bool NavyReturnLegal(const NavyFleetRow& fleet,const NavyTaskRow& row) {
    if(!NavyPortBindings()||!NavyHomeEligible(fleet,row))return false;void* command=NavyHomeCommand(fleet,row);if(!command)return false;
    bool ok=((unsigned char (__fastcall*)(void*,void*))(g_base+A3(0x1358730,0x13ee1f0)))(command,nullptr)!=0;ConstructionRelease(command);return ok;
}
void NavyHomeJson(FILE* file,const NavyFleetRow& fleet) {
    fprintf(file,",\"home_port\":{\"available\":%s",fleet.homeAvailable?"true":"false");
    if(fleet.homeAvailable)fprintf(file,",\"province\":%u,\"state\":%u,\"source\":\"original_fleet_home_province_and_port_predicate\"",fleet.homeProvince,fleet.homeState);
    else fprintf(file,",\"reason\":\"HOME_PORT_BINDING_OR_OWN_CONTROL_OR_PORT_UNAVAILABLE\"");fprintf(file,"}");
}
static uint64_t g_navyReturnTask=0;static unsigned g_navyReturnProvince=0;
int NavyReturnHome(uint64_t id) {
    std::vector<NavyFleetRow> fleets;if(!NativeAdapter_TimeCanControl()||!NavyRows(fleets))return 0;
    for(const auto& fleet:fleets)for(const auto& row:fleet.tasks)if(row.id==id){if(!NavyReturnLegal(fleet,row))return 0;void* command=NavyHomeCommand(fleet,row);if(!command)return 0;g_navyReturnTask=id;g_navyReturnProvince=fleet.homeProvince;return ExerciseSubmit(command,A3(0x29af750,0x2a2ab08),A3(0x1358730,0x13ee1f0));}return 0;
}
int NavyReturnIssued(uint64_t id) {
    std::vector<NavyFleetRow> fleets;if(id!=g_navyReturnTask||!g_navyReturnProvince||!NavyRows(fleets))return -1;
    for(const auto& fleet:fleets)for(const auto& row:fleet.tasks)if(row.id==id)return fleet.homeAvailable&&fleet.homeProvince==g_navyReturnProvince&&(row.destination==g_navyReturnProvince||row.atHome)?1:0;return -1;
}

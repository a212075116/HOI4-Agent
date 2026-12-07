bool CombatMembershipBindings() {
    bool updated=AgentVersionNew(g_sha.c_str());
    if(!updated && !AgentVersionOld(g_sha.c_str()))return false;
    DWORD army=0,land=0,border=0;
    if(!ResearchBindings() || !ResearchType(army,".?AVCArmy@@") || army!=(updated?A1194(0x29d6d98):0x295a2b0) ||
       !ResearchType(land,".?AVCLandCombat@@") || land!=(updated?A1194(0x2a237b8):0x29a83d8) ||
       !ResearchType(border,".?AVCLandBorderWarCombat@@") || border!=(updated?A1194(0x2a371b0):0x29bc5f0) ||
       ResearchFileSlot(land,0)!=(updated?A1194(0x133a840):0x12aaa50) || ResearchFileSlot(border,0)!=(updated?A1194(0x1487770):0x13eba70))return false;
    DWORD fn=updated?A1194(0xc4f950):0xbf9ed0;
    const BYTE count[]={0x48,0x63,0x81,0xb4,0x01,0x00,0x00},vector[]={0x48,0x8b,0x83,0xa8,0x01,0x00,0x00};
    const BYTE* a=FileAt(fn+0x3f,sizeof(count));const BYTE* b=FileAt(fn+0x50,sizeof(vector));
    return TimeCode(fn) && a && b && !memcmp(a,count,sizeof(count)) && !memcmp(b,vector,sizeof(vector));
}
bool CombatMembershipRead(uintptr_t unit,unsigned& count) {
    uintptr_t items=0,item=0;unsigned capacity=0;DWORD land=0,border=0;
    if(!unit || !Read((void*)(unit+0x1b4),&count,4) || !Read((void*)(unit+0x1b0),&capacity,4) ||
       count>128 || count>capacity || !Ptr((void*)(unit+0x1a8),items) || (count&&!items) ||
       !ResearchType(land,".?AVCLandCombat@@") || !ResearchType(border,".?AVCLandBorderWarCombat@@"))return false;
    for(unsigned i=0;i<count;++i)if(!Ptr((void*)(items+i*8),item) || (!ResearchObject(item,land)&&!ResearchObject(item,border)))return false;
    return true;
}
bool CancelBindings() {
    DWORD command=0;
    if(AgentVersionNew(g_sha.c_str()))return CombatMembershipBindings() && ResearchType(command,".?AVCCancelMovementCommand@@") && command==A1194(0x2a2d020) &&
        ResearchFileSlot(command,9)==A1194(0x13fedb0) && ResearchFileSlot(command,10)==A1194(0x13fbc40) &&
        TimeCode(A1194(0x13f62a0)) && TimeCode(A1194(0x13fedb0)) && TimeCode(A1194(0x13fbc40)) && TimeCode(A1194(0xc4f950)) && TimeCode(A1194(0xc4fa10)) && TimeCode(A1194(0xc50f40)) &&
        TimeCode(A1194(0x222f050),5) && TimeCode(A1194(0x1e25c0),12);
    return ResearchBindings() && ResearchType(command,".?AVCCancelMovementCommand@@") && command==0x29b1e20 &&
        ResearchFileSlot(command,9)==0x1368790 && ResearchFileSlot(command,10)==0x1365c20 &&
        TimeCode(0x135fdb0) && TimeCode(0x1368790) && TimeCode(0x1365c20) && TimeCode(0xbf9ed0) && TimeCode(0xbf9f90) && TimeCode(0xbfb4a0) &&
        TimeCode(0x21c9af0,5) && TimeCode(0x2250b00);
}
bool CancelStatus(uintptr_t unit,bool& can,unsigned& combats,bool& retreat) {
    if(!CombatMembershipRead(unit,combats))return false;
    bool updated=AgentVersionNew(g_sha.c_str());
    can=((unsigned char (__fastcall*)(void*))(g_base+(updated?A1194(0xc4f950):0xbf9ed0)))((void*)unit)!=0;
    retreat=combats&&((unsigned char (__fastcall*)(void*))(g_base+(updated?A1194(0xc4fa10):0xbf9f90)))((void*)unit)!=0;return true;
}
int MilitaryCancel(uint64_t id) {
    MilitaryView view;if(!id || !CancelBindings() || !MilitaryRead(view) || !NativeAdapter_TimeCanControl())return 0;
    bool own=false;
    for(const auto& u:view.units)if(u.id==id && u.cancellation && u.canCancel && (u.destination||u.combats))own=true;
    uintptr_t unit=own?MilitaryUnitAddress(view,id):0;if(!unit)return 0;
    void* command=((void* (__fastcall*)(unsigned))(g_base+(AgentVersionNew(g_sha.c_str())?A1194(0x222f050):0x21c9af0)))(0x48);if(!command)return 0;
    // Original UI at14d125b passes true to reset the old movement goal as well.
    ((void* (__fastcall*)(void*,void*,unsigned char))(g_base+(AgentVersionNew(g_sha.c_str())?A1194(0x13f62a0):0x135fdb0)))(command,(void*)unit,1);
    if(!ResearchObject((uintptr_t)command,AgentVersionNew(g_sha.c_str())?A1194(0x2a2d020):0x29b1e20) || !((unsigned char (__fastcall*)(void*,void*))(g_base+(AgentVersionNew(g_sha.c_str())?A1194(0x13fedb0):0x1368790)))(command,nullptr)) {ConstructionRelease(command);return 0;}
    uintptr_t app=0;if(!Ptr(g_base+NativeAdapter_Symbol(NSY_APP),app)) {ConstructionRelease(command);return 0;}
    void* client=((void* (__fastcall*)(void*))(*(void***)app)[17])((void*)app);
    if(!client) {ConstructionRelease(command);return 0;}
    return ((unsigned char (__fastcall*)(void*,void*,unsigned char))(g_base+g_research.queue))(client,command,0)?1:0;
}
int MilitaryCancelled(uint64_t id) {
    MilitaryView view;if(!MilitaryRead(view))return -1;
    for(const auto& u:view.units)if(u.id==id) {
        uintptr_t unit=MilitaryUnitAddress(view,id);unsigned goal=0;
        if(!unit||!Read((void*)(unit+0x2b4),&goal,4))return -1;
        return !u.destination&&goal==u.province?1:0;
    }
    return -1;
}

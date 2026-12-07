struct MovementPlan {DWORD command=0,action=0,factory=0,check=0;bool ready=false;};
MovementPlan g_movement;
bool MovementBindings(){
    if(!ResearchBindings())return false;
    if(!g_movement.ready){
        if(!ResearchType(g_movement.command,".?AVCStrategicRedeploymentCommand@@")||!ResearchType(g_movement.action,".?AVCUnitStrategicMoveAction@@"))return false;
        g_movement.factory=ResearchFactory(g_movement.command,0x50);g_movement.check=ResearchFileSlot(g_movement.command,9);if(!g_movement.factory)return false;g_movement.ready=true;
    }
    // Wrapper check slot9 delegates to nested slot10; execute slot10 delegates to nested slot9.
    if(AgentVersionNew(g_sha.c_str()))return g_movement.command==A1194(0x2a2df20) && g_movement.action==A1194(0x2a1fc68) &&
        g_movement.factory==A1194(0x13fb5f0) && g_movement.check==A1194(0x14022d0) &&
        ResearchFileSlot(g_movement.command,10)==A1194(0x13fca00) && ResearchFileSlot(g_movement.action,10)==A1194(0x12c3200) &&
        TimeCode(g_movement.factory)&&TimeCode(g_movement.check,15)&&TimeCode(A1194(0x13fca00),13)&&TimeCode(A1194(0x12c3200))&&
        TimeCode(A1194(0x12c1f80))&&TimeCode(A1194(0xc4d770));
    return TimeCode(g_movement.factory)&&TimeCode(g_movement.check,15)&&TimeCode(ResearchFileSlot(g_movement.command,10),13)&&TimeCode(ResearchFileSlot(g_movement.action,10))&&TimeCode(0x12346d0)&&TimeCode(0xbf7d00);
}
bool NeighborBindings();
bool NeighborProvince(const MilitaryView& view,unsigned id,uintptr_t& out);
bool NeighborTarget(const MilitaryView& view,uint64_t id,unsigned target);
bool FrontierPositionAllowed(const MilitaryView& view,uint64_t id,unsigned target,uint64_t world,uint64_t revision);
bool OwnControlledLandProvince(const MilitaryView& view,unsigned target){
    uintptr_t prov=0;unsigned controller=0;
    return NeighborBindings()&&NeighborProvince(view,target,prov)&&prov&&Read((void*)(prov+0x188),&controller,4)&&controller==view.own.country;
}
unsigned char* MovementCommand(uint64_t id,unsigned target){
    // Private helper: caller validates MovementBindings once per operation, not per candidate.
    unsigned char* command=(unsigned char*)((void* (__fastcall*)(void))(g_base+g_movement.factory))();
    if(!command||!ResearchObject((uintptr_t)command,g_movement.command)||!ResearchObject((uintptr_t)command+0x28,g_movement.action))return nullptr;
    *(uint64_t*)(command+0x38)=id;*(unsigned*)(command+0x40)=target;command[0x44]=0;*(unsigned*)(command+0x48)=0;return command;
}
bool MovementProbe(uint64_t id,unsigned target){unsigned char* command=MovementCommand(id,target);if(!command)return false;
    bool legal=((unsigned char (__fastcall*)(void*))(g_base+g_movement.check))(command)!=0;ConstructionRelease(command);return legal;
}
int MilitaryRedeploy(uint64_t id,unsigned target,uint64_t world,uint64_t revision){
    MilitaryView view;if(!MovementBindings()||!MilitaryRead(view)||!NativeAdapter_TimeCanControl()||!id||!target||target>100000)return 0;
    bool own=false,targetKnown=false;
    for(const auto& u:view.units){if(u.id==id&&u.province!=target&&!u.destination)own=true;if(u.province==target)targetKnown=true;}
    if(!own||(!targetKnown&&!NeighborTarget(view,id,target)&&!FrontierPositionAllowed(view,id,target,world,revision)&&!OwnControlledLandProvince(view,target)))return 0;
    unsigned char* command=MovementCommand(id,target);if(!command)return 0;
    if(!((unsigned char (__fastcall*)(void*))(g_base+g_movement.check))(command)){ConstructionRelease(command);return 0;}
    uintptr_t app=0;if(!Ptr(g_base+NativeAdapter_Symbol(NSY_APP),app)){ConstructionRelease(command);return 0;}
    void* client=((void* (__fastcall*)(void*))(*(void***)app)[17])((void*)app);if(!client){ConstructionRelease(command);return 0;}
    return ((unsigned char (__fastcall*)(void*,void*,unsigned char))(g_base+g_research.queue))(client,command,0)?1:0;
}
int MilitaryRedeployed(uint64_t id,unsigned target){MilitaryView view;if(!MilitaryRead(view))return -1;for(const auto& u:view.units)if(u.id==id)return u.destination==target||u.province==target?1:0;return -1;}

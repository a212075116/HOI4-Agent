// Only the original own-controlled node setting command; nonzero ally policy unverified.
static unsigned g_supplyMotorProvince=0,g_supplyMotorLevel=0;
bool SupplyMotorInput(unsigned country,unsigned province,unsigned kind,unsigned level){return country&&country<=32767&&province&&province<=100000&&(kind==2||kind==3)&&level<=2;}
bool SupplyMotorBindings(){return SupplyNodesBindings()&&TimeCode(A3(0x1150720,0x11da670),AgentVersionNew(g_sha.c_str())?0x57:0x5a)&&TimeCode(A3(0x1168080,0x11f4920),AgentVersionNew(g_sha.c_str())?0x93:0x12c)&&TimeCode(A3(0x115f340,0x11e9240),AgentVersionNew(g_sha.c_str())?0x184:0x6d0)&&TimeCode(A3(0x1229210,0x12b6830),AgentVersionNew(g_sha.c_str())?0xbf:0x340)&&
    ResearchFileSlot(A3(0x29976a0,0x2a13a58),9)==A3(0x1168080,0x11f4920)&&ResearchFileSlot(A3(0x29976a0,0x2a13a58),10)==A3(0x115f340,0x11e9240);}
bool SupplyMotorWriteFields(BYTE* p,unsigned country,unsigned province,unsigned kind,unsigned level){
    if(!p||!SupplyMotorInput(country,province,kind,level))return false;
    *(unsigned*)(p+0x28)=country;p[0x2c]=0;p[0x2d]=0;p[0x2e]=(BYTE)level;p[0x2f]=1;
    *(unsigned*)(p+0x30)=province;*(unsigned*)(p+0x34)=kind;return true;
}
void* SupplyMotorCommand(unsigned country,unsigned province,unsigned kind,unsigned level){
    if(!SupplyMotorInput(country,province,kind,level))return nullptr;
    BYTE* p=(BYTE*)((void* (__fastcall*)())(g_base+A3(0x1150720,0x11da670)))();if(!p)return nullptr;
    if(!ResearchObject((uintptr_t)p,A3(0x29976a0,0x2a13a58))){ConstructionRelease(p);return nullptr;}
    if(!SupplyMotorWriteFields(p,country,province,kind,level)){ConstructionRelease(p);return nullptr;}
    return p;
}
int SupplyMotorSet(unsigned province,unsigned level){
    MilitaryView view;std::vector<SupplyMapNode> rows;
    if(!NativeAdapter_TimeCanControl()||!SupplyMotorBindings()||!MilitaryRead(view)||!SupplyNodesRead(view,rows))return 0;
    for(const auto& row:rows)if(row.province==province&&row.motor<=2&&row.motor!=level&&SupplyMotorInput(view.own.country,province,row.kind,level)){
        uintptr_t system=(uintptr_t)((void* (__fastcall*)(void*))(g_base+A3(0x6ee6e0,0x7362c0)))((void*)view.own.owner),graph=0;
        if(!ResearchObject(system,A3(0x29a2b08,0x2a1ec78))||!Ptr((void*)(system+0x80),graph))return 0;
        uint64_t key=((uint64_t)row.kind<<32)|province;
        if(((int (__fastcall*)(void*,uint64_t))(g_base+A3(0x1229210,0x12b6830)))((void*)graph,key)!=row.index)return 0;
        void* command=SupplyMotorCommand(view.own.country,province,row.kind,level);if(!command)return 0;
        g_supplyMotorProvince=province;g_supplyMotorLevel=level;return ExerciseSubmit(command,A3(0x29976a0,0x2a13a58),A3(0x1168080,0x11f4920));
    }return 0;
}
int SupplyMotorSelected(unsigned province,unsigned level){
    MilitaryView view;std::vector<SupplyMapNode> rows;
    if(province!=g_supplyMotorProvince||level!=g_supplyMotorLevel||!MilitaryRead(view)||!SupplyNodesRead(view,rows))return -1;
    for(const auto& row:rows)if(row.province==province)return row.motor==level?1:0;return -1;
}

bool ReadinessBindings() {
    bool updated=AgentVersionNew(g_sha.c_str());
    if(!updated && !AgentVersionOld(g_sha.c_str()))return false;
    DWORD army=0,strength=0,organization=0;
    if(!ResearchBindings() || !ResearchType(army,".?AVCArmy@@") || army!=(updated?A1194(0x29d6d98):0x295a2b0) ||
       !ResearchType(strength,".?AVCHasUnitStrengthTrigger@@") || !ResearchType(organization,".?AVCHasUnitOrganizationTrigger@@") ||
       ResearchFileSlot(strength,23)!=(updated?A1194(0x47a060):0x45bef0) || ResearchFileSlot(organization,23)!=(updated?A1194(0x479f70):0x45be00) ||
       !TimeCode(updated?A1194(0x47a060):0x45bef0) || !TimeCode(updated?A1194(0x479f70):0x45be00))return false;
    const unsigned slots[]={31,33,34,36,38,39};
    const DWORD oldFunctions[]={0xc87f60,0xc825f0,0xc87920,0xc87f50,0xc81d20,0xc82b60};
    const DWORD newFunctions[]={A1194(0xce4d70),A1194(0xcdf460),A1194(0xce4730),A1194(0xce4d60),A1194(0xcdeb90),A1194(0xcdf9d0)};
    const DWORD lengths[]={14,33,0,14,33,0};
    const DWORD* functions=updated?newFunctions:oldFunctions;
    for(unsigned i=0;i<6;++i)if(ResearchFileSlot(army,slots[i])!=functions[i] || !TimeCode(functions[i],lengths[i]))return false;
    const BYTE* s=FileAt(updated?A1194(0x47a12d):0x45bfbd,6);const BYTE* o=FileAt(updated?A1194(0x47a03d):0x45becd,6);
    return s && o && !memcmp(s,"\xff\x90\x10\x01\x00\x00",6) && !memcmp(o,"\xff\x90\x38\x01\x00\x00",6);
}
bool ReadinessRead(uintptr_t unit,long long& strength,long long& organization) {
    bool updated=AgentVersionNew(g_sha.c_str());
    if(!updated && !AgentVersionOld(g_sha.c_str()))return false;
    uintptr_t cache=0;long long checked[2];
    if(!Ptr((void*)(unit+0x138),cache) || !Read((void*)(cache+0x280),checked,sizeof(checked)) ||
       !Read((void*)(unit+0x420),checked,sizeof(checked)))return false;
    typedef void* (__fastcall *Ratio)(void*,long long*);
    ((Ratio)(g_base+(updated?A1194(0xce4730):0xc87920)))((void*)unit,&strength);
    ((Ratio)(g_base+(updated?A1194(0xcdf9d0):0xc82b60)))((void*)unit,&organization);
    return strength>=0 && strength<=100000 && organization>=0 && organization<=100000;
}
bool WarContextRead(uintptr_t owner,int& atWar) {
    bool updated=AgentVersionNew(g_sha.c_str());if(!updated&&!AgentVersionOld(g_sha.c_str()))return false;
    DWORD trigger=0,statusType=0;uintptr_t status=0;int wars=0,count=0;
    if(!ResearchType(trigger,".?AVCHasWarTrigger@@") || ResearchFileSlot(trigger,22)!=(updated?A1194(0x3f7930):0x3d9b90) ||
       !ResearchType(statusType,".?AVCDiplomacyStatus@@") || statusType!=(updated?A1194(0x29de5e8):0x2961ce8) ||
       !TimeCode(updated?A1194(0x3f7930):0x3d9b90) || !TimeCode(updated?A1194(0xda44e0):0xd3fd60) ||
       !Ptr((void*)(owner+0xf88),status) || !ResearchObject(status,statusType) ||
       !Read((void*)(status+0xa4),&wars,4) || wars<0 || wars>4096 ||
       !Read((void*)(status+0x2c),&count,4) || count<0 || count>4096)return false;
    if(!wars && count) {
        uintptr_t items=0,item=0;unsigned kind=0;
        if(!Ptr((void*)(status+0x20),items))return false;
        for(int i=0;i<count;++i)if(!Ptr((void*)(items+i*8),item) || !Read((void*)(item+8),&kind,4))return false;
    }
    atWar=((unsigned char (__fastcall*)(void*,unsigned))(g_base+(updated?A1194(0xda44e0):0xd3fd60)))((void*)status,0)?1:0;return true;
}

// Original has_capitulated trigger reads the current country's diplomacy status byte.
bool CapitulationRead(uintptr_t owner,int& capitulated) {
    if(!AgentVersionNew(g_sha.c_str()))return false;
    DWORD trigger=0,country=0,statusType=0;uintptr_t status=0;unsigned char flag=0;
    const BYTE expected[]={0x0f,0xb6,0x82,0x28,0x03,0x00,0x00};const BYTE* witness=FileAt(A1194(0x3f2aa9),sizeof(expected));
    if(!witness||memcmp(witness,expected,sizeof(expected))||!ResearchBindings()||
       !ResearchType(trigger,".?AVCHasCapitulatedTrigger@@")||trigger!=A1194(0x2812ce0)||ResearchFileSlot(trigger,22)!=A1194(0x3f2a90)||
       !ResearchType(country,".?AVCCountry@@")||country!=A1194(0x2864730)||!ResearchObject(owner,country)||
       !ResearchType(statusType,".?AVCDiplomacyStatus@@")||statusType!=A1194(0x29de5e8)||!TimeCode(A1194(0x3f2a90))||!TimeCode(A1194(0xc07bf0))||
       ResearchCall(A1194(0x3f2a90),0xd)!=A1194(0xc07bf0)||!Ptr((void*)(owner+0xf88),status)||!ResearchObject(status,statusType)||
       !Read((void*)(status+0x328),&flag,1)||flag>1)return false;
    capitulated=flag?1:0;return true;
}

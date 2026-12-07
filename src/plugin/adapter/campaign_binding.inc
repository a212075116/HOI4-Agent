#include "../agent_bridge/campaign_slots.h"
bool CampaignSaveBindings() {
    if(AgentVersionNew(g_sha.c_str())) {
        DWORD table=0;
        if(!ResearchBindings() || !ResearchType(table,".?AVCInGameIdler@@") ||
           !TimeCode(A1194(0xe0fa90)) || !TimeCode(A1194(0xe0eb40)) || !TimeCode(A1194(0xe0f3e0)) ||
           !TimeCode(A1194(0xc14bc0)) || !TimeCode(A1194(0xc14ca0)))return false;
        DWORD getter=ResearchFileSlot(table,111);const BYTE* call=FileAt(A1194(0x298326),31);
        return getter==A1194(0xe3a990) && TimeCode(getter,8) && call &&
            !memcmp(call+10,"\xff\x90\x78\x03\x00\x00",6) &&
            ResearchCall(A1194(0x298326),26)==A1194(0xe0fa90);
    }
    if(!ResearchBindings() || !TimeCode(0xda3530) || !TimeCode(0xda25e0) || !TimeCode(0xda2e80) ||
       !TimeCode(0xbc0880) || !TimeCode(0xbc0960))return false;
    DWORD getter=ResearchFileSlot(g_binding.ingame,110);
    const BYTE* call=FileAt(0x280d36,31);
    return getter==0xdccf20 && TimeCode(getter,8) && call &&
        !memcmp(call+10,"\xff\x90\x70\x03\x00\x00",6) &&
        ResearchCall(0x280d36,26)==0xda3530;
}
int CampaignSave(unsigned slot) {
    if(AgentVersionNew(g_sha.c_str())) {
        void* app=nullptr;uintptr_t table=0,getter=0;alignas(16) BYTE info[512]={};
        if(slot<1 || slot>AA_CAMPAIGN_MAX_SLOT || !CampaignSaveBindings() || !TimeObject(app) || !TimeReady(app) ||
           !Ptr(app,table) || !Ptr((void*)(table+111*8),getter) || getter!=(uintptr_t)(g_base+A1194(0xe3a990)))return 0;
        void* loader=((void* (__fastcall*)(void*))getter)(app);if(!loader)return 0;
        ((void (__fastcall*)(void*))(g_base+A1194(0xc14bc0)))(info);int ok=0;
        __try {
            NativeString* name=(NativeString*)(info+32);
            if(name->cap==15 && !name->size && info[0x55]==0) {
                char text[16];int length=AaCampaignName(slot,1,text,sizeof(text))?(int)strlen(text):0;
                if(length>0 && length<=15) {
                    memcpy(name->u.buf,text,length+1);name->size=length;
                    ok=((unsigned char (__fastcall*)(void*,void*,unsigned))(g_base+A1194(0xe0fa90)))(loader,info,0)?1:0;
                }
            }
        } __finally {((void (__fastcall*)(void*))(g_base+A1194(0xc14ca0)))(info);}
        return ok;
    }
    void* app=nullptr;uintptr_t table=0,getter=0;alignas(16) BYTE info[512]={};
    if(slot<1 || slot>AA_CAMPAIGN_MAX_SLOT || !CampaignSaveBindings() || !TimeObject(app) || !TimeReady(app) ||
       !Ptr(app,table) || !Ptr((void*)(table+110*8),getter) || getter!=(uintptr_t)(g_base+0xdccf20))return 0;
    void* loader=((void* (__fastcall*)(void*))getter)(app);if(!loader)return 0;
    ((void (__fastcall*)(void*))(g_base+0xbc0880))(info);
    int ok=0;
    __try {
        NativeString* name=(NativeString*)(info+32);
        if(name->cap==15 && !name->size && info[0x55]==0) {
            char text[16];int length=AaCampaignName(slot,1,text,sizeof(text))?(int)strlen(text):0;
            if(length>0 && length<=15) {
                memcpy(name->u.buf,text,length+1);name->size=length;
                ok=((unsigned char (__fastcall*)(void*,void*,unsigned))(g_base+0xda3530))(loader,info,0)?1:0;
            }
        }
    } __finally {((void (__fastcall*)(void*))(g_base+0xbc0960))(info);}
    return ok;
}
bool CampaignResumeBindings() {
    if(AgentVersionNew(g_sha.c_str())) {
        DWORD command=0,ingame=0;
        if(!ResearchBindings() || !ResearchType(command,".?AVCStartGameCommand@@") || command!=A1194(0x2a5fba8) ||
           !ResearchType(ingame,".?AVCInGameIdler@@") ||
           ResearchFileSlot(command,9)!=A1194(0x188d90) || ResearchFileSlot(command,10)!=A1194(0x16de1f0) ||
           ResearchFileSlot(ingame,81)!=A1194(0xe48e30) || !TimeCode(A1194(0x16dc9e0),45) || !TimeCode(A1194(0x188d90),3) ||
           !TimeCode(A1194(0x16de1f0)) || !TimeCode(A1194(0xe48e30)) || !TimeCode(A1194(0x25a01dc),16) ||
           !TimeCode(A1194(0x22c4250)) || !TimeCode(ResearchFileSlot(ingame,17),17))return false;
        const BYTE* site=FileAt(A1194(0x1e6b0e5),47);
        return site && site[0]==0xb9 && *(const DWORD*)(site+1)==0x28 &&
            ResearchCall(A1194(0x1e6b0e5),5)==A1194(0x25a01dc) && ResearchCall(A1194(0x1e6b0e5),25)==A1194(0x16dc9e0) &&
            ResearchCall(A1194(0x1e6b0e5),42)==A1194(0x22c4250);
    }
    DWORD table=0;
    if(!ResearchBindings() || !ResearchType(table,".?AVCStartGameCommand@@") || table!=0x29e6008 ||
       ResearchFileSlot(table,9)!=0x1807b0 || ResearchFileSlot(table,10)!=0x163da10 ||
       ResearchFileSlot(g_binding.ingame,80)!=0xddc350 || !TimeCode(0x163c190,45) || !TimeCode(0x1807b0,3) ||
       !TimeCode(0x163da10) || !TimeCode(0xddc350) || !TimeCode(0x21c9af0,5) || !TimeCode(0x1c94a0) ||
       !TimeCode(0x2250b00) || !TimeCode(ResearchFileSlot(g_binding.ingame,17),17))return false;
    const BYTE* site=FileAt(0x1deb18d,47);
    return site && site[0]==0xb9 && *(const DWORD*)(site+1)==0x28 &&
        ResearchCall(0x1deb18d,5)==0x21c9af0 && ResearchCall(0x1deb18d,25)==0x163c190 &&
        ResearchCall(0x1deb18d,42)==0x2250b00;
}
bool CampaignLoadBindings() {
    if(AgentVersionNew(g_sha.c_str())) {
        DWORD ingame=0;return CampaignSaveBindings() && CampaignResumeBindings() &&
            AgentLoadTarget(g_sha.c_str())==A1194(0xe0bb70) && ResearchType(ingame,".?AVCInGameIdler@@") &&
            ResearchFileSlot(ingame,81)==A1194(0xe48e30) && TimeCode(A1194(0xe48e30)) && TimeCode(A1194(0x16de1f0));
    }
    // The active observation hook changes the loader entry. Its installer already
    // validated the original complete function; validate its original disk identity.
    return CampaignSaveBindings() && CampaignResumeBindings() && NativeAdapter_Symbol(NSY_LOAD_SAVEFILE)==0xda04f0 &&
        ResearchFileSlot(g_binding.ingame,80)==0xddc350 && TimeCode(0xddc350) && TimeCode(0x163da10);
}
int CampaignLoad(unsigned slot) {
    if(AgentVersionNew(g_sha.c_str())) {
        void* app=nullptr;uintptr_t table=0,getter=0,state=0;alignas(16) BYTE info[512]={};unsigned country=0;
        if(slot<1 || slot>AA_CAMPAIGN_MAX_SLOT || !CampaignLoadBindings() || !TimeObject(app) || !TimeReady(app) ||
           ReadPlayerCountry(country)!=APC_READY || !Ptr(g_base+NativeAdapter_Symbol(NSY_GAMESTATE),state) ||
           !Ptr(app,table) || !Ptr((void*)(table+111*8),getter) || getter!=(uintptr_t)(g_base+A1194(0xe3a990)))return 0;
        void* loader=((void* (__fastcall*)(void*))getter)(app);if(!loader)return 0;
        void* countrySlot=(BYTE*)state+0x524;int primary=0;
        if(!Read((BYTE*)state+0x520,&primary,4))return 0;if(primary>0)countrySlot=(BYTE*)state+0x520;
        ((void (__fastcall*)(void*))(g_base+A1194(0xc14bc0)))(info);int ok=0;
        __try {
            NativeString* name=(NativeString*)(info+32);
            if(name->cap==15 && !name->size && info[0x55]==0) {
                char text[16];int length=AaCampaignName(slot,0,text,sizeof(text))?(int)strlen(text):0;
                if(length>0 && length<=15) {
                    memcpy(name->u.buf,text,length+1);name->size=length;
                    ok=((unsigned char (__fastcall*)(void*,void*,void*))(g_base+A1194(0xe0bb70)))(loader,info,countrySlot)?1:0;
                }
            }
        } __finally {((void (__fastcall*)(void*))(g_base+A1194(0xc14ca0)))(info);}
        return ok;
    }
    void* app=nullptr;uintptr_t table=0,getter=0,state=0;alignas(16) BYTE info[512]={};unsigned country=0;
    if(slot<1 || slot>AA_CAMPAIGN_MAX_SLOT || !CampaignLoadBindings() || !TimeObject(app) || !TimeReady(app) ||
       ReadPlayerCountry(country)!=APC_READY || !Ptr(g_base+NativeAdapter_Symbol(NSY_GAMESTATE),state) ||
       !Ptr(app,table) || !Ptr((void*)(table+110*8),getter) || getter!=(uintptr_t)(g_base+0xdccf20))return 0;
    void* loader=((void* (__fastcall*)(void*))getter)(app);if(!loader)return 0;
    void* countrySlot=(BYTE*)state+NativeAdapter_Field(NFL_VAR64_GS_FALLBACK);
    int primary=0;
    if(!Read((BYTE*)state+NativeAdapter_Field(NFL_VAR64_GS_PRIMARY),&primary,4))return 0;
    if(primary>0)countrySlot=(BYTE*)state+NativeAdapter_Field(NFL_VAR64_GS_PRIMARY);
    ((void (__fastcall*)(void*))(g_base+0xbc0880))(info);int ok=0;
    __try {
        NativeString* name=(NativeString*)(info+32);
        if(name->cap==15 && !name->size && info[0x55]==0) {
            char text[16];int length=AaCampaignName(slot,0,text,sizeof(text))?(int)strlen(text):0;
            if(length>0 && length<=15) {
                memcpy(name->u.buf,text,length+1);name->size=length;
                ok=((unsigned char (__fastcall*)(void*,void*,void*))(g_base+0xda04f0))(loader,info,countrySlot)?1:0;
            }
        }
    } __finally {((void (__fastcall*)(void*))(g_base+0xbc0960))(info);}
    return ok;
}

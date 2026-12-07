#include "construction_state_math.h"
struct ConstructionStateInfo {std::string name;int total=0,used=0,free=0;bool named=false,slots=false;};
bool ConstructionStateRead(uintptr_t state,ConstructionStateInfo& value) {
    DWORD type=0;
    if((!AgentVersionOld(g_sha.c_str()) && !AgentVersionNew(g_sha.c_str())) ||
       !ResearchType(type,".?AVCState@@") || !ResearchObject(state,type))return false;
    DWORD name=AgentVersionNew(g_sha.c_str())?A1194(0xa23f00):0x9d91d0;
    if(TimeCode(name,39)) {
        uintptr_t borrowed=(uintptr_t)((void* (__fastcall*)(void*))(g_base+name))((void*)state);
        NativeString text={};
        if(Read((void*)borrowed,&text,sizeof(text)) && text.size>0 && text.size<=4096 && text.cap>=text.size && text.cap<=1048576) {
            value.name.resize(text.size);value.named=Read(NativeString_Data(&text),value.name.data(),text.size);
        }
    }
    DWORD total=AgentVersionNew(g_sha.c_str())?A1194(0xa1f710):0x9d4980,used=AgentVersionNew(g_sha.c_str())?A1194(0xa20040):0x9d5310;
    DWORD free=AgentVersionNew(g_sha.c_str())?A1194(0xa1e6d0):0x9d3940,witness=AgentVersionNew(g_sha.c_str())?A1194(0x1162fe0):0x10db5b0;
    if(TimeCode(total) && TimeCode(used) && TimeCode(free) && TimeCode(witness,127)) {
        value.total=((int (__fastcall*)(void*,void*))(g_base+total))((void*)state,nullptr);
        value.used=((int (__fastcall*)(void*))(g_base+used))((void*)state);
        value.free=((int (__fastcall*)(void*))(g_base+free))((void*)state);
        value.slots=ConstructionSlotsValid(value.total,value.used,value.free);
    }
    return value.named || value.slots;
}
void ConstructionStateJson(FILE* file,uintptr_t region) {
    uintptr_t state=(uintptr_t)((void* (__fastcall*)(void*))(g_base+(AgentVersionNew(g_sha.c_str())?A1194(0x1203d70):0x11771b0)))((void*)region);
    ConstructionStateInfo value;ConstructionStateRead(state,value);
    fprintf(file,",\"localized_name_available\":%s,\"state_name\":",value.named?"true":"false");
    if(value.named)ResearchJsonString(file,value.name);else fprintf(file,"null");
    fprintf(file,",\"free_shared_slots_available\":%s,\"shared_slots\":",value.slots?"true":"false");
    if(value.slots)fprintf(file,"{\"total\":%d,\"used_and_reserved\":%d,\"free\":%d}",value.total,value.used,value.free);
    else fprintf(file,"null");
}

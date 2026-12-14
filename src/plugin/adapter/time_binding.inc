#include "../SDK_RVA/console/console_cmd.h"
struct TimePlan {DWORD paused=0,toggle=0,speed=0,root=0,guard=0,network=0;};
TimePlan g_time;
BYTE g_hourObserverJump[5]={0};
bool g_hourObserverReady=false;
bool TimeCode(DWORD fn,DWORD leaf=0) {
    DWORD count=leaf?leaf:NativeFunctionBytes(fn,4096);const BYTE* disk=count?FileAt(fn,count):nullptr;
    if(!fn || !Execute(fn) || !disk)return false;
    BYTE stack[16384];
    std::vector<BYTE> heap;
    BYTE* actual=count<=sizeof(stack)?stack:(heap.resize(count),heap.data());
    if(!Read(g_base+fn,actual,count))return false;
    if(fn==AgentHourTick(g_sha.c_str()) && g_hourObserverReady && count>=5)
        return !memcmp(actual,g_hourObserverJump,5) && !memcmp(actual+5,disk+5,count-5);
    return !memcmp(actual,disk,count);
}
bool TimeBindings() {
    if(!NativeAdapter_GroupReady(NG_DIAG) || !NativeAdapter_GroupReady(NG_CONSOLE))return false;
    if(!g_time.speed) {
        uintptr_t manager=0;if(!Ptr(g_base+NativeAdapter_Symbol(NSY_CMD_MANAGER),manager))return false;
        CmdTable table={};if(!Read((void*)manager,&table,sizeof(table)) || table.count<1 || table.count>10000 || table.capacity<table.count)return false;
        DWORD handler=0;
        for(int i=0;i<table.count;++i) {
            CmdEntry entry={};if(!Read(table.data+i,&entry,sizeof(entry)))return false;
            if(entry.name.size==9 && entry.name.cap==15 && !memcmp(entry.name.u.buf,"gamespeed",9)) {
                uintptr_t offset=(uintptr_t)entry.handler-(uintptr_t)g_base;if(offset>MAXDWORD)return false;handler=(DWORD)offset;break;
            }
        }
        DWORD count=NativeFunctionBytes(handler,4096);const BYTE* code=count?FileAt(handler,count):nullptr;
        if(!code || !TimeCode(handler))return false;
        unsigned matches=0;DWORD speed=0,appRoot=0;
        const BYTE begin[]={0x8d,0x56,0xff,0x41,0xb8,1,0,0,0,0x48,0x8b,0x0d};
        for(DWORD at=0;at+21<=count;++at)if(!memcmp(code+at,begin,sizeof(begin)) && code[at+16]==0xe8) {
            int root=0,call=0;memcpy(&root,code+at+12,4);memcpy(&call,code+at+17,4);
            if(Writable(handler+at+16+root)) {++matches;speed=handler+at+21+call;appRoot=handler+at+16+root;}
        }
        if(matches!=1 || !TimeCode(speed))return false;
        DWORD toggle=NativeAdapter_Symbol(NSY_TIME_TOGGLE);const BYTE* head=FileAt(toggle,40);const BYTE* speedHead=FileAt(speed,40);
        int first=0,second=0;DWORD network=0,other=0;
        if(!head || !speedHead || memcmp(head+0x1b,"\x48\x8b\x89",3) || head[0x22]!=0xe8 ||
           memcmp(speedHead+0x1a,"\x48\x8b\x89",3) || speedHead[0x21]!=0xe8)return false;
        memcpy(&network,head+0x1e,4);memcpy(&other,speedHead+0x1d,4);memcpy(&first,head+0x23,4);memcpy(&second,speedHead+0x22,4);
        DWORD guard=toggle+0x27+first;
        if(network!=other || network>0xffff || guard!=speed+0x26+second || !TimeCode(guard))return false;
        g_time.guard=guard;g_time.network=network;
        g_time.paused=NativeAdapter_Symbol(NSY_TIME_PAUSED);g_time.toggle=NativeAdapter_Symbol(NSY_TIME_TOGGLE);g_time.speed=speed;g_time.root=appRoot;
    }
    const BYTE* getter=FileAt(g_time.paused,8);
    return getter && getter[0]==0x0f && getter[1]==0xb6 && getter[2]==0x81 && getter[7]==0xc3 &&
        TimeCode(g_time.paused,8) && TimeCode(g_time.toggle) && TimeCode(g_time.speed) && TimeCode(g_time.guard);
}
bool TimeObject(void*& object) {
    unsigned country=0;uintptr_t app=0,alias=0,table=0,paused=0,toggle=0;
    if(ReadPlayerCountry(country)!=APC_READY || !TimeBindings() || !Ptr(g_base+NativeAdapter_Symbol(NSY_APP),app) || !Ptr(g_base+g_time.root,alias) || app!=alias || !Ptr((void*)app,table) ||
       !AgentPauseSlot(g_sha.c_str()) || !AgentToggleSlot(g_sha.c_str()) ||
       !Ptr((void*)(table+AgentPauseSlot(g_sha.c_str())*8),paused) || !Ptr((void*)(table+AgentToggleSlot(g_sha.c_str())*8),toggle) || paused!=(uintptr_t)(g_base+g_time.paused) || toggle!=(uintptr_t)(g_base+g_time.toggle))return false;
    object=(void*)app;return true;
}
bool TimeReady(void* object) {
    uintptr_t network=0;
    return Ptr((BYTE*)object+g_time.network,network) && network && !((unsigned char (__fastcall*)(void*))(g_base+g_time.guard))((void*)network);
}

// Original pause_in_hours arms the hourly simulation gate, not a frame timer.
DWORD g_timeAlarm=0;
uintptr_t g_timeAlarmState=0;
bool TimeAlarmBindings() {
    if(!AgentHourTick(g_sha.c_str()) || !AgentHourGate(g_sha.c_str()) || !AgentHourAlarm(g_sha.c_str()))return false;
    if(!g_timeAlarm) {
        uintptr_t manager=0;CmdTable table={};
        if(!Ptr(g_base+NativeAdapter_Symbol(NSY_CMD_MANAGER),manager) || !Read((void*)manager,&table,sizeof(table)) ||
           table.count<1 || table.count>10000 || table.capacity<table.count)return false;
        DWORD handler=0;
        for(int i=0;i<table.count;++i) {
            CmdEntry entry={};if(!Read(table.data+i,&entry,sizeof(entry)))return false;
            if(entry.name.size==14 && entry.name.cap==15 && !memcmp(entry.name.u.buf,"pause_in_hours",14)) {
                uintptr_t offset=(uintptr_t)entry.handler-(uintptr_t)g_base;if(offset>MAXDWORD)return false;handler=(DWORD)offset;break;
            }
        }
        DWORD count=NativeFunctionBytes(handler,4096);const BYTE* code=count?FileAt(handler,count):nullptr;
        if(!code || !TimeCode(handler))return false;
        unsigned matches=0;DWORD alarm=0;
        for(DWORD at=0;at+14<=count;++at)if(code[at]==0x8b && (code[at+1]==0xd7 || code[at+1]==0xd6) && !memcmp(code+at+2,"\x48\x8b\x0d",3) && code[at+9]==0xe8) {
            int root=0,call=0;memcpy(&root,code+at+5,4);memcpy(&call,code+at+10,4);
            if(handler+at+9+root==NativeAdapter_Symbol(NSY_GAMESTATE)) {++matches;alarm=handler+at+14+call;}
        }
        if(matches!=1 || alarm!=AgentHourAlarm(g_sha.c_str())) {
            static bool reported = false;
            if(!reported){reported=true;NativeAdapter_Report("agent.time_alarm",0,"PAUSE_IN_HOURS_CALL_PATTERN_OR_RVA_MISMATCH");}
            return false;
        }
        g_timeAlarm=alarm;
    }
    const BYTE tail[]={0xf2,0x0f,0x11,0x83,0x30,9,0,0,0x89,0xbb,0x28,9,0,0};
    const BYTE gate[]={0x8b,0x87,0x28,9,0,0,0x85,0xc0,0x0f,0x8e,0x47,1,0,0,0xff,0xc8,0x89,0x87,0x28,9,0,0};
    const BYTE* setter=FileAt(g_timeAlarm+40,sizeof(tail));const BYTE* tick=FileAt(AgentHourGate(g_sha.c_str()),sizeof(gate));
    bool ok = setter && tick && !memcmp(setter,tail,sizeof(tail)) && !memcmp(tick,gate,sizeof(gate)) &&
        TimeCode(g_timeAlarm) && TimeCode(AgentHourTick(g_sha.c_str()));
    if(!ok) {
        static bool reportedBytes = false;
        if(!reportedBytes){reportedBytes=true;NativeAdapter_Report("agent.time_alarm",0,"ALARM_OR_HOUR_GATE_WITNESS_MISMATCH");}
    }
    return ok;
}
bool TimeArmHours(unsigned hours) {
    if(hours>720)return false;
    if(!hours && !g_timeAlarmState)return true;
    void* app=nullptr;uintptr_t state=0;int remaining=0;
    if(!TimeObject(app) || !TimeReady(app) || !TimeAlarmBindings() ||
       !Ptr(g_base+NativeAdapter_Symbol(NSY_GAMESTATE),state) || !Read((BYTE*)state+0x928,&remaining,sizeof(remaining)))return false;
    if(!hours && state!=g_timeAlarmState) {g_timeAlarmState=0;return false;}
    if(hours && (g_timeAlarmState || remaining!=0))return false;
    if(hours)g_timeAlarmState=state;
    ((void (__fastcall*)(void*,int))(g_base+g_timeAlarm))((void*)state,(int)hours);
    if(!Read((BYTE*)state+0x928,&remaining,sizeof(remaining)) || remaining!=(int)hours)return false;
    g_timeAlarmState=hours?state:0;return true;
}

void* HourObserverTarget() {
    return !g_hourObserverReady && TimeAlarmBindings()?g_base+AgentHourTick(g_sha.c_str()):nullptr;
}
bool HourObserverReady(void* detour) {
    BYTE jump[5],relay[14];int delta=0;uintptr_t destination=0;
    if(!detour || !Read(g_base+AgentHourTick(g_sha.c_str()),jump,5) || jump[0]!=0xe9)return false;
    memcpy(&delta,jump+1,4);uintptr_t at=(uintptr_t)(g_base+AgentHourTick(g_sha.c_str())+5)+delta;
    if(!Read((void*)at,relay,sizeof(relay)) || memcmp(relay,"\xff\x25\0\0\0\0",6))return false;
    memcpy(&destination,relay+6,8);if(destination!=(uintptr_t)detour)return false;
    DWORD count=NativeFunctionBytes(AgentHourTick(g_sha.c_str()),4096);const BYTE* disk=count?FileAt(AgentHourTick(g_sha.c_str()),count):nullptr;
    std::vector<BYTE> actual(count);if(count<5 || !disk || !Read(g_base+AgentHourTick(g_sha.c_str()),actual.data(),count) || memcmp(actual.data()+5,disk+5,count-5))return false;
    memcpy(g_hourObserverJump,jump,5);g_hourObserverReady=true;return true;
}

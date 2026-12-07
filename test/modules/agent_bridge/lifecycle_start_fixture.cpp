#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include "../../../src/plugin/adapter/native_adapter.h"
#include "../../../src/plugin/SDK_RVA/console/console_cmd.h"
static int calls,multiplayer;
static unsigned char managerBytes[256];
static void* manager=managerBytes;
static void* networkTable[3];
static void** network=networkTable;
static void* networkObject=&network;
static unsigned char __fastcall IsMultiplayer(void*) {return (unsigned char)multiplayer;}
int NativeAdapter_GroupReady(int) {return 1;}
unsigned int NativeAdapter_Symbol(int symbol) {return symbol==NSY_CMD_MANAGER?(unsigned int)((uintptr_t)&manager-(uintptr_t)GetModuleHandleW(NULL)):0;}
unsigned int NativeAdapter_Field(int field) {return field==NFL_CONSOLE_NETWORK?128:0;}
int NativeAdapter_ReadPlayerCountry(unsigned int* country) {*country=38;return APC_READY;}
void NativeAdapter_Report(const char*,int,const char*) {}
int NativeAdapter_LifecycleDiagnosticStart(void) {++calls;return 1;}
int NativeAdapter_LifecycleDiagnosticBinding(void*,void**) {return 0;}
int NativeAdapter_LifecycleDiagnosticResign(void*) {return 0;}
int ConsoleCmd_IsReadable(const void* p,size_t) {return p!=NULL;}
static void ReleaseString(CmdString*) {}
#include "../../../src/plugin/agent_bridge/lifecycle_diagnostic.inc"
static void WriteRequest(const char* value) {
    char path[4096];FILE* f=NULL;
    if(!LifecycleDiagnostic_PrivateHost(path,sizeof(path)) || fopen_s(&f,path,"wb") || !f)exit(4);
    fwrite(value,1,strlen(value),f);fclose(f);
}
int main(int argc,char** argv) {
    if(argc!=2)return 3;
    SetEnvironmentVariableA("HOI4_AGENT_BRIDGE_DIAGNOSTIC_ROOT",argv[1]);
    networkTable[2]=(void*)&IsMultiplayer;memcpy(managerBytes+128,&networkObject,sizeof(networkObject));
    g_lifecycleStage=1;WriteRequest("s");LifecycleDiagnostic_OnFrame(GetCurrentThreadId());
    if(calls!=1) {puts("NORMAL_START_NOT_DISPATCHED");return 1;}
    WriteRequest("s");LifecycleDiagnostic_OnFrame(GetCurrentThreadId());
    if(calls!=1 || g_lifecycleStage!=-1)return 2;
    g_lifecycleStage=2;WriteRequest("s");LifecycleDiagnostic_OnFrame(GetCurrentThreadId());
    if(calls!=2)return 2;
    g_lifecycleStage=3;multiplayer=1;WriteRequest("s");LifecycleDiagnostic_OnFrame(GetCurrentThreadId());
    if(calls!=2 || g_lifecycleStage!=-1)return 2;
    g_lifecycleStage=3;multiplayer=0;WriteRequest("sX");LifecycleDiagnostic_OnFrame(GetCurrentThreadId());
    if(calls!=2 || g_lifecycleStage!=-1)return 2;
    g_lifecycleStage=3;WriteRequest("s");LifecycleDiagnostic_OnFrame(GetCurrentThreadId()+1);
    if(calls!=2)return 2;
    char path[4096];LifecycleDiagnostic_PrivateHost(path,sizeof(path));
    if(GetFileAttributesA(path)==INVALID_FILE_ATTRIBUTES)return 2;
    DeleteFileA(path);
    puts("NORMAL_START_SEQUENCE_GUARDS checks=6 failed=0");return 0;
}

#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <sddl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <limits.h>
#include "observation.h"
#include "../SDK_RVA/hook/inline_hook.h"
#include "../adapter/native_adapter.h"
#include "../SDK_RVA/common/native_memory.h"
#include "../SDK_RVA/gamedate/gamedate.h"

static HANDLE g_mapping;
static AoMapping* g_view;
static LONG g_enabled;
static ULONGLONG g_last, g_revision, g_instance;
static SRWLOCK g_publishLock=SRWLOCK_INIT;
static unsigned g_loadDepth;
static uint64_t g_worldEpoch, g_actionRevision, g_researchSignature, g_constructionSignature,g_productionSignature,g_focusSignature,g_militarySignature,g_inventorySignature,g_politicsSignature,g_eventsSignature,g_advisorsSignature;
static ULONGLONG g_lastGameFrame;
static int g_worldBound, g_canBind=1, g_actionsEnabled;
static void ActionsOnFrame(void);
static void ActionOnHour(DWORD expectedThread,void* object);
static void ActionHourFailure(void);
static void CampaignLoadOnFrame(void);
static void ActionInvalidate(void);
static int ActionIdleForFrameGap(void);
static int Singleplayer(void);
static int g_loadFailed, g_worldDestroyed;
static int g_fastSimActive, g_fastSimInBurst;
static void* g_activeApp;
typedef void (__fastcall *AoDiplomaticExecFn)(void*);
static AoDiplomaticExecFn g_diplomaticExec;
static int g_diplomaticObserverTried;
static volatile LONG64 g_diplomaticWorld;
static void __fastcall ObserveDiplomaticExec(void* action) {
    NativeDiplomaticEvent event={0};uint64_t world=(uint64_t)InterlockedCompareExchange64(&g_diplomaticWorld,0,0);
    int keep=world&&NativeAdapter_ReadDiplomaticEvent(action,&event);
    g_diplomaticExec(action);
    if(keep&&world==(uint64_t)InterlockedCompareExchange64(&g_diplomaticWorld,0,0))NativeAdapter_RecordDiplomaticEvent(&event,world,GameDate_GetRaw());
}
static void InstallDiplomaticObserver(void) {
    if(g_diplomaticObserverTried||g_enabled!=1||!g_view||!(g_view->snapshot.flags&AO_TIME_READY))return;
    {void* target=NativeAdapter_DiplomaticObserverTarget();int ready=target&&InlineHook_InstallInto(target,ObserveDiplomaticExec,(void**)&g_diplomaticExec);g_diplomaticObserverTried=1;NativeAdapter_DiplomaticObserverReady(ready);}
}
typedef void (__fastcall *AoDecisionExecFn)(void*);
static AoDecisionExecFn g_decisionExec;
static int g_decisionObserverTried;
static void __fastcall ObserveDecisionExec(void* command) {
    unsigned country=0;unsigned long long object=0;uint64_t world=(uint64_t)InterlockedCompareExchange64(&g_diplomaticWorld,0,0);
    int keep=world&&NativeAdapter_ReadDecisionEvent(command,&country,&object);g_decisionExec(command);
    if(keep&&world==(uint64_t)InterlockedCompareExchange64(&g_diplomaticWorld,0,0))NativeAdapter_RecordDecisionEvent(country,object,world);
}
static void InstallDecisionObserver(void) {
    if(g_decisionObserverTried||g_enabled!=1||!g_view||!(g_view->snapshot.flags&AO_TIME_READY))return;
    {void* target=NativeAdapter_DecisionObserverTarget();int ready=target&&InlineHook_InstallInto(target,ObserveDecisionExec,(void**)&g_decisionExec);g_decisionObserverTried=1;NativeAdapter_DecisionObserverReady(ready);}
}

// Diagnostic observer only: no pause, action, snapshot publication or world mutation.
typedef uintptr_t (__fastcall *AoHourFn)(void*);
static AoHourFn g_hourOriginal;
static int g_hourObserverTried;
static LONG g_hourTraceCount;
static int g_hourTraceEnabled;
static DWORD g_hourFrameThread;
static uintptr_t __fastcall ObserveHour(void* object) {
    int before=-1,after=-1;uintptr_t result;
    __try {before=GameDate_GetRaw();} __except(EXCEPTION_EXECUTE_HANDLER) {}
    result=g_hourOriginal(object);
    __try {after=GameDate_GetRaw();} __except(EXCEPTION_EXECUTE_HANDLER) {}
    __try {ActionOnHour(g_hourFrameThread,object);} __except(EXCEPTION_EXECUTE_HANDLER) {ActionHourFailure();}
    if(g_hourTraceEnabled && InterlockedIncrement(&g_hourTraceCount)<=512) {
        char exe[4096],path[4352];FILE* f=NULL;
        if(GetModuleFileNameA(NULL,exe,sizeof(exe)) && strrchr(exe,'\\')) {
            *strrchr(exe,'\\')=0;
            _snprintf_s(path,sizeof(path),_TRUNCATE,"%s\\reports\\hour-boundary-%lu.csv",exe,GetCurrentProcessId());
            if(!fopen_s(&f,path,"ab") && f) {
                fprintf(f,"%llu,%lu,%lu,%d,%d,%d\n",GetTickCount64(),GetCurrentThreadId(),g_hourFrameThread,before,after,object==(void*)GameDate_GameState());fclose(f);
            }
        }
    }
    return result;
}
static void InstallHourDiagnostic(DWORD expectedThread) {
    char enabled[8];void* target;int ready;
    if(g_hourObserverTried || g_enabled!=1 || g_actionsEnabled!=1 || !g_view || !(g_view->snapshot.flags&AO_TIME_READY))return;
    g_hourTraceEnabled=GetEnvironmentVariableA("HOI4_AGENT_BRIDGE_HOUR_TRACE",enabled,sizeof(enabled))==1 && enabled[0]=='1';
    g_hourObserverTried=1;g_hourFrameThread=expectedThread;target=NativeAdapter_HourObserverTarget();
    ready=target && InlineHook_InstallInto(target,ObserveHour,(void**)&g_hourOriginal);
    if(ready && !NativeAdapter_HourObserverReady(ObserveHour)) {InlineHook_Remove(target);ready=0;}
    NativeAdapter_Report("agent.time.hour_boundary_diagnostic",ready,ready?"ATTESTED_HOUR_OBSERVER_WITH_GUARDED_WAIT":"HOUR_OBSERVER_UNAVAILABLE");
}

typedef void* (__fastcall *AoDestroyFn)(void*);
static AoDestroyFn g_destroy;
typedef unsigned char (__fastcall *AoLoadFn)(void*,void*,void*);
static AoLoadFn g_load;
static void PublishInvalidLoad(void) {
    AoSnapshot snapshot={0};
    InterlockedExchange64(&g_diplomaticWorld,0);NativeAdapter_DiplomacyWorld(0);NativeAdapter_DecisionWorld(0);
    if(!g_view)return;
    snapshot.magic=AO_MAGIC;snapshot.version=AO_VERSION;snapshot.bytes=sizeof(snapshot);
    snapshot.pid=GetCurrentProcessId();snapshot.instance=g_instance;
    snapshot.revision=++g_revision;snapshot.published_ms=GetTickCount64();
    snapshot.thread=GetCurrentThreadId();snapshot.reason=g_loadDepth?AO_LOADING:g_loadFailed?AO_LOAD_FAILED:AO_WORLD_EXITED;
    snapshot.country_reason=APC_WORLD_UNAVAILABLE;snapshot.action_revision=++g_actionRevision;
    InterlockedIncrement(&g_view->sequence);MemoryBarrier();
    memcpy(&g_view->snapshot,&snapshot,sizeof(snapshot));MemoryBarrier();
    InterlockedIncrement(&g_view->sequence);
}
static unsigned char __fastcall ObserveLoad(void* loader,void* info,void* slot) {
    unsigned char result;
    AcquireSRWLockExclusive(&g_publishLock);
    ++g_loadDepth;g_worldBound=0;ActionInvalidate();PublishInvalidLoad();
    ReleaseSRWLockExclusive(&g_publishLock);
    NativeAdapter_Report("agent.observation.load_event",0,"NATIVE_LOAD_ENTER");
    result=g_load(loader,info,slot);
    AcquireSRWLockExclusive(&g_publishLock);
    if(!result)g_loadFailed=1;
    if(g_loadDepth)--g_loadDepth;
    if(!g_loadDepth && result) {g_loadFailed=0;++g_worldEpoch;g_canBind=1;}
    if(g_loadDepth || g_loadFailed)PublishInvalidLoad();
    g_last=0;
    ReleaseSRWLockExclusive(&g_publishLock);
    NativeAdapter_Report("agent.observation.load_event",result!=0,result?"NATIVE_LOAD_RETURN_TRUE":"NATIVE_LOAD_RETURN_FALSE");
    return result;
}
static void* __fastcall ObserveDestroy(void* object) {
    int relevant=0;
    AcquireSRWLockExclusive(&g_publishLock);
    if(object==g_activeApp) {relevant=1;g_activeApp=NULL;g_worldDestroyed=1;g_worldBound=0;g_canBind=1;ActionInvalidate();PublishInvalidLoad();}
    ReleaseSRWLockExclusive(&g_publishLock);
    if(relevant)NativeAdapter_Report("agent.observation.destroy_event",0,"NATIVE_INGAME_DESTROY_ENTER");
    return g_destroy(object);
}
int AgentObservation_InstallLoadBoundary(void) {
    void* load=NativeAdapter_ObservationLoadTarget();void* destroy=NativeAdapter_ObservationDestroyTarget();
    int ok=load && destroy && InlineHook_InstallInto(load,ObserveLoad,(void**)&g_load);
    if(ok && !InlineHook_InstallInto(destroy,ObserveDestroy,(void**)&g_destroy)) {InlineHook_Remove(load);ok=0;}
    NativeAdapter_Report("agent.observation.load_boundary",ok,ok?"LOAD_INVALIDATION_HOOK_INSTALLED":"LOAD_BOUNDARY_UNAVAILABLE");
    NativeAdapter_Report("agent.observation.destroy_boundary",ok,ok?"INGAME_DESTROY_HOOK_INSTALLED":"DESTROY_BOUNDARY_UNAVAILABLE");
    return ok;
}
void AgentObservation_OnGameFrame(DWORD expectedThread,void* object) {
    unsigned country=0;
    if(!expectedThread || GetCurrentThreadId()!=expectedThread)return;
    AcquireSRWLockExclusive(&g_publishLock);
    if(g_worldBound && !g_canBind && g_lastGameFrame && GetTickCount64()-g_lastGameFrame>2000) {
        unsigned paused=0,firstCountry=0,secondCountry=0;unsigned char* firstState=NULL;int firstRaw=-1;
        g_worldBound=0;
        /* A stalled idle session is a new identity, never an implicit retry. */
        __try {
            if(ActionIdleForFrameGap() && g_actionsEnabled>=0 && g_activeApp && object==g_activeApp &&
               !g_loadDepth && !g_loadFailed && !g_worldDestroyed && g_worldEpoch && g_worldEpoch!=UINT64_MAX &&
               NativeAdapter_IsCurrentApp(object) && Singleplayer()==1 && NativeAdapter_TimeCanControl() &&
               NativeAdapter_TimeRead(&paused) && paused==1 && NativeAdapter_ReadPlayerCountry(&firstCountry)==APC_READY &&
               (firstState=GameDate_GameState())!=NULL && (firstRaw=GameDate_GetRaw())>=0 &&
               firstState==GameDate_GameState() && firstRaw==GameDate_GetRaw() &&
               NativeAdapter_ReadPlayerCountry(&secondCountry)==APC_READY && firstCountry==secondCountry) {
                ++g_worldEpoch;g_canBind=1;
                NativeAdapter_Report("agent.observation.frame_gap",1,"PAUSED_IDLE_NEW_WORLD_EPOCH");
            }
        } __except(EXCEPTION_EXECUTE_HANDLER) {}
    }
    g_lastGameFrame=GetTickCount64();
    if(NativeAdapter_IsCurrentApp(object) && (!g_worldDestroyed || NativeAdapter_ReadPlayerCountry(&country)==APC_READY)) {
        if(g_activeApp && g_activeApp!=object && !g_canBind)g_worldBound=0;
        else if(g_canBind && !g_loadDepth && !g_loadFailed) {
            if(!g_worldEpoch || g_worldDestroyed)++g_worldEpoch;
            g_activeApp=object;g_worldDestroyed=0;g_worldBound=1;g_canBind=0;
        }
    }
    ReleaseSRWLockExclusive(&g_publishLock);
    AgentObservation_OnGameThread(expectedThread);
    InstallDiplomaticObserver();InstallDecisionObserver();InstallHourDiagnostic(expectedThread);
    AcquireSRWLockExclusive(&g_publishLock);
    __try {
        ActionsOnFrame();
        if(g_worldBound && !g_canBind && !g_loadDepth && !g_loadFailed && !g_worldDestroyed)
            g_lastGameFrame=GetTickCount64();
    }
    __except(EXCEPTION_EXECUTE_HANDLER) {g_actionsEnabled=-1;g_worldBound=0;}
    ReleaseSRWLockExclusive(&g_publishLock);
    // Native load re-enters ObserveLoad, which acquires this lock itself.
    __try {CampaignLoadOnFrame();}
    __except(EXCEPTION_EXECUTE_HANDLER) {g_actionsEnabled=-1;g_worldBound=0;}
}

static int OpenObservation(void) {
    HANDLE token = NULL;
    DWORD bytes = 0;
    TOKEN_USER* user = NULL;
    LPWSTR sid = NULL;
    PSECURITY_DESCRIPTOR descriptor = NULL;
    SECURITY_ATTRIBUTES security = {sizeof(security), NULL, FALSE};
    wchar_t name[128], acl[256];
    FILETIME created, exited, kernel, elapsed;
    int ok = 0;
    if (!GetProcessTimes(GetCurrentProcess(), &created, &exited, &kernel, &elapsed)) return 0;
    g_instance = ((ULONGLONG)created.dwHighDateTime << 32) | created.dwLowDateTime;
    if (!OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &token)) return 0;
    GetTokenInformation(token, TokenUser, NULL, 0, &bytes);
    if (!bytes || bytes > 65536) goto done;
    user = (TOKEN_USER*)HeapAlloc(GetProcessHeap(), 0, bytes);
    if (!user || !GetTokenInformation(token, TokenUser, user, bytes, &bytes) ||
        !ConvertSidToStringSidW(user->User.Sid, &sid)) goto done;
    if (_snwprintf_s(acl, _countof(acl), _TRUNCATE, L"D:P(A;;GR;;;%s)", sid) < 0 ||
        !ConvertStringSecurityDescriptorToSecurityDescriptorW(acl, SDDL_REVISION_1, &descriptor, NULL)) goto done;
    security.lpSecurityDescriptor = descriptor;
    _snwprintf_s(name, _countof(name), _TRUNCATE, L"Local\\HOI4-Agent-Bridge-observation-v3-%lu", GetCurrentProcessId());
    g_mapping = CreateFileMappingW(INVALID_HANDLE_VALUE, &security, PAGE_READWRITE, 0, sizeof(AoMapping), name);
    if (!g_mapping || GetLastError() == ERROR_ALREADY_EXISTS) goto done;
    g_view = (AoMapping*)MapViewOfFile(g_mapping, FILE_MAP_WRITE, 0, 0, sizeof(AoMapping));
    if (!g_view) goto done;
    memset(g_view, 0, sizeof(*g_view));
    ok = 1;
done:
    if (!ok && g_mapping) { CloseHandle(g_mapping); g_mapping = NULL; }
    if (descriptor) LocalFree(descriptor);
    if (sid) LocalFree(sid);
    if (user) HeapFree(GetProcessHeap(), 0, user);
    CloseHandle(token);
    return ok;
}

static int Singleplayer(void) {
    typedef unsigned char (__fastcall *Predicate)(void*);
    unsigned char* base = (unsigned char*)GetModuleHandleW(NULL);
    DWORD managerRva = NativeAdapter_Symbol(NSY_CMD_MANAGER);
    DWORD offset = NativeAdapter_Field(NFL_CONSOLE_NETWORK);
    void* manager;
    void* network;
    void** table;
    if (!NativeAdapter_GroupReady(NG_CONSOLE) || !managerRva || !offset ||
        !NativeMemory_IsReadable(base + managerRva, sizeof(void*))) return -1;
    manager = *(void**)(base + managerRva);
    if (!manager || !NativeMemory_IsReadable((char*)manager + offset, sizeof(void*))) return -1;
    network = *(void**)((char*)manager + offset);
    if (!network || !NativeMemory_IsReadable(network, sizeof(void*))) return -1;
    table = *(void***)network;
    if (!NativeMemory_IsReadable(table, 3 * sizeof(void*)) || !NativeMemory_IsReadable(table[2], 1)) return -1;
    return ((Predicate)table[2])(network) ? 0 : 1;
}

static void Capture(AoSnapshot* out) {
    unsigned char* state;
    int mode, raw, y, m, d, h;
    unsigned i;
    out->reason = AO_UNSUPPORTED;
    for (i = 0; i < NG_COUNT && i < 32; ++i) if (NativeAdapter_GroupReady(i)) out->groups |= 1u << i;
    if (!NativeAdapter_GroupReady(NG_CORE) ||
        (!NativeAdapter_GroupReady(NG_BRIDGE) &&
         !(NativeAdapter_ObserverRestricted() && NativeAdapter_GroupReady(NG_DIAG))) ||
        !NativeAdapter_GroupReady(NG_GAMEDATE)) return;
    mode = Singleplayer();
    out->reason = AO_MODE_UNAVAILABLE;
    if (mode < 0) return;
    out->flags |= AO_MODE_KNOWN;
    out->reason = AO_MULTIPLAYER;
    if (!mode) return;
    out->flags |= AO_SINGLEPLAYER;
    state = GameDate_GameState();
    out->reason = AO_WORLD_UNAVAILABLE;
    if (!state) return;
    raw = GameDate_GetRaw();
    out->reason = AO_DATE_UNAVAILABLE;
    if (raw < 0 || !GameDate_DecodeRaw(raw, &y, &m, &d, &h) ||
        y < 1 || y > 9999 || m < 1 || m > 12 || d < 1 || d > 31 || h < 0 || h > 23) return;
    out->reason = AO_INCONSISTENT;
    if (state != GameDate_GameState() || raw != GameDate_GetRaw() || Singleplayer() != mode) return;
    out->raw = raw; out->year = y; out->month = m; out->day = d; out->hour = AgentObservation_GameHour(h);
    out->flags |= AO_DATE;
    out->reason = AO_OK;
    out->country_reason = NativeAdapter_ReadPlayerCountry(&out->country);
    if(out->country_reason == APC_READY) {
        unsigned int again=0;
        if(NativeAdapter_ReadPlayerCountry(&again)!=APC_READY || again!=out->country ||
            state!=GameDate_GameState() || raw!=GameDate_GetRaw()) {
            out->country=0;out->country_reason=APC_INCONSISTENT;
        } else out->flags |= AO_COUNTRY;
    }
}

static void ObservationPublishLocked(DWORD expectedThread) {
    AoSnapshot snapshot={0};ULONGLONG now=GetTickCount64();
    snapshot.magic = AO_MAGIC; snapshot.version = AO_VERSION; snapshot.bytes = sizeof(snapshot);
    snapshot.pid = GetCurrentProcessId(); snapshot.instance = g_instance;
    snapshot.revision = ++g_revision; snapshot.published_ms = now; snapshot.thread = expectedThread; snapshot.country_reason = APC_BINDING_UNAVAILABLE;
    __try { Capture(&snapshot); }
    __except(EXCEPTION_EXECUTE_HANDLER) { snapshot.flags = 0; snapshot.country = 0; snapshot.country_reason = APC_UNREADABLE; snapshot.reason = AO_NATIVE_FAULT; }
    if(g_worldBound && (snapshot.flags&AO_COUNTRY)) {snapshot.world_epoch=g_worldEpoch;snapshot.flags|=AO_WORLD;}
    InterlockedExchange64(&g_diplomaticWorld,(LONG64)snapshot.world_epoch);NativeAdapter_DiplomacyWorld(snapshot.world_epoch);NativeAdapter_DecisionWorld(snapshot.world_epoch);
    __try {
        if((snapshot.flags&AO_WORLD) && NativeAdapter_TimeRead(&snapshot.paused)) {
            snapshot.flags|=AO_TIME;
            if(NativeAdapter_TimeCanControl()) {snapshot.flags|=AO_TIME_READY;if(g_actionsEnabled==1 &&
                (!NativeAdapter_ObserverRestricted() || NativeAdapter_LimitedPlayerReady()))snapshot.flags|=AO_ACTIONS;}
        }else snapshot.time_reason=1;
    }__except(EXCEPTION_EXECUTE_HANDLER) {snapshot.flags&=~(AO_TIME|AO_TIME_READY|AO_ACTIONS);snapshot.paused=0;snapshot.time_reason=2;}
    __try {
        unsigned long long signature=0;
        if((snapshot.flags&AO_WORLD) && NativeAdapter_ResearchSignature(&signature)) {
            if(signature!=g_researchSignature) {++g_actionRevision;g_researchSignature=signature;}
            if(g_actionsEnabled==1)snapshot.flags|=AO_RESEARCH;
        }
    }__except(EXCEPTION_EXECUTE_HANDLER) {}
    __try {
        unsigned long long signature=0;
        if((snapshot.flags&AO_WORLD) && NativeAdapter_ConstructionSignature(&signature)) {
            if(signature!=g_constructionSignature) {++g_actionRevision;g_constructionSignature=signature;}
            if(g_actionsEnabled==1)snapshot.flags|=AO_CONSTRUCTION;
        }
    }__except(EXCEPTION_EXECUTE_HANDLER) {}
    __try {
        unsigned long long signature=0;
        if((snapshot.flags&AO_WORLD) && NativeAdapter_ProductionSignature(&signature)) {
            if(signature!=g_productionSignature){++g_actionRevision;g_productionSignature=signature;}
            if(g_actionsEnabled==1)snapshot.flags|=AO_PRODUCTION;
        }
    }__except(EXCEPTION_EXECUTE_HANDLER) {}
    __try {unsigned long long signature=0;if((snapshot.flags&AO_WORLD)&&NativeAdapter_FocusSignature(&signature)){
        if(signature!=g_focusSignature){++g_actionRevision;g_focusSignature=signature;}if(g_actionsEnabled==1)snapshot.flags|=AO_FOCUS;
    }}__except(EXCEPTION_EXECUTE_HANDLER) {}
    __try {unsigned long long signature=0;if((snapshot.flags&AO_WORLD)&&NativeAdapter_MilitarySignature(&signature)){if(signature!=g_militarySignature){++g_actionRevision;g_militarySignature=signature;}if(g_actionsEnabled==1)snapshot.flags|=AO_MILITARY;}}__except(EXCEPTION_EXECUTE_HANDLER) {}
    __try {if((snapshot.flags&AO_MILITARY)&&NativeAdapter_MovementReady())snapshot.flags|=AO_MOVEMENT;}__except(EXCEPTION_EXECUTE_HANDLER) {}
    __try {if((snapshot.flags&AO_MILITARY) && NativeAdapter_MilitaryCancelReady())snapshot.flags|=AO_MILITARY_CANCEL;}__except(EXCEPTION_EXECUTE_HANDLER) {}
    __try {if((snapshot.flags&AO_MILITARY) && NativeAdapter_MilitaryOrdinaryReady())snapshot.flags|=AO_ORDINARY_MOVE;}__except(EXCEPTION_EXECUTE_HANDLER) {}
    __try {if((snapshot.flags&AO_ACTIONS) && g_load && NativeAdapter_CampaignLoadReady())snapshot.flags|=AO_CAMPAIGN_LOAD;}__except(EXCEPTION_EXECUTE_HANDLER) {}
    __try {if((snapshot.flags&AO_ACTIONS) && NativeAdapter_CampaignSaveReady())snapshot.flags|=AO_CAMPAIGN_SAVE|AO_CAMPAIGN_CATALOG;}__except(EXCEPTION_EXECUTE_HANDLER) {}
    __try {unsigned long long signature=0;if((snapshot.flags&AO_WORLD)&&NativeAdapter_InventorySignature(&signature)){if(signature!=g_inventorySignature){++g_actionRevision;g_inventorySignature=signature;}if(g_actionsEnabled==1)snapshot.flags|=AO_INVENTORY;}}__except(EXCEPTION_EXECUTE_HANDLER) {}
    __try {unsigned long long signature=0;if((snapshot.flags&AO_WORLD) && NativeAdapter_PoliticsSignature(&signature)){if(signature!=g_politicsSignature){++g_actionRevision;g_politicsSignature=signature;}if(g_actionsEnabled==1)snapshot.flags|=AO_POLITICS;}}__except(EXCEPTION_EXECUTE_HANDLER) {}
    __try {unsigned long long signature=0;if((snapshot.flags&AO_WORLD) && NativeAdapter_EventsSignature(&signature)){if(signature!=g_eventsSignature){++g_actionRevision;g_eventsSignature=signature;}if(g_actionsEnabled==1)snapshot.flags|=AO_EVENTS;}}__except(EXCEPTION_EXECUTE_HANDLER) {}
    __try {unsigned long long signature=0;if((snapshot.flags&AO_POLITICS) && NativeAdapter_AdvisorsSignature(&signature)){if(signature!=g_advisorsSignature){++g_actionRevision;g_advisorsSignature=signature;}if(g_actionsEnabled==1)snapshot.flags|=AO_ADVISORS;}}__except(EXCEPTION_EXECUTE_HANDLER) {}
    __try {if((snapshot.flags&AO_PRODUCTION)&&NativeAdapter_TradeReady())snapshot.flags|=AO_TRADE;}__except(EXCEPTION_EXECUTE_HANDLER) {}
    __try {if((snapshot.flags&AO_TRADE)&&NativeAdapter_TradeManageReady())snapshot.flags|=AO_TRADE_MANAGE;}__except(EXCEPTION_EXECUTE_HANDLER) {}
    __try {if((snapshot.flags&AO_MILITARY)&&NativeAdapter_UnitLogisticsReady())snapshot.flags|=AO_UNIT_LOGISTICS;}__except(EXCEPTION_EXECUTE_HANDLER) {}
    __try {if((snapshot.flags&AO_MILITARY)&&NativeAdapter_ExerciseReady())snapshot.flags|=AO_EXERCISE;}__except(EXCEPTION_EXECUTE_HANDLER) {}
    __try {if((snapshot.flags&AO_POLITICS)&&NativeAdapter_DiplomacyReady())snapshot.flags|=AO_DIPLOMACY;}__except(EXCEPTION_EXECUTE_HANDLER) {}
    __try {if((snapshot.flags&AO_DIPLOMACY)&&NativeAdapter_DiplomacyStopReady())snapshot.flags|=AO_DIPLOMACY_STOP;}__except(EXCEPTION_EXECUTE_HANDLER) {}
    if(snapshot.flags&AO_MILITARY)snapshot.flags|=AO_FULL_UNIT_IDS;
    __try {if((snapshot.flags&AO_MILITARY)&&NativeAdapter_TrainingReady())snapshot.flags|=AO_TRAINING;}__except(EXCEPTION_EXECUTE_HANDLER) {}
    __try {if((snapshot.flags&AO_TRAINING)&&NativeAdapter_DeploymentReady())snapshot.flags|=AO_DEPLOYMENT;}__except(EXCEPTION_EXECUTE_HANDLER) {}
    if(!g_actionRevision || snapshot.raw!=g_view->snapshot.raw || snapshot.country!=g_view->snapshot.country ||
       snapshot.flags!=g_view->snapshot.flags || snapshot.world_epoch!=g_view->snapshot.world_epoch || snapshot.paused!=g_view->snapshot.paused)++g_actionRevision;
    snapshot.action_revision=g_actionRevision;
    InterlockedIncrement(&g_view->sequence);
    MemoryBarrier();
    memcpy(&g_view->snapshot, &snapshot, sizeof(snapshot));
    MemoryBarrier();
    InterlockedIncrement(&g_view->sequence);
    g_last = GetTickCount64();

}

static int ReadBridgeConfigValue(const char* key, char* out, size_t outCap) {
    char exe[4096], path[4096], line[4096];
    FILE* f = NULL;
    size_t klen, len;
    char* slash;
    if (!key || !out || !outCap) return 0;
    out[0] = 0;
    if (!GetModuleFileNameA(NULL, exe, sizeof(exe))) return 0;
    slash = strrchr(exe, '\\');
    if (!slash) return 0;
    *slash = 0;
    if (_snprintf_s(path, sizeof(path), _TRUNCATE, "%s\\hoi4mcpagent\\bridge.cfg", exe) < 0) return 0;
    if (fopen_s(&f, path, "rb") || !f) return 0;
    klen = strlen(key);
    while (fgets(line, sizeof(line), f)) {
        len = strlen(line);
        while (len && (line[len - 1] == '\r' || line[len - 1] == '\n' || line[len - 1] == ' ' || line[len - 1] == '\t')) line[--len] = 0;
        if (!line[0] || line[0] == '#') continue;
        if (!_strnicmp(line, key, klen) && line[klen] == '=') {
            const char* val = line + klen + 1;
            while (*val == ' ' || *val == '\t') ++val;
            if (strlen(val) >= outCap) { fclose(f); return 0; }
            strcpy_s(out, outCap, val);
            fclose(f);
            return 1;
        }
    }
    fclose(f);
    return 0;
}

static LONG ObservationEnvOrConfigEnabled(void) {
    wchar_t enabled[4];
    char cfgVal[32];
    DWORD len;
    SetLastError(0);
    len = GetEnvironmentVariableW(L"HOI4_AGENT_BRIDGE_READONLY", enabled, _countof(enabled));
    if (len > 0 || GetLastError() != ERROR_ENVVAR_NOT_FOUND) {
        return (len == 1 && enabled[0] == L'1') ? 1 : -1;
    }
    if (ReadBridgeConfigValue("enabled", cfgVal, sizeof(cfgVal)) && strcmp(cfgVal, "1") == 0) {
        return 1;
    }
    return -1;
}

void AgentObservation_OnGameThread(DWORD expectedThread) {
    ULONGLONG now;
    if (!expectedThread || GetCurrentThreadId() != expectedThread) return;
    AcquireSRWLockExclusive(&g_publishLock);
    if (!g_enabled) {
        g_enabled = ObservationEnvOrConfigEnabled();
        if (g_enabled == 1 && !OpenObservation()) g_enabled = -1;
    }
    if (g_enabled != 1) {ReleaseSRWLockExclusive(&g_publishLock);return;}
    now = GetTickCount64();
    if (g_revision && now - g_last < (g_fastSimActive ? 1000u : 200u)) {ReleaseSRWLockExclusive(&g_publishLock);return;}
    if(g_loadDepth || g_loadFailed || g_worldDestroyed) {
        PublishInvalidLoad();g_last=now;ReleaseSRWLockExclusive(&g_publishLock);return;
    }
    ObservationPublishLocked(expectedThread);
    ReleaseSRWLockExclusive(&g_publishLock);
}

#include "actions.inc"

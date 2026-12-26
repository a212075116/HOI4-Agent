#include "selection_protocol.h"
#include "action_protocol.h"
#include "wait_completion_policy.h"
static char g_actionRoot[4096];
static char g_actionUser[4096];
static AaRequest g_pendingAction;
static AaRequest g_campaignLoad;
static unsigned g_campaignPhase;
static int g_campaignBefore;
static HANDLE g_campaignFile=INVALID_HANDLE_VALUE;
static int g_actionBefore;
static uint64_t g_lastActionId;
static unsigned g_eventStop;
static AaWaitHeader g_waitHeader;
static NativeWaitWatch g_waitWatches[AW_MAX_WATCHES];
static unsigned g_waitReason,g_waitChecks,g_waitLostProv;
static unsigned long long g_waitUnit;
static int g_waitInitial,g_waitLastRaw;
static ULONGLONG g_waitFinalSince;
static int g_autoCloseWaitState;
static ULONGLONG g_autoCloseSince;
static volatile LONG g_waitHourFault;
static int ReadWaitConfig(const AaRequest* request) {
    char path[4352], spath[4352];FILE* f=NULL;FILE* sf=NULL;unsigned char bytes[32+AW_MAX_WATCHES*16];size_t n;int extra;
    static unsigned stateBuf[4096];unsigned stateCount=0;int filterActive=0;
    _snprintf_s(path,sizeof(path),_TRUNCATE,"%s\\wait-%lu-%016llx.config",g_actionRoot,GetCurrentProcessId(),request->id);
    if(fopen_s(&f,path,"rb")||!f)return 0;n=fread(bytes,1,sizeof(bytes),f);extra=fgetc(f);fclose(f);DeleteFileA(path);
    if(n<32 || extra!=EOF)return 0;
    _snprintf_s(spath,sizeof(spath),_TRUNCATE,"%s\\wait-guarded-states-%lu.txt",g_actionRoot,GetCurrentProcessId());
    if(!fopen_s(&sf,spath,"rb")&&sf) {
        int ch;unsigned cur=0;int inNum=0;filterActive=1;
        while((ch=fgetc(sf))!=EOF) {
            if(ch>='0' && ch<='9') {
                cur=inNum?(cur*10u+(unsigned)(ch-'0')):(unsigned)(ch-'0');
                inNum=1;if(cur>99999u)cur=99999u;
            } else if(inNum) {
                if(cur>=1u && cur<=99999u && stateCount<4096)stateBuf[stateCount++]=cur;
                cur=0;inNum=0;
            }
        }
        if(inNum && cur>=1u && cur<=99999u && stateCount<4096)stateBuf[stateCount++]=cur;
        fclose(sf);
    }
    {AaWaitHeader h;memcpy(&h,bytes,32);if(!AwValid(&h,(const NativeWaitWatch*)(bytes+32),(unsigned)n,request->id,request->world) ||
        (NativeAdapter_ObserverRestricted() && (h.flags&7)!=7) ||
        !NativeAdapter_WaitPrepareFiltered(h.flags,stateCount?stateBuf:NULL,stateCount,filterActive))return 0;
     g_waitHeader=h;memcpy(g_waitWatches,bytes+32,h.count*16);g_waitReason=0;g_waitUnit=0;g_waitChecks=0;g_waitLostProv=0;g_waitInitial=0;g_waitLastRaw=GameDate_GetRaw();g_waitFinalSince=0;InterlockedExchange(&g_waitHourFault,0);}
    return 1;
}
static unsigned long long g_selectedUnits[OS_MAX_UNITS];static unsigned g_selectedCount;
static int ReadSelectedUnits(const AaRequest* request){
    char path[4352];FILE* f=NULL;unsigned char bytes[OS_HEADER_BYTES+OS_MAX_UNITS*8];OsHeader h;size_t n;int extra;
    _snprintf_s(path,sizeof(path),_TRUNCATE,"%s\\offensive-%lu-%016llx.selection",g_actionRoot,GetCurrentProcessId(),request->id);
    if(fopen_s(&f,path,"rb")||!f)return 0;n=fread(bytes,1,sizeof(bytes),f);extra=fgetc(f);fclose(f);DeleteFileA(path);
    if(n<OS_HEADER_BYTES||extra!=EOF)return 0;memcpy(&h,bytes,OS_HEADER_BYTES);if(h.count>OS_MAX_UNITS||n!=OS_HEADER_BYTES+h.count*8u)return 0;
    memcpy(g_selectedUnits,bytes+OS_HEADER_BYTES,h.count*8u);if(!OsValid(&h,g_selectedUnits,(unsigned)n,request->id,request->instance,request->world,request->revision,request->hours,request->reserved))return 0;g_selectedCount=h.count;return 1;
}
static int ReadIdListFile(const AaRequest* request,const char* prefix,const char* ext,unsigned* out,unsigned maxOut,unsigned* outCount){
    char path[4352];FILE* f=NULL;int ch;unsigned cur=0,n=0;int inNum=0;
    if(!request||!prefix||!ext||!out||!maxOut||!outCount)return 0;
    *outCount=0;
    _snprintf_s(path,sizeof(path),_TRUNCATE,"%s\\%s-%lu-%016llx.%s",g_actionRoot,prefix,GetCurrentProcessId(),request->id,ext);
    if(fopen_s(&f,path,"rb")||!f)return 0;
    while((ch=fgetc(f))!=EOF){
        if(ch>='0'&&ch<='9'){cur=inNum?(cur*10u+(unsigned)(ch-'0')):(unsigned)(ch-'0');inNum=1;if(cur>100000u)cur=100001u;}
        else if(inNum){if(cur<1u||cur>100000u||n>=maxOut){fclose(f);DeleteFileA(path);return 0;}out[n++]=cur;cur=0;inNum=0;}
    }
    if(inNum){if(cur<1u||cur>100000u||n>=maxOut){fclose(f);DeleteFileA(path);return 0;}out[n++]=cur;}
    fclose(f);DeleteFileA(path);*outCount=n;return n>0?1:0;
}
static int g_eventStopRaw;
static ULONGLONG g_eventStableSince;
#include "campaign_storage.inc"
static void NormalizeWindowsPath(char* path) {
    size_t n, i;
    if (!path) return;
    n = strlen(path);
    while (n && (path[n - 1] == '\r' || path[n - 1] == '\n' || path[n - 1] == ' ' || path[n - 1] == '\t')) path[--n] = 0;
    for (i = 0; i < n; ++i) if (path[i] == '/') path[i] = '\\';
    while (n > 3 && path[n - 1] == '\\') path[--n] = 0;
}
static int EnsureRealHostReportsDir(const char* root, const char* sessDir, char* outReports, size_t outCap) {
    char baseReports[4096];
    HANDLE h;
    if (_snprintf_s(baseReports, sizeof(baseReports), _TRUNCATE, "%s\\test\\reports", root) < 0) return 0;
    h = CampaignDirectoryHandle(baseReports);
    if (h == INVALID_HANDLE_VALUE) return 0;
    CloseHandle(h);
    if (!CreateDirectoryA(sessDir, NULL) && GetLastError() != ERROR_ALREADY_EXISTS) return 0;
    h = CampaignDirectoryHandle(sessDir);
    if (h == INVALID_HANDLE_VALUE) return 0;
    CloseHandle(h);
    if (_snprintf_s(outReports, outCap, _TRUNCATE, "%s\\reports", sessDir) < 0) return 0;
    if (!CreateDirectoryA(outReports, NULL) && GetLastError() != ERROR_ALREADY_EXISTS) return 0;
    h = CampaignDirectoryHandle(outReports);
    if (h == INVALID_HANDLE_VALUE) return 0;
    CloseHandle(h);
    return 1;
}
static int IsRegularNonReparseFile(const char* path) {
    BY_HANDLE_FILE_INFORMATION info;
    HANDLE h;
    if (!path || !path[0]) return 0;
    h = CreateFileA(path, FILE_READ_ATTRIBUTES, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL, OPEN_EXISTING, FILE_FLAG_OPEN_REPARSE_POINT, NULL);
    if (h == INVALID_HANDLE_VALUE) return 0;
    if (!GetFileInformationByHandle(h, &info) ||
        (info.dwFileAttributes & (FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_REPARSE_POINT))) {
        CloseHandle(h);
        return 0;
    }
    CloseHandle(h);
    return 1;
}
static int ValidBridgeActionRoot(const char* root) {
    char marker[4096];
    HANDLE h;
    size_t len;
    if (!root || !root[0] || strstr(root, "..")) return 0;
    len = strlen(root);
    if (len < 4 || !(((root[0] >= 'A' && root[0] <= 'Z') || (root[0] >= 'a' && root[0] <= 'z')) && root[1] == ':' && root[2] == '\\')) return 0;
    h = CampaignDirectoryHandle(root);
    if (h == INVALID_HANDLE_VALUE) return 0;
    CloseHandle(h);
    if (_snprintf_s(marker, sizeof(marker), _TRUNCATE, "%s\\bridge_project.json", root) < 0) return 0;
    return IsRegularNonReparseFile(marker);
}
static int ActionRoot(void) {
    char root[2048],prefix[4096],exe[4096],file[4096],user[4096],cfgEnabled[32];FILE* input=NULL;size_t n,i;
    DWORD got,sess;
    SetLastError(0);
    got=GetEnvironmentVariableA("HOI4_AGENT_BRIDGE_ACTION_ROOT",root,sizeof(root));
    if(got>0 || GetLastError()!=ERROR_ENVVAR_NOT_FOUND) {
        if(!got || got>=sizeof(root))return 0;
        NormalizeWindowsPath(root);
        if(!ValidBridgeActionRoot(root))return 0;
        sess=GetEnvironmentVariableA("HOI4_AGENT_BRIDGE_SESSION_DIR",exe,sizeof(exe));
        if(sess && sess<sizeof(exe)) {
            NormalizeWindowsPath(exe);
        } else {
            if(!GetModuleFileNameA(NULL,exe,sizeof(exe)) || !strrchr(exe,'\\'))return 0;
            *strrchr(exe,'\\')=0;
        }
        if(_snprintf_s(prefix,sizeof(prefix),_TRUNCATE,"%s\\test\\reports\\",root)<0 || _strnicmp(exe,prefix,strlen(prefix)) || strstr(exe,".."))return 0;
        if(_snprintf_s(file,sizeof(file),_TRUNCATE,"%s\\userdir.txt",exe)<0 || fopen_s(&input,file,"rb") || !input)return 0;
        n=fread(user,1,sizeof(user)-1,input);fclose(input);user[n]=0;
        while(n && (user[n-1]==13 || user[n-1]==10))user[--n]=0;
        for(i=0;i<n;++i)if(user[i]=='/')user[i]='\\';
        if(!n || _strnicmp(user,prefix,strlen(prefix)) || strstr(user,".."))return 0;
        strcpy_s(g_actionUser,sizeof(g_actionUser),user);
        return _snprintf_s(g_actionRoot,sizeof(g_actionRoot),_TRUNCATE,"%s\\reports",exe)>=0;
    }
    SetLastError(0);
    sess=GetEnvironmentVariableA("HOI4_AGENT_BRIDGE_SESSION_DIR",exe,sizeof(exe));
    if(sess>0 || GetLastError()!=ERROR_ENVVAR_NOT_FOUND)return 0;
    if(!ReadBridgeConfigValue("enabled",cfgEnabled,sizeof(cfgEnabled)) || strcmp(cfgEnabled,"1")!=0)return 0;
    if(!ReadBridgeConfigValue("action_root",root,sizeof(root)))return 0;
    NormalizeWindowsPath(root);
    if(!ValidBridgeActionRoot(root))return 0;
    if(!ReadBridgeConfigValue("session_dir",exe,sizeof(exe)) || !exe[0]) {
        if(_snprintf_s(exe,sizeof(exe),_TRUNCATE,"%s\\test\\reports\\real_host",root)<0)return 0;
    }
    NormalizeWindowsPath(exe);
    if(_snprintf_s(prefix,sizeof(prefix),_TRUNCATE,"%s\\test\\reports\\",root)<0 ||
        _strnicmp(exe,prefix,strlen(prefix)) || strstr(exe,".."))return 0;
    user[0]=0;
    if(!ReadBridgeConfigValue("userdir",user,sizeof(user)) || !user[0]) {
        if(_snprintf_s(file,sizeof(file),_TRUNCATE,"%s\\userdir.txt",exe)<0 || fopen_s(&input,file,"rb") || !input)return 0;
        n=fread(user,1,sizeof(user)-1,input);fclose(input);user[n]=0;
    }
    NormalizeWindowsPath(user);
    if(!user[0] || strstr(user,".."))return 0;
    {
        HANDLE uh=CampaignDirectoryHandle(user);
        if(uh==INVALID_HANDLE_VALUE)return 0;
        CloseHandle(uh);
    }
    if(!EnsureRealHostReportsDir(root,exe,g_actionRoot,sizeof(g_actionRoot))) {
        g_actionRoot[0]=0;
        return 0;
    }
    strcpy_s(g_actionUser,sizeof(g_actionUser),user);
    return 1;
}
static void ActionReply(const AaRequest* request,unsigned status,unsigned code,int before) {
    AaResponse response={0};char path[4352],temp[4352];FILE* output=NULL;unsigned paused=0;
    if(request->id==g_waitHeader.request) {
        FILE* details=NULL;char output[4352];
        _snprintf_s(output,sizeof(output),_TRUNCATE,"%s\\wait-%lu-%016llx.json",g_actionRoot,GetCurrentProcessId(),request->id);
        if(!fopen_s(&details,output,"wb")&&details){
            if(g_waitLostProv)fprintf(details,"{\"config_version\":1,\"reason_mask\":%u,\"unit\":\"%016llx\",\"hour_checks\":%u,\"initial_stop\":%s,\"territory_lost_province\":%u}",g_waitReason,g_waitUnit,g_waitChecks,g_waitInitial?"true":"false",g_waitLostProv);
            else fprintf(details,"{\"config_version\":1,\"reason_mask\":%u,\"unit\":\"%016llx\",\"hour_checks\":%u,\"initial_stop\":%s}",g_waitReason,g_waitUnit,g_waitChecks,g_waitInitial?"true":"false");
            fclose(details);
        }
    }
    response.magic=AA_MAGIC;response.version=AA_VERSION;response.bytes=sizeof(response);response.status=status;
    response.id=request->id;response.world=g_worldEpoch;response.revision=g_actionRevision;response.code=code;
    response.before_raw=before;response.after_raw=g_view?g_view->snapshot.raw:0;response.done_ms=GetTickCount64();
    if(g_worldBound && NativeAdapter_TimeRead(&paused))response.paused=paused;else response.paused=2;
    _snprintf_s(path,sizeof(path),_TRUNCATE,"%s\\action-%lu-%016llx.response",g_actionRoot,GetCurrentProcessId(),request->id);
    _snprintf_s(temp,sizeof(temp),_TRUNCATE,"%s.tmp",path);
    if(!fopen_s(&output,temp,"wb") && output) {
        int ok=fwrite(&response,1,sizeof(response),output)==sizeof(response);if(fclose(output))ok=0;
        if(ok)MoveFileExA(temp,path,MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH);
    }
}
#include "division_actions.inc"
static int ActionIdleForFrameGap(void) {return !g_pendingAction.id&&!g_campaignLoad.id;}
static void ActionInvalidate(void) {
    g_eventStop=0;
    g_fastSimActive=0;
    g_fastSimInBurst=0;
    g_autoCloseWaitState=0;
    g_autoCloseSince=0;
    if(g_pendingAction.id) {
        if(g_pendingAction.operation==AA_ADVANCE) {
            if(NativeAdapter_TimePause(1))NativeAdapter_TimeArmHours(0);
            else NativeAdapter_Report("agent.observation.gap_pause",0,"PAUSE_FAILED_ALARM_RETAINED");
        }
        ActionReply(&g_pendingAction,AA_CANCELLED,AA_WORLD,g_actionBefore);memset(&g_pendingAction,0,sizeof(g_pendingAction));
    }
}
static int ActionContext(void) {
    unsigned country=0;
    return g_worldBound && !g_loadDepth && !g_loadFailed && !g_worldDestroyed && g_activeApp &&
        NativeAdapter_IsCurrentApp(g_activeApp) && Singleplayer()==1 && NativeAdapter_TimeCanControl() && NativeAdapter_ReadPlayerCountry(&country)==APC_READY;
}
static int ActionContextForRequest(const AaRequest* request) {
    unsigned country=0, paused=0;
    if (request == NULL || request->operation != AA_EVENTS_CHOOSE) return ActionContext();
    // A native event window can block the game's time-control endpoint while
    // its original option handler remains the only legal player action.
    return g_worldBound && !g_loadDepth && !g_loadFailed && !g_worldDestroyed && g_activeApp &&
        NativeAdapter_IsCurrentApp(g_activeApp) && Singleplayer()==1 && NativeAdapter_TimeRead(&paused) &&
        NativeAdapter_EventsPending()>0 && NativeAdapter_ReadPlayerCountry(&country)==APC_READY;
}
static int ActionPendingContextOk(const AaRequest* request) {
    unsigned country=0, paused=0;
    if (request == NULL || request->operation != AA_EVENTS_CHOOSE) return ActionContext();
    return g_worldBound && !g_loadDepth && !g_loadFailed && !g_worldDestroyed && g_activeApp &&
        NativeAdapter_IsCurrentApp(g_activeApp) && Singleplayer()==1 && NativeAdapter_TimeRead(&paused) &&
        NativeAdapter_ReadPlayerCountry(&country)==APC_READY;
}
static int ActionIsReadOnlyQuery(unsigned operation) {
    return operation==AA_RESEARCH_QUERY || operation==AA_CONSTRUCTION_QUERY || operation==AA_PRODUCTION_QUERY ||
        operation==AA_FOCUS_QUERY || operation==AA_FOCUS_DESCRIBE || operation==AA_MILITARY_QUERY || operation==AA_INVENTORY_QUERY ||
        operation==AA_POLITICS_QUERY || operation==AA_CAMPAIGN_QUERY || operation==AA_EVENTS_QUERY || operation==AA_MAP_QUERY ||
        operation==AA_LOCALIZE || operation==AA_WORLD_QUERY || operation==AA_MARKET_QUERY || operation==AA_DESIGNER_QUERY || operation==AA_OCCUPATION_QUERY || operation==AA_MIO_QUERY || operation==AA_INTEL_QUERY;
}
static void ActionHourFailure(void) {
    if(GetCurrentThreadId()!=g_hourFrameThread) {InterlockedExchange(&g_waitHourFault,1);return;}
    if(g_pendingAction.id && g_pendingAction.id==g_waitHeader.request && g_pendingAction.world==g_worldEpoch && g_worldBound) {
        NativeAdapter_TimePause(1);NativeAdapter_TimeArmHours(0);g_eventStop=2;g_eventStopRaw=GameDate_GetRaw();g_eventStableSince=GetTickCount64();
    }
}
static void ActionOnHour(DWORD expectedThread,void* object) {
    int reason=0;
    if(g_fastSimInBurst) {
        if(GetCurrentThreadId()==expectedThread && object==(void*)GameDate_GameState()) {
            g_waitLastRaw=GameDate_GetRaw();++g_waitChecks;
        }
        return;
    }
    if(!g_pendingAction.id || g_pendingAction.id!=g_waitHeader.request || g_pendingAction.operation!=AA_ADVANCE || g_eventStop)return;
    if(GetCurrentThreadId()!=expectedThread || object!=(void*)GameDate_GameState() || !ActionContext() || g_pendingAction.world!=g_worldEpoch) {InterlockedExchange(&g_waitHourFault,1);return;}
    if(GameDate_GetRaw()!=g_waitLastRaw+1) {ActionHourFailure();return;}g_waitLastRaw=GameDate_GetRaw();
    ++g_waitChecks;
    if(GetTickCount64()>=g_pendingAction.deadline) {ActionHourFailure();return;}
    reason=NativeAdapter_WaitCheck(g_waitHeader.flags,g_waitWatches,g_waitHeader.count,&g_waitUnit);
    if(reason<0) {ActionHourFailure();return;}
    if(reason) {
        int pauseOk=NativeAdapter_TimePause(1),alarmOk=NativeAdapter_TimeArmHours(0);g_waitReason=(unsigned)reason;g_waitLostProv=(reason&AW_REASON_TERRITORY_LOST)?NativeAdapter_WaitLostProvince():0;
        g_eventStop=pauseOk&&alarmOk?3:2;g_eventStopRaw=GameDate_GetRaw();g_eventStableSince=GetTickCount64();
    }
}
static void TestFixturePoll(void) {
    char path[4352], respPath[4352], tmpPath[4352], line[4096], msg[1024];
    FILE* f = NULL;
    size_t nread = 0;
    char* p;
    char* seqStr;
    char* cmdName;
    const char* argv[8];
    int argc = 0, cmdOk = 0, ran = 0;
    if (!NativeAdapter_TestFixtureConsoleEnabled() || g_pendingAction.id || g_campaignLoad.id) return;
    _snprintf_s(path, sizeof(path), _TRUNCATE, "%s\\test-fixture-%lu.request", g_actionRoot, GetCurrentProcessId());
    if (fopen_s(&f, path, "rb") || !f) return;
    nread = fread(line, 1, sizeof(line) - 1, f);
    fclose(f);
    DeleteFileA(path);
    line[nread] = 0;
    while (nread > 0 && (line[nread - 1] == '\r' || line[nread - 1] == '\n')) line[--nread] = 0;
    seqStr = line;
    p = strchr(line, '|');
    if (!p) return;
    *p++ = 0;
    cmdName = p;
    while ((p = strchr(p, '|')) != NULL && argc < 8) {
        *p++ = 0;
        argv[argc++] = p;
    }
    msg[0] = 0;
    ran = NativeAdapter_TestFixtureRunConsole(cmdName, argv, argc, &cmdOk, msg, (unsigned)sizeof(msg));
    g_last = 0;
    ObservationPublishLocked(GetCurrentThreadId());
    _snprintf_s(respPath, sizeof(respPath), _TRUNCATE, "%s\\test-fixture-%lu.response", g_actionRoot, GetCurrentProcessId());
    _snprintf_s(tmpPath, sizeof(tmpPath), _TRUNCATE, "%s.tmp", respPath);
    if (!fopen_s(&f, tmpPath, "wb") && f) {
        size_t i;
        fprintf(f, "{\"seq\":\"%s\",\"ran\":%s,\"ok\":%s,\"cmd\":\"%s\",\"raw\":%d,\"revision\":%llu,\"message\":\"",
            seqStr, ran ? "true" : "false", cmdOk ? "true" : "false", cmdName, GameDate_GetRaw(), (unsigned long long)g_actionRevision);
        for (i = 0; msg[i]; ++i) {
            unsigned char ch = (unsigned char)msg[i];
            if (ch == '"' || ch == '\\') fprintf(f, "\\%c", ch);
            else if (ch == '\n') fprintf(f, "\\n");
            else if (ch == '\r') fprintf(f, "\\r");
            else if (ch >= 0x20 && ch < 0x7f) fputc(ch, f);
        }
        fprintf(f, "\"}");
        if (!fclose(f)) MoveFileExA(tmpPath, respPath, MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH);
    }
}
static void ActionsOnFrame(void) {
    AaRequest request={0};char path[4352];FILE* input=NULL;size_t bytes;int extra,before=0;unsigned code=AA_OK,paused=0;
    ULONGLONG now=GetTickCount64();
    if(!g_actionsEnabled)g_actionsEnabled=ActionRoot()?1:-1;
    if(g_actionsEnabled!=1 || !g_view)return;
    if(g_pendingAction.id) {
        if(!ActionPendingContextOk(&g_pendingAction) || g_pendingAction.world!=g_worldEpoch) {ActionInvalidate();return;}
        if(g_pendingAction.id==g_waitHeader.request && InterlockedCompareExchange(&g_waitHourFault,0,0))ActionHourFailure();
        before=GameDate_GetRaw();
        if(g_pendingAction.operation==AA_ADVANCE && g_autoCloseWaitState==2) {
            if(now>=g_pendingAction.deadline) {
                g_autoCloseWaitState=0;g_autoCloseSince=0;
                g_last=0;ObservationPublishLocked(GetCurrentThreadId());ActionReply(&g_pendingAction,AA_DONE,AA_TIMEOUT,g_actionBefore);
                memset(&g_pendingAction,0,sizeof(g_pendingAction));return;
            }
            if(NativeAdapter_ResearchScreenClosed()==0 && now-g_autoCloseSince<2000)return;
            g_autoCloseWaitState=0;g_autoCloseSince=0;
            g_actionBefore=before;g_waitLastRaw=before;
            if(NativeAdapter_TestFastSimEnabled()) {
                g_fastSimActive=1;
            } else if(!NativeAdapter_TimeArmHours(g_pendingAction.hours) || !NativeAdapter_TimeSpeedFive() || !NativeAdapter_TimePause(0)) {
                NativeAdapter_TimePause(1);NativeAdapter_TimeArmHours(0);
                g_last=0;ObservationPublishLocked(GetCurrentThreadId());ActionReply(&g_pendingAction,AA_DONE,AA_NATIVE,g_actionBefore);
                memset(&g_pendingAction,0,sizeof(g_pendingAction));
            }
            return;
        }
        if(g_pendingAction.operation==AA_ADVANCE && g_fastSimActive) {
            int rem = (g_actionBefore + (int)g_pendingAction.hours) - before;
            if(rem <= 0 || now >= g_pendingAction.deadline) {
                code = before > g_actionBefore + (int)g_pendingAction.hours ? AA_OVERSHOOT : now >= g_pendingAction.deadline ? AA_TIMEOUT : AA_OK;
                g_fastSimActive = 0;
                g_last = 0; ObservationPublishLocked(GetCurrentThreadId());
                ActionReply(&g_pendingAction, AA_DONE, code, g_actionBefore);
                memset(&g_pendingAction, 0, sizeof(g_pendingAction));
                return;
            }
            {
                unsigned adv = 0, stopReason = 0, lostProv = 0;
                unsigned long long stopUnit = 0;
                int stopKind = -1;
                int isWait = (g_pendingAction.id == g_waitHeader.request);
                g_fastSimInBurst = 1;
                NativeAdapter_TestFastSimBurst(
                    (unsigned)rem,
                    isWait ? g_waitHeader.flags : 0u,
                    isWait ? g_waitWatches : NULL,
                    isWait ? g_waitHeader.count : 0u,
                    350u,
                    &adv, &stopReason, &stopUnit, &lostProv, &stopKind);
                g_fastSimInBurst = 0;
                if (stopKind == 0) return;
                if (stopKind == 2) {
                    g_waitReason = stopReason; g_waitUnit = stopUnit; g_waitLostProv = lostProv;
                    code = AA_ATTENTION_REQUIRED;
                } else if (stopKind == 3) {
                    code = AA_EVENT_REQUIRED;
                } else if (stopKind == 4) {
                    code = AA_PEACE_REQUIRED;
                } else if (stopKind == 1) {
                    code = AA_OK;
                } else {
                    code = AA_NATIVE;
                }
                g_fastSimActive = 0;
                g_last = 0; ObservationPublishLocked(GetCurrentThreadId());
                ActionReply(&g_pendingAction, AA_DONE, code, g_actionBefore);
                memset(&g_pendingAction, 0, sizeof(g_pendingAction));
                return;
            }
        }
        {int eventPending=g_pendingAction.operation==AA_ADVANCE?NativeAdapter_EventsPending():0;
        int peacePending=g_pendingAction.operation==AA_ADVANCE?NativeAdapter_PeacePending():0;
        int popupPending=(g_pendingAction.operation==AA_ADVANCE && g_pendingAction.id==g_waitHeader.request && (g_waitHeader.flags&4))?NativeAdapter_PopupsPending():0;
        if(g_pendingAction.operation==AA_ADVANCE && (g_eventStop || eventPending>0 || eventPending==-2 || peacePending || popupPending)) {
            if(!g_eventStop) {
                int pauseOk=NativeAdapter_TimePause(1),alarmOk=NativeAdapter_TimeArmHours(0);
                g_eventStop=!pauseOk||!alarmOk?2:(eventPending>0||popupPending>0)?1:peacePending>0?4:2;
                g_eventStopRaw=before;g_eventStableSince=now;
            }
            if(eventPending==-2||peacePending<0||popupPending<0)g_eventStop=2;
            if(before!=g_eventStopRaw) {g_eventStopRaw=before;g_eventStableSince=now;}
            // Native simulation may finish an already queued hour after pause.
            // Retain ownership until paused time settles; never acknowledge an old raw date.
            if(now>=g_pendingAction.deadline || (NativeAdapter_TimeRead(&paused)&&paused&&now-g_eventStableSince>=1000)) {
                code=now>=g_pendingAction.deadline?AA_TIMEOUT:g_eventStop==2?AA_NATIVE:before>g_actionBefore+(int)g_pendingAction.hours?AA_OVERSHOOT:
                    g_eventStop==3?AA_ATTENTION_REQUIRED:g_eventStop==4?AA_PEACE_REQUIRED:AA_EVENT_REQUIRED;
                g_last=0;ObservationPublishLocked(GetCurrentThreadId());ActionReply(&g_pendingAction,AA_DONE,code,g_actionBefore);
                memset(&g_pendingAction,0,sizeof(g_pendingAction));g_eventStop=0;
            }return;
        }}
        if (DivisionWrite(g_pendingAction.operation)) {
            int checked=NativeAdapter_DivisionConfirmed(g_pendingAction.unit,g_pendingAction.operation==AA_UNIT_RENAME);
            if (checked!=0 || now>=g_pendingAction.deadline) {
                code=checked==1?AA_OK:checked<0?AA_NATIVE:AA_TIMEOUT;
                g_last=0;
                ObservationPublishLocked(GetCurrentThreadId());
                ActionReply(&g_pendingAction,AA_DONE,code,g_actionBefore);
                memset(&g_pendingAction,0,sizeof(g_pendingAction));
            }
            return;
        }
        if(g_pendingAction.operation==AA_MILITARY_ACTIVATE_ABILITY || g_pendingAction.operation==AA_MILITARY_CANCEL_TRAINING || g_pendingAction.operation==AA_MILITARY_TEMPLATE_DUPLICATE || g_pendingAction.operation==AA_MILITARY_LEADER_LEARN_TRAIT || g_pendingAction.operation==AA_PRODUCTION_SWAP_VARIANT || g_pendingAction.operation==AA_PRODUCTION_SET_CONVERSION || g_pendingAction.operation==AA_MIO_SET_POLICY || g_pendingAction.operation==AA_NAVY_SET_ENGAGEMENT || g_pendingAction.operation==AA_NAVY_SET_REPAIR_MODE || g_pendingAction.operation==AA_PRODUCTION_CREATE_NAVAL || g_pendingAction.operation==AA_PRODUCTION_ASSIGN_DOCKYARDS || g_pendingAction.operation==AA_NAVY_REFIT_SHIP || g_pendingAction.operation==AA_AIR_DEPLOY_WING || g_pendingAction.operation==AA_AIR_REBASE_WING || g_pendingAction.operation==AA_AIR_DISBAND_WING || g_pendingAction.operation==AA_CONSTRUCTION_QUEUE_PROVINCE || g_pendingAction.operation==AA_CONSTRUCTION_BUILD_RAILWAY || g_pendingAction.operation==AA_POLITICS_RELEASE_NATION || g_pendingAction.operation==AA_INTEL_BECOME_SPYMASTER || g_pendingAction.operation==AA_PEACE_PASS || g_pendingAction.operation==AA_NAVAL_INVASION_CREATE || g_pendingAction.operation==AA_PARADROP_CREATE || g_pendingAction.operation==AA_AUTONOMY_CHANGE || g_pendingAction.operation==AA_INTEL_SET_DECRYPTION || g_pendingAction.operation==AA_INTEL_ACTIVATE_DECRYPTION || g_pendingAction.operation==AA_OCCUPATION_SET_LAW || g_pendingAction.operation==AA_OCCUPATION_SET_TEMPLATE || g_pendingAction.operation==AA_MIO_UNLOCK_TRAIT || g_pendingAction.operation==AA_SP_START_PROJECT || g_pendingAction.operation==AA_INTEL_CREATE_AGENCY || g_pendingAction.operation==AA_INTEL_UPGRADE_AGENCY || g_pendingAction.operation==AA_INTEL_RECRUIT_OP || g_pendingAction.operation==AA_INTEL_ASSIGN_MISSION || g_pendingAction.operation==AA_INTEL_START_OP || g_pendingAction.operation==AA_DESIGNER_CREATE_VARIANT || g_pendingAction.operation==AA_DIPLOMACY_SEND_ATTACHE || g_pendingAction.operation==AA_MARKET_ACCESS || g_pendingAction.operation==AA_REQUEST_LEND_LEASE || g_pendingAction.operation==AA_MARKET_PURCHASE || g_pendingAction.operation==AA_EVENTS_ACCEPT_POPUP || g_pendingAction.operation==AA_CONSTRUCTION_CANCEL || g_pendingAction.operation==AA_UNIT_DISBAND || g_pendingAction.operation==AA_UNIT_CHANGE_TEMPLATE || g_pendingAction.operation==AA_FALLBACK_CREATE || g_pendingAction.operation==AA_AREA_DEFENSE_CREATE || g_pendingAction.operation==AA_LEADER_RECRUIT || g_pendingAction.operation==AA_DIPLOMACY_CALL_ALLY || g_pendingAction.operation==AA_RESEARCH_ASSIGN_SCIENTIST || g_pendingAction.operation==AA_TEMPLATE_UPDATE || g_pendingAction.operation==AA_ARMY_CREATE_ALL || g_pendingAction.operation==AA_ARMY_SPLIT_HALF || g_pendingAction.operation==AA_LEADER_PROMOTE || g_pendingAction.operation==AA_ARMY_GROUP_CREATE || g_pendingAction.operation==AA_ARMY_GROUP_ASSIGN || g_pendingAction.operation==AA_ARMY_GROUP_LEADER_ASSIGN || g_pendingAction.operation==AA_POLITICS_SELECT_IDEA || g_pendingAction.operation==AA_POLITICS_REPLACE_IDEA || g_pendingAction.operation==AA_DOCTRINE_UNLOCK_GRAND || g_pendingAction.operation==AA_DOCTRINE_UNLOCK_SUB || g_pendingAction.operation==AA_PRODUCTION_SET_MIO || g_pendingAction.operation==AA_RESEARCH_CLOSE_SCREEN || g_pendingAction.operation==AA_EVENTS_DISMISS_POPUP || g_pendingAction.operation==AA_PEACE_SUBMIT || g_pendingAction.operation==AA_PEACE_DONE || g_pendingAction.operation==AA_TEMPLATE_SUPPORT_DIAG || g_pendingAction.operation==AA_SUPPLY_MOTOR_SET || g_pendingAction.operation==AA_OFFENSIVE_SELECTED || g_pendingAction.operation==AA_DECLARE_WAR || g_pendingAction.operation==AA_PLAN_ASSIGN || g_pendingAction.operation==AA_WAR_CANCEL || g_pendingAction.operation==AA_OFFENSIVE_DELETE || g_pendingAction.operation==AA_OFFENSIVE_CREATE || g_pendingAction.operation==AA_PLAN_ENABLE || g_pendingAction.operation==AA_PLAN_DISABLE || g_pendingAction.operation==AA_FRONTLINE_CREATE || g_pendingAction.operation==AA_FRONTLINE_DELETE || g_pendingAction.operation==AA_ARMY_LEADER_ASSIGN || g_pendingAction.operation==AA_ARMY_TRAINING || g_pendingAction.operation==AA_ARMY_ASSIGN || g_pendingAction.operation==AA_WAR_JUSTIFY || g_pendingAction.operation==AA_DECISION_SELECT || g_pendingAction.operation==AA_NAVY_RETURN_HOME || g_pendingAction.operation==AA_NAVY_ADD_REGION || g_pendingAction.operation==AA_NAVY_SET_TYPE || g_pendingAction.operation==AA_AIR_ASSIGN || g_pendingAction.operation==AA_AIR_ENABLE || g_pendingAction.operation==AA_AIR_DISABLE || g_pendingAction.operation==AA_AIR_TRAINING || g_pendingAction.operation==AA_MILITARY_ACCESS || g_pendingAction.operation==AA_DIPLOMACY_STOP || g_pendingAction.operation==AA_DIPLOMACY_IMPROVE || g_pendingAction.operation==AA_ARMY_CREATE || g_pendingAction.operation==AA_EXERCISE_START || g_pendingAction.operation==AA_DEPLOYMENT_START || g_pendingAction.operation==AA_TRAINING_START || g_pendingAction.operation==AA_TRADE_IMPORT || g_pendingAction.operation==AA_TRADE_MODIFY || g_pendingAction.operation==AA_TRADE_CANCEL || g_pendingAction.operation==AA_ADVISORS_APPOINT || g_pendingAction.operation==AA_EVENTS_CHOOSE || g_pendingAction.operation==AA_POLITICS_SELECT || (g_pendingAction.operation==AA_RESEARCH_START||g_pendingAction.operation==AA_RESEARCH_REPLACE) || g_pendingAction.operation==AA_CONSTRUCTION_QUEUE || g_pendingAction.operation==AA_PRODUCTION_ASSIGN || g_pendingAction.operation==AA_PRODUCTION_CREATE || g_pendingAction.operation==AA_FOCUS_SELECT || g_pendingAction.operation==AA_MILITARY_REDEPLOY || g_pendingAction.operation==AA_MILITARY_MOVE || g_pendingAction.operation==AA_MILITARY_ATTACK || g_pendingAction.operation==AA_MILITARY_CANCEL) {
            int selected=g_pendingAction.operation==AA_MILITARY_ACTIVATE_ABILITY?NativeAdapter_MilitaryAbilityActivatedCheck():g_pendingAction.operation==AA_MILITARY_CANCEL_TRAINING?NativeAdapter_MilitaryTrainingCancelledCheck():g_pendingAction.operation==AA_MILITARY_TEMPLATE_DUPLICATE?NativeAdapter_MilitaryTemplateDuplicatedCheck():g_pendingAction.operation==AA_MILITARY_LEADER_LEARN_TRAIT?NativeAdapter_MilitaryLeaderTraitLearnedCheck():g_pendingAction.operation==AA_PRODUCTION_SWAP_VARIANT?NativeAdapter_ProductionVariantSwappedCheck():g_pendingAction.operation==AA_PRODUCTION_SET_CONVERSION?NativeAdapter_ProductionConversionSetCheck():g_pendingAction.operation==AA_MIO_SET_POLICY?NativeAdapter_MioPolicySetCheck():g_pendingAction.operation==AA_NAVY_SET_ENGAGEMENT?NativeAdapter_NavyEngagementSetCheck():g_pendingAction.operation==AA_NAVY_SET_REPAIR_MODE?NativeAdapter_NavyRepairModeSetCheck():g_pendingAction.operation==AA_PRODUCTION_CREATE_NAVAL?NativeAdapter_ProductionNavalCreatedCheck():g_pendingAction.operation==AA_NAVY_REFIT_SHIP?NativeAdapter_NavyRefitShipCheck():g_pendingAction.operation==AA_PRODUCTION_ASSIGN_DOCKYARDS?NativeAdapter_ProductionDockyardsAssignedCheck():g_pendingAction.operation==AA_AIR_DEPLOY_WING?NativeAdapter_AirWingDeployedCheck():g_pendingAction.operation==AA_AIR_REBASE_WING?NativeAdapter_AirWingRebasedCheck():g_pendingAction.operation==AA_AIR_DISBAND_WING?NativeAdapter_AirWingDisbandedCheck():(g_pendingAction.operation==AA_CONSTRUCTION_QUEUE_PROVINCE||g_pendingAction.operation==AA_CONSTRUCTION_BUILD_RAILWAY)?NativeAdapter_ConstructionProvOrRailQueuedCheck():g_pendingAction.operation==AA_POLITICS_RELEASE_NATION?NativeAdapter_PoliticsNationReleasedCheck():g_pendingAction.operation==AA_INTEL_BECOME_SPYMASTER?NativeAdapter_IntelligenceSpyMasterConfirmedCheck():g_pendingAction.operation==AA_PEACE_PASS?NativeAdapter_PeacePassed():(g_pendingAction.operation==AA_NAVAL_INVASION_CREATE||g_pendingAction.operation==AA_PARADROP_CREATE)?NativeAdapter_InvasionOrParadropStep():g_pendingAction.operation==AA_AUTONOMY_CHANGE?NativeAdapter_PoliticsSubjectAutonomyChangedCheck():g_pendingAction.operation==AA_INTEL_SET_DECRYPTION?NativeAdapter_IntelligenceDecryptionSetCheck():g_pendingAction.operation==AA_INTEL_ACTIVATE_DECRYPTION?NativeAdapter_IntelligenceDecryptionActivatedCheck():g_pendingAction.operation==AA_OCCUPATION_SET_LAW?NativeAdapter_OccupationLawSetCheck():g_pendingAction.operation==AA_OCCUPATION_SET_TEMPLATE?NativeAdapter_OccupationGarrisonTemplateSetCheck():g_pendingAction.operation==AA_MIO_UNLOCK_TRAIT?NativeAdapter_MioTraitUnlockedCheck():g_pendingAction.operation==AA_SP_START_PROJECT?NativeAdapter_ResearchSpecialProjectStartedCheck():g_pendingAction.operation==AA_INTEL_CREATE_AGENCY?NativeAdapter_IntelligenceAgencyCreatedCheck():g_pendingAction.operation==AA_INTEL_UPGRADE_AGENCY?NativeAdapter_IntelligenceAgencyUpgradedCheck():g_pendingAction.operation==AA_INTEL_RECRUIT_OP?NativeAdapter_IntelligenceOperativeRecruitedCheck(g_pendingAction.reserved):g_pendingAction.operation==AA_INTEL_ASSIGN_MISSION?NativeAdapter_IntelligenceOperativeMissionAssignedCheck():g_pendingAction.operation==AA_INTEL_START_OP?NativeAdapter_IntelligenceOperationStartedCheck(g_pendingAction.reserved):g_pendingAction.operation==AA_DESIGNER_CREATE_VARIANT?NativeAdapter_EquipmentVariantCreated(g_pendingAction.reserved):g_pendingAction.operation==AA_DIPLOMACY_SEND_ATTACHE?NativeAdapter_DiplomacySendAttacheConfirmed(g_pendingAction.hours,g_pendingAction.reserved):g_pendingAction.operation==AA_MARKET_ACCESS?NativeAdapter_MarketRequestAccessConfirmed(g_pendingAction.hours,g_pendingAction.reserved):g_pendingAction.operation==AA_REQUEST_LEND_LEASE?NativeAdapter_DiplomacyRequestLendLeaseConfirmed(g_pendingAction.hours,g_pendingAction.reserved):g_pendingAction.operation==AA_MARKET_PURCHASE?NativeAdapter_MarketPurchaseConfirmed():g_pendingAction.operation==AA_EVENTS_ACCEPT_POPUP?NativeAdapter_EventsDismissedPopup(g_pendingAction.hours):g_pendingAction.operation==AA_CONSTRUCTION_CANCEL?NativeAdapter_ConstructionCancelled(g_pendingAction.hours,g_pendingAction.reserved):g_pendingAction.operation==AA_UNIT_DISBAND?NativeAdapter_UnitDisbanded(AaUnit(&g_pendingAction)):g_pendingAction.operation==AA_UNIT_CHANGE_TEMPLATE?NativeAdapter_UnitTemplateChanged(AaUnit(&g_pendingAction),g_pendingAction.reserved):g_pendingAction.operation==AA_FALLBACK_CREATE?NativeAdapter_FallbackCreated(g_pendingAction.hours,g_pendingAction.reserved):g_pendingAction.operation==AA_AREA_DEFENSE_CREATE?NativeAdapter_AreaDefenseCreated(g_pendingAction.hours,g_pendingAction.reserved):g_pendingAction.operation==AA_LEADER_RECRUIT?NativeAdapter_LeaderRecruited(g_pendingAction.hours,g_pendingAction.reserved):g_pendingAction.operation==AA_DIPLOMACY_CALL_ALLY?NativeAdapter_DiplomacyCallAllyConfirmed(g_pendingAction.hours,g_pendingAction.reserved):g_pendingAction.operation==AA_RESEARCH_ASSIGN_SCIENTIST?NativeAdapter_ResearchScientistAssigned(g_pendingAction.hours,g_pendingAction.reserved):g_pendingAction.operation==AA_TEMPLATE_UPDATE?NativeAdapter_TemplateUpdated(g_pendingAction.hours,g_pendingAction.reserved):g_pendingAction.operation==AA_ARMY_CREATE_ALL?NativeAdapter_ArmyCreatedAll(g_pendingAction.reserved):g_pendingAction.operation==AA_ARMY_SPLIT_HALF?NativeAdapter_ArmySplitCompleted(g_pendingAction.reserved):g_pendingAction.operation==AA_LEADER_PROMOTE?NativeAdapter_LeaderPromoted(g_pendingAction.hours):g_pendingAction.operation==AA_ARMY_GROUP_CREATE?NativeAdapter_ArmyGroupCreated(g_pendingAction.reserved):g_pendingAction.operation==AA_ARMY_GROUP_ASSIGN?NativeAdapter_ArmyGroupAssigned(g_pendingAction.hours,g_pendingAction.reserved):g_pendingAction.operation==AA_ARMY_GROUP_LEADER_ASSIGN?NativeAdapter_ArmyGroupLeaderAssigned(g_pendingAction.hours,g_pendingAction.reserved):g_pendingAction.operation==AA_POLITICS_SELECT_IDEA?NativeAdapter_PoliticsIdeaSelected(g_pendingAction.hours):g_pendingAction.operation==AA_POLITICS_REPLACE_IDEA?NativeAdapter_PoliticsIdeaReplaced(g_pendingAction.hours):g_pendingAction.operation==AA_DOCTRINE_UNLOCK_GRAND?NativeAdapter_DoctrineGrandUnlocked(g_pendingAction.hours):g_pendingAction.operation==AA_DOCTRINE_UNLOCK_SUB?NativeAdapter_DoctrineSubUnlocked(g_pendingAction.hours):g_pendingAction.operation==AA_PRODUCTION_SET_MIO?NativeAdapter_ProductionMioApplied(g_pendingAction.hours):g_pendingAction.operation==AA_RESEARCH_CLOSE_SCREEN?NativeAdapter_ResearchScreenClosed():g_pendingAction.operation==AA_EVENTS_DISMISS_POPUP?NativeAdapter_EventsDismissedPopup(g_pendingAction.hours):g_pendingAction.operation==AA_PEACE_SUBMIT?NativeAdapter_PeaceSubmitted():g_pendingAction.operation==AA_PEACE_DONE?NativeAdapter_PeaceFinished():g_pendingAction.operation==AA_TEMPLATE_SUPPORT_DIAG?NativeAdapter_TemplateSupportDiagnosticAdded(g_pendingAction.hours,g_pendingAction.reserved):g_pendingAction.operation==AA_SUPPLY_MOTOR_SET?NativeAdapter_SupplyMotorSelected(g_pendingAction.hours,g_pendingAction.reserved):g_pendingAction.operation==AA_DECLARE_WAR?NativeAdapter_WarDeclared(g_pendingAction.hours):g_pendingAction.operation==AA_PLAN_ASSIGN?NativeAdapter_PlanAssigned(AaUnit(&g_pendingAction)):g_pendingAction.operation==AA_WAR_CANCEL?NativeAdapter_WarJustificationCancelled(g_pendingAction.hours):g_pendingAction.operation==AA_OFFENSIVE_DELETE?NativeAdapter_OffensiveDeleted():(g_pendingAction.operation==AA_OFFENSIVE_CREATE||g_pendingAction.operation==AA_OFFENSIVE_SELECTED)?NativeAdapter_OffensiveCreated():(g_pendingAction.operation==AA_PLAN_ENABLE||g_pendingAction.operation==AA_PLAN_DISABLE)?NativeAdapter_PlanSelected():g_pendingAction.operation==AA_FRONTLINE_CREATE?NativeAdapter_FrontlineCreated():g_pendingAction.operation==AA_FRONTLINE_DELETE?NativeAdapter_FrontlineDeleted():g_pendingAction.operation==AA_ARMY_LEADER_ASSIGN?NativeAdapter_ArmyLeaderAssigned():g_pendingAction.operation==AA_ARMY_TRAINING?NativeAdapter_ArmyTrainingSelected(g_pendingAction.reserved):g_pendingAction.operation==AA_ARMY_ASSIGN?NativeAdapter_ArmyAssigned(AaUnit(&g_pendingAction)):g_pendingAction.operation==AA_WAR_JUSTIFY?NativeAdapter_WarJustificationStarted(g_pendingAction.hours):g_pendingAction.operation==AA_DECISION_SELECT?NativeAdapter_DecisionSelected(g_pendingAction.hours,g_pendingAction.world):g_pendingAction.operation==AA_NAVY_RETURN_HOME?NativeAdapter_NavyReturnIssued(AaUnit(&g_pendingAction)):g_pendingAction.operation==AA_NAVY_ADD_REGION?NativeAdapter_NavyRegionAdded(AaUnit(&g_pendingAction),g_pendingAction.reserved):g_pendingAction.operation==AA_NAVY_SET_TYPE?NativeAdapter_NavyTypeSet(AaUnit(&g_pendingAction),g_pendingAction.reserved):g_pendingAction.operation==AA_AIR_ASSIGN?NativeAdapter_AirAssignedRegion(AaUnit(&g_pendingAction),g_pendingAction.reserved):(g_pendingAction.operation==AA_AIR_ENABLE||g_pendingAction.operation==AA_AIR_DISABLE)?NativeAdapter_AirMissionSelected(AaUnit(&g_pendingAction),g_pendingAction.reserved,g_pendingAction.operation==AA_AIR_ENABLE):g_pendingAction.operation==AA_AIR_TRAINING?NativeAdapter_AirTrained(AaUnit(&g_pendingAction),g_pendingAction.reserved):g_pendingAction.operation==AA_MILITARY_ACCESS?NativeAdapter_MilitaryAccessRequested(g_pendingAction.hours,g_pendingAction.world):g_pendingAction.operation==AA_DIPLOMACY_STOP?NativeAdapter_DiplomacyStopped(g_pendingAction.hours):g_pendingAction.operation==AA_DIPLOMACY_IMPROVE?NativeAdapter_DiplomacyImproved(g_pendingAction.hours):g_pendingAction.operation==AA_ARMY_CREATE?NativeAdapter_ArmyCreated(AaUnit(&g_pendingAction)):g_pendingAction.operation==AA_EXERCISE_START?NativeAdapter_Exercised(AaUnit(&g_pendingAction),g_pendingAction.reserved):g_pendingAction.operation==AA_DEPLOYMENT_START?NativeAdapter_DeploymentStarted(g_pendingAction.hours,g_pendingAction.reserved):g_pendingAction.operation==AA_TRAINING_START?NativeAdapter_TrainingStarted(g_pendingAction.hours,g_pendingAction.reserved):(g_pendingAction.operation==AA_TRADE_IMPORT||g_pendingAction.operation==AA_TRADE_MODIFY||g_pendingAction.operation==AA_TRADE_CANCEL)?NativeAdapter_TradeImported(g_pendingAction.hours,g_pendingAction.reserved):g_pendingAction.operation==AA_ADVISORS_APPOINT?NativeAdapter_AdvisorsAppointed(g_pendingAction.hours):g_pendingAction.operation==AA_EVENTS_CHOOSE?NativeAdapter_EventsChosen(g_pendingAction.hours):g_pendingAction.operation==AA_POLITICS_SELECT?NativeAdapter_PoliticsSelected(g_pendingAction.hours):g_pendingAction.operation==AA_MILITARY_CANCEL?NativeAdapter_MilitaryCancelled(AaUnit(&g_pendingAction)):(g_pendingAction.operation==AA_RESEARCH_START||g_pendingAction.operation==AA_RESEARCH_REPLACE)?NativeAdapter_ResearchSelected(g_pendingAction.hours,g_pendingAction.reserved):g_pendingAction.operation==AA_CONSTRUCTION_QUEUE?NativeAdapter_ConstructionQueued(g_pendingAction.hours,g_pendingAction.reserved):g_pendingAction.operation==AA_PRODUCTION_ASSIGN?NativeAdapter_ProductionAssigned(g_pendingAction.hours,g_pendingAction.reserved):g_pendingAction.operation==AA_PRODUCTION_CREATE?NativeAdapter_ProductionCreated(g_pendingAction.hours):g_pendingAction.operation==AA_FOCUS_SELECT?NativeAdapter_FocusSelected(g_pendingAction.hours):NativeAdapter_MilitaryRedeployed(AaUnit(&g_pendingAction),g_pendingAction.reserved);
            if(g_pendingAction.operation==AA_EVENTS_CHOOSE && selected==1 && !ActionContext() && NativeAdapter_EventsPending()==0 && now<g_pendingAction.deadline)return;
            if(selected==1 || selected<0 || now>=g_pendingAction.deadline) {
                code=selected==1?AA_OK:selected<0?AA_NATIVE:AA_TIMEOUT;
                if((g_pendingAction.operation==AA_RESEARCH_START||g_pendingAction.operation==AA_RESEARCH_REPLACE)&&code==AA_OK) {
                    if(g_autoCloseWaitState==0) {
                        if(NativeAdapter_ResearchHasIdleSlot()==0 && NativeAdapter_ResearchScreenClosed()==0 && NativeAdapter_ResearchAutoClose(1)) {
                            g_autoCloseWaitState=1;g_autoCloseSince=now;return;
                        }
                    } else if(g_autoCloseWaitState==1) {
                        if(NativeAdapter_ResearchScreenClosed()==0 && now-g_autoCloseSince<2000 && now<g_pendingAction.deadline)return;
                        g_autoCloseWaitState=0;g_autoCloseSince=0;
                    }
                }
                g_autoCloseWaitState=0;g_autoCloseSince=0;
                ObservationPublishLocked(GetCurrentThreadId());ActionReply(&g_pendingAction,AA_DONE,code,g_actionBefore);
                memset(&g_pendingAction,0,sizeof(g_pendingAction));
            }
        } else if(before>=g_actionBefore+(int)g_pendingAction.hours || now>=g_pendingAction.deadline) {
            if(AwFinalPending(g_pendingAction.id==g_waitHeader.request,before,g_actionBefore,g_pendingAction.hours,g_waitChecks,g_waitLastRaw,now,g_pendingAction.deadline,g_waitFinalSince)) {
                if(g_waitFinalSince)return;
                if(NativeAdapter_TimePause(1) && NativeAdapter_TimeArmHours(0)) {g_waitFinalSince=now;return;}
            }
            code=before>g_actionBefore+(int)g_pendingAction.hours?AA_OVERSHOOT:now>=g_pendingAction.deadline?AA_TIMEOUT:AA_OK;
            if(g_pendingAction.id==g_waitHeader.request && g_waitChecks!=(unsigned)(before-g_actionBefore))code=AA_NATIVE;
            if(!NativeAdapter_TimePause(1) || !NativeAdapter_TimeArmHours(0))code=AA_NATIVE;
            g_last=0;ObservationPublishLocked(GetCurrentThreadId());
            ActionReply(&g_pendingAction,AA_DONE,code,g_actionBefore);memset(&g_pendingAction,0,sizeof(g_pendingAction));
        }
    }
    TestFixturePoll();
    _snprintf_s(path,sizeof(path),_TRUNCATE,"%s\\actions-%lu.request",g_actionRoot,GetCurrentProcessId());
    if(fopen_s(&input,path,"rb") || !input)return;
    bytes=fread(&request,1,sizeof(request),input);extra=fgetc(input);fclose(input);DeleteFileA(path);
    if(!AaRequestShapeValid(&request,(unsigned)bytes) || extra!=EOF || request.magic!=AA_MAGIC || !request.id ||
       (!DivisionOperation(request.operation) && request.operation!=AA_MILITARY_ACTIVATE_ABILITY && request.operation!=AA_MILITARY_CANCEL_TRAINING && request.operation!=AA_MILITARY_TEMPLATE_DUPLICATE && request.operation!=AA_MILITARY_LEADER_LEARN_TRAIT && request.operation!=AA_PRODUCTION_SWAP_VARIANT && request.operation!=AA_PRODUCTION_SET_CONVERSION && request.operation!=AA_MIO_SET_POLICY && request.operation!=AA_NAVY_SET_ENGAGEMENT && request.operation!=AA_NAVY_SET_REPAIR_MODE && request.operation!=AA_PRODUCTION_CREATE_NAVAL && request.operation!=AA_PRODUCTION_ASSIGN_DOCKYARDS && request.operation!=AA_NAVY_REFIT_SHIP && request.operation!=AA_AIR_DEPLOY_WING && request.operation!=AA_AIR_REBASE_WING && request.operation!=AA_AIR_DISBAND_WING && request.operation!=AA_CONSTRUCTION_QUEUE_PROVINCE && request.operation!=AA_CONSTRUCTION_BUILD_RAILWAY && request.operation!=AA_DIPLOMACY_FACTION_ACTION && request.operation!=AA_DIPLOMACY_SEND_VOLUNTEERS && request.operation!=AA_DIPLOMACY_RECALL_VOLUNTEERS && request.operation!=AA_DIPLOMACY_SEND_LEND_LEASE && request.operation!=AA_MARKET_SELL && request.operation!=AA_POLITICS_RELEASE_NATION && request.operation!=AA_INTEL_BECOME_SPYMASTER && request.operation!=AA_PEACE_PASS && request.operation!=AA_NAVAL_INVASION_CREATE && request.operation!=AA_PARADROP_CREATE && request.operation!=AA_PEACE_SELECT_ACTION && request.operation!=AA_AUTONOMY_CHANGE && request.operation!=AA_INTEL_SET_DECRYPTION && request.operation!=AA_INTEL_ACTIVATE_DECRYPTION && request.operation!=AA_OCCUPATION_QUERY && request.operation!=AA_OCCUPATION_SET_LAW && request.operation!=AA_OCCUPATION_SET_TEMPLATE && request.operation!=AA_MIO_QUERY && request.operation!=AA_MIO_UNLOCK_TRAIT && request.operation!=AA_SP_START_PROJECT && request.operation!=AA_PEACE_SELECT_PUPPET && request.operation!=AA_INTEL_QUERY && request.operation!=AA_INTEL_CREATE_AGENCY && request.operation!=AA_INTEL_UPGRADE_AGENCY && request.operation!=AA_INTEL_RECRUIT_OP && request.operation!=AA_INTEL_ASSIGN_MISSION && request.operation!=AA_INTEL_START_OP && request.operation!=AA_DESIGNER_QUERY && request.operation!=AA_DESIGNER_CREATE_VARIANT && request.operation!=AA_DIPLOMACY_SEND_ATTACHE && request.operation!=AA_MARKET_ACCESS && request.operation!=AA_REQUEST_LEND_LEASE && request.operation!=AA_MARKET_QUERY && request.operation!=AA_MARKET_PURCHASE && request.operation!=AA_EVENTS_ACCEPT_POPUP && request.operation!=AA_CONSTRUCTION_CANCEL && request.operation!=AA_UNIT_DISBAND && request.operation!=AA_UNIT_CHANGE_TEMPLATE && request.operation!=AA_FALLBACK_CREATE && request.operation!=AA_AREA_DEFENSE_CREATE && request.operation!=AA_LEADER_RECRUIT && request.operation!=AA_LOCALIZE && request.operation!=AA_DIPLOMACY_CALL_ALLY && request.operation!=AA_FOCUS_DESCRIBE && request.operation!=AA_WORLD_QUERY && request.operation!=AA_MAP_QUERY && request.operation!=AA_RESEARCH_ASSIGN_SCIENTIST && request.operation!=AA_TEMPLATE_UPDATE && request.operation!=AA_ARMY_CREATE_ALL && request.operation!=AA_ARMY_SPLIT_HALF && request.operation!=AA_LEADER_PROMOTE && request.operation!=AA_ARMY_GROUP_CREATE && request.operation!=AA_ARMY_GROUP_ASSIGN && request.operation!=AA_ARMY_GROUP_LEADER_ASSIGN && request.operation!=AA_POLITICS_SELECT_IDEA &&
        request.operation!=AA_POLITICS_REPLACE_IDEA && request.operation!=AA_DOCTRINE_UNLOCK_GRAND && request.operation!=AA_DOCTRINE_UNLOCK_SUB && request.operation!=AA_PRODUCTION_SET_MIO && request.operation!=AA_RESEARCH_CLOSE_SCREEN && request.operation!=AA_EVENTS_DISMISS_POPUP && request.operation!=AA_PEACE_SELECT && request.operation!=AA_PEACE_SUBMIT && request.operation!=AA_PEACE_DONE && request.operation!=AA_TEMPLATE_SUPPORT_DIAG && request.operation!=AA_SUPPLY_MOTOR_SET && request.operation!=AA_ORDER_OPTIONS && request.operation!=AA_OFFENSIVE_SELECTED && request.operation!=AA_DECLARE_OPTIONS && request.operation!=AA_DECLARE_WAR && request.operation!=AA_PLAN_ASSIGN && request.operation!=AA_WAR_CANCEL && request.operation!=AA_OFFENSIVE_DELETE && request.operation!=AA_OFFENSIVE_OPTIONS && request.operation!=AA_OFFENSIVE_CREATE && request.operation!=AA_PLAN_ENABLE && request.operation!=AA_PLAN_DISABLE && request.operation!=AA_FRONTLINE_OPTIONS && request.operation!=AA_FRONTLINE_CREATE && request.operation!=AA_FRONTLINE_DELETE && request.operation!=AA_ARMY_LEADER_OPTIONS && request.operation!=AA_ARMY_LEADER_ASSIGN && request.operation!=AA_ARMY_TRAINING && request.operation!=AA_ARMY_ASSIGN && request.operation!=AA_WAIT && request.operation!=AA_WAR_OPTIONS && request.operation!=AA_WAR_JUSTIFY && request.operation!=AA_DECISION_DESCRIBE && request.operation!=AA_DECISION_SELECT && request.operation!=AA_NAVY_RETURN_HOME && request.operation!=AA_NAVY_ADD_REGION && request.operation!=AA_NAVY_SET_TYPE && request.operation!=AA_NAVY_OPTIONS && request.operation!=AA_AIR_ASSIGN && request.operation!=AA_AIR_ENABLE && request.operation!=AA_AIR_DISABLE && request.operation!=AA_AIR_OPTIONS && request.operation!=AA_AIR_TRAINING && request.operation!=AA_MILITARY_ACCESS && request.operation!=AA_DIPLOMACY_STOP && request.operation!=AA_DIPLOMACY_IMPROVE && request.operation!=AA_ARMY_CREATE && request.operation!=AA_EXERCISE_START && request.operation!=AA_DEPLOYMENT_START && request.operation!=AA_TRAINING_START && request.operation!=AA_TRADE_MODIFY && request.operation!=AA_TRADE_CANCEL && request.operation!=AA_TRADE_IMPORT && request.operation!=AA_ADVISORS_APPOINT && request.operation!=AA_EVENTS_QUERY && request.operation!=AA_EVENTS_CHOOSE && request.operation!=AA_CAMPAIGN_QUERY && request.operation!=AA_POLITICS_QUERY && request.operation!=AA_POLITICS_SELECT && request.operation!=AA_MILITARY_CANCEL && request.operation!=AA_MILITARY_MOVE && request.operation!=AA_MILITARY_ATTACK && request.operation!=AA_CAMPAIGN_LOAD && request.operation!=AA_CAMPAIGN_SAVE && request.operation!=AA_PAUSE && request.operation!=AA_ADVANCE && request.operation!=AA_RESEARCH_QUERY && request.operation!=AA_CONSTRUCTION_QUERY && request.operation!=AA_PRODUCTION_QUERY && request.operation!=AA_FOCUS_QUERY && request.operation!=AA_MILITARY_QUERY && request.operation!=AA_INVENTORY_QUERY && request.operation!=AA_RESEARCH_START && request.operation!=AA_RESEARCH_REPLACE && request.operation!=AA_CONSTRUCTION_QUEUE && request.operation!=AA_PRODUCTION_ASSIGN && request.operation!=AA_PRODUCTION_CREATE && request.operation!=AA_FOCUS_SELECT && request.operation!=AA_MILITARY_REDEPLOY) ||
       (request.operation==AA_MILITARY_ACTIVATE_ABILITY?(!request.hours||request.hours>4096):request.operation==AA_MILITARY_CANCEL_TRAINING?(request.hours>=1024||request.reserved>1024):request.operation==AA_MILITARY_TEMPLATE_DUPLICATE?(request.hours>=256||request.reserved!=0):request.operation==AA_MILITARY_LEADER_LEARN_TRAIT?(!request.hours||request.hours>4096||request.reserved>=256):request.operation==AA_PRODUCTION_SWAP_VARIANT?(request.hours>=2048||request.reserved>=4096):request.operation==AA_PRODUCTION_SET_CONVERSION?(request.hours>=2048||request.reserved>1):request.operation==AA_MIO_SET_POLICY?(request.hours>=256||(request.reserved>=64&&request.reserved!=0xffffu)):request.operation==AA_NAVY_SET_ENGAGEMENT?(request.reserved>4):request.operation==AA_NAVY_SET_REPAIR_MODE?(((request.reserved&0xffu)>3)||(((request.reserved>>8)&0xffu)>1)):request.operation==AA_PRODUCTION_CREATE_NAVAL?(request.hours>=4096||request.reserved!=0):request.operation==AA_PRODUCTION_ASSIGN_DOCKYARDS?(request.hours>=2048||request.reserved>100000):request.operation==AA_NAVY_REFIT_SHIP?((request.reserved&0xffffu)>=4096):request.operation==AA_AIR_DEPLOY_WING?(!request.hours||request.hours>32768||(request.reserved&0xffffu)>=4096):request.operation==AA_AIR_REBASE_WING?(request.reserved>32768):request.operation==AA_AIR_DISBAND_WING?(request.reserved!=0):request.operation==AA_CONSTRUCTION_QUEUE_PROVINCE?(!request.hours||request.hours>100000||!request.reserved||request.reserved>65535):request.operation==AA_CONSTRUCTION_BUILD_RAILWAY?(request.hours<1||request.hours>5||request.reserved!=0):request.operation==AA_DIPLOMACY_FACTION_ACTION?(request.hours>32767||request.reserved>=15):request.operation==AA_DIPLOMACY_SEND_VOLUNTEERS?(!request.hours||request.hours>32767||request.reserved>1):request.operation==AA_DIPLOMACY_RECALL_VOLUNTEERS?(!request.hours||request.hours>32767||request.reserved!=0):request.operation==AA_DIPLOMACY_SEND_LEND_LEASE?(!request.hours||request.hours>32767||request.reserved!=0):request.operation==AA_MARKET_SELL?(request.hours>=4096):request.operation==AA_POLITICS_RELEASE_NATION?(!request.hours||request.hours>32767||request.reserved>7):request.operation==AA_INTEL_BECOME_SPYMASTER||request.operation==AA_PEACE_PASS?(request.hours!=0||request.reserved!=0):request.operation==AA_NAVAL_INVASION_CREATE||request.operation==AA_PARADROP_CREATE?(!request.hours||request.hours>4096||!request.reserved||request.reserved>100000):request.operation==AA_PEACE_SELECT_ACTION?(!request.hours||request.reserved>4):request.operation==AA_AUTONOMY_CHANGE?(!request.hours||request.hours>32767||request.reserved>1):request.operation==AA_INTEL_SET_DECRYPTION?(!request.hours||request.hours>32767||request.reserved>1):request.operation==AA_INTEL_ACTIVATE_DECRYPTION?(!request.hours||request.hours>32767||request.reserved!=0):request.operation==AA_OCCUPATION_QUERY||request.operation==AA_MIO_QUERY||request.operation==AA_INTEL_QUERY||request.operation==AA_INTEL_CREATE_AGENCY||request.operation==AA_INTEL_START_OP?(request.hours!=0||request.reserved!=0):request.operation==AA_OCCUPATION_SET_LAW?(request.hours>32767||(request.reserved>=64&&request.reserved!=0xffffu)):request.operation==AA_OCCUPATION_SET_TEMPLATE?(request.hours>32767||(request.reserved>=256&&request.reserved!=0xffffu)):request.operation==AA_MIO_UNLOCK_TRAIT?(request.hours>=256||request.reserved>=64):request.operation==AA_SP_START_PROJECT?(!request.hours||request.hours>64||request.reserved>=256):request.operation==AA_PEACE_SELECT_PUPPET?(!request.hours||request.hours>32767||!request.reserved||request.reserved>100000):request.operation==AA_INTEL_UPGRADE_AGENCY?(!request.hours||request.hours>=256||request.reserved!=0):request.operation==AA_INTEL_RECRUIT_OP?(request.hours>=128||request.reserved!=0):request.operation==AA_INTEL_ASSIGN_MISSION?(((request.reserved>>24)&0xfu)>8):request.operation==AA_DESIGNER_QUERY?(request.hours!=0||request.reserved!=0):request.operation==AA_DESIGNER_CREATE_VARIANT?(request.hours>1||request.reserved!=0):request.operation==AA_DIPLOMACY_SEND_ATTACHE||request.operation==AA_MARKET_ACCESS?(!request.hours||request.hours>32767||request.reserved>1):request.operation==AA_REQUEST_LEND_LEASE?(!request.hours||request.hours>32767||request.reserved>1024):request.operation==AA_MARKET_QUERY?(request.hours!=0||request.reserved!=0):request.operation==AA_MARKET_PURCHASE?(!request.hours||request.hours>256):request.operation==AA_EVENTS_ACCEPT_POPUP?(!request.hours||request.hours>INT_MAX||request.reserved):request.operation==AA_CONSTRUCTION_CANCEL?(request.hours>=2048||request.reserved>100):request.operation==AA_UNIT_DISBAND?(request.reserved!=0):request.operation==AA_UNIT_CHANGE_TEMPLATE?(request.reserved>=256):request.operation==AA_FALLBACK_CREATE?(!request.hours||request.hours>4096||request.reserved!=0):request.operation==AA_AREA_DEFENSE_CREATE?(!request.hours||request.hours>4096||(request.reserved&~0x1feu)!=0):request.operation==AA_LEADER_RECRUIT?(request.hours<1||request.hours>2||request.reserved!=0):request.operation==AA_DIPLOMACY_CALL_ALLY?(!request.hours||request.hours>32767||!request.reserved||request.reserved>32767||request.hours==request.reserved):request.operation==AA_FOCUS_DESCRIBE?(request.hours>=32768||request.reserved!=0):request.operation==AA_RESEARCH_ASSIGN_SCIENTIST?(!request.hours||request.hours>4096||request.reserved>4096):request.operation==AA_TEMPLATE_UPDATE?((request.hours&0xff000f00u)!=0||((request.hours>>12)&0xfu)>1||((request.hours>>4)&0xfu)>=5||(request.hours&0xfu)>=5||(((request.hours>>12)&0xfu)==1&&((request.hours>>4)&0xfu)>=1)||request.reserved>0x7fffffffu):request.operation==AA_ARMY_CREATE_ALL?(request.hours!=0||request.reserved!=0):request.operation==AA_ARMY_SPLIT_HALF?(!request.hours||request.hours>4096||request.reserved!=0):request.operation==AA_LEADER_PROMOTE?(!request.hours||request.hours>4096||request.reserved!=0):request.operation==AA_ARMY_GROUP_CREATE?(!request.hours||request.hours>4096||request.reserved!=0):request.operation==AA_ARMY_GROUP_ASSIGN?(!request.hours||request.hours>4096||request.reserved>4096):request.operation==AA_ARMY_GROUP_LEADER_ASSIGN?(!request.hours||request.hours>4096||request.reserved>4096):request.operation==AA_POLITICS_SELECT_IDEA?(request.hours>=32768||request.reserved!=0):request.operation==AA_POLITICS_REPLACE_IDEA?((request.hours>>16)>=32768||(request.hours&0xffffu)>=32768||(request.hours>>16)==(request.hours&0xffffu)||request.reserved!=0):request.operation==AA_DOCTRINE_UNLOCK_GRAND?(request.hours>=1024||request.reserved!=0):request.operation==AA_DOCTRINE_UNLOCK_SUB?(((request.hours>>20)&0xffu)>=64||((request.hours>>16)&0xfu)>=16||(request.hours&0xffffu)>=4096||request.reserved!=0):request.operation==AA_PRODUCTION_SET_MIO?((request.hours>>16)>=2048||((request.hours&0xffffu)>=256&&(request.hours&0xffffu)!=0xffffu)||request.reserved!=0):request.operation==AA_PEACE_SELECT?(!request.hours||request.hours>32767||!request.reserved||request.reserved>100000):(request.operation==AA_PEACE_SUBMIT||request.operation==AA_PEACE_DONE)?(request.hours!=0||request.reserved!=0):request.operation==AA_TEMPLATE_SUPPORT_DIAG?(request.hours!=0||request.reserved!=29485):request.operation==AA_SUPPLY_MOTOR_SET?(!request.hours||request.hours>100000||request.reserved>2):(request.operation==AA_DECLARE_OPTIONS||request.operation==AA_DECLARE_WAR)?(!request.hours||request.hours>32767||(request.operation==AA_DECLARE_OPTIONS?request.reserved!=0:(!request.reserved||request.reserved>1024))):(request.operation==AA_OFFENSIVE_SELECTED||request.operation==AA_OFFENSIVE_DELETE||request.operation==AA_OFFENSIVE_OPTIONS||request.operation==AA_OFFENSIVE_CREATE||request.operation==AA_PLAN_ENABLE||request.operation==AA_PLAN_DISABLE||request.operation==AA_FRONTLINE_OPTIONS||request.operation==AA_FRONTLINE_CREATE||request.operation==AA_FRONTLINE_DELETE)?(!request.hours||request.hours>4096||((request.operation==AA_FRONTLINE_OPTIONS||request.operation==AA_OFFENSIVE_OPTIONS)?request.reserved!=0:!request.reserved)):(request.operation==AA_ARMY_LEADER_OPTIONS||request.operation==AA_ARMY_LEADER_ASSIGN)?(!request.hours||request.hours>4096||(request.operation==AA_ARMY_LEADER_OPTIONS?request.reserved!=0:request.reserved>4096)):(request.operation==AA_ARMY_TRAINING)?(!request.hours||request.hours>4096||request.reserved>1):(request.operation==AA_PLAN_ASSIGN)?(!request.reserved||request.reserved>INT_MAX):(request.operation==AA_ARMY_ASSIGN)?(!request.reserved||request.reserved>4096):(request.operation==AA_WAR_OPTIONS||request.operation==AA_WAR_CANCEL)?(!request.hours||request.hours>32767||request.reserved):request.operation==AA_WAR_JUSTIFY?(!request.hours||request.hours>32767||!request.reserved||request.reserved>100000):(request.operation==AA_DECISION_DESCRIBE||request.operation==AA_DECISION_SELECT)?(!request.hours||request.hours>32768||request.reserved):(request.operation==AA_NAVY_RETURN_HOME)?request.reserved!=0:(request.operation==AA_NAVY_ADD_REGION)?(!request.reserved||request.reserved>=4096):request.operation==AA_NAVY_SET_TYPE?request.reserved>9:request.operation==AA_NAVY_OPTIONS?request.reserved!=0:(request.operation==AA_AIR_ASSIGN)?(request.reserved>=4096):request.operation==AA_AIR_ENABLE||request.operation==AA_AIR_DISABLE?(!request.reserved||(request.reserved&(request.reserved-1u))!=0||(request.reserved&~0x3f7ffu)!=0):request.operation==AA_AIR_OPTIONS?request.reserved!=0:(request.operation==AA_MILITARY_ACCESS||request.operation==AA_DIPLOMACY_IMPROVE||request.operation==AA_DIPLOMACY_STOP)?(!request.hours||request.hours>32767||request.reserved):request.operation==AA_ARMY_CREATE?(request.reserved!=0):(request.operation==AA_AIR_TRAINING||request.operation==AA_EXERCISE_START)?(request.reserved>1):request.operation==AA_DEPLOYMENT_START?(request.hours>=1024||request.reserved>=1024):request.operation==AA_TRAINING_START?((request.hours>>24)||(((request.hours>>8)&0xffu)>64u)||((((request.hours>>16)&0xffu)>99u)&&(((request.hours>>16)&0xffu)!=255u))||!request.reserved||request.reserved>100000):request.operation==AA_TRADE_CANCEL?(!request.hours||request.hours>INT_MAX||request.reserved):request.operation==AA_TRADE_MODIFY||request.operation==AA_TRADE_IMPORT?(!request.hours||request.hours>INT_MAX||!request.reserved||request.reserved>1000000):request.operation==AA_ADVISORS_APPOINT?(!request.hours||request.hours>4096||request.reserved):request.operation==AA_EVENTS_DISMISS_POPUP?(!request.hours||request.hours>INT_MAX||request.reserved):request.operation==AA_EVENTS_CHOOSE?(!request.hours||request.hours>INT_MAX||request.reserved>=128):request.operation==AA_MILITARY_CANCEL?((request.version==AA_VERSION&&!request.hours)||request.reserved):request.operation==AA_CAMPAIGN_SAVE||request.operation==AA_CAMPAIGN_LOAD?(request.hours<1||request.hours>AA_CAMPAIGN_MAX_SLOT||request.reserved!=0):(request.operation==AA_MILITARY_REDEPLOY||request.operation==AA_MILITARY_MOVE||request.operation==AA_MILITARY_ATTACK)?((request.version==AA_VERSION&&!request.hours)||!request.reserved||request.reserved>100000):(request.operation==AA_RESEARCH_START||request.operation==AA_RESEARCH_REPLACE)?(request.hours>=16 || !request.reserved || request.reserved>4096):request.operation==AA_CONSTRUCTION_QUEUE?(!request.hours || request.hours>32768 || !request.reserved || request.reserved>65535):request.operation==AA_PRODUCTION_ASSIGN?(request.hours>=2048||request.reserved>100000):request.reserved!=0) ||
       (request.operation==AA_OCCUPATION_QUERY || request.operation==AA_MIO_QUERY || request.operation==AA_INTEL_QUERY || request.operation==AA_DESIGNER_QUERY || request.operation==AA_MARKET_QUERY || request.operation==AA_LOCALIZE || request.operation==AA_WORLD_QUERY || request.operation==AA_MAP_QUERY || request.operation==AA_RESEARCH_CLOSE_SCREEN || request.operation==AA_EVENTS_QUERY || request.operation==AA_CAMPAIGN_QUERY || request.operation==AA_POLITICS_QUERY || request.operation==AA_PAUSE || request.operation==AA_RESEARCH_QUERY || request.operation==AA_CONSTRUCTION_QUERY || request.operation==AA_PRODUCTION_QUERY || request.operation==AA_FOCUS_QUERY || request.operation==AA_MILITARY_QUERY || request.operation==AA_INVENTORY_QUERY?request.hours!=0:(request.operation==AA_ADVANCE || request.operation==AA_WAIT) && (request.hours<1 || request.hours>(request.operation==AA_WAIT?720u:24u))))code=AA_BAD_REQUEST;
    else if(request.id<=g_lastActionId)code=AA_DUPLICATE;
    else if(NativeAdapter_ObserverRestricted() && request.operation!=AA_PAUSE && request.operation!=AA_WAIT && request.operation!=AA_PEACE_SELECT && request.operation!=AA_PEACE_SUBMIT && request.operation!=AA_PEACE_DONE && request.operation!=AA_EVENTS_QUERY && request.operation!=AA_EVENTS_CHOOSE && request.operation!=AA_EVENTS_DISMISS_POPUP && request.operation!=AA_EVENTS_ACCEPT_POPUP &&
            request.operation!=AA_RESEARCH_QUERY && request.operation!=AA_RESEARCH_START && request.operation!=AA_RESEARCH_REPLACE && request.operation!=AA_RESEARCH_CLOSE_SCREEN && request.operation!=AA_RESEARCH_ASSIGN_SCIENTIST &&
            request.operation!=AA_FOCUS_QUERY && request.operation!=AA_FOCUS_DESCRIBE && request.operation!=AA_FOCUS_SELECT &&
            request.operation!=AA_PRODUCTION_QUERY && request.operation!=AA_PRODUCTION_ASSIGN && request.operation!=AA_PRODUCTION_SET_MIO &&
            (request.operation!=AA_PRODUCTION_CREATE || !NativeAdapter_RestrictedProductionCreateReady()) && request.operation!=AA_INVENTORY_QUERY &&
            request.operation!=AA_CONSTRUCTION_QUERY && request.operation!=AA_CONSTRUCTION_QUEUE && request.operation!=AA_CONSTRUCTION_CANCEL &&
            request.operation!=AA_TRADE_IMPORT && request.operation!=AA_TRADE_MODIFY && request.operation!=AA_TRADE_CANCEL &&
            request.operation!=AA_POLITICS_QUERY && request.operation!=AA_POLITICS_SELECT && request.operation!=AA_POLITICS_SELECT_IDEA && request.operation!=AA_POLITICS_REPLACE_IDEA && request.operation!=AA_DOCTRINE_UNLOCK_GRAND && request.operation!=AA_DOCTRINE_UNLOCK_SUB && request.operation!=AA_ADVISORS_APPOINT && request.operation!=AA_DECISION_DESCRIBE && request.operation!=AA_DECISION_SELECT && request.operation!=AA_WAR_OPTIONS && request.operation!=AA_WAR_JUSTIFY && request.operation!=AA_WAR_CANCEL && request.operation!=AA_DECLARE_OPTIONS && request.operation!=AA_DECLARE_WAR && request.operation!=AA_DIPLOMACY_CALL_ALLY &&
            (!NativeAdapter_MarketAid1201Ready() || (request.operation!=AA_DIPLOMACY_IMPROVE && request.operation!=AA_DIPLOMACY_STOP && request.operation!=AA_MILITARY_ACCESS && request.operation!=AA_DIPLOMACY_SEND_ATTACHE && request.operation!=AA_MARKET_ACCESS && request.operation!=AA_REQUEST_LEND_LEASE && request.operation!=AA_MARKET_QUERY && request.operation!=AA_MARKET_PURCHASE)) &&
            (!NativeAdapter_EquipmentDesigner1201Ready() || (request.operation!=AA_DESIGNER_QUERY && request.operation!=AA_DESIGNER_CREATE_VARIANT)) &&
            (!NativeAdapter_Occupation1201Ready() || (request.operation!=AA_OCCUPATION_QUERY && request.operation!=AA_OCCUPATION_SET_LAW && request.operation!=AA_OCCUPATION_SET_TEMPLATE)) &&
            (!NativeAdapter_MioTraits1201Ready() || (request.operation!=AA_MIO_QUERY && request.operation!=AA_MIO_UNLOCK_TRAIT)) &&
            (!NativeAdapter_SpecialProjectStart1201Ready() || request.operation!=AA_SP_START_PROJECT) &&
            (!NativeAdapter_Intelligence1201Ready() || (request.operation!=AA_INTEL_QUERY && request.operation!=AA_INTEL_CREATE_AGENCY && request.operation!=AA_INTEL_UPGRADE_AGENCY && request.operation!=AA_INTEL_RECRUIT_OP && request.operation!=AA_INTEL_ASSIGN_MISSION && request.operation!=AA_INTEL_START_OP && request.operation!=AA_INTEL_SET_DECRYPTION && request.operation!=AA_INTEL_ACTIVATE_DECRYPTION)) &&
            (!NativeAdapter_InvasionParadrop1201Ready() || (request.operation!=AA_NAVAL_INVASION_CREATE && request.operation!=AA_PARADROP_CREATE)) &&
            (!NativeAdapter_Autonomy1201Ready() || request.operation!=AA_AUTONOMY_CHANGE) &&
            (!NativeAdapter_Plan1CombatProd1201Ready() || (request.operation!=AA_MILITARY_ACTIVATE_ABILITY && request.operation!=AA_MILITARY_CANCEL_TRAINING && request.operation!=AA_MILITARY_TEMPLATE_DUPLICATE && request.operation!=AA_MILITARY_LEADER_LEARN_TRAIT && request.operation!=AA_PRODUCTION_SWAP_VARIANT && request.operation!=AA_PRODUCTION_SET_CONVERSION && request.operation!=AA_MIO_SET_POLICY)) &&
            (!NativeAdapter_Plan1NavyAirCon1201Ready() || (request.operation!=AA_NAVY_SET_ENGAGEMENT && request.operation!=AA_NAVY_SET_REPAIR_MODE && request.operation!=AA_PRODUCTION_CREATE_NAVAL && request.operation!=AA_PRODUCTION_ASSIGN_DOCKYARDS && request.operation!=AA_NAVY_REFIT_SHIP && request.operation!=AA_AIR_DEPLOY_WING && request.operation!=AA_AIR_REBASE_WING && request.operation!=AA_AIR_DISBAND_WING && request.operation!=AA_CONSTRUCTION_QUEUE_PROVINCE && request.operation!=AA_CONSTRUCTION_BUILD_RAILWAY)) &&
            (!NativeAdapter_Plan1Diplo1201Ready() || (request.operation!=AA_DIPLOMACY_FACTION_ACTION && request.operation!=AA_DIPLOMACY_SEND_VOLUNTEERS && request.operation!=AA_DIPLOMACY_RECALL_VOLUNTEERS && request.operation!=AA_DIPLOMACY_SEND_LEND_LEASE && request.operation!=AA_POLITICS_RELEASE_NATION && request.operation!=AA_INTEL_BECOME_SPYMASTER)) &&
            (!NativeAdapter_MarketSell1201Ready() || request.operation!=AA_MARKET_SELL) &&
            request.operation!=AA_PEACE_SELECT_PUPPET && request.operation!=AA_PEACE_SELECT_ACTION && request.operation!=AA_PEACE_PASS &&
            request.operation!=AA_MILITARY_QUERY && request.operation!=AA_MILITARY_REDEPLOY && request.operation!=AA_MILITARY_MOVE && request.operation!=AA_MILITARY_ATTACK && request.operation!=AA_MILITARY_CANCEL && request.operation!=AA_ORDER_OPTIONS &&
            !DivisionOperation(request.operation) &&
            request.operation!=AA_UNIT_DISBAND && request.operation!=AA_UNIT_CHANGE_TEMPLATE && request.operation!=AA_FALLBACK_CREATE && request.operation!=AA_AREA_DEFENSE_CREATE &&
            request.operation!=AA_SUPPLY_MOTOR_SET &&
            request.operation!=AA_AIR_TRAINING && request.operation!=AA_AIR_ASSIGN && request.operation!=AA_AIR_ENABLE && request.operation!=AA_AIR_DISABLE && request.operation!=AA_AIR_OPTIONS &&
            request.operation!=AA_NAVY_ADD_REGION && request.operation!=AA_NAVY_SET_TYPE && request.operation!=AA_NAVY_OPTIONS && request.operation!=AA_NAVY_RETURN_HOME &&
            request.operation!=AA_TRAINING_START && request.operation!=AA_DEPLOYMENT_START && request.operation!=AA_TEMPLATE_UPDATE &&
            request.operation!=AA_ARMY_CREATE && request.operation!=AA_EXERCISE_START && request.operation!=AA_ARMY_ASSIGN && request.operation!=AA_ARMY_TRAINING &&
            request.operation!=AA_ARMY_LEADER_OPTIONS && request.operation!=AA_ARMY_LEADER_ASSIGN &&
            request.operation!=AA_ARMY_CREATE_ALL && request.operation!=AA_ARMY_SPLIT_HALF && request.operation!=AA_LEADER_PROMOTE && request.operation!=AA_LEADER_RECRUIT && request.operation!=AA_MAP_QUERY && request.operation!=AA_LOCALIZE && request.operation!=AA_WORLD_QUERY && request.operation!=AA_ARMY_GROUP_CREATE && request.operation!=AA_ARMY_GROUP_ASSIGN && request.operation!=AA_ARMY_GROUP_LEADER_ASSIGN &&
            request.operation!=AA_FRONTLINE_OPTIONS && request.operation!=AA_FRONTLINE_CREATE && request.operation!=AA_FRONTLINE_DELETE &&
            request.operation!=AA_OFFENSIVE_OPTIONS && request.operation!=AA_OFFENSIVE_CREATE && request.operation!=AA_OFFENSIVE_SELECTED && request.operation!=AA_OFFENSIVE_DELETE &&
            request.operation!=AA_PLAN_ASSIGN && request.operation!=AA_PLAN_ENABLE && request.operation!=AA_PLAN_DISABLE &&
            request.operation!=AA_CAMPAIGN_QUERY && request.operation!=AA_CAMPAIGN_SAVE && request.operation!=AA_CAMPAIGN_LOAD)code=AA_CONTEXT;
    else if(NativeAdapter_ObserverRestricted() && (request.operation==AA_WAIT || request.operation==AA_PEACE_SELECT || request.operation==AA_PEACE_SUBMIT || request.operation==AA_PEACE_DONE || request.operation==AA_EVENTS_ACCEPT_POPUP || (request.operation==AA_RESEARCH_START||request.operation==AA_RESEARCH_REPLACE||request.operation==AA_RESEARCH_CLOSE_SCREEN||request.operation==AA_RESEARCH_ASSIGN_SCIENTIST) ||
            request.operation==AA_FOCUS_SELECT || request.operation==AA_PRODUCTION_ASSIGN || request.operation==AA_PRODUCTION_SET_MIO || request.operation==AA_PRODUCTION_CREATE || request.operation==AA_CONSTRUCTION_QUEUE || request.operation==AA_CONSTRUCTION_CANCEL || request.operation==AA_TRADE_IMPORT || request.operation==AA_TRADE_MODIFY || request.operation==AA_TRADE_CANCEL || request.operation==AA_POLITICS_SELECT || request.operation==AA_POLITICS_SELECT_IDEA || request.operation==AA_POLITICS_REPLACE_IDEA || request.operation==AA_DOCTRINE_UNLOCK_GRAND || request.operation==AA_DOCTRINE_UNLOCK_SUB || request.operation==AA_ADVISORS_APPOINT || request.operation==AA_DECISION_DESCRIBE || request.operation==AA_DECISION_SELECT || request.operation==AA_WAR_OPTIONS || request.operation==AA_WAR_JUSTIFY || request.operation==AA_WAR_CANCEL || request.operation==AA_DECLARE_OPTIONS || request.operation==AA_DECLARE_WAR || request.operation==AA_DIPLOMACY_CALL_ALLY || request.operation==AA_DIPLOMACY_IMPROVE || request.operation==AA_DIPLOMACY_STOP || request.operation==AA_MILITARY_ACCESS || request.operation==AA_DIPLOMACY_SEND_ATTACHE || request.operation==AA_MARKET_ACCESS || request.operation==AA_REQUEST_LEND_LEASE || request.operation==AA_MARKET_PURCHASE || request.operation==AA_DESIGNER_CREATE_VARIANT || request.operation==AA_OCCUPATION_SET_LAW || request.operation==AA_OCCUPATION_SET_TEMPLATE || request.operation==AA_MIO_UNLOCK_TRAIT || request.operation==AA_SP_START_PROJECT || request.operation==AA_PEACE_SELECT_PUPPET || request.operation==AA_PEACE_SELECT_ACTION || request.operation==AA_PEACE_PASS || request.operation==AA_AUTONOMY_CHANGE || request.operation==AA_NAVAL_INVASION_CREATE || request.operation==AA_PARADROP_CREATE || request.operation==AA_MILITARY_ACTIVATE_ABILITY || request.operation==AA_MILITARY_CANCEL_TRAINING || request.operation==AA_MILITARY_TEMPLATE_DUPLICATE || request.operation==AA_MILITARY_LEADER_LEARN_TRAIT || request.operation==AA_PRODUCTION_SWAP_VARIANT || request.operation==AA_PRODUCTION_SET_CONVERSION || request.operation==AA_MIO_SET_POLICY || request.operation==AA_NAVY_SET_ENGAGEMENT || request.operation==AA_NAVY_SET_REPAIR_MODE || request.operation==AA_PRODUCTION_CREATE_NAVAL || request.operation==AA_PRODUCTION_ASSIGN_DOCKYARDS || request.operation==AA_NAVY_REFIT_SHIP || request.operation==AA_AIR_DEPLOY_WING || request.operation==AA_AIR_REBASE_WING || request.operation==AA_AIR_DISBAND_WING || request.operation==AA_CONSTRUCTION_QUEUE_PROVINCE || request.operation==AA_CONSTRUCTION_BUILD_RAILWAY || request.operation==AA_DIPLOMACY_FACTION_ACTION || request.operation==AA_DIPLOMACY_SEND_VOLUNTEERS || request.operation==AA_DIPLOMACY_RECALL_VOLUNTEERS || request.operation==AA_DIPLOMACY_SEND_LEND_LEASE || request.operation==AA_MARKET_SELL || request.operation==AA_POLITICS_RELEASE_NATION || request.operation==AA_INTEL_BECOME_SPYMASTER || request.operation==AA_INTEL_CREATE_AGENCY || request.operation==AA_INTEL_UPGRADE_AGENCY || request.operation==AA_INTEL_RECRUIT_OP || request.operation==AA_INTEL_ASSIGN_MISSION || request.operation==AA_INTEL_START_OP || request.operation==AA_INTEL_SET_DECRYPTION || request.operation==AA_INTEL_ACTIVATE_DECRYPTION ||
            request.operation==AA_MILITARY_REDEPLOY || request.operation==AA_MILITARY_MOVE || request.operation==AA_MILITARY_ATTACK || request.operation==AA_MILITARY_CANCEL || request.operation==AA_ORDER_OPTIONS ||
            DivisionOperation(request.operation) ||
            request.operation==AA_UNIT_DISBAND || request.operation==AA_UNIT_CHANGE_TEMPLATE || request.operation==AA_FALLBACK_CREATE || request.operation==AA_AREA_DEFENSE_CREATE ||
            request.operation==AA_SUPPLY_MOTOR_SET ||
            request.operation==AA_AIR_TRAINING || request.operation==AA_AIR_ASSIGN || request.operation==AA_AIR_ENABLE || request.operation==AA_AIR_DISABLE || request.operation==AA_AIR_OPTIONS ||
            request.operation==AA_NAVY_ADD_REGION || request.operation==AA_NAVY_SET_TYPE || request.operation==AA_NAVY_OPTIONS || request.operation==AA_NAVY_RETURN_HOME ||
            request.operation==AA_TRAINING_START || request.operation==AA_DEPLOYMENT_START || request.operation==AA_TEMPLATE_UPDATE ||
            request.operation==AA_ARMY_CREATE || request.operation==AA_EXERCISE_START || request.operation==AA_ARMY_ASSIGN || request.operation==AA_ARMY_TRAINING ||
            request.operation==AA_ARMY_LEADER_OPTIONS || request.operation==AA_ARMY_LEADER_ASSIGN ||
            request.operation==AA_ARMY_CREATE_ALL || request.operation==AA_ARMY_SPLIT_HALF || request.operation==AA_LEADER_PROMOTE || request.operation==AA_LEADER_RECRUIT || request.operation==AA_ARMY_GROUP_CREATE || request.operation==AA_ARMY_GROUP_ASSIGN || request.operation==AA_ARMY_GROUP_LEADER_ASSIGN ||
            request.operation==AA_FRONTLINE_OPTIONS || request.operation==AA_FRONTLINE_CREATE || request.operation==AA_FRONTLINE_DELETE ||
            request.operation==AA_OFFENSIVE_OPTIONS || request.operation==AA_OFFENSIVE_CREATE || request.operation==AA_OFFENSIVE_SELECTED || request.operation==AA_OFFENSIVE_DELETE ||
            request.operation==AA_PLAN_ASSIGN || request.operation==AA_PLAN_ENABLE || request.operation==AA_PLAN_DISABLE ||
            request.operation==AA_CAMPAIGN_SAVE || request.operation==AA_CAMPAIGN_LOAD) && !NativeAdapter_LimitedPlayerReady())code=AA_CONTEXT;
    else {
        unsigned prePaused=0;
        int skipPublish=ActionIsReadOnlyQuery(request.operation) && g_revision && g_last &&
            now>=g_view->snapshot.published_ms && (now-g_view->snapshot.published_ms<500) &&
            g_worldBound && !g_loadDepth && !g_loadFailed && !g_worldDestroyed &&
            (g_view->snapshot.flags&AO_WORLD) && g_view->snapshot.paused==1 &&
            request.instance==g_instance && request.world==g_worldEpoch &&
            NativeAdapter_TimeRead(&prePaused) && prePaused==1;
        if(!skipPublish) {g_last=0;ObservationPublishLocked(GetCurrentThreadId());now=GetTickCount64();}
        g_lastActionId=request.id;
        if(request.instance!=g_instance)code=AA_SESSION;
        else if(!g_worldBound || request.world!=g_worldEpoch)code=AA_WORLD;
        else if(request.deadline<=now || request.deadline-now>120000)code=AA_EXPIRED;
        else if(request.operation!=AA_RESEARCH_QUERY && request.operation!=AA_CONSTRUCTION_QUERY && request.operation!=AA_PRODUCTION_QUERY && request.operation!=AA_FOCUS_QUERY && request.operation!=AA_FOCUS_DESCRIBE && request.operation!=AA_MILITARY_QUERY && request.operation!=AA_INVENTORY_QUERY && request.operation!=AA_MAP_QUERY && request.operation!=AA_LOCALIZE && request.operation!=AA_WORLD_QUERY && request.operation!=AA_MARKET_QUERY && (request.revision!=g_actionRevision || now-g_view->snapshot.published_ms>1000))code=AA_REVISION;
        else if((request.operation==AA_RESEARCH_QUERY || request.operation==AA_CONSTRUCTION_QUERY || request.operation==AA_PRODUCTION_QUERY || request.operation==AA_FOCUS_QUERY || request.operation==AA_FOCUS_DESCRIBE || request.operation==AA_MILITARY_QUERY || request.operation==AA_INVENTORY_QUERY || request.operation==AA_MAP_QUERY || request.operation==AA_LOCALIZE || request.operation==AA_WORLD_QUERY || request.operation==AA_MARKET_QUERY)?(!g_activeApp || !NativeAdapter_IsCurrentApp(g_activeApp) || Singleplayer()!=1):(!ActionContextForRequest(&request) || !NativeAdapter_TimeRead(&paused)))code=AA_CONTEXT;
        else if(g_pendingAction.id||g_campaignLoad.id)code=AA_BUSY;
    }
    before=GameDate_GetRaw();
    if(code) {ActionReply(&request,AA_REJECTED,code,before);return;}
    if(request.operation==AA_WAIT) {
        int reason;
        if(!paused || !ReadWaitConfig(&request)) {ActionReply(&request,AA_REJECTED,AA_BAD_REQUEST,before);return;}
        {int peace=NativeAdapter_PeacePending();if(peace) {g_waitInitial=1;ActionReply(&request,AA_REJECTED,peace>0?AA_PEACE_REQUIRED:AA_CONTEXT,before);return;}}
        reason=NativeAdapter_WaitCheck(g_waitHeader.flags,g_waitWatches,g_waitHeader.count,&g_waitUnit);
        if(reason<0) {ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);return;}
        if(reason) {g_waitReason=(unsigned)reason;g_waitLostProv=(reason&AW_REASON_TERRITORY_LOST)?NativeAdapter_WaitLostProvince():0;g_waitInitial=1;ActionReply(&request,AA_REJECTED,AA_ATTENTION_REQUIRED,before);return;}
        request.operation=AA_ADVANCE;
    }
    if(request.operation==AA_PEACE_SELECT || request.operation==AA_PEACE_SELECT_PUPPET || request.operation==AA_PEACE_SELECT_ACTION) {
        int selected=paused?(request.operation==AA_PEACE_SELECT_ACTION?NativeAdapter_PeaceSelectAction(request.hours,request.reserved,request.world,request.revision):request.operation==AA_PEACE_SELECT_PUPPET?NativeAdapter_PeaceSelectPuppet(request.hours,request.reserved,request.world,request.revision):NativeAdapter_PeaceSelect(request.hours,request.reserved,request.world,request.revision)):0;
        g_last=0;ObservationPublishLocked(GetCurrentThreadId());ActionReply(&request,selected>0?AA_DONE:AA_REJECTED,selected>0?AA_OK:selected<0?AA_NATIVE:AA_CONTEXT,before);return;
    }
    if(request.operation==AA_PEACE_SUBMIT || request.operation==AA_PEACE_DONE) {
        int queued=paused&&(request.operation==AA_PEACE_SUBMIT?NativeAdapter_PeaceSubmit(request.world,request.revision):NativeAdapter_PeaceDone(request.world,request.revision));
        if(!queued)ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);else {g_pendingAction=request;g_actionBefore=before;}return;
    }
    if(request.operation==AA_TEMPLATE_SUPPORT_DIAG) {
        if(!paused||!NativeAdapter_TemplateSupportDiagnosticAdd(request.hours,request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}return;
    }
    if(request.operation==AA_WAR_CANCEL) {
        if(!paused||!NativeAdapter_WarCancelJustification(request.hours))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}return;
    }
    if(request.operation==AA_DECLARE_OPTIONS) {
        char output[4352],temp[4352];_snprintf_s(output,sizeof(output),_TRUNCATE,"%s\\diplomacy-%lu-%016llx.json",g_actionRoot,GetCurrentProcessId(),request.id);
        _snprintf_s(temp,sizeof(temp),_TRUNCATE,"%s.tmp",output);
        code=paused&&NativeAdapter_DeclarationOptions(temp,request.hours,request.world,request.revision)&&MoveFileExA(temp,output,MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH)?AA_OK:AA_NATIVE;
        if(code)DeleteFileA(temp);ActionReply(&request,AA_DONE,code,before);return;
    }
    if(request.operation==AA_DECLARE_WAR) {
        if(!paused||!NativeAdapter_DeclareWar(request.hours,request.reserved,request.world,request.revision))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}return;
    }
    if(request.operation==AA_WAR_OPTIONS) {
        char output[4352],temp[4352];_snprintf_s(output,sizeof(output),_TRUNCATE,"%s\\diplomacy-%lu-%016llx.json",g_actionRoot,GetCurrentProcessId(),request.id);
        _snprintf_s(temp,sizeof(temp),_TRUNCATE,"%s.tmp",output);
        code=paused&&NativeAdapter_WarJustificationOptions(temp,request.hours)&&MoveFileExA(temp,output,MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH)?AA_OK:AA_NATIVE;
        if(code)DeleteFileA(temp);ActionReply(&request,AA_DONE,code,before);return;
    }
    if(request.operation==AA_WAR_JUSTIFY) {
        if(!paused||!NativeAdapter_WarJustifyState(request.hours,request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}return;
    }
    if(request.operation==AA_DECISION_DESCRIBE) {
        char output[4352],temp[4352];_snprintf_s(output,sizeof(output),_TRUNCATE,"%s\\decisions-%lu-%016llx.json",g_actionRoot,GetCurrentProcessId(),request.id);
        _snprintf_s(temp,sizeof(temp),_TRUNCATE,"%s.tmp",output);
        code=paused&&NativeAdapter_DecisionDescribe(temp,request.hours)&&MoveFileExA(temp,output,MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH)?AA_OK:AA_NATIVE;
        if(code)DeleteFileA(temp);ActionReply(&request,AA_DONE,code,before);return;
    }
    if(request.operation==AA_DECISION_SELECT) {
        if(!paused||!NativeAdapter_DecisionSelect(request.hours,request.world))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}return;
    }
    if(request.operation==AA_NAVY_RETURN_HOME) {
        if(!paused||!NativeAdapter_NavyReturnHome(AaUnit(&request)))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}return;
    }
    if(request.operation==AA_NAVY_OPTIONS) {
        char output[4352],temp[4352];_snprintf_s(output,sizeof(output),_TRUNCATE,"%s\\navy-%lu-%016llx.json",g_actionRoot,GetCurrentProcessId(),request.id);
        _snprintf_s(temp,sizeof(temp),_TRUNCATE,"%s.tmp",output);
        code=paused&&NativeAdapter_NavyRegionOptions(temp,AaUnit(&request))&&MoveFileExA(temp,output,MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH)?AA_OK:AA_NATIVE;
        if(code)DeleteFileA(temp);ActionReply(&request,AA_DONE,code,before);return;
    }
    if(request.operation==AA_NAVY_ADD_REGION||request.operation==AA_NAVY_SET_TYPE) {
        int ok=paused&&(request.operation==AA_NAVY_ADD_REGION?NativeAdapter_NavyAddRegion(AaUnit(&request),request.reserved):NativeAdapter_NavySetType(AaUnit(&request),request.reserved));
        if(!ok)ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);else {g_pendingAction=request;g_actionBefore=before;}return;
    }
    if(request.operation==AA_AIR_OPTIONS) {
        char output[4352],temp[4352];_snprintf_s(output,sizeof(output),_TRUNCATE,"%s\\air-%lu-%016llx.json",g_actionRoot,GetCurrentProcessId(),request.id);
        _snprintf_s(temp,sizeof(temp),_TRUNCATE,"%s.tmp",output);
        code=paused&&NativeAdapter_AirRegionOptions(temp,AaUnit(&request))&&MoveFileExA(temp,output,MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH)?AA_OK:AA_NATIVE;
        if(code)DeleteFileA(temp);ActionReply(&request,AA_DONE,code,before);return;
    }
    if(request.operation==AA_AIR_ASSIGN||request.operation==AA_AIR_ENABLE||request.operation==AA_AIR_DISABLE) {
        int ok=paused&&(request.operation==AA_AIR_ASSIGN?NativeAdapter_AirAssignRegion(AaUnit(&request),request.reserved):NativeAdapter_AirSetMission(AaUnit(&request),request.reserved,request.operation==AA_AIR_ENABLE));
        if(!ok)ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);else {g_pendingAction=request;g_actionBefore=before;}return;
    }
    if(request.operation==AA_AIR_TRAINING) {
        if(!paused||!NativeAdapter_AirTraining(AaUnit(&request),request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}return;
    }
    if(request.operation==AA_MILITARY_ACCESS||request.operation==AA_DIPLOMACY_IMPROVE||request.operation==AA_DIPLOMACY_STOP) {
        if(!paused||!(request.operation==AA_MILITARY_ACCESS?NativeAdapter_MilitaryAccessRequest(request.hours,request.world):request.operation==AA_DIPLOMACY_STOP?NativeAdapter_DiplomacyStop(request.hours):NativeAdapter_DiplomacyImprove(request.hours)))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}return;
    }
    if(request.operation==AA_ADVISORS_APPOINT) {
        if(!paused||!NativeAdapter_AdvisorsAppoint(request.hours))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}return;
    }
    if(request.operation==AA_EVENTS_QUERY) {
        char output[4352],temp[4352];_snprintf_s(output,sizeof(output),_TRUNCATE,"%s\\events-%lu-%016llx.json",g_actionRoot,GetCurrentProcessId(),request.id);
        _snprintf_s(temp,sizeof(temp),_TRUNCATE,"%s.tmp",output);
        code=NativeAdapter_EventsJson(temp)&&MoveFileExA(temp,output,MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH)?AA_OK:AA_NATIVE;
        if(code)DeleteFileA(temp);ActionReply(&request,AA_DONE,code,before);return;
    }
    if(request.operation==AA_OFFENSIVE_DELETE) {
        int ok=paused&&NativeAdapter_OffensiveDelete(request.hours,request.reserved);
        if(!ok)ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);else {g_pendingAction=request;g_actionBefore=before;}return;
    }
    if(request.operation==AA_SUPPLY_MOTOR_SET){
        if(!paused||!NativeAdapter_SupplyMotorSet(request.hours,request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}return;
    }
    if (DivisionOperation(request.operation)) {
        DivisionRequest(&request,paused,before);
        return;
    }
    if(request.operation==AA_ORDER_OPTIONS){
        char output[4352],temp[4352];_snprintf_s(output,sizeof(output),_TRUNCATE,"%s\\military-%lu-%016llx.json",g_actionRoot,GetCurrentProcessId(),request.id);
        _snprintf_s(temp,sizeof(temp),_TRUNCATE,"%s.tmp",output);
        code=paused&&NativeAdapter_OrdinaryOrderOptions(temp,AaUnit(&request))&&MoveFileExA(temp,output,MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH)?AA_OK:AA_NATIVE;
        if(code)DeleteFileA(temp);ActionReply(&request,AA_DONE,code,before);return;
    }
    if(request.operation==AA_OFFENSIVE_OPTIONS) {
        char output[4352];_snprintf_s(output,sizeof(output),_TRUNCATE,"%s\\military-%lu-%016llx.json",g_actionRoot,GetCurrentProcessId(),request.id);
        code=paused&&NativeAdapter_OffensiveOptions(output,request.hours,request.world,request.revision)?AA_OK:AA_CONTEXT;ActionReply(&request,AA_DONE,code,before);return;
    }
    if(request.operation==AA_OFFENSIVE_SELECTED) {
        if(!ReadSelectedUnits(&request))ActionReply(&request,AA_REJECTED,AA_BAD_REQUEST,before);
        else if(!paused||!NativeAdapter_OffensiveCreateSelected(request.hours,request.reserved,request.world,request.revision,g_selectedUnits,g_selectedCount))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}return;
    }
    if(request.operation==AA_OFFENSIVE_CREATE) {
        int ok=paused&&NativeAdapter_OffensiveCreate(request.hours,request.reserved,request.world,request.revision);
        if(!ok)ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);else {g_pendingAction=request;g_actionBefore=before;}return;
    }
    if(request.operation==AA_PLAN_ENABLE || request.operation==AA_PLAN_DISABLE) {
        int ok=paused&&NativeAdapter_PlanSet(request.hours,request.reserved,request.operation==AA_PLAN_ENABLE);
        if(!ok)ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);else {g_pendingAction=request;g_actionBefore=before;}return;
    }
    if(request.operation==AA_FRONTLINE_OPTIONS) {
        char output[4352];_snprintf_s(output,sizeof(output),_TRUNCATE,"%s\\military-%lu-%016llx.json",g_actionRoot,GetCurrentProcessId(),request.id);
        code=paused&&NativeAdapter_FrontlineOptions(output,request.hours,request.world,request.revision)?AA_OK:AA_CONTEXT;ActionReply(&request,AA_DONE,code,before);return;
    }
    if(request.operation==AA_FRONTLINE_CREATE || request.operation==AA_FRONTLINE_DELETE) {
        int ok=paused&&(request.operation==AA_FRONTLINE_CREATE?NativeAdapter_FrontlineCreate(request.hours,request.reserved,request.world,request.revision):NativeAdapter_FrontlineDelete(request.hours,request.reserved));
        if(!ok)ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);else {g_pendingAction=request;g_actionBefore=before;}return;
    }
    if(request.operation==AA_ARMY_LEADER_OPTIONS) {
        char output[4352];_snprintf_s(output,sizeof(output),_TRUNCATE,"%s\\military-%lu-%016llx.json",g_actionRoot,GetCurrentProcessId(),request.id);
        code=paused&&NativeAdapter_ArmyLeaderOptions(output,request.hours,request.world,request.revision)?AA_OK:AA_CONTEXT;ActionReply(&request,AA_DONE,code,before);return;
    }
    if(request.operation==AA_ARMY_LEADER_ASSIGN) {
        if(!paused||!NativeAdapter_ArmyLeaderAssign(request.hours,request.reserved,request.world,request.revision))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}return;
    }
    if(request.operation==AA_ARMY_TRAINING) {
        if(!paused || !NativeAdapter_ArmyTraining(request.hours,request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}return;
    }
    if(request.operation==AA_PLAN_ASSIGN) {
        if(!paused || !NativeAdapter_PlanAssign(AaUnit(&request),request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}return;
    }
    if(request.operation==AA_ARMY_ASSIGN) {
        if(!paused || !NativeAdapter_ArmyAssign(AaUnit(&request),request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}return;
    }
    if(request.operation==AA_ARMY_CREATE||request.operation==AA_EXERCISE_START) {
        int ok=paused&&(request.operation==AA_ARMY_CREATE?NativeAdapter_ArmyCreate(AaUnit(&request)):NativeAdapter_ExerciseStart(AaUnit(&request),request.reserved));
        if(!ok)ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);else {g_pendingAction=request;g_actionBefore=before;}return;
    }
    if(request.operation==AA_DEPLOYMENT_START) {
        if(!paused||!NativeAdapter_DeploymentStart(request.hours,request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}return;
    }
    if(request.operation==AA_TRAINING_START) {
        if(!paused||!NativeAdapter_TrainingStart(request.hours,request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}return;
    }
    if(request.operation==AA_TRADE_MODIFY||request.operation==AA_TRADE_CANCEL) {
        if(!paused||!NativeAdapter_TradeAdjust(request.hours,request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}return;
    }
    if(request.operation==AA_TRADE_IMPORT) {
        if(!paused||!NativeAdapter_TradeImport(request.hours,request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}return;
    }
    if(request.operation==AA_EVENTS_CHOOSE) {
        if(!paused||!NativeAdapter_EventsChoose(request.hours,request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}return;
    }
    if(request.operation==AA_EVENTS_DISMISS_POPUP) {
        if(!paused||!NativeAdapter_EventsDismissPopup(request.hours))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}return;
    }
    if(request.operation==AA_CAMPAIGN_LOAD) {
        char save[4352];BY_HANDLE_FILE_INFORMATION fileInfo;
        if(!paused || !g_load || !g_actionUser[0] || !NativeAdapter_CampaignLoadReady() ||
           !CampaignPath(request.hours,0,save,sizeof(save)) || CampaignDirectoryOpen(&g_campaignDirectory,0)!=1)code=AA_CONTEXT;
        else {
            // Pin the selected file against concurrent writes/deletion until completion.
            g_campaignFile=CreateFileA(save,GENERIC_READ,FILE_SHARE_READ,NULL,OPEN_EXISTING,FILE_FLAG_OPEN_REPARSE_POINT,NULL);
            if(g_campaignFile==INVALID_HANDLE_VALUE)code=GetLastError()==ERROR_FILE_NOT_FOUND?AA_NOT_FOUND:AA_CONTEXT;
            else if(!GetFileInformationByHandle(g_campaignFile,&fileInfo) ||
                    (fileInfo.dwFileAttributes&(FILE_ATTRIBUTE_DIRECTORY|FILE_ATTRIBUTE_REPARSE_POINT)) ||
                    (!fileInfo.nFileSizeHigh&&!fileInfo.nFileSizeLow))code=AA_NATIVE;
        }
        if(code) {
            if(g_campaignFile!=INVALID_HANDLE_VALUE)CloseHandle(g_campaignFile);g_campaignFile=INVALID_HANDLE_VALUE;CampaignDirectoryClose(&g_campaignDirectory);
            ActionReply(&request,AA_REJECTED,code,before);
        } else {g_campaignLoad=request;g_campaignBefore=before;g_campaignPhase=1;}
    } else if(request.operation==AA_CAMPAIGN_SAVE) {
        code=!paused || !g_actionUser[0] || !NativeAdapter_CampaignSaveReady()?AA_CONTEXT:CampaignSaveFile(request.hours);
        g_last=0;ObservationPublishLocked(GetCurrentThreadId());ActionReply(&request,code?AA_REJECTED:AA_DONE,code,before);
    } else if(request.operation==AA_CAMPAIGN_QUERY) {
        char output[4352],temp[4352];_snprintf_s(output,sizeof(output),_TRUNCATE,"%s\\campaign-%lu-%016llx.json",g_actionRoot,GetCurrentProcessId(),request.id);_snprintf_s(temp,sizeof(temp),_TRUNCATE,"%s.tmp",output);
        code=CampaignCatalog(temp)&&MoveFileExA(temp,output,MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH)?AA_OK:AA_NATIVE;
        if(code)DeleteFileA(temp);ActionReply(&request,AA_DONE,code,before);
    } else if(request.operation==AA_TEMPLATE_UPDATE) {
        if(!paused || (request.hours&0xff000f00u)!=0 || !NativeAdapter_TemplateUpdate(request.hours,request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_ARMY_CREATE_ALL) {
        unsigned beforeCount=0;
        if(!paused || !NativeAdapter_ArmyCreateAll(&beforeCount))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {request.reserved=beforeCount;g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_ARMY_SPLIT_HALF) {
        unsigned armiesBefore=0;
        if(!paused || !NativeAdapter_ArmySplitHalf(request.hours,&armiesBefore,NULL))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {request.reserved=armiesBefore;g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_LEADER_PROMOTE) {
        if(!paused || !NativeAdapter_LeaderPromote(request.hours))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_LEADER_RECRUIT) {
        unsigned countBefore=0;
        if(!paused || !NativeAdapter_LeaderRecruit(request.hours,&countBefore))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {request.reserved=countBefore;g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_MAP_QUERY) {
        char output[4352],temp[4352];_snprintf_s(output,sizeof(output),_TRUNCATE,"%s\\map-%lu-%016llx.json",g_actionRoot,GetCurrentProcessId(),request.id);_snprintf_s(temp,sizeof(temp),_TRUNCATE,"%s.tmp",output);
        code=NativeAdapter_MapJson(temp)&&MoveFileExA(temp,output,MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH)?AA_OK:AA_NATIVE;
        if(code)DeleteFileA(temp);ActionReply(&request,AA_DONE,code,before);
    } else if(request.operation==AA_LOCALIZE) {
        char req[4352],output[4352],temp[4352];
        _snprintf_s(req,sizeof(req),_TRUNCATE,"%s\\localize-%lu-%016llx.request",g_actionRoot,GetCurrentProcessId(),request.id);
        _snprintf_s(output,sizeof(output),_TRUNCATE,"%s\\localize-%lu-%016llx.json",g_actionRoot,GetCurrentProcessId(),request.id);
        _snprintf_s(temp,sizeof(temp),_TRUNCATE,"%s.tmp",output);
        code=NativeAdapter_LocalizeJson(req,temp)&&MoveFileExA(temp,output,MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH)?AA_OK:AA_NATIVE;
        DeleteFileA(req);if(code)DeleteFileA(temp);ActionReply(&request,AA_DONE,code,before);
    } else if(request.operation==AA_WORLD_QUERY) {
        char output[4352],temp[4352];
        _snprintf_s(output,sizeof(output),_TRUNCATE,"%s\\world-%lu-%016llx.json",g_actionRoot,GetCurrentProcessId(),request.id);
        _snprintf_s(temp,sizeof(temp),_TRUNCATE,"%s.tmp",output);
        code=NativeAdapter_WorldJson(temp)&&MoveFileExA(temp,output,MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH)?AA_OK:AA_NATIVE;
        if(code)DeleteFileA(temp);ActionReply(&request,AA_DONE,code,before);
    } else if(request.operation==AA_FOCUS_DESCRIBE) {
        char output[4352],temp[4352];
        _snprintf_s(output,sizeof(output),_TRUNCATE,"%s\\focus-%lu-%016llx.json",g_actionRoot,GetCurrentProcessId(),request.id);
        _snprintf_s(temp,sizeof(temp),_TRUNCATE,"%s.tmp",output);
        code=NativeAdapter_FocusDescribe(temp,request.hours)&&MoveFileExA(temp,output,MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH)?AA_OK:AA_NATIVE;
        if(code)DeleteFileA(temp);ActionReply(&request,AA_DONE,code,before);
    } else if(request.operation==AA_DIPLOMACY_CALL_ALLY) {
        if(!paused||!NativeAdapter_DiplomacyCallAlly(request.hours,request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_MARKET_QUERY) {
        char output[4352],temp[4352];
        _snprintf_s(output,sizeof(output),_TRUNCATE,"%s\\market-%lu-%016llx.json",g_actionRoot,GetCurrentProcessId(),request.id);
        _snprintf_s(temp,sizeof(temp),_TRUNCATE,"%s.tmp",output);
        code=NativeAdapter_MarketJson(temp,g_worldEpoch,g_actionRevision)&&MoveFileExA(temp,output,MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH)?AA_OK:AA_NATIVE;
        if(code)DeleteFileA(temp);ActionReply(&request,AA_DONE,code,before);
    } else if(request.operation==AA_DIPLOMACY_SEND_ATTACHE) {
        if(!paused||!NativeAdapter_DiplomacySendAttache(request.hours,request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_MARKET_ACCESS) {
        if(!paused||!NativeAdapter_MarketRequestAccess(request.hours,request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_REQUEST_LEND_LEASE) {
        if(!paused||!NativeAdapter_DiplomacyRequestLendLease(request.hours,request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_MARKET_PURCHASE) {
        if(!paused||!NativeAdapter_MarketPurchase(request.hours,request.reserved,g_worldEpoch,g_actionRevision))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_DESIGNER_QUERY) {
        char output[4352],temp[4352];
        _snprintf_s(output,sizeof(output),_TRUNCATE,"%s\\designer-%lu-%016llx.json",g_actionRoot,GetCurrentProcessId(),request.id);
        _snprintf_s(temp,sizeof(temp),_TRUNCATE,"%s.tmp",output);
        code=NativeAdapter_EquipmentDesignerJson(temp,g_worldEpoch,g_actionRevision)&&MoveFileExA(temp,output,MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH)?AA_OK:AA_NATIVE;
        if(code)DeleteFileA(temp);ActionReply(&request,AA_DONE,code,before);
    } else if(request.operation==AA_DESIGNER_CREATE_VARIANT) {
        char spec[4352],output[4352],temp[4352];
        unsigned beforeCount=0;
        int previewOnly=(request.hours==1)?1:0;
        _snprintf_s(spec,sizeof(spec),_TRUNCATE,"%s\\designer-%lu-%016llx.spec",g_actionRoot,GetCurrentProcessId(),request.id);
        _snprintf_s(output,sizeof(output),_TRUNCATE,"%s\\designer-created-%lu-%016llx.json",g_actionRoot,GetCurrentProcessId(),request.id);
        _snprintf_s(temp,sizeof(temp),_TRUNCATE,"%s.tmp",output);
        if(!paused || !NativeAdapter_EquipmentCreateVariant(spec,temp,previewOnly,&beforeCount)) {
            MoveFileExA(temp,output,MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH);
            ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        } else if(previewOnly) {
            MoveFileExA(temp,output,MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH);
            ActionReply(&request,AA_DONE,AA_OK,before);
        } else {
            MoveFileExA(temp,output,MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH);
            request.reserved=beforeCount;
            g_pendingAction=request;
            g_actionBefore=before;
        }
    } else if(request.operation==AA_OCCUPATION_QUERY) {
        char output[4352],temp[4352];
        _snprintf_s(output,sizeof(output),_TRUNCATE,"%s\\occupation-%lu-%016llx.json",g_actionRoot,GetCurrentProcessId(),request.id);
        _snprintf_s(temp,sizeof(temp),_TRUNCATE,"%s.tmp",output);
        code=NativeAdapter_OccupationJson(temp,g_worldEpoch,g_actionRevision)&&MoveFileExA(temp,output,MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH)?AA_OK:AA_NATIVE;
        if(code)DeleteFileA(temp);ActionReply(&request,AA_DONE,code,before);
    } else if(request.operation==AA_OCCUPATION_SET_LAW) {
        if(!paused||!NativeAdapter_OccupationSetLaw(request.hours,request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_OCCUPATION_SET_TEMPLATE) {
        if(!paused||!NativeAdapter_OccupationSetGarrisonTemplate(request.hours,request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_MIO_QUERY) {
        char output[4352],temp[4352];
        _snprintf_s(output,sizeof(output),_TRUNCATE,"%s\\mio-%lu-%016llx.json",g_actionRoot,GetCurrentProcessId(),request.id);
        _snprintf_s(temp,sizeof(temp),_TRUNCATE,"%s.tmp",output);
        code=NativeAdapter_MioObserveJson(temp,g_worldEpoch,g_actionRevision)&&MoveFileExA(temp,output,MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH)?AA_OK:AA_NATIVE;
        if(code)DeleteFileA(temp);ActionReply(&request,AA_DONE,code,before);
    } else if(request.operation==AA_MIO_UNLOCK_TRAIT) {
        if(!paused||!NativeAdapter_MioUnlockTrait(request.hours,request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_SP_START_PROJECT) {
        if(!paused||!NativeAdapter_ResearchStartSpecialProject(request.hours,request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_INTEL_QUERY) {
        char output[4352],temp[4352];
        _snprintf_s(output,sizeof(output),_TRUNCATE,"%s\\intelligence-%lu-%016llx.json",g_actionRoot,GetCurrentProcessId(),request.id);
        _snprintf_s(temp,sizeof(temp),_TRUNCATE,"%s.tmp",output);
        code=NativeAdapter_IntelligenceJson(temp,g_worldEpoch,g_actionRevision)&&MoveFileExA(temp,output,MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH)?AA_OK:AA_NATIVE;
        if(code)DeleteFileA(temp);ActionReply(&request,AA_DONE,code,before);
    } else if(request.operation==AA_INTEL_CREATE_AGENCY) {
        if(!paused||!NativeAdapter_IntelligenceCreateAgency())ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_INTEL_UPGRADE_AGENCY) {
        if(!paused||!NativeAdapter_IntelligenceUpgradeAgency(request.hours))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_INTEL_RECRUIT_OP) {
        unsigned opsBefore=0;
        if(!paused||!NativeAdapter_IntelligenceRecruitOperative(request.hours,&opsBefore))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {request.reserved=opsBefore;g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_INTEL_ASSIGN_MISSION) {
        if(!paused||!NativeAdapter_IntelligenceAssignOperativeMission(AaUnit(&request),request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_INTEL_START_OP) {
        char spec[4352];unsigned opsBefore=0;
        _snprintf_s(spec,sizeof(spec),_TRUNCATE,"%s\\intel-op-%lu-%016llx.spec",g_actionRoot,GetCurrentProcessId(),request.id);
        if(!paused||!NativeAdapter_IntelligenceStartOperation(spec,&opsBefore))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {request.reserved=opsBefore;g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_NAVAL_INVASION_CREATE) {
        char spec[4352];
        _snprintf_s(spec,sizeof(spec),_TRUNCATE,"%s\\invasion-%lu-%016llx.spec",g_actionRoot,GetCurrentProcessId(),request.id);
        if(!paused||!NativeAdapter_NavalInvasionCreate(request.hours,request.reserved,spec))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_PARADROP_CREATE) {
        char spec[4352];
        _snprintf_s(spec,sizeof(spec),_TRUNCATE,"%s\\paradrop-%lu-%016llx.spec",g_actionRoot,GetCurrentProcessId(),request.id);
        if(!paused||!NativeAdapter_ParadropCreate(request.hours,request.reserved,spec))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_AUTONOMY_CHANGE) {
        if(!paused||!NativeAdapter_PoliticsChangeSubjectAutonomy(request.hours,request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_INTEL_SET_DECRYPTION) {
        if(!paused||!NativeAdapter_IntelligenceSetDecryption(request.hours,request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_INTEL_ACTIVATE_DECRYPTION) {
        if(!paused||!NativeAdapter_IntelligenceActivateDecryption(request.hours))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_MILITARY_ACTIVATE_ABILITY) {
        if(!paused||!NativeAdapter_MilitaryActivateAbility(request.hours,request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_MILITARY_CANCEL_TRAINING) {
        if(!paused||!NativeAdapter_MilitaryCancelTraining(request.hours,request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_MILITARY_TEMPLATE_DUPLICATE) {
        if(!paused||!NativeAdapter_MilitaryTemplateDuplicate(request.hours))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_MILITARY_LEADER_LEARN_TRAIT) {
        if(!paused||!NativeAdapter_MilitaryLeaderLearnTrait(request.hours,request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_PRODUCTION_SWAP_VARIANT) {
        if(!paused||!NativeAdapter_ProductionSwapVariant(request.hours,request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_PRODUCTION_SET_CONVERSION) {
        if(!paused||!NativeAdapter_ProductionSetConversion(request.hours,request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_MIO_SET_POLICY) {
        if(!paused||!NativeAdapter_MioSetPolicy(request.hours,request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_NAVY_SET_ENGAGEMENT) {
        if(!paused||!NativeAdapter_NavySetEngagement(AaUnit(&request),request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_NAVY_SET_REPAIR_MODE) {
        if(!paused||!NativeAdapter_NavySetRepairMode(AaUnit(&request),request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_PRODUCTION_CREATE_NAVAL) {
        if(!paused||!NativeAdapter_ProductionCreateNaval(request.hours))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_PRODUCTION_ASSIGN_DOCKYARDS) {
        if(!paused||!NativeAdapter_ProductionAssignDockyards(request.hours,request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_NAVY_REFIT_SHIP) {
        if(!paused||!NativeAdapter_NavyRefitShip(AaUnit(&request),request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_AIR_DEPLOY_WING) {
        if(!paused||!NativeAdapter_AirDeployWing(request.hours,request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_AIR_REBASE_WING) {
        if(!paused||!NativeAdapter_AirRebaseWing(AaUnit(&request),request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_AIR_DISBAND_WING) {
        if(!paused||!NativeAdapter_AirDisbandWing(AaUnit(&request)))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_CONSTRUCTION_QUEUE_PROVINCE) {
        if(!paused||!NativeAdapter_ConstructionQueueProvince(request.hours,request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_CONSTRUCTION_BUILD_RAILWAY) {
        unsigned provs[256],provCount=0;
        if(!paused||!ReadIdListFile(&request,"railway","provinces",provs,256,&provCount)||!NativeAdapter_ConstructionBuildRailway(request.hours,provs,provCount))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_DIPLOMACY_FACTION_ACTION) {
        int ok=paused&&NativeAdapter_DiplomacyFactionAction(request.hours,request.reserved);
        g_last=0;ObservationPublishLocked(GetCurrentThreadId());ActionReply(&request,ok?AA_DONE:AA_REJECTED,ok?AA_OK:AA_CONTEXT,before);
    } else if(request.operation==AA_DIPLOMACY_SEND_VOLUNTEERS) {
        char spec[4352];_snprintf_s(spec,sizeof(spec),_TRUNCATE,"%s\\volunteers-%lu-%016llx.spec",g_actionRoot,GetCurrentProcessId(),request.id);
        int ok=paused&&NativeAdapter_DiplomacySendVolunteers(request.hours,request.reserved,spec);
        g_last=0;ObservationPublishLocked(GetCurrentThreadId());ActionReply(&request,ok?AA_DONE:AA_REJECTED,ok?AA_OK:AA_CONTEXT,before);
    } else if(request.operation==AA_DIPLOMACY_RECALL_VOLUNTEERS) {
        int ok=paused&&NativeAdapter_DiplomacyRecallVolunteers(request.hours);
        g_last=0;ObservationPublishLocked(GetCurrentThreadId());ActionReply(&request,ok?AA_DONE:AA_REJECTED,ok?AA_OK:AA_CONTEXT,before);
    } else if(request.operation==AA_DIPLOMACY_SEND_LEND_LEASE) {
        char spec[4352];_snprintf_s(spec,sizeof(spec),_TRUNCATE,"%s\\send-ll-%lu-%016llx.spec",g_actionRoot,GetCurrentProcessId(),request.id);
        int ok=paused&&NativeAdapter_DiplomacySendLendLease(request.hours,spec);
        g_last=0;ObservationPublishLocked(GetCurrentThreadId());ActionReply(&request,ok?AA_DONE:AA_REJECTED,ok?AA_OK:AA_CONTEXT,before);
    } else if(request.operation==AA_MARKET_SELL) {
        int ok=paused&&NativeAdapter_MarketSellEquipment(request.hours,request.reserved);
        g_last=0;ObservationPublishLocked(GetCurrentThreadId());ActionReply(&request,ok?AA_DONE:AA_REJECTED,ok?AA_OK:AA_CONTEXT,before);
    } else if(request.operation==AA_POLITICS_RELEASE_NATION) {
        if(!paused||!NativeAdapter_PoliticsReleaseNation(request.hours,request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_INTEL_BECOME_SPYMASTER) {
        if(!paused||!NativeAdapter_IntelligenceBecomeSpyMaster())ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_PEACE_PASS) {
        if(!paused||!NativeAdapter_PeacePass(request.world,request.revision))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_EVENTS_ACCEPT_POPUP) {
        if(!paused||!NativeAdapter_EventsAcceptPopup(request.hours))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_CONSTRUCTION_CANCEL) {
        if(!paused||!NativeAdapter_ConstructionCancel(request.hours,request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_UNIT_DISBAND) {
        if(!paused||!NativeAdapter_UnitDisband(AaUnit(&request)))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_UNIT_CHANGE_TEMPLATE) {
        if(!paused||!NativeAdapter_UnitChangeTemplate(AaUnit(&request),request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_FALLBACK_CREATE) {
        unsigned provs[256],provCount=0,ordersBefore=0;
        if(!paused||!ReadIdListFile(&request,"fallback","provinces",provs,256,&provCount)||!NativeAdapter_FallbackCreate(request.hours,provs,provCount,&ordersBefore))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {request.reserved=ordersBefore;g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_AREA_DEFENSE_CREATE) {
        unsigned states[256],stateCount=0,ordersBefore=0;
        if(!paused||!ReadIdListFile(&request,"areadef","states",states,256,&stateCount)||!NativeAdapter_AreaDefenseCreate(request.hours,request.reserved,states,stateCount,&ordersBefore))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {request.reserved=ordersBefore;g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_ARMY_GROUP_CREATE) {
        unsigned groupsBefore=0;
        if(!paused || !NativeAdapter_ArmyGroupCreate(request.hours,&groupsBefore))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {request.reserved=groupsBefore;g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_ARMY_GROUP_ASSIGN) {
        if(!paused || !NativeAdapter_ArmyGroupAssign(request.hours,request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_ARMY_GROUP_LEADER_ASSIGN) {
        if(!paused || !NativeAdapter_ArmyGroupLeaderAssign(request.hours,request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_POLITICS_SELECT_IDEA) {
        if(!paused || request.hours>=32768 || !NativeAdapter_PoliticsSelectIdea(request.hours))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_POLITICS_REPLACE_IDEA) {
        if(!paused || (request.hours>>16)>=32768 || (request.hours&0xffffu)>=32768 || (request.hours>>16)==(request.hours&0xffffu) || !NativeAdapter_PoliticsReplaceIdea(request.hours))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_DOCTRINE_UNLOCK_GRAND) {
        if(!paused || request.hours>=1024 || !NativeAdapter_DoctrineUnlockGrand(request.hours))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_DOCTRINE_UNLOCK_SUB) {
        if(!paused || ((request.hours>>20)&0xffu)>=64 || ((request.hours>>16)&0xfu)>=16 || (request.hours&0xffffu)>=4096 || !NativeAdapter_DoctrineUnlockSub(request.hours))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_PRODUCTION_SET_MIO) {
        if(!paused || (request.hours>>16)>=2048 || ((request.hours&0xffffu)>=256 && (request.hours&0xffffu)!=0xffffu) || !NativeAdapter_ProductionSetMio(request.hours))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_POLITICS_SELECT) {
        if(!paused || request.hours>=32768 || !NativeAdapter_PoliticsSelect(request.hours))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_POLITICS_QUERY) {
        char output[4352],temp[4352];_snprintf_s(output,sizeof(output),_TRUNCATE,"%s\\politics-%lu-%016llx.json",g_actionRoot,GetCurrentProcessId(),request.id);_snprintf_s(temp,sizeof(temp),_TRUNCATE,"%s.tmp",output);
        code=NativeAdapter_PoliticsJson(temp,request.world,request.revision)&&MoveFileExA(temp,output,MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH)?AA_OK:AA_NATIVE;
        if(code)DeleteFileA(temp);ActionReply(&request,AA_DONE,code,before);
    } else if(request.operation==AA_INVENTORY_QUERY){
        char output[4352],temp[4352];_snprintf_s(output,sizeof(output),_TRUNCATE,"%s\\inventory-%lu-%016llx.json",g_actionRoot,GetCurrentProcessId(),request.id);_snprintf_s(temp,sizeof(temp),_TRUNCATE,"%s.tmp",output);
        code=NativeAdapter_InventoryJson(temp)&&MoveFileExA(temp,output,MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH)?AA_OK:AA_NATIVE;
        if(code)DeleteFileA(temp);ActionReply(&request,AA_DONE,code,before);
    } else if(request.operation==AA_MILITARY_QUERY){
        char output[4352],temp[4352];_snprintf_s(output,sizeof(output),_TRUNCATE,"%s\\military-%lu-%016llx.json",g_actionRoot,GetCurrentProcessId(),request.id);_snprintf_s(temp,sizeof(temp),_TRUNCATE,"%s.tmp",output);
        code=NativeAdapter_MilitaryJson(temp)&&MoveFileExA(temp,output,MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH)?AA_OK:AA_NATIVE;
        if(code)DeleteFileA(temp);ActionReply(&request,AA_DONE,code,before);
    } else if(request.operation==AA_FOCUS_QUERY) {
        char output[4352],temp[4352];_snprintf_s(output,sizeof(output),_TRUNCATE,"%s\\focus-%lu-%016llx.json",g_actionRoot,GetCurrentProcessId(),request.id);_snprintf_s(temp,sizeof(temp),_TRUNCATE,"%s.tmp",output);
        code=NativeAdapter_FocusJson(temp)&&MoveFileExA(temp,output,MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH)?AA_OK:AA_NATIVE;
        if(code)DeleteFileA(temp);ActionReply(&request,AA_DONE,code,before);
    } else if(request.operation==AA_PRODUCTION_QUERY) {
        char output[4352],temp[4352];
        _snprintf_s(output,sizeof(output),_TRUNCATE,"%s\\production-%lu-%016llx.json",g_actionRoot,GetCurrentProcessId(),request.id);
        _snprintf_s(temp,sizeof(temp),_TRUNCATE,"%s.tmp",output);
        code=NativeAdapter_ProductionJson(temp)&&MoveFileExA(temp,output,MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH)?AA_OK:AA_NATIVE;
        if(code)DeleteFileA(temp);ActionReply(&request,AA_DONE,code,before);
    } else if(request.operation==AA_CONSTRUCTION_QUERY) {
        char output[4352],temp[4352];
        _snprintf_s(output,sizeof(output),_TRUNCATE,"%s\\construction-%lu-%016llx.json",g_actionRoot,GetCurrentProcessId(),request.id);
        _snprintf_s(temp,sizeof(temp),_TRUNCATE,"%s.tmp",output);
        code=NativeAdapter_ConstructionJson(temp) && MoveFileExA(temp,output,MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH)?AA_OK:AA_NATIVE;
        if(code)DeleteFileA(temp);ActionReply(&request,AA_DONE,code,before);
    } else if(request.operation==AA_RESEARCH_QUERY) {
        char output[4352],temp[4352];
        _snprintf_s(output,sizeof(output),_TRUNCATE,"%s\\research-%lu-%016llx.json",g_actionRoot,GetCurrentProcessId(),request.id);
        _snprintf_s(temp,sizeof(temp),_TRUNCATE,"%s.tmp",output);
        code=NativeAdapter_ResearchJson(temp) && MoveFileExA(temp,output,MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH)?AA_OK:AA_NATIVE;
        if(code)DeleteFileA(temp);ActionReply(&request,AA_DONE,code,before);
    } else if(request.operation==AA_MILITARY_CANCEL) {
        if(!paused||!NativeAdapter_MilitaryCancel(AaUnit(&request)))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_MILITARY_MOVE||request.operation==AA_MILITARY_ATTACK) {
        if(!paused||!NativeAdapter_MilitaryOrdinary(AaUnit(&request),request.reserved,request.operation==AA_MILITARY_ATTACK))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_MILITARY_REDEPLOY){
        if(!paused||!NativeAdapter_MilitaryRedeploy(AaUnit(&request),request.reserved,request.world,request.revision))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else{g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_FOCUS_SELECT) {
        if(!paused||!NativeAdapter_FocusSelect(request.hours))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else{g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_PRODUCTION_CREATE) {
        if(!paused||!NativeAdapter_ProductionCreate(request.hours))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_PRODUCTION_ASSIGN) {
        if(!paused||!NativeAdapter_ProductionAssign(request.hours,request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_CONSTRUCTION_QUEUE) {
        if(!paused || !NativeAdapter_ConstructionQueue(request.hours,request.reserved))ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_RESEARCH_START || request.operation==AA_RESEARCH_REPLACE) {
        int ok=paused && (request.operation==AA_RESEARCH_START?NativeAdapter_ResearchStart(request.hours,request.reserved):NativeAdapter_ResearchReplace(request.hours,request.reserved));
        if(!ok)ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_RESEARCH_CLOSE_SCREEN) {
        int ok=paused && NativeAdapter_ResearchCloseScreen();
        if(!ok)ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_RESEARCH_ASSIGN_SCIENTIST) {
        int ok=paused && NativeAdapter_ResearchAssignScientist(request.hours,request.reserved);
        if(!ok)ActionReply(&request,AA_REJECTED,AA_CONTEXT,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    } else if(request.operation==AA_PAUSE) {
        if(!NativeAdapter_TimePause(1) || !NativeAdapter_TimeArmHours(0))code=AA_NATIVE;
        g_last=0;ObservationPublishLocked(GetCurrentThreadId());ActionReply(&request,AA_DONE,code,before);
    } else {
        int eventPending=NativeAdapter_EventsPending(),peacePending=NativeAdapter_PeacePending();
        int popupPending=(request.id==g_waitHeader.request && (g_waitHeader.flags&4))?NativeAdapter_PopupsPending():0;
        if(eventPending>0 || popupPending>0){if(request.id==g_waitHeader.request)g_waitInitial=1;code=AA_EVENT_REQUIRED;}
        else if(eventPending==-2||peacePending<0||popupPending<0){if(request.id==g_waitHeader.request)g_waitInitial=1;code=AA_CONTEXT;}
        else if(peacePending>0){if(request.id==g_waitHeader.request)g_waitInitial=1;code=AA_PEACE_REQUIRED;}
        else if(!paused || before<0 || before>INT_MAX-(int)request.hours)code=AA_CONTEXT;
        else if(NativeAdapter_ResearchScreenClosed()==0 && NativeAdapter_ResearchAutoClose(0)) {
            g_autoCloseWaitState=2;g_autoCloseSince=now;g_pendingAction=request;g_actionBefore=before;return;
        }
        else if(NativeAdapter_TestFastSimEnabled()) {
            g_fastSimActive=1;
        }
        else {
            if(!NativeAdapter_TimeArmHours(request.hours) || !NativeAdapter_TimeSpeedFive() || !NativeAdapter_TimePause(0)) {NativeAdapter_TimePause(1);NativeAdapter_TimeArmHours(0);code=AA_NATIVE;}
        }
        if(code)ActionReply(&request,AA_REJECTED,code,before);
        else {g_pendingAction=request;g_actionBefore=before;}
    }
}

static void CampaignLoadFinish(unsigned code) {
    AcquireSRWLockExclusive(&g_publishLock);
    g_last=0;
    if(g_loadDepth||g_loadFailed||g_worldDestroyed)PublishInvalidLoad();else ObservationPublishLocked(GetCurrentThreadId());
    ActionReply(&g_campaignLoad,AA_DONE,code,g_campaignBefore);
    memset(&g_campaignLoad,0,sizeof(g_campaignLoad));g_campaignPhase=0;
    if(g_campaignFile!=INVALID_HANDLE_VALUE)CloseHandle(g_campaignFile);g_campaignFile=INVALID_HANDLE_VALUE;CampaignDirectoryClose(&g_campaignDirectory);
    ReleaseSRWLockExclusive(&g_publishLock);
}
static void CampaignLoadOnFrame(void) {
    if(!g_campaignLoad.id)return;
    if(GetTickCount64()>=g_campaignLoad.deadline) {CampaignLoadFinish(AA_TIMEOUT);return;}
    if(g_campaignPhase==1) {
        if(!ActionContext() || g_campaignLoad.world!=g_worldEpoch) {CampaignLoadFinish(AA_CONTEXT);return;}
        // Deliberately outside g_publishLock. Load hook invalidates old actions;
        // this one accepted lifecycle request survives in its separate state.
        if(!NativeAdapter_CampaignLoad(g_campaignLoad.hours)) {CampaignLoadFinish(AA_NATIVE);return;}
        if(g_worldEpoch!=g_campaignLoad.world+1) {CampaignLoadFinish(AA_WORLD);return;}
        g_campaignPhase=2;
        if(!NativeAdapter_CampaignResume()) {CampaignLoadFinish(AA_NATIVE);return;}
    }
    if(g_loadFailed || g_worldDestroyed || g_worldEpoch!=g_campaignLoad.world+1 || Singleplayer()!=1) {CampaignLoadFinish(AA_WORLD);return;}
    if(ActionContext()) {
        unsigned paused=0;
        if(!NativeAdapter_TimePause(1) || !NativeAdapter_TimeRead(&paused) || !paused) {CampaignLoadFinish(AA_NATIVE);return;}
        CampaignLoadFinish(AA_OK);
    }
}

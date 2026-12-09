static int g_lifecycleStage;
static int g_lifecycleStartedStage;
static int LifecycleDiagnostic_ValidRoot(char* root) {
    char marker[4096];
    DWORD attr;
    size_t len, i;
    if (!root) return 0;
    len = strlen(root);
    while (len && (root[len - 1] == '\r' || root[len - 1] == '\n' || root[len - 1] == ' ' || root[len - 1] == '\t')) root[--len] = 0;
    for (i = 0; i < len; ++i) if (root[i] == '/') root[i] = '\\';
    while (len > 3 && root[len - 1] == '\\') root[--len] = 0;
    if (len < 4 || strstr(root, "..")) return 0;
    if (!(((root[0] >= 'A' && root[0] <= 'Z') || (root[0] >= 'a' && root[0] <= 'z')) && root[1] == ':' && root[2] == '\\')) return 0;
    attr = GetFileAttributesA(root);
    if (attr == INVALID_FILE_ATTRIBUTES || !(attr & FILE_ATTRIBUTE_DIRECTORY) || (attr & FILE_ATTRIBUTE_REPARSE_POINT)) return 0;
    if (_snprintf_s(marker, sizeof(marker), _TRUNCATE, "%s\\bridge_project.json", root) < 0) return 0;
    attr = GetFileAttributesA(marker);
    return attr != INVALID_FILE_ATTRIBUTES && !(attr & (FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_REPARSE_POINT));
}
static int LifecycleDiagnostic_PrivateHost(char* request,size_t capacity) {
    char root[2048],exe[4096],prefix[4096],userfile[4096],userdata[4096];
    DWORD n=GetEnvironmentVariableA("HOI4_AGENT_BRIDGE_DIAGNOSTIC_ROOT",root,sizeof(root));
    FILE* file=NULL;size_t length;
    if(!n || n>=sizeof(root) || !LifecycleDiagnostic_ValidRoot(root) ||
       !GetModuleFileNameA(NULL,exe,sizeof(exe)) || !strrchr(exe,'\\'))return 0;
    *strrchr(exe,'\\')=0;
    if(_snprintf_s(prefix,sizeof(prefix),_TRUNCATE,"%s\\test\\reports\\",root)<0 ||
       _strnicmp(exe,prefix,strlen(prefix)) ||
       _snprintf_s(userfile,sizeof(userfile),_TRUNCATE,"%s\\userdir.txt",exe)<0 ||
       fopen_s(&file,userfile,"rb") || !file)return 0;
    length=fread(userdata,1,sizeof(userdata)-1,file);fclose(file);userdata[length]=0;
    while(length && (userdata[length-1]=='\r'||userdata[length-1]=='\n'))userdata[--length]=0;
    {size_t i;for(i=0;i<length;++i)if(userdata[i]=='/')userdata[i]='\\';}
    if(!length || _strnicmp(userdata,prefix,strlen(prefix)) || strstr(userdata,"..") ||
       _snprintf_s(request,capacity,_TRUNCATE,"%s\\reports\\lifecycle-%lu.request",exe,GetCurrentProcessId())<0)return 0;
    if(g_lifecycleStage==0) {
        char save[4096];
        _snprintf_s(save,sizeof(save),_TRUNCATE,"%s\\save games\\Test_01.hoi4",userdata);
        if(GetFileAttributesA(save)!=INVALID_FILE_ATTRIBUTES)return 0;
        _snprintf_s(save,sizeof(save),_TRUNCATE,"%s\\save games\\Test_02.hoi4",userdata);
        if(GetFileAttributesA(save)!=INVALID_FILE_ATTRIBUTES)return 0;
    }
    return 1;
}
static int LifecycleDiagnostic_Singleplayer(void) {
    unsigned char* base=(unsigned char*)GetModuleHandleW(NULL);void* manager;void* network;void** table;
    typedef unsigned char (__fastcall *Predicate)(void*);
    if(!NativeAdapter_GroupReady(NG_CONSOLE))return 0;
    manager=*(void**)(base+NativeAdapter_Symbol(NSY_CMD_MANAGER));
    if(!ConsoleCmd_IsReadable((char*)manager+NativeAdapter_Field(NFL_CONSOLE_NETWORK),sizeof(void*)))return 0;
    network=*(void**)((char*)manager+NativeAdapter_Field(NFL_CONSOLE_NETWORK));
    if(!ConsoleCmd_IsReadable(network,sizeof(void*)))return 0;table=*(void***)network;
    return ConsoleCmd_IsReadable(table,3*sizeof(void*)) && ConsoleCmd_IsReadable(table[2],1) && !((Predicate)table[2])(network);
}
static CmdHandlerFn LifecycleDiagnostic_Handler(const char* name) {
    unsigned char* base=(unsigned char*)GetModuleHandleW(NULL);
    CmdTable* table;int i;
    if(!NativeAdapter_GroupReady(NG_CONSOLE))return NULL;
    table=*(CmdTable**)(base+NativeAdapter_Symbol(NSY_CMD_MANAGER));
    if(!ConsoleCmd_IsReadable(table,sizeof(*table)) || table->count<1 || table->count>10000 ||
       table->capacity<table->count || !ConsoleCmd_IsReadable(table->data,table->count*sizeof(CmdEntry)))return NULL;
    for(i=0;i<table->count;++i) {
        const CmdEntry* entry=table->data+i;
        if(entry->name.size==strlen(name) && entry->name.cap==15 && !memcmp(entry->name.u.buf,name,strlen(name)) && entry->argCount==0)
            return (CmdHandlerFn)entry->handler;
    }
    return NULL;
}
static void LifecycleDiagnostic_OnFrame(DWORD expectedThread) {
    char request[4096],message[128];FILE* file=NULL;int op,extra;
    unsigned char* base=(unsigned char*)GetModuleHandleW(NULL);
    unsigned country=0;CmdHandlerFn save;void* destructor=NULL;
    typedef void (__fastcall *InfoFn)(void*);
    typedef void* (__fastcall *Getter)(void*);
    typedef unsigned char (__fastcall *Load)(void*,void*,void*);
    if(g_lifecycleStage<0 || g_lifecycleStage>=4 || GetCurrentThreadId()!=expectedThread ||
       !LifecycleDiagnostic_PrivateHost(request,sizeof(request)) || fopen_s(&file,request,"rb") || !file)return;
    op=fgetc(file);extra=fgetc(file);fclose(file);DeleteFileA(request);
    if(op=='s' && g_lifecycleStage>=1 && g_lifecycleStage<=3 &&
       g_lifecycleStartedStage!=g_lifecycleStage && extra==EOF && LifecycleDiagnostic_Singleplayer()) {
        int queued=NativeAdapter_LifecycleDiagnosticStart();
        if(queued)g_lifecycleStartedStage=g_lifecycleStage;else g_lifecycleStage=-1;
        NativeAdapter_Report("agent.diagnostic.lifecycle",queued,"NORMAL_START_COMMAND_QUEUED_NOT_YET_VERIFIED");
        return;
    }
    if(op!='1'+g_lifecycleStage || extra!=EOF || !LifecycleDiagnostic_Singleplayer() || NativeAdapter_ReadPlayerCountry(&country)!=APC_READY) {
        g_lifecycleStage=-1;NativeAdapter_Report("agent.diagnostic.lifecycle",0,"INVALID_SEQUENCE_OR_CONTEXT");return;
    }
    save=LifecycleDiagnostic_Handler("savecheck");
    if(!save || !NativeAdapter_LifecycleDiagnosticBinding((void*)save,&destructor)) {
        g_lifecycleStage=-1;NativeAdapter_Report("agent.diagnostic.lifecycle",0,"DIAGNOSTIC_BINDING_UNAVAILABLE");return;
    }
    _snprintf_s(message,sizeof(message),_TRUNCATE,"BEGIN_STAGE_%d_THREAD_%lu",g_lifecycleStage+1,expectedThread);
    NativeAdapter_Report("agent.diagnostic.lifecycle",1,message);
    if(g_lifecycleStage==3) {
        CmdResult result={0};CmdArgs args={NULL,0,0};CmdHandlerFn resign=LifecycleDiagnostic_Handler("resign");
        if(!resign || !NativeAdapter_LifecycleDiagnosticResign((void*)resign)) {g_lifecycleStage=-1;return;}
        resign(&result,&args);op=result.ok;ReleaseString(&result.message);
    } else if(g_lifecycleStage==0) {
        CmdResult result={0};CmdArgs args={NULL,0,0};
        save(&result,&args);
        op=result.ok;ReleaseString(&result.message);
    } else {
        unsigned char info[512]={0};void* state;void* app;void* loader;void* slot;void** table;CmdString* name;
        state=*(void**)(base+NativeAdapter_Symbol(NSY_GAMESTATE));app=*(void**)(base+NativeAdapter_Symbol(NSY_APP));
        table=*(void***)app;
        loader=((Getter)table[NativeAdapter_Field(NFL_VAR64_APP_LOADER)/sizeof(void*)])(app);
        if(!loader) {g_lifecycleStage=-1;return;}
        slot=(char*)state+NativeAdapter_Field(NFL_VAR64_GS_FALLBACK);
        if(*(int*)((char*)state+NativeAdapter_Field(NFL_VAR64_GS_PRIMARY))>0)slot=(char*)state+NativeAdapter_Field(NFL_VAR64_GS_PRIMARY);
        ((InfoFn)(base+NativeAdapter_Symbol(NSY_SAVEINFO_INIT)))(info);
        name=(CmdString*)(info+32);memcpy(name->u.buf,"Test_01.hoi4",13);name->size=12;name->cap=15;
        __try {op=((Load)(base+NativeAdapter_Symbol(NSY_LOAD_SAVEFILE)))(loader,info,slot);}
        __finally {((InfoFn)destructor)(info);}
    }
    if(!op)g_lifecycleStage=-1;else ++g_lifecycleStage;
    _snprintf_s(message,sizeof(message),_TRUNCATE,"END_STAGE_%d_OK_%d",g_lifecycleStage,op);
    NativeAdapter_Report("agent.diagnostic.lifecycle",op!=0,message);
}

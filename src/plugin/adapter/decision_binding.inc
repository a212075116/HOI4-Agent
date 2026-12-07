struct DecisionRow {uintptr_t object=0;unsigned id=0;std::string key,categoryKey;long long cost=0;bool selectable=false,normal=false;};
static bool g_decisionObserverReady=false;static uint64_t g_decisionWorld=0,g_decisionIntentWorld=0;static unsigned g_decisionCountry=0,g_decisionId=0,g_decisionExecuted=0;static uintptr_t g_decisionObject=0;static SRWLOCK g_decisionLock=SRWLOCK_INIT;
DWORD DecisionVersion(DWORD oldRva,DWORD newRva){return AgentVersionNew(g_sha.c_str())?A1194(newRva):oldRva;}
bool DecisionBindings() {
    if(AgentVersionNew(g_sha.c_str())) {
        DWORD status=0,command=0,decision=0,category=0;
        if(!ResearchBindings() || !ResearchType(status,".?AVCDecisionStatus@@") || status!=A1194(0x2868760) ||
           !ResearchType(command,".?AVCSelectDecisionCommand@@") || command!=A1194(0x2a12d48) ||
           !ResearchType(decision,".?AVCDecision@@") || decision!=A1194(0x2868570) || !LoadedTable(A1194(0x2868588)) ||
           !ResearchType(category,".?AVCDecisionCategory@@") || category!=A1194(0x28684d0) ||
           ResearchFileSlot(command,9)!=A1194(0x11f1dc0) || ResearchFileSlot(command,10)!=A1194(0x11e4b80))return false;
        const BYTE* guard=FileAt(A1194(0x772df3),7);int delta=0;if(!guard||guard[0]!=0x80||guard[1]!=0x3d||guard[6]!=0)return false;
        memcpy(&delta,guard+2,4);if(A1194(0x772df3)+7+delta!=A1194(0x33ddaa2) || !TimeCode(A1194(0x772df3),7))return false;
        return TimeCode(A1194(0x57bdb0),290)&&TimeCode(A1194(0x57c5f0))&&TimeCode(A1194(0x581970))&&TimeCode(A1194(0x717020),8)&&
            TimeCode(A1194(0x76be00))&&TimeCode(A1194(0x779560))&&TimeCode(A1194(0x77e9b0))&&TimeCode(A1194(0x7799e0))&&
            TimeCode(A1194(0x11d98b0))&&TimeCode(A1194(0x11f1dc0))&&TimeCode(A1194(0x772dd0))&&TimeCode(A1194(0x7757b0))&&TimeCode(A1194(0x779bb0),55)&&TimeCode(A1194(0x77a020),8);
    }
    DWORD type=0;return ResourceBuild()&&ResearchBindings()&&ResearchType(type,".?AVCDecisionStatus@@")&&type==0x27eb5c0&&ResearchType(type,".?AVCSelectDecisionCommand@@")&&type==0x2996908&&ResearchFileSlot(type,9)==0x1165f10&&ResearchFileSlot(type,10)==0x115ade0&&
        TimeCode(0x534fe0,290)&&TimeCode(0x535820)&&TimeCode(0x53a610)&&TimeCode(0x6cf4d0,8)&&TimeCode(0x723c70)&&TimeCode(0x7313c0)&&TimeCode(0x72fa30)&&TimeCode(0x7367d0)&&TimeCode(0x731840)&&TimeCode(0x114f9a0)&&TimeCode(0x1165f10)&&TimeCode(0x72ac30)&&TimeCode(0x72d610)&&TimeCode(0x731a10,55)&&TimeCode(A1194(0x731e80),8);
}
bool DecisionString(uintptr_t address,std::string& out) {NativeString s={};if(!Read((void*)address,&s,sizeof(s))||!s.size||s.size>4096||s.cap<s.size||s.cap>1048576)return false;out.resize(s.size);return Read(NativeString_Data(&s),out.data(),s.size);}
bool DecisionName(uintptr_t object,std::string& out){return DecisionString(object+0x120,out);}
bool DecisionNormal(const std::string& key,unsigned kind,unsigned toggle) {
    std::string lower=key;for(char& c:lower)if(c>='A'&&c<='Z')c=(char)(c-'A'+'a');return kind==0&&toggle==0&&lower.find("debug")==std::string::npos&&lower.find("cheat")==std::string::npos;
}
void* DecisionCommand(const ResearchView& own,uintptr_t definition) {
    void* command=((void* (__fastcall*)())(g_base+DecisionVersion(0x114f9a0,0x11d98b0)))();if(!command)return nullptr;
    if(!ResearchObject((uintptr_t)command,DecisionVersion(0x2996908,0x2a12d48))){ConstructionRelease(command);return nullptr;}
    *(unsigned*)((BYTE*)command+0x28)=own.country;*(uintptr_t*)((BYTE*)command+0x30)=definition;return command;
}
int DecisionCondition(uintptr_t condition,void* scope) {
    unsigned count=0;uintptr_t table=0;if(!Read((void*)(condition+0x14),&count,4)||count>100000)return -1;if(!count)return 1;
    if(!Ptr((void*)condition,table)||table<(uintptr_t)g_base||table-(uintptr_t)g_base>MAXDWORD)return -1;DWORD slot=ResearchFileSlot((DWORD)(table-(uintptr_t)g_base),3);uintptr_t loaded=0;
    if(!slot||!Execute(slot)||!Ptr((void*)(table+24),loaded)||loaded!=(uintptr_t)(g_base+slot))return -1;
    return ((unsigned char (__fastcall*)(void*,void*))loaded)((void*)condition,scope)?1:0;
}
int DecisionVisible(uintptr_t definition,const unsigned* country) {
    uintptr_t category=0;if(!Ptr((void*)(definition+0x170),category)||!ResearchObject(category,DecisionVersion(0x27eb330,0x28684d0)))return -1;
    __declspec(align(16)) unsigned char scope[512]={};((void* (__fastcall*)(void*,unsigned))(g_base+DecisionVersion(0x534fe0,0x57bdb0)))(scope,0);
    ((void (__fastcall*)(void*,const unsigned*,unsigned char))(g_base+DecisionVersion(0x53a610,0x581970)))(scope,country,1);
    int result=DecisionCondition(category+0xa0,scope);if(result==1)result=DecisionCondition(definition+0x1d0,scope);
    ((void (__fastcall*)(void*))(g_base+DecisionVersion(0x535820,0x57c5f0)))(scope);return result;
}
bool DecisionRows(ResearchView& own,std::vector<DecisionRow>& rows) {
    uintptr_t status=0,parent=0,items=0;unsigned count=0;unsigned char bypass=1;if(!DecisionBindings()||!Read(g_base+DecisionVersion(0x332f632,0x33ddaa2),&bypass,1)||bypass||!ResearchCurrent(own)||!Ptr((void*)(own.owner+0xfa0),status)||!ResearchObject(status,DecisionVersion(0x27eb5c0,0x2868760))||!Ptr((void*)(status+8),parent)||parent!=own.owner||!Ptr((void*)(status+0x10),items)||!Read((void*)(status+0x1c),&count,4)||count>32768)return false;
    for(unsigned i=0;i<count;++i){DecisionRow row;unsigned kind=0;unsigned char toggle=0;row.id=i+1;
        if(!Ptr((void*)(items+i*8),row.object)||!ResearchObject(row.object,DecisionVersion(0x27eb3d0,0x2868570))||!ResearchObject(row.object+8,DecisionVersion(0x27eb3e8,0x2868588)))return false;
        if(!((unsigned char (__fastcall*)(void*,const unsigned*))(g_base+DecisionVersion(0x7313c0,0x779560)))((void*)row.object,&own.country))continue;
        int visible=DecisionVisible(row.object,&own.country);if(visible<0)return false;if(!visible)continue;
        if(!((unsigned char (__fastcall*)(void*,const unsigned*))(g_base+DecisionVersion(0x7367d0,0x77e9b0)))((void*)row.object,&own.country))continue;
        if(!DecisionName(row.object,row.key)||!Read((void*)(row.object+0xb00),&toggle,1)||toggle>1)return false;
        uintptr_t category=0;if(!Ptr((void*)(row.object+0x170),category)||!ResearchObject(category,DecisionVersion(0x27eb330,0x28684d0))||!DecisionString(category+0x18,row.categoryKey))return false;
        row.normal=DecisionNormal(row.key,kind,toggle)&&DecisionNormal(row.categoryKey,0,0);row.cost=-1;((void* (__fastcall*)(void*,long long*,const unsigned*,void*))(g_base+DecisionVersion(0x72ac30,0x772dd0)))((void*)row.object,&row.cost,&own.country,nullptr);
        if(row.cost<0||row.cost>1000000000000ll)row.normal=false;
        if(row.normal&&g_decisionObserverReady){void* command=DecisionCommand(own,row.object);if(!command)return false;row.selectable=((unsigned char (__fastcall*)(void*,void*))(g_base+DecisionVersion(0x1165f10,0x11f1dc0)))(command,nullptr)!=0;ConstructionRelease(command);}
        rows.push_back(row);
    }return true;
}
bool DecisionSignature(uint64_t& hash) {
    ResearchView own;std::vector<DecisionRow> rows;if(!DecisionRows(own,rows))return false;
    for(const auto& row:rows){hash=(hash^row.id^(uint64_t)row.cost^(row.selectable?1ull:0ull)^(row.normal?2ull:0ull))*1099511628211ull;for(unsigned char c:row.key)hash=(hash^c)*1099511628211ull;}return true;
}
void DecisionJson(FILE* file) {
    ResearchView own;std::vector<DecisionRow> rows;if(!DecisionRows(own,rows)){fprintf(file,"{\"available\":false,\"reason\":\"DECISION_BINDING_OR_CURRENT_COUNTRY_UNAVAILABLE\"}");return;}
    fprintf(file,"{\"available\":true,\"catalog_complete\":true,\"unavailable_decisions_included\":false,\"scope\":\"current_country_potential_visible_and_condition_eligible_ordinary_status_list\",\"id_scope\":\"status_catalog_slot_bound_to_action_revision_not_persistent_definition_id\",\"capability_catalog_version\":1,\"supported_actions\":[\"decisions.describe\"");if(g_decisionObserverReady)fprintf(file,",\"decisions.select\"");fprintf(file,"],\"decisions\":[");
    for(size_t i=0;i<rows.size();++i){const auto& row=rows[i];fprintf(file,"%s{\"id\":%u,\"key\":",i?",":"",row.id);ResearchJsonString(file,row.key);fprintf(file,",\"category_key\":");ResearchJsonString(file,row.categoryKey);fprintf(file,",\"political_power_cost_raw\":\"%lld\",\"cost_scope\":\"native_activation_only_excludes_script_effects\",\"total_cost_available\":false,\"fixed_scale\":100000,\"normal_select_supported\":%s,\"can_select\":%s}",row.cost,row.normal?"true":"false",row.selectable?"true":"false");}fprintf(file,"]}");
}
bool DecisionDescribe(const char* path,unsigned id) {
    ResearchView own;std::vector<DecisionRow> rows;DWORD tooltipBytes=NativeFunctionBytes(DecisionVersion(0x171d370,0x17b67a0),16384);if(!DecisionRows(own,rows)||!tooltipBytes||!TimeCode(DecisionVersion(0x171d370,0x17b67a0),tooltipBytes))return false;auto it=std::find_if(rows.begin(),rows.end(),[&](const DecisionRow& row){return row.id==id;});if(it==rows.end())return false;
    NativeString name={},tooltip={};tooltip.cap=15;std::string title,text;
    ((void* (__fastcall*)(void*,NativeString*,const unsigned*))(g_base+DecisionVersion(0x72d610,0x7757b0)))((void*)it->object,&name,&own.country);
    if(!NativeTextConsume(name,title))return false;
    ((void (__fastcall*)(NativeString*,void*,const unsigned*))(g_base+DecisionVersion(0x171d370,0x17b67a0)))(&tooltip,(void*)it->object,&own.country);
    if(!NativeTextConsume(tooltip,text))return false;FILE* file=nullptr;if(fopen_s(&file,path,"wb")||!file)return false;
    fprintf(file,"{\"available\":true,\"decision_id\":%u,\"key\":",id);ResearchJsonString(file,it->key);fprintf(file,",\"title\":");ResearchJsonString(file,title);fprintf(file,",\"tooltip\":");ResearchJsonString(file,text);fprintf(file,",\"tooltip_scope\":\"original_ui_current_country_not_full_future_script_prediction\",\"complete_effects_available\":false,\"political_power_cost_raw\":\"%lld\",\"cost_scope\":\"native_activation_only_excludes_script_effects\",\"total_cost_available\":false,\"can_select\":%s}",it->cost,it->selectable?"true":"false");return fclose(file)==0;
}
void DecisionSetWorld(uint64_t world){AcquireSRWLockExclusive(&g_decisionLock);if(g_decisionWorld!=world){g_decisionWorld=world;g_decisionIntentWorld=0;g_decisionObject=0;g_decisionId=0;g_decisionExecuted=0;}ReleaseSRWLockExclusive(&g_decisionLock);}
void* DecisionObserverTarget(){return DecisionBindings()&&TimeCode(DecisionVersion(0x115ade0,0x11e4b80))?g_base+DecisionVersion(0x115ade0,0x11e4b80):nullptr;}
bool DecisionEventRead(void* command,unsigned& country,uintptr_t& object) {return command&&ResearchObject((uintptr_t)command,DecisionVersion(0x2996908,0x2a12d48))&&Read((BYTE*)command+0x28,&country,4)&&Ptr((BYTE*)command+0x30,object);}
void DecisionRecord(unsigned country,uintptr_t object,uint64_t world){AcquireSRWLockExclusive(&g_decisionLock);if(world&&world==g_decisionWorld&&world==g_decisionIntentWorld&&country==g_decisionCountry&&object==g_decisionObject)++g_decisionExecuted;ReleaseSRWLockExclusive(&g_decisionLock);}
int DecisionSelect(unsigned id,uint64_t world) {
    ResearchView own;std::vector<DecisionRow> rows;uint64_t current=0;AcquireSRWLockShared(&g_decisionLock);current=g_decisionWorld;ReleaseSRWLockShared(&g_decisionLock);
    if(!world||world!=current||!NativeAdapter_TimeCanControl()||!DecisionRows(own,rows))return 0;auto it=std::find_if(rows.begin(),rows.end(),[&](const DecisionRow& row){return row.id==id;});if(it==rows.end()||!it->selectable)return 0;
    void* command=DecisionCommand(own,it->object);if(!command)return 0;AcquireSRWLockExclusive(&g_decisionLock);g_decisionIntentWorld=world;g_decisionCountry=own.country;g_decisionObject=it->object;g_decisionId=id;g_decisionExecuted=0;ReleaseSRWLockExclusive(&g_decisionLock);
    return ExerciseSubmit(command,DecisionVersion(0x2996908,0x2a12d48),DecisionVersion(0x1165f10,0x11f1dc0));
}
int DecisionSelected(unsigned id,uint64_t world){int result=-1;AcquireSRWLockShared(&g_decisionLock);if(world==g_decisionWorld&&world==g_decisionIntentWorld&&id==g_decisionId)result=g_decisionExecuted?1:0;ReleaseSRWLockShared(&g_decisionLock);return result;}

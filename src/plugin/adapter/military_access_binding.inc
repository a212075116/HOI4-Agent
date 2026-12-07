const DiplomacyCommandSpec kMilitaryAccessCommand={0x10fa9e0,0x298c2c0,0x2934,0x634170,0};
static bool g_militaryObserverReady=false;
static uint64_t g_militaryWorld=0,g_militarySequence=0;
struct MilitaryRequestState {uint64_t world=0,sequence=0;unsigned country=0,target=0,stage=0,events=0,lastMode=0;int issuedRaw=0,eventRaw=0;};
static MilitaryRequestState g_militaryRequest;
static SRWLOCK g_militaryLock=SRWLOCK_INIT;
MilitaryRequestState MilitaryRequestSnapshot(){AcquireSRWLockShared(&g_militaryLock);auto copy=g_militaryRequest;ReleaseSRWLockShared(&g_militaryLock);return copy;}
uint64_t MilitaryWorld(){AcquireSRWLockShared(&g_militaryLock);uint64_t world=g_militaryWorld;ReleaseSRWLockShared(&g_militaryLock);return world;}
bool MilitaryAccessBasicBindings() {
    DWORD action=0,relation=0,offer=0,trigger=0;
    if(!DiplomacyBindings()||!ResearchType(action,".?AVCMilitaryAccessAction@@")||action!=0x298c2c0||
       !ResearchType(relation,".?AVCMilitaryAccessRelation@@")||relation!=0x2960408||!ResearchType(offer,".?AVCOfferMilitaryAccessRelation@@")||offer!=0x29604c8||
       !ResearchType(trigger,".?AVCHasMilitaryAccessToTrigger@@")||ResearchFileSlot(trigger,22)!=0x3d6f50||ResearchFileSlot(action,25)!=0x113f6a0||ResearchFileSlot(action,40)!=0x634170)return false;
    const DWORD fns[]={0x10fa9e0,0x11348e0,0x1139e90,0x3d6f50,0x1514260};
    for(DWORD fn:fns){DWORD size=NativeFunctionBytes(fn,16384);if(!size||!TimeCode(fn,size))return false;}
    return ResearchCall(0x10fa9e0,0x77)==0x10f9cb0&&TimeCode(0x113f6a0,5)&&TimeCode(0x634170,11);
}
bool MilitaryAccessRequestBindings(){return MilitaryAccessBasicBindings()&&g_militaryObserverReady;}
bool MilitaryAccessRead(const ResearchView& own,unsigned target,bool& access) {
    uintptr_t status=0,items=0,entry=0,relation=0,table=0;unsigned count=0,from=0,to=0;access=false;TradeRef index=TradeIndexed(target);
    if(!Read((void*)(own.state+0x31c),&count,4)||!count||count>512||index.index>=count||!Ptr((void*)(own.owner+0xf88),status)||!ResearchObject(status,0x2961ce8)||
       !Ptr((void*)(status+8),items)||!Ptr((void*)(items+index.index*8),entry)||!entry||!Ptr((void*)(entry+0x2a0),relation))return false;
    if(!relation)return true;
    if(!Ptr((void*)relation,table)||(table!=(uintptr_t)(g_base+0x2960408)&&table!=(uintptr_t)(g_base+0x29604c8))||
       !Read((void*)(relation+0x10),&from,4)||!Read((void*)(relation+0x14),&to,4)||!((from==own.country&&to==target)||(to==own.country&&from==target)))return false;
    access=true;return true;
}
bool MilitaryAccessPending(const ResearchView& own) {
    const auto request=MilitaryRequestSnapshot();const auto currentWorld=MilitaryWorld();
    if(!currentWorld||request.world!=currentWorld||request.country!=own.country||!request.target)return false;
    bool access=false;if(!MilitaryAccessRead(own,request.target,access))return true;
    return !access&&(request.stage==1||request.stage==2||request.stage>=4);
}
void MilitaryAccessFields(const ResearchView& own,DiplomacyRow& row,bool commands,bool ready) {
    if(!ready||!MilitaryAccessRead(own,row.id,row.hasAccess))return;
    row.accessAvailable=true;
    if(commands&&g_militaryObserverReady&&!row.hasAccess&&!MilitaryAccessPending(own)) {
        void* command=DiplomacyBuildCommand(own,row.id,nullptr,kMilitaryAccessCommand,true);if(!command)return;
        row.canRequestAccess=((unsigned char (__fastcall*)(void*,void*))(g_base+0x1138e10))(command,nullptr)!=0;ConstructionRelease(command);
    }
}
void MilitaryAccessSignature(const ResearchView& own,uint64_t& hash) {
    const auto request=MilitaryRequestSnapshot();const auto currentWorld=MilitaryWorld();
    if(request.world==currentWorld&&request.country==own.country)hash=(hash^request.sequence^request.target^request.stage)*1099511628211ull;
}
bool DeclarationBindings();
void MilitaryAccessCatalog(FILE* file) {
    fprintf(file,"[\"diplomacy.improve_relations\"");if(DiplomacyStopBindings())fprintf(file,",\"diplomacy.stop_improving\"");
    if(DeclarationBindings())fprintf(file,",\"diplomacy.declaration_options\",\"diplomacy.declare_war\"");
    if(WarCancelBindings())fprintf(file,",\"diplomacy.cancel_justification\"");
    if(WarJustifyBindings())fprintf(file,",\"diplomacy.justification_options\",\"diplomacy.justify_state\"");
    if(MilitaryAccessRequestBindings())fprintf(file,",\"diplomacy.request_military_access\"");fprintf(file,"]");
}
void MilitaryAccessJson(FILE* file,const ResearchView& own,const std::vector<DiplomacyRow>& rows) {
    const auto request=MilitaryRequestSnapshot();const auto currentWorld=MilitaryWorld();
    fprintf(file,"{\"scope\":\"original_explicit_permission_and_our_latest_request_only\",\"request_supported\":%s,\"targets\":[",MilitaryAccessRequestBindings()?"true":"false");
    for(size_t i=0;i<rows.size();++i){const auto& row=rows[i];fprintf(file,"%s{\"country_id\":%u,\"available\":%s,\"explicit_access\":%s,\"can_request\":%s}",i?",":"",row.id,row.accessAvailable?"true":"false",row.hasAccess?"true":"false",row.canRequestAccess?"true":"false");}
    fprintf(file,"],\"latest_request\":");
    if(request.world!=currentWorld||request.country!=own.country||!request.target){fprintf(file,"{\"available\":false,\"reason\":\"NO_CURRENT_WORLD_TRACKED_REQUEST\"}}");return;}
    bool access=false;bool readable=MilitaryAccessRead(own,request.target,access);const char* outcome="enqueued";
    if(request.stage==2)outcome=access?"access_observed_reply_unobserved":"pending";
    if(request.stage==3)outcome="rejected";
    if(request.stage==4)outcome=readable&&access?"accepted":"accepted_reply_permission_pending";
    if(request.stage==5)outcome="conflicting_native_replies";
    fprintf(file,"{\"available\":true,\"sequence\":%llu,\"country_id\":%u,\"target_id\":%u,\"outcome\":\"%s\",\"explicit_access\":%s,\"permission_readable\":%s,\"native_event_count\":%u,\"last_native_result_mode\":%u,\"issued_raw\":%d,\"last_event_raw\":%d,\"tracking_scope\":\"current_world_single_latest_request_not_persisted\"}}",request.sequence,own.country,request.target,outcome,access?"true":"false",readable?"true":"false",request.events,request.lastMode,request.issuedRaw,request.eventRaw);
}
void MilitaryAccessSetWorld(uint64_t world){AcquireSRWLockExclusive(&g_militaryLock);if(g_militaryWorld!=world){g_militaryWorld=world;g_militaryRequest=MilitaryRequestState{};}ReleaseSRWLockExclusive(&g_militaryLock);}
bool MilitaryAccessEventRead(void* action,NativeDiplomaticEvent& out) {
    if(!action||!ResearchObject((uintptr_t)action,0x298c2c0)||!Read((BYTE*)action+8,&out.kind,4)||out.kind!=0x2934||
       !Read((BYTE*)action+0x14,&out.from,4)||!Read((BYTE*)action+0x1c,&out.to,4)||!Read((BYTE*)action+0x68,&out.result,4))return false;
    unsigned char send=0;if(!Read((BYTE*)action+0x71,&send,1)||send!=1||out.result>2||!out.from||!out.to)return false;out.send=send;return true;
}
void MilitaryAccessEventRecord(const NativeDiplomaticEvent& event,uint64_t world,int raw) {
    AcquireSRWLockExclusive(&g_militaryLock);
    if(world&&world==g_militaryWorld&&world==g_militaryRequest.world&&event.kind==0x2934&&event.from==g_militaryRequest.country&&event.to==g_militaryRequest.target&&event.send==1&&event.result<=2) {
        ++g_militaryRequest.events;g_militaryRequest.eventRaw=raw;g_militaryRequest.lastMode=event.result;
        if(event.result==0){if(g_militaryRequest.stage<2)g_militaryRequest.stage=2;}
        else {unsigned next=event.result==1?3:4;if(g_militaryRequest.stage>=3&&g_militaryRequest.stage!=next)g_militaryRequest.stage=5;else g_militaryRequest.stage=next;}
    }
    ReleaseSRWLockExclusive(&g_militaryLock);
}
void* MilitaryAccessObserverTarget() {
    if(!MilitaryAccessBasicBindings()||NativeFunctionBytes(0x1103030,16384)!=0x165b||!TimeCode(0x1103030,0x165b))return nullptr;
    return g_base+0x1103030;
}
int MilitaryAccessRequest(unsigned target,uint64_t world) {
    if(AgentVersion1201(g_sha.c_str()))return MilitaryAccessRequest1201(target);
    ResearchView own;std::vector<DiplomacyRow> rows;if(!world||world!=MilitaryWorld()||!MilitaryAccessRequestBindings()||!NativeAdapter_TimeCanControl()||!ResearchCurrent(own)||MilitaryAccessPending(own)||!DiplomacyRows(own,rows,true))return 0;
    auto row=std::find_if(rows.begin(),rows.end(),[&](const DiplomacyRow& r){return r.id==target;});if(row==rows.end()||!row->canRequestAccess)return 0;
    void* command=DiplomacyBuildCommand(own,target,nullptr,kMilitaryAccessCommand,true);if(!command)return 0;
    if(!((unsigned char (__fastcall*)(void*,void*))(g_base+0x1138e10))(command,nullptr)){ConstructionRelease(command);return 0;}
    uintptr_t app=0;if(!Ptr(g_base+NativeAdapter_Symbol(NSY_APP),app)){ConstructionRelease(command);return 0;}void* client=((void* (__fastcall*)(void*))(*(void***)app)[17])((void*)app);if(!client){ConstructionRelease(command);return 0;}
    int raw=0;if(!Read((void*)(own.state+0x468),&raw,4)){ConstructionRelease(command);return 0;}
    AcquireSRWLockExclusive(&g_militaryLock);g_militaryRequest=MilitaryRequestState{};g_militaryRequest.world=world;g_militaryRequest.sequence=++g_militarySequence;g_militaryRequest.country=own.country;g_militaryRequest.target=target;g_militaryRequest.stage=1;g_militaryRequest.issuedRaw=raw;ReleaseSRWLockExclusive(&g_militaryLock);
    if(!((unsigned char (__fastcall*)(void*,void*,unsigned char))(g_base+g_research.queue))(client,command,0)) {
        AcquireSRWLockExclusive(&g_militaryLock);bool observed=g_militaryRequest.stage>=2;if(!observed)g_militaryRequest=MilitaryRequestState{};ReleaseSRWLockExclusive(&g_militaryLock);return observed?1:0;
    }return 1;
}
int MilitaryAccessRequested(unsigned target,uint64_t world) {if(AgentVersion1201(g_sha.c_str()))return MilitaryAccessConfirmed1201(target);auto request=MilitaryRequestSnapshot();return world==MilitaryWorld()&&world==request.world&&target==request.target?(request.stage>=2?1:0):-1;}

struct DiplomacyRow {unsigned id=0;std::string tag;int ourOpinion=0,theirOpinion=0;bool present=false,active=false,canStart=false,canStop=false;long long cost=0;bool accessAvailable=false,hasAccess=false,canRequestAccess=false;};
static unsigned g_diplomacySentTarget=0;
static bool g_diplomacySentStart=true;
bool DiplomacyBindings() {
    DWORD action=0,command=0,relation=0,trigger=0,exists=0;
    if(AgentVersionNew(g_sha.c_str())) {
        if(!ResearchBindings() || !ResearchType(action,".?AVCGenerateWarGoalAction@@") || action!=A1194(0x2a079b8) ||
           !ResearchType(command,".?AVCDiplomaticActionCommand@@") || command!=A1194(0x2a073c8) ||
           ResearchFileSlot(command,9)!=A1194(0x11c2420) || ResearchFileSlot(command,10)!=A1194(0x118b230))return false;
        DWORD type=0;if(!ResearchType(type,".?AVCWarGoalDatabase@@")||type!=A1194(0x29b9ba0)||
           !ResearchType(type,".?AVCWarGoalType@@")||type!=A1194(0x29b9b20)||!ResearchType(type,".?AVCCountry@@")||type!=A1194(0x2864730)||
           !ResearchType(type,".?AVCState@@")||type!=A1194(0x29b4d58)||!ResearchType(type,".?AVCDiplomacyStatus@@")||type!=A1194(0x29de5e8)||
           !ResearchType(type,".?AVCPoliticalStatus@@")||type!=A1194(0x29ccb08)||!NativeAdapter_Field(NFL_GD_RAW))return false;
        const DWORD functions[]={A1194(0x1180db0),A1194(0x1181220),A1194(0x11891a0),A1194(0x1186810),A1194(0x11c2420),A1194(0xda4a10),A1194(0x1f7640),A1194(0xc08790)};
        for(DWORD fn:functions)if(!TimeCode(fn))return false;
        const BYTE expectedMode[]={0x66,0xc7,0x46,0x70,0,0,0x0f,0xb6,0x84,0x24,0x80,0,0,0,0x88,0x46,0x72};
        const BYTE* mode=FileAt(A1194(0x1180eab),sizeof(expectedMode));const BYTE* guard=FileAt(A1194(0x16aa50f),7);int displacement=0;
        if(!mode||memcmp(mode,expectedMode,sizeof(expectedMode))||!guard||guard[0]!=0x80||guard[1]!=0x3d||guard[6]!=0)return false;
        memcpy(&displacement,guard+2,4);if((int64_t)(A1194(0x16aa50f)+7)+displacement!=A1194(0x33dda87))return false;
        return TimeCode(A1194(0x118b230),7)&&TimeCode(A1194(0xa23f00),39)&&TimeCode(A1194(0x222f050),5)&&TimeCode(A1194(0x16aa50f),7);
    }
    if(!ResourceBuild()||!ResearchBindings()||!ResearchType(action,".?AVCImproveRelationAction@@")||action!=0x298cb40||
       !ResearchType(command,".?AVCDiplomaticActionCommand@@")||command!=0x298b708||!ResearchType(relation,".?AVCImproveRelationsRelation@@")||relation!=0x2960588||
       !ResearchType(trigger,".?AVCHasOpinionTrigger@@")||ResearchFileSlot(trigger,22)!=0x3d7e30||!ResearchType(exists,".?AVCExistsTrigger@@")||ResearchFileSlot(exists,22)!=0x3d2100)return false;
    const DWORD functions[]={0x10fa5d0,0x10f9cb0,0x1102da0,0x1138e10,0x1138ca0,0x1133910,0x11315e0,0x112f6e0,0x1126cf0,0x6f4490,0xbb5490,0x3d7e30,0x3d2100,0x3d1a20};
    for(DWORD fn:functions){DWORD size=NativeFunctionBytes(fn,16384);if(!size||!TimeCode(fn,size))return false;}
    return ResearchFileSlot(command,9)==0x1138e10&&ResearchCall(0x3d7e30,0x53)==0x6f4490&&TimeCode(0xd246a0,12);
}
bool MarketAid1201Ready();
bool MarketPurchase1201Ready();
int DiplomacyChange1201(unsigned targetId, bool start);
int DiplomacyChanged1201(unsigned targetId, bool start);
int MilitaryAccessRequest1201(unsigned targetId);
int MilitaryAccessConfirmed1201(unsigned targetId);
void Diplomacy1201ExtraTargetJson(FILE* file, const ResearchView& own, unsigned targetId);
bool DiplomacyStopBindings() {
    if(AgentVersion1201(g_sha.c_str()))return MarketAid1201Ready();
    const BYTE key[]={0x81,0xf9,0xd7,0x2c,0,0};const BYTE mode[]={0x45,0x84,0xe4,0x74,0x0c,0xc6,0x43,0x71,0};
    const BYTE* k=FileAt(0x12f0a9d,sizeof(key));const BYTE* m=FileAt(0x12f0ddf,sizeof(mode));
    return DiplomacyBindings()&&k&&m&&!memcmp(k,key,sizeof(key))&&!memcmp(m,mode,sizeof(mode))&&
        ResearchCall(0x12f0ae9,0)==0x10fa510&&TimeCode(0x12f0a9d,sizeof(key))&&TimeCode(0x12f0ae9,5)&&TimeCode(0x12f0ddf,sizeof(mode));
}
bool DiplomacyActive(const ResearchView& own,unsigned target,bool& active) {
    uintptr_t status=0,items=0,entry=0,relation=0;unsigned count=0,from=0,to=0;active=false;
    TradeRef index=TradeIndexed(target);
    if(!Read((void*)(own.state+0x31c),&count,4)||!count||count>512||index.index>=count||
       !Ptr((void*)(own.owner+0xf88),status)||!ResearchObject(status,0x2961ce8)||!Ptr((void*)(status+8),items)||
       !Ptr((void*)(items+index.index*8),entry)||!entry||!Ptr((void*)(entry+0x1f8),relation))return false;
    if(!relation)return true;
    if(!ResearchObject(relation,0x2960588)||!Read((void*)(relation+0x10),&from,4)||!Read((void*)(relation+0x14),&to,4)||from!=own.country||to!=target)return false;
    active=true;return true;
}
bool DiplomacyRelation(const ResearchView& own,unsigned target,bool& present) {
    uintptr_t status=0,items=0;unsigned count=0;present=false;
    if(!Ptr((void*)(own.owner+0xf88),status)||!ResearchObject(status,0x2961ce8)||!Ptr((void*)(status+0x20),items)||!Read((void*)(status+0x2c),&count,4)||count>4096)return false;
    for(unsigned i=0;i<count;++i){uintptr_t item=0,table=0;unsigned from=0,to=0;
        if(!Ptr((void*)(items+i*8),item)||!item||!Ptr((void*)item,table))return false;
        if(table!=(uintptr_t)(g_base+0x2960588))continue;
        if(!Read((void*)(item+0x10),&from,4)||!Read((void*)(item+0x14),&to,4))return false;
        if(from==own.country&&to==target)present=true;}
    return true;
}
struct DiplomacyCommandSpec {DWORD constructor,table,key,cost;unsigned char unilateral;};
const DiplomacyCommandSpec kImproveCommand={0x10fa5d0,0x298cb40,0x2cd7,0x1126cf0,1};
void* DiplomacyBuildCommand(const ResearchView& own,unsigned target,long long* cost,const DiplomacyCommandSpec& spec,bool start) {
    void* action=((void* (__fastcall*)(size_t))(g_base+0x21c9af0))(0x78);if(!action)return nullptr;
    ((void* (__fastcall*)(void*))(g_base+spec.constructor))(action);
    if(!ResearchObject((uintptr_t)action,spec.table)){ConstructionRelease(action);return nullptr;}
    BYTE* bytes=(BYTE*)action;*(unsigned*)(bytes+0x14)=own.country;*(unsigned*)(bytes+0x18)=own.country;*(unsigned*)(bytes+0x1c)=target;*(unsigned*)(bytes+0x20)=target;
    unsigned char mode=0;unsigned key=0;if(!Read(bytes+0x71,&mode,1)||mode!=1||!Read(bytes+8,&key,4)||key!=spec.key){ConstructionRelease(action);return nullptr;}
    unsigned resultMode=99;unsigned char unilateral=99;
    if(!Read(bytes+0x68,&resultMode,4)||resultMode!=0||!Read(bytes+0x10,&unilateral,1)||unilateral!=spec.unilateral){ConstructionRelease(action);return nullptr;}
    // Original UI cancellation branch clears only this owned action mode.
    if(!start)bytes[0x71]=0;
    if(cost){*cost=-1;((void* (__fastcall*)(void*,long long*,void*))(g_base+spec.cost))(action,cost,nullptr);if(*cost<0||*cost>1000000000000ll){ConstructionRelease(action);return nullptr;}}
    void* command=nullptr;((void* (__fastcall*)(void**,void**))(g_base+0x1102da0))(&command,&action);
    // Original factory consumes/deletes input even if its command allocation fails.
    action=nullptr;
    if(!command||!ResearchObject((uintptr_t)command,0x298b708)){ConstructionRelease(command);return nullptr;}
    return command;
}
void* DiplomacyCommand(const ResearchView& own,unsigned target,long long* cost,bool start=true) {
    if(!start&&!DiplomacyStopBindings())return nullptr;
    return DiplomacyBuildCommand(own,target,cost,kImproveCommand,start);
}
bool DiplomacyRows(const ResearchView&,std::vector<DiplomacyRow>&,bool);
bool WarJustifyBindings();
bool WarCancelBindings();
#include "military_access_binding.inc"
bool DiplomacyRows(const ResearchView& own,std::vector<DiplomacyRow>& rows,bool commands) {
    uintptr_t items=0;unsigned count=0;DWORD type=0;
    if(!DiplomacyBindings()||!ResearchType(type,".?AVCCountry@@")||!Ptr((void*)(own.state+0x310),items)||!Read((void*)(own.state+0x31c),&count,4)||count>512)return false;
    const bool stopReady=commands&&DiplomacyStopBindings();
    const bool accessReady=MilitaryAccessBasicBindings();
    for(unsigned i=0;i<count;++i){uintptr_t country=0;DiplomacyRow row;if(!Ptr((void*)(items+i*8),country))return false;if(!country)continue;
        if(!ResearchObject(country,type)||!Read((void*)(country+8),&row.id,4)||row.id>32767)return false;if(!row.id||row.id==own.country)continue;
        int exists=0;if(!Read((void*)(country+0x484),&exists,4)||exists<0||exists>1000000)return false;if(!exists)continue;
        if(!TradeTag(own,row.id,row.tag)||!DiplomacyRelation(own,row.id,row.present)||!DiplomacyActive(own,row.id,row.active))return false;
        row.ourOpinion=((int (__fastcall*)(void*,const unsigned*))(g_base+0x6f4490))((void*)own.owner,&row.id);
        row.theirOpinion=((int (__fastcall*)(void*,const unsigned*))(g_base+0x6f4490))((void*)country,&own.country);
        if(row.ourOpinion< -100000||row.ourOpinion>100000||row.theirOpinion< -100000||row.theirOpinion>100000)return false;
        if(commands){void* command=DiplomacyCommand(own,row.id,&row.cost);if(!command)return false;row.canStart=!row.active&&((unsigned char (__fastcall*)(void*,void*))(g_base+0x1138e10))(command,nullptr);ConstructionRelease(command);if(stopReady&&row.active){command=DiplomacyCommand(own,row.id,nullptr,false);if(!command)return false;row.canStop=((unsigned char (__fastcall*)(void*,void*))(g_base+0x1138e10))(command,nullptr)!=0;ConstructionRelease(command);}}
        MilitaryAccessFields(own,row,commands,accessReady);
        rows.push_back(row);
    }return true;
}
#include "war_justification_binding.inc"
bool DiplomacySignature(uint64_t& hash) {
    ResearchView own;std::vector<DiplomacyRow> rows;if(!ResearchCurrent(own))return false;
    if(AgentVersionNew(g_sha.c_str())) {uint64_t war=hash;if(WarJustificationSignature(war))hash=war;else hash=(hash^0x57415230ull)*1099511628211ull;return true;}
    if(!DiplomacyRows(own,rows,false))return false;
    for(const auto& row:rows){hash=(hash^row.id^(uint64_t)(int64_t)row.ourOpinion)*1099511628211ull;hash=(hash^(uint64_t)(int64_t)row.theirOpinion^(row.present?1ull:0ull)^(row.active?2ull:0ull)^(row.accessAvailable?4ull:0ull)^(row.hasAccess?8ull:0ull))*1099511628211ull;}MilitaryAccessSignature(own,hash);uint64_t war=hash;if(WarJustificationSignature(war))hash=war;return true;
}
bool WorldDiplomacyBindings();
bool DiplomacyFactionMemberIds(const ResearchView& own,std::set<unsigned>& outIds);
void DiplomacyFactionsAndAlliesJson(FILE* f,const ResearchView& own,const std::vector<DiplomacyRow>& rows);
void DiplomacyJson(FILE* file,const ResearchView& own) {
    if(AgentVersionNew(g_sha.c_str())) {
        if(!DiplomacyBindings()){fprintf(file,"{\"available\":false,\"reason\":\"WAR_BINDING_UNAVAILABLE\"}");return;}
        uintptr_t items=0;unsigned count=0;DWORD type=0;
        if(!ResearchType(type,".?AVCCountry@@") || type!=A1194(0x2864730) || !Ptr((void*)(own.state+0x310),items) || !Read((void*)(own.state+0x31c),&count,4) || count>512){fprintf(file,"{\"available\":false,\"reason\":\"COUNTRY_CATALOG_UNAVAILABLE\"}");return;}
        std::vector<DiplomacyRow> rows;bool valid=true;
        for(unsigned i=0;i<count;++i){uintptr_t country=0;DiplomacyRow row;int exists=0;if(!Ptr((void*)(items+i*8),country)){valid=false;break;}if(!country)continue;
            if(!ResearchObject(country,type)||!Read((void*)(country+8),&row.id,4)||row.id>32767||!Read((void*)(country+0x484),&exists,4)||exists<0){valid=false;break;}
            if(!row.id||row.id==own.country||!exists)continue;if(!TradeTag(own,row.id,row.tag)){valid=false;break;}rows.push_back(row);}
        if(!valid){fprintf(file,"{\"available\":false,\"reason\":\"COUNTRY_CATALOG_INCONSISTENT\"}");return;}
        fprintf(file,"{\"available\":true,\"catalog_complete\":true,\"capability_catalog_version\":1,\"supported_actions\":[\"diplomacy.justification_options\",\"diplomacy.justify_state\"");
        if(DeclarationBindings())fprintf(file,",\"diplomacy.declaration_options\",\"diplomacy.declare_war\"");
        if(WarCancelBindings())fprintf(file,",\"diplomacy.cancel_justification\"");
        if(WorldDiplomacyBindings())fprintf(file,",\"diplomacy.call_ally\"");
        if(MarketAid1201Ready()) {
            fprintf(file,",\"diplomacy.improve_relations\",\"diplomacy.stop_improving\",\"diplomacy.request_military_access\",\"diplomacy.send_attache\",\"diplomacy.request_market_access\",\"diplomacy.request_lend_lease\",\"market.observe\"");
            if(MarketPurchase1201Ready())fprintf(file,",\"market.purchase\"");
        }
        const bool enemyReady=OrdinaryBindings();
        MilitaryView warView;warView.own=own;
        std::set<unsigned> facMemberIds;
        if(WorldDiplomacyBindings())DiplomacyFactionMemberIds(own,facMemberIds);
        std::vector<DiplomacyRow> opponents;
        fprintf(file,"],\"scope\":\"public_existing_country_tags_and_normal_war_actions\",\"targets\":[");
        for(size_t i=0;i<rows.size();++i){
            bool atWar=false;const bool warKnown=enemyReady&&OrdinaryEnemy(warView,rows[i].id,atWar);
            if(warKnown&&atWar)opponents.push_back(rows[i]);
            fprintf(file,"%s{\"country_id\":%u,\"tag\":",i?",":"",rows[i].id);ResearchJsonString(file,rows[i].tag);
            if(warKnown)fprintf(file,",\"at_war\":%s",atWar?"true":"false");
            if(!facMemberIds.empty())fprintf(file,",\"in_same_faction\":%s",facMemberIds.count(rows[i].id)?"true":"false");
            Diplomacy1201ExtraTargetJson(file,own,rows[i].id);
            fprintf(file,"}");
        }
        fprintf(file,"],\"war_opponents_available\":%s,\"war_opponents\":[",enemyReady?"true":"false");
        for(size_t i=0;i<opponents.size();++i){
            fprintf(file,"%s{\"country_id\":%u,\"tag\":",i?",":"",opponents[i].id);ResearchJsonString(file,opponents[i].tag);fprintf(file,"}");
        }
        fprintf(file,"],\"war_justification\":");WarJustificationCatalog(file);fprintf(file,",\"declaration\":");DeclarationCatalog(file);
        DiplomacyFactionsAndAlliesJson(file,own,rows);fprintf(file,"}");return;
    }
    std::vector<DiplomacyRow> rows;if(!DiplomacyRows(own,rows,true)){fprintf(file,"{\"available\":false,\"reason\":\"DIPLOMACY_BINDING_OR_CONTEXT_UNAVAILABLE\"}");return;}
    fprintf(file,"{\"capability_catalog_version\":1,\"supported_actions\":");MilitaryAccessCatalog(file);
    fprintf(file,",\"available\":true,\"scope\":\"current_country_public_opinions_and_improve_relation_candidates\",\"opinion_scale\":1,\"political_power_scale\":100000,\"catalog_complete\":true,\"maintenance_projection_available\":false,\"targets\":[");
    for(size_t i=0;i<rows.size();++i){const auto& row=rows[i];fprintf(file,"%s{\"country_id\":%u,\"tag\":",i?",":"",row.id);ResearchJsonString(file,row.tag);fprintf(file,",\"our_opinion_of_target\":%d,\"target_opinion_of_us\":%d,\"outgoing_improve_relation_present\":%s,\"outgoing_improve_active\":%s,\"can_start_improving\":%s,\"can_stop_improving\":%s,\"initial_cost_raw\":\"%lld\"}",row.ourOpinion,row.theirOpinion,row.present?"true":"false",row.active?"true":"false",row.canStart?"true":"false",row.canStop?"true":"false",row.cost);}
    fprintf(file,"],\"military_access\":");MilitaryAccessJson(file,own,rows);fprintf(file,",\"war_justification\":");WarJustificationCatalog(file);fprintf(file,",\"declaration\":");DeclarationCatalog(file);fprintf(file,"}");
}
int DiplomacyChange(unsigned target,bool start) {
    if(AgentVersion1201(g_sha.c_str()))return DiplomacyChange1201(target,start);
    if(!start&&!DiplomacyStopBindings())return 0;
    ResearchView own;std::vector<DiplomacyRow> rows;if(!target||!NativeAdapter_TimeCanControl()||!ResearchCurrent(own)||!DiplomacyRows(own,rows,true))return 0;
    auto row=std::find_if(rows.begin(),rows.end(),[&](const DiplomacyRow& v){return v.id==target;});if(row==rows.end()||!(start?row->canStart:row->canStop))return 0;
    void* command=DiplomacyCommand(own,target,nullptr,start);if(!command)return 0;
    if(!((unsigned char (__fastcall*)(void*,void*))(g_base+0x1138e10))(command,nullptr)){ConstructionRelease(command);return 0;}
    uintptr_t app=0;if(!Ptr(g_base+NativeAdapter_Symbol(NSY_APP),app)){ConstructionRelease(command);return 0;}void* client=((void* (__fastcall*)(void*))(*(void***)app)[17])((void*)app);
    if(!client){ConstructionRelease(command);return 0;}g_diplomacySentTarget=target;g_diplomacySentStart=start;return ((unsigned char (__fastcall*)(void*,void*,unsigned char))(g_base+g_research.queue))(client,command,0)?1:0;
}
int DiplomacyImprove(unsigned target){return DiplomacyChange(target,true);}
int DiplomacyStop(unsigned target){return DiplomacyChange(target,false);}
int DiplomacyChanged(unsigned target,bool start) {if(AgentVersion1201(g_sha.c_str()))return DiplomacyChanged1201(target,start);ResearchView own;bool active=false;return target==g_diplomacySentTarget&&start==g_diplomacySentStart&&DiplomacyBindings()&&ResearchCurrent(own)&&DiplomacyActive(own,target,active)?(active==start?1:0):-1;}
int DiplomacyImproved(unsigned target){return DiplomacyChanged(target,true);}
int DiplomacyStopped(unsigned target){return DiplomacyChanged(target,false);}

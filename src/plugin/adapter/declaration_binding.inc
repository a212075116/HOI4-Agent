struct DeclarationQuote {uint64_t ref=0;bool allowed=false;};
static uint64_t g_declareWorld=0,g_declareRevision=0;static unsigned g_declareTarget=0,g_declaredTarget=0,g_declaredCountry=0;static int g_declareRaw=0;
static std::map<unsigned,DeclarationQuote> g_declareQuotes;
bool DeclarationBindings(){
    DWORD type=0,trigger=0,relation=0;
    if(AgentVersionNew(g_sha.c_str()))return WarJustifyBindings()&&WarPairBindings()&&ResearchType(type,".?AVCDeclareWarAction@@")&&type==A1194(0x2a07548)&&
        ResearchFileSlot(type,25)==A1194(0x1187e10)&&ResearchFileSlot(type,39)==A1194(0x11b9c40)&&ResearchFileSlot(type,59)==A1194(0x118bef0)&&
        FrontlineCode(A1194(0x1180cd0))&&FrontlineCode(A1194(0x1180b70))&&FrontlineCode(A1194(0x1187e10))&&FrontlineCode(A1194(0x11b9c40))&&FrontlineCode(A1194(0x118bef0));
    return WargoalObservationBindings()&&ResearchType(type,".?AVCDeclareWarAction@@")&&type==0x298b820&&ResearchFileSlot(type,24)==0x1100da0&&ResearchFileSlot(type,37)==0x1130ec0&&ResearchFileSlot(type,56)==0x1105a00&&
        ResearchType(trigger,".?AVCHasWarWithTrigger@@")&&ResearchFileSlot(trigger,22)==0x3d9c40&&ResearchType(relation,".?AVCWarRelation@@")&&relation==0x2960288&&
        FrontlineCode(0x10f9bd0)&&FrontlineCode(0x10f9a70)&&FrontlineCode(0x1100da0)&&FrontlineCode(0x1130ec0)&&FrontlineCode(0x1105a00)&&FrontlineCode(0x3d9c40);
}
bool DeclarationPairWar(const ResearchView& own,unsigned target,bool& war){
    if(AgentVersionNew(g_sha.c_str())){MilitaryView view;view.own=own;return WarPairBindings()&&OrdinaryEnemy(view,target,war);}
    uintptr_t status=0,entries=0,entry=0,relation=0;unsigned count=0;unsigned char inactive=1;TradeRef index=TradeIndexed(target);
    if(!target||target==own.country||!Read((void*)(own.state+0x31c),&count,4)||count>512||index.index>=count||!Ptr((void*)(own.owner+0xf88),status)||!ResearchObject(status,0x2961ce8)||
       !Ptr((void*)(status+8),entries)||!Ptr((void*)(entries+index.index*8),entry)||!entry||!Ptr((void*)(entry+0x2e8),relation))return false;
    war=false;if(!relation)return true;
    if(!ResearchObject(relation,0x2960288)||!Read((void*)(relation+0x49),&inactive,1)||inactive>1)return false;war=!inactive;return true;
}
bool DeclarationContext(unsigned target,WargoalOwnView& view,bool& war){
    uintptr_t country=0;unsigned char bypass=1;
    return DeclarationBindings()&&NativeAdapter_TimeCanControl()&&WargoalOwnRead(view)&&WarCountry(view.own,target,country)&&Read(g_base+(AgentVersionNew(g_sha.c_str())?A1194(0x33dda87):0x332f617),&bypass,1)&&!bypass&&DeclarationPairWar(view.own,target,war);
}
void* DeclarationAction(const ResearchView& own,unsigned target,uint64_t goalRef,int raw){
    if(!own.country||own.country>32767||!target||target>32767||target==own.country||raw<=0)return nullptr;
    void* action=((void* (__fastcall*)(size_t))(g_base+(AgentVersionNew(g_sha.c_str())?A1194(0x222f050):0x21c9af0)))(0x88);if(!action)return nullptr;
    ((void* (__fastcall*)(void*))(g_base+(AgentVersionNew(g_sha.c_str())?A1194(0x1180cd0):0x10f9bd0)))(action);
    BYTE* p=(BYTE*)action;unsigned key=0;unsigned char force=1,send=0,limited=1;
    if(!ResearchObject((uintptr_t)action,AgentVersionNew(g_sha.c_str())?A1194(0x2a07548):0x298b820)||!Read(p+8,&key,4)||key!=0x277f||!Read(p+0x70,&force,1)||force||!Read(p+(AgentVersionNew(g_sha.c_str())?0x72:0x71),&send,1)||send!=1||!Read(p+0x80,&limited,1)||limited){ConstructionRelease(action);return nullptr;}
    *(unsigned*)(p+0x14)=own.country;*(unsigned*)(p+0x18)=own.country;*(unsigned*)(p+0x1c)=target;*(unsigned*)(p+0x20)=target;
    // Match the original UI's current CDate copied by the parameterized constructor.
    *(int*)(p+0x30)=raw;*(int*)(p+0x48)=raw;if(goalRef)*(uint64_t*)(p+0x78)=goalRef;return action;
}
bool DeclarationProbe(const ResearchView& own,unsigned target,uint64_t ref,int raw,bool& allowed,std::string* reason){
    void* action=DeclarationAction(own,target,ref,raw);if(!action)return false;
    if(reason&&!AgentVersionNew(g_sha.c_str())){NativeString text={};text.cap=15;((unsigned char (__fastcall*)(void*,NativeString*,void*))(g_base+0x1130ec0))(action,&text,nullptr);if(!NativeTextConsume(text,*reason)){ConstructionRelease(action);return false;}}
    void* command=WarWrap(action);if(!command)return false;
    allowed=((unsigned char (__fastcall*)(void*,void*))(g_base+(AgentVersionNew(g_sha.c_str())?A1194(0x11c2420):A1194(0x1138e10))))(command,nullptr)!=0;ConstructionRelease(command);return true;
}
bool DeclarationChoiceInput(unsigned actor,unsigned target,unsigned index,unsigned source,unsigned victim,uint64_t ref){return actor&&target&&target<=32767&&actor!=target&&index&&index<=1024&&source==actor&&victim==target&&ref;}
bool DeclarationQuoteInput(uint64_t expectedWorld,uint64_t world,uint64_t expectedRevision,uint64_t revision,unsigned expectedTarget,unsigned target,int expectedRaw,int raw){return world&&expectedWorld==world&&expectedRevision==revision&&expectedTarget==target&&expectedRaw==raw;}
#include "frontier_position_binding.inc"
int DeclarationOptions(const char* path,unsigned target,uint64_t world,uint64_t revision){
    FrontierReset();g_declareWorld=0;g_declareQuotes.clear();WargoalOwnView view;bool war=false,normal=false;int raw=0;std::string reason;
    if(!world||world!=MilitaryWorld()||!DeclarationContext(target,view,war)||!Read((void*)(view.own.state+NativeAdapter_Field(NFL_GD_RAW)),&raw,4)||!DeclarationProbe(view.own,target,0,raw,normal,&reason))return 0;
    FrontierPlan frontier;bool frontierOk=FrontierBuild(view.own,target,frontier);
    FILE* f=nullptr;if(fopen_s(&f,path,"wb")||!f)return 0;
    fprintf(f,"{\"available\":true,\"complete\":true,\"capability_catalog_version\":1,\"target_country_id\":%u,\"at_war\":%s,\"native_check_without_selected_goal\":%s,\"cost_preview_available\":false,\"native_reason\":",target,war?"true":"false",normal?"true":"false");if(AgentVersionNew(g_sha.c_str()))fprintf(f,"null");else ResearchJsonString(f,reason);
    fprintf(f,",\"scope\":\"observed_own_finished_goals_for_direct_target\",\"options\":[");unsigned n=0;bool ok=true;
    for(const auto& goal:view.finished)if(goal.target==target){
        uint64_t ref=0;bool allowed=false;std::string why;
        if(!Read((void*)(goal.object+8),&ref,8)||!DeclarationChoiceInput(view.own.country,target,goal.index,goal.source,goal.target,ref)||!DeclarationProbe(view.own,target,ref,raw,allowed,&why)){ok=false;break;}
        allowed=allowed&&!war;g_declareQuotes[goal.index]={ref,allowed};
        fprintf(f,"%s{\"index\":%u,\"goal_type\":",n++?",":"",goal.index);ResearchJsonString(f,goal.type);
        fprintf(f,",\"can_declare\":%s,\"native_reason\":",allowed?"true":"false");if(AgentVersionNew(g_sha.c_str()))fprintf(f,"null");else ResearchJsonString(f,why);fprintf(f,",\"states\":[");
        for(size_t j=0;j<goal.states.size();++j)fprintf(f,"%s%u",j?",":"",goal.states[j]);fprintf(f,"]}");
    }
    fprintf(f,"],\"frontier\":");FrontierJson(f,frontier,frontierOk,target);fprintf(f,"}");if(fclose(f))ok=false;if(!ok){g_declareQuotes.clear();return 0;}
    g_declareWorld=world;g_declareRevision=revision;g_declareTarget=target;g_declareRaw=raw;
    if(frontierOk){g_frontierPlan=std::move(frontier);g_frontierWorld=world;g_frontierRevision=revision;g_frontierCountry=target;g_frontierRaw=raw;}return 1;
}
static bool DeclarationHasFinishedChoice(const WargoalOwnView& view,unsigned target,unsigned index,uint64_t& ref){
    for(const auto& goal:view.finished)if(goal.index==index){
        return Read((void*)(goal.object+8),&ref,8)&&DeclarationChoiceInput(view.own.country,target,index,goal.source,goal.target,ref);
    }return false;
}
int DeclarationSend(unsigned target,unsigned index,uint64_t world,uint64_t revision){
    WargoalOwnView view;bool war=false,allowed=false;int raw=0;uint64_t ref=0;
    if(!DeclarationContext(target,view,war)||war||!Read((void*)(view.own.state+NativeAdapter_Field(NFL_GD_RAW)),&raw,4)||
       !DeclarationQuoteInput(g_declareWorld,world,g_declareRevision,revision,g_declareTarget,target,g_declareRaw,raw)||world!=MilitaryWorld()||!DeclarationHasFinishedChoice(view,target,index,ref))return 0;
    auto q=g_declareQuotes.find(index);if(q==g_declareQuotes.end()||!q->second.allowed||q->second.ref!=ref||!DeclarationProbe(view.own,target,ref,raw,allowed,nullptr)||!allowed)return 0;
    void* action=DeclarationAction(view.own,target,ref,raw);if(!action)return 0;void* command=WarWrap(action);if(!command)return 0;
    g_declaredTarget=target;g_declaredCountry=view.own.country;return ExerciseSubmit(command,AgentVersionNew(g_sha.c_str())?A1194(0x2a073c8):A1194(0x298b708),AgentVersionNew(g_sha.c_str())?A1194(0x11c2420):A1194(0x1138e10));
}
int DeclarationCompleted(unsigned target){
    ResearchView own;uintptr_t other=0;bool forward=false,reverse=false;int any=0;
    if(target!=g_declaredTarget||!DeclarationBindings()||!ResearchCurrent(own)||own.country!=g_declaredCountry||!WarCountry(own,target,other)||!DeclarationPairWar(own,target,forward)||!WarContextRead(own.owner,any))return -1;
    ResearchView opposite=own;opposite.country=target;opposite.owner=other;if(!DeclarationPairWar(opposite,own.country,reverse))return -1;
    return forward&&reverse&&any?1:0;
}
void DeclarationCatalog(FILE* file){fprintf(file,"{\"available\":%s,\"scope\":\"normal_direct_target_observed_own_finished_goal\",\"quote_required\":true,\"cost_preview_available\":false}",DeclarationBindings()?"true":"false");}

struct WarState {uintptr_t object=0;unsigned id=0;std::string name;};
static unsigned g_warSentTarget=0,g_warQuoteTarget=0;static uint64_t g_warQuoteWorld=0;static int g_warQuoteRaw=0;static std::map<unsigned,std::pair<long long,bool>> g_warQuotes;
bool WarJustifyBindings() {
    DWORD type=0;
    if(AgentVersionNew(g_sha.c_str())) {
        if(!DiplomacyBindings() || !ResearchType(type,".?AVCWarGoalDatabase@@") || type!=A1194(0x29b9ba0) ||
           !ResearchType(type,".?AVCWarGoalType@@") || type!=A1194(0x29b9b20) ||
           !ResearchType(type,".?AVCState@@") || type!=A1194(0x29b4d58) ||
           !ResearchType(type,".?AVCDiplomacyStatus@@") || type!=A1194(0x29de5e8) ||
           !ResearchType(type,".?AVCPoliticalStatus@@") || type!=A1194(0x29ccb08))return false;
        return NativeAdapter_Field(NFL_GD_RAW)!=0;
    }
    return DiplomacyBindings()&&ResearchType(type,".?AVCGenerateWarGoalAction@@")&&type==0x298bc60&&ResearchFileSlot(type,37)==0x1131fd0&&ResearchFileSlot(type,40)==0x634170&&
        TimeCode(0x10fde00)&&TimeCode(0x10fa120)&&TimeCode(0x10ff6c0)&&TimeCode(0x1131fd0)&&TimeCode(0x1139860)&&TimeCode(0xd40290)&&TimeCode(0x1e1640)&&TimeCode(A1194(0x9d91d0),39)&&TimeCode(0x1906e0,7);
}
bool WarTakeStateType(uintptr_t& type) {
    uintptr_t db=0,items=0;unsigned count=0;if(!WarJustifyBindings()||!Ptr(g_base+(AgentVersionNew(g_sha.c_str())?A1194(0x33dd368):0x332ef28),db)||!ResearchObject(db,AgentVersionNew(g_sha.c_str())?A1194(0x29b9ba0):0x293bf20)||!Ptr((void*)(db+0x40),items)||!Read((void*)(db+0x4c),&count,4)||!count||count>512)return false;
    unsigned found=0;for(unsigned i=0;i<count;++i){uintptr_t item=0;if(!Ptr((void*)(items+i*8),item)||!item)return false;if(!ResearchObject(item,AgentVersionNew(g_sha.c_str())?A1194(0x29b9b20):0x293bea0))continue;
        NativeString name={};if(!Read((void*)(item+0x18),&name,sizeof(name))||name.size>4096||name.cap<name.size)return false;if(name.size==10){char text[10];if(!Read(NativeString_Data(&name),text,10))return false;if(!memcmp(text,"take_state",10)){type=item;++found;}}}return found==1;
}
bool WarCountry(const ResearchView& own,unsigned id,uintptr_t& object) {
    TradeRef index=TradeIndexed(id);uintptr_t items=0;unsigned n=0,found=0;int exists=0;
    return id&&id!=own.country&&Read((void*)(own.state+0x31c),&n,4)&&n<=512&&index.index<n&&Ptr((void*)(own.state+0x310),items)&&Ptr((void*)(items+index.index*8),object)&&ResearchObject(object,AgentVersionNew(g_sha.c_str())?A1194(0x2864730):0x27e7360)&&Read((void*)(object+8),&found,4)&&found==id&&Read((void*)(object+0x484),&exists,4)&&exists>0;
}
bool WarTargetStates(const ResearchView& own,unsigned target,std::vector<WarState>& states) {
    uintptr_t country=0,items=0;unsigned count=0;if(!WarCountry(own,target,country)||!Ptr((void*)(country+0x460),items)||!Read((void*)(country+0x46c),&count,4)||count>1024)return false;
    for(unsigned i=0;i<count;++i){WarState row;unsigned owner=0;if(!Ptr((void*)(items+i*8),row.object)||!ResearchObject(row.object,AgentVersionNew(g_sha.c_str())?A1194(0x29b4d58):0x2936cc0)||!Read((void*)(row.object+0x58),&row.id,4)||!row.id||row.id>100000||!Read((void*)(row.object+0xc8),&owner,4)||owner!=target)return false;
        uintptr_t text=(uintptr_t)((void* (__fastcall*)(void*))(g_base+(AgentVersionNew(g_sha.c_str())?A1194(0xa23f00):A1194(0x9d91d0))))((void*)row.object);NativeString name={};if(!Read((void*)text,&name,sizeof(name))||name.size>4096||name.cap<name.size)return false;row.name.resize(name.size);if(name.size&&!Read(NativeString_Data(&name),row.name.data(),name.size))return false;states.push_back(row);
    }return true;
}
bool WarIsJustifying(const ResearchView& own,unsigned target,bool& active) {
    uintptr_t status=0;if(!Ptr((void*)(own.owner+0xf88),status)||!ResearchObject(status,AgentVersionNew(g_sha.c_str())?A1194(0x29de5e8):0x2961ce8))return false;
    active=((unsigned char (__fastcall*)(void*,const unsigned*))(g_base+(AgentVersionNew(g_sha.c_str())?A1194(0xda4a10):0xd40290)))((void*)status,&target)!=0;return true;
}
bool WarStateInput(unsigned target,unsigned own,unsigned state){return target>0&&target<=32767&&target!=own&&state>0&&state<=100000;}
bool WarQuoteMatches(uint64_t expectedWorld,uint64_t world,unsigned expectedTarget,unsigned target,int expectedRaw,int raw){return world&&expectedWorld==world&&expectedTarget==target&&expectedRaw==raw;}
void* WarAction(const ResearchView& own,unsigned target,unsigned state,uintptr_t type,unsigned char sendMode=1) {
    if(sendMode>1)return nullptr;
    void* action=((void* (__fastcall*)(size_t))(g_base+(AgentVersionNew(g_sha.c_str())?A1194(0x222f050):0x21c9af0)))(0x98);if(!action)return nullptr;
    ((void* (__fastcall*)(void*))(g_base+(AgentVersionNew(g_sha.c_str())?A1194(0x1181220):0x10fa120)))(action);
    if(!ResearchObject((uintptr_t)action,AgentVersionNew(g_sha.c_str())?A1194(0x2a079b8):0x298bc60)){ConstructionRelease(action);return nullptr;}
    BYTE* p=(BYTE*)action;const unsigned modeOffset=AgentVersionNew(g_sha.c_str())?0x72:0x71;unsigned key=0;unsigned char force=1,send=0;

    if(!Read(p+8,&key,4)||key!=0x341b||!Read(p+0x70,&force,1)||force||!Read(p+modeOffset,&send,1)||send!=1){ConstructionRelease(action);return nullptr;}
    *(unsigned*)(p+0x14)=own.country;*(unsigned*)(p+0x18)=own.country;*(unsigned*)(p+0x1c)=target;*(unsigned*)(p+0x20)=target;*(uintptr_t*)(p+0x90)=type;
    ((void* (__fastcall*)(void*,unsigned,const unsigned*,unsigned))(g_base+(AgentVersionNew(g_sha.c_str())?A1194(0x1f7640):0x1e1640)))(p+0x78,0,&state,1);
    p[modeOffset]=sendMode;
    uintptr_t data=0;unsigned n=0,found=0;if(!Ptr(p+0x78,data)||!Read(p+0x84,&n,4)||n!=1||!Read((void*)data,&found,4)||found!=state){ConstructionRelease(action);return nullptr;}return action;
}
void* WarWrap(void* action) {void* command=nullptr;((void* (__fastcall*)(void**,void**))(g_base+(AgentVersionNew(g_sha.c_str())?A1194(0x11891a0):0x1102da0)))(&command,&action);action=nullptr;if(!command||!ResearchObject((uintptr_t)command,AgentVersionNew(g_sha.c_str())?A1194(0x2a073c8):A1194(0x298b708))){ConstructionRelease(command);return nullptr;}return command;}
bool WarProbe(const ResearchView& own,unsigned target,unsigned state,uintptr_t type,long long& cost,bool& allowed,std::string* reason) {
    void* action=WarAction(own,target,state,type);if(!action)return false;BYTE* p=(BYTE*)action;cost=-1;
    ((void* (__fastcall*)(long long*,const unsigned*,const unsigned*,void*,void*))(g_base+(AgentVersionNew(g_sha.c_str())?A1194(0x1186810):0x10ff6c0)))(&cost,(unsigned*)(p+0x18),(unsigned*)(p+0x20),p+0x78,(void*)type);
    if(cost<0||cost>1000000000000ll){ConstructionRelease(action);return false;}
    if(reason&&!AgentVersionNew(g_sha.c_str())){NativeString text={};text.cap=15;((unsigned char (__fastcall*)(void*,NativeString*,void*))(g_base+0x1131fd0))(action,&text,nullptr);if(!NativeTextConsume(text,*reason)){ConstructionRelease(action);return false;}}
    void* command=WarWrap(action);if(!command)return false;allowed=((unsigned char (__fastcall*)(void*,void*))(g_base+(AgentVersionNew(g_sha.c_str())?A1194(0x11c2420):A1194(0x1138e10))))(command,nullptr)!=0;ConstructionRelease(command);return true;
}
bool WarJustificationOptions(const char* path,unsigned target) {
    g_warQuoteWorld=0;g_warQuotes.clear();ResearchView own;std::vector<WarState> states;uintptr_t type=0,ppStatus=0;long long pp=0;unsigned char bypass=1;
    if(!WarTakeStateType(type))return false;
    if(!ResearchCurrent(own))return false;
    if(!Read(g_base+(AgentVersionNew(g_sha.c_str())?A1194(0x33dda87):0x332f617),&bypass,1)||bypass)return false;
    if(!WarTargetStates(own,target,states))return false;
    if(!Ptr((void*)(own.owner+0xf90),ppStatus)||!ResearchObject(ppStatus,AgentVersionNew(g_sha.c_str())?A1194(0x29ccb08):0x294fda8)||!Read((void*)(ppStatus+0xe0),&pp,8))return false;
    bool active=false;if(!WarIsJustifying(own,target,active))return false;FILE* file=nullptr;if(fopen_s(&file,path,"wb")||!file)return false;
    fprintf(file,"{\"available\":true,\"complete\":true,\"target_country_id\":%u,\"goal_type\":\"take_state\",\"scope\":\"single_public_target_owned_state_normal_justification\",\"political_power_raw\":\"%lld\",\"already_justifying\":%s,\"duration_available\":false,\"existing_finished_goals_available\":false,\"options\":[",target,pp,active?"true":"false");bool ok=true;
    for(size_t i=0;i<states.size();++i){const auto& state=states[i];long long cost=0;bool allowed=false;std::string reason;if(!WarProbe(own,target,state.id,type,cost,allowed,&reason)){ok=false;break;}g_warQuotes[state.id]=std::make_pair(cost,allowed&&!active);
        fprintf(file,"%s{\"state_id\":%u,\"state_name\":",i?",":"",state.id);ResearchJsonString(file,state.name);fprintf(file,",\"initial_political_power_cost_raw\":\"%lld\",\"fixed_scale\":100000,\"can_start\":%s,\"native_reason\":",cost,allowed&&!active?"true":"false");if(AgentVersionNew(g_sha.c_str()))fprintf(file,"null,\"native_reason_available\":false");else ResearchJsonString(file,reason);fprintf(file,"}");}
    fprintf(file,"]}");if(fclose(file))ok=false;if(ok){g_warQuoteTarget=target;g_warQuoteWorld=MilitaryWorld();if(!Read((void*)(own.state+NativeAdapter_Field(NFL_GD_RAW)),&g_warQuoteRaw,4))ok=false;}return ok;
}
int WarJustifyState(unsigned target,unsigned state) {
    ResearchView own;std::vector<WarState> states;uintptr_t type=0;unsigned char bypass=1;bool active=false;
    if(!NativeAdapter_TimeCanControl()||!WarTakeStateType(type)||!ResearchCurrent(own)||!WarStateInput(target,own.country,state)||!Read(g_base+(AgentVersionNew(g_sha.c_str())?A1194(0x33dda87):0x332f617),&bypass,1)||bypass||!WarTargetStates(own,target,states)||!std::any_of(states.begin(),states.end(),[&](const WarState& x){return x.id==state;})||!WarIsJustifying(own,target,active)||active)return 0;
    int raw=0;auto quote=g_warQuotes.find(state);if(!Read((void*)(own.state+NativeAdapter_Field(NFL_GD_RAW)),&raw,4)||!WarQuoteMatches(g_warQuoteWorld,MilitaryWorld(),g_warQuoteTarget,target,g_warQuoteRaw,raw)||quote==g_warQuotes.end()||!quote->second.second)return 0;
    long long cost=0;bool allowed=false;if(!WarProbe(own,target,state,type,cost,allowed,nullptr)||!allowed||cost!=quote->second.first)return 0;
    void* action=WarAction(own,target,state,type);if(!action)return 0;void* command=WarWrap(action);if(!command)return 0;g_warSentTarget=target;return ExerciseSubmit(command,AgentVersionNew(g_sha.c_str())?A1194(0x2a073c8):A1194(0x298b708),AgentVersionNew(g_sha.c_str())?A1194(0x11c2420):A1194(0x1138e10));
}
int WarJustificationStarted(unsigned target) {ResearchView own;bool active=false;return target==g_warSentTarget&&WarJustifyBindings()&&ResearchCurrent(own)&&WarIsJustifying(own,target,active)?(active?1:0):-1;}
void WargoalObservationJson(FILE*);
bool WarCancelBindings();
bool WargoalObservationSignature(uint64_t&);
void WarJustificationCatalog(FILE* file){fprintf(file,"{\"available\":%s,\"scope\":\"normal_take_state_single_target_owned_state_only\",\"cancel_implemented\":%s",WarJustifyBindings()?"true":"false",WarCancelBindings()?"true":"false");WargoalObservationJson(file);fprintf(file,"}");}
bool WarJustificationSignature(uint64_t& hash) {
    ResearchView own;uintptr_t status=0,items=0;unsigned count=0;if(!WarJustifyBindings()||!ResearchCurrent(own)||!Ptr((void*)(own.owner+0xf88),status)||!ResearchObject(status,AgentVersionNew(g_sha.c_str())?A1194(0x29de5e8):0x2961ce8)||!Ptr((void*)(status+0xe0),items)||!Read((void*)(status+0xec),&count,4)||count>512)return false;
    hash=(hash^count)*1099511628211ull;for(unsigned i=0;i<count;++i){unsigned target=0;if(!Read((void*)(items+i*4),&target,4)||!target||target>32767)return false;hash=(hash^target)*1099511628211ull;}return WargoalObservationSignature(hash);
}

#include "wargoal_observation_binding.inc"

#include "wargoal_cancel_binding.inc"

#include "declaration_binding.inc"

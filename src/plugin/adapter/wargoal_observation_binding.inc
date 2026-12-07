struct WargoalActivityRow {uintptr_t object=0;unsigned index=0,target=0;long long required=0,rate=0,done=0,progress=0;int remaining=0;std::string type;std::vector<unsigned> states;};
struct WargoalFinishedRow {uintptr_t object=0;unsigned index=0,source=0,target=0,typeId=0;std::string type;std::vector<unsigned> states;};
struct WargoalOwnView {ResearchView own;std::vector<WargoalActivityRow> active;std::vector<WargoalFinishedRow> finished;};
bool WargoalObservationBindings() {
    DWORD type=0;return WarJustifyBindings()&&ResearchType(type,".?AVCTimedWargoalActivity@@")&&type==0x2944ab0&&ResearchFileSlot(type,15)==0xada4e0&&
        ResearchType(type,".?AVCDiplomacyStatus@@")&&type==0x2961ce8&&ResearchType(type,".?AVCPoliticalStatus@@")&&type==0x294fda8&&
        ResearchType(type,".?AVCWarGoal@@")&&type==0x29e0058&&FrontlineCode(0xad7390)&&FrontlineCode(0xad9ed0)&&FrontlineCode(0xad80c0)&&FrontlineCode(0xad7c40)&&
        FrontlineCode(0x1106980)&&FrontlineCode(0xba7570)&&FrontlineCode(0xd47400)&&FrontlineCode(0x15ddda0)&&FrontlineCode(0x15dde40)&&FrontlineCode(0x15e0960);
}
bool WargoalTypeName(uintptr_t type,std::string& name) {
    NativeString text={};if(!ResearchObject(type,AgentVersionNew(g_sha.c_str())?A1194(0x29b9b20):0x293bea0)||!Read((void*)(type+0x18),&text,sizeof(text))||!text.size||text.size>4096||text.cap<text.size)return false;
    name.resize(text.size);return Read(NativeString_Data(&text),name.data(),text.size);
}
bool WargoalWorkValid(long long required,long long rate,long long done,long long progress,int remaining) {
    return required>0&&required<=1000000000000ll&&rate>=0&&rate<=1000000000000ll&&done>=0&&done<=1000000000000ll&&progress>=0&&progress<=1000000000ll&&remaining>=0;
}
bool WargoalInputsValid(long long required,long long rate,long long done,int start,int end,int invalid) {
    if(!WargoalWorkValid(required,rate,done,0,0))return false;
    if(rate==0&&end==invalid)return false;
    if(end!=invalid&&(start==invalid||start<0||end<0||(long long)end-start<24))return false;
    return true;
}
// The new-build path exposes owned timed activities only; finished goals remain gated.
bool WargoalNewActiveRead(WargoalOwnView& view) {
    DWORD type=0;uintptr_t political=0,diplomacy=0,items=0;unsigned count=0,capacity=0;
    if(!AgentVersionNew(g_sha.c_str())||!WarJustifyBindings()||!ResearchType(type,".?AVCTimedWargoalActivity@@")||type!=A1194(0x29c1d40)||!ResearchCurrent(view.own)||
       !Ptr((void*)(view.own.owner+0xf90),political)||!ResearchObject(political,A1194(0x29ccb08))||
       !Ptr((void*)(view.own.owner+0xf88),diplomacy)||!ResearchObject(diplomacy,A1194(0x29de5e8))||
       !Ptr((void*)(political+8),items)||!Read((void*)(political+0x14),&count,4)||!Read((void*)(political+0x10),&capacity,4)||count>512||count>capacity||(count&&!items))return false;
    std::set<uintptr_t> seen;std::set<unsigned> targets;
    for(unsigned i=0;i<count;++i){uintptr_t object=0,table=0;if(!Ptr((void*)(items+i*8),object)||!object||!Ptr((void*)object,table))return false;if(table!=(uintptr_t)(g_base+type))continue;
        WargoalActivityRow row;row.object=object;row.index=i+1;uintptr_t goalType=0,states=0,country=0;unsigned actor=0,n=0,cap=0;bool active=false;
        if(!seen.insert(object).second||!Read((void*)(object+0x10),&actor,4)||actor!=view.own.country||
           !Read((void*)(object+0x14),&row.target,4)||!WarCountry(view.own,row.target,country)||!targets.insert(row.target).second||
           !WarIsJustifying(view.own,row.target,active)||!active||!Read((void*)(object+0x18),&row.required,8)||
           !Read((void*)(object+0x20),&row.rate,8)||!Read((void*)(object+0x28),&row.done,8)||
           !WargoalWorkValid(row.required,row.rate,row.done,0,0)||!Ptr((void*)(object+0x80),goalType)||!WargoalTypeName(goalType,row.type)||
           !Ptr((void*)(object+0x68),states)||!Read((void*)(object+0x74),&n,4)||!Read((void*)(object+0x70),&cap,4)||!n||n>1024||n>cap||!states)return false;
        std::set<unsigned> unique;for(unsigned j=0;j<n;++j){unsigned id=0;if(!Read((void*)(states+j*4),&id,4)||!id||id>100000||!unique.insert(id).second)return false;row.states.push_back(id);}
        row.progress=(row.done*100000ll)/row.required;view.active.push_back(std::move(row));
    }
    uintptr_t list=0;unsigned n=0,cap=0;if(!Ptr((void*)(diplomacy+0xe0),list)||!Read((void*)(diplomacy+0xec),&n,4)||
       !Read((void*)(diplomacy+0xe8),&cap,4)||n>512||n>cap||(n&&!list))return false;
    std::set<unsigned> declared;for(unsigned i=0;i<n;++i){unsigned id=0;if(!Read((void*)(list+i*4),&id,4)||!id||id>32767||!declared.insert(id).second)return false;}
    return declared==targets;
}
bool WargoalNewFullRead(WargoalOwnView& view) {
    DWORD goalTable=0,stateTable=0;uintptr_t diplomacy=0,items=0;unsigned count=0,capacity=0;
    if(!WargoalNewActiveRead(view)||!ResearchType(goalTable,".?AVCWarGoal@@")||goalTable!=A1194(0x2a59250)||
       !ResearchType(stateTable,".?AVCState@@")||stateTable!=A1194(0x29b4d58)||
       !Ptr((void*)(view.own.owner+0xf88),diplomacy)||!ResearchObject(diplomacy,A1194(0x29de5e8))||
       !Ptr((void*)(diplomacy+0x68),items)||!Read((void*)(diplomacy+0x74),&count,4)||
       !Read((void*)(diplomacy+0x70),&capacity,4)||count>1024||count>capacity||(count&&!items))return false;
    std::set<uintptr_t> seen;
    for(unsigned i=0;i<count;++i){WargoalFinishedRow row;uintptr_t type=0,states=0;unsigned n=0,cap=0,expected=0;
        if(!Ptr((void*)(items+i*8),row.object)||!ResearchObject(row.object,goalTable)||!seen.insert(row.object).second||
           !Read((void*)(row.object+0x38),&row.source,4)||row.source!=view.own.country||
           !Read((void*)(row.object+0x3c),&row.target,4)||!row.target||row.target>32767||row.target==view.own.country||
           !Ptr((void*)(row.object+0x40),type)||!WargoalTypeName(type,row.type)||!Read((void*)(row.object+0x30),&row.typeId,4)||
           !Read((void*)(type+8),&expected,4)||row.typeId!=expected||!Ptr((void*)(row.object+0x48),states)||
           !Read((void*)(row.object+0x54),&n,4)||!Read((void*)(row.object+0x50),&cap,4)||n>1024||n>cap||(n&&!states))return false;
        row.index=i+1;std::set<unsigned> unique;for(unsigned j=0;j<n;++j){uintptr_t state=0;unsigned id=0;
            if(!Ptr((void*)(states+j*8),state)||!ResearchObject(state,stateTable)||!Read((void*)(state+0x58),&id,4)||!id||id>100000||!unique.insert(id).second)return false;row.states.push_back(id);}
        view.finished.push_back(std::move(row));
    }return true;
}
void WargoalNewActiveJson(FILE* file){
    WargoalOwnView view;bool ok=WargoalNewFullRead(view);
    fprintf(file,",\"finished_goals_observed\":%s,\"progress_observation\":{\"available\":%s,\"catalog_version\":1,\"scope\":\"own_timed_wargoal_activities_and_finished_instances\",\"fixed_scale\":100000,\"declaration_eligibility_available\":false,\"remaining_days_scope\":\"estimate_at_current_rate_not_native_promise\",\"active\":[",ok?"true":"false",ok?"true":"false");
    for(size_t i=0;i<view.active.size()&&ok;++i){const auto& x=view.active[i];fprintf(file,"%s{\"activity_index\":%u,\"target_country_id\":%u,\"goal_type\":",i?",":"",x.index,x.target);ResearchJsonString(file,x.type);
        fprintf(file,",\"required_work_raw\":\"%lld\",\"daily_rate_raw\":\"%lld\",\"completed_work_raw\":\"%lld\",\"progress_raw\":%lld,\"estimated_remaining_days\":",x.required,x.rate,x.done,x.progress);
        if(!x.rate)fprintf(file,"null");else fprintf(file,"%lld",x.done>=x.required?0ll:(x.required-x.done+x.rate-1)/x.rate);fprintf(file,",\"states\":[");
        for(size_t j=0;j<x.states.size();++j)fprintf(file,"%s%u",j?",":"",x.states[j]);fprintf(file,"]}");}
    fprintf(file,"],\"finished_instances\":[");for(size_t i=0;i<view.finished.size()&&ok;++i){const auto& x=view.finished[i];
        fprintf(file,"%s{\"own_list_index\":%u,\"target_country_id\":%u,\"goal_type\":",i?",":"",x.index,x.target);ResearchJsonString(file,x.type);fprintf(file,",\"can_declare_war\":null,\"states\":[");
        for(size_t j=0;j<x.states.size();++j)fprintf(file,"%s%u",j?",":"",x.states[j]);fprintf(file,"]}");}fprintf(file,"]}");
}
bool WargoalOwnRead(WargoalOwnView& view,bool approved=false) {
    if(AgentVersionNew(g_sha.c_str()))return WargoalNewFullRead(view);
    uintptr_t political=0,diplomacy=0,items=0;unsigned count=0,capacity=0;
    if((!approved&&!WargoalObservationBindings())||!ResearchCurrent(view.own)||!Ptr((void*)(view.own.owner+0xf90),political)||!ResearchObject(political,0x294fda8)||
       !Ptr((void*)(view.own.owner+0xf88),diplomacy)||!ResearchObject(diplomacy,0x2961ce8)||!Ptr((void*)(political+8),items)||!Read((void*)(political+0x14),&count,4)||!Read((void*)(political+0x10),&capacity,4)||count>512||count>capacity)return false;
    std::set<uintptr_t> seen;std::set<unsigned> observedTargets;
    for(unsigned i=0;i<count;++i) {
        uintptr_t object=0,table=0;if(!Ptr((void*)(items+i*8),object)||!object||!Ptr((void*)object,table))return false;
        if(table!=(uintptr_t)(g_base+0x2944ab0))continue;WargoalActivityRow row;row.object=object;row.index=i+1;unsigned actor=0,n=0;int start=0,end=0,invalid=0;uintptr_t states=0,type=0,targetCountry=0;
        if(!seen.insert(object).second||!Read((void*)(object+0x10),&actor,4)||actor!=view.own.country||!Read((void*)(object+0x14),&row.target,4)||!WarCountry(view.own,row.target,targetCountry)||
           !Read((void*)(object+0x18),&row.required,8)||!Read((void*)(object+0x20),&row.rate,8)||!Read((void*)(object+0x28),&row.done,8)||!Read((void*)(object+0x38),&start,4)||!Read((void*)(object+0x50),&end,4)||!Read(g_base+0x3086b08,&invalid,4)||!WargoalInputsValid(row.required,row.rate,row.done,start,end,invalid)||
           !Ptr((void*)(object+0x80),type)||!WargoalTypeName(type,row.type)||!Ptr((void*)(object+0x68),states)||!Read((void*)(object+0x74),&n,4)||!Read((void*)(object+0x70),&capacity,4)||!n||n>1024||n>capacity)return false;
        row.progress=-1;((void* (__fastcall*)(void*,long long*))(g_base+0xad9ed0))((void*)object,&row.progress);
        row.remaining=((int (__fastcall*)(void*))(g_base+0xad80c0))((void*)object);
        if(!WargoalWorkValid(row.required,row.rate,row.done,row.progress,row.remaining))return false;
        std::set<unsigned> unique;for(unsigned j=0;j<n;++j){unsigned id=0;if(!Read((void*)(states+j*4),&id,4)||!id||id>100000||!unique.insert(id).second)return false;row.states.push_back(id);}
        observedTargets.insert(row.target);view.active.push_back(std::move(row));
    }
    uintptr_t targets=0;unsigned n=0;if(!Ptr((void*)(diplomacy+0xe0),targets)||!Read((void*)(diplomacy+0xec),&n,4)||!Read((void*)(diplomacy+0xe8),&capacity,4)||n>512||n>capacity)return false;std::set<unsigned> declaredTargets;
    for(unsigned i=0;i<n;++i){unsigned target=0;if(!Read((void*)(targets+i*4),&target,4)||!target||target>32767)return false;declaredTargets.insert(target);}if(declaredTargets!=observedTargets)return false;
    if(!Ptr((void*)(diplomacy+0x68),items)||!Read((void*)(diplomacy+0x74),&count,4)||!Read((void*)(diplomacy+0x70),&capacity,4)||count>1024||count>capacity)return false;seen.clear();
    for(unsigned i=0;i<count;++i) {
        WargoalFinishedRow row;uintptr_t type=0,states=0;unsigned n=0,expected=0;
        if(!Ptr((void*)(items+i*8),row.object)||!ResearchObject(row.object,0x29e0058)||!seen.insert(row.object).second||!Read((void*)(row.object+0x38),&row.source,4)||row.source!=view.own.country||
           !Read((void*)(row.object+0x3c),&row.target,4)||!row.target||row.target>32767||row.target==view.own.country||!Ptr((void*)(row.object+0x40),type)||!WargoalTypeName(type,row.type)||
           !Read((void*)(row.object+0x30),&row.typeId,4)||!Read((void*)(type+8),&expected,4)||row.typeId!=expected||!Ptr((void*)(row.object+0x48),states)||!Read((void*)(row.object+0x54),&n,4)||!Read((void*)(row.object+0x50),&capacity,4)||n>1024||n>capacity)return false;
        row.index=i+1;for(unsigned j=0;j<n;++j){uintptr_t state=0;unsigned id=0;if(!Ptr((void*)(states+j*8),state)||!ResearchObject(state,0x2936cc0)||!Read((void*)(state+0x58),&id,4)||!id||id>100000)return false;row.states.push_back(id);}view.finished.push_back(std::move(row));
    }return true;
}
void WargoalObservationJson(FILE* file) {
    if(AgentVersionNew(g_sha.c_str())){WargoalNewActiveJson(file);return;}
    WargoalOwnView view;bool ok=WargoalOwnRead(view);
    fprintf(file,",\"finished_goals_observed\":%s,\"progress_observation\":{\"available\":%s,\"catalog_version\":1,\"scope\":\"own_timed_wargoal_activities_and_raw_own_finished_instances\",\"fixed_scale\":100000,\"native_remaining_days_is_estimate\":true,\"declaration_eligibility_available\":false,\"active\":[",ok?"true":"false",ok?"true":"false");
    for(size_t i=0;i<view.active.size()&&ok;++i){auto& x=view.active[i];fprintf(file,"%s{\"activity_index\":%u,\"target_country_id\":%u,\"goal_type\":",i?",":"",x.index,x.target);ResearchJsonString(file,x.type);
        fprintf(file,",\"required_work_raw\":\"%lld\",\"daily_rate_raw\":\"%lld\",\"completed_work_raw\":\"%lld\",\"progress_raw\":%lld,\"completion_threshold_reached\":%s,\"native_remaining_days\":",x.required,x.rate,x.done,x.progress,x.progress>=100000?"true":"false");
        if(x.remaining==INT_MAX)fprintf(file,"null");else fprintf(file,"%d",x.remaining);fprintf(file,",\"states\":[");for(size_t j=0;j<x.states.size();++j)fprintf(file,"%s%u",j?",":"",x.states[j]);fprintf(file,"]}");}
    fprintf(file,"],\"finished_instances\":[");for(size_t i=0;i<view.finished.size()&&ok;++i){auto& x=view.finished[i];fprintf(file,"%s{\"own_list_index\":%u,\"target_country_id\":%u,\"goal_type\":",i?",":"",x.index,x.target);ResearchJsonString(file,x.type);fprintf(file,",\"can_declare_war\":null,\"states\":[");for(size_t j=0;j<x.states.size();++j)fprintf(file,"%s%u",j?",":"",x.states[j]);fprintf(file,"]}");}fprintf(file,"]}");
}
bool WargoalObservationSignature(uint64_t& hash) {
    if(AgentVersionNew(g_sha.c_str())) {WargoalOwnView view;if(!WargoalNewFullRead(view)){hash=(hash^0x57475230ull)*1099511628211ull;return true;}
        hash=(hash^0x57474e31ull)*1099511628211ull;for(const auto& x:view.active){hash=(hash^x.object^x.index^x.target^(uint64_t)x.required^(uint64_t)x.rate^(uint64_t)x.done)*1099511628211ull;for(unsigned id:x.states)hash=(hash^id)*1099511628211ull;}
        hash=(hash^view.finished.size())*1099511628211ull;for(const auto& x:view.finished){hash=(hash^x.object^x.index^x.source^x.target^x.typeId)*1099511628211ull;for(unsigned id:x.states)hash=(hash^id)*1099511628211ull;}return true;}
    if(!WargoalObservationBindings()){hash=(hash^0x57474230ull)*1099511628211ull;return true;}WargoalOwnView view;if(!WargoalOwnRead(view,true)){hash=(hash^0x57475230ull)*1099511628211ull;return true;}hash=(hash^0x57474f31ull)*1099511628211ull;
    for(const auto& x:view.active){hash=(hash^x.object^x.index^x.target^(uint64_t)x.required^(uint64_t)x.rate^(uint64_t)x.done^(uint64_t)x.progress^(uint64_t)x.remaining)*1099511628211ull;for(unsigned s:x.states)hash=(hash^s)*1099511628211ull;}
    hash=(hash^view.finished.size())*1099511628211ull;for(const auto& x:view.finished){hash=(hash^x.object^x.index^x.target^x.typeId)*1099511628211ull;for(unsigned s:x.states)hash=(hash^s)*1099511628211ull;}return true;
}

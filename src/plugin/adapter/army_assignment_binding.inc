struct ArmyTarget {uint64_t id=0,leader=0;uintptr_t object=0;unsigned members=0,orders=0;bool eligible=false,flat=false,training=false,until=false;std::vector<uint64_t> units;};
bool ArmyReceiveInput(bool flat,bool training,bool until);
bool ArmyAssignBindings() {
    if(AgentVersionNew(g_sha.c_str())) {
        DWORD type=0,executeBytes=NativeFunctionBytes(A1194(0x18d4220),16384);
        return executeBytes && ExerciseBindings() && ResearchType(type,".?AVCOrderAssignCommand@@") && type==A1194(0x2a84ce0) &&
            ResearchFileSlot(type,9)==A1194(0x18de970) && ResearchFileSlot(type,10)==A1194(0x18d4220) &&
            TimeCode(A1194(0x18cfd10)) && TimeCode(A1194(0x18c75f0)) && TimeCode(A1194(0x18de970)) && TimeCode(A1194(0x18d4220),executeBytes);
    }
    DWORD type=0,executeBytes=NativeFunctionBytes(0x1844530,16384);return executeBytes && ExerciseBindings() && ResearchType(type,".?AVCOrderAssignCommand@@") && type==0x2a0b200 &&
        ResearchFileSlot(type,9)==0x184d810 && ResearchFileSlot(type,10)==0x1844530 &&
        TimeCode(0x1840040) && TimeCode(0x1837a50) && TimeCode(0x184d810) && TimeCode(0x1844530,executeBytes);
}
bool ArmyOwnMembers(const MilitaryView& view,std::map<uintptr_t,uint64_t>& out) {
    std::set<uint64_t> allowed;for(const auto& x:view.units)allowed.insert(x.id);
    uintptr_t items=0;unsigned count=0;if(!Ptr((void*)(view.own.owner+0x290),items)||!Read((void*)(view.own.owner+0x29c),&count,4)||count>4096)return false;
    for(unsigned i=0;i<count;++i){uintptr_t unit=0;uint64_t id=0;unsigned owner=0,controller=0;if(!Ptr((void*)(items+i*8),unit)||!ResearchObject(unit,ExerciseRva(0x295a2b0,0x29d6d98))||!Read((void*)(unit+0x18),&id,8))return false;
        if(!allowed.count(id))continue;if(!Read((void*)(unit+0x1d8),&owner,4)||!Read((void*)(unit+0x1e0),&controller,4)||owner!=view.own.country||controller!=owner||!out.emplace(unit+0xb8,id).second)return false;}
    return out.size()==view.units.size();
}
bool ArmyTargetRead(const MilitaryView& view,uintptr_t group,ArmyTarget& out,const std::map<uintptr_t,uint64_t>* known=nullptr) {
    std::map<uintptr_t,uint64_t> local;if(!known){if(!ArmyOwnMembers(view,local))return false;known=&local;}
    uintptr_t members=0;unsigned country=0;unsigned char training=0,until=0,propagates=0;
    if(!ResearchObject(group,ExerciseRva(0x29522b0,0x29cedc0))||!Read((void*)(group+8),&out.id,8)||!out.id||!Read((void*)(group+0x3c),&country,4)||country!=view.own.country||
       !Read((void*)(group+0x5c),&out.members,4)||!out.members||out.members>4096||!Ptr((void*)(group+0x50),members)||
       !Read((void*)(group+0xa4),&out.orders,4)||out.orders>4096||!Read((void*)(group+0x19d),&training,1)||training>1||!Read((void*)(group+0x1a0),&until,1)||until>1)return false;
    if(!Read((void*)(group+0x39),&propagates,1)||propagates>1)return false;
    uintptr_t leader=0;unsigned leaderCountry=0;if(!Ptr((void*)(group+0x88),leader))return false;
    if(leader&&(!ResearchObject(leader,ExerciseRva(0x2955ca8,0x29d2648))||!Read((void*)(leader+0x120),&leaderCountry,4)||leaderCountry!=view.own.country||!Read((void*)(leader+8),&out.leader,8)||!out.leader))return false;
    out.object=group;std::set<uint64_t> unique;bool flat=true;
    for(unsigned i=0;i<out.members;++i){uintptr_t member=0,reverse=0;if(!Ptr((void*)(members+i*8),member))return false;auto found=known->find(member);
        if(found==known->end()){flat=false;continue;}if(!Ptr((void*)(member+8),reverse)||reverse!=group||!unique.insert(found->second).second)return false;out.units.push_back(found->second);}
    out.flat=flat&&!propagates;out.training=training!=0;out.until=until!=0;out.eligible=out.flat&&!training&&!until&&!out.orders;return true;
}
bool ArmyTargets(const MilitaryView& view,std::vector<ArmyTarget>& out) {
    if(!ArmyAssignBindings())return false;std::map<uint64_t,ArmyTarget> rows;std::map<uintptr_t,uint64_t> members;if(!ArmyOwnMembers(view,members))return false;
    for(const auto& row:members){uintptr_t group=0;uint64_t id=0;if(!Ptr((void*)(row.first+8),group))return false;if(!group)continue;
        if(!Read((void*)(group+8),&id,8)||!id)return false;if(rows.count(id)){if(rows[id].object!=group)return false;continue;}
        ArmyTarget target;if(!ArmyTargetRead(view,group,target,&members))return false;rows.emplace(id,std::move(target));}
    if(rows.size()>4096)return false;for(auto& row:rows)out.push_back(std::move(row.second));return true;
}
bool ArmyTrainingAllowed(const MilitaryView&,const ArmyTarget&,unsigned);
bool ArmyLeaderBindings();
bool FrontlineBindings();
bool PlanBindings();
bool OffensiveBindings();
bool PlanAssignBindings();
bool OffensiveDeleteBindings();
void OffensiveArmyJson(FILE*,const MilitaryView&,const ArmyTarget&);
void FrontlineArmyJson(FILE*,const MilitaryView&,const ArmyTarget&);
bool ArmyOrgBindingsReady();
bool MilitaryExtraBindingsReady();
bool LeaderRecruitBindingsReady();
bool ArmyGroupIdsRead(const MilitaryView&,std::vector<uint64_t>&);
void ArmyParentGroupJson(FILE*,uintptr_t,const std::vector<uint64_t>&);
void ArmyGroupsJson(FILE*,const MilitaryView&,const std::vector<ArmyTarget>&);
bool ArmyGroupsSignature(const MilitaryView&,uint64_t&);
static bool InvasionParadrop1201Ready();
static void InvasionCapacitiesJson(FILE*,const MilitaryView&);
static bool Ability1201Ready();
static bool CancelTraining1201Ready();
static bool TemplateDuplicate1201Ready();
static bool LeaderTrait1201Ready();
void ArmyAssignmentCatalog(FILE* file,const MilitaryView& view) {
    std::vector<ArmyTarget> rows;bool ok=ArmyTargets(view,rows);std::vector<uint64_t> groupIds;if(ok)ArmyGroupIdsRead(view,groupIds);
    std::string methods;if(ok){methods="\"military.army_assign\",\"military.army_training\"";if(ArmyLeaderBindings())methods+=",\"military.army_leader_options\",\"military.army_leader_assign\"";if(ArmyOrgBindingsReady())methods+=",\"military.army_create_all\",\"military.army_split_half\",\"military.leader_promote\",\"military.army_group_create\",\"military.army_group_assign\",\"military.army_group_leader_assign\"";if(MilitaryExtraBindingsReady())methods+=",\"military.unit_disband\",\"military.unit_change_template\",\"military.fallback_create\",\"military.area_defense_create\"";if(InvasionParadrop1201Ready())methods+=",\"military.naval_invasion_create\",\"military.paradrop_create\"";if(Ability1201Ready())methods+=",\"military.activate_ability\"";if(CancelTraining1201Ready())methods+=",\"military.cancel_training\"";if(TemplateDuplicate1201Ready())methods+=",\"military.template_duplicate\"";if(LeaderTrait1201Ready())methods+=",\"military.leader_learn_trait\"";if(LeaderRecruitBindingsReady())methods+=",\"military.leader_recruit\"";if(OffensiveDeleteBindings())methods+=",\"military.offensive_delete\"";if(PlanAssignBindings())methods+=",\"military.plan_assign\"";if(OffensiveBindings())methods+=",\"military.offensive_options\",\"military.offensive_create\",\"military.offensive_create_selected\"";if(PlanBindings())methods+=",\"military.plan_enable\",\"military.plan_disable\"";if(FrontlineBindings())methods+=",\"military.frontline_options\",\"military.frontline_create\",\"military.frontline_delete\"";}
    fprintf(file,",\"armies\":{\"available\":%s,\"catalog_complete\":%s,\"capability_catalog_version\":1,\"scope\":\"own_division_referenced_armies_action_specific_scope\",\"empty_armies_included\":false,\"names_available\":false,\"supported_actions\":[%s],\"targets\":[",ok?"true":"false",ok?"true":"false",methods.c_str());
    for(size_t i=0;i<rows.size()&&ok;++i){auto& x=rows[i];fprintf(file,"%s{\"index\":%u,\"id\":\"%016llx\",\"member_count\":%u,\"orders_count\":%u,\"eligible\":%s,\"can_receive_unit\":%s,\"members\":[",i?",":"",(unsigned)i+1,x.id,x.members,x.orders,x.eligible?"true":"false",ArmyReceiveInput(x.flat,x.training,x.until)?"true":"false");for(size_t j=0;j<x.units.size();++j)fprintf(file,"%s\"%016llx\"",j?",":"",x.units[j]);fprintf(file,"],\"leader_ref\":\"%016llx\",\"training\":{\"enabled\":%s,\"until_trained\":%s,\"all_members_owned_flat\":%s,\"can_request_start\":%s,\"can_request_stop\":%s}",x.leader,x.training?"true":"false",x.until?"true":"false",x.flat?"true":"false",ArmyTrainingAllowed(view,x,1)?"true":"false",ArmyTrainingAllowed(view,x,0)?"true":"false");ArmyParentGroupJson(file,x.object,groupIds);FrontlineArmyJson(file,view,x);OffensiveArmyJson(file,view,x);fprintf(file,"}");}fprintf(file,"]}");
    if(ok)ArmyGroupsJson(file,view,rows);
    InvasionCapacitiesJson(file,view);
}
bool ArmyAssignmentSignature(const MilitaryView& view,uint64_t& hash) {
    std::vector<ArmyTarget> rows;if(!ArmyTargets(view,rows))return false;
    for(const auto& x:rows){hash=(hash^x.id^x.leader^x.members^x.orders^(x.eligible?1ull:0ull)^(x.training?2ull:0ull)^(x.until?4ull:0ull)^(x.flat?8ull:0ull))*1099511628211ull;for(uint64_t id:x.units)hash=(hash^id)*1099511628211ull;}
    return ArmyGroupsSignature(view,hash);
}
bool ArmyAssignInput(bool stationary,bool sameArmy,bool targetEligible){return stationary&&!sameArmy&&targetEligible;}
// Normal assignment may join an existing plan; leadership/training keep their own gates.
bool ArmyReceiveInput(bool flat,bool training,bool until){return flat&&!training&&!until;}
void* ArmyAssignCommand(uint64_t id,const ArmyTarget& target,int orderIndex=-1) {
    if(orderIndex==0||orderIndex < -1)return nullptr;
    void* command=((void* (__fastcall*)())(g_base+ExerciseRva(0x1840040,0x18cfd10)))();if(!command)return nullptr;
    ((void* (__fastcall*)(void*,const uint64_t*,void*,int))(g_base+ExerciseRva(0x1837a50,0x18c75f0)))(command,&id,(void*)target.object,orderIndex);
    uintptr_t refs=0;unsigned count=0;uint64_t found=0,group=0;int order=0;unsigned char mode=1;
    if(!ResearchObject((uintptr_t)command,ExerciseRva(0x2a0b200,0x2a84ce0))||!Ptr((BYTE*)command+0x28,refs)||!Read((BYTE*)command+0x34,&count,4)||count!=1||!Read((void*)refs,&found,8)||found!=id||
       !Read((BYTE*)command+0x40,&group,8)||group!=target.id||!Read((BYTE*)command+0x48,&order,4)||order!=orderIndex||!Read((BYTE*)command+0x4c,&mode,1)||mode){ConstructionRelease(command);return nullptr;}return command;
}
static uint64_t g_assignUnit=0,g_assignArmy=0;
int ArmyAssign(uint64_t id,unsigned targetIndex) {
    MilitaryView view;uintptr_t unit=0;ExerciseView current;std::vector<ArmyTarget> targets;
    if(!ExerciseFind(id,view,unit,current)||!ArmyTargets(view,targets)||!targetIndex||targetIndex>targets.size())return 0;
    auto& target=targets[targetIndex-1];bool stationary=false;for(const auto& row:view.units)if(row.id==id)stationary=!row.destination&&!row.combats&&row.action==1;
    if(!ArmyAssignInput(stationary,current.groupId==target.id,ArmyReceiveInput(target.flat,target.training,target.until))||current.enabled||current.until)return 0;
    if(current.group){ArmyTarget source;if(!ArmyTargetRead(view,current.group,source)||!ArmyReceiveInput(source.flat,source.training,source.until))return 0;}
    void* command=ArmyAssignCommand(id,target);if(!command)return 0;
    g_assignUnit=id;g_assignArmy=target.id;return ExerciseSubmit(command,ExerciseRva(0x2a0b200,0x2a84ce0),ExerciseRva(0x184d810,0x18de970));
}
int ArmyAssigned(uint64_t id) {
    MilitaryView view;uintptr_t unit=0;ExerciseView current;ArmyTarget target;
    if(id!=g_assignUnit||!ExerciseFind(id,view,unit,current))return -1;
    if(current.groupId!=g_assignArmy)return 0;
    return ArmyTargetRead(view,current.group,target)&&std::find(target.units.begin(),target.units.end(),id)!=target.units.end()?1:-1;
}

bool ArmyTrainingInput(unsigned enabled,bool flat,bool active,bool until,unsigned orders,bool stationary) {
    return enabled<=1 && flat && (enabled?(!active&&!until&&!orders&&stationary):(active||until));
}
bool ArmyTrainingAllowed(const MilitaryView& view,const ArmyTarget& target,unsigned enabled) {
    bool stationary=true;for(uint64_t id:target.units){auto row=std::find_if(view.units.begin(),view.units.end(),[&](const MilitaryUnit& x){return x.id==id;});if(row==view.units.end()||row->destination||row->combats||row->action!=1)stationary=false;}
    return ArmyTrainingInput(enabled,target.flat,target.training,target.until,target.orders,stationary);
}
void* ArmyTrainingCommand(const ArmyTarget& target,unsigned enabled) {
    void* command=((void* (__fastcall*)())(g_base+ExerciseRva(0x1840cd0,0x18d09c0)))();if(!command)return nullptr;
    ((void* (__fastcall*)(void*,void*,unsigned char,unsigned char))(g_base+ExerciseRva(0x183b160,0x18caf50)))(command,(void*)target.object,(unsigned char)enabled,0);
    uint64_t group=0;unsigned char active=2,until=2;
    if(!ResearchObject((uintptr_t)command,ExerciseRva(0x2a0cbc8,0x2a865a0))||!Read((BYTE*)command+0x28,&group,8)||group!=target.id||!Read((BYTE*)command+0x30,&active,1)||active!=enabled||!Read((BYTE*)command+0x31,&until,1)||until){ConstructionRelease(command);return nullptr;}return command;
}
static uint64_t g_trainingArmy=0;static unsigned g_trainingEnabled=0;
int ArmyTraining(unsigned index,unsigned enabled) {
    MilitaryView view;std::vector<ArmyTarget> targets;
    if(!NativeAdapter_TimeCanControl()||!MilitaryRead(view)||!ArmyTargets(view,targets)||!index||index>targets.size())return 0;
    const auto& target=targets[index-1];if(!ArmyTrainingAllowed(view,target,enabled))return 0;
    void* command=ArmyTrainingCommand(target,enabled);if(!command)return 0;g_trainingArmy=target.id;g_trainingEnabled=enabled;
    return ExerciseSubmit(command,ExerciseRva(0x2a0cbc8,0x2a865a0),ExerciseRva(0x184ec00,0x18dfff0));
}
int ArmyTrainingSelected(unsigned enabled) {
    MilitaryView view;std::vector<ArmyTarget> targets;if(enabled!=g_trainingEnabled||!MilitaryRead(view)||!ArmyTargets(view,targets))return -1;
    for(const auto& x:targets)if(x.id==g_trainingArmy)return x.training==(enabled!=0)&&!x.until?1:0;return -1;
}

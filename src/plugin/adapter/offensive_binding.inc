struct OffensiveNode {unsigned id=0,kind=0;uintptr_t object=0;unsigned char auxiliary=0,enabled=0,fallback=0;unsigned settingsMask=0;std::vector<unsigned> provinces,children,secondary,targetStates;std::vector<uint64_t> assigned;};
bool OffensiveBindings() {
    DWORD type=0;
    if(AgentVersionNew(g_sha.c_str())) {
        return FrontlineBindings()&&ResearchType(type,".?AVCOrderNewFrontCommand@@")&&type==A1194(0x2a853a0)&&
            ResearchFileSlot(type,9)==A1194(0x18df550)&&ResearchFileSlot(type,10)==A1194(0x18d9070)&&
            FrontlineCode(A1194(0x18d03b0))&&FrontlineCode(A1194(0x18c9840))&&FrontlineCode(A1194(0x18df550))&&FrontlineCode(A1194(0x18d9070))&&
            FrontlineCode(A1194(0x10b8620))&&FrontlineCode(A1194(0x10b8a40))&&FrontlineCode(A1194(0xc41bb0))&&
            FrontlineCode(A1194(0x10bb5a0))&&FrontlineCode(A1194(0xd57d90))&&FrontlineCode(A1194(0xc450a0),28);
    }
    return FrontlineBindings()&&ResearchType(type,".?AVCOrderNewFrontCommand@@")&&type==0x2a0b908&&
        ResearchFileSlot(type,9)==0x184e1f0&&ResearchFileSlot(type,10)==0x1848fe0&&FrontlineCode(0x18406b0)&&FrontlineCode(0x1839a50)&&
        FrontlineCode(0x184e1f0)&&FrontlineCode(0x1848fe0)&&FrontlineCode(0x10293b0)&&FrontlineCode(0x102aed0)&&FrontlineCode(0xbec340);
}
bool OffensiveRead(const MilitaryView& view,const ArmyTarget& army,std::vector<OffensiveNode>& out) {
    if(!OffensiveBindings()||!army.flat)return false;std::map<uintptr_t,uint64_t> ownMembers;if(!ArmyOwnMembers(view,ownMembers))return false;std::set<uint64_t> armyMembers(army.units.begin(),army.units.end());std::vector<uintptr_t> pending;std::set<uintptr_t> seen;std::set<unsigned> ids;
    for(unsigned offset:{0x98u,0xb0u}){uintptr_t data=0;unsigned count=0;if(!Ptr((void*)(army.object+offset),data)||!Read((void*)(army.object+offset+12),&count,4)||count>512)return false;
        for(unsigned i=0;i<count;++i){uintptr_t item=0;if(!Ptr((void*)(data+i*8),item)||!item)return false;pending.push_back(item);}}
    for(size_t at=0;at<pending.size();++at){uintptr_t object=pending[at];if(!seen.insert(object).second)continue;if(seen.size()>512||pending.size()>8192)return false;OffensiveNode row;row.object=object;uintptr_t owner=0,provinces=0;unsigned count=0;
        if(!ResearchObject(object,ExerciseRva(0x2986718,0x2a026e8))||!Ptr((void*)(object+0x38),owner)||owner!=army.object||!Read((void*)(object+0x244),&row.id,4)||!row.id||!ids.insert(row.id).second||
           !Read((void*)(object+0x30),&row.kind,4)||row.kind>16||!Read((void*)(object+0x299),&row.auxiliary,1)||row.auxiliary>1||!Read((void*)(object+0x298),&row.fallback,1)||row.fallback>1||!Read((void*)(object+0x248),&row.enabled,1)||row.enabled>1||
           !Ptr((void*)(object+0x70),provinces)||!Read((void*)(object+0x7c),&count,4)||count>4096)return false;
        for(unsigned i=0;i<count;++i){unsigned id=0;uintptr_t province=0;if(!Read((void*)(provinces+i*4),&id,4)||!NeighborProvince(view,id,province))return false;row.provinces.push_back(id);}
        if(row.kind==5&&AgentVersionNew(g_sha.c_str())){uintptr_t tsData=0;unsigned tsCap=0,tsCount=0;if(!Ptr((void*)(object+0xe0),tsData)||!Read((void*)(object+0xe8),&tsCap,4)||!Read((void*)(object+0xec),&tsCount,4)||tsCount>256||tsCap>4096||tsCount>tsCap||(tsCount&&!tsData)||!Read((void*)(object+0xf8),&row.settingsMask,4))return false;
            row.targetStates.reserve(tsCount);for(unsigned i=0;i<tsCount;++i){unsigned sid=0;if(!Read((void*)(tsData+i*4),&sid,4)||!sid)return false;row.targetStates.push_back(sid);}}
        for(unsigned offset:{0x1f8u,0x2d0u}){uintptr_t data=0;unsigned n=0;if(!Ptr((void*)(object+offset),data)||!Read((void*)(object+offset+12),&n,4)||n>512)return false;
            for(unsigned i=0;i<n;++i){uintptr_t item=0;unsigned id=0;if(!Ptr((void*)(data+i*8),item)||!item||!Read((void*)(item+0x244),&id,4)||!id)return false;(offset==0x1f8?row.children:row.secondary).push_back(id);pending.push_back(item);}}
        uintptr_t assigned=0;unsigned assignedCount=0,assignedCapacity=0;std::set<uint64_t> uniqueAssigned;
        if(!Ptr((void*)(object+0x210),assigned)||!Read((void*)(object+0x218),&assignedCapacity,4)||!Read((void*)(object+0x21c),&assignedCount,4)||assignedCount>4096||assignedCount>assignedCapacity||(assignedCount&&!assigned))return false;
        for(unsigned i=0;i<assignedCount;++i){uintptr_t member=0;if(!Ptr((void*)(assigned+i*8),member))return false;auto found=ownMembers.find(member);if(found==ownMembers.end()||!armyMembers.count(found->second)||!uniqueAssigned.insert(found->second).second)return false;row.assigned.push_back(found->second);}
        std::sort(row.assigned.begin(),row.assigned.end());out.push_back(std::move(row));}
    std::sort(out.begin(),out.end(),[](const OffensiveNode& a,const OffensiveNode& b){return a.id<b.id;});return true;
}
static void OrderInvasionParadropExtraJson(FILE*,uintptr_t,unsigned);
void OffensiveArmyJson(FILE* f,const MilitaryView& view,const ArmyTarget& army) {
    std::vector<OffensiveNode> rows;bool ok=OffensiveRead(view,army,rows);fprintf(f,",\"battle_plan_tree\":{\"available\":%s,\"scope\":\"own_army_native_order_graph\",\"orders\":[",ok?"true":"false");
    for(size_t i=0;i<rows.size()&&ok;++i){auto& x=rows[i];fprintf(f,"%s{\"id\":%u,\"native_type\":%u,\"auxiliary\":%s,\"fallback\":%s,\"execution_enabled\":%s,\"provinces\":[",i?",":"",x.id,x.kind,x.auxiliary?"true":"false",x.fallback?"true":"false",x.enabled?"true":"false");
        for(size_t j=0;j<x.provinces.size();++j)fprintf(f,"%s%u",j?",":"",x.provinces[j]);fprintf(f,"],\"children\":[");for(size_t j=0;j<x.children.size();++j)fprintf(f,"%s%u",j?",":"",x.children[j]);fprintf(f,"],\"secondary_children\":[");for(size_t j=0;j<x.secondary.size();++j)fprintf(f,"%s%u",j?",":"",x.secondary[j]);fprintf(f,"],\"assigned_units\":[");for(size_t j=0;j<x.assigned.size();++j)fprintf(f,"%s\"%016llx\"",j?",":"",x.assigned[j]);fprintf(f,"]");
        if(x.kind==5){fprintf(f,",\"target_states\":[");for(size_t j=0;j<x.targetStates.size();++j)fprintf(f,"%s%u",j?",":"",x.targetStates[j]);fprintf(f,"],\"settings_mask\":%u",x.settingsMask);}
        if(x.kind==3||x.kind==4){OrderInvasionParadropExtraJson(f,x.object,x.kind);}
        fprintf(f,"}");}fprintf(f,"]}");
}
bool OffensiveSignature(const MilitaryView& view,uint64_t& hash) {
    if(!OffensiveBindings())return true;std::vector<ArmyTarget> armies;if(!ArmyTargets(view,armies))return false;
    for(const auto& a:armies){std::vector<OffensiveNode> rows;if(!a.flat)continue;if(!OffensiveRead(view,a,rows))return false;for(const auto& x:rows){hash=(hash^a.id^x.id^x.kind^x.auxiliary^x.fallback^x.enabled^x.settingsMask)*1099511628211ull;for(unsigned p:x.provinces)hash=(hash^p)*1099511628211ull;for(unsigned s:x.targetStates)hash=(hash^s)*1099511628211ull;for(unsigned p:x.children)hash=(hash^p)*1099511628211ull;for(unsigned p:x.secondary)hash=(hash^p)*1099511628211ull;for(uint64_t unit:x.assigned)hash=(hash^unit)*1099511628211ull;}}return true;
}
struct OffensiveChoice {unsigned parent=0,province=0,controller=0;uintptr_t parentObject=0;bool atWar=false;};
bool OffensiveChoices(const MilitaryView& view,const ArmyTarget& army,std::vector<OffensiveChoice>& out) {
    if(!army.flat||army.training)return false;std::vector<FrontRoot> roots;std::vector<FrontOption> fronts;std::vector<OffensiveNode> tree;
    if(!FrontlineRoots(army,roots)||!FrontlineOptionsRead(view,army,fronts)||!OffensiveRead(view,army,tree))return false;
    if(std::any_of(tree.begin(),tree.end(),[](const OffensiveNode& x){return x.auxiliary!=0;}))return true;
    bool checkReachable=AgentVersionNew(g_sha.c_str())!=0;
    const void* countryTag=nullptr;
    if(checkReachable){
        if(!army.object)return false;
        countryTag=((const void* (__fastcall*)(void*))(g_base+A1194(0xc450a0)))((void*)army.object);
        if(!countryTag)return false;
    }
    std::set<std::pair<unsigned,unsigned>> seen;
    for(const auto& root:roots)if(!root.enabled){
        uintptr_t parentArea=0;
        if(checkReachable){
            if(!root.object)continue;
            parentArea=((uintptr_t (__fastcall*)(void*))(g_base+A1194(0x10bb5a0)))((void*)root.object);
            if(!parentArea)continue;
        }
        for(const auto& front:fronts)if(front.front==root.front&&front.section==root.section)for(unsigned own:front.provinces){std::vector<NeighborEdge> edges;if(!NeighborEdges(view,own,edges))return false;
            for(const auto& e:edges)if(e.kind==0&&e.controller&&e.controller!=view.own.country){
                if(checkReachable){
                    uintptr_t targetProvince=0,targetArea=0;
                    if(!NeighborProvince(view,e.target,targetProvince)||!Ptr((void*)(targetProvince+0xd0),targetArea))return false;
                    if(!targetArea||!((unsigned char (__fastcall*)(uintptr_t,uintptr_t,const void*))(g_base+A1194(0xd57d90)))(targetArea,parentArea,countryTag))continue;
                }
                bool enemy=false,atWar=OrdinaryBindings()&&OrdinaryEnemy(view,e.controller,enemy)&&enemy;
                if(seen.emplace(root.id,e.target).second)out.push_back({root.id,e.target,e.controller,root.object,atWar});
            }
        }
    }
    std::sort(out.begin(),out.end(),[](const OffensiveChoice& a,const OffensiveChoice& b){if(a.atWar!=b.atWar)return a.atWar;return std::make_pair(a.parent,a.province)<std::make_pair(b.parent,b.province);});return out.size()<=4096;
}
static uint64_t g_offWorld=0,g_offRevision=0,g_offArmy=0;static std::vector<OffensiveChoice> g_offChoices;
int OffensiveOptions(const char* path,unsigned index,uint64_t world,uint64_t revision) {
    g_offWorld=0;g_offChoices.clear();MilitaryView view;std::vector<ArmyTarget> armies;if(!MilitaryRead(view)||!ArmyTargets(view,armies)||!index||index>armies.size()||!OffensiveChoices(view,armies[index-1],g_offChoices))return 0;
    std::vector<FrontRoot> diagRoots;std::vector<OffensiveNode> diagTree;
    FrontlineRoots(armies[index-1],diagRoots);OffensiveRead(view,armies[index-1],diagTree);
    unsigned enabledRoots=0;for(const auto& r:diagRoots)if(r.enabled)++enabledRoots;
    bool auxPresent=std::any_of(diagTree.begin(),diagTree.end(),[](const OffensiveNode& n){return n.auxiliary!=0;});
    FILE* f=nullptr;if(fopen_s(&f,path,"wb")||!f)return 0;fprintf(f,"{\"available\":true,\"scope\":\"public_adjacent_foreign_land_single_province\",\"army_index\":%u,\"army_id\":\"%016llx\",\"hidden_enemy_units_read\":false,\"diagnostics\":{\"frontline_root_count\":%u,\"enabled_root_count\":%u,\"auxiliary_order_present\":%s},\"options\":[",index,armies[index-1].id,(unsigned)diagRoots.size(),enabledRoots,auxPresent?"true":"false");
    for(size_t i=0;i<g_offChoices.size();++i){auto& x=g_offChoices[i];std::string ctag;bool hasTag=TradeTag(view.own,x.controller,ctag);fprintf(f,"%s{\"index\":%u,\"parent_id\":%u,\"province\":%u,\"controller\":%u",i?",":"",(unsigned)i+1,x.parent,x.province,x.controller);if(hasTag){fprintf(f,",\"controller_tag\":");ResearchJsonString(f,ctag);}fprintf(f,",\"at_war_with_controller\":%s,\"public_context\":",x.atWar?"true":"false");PublicProvinceJson(f,view,x.province);fprintf(f,"}");}fprintf(f,"]}");if(fclose(f))return 0;
    g_offWorld=world;g_offRevision=revision;g_offArmy=armies[index-1].id;return 1;
}
void* OffensiveCommand(const MilitaryView& view,const ArmyTarget& army,const OffensiveChoice& choice,const std::vector<uint64_t>* selectedUnits=nullptr) {
    const auto& chosen=selectedUnits?*selectedUnits:army.units;std::set<uint64_t> unique;if(chosen.empty()||chosen.size()>4096)return nullptr;for(uint64_t id:chosen)if(!id||!unique.insert(id).second||std::find(army.units.begin(),army.units.end(),id)==army.units.end())return nullptr;
    unsigned target=choice.province;struct Targets {unsigned* data;unsigned capacity,count;uintptr_t allocator;} provinces={&target,1,1,0};
    std::vector<uintptr_t> units;for(uint64_t id:chosen){uintptr_t unit=MilitaryUnitAddress(view,id);if(!unit)return nullptr;units.push_back(unit);}FrontNativeArray array={units.data(),(unsigned)units.size(),(unsigned)units.size(),0};
    void* command=((void* (__fastcall*)())(g_base+ExerciseRva(0x18406b0,0x18d03b0)))();if(!command)return nullptr;
    ((void* (__fastcall*)(void*,void*,void*,void*,void*,unsigned char,unsigned char,unsigned char,void*))(g_base+ExerciseRva(0x1839a50,0x18c9840)))(command,(void*)army.object,&provinces,(void*)choice.parentObject,&array,0,0,0,(void*)army.object);
    uint64_t group=0,selected=0;uintptr_t refs=0,targets=0;unsigned count=0,n=0,parent=0,actualTarget=0;unsigned char flags[3]={1,1,1};
    bool ok=ResearchObject((uintptr_t)command,ExerciseRva(0x2a0b908,0x2a853a0))&&Read((BYTE*)command+0x28,&group,8)&&group==army.id&&Read((BYTE*)command+0x30,&selected,8)&&selected==army.id&&
        Ptr((BYTE*)command+0x38,refs)&&Read((BYTE*)command+0x44,&count,4)&&count==chosen.size()&&Ptr((BYTE*)command+0x50,targets)&&Read((BYTE*)command+0x5c,&n,4)&&n==1&&
        Read((void*)targets,&actualTarget,4)&&actualTarget==target&&Read((BYTE*)command+0x68,&parent,4)&&parent==choice.parent&&Read((BYTE*)command+0x6c,flags,3)&&!flags[0]&&!flags[1]&&!flags[2];
    std::set<uint64_t> actual;for(unsigned i=0;i<count&&ok;++i){uint64_t id=0;ok=Read((void*)(refs+i*8),&id,8)&&actual.insert(id).second;}for(uint64_t id:chosen)if(!actual.count(id))ok=false;
    if(!ok){ConstructionRelease(command);return nullptr;}return command;
}
static bool g_offStrictSelection=false;static std::set<uint64_t> g_offSelected;static std::map<unsigned,std::set<uint64_t>> g_offUnselected;
static uint64_t g_offExpectedArmy=0;static unsigned g_offTarget=0,g_offParent=0;static std::set<unsigned> g_offBefore;
int OffensiveCreate(unsigned index,unsigned choice,uint64_t world,uint64_t revision,const std::vector<uint64_t>* selected=nullptr) {
    MilitaryView view;std::vector<ArmyTarget> armies;std::vector<OffensiveChoice> current;
    if(!world||world!=g_offWorld||revision!=g_offRevision||!choice||choice>g_offChoices.size()||!NativeAdapter_TimeCanControl()||!MilitaryRead(view)||!ArmyTargets(view,armies)||!index||index>armies.size())return 0;
    auto& army=armies[index-1];if(army.id!=g_offArmy||!OffensiveChoices(view,army,current))return 0;auto wanted=g_offChoices[choice-1];
    for(const auto& x:current)if(x.parent==wanted.parent&&x.province==wanted.province&&x.controller==wanted.controller){std::vector<OffensiveNode> before;if(!OffensiveRead(view,army,before))return 0;void* command=OffensiveCommand(view,army,x,selected);if(!command)return 0;
        g_offStrictSelection=selected!=nullptr;g_offSelected.clear();g_offUnselected.clear();if(selected){g_offSelected.insert(selected->begin(),selected->end());for(const auto& node:before){auto& keep=g_offUnselected[node.id];for(uint64_t id:node.assigned)if(!g_offSelected.count(id))keep.insert(id);}}
        g_offBefore.clear();for(auto& n:before)g_offBefore.insert(n.id);g_offExpectedArmy=army.id;g_offTarget=x.province;g_offParent=x.parent;return ExerciseSubmit(command,ExerciseRva(0x2a0b908,0x2a853a0),ExerciseRva(0x184e1f0,0x18df550));}return 0;
}
int OffensiveCreated() {
    MilitaryView view;std::vector<ArmyTarget> armies;if(!MilitaryRead(view)||!ArmyTargets(view,armies))return -1;
    for(const auto& a:armies)if(a.id==g_offExpectedArmy){std::vector<OffensiveNode> rows;if(!OffensiveRead(view,a,rows))return -1;bool auxiliary=false,line=false,parent=false;
        for(const auto& x:rows){if(x.id==g_offParent)parent=true;if(g_offBefore.count(x.id))continue;if(std::find(x.provinces.begin(),x.provinces.end(),g_offTarget)!=x.provinces.end()){if(x.auxiliary)auxiliary=true;else if(x.kind==2){line=true;if(g_offStrictSelection&&std::set<uint64_t>(x.assigned.begin(),x.assigned.end())!=g_offSelected)return -1;}}}
        if(g_offStrictSelection)for(const auto& keep:g_offUnselected){auto node=std::find_if(rows.begin(),rows.end(),[&](const OffensiveNode& x){return x.id==keep.first;});if(node==rows.end())return -1;std::set<uint64_t> actual;for(uint64_t id:node->assigned)if(!g_offSelected.count(id))actual.insert(id);if(actual!=keep.second)return -1;}
        if(!parent)return -1;if(auxiliary)return line?1:-1;return 0;}return -1;
}

bool PlanTarget(const MilitaryView& view,const ArmyTarget& army,unsigned id,unsigned& enabled) {
    std::vector<FrontRoot> roots;if(!FrontlineRoots(army,roots))return false;for(const auto& x:roots)if(x.id==id){enabled=x.enabled;return true;}
    std::vector<OffensiveNode> rows;if(!OffensiveRead(view,army,rows))return false;for(const auto& x:rows)if(x.id==id&&!x.auxiliary&&(x.kind==1||x.kind==2||x.kind==3||x.kind==4)){enabled=x.enabled;return true;}return false;
}
bool OffensiveDeleteBindings(){
    if(AgentVersionNew(g_sha.c_str()))return OffensiveBindings()&&FrontlineCode(A1194(0x18e3850))&&FrontlineCode(A1194(0x10af100))&&FrontlineCode(A1194(0xc41f20))&&FrontlineCode(A1194(0xc41fd0));
    return OffensiveBindings()&&FrontlineCode(0x1841800)&&FrontlineCode(0x1029240)&&FrontlineCode(0xbec6c0)&&FrontlineCode(0xbec770);
}
static uint64_t g_offDeleteArmy=0;static unsigned g_offDeleteId=0;static std::vector<FrontRoot> g_offProtected;
bool OffensiveDeleteScope(const std::vector<FrontRoot>& roots,const std::vector<OffensiveNode>& rows,unsigned id) {
    if(!id||roots.empty())return false;
    std::set<unsigned> protectedIds,remove;for(const auto& x:roots){if(x.id==id||x.enabled)return false;protectedIds.insert(x.id);}
    const OffensiveNode* group=nullptr;for(const auto& x:rows){if(x.enabled)return false;if(x.id==id)group=&x;}
    if(!group||!group->auxiliary||group->kind!=2||group->provinces.size()!=1)return false;remove.insert(id);
    std::set<unsigned> lines;for(const auto& x:rows)if(!x.auxiliary&&x.kind==2&&!protectedIds.count(x.id)&&x.provinces==group->provinces){lines.insert(x.id);remove.insert(x.id);}
    if(lines.empty())return false;for(const auto& x:rows)if(!x.auxiliary&&x.kind==1&&!x.children.empty()&&std::all_of(x.children.begin(),x.children.end(),[&](unsigned child){return lines.count(child)!=0;}))remove.insert(x.id);
    for(const auto& x:rows)if(!protectedIds.count(x.id)&&!remove.count(x.id))return false;
    return true;
}
int OffensiveDelete(unsigned index,unsigned id) {
    MilitaryView view;std::vector<ArmyTarget> armies;std::vector<OffensiveNode> rows;std::vector<FrontRoot> roots;
    if(!id||!NativeAdapter_TimeCanControl()||!OffensiveDeleteBindings()||!MilitaryRead(view)||!ArmyTargets(view,armies)||!index||index>armies.size())return 0;
    auto& army=armies[index-1];if(!army.flat||army.training||!FrontlineRoots(army,roots)||roots.empty()||!OffensiveRead(view,army,rows))return 0;
    if(!OffensiveDeleteScope(roots,rows,id))return 0;
    auto target=std::find_if(rows.begin(),rows.end(),[&](const OffensiveNode& x){return x.id==id;});unsigned char groupFlag=1;
    if(target==rows.end()||!Read((void*)(target->object+0x298),&groupFlag,1)||groupFlag)return 0;
    void* command=DeleteOrderCommand(army,id);if(!command)return 0;g_offDeleteArmy=army.id;g_offDeleteId=id;g_offProtected=roots;return ExerciseSubmit(command,ExerciseRva(0x2a0b138,0x2a84c20),ExerciseRva(0x184dc90,0x18def50));
}
int OffensiveDeleted() {
    MilitaryView view;std::vector<ArmyTarget> armies;if(!MilitaryRead(view)||!ArmyTargets(view,armies))return -1;
    for(const auto& a:armies)if(a.id==g_offDeleteArmy){std::vector<OffensiveNode> rows;std::vector<FrontRoot> roots;if(!OffensiveRead(view,a,rows)||!FrontlineRoots(a,roots))return -1;
        for(const auto& x:rows)if(x.id==g_offDeleteId)return 0;
        if(roots.size()!=g_offProtected.size()||rows.size()!=roots.size())return -1;
        for(const auto& expected:g_offProtected){auto found=std::find_if(roots.begin(),roots.end(),[&](const FrontRoot& x){return x.id==expected.id;});
            if(found==roots.end()||found->front!=expected.front||found->section!=expected.section||found->start!=expected.start||found->end!=expected.end||found->enabled)return -1;}
        return 1;}return -1;
}

// Separate from army membership: identify an actual original non-auxiliary plan.
bool PlanAssignBindings(){
    if(AgentVersionNew(g_sha.c_str()))return OffensiveBindings()&&ArmyAssignBindings()&&FrontlineCode(A1194(0xc402a0))&&FrontlineCode(A1194(0x10b0d90));
    return OffensiveBindings()&&ArmyAssignBindings()&&FrontlineCode(0xbeaa30)&&FrontlineCode(0x10293b0);
}
bool PlanHasUnit(const OffensiveNode& node,uint64_t id){return std::find(node.assigned.begin(),node.assigned.end(),id)!=node.assigned.end();}
bool PlanAssignInput(bool stationary,bool ownArmy,bool ready,unsigned kind,bool auxiliary,bool assigned){return stationary&&ownArmy&&ready&&kind==2&&!auxiliary&&!assigned;}
static uint64_t g_planAssignUnit=0,g_planAssignArmy=0;static unsigned g_planAssignOrder=0;
int PlanAssign(uint64_t id,unsigned order){
    MilitaryView view;uintptr_t unit=0;ExerciseView current;std::vector<ArmyTarget> armies;
    if(!order||order>INT_MAX||!PlanAssignBindings()||!ExerciseFind(id,view,unit,current)||!current.group||!ArmyTargets(view,armies))return 0;
    auto army=std::find_if(armies.begin(),armies.end(),[&](const ArmyTarget& x){return x.id==current.groupId;});if(army==armies.end())return 0;
    std::vector<OffensiveNode> nodes;if(!OffensiveRead(view,*army,nodes))return 0;auto node=std::find_if(nodes.begin(),nodes.end(),[&](const OffensiveNode& x){return x.id==order;});if(node==nodes.end())return 0;
    bool stationary=false;for(const auto& x:view.units)if(x.id==id)stationary=!x.destination&&!x.combats&&x.action==1;
    if(!PlanAssignInput(stationary,std::find(army->units.begin(),army->units.end(),id)!=army->units.end(),ArmyReceiveInput(army->flat,army->training,army->until)&&!current.enabled&&!current.until,node->kind,node->auxiliary!=0,PlanHasUnit(*node,id)))return 0;
    void* command=ArmyAssignCommand(id,*army,(int)order);if(!command)return 0;g_planAssignUnit=id;g_planAssignArmy=army->id;g_planAssignOrder=order;
    return ExerciseSubmit(command,ExerciseRva(0x2a0b200,0x2a84ce0),ExerciseRva(0x184d810,0x18de970));
}
int PlanAssigned(uint64_t id){
    MilitaryView view;uintptr_t unit=0;ExerciseView current;std::vector<ArmyTarget> armies;
    if(id!=g_planAssignUnit||!PlanAssignBindings()||!ExerciseFind(id,view,unit,current)||!ArmyTargets(view,armies))return -1;
    if(current.groupId!=g_planAssignArmy)return 0;
    for(const auto& army:armies)if(army.id==g_planAssignArmy){std::vector<OffensiveNode> nodes;if(!OffensiveRead(view,army,nodes))return -1;for(const auto& node:nodes)if(node.id==g_planAssignOrder)return PlanHasUnit(node,id)?1:0;return -1;}return -1;
}

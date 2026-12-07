// Public land adjacency for a queried foreign country; never reads foreign units.
struct FrontierBorder {unsigned own=0,target=0,kind=0;};
struct FrontierMove {uint64_t unit=0;unsigned from=0,to=0;int landHops=-1;bool legal=false;};
struct FrontierPlan {std::vector<FrontierBorder> borders;std::vector<FrontierMove> moves;bool hopsAvailable=false;};
static FrontierPlan g_frontierPlan;
static uint64_t g_frontierWorld=0,g_frontierRevision=0;
static unsigned g_frontierCountry=0;static int g_frontierRaw=0;
void FrontierReset(){g_frontierWorld=0;g_frontierRevision=0;g_frontierCountry=0;g_frontierRaw=0;g_frontierPlan=FrontierPlan();}
bool FrontierBuild(const ResearchView& own,unsigned target,FrontierPlan& plan){
    if(!AgentVersionNew(g_sha.c_str())||!NeighborBindings()||!MovementBindings()||!NativeAdapter_TimeCanControl())return false;
    MilitaryView view;if(!MilitaryRead(view)||view.own.country!=own.country||view.own.state!=own.state)return false;
    uint64_t before=0,after=0;if(!MilitarySignatureFromView(view,before))return false;
    uintptr_t items=0;unsigned count=0;if(!Read((void*)(own.state+0x2bc),&count,4)||!count||count>100000||!Ptr((void*)(own.state+0x2b0),items)||!items)return false;
    std::set<std::pair<unsigned,unsigned>> unique;
    for(unsigned id=1;id<count;++id){uintptr_t place=0,checked=0;unsigned controller=0;if(!Ptr((void*)(items+id*8),place))return false;if(!place)continue;
        if(!Read((void*)(place+0x188),&controller,4))return false;if(controller!=target)continue;
        if(!NeighborProvince(view,id,checked)||checked!=place)return false;std::vector<NeighborEdge> edges;if(!NeighborEdges(view,id,edges))return false;
        for(const auto& e:edges)if((e.kind==0||e.kind==2)&&e.owner==own.country&&e.controller==own.country){
            if(unique.insert({e.target,id}).second){if(plan.borders.size()>=256)return false;FrontierBorder row;row.own=e.target;row.target=id;row.kind=e.kind;plan.borders.push_back(row);}}
    }
    std::set<unsigned> destinations;for(const auto& edge:plan.borders)destinations.insert(edge.own);
    if(view.units.size()>4096||destinations.size()>256||view.units.size()*destinations.size()>4096)return false;
    bool distanceOk=destinations.size()<=16;std::map<unsigned,std::vector<int>> distances;
    for(unsigned destination:destinations)if(distanceOk){std::vector<int> hops(count,-1);std::vector<unsigned> queue;hops[destination]=0;queue.push_back(destination);
        for(size_t at=0;at<queue.size()&&distanceOk;++at){std::vector<NeighborEdge> edges;if(!NeighborEdges(view,queue[at],edges)){distanceOk=false;break;}
            for(const auto& e:edges)if(e.owner==own.country&&e.controller==own.country&&e.target<count&&hops[e.target]<0){
                if(queue.size()>=4096){distanceOk=false;break;}hops[e.target]=hops[queue[at]]+1;queue.push_back(e.target);}}
        if(distanceOk)distances.emplace(destination,std::move(hops));}
    plan.hopsAvailable=distanceOk;
    for(const auto& u:view.units)if(!u.destination)for(unsigned destination:destinations)if(u.province!=destination){
        FrontierMove move;move.unit=u.id;move.from=u.province;move.to=destination;move.landHops=distanceOk&&u.province<count?distances.at(destination)[u.province]:-1;move.legal=MovementProbe(u.id,destination);plan.moves.push_back(move);}
    return MilitarySignature(after)&&before==after;
}
void FrontierJson(FILE* f,const FrontierPlan& plan,bool available,unsigned target){
    fprintf(f,"{\"available\":%s,\"complete\":%s,\"target_country_id\":%u,\"scope\":\"public_target_controlled_adjacency_kinds_0_2_and_own_units\",\"enemy_units_read\":false,\"distance_available\":%s,\"distance_scope\":\"friendly_owned_controlled_topological_hops_to_destination_all_edge_kinds_not_path_or_eta\",\"borders\":[",available?"true":"false",available?"true":"false",target,available&&plan.hopsAvailable?"true":"false");
    if(available)for(size_t i=0;i<plan.borders.size();++i){const auto& x=plan.borders[i];fprintf(f,"%s{\"own_province\":%u,\"target_province\":%u,\"edge_kind\":%u}",i?",":"",x.own,x.target,x.kind);}
    fprintf(f,"],\"redeploy_options\":[");
    if(available)for(size_t i=0;i<plan.moves.size();++i){const auto& x=plan.moves[i];fprintf(f,"%s{\"unit\":\"%016llx\",\"from\":%u,\"to\":%u,\"legal_redeploy\":%s,\"topological_hops_to_destination\":",i?",":"",(unsigned long long)x.unit,x.from,x.to,x.legal?"true":"false");if(x.landHops<0)fprintf(f,"null");else fprintf(f,"%d",x.landHops);fprintf(f,"}");}
    fprintf(f,"]}");
}
bool FrontierPositionAllowed(const MilitaryView& view,uint64_t unit,unsigned destination,uint64_t world,uint64_t revision){
    int raw=0;if(!AgentVersionNew(g_sha.c_str())||!world||world!=g_frontierWorld||revision!=g_frontierRevision||
        world!=MilitaryWorld()||!g_frontierCountry||!Read((void*)(view.own.state+NativeAdapter_Field(NFL_GD_RAW)),&raw,4)||raw!=g_frontierRaw)return false;
    bool quoted=false;for(const auto& x:g_frontierPlan.moves)if(x.unit==unit&&x.to==destination&&x.legal){for(const auto& u:view.units)if(u.id==unit&&u.province==x.from&&!u.destination)quoted=true;}
    if(!quoted)return false;
    for(const auto& border:g_frontierPlan.borders)if(border.own==destination){uintptr_t target=0;unsigned controller=0;
        if(!NeighborProvince(view,border.target,target)||!Read((void*)(target+0x188),&controller,4)||controller!=g_frontierCountry)return false;
        std::vector<NeighborEdge> edges;if(!NeighborEdges(view,border.target,edges))return false;
        for(const auto& e:edges)if(e.target==destination&&e.kind==border.kind&&(e.kind==0||e.kind==2)&&e.owner==view.own.country&&e.controller==view.own.country)return true;}
    return false;
}

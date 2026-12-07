bool WarPairBindings() {
    DWORD trigger=0,status=0,relation=0,war=0;
    return ResearchType(trigger,".?AVCHasWarWithTrigger@@") && ResearchFileSlot(trigger,22)==A1194(0x3f79e0) && TimeCode(A1194(0x3f79e0)) &&
        ResearchType(status,".?AVCDiplomacyStatus@@") && status==A1194(0x29de5e8) &&
        ResearchType(relation,".?AVCRelationStatus@@") && relation==A1194(0x29dd490) &&
        ResearchType(war,".?AVCWarRelation@@") && war==A1194(0x29dcc08);
}
struct OrdinaryPlan {DWORD command=0,action=0,factory=0,check=0;bool attempted=false,ready=false;};
OrdinaryPlan g_ordinary;
bool OrdinaryBindings() {
    if(!ResearchBindings())return false;
    if(!g_ordinary.attempted) {
        g_ordinary.attempted=true;
        if(!ResearchType(g_ordinary.command,".?AVCMoveCommand@@") || !ResearchType(g_ordinary.action,".?AVCUnitMoveAction@@"))return false;
        g_ordinary.factory=ResearchFactory(g_ordinary.command,0x88);g_ordinary.check=ResearchFileSlot(g_ordinary.command,9);
        g_ordinary.ready=AgentVersionNew(g_sha.c_str())?(g_ordinary.command==A1194(0x2a2cde0) && g_ordinary.action==A1194(0x2a1fac8) && g_ordinary.factory==A1194(0x13fb070) && g_ordinary.check==A1194(0x1400360)):(g_ordinary.factory==0x1365020 && g_ordinary.check==0x1369cb0);
    }
    if(!g_ordinary.ready)return false;
    if(AgentVersionNew(g_sha.c_str()))return WarPairBindings() && ResearchFileSlot(g_ordinary.command,10)==A1194(0x13fca00) && ResearchFileSlot(g_ordinary.action,9)==A1194(0x12c26e0) && ResearchFileSlot(g_ordinary.action,10)==A1194(0x12c2d10) &&
        TimeCode(g_ordinary.factory)&&TimeCode(g_ordinary.check,12)&&TimeCode(A1194(0x13fca00),13)&&TimeCode(A1194(0x13f8e00),9)&&
        TimeCode(A1194(0x12c2300))&&TimeCode(A1194(0x12c1b80))&&TimeCode(A1194(0x13f6c30))&&TimeCode(A1194(0x12c1680))&&TimeCode(A1194(0xce5fa0),21)&&TimeCode(A1194(0x222f050),5)&&TimeCode(A1194(0x12c2d10))&&TimeCode(A1194(0x12c26e0));
    return TimeCode(g_ordinary.factory) && TimeCode(g_ordinary.check,12) && TimeCode(ResearchFileSlot(g_ordinary.command,10),13) &&
        TimeCode(0x1362b50,9) && TimeCode(0x1234a50) && TimeCode(0x12342d0) && TimeCode(0x1360730) && TimeCode(0x1233dd0) && TimeCode(0xc891e0,21) && TimeCode(0x21c9af0,5) && TimeCode(0x1235430) && TimeCode(0x1234e30) && TimeCode(0x1e1640) &&
        TimeCode(0x3d9c40) && TimeCode(0xbb5490);
}
bool OrdinaryEnemy(const MilitaryView& view,unsigned target,bool& enemy) {
    // Caller checks OrdinaryBindings once, not inside every candidate probe.
    enemy=false;if(target==view.own.country)return true;if(!target||target>4096)return false;
    uintptr_t indices=0,diplomacy=0,relations=0,relation=0,war=0;int index=-1,count=0,relationCount=0;DWORD relationType=0;
    if(!ResearchType(relationType,".?AVCRelationStatus@@") || relationType!=(AgentVersionNew(g_sha.c_str())?A1194(0x29dd490):0x2960b10) ||
       !Ptr((void*)(view.own.state+0x340),indices) || !Read((void*)(indices+target*4),&index,4) ||
       !Read((void*)(view.own.state+0x31c),&count,4) || index<0 || index>=count || count>4096 ||
       !Ptr((void*)(view.own.owner+0xf88),diplomacy) || !Read((void*)(diplomacy+0x14),&relationCount,4) ||
       index>=relationCount || relationCount>4096 || !Ptr((void*)(diplomacy+8),relations) ||
       !Ptr((void*)(relations+index*8),relation) || !ResearchObject(relation,relationType) || !Ptr((void*)(relation+0x2e8),war))return false;
    if(war && AgentVersionNew(g_sha.c_str())) {DWORD type=0;if(!ResearchType(type,".?AVCWarRelation@@") || type!=A1194(0x29dcc08) || !ResearchObject(war,type))return false;}
    unsigned char inactive=0;if(war && (!Read((void*)(war+0x49),&inactive,1) || inactive>1))return false;
    enemy=war && !inactive;return true;
}
struct ManualMoveParameters {unsigned char replace=1,setGoal=1,special=0,friendly=1;unsigned mode=2;};
ManualMoveParameters OrdinaryManualParameters(bool special,bool hostile) {
    ManualMoveParameters out;out.special=special?1:0;out.friendly=hostile?0:1;return out;
}
unsigned char* OrdinaryCommand(const MilitaryView& view,uint64_t id,unsigned target) {
    uintptr_t unit=MilitaryUnitAddress(view,id),province=0;unsigned controller=0;bool enemy=false;
    if(!unit || !NeighborProvince(view,target,province) || !Read((void*)(province+0x188),&controller,4) || !OrdinaryEnemy(view,controller,enemy))return nullptr;
    // UI14d0f10: replace old order, manual mode2, persist final goal, no modifiers.
    // Special template and hostile target are obtained through the same native branches.
    bool special=((unsigned char (__fastcall*)(void*))(g_base+(AgentVersionNew(g_sha.c_str())?A1194(0xce5fa0):0xc891e0)))((void*)unit)!=0;
    ManualMoveParameters args=OrdinaryManualParameters(special,enemy);
    unsigned char* command=(unsigned char*)((void* (__fastcall*)(unsigned))(g_base+(AgentVersionNew(g_sha.c_str())?A1194(0x222f050):0x21c9af0)))(0x88);
    if(!command)return nullptr;
    typedef void* (__fastcall *Ctor)(void*,void*,unsigned,unsigned char,unsigned,unsigned char,unsigned char,unsigned char,unsigned char,unsigned char);
    ((Ctor)(g_base+(AgentVersionNew(g_sha.c_str())?A1194(0x13f6c30):0x1360730)))(command,(void*)unit,target,args.replace,args.mode,args.setGoal,0,args.special,args.friendly,0);
    if(!ResearchObject((uintptr_t)command,g_ordinary.command) || !ResearchObject((uintptr_t)command+0x28,g_ordinary.action))return nullptr;
    uint64_t reference=0;uintptr_t targets=0;unsigned count=0,destination=0,mode=0;unsigned char flags[8]={};
    if(!Read(command+0x38,&reference,8) || reference!=id || !Ptr(command+0x40,targets) ||
       !Read(command+0x4c,&count,4) || count!=1 || !Read((void*)targets,&destination,4) || destination!=target ||
       !Read(command+0x78,flags,6) || flags[0]!=1 || flags[1] || flags[2] || flags[3]!=args.friendly || flags[4] || flags[5]!=args.special ||
       !Read(command+0x80,&mode,4) || mode!=2 || !Read(command+0x84,flags,1) || flags[0]!=1) {
        ConstructionRelease(command);return nullptr;
    }
    return command;
}
bool OrdinaryProbe(const MilitaryView& view,uint64_t id,unsigned target) {
    unsigned char* command=OrdinaryCommand(view,id,target);if(!command)return false;
    bool ok=((unsigned char (__fastcall*)(void*,void*))(g_base+g_ordinary.check))(command,nullptr)!=0;
    if(ok)ok=((unsigned char (__fastcall*)(void*))(g_base+(AgentVersionNew(g_sha.c_str())?A1194(0x13f8e00):0x1362b50)))(command)!=0;
    ConstructionRelease(command);return ok;
}
// Original adjacency witness e7e270 rejects kind4, not all nonzero kinds.
// Keep unknown kinds and sea targets closed; original Check and path probe decide legality.
bool OrdinaryEdgeSupported(const NeighborEdge& e){return e.kind<4&&e.owner&&e.controller;}
// Public control permits normal movement through occupied land; native checks remain authoritative.
bool OrdinaryFriendlyTarget(const MilitaryView& view,const NeighborEdge& e){return OrdinaryEdgeSupported(e)&&e.controller==view.own.country;}
bool OrdinaryTarget(const MilitaryView& view,uint64_t id,unsigned target,bool attack) {
    for(const auto& u:view.units)if(u.id==id && !u.destination && u.province!=target) {
        std::vector<NeighborEdge> edges;if(!NeighborEdges(view,u.province,edges))return false;
        for(const auto& e:edges)if(e.target==target && OrdinaryEdgeSupported(e)) {
            bool enemy=false;if(!OrdinaryEnemy(view,e.controller,enemy))return false;
            return attack?enemy:OrdinaryFriendlyTarget(view,e);
        }
    }
    return false;
}
int MilitaryOrdinary(uint64_t id,unsigned target,unsigned attack) {
    MilitaryView view;if(!OrdinaryBindings() || !MilitaryRead(view) || !NativeAdapter_TimeCanControl() || !id || !target || target>100000 || attack>1)return 0;
    if(!OrdinaryTarget(view,id,target,attack!=0))return 0;
    unsigned char* command=OrdinaryCommand(view,id,target);if(!command)return 0;
    if(!((unsigned char (__fastcall*)(void*,void*))(g_base+g_ordinary.check))(command,nullptr)) {ConstructionRelease(command);return 0;}
    if(!((unsigned char (__fastcall*)(void*))(g_base+(AgentVersionNew(g_sha.c_str())?A1194(0x13f8e00):0x1362b50)))(command)) {ConstructionRelease(command);return 0;}
    uintptr_t app=0;if(!Ptr(g_base+NativeAdapter_Symbol(NSY_APP),app)) {ConstructionRelease(command);return 0;}
    void* client=((void* (__fastcall*)(void*))(*(void***)app)[17])((void*)app);
    if(!client) {ConstructionRelease(command);return 0;}
    return ((unsigned char (__fastcall*)(void*,void*,unsigned char))(g_base+g_research.queue))(client,command,0)?1:0;
}
const MilitaryUnit* OrdinarySelectedUnit(const MilitaryView& view,uint64_t id){
    if(!id||view.units.size()>4096)return nullptr;const MilitaryUnit* result=nullptr;
    for(const auto& u:view.units)if(u.id==id){if(result)return nullptr;result=&u;}return result;
}
bool OrdinaryAdjacentVisibleEnemyDivisions(const MilitaryView& view,const std::set<unsigned>& adjTargets,std::map<unsigned,unsigned>& out){
    out.clear();
    if(!AgentVersionNew(g_sha.c_str())||adjTargets.empty())return false;
    DWORD armyType=0,provType=0,countryType=0;
    if(!ResearchType(armyType,".?AVCArmy@@")||armyType!=A1194(0x29d6d98)||
       !ResearchType(provType,".?AVCProvince@@")||provType!=A1194(0x29ee358)||
       !ResearchType(countryType,".?AVCCountry@@")||countryType!=A1194(0x2864730))return false;
    uintptr_t countries=0;unsigned cCount=0;
    if(!Ptr((void*)(view.own.state+0x310),countries)||!Read((void*)(view.own.state+0x31c),&cCount,4)||cCount>4096)return false;
    for(unsigned pid:adjTargets)out[pid]=0;
    std::set<uint64_t> seenUnits;
    for(unsigned ci=0;ci<cCount;++ci){
        uintptr_t cObj=0;unsigned cid=0;bool en=false;
        if(!Ptr((void*)(countries+(size_t)ci*8),cObj)||!cObj||!ResearchObject(cObj,countryType))continue;
        if(!Read((void*)(cObj+8),&cid,4)||!cid||cid==view.own.country)continue;
        if(!OrdinaryEnemy(view,cid,en)||!en)continue;
        uintptr_t items=0;unsigned uCount=0;
        if(!Ptr((void*)(cObj+0x290),items)||!Read((void*)(cObj+0x29c),&uCount,4)||uCount>4096)continue;
        for(unsigned ui=0;ui<uCount;++ui){
            uintptr_t unit=0,place=0;uint64_t uid=0;unsigned placeId=0;
            if(!Ptr((void*)(items+(size_t)ui*8),unit)||!unit||!ResearchObject(unit,armyType))continue;
            if(!Read((void*)(unit+0x18),&uid,8)||!uid)continue;
            if(!Ptr((void*)(unit+0x1f0),place)||!place||!ResearchObject(place,provType))continue;
            if(!Read((void*)(place+0xa4),&placeId,4)||!placeId||placeId>100000)continue;
            // Strictly zero fog-of-war: ONLY count divisions standing on enemy provinces directly adjacent to own units.
            auto it=out.find(placeId);
            if(it==out.end())continue;
            if(seenUnits.insert(uid).second)++it->second;
        }
    }
    return true;
}
void OrdinaryOptionJson(FILE* file,const MilitaryView& view,const MilitaryUnit& u,const NeighborEdge& e,bool bound,bool tactical,bool publicContext,const std::map<unsigned,unsigned>* adjEnemyDivs=nullptr){
    bool enemy=false,known=OrdinaryEnemy(view,e.controller,enemy);
    bool friendly=OrdinaryFriendlyTarget(view,e);
    bool legal=bound&&known&&!u.destination&&OrdinaryEdgeSupported(e)&&(friendly||enemy)&&OrdinaryProbe(view,u.id,e.target);
    fprintf(file,"{\"unit\":\"%016llx\",\"from\":%u,\"target\":%u,\"controller\":%u,\"owner\":%u,\"edge_kind\":%u,\"relationship_known\":%s,\"at_war_with_controller\":%s,\"legal_move\":%s,\"legal_attack\":%s",(unsigned long long)u.id,u.province,e.target,e.controller,e.owner,e.kind,known?"true":"false",enemy?"true":"false",legal&&friendly?"true":"false",legal&&enemy?"true":"false");
    if(enemy&&adjEnemyDivs){
        auto it=adjEnemyDivs->find(e.target);
        if(it!=adjEnemyDivs->end())fprintf(file,",\"visible_enemy_divisions\":%u",it->second);
    }
    if(legal&&tactical){
        uintptr_t unit=MilitaryUnitAddress(view,u.id),origin=0,target=0;TacticalMovement estimate;estimate.next=e.target;
        if(unit&&NeighborProvince(view,u.province,origin)&&NeighborProvince(view,e.target,target))TacticalEdge(unit,origin,target,estimate);
        fprintf(file,",\"direct_edge_estimate\":");TacticalMovementJson(file,estimate);
    }
    if(publicContext){fprintf(file,",\"public_context\":");PublicProvinceJson(file,view,e.target);}fputc('}',file);
}
bool OrdinaryOptionsJson(FILE* file,const MilitaryView& view){
    bool bound=OrdinaryBindings(),tactical=TacticalBindings();unsigned emitted=0,total=0;
    fprintf(file,",\"ordinary_orders\":{\"available\":%s,\"capability_catalog_version\":1,\"supported_actions\":[\"military.order_options\"]},\"ordinary_orders_available\":%s,\"ordinary_movement_options\":[",bound?"true":"false",bound?"true":"false");
    if(bound){
        struct Group{const MilitaryUnit* unit=nullptr;std::vector<NeighborEdge> edges;bool enemy=false;};
        std::vector<Group> groups;std::map<unsigned,size_t> byProvince;
        std::set<unsigned> adjEnemyTargets;
        for(const auto& u:view.units){
            auto it=byProvince.find(u.province);
            if(it!=byProvince.end()){
                if(groups[it->second].unit->destination&&!u.destination)groups[it->second].unit=&u;
                continue;
            }
            std::vector<NeighborEdge> edges;if(!NeighborEdges(view,u.province,edges))return false;
            bool hasEnemy=false;
            for(const auto& e:edges){bool en=false;if(OrdinaryEdgeSupported(e)&&OrdinaryEnemy(view,e.controller,en)&&en){hasEnemy=true;adjEnemyTargets.insert(e.target);}}
            byProvince[u.province]=groups.size();
            groups.push_back({&u,std::move(edges),hasEnemy});
        }
        std::map<unsigned,unsigned> adjEnemyDivs;
        bool hasVis=OrdinaryAdjacentVisibleEnemyDivisions(view,adjEnemyTargets,adjEnemyDivs);
        std::stable_sort(groups.begin(),groups.end(),[](const Group& a,const Group& b){return a.enemy&&!b.enemy;});
        // Emit active-war enemy contact edges first so large frontlines never truncate enemy border visibility.
        for(int pass=0;pass<2;++pass){
            for(const auto& g:groups)for(const auto& e:g.edges){
                bool en=false;bool isWarEdge=OrdinaryEdgeSupported(e)&&OrdinaryEnemy(view,e.controller,en)&&en;
                if((pass==0)!=isWarEdge)continue;
                ++total;if(emitted>=128)continue;if(emitted)fputc(',',file);
                OrdinaryOptionJson(file,view,*g.unit,e,bound,tactical,false,hasVis?&adjEnemyDivs:nullptr);++emitted;
            }
        }
    }
    fprintf(file,"],\"ordinary_options_limit\":128,\"ordinary_options_complete\":%s",emitted==total?"true":"false");return true;
}
bool OrdinaryUnitOptionsJson(FILE* file,const MilitaryView& view,uint64_t id){
    const MilitaryUnit* u=OrdinarySelectedUnit(view,id);if(!u)return false;
    std::vector<NeighborEdge> edges;if(!NeighborEdges(view,u->province,edges)||edges.size()>128)return false;
    std::set<unsigned> adjEnemyTargets;
    for(const auto& e:edges){bool en=false;if(OrdinaryEdgeSupported(e)&&OrdinaryEnemy(view,e.controller,en)&&en)adjEnemyTargets.insert(e.target);}
    std::map<unsigned,unsigned> adjEnemyDivs;
    bool hasVis=OrdinaryAdjacentVisibleEnemyDivisions(view,adjEnemyTargets,adjEnemyDivs);
    // Only this full own-unit reference, never a representative or global-page fallback.
    bool tactical=TacticalBindings();fprintf(file,"{\"available\":true,\"complete\":true,\"capability_catalog_version\":1,\"scope\":\"selected_own_unit_public_adjacent_native_checks\",\"unit\":\"%016llx\",\"from\":%u,\"options\":[",(unsigned long long)id,u->province);
    for(size_t i=0;i<edges.size();++i){if(i)fputc(',',file);OrdinaryOptionJson(file,view,*u,edges[i],true,tactical,true,hasVis?&adjEnemyDivs:nullptr);}fprintf(file,"]}");return true;
}
bool OrdinaryOrderOptions(const char* path,uint64_t id){
    MilitaryView view;uint64_t before=0,after=0;
    if(!OrdinaryBindings()||!MilitaryRead(view)||!OrdinarySelectedUnit(view,id)||!MilitarySignatureFromView(view,before))return false;
    FILE* file=nullptr;if(fopen_s(&file,path,"wb")||!file)return false;bool ok=false;
    try{ok=OrdinaryUnitOptionsJson(file,view,id);}catch(...){fclose(file);throw;}
    bool closed=fclose(file)==0;return ok&&closed&&MilitarySignature(after)&&before==after;
}

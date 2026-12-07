struct FrontOption {uint64_t front=0;unsigned section=0;uintptr_t object=0;std::vector<unsigned> provinces;std::map<unsigned,unsigned> adjacent;};
struct FrontRoot {unsigned id=0,section=0;uint64_t front=0;long long start=0,end=0;uintptr_t object=0;unsigned char enabled=0;};
bool FrontlineCode(DWORD fn,DWORD leaf=0){DWORD n=leaf?leaf:NativeFunctionBytes(fn,16384);return n&&TimeCode(fn,n);}
bool FrontlineBindings() {
    DWORD type=0;
    if(AgentVersionNew(g_sha.c_str())) {
        return ArmyAssignBindings()&&NeighborBindings()&&
            ResearchType(type,".?AVCOrderNewRootCommand@@")&&type==A1194(0x2a856a0)&&ResearchFileSlot(type,9)==A1194(0x18df5e0)&&ResearchFileSlot(type,10)==A1194(0x18d9a30)&&
            ResearchType(type,".?AVCOrderDeleteCommand@@")&&type==A1194(0x2a84c20)&&ResearchFileSlot(type,9)==A1194(0x18def50)&&ResearchFileSlot(type,10)==A1194(0x18d6050)&&
            FrontlineCode(A1194(0x18d0440))&&FrontlineCode(A1194(0x18c9d90))&&FrontlineCode(A1194(0x18df5e0))&&FrontlineCode(A1194(0x18d9a30))&&
            FrontlineCode(A1194(0x10cdcd0),28)&&FrontlineCode(A1194(0x10ce370),70)&&FrontlineCode(A1194(0x10cde10))&&FrontlineCode(A1194(0x10ce8f0))&&FrontlineCode(A1194(0xc40500))&&
            FrontlineCode(A1194(0xf68bf0))&&FrontlineCode(A1194(0xf6c070))&&FrontlineCode(A1194(0x18d0010))&&FrontlineCode(A1194(0x18c89d0))&&FrontlineCode(A1194(0x18def50))&&FrontlineCode(A1194(0x18d6050));
    }
    return ArmyAssignBindings()&&NeighborBindings()&&ResearchType(type,".?AVCOrderNewRootCommand@@")&&type==0x2a0bc28&&ResearchFileSlot(type,9)==0x184e280&&ResearchFileSlot(type,10)==0x18499a0&&
        ResearchType(type,".?AVCOrderDeleteCommand@@")&&type==0x2a0b138&&ResearchFileSlot(type,9)==0x184dc90&&ResearchFileSlot(type,10)==0x1846000&&
        FrontlineCode(0x1840750)&&FrontlineCode(0x1839fa0)&&FrontlineCode(0x184e280)&&FrontlineCode(0x18499a0)&&FrontlineCode(0x1047f10)&&FrontlineCode(0xef8020,58)&&
        FrontlineCode(0xf01a60)&&FrontlineCode(0xf01fd0)&&FrontlineCode(0xf025c0)&&FrontlineCode(0x18402e0)&&FrontlineCode(0x1838c10)&&FrontlineCode(0x184dc90)&&FrontlineCode(0x1846000);
}
bool FrontlineAddTheatre(const MilitaryView& view,uintptr_t found,std::set<uintptr_t>& seenTheatres,std::vector<uintptr_t>& out) {
    if(!found||!ResearchObject(found,ExerciseRva(0x2975a48,0x29f22b8)))return false;
    unsigned country=0;
    if(!Read((void*)(found+0x48),&country,4)||country!=view.own.country)return false;
    if(seenTheatres.insert(found).second)out.push_back(found);
    return true;
}
bool FrontlineTheatres(const MilitaryView& view,const ArmyTarget& army,std::vector<uintptr_t>& out) {
    out.clear();
    std::set<uintptr_t> seenTheatres;
    if(AgentVersionNew(g_sha.c_str())) {
        uintptr_t grpTheatre=0;
        if(army.object&&Ptr((void*)(army.object+0x40),grpTheatre))FrontlineAddTheatre(view,grpTheatre,seenTheatres,out);
        uintptr_t theaters=0;unsigned theaterCount=0;
        if(Ptr((void*)(view.own.owner+0x168),theaters)&&Read((void*)(view.own.owner+0x174),&theaterCount,4)&&theaterCount<=256) {
            for(unsigned ti=0;ti<theaterCount;++ti){uintptr_t th=0;if(Ptr((void*)(theaters+ti*8),th))FrontlineAddTheatre(view,th,seenTheatres,out);}
        }
    }
    for(uint64_t id:army.units){uintptr_t unit=MilitaryUnitAddress(view,id),found=0;if(unit&&Ptr((void*)(unit+0x2a0),found))FrontlineAddTheatre(view,found,seenTheatres,out);}
    return true;
}
bool FrontlineOptionsRead(const MilitaryView& view,const ArmyTarget& army,std::vector<FrontOption>& out) {
    out.clear();
    if(!FrontlineBindings())return false;
    std::vector<uintptr_t> theatres;
    if(!FrontlineTheatres(view,army,theatres))return false;
    std::set<std::pair<uint64_t,unsigned>> seen;
    for(uintptr_t theatre:theatres){
        uintptr_t items=0;unsigned count=0;
        if(!Ptr((void*)(theatre+0x50),items)||!Read((void*)(theatre+0x5c),&count,4)||count>4096)continue;
        for(unsigned i=0;i<count;++i){
            uintptr_t front=0,sections=0;uint64_t ref=0;unsigned n=0;
            if(!Ptr((void*)(items+i*8),front)||!ResearchObject(front,ExerciseRva(0x2975b40,0x29f23b0))||!Read((void*)(front+8),&ref,8)||!ref||!Ptr((void*)(front+0x58),sections)||!Read((void*)(front+0x64),&n,4)||n>4096)continue;
            for(unsigned j=0;j<n;++j){
                FrontOption row;uintptr_t section=0,parent=0,provinces=0;unsigned size=0;row.front=ref;
                if(!Ptr((void*)(sections+j*8),section)||!ResearchObject(section,ExerciseRva(0x2975af0,0x29f2360))||!Read((void*)(section+8),&row.section,4)||!row.section||!Ptr((void*)(section+0x10),parent)||parent!=front||!seen.emplace(ref,row.section).second||
                   !Ptr((void*)(section+0x30),provinces)||!Read((void*)(section+0x3c),&size,4)||size>4096)continue;
                row.object=section;
                bool edgeFail=false;std::set<unsigned> ids;
                for(unsigned k=0;k<size;++k){
                    uintptr_t province=0,checked=0;unsigned id=0,controller=0;
                    if(!Ptr((void*)(provinces+k*8),province)||!Read((void*)(province+0xa4),&id,4)||!NeighborProvince(view,id,checked)||checked!=province||!Read((void*)(province+0x188),&controller,4)){edgeFail=true;break;}
                    if(!ids.insert(id).second||controller!=view.own.country)continue;
                    row.provinces.push_back(id);std::vector<NeighborEdge> edges;if(!NeighborEdges(view,id,edges)){edgeFail=true;break;}
                    for(const auto& e:edges)if(e.kind<=2&&e.controller&&e.controller!=view.own.country)++row.adjacent[e.controller];
                }
                if(!edgeFail&&!row.provinces.empty()&&!row.adjacent.empty())out.push_back(std::move(row));
            }
        }
    }
    std::sort(out.begin(),out.end(),[](const FrontOption& a,const FrontOption& b){return std::make_pair(a.front,a.section)<std::make_pair(b.front,b.section);});
    if(out.size()>4096)out.resize(4096);
    return true;
}
bool FrontlineRoots(const ArmyTarget& army,std::vector<FrontRoot>& out) {
    uintptr_t roots=0;unsigned count=0;if(!Ptr((void*)(army.object+0x98),roots)||!Read((void*)(army.object+0xa4),&count,4)||count>4096)return false;
    for(unsigned i=0;i<count;++i){FrontRoot row;uintptr_t order=0,owner=0;unsigned type=0;if(!Ptr((void*)(roots+i*8),order)||!ResearchObject(order,ExerciseRva(0x2986718,0x2a026e8))||!Read((void*)(order+0x30),&type,4)||!Ptr((void*)(order+0x38),owner)||owner!=army.object)return false;
        if(type!=2)continue;row.object=order;if(!Read((void*)(order+0x248),&row.enabled,1)||row.enabled>1)return false;if(!Read((void*)(order+0x244),&row.id,4)||!row.id||!Read((void*)(order+0x258),&row.front,8)||!Read((void*)(order+0x260),&row.section,4)||!Read((void*)(order+0x268),&row.start,8)||!Read((void*)(order+0x270),&row.end,8))return false;out.push_back(row);}return true;
}
void FrontlineArmyJson(FILE* file,const MilitaryView&,const ArmyTarget& army) {
    std::vector<FrontRoot> roots;bool ok=FrontlineBindings()&&FrontlineRoots(army,roots);fprintf(file,",\"frontline_roots\":{\"available\":%s,\"other_order_types_included\":false,\"orders\":[",ok?"true":"false");
    for(size_t i=0;i<roots.size()&&ok;++i){auto& x=roots[i];fprintf(file,"%s{\"id\":%u,\"front_ref\":\"%016llx\",\"section\":%u,\"range_start_raw\":\"%lld\",\"range_end_raw\":\"%lld\",\"execution_enabled\":%s}",i?",":"",x.id,x.front,x.section,x.start,x.end,x.enabled?"true":"false");}fprintf(file,"]}");
}
struct FrontNativeArray {uintptr_t* data;unsigned capacity,count;uintptr_t allocator;};
void* FrontlineCommand(const MilitaryView& view,const ArmyTarget& army,const FrontOption& option) {
    std::vector<uintptr_t> units;for(uint64_t id:army.units){uintptr_t unit=MilitaryUnitAddress(view,id);if(!unit)return nullptr;units.push_back(unit);}FrontNativeArray array={units.data(),(unsigned)units.size(),(unsigned)units.size(),0};
    void* command=((void* (__fastcall*)())(g_base+ExerciseRva(0x1840750,0x18d0440)))();if(!command)return nullptr;
    ((void* (__fastcall*)(void*,void*,void*,long long,long long,void*,unsigned char))(g_base+ExerciseRva(0x1839fa0,0x18c9d90)))(command,(void*)army.object,(void*)option.object,0,100000,&array,0);
    uint64_t group=0,front=0;unsigned section=0,count=0;long long start=-1,end=-1;unsigned char mode=1;uintptr_t refs=0;
    bool ok=ResearchObject((uintptr_t)command,ExerciseRva(0x2a0bc28,0x2a856a0))&&Read((BYTE*)command+0x28,&group,8)&&group==army.id&&Ptr((BYTE*)command+0x30,refs)&&Read((BYTE*)command+0x3c,&count,4)&&count==army.units.size()&&
        Read((BYTE*)command+0x48,&front,8)&&front==option.front&&Read((BYTE*)command+0x50,&section,4)&&section==option.section&&Read((BYTE*)command+0x58,&start,8)&&!start&&Read((BYTE*)command+0x60,&end,8)&&end==100000&&Read((BYTE*)command+0x6c,&mode,1)&&!mode;
    std::set<uint64_t> actual;for(unsigned i=0;i<count&&ok;++i){uint64_t id=0;ok=Read((void*)(refs+i*8),&id,8)&&actual.insert(id).second;}for(uint64_t id:army.units)if(!actual.count(id))ok=false;
    if(!ok){ConstructionRelease(command);return nullptr;}return command;
}
uint64_t FrontlineDigest(const FrontOption& x){uint64_t h=1469598103934665603ull;for(unsigned p:x.provinces)h=(h^p)*1099511628211ull;for(auto& c:x.adjacent){h=(h^c.first)*1099511628211ull;h=(h^c.second)*1099511628211ull;}return h;}
struct FrontQuoted {uint64_t front;unsigned section;uint64_t digest;};
static uint64_t g_frontWorld=0,g_frontRevision=0,g_frontArmy=0;static std::vector<FrontQuoted> g_frontQuotes;
int FrontlineOptions(const char* path,unsigned index,uint64_t world,uint64_t revision) {
    g_frontWorld=0;g_frontQuotes.clear();MilitaryView view;std::vector<ArmyTarget> armies;std::vector<FrontOption> options;
    if(!MilitaryRead(view)||!ArmyTargets(view,armies)||!index||index>armies.size()||!FrontlineOptionsRead(view,armies[index-1],options))return 0;const auto& army=armies[index-1];FILE* f=nullptr;if(fopen_s(&f,path,"wb")||!f)return 0;
    fprintf(f,"{\"available\":true,\"catalog_complete\":true,\"scope\":\"own_theatre_land_border_sections_public_provinces_only\",\"army_index\":%u,\"army_id\":\"%016llx\",\"can_create\":%s,\"hidden_enemy_units_read\":false,\"options\":[",index,army.id,army.flat&&!army.training&&!army.orders?"true":"false");
    const bool enemyReady=OrdinaryBindings();
    for(size_t i=0;i<options.size();++i){auto& x=options[i];fprintf(f,"%s{\"index\":%u,\"front_ref\":\"%016llx\",\"section\":%u,\"provinces\":[",i?",":"",(unsigned)i+1,x.front,x.section);for(size_t j=0;j<x.provinces.size();++j)fprintf(f,"%s%u",j?",":"",x.provinces[j]);fprintf(f,"],\"land_adjacent_controllers\":[");
        std::vector<std::pair<unsigned,unsigned>> sortedAdj(x.adjacent.begin(),x.adjacent.end());
        std::sort(sortedAdj.begin(),sortedAdj.end(),[](const std::pair<unsigned,unsigned>& a,const std::pair<unsigned,unsigned>& b){return a.second!=b.second?a.second>b.second:a.first<b.first;});
        bool first=true;for(auto& c:sortedAdj){bool atWar=false;const bool warKnown=enemyReady&&OrdinaryEnemy(view,c.first,atWar);std::string ctag;bool hasTag=TradeTag(view.own,c.first,ctag);fprintf(f,"%s{\"country_id\":%u,\"edge_count\":%u",first?"":",",c.first,c.second);if(hasTag){fprintf(f,",\"tag\":");ResearchJsonString(f,ctag);}if(warKnown)fprintf(f,",\"at_war_with_controller\":%s",atWar?"true":"false");fputc('}',f);first=false;}fprintf(f,"]}");g_frontQuotes.push_back({x.front,x.section,FrontlineDigest(x)});}fprintf(f,"]}");if(fclose(f))return 0;
    g_frontWorld=world;g_frontRevision=revision;g_frontArmy=army.id;return 1;
}
static uint64_t g_frontExpectedArmy=0,g_frontExpectedRef=0;static unsigned g_frontExpectedSection=0,g_frontExpectedDelete=0;
int FrontlineCreate(unsigned index,unsigned choice,uint64_t world,uint64_t revision) {
    MilitaryView view;std::vector<ArmyTarget> armies;std::vector<FrontOption> options;
    if(!world||world!=g_frontWorld||revision!=g_frontRevision||!choice||choice>g_frontQuotes.size()||!NativeAdapter_TimeCanControl()||!MilitaryRead(view)||!ArmyTargets(view,armies)||!index||index>armies.size())return 0;
    const auto& army=armies[index-1];if(army.id!=g_frontArmy||!army.flat||army.training||army.orders||!FrontlineOptionsRead(view,army,options))return 0;
    auto wanted=g_frontQuotes[choice-1];for(const auto& x:options)if(x.front==wanted.front&&x.section==wanted.section&&FrontlineDigest(x)==wanted.digest){void* command=FrontlineCommand(view,army,x);if(!command)return 0;g_frontExpectedArmy=army.id;g_frontExpectedRef=x.front;g_frontExpectedSection=x.section;return ExerciseSubmit(command,ExerciseRva(0x2a0bc28,0x2a856a0),ExerciseRva(0x184e280,0x18df5e0));}return 0;
}
int FrontlineCreated() {
    MilitaryView view;std::vector<ArmyTarget> armies;if(!MilitaryRead(view)||!ArmyTargets(view,armies))return -1;
    for(auto& a:armies)if(a.id==g_frontExpectedArmy){std::vector<FrontRoot> roots;if(!FrontlineRoots(a,roots))return -1;for(auto& x:roots)if(x.front==g_frontExpectedRef&&x.section==g_frontExpectedSection&&x.start==0&&x.end==100000)return 1;return 0;}return -1;
}
void* DeleteOrderCommand(const ArmyTarget& army,unsigned id) {
    if(!id)return nullptr;void* command=((void* (__fastcall*)())(g_base+ExerciseRva(0x18402e0,0x18d0010)))();if(!command)return nullptr;
    ((void* (__fastcall*)(void*,void*,unsigned))(g_base+ExerciseRva(0x1838c10,0x18c89d0)))(command,(void*)army.object,id);uint64_t group=0;unsigned order=0;
    if(!ResearchObject((uintptr_t)command,ExerciseRva(0x2a0b138,0x2a84c20))||!Read((BYTE*)command+0x28,&group,8)||group!=army.id||!Read((BYTE*)command+0x30,&order,4)||order!=id){ConstructionRelease(command);return nullptr;}return command;
}
bool FrontlineDeletableRootExists(const ArmyTarget& army,unsigned targetId,bool& exists) {
    exists=false;if(!targetId)return true;
    for(unsigned offset:{0x98u,0xb0u}){
        uintptr_t roots=0;unsigned count=0;
        if(!Ptr((void*)(army.object+offset),roots)||!Read((void*)(army.object+offset+12),&count,4)||count>512)return false;
        for(unsigned i=0;i<count;++i){
            uintptr_t order=0,owner=0;unsigned type=0,oid=0;unsigned char aux=0,fb=0;
            if(!Ptr((void*)(roots+i*8),order)||!ResearchObject(order,ExerciseRva(0x2986718,0x2a026e8))||
               !Read((void*)(order+0x30),&type,4)||!Ptr((void*)(order+0x38),owner)||owner!=army.object||
               !Read((void*)(order+0x244),&oid,4)||!oid||!Read((void*)(order+0x299),&aux,1)||aux>1||
               !Read((void*)(order+0x298),&fb,1)||fb>1)return false;
            if(oid==targetId&&!aux&&(type==2||type==3||type==4||type==5||fb!=0)){exists=true;return true;}
        }
    }
    return true;
}
int FrontlineDelete(unsigned index,unsigned id) {
    MilitaryView view;std::vector<ArmyTarget> armies;if(!NativeAdapter_TimeCanControl()||!FrontlineBindings()||!MilitaryRead(view)||!ArmyTargets(view,armies)||!index||index>armies.size())return 0;
    auto& army=armies[index-1];bool found=false;if(!FrontlineDeletableRootExists(army,id,found)||!found)return 0;
    void* command=DeleteOrderCommand(army,id);if(!command)return 0;g_frontExpectedArmy=army.id;g_frontExpectedDelete=id;return ExerciseSubmit(command,ExerciseRva(0x2a0b138,0x2a84c20),ExerciseRva(0x184dc90,0x18def50));
}
int FrontlineDeleted() {MilitaryView view;std::vector<ArmyTarget> armies;if(!MilitaryRead(view)||!ArmyTargets(view,armies))return -1;for(const auto& a:armies)if(a.id==g_frontExpectedArmy){bool found=false;if(!FrontlineDeletableRootExists(a,g_frontExpectedDelete,found))return -1;return found?0:1;}return -1;}
bool OffensiveSignature(const MilitaryView&,uint64_t&);
bool FrontlineSignature(const MilitaryView& view,uint64_t& hash) {std::vector<ArmyTarget> armies;if(!FrontlineBindings()||!ArmyTargets(view,armies))return false;for(const auto& a:armies){std::vector<FrontRoot> roots;if(!FrontlineRoots(a,roots))return false;for(const auto& x:roots)hash=(hash^a.id^x.id^x.front^x.section^(uint64_t)x.start^(uint64_t)x.end^x.enabled)*1099511628211ull;}return OffensiveSignature(view,hash);}

bool PlanBindings() {
    DWORD type=0;
    if(AgentVersionNew(g_sha.c_str())) {
        return FrontlineBindings()&&ResearchType(type,".?AVCOrderExecuteCommand@@")&&type==A1194(0x2a85d60)&&
            ResearchFileSlot(type,9)==A1194(0x18defb0)&&ResearchFileSlot(type,10)==A1194(0x18d64a0)&&
            FrontlineCode(A1194(0x18d00e0))&&FrontlineCode(A1194(0x18c8c50))&&FrontlineCode(A1194(0x18defb0))&&FrontlineCode(A1194(0x18d64a0))&&
            FrontlineCode(A1194(0x10cd510))&&FrontlineCode(A1194(0x18e5d50));
    }
    return FrontlineBindings()&&ResearchType(type,".?AVCOrderExecuteCommand@@")&&type==0x2a0c330&&
        ResearchFileSlot(type,9)==0x184dce0&&ResearchFileSlot(type,10)==0x1846450&&
        FrontlineCode(0x18403b0)&&FrontlineCode(0x1838e80)&&FrontlineCode(0x184dce0)&&FrontlineCode(0x1846450)&&FrontlineCode(0x1047610);
}
bool PlanTarget(const MilitaryView&,const ArmyTarget&,unsigned,unsigned&);
void* PlanCommand(const ArmyTarget& army,unsigned id,unsigned enabled) {
    if(!id||enabled>1)return nullptr;
    void* command=((void* (__fastcall*)())(g_base+ExerciseRva(0x18403b0,0x18d00e0)))();if(!command)return nullptr;
    ((void* (__fastcall*)(void*,void*,unsigned,unsigned char,unsigned char))(g_base+ExerciseRva(0x1838e80,0x18c8c50)))(command,(void*)army.object,id,(unsigned char)enabled,0);
    uint64_t owner=0;unsigned order=0;unsigned char active=2,subordinate=1;
    if(!ResearchObject((uintptr_t)command,ExerciseRva(0x2a0c330,0x2a85d60))||!Read((BYTE*)command+0x28,&owner,8)||owner!=army.id||
       !Read((BYTE*)command+0x30,&order,4)||order!=id||!Read((BYTE*)command+0x34,&active,1)||active!=enabled||
       !Read((BYTE*)command+0x35,&subordinate,1)||subordinate){ConstructionRelease(command);return nullptr;}
    return command;
}
static uint64_t g_planArmy=0;static unsigned g_planOrder=0,g_planEnabled=0;
int PlanSet(unsigned index,unsigned id,unsigned enabled) {
    MilitaryView view;std::vector<ArmyTarget> armies;
    if(enabled>1||!id||!NativeAdapter_TimeCanControl()||!PlanBindings()||!MilitaryRead(view)||!ArmyTargets(view,armies)||!index||index>armies.size())return 0;
    auto& army=armies[index-1];if(!army.flat||army.training)return 0;unsigned active=0;if(!PlanTarget(view,army,id,active)||active==enabled)return 0;
    void* command=PlanCommand(army,id,enabled);if(!command)return 0;g_planArmy=army.id;g_planOrder=id;g_planEnabled=enabled;return ExerciseSubmit(command,ExerciseRva(0x2a0c330,0x2a85d60),ExerciseRva(0x184dce0,0x18defb0));
}

int PlanSelected() {
    MilitaryView view;std::vector<ArmyTarget> armies;if(!MilitaryRead(view)||!ArmyTargets(view,armies))return -1;
    for(const auto& a:armies)if(a.id==g_planArmy){unsigned active=0;if(!PlanTarget(view,a,g_planOrder,active))return -1;return active==g_planEnabled?1:0;}return -1;
}

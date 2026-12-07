struct ArmyLeaderTimedTrait {std::string key;int daysRemaining=0;};
struct ArmyLeaderRow {
    uint64_t id=0,army=0;uintptr_t object=0;unsigned rank=0;int maxDivisions=0,maxArmies=-1;bool canPromote=false;int attributes[4]={};std::string name;
    unsigned statusCode=0;int cooldownStartRaw=0,cooldownUntilRaw=0,cooldownRemainingHours=0;bool inCooldown=false,sick=false,wounded=false,traitsAvailable=false;
    std::vector<std::string> traits;std::vector<ArmyLeaderTimedTrait> timedTraits;
};
bool ArmyLeaderCode(DWORD fn,DWORD leaf=0){DWORD count=leaf?leaf:NativeFunctionBytes(fn,16384);return count&&TimeCode(fn,count);}
bool ArmyLeaderBindings() {
    DWORD type=0,manager=0,character=0,traitType=0;
    if(AgentVersionNew(g_sha.c_str())) {
        return ArmyAssignBindings()&&ResearchType(type,".?AVCSetArmyLeaderCommand@@")&&type==A1194(0x2a85e20)&&ResearchFileSlot(type,9)==A1194(0x18e0540)&&ResearchFileSlot(type,10)==A1194(0x18db330)&&
            ResearchType(type,".?AVCArmyLeader@@")&&type==A1194(0x29d2648)&&ResearchFileSlot(type,29)==A1194(0xc734c0)&&ResearchType(manager,".?AVCCountryCharacters@@")&&manager==A1194(0x2a06b48)&&ResearchType(character,".?AVCCharacter@@")&&
            ResearchType(traitType,".?AVCUnitLeaderTrait@@")&&traitType==A1194(0x29c28c0)&&
            ArmyLeaderCode(A1194(0x18d0c10))&&ArmyLeaderCode(A1194(0x18cb980))&&ArmyLeaderCode(A1194(0x18e0540))&&ArmyLeaderCode(A1194(0x18db330))&&ArmyLeaderCode(A1194(0xc41310))&&ArmyLeaderCode(A1194(0xc479f0),22)&&
            ArmyLeaderCode(A1194(0x13f8420))&&ArmyLeaderCode(A1194(0x1402830))&&ArmyLeaderCode(A1194(0xc74480),26)&&ArmyLeaderCode(A1194(0x2284870))&&ArmyLeaderCode(A1194(0xc6ad70))&&ArmyLeaderCode(A1194(0x253ecd0))&&
            ArmyLeaderCode(A1194(0x57bee0),196)&&ArmyLeaderCode(A1194(0x57c5f0))&&ArmyLeaderCode(A1194(0x581970))&&ArmyLeaderCode(A1194(0x581770))&&ArmyLeaderCode(A1194(0xc738f0))&&ArmyLeaderCode(A1194(0xc734c0),8)&&
            ArmyLeaderCode(A1194(0x6f70a0),12)&&ArmyLeaderCode(A1194(0x148da30),8);
    }
    return ArmyAssignBindings()&&ResearchType(type,".?AVCSetArmyLeaderCommand@@")&&type==0x2a0c3f8&&ResearchFileSlot(type,9)==0x184efb0&&ResearchFileSlot(type,10)==0x184b2e0&&
        ResearchType(type,".?AVCArmyLeader@@")&&type==0x2955ca8&&ResearchType(manager,".?AVCCountryCharacters@@")&&manager==0x298ae18&&ResearchType(character,".?AVCCharacter@@")&&
        ArmyLeaderCode(0x1840f30)&&ArmyLeaderCode(0x183bb90)&&ArmyLeaderCode(0x184efb0)&&ArmyLeaderCode(0x184b2e0)&&ArmyLeaderCode(0xbf5a20)&&ArmyLeaderCode(0xc267a0)&&
        ArmyLeaderCode(0x6ec010)&&ArmyLeaderCode(0x72dc10,5)&&ArmyLeaderCode(0xc1e440,26)&&ArmyLeaderCode(0x221f310)&&ArmyLeaderCode(0xc28200)&&ArmyLeaderCode(0x24bc260);
}
bool ArmyLeaderText(uintptr_t at,std::string& out) {
    NativeString text={};if(!Read((void*)at,&text,sizeof(text))||text.size>240||text.cap<text.size)return false;out.resize(text.size);return !text.size||Read(NativeString_Data(&text),out.data(),text.size);
}
struct ArmyLeaderScope {
    __declspec(align(16)) unsigned char raw[512]={};
    bool active=false;
    explicit ArmyLeaderScope(unsigned country) {
        if(!AgentVersionNew(g_sha.c_str()))return;
        ((void (__fastcall*)(void*))(g_base+A1194(0x57bee0)))(raw);
        ((void (__fastcall*)(void*,const unsigned*,unsigned char))(g_base+A1194(0x581970)))(raw,&country,1);
        active=true;
    }
    ~ArmyLeaderScope() {
        if(active)((void (__fastcall*)(void*))(g_base+A1194(0x57c5f0)))(raw);
    }
    ArmyLeaderScope(const ArmyLeaderScope&)=delete;
    ArmyLeaderScope& operator=(const ArmyLeaderScope&)=delete;
    bool Visible(uintptr_t leader,uint64_t characterRef) {
        if(!active)return true;
        uint64_t ref=characterRef;
        ((void (__fastcall*)(void*,const uint64_t*,unsigned char))(g_base+A1194(0x581770)))(raw,&ref,0);
        return ((unsigned char (__fastcall*)(void*,void*,unsigned char))(g_base+A1194(0xc738f0)))((void*)leader,raw,1)!=0;
    }
};
bool ArmyLeaderRoster(const MilitaryView& view,std::vector<ArmyLeaderRow>& out) {
    uintptr_t manager=0,owner=0,items=0;unsigned count=0;DWORD characterType=0;
    if(!ArmyLeaderBindings()||!ResearchType(characterType,".?AVCCharacter@@")||!Ptr((void*)(view.own.owner+0xff0),manager)||!ResearchObject(manager,ExerciseRva(0x298ae18,0x2a06b48))||!Ptr((void*)(manager+8),owner)||owner!=view.own.owner||
       !Ptr((void*)(manager+0x70),items)||!Read((void*)(manager+0x7c),&count,4)||count>4096)return false;
    int curRaw=0;
    if(AgentVersionNew(g_sha.c_str()))Read((void*)(view.own.state+NativeAdapter_Field(NFL_GD_RAW)),&curRaw,4);
    std::set<uint64_t> unique;ArmyLeaderScope scope(view.own.country);
    for(unsigned i=0;i<count;++i){uintptr_t leader=0,character=0;ArmyLeaderRow row;unsigned country=0,charCountry=0;uint64_t characterRef=0;
        if(!Ptr((void*)(items+i*8),leader)||!ResearchObject(leader,ExerciseRva(0x2955ca8,0x29d2648))||!Read((void*)(leader+8),&row.id,8)||!row.id||!unique.insert(row.id).second||
           !Read((void*)(leader+0x120),&country,4)||country!=view.own.country||!Read((void*)(leader+0xe7c),&row.rank,4)||row.rank>1||!Read((void*)(leader+0xe70),&row.maxDivisions,4)||!Read((void*)(leader+0xe74),&row.maxArmies,4))return false;
        long long cpRaw=0;if(Read((void*)(view.own.owner+0x1f0),&cpRaw,8))row.canPromote=(row.rank==1&&cpRaw>=4000000LL);
        character=(uintptr_t)((void* (__fastcall*)(void*))(g_base+ExerciseRva(0xc1e440,0xc74480)))((void*)leader);
        if(!ResearchObject(character,characterType)||!Read((void*)(character+0x68),&charCountry,4)||charCountry!=view.own.country||!Read((void*)(character+8),&characterRef,8))return false;
        uint64_t stored=0;if(!Read((void*)(leader+0xf48),&stored,8)||stored!=characterRef||!Read((void*)(leader+0x1048),&row.army,8))return false;
        row.object=leader;for(unsigned j=0;j<4;++j)if(!Read((void*)(leader+0xf58+j*0x10),&row.attributes[j],4)||row.attributes[j]<0||row.attributes[j]>1000)return false;
        if(AgentVersionNew(g_sha.c_str())) {
            row.traitsAvailable=true;
            unsigned stCode=0;int cStart=0,cUntil=0;
            if(Read((void*)(leader+0xe84),&stCode,4)&&stCode<=5) {
                row.statusCode=stCode;
                row.inCooldown=(stCode!=0);
                if(Read((void*)(leader+0xe90),&cStart,4))row.cooldownStartRaw=cStart;
                if(Read((void*)(leader+0xea8),&cUntil,4))row.cooldownUntilRaw=cUntil;
                if(stCode!=0&&curRaw>0&&cUntil>curRaw&&(cUntil-curRaw)<=24*3650) {
                    row.cooldownRemainingHours=cUntil-curRaw;
                }
                if(stCode==2)row.wounded=true;
            }
            std::map<uintptr_t,std::string> traitKeys;
            uintptr_t traitPtr=0;unsigned traitCnt=0;
            if(Ptr((void*)(leader+0xdc8),traitPtr)&&Read((void*)(leader+0xdd4),&traitCnt,4)&&traitCnt<=128&&(!traitCnt||traitPtr)) {
                for(unsigned ti=0;ti<traitCnt;++ti) {
                    uintptr_t tp=0;std::string key;
                    if(!Ptr((void*)(traitPtr+(size_t)ti*8),tp)||!tp||!ResearchObject(tp,A1194(0x29c28c0))||!ArmyLeaderText(tp+0x10,key)||key.empty())continue;
                    traitKeys[tp]=key;
                    row.traits.push_back(key);
                    if(key=="sick")row.sick=true;
                    if(key=="wounded")row.wounded=true;
                }
            }
            uintptr_t timedPtr=0;unsigned timedCnt=0;
            if(Ptr((void*)(leader+0xde0),timedPtr)&&Read((void*)(leader+0xdec),&timedCnt,4)&&timedCnt<=64&&(!timedCnt||timedPtr)) {
                for(unsigned ti=0;ti<timedCnt;++ti) {
                    uintptr_t tp=0;int daysRem=0;std::string key;
                    if(!Ptr((void*)(timedPtr+(size_t)ti*16),tp)||!tp||!Read((void*)(timedPtr+(size_t)ti*16+8),&daysRem,4))continue;
                    auto it=traitKeys.find(tp);
                    if(it!=traitKeys.end())key=it->second;
                    else if(!ResearchObject(tp,A1194(0x29c28c0))||!ArmyLeaderText(tp+0x10,key)||key.empty())continue;
                    if(daysRem<0||daysRem>3650)daysRem=0;
                    row.timedTraits.push_back({key,daysRem});
                    if(key=="sick")row.sick=true;
                    if(key=="wounded")row.wounded=true;
                }
            }
        }
        if(!scope.Visible(leader,characterRef))continue;
        out.push_back(std::move(row));}
    std::sort(out.begin(),out.end(),[](const ArmyLeaderRow& a,const ArmyLeaderRow& b){return a.id<b.id;});return true;
}
bool ArmyLeaderSourceOwned(const MilitaryView& view,const ArmyLeaderRow& row) {
    if(!row.army)return true;
    uintptr_t source=(uintptr_t)((void* (__fastcall*)(const uint64_t*))(g_base+ExerciseRva(0x221f310,0x2284870)))(&row.army);unsigned country=0;
    bool validGroup=ResearchObject(source,ExerciseRva(0x29522b0,0x29cedc0))||(AgentVersionNew(g_sha.c_str())&&ResearchObject(source,A1194(0x29cee58)));
    return validGroup&&Read((void*)(source+0x3c),&country,4)&&country==view.own.country;
}
void* ArmyLeaderCommand(uintptr_t leader,uint64_t leaderId,const ArmyTarget& army) {
    void* command=((void* (__fastcall*)())(g_base+ExerciseRva(0x1840f30,0x18d0c10)))();if(!command)return nullptr;
    ((void* (__fastcall*)(void*,void*,void*,unsigned char))(g_base+ExerciseRva(0x183bb90,0x18cb980)))(command,(void*)leader,(void*)army.object,0);
    uint64_t a=0,b=0;unsigned char mode=1;
    if(!ResearchObject((uintptr_t)command,ExerciseRva(0x2a0c3f8,0x2a85e20))||!Read((BYTE*)command+0x28,&a,8)||a!=leaderId||!Read((BYTE*)command+0x30,&b,8)||b!=army.id||!Read((BYTE*)command+0x38,&mode,1)||mode){ConstructionRelease(command);return nullptr;}return command;
}
static uint64_t g_leaderQuoteWorld=0,g_leaderQuoteRevision=0,g_leaderQuoteArmy=0;static unsigned g_leaderQuoteCountry=0;static bool g_leaderQuoteRemove=false;static std::vector<uint64_t> g_leaderQuoteIds;
static const char* ArmyLeaderStatusName(unsigned code) {
    static const char* const kNames[6]={"no_cooldown","reassigned","harmed","forced_into_hiding","deployed","withdrawing"};
    return code<6?kNames[code]:"unknown";
}
void ArmyLeaderRowJson(FILE* file,const ArmyLeaderRow& row) {
    fprintf(file,"{\"id\":\"%016llx\",\"name\":",row.id);ResearchJsonString(file,row.name);
    fprintf(file,",\"rank\":\"%s\",\"rank_code\":%u,\"max_divisions\":%d,\"max_armies\":%d,\"can_promote\":%s,\"assigned_army_ref\":\"%016llx\"",row.rank==0?"field_marshal":"general",row.rank,row.maxDivisions,row.maxArmies,row.canPromote?"true":"false",row.army);
    fprintf(file,",\"status_code\":%u,\"cooldown_status\":\"%s\",\"in_cooldown\":%s,\"cooldown_remaining_hours\":%d,\"cooldown_remaining_days\":%.2f,\"is_sick\":%s,\"is_wounded\":%s,\"available_now\":%s",
            row.statusCode,ArmyLeaderStatusName(row.statusCode),row.inCooldown?"true":"false",row.cooldownRemainingHours,(double)row.cooldownRemainingHours/24.0,row.sick?"true":"false",row.wounded?"true":"false",(!row.army&&!row.inCooldown)?"true":"false");
    fprintf(file,",\"traits\":[");
    for(size_t ti=0;ti<row.traits.size();++ti){if(ti)fputc(',',file);ResearchJsonString(file,row.traits[ti]);}
    fprintf(file,"],\"timed_traits\":[");
    for(size_t ti=0;ti<row.timedTraits.size();++ti){if(ti)fputc(',',file);fprintf(file,"{\"key\":");ResearchJsonString(file,row.timedTraits[ti].key);fprintf(file,",\"days_remaining\":%d}",row.timedTraits[ti].daysRemaining);}
    fprintf(file,"],\"attributes\":[");
    for(unsigned j=0;j<4;++j){std::string key;ConstructionName(0x38c9+j,key);fprintf(file,"%s{\"key\":",j?",":"");ResearchJsonString(file,key);fprintf(file,",\"value\":%d}",row.attributes[j]);}
    fprintf(file,"],\"traits_available\":%s,\"full_modifier_prediction_available\":%s}",row.traitsAvailable?"true":"false",row.traitsAvailable?"true":"false");
}
int ArmyLeaderOptions(const char* path,unsigned index,uint64_t world,uint64_t revision) {
    g_leaderQuoteWorld=0;g_leaderQuoteRemove=false;g_leaderQuoteIds.clear();MilitaryView view;std::vector<ArmyTarget> armies;std::vector<ArmyLeaderRow> leaders;
    if(!MilitaryRead(view)||!ArmyTargets(view,armies)||!index||index>armies.size()||!ArmyLeaderRoster(view,leaders))return 0;const auto& army=armies[index-1];if(!army.flat)return 0;
    std::vector<ArmyLeaderRow> allowed;for(auto& row:leaders){if(!ArmyLeaderSourceOwned(view,row))continue;void* command=ArmyLeaderCommand(row.object,row.id,army);if(!command)return 0;bool can=((unsigned char (__fastcall*)(void*,void*))(g_base+ExerciseRva(0x184efb0,0x18e0540)))(command,nullptr)!=0;ConstructionRelease(command);if(!can)continue;
        if(!ArmyLeaderText(row.object+0x40,row.name)||row.name.empty())if(!ArmyLeaderText(row.object+0x20,row.name)||row.name.empty())return 0;allowed.push_back(std::move(row));}
    bool removable=false;if(army.leader){void* command=ArmyLeaderCommand(0,0,army);if(!command)return 0;removable=((unsigned char (__fastcall*)(void*,void*))(g_base+ExerciseRva(0x184efb0,0x18e0540)))(command,nullptr)!=0;ConstructionRelease(command);}
    ArmyLeaderRow current;bool hasCurrent=false;if(army.leader){for(auto& row:leaders)if(row.id==army.leader){current=row;hasCurrent=true;break;}if(!hasCurrent||!ArmyLeaderText(current.object+0x40,current.name))return 0;if(current.name.empty()&&(!ArmyLeaderText(current.object+0x20,current.name)||current.name.empty()))return 0;}
    FILE* file=nullptr;if(fopen_s(&file,path,"wb")||!file)return 0;
    fprintf(file,"{\"available\":true,\"catalog_complete\":true,\"scope\":\"own_country_army_roster_original_check_for_target\",\"army_index\":%u,\"army_id\":\"%016llx\",\"current_leader_ref\":\"%016llx\",\"can_remove\":%s,\"current_leader\":",index,army.id,army.leader,removable?"true":"false");
    if(hasCurrent)ArmyLeaderRowJson(file,current);else fprintf(file,"null");fprintf(file,",\"candidates\":[");
    for(size_t i=0;i<allowed.size();++i){fprintf(file,"%s{\"index\":%u,\"leader\":",i?",":"",(unsigned)i+1);ArmyLeaderRowJson(file,allowed[i]);fprintf(file,"}");g_leaderQuoteIds.push_back(allowed[i].id);}fprintf(file,"]}");if(fclose(file))return 0;
    g_leaderQuoteWorld=world;g_leaderQuoteRevision=revision;g_leaderQuoteArmy=army.id;g_leaderQuoteCountry=view.own.country;g_leaderQuoteRemove=removable;return 1;
}
bool ArmyLeaderQuoteValid(uint64_t world,uint64_t revision,uint64_t expectedWorld,uint64_t expectedRevision){return world&&world==expectedWorld&&revision==expectedRevision;}
static uint64_t g_leaderExpectedArmy=0,g_leaderExpectedId=0;
int ArmyLeaderAssign(unsigned armyIndex,unsigned choice,uint64_t world,uint64_t revision) {
    MilitaryView view;std::vector<ArmyTarget> armies;std::vector<ArmyLeaderRow> leaders;
    if(!ArmyLeaderQuoteValid(world,revision,g_leaderQuoteWorld,g_leaderQuoteRevision)||!MilitaryRead(view)||view.own.country!=g_leaderQuoteCountry||!ArmyTargets(view,armies)||!armyIndex||armyIndex>armies.size()||!ArmyLeaderRoster(view,leaders)||choice>g_leaderQuoteIds.size())return 0;
    auto& army=armies[armyIndex-1];if(army.id!=g_leaderQuoteArmy||!army.flat)return 0;
    uintptr_t object=0;uint64_t id=choice?g_leaderQuoteIds[choice-1]:0;if(id){auto found=std::find_if(leaders.begin(),leaders.end(),[&](const ArmyLeaderRow& x){return x.id==id;});if(found==leaders.end()||!ArmyLeaderSourceOwned(view,*found))return 0;object=found->object;}else if(!army.leader||!g_leaderQuoteRemove)return 0;
    void* command=ArmyLeaderCommand(object,id,army);if(!command)return 0;g_leaderExpectedArmy=army.id;g_leaderExpectedId=id;return ExerciseSubmit(command,ExerciseRva(0x2a0c3f8,0x2a85e20),ExerciseRva(0x184efb0,0x18e0540));
}
int ArmyLeaderAssigned() {
    MilitaryView view;std::vector<ArmyTarget> armies;if(!MilitaryRead(view)||!ArmyTargets(view,armies))return -1;for(const auto& a:armies)if(a.id==g_leaderExpectedArmy)return a.leader==g_leaderExpectedId?1:0;return -1;
}
bool ArmyLeaderSignature(const MilitaryView& view,uint64_t& hash) {
    std::vector<ArmyLeaderRow> rows;if(!ArmyLeaderRoster(view,rows))return false;for(const auto& x:rows){hash=(hash^x.id^x.army^x.rank^(uint64_t)x.maxDivisions^(uint64_t)x.maxArmies^(x.canPromote?1ull:0ull)^(uint64_t)x.statusCode^(uint64_t)(unsigned)x.cooldownUntilRaw)*1099511628211ull;for(int v:x.attributes)hash=(hash^(uint64_t)v)*1099511628211ull;for(const auto& tr:x.traits)for(unsigned char ch:tr)hash=(hash^ch)*1099511628211ull;}return true;
}

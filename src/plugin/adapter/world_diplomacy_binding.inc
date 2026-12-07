static unsigned g_callAllyCountry=0,g_callAllyTarget=0,g_callAllyEnemy=0;
static bool g_callAllySent=false;
struct CallAllyPendingEntry {unsigned ally=0,enemy=0;int raw=0;};
static std::vector<CallAllyPendingEntry> g_callAllyPending;
bool WorldDiplomacyBindings() {
    if(!AgentVersionNew(g_sha.c_str())||!DiplomacyBindings()||!PoliticsBindings()||!WarPairBindings())return false;
    DWORD callAlly=0,faction=0,party=0,ideoGrp=0,ideo=0,techStatus=0;
    if(!ResearchType(callAlly,".?AVCCallAllyAction@@")||callAlly!=A1194(0x2a084d0)||
       !ResearchType(faction,".?AVCFaction@NFactions@@")||faction!=A1194(0x29e2b58)||
       !ResearchType(party,".?AVCPoliticalParty@@")||party!=A1194(0x2a1a6e0)||
       !ResearchType(ideoGrp,".?AVCIdeologyGroup@@")||ideoGrp!=A1194(0x29ba288)||
       !ResearchType(ideo,".?AVCIdeology@@")||ideo!=A1194(0x29ba2d8)||
       !ResearchType(techStatus,".?AVCTechnologyStatus@@")||techStatus!=A1194(0x29f1860))return false;
    const DWORD funcs[]={A1194(0x117fd00),A1194(0x11b8d40),A1194(0x11c22b0),A1194(0x11c2420),A1194(0x118b230),A1194(0xd87020),A1194(0xd9ce40),A1194(0xf5dd30),A1194(0x3f89b0)};
    for(DWORD fn:funcs)if(!TimeCode(fn,32))return false;
    return LoadedTable(A1194(0x27963d0))&&LoadedTable(A1194(0x2796400));
}
bool DiplomacyCountryIndex(const ResearchView& own,unsigned countryId,int& outIndex) {
    outIndex=-1;
    uintptr_t indices=0;int count=0;
    if(!countryId||countryId>32767||!Ptr((void*)(own.state+0x340),indices)||
       !Read((void*)(own.state+0x31c),&count,4)||count<=0||count>4096)return false;
    int idx=-1;
    if(!Read((void*)(indices+(size_t)countryId*4),&idx,4)||idx<0||idx>=count)return false;
    outIndex=idx;
    return true;
}
bool DiplomacyRelationEntry(const ResearchView& own,uintptr_t countryObj,unsigned otherId,uintptr_t& outEntry) {
    outEntry=0;
    int idx=-1;
    if(!DiplomacyCountryIndex(own,otherId,idx))return false;
    uintptr_t dip=0,rels=0;int relCount=0;
    if(!Ptr((void*)(countryObj+0xf88),dip)||!ResearchObject(dip,A1194(0x29de5e8))||
       !Read((void*)(dip+0x14),&relCount,4)||idx>=relCount||relCount>4096||
       !Ptr((void*)(dip+8),rels)||!Ptr((void*)(rels+(size_t)idx*8),outEntry)||
       !ResearchObject(outEntry,A1194(0x29dd490)))return false;
    return true;
}
bool DiplomacyCountriesAtWar(const ResearchView& own,uintptr_t countryA,unsigned countryBId,bool& atWar) {
    atWar=false;
    uintptr_t entry=0,war=0;unsigned char inactive=1;
    if(!DiplomacyRelationEntry(own,countryA,countryBId,entry)||!Ptr((void*)(entry+0x2e8),war))return false;
    if(!war)return true;
    if(!ResearchObject(war,A1194(0x29dcc08))||!Read((void*)(war+0x49),&inactive,1)||inactive>1)return false;
    atWar=!inactive;
    return true;
}
struct CountryFactionInfo {bool inFaction=false,isLeader=false;unsigned leaderId=0;std::string key,leaderTag;std::vector<unsigned> memberIds;};
bool DiplomacyReadFaction(const ResearchView& own,uintptr_t countryObj,unsigned selfId,CountryFactionInfo& info) {
    info={};
    uintptr_t dip=0,fac=0,members=0;unsigned count=0;
    if(!Ptr((void*)(countryObj+0xf88),dip)||!ResearchObject(dip,A1194(0x29de5e8))||!Ptr((void*)(dip+0x2d8),fac))return false;
    if(!fac)return true;
    if(!ResearchObject(fac,A1194(0x29e2b58))||!PoliticsText(fac+0x18,info.key)||
       !Ptr((void*)(fac+0x58),members)||!Read((void*)(fac+0x64),&count,4)||count>512)return false;
    info.inFaction=true;
    for(unsigned i=0;i<count;++i) {
        uintptr_t m=0;unsigned mid=0;
        if(!Ptr((void*)(members+(size_t)i*8),m)||!m||!ResearchObject(m,A1194(0x2864730))||!Read((void*)(m+8),&mid,4)||!mid)continue;
        if(i==0){info.leaderId=mid;info.isLeader=(mid==selfId);TradeTag(own,mid,info.leaderTag);}
        info.memberIds.push_back(mid);
    }
    return true;
}
bool DiplomacyFactionMemberIds(const ResearchView& own,std::set<unsigned>& outIds) {
    outIds.clear();
    CountryFactionInfo fac;
    if(!DiplomacyReadFaction(own,own.owner,own.country,fac)||!fac.inFaction)return false;
    outIds.insert(fac.memberIds.begin(),fac.memberIds.end());
    return true;
}
void* DiplomacyBuildCallAlly(const ResearchView& own,unsigned allyId,unsigned enemyId) {
    if(!WorldDiplomacyBindings()||!own.country||!allyId||!enemyId||allyId==own.country||enemyId==own.country||allyId==enemyId)return nullptr;
    int raw=0;
    if(!Read((void*)(own.state+NativeAdapter_Field(NFL_GD_RAW)),&raw,4)||raw<=0)return nullptr;
    struct CallAllyDateBox {void* vt1;int raw;int pad;void* vt2;};
    CallAllyDateBox dateBox={(void*)(g_base+A1194(0x27963d0)),raw,0,(void*)(g_base+A1194(0x2796400))};
    void* action=nullptr;
    ((void* (__fastcall*)(void**,const unsigned*,const unsigned*,const unsigned*,const void*))(g_base+A1194(0x117fd00)))(&action,&own.country,&allyId,&enemyId,&dateBox);
    if(!action||!ResearchObject((uintptr_t)action,A1194(0x2a084d0))){if(action)((void (__fastcall*)(void*,unsigned))(*(void***)action)[0])(action,1);return nullptr;}
    return action;
}
bool DiplomacyCanCallAlly(const ResearchView& own,unsigned allyId,unsigned enemyId) {
    void* action=DiplomacyBuildCallAlly(own,allyId,enemyId);
    if(!action)return false;
    bool ok=((unsigned char (__fastcall*)(void*))(g_base+A1194(0x11c22b0)))(action)!=0;
    if(ok)ok=((unsigned char (__fastcall*)(void*,void*,int))(*(void***)action)[39])(action,nullptr,0)!=0;
    ((void (__fastcall*)(void*,unsigned))(*(void***)action)[0])(action,1);
    return ok;
}
bool DiplomacyCallAllyQueued(uintptr_t allyObj,unsigned senderId,unsigned allyId) {
    uintptr_t ai=0,items=0;unsigned count=0;
    if(!allyObj||!Ptr((void*)(allyObj+0xff8),ai)||!ai)return false;
    if(!Ptr((void*)(ai+8),items)||!Read((void*)(ai+0x14),&count,4)||count>1024||(count&&!items))return false;
    for(unsigned i=0;i<count;++i) {
        uintptr_t wrap=0,act=0;unsigned kind=0,fromId=0,toId=0;
        if(!Ptr((void*)(items+(size_t)i*8),wrap)||!wrap)continue;
        if(!Ptr((void*)(wrap+0x18),act)||!act||!ResearchObject(act,A1194(0x2a084d0)))continue;
        if(!Read((void*)(act+8),&kind,4)||kind!=0x2fc9)continue;
        if(!Read((void*)(act+0x14),&fromId,4)||!Read((void*)(act+0x1c),&toId,4))continue;
        if(fromId==senderId&&toId==allyId)return true;
    }
    return false;
}
int DiplomacyCallAlly(unsigned allyId,unsigned enemyId) {
    ResearchView own;
    if(!NativeAdapter_TimeCanControl()||!WorldDiplomacyBindings()||!ResearchCurrent(own))return 0;
    void* action=DiplomacyBuildCallAlly(own,allyId,enemyId);
    if(!action)return 0;
    bool allowed=((unsigned char (__fastcall*)(void*))(g_base+A1194(0x11c22b0)))(action)!=0;
    if(allowed)allowed=((unsigned char (__fastcall*)(void*,void*,int))(*(void***)action)[39])(action,nullptr,0)!=0;
    if(!allowed){((void (__fastcall*)(void*,unsigned))(*(void***)action)[0])(action,1);return 0;}
    void* cmd=WarWrap(action);
    if(!cmd)return 0;
    if(g_callAllyCountry!=own.country){g_callAllyPending.clear();}
    g_callAllyCountry=own.country;g_callAllyTarget=allyId;g_callAllyEnemy=enemyId;g_callAllySent=true;
    return ExerciseSubmit(cmd,A1194(0x2a073c8),A1194(0x11c2420));
}
int DiplomacyCallAllyConfirmed(unsigned allyId,unsigned enemyId) {
    ResearchView own;uintptr_t allyObj=0;
    if(!g_callAllySent||allyId!=g_callAllyTarget||enemyId!=g_callAllyEnemy||!WorldDiplomacyBindings()||!ResearchCurrent(own)||own.country!=g_callAllyCountry)return -1;
    if(!WarCountry(own,allyId,allyObj))return -1;
    bool atWar=false;
    if((DiplomacyCountriesAtWar(own,allyObj,enemyId,atWar)&&atWar) || !DiplomacyCanCallAlly(own,allyId,enemyId))return 1;
    if(DiplomacyCallAllyQueued(allyObj,own.country,allyId)) {
        int curRaw=0;Read((void*)(own.state+NativeAdapter_Field(NFL_GD_RAW)),&curRaw,4);
        bool exists=false;
        for(auto& pe:g_callAllyPending)if(pe.ally==allyId&&pe.enemy==enemyId){pe.raw=curRaw;exists=true;break;}
        if(!exists)g_callAllyPending.push_back({allyId,enemyId,curRaw});
        return 1;
    }
    return 0;
}
void DiplomacyFactionsAndAlliesJson(FILE* f,const ResearchView& own,const std::vector<DiplomacyRow>& rows) {
    if(!WorldDiplomacyBindings()){fprintf(f,",\"call_ally_available\":false,\"faction\":{\"available\":false},\"allies_in_war\":[],\"callable_allies\":[],\"pending_call_allies\":[]");return;}
    CountryFactionInfo fac;
    bool hasFac=DiplomacyReadFaction(own,own.owner,own.country,fac);
    std::set<unsigned> facMemberSet(fac.memberIds.begin(),fac.memberIds.end());
    std::vector<DiplomacyRow> enemies;
    std::vector<DiplomacyRow> potentialAllies;
    for(const auto& r:rows) {
        bool war=false;
        if(DiplomacyCountriesAtWar(own,own.owner,r.id,war)&&war)enemies.push_back(r);
        else potentialAllies.push_back(r);
    }
    struct AllyWarInfo {unsigned id;std::string tag;bool inFaction;};
    std::vector<AllyWarInfo> alliesInWar;
    std::set<unsigned> alliesInWarIds;
    for(const auto& r:potentialAllies) {
        uintptr_t otherObj=0;
        if(!WarCountry(own,r.id,otherObj))continue;
        bool fightingEnemy=false;
        for(const auto& e:enemies) {
            bool w=false;
            if(DiplomacyCountriesAtWar(own,otherObj,e.id,w)&&w){fightingEnemy=true;break;}
        }
        if(fightingEnemy){alliesInWarIds.insert(r.id);alliesInWar.push_back({r.id,r.tag,facMemberSet.count(r.id)>0});}
    }
    uintptr_t dip=0;int overlordId=0;std::string overlordTag;
    if(Ptr((void*)(own.owner+0xf88),dip)&&ResearchObject(dip,A1194(0x29de5e8)))Read((void*)(dip+0x188),&overlordId,4);
    if(overlordId>0)TradeTag(own,(unsigned)overlordId,overlordTag);
    fprintf(f,",\"call_ally_available\":true,\"overlord\":");
    if(overlordId>0){fprintf(f,"{\"country_id\":%d,\"tag\":",overlordId);ResearchJsonString(f,overlordTag);fprintf(f,"}");}else fprintf(f,"null");
    fprintf(f,",\"faction\":");
    if(!hasFac)fprintf(f,"{\"available\":false}");
    else if(!fac.inFaction)fprintf(f,"{\"available\":true,\"in_faction\":false}");
    else {
        fprintf(f,"{\"available\":true,\"in_faction\":true,\"is_leader\":%s,\"key\":",fac.isLeader?"true":"false");
        ResearchJsonString(f,fac.key);EmitJsonLocalized(f,"name",fac.key);
        fprintf(f,",\"leader_country_id\":%u,\"leader_tag\":",fac.leaderId);ResearchJsonString(f,fac.leaderTag);
        fprintf(f,",\"members\":[");
        for(size_t i=0;i<fac.memberIds.size();++i) {
            std::string mtag;TradeTag(own,fac.memberIds[i],mtag);
            fprintf(f,"%s{\"country_id\":%u,\"tag\":",i?",":"",fac.memberIds[i]);ResearchJsonString(f,mtag);
            EmitJsonLocalized(f,"name",mtag);
            fprintf(f,",\"in_war\":%s}",(fac.memberIds[i]==own.country||alliesInWarIds.count(fac.memberIds[i]))?"true":"false");
        }
        fprintf(f,"]}");
    }
    fprintf(f,",\"allies_in_war\":[");
    for(size_t i=0;i<alliesInWar.size();++i) {
        fprintf(f,"%s{\"country_id\":%u,\"tag\":",i?",":"",alliesInWar[i].id);ResearchJsonString(f,alliesInWar[i].tag);
        EmitJsonLocalized(f,"name",alliesInWar[i].tag);
        fprintf(f,",\"in_same_faction\":%s}",alliesInWar[i].inFaction?"true":"false");
    }
    fprintf(f,"]");
    std::vector<unsigned> guarGiven,guarBy;
    for(const auto& r:rows) {
        uintptr_t entry=0,gGiven=0,gBy=0;
        if(!DiplomacyRelationEntry(own,own.owner,r.id,entry))continue;
        if(Ptr((void*)(entry+0x290),gGiven)&&gGiven)guarGiven.push_back(r.id);
        if(Ptr((void*)(entry+0x298),gBy)&&gBy)guarBy.push_back(r.id);
    }
    fprintf(f,",\"guarantees_given\":[");
    for(size_t i=0;i<guarGiven.size();++i){std::string t;TradeTag(own,guarGiven[i],t);fprintf(f,"%s{\"country_id\":%u,\"tag\":",i?",":"",guarGiven[i]);ResearchJsonString(f,t);fprintf(f,"}");}
    fprintf(f,"],\"guaranteed_by\":[");
    for(size_t i=0;i<guarBy.size();++i){std::string t;TradeTag(own,guarBy[i],t);fprintf(f,"%s{\"country_id\":%u,\"tag\":",i?",":"",guarBy[i]);ResearchJsonString(f,t);fprintf(f,"}");}
    int curRaw=0;Read((void*)(own.state+NativeAdapter_Field(NFL_GD_RAW)),&curRaw,4);
    if(g_callAllyCountry!=own.country){g_callAllyPending.clear();}
    std::vector<CallAllyPendingEntry> activePending;
    for(const auto& pe:g_callAllyPending) {
        uintptr_t allyObj=0;
        if(curRaw<pe.raw || curRaw>=pe.raw+48)continue;
        if(!WarCountry(own,pe.ally,allyObj))continue;
        bool atWar=false;
        if(DiplomacyCountriesAtWar(own,allyObj,pe.enemy,atWar)&&atWar)continue;
        if(!DiplomacyCanCallAlly(own,pe.ally,pe.enemy)&&!DiplomacyCallAllyQueued(allyObj,own.country,pe.ally))continue;
        activePending.push_back(pe);
    }
    g_callAllyPending=activePending;
    auto isPending=[&](unsigned aid,unsigned eid){
        for(const auto& pe:g_callAllyPending)if(pe.ally==aid&&pe.enemy==eid)return true;
        return false;
    };
    fprintf(f,"],\"callable_allies\":[");
    unsigned emitted=0;
    for(const auto& a:potentialAllies) {
        for(const auto& e:enemies) {
            if(isPending(a.id,e.id)||!DiplomacyCanCallAlly(own,a.id,e.id))continue;
            fprintf(f,"%s{\"ally_country_id\":%u,\"ally_tag\":",emitted++?",":"",a.id);ResearchJsonString(f,a.tag);
            EmitJsonLocalized(f,"ally_name",a.tag);
            fprintf(f,",\"enemy_country_id\":%u,\"enemy_tag\":",e.id);ResearchJsonString(f,e.tag);
            EmitJsonLocalized(f,"enemy_name",e.tag);fprintf(f,"}");
        }
    }
    fprintf(f,"],\"pending_call_allies\":[");
    for(size_t i=0;i<g_callAllyPending.size();++i) {
        const auto& pe=g_callAllyPending[i];
        std::string atag,etag;TradeTag(own,pe.ally,atag);TradeTag(own,pe.enemy,etag);
        fprintf(f,"%s{\"ally_country_id\":%u,\"ally_tag\":",i?",":"",pe.ally);ResearchJsonString(f,atag);
        EmitJsonLocalized(f,"ally_name",atag);
        fprintf(f,",\"enemy_country_id\":%u,\"enemy_tag\":",pe.enemy);ResearchJsonString(f,etag);
        EmitJsonLocalized(f,"enemy_name",etag);fprintf(f,"}");
    }
    fprintf(f,"]");
}
bool WorldReadTechKey(uintptr_t techItem,std::string& key) {
    key.clear();
    uintptr_t subPtr=0,firstSub=0;
    if(Ptr((void*)(techItem+0x68),subPtr)&&subPtr&&Ptr((void*)subPtr,firstSub)&&firstSub&&PoliticsText(firstSub+0x18,key))return true;
    return false;
}
bool WorldJson(const char* path) {
    ResearchView own;
    if(!path||!WorldDiplomacyBindings()||!ResearchCurrent(own))return false;
    uintptr_t items=0;unsigned count=0;DWORD type=0;
    if(!ResearchType(type,".?AVCCountry@@")||type!=A1194(0x2864730)||
       !Ptr((void*)(own.state+0x310),items)||!Read((void*)(own.state+0x31c),&count,4)||count>512)return false;
    struct WorldCountry {unsigned id=0;uintptr_t obj=0;std::string tag;};
    std::vector<WorldCountry> countries;
    for(unsigned i=0;i<count;++i) {
        uintptr_t c=0;unsigned cid=0;int exists=0;std::string tag;
        if(!Ptr((void*)(items+(size_t)i*8),c)||!c)continue;
        if(!ResearchObject(c,type)||!Read((void*)(c+8),&cid,4)||!cid||cid>32767||
           !Read((void*)(c+0x484),&exists,4)||exists<=0||!TradeTag(own,cid,tag))continue;
        countries.push_back({cid,c,tag});
    }
    FILE* f=nullptr;
    if(fopen_s(&f,path,"wb")||!f)return false;
    std::string lang;
    LocalizationLanguage(lang);
    fprintf(f,"{\"available\":true,\"scope\":\"world_public_political_spirits_modifiers_tech_no_hidden_military\",\"language\":");
    if(!lang.empty())ResearchJsonString(f,lang);else fprintf(f,"null");
    fprintf(f,",\"player_country_id\":%u,\"country_count\":%u,\"countries\":[",own.country,(unsigned)countries.size());
    for(size_t idx=0;idx<countries.size();++idx) {
        const auto& wc=countries[idx];
        fprintf(f,"%s{\"country_id\":%u,\"tag\":",idx?",":"",wc.id);ResearchJsonString(f,wc.tag);
        EmitJsonLocalized(f,"name",wc.tag);
        fprintf(f,",\"is_player\":%s",wc.id==own.country?"true":"false");
        unsigned capSt=0;
        if(AgentVersionNew(g_sha.c_str())&&Read((void*)(wc.obj+0x1018),&capSt,4)&&capSt>0&&capSt<100000) {
            fprintf(f,",\"capital_state_id\":%u",capSt);
        }
        if(PoliticsBindings()) {
            long long stab=0,ws=0;
            ((void* (__fastcall*)(void*,long long*,void*))(g_base+PoliticsVersion(0x6f8750,0x740530)))((void*)wc.obj,&stab,nullptr);
            ((void* (__fastcall*)(void*,long long*,void*))(g_base+PoliticsVersion(0x6f9e70,0x741c50)))((void*)wc.obj,&ws,nullptr);
            if(stab>=0&&stab<=100000)fprintf(f,",\"stability_raw\":\"%lld\"",stab);
            if(ws>=0&&ws<=100000)fprintf(f,",\"war_support_raw\":\"%lld\"",ws);
        }
        uintptr_t pol=0,party=0,grp=0,sub=0;
        std::string partyKey,grpKey,subKey;
        if(Ptr((void*)(wc.obj+0xf90),pol)&&ResearchObject(pol,A1194(0x29ccb08))) {
            if(Ptr((void*)(pol+0xd0),party)&&ResearchObject(party,A1194(0x2a1a6e0))) {
                PoliticsText(party+0x28,partyKey);
                if(Ptr((void*)(party+0x18),grp)&&ResearchObject(grp,A1194(0x29ba288)))PoliticsText(grp+0x18,grpKey);
                if(Ptr((void*)(party+0x10),sub)&&ResearchObject(sub,A1194(0x29ba2d8)))PoliticsText(sub+0x10,subKey);
            }
        }
        fprintf(f,",\"ideology_group\":");if(!grpKey.empty())ResearchJsonString(f,grpKey);else fprintf(f,"null");
        EmitJsonLocalized(f,"ideology_name",grpKey);
        fprintf(f,",\"sub_ideology\":");if(!subKey.empty())ResearchJsonString(f,subKey);else fprintf(f,"null");
        fprintf(f,",\"ruling_party\":");if(!partyKey.empty())ResearchJsonString(f,partyKey);else fprintf(f,"null");
        EmitJsonLocalized(f,"ruling_party_name",partyKey);
        CountryFactionInfo fac;
        bool hasFac=DiplomacyReadFaction(own,wc.obj,wc.id,fac);
        fprintf(f,",\"faction\":");
        if(hasFac&&fac.inFaction){
            fprintf(f,"{\"key\":");ResearchJsonString(f,fac.key);EmitJsonLocalized(f,"name",fac.key);
            fprintf(f,",\"is_leader\":%s,\"leader_tag\":",fac.isLeader?"true":"false");ResearchJsonString(f,fac.leaderTag);fprintf(f,"}");
        } else fprintf(f,"null");
        uintptr_t dip=0;int overlordId=0;std::string overlordTag;
        if(Ptr((void*)(wc.obj+0xf88),dip)&&ResearchObject(dip,A1194(0x29de5e8)))Read((void*)(dip+0x188),&overlordId,4);
        if(overlordId>0)TradeTag(own,(unsigned)overlordId,overlordTag);
        fprintf(f,",\"overlord_tag\":");if(!overlordTag.empty())ResearchJsonString(f,overlordTag);else fprintf(f,"null");
        std::vector<std::string> enemyTags;
        for(const auto& other:countries) {
            if(other.id==wc.id)continue;
            bool war=false;
            if(DiplomacyCountriesAtWar(own,wc.obj,other.id,war)&&war)enemyTags.push_back(other.tag);
        }
        fprintf(f,",\"at_war\":%s,\"war_enemy_tags\":[",enemyTags.empty()?"false":"true");
        for(size_t j=0;j<enemyTags.size();++j){fprintf(f,"%s",j?",":"");ResearchJsonString(f,enemyTags[j]);}
        fprintf(f,"],\"ideas\":[");
        std::vector<uintptr_t> ideas;std::set<uintptr_t> seenIdeas;
        if(pol && OfficerReadInstalledIdeas(pol,ideas,seenIdeas)) {
            unsigned emittedIdea=0;
            for(uintptr_t idea:ideas) {
                if(!idea||!ResearchObject(idea,g_politics.idea))continue;
                std::string ikey,igroup;uintptr_t itype=0;
                if(!PoliticsText(idea+0x18,ikey))continue;
                if(Ptr((void*)(idea+0xaa0),itype)&&ResearchObject(itype,g_politics.group))PoliticsText(itype+0x38,igroup);
                fprintf(f,"%s{\"key\":",emittedIdea++?",":"");ResearchJsonString(f,ikey);
                EmitJsonLocalized(f,"name",ikey);
                fprintf(f,",\"group\":");ResearchJsonString(f,igroup);
                fprintf(f,",\"effects\":");LawEffectsJson(f,idea);fprintf(f,"}");
            }
        }
        fprintf(f,"],\"researched_technologies\":[");
        uintptr_t tStatus=0,tItems=0;unsigned tCount=0;
        if(Ptr((void*)(wc.obj+0xf60),tStatus)&&ResearchObject(tStatus,A1194(0x29f1860))&&
           Ptr((void*)(tStatus+0x88),tItems)&&Read((void*)(tStatus+0x94),&tCount,4)&&tCount<=4096&&tItems) {
            unsigned emittedTech=0;
            for(unsigned ti=0;ti<tCount;++ti) {
                uintptr_t tItem=0;unsigned st=0;int lvl=0;
                if(!Ptr((void*)(tItems+(size_t)ti*8),tItem)||!tItem)continue;
                if(!Read((void*)(tItem+0x170),&st,4)||!Read((void*)(tItem+0x174),&lvl,4))continue;
                if(st!=4 && lvl<=0 && !((unsigned char (__fastcall*)(void*))(g_base+A1194(0xf5dd30)))((void*)tItem))continue;
                std::string tkey;
                if(!WorldReadTechKey(tItem,tkey))continue;
                fprintf(f,"%s",emittedTech++?",":"");
                ResearchJsonString(f,tkey);
            }
        }
        fprintf(f,"]}");
    }
    fprintf(f,"]}");
    return fclose(f)==0;
}

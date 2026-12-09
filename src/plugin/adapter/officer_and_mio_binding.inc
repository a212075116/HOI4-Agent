// 1.19.4.2 non-law ideas (concerns/designers/spirits), NDoctrines, and AAT MIO bindings.
namespace {

bool OfficerReadNativeString(uintptr_t addr,std::string& out) {
    out.clear();
    NativeString text={};
    if(!Read((void*)addr,&text,sizeof(text)) || text.size>240 || text.cap<text.size || text.cap>65536)return false;
    if(!text.size)return true;
    out.resize(text.size);
    return Read(NativeString_Data(&text),out.data(),text.size);
}

bool OfficerReadCStr(uintptr_t ptr,std::string& out,size_t maxLen=240) {
    out.clear();
    if(!ptr)return false;
    for(size_t i=0;i<maxLen;++i) {
        char c=0;
        if(!Read((void*)(ptr+i),&c,1))return false;
        if(!c)return true;
        out.push_back(c);
    }
    return true;
}

void OfficerFnvAddStr(uint64_t& hash,const std::string& s) {
    hash^=(uint64_t)s.size();hash*=1099511628211ull;
    for(unsigned char c:s){hash^=c;hash*=1099511628211ull;}
}

void OfficerFnvAdd(uint64_t& hash,uint64_t v) {
    hash^=v;hash*=1099511628211ull;
}

bool OfficerCommandQueueSubmit(void* command,DWORD expectedVt) {
    if(!command)return false;
    uintptr_t vt=0;
    if(!Ptr(command,vt) || vt!=(uintptr_t)(g_base+expectedVt))return false;
    void** table=(void**)vt;
    if(!((unsigned char (__fastcall*)(void*,void*))table[9])(command,nullptr)) {
        ((void (__fastcall*)(void*,unsigned))table[0])(command,1);
        return false;
    }
    uintptr_t app=0;
    if(!Ptr(g_base+NativeAdapter_Symbol(NSY_APP),app)) {
        ((void (__fastcall*)(void*,unsigned))table[0])(command,1);
        return false;
    }
    void* client=((void* (__fastcall*)(void*))(*(void***)app)[17])((void*)app);
    if(!client) {
        ((void (__fastcall*)(void*,unsigned))table[0])(command,1);
        return false;
    }
    return ((unsigned char (__fastcall*)(void*,void*,unsigned char))(g_base+g_research.queue))(client,command,0)!=0;
}

bool OfficerReadXp(uintptr_t owner,long long& armyRaw,long long& navyRaw,long long& airRaw) {
    armyRaw=0;navyRaw=0;airRaw=0;
    if(!AgentVersionNew(g_sha.c_str()) || !TimeCode(A1194(0x7171e0),8))return false;
    uintptr_t xp=((uintptr_t (__fastcall*)(void*))(g_base+A1194(0x7171e0)))((void*)owner);
    if(!xp)return false;
    return Read((void*)(xp+0x10),&armyRaw,8) && Read((void*)(xp+0x28),&navyRaw,8) && Read((void*)(xp+0x40),&airRaw,8);
}

bool OfficerIdeaBindingsReady() {
    return AgentVersionNew(g_sha.c_str()) && PoliticsBindings() && ResearchBindings() &&
        TimeCode(A1194(0x25a01dc)) && TimeCode(A1194(0x7171e0),8) &&
        TimeCode(A1194(0xbfc650)) && TimeCode(A1194(0xbfafa0)) && TimeCode(A1194(0x1053fd0),12) &&
        TimeCode(A1194(0x1052b80)) && TimeCode(A1194(0x1058990)) && TimeCode(A1194(0x1058750)) &&
        TimeCode(A1194(0x11cc990),52) && TimeCode(A1194(0x11ed180)) &&
        TimeCode(A1194(0x11d0640),56) && TimeCode(A1194(0x11f1a90)) &&
        LoadedTable(A1194(0x2a11908)) && LoadedTable(A1194(0x2a11d88));
}

bool OfficerReadInstalledIdeas(uintptr_t status,std::vector<uintptr_t>& list,std::set<uintptr_t>& setOut) {
    list.clear();setOut.clear();
    uintptr_t ptr=0;unsigned cnt=0;
    if(!Ptr((void*)(status+0x50),ptr) || !Read((void*)(status+0x5c),&cnt,4) || cnt>1024)return false;
    for(unsigned i=0;i<cnt;++i) {
        uintptr_t p=0;
        if(!Ptr((void*)(ptr+i*8),p))return false;
        if(p){list.push_back(p);setOut.insert(p);}
    }
    return true;
}

const char* OfficerCurrencyLabel(int currency) {
    if(currency==2)return "army_xp";
    if(currency==3)return "navy_xp";
    if(currency==4)return "air_xp";
    return "pp";
}

bool OfficerIdeaMeta(uintptr_t idea,std::string& keyOut,std::string& groupOut,std::string& catKeyOut,
                     unsigned char& selectableOut,int32_t& maxSlotsOut,int32_t& currencyOut,bool& pickableOut) {
    keyOut.clear();groupOut.clear();catKeyOut.clear();
    selectableOut=0;maxSlotsOut=0;currencyOut=0;pickableOut=false;
    uintptr_t gt=0,catPtr=0;unsigned char hidden=0;
    if(!OfficerReadNativeString(idea+0x18,keyOut) || keyOut.empty())return false;
    if(!Read((void*)(idea+0x38),&selectableOut,1))return false;
    if(!Ptr((void*)(idea+0xaa0),gt) || !gt)return false;
    if(!Read((void*)(gt+0x30),&maxSlotsOut,4) || !OfficerReadNativeString(gt+0x38,groupOut))return false;
    if(!Ptr((void*)(gt+0x60),catPtr) || !catPtr || !OfficerReadNativeString(catPtr+0x10,catKeyOut))return false;
    if(!Read((void*)(catPtr+0x78),&currencyOut,4) || !Read((void*)(catPtr+0x7c),&hidden,1))return false;
    if(groupOut=="economy" || groupOut=="mobilization_laws" || groupOut=="trade_laws" ||
       catKeyOut=="economy" || catKeyOut=="mobilization_laws" || catKeyOut=="trade_laws" ||
       catKeyOut=="country" || catKeyOut=="hidden_ideas") {
        pickableOut=false;
    } else if(currencyOut==1 || (currencyOut==0 && hidden!=0)) {
        pickableOut=false;
    } else {
        pickableOut=true;
    }
    return true;
}

bool OfficerDoctrineBindingsReady() {
    return AgentVersionNew(g_sha.c_str()) && ResearchBindings() &&
        TimeCode(A1194(0x25a01dc)) && TimeCode(A1194(0xa313c0),66) && TimeCode(A1194(0x1461130)) && TimeCode(A1194(0x1465220),66) &&
        TimeCode(A1194(0x14676a0)) && TimeCode(A1194(0x1466660),10) && TimeCode(A1194(0x14668b0),5) && TimeCode(A1194(0x1465e00)) &&
        TimeCode(A1194(0x1467960)) && TimeCode(A1194(0x1b0fd20),52) && TimeCode(A1194(0x1b10310)) &&
        TimeCode(A1194(0x1b0fd60),65) && TimeCode(A1194(0x1b10530)) &&
        LoadedTable(A1194(0x2796f30)) && LoadedTable(A1194(0x27970f0)) && LoadedTable(A1194(0x27972a0)) && LoadedTable(A1194(0x27973b0)) &&
        LoadedTable(A1194(0x29e1d48)) && LoadedTable(A1194(0x2aaa8a0)) && LoadedTable(A1194(0x2aaa960));
}

struct DoctrineVec {
    uintptr_t items=0;
    unsigned count=0;
};

bool OfficerReadDoctrineDb(DWORD rva,unsigned maxCount,DoctrineVec& out) {
    out={};
    uintptr_t db=0;
    if(!Ptr(g_base+rva,db) || !db)return false;
    if(!Ptr((void*)(db+0x50),out.items) || !Read((void*)(db+0x5c),&out.count,4) || out.count>maxCount)return false;
    return out.count==0 || out.items!=0;
}

bool OfficerReadTrackKey(uintptr_t track,unsigned idx,std::string& keyOut) {
    static const DWORD kOffsets[]={0x40,0x60,0xe0,0x28,0x68,0x100,0x120,0x140};
    for(DWORD off:kOffsets) {
        std::string s;
        if(OfficerReadNativeString(track+off,s) && !s.empty()) {keyOut=s;return true;}
    }
    char buf[32];_snprintf_s(buf,sizeof(buf),_TRUNCATE,"track_%u",idx);
    keyOut=buf;return true;
}

bool OfficerMioBindingsReady() {
    return AgentVersionNew(g_sha.c_str()) && ResearchBindings() &&
        TimeCode(A1194(0x25a01dc)) && TimeCode(A1194(0x2284870)) &&
        TimeCode(A1194(0xe28af0)) && TimeCode(A1194(0xe28b60)) && TimeCode(A1194(0xe281e0)) &&
        TimeCode(A1194(0x1a936f0)) && TimeCode(A1194(0x1a315c0)) && TimeCode(A1194(0x1a32c00)) &&
        TimeCode(A1194(0xaa1c90),29) &&
        LoadedTable(A1194(0x29e4568)) && LoadedTable(A1194(0x29baa98)) && LoadedTable(A1194(0x2a9c430));
}

bool OfficerReadMioList(uintptr_t owner,std::vector<uintptr_t>& out) {
    out.clear();
    uintptr_t mgr=0,items=0;unsigned cnt=0;
    if(AgentVersion1201(g_sha.c_str())) {
        if(!Ptr((void*)(owner+0xf68),mgr) || !mgr)return false;
        if(!Ptr((void*)(mgr+0x130),items) || !Read((void*)(mgr+0x13c),&cnt,4) || cnt>256)return false;
    } else {
        if(!Ptr((void*)(owner+0xfc0),mgr) || !mgr)return false;
        if(!Ptr((void*)(mgr+0xf0),items) || !Read((void*)(mgr+0xfc),&cnt,4) || cnt>256)return false;
    }
    DWORD mioVt=AgentVersion1201(g_sha.c_str())?0x29e92b8u:A1194(0x29e4568);
    for(unsigned i=0;i<cnt;++i) {
        uintptr_t org=0;
        if(!Ptr((void*)(items+i*8),org))return false;
        out.push_back(ResearchObject(org,mioVt)?org:0);
    }
    return true;
}

void OfficerReadMioNames(uintptr_t org,std::string& keyOut,std::string& nameOut) {
    keyOut.clear();nameOut.clear();
    if(!org)return;
    if(AgentVersion1201(g_sha.c_str())) {
        OfficerReadNativeString(org+0x40,keyOut);
        OfficerReadNativeString(org+0x60,nameOut);
        if(keyOut.empty()) {
            uint32_t tok=0; int32_t maxTok=0; uintptr_t arr=0;
            if(Read((void*)(org+0x38),&tok,4) && Read(g_base+kRva1201_GlobalTokenTableMax,&maxTok,4) &&
               Ptr(g_base+kRva1201_GlobalTokenTablePtr,arr) && arr && (int32_t)tok>=0 && (int32_t)tok<=maxTok) {
                OfficerReadNativeString(arr+(size_t)(int32_t)tok*0x20u,keyOut);
            }
        }
        if(keyOut.empty())keyOut=nameOut;
        if(nameOut.empty())nameOut=keyOut;
        return;
    }
    uintptr_t tmpl=0;
    if(Ptr((void*)(org+0x118),tmpl) && ResearchObject(tmpl,A1194(0x29baa98))) {
        const char* p=((const char* (__fastcall*)(void*))(g_base+A1194(0xaa1c90)))((void*)tmpl);
        if(p)OfficerReadCStr((uintptr_t)p,keyOut);
    }
    OfficerReadNativeString(org+0x60,nameOut);
    if(keyOut.empty())keyOut=nameOut;
    if(nameOut.empty())nameOut=keyOut;
}

void PoliticsIdeasJson(FILE* f,PoliticsView& v) {
    long long armyRaw=0,navyRaw=0,airRaw=0;
    bool xpOk=OfficerReadXp(v.own.owner,armyRaw,navyRaw,airRaw);
    fprintf(f,",\"doctrine_xp\":{\"available\":%s,\"army_raw\":%lld,\"navy_raw\":%lld,\"air_raw\":%lld,\"army\":%.2f,\"navy\":%.2f,\"air\":%.2f}",
        xpOk?"true":"false",armyRaw,navyRaw,airRaw,(double)armyRaw/32768.0,(double)navyRaw/32768.0,(double)airRaw/32768.0);
    std::vector<uintptr_t> installed;std::set<uintptr_t> installedSet;
    if(!OfficerIdeaBindingsReady() || !OfficerReadInstalledIdeas(v.status,installed,installedSet)) {
        fprintf(f,",\"ideas_available\":false,\"ideas\":[]");
        return;
    }
    uintptr_t allowedPtr=0;unsigned allowedCount=0;
    if(!Ptr((void*)(v.status+0x38),allowedPtr) || !Read((void*)(v.status+0x44),&allowedCount,4) || allowedCount>4096 || (allowedCount && !allowedPtr)) {
        fprintf(f,",\"ideas_available\":false,\"ideas\":[]");
        return;
    }
    std::map<uintptr_t,unsigned> idByPtr;
    for(unsigned i=0;i<v.count;++i) {
        uintptr_t p=0;
        if(Ptr((void*)(v.items+i*8),p) && p)idByPtr[p]=i;
    }
    std::set<uintptr_t> allowedSet,seenIdeas;
    std::vector<uintptr_t> candidates;
    candidates.reserve(allowedCount+installed.size());
    for(unsigned i=0;i<allowedCount;++i) {
        uintptr_t idea=0;
        if(!Ptr((void*)(allowedPtr+i*8),idea) || !idea)continue;
        allowedSet.insert(idea);
        if(seenIdeas.insert(idea).second)candidates.push_back(idea);
    }
    for(uintptr_t p:installed) {
        if(p && seenIdeas.insert(p).second)candidates.push_back(p);
    }
    std::map<uintptr_t,unsigned> groupCounts;
    for(uintptr_t p:installed) {
        uintptr_t gt=0;
        if(Ptr((void*)(p+0xaa0),gt) && gt)++groupCounts[gt];
    }
    fprintf(f,",\"ideas_available\":true,\"ideas\":[");
    unsigned emitted=0;
    for(uintptr_t idea:candidates) {
        auto idIt=idByPtr.find(idea);
        if(idIt==idByPtr.end())continue;
        unsigned i=idIt->second;
        uintptr_t gt=0;
        std::string key,group,catKey;
        unsigned char selectable=0;int32_t maxSlots=0,currency=0;bool pickable=false;
        if(!OfficerIdeaMeta(idea,key,group,catKey,selectable,maxSlots,currency,pickable))continue;
        if(!Ptr((void*)(idea+0xaa0),gt) || !gt)continue;
        if(catKey=="economy" || catKey=="mobilization_laws" || catKey=="trade_laws")continue;
        bool isInstalled=installedSet.count(idea)!=0;
        if(!isInstalled && (!selectable || !pickable))continue;
        bool allowed=allowedSet.count(idea)!=0;
        bool visible=((unsigned char (__fastcall*)(void*,unsigned*))(g_base+A1194(0x1058990)))((void*)idea,&v.own.country)!=0;
        if(!isInstalled && (!allowed || !visible))continue;
        int64_t costRaw=0;
        ((void (__fastcall*)(void*,int64_t*,void*))(g_base+A1194(0xbfc650)))((void*)v.status,&costRaw,(void*)idea);
        void* catObj=((void* (__fastcall*)(void*))(g_base+A1194(0x1053fd0)))((void*)idea);
        bool affordable=catObj && ((unsigned char (__fastcall*)(void*,unsigned*,int64_t))(g_base+A1194(0x1052b80)))(catObj,&v.own.country,costRaw)!=0;
        bool slotFree=((unsigned char (__fastcall*)(void*,void*))(g_base+A1194(0xbfafa0)))((void*)v.status,(void*)idea)!=0;
        bool available=((unsigned char (__fastcall*)(void*,unsigned*))(g_base+A1194(0x1058750)))((void*)idea,&v.own.country)!=0;
        bool canSelect=pickable && !isInstalled && selectable && allowed && visible && available && slotFree && affordable;
        unsigned grpInstalled=groupCounts[gt];
        fprintf(f,"%s{\"id\":%u,\"key\":",emitted?",":"",i);ResearchJsonString(f,key);
        fprintf(f,",\"group\":");ResearchJsonString(f,group);
        fprintf(f,",\"category\":");ResearchJsonString(f,catKey);
        fprintf(f,",\"currency\":\"%s\",\"cost_raw\":%lld,\"cost\":%lld,\"max_slots\":%d,\"group_installed\":%u,\"installed\":%s,\"selectable\":%s,\"allowed\":%s,\"visible\":%s,\"available\":%s,\"slot_free\":%s,\"affordable\":%s,\"can_select\":%s",
            OfficerCurrencyLabel(currency),costRaw,(long long)llround((double)costRaw/100000.0),maxSlots,grpInstalled,
            isInstalled?"true":"false",selectable?"true":"false",allowed?"true":"false",
            visible?"true":"false",available?"true":"false",slotFree?"true":"false",
            affordable?"true":"false",canSelect?"true":"false");
        fprintf(f,",\"effects\":");LawEffectsJson(f,idea);
        fprintf(f,"}");++emitted;
    }
    fprintf(f,"]");
}

void PoliticsDoctrinesJson(FILE* f,PoliticsView& v) {
    DoctrineVec folders,grands,subs;
    uintptr_t status=0;
    if(!OfficerDoctrineBindingsReady() ||
       !OfficerReadDoctrineDb(A1194(0x33dd2e0),64,folders) ||
       !OfficerReadDoctrineDb(A1194(0x33dd2e8),1024,grands) ||
       !OfficerReadDoctrineDb(A1194(0x33dd2f0),4096,subs)) {
        fprintf(f,",\"doctrines\":{\"available\":false}");
        return;
    }
    status=((uintptr_t (__fastcall*)(unsigned*))(g_base+A1194(0x1461130)))(&v.own.country);
    if(!ResearchObject(status,A1194(0x29e1d48))) {
        fprintf(f,",\"doctrines\":{\"available\":false}");
        return;
    }
    std::map<uintptr_t,unsigned> folderIdxMap,grandIdxMap,subIdxMap;
    for(unsigned fi=0;fi<folders.count;++fi) {
        uintptr_t p=0;if(Ptr((void*)(folders.items+fi*8),p) && ResearchObject(p,A1194(0x2796f30)))folderIdxMap[p]=fi;
    }
    for(unsigned gi=0;gi<grands.count;++gi) {
        uintptr_t p=0;if(Ptr((void*)(grands.items+gi*8),p) && ResearchObject(p,A1194(0x27970f0)))grandIdxMap[p]=gi;
    }
    for(unsigned sbi=0;sbi<subs.count;++sbi) {
        uintptr_t p=0;if(Ptr((void*)(subs.items+sbi*8),p) && ResearchObject(p,A1194(0x27972a0)))subIdxMap[p]=sbi;
    }
    uintptr_t tsArr=0;unsigned tsCnt=0;
    if(!Ptr((void*)(status+0x10),tsArr) || !Read((void*)(status+0x1c),&tsCnt,4) || tsCnt>64) {
        fprintf(f,",\"doctrines\":{\"available\":false}");
        return;
    }
    fprintf(f,",\"doctrines\":{\"available\":true,\"tracks\":[");
    unsigned emittedTracks=0;
    for(unsigned t=0;t<tsCnt;++t) {
        uintptr_t ts=tsArr+t*0x50,fld=0,uGrand=0,slotsArr=0;unsigned slotCnt=0;
        if(!Ptr((void*)(ts+0x08),fld) || !ResearchObject(fld,A1194(0x2796f30)))continue;
        Ptr((void*)(ts+0x10),uGrand);
        Ptr((void*)(ts+0x18),slotsArr);Read((void*)(ts+0x24),&slotCnt,4);if(slotCnt>16)slotCnt=16;
        unsigned ti=folderIdxMap.count(fld)?folderIdxMap[fld]:t;
        std::string tKey,gKey;OfficerReadTrackKey(fld,ti,tKey);
        if(uGrand && ResearchObject(uGrand,A1194(0x27970f0)))OfficerReadNativeString(uGrand+0x28,gKey);
        int gId=uGrand&&grandIdxMap.count(uGrand)?(int)grandIdxMap[uGrand]:-1;
        fprintf(f,"%s{\"track_id\":%u,\"key\":",emittedTracks?",":"",ti);ResearchJsonString(f,tKey);
        fprintf(f,",\"unlocked_grand_id\":%d,\"unlocked_grand\":",gId);ResearchJsonString(f,gKey);
        fprintf(f,",\"slots\":[");
        for(unsigned si=0;si<slotCnt;++si) {
            uintptr_t slotObj=slotsArr+si*0x60;
            uintptr_t uSub=0;std::string sKey;
            int32_t masteryLevel=0;int64_t masteryRaw=0;
            Ptr((void*)(slotObj+0x08),uSub);
            Read((void*)(slotObj+0x10),&masteryLevel,4);
            Read((void*)(slotObj+0x18),&masteryRaw,8);
            if(uSub && ResearchObject(uSub,A1194(0x27972a0)))OfficerReadNativeString(uSub+0x28,sKey);
            int sId=uSub&&subIdxMap.count(uSub)?(int)subIdxMap[uSub]:-1;
            fprintf(f,"%s{\"slot\":%u,\"unlocked_sub_id\":%d,\"unlocked_sub\":",si?",":"",si,sId);
            ResearchJsonString(f,sKey);
            fprintf(f,",\"mastery_level\":%d,\"mastery_raw\":\"%lld\"}",masteryLevel,(long long)masteryRaw);
        }
        fprintf(f,"]}");++emittedTracks;
    }
    fprintf(f,"],\"grand_candidates\":[");
    unsigned emittedGrand=0;
    for(unsigned gi=0;gi<grands.count;++gi) {
        uintptr_t grand=0,fld=0;
        if(!Ptr((void*)(grands.items+gi*8),grand) || !ResearchObject(grand,A1194(0x27970f0)))continue;
        if(!Ptr((void*)(grand+0x2f8),fld) || !folderIdxMap.count(fld))continue;
        unsigned ti=folderIdxMap[fld];
        std::string gKey;OfficerReadNativeString(grand+0x28,gKey);
        int32_t baseCost=0,xpType=0;
        Read((void*)(grand+0x20),&baseCost,4);Read((void*)(grand+0x24),&xpType,4);
        int effCost=((int (__fastcall*)(void*,void*,void*))(g_base+A1194(0x1466660)))((void*)status,(void*)grand,nullptr);
        if(effCost<=0)effCost=baseCost;
        bool canUnlock=((unsigned char (__fastcall*)(void*,void*,unsigned char,void*))(g_base+A1194(0x14676a0)))((void*)status,(void*)grand,0,nullptr)!=0;
        if(!canUnlock) {
            void* ts=((void* (__fastcall*)(void*,void*))(g_base+A1194(0x1465220)))((void*)status,(void*)fld);
            uintptr_t curG=0;if(ts)Ptr((void*)((uintptr_t)ts+0x10),curG);
            if(curG==grand)continue;
        }
        fprintf(f,"%s{\"id\":%u,\"track_id\":%u,\"key\":",emittedGrand?",":"",gi,ti);ResearchJsonString(f,gKey);
        fprintf(f,",\"cost\":%d,\"xp_type\":%d,\"can_unlock\":%s}",effCost,xpType,canUnlock?"true":"false");
        ++emittedGrand;
    }
    fprintf(f,"],\"sub_candidates\":[");
    unsigned emittedSub=0;
    for(unsigned t=0;t<tsCnt;++t) {
        uintptr_t ts=tsArr+t*0x50,fld=0,uGrand=0,slotsArr=0,gSlotsArr=0;unsigned slotCnt=0,gSlotCnt=0;
        if(!Ptr((void*)(ts+0x08),fld) || !folderIdxMap.count(fld))continue;
        if(!Ptr((void*)(ts+0x10),uGrand) || !ResearchObject(uGrand,A1194(0x27970f0)))continue;
        Ptr((void*)(ts+0x18),slotsArr);Read((void*)(ts+0x24),&slotCnt,4);if(slotCnt>16)slotCnt=16;
        if(!Ptr((void*)(uGrand+0x318),gSlotsArr) || !Read((void*)(uGrand+0x324),&gSlotCnt,4) || gSlotCnt>16)continue;
        unsigned ti=folderIdxMap[fld];
        unsigned lim=(std::min)(slotCnt,gSlotCnt);
        for(unsigned si=0;si<lim;++si) {
            uintptr_t curSub=0;Ptr((void*)(slotsArr+si*0x60+0x08),curSub);
            if(curSub)continue;
            uintptr_t slotTrack=0;
            if(!Ptr((void*)(gSlotsArr+si*8),slotTrack) || !ResearchObject(slotTrack,A1194(0x27973b0)))continue;
            for(unsigned sbi=0;sbi<subs.count;++sbi) {
                uintptr_t sub=0;if(!Ptr((void*)(subs.items+sbi*8),sub) || !ResearchObject(sub,A1194(0x27972a0)))continue;
                if(!((unsigned char (__fastcall*)(void*,void*))(g_base+A1194(0xa313c0)))((void*)sub,(void*)slotTrack))continue;
                int cost=((int (__fastcall*)(void*,void*,void*,void*))(g_base+A1194(0x14668b0)))((void*)status,(void*)sub,(void*)fld,nullptr);
                if(cost<=0)Read((void*)(sub+0x20),&cost,4);
                bool canUnlock=((unsigned char (__fastcall*)(void*,void*,void*,unsigned,int,unsigned char,void*))(g_base+A1194(0x1467960)))((void*)status,(void*)sub,(void*)fld,si,cost,0,nullptr)!=0;
                std::string sKey;OfficerReadNativeString(sub+0x28,sKey);
                int32_t xpType=0;Read((void*)(sub+0x24),&xpType,4);
                unsigned actionId=(ti<<20)|(si<<16)|(sbi&0xffffu);
                fprintf(f,"%s{\"action_id\":%u,\"track_id\":%u,\"slot\":%u,\"sub_id\":%u,\"key\":",
                    emittedSub?",":"",actionId,ti,si,sbi);
                ResearchJsonString(f,sKey);
                fprintf(f,",\"cost\":%d,\"xp_type\":%d,\"can_unlock\":%s}",cost,xpType,canUnlock?"true":"false");
                ++emittedSub;
            }
        }
    }
    fprintf(f,"]}");
}

} // namespace

void PoliticsExtrasJson(FILE* f) {
    PoliticsView v;
    if(!PoliticsCurrent(v))return;
    PoliticsIdeasJson(f,v);
    PoliticsDoctrinesJson(f,v);
    BalanceOfPowerJson(f);
    SubjectsAutonomyJson(f);
    ReleasableCountriesJson(f);
    if(Occupation1201Ready())fprintf(f,",\"occupation_supported\":true");
    if(Intelligence1201Ready())fprintf(f,",\"intelligence_supported\":true");
    if(Plan1Diplo1201Ready())fprintf(f,",\"plan1_diplomacy_supported\":true");
    if(MarketSell1201Ready())fprintf(f,",\"market_sell_supported\":true");
}

void ProductionMioLineJson(FILE* f,uintptr_t line) {
    if(!OfficerMioBindingsReady())return;
    uint64_t curIdPtr=0;uintptr_t curOrg=0;
    Read((void*)(line+0x90),&curIdPtr,8);
    if(curIdPtr && TimeCode(A1194(0x2284870))) {
        curOrg=((uintptr_t (__fastcall*)(void*))(g_base+A1194(0x2284870)))((void*)(line+0x90));
    }
    std::string mKey,mName;
    if(ResearchObject(curOrg,A1194(0x29e4568)))OfficerReadMioNames(curOrg,mKey,mName);
    uintptr_t variant=0;int32_t lockVal=1;
    if(Ptr((void*)(line+0x88),variant) && variant)Read((void*)(variant+0x20),&lockVal,4);
    fprintf(f,",\"mio_id\":\"%016llx\",\"mio_key\":",curIdPtr);ResearchJsonString(f,mKey);
    fprintf(f,",\"mio_change_allowed\":%s",lockVal<=0?"true":"false");
}

void ProductionMioJson(FILE* f,const ConstructionView& view) {
    if(!OfficerMioBindingsReady()) {
        fprintf(f,",\"mios_available\":false,\"mios\":[]");
        return;
    }
    std::vector<uintptr_t> mios;
    if(!OfficerReadMioList(view.own.owner,mios)) {
        fprintf(f,",\"mios_available\":false,\"mios\":[]");
        return;
    }
    fprintf(f,",\"mios_available\":true");
    if(MioTraits1201Ready())fprintf(f,",\"mio_traits_supported\":true");
    fprintf(f,",\"mios\":[");
    unsigned emitted=0;
    bool is1201=AgentVersion1201(g_sha.c_str());
    for(unsigned i=0;i<(unsigned)mios.size();++i) {
        uintptr_t org=mios[i];
        if(!org)continue;
        uint64_t idPtr=0;int32_t sizeVal=0,tasksVal=0,availPts=0;
        Read((void*)(org+8),&idPtr,8);
        Read((void*)(org+(is1201?0x130:0xa8)),&sizeVal,4);
        Read((void*)(org+0xe4),&tasksVal,4);
        if(is1201)Read((void*)(org+0x134),&availPts,4);
        std::string key,name;OfficerReadMioNames(org,key,name);
        bool unlocked=is1201
            ? (((unsigned char (__fastcall*)(void*,void*))(g_base+kRva1201_MioIsAvailable))((void*)org,nullptr)!=0 &&
               ((unsigned char (__fastcall*)(void*))(g_base+kRva1201_MioIsVisible))((void*)org)!=0)
            : (((unsigned char (__fastcall*)(void*,void*))(g_base+A1194(0xe28af0)))((void*)org,nullptr)!=0 &&
               ((unsigned char (__fastcall*)(void*))(g_base+A1194(0xe28b60)))((void*)org)!=0);
        bool hasCap=((unsigned char (__fastcall*)(void*))(g_base+(is1201?kRva1201_MioHasCapacity:A1194(0xe281e0))))((void*)org)!=0;
        fprintf(f,"%s{\"id\":%u,\"mio_id\":\"%016llx\",\"key\":",emitted?",":"",i,idPtr);ResearchJsonString(f,key);
        fprintf(f,",\"name\":");ResearchJsonString(f,name);
        fprintf(f,",\"size\":%d,\"assigned_tasks\":%d,\"available_trait_points\":%d,\"unlocked\":%s,\"has_capacity\":%s}",
            sizeVal,tasksVal,availPts,unlocked?"true":"false",hasCap?"true":"false");
        ++emitted;
    }
    fprintf(f,"]");
}

bool ProductionMioSignature(const ConstructionView& view,uint64_t& hash) {
    if(!OfficerMioBindingsReady())return true;
    std::vector<uintptr_t> mios;
    if(OfficerReadMioList(view.own.owner,mios)) {
        OfficerFnvAdd(hash,(uint64_t)mios.size());
        for(uintptr_t org:mios) {
            if(!org){OfficerFnvAdd(hash,0);continue;}
            uint64_t idPtr=0;int32_t s=0,t=0;
            Read((void*)(org+8),&idPtr,8);Read((void*)(org+0xa8),&s,4);Read((void*)(org+0xe4),&t,4);
            OfficerFnvAdd(hash,idPtr);OfficerFnvAdd(hash,(uint64_t)s);OfficerFnvAdd(hash,(uint64_t)t);
        }
    }
    uintptr_t data=0;unsigned cnt=0;
    if(Ptr((void*)(view.production+0x58),data) && Read((void*)(view.production+0x64),&cnt,4) && cnt<=2048) {
        for(unsigned i=0;i<cnt;++i) {
            uintptr_t line=0;if(!ProductionLine(view,i,line))continue;
            uint64_t curMio=0;Read((void*)(line+0x90),&curMio,8);
            OfficerFnvAdd(hash,curMio);
        }
    }
    return true;
}

bool OfficerExtrasSignature(uint64_t& hash) {
    PoliticsView v;
    if(!PoliticsCurrent(v))return true;
    long long a=0,n=0,air=0;
    if(OfficerReadXp(v.own.owner,a,n,air)){OfficerFnvAdd(hash,(uint64_t)a);OfficerFnvAdd(hash,(uint64_t)n);OfficerFnvAdd(hash,(uint64_t)air);}
    std::vector<uintptr_t> inst;std::set<uintptr_t> instSet;
    if(OfficerReadInstalledIdeas(v.status,inst,instSet)) {
        OfficerFnvAdd(hash,(uint64_t)inst.size());
        for(uintptr_t p:inst)OfficerFnvAdd(hash,(uint64_t)p);
    }
    if(OfficerDoctrineBindingsReady()) {
        uintptr_t status=((uintptr_t (__fastcall*)(unsigned*))(g_base+A1194(0x1461130)))(&v.own.country);
        if(ResearchObject(status,A1194(0x29e1d48))) {
            uintptr_t tsArr=0;unsigned tsCnt=0;
            if(Ptr((void*)(status+0x10),tsArr) && Read((void*)(status+0x1c),&tsCnt,4) && tsCnt<=64) {
                OfficerFnvAdd(hash,tsCnt);
                for(unsigned t=0;t<tsCnt;++t) {
                    uintptr_t g=0,sa=0;unsigned sc=0;
                    Ptr((void*)(tsArr+t*0x50+0x10),g);OfficerFnvAdd(hash,(uint64_t)g);
                    Ptr((void*)(tsArr+t*0x50+0x18),sa);Read((void*)(tsArr+t*0x50+0x24),&sc,4);if(sc>16)sc=16;
                    for(unsigned s=0;s<sc;++s){uintptr_t sb=0;Ptr((void*)(sa+s*0x60+0x08),sb);OfficerFnvAdd(hash,(uint64_t)sb);}
                }
            }
        }
    }
    return true;
}

int PoliticsSelectIdea(unsigned id) {
    PoliticsView v;
    if(!OfficerIdeaBindingsReady() || !PoliticsCurrent(v) || !NativeAdapter_TimeCanControl() || id>=v.count)return 0;
    uintptr_t idea=0;if(!Ptr((void*)(v.items+id*8),idea) || !idea)return 0;
    std::string k,g,ck;unsigned char sel=0;int32_t ms=0,cur=0;bool pickable=false;
    if(!OfficerIdeaMeta(idea,k,g,ck,sel,ms,cur,pickable) || !pickable || !sel)return 0;
    void* cmd=((void* (__fastcall*)(size_t))(g_base+A1194(0x25a01dc)))(0x38);if(!cmd)return 0;
    memset(cmd,0,0x38);
    ((void* (__fastcall*)(void*,unsigned*,void*))(g_base+A1194(0x11cc990)))(cmd,&v.own.country,(void*)idea);
    return OfficerCommandQueueSubmit(cmd,A1194(0x2a11908))?1:0;
}

int PoliticsIdeaSelected(unsigned id) {
    PoliticsView v;std::vector<uintptr_t> inst;std::set<uintptr_t> instSet;
    if(!OfficerIdeaBindingsReady() || !PoliticsCurrent(v) || id>=v.count || !OfficerReadInstalledIdeas(v.status,inst,instSet))return -1;
    uintptr_t idea=0;if(!Ptr((void*)(v.items+id*8),idea) || !idea)return -1;
    return instSet.count(idea)?1:0;
}

int PoliticsReplaceIdea(unsigned packed) {
    unsigned oldId=packed>>16,newId=packed&0xffffu;
    PoliticsView v;
    if(!OfficerIdeaBindingsReady() || !PoliticsCurrent(v) || !NativeAdapter_TimeCanControl() ||
       oldId>=v.count || newId>=v.count || oldId==newId)return 0;
    uintptr_t oldIdea=0,newIdea=0;
    if(!Ptr((void*)(v.items+oldId*8),oldIdea) || !Ptr((void*)(v.items+newId*8),newIdea) || !oldIdea || !newIdea)return 0;
    std::string ok,og,ock,nk,ng,nck;unsigned char os=0,ns=0;int32_t oms=0,oc=0,nms=0,nc=0;bool op=false,np=false;
    if(!OfficerIdeaMeta(oldIdea,ok,og,ock,os,oms,oc,op) || !op ||
       !OfficerIdeaMeta(newIdea,nk,ng,nck,ns,nms,nc,np) || !np || !ns)return 0;
    void* cmd=((void* (__fastcall*)(size_t))(g_base+A1194(0x25a01dc)))(0x40);if(!cmd)return 0;
    memset(cmd,0,0x40);
    ((void* (__fastcall*)(void*,unsigned*,void*,void*))(g_base+A1194(0x11d0640)))(cmd,&v.own.country,(void*)oldIdea,(void*)newIdea);
    return OfficerCommandQueueSubmit(cmd,A1194(0x2a11d88))?1:0;
}

int PoliticsIdeaReplaced(unsigned packed) {
    unsigned oldId=packed>>16,newId=packed&0xffffu;
    PoliticsView v;std::vector<uintptr_t> inst;std::set<uintptr_t> instSet;
    if(!OfficerIdeaBindingsReady() || !PoliticsCurrent(v) || oldId>=v.count || newId>=v.count ||
       !OfficerReadInstalledIdeas(v.status,inst,instSet))return -1;
    uintptr_t oldIdea=0,newIdea=0;
    if(!Ptr((void*)(v.items+oldId*8),oldIdea) || !Ptr((void*)(v.items+newId*8),newIdea) || !oldIdea || !newIdea)return -1;
    return (instSet.count(newIdea) && !instSet.count(oldIdea))?1:0;
}

int DoctrineUnlockGrand(unsigned grandId) {
    PoliticsView v;DoctrineVec grands;
    if(!OfficerDoctrineBindingsReady() || !PoliticsCurrent(v) || !NativeAdapter_TimeCanControl() ||
       !OfficerReadDoctrineDb(A1194(0x33dd2e8),1024,grands) || grandId>=grands.count)return 0;
    uintptr_t grand=0;if(!Ptr((void*)(grands.items+grandId*8),grand) || !ResearchObject(grand,A1194(0x27970f0)))return 0;
    void* cmd=((void* (__fastcall*)(size_t))(g_base+A1194(0x25a01dc)))(0x38);if(!cmd)return 0;
    memset(cmd,0,0x38);
    ((void* (__fastcall*)(void*,unsigned*,void*))(g_base+A1194(0x1b0fd20)))(cmd,&v.own.country,(void*)grand);
    return OfficerCommandQueueSubmit(cmd,A1194(0x2aaa8a0))?1:0;
}

int DoctrineGrandUnlocked(unsigned grandId) {
    PoliticsView v;DoctrineVec grands;
    if(!OfficerDoctrineBindingsReady() || !PoliticsCurrent(v) || !OfficerReadDoctrineDb(A1194(0x33dd2e8),1024,grands) || grandId>=grands.count)return -1;
    uintptr_t grand=0;if(!Ptr((void*)(grands.items+grandId*8),grand) || !ResearchObject(grand,A1194(0x27970f0)))return -1;
    uintptr_t status=((uintptr_t (__fastcall*)(unsigned*))(g_base+A1194(0x1461130)))(&v.own.country);
    if(!ResearchObject(status,A1194(0x29e1d48)))return -1;
    uintptr_t tsArr=0;unsigned tsCnt=0;
    if(!Ptr((void*)(status+0x10),tsArr) || !Read((void*)(status+0x1c),&tsCnt,4) || tsCnt>64)return -1;
    for(unsigned t=0;t<tsCnt;++t){uintptr_t g=0;Ptr((void*)(tsArr+t*0x50+0x10),g);if(g==grand)return 1;}
    return 0;
}

int DoctrineUnlockSub(unsigned packed) {
    unsigned folderIdx=(packed>>20)&0xffu,slotIdx=(packed>>16)&0xfu,subId=packed&0xffffu;
    PoliticsView v;DoctrineVec folders,subs;
    if(!OfficerDoctrineBindingsReady() || !PoliticsCurrent(v) || !NativeAdapter_TimeCanControl() ||
       !OfficerReadDoctrineDb(A1194(0x33dd2e0),64,folders) || !OfficerReadDoctrineDb(A1194(0x33dd2f0),4096,subs) ||
       folderIdx>=folders.count || subId>=subs.count || slotIdx>=16)return 0;
    uintptr_t fld=0,sub=0;
    if(!Ptr((void*)(folders.items+folderIdx*8),fld) || !ResearchObject(fld,A1194(0x2796f30)) ||
       !Ptr((void*)(subs.items+subId*8),sub) || !ResearchObject(sub,A1194(0x27972a0)))return 0;
    void* cmd=((void* (__fastcall*)(size_t))(g_base+A1194(0x25a01dc)))(0x40);if(!cmd)return 0;
    memset(cmd,0,0x40);
    ((void* (__fastcall*)(void*,unsigned*,unsigned,void*,void*))(g_base+A1194(0x1b0fd60)))(cmd,&v.own.country,slotIdx,(void*)sub,(void*)fld);
    return OfficerCommandQueueSubmit(cmd,A1194(0x2aaa960))?1:0;
}

int DoctrineSubUnlocked(unsigned packed) {
    unsigned folderIdx=(packed>>20)&0xffu,slotIdx=(packed>>16)&0xfu,subId=packed&0xffffu;
    PoliticsView v;DoctrineVec folders,subs;
    if(!OfficerDoctrineBindingsReady() || !PoliticsCurrent(v) ||
       !OfficerReadDoctrineDb(A1194(0x33dd2e0),64,folders) || !OfficerReadDoctrineDb(A1194(0x33dd2f0),4096,subs) ||
       folderIdx>=folders.count || subId>=subs.count || slotIdx>=16)return -1;
    uintptr_t fld=0,sub=0;
    if(!Ptr((void*)(folders.items+folderIdx*8),fld) || !ResearchObject(fld,A1194(0x2796f30)) ||
       !Ptr((void*)(subs.items+subId*8),sub) || !ResearchObject(sub,A1194(0x27972a0)))return -1;
    uintptr_t status=((uintptr_t (__fastcall*)(unsigned*))(g_base+A1194(0x1461130)))(&v.own.country);
    if(!ResearchObject(status,A1194(0x29e1d48)))return -1;
    uintptr_t ts=(uintptr_t)((void* (__fastcall*)(void*,void*))(g_base+A1194(0x1465220)))((void*)status,(void*)fld);
    if(!ts)return -1;
    uintptr_t slotsArr=0;unsigned slotCnt=0;
    if(!Ptr((void*)(ts+0x18),slotsArr) || !Read((void*)(ts+0x24),&slotCnt,4) || slotIdx>=slotCnt)return -1;
    uintptr_t uSub=0;Ptr((void*)(slotsArr+slotIdx*0x60+0x08),uSub);
    return uSub==sub?1:0;
}

int ProductionSetMio(unsigned packed) {
    unsigned lineIdx=packed>>16,mioIdx=packed&0xffffu;
    ConstructionView view;uintptr_t line=0;std::vector<uintptr_t> mios;
    if(!OfficerMioBindingsReady() || !ProductionBindings() || !ProductionCurrent(view) ||
       !NativeAdapter_TimeCanControl() || !ProductionLine(view,lineIdx,line) ||
       !OfficerReadMioList(view.own.owner,mios))return 0;
    uintptr_t mio=0;
    if(mioIdx!=0xffffu) {
        if(mioIdx>=mios.size() || !mios[mioIdx])return 0;
        mio=mios[mioIdx];
    }
    void* cmd=((void* (__fastcall*)(size_t))(g_base+A1194(0x25a01dc)))(0x40);if(!cmd)return 0;
    memset(cmd,0,0x40);
    ((void* (__fastcall*)(void*,unsigned*,void*,void*))(g_base+A1194(0x1a315c0)))(cmd,&view.own.country,(void*)(line+8),(void*)mio);
    return OfficerCommandQueueSubmit(cmd,A1194(0x2a9c430))?1:0;
}

int ProductionMioApplied(unsigned packed) {
    unsigned lineIdx=packed>>16,mioIdx=packed&0xffffu;
    ConstructionView view;uintptr_t line=0;std::vector<uintptr_t> mios;
    if(!OfficerMioBindingsReady() || !ProductionBindings() || !ProductionCurrent(view) ||
       !ProductionLine(view,lineIdx,line) || !OfficerReadMioList(view.own.owner,mios))return -1;
    uint64_t expectedId=0,actualId=0;
    if(mioIdx!=0xffffu) {
        if(mioIdx>=mios.size() || !mios[mioIdx])return -1;
        if(!Read((void*)(mios[mioIdx]+8),&expectedId,8))return -1;
    }
    if(!Read((void*)(line+0x90),&actualId,8))return -1;
    return actualId==expectedId?1:0;
}

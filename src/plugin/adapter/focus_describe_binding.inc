bool FocusDescribeBindings() {
    if(!FocusBindings()||!AgentVersionNew(g_sha.c_str()))return false;
    const DWORD funcs[]={A1194(0x2eafe0),A1194(0x2eb580),A1194(0x57bdb0),A1194(0x581970),A1194(0x57c5f0)};
    for(DWORD fn:funcs)if(!TimeCode(fn,64))return false;
    return LoadedTable(A1194(0x27b7850));
}
bool FocusDescribeGroupKeys(uintptr_t groupPtr,std::vector<std::string>& out) {
    out.clear();
    if(!groupPtr||!ResearchObject(groupPtr,A1194(0x27b7850)))return false;
    uintptr_t items=0;unsigned count=0;
    if(!Ptr((void*)(groupPtr+0x20),items)||!Read((void*)(groupPtr+0x2c),&count,4)||count>64)return false;
    if(!count)return true;
    if(!items)return false;
    for(unsigned i=0;i<count;++i) {
        std::string key;
        if(PoliticsText(items+(size_t)i*sizeof(NativeString),key))out.push_back(std::move(key));
    }
    return true;
}
bool FocusDescribeJson(const char* path,unsigned index) {
    FocusView view;uintptr_t item=0;std::string key;
    if(!path||!FocusDescribeBindings()||!FocusCurrent(view)||!FocusItem(view,index,item,key))return false;
    FocusCostView cost;long long duration=0;
    bool hasDuration=FocusCosts(view,cost)&&FocusDuration(view,item,duration);
    int rawBase=0,rawExtra=0;
    if(!hasDuration) {
        Read((void*)(item+0x118),&rawExtra,4);
        Read((void*)(item+0x120),&rawBase,4);
        duration=(long long)(rawBase+rawExtra)*7ll;
        hasDuration=duration>0&&duration<=3650;
    }
    std::string title,desc,rewardDesc;
    if(!NativeLocalizeText(key,title))title.clear();
    NativeString descNs={};descNs.cap=15;
    ((void (__fastcall*)(void*,NativeString*,const unsigned*))(g_base+A1194(0x2eafe0)))((void*)item,&descNs,&view.own.country);
    if(!NativeTextConsume(descNs,desc))desc.clear();
    if(desc.empty())NativeLocalizeText(key+"_desc",desc);
    __declspec(align(16)) unsigned char scope[512]={};
    ((void* (__fastcall*)(void*,unsigned))(g_base+A1194(0x57bdb0)))(scope,0);
    ((void (__fastcall*)(void*,const unsigned*,unsigned char))(g_base+A1194(0x581970)))(scope,&view.own.country,1);
    NativeString rewardNs={};rewardNs.cap=15;
    ((void (__fastcall*)(void*,NativeString*,unsigned char,void*))(g_base+A1194(0x2eb580)))((void*)item,&rewardNs,1,scope);
    ((void (__fastcall*)(void*))(g_base+A1194(0x57c5f0)))(scope);
    if(!NativeTextConsume(rewardNs,rewardDesc))rewardDesc.clear();
    FILE* f=nullptr;
    if(fopen_s(&f,path,"wb")||!f)return false;
    fprintf(f,"{\"available\":true,\"country_id\":%u,\"focus\":%u,\"key\":",view.own.country,index);
    ResearchJsonString(f,key);
    fprintf(f,",\"name\":");if(!title.empty())ResearchJsonString(f,title);else fprintf(f,"null");
    fprintf(f,",\"description\":");if(!desc.empty())ResearchJsonString(f,desc);else fprintf(f,"null");
    fprintf(f,",\"reward_description\":");if(!rewardDesc.empty())ResearchJsonString(f,rewardDesc);else fprintf(f,"null");
    if(hasDuration)fprintf(f,",\"required_progress_days_raw\":\"%lld\"",duration);
    uintptr_t prereqArr=0,exclArr=0;unsigned prereqCount=0,exclCount=0;
    fprintf(f,",\"prerequisites\":[");
    if(Ptr((void*)(item+0x570),prereqArr)&&Read((void*)(item+0x57c),&prereqCount,4)&&prereqArr&&prereqCount<=64) {
        unsigned n=0;
        for(unsigned i=0;i<prereqCount;++i) {
            uintptr_t g=0;std::vector<std::string> keys;
            if(!Ptr((void*)(prereqArr+i*8),g)||!FocusDescribeGroupKeys(g,keys)||keys.empty())continue;
            fprintf(f,"%s[",n++?",":"");
            for(size_t j=0;j<keys.size();++j){fprintf(f,"%s",j?",":"");ResearchJsonString(f,keys[j]);}
            fprintf(f,"]");
        }
    }
    fprintf(f,"],\"mutually_exclusive\":[");
    if(Ptr((void*)(item+0x588),exclArr)&&Read((void*)(item+0x594),&exclCount,4)&&exclArr&&exclCount<=64) {
        unsigned n=0;
        for(unsigned i=0;i<exclCount;++i) {
            uintptr_t g=0;std::vector<std::string> keys;
            if(!Ptr((void*)(exclArr+i*8),g)||!FocusDescribeGroupKeys(g,keys))continue;
            for(const auto& k:keys){fprintf(f,"%s",n++?",":"");ResearchJsonString(f,k);}
        }
    }
    fprintf(f,"],\"current_focus\":%s}",view.current==item?"true":"false");
    return fclose(f)==0;
}

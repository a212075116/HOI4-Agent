bool LocalizationBindings() {
    if(!AgentVersionNew(g_sha.c_str()))return false;
    const BYTE resolvePrefix[]={0x48,0x8b,0x05};
    const BYTE resolveHash[]={0x49,0xb8,0x25,0x23,0x22,0x84,0xe4,0x9c,0xf2,0xcb};
    const BYTE lookupPrefix[]={0x48,0x63,0x41,0x2c,0x4c,0x8b,0xd2,0x85,0xc0};
    const BYTE* p1=FileAt(A1194(0x241f170),17);
    const BYTE* p2=FileAt(A1194(0x241f0e0),sizeof(lookupPrefix));
    return p1 && p2 && !memcmp(p1,resolvePrefix,3) && !memcmp(p1+7,resolveHash,sizeof(resolveHash)) &&
        !memcmp(p2,lookupPrefix,sizeof(lookupPrefix)) && TimeCode(A1194(0x241f170),64) && TimeCode(A1194(0x241f0e0),64);
}
bool LocalizationLanguage(std::string& out) {
    out.clear();
    if(!LocalizationBindings())return false;
    return PoliticsText((uintptr_t)(g_base+A1194(0x343e5f8)),out);
}
bool LocalizationReadCString(const char* ptr,std::string& out) {
    out.clear();
    if(!ptr)return false;
    uintptr_t cur=(uintptr_t)ptr;
    while(out.size()<4096) {
        size_t pageLeft=0x1000u-(size_t)(cur&0xfffu);
        size_t chunk=pageLeft<64?pageLeft:64;
        if(out.size()+chunk>4096)chunk=4096-out.size();
        char buf[64];
        if(!Read((const void*)cur,buf,chunk))return false;
        for(size_t i=0;i<chunk;++i) {
            if(buf[i]==0)return true;
            out.push_back(buf[i]);
        }
        cur+=chunk;
    }
    return true;
}
bool NativeLocalizeRaw(const std::string& key,std::string& out) {
    out.clear();
    if(key.empty()||key.size()>240||!LocalizationBindings())return false;
    const char* raw=((const char* (__fastcall*)(const char*,int))(g_base+A1194(0x241f170)))(key.c_str(),(int)key.size());
    if(!raw)return false;
    return LocalizationReadCString(raw,out);
}
static bool LocalizationIsKeyChar(unsigned char c) {
    return (c>='a'&&c<='z')||(c>='A'&&c<='Z')||(c>='0'&&c<='9')||c=='_'||c=='.'||c=='-';
}
bool NativeLocalizeText(const std::string& key,std::string& out,int depth=0) {
    out.clear();
    if(depth>5)return false;
    std::string raw;
    if(!NativeLocalizeRaw(key,raw))return false;
    std::string expanded;
    expanded.reserve(raw.size());
    for(size_t i=0;i<raw.size();) {
        if(raw[i]=='$') {
            size_t end=raw.find('$',i+1);
            if(end!=std::string::npos && end>i+1 && end-i<=240) {
                std::string token=raw.substr(i+1,end-i-1);
                size_t bar=token.find('|');
                std::string innerKey=(bar==std::string::npos)?token:token.substr(0,bar);
                bool valid=!innerKey.empty();
                for(unsigned char c:innerKey)if(!LocalizationIsKeyChar(c)){valid=false;break;}
                std::string innerVal;
                if(valid && NativeLocalizeText(innerKey,innerVal,depth+1)) {
                    expanded+=innerVal;
                    i=end+1;
                    continue;
                }
            }
        }
        expanded.push_back(raw[i++]);
    }
    out.swap(expanded);
    return true;
}
void EmitJsonLocalized(FILE* f,const char* field,const std::string& key) {
    std::string loc;
    fprintf(f,",\"%s\":",field);
    if(NativeLocalizeText(key,loc))ResearchJsonString(f,loc);else fprintf(f,"null");
}
bool LocalizeJson(const char* requestPath,const char* outputPath) {
    if(!requestPath||!outputPath||!LocalizationBindings())return false;
    FILE* req=nullptr;
    if(fopen_s(&req,requestPath,"rb")||!req)return false;
    std::vector<std::string> keys;
    std::set<std::string> seen;
    char line[512];
    while(keys.size()<4096 && fgets(line,sizeof(line),req)) {
        std::string key(line);
        while(!key.empty() && (key.back()=='\n'||key.back()=='\r'||key.back()==' '||key.back()=='\t'))key.pop_back();
        size_t start=0;
        while(start<key.size() && (key[start]==' '||key[start]=='\t'))++start;
        if(start)key.erase(0,start);
        if(key.empty()||key.size()>240)continue;
        bool valid=true;
        for(unsigned char c:key)if(!LocalizationIsKeyChar(c)&&c!=':'){valid=false;break;}
        if(!valid)continue;
        if(seen.insert(key).second)keys.push_back(std::move(key));
    }
    fclose(req);
    FILE* f=nullptr;
    if(fopen_s(&f,outputPath,"wb")||!f)return false;
    std::string lang;
    bool hasLang=LocalizationLanguage(lang);
    fprintf(f,"{\"available\":true,\"language\":");
    if(hasLang)ResearchJsonString(f,lang);else fprintf(f,"null");
    fprintf(f,",\"total_keys\":%u,\"entries\":{",(unsigned)keys.size());
    unsigned resolved=0;
    std::vector<std::string> missing;
    for(size_t i=0;i<keys.size();++i) {
        std::string val;
        if(NativeLocalizeText(keys[i],val)) {
            fprintf(f,"%s",resolved?",":"");
            ResearchJsonString(f,keys[i]);
            fprintf(f,":");
            ResearchJsonString(f,val);
            ++resolved;
        } else {
            missing.push_back(keys[i]);
        }
    }
    fprintf(f,"},\"resolved_count\":%u,\"missing\":[",resolved);
    for(size_t i=0;i<missing.size();++i) {
        fprintf(f,"%s",i?",":"");
        ResearchJsonString(f,missing[i]);
    }
    fprintf(f,"]}");
    return fclose(f)==0;
}

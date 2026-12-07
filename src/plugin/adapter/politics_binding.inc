#include "diplomacy_binding.inc"
bool PoliticsText(uintptr_t address,std::string& out) {
    NativeString s={};if(!Read((void*)address,&s,sizeof(s)) || !s.size || s.size>240 || s.cap<s.size)return false;
    out.resize(s.size);return Read(NativeString_Data(&s),out.data(),s.size);
}
bool PoliticsPrices(long long purchase,long long removal,long long& required,long long& charge) {
    required=charge=0;
    if(purchase<0 || purchase>1000000000000ll || removal < -1000000000000ll || removal>1000000000000ll)return false;
    required=purchase+(removal>0?removal:0ll);charge=purchase+removal;if(charge<0)charge=0;
    return required<=1000000000000ll && charge<=1000000000000ll;
}

#include "law_effects_binding.inc"
#include "advisor_binding.inc"
struct PoliticsView {ResearchView own;uintptr_t status=0,db=0,items=0,slots=0;unsigned count=0,slotCount=0;long long pp=0,stability=0,war=0;std::vector<uintptr_t> allowed;};
struct PoliticsPlan {DWORD command=0,idea=0,group=0,status=0,db=0;};
PoliticsPlan g_politics;
bool PoliticsCode(DWORD fn) {DWORD bytes=NativeFunctionBytes(fn,16384);return bytes && TimeCode(fn,bytes);}
bool PoliticsBindings() {
    if(!ResearchBindings() || !ResearchType(g_politics.command,".?AVCReplaceIdeaCommand@@") ||
       !ResearchType(g_politics.idea,".?AVCIdea@@") || !ResearchType(g_politics.group,".?AVCIdeaGroupType@@") ||
       !ResearchType(g_politics.status,".?AVCPoliticalStatus@@") || !ResearchType(g_politics.db,".?AVCIdeaDatabase@@"))return false;
    if(AgentVersionNew(g_sha.c_str())) {
        if(g_politics.command!=A1194(0x2a11d88) || g_politics.idea!=A1194(0x29fdaf8) || g_politics.group!=A1194(0x29c36e0) || g_politics.status!=A1194(0x29ccb08) || g_politics.db!=A1194(0x29b9ee0) ||
           ResearchFileSlot(g_politics.command,9)!=A1194(0x11f1a90) || ResearchFileSlot(g_politics.command,10)!=A1194(0x11e3920))return false;
        const DWORD functions[]={A1194(0x11f1a90),A1194(0x11e3920),A1194(0x10586a0),A1194(0xbfc650),A1194(0x1058990),A1194(0x1058750),A1194(0x1052b80),A1194(0x1052c20),A1194(0x740530),A1194(0x741c50)};
        for(DWORD fn:functions)if(!PoliticsCode(fn))return false;
        const BYTE* guard=FileAt(A1194(0x1e127d),7);int delta=0;if(!guard||guard[0]!=0x80||guard[1]!=0x3d||guard[6]!=0)return false;
        memcpy(&delta,guard+2,4);
        return A1194(0x1e127d)+7+delta==A1194(0x3500369) && TimeCode(A1194(0x1e127d),7) && TimeCode(A1194(0x11d0640),56) &&
            TimeCode(A1194(0x7173e0),8) && TimeCode(A1194(0x1053fd0),12) && TimeCode(A1194(0xbfc7b0),14) && TimeCode(A1194(0x222f050),5);
    }
    if(ResearchFileSlot(g_politics.command,9)!=0x1165bf0 || ResearchFileSlot(g_politics.command,10)!=0x1159b70)return false;
    const DWORD functions[]={0x1165bf0,0x1159b70,0xfd3d00,0xba92b0,0xfd3ff0,0xfd3db0,0xfce1e0,0xfce280,0x6f8750,0x6f9e70};
    for(DWORD fn:functions)if(!PoliticsCode(fn))return false;
    const BYTE* pay=FileAt(0x11467dc,5);
    return pay && !memcmp(pay,"\xc6\x41\x40\x01\xc3",5) && TimeCode(0x11467a0,65) &&
        TimeCode(0x6cf890,8) && TimeCode(0xfcf630,12) && TimeCode(0xba9410,14) && TimeCode(0x21c9af0,16) && TimeCode(0x1c4379d,17);
}
DWORD PoliticsVersion(DWORD oldRva,DWORD newRva){return AgentVersionNew(g_sha.c_str())?A1194(newRva):oldRva;}
bool PoliticsCurrent(PoliticsView& v) {
    unsigned char bypass=1;
    if(!PoliticsBindings() || !ResearchCurrent(v.own) || !Read(g_base+PoliticsVersion(0x3452529,0x3500369),&bypass,1) || bypass ||
       !Ptr((BYTE*)v.own.owner+0xf90,v.status) || !ResearchObject(v.status,g_politics.status) ||
       !Read((BYTE*)v.status+0xe0,&v.pp,8) || v.pp < -1000000000000ll || v.pp>1000000000000ll ||
       !Ptr(g_base+PoliticsVersion(0x332ef30,0x33dd370),v.db) || !ResearchObject(v.db,g_politics.db) ||
       !Ptr((BYTE*)v.db+0x68,v.items) || !Read((BYTE*)v.db+0x74,&v.count,4) || !v.count || v.count>32768 ||
       !Ptr((BYTE*)v.status+0x80,v.slots) || !Read((BYTE*)v.status+0x8c,&v.slotCount,4) || !v.slotCount || v.slotCount>128)return false;
    uintptr_t available=0;unsigned count=0;
    if(!Ptr((BYTE*)v.status+0x38,available) || !Read((BYTE*)v.status+0x44,&count,4) || !count || count>32768)return false;
    v.allowed.resize(count);if(!Read((void*)available,v.allowed.data(),count*sizeof(uintptr_t)))return false;
    std::sort(v.allowed.begin(),v.allowed.end());
    ((void* (__fastcall*)(void*,long long*,void*))(g_base+PoliticsVersion(0x6f8750,0x740530)))((void*)v.own.owner,&v.stability,nullptr);
    ((void* (__fastcall*)(void*,long long*,void*))(g_base+PoliticsVersion(0x6f9e70,0x741c50)))((void*)v.own.owner,&v.war,nullptr);
    return v.stability>=0 && v.stability<=100000 && v.war>=0 && v.war<=100000;
}
bool PoliticsLaw(const PoliticsView& v,unsigned index,uintptr_t& item,uintptr_t& installed,std::string& name,std::string& group) {
    uintptr_t type=0,slot=0;unsigned groupIndex=0;unsigned char selectable=0;
    if(index>=v.count || !Ptr((BYTE*)v.items+index*8,item) || !ResearchObject(item,g_politics.idea) ||
       !Read((BYTE*)item+0x38,&selectable,1) || !selectable || !Ptr((BYTE*)item+0xaa0,type) ||
       !ResearchObject(type,g_politics.group) || !PoliticsText(type+0x38,group))return false;
    if(group!="economy" && group!="trade_laws" && group!="mobilization_laws")return false;
    if(!Read((BYTE*)type+0x5c,&groupIndex,4) || !groupIndex || groupIndex>v.slotCount ||
       !Ptr((BYTE*)v.slots+(groupIndex-1)*8,slot) || !Ptr((void*)slot,installed) || !PoliticsText(item+0x18,name))return false;
    if(item!=installed && !std::binary_search(v.allowed.begin(),v.allowed.end(),item))return false;
    uintptr_t oldGroup=0;return ResearchObject(installed,g_politics.idea) && Ptr((BYTE*)installed+0xaa0,oldGroup) && oldGroup==type;
}
unsigned char* PoliticsCommand(const PoliticsView& v,uintptr_t item,uintptr_t installed) {
    bool updated=AgentVersionNew(g_sha.c_str());
    void* memory=((void* (__fastcall*)(size_t))(g_base+PoliticsVersion(0x21c9af0,0x222f050)))(updated?64:72);if(!memory)return nullptr;
    auto command=(unsigned char* (__fastcall*)(void*,const unsigned*,void*,void*))(g_base+PoliticsVersion(0x11467a0,0x11d0640));
    unsigned char* result=command(memory,&v.own.country,(void*)installed,(void*)item);
    unsigned country=0;uintptr_t actual=0,previous=0;unsigned char pay=0;
    if(!result || result!=memory || !ResearchObject((uintptr_t)result,g_politics.command) ||
       !Read(result+0x28,&country,4) || country!=v.own.country || !Ptr(result+0x38,actual) || actual!=item || !Ptr(result+0x30,previous) || previous!=installed ||
       (!updated && (!Read(result+0x40,&pay,1) || pay!=1))) {ConstructionRelease(memory);return nullptr;}
    return result;
}
bool PoliticsSignature(unsigned long long& hash) {
    PoliticsView v;if(!PoliticsCurrent(v))return false;
    hash=1469598103934665603ull;
    for(long long n:{v.pp,v.stability,v.war,(long long)v.count}) {hash^=(uint64_t)n;hash*=1099511628211ull;}
    for(unsigned i=0;i<v.slotCount;++i) {uintptr_t slot=0,item=0;if(!Ptr((BYTE*)v.slots+i*8,slot)||!Ptr((void*)slot,item))return false;hash^=item;hash*=1099511628211ull;}
    for(uintptr_t item:v.allowed){hash^=item;hash*=1099511628211ull;}
    uint64_t diplomacy=hash;if(DiplomacySignature(diplomacy))hash=diplomacy;uint64_t decisions=hash;if(DecisionSignature(decisions))hash=decisions;
    uint64_t peace=hash;if(PeaceSignature(peace))hash=peace;
    uint64_t officer=hash;if(OfficerExtrasSignature(officer))hash=officer;
    return true;
}
bool PoliticsJson(const char* path,uint64_t world,uint64_t revision) {
    PoliticsView v;if(!PoliticsCurrent(v))return false;AdvisorView av;bool advisors=AdvisorsCurrent(av);FILE* f=nullptr;if(fopen_s(&f,path,"wb")||!f)return false;
    fprintf(f,"{\"country_id\":%u,\"fixed_scale\":100000,\"political_power_raw\":\"%lld\",\"stability_raw\":\"%lld\",\"war_support_raw\":\"%lld\",\"scope\":\"own_country_normal_laws_only\",\"advisors_available\":%s,\"laws\":[",v.own.country,v.pp,v.stability,v.war,advisors?"true":"false");
    bool ok=true;unsigned emitted=0;
    for(unsigned i=0;i<v.count;++i) {
        uintptr_t item=0,current=0;std::string name,group;
        if(!PoliticsLaw(v,i,item,current,name,group))continue;
        if(++emitted>128){ok=false;break;}
        long long cost=0,removal=0;((void* (__fastcall*)(void*,long long*,void*))(g_base+PoliticsVersion(0xba92b0,0xbfc650)))((void*)v.status,&cost,(void*)item);
        ((void* (__fastcall*)(void*,long long*,void*))(g_base+PoliticsVersion(0xba9410,0xbfc7b0)))((void*)v.status,&removal,(void*)current);
        long long charge=0,required=0;if(!PoliticsPrices(cost,removal,required,charge)){ok=false;break;}cost=required;
        bool room=true; // PoliticsLaw verified identical original law group for old/new.
        bool condition1=((unsigned char (__fastcall*)(void*,const unsigned*))(g_base+PoliticsVersion(0xfd3ff0,0x1058990)))((void*)item,&v.own.country)!=0;
        bool condition2=((unsigned char (__fastcall*)(void*,const unsigned*))(g_base+PoliticsVersion(0xfd3db0,0x1058750)))((void*)item,&v.own.country)!=0;
        void* category=((void* (__fastcall*)(void*))(g_base+PoliticsVersion(0xfcf630,0x1053fd0)))((void*)item);
        bool afford=category && ((unsigned char (__fastcall*)(void*,const unsigned*,long long))(g_base+PoliticsVersion(0xfce1e0,0x1052b80)))(category,&v.own.country,cost)!=0;
        unsigned char* command=PoliticsCommand(v,item,current);if(!command){ok=false;break;}
        bool allowed=((unsigned char (__fastcall*)(void*,void*))(g_base+PoliticsVersion(0x1165bf0,0x11f1a90)))(command,nullptr)!=0;ConstructionRelease(command);
        fprintf(f,"%s{\"id\":%u,\"name\":",emitted>1?",":"",i);ResearchJsonString(f,name);fprintf(f,",\"group\":");ResearchJsonString(f,group);
        fprintf(f,",\"installed\":%s,\"cost_raw\":\"%lld\",\"expected_charge_raw\":\"%lld\",\"removal_cost_raw\":\"%lld\",\"can_select\":%s,\"checks\":{\"replacement_same_group\":%s,\"native_condition_1\":%s,\"native_condition_2\":%s,\"affordable\":%s}",item==current?"true":"false",cost,charge,removal,allowed&&item!=current?"true":"false",room?"true":"false",condition1?"true":"false",condition2?"true":"false",afford?"true":"false");
        fprintf(f,",\"effects\":");LawEffectsJson(f,item);fprintf(f,"}");
    }
    fprintf(f,"],\"advisors\":");if(!AdvisorsJson(f))ok=false;fprintf(f,",\"diplomacy\":");DiplomacyJson(f,v.own);fprintf(f,",\"decisions\":");DecisionJson(f);PoliticsExtrasJson(f);
    PeaceView peace;bool peaceAvailable=AgentVersionNew(g_sha.c_str())&&PeaceCollect(peace);fprintf(f,",\"peace\":");PeaceWrite(f,peace,peaceAvailable);fprintf(f,"}");
    if(fclose(f))ok=false;if(ok&&peaceAvailable)PeaceBind(peace,world,revision);else g_peaceQuote.valid=false;return ok;
}
int PoliticsSelect(unsigned index) {
    PoliticsView v;uintptr_t item=0,current=0;std::string name,group;
    if(!PoliticsCurrent(v)||!NativeAdapter_TimeCanControl()||!PoliticsLaw(v,index,item,current,name,group)||item==current)return 0;
    long long cost=0,removal=0;
    ((void* (__fastcall*)(void*,long long*,void*))(g_base+PoliticsVersion(0xba92b0,0xbfc650)))((void*)v.status,&cost,(void*)item);
    ((void* (__fastcall*)(void*,long long*,void*))(g_base+PoliticsVersion(0xba9410,0xbfc7b0)))((void*)v.status,&removal,(void*)current);
    long long required=0,charge=0;if(!PoliticsPrices(cost,removal,required,charge))return 0;
    unsigned char* command=PoliticsCommand(v,item,current);if(!command)return 0;
    if(!((unsigned char (__fastcall*)(void*,void*))(g_base+PoliticsVersion(0x1165bf0,0x11f1a90)))(command,nullptr)){ConstructionRelease(command);return 0;}
    uintptr_t app=0;if(!Ptr(g_base+NativeAdapter_Symbol(NSY_APP),app)){ConstructionRelease(command);return 0;}
    void* client=((void* (__fastcall*)(void*))(*(void***)app)[17])((void*)app);
    if(!client){ConstructionRelease(command);return 0;}
    return ((unsigned char (__fastcall*)(void*,void*,unsigned char))(g_base+g_research.queue))(client,command,0)?1:0;
}
int PoliticsSelected(unsigned index) {PoliticsView v;uintptr_t item=0,current=0;std::string name,group;if(!PoliticsCurrent(v)||!PoliticsLaw(v,index,item,current,name,group))return -1;return item==current?1:0;}

struct ResearchView {
    unsigned country=0,count=0,technologies=0;
    uintptr_t state=0,owner=0,status=0,slots=0,items=0;
};
struct ResearchPlan {DWORD command=0,slot=0,status=0,technology=0,definition=0,check=0,execute=0,country=0,getter=0,can=0,factory=0,queue=0,ownerOffset=0;bool ready=false;};
ResearchPlan g_research;
bool ResearchType(DWORD& table,const char* type) {
    if(!type)return false;
    struct CacheSlot { uint64_t epoch=0, hash=0; size_t rttiSize=0; DWORD table=0; bool valid=false; std::string key; };
    thread_local CacheSlot cache[128];
    uint64_t h=14695981039346656037ull;
    for(const unsigned char* s=(const unsigned char*)type;*s;++s){h^=*s;h*=1099511628211ull;}
    auto& slot=cache[h&127];
    if(slot.valid && slot.epoch==g_fileEpoch && slot.rttiSize==g_rtti.size() && slot.hash==h && strcmp(slot.key.c_str(),type)==0) {
        if(!slot.table || !LoadedTable(slot.table))return false;
        table=slot.table;return true;
    }
    auto found=g_rtti.find(std::make_pair(std::string(type),DWORD(0)));
    slot.epoch=g_fileEpoch;slot.rttiSize=g_rtti.size();slot.hash=h;slot.key=type;slot.valid=true;
    slot.table=(found!=g_rtti.end() && found->second.size()==1)?found->second[0]:0;
    if(!slot.table || !LoadedTable(slot.table))return false;
    table=slot.table;return true;
}
DWORD ResearchFileSlot(DWORD table,unsigned index) {
    const BYTE* bytes=FileAt(table+index*8,8);ULONGLONG value=0;if(!bytes)return 0;memcpy(&value,bytes,8);
    return value>=g_preferred && value-g_preferred<=MAXDWORD?(DWORD)(value-g_preferred):0;
}
DWORD ResearchCall(DWORD function,DWORD offset) {
    const BYTE* code=FileAt(function+offset,5);int delta=0;if(!code||code[0]!=0xe8)return 0;
    memcpy(&delta,code+1,4);return function+offset+5+delta;
}
DWORD ResearchFunctionRoot(DWORD at) {
    const auto* dos=(const IMAGE_DOS_HEADER*)g_file.data();const auto* nt=(const IMAGE_NT_HEADERS64*)(g_file.data()+dos->e_lfanew);
    const auto& dir=nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_EXCEPTION];
    const auto* first=(const RUNTIME_FUNCTION*)FileAt(dir.VirtualAddress,dir.Size);if(!first)return 0;
    const auto* last=first+dir.Size/sizeof(RUNTIME_FUNCTION);
    auto found=std::upper_bound(first,last,at,[](DWORD a,const RUNTIME_FUNCTION& b){return a<b.BeginAddress;});
    if(found==first)return 0;--found;return at<found->EndAddress?CountryUnwindRoot(*found):0;
}
DWORD ResearchFactory(DWORD table,DWORD allocationBytes=0x40) {
    DWORD clone=ResearchFileSlot(table,13),result=0;unsigned count=0;
    for(const auto& section:g_sections)if(section.flags&IMAGE_SCN_MEM_EXECUTE) {
        const BYTE* bytes=g_file.data()+section.raw;
        for(DWORD i=0;i+7<=section.bytes;++i)if(bytes[i]>=0x48&&bytes[i]<=0x4f&&bytes[i+1]==0x8d&&(bytes[i+2]&0xc7)==0x05) {
            int delta=0;memcpy(&delta,bytes+i+3,4);if(section.rva+i+7+delta!=table)continue;
            DWORD root=ResearchFunctionRoot(section.rva+i);const BYTE* head=FileAt(root,32);
            BYTE allocation[5]={0xb9};memcpy(allocation+1,&allocationBytes,4);
            if(root && root!=clone && head)for(unsigned at=0;at+5<=32;++at)if(!memcmp(head+at,allocation,5)) {result=root;++count;break;}
        }
    }
    return count==1?result:0;
}
bool ResearchBindings() {
    if((!AgentVersionOld(g_sha.c_str()) && !AgentVersionNew(g_sha.c_str())) ||
       !NativeAdapter_GroupReady(NG_CORE) || !NativeAdapter_GroupReady(NG_DIAG))return false;
    if(!g_research.ready) {
        if(!ResearchType(g_research.command,".?AVCSetResearchCommand@@") || !ResearchType(g_research.slot,".?AVCResearchSlot@@") ||
           !ResearchType(g_research.status,".?AVCTechnologyStatus@@") || !ResearchType(g_research.technology,".?AVCTechnology@@") ||
           !ResearchType(g_research.definition,".?AVCTechnologyTemplate@@"))return false;
        g_research.check=ResearchFileSlot(g_research.command,9);g_research.execute=ResearchFileSlot(g_research.command,10);
        g_research.country=ResearchCall(g_research.check,0x16);g_research.getter=ResearchCall(g_research.check,0x1e);g_research.can=ResearchCall(g_research.check,0x4d);
        g_research.factory=ResearchFactory(g_research.command);
        if(!TimeBindings() || !g_research.factory || !g_research.country || !g_research.getter || !g_research.can)return false;
        const BYTE* getter=FileAt(g_research.getter,8);if(!getter||memcmp(getter,"\x48\x8b\x81",3)||getter[7]!=0xc3)return false;
        memcpy(&g_research.ownerOffset,getter+3,4);if(g_research.ownerOffset>0xffff)return false;
        DWORD size=NativeFunctionBytes(g_time.speed,4096);const BYTE* code=FileAt(g_time.speed,size);unsigned matches=0;
        const BYTE queuePrefix[]={0x45,0x33,0xc0,0x48,0x8b,0xd7,0x48,0x8b,0xcb};
        if(!code)return false;
        for(DWORD i=0;i+14<=size;++i)if(!memcmp(code+i,queuePrefix,sizeof(queuePrefix))) {g_research.queue=ResearchCall(g_time.speed,i+9);++matches;}
        if(matches!=1 || !g_research.queue)return false;
        g_research.ready=true;
    }
    const DWORD functions[]={g_research.country,g_research.factory,g_research.check,g_research.execute,g_research.can,g_research.queue};
    for(DWORD fn:functions)if(!TimeCode(fn))return false;
    if(!TimeCode(g_research.getter,8))return false;
    uintptr_t checkSlot=0;
    if(!Ptr(g_base+g_research.command+9*8,checkSlot) || checkSlot!=(uintptr_t)(g_base+g_research.check))return false;
    const BYTE* check=FileAt(g_research.check,0x38);
    return check && check[0x16]==0xe8 && check[0x1e]==0xe8 &&
        TimeCode(g_research.check) && TimeCode(g_research.execute);
}
bool ResearchObject(uintptr_t object,DWORD table) {
    uintptr_t vt=0;return object && Ptr((void*)object,vt) && vt==(uintptr_t)(g_base+table);
}
bool ResearchCurrent(ResearchView& view) {
    unsigned id=0;if(!ResearchBindings() || ReadPlayerCountry(id)!=APC_READY)return false;
    view.country=id;
    view.owner=(uintptr_t)((void* (__fastcall*)(unsigned*))(g_base+g_research.country))(&id);
    if(!view.owner || !Ptr(g_base+NativeAdapter_Symbol(NSY_GAMESTATE),view.state) ||
       !Ptr((void*)(view.owner+g_research.ownerOffset),view.status) || !ResearchObject(view.status,g_research.status) ||
       !Read((void*)(view.status+0xac),&view.count,4) || view.count>16 ||
       !Ptr((void*)(view.status+0xa0),view.slots) || !Read((void*)(view.status+0x94),&view.technologies,4) ||
       !view.technologies || view.technologies>4096 || !Ptr((void*)(view.status+0x88),view.items))return false;
    return true;
}
bool ResearchDefinition(uintptr_t tech,unsigned& id,std::string& name) {
    unsigned char enabled=0;NativeString text={};
    if(!ResearchObject(tech,g_research.definition) || !Read((void*)(tech+0x38),&id,4) || !id || id>4096 ||
       !Read((void*)(tech+0x40),&enabled,1) || !enabled || !Read((void*)(tech+0x10),&text,sizeof(text)) ||
       !text.size || text.size>240 || text.cap<text.size)return false;
    name.resize(text.size);return Read(NativeString_Data(&text),name.data(),text.size);
}
bool ResearchSlot(const ResearchView& view,unsigned index,uintptr_t& object,uintptr_t& active) {
    return index<view.count && Ptr((void*)(view.slots+index*8),object) && ResearchObject(object,g_research.slot) && Ptr((void*)(object+0x18),active);
}
#include "research_cost_binding.inc"
static uintptr_t g_lastClosedTechView = 0;
static uintptr_t g_lastClosedTechTreeView = 0;

bool ResearchScreenState(bool& ready, bool& open, uintptr_t* techViewOut = nullptr, uintptr_t* techTreeOut = nullptr) {
    ready = false;
    open = false;
    if(techViewOut)*techViewOut = 0;
    if(techTreeOut)*techTreeOut = 0;
    if(!UiPopupWitnessesReady())return true;
    unsigned country = 0;
    if(ReadPlayerCountry(country) != APC_READY || !country)return true;
    uintptr_t app = 0;
    if(!Ptr(g_base + NativeAdapter_Symbol(NSY_APP), app) || !UiObjectMatchesVtable(app, kRvaInGameIdlerVt))return true;
    uintptr_t vt = 0, slot23 = 0;
    if(!Ptr((void*)app, vt) || !Ptr((void*)(vt + 23 * 8), slot23) || slot23 != (uintptr_t)(g_base + kRvaInGameIdlerGetHandler))return true;
    uintptr_t handler = ((uintptr_t (__fastcall*)(uintptr_t))(g_base + kRvaInGameIdlerGetHandler))(app);
    if(!handler)return true;
    uintptr_t tv = 0, ttv = 0;
    Ptr((void*)(handler + 0xf0), tv);
    Ptr((void*)(handler + 0xf8), ttv);
    bool tvOk = UiObjectMatchesVtable(tv, kRvaTechViewVt);
    bool ttvOk = UiObjectMatchesVtable(ttv, kRvaTechTreeViewVt);
    if(!tvOk && !ttvOk)return true;
    ready = true;
    auto isVis = [&](uintptr_t v) -> bool {
        uintptr_t vvt = 0, s5 = 0;
        if(!v || !Ptr((void*)v, vvt) || !Ptr((void*)(vvt + 5 * 8), s5) || s5 != (uintptr_t)(g_base + kRvaViewIsVisible))return false;
        return ((unsigned char (__fastcall*)(uintptr_t))(g_base + kRvaViewIsVisible))(v) != 0;
    };
    if(tvOk && isVis(tv)) {open = true; if(techViewOut)*techViewOut = tv;}
    if(ttvOk && isVis(ttv)) {open = true; if(techTreeOut)*techTreeOut = ttv;}
    return true;
}

bool ResearchCloseScreen(void) {
    bool ready = false, open = false;
    uintptr_t tv = 0, ttv = 0;
    if(!ResearchScreenState(ready, open, &tv, &ttv) || !ready || !open)return false;
    g_lastClosedTechView = 0;
    g_lastClosedTechTreeView = 0;
    if(tv) {
        uintptr_t vvt = 0, s7 = 0;
        if(!Ptr((void*)tv, vvt) || !Ptr((void*)(vvt + 7 * 8), s7) || s7 != (uintptr_t)(g_base + kRvaTechViewHide))return false;
        ((void (__fastcall*)(uintptr_t))(g_base + kRvaTechViewHide))(tv);
        g_lastClosedTechView = tv;
    }
    if(ttv) {
        uintptr_t vvt = 0, s7 = 0;
        if(!Ptr((void*)ttv, vvt) || !Ptr((void*)(vvt + 7 * 8), s7) || s7 != (uintptr_t)(g_base + kRvaTechTreeViewHide))return false;
        ((void (__fastcall*)(uintptr_t))(g_base + kRvaTechTreeViewHide))(ttv);
        g_lastClosedTechTreeView = ttv;
    }
    return g_lastClosedTechView != 0 || g_lastClosedTechTreeView != 0;
}

int ResearchScreenClosed(void) {
    bool ready = false, open = false;
    if(!ResearchScreenState(ready, open) || !ready)return -1;
    return open ? 0 : 1;
}

int ResearchHasIdleSlot(void) {
    ResearchView view;
    if(!ResearchCurrent(view))return -1;
    for(unsigned i = 0; i < view.count; ++i) {
        uintptr_t slot = 0, active = 0;
        if(!ResearchSlot(view, i, slot, active))return -1;
        if(!active)return 1;
    }
    return 0;
}

int ResearchAutoClose(int onlyWhenFull) {
    if(onlyWhenFull) {
        int idle = ResearchHasIdleSlot();
        if(idle != 0)return idle > 0 ? 1 : 0;
    }
    bool ready = false, open = false;
    if(!ResearchScreenState(ready, open) || !ready)return 0;
    if(!open)return 1;
    return ResearchCloseScreen() ? 1 : 0;
}

bool ResearchSignature(uint64_t& hash) {
    ResearchView view;if(!ResearchCurrent(view))return false;
    hash=1469598103934665603ull;
    auto add=[&](uint64_t value){hash^=value;hash*=1099511628211ull;};
    add(view.country);add(view.count);ResearchCostContext cost;add(ResearchCostContextRead(cost)?1:0);if(cost.ready)add((uint64_t)cost.base);
    for(unsigned i=0;i<view.count;++i) {
        uintptr_t slot=0,active=0,definition=0;long long progress=0,bank=0;unsigned id=0;std::string name;
        if(!ResearchSlot(view,i,slot,active) || !Read((void*)(slot+0x20),&bank,8))return false;
        if(active && (!ResearchObject(active,g_research.technology) || !Ptr((void*)(active+0x160),definition) ||
           !ResearchDefinition(definition,id,name) || !Read((void*)(active+0x198),&progress,8)))return false;
        add(i);add(id);add((uint64_t)progress);add((uint64_t)bank);
    }
    bool screenReady=false,screenOpen=false;ResearchScreenState(screenReady,screenOpen);
    hash^=(screenOpen?1ull:0ull)|(screenReady?2ull:0ull);hash*=1099511628211ull;
    if(!SpecialProjectsSignature(hash))return false;
    unsigned again=0;uintptr_t state=0;return ReadPlayerCountry(again)==APC_READY && again==view.country && Ptr(g_base+NativeAdapter_Symbol(NSY_GAMESTATE),state) && state==view.state;
}

static void ResearchJsonString(FILE* file,const std::string& value) {
    fputc('"',file);
    for(unsigned char c:value) {if(c=='"'||c=='\\') {fputc('\\',file);fputc(c,file);}else if(c<32)fprintf(file,"\\u%04x",c);else fputc(c,file);}
    fputc('"',file);
}
bool ResearchWriteJson(const char* path) {
    ResearchView view;uint64_t before=0,after=0;if(!ResearchCurrent(view) || !ResearchSignature(before))return false;
    FILE* file=nullptr;if(fopen_s(&file,path,"wb") || !file)return false;
    std::string tag;uintptr_t names=0;NativeString text={};
    if(Ptr((void*)(view.state+0x358),names) && Read((void*)(names+view.country*32),&text,sizeof(text)) && text.size==3 && text.cap>=3) {
        tag.resize(3);if(!Read(NativeString_Data(&text),tag.data(),3))tag.clear();
    }
    bool screenReady=false,screenOpen=false;ResearchScreenState(screenReady,screenOpen);
    fprintf(file,"{\"country\":{\"id\":%u,\"tag\":",view.country);ResearchJsonString(file,tag);
    fprintf(file,"},\"replacement_available\":%s,\"tech_screen_open\":%s,\"close_screen_available\":%s",AgentVersionNew(g_sha.c_str())?"true":"false",screenOpen?"true":"false",screenReady?"true":"false");WaitCatalogJson(file);fprintf(file,",\"slot_count\":%u,\"slots\":[",view.count);
    ResearchCostContext cost;ResearchCostContextRead(cost);if(cost.ready&&!ResearchNamesBuild(view,cost))cost.ready=false;bool ok=true;
    for(unsigned i=0;i<view.count && ok;++i) {
        uintptr_t slot=0,active=0,definition=0;unsigned id=0;std::string name;long long progress=0,bank=0;
        ok=ResearchSlot(view,i,slot,active) && Read((void*)(slot+0x20),&bank,8);
        if(active)ok=ok && ResearchObject(active,g_research.technology) && Ptr((void*)(active+0x160),definition) &&
            ResearchDefinition(definition,id,name) && Read((void*)(active+0x198),&progress,8);
        fprintf(file,"%s{\"slot\":%u,\"technology_id\":%u,\"technology\":",i?",":"",i,id);ResearchJsonString(file,name);
        fprintf(file,",\"progress_raw\":%lld,\"bank_raw\":%lld",progress,bank);
        if(active&&ok)ok=ResearchDecisionJson(file,view,active,definition,cost);fprintf(file,"}");
    }
    fprintf(file,"],\"candidates\":[");unsigned included=0,examined=0;
    for(unsigned i=0;i<view.technologies && ok && included<256;++i) {
        uintptr_t item=0,definition=0;unsigned id=0;std::string name;
        if(!Ptr((void*)(view.items+i*8),item) || !ResearchObject(item,g_research.technology) || !Ptr((void*)(item+0x160),definition)) {ok=false;break;}
        ++examined;if(!ResearchDefinition(definition,id,name))continue;
        if(!((unsigned char (__fastcall*)(void*,void*,unsigned char))(g_base+g_research.can))((void*)view.status,(void*)definition,0))continue;
        if(cost.xorReady) {bool xorBlocked=false;if(!ResearchXorInfo(view,item,nullptr,0,nullptr,xorBlocked)) {ok=false;break;}if(xorBlocked)continue;}
        if(cost.ready && ResearchCompletedWorkThreshold(item,definition,cost))continue;
        fprintf(file,"%s{\"id\":%u,\"name\":",included?",":"",id);ResearchJsonString(file,name);fprintf(file,",\"native_start_check_passed\":true");if(!ResearchDecisionJson(file,view,item,definition,cost)){ok=false;break;}fprintf(file,"}");++included;
    }
    fprintf(file,"],\"candidate_limit\":256,\"catalog_complete\":%s,\"technology_count\":%u,\"signature\":\"%016llx\",\"progress_units\":\"engine_fixed_point_work_not_percentage\"",examined==view.technologies?"true":"false",view.technologies,before);
    SpecialProjectsJson(file);
    fputc('}',file);
    if(fclose(file))ok=false;
    return ok && ResearchSignature(after) && before==after;
}
int ResearchSet(unsigned slotIndex,unsigned technologyId,bool replace) {
    if(replace && !AgentVersionNew(g_sha.c_str()))return 0;
    ResearchView view;if(!ResearchCurrent(view) || !NativeAdapter_TimeCanControl() || slotIndex>=view.count || !technologyId || technologyId>view.technologies)return 0;
    uintptr_t slot=0,active=0,item=0,definition=0;unsigned id=0;std::string name;
    if(!ResearchSlot(view,slotIndex,slot,active) || (replace?!active:!!active) || !Ptr((void*)(view.items+(technologyId-1)*8),item) ||
       !ResearchObject(item,g_research.technology) || !Ptr((void*)(item+0x160),definition) || !ResearchDefinition(definition,id,name) || id!=technologyId)return 0;
    if(replace) {
        if(!ResearchObject(active,g_research.technology) || active==item)return 0;
        for(unsigned i=0;i<view.count;++i)if(i!=slotIndex) {
            uintptr_t otherSlot=0,other=0;
            if(!ResearchSlot(view,i,otherSlot,other) || (other && !ResearchObject(other,g_research.technology)) || other==item)return 0;
        }
    }
    if(!((unsigned char (__fastcall*)(void*,void*,unsigned char))(g_base+g_research.can))((void*)view.status,(void*)definition,0))return 0;
    ResearchCostContext cost;ResearchCostContextRead(cost);
    if(AgentVersionNew(g_sha.c_str()) && !cost.xorReady)return 0;
    if(cost.xorReady) {bool xorBlocked=false;if(!ResearchXorInfo(view,item,nullptr,0,nullptr,xorBlocked) || xorBlocked)return 0;}
    if(cost.ready && ResearchCompletedWorkThreshold(item,definition,cost))return 0;
    unsigned char* command=(unsigned char*)((void* (__fastcall*)(void))(g_base+g_research.factory))();if(!command)return 0;
    if(!ResearchObject((uintptr_t)command,g_research.command))return 0;
    *(unsigned*)(command+0x28)=view.country;*(void**)(command+0x30)=(void*)definition;*(unsigned*)(command+0x38)=slotIndex;command[0x3c]=0;
    void** table=*(void***)command;
    if(table!=(void**)(g_base+g_research.command) || !((unsigned char (__fastcall*)(void*))table[9])(command)) {
        ((void* (__fastcall*)(void*,unsigned))table[0])(command,1);return 0;
    }
    uintptr_t app=0;if(!Ptr(g_base+NativeAdapter_Symbol(NSY_APP),app)) {((void* (__fastcall*)(void*,unsigned))table[0])(command,1);return 0;}
    void* client=((void* (__fastcall*)(void*))(*(void***)app)[17])((void*)app);
    if(!client) {((void* (__fastcall*)(void*,unsigned))table[0])(command,1);return 0;}
    return ((unsigned char (__fastcall*)(void*,void*,unsigned char))(g_base+g_research.queue))(client,command,0)?1:0;
}
int ResearchStart(unsigned slot,unsigned technology) {return ResearchSet(slot,technology,false);}
int ResearchReplace(unsigned slot,unsigned technology) {return ResearchSet(slot,technology,true);}
int ResearchSelected(unsigned index,unsigned id) {
    ResearchView view;uintptr_t slot=0,active=0,definition=0;unsigned found=0;std::string name;
    if(!ResearchCurrent(view) || !ResearchSlot(view,index,slot,active))return -1;
    if(!active)return 0;
    if(!Ptr((void*)(active+0x160),definition) || !ResearchDefinition(definition,found,name))return -1;
    return found==id?1:0;
}

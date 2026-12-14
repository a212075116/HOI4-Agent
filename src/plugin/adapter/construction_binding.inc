#include "construction_state_math.h"
#include "production_version.h"
struct ConstructionView {ResearchView own;uintptr_t production=0;};
struct ConstructionPlan {DWORD command=0,building=0,line=0,reference=0,factory=0,check=0,allocator=0;bool ready=false;};
ConstructionPlan g_construction;
const char* g_constructionReason="UNINITIALIZED";
bool ConstructionBindings() {
    if((!AgentVersionOld(g_sha.c_str()) && !AgentVersionNew(g_sha.c_str())) || !ResearchBindings())return false;
    if(!g_construction.ready) {
        if(!ResearchType(g_construction.command,".?AVCAddConstructionCommand@@") || !ResearchType(g_construction.building,".?AVCBuildingTemplate@@") ||
           !ResearchType(g_construction.line,".?AVCBuildingProductionLine@@") || !ResearchType(g_construction.reference,".?AVCBuildingReference@@"))return false;
        unsigned matches=0;
        for(const auto& section:g_sections)if(section.flags&IMAGE_SCN_MEM_EXECUTE) {
            const BYTE* data=g_file.data()+section.raw;
            for(DWORD i=0;i+7<=section.bytes;++i)if(data[i]==0x48&&data[i+1]==0x8d&&data[i+2]==0x05) {
                int delta=0;memcpy(&delta,data+i+3,4);if(section.rva+i+7+delta!=g_construction.command)continue;
                DWORD root=ResearchFunctionRoot(section.rva+i);const BYTE* head=FileAt(root,10);
                const BYTE prefix[]={0x48,0x89,0x5c,0x24,0x10,0x48,0x89,0x4c,0x24,8};
                if(head&&!memcmp(head,prefix,sizeof(prefix))) {g_construction.factory=root;++matches;}
            }
        }
        if(matches!=1)return false;
        g_construction.allocator=ResearchCall(ResearchFileSlot(g_construction.command,13),0xe);
        g_construction.check=ResearchFileSlot(g_construction.command,9);
        if(!g_construction.factory)return false;g_construction.ready=true;
    }
    if(AgentVersionNew(g_sha.c_str()))return g_construction.command==A1194(0x2a10b88) && g_construction.building==A1194(0x2861988) &&
        g_construction.line==A1194(0x29f8268) && g_construction.reference==A1194(0x29ee730) && g_construction.factory==A1194(0x11cc920) &&
        g_construction.allocator==A1194(0x25a01dc) && g_construction.check==A1194(0x11ecdb0) &&
        ResearchFileSlot(g_construction.command,10)==A1194(0x11daef0) && TimeCode(g_construction.factory) &&
        TimeCode(g_construction.allocator,16) && TimeCode(g_construction.check) && TimeCode(A1194(0x11daef0)) &&
        TimeCode(A1194(0xed0520)) && TimeCode(A1194(0xee2b30)) && TimeCode(A1194(0x145b900)) && TimeCode(A1194(0x1203d70)) &&
        TimeCode(A1194(0x1203950)) && TimeCode(A1194(0x253ecd0)) && TimeCode(A1194(0x11632b0));
    return TimeCode(g_construction.factory) && TimeCode(g_construction.check) && TimeCode(ResearchFileSlot(g_construction.command,10)) && TimeCode(0xe5f8c0) && TimeCode(0xe710f0) && TimeCode(0x13c09d0) && TimeCode(0x11771b0) && TimeCode(0x1176d70);
}
bool ConstructionCurrent(ConstructionView& view) {
    if(!ConstructionBindings() || !ResearchCurrent(view.own) || !Ptr((void*)(view.own.owner+0xf68),view.production))return false;
    if(AgentVersionNew(g_sha.c_str())) {DWORD type=0;return ResearchType(type,".?AVCProductionStatus@@") && type==A1194(0x29ed098) && ResearchObject(view.production,type);}
    return true;
}
bool ConstructionName(unsigned token,std::string& name) {
    uintptr_t string=(uintptr_t)((void* (__fastcall*)(unsigned))(g_base+(AgentVersionNew(g_sha.c_str())?A1194(0x253ecd0):0x24bc260)))(token);NativeString text={};
    if(!Read((void*)string,&text,sizeof(text)) || text.size>240 || text.cap<text.size)return false;
    name.resize(text.size);return !text.size || Read(NativeString_Data(&text),name.data(),text.size);
}
unsigned char* ConstructionCommand(const ConstructionView& view,unsigned location,unsigned token) {
    unsigned char* command=(unsigned char*)((void* (__fastcall*)(size_t))(g_base+g_construction.allocator))(0x50);
    if(command)((void* (__fastcall*)(void*))(g_base+g_construction.factory))(command);
    if(!command || !ResearchObject((uintptr_t)command,g_construction.command))return nullptr;
    *(unsigned*)(command+0x28)=view.own.country;*(int*)(command+0x38)=(int)location;*(unsigned*)(command+0x3c)=token;
    *(unsigned*)(command+0x40)=0;*(unsigned*)(command+0x48)=1;command[0x4c]=ConstructionAppendPlacement();return command;
}
void ConstructionRelease(void* command) {if(command)((void* (__fastcall*)(void*,unsigned))(*(void***)command)[0])(command,1);}
bool ConstructionLineBuilding(uintptr_t line,uintptr_t& building) {
    DWORD type=0;return Ptr((void*)(line+ConstructionLineBuildingOffset(AgentVersionNew(g_sha.c_str()))),building) &&
        building && ResearchType(type,".?AVCBuilding@@") && ResearchObject(building,type);
}
uintptr_t ConstructionRegion(void* command) {return (uintptr_t)((void* (__fastcall*)(void*))(g_base+(AgentVersionNew(g_sha.c_str())?A1194(0x145b900):0x13c09d0)))((char*)command+0x30);}
bool ConstructionOwned(const ConstructionView& view,uintptr_t region) {
    if(!region)return false;
    unsigned* owner=((unsigned* (__fastcall*)(void*))(g_base+(AgentVersionNew(g_sha.c_str())?A1194(0x1203950):0x1176d70)))((void*)region);
    uintptr_t state=(uintptr_t)((void* (__fastcall*)(void*))(g_base+(AgentVersionNew(g_sha.c_str())?A1194(0x1203d70):0x11771b0)))((void*)region);
    unsigned a=0,b=0;return state && Read(owner,&a,4)&&Read((void*)(state+0xcc),&b,4)&&a==view.own.country&&b==view.own.country;
}
#include "resource_context.inc"
#include "construction_state_context.inc"
#include "construction_context.inc"
bool ConstructionSupportedBuilding(const std::string& name) {
    return name=="industrial_complex" || name=="arms_factory" || name=="dockyard" ||
        name=="infrastructure" || name=="air_base" || name=="anti_air_building" ||
        name=="radar_station" || name=="synthetic_refinery" || name=="fuel_silo" ||
        name=="rocket_site" || name=="nuclear_reactor";
}
bool ConstructionJson(const char* path) {
    g_constructionReason="CURRENT_OR_BINDINGS";ConstructionView view;if(!ConstructionCurrent(view))return false;
    uintptr_t db=0,items=0;unsigned count=0;
    g_constructionReason="BUILDING_DATABASE";if(!Ptr(g_base+(AgentVersionNew(g_sha.c_str())?A1194(0x33dd268):0x332ee28),db) || !Ptr((void*)(db+0x40),items) || !Read((void*)(db+0x4c),&count,4) || count>256)return false;
    g_constructionReason="BUILDING_TYPES";unsigned civilian=0,military=0;std::vector<std::pair<unsigned,std::string>> types,supportedTypes;
    std::map<unsigned,std::string> tokenNames;
    for(unsigned i=1;i<count;++i) {
        uintptr_t item=0;unsigned token=0;std::string name;
        if(!Ptr((void*)(items+i*8),item) || !ResearchObject(item,g_construction.building) || !Read((void*)(item+8),&token,4) || !ConstructionName(token,name))return false;
        types.push_back({token,name});tokenNames[token]=name;
        if(name=="industrial_complex")civilian=token;
        if(name=="arms_factory")military=token;
        if(ConstructionSupportedBuilding(name))supportedTypes.push_back({token,name});
    }
    if(!civilian || !military){g_constructionReason="FACTORY_NAMES";return false;}
    g_constructionReason="FACTORY_COUNTERS";long long civ=0,mil=0;int civA=0,civB=0,milA=0,milB=0,usedA=0,usedB=0;
    unsigned shift=0;if(!AgentProductionShift(g_sha.c_str(),&shift))return false;
    if(!Read((void*)(view.production+0x378+shift),&civ,8)||!Read((void*)(view.production+0x2b8+shift),&mil,8)||
       !Read((void*)(view.production+0x3c0+shift),&civA,4)||!Read((void*)(view.production+0x3b8+shift),&civB,4)||
       !Read((void*)(view.production+0x300+shift),&milA,4)||!Read((void*)(view.production+0x2f8+shift),&milB,4)||
       !Read((void*)(view.production+0x3b0+shift),&usedA,4)||!Read((void*)(view.production+0x398+shift),&usedB,4))return false;
    long long civTotal=0,civFree=0,milTotal=0,milFree=0;
    if(!AgentFactoryCounts(civ,civA,civB,usedA,usedB,&civTotal,&civFree) ||
       !AgentFactoryCounts(mil,milA,milB,0,0,&milTotal,&milFree))return false;
    FILE* file=nullptr;if(fopen_s(&file,path,"wb")||!file)return false;
    fprintf(file,"{\"country_id\":%u,\"civilian_factories\":%lld,\"military_factories\":%lld,\"available_civilian_factories\":%lld,\"civilian_type\":%u,\"military_type\":%u,\"building_types\":{",view.own.country,civTotal,milTotal,civFree,civilian,military);
    for(size_t ti=0;ti<supportedTypes.size();++ti) {
        if(ti)fputc(',',file);
        ResearchJsonString(file,supportedTypes[ti].second);
        fprintf(file,":%u",supportedTypes[ti].first);
    }
    fprintf(file,"}");
    if(AgentVersion120x(g_sha.c_str())) {
        fprintf(file,",\"province_and_railway_supported\":true,\"province_building_types\":{");
        bool fp=true;
        for(const auto& tp : types) {
            if(tp.second=="naval_base"||tp.second=="bunker"||tp.second=="coastal_bunker"||tp.second=="supply_node"||
               tp.second=="land_facility"||tp.second=="naval_facility"||tp.second=="air_facility"||tp.second=="nuclear_facility") {
                if(!fp)fputc(',',file);
                fp=false;
                ResearchJsonString(file,tp.second);
                fprintf(file,":%u",tp.first);
            }
        }
        fprintf(file,"}");
    }
    fprintf(file,",\"locations\":[");
    g_constructionReason="LOCATIONS_OR_QUEUE";unsigned locations=0;int max=0;bool ok=Read((void*)(view.own.state+0x2d4),&max,4)&&max>0&&max<32768;
    unsigned char* command=ConstructionCommand(view,1,civilian);
    for(int id=1;ok&&command&&id<max;++id) {
        *(int*)(command+0x38)=id;uintptr_t region=ConstructionRegion(command);
        if(!ConstructionOwned(view,region))continue;
        bool allowed=false,armsAllowed=false;
        std::vector<unsigned> eligible;
        for(const auto& st:supportedTypes) {
            *(unsigned*)(command+0x3c)=st.first;
            bool can=((unsigned char (__fastcall*)(void*,void*))(g_base+g_construction.check))(command,nullptr)!=0;
            if(st.first==civilian)allowed=can;
            if(st.first==military)armsAllowed=can;
            if(can)eligible.push_back(st.first);
        }
        *(unsigned*)(command+0x3c)=civilian;
        fprintf(file,"%s{\"id\":%d,\"can_queue_civilian\":%s,\"can_queue_military\":%s,\"can_queue_types\":[",locations?",":"",id,allowed?"true":"false",armsAllowed?"true":"false");
        for(size_t ei=0;ei<eligible.size();++ei)fprintf(file,"%s%u",ei?",":"",eligible[ei]);
        fprintf(file,"]");
        ConstructionContextJson(file,region,id);fprintf(file,"}");++locations;
    }
    ConstructionRelease(command);fprintf(file,"],\"queue\":[");unsigned output=0;
    const unsigned vectors[]={0x70};
    for(unsigned offset:vectors) {
        uintptr_t data=0;unsigned size=0;if(!Ptr((void*)(view.production+offset),data)||!Read((void*)(view.production+offset+12),&size,4)||size>2048){ok=false;break;}
        for(unsigned i=0;i<size;++i) {
            uintptr_t line=0;if(!Ptr((void*)(data+i*8),line)){ok=false;break;}
            if(!ResearchObject(line,g_construction.line))continue;
            long long progress=0;unsigned amount=0;uintptr_t building=0;
            if(!Read((void*)(line+0x38),&progress,8)||!Read((void*)(line+ConstructionLineAmountOffset(AgentVersionNew(g_sha.c_str()))),&amount,4)||!ConstructionLineBuilding(line,building)){ok=false;break;}
            unsigned char reference[24]={0};((void* (__fastcall*)(void*,void*))(g_base+(AgentVersionNew(g_sha.c_str())?A1194(0x11632b0):0x10db880)))((void*)building,reference);
            unsigned location=0,type=0;memcpy(&location,reference+8,4);memcpy(&type,reference+12,4);
            long long cost=0,speed=0;int assigned=0;
            if(!Read((void*)(line+0x28),&cost,8)||!Read((void*)(line+0x30),&speed,8)||!Read((void*)(line+0x18),&assigned,4)||cost<0||speed<0||assigned<0||assigned>1000000){ok=false;break;}
            auto tn=tokenNames.find(type);
            fprintf(file,"%s{\"index\":%u,\"location\":%u,\"type\":%u,\"type_name\":",output?",":"",i,location,type);
            ResearchJsonString(file,tn!=tokenNames.end()?tn->second:std::string());
            fprintf(file,",\"progress_raw\":%lld,\"to_repair\":%u,\"cost_raw\":%lld,\"speed_raw\":%lld,\"assigned_factories\":%d}",progress,amount,cost,speed,assigned);++output;
        }
    }
    fprintf(file,"],\"cancel_available\":%s",AgentVersionNew(g_sha.c_str())&&TimeCode(A1194(0x11d9470))&&TimeCode(A1194(0x11f17c0),20)&&TimeCode(A1194(0x11e2f30))?"true":"false");CivilianBookJson(file,view);fprintf(file,"}");if(fclose(file))ok=false;return ok;
}

bool ConstructionCancelBindings() {
    DWORD type=0;
    return AgentVersionNew(g_sha.c_str()) && ConstructionBindings() &&
        ResearchType(type,".?AVCRemoveConstructionCommand@@") && type==A1194(0x2a10c48) &&
        ResearchFileSlot(type,9)==A1194(0x11f17c0) && ResearchFileSlot(type,10)==A1194(0x11e2f30) &&
        TimeCode(A1194(0x11d9470)) && TimeCode(A1194(0x11f17c0),20) && TimeCode(A1194(0x11e2f30));
}
static uint64_t g_cancelConstructionId=0;
static long long g_cancelConstructionBeforeCost=0;
int ConstructionCancel(unsigned queueIndex,unsigned removeCount) {
    ConstructionView view;
    if(!ConstructionCancelBindings()||!ConstructionCurrent(view)||!NativeAdapter_TimeCanControl())return 0;
    uintptr_t data=0;unsigned size=0;
    if(!Ptr((void*)(view.production+0x70),data)||!Read((void*)(view.production+0x7c),&size,4)||size>2048||queueIndex>=size)return 0;
    uintptr_t line=0;uint64_t lineId=0;long long cost=0;
    if(!Ptr((void*)(data+queueIndex*8),line)||!ResearchObject(line,g_construction.line)||
       !Read((void*)(line+8),&lineId,8)||!lineId||!Read((void*)(line+0x28),&cost,8)||cost<0)return 0;
    unsigned toRemove=(removeCount==0||removeCount>100)?100u:removeCount;
    BYTE* cmd=(BYTE*)((void* (__fastcall*)())(g_base+A1194(0x11d9470)))();
    if(!cmd)return 0;
    if(!ResearchObject((uintptr_t)cmd,A1194(0x2a10c48))){ConstructionRelease(cmd);return 0;}
    *(uint64_t*)(cmd+0x28)=lineId;
    *(unsigned*)(cmd+0x30)=toRemove;
    if(!((unsigned char (__fastcall*)(void*,void*))(g_base+A1194(0x11f17c0)))(cmd,nullptr)){ConstructionRelease(cmd);return 0;}
    uintptr_t app=0;if(!Ptr(g_base+NativeAdapter_Symbol(NSY_APP),app)){ConstructionRelease(cmd);return 0;}
    void* client=((void* (__fastcall*)(void*))(*(void***)app)[17])((void*)app);
    if(!client){ConstructionRelease(cmd);return 0;}
    g_cancelConstructionId=lineId;g_cancelConstructionBeforeCost=cost;
    return ((unsigned char (__fastcall*)(void*,void*,unsigned char))(g_base+g_research.queue))(client,cmd,0)?1:0;
}
int ConstructionCancelled(unsigned queueIndex,unsigned removeCount) {
    (void)queueIndex;(void)removeCount;
    ConstructionView view;if(!g_cancelConstructionId||!ConstructionCurrent(view))return -1;
    uintptr_t data=0;unsigned size=0;
    if(!Ptr((void*)(view.production+0x70),data)||!Read((void*)(view.production+0x7c),&size,4)||size>2048)return -1;
    for(unsigned i=0;i<size;++i) {
        uintptr_t line=0;uint64_t lineId=0;long long cost=0;
        if(!Ptr((void*)(data+i*8),line))return -1;
        if(!ResearchObject(line,g_construction.line))continue;
        if(!Read((void*)(line+8),&lineId,8))return -1;
        if(lineId==g_cancelConstructionId) {
            if(!Read((void*)(line+0x28),&cost,8))return -1;
            return cost<g_cancelConstructionBeforeCost?1:0;
        }
    }
    return 1;
}

int ConstructionQueued(unsigned location,unsigned token);
int ConstructionQueue(unsigned location,unsigned token) {
    ConstructionView view;if(!ConstructionCurrent(view)||!NativeAdapter_TimeCanControl())return 0;
    int max=0;if(!Read((void*)(view.own.state+0x2d4),&max,4)||!location||location>=(unsigned)max)return 0;
    uintptr_t db=0,data=0;unsigned count=0;if(!Ptr(g_base+(AgentVersionNew(g_sha.c_str())?A1194(0x33dd268):0x332ee28),db)||!Ptr((void*)(db+0x40),data)||!Read((void*)(db+0x4c),&count,4)||count>256)return 0;
    bool valid=false;
    for(unsigned i=1;i<count;++i) {uintptr_t item=0;unsigned kind=0;std::string name;
        if(!Ptr((void*)(data+i*8),item)||!Read((void*)(item+8),&kind,4))return 0;
        if(kind==token && ConstructionName(kind,name) && ConstructionSupportedBuilding(name)) {valid=true;break;}
    }
    if(!valid || ConstructionQueued(location,token)!=0)return 0;
    unsigned char* command=ConstructionCommand(view,location,token);if(!command)return 0;
    uintptr_t region=ConstructionRegion(command);
    if(!ConstructionOwned(view,region)||!((unsigned char (__fastcall*)(void*,void*))(g_base+g_construction.check))(command,nullptr)) {ConstructionRelease(command);return 0;}
    uintptr_t app=0;if(!Ptr(g_base+NativeAdapter_Symbol(NSY_APP),app)){ConstructionRelease(command);return 0;}
    void* client=((void* (__fastcall*)(void*))(*(void***)app)[17])((void*)app);
    if(!client){ConstructionRelease(command);return 0;}
    return ((unsigned char (__fastcall*)(void*,void*,unsigned char))(g_base+g_research.queue))(client,command,0)?1:0;
}
int ConstructionQueued(unsigned location,unsigned token) {
    ConstructionView view;if(!ConstructionCurrent(view))return -1;uintptr_t data=0;unsigned count=0;
    if(!Ptr((void*)(view.production+0x70),data)||!Read((void*)(view.production+0x7c),&count,4)||count>2048)return -1;
    for(unsigned i=0;i<count;++i) {
        uintptr_t line=0,building=0;if(!Ptr((void*)(data+i*8),line))return -1;
        if(!ResearchObject(line,g_construction.line))continue;
        if(!ConstructionLineBuilding(line,building))return -1;unsigned char ref[24]={0};
        ((void* (__fastcall*)(void*,void*))(g_base+(AgentVersionNew(g_sha.c_str())?A1194(0x11632b0):0x10db880)))((void*)building,ref);
        unsigned found=0,kind=0;memcpy(&found,ref+8,4);memcpy(&kind,ref+12,4);
        if(found==location&&kind==token)return 1;
    }
    return 0;
}

bool ConstructionSignature(uint64_t& hash) {
    ConstructionView view;if(!ConstructionCurrent(view))return false;hash=1469598103934665603ull;
    CivilianBook book;bool bookAvailable=CivilianBookRead(view,book);hash=(hash^(uint64_t)bookAvailable)*1099511628211ull;
    if(bookAvailable)for(unsigned value:book.consumers)hash=(hash^value)*1099511628211ull;
    const unsigned fields[]={0x2b8,0x378,0x300,0x2f8,0x3c0,0x3b8,0x3b0,0x398};
    unsigned shift=0;if(!AgentProductionShift(g_sha.c_str(),&shift))return false;
    for(unsigned offset:fields) {uint64_t value=0;if(!Read((void*)(view.production+offset+shift),&value,offset==0x2b8||offset==0x378?8:4))return false;hash=(hash^value)*1099511628211ull;}
    uintptr_t states=0;int maximum=0;
    if(!Ptr((void*)(view.own.state+0x2c8),states)||!Read((void*)(view.own.state+0x2d4),&maximum,4)||maximum<1||maximum>32768)return false;
    for(int id=1;id<maximum;++id) {uintptr_t state=0;unsigned owner=0,controller=0;
        if(!Ptr((void*)(states+id*8),state))return false;if(!state)continue;
        if(!Read((void*)(state+0xc8),&owner,4)||!Read((void*)(state+0xcc),&controller,4))return false;
        if(owner!=view.own.country||controller!=view.own.country)continue;
        std::vector<ConstructionLevel> levels;bool available=ConstructionLevels(state+0x120,levels);
        hash=(hash^(unsigned)id^((uint64_t)available<<32))*1099511628211ull;
        ConstructionStateInfo info;ConstructionStateRead(state,info);
        hash=(hash^((uint64_t)info.named<<1)^((uint64_t)info.slots<<2))*1099511628211ull;
        if(info.named)for(unsigned char ch:info.name)hash=(hash^ch)*1099511628211ull;
        if(info.slots){hash=(hash^(unsigned)info.total)*1099511628211ull;hash=(hash^(unsigned)info.used)*1099511628211ull;hash=(hash^(unsigned)info.free)*1099511628211ull;}
        if(available)for(const auto& level:levels)hash=(hash^level.token^((uint64_t)(unsigned short)level.level<<32))*1099511628211ull;
    }
    uintptr_t data=0;unsigned count=0;if(!Ptr((void*)(view.production+0x70),data)||!Read((void*)(view.production+0x7c),&count,4)||count>2048)return false;
    hash=(hash^count)*1099511628211ull;
    for(unsigned i=0;i<count;++i) {uintptr_t item=0;uint64_t progress=0;if(!Ptr((void*)(data+i*8),item))return false;
        if(ResearchObject(item,g_construction.line)) {if(!Read((void*)(item+0x38),&progress,8))return false;hash=(hash^progress)*1099511628211ull;
            for(unsigned offset:{0x18u,0x28u,0x30u}) {uint64_t actual=0;if(!Read((void*)(item+offset),&actual,offset==0x18?4:8))return false;hash=(hash^actual)*1099511628211ull;}
            uintptr_t building=0;if(!ConstructionLineBuilding(item,building))return false;unsigned char reference[24]={0};
            ((void* (__fastcall*)(void*,void*))(g_base+(AgentVersionNew(g_sha.c_str())?A1194(0x11632b0):0x10db880)))((void*)building,reference);
            unsigned location=0,kind=0;memcpy(&location,reference+8,4);memcpy(&kind,reference+12,4);hash=(hash^location^((uint64_t)kind<<32))*1099511628211ull;}
    }
    return true;
}

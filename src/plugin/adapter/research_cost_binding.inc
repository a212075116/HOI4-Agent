#include "research_cost_math.h"
#include "research_cost_1194.inc"
static void ResearchJsonString(FILE*,const std::string&);
struct ResearchCostContext {long long base=0;DWORD path=0,ahead=0;bool ready=false,xorReady=false;std::map<std::string,std::pair<uintptr_t,uintptr_t>> names;};
bool ResearchCostContextRead(ResearchCostContext& c) {
    unsigned char instant=1;
    if(AgentVersionNew(g_sha.c_str())) {
        ResearchCostNewPlan plan;
        if(!ResearchCostNewReady(plan)||!ResearchType(c.path,".?AVCTechnologyPath@@")||
           !Read(g_base+plan.factor,&c.base,8)||c.base<=0||c.base>1000000000ll||
           !Read(g_base+plan.instant,&instant,1)||instant)return false;
        c.ahead=plan.ahead;c.xorReady=true;
    } else {
        if(g_sha!="7dc947be34970da1e1c787bcddbe7f62b610ff258aebf8f06aa8b348f3a031d5" ||
           ResearchFileSlot(g_research.definition,4)!=0xad2d30 || !ResearchType(c.path,".?AVCTechnologyPath@@") ||
           !TimeCode(0xad3761,15)||!TimeCode(0xad389e,15)||!TimeCode(0xed9d93,54)||
           !TimeCode(0xed8fba,33)||!TimeCode(0xed9013,185)||!TimeCode(0xed91b8,84)||
           !TimeCode(0xacdcb0)||!Read(g_base+0x3332ba0,&c.base,8)||
           c.base<=0||c.base>1000000000ll||!Read(g_base+0x332f661,&instant,1)||instant)return false;
        c.ahead=0xacdcb0;
    }
    c.ready=true;return true;
}
bool ResearchNamesBuild(const ResearchView& v,ResearchCostContext& c) {
    if(!c.ready)return false;
    for(unsigned i=0;i<v.technologies;++i){uintptr_t tech=0,def=0;unsigned id=0;std::string name;
        if(!Ptr((void*)(v.items+i*8),tech)||!ResearchObject(tech,g_research.technology)||!Ptr((void*)(tech+0x160),def))return false;
        if(ResearchDefinition(def,id,name)&&!c.names.emplace(name,std::make_pair(tech,def)).second)return false;}
    return true;
}
bool ResearchNamedTechnology(const ResearchCostContext& c,const std::string& key,uintptr_t& tech,uintptr_t& definition) {
    auto found=c.names.find(key);if(found==c.names.end())return false;tech=found->second.first;definition=found->second.second;return true;
}
bool ResearchParentJson(FILE* f,const ResearchView& v,uintptr_t definition,int requiredLevel) {
    unsigned id=0;std::string name;uintptr_t tech=0,actual=0;int level=0;
    if(!ResearchDefinition(definition,id,name)||id>v.technologies||!Ptr((void*)(v.items+(id-1)*8),tech)||
       !ResearchObject(tech,g_research.technology)||!Ptr((void*)(tech+0x160),actual)||actual!=definition||
       !Read((void*)(tech+0x174),&level,4)||level<0||requiredLevel<0)return false;
    fprintf(f,"{\"id\":%u,\"name\":",id);ResearchJsonString(f,name);
    fprintf(f,",\"completed_level\":%d,\"required_level\":%d,\"satisfied\":%s}",level,requiredLevel,level>=requiredLevel?"true":"false");return true;
}
bool ResearchXorInfo(const ResearchView& v,uintptr_t tech,uintptr_t* peers,unsigned maxPeers,unsigned* peerCount,bool& blocked) {
    blocked=false;if(peerCount)*peerCount=0;
    if(!AgentVersionNew(g_sha.c_str()))return true;
    ResearchCostNewPlan plan;if(!ResearchCostNewReady(plan))return false;
    unsigned count=0;uintptr_t array=0;
    if(!Read((void*)(tech+0xec),&count,4)||count>64||(peers&&count>maxPeers)||(count&&!Ptr((void*)(tech+0xe0),array)))return false;
    for(unsigned i=0;i<count;++i) {
        uintptr_t peer=0,def=0;int status=0,level=0,maxLevel=0;
        if(!Ptr((void*)(array+(size_t)i*8),peer)||!ResearchObject(peer,g_research.technology)||
           !Read((void*)(peer+0x170),&status,4)||!Ptr((void*)(peer+0x160),def)||
           !ResearchObject(def,g_research.definition)||!Read((void*)(peer+0x174),&level,4)||
           !Read((void*)(def+0x3dc),&maxLevel,4))return false;
        if(status==4||status==5||(maxLevel>0&&level>=maxLevel))blocked=true;
        else {
            for(unsigned s=0;s<v.count;++s) {
                uintptr_t slot=0,active=0;if(!ResearchSlot(v,s,slot,active))return false;
                if(active==peer){blocked=true;break;}
            }
        }
        if(peers&&i<maxPeers)peers[i]=peer;
    }
    if(peerCount)*peerCount=count;return true;
}
bool ResearchXorPeerJson(FILE* f,uintptr_t peer) {
    uintptr_t def=0;unsigned id=0;std::string name;int status=0,level=0;
    if(!ResearchObject(peer,g_research.technology)||!Ptr((void*)(peer+0x160),def)||
       !ResearchDefinition(def,id,name)||!Read((void*)(peer+0x170),&status,4)||
       !Read((void*)(peer+0x174),&level,4))return false;
    fprintf(f,"{\"id\":%u,\"name\":",id);ResearchJsonString(f,name);
    fprintf(f,",\"completed_level\":%d,\"native_status\":%d}",level,status);return true;
}
bool ResearchCompletedWorkThreshold(uintptr_t tech,uintptr_t definition,const ResearchCostContext& c) {
    if(!c.ready)return false;
    long long rawCost=0,progress=0,required=0,remaining=0,fraction=0;
    if(!Read((void*)(definition+0x3e0),&rawCost,8)||!Read((void*)(tech+0x198),&progress,8))return false;
    return ResearchWorkMeasure(rawCost,c.base,progress,&required,&remaining,&fraction) && required>0 && progress>=required;
}
bool ResearchDecisionJson(FILE* f,const ResearchView& v,uintptr_t tech,uintptr_t definition,const ResearchCostContext& c) {
    int year=0,maxLevel=0,level=0;long long cost=0,progress=0,required=0,remaining=0,fraction=0;
    if(!c.ready||!c.ahead||!Read((void*)(definition+0x3d8),&year,4)||year < -9999||year>9999||
       !Read((void*)(definition+0x3dc),&maxLevel,4)||maxLevel<1||maxLevel>10000||
       !Read((void*)(tech+0x174),&level,4)||level<0||level>10000||
       !Read((void*)(definition+0x3e0),&cost,8)||!Read((void*)(tech+0x198),&progress,8)||
       !ResearchWorkMeasure(cost,c.base,progress,&required,&remaining,&fraction)) {
        fprintf(f,",\"decision_info\":{\"available\":false,\"reason\":\"RESEARCH_COST_BINDING_OR_RANGE_UNAVAILABLE\"}");return true;
    }
    // The original getter receives a fixed-point level, not an integer count.
    int ahead=((int (__fastcall*)(void*,void*,uint64_t))(g_base+c.ahead))((void*)definition,(void*)(v.state+0x460),(uint64_t)ResearchLevelFixed((unsigned)level));
    if(ahead<0||ahead>10000000)return false;
    fprintf(f,",\"decision_info\":{\"available\":true,\"fixed_scale\":100000,\"template_start_year\":%d,\"has_explicit_start_year\":%s,"
        "\"current_level\":%d,\"max_level\":%d,\"calendar_days_ahead\":%d,\"base_research_cost_raw\":\"%lld\","
        "\"base_work_factor_raw\":\"%lld\",\"required_work_raw\":\"%lld\",\"stored_work_raw\":\"%lld\",\"remaining_work_raw\":\"%lld\","
        "\"work_fraction_raw\":",year,year?"true":"false",level,maxLevel,ahead,cost,c.base,required,progress,remaining);
    if(required)fprintf(f,"\"%lld\"",fraction);else fprintf(f,"null");
    fprintf(f,",\"completion_threshold_reached\":%s,\"work_units\":\"base_research_work_days\",\"calendar_eta_available\":false,"
        "\"ahead_penalty_ratio_available\":false,\"bonus_and_speed_projection_complete\":false,\"requirements\":{\"previous_in_runtime_chain\":",progress>=required?"true":"false");
    uintptr_t previous=0,parents=0,dependencies=0;unsigned parentCount=0,dependencyCount=0;
    if(!Ptr((void*)(tech+0x168),previous)||!Ptr((void*)(definition+0x308),parents)||!Read((void*)(definition+0x314),&parentCount,4)||
       parentCount>128||(parentCount&&!parents)||!Ptr((void*)(definition+0x320),dependencies)||!Read((void*)(definition+0x32c),&dependencyCount,4)||dependencyCount>128||(dependencyCount&&!dependencies))return false;
    if(previous){uintptr_t def=0;int max=0;if(!ResearchObject(previous,g_research.technology)||!Ptr((void*)(previous+0x160),def)||!Read((void*)(def+0x3dc),&max,4)||!ResearchParentJson(f,v,def,max))return false;}
    else fprintf(f,"null");
    fprintf(f,",\"any_completed_path_parent\":[");
    for(unsigned i=0;i<parentCount;++i){uintptr_t path=0,depTech=0,def=0;int max=0;NativeString text={};
        if(!Ptr((void*)(parents+i*8),path)||!ResearchObject(path,c.path)||!Read((void*)(path+0x38),&text,32)||!text.size||text.size>240||text.cap<text.size)return false;
        std::string name(text.size,'\0');if(!Read(NativeString_Data(&text),name.data(),text.size)||!ResearchNamedTechnology(c,name,depTech,def)||!Read((void*)(def+0x3dc),&max,4))return false;
        if(i)fprintf(f,",");if(!ResearchParentJson(f,v,def,max))return false;}
    fprintf(f,"],\"all_explicit_dependencies\":[");
    for(unsigned i=0;i<dependencyCount;++i){uintptr_t at=dependencies+(size_t)i*48,depTech=0,def=0;NativeString text={};int requiredLevel=0;
        if(!Read((void*)at,&text,32)||!text.size||text.size>240||text.cap<text.size||!Read((void*)(at+0x28),&requiredLevel,4)||requiredLevel<1||requiredLevel>10000)return false;
        std::string name(text.size,'\0');if(!Read(NativeString_Data(&text),name.data(),text.size)||!ResearchNamedTechnology(c,name,depTech,def))return false;
        if(i)fprintf(f,",");if(!ResearchParentJson(f,v,def,requiredLevel))return false;}
    uintptr_t xorPeers[64]={};unsigned xorCount=0;bool xorBlocked=false;bool xorOk=c.xorReady&&ResearchXorInfo(v,tech,xorPeers,64,&xorCount,xorBlocked);
    if(c.xorReady&&!xorOk)return false;
    fprintf(f,"],\"mutually_exclusive_peers\":[");
    for(unsigned i=0;i<xorCount;++i){if(i)fprintf(f,",");if(!ResearchXorPeerJson(f,xorPeers[i]))return false;}
    fprintf(f,"],\"xor_blocked\":%s},\"complete_start_rules\":false,\"omitted\":%s}",xorBlocked?"true":"false",xorOk?"[\"scripted_availability\",\"bonus_consumption_and_time_projection\"]":"[\"xor_rules\",\"scripted_availability\",\"bonus_consumption_and_time_projection\"]");return true;
}

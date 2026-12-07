struct AdvisorView {ResearchView own;uintptr_t manager=0,available=0,hired=0;unsigned count=0,hiredCount=0;long long commandPower=0;};
struct AdvisorRow {uintptr_t role=0,character=0;uint64_t reference=0;std::string key,category,name,characterKey;std::vector<std::string> traits;std::vector<std::vector<LawEffect>> effects;long long pp=0,cp=0;bool installed=false,eligible=false,affordable=false;};
struct AdvisorPlan {DWORD role=0,character=0,manager=0,command=0,trait=0,modifier=0;};
AdvisorPlan g_advisors;
unsigned g_advisorExpectedId=0;uint64_t g_advisorExpectedCharacter=0;std::string g_advisorExpectedKey;
bool AdvisorsBindings() {
    const bool nw=AgentVersionNew(g_sha.c_str());
    if((!nw && g_sha!="7dc947be34970da1e1c787bcddbe7f62b610ff258aebf8f06aa8b348f3a031d5") || !ResearchBindings() ||
       !ResearchType(g_advisors.role,".?AVCAdvisor@@") || !ResearchType(g_advisors.character,".?AVCCharacter@@") ||
       !ResearchType(g_advisors.trait,".?AVCCountryLeaderTrait@@") || !ResearchType(g_advisors.modifier,".?AVCModifier@@") ||
       !ResearchType(g_advisors.manager,".?AVCCountryCharacters@@") || !ResearchType(g_advisors.command,".?AVCAddAdvisorCommand@@") ||
       ResearchFileSlot(g_advisors.command,9)!=(nw?A1194(0x11ecc20u):0x1161560u) ||
       ResearchFileSlot(g_advisors.command,10)!=(nw?A1194(0x11da7f0u):0x11508a0u))return false;
    if(nw) {
        const DWORD fns[]={A1194(0x11cc6d0),A1194(0x11ecc20),A1194(0x11da7f0),A1194(0x1023c90),A1194(0x1171ae0),A1194(0x1332160),A1194(0x1330770),A1194(0x1332970),A1194(0x132f4a0),A1194(0x2284870)};
        for(DWORD fn:fns){DWORD bytes=NativeFunctionBytes(fn,16384);if(!bytes || !TimeCode(fn,bytes))return false;}
        return TimeCode(A1194(0x734b40),12)&&TimeCode(A1194(0xabc290),5)&&TimeCode(A1194(0x1003220),8)&&TimeCode(A1194(0x10295e0),9)&&TimeCode(A1194(0x25a01dc),16)&&TimeCode(A1194(0x25a0218),5);
    }
    const DWORD fns[]={0x1142810,0x1161560,0x11508a0,0xf9f700,0x10ea0c0,0x12a24e0,0x12a0af0,0x12a2cf0,0x129f820,0x1c11700};
    for(DWORD fn:fns){DWORD bytes=NativeFunctionBytes(fn,16384);if(!bytes || !TimeCode(fn,bytes))return false;}
    return TimeCode(0x6ecf70,12)&&TimeCode(0xa6af60,5)&&TimeCode(0x21c9af0,16)&&TimeCode(0x21c9b00,16)&&TimeCode(0x143fef8,14);
}
bool AdvisorsCurrent(AdvisorView& v) {
    uintptr_t owner=0;
    if(!AdvisorsBindings() || !ResearchCurrent(v.own) || !Ptr((void*)(v.own.owner+0xff0),v.manager) ||
       !ResearchObject(v.manager,g_advisors.manager) || !Ptr((void*)(v.manager+8),owner) || owner!=v.own.owner || !Ptr((void*)(v.manager+0x40),v.available) ||
       !Read((void*)(v.manager+0x4c),&v.count,4) || v.count>4096 || (v.count&&!v.available) ||
       !Ptr((void*)(v.manager+0x58),v.hired) || !Read((void*)(v.manager+0x64),&v.hiredCount,4) ||
       v.hiredCount>4096 || (v.hiredCount&&!v.hired) ||
       !Read((void*)(v.own.owner+0x1f0),&v.commandPower,8))return false;
    return v.commandPower>=-1000000000000ll && v.commandPower<=1000000000000ll;
}
bool AdvisorRowRead(const AdvisorView& v,uintptr_t role,AdvisorRow& row) {
    row.role=role;unsigned country=0;
    if(!ResearchObject(role,g_advisors.role) || !Ptr((void*)(role+0x10),row.character) ||
       !ResearchObject(row.character,g_advisors.character) || !Read((void*)(row.character+0x68),&country,4) || country!=v.own.country ||
       !Read((void*)(row.character+8),&row.reference,8))return false;
    for(unsigned i=0;i<v.hiredCount;++i){uintptr_t item=0;if(!Ptr((void*)(v.hired+i*8),item))return false;if(item==role)row.installed=true;}
    const bool nw=AgentVersionNew(g_sha.c_str());
    row.eligible=((unsigned char (__fastcall*)(void*,void*,unsigned char,unsigned char,unsigned char))(g_base+(nw?A1194(0x1171ae0):0x10ea0c0)))((void*)v.manager,(void*)role,0,0,0)!=0;
    // Do not reveal names, role keys or tooltips for locked/unavailable entries.
    if(!row.installed&&!row.eligible)return true;
    if(!PoliticsText(role+0x30,row.key) || !PoliticsText(role+0x80,row.category) ||
       !PoliticsText(row.character+0x28,row.name) || !PoliticsText(row.character+0x48,row.characterKey))return false;
    if(((void* (__fastcall*)(void*,void*))(g_base+(nw?A1194(0x1023c90):0xf9f700)))((void*)row.character,(void*)(role+0x80))!=(void*)role)return false;
    uintptr_t traits=0;unsigned count=0;
    if(!Ptr((void*)(role+0xc8),traits)||!Read((void*)(role+0xd4),&count,4)||count>128||(count&&!traits))return false;
    for(unsigned i=0;i<count;++i){uintptr_t trait=0;std::string key;if(!Ptr((void*)(traits+i*8),trait)||
        !ResearchObject(trait,g_advisors.trait)||!PoliticsText(trait+0x18,key))return false;row.traits.push_back(key);std::vector<LawEffect> effects;if(!ModifierValuesRead(trait+0x98,g_advisors.modifier,effects))return false;row.effects.push_back(effects);}
    ((void* (__fastcall*)(void*,long long*))(g_base+(nw?A1194(0x1332160):0x12a24e0)))((void*)role,&row.pp);
    ((void* (__fastcall*)(void*,long long*))(g_base+(nw?A1194(0x1330770):0x12a0af0)))((void*)role,&row.cp);
    if(row.pp < -1000000000000ll || row.pp>1000000000000ll || row.cp < -1000000000000ll || row.cp>1000000000000ll)return false;
    row.affordable=((unsigned char (__fastcall*)(void*,void*,unsigned char,unsigned char,unsigned char))(g_base+(nw?A1194(0x1171ae0):0x10ea0c0)))((void*)v.manager,(void*)role,1,0,0)!=0;
    return true;
}
bool AdvisorTooltip(uintptr_t role,std::string& out) {
    NativeString text={};const DWORD fn=AgentVersionNew(g_sha.c_str())?A1194(0x1332970):0x12a2cf0;
    ((void* (__fastcall*)(void*,NativeString*,long long,void*))(g_base+fn))((void*)role,&text,0,nullptr);
    return NativeTextConsume(text,out);
}
bool AdvisorDescription(uintptr_t role,std::string& out) {
    NativeString text={};const DWORD fn=AgentVersionNew(g_sha.c_str())?A1194(0x132f4a0):0x129f820;
    ((void* (__fastcall*)(void*,NativeString*,unsigned char,unsigned char))(g_base+fn))((void*)role,&text,0,0);
    return NativeTextConsume(text,out);
}
bool AdvisorsJson(FILE* f) {
    AdvisorView v;std::vector<std::pair<unsigned,AdvisorRow>> rows;std::vector<std::string> tooltips,descriptions;bool ok=AdvisorsCurrent(v);
    if(ok)for(unsigned i=0;i<v.count;++i) {
        uintptr_t role=0;AdvisorRow row;if(!Ptr((void*)(v.available+i*8),role)||!AdvisorRowRead(v,role,row)){ok=false;break;}
        if(!row.installed&&!row.eligible)continue;
        std::string tooltip,description;if(!AdvisorTooltip(role,tooltip)||!AdvisorDescription(role,description)){ok=false;break;}
        rows.emplace_back(i+1,row);tooltips.push_back(tooltip);descriptions.push_back(description);
    }
    if(ok)for(unsigned i=0;i<v.hiredCount;++i){uintptr_t role=0;bool found=false;if(!Ptr((void*)(v.hired+i*8),role)){ok=false;break;}
        for(unsigned j=0;j<v.count;++j){uintptr_t item=0;if(!Ptr((void*)(v.available+j*8),item)){ok=false;break;}if(item==role){found=true;break;}}
        if(!ok)break;if(!found){AdvisorRow row;std::string tooltip,description;if(!AdvisorRowRead(v,role,row)||!AdvisorTooltip(role,tooltip)||!AdvisorDescription(role,description)){ok=false;break;}
            rows.emplace_back(0,row);tooltips.push_back(tooltip);descriptions.push_back(description);}}
    if(!ok){fprintf(f,"{\"available\":false,\"reason\":\"ADVISOR_BINDING_ROLE_OR_CONTEXT_UNAVAILABLE\"}");return true;}
    fprintf(f,"{\"available\":true,\"scope\":\"own_nonfunds_eligible_new_appointments_and_installed\",\"replacement_supported\":false,"
        "\"fixed_scale\":100000,\"command_power_raw\":\"%lld\",\"catalog_complete_for_scope\":true,\"candidates\":[",v.commandPower);
    unsigned emitted=0;
    for(const auto& entry:rows) {
        const AdvisorRow& row=entry.second;
        fprintf(f,"%s{\"id\":%u,\"character_ref\":\"%016llx\",\"character_key\":",emitted?",":"",entry.first,row.reference);ResearchJsonString(f,row.characterKey);
        fprintf(f,",\"name\":");ResearchJsonString(f,row.name);fprintf(f,",\"role\":");ResearchJsonString(f,row.key);fprintf(f,",\"category\":");ResearchJsonString(f,row.category);
        fprintf(f,",\"installed\":%s,\"eligible_except_funds\":%s,\"can_appoint\":%s,\"political_power_cost_raw\":\"%lld\",\"command_power_cost_raw\":\"%lld\",\"tooltip\":",row.installed?"true":"false",row.eligible?"true":"false",row.affordable&&!row.installed?"true":"false",row.pp>0?row.pp:0,row.cp>0?row.cp:0);
        ResearchJsonString(f,tooltips[emitted]);fprintf(f,",\"description\":");ResearchJsonString(f,descriptions[emitted]);fprintf(f,",\"traits\":[");
        for(unsigned j=0;j<row.traits.size();++j){if(j)fprintf(f,",");ResearchJsonString(f,row.traits[j]);}
        fprintf(f,"],\"trait_effects\":[");
        for(unsigned j=0;j<row.traits.size();++j){fprintf(f,"%s{\"trait\":",j?",":"");ResearchJsonString(f,row.traits[j]);fprintf(f,",\"scope\":\"base_country_modifier_template\",\"values\":[");unsigned n=0;
            for(const auto& e:row.effects[j]){fprintf(f,"%s{\"key\":",n++?",":"");if(e.keyAvailable)ResearchJsonString(f,e.key);else fprintf(f,"null");
                fprintf(f,",\"modifier_id\":%u,\"raw\":\"%lld\",\"value_decimal\":",e.id,e.raw);ResearchJsonString(f,LawDecimal(e.raw));fprintf(f,",\"unit\":");ResearchJsonString(f,LawEffectUnit(e.key));fprintf(f,"}");}fprintf(f,"]}");}
        fprintf(f,"],\"trait_conditions_evaluated\":false,\"complete_effects_available\":false}");++emitted;
    }
    fprintf(f,"],\"candidate_limit\":4096}");return true;
}
bool AdvisorsSignature(uint64_t& hash) {
    AdvisorView v;if(!AdvisorsCurrent(v))return false;hash=1469598103934665603ull^(uint64_t)v.commandPower;
    auto mix=[&](const AdvisorRow& row){
        for(uint64_t n:{(uint64_t)row.role,row.reference,(uint64_t)row.installed,(uint64_t)row.pp,(uint64_t)row.cp,(uint64_t)row.affordable})hash=(hash^n)*1099511628211ull;
        for(const auto& key:row.traits)for(unsigned char c:key)hash=(hash^c)*1099511628211ull;
        for(const auto& values:row.effects)for(const auto& e:values){hash=(hash^e.id)*1099511628211ull;hash=(hash^(uint64_t)e.raw)*1099511628211ull;}
    };
    for(unsigned i=0;i<v.count;++i){uintptr_t role=0;AdvisorRow row;if(!Ptr((void*)(v.available+i*8),role)||!AdvisorRowRead(v,role,row))return false;if(row.installed||row.eligible)mix(row);}
    for(unsigned i=0;i<v.hiredCount;++i){uintptr_t role=0;AdvisorRow row;if(!Ptr((void*)(v.hired+i*8),role)||!AdvisorRowRead(v,role,row))return false;mix(row);}
    return true;
}
int AdvisorsAppoint(unsigned id) {
    AdvisorView v;AdvisorRow row;uintptr_t role=0;
    if(!id || !AdvisorsCurrent(v) || id>v.count || !Ptr((void*)(v.available+(id-1)*8),role) ||
       !AdvisorRowRead(v,role,row) || row.installed || !row.eligible || !row.affordable)return 0;
    const bool nw=AgentVersionNew(g_sha.c_str());
    void* memory=((void* (__fastcall*)(size_t))(g_base+(nw?A1194(0x25a01dc):0x21c9af0)))(nw?0x50:0x58);if(!memory)return 0;
    void* command=((void* (__fastcall*)(void*,void*,void*))(g_base+(nw?A1194(0x11cc6d0):0x1142810)))(memory,(void*)row.character,(void*)(role+0x80));
    unsigned char pay=0;uint64_t character=0;std::string category;
    if(command!=memory) {
        ((void (__fastcall*)(void*))(g_base+(nw?A1194(0x25a0218):0x21c9b00)))(memory);return 0;
    }
    if(!ResearchObject((uintptr_t)command,g_advisors.command) ||
       (!nw && (!Read((BYTE*)command+0x30,&pay,1) || pay!=1)) ||
       !Read((BYTE*)command+0x28,&character,8) || character!=row.reference ||
       !PoliticsText((uintptr_t)command+(nw?0x30:0x38),category) || category!=row.category ||
       !((unsigned char (__fastcall*)(void*,void*))(g_base+(nw?A1194(0x11ecc20):0x1161560)))(command,nullptr)){ConstructionRelease(command);return 0;}
    uintptr_t app=0;if(!Ptr(g_base+NativeAdapter_Symbol(NSY_APP),app)){ConstructionRelease(command);return 0;}
    void* client=((void* (__fastcall*)(void*))(*(void***)app)[17])((void*)app);
    if(!client){ConstructionRelease(command);return 0;}
    g_advisorExpectedId=id;g_advisorExpectedCharacter=row.reference;g_advisorExpectedKey=row.key;
    return ((unsigned char (__fastcall*)(void*,void*,unsigned char))(g_base+g_research.queue))(client,command,0)?1:0;
}
int AdvisorsAppointed(unsigned id) {
    AdvisorView v;if(id!=g_advisorExpectedId || !AdvisorsCurrent(v))return -1;
    for(unsigned i=0;i<v.hiredCount;++i){uintptr_t role=0;AdvisorRow row;if(!Ptr((void*)(v.hired+i*8),role)||!AdvisorRowRead(v,role,row))return -1;
        if(row.installed&&row.reference==g_advisorExpectedCharacter&&row.key==g_advisorExpectedKey)return 1;}
    return 0;
}

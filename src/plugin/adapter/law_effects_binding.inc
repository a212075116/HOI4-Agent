struct LawEffect {unsigned id=0,token=0;long long raw=0;std::string key,label;bool keyAvailable=false;};
std::map<unsigned,unsigned> g_lawTokenRows;
DWORD g_lawTokenTable=0;unsigned g_lawTokenCount=0;
std::string LawDecimal(long long value) {
    char text[64];unsigned long long n=value<0?(unsigned long long)-value:(unsigned long long)value;
    sprintf_s(text,"%s%llu.%05llu",value<0?"-":"",n/100000,n%100000);return text;
}
const char* LawEffectUnit(const std::string& key) {
    if(key=="conscription")return "fraction_of_population";
    if(key=="min_export")return "fraction_of_resources";
    if(key=="civilian_intel_to_others" || key=="navy_intel_to_others")return "percentage_points";
    if(key=="production_speed_buildings_factor" || key=="industrial_capacity_factory" || key=="industrial_capacity_dockyard" ||
       key=="research_speed_factor" || key=="training_time_factor" || key=="cic_construction_boost_factor")return "additive_factor";
    return "native_fixed_value_semantics_unresolved";
}
bool LawEffectsBindings() {
    DWORD type=0;const DWORD slot2=AgentVersionNew(g_sha.c_str())?A1194(0x6594f0):0x612640,expectType=AgentVersionNew(g_sha.c_str())?A1194(0x2796628):0x2718640;
    if(!ResearchBindings() || !ResearchType(type,".?AVCStaticModifier@@") || type!=expectType ||
       ResearchFileSlot(type,2)!=slot2 || !TimeCode(slot2))return false;
    const BYTE* stride=FileAt(AgentVersionNew(g_sha.c_str())?A1194(0x65957e):0x6126ce,4);
    if(!stride || memcmp(stride,"\x48\x6b\xc8\x78",4))return false;
    DWORD table=NativeAdapter_RegistryRva(NS_STATIC_TOKENS);unsigned count=NativeAdapter_StaticTokenCount();
    if(!table || !count || count>65536)return false;
    if(table!=g_lawTokenTable || count!=g_lawTokenCount) {
        std::vector<BYTE> rows((size_t)count*72);std::map<unsigned,unsigned> index;
        if(!Read(g_base+table,rows.data(),rows.size()))return false;
        for(unsigned i=0;i<count;++i) {unsigned token=0;memcpy(&token,rows.data()+i*72,4);if(!token || !index.emplace(token,i).second)return false;}
        g_lawTokenRows.swap(index);g_lawTokenTable=table;g_lawTokenCount=count;
    }
    return true;
}
bool LawToken(unsigned token,std::string& key) {
    auto found=g_lawTokenRows.find(token);if(found==g_lawTokenRows.end())return false;
    BYTE row[24];if(!Read(g_base+g_lawTokenTable+(size_t)found->second*72,row,sizeof(row)))return false;
    unsigned id=0,capacity=0,size=0;uintptr_t data=0;
    memcpy(&id,row,4);memcpy(&data,row+8,8);memcpy(&capacity,row+16,4);memcpy(&size,row+20,4);
    if(id!=token || !data || size<2 || size>241 || capacity<size)return false;
    std::string text(size,'\0');if(!Read((void*)data,text.data(),size) || text.back()!=0)return false;
    text.pop_back();for(unsigned char c:text)if(!((c>='a'&&c<='z')||(c>='A'&&c<='Z')||(c>='0'&&c<='9')||c=='_'))return false;
    key.swap(text);return true;
}
bool ModifierValuesRead(uintptr_t object,DWORD table,std::vector<LawEffect>& out) {
    const bool isNew=AgentVersionNew(g_sha.c_str());
    const DWORD expectTable=isNew?A1194(0x2796628):0x2718640;
    const DWORD expectModTable=isNew?A1194(0x27965d8):expectTable;
    const DWORD expectSlot2=isNew?A1194(0x6594f0):0x612640;
    const DWORD regRva=isNew?A1194(0x33dd1d0):0x332ed90;
    if(!LawEffectsBindings() || !ResearchObject(object,table) || (table!=expectTable && table!=expectModTable) || ResearchFileSlot(table,2)!=expectSlot2)return false;
    uintptr_t data=0,registry=0;unsigned count=0,capacity=0,types=0,typeCapacity=0;
    if(!Ptr((BYTE*)object+0x10,data) || !Read((BYTE*)object+0x18,&capacity,4) || !Read((BYTE*)object+0x1c,&count,4) ||
       count>4096 || capacity<count || capacity>65536 || (count&&!data) ||
       !Ptr(g_base+regRva,registry) || !Read(g_base+regRva+8,&typeCapacity,4) || !Read(g_base+regRva+0xc,&types,4) ||
       !types || types>65536 || typeCapacity<types || typeCapacity>131072)return false;
    std::vector<BYTE> values((size_t)count*16);if(count&&!Read((void*)data,values.data(),values.size()))return false;
    std::set<unsigned> seen;
    for(unsigned i=0;i<count;++i) {
        LawEffect e;unsigned actual=0;memcpy(&e.id,values.data()+i*16,4);memcpy(&e.raw,values.data()+i*16+8,8);
        if(e.id>=types || !seen.insert(e.id).second || e.raw < -1000000000000ll || e.raw>1000000000000ll)return false;
        uintptr_t row=registry+(size_t)e.id*0x78;
        if(!Read((BYTE*)row+0x6c,&actual,4) || actual!=e.id || !Read((BYTE*)row+0x70,&e.token,4) || !PoliticsText(row,e.label))return false;
        e.keyAvailable=LawToken(e.token,e.key);out.push_back(e);
    }
    return true;
}
bool LawEffectsRead(uintptr_t item,std::vector<LawEffect>& out) {return ModifierValuesRead(item+0x68,AgentVersionNew(g_sha.c_str())?A1194(0x2796628):0x2718640,out);}
void LawEffectsJson(FILE* f,uintptr_t item) {
    std::vector<LawEffect> values;
    if(!LawEffectsRead(item,values)){fprintf(f,"{\"available\":false,\"reason\":\"NATIVE_LAW_MODIFIER_UNAVAILABLE\"}");return;}
    unsigned unresolved=0;for(const auto& e:values)if(!e.keyAvailable)++unresolved;
    fprintf(f,"{\"available\":true,\"scope\":\"law_static_template_modifier\",\"fixed_scale\":100000,\"complete_gameplay_effects\":false,\"unresolved_keys\":%u,\"omitted\":[\"rules\",\"on_add_on_remove_scripts\",\"conditional_targeted_dynamic_modifiers\",\"country_total_and_stacking\"],\"values\":[",unresolved);
    unsigned n=0;for(const auto& e:values) {
        fprintf(f,"%s{\"modifier_id\":%u,\"key\":",n++?",":"",e.id);if(e.keyAvailable)ResearchJsonString(f,e.key);else fprintf(f,"null");
        fprintf(f,",\"localization_key\":");ResearchJsonString(f,e.label);fprintf(f,",\"raw\":\"%lld\",\"value_decimal\":",e.raw);ResearchJsonString(f,LawDecimal(e.raw));
        fprintf(f,",\"unit\":");ResearchJsonString(f,LawEffectUnit(e.key));fprintf(f,"}");
    }fprintf(f,"]}");
}

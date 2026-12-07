struct ConstructionLevel {unsigned token;short level;std::string name;};
bool ConstructionLevels(uintptr_t region,std::vector<ConstructionLevel>& levels) {
    DWORD status=0,building=0;uintptr_t data=0;unsigned count=0;
    if((!AgentVersionOld(g_sha.c_str()) && !AgentVersionNew(g_sha.c_str())) ||
       !ResearchType(status,".?AVCBuildingStatus@@") || !ResearchType(building,".?AVCBuilding@@") ||
       !TimeCode(AgentVersionNew(g_sha.c_str())?A1194(0x1206010):0x1179440)||
       !TimeCode(AgentVersionNew(g_sha.c_str())?A1194(0x11646e0):0x10dcca0)||!ResearchObject(region,status)||
       !Ptr((void*)(region+0x38),data)||!Read((void*)(region+0x44),&count,4)||count>256||(count&&!data))return false;
    std::set<unsigned> seen;
    for(unsigned i=0;i<count;++i) {uintptr_t item=0;ConstructionLevel value={};
        if(!Ptr((void*)(data+i*8),item)||!ResearchObject(item,building)||
           !Read((void*)(item+8),&value.token,4)||!Read((void*)(item+0x40),&value.level,2)||
           value.level<0||!seen.insert(value.token).second||!ConstructionName(value.token,value.name))return false;
        levels.push_back(value);
    }
    return true;
}
void ConstructionContextJson(FILE* file,uintptr_t region,unsigned id) {
    std::vector<ConstructionLevel> levels;
    if(!ConstructionLevels(region,levels)) {
        fprintf(file,",\"decision_info\":{\"available\":false,\"reason\":\"BUILDING_LEVELS_UNAVAILABLE\"}");return;
    }
    fprintf(file,",\"decision_info\":{\"available\":true,\"state_localization_key\":\"STATE_%u\","
        "\"projected_cost_available\":false",id);
    ConstructionStateJson(file,region);fprintf(file,",\"buildings\":[");
    bool first=true;
    for(const auto& value:levels) {
        fprintf(file,"%s{\"type\":%u,\"name\":",first?"":",",value.token);ResearchJsonString(file,value.name);
        fprintf(file,",\"level\":%d}",value.level);first=false;
    }
    // A missing entry is not silently converted to zero or a guessed capacity.
    fprintf(file,"]}");
}

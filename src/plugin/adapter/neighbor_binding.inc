struct NeighborEdge {unsigned from=0,target=0,owner=0,controller=0,kind=0;};
bool NeighborBindings(){
    if(AgentVersionNew(g_sha.c_str()))return ResearchBindings() && LoadedTable(A1194(0x279f1c0)) &&
        TimeCode(A1194(0x1e07f0),31) && TimeCode(A1194(0xeef930)) && TimeCode(A1194(0xeead70));
    return ResearchBindings()&&LoadedTable(0x27211b0)&&TimeCode(0x1ca1b0,31)&&TimeCode(0xe7e270)&&TimeCode(0xe796b0);
}
bool NeighborProvince(const MilitaryView& view,unsigned id,uintptr_t& place){
    uintptr_t table=0,lookup=0,items=0;unsigned count=0;
    DWORD tableRva=AgentVersionNew(g_sha.c_str())?A1194(0x279f1c0):0x27211b0,lookupRva=AgentVersionNew(g_sha.c_str())?A1194(0x1e07f0):0x1ca1b0;
    if(!Ptr((void*)(view.own.state+8),table)||table!=(uintptr_t)(g_base+tableRva)||!Ptr((void*)table,lookup)||lookup!=(uintptr_t)(g_base+lookupRva)||!Read((void*)(view.own.state+0x2bc),&count,4)||count>100000||!id||id>=count||!Ptr((void*)(view.own.state+0x2b0),items)||!Ptr((void*)(items+id*8),place))return false;
    DWORD type=0;return ResearchType(type,".?AVCProvince@@")&&ResearchObject(place,type);
}
#include "public_province.inc"
bool NeighborEdges(const MilitaryView& view,unsigned origin,std::vector<NeighborEdge>& out){
    uintptr_t place=0,geometry=0,items=0;unsigned count=0;
    if(!NeighborProvince(view,origin,place)||!Ptr((void*)(place+0xb8),geometry)||!geometry||!Read((void*)(geometry+0x7c),&count,4)||count>128||!Ptr((void*)(geometry+0x70),items))return false;
    for(unsigned i=0;i<count;++i){NeighborEdge edge;unsigned char kind=0;edge.from=origin;
        if(!Read((void*)(items+i*0x30+8),&edge.target,4)||!Read((void*)(items+i*0x30+0x10),&kind,1))return false;edge.kind=kind;
        uintptr_t target=0,state=0;if(!NeighborProvince(view,edge.target,target))return false;
        if(!Read((void*)(target+0x188),&edge.controller,4)||!Ptr((void*)(target+0xc0),state))return false;
        if(state){DWORD type=0;if(!ResearchType(type,".?AVCState@@")||!ResearchObject(state,type)||!Read((void*)(state+0xc8),&edge.owner,4))return false;}
        out.push_back(edge);
    }return true;
}
bool NeighborSignature(const MilitaryView& view,uint64_t& hash){if(!NeighborBindings())return false;hash=MilitaryHash(view);bool ordinary=OrdinaryBindings(),publicFacts=PublicProvinceFactsBindings();std::vector<unsigned> seen;
    auto add=[&](uint64_t x){hash^=x;hash*=1099511628211ull;};
    for(const auto& u:view.units){if(std::find(seen.begin(),seen.end(),u.province)!=seen.end())continue;seen.push_back(u.province);std::vector<NeighborEdge> edges;if(!NeighborEdges(view,u.province,edges))return false;
        add(u.province);add(edges.size());for(const auto& e:edges){add(e.target);add(e.owner);add(e.controller);add(e.kind);if(publicFacts)PublicProvinceSignature(view,e.target,hash);if(ordinary){bool enemy=false;bool known=OrdinaryEnemy(view,e.controller,enemy);add(known);add(enemy);}}if(!ordinary){add(0);}}
    return true;
}
bool NeighborTarget(const MilitaryView& view,uint64_t id,unsigned target){
    if(!NeighborBindings())return false;
    for(const auto& u:view.units)if(u.id==id){std::vector<NeighborEdge> edges;if(!NeighborEdges(view,u.province,edges))return false;
        for(const auto& e:edges)if(e.target==target)return e.kind==0&&e.owner==view.own.country&&e.controller==view.own.country;return false;}
    return false;
}
bool MilitaryNeighborsJson(FILE* file,const MilitaryView& view){if(!NeighborBindings()||!MovementBindings())return false;std::vector<unsigned> seen;unsigned emitted=0,total=0;fprintf(file,",\"movement_options\":[");
    for(const auto& u:view.units){if(std::find(seen.begin(),seen.end(),u.province)!=seen.end())continue;seen.push_back(u.province);std::vector<NeighborEdge> edges;if(!NeighborEdges(view,u.province,edges))return false;
        for(const auto& e:edges){++total;if(emitted>=128)continue;bool occupied=false;for(const auto& other:view.units)if(other.province==e.target)occupied=true;
            bool friendly=e.owner==view.own.country&&e.controller==view.own.country;bool legal=!u.destination&&e.kind==0&&friendly&&MovementProbe(u.id,e.target);
            fprintf(file,"%s{\"unit\":\"%016llx\",\"from\":%u,\"target\":%u,\"owner\":%u,\"controller\":%u,\"edge_kind\":%u,\"occupied_by_own_unit\":%s,\"legal_redeploy\":%s,\"public_context\":",emitted?",":"",(unsigned long long)u.id,u.province,e.target,e.owner,e.controller,e.kind,occupied?"true":"false",legal?"true":"false");PublicProvinceJson(file,view,e.target);fprintf(file,"}");++emitted;}}
    fprintf(file,"],\"movement_options_limit\":128,\"movement_options_complete\":%s",emitted==total?"true":"false");return true;
}

struct MapLandRow {
    uintptr_t place = 0;
    unsigned state = 0, owner = 0, controller = 0;
    int vp = 0;
};

bool NativeTextConsume(NativeString&, std::string&);
bool MapJson(const char* path) {
    MilitaryView view;
    DWORD provType = 0, stateType = 0;
    uintptr_t table = 0, lookup = 0, items = 0;
    unsigned count = 0;
    if (!path || !NeighborBindings() || !MilitaryRead(view) ||
        !ResearchType(provType, ".?AVCProvince@@") || !ResearchType(stateType, ".?AVCState@@")) {
        return false;
    }
    DWORD tableRva = AgentVersionNew(g_sha.c_str()) ? A1194(0x279f1c0) : 0x27211b0;
    DWORD lookupRva = AgentVersionNew(g_sha.c_str()) ? A1194(0x1e07f0) : 0x1ca1b0;
    if (!Ptr((void*)(view.own.state + 8), table) || table != (uintptr_t)(g_base + tableRva) ||
        !Ptr((void*)table, lookup) || lookup != (uintptr_t)(g_base + lookupRva) ||
        !Read((void*)(view.own.state + 0x2bc), &count, 4) || count < 2 || count > 100000 ||
        !Ptr((void*)(view.own.state + 0x2b0), items)) {
        return false;
    }
    std::vector<MapLandRow> land(count);
    std::set<unsigned> countryIds, checkedStates, ownCoreStates;
    std::map<unsigned, std::vector<unsigned>> allStateCores;
    countryIds.insert(view.own.country);
    unsigned landCount = 0;
    for (unsigned id = 1; id < count; ++id) {
        uintptr_t place = 0, stateObj = 0;
        if (!Ptr((void*)(items + (size_t)id * 8), place) || !place || !ResearchObject(place, provType)) continue;
        if (!Ptr((void*)(place + 0xc0), stateObj) || !stateObj || !ResearchObject(stateObj, stateType)) continue;
        unsigned st = 0, ow = 0, ct = 0;
        int vp = 0;
        if (!Read((void*)(stateObj + 0x58), &st, 4) || !Read((void*)(stateObj + 0xc8), &ow, 4) ||
            !Read((void*)(place + 0x188), &ct, 4) || !Read((void*)(place + 0x38), &vp, 4) ||
            !PublicProvinceValuesValid(st, ow, ct, vp)) {
            continue;
        }
        land[id] = { place, st, ow, ct, vp };
        countryIds.insert(ow);
        countryIds.insert(ct);
        ++landCount;
        if (AgentVersionNew(g_sha.c_str()) && st && checkedStates.insert(st).second) {
            uintptr_t coreItems = 0;
            unsigned coreCount = 0;
            if (Read((void*)(stateObj + 0xbc), &coreCount, 4) && coreCount > 0 && coreCount <= 1024 &&
                Ptr((void*)(stateObj + 0xb0), coreItems) && coreItems) {
                std::vector<unsigned> stCores;
                stCores.reserve(coreCount);
                for (unsigned ci = 0; ci < coreCount; ++ci) {
                    unsigned coreCid = 0;
                    if (Read((void*)(coreItems + (size_t)ci * 4), &coreCid, 4) && coreCid > 0 && coreCid < 32768) {
                        stCores.push_back(coreCid);
                        countryIds.insert(coreCid);
                        if (coreCid == view.own.country) {
                            ownCoreStates.insert(st);
                        }
                    }
                }
                if (!stCores.empty()) {
                    allStateCores[st] = std::move(stCores);
                }
            }
        }
    }
    unsigned capitalState = 0;
    bool hasRuntimeCores = AgentVersionNew(g_sha.c_str());
    if (hasRuntimeCores && view.own.owner) {
        unsigned capTmp = 0;
        if (Read((void*)(view.own.owner + 0x1018), &capTmp, 4) && capTmp > 0 && capTmp < 100000) {
            capitalState = capTmp;
        }
    }
    uintptr_t cItems = 0;
    unsigned cCount = 0;
    if (Ptr((void*)(view.own.state + 0x310), cItems) && Read((void*)(view.own.state + 0x31c), &cCount, 4) && cCount <= 2048) {
        for (unsigned i = 1; i < cCount; ++i) countryIds.insert(i);
    }
    FILE* f = nullptr;
    if (fopen_s(&f, path, "wb") || !f) return false;
    std::string ownTag;
    if (!TradeTag(view.own, view.own.country, ownTag)) ownTag.clear();
    fprintf(f, "{\"available\":true,\"scope\":\"public_land_province_graph\",\"own_country_id\":%u,\"own_tag\":", view.own.country);
    ResearchJsonString(f, ownTag);
    if (capitalState) fprintf(f, ",\"capital_state_id\":%u", capitalState);
    if (hasRuntimeCores) {
        fprintf(f, ",\"own_core_states\":[");
        bool firstCore = true;
        for (unsigned cs : ownCoreStates) {
            fprintf(f, "%s%u", firstCore ? "" : ",", cs);
            firstCore = false;
        }
        fprintf(f, "],\"state_cores\":{");
        bool firstStCore = true;
        for (const auto& kv : allStateCores) {
            fprintf(f, "%s\"%u\":[", firstStCore ? "" : ",", kv.first);
            for (size_t ci = 0; ci < kv.second.size(); ++ci) {
                fprintf(f, "%s%u", ci ? "," : "", kv.second[ci]);
            }
            fprintf(f, "]");
            firstStCore = false;
        }
        fprintf(f, "}");
    }
    DWORD terrainType = 0;
    const bool updatedVer = AgentVersionNew(g_sha.c_str()) != 0;
    const DWORD terrainRva = updatedVer ? A1194(0x66a550) : 0x623700;
    const bool terrainReady = AgentVersionSupported(g_sha.c_str()) &&
        ResearchType(terrainType, ".?AVCTerrainType@@") &&
        terrainType == (updatedVer ? A1194(0x2a3b470) : 0x29c0ea0) &&
        TimeCode(terrainRva);
    std::map<uintptr_t, int> terrainIndexByPtr;
    std::vector<std::string> terrainTable;
    std::vector<int> provTerrain(count, -1);
    if (terrainReady) {
        for (unsigned id = 1; id < count; ++id) {
            const auto& row = land[id];
            if (!row.place) continue;
            uintptr_t geometry = 0, tObj = 0;
            if (!Ptr((void*)(row.place + 0xb8), geometry) || !geometry ||
                !Ptr((void*)(geometry + 0xa8), tObj) || !tObj ||
                !ResearchObject(tObj, terrainType)) {
                continue;
            }
            auto it = terrainIndexByPtr.find(tObj);
            if (it == terrainIndexByPtr.end()) {
                NativeString tStr = {};
                tStr.cap = 15;
                std::string tName;
                ((void* (__fastcall*)(void*, NativeString*))(g_base + terrainRva))((void*)tObj, &tStr);
                if (NativeTextConsume(tStr, tName) && !tName.empty()) {
                    int idx = (int)terrainTable.size();
                    terrainTable.push_back(std::move(tName));
                    terrainIndexByPtr[tObj] = idx;
                    provTerrain[id] = idx;
                } else {
                    terrainIndexByPtr[tObj] = -1;
                }
            } else {
                provTerrain[id] = it->second;
            }
        }
    }
    if (!terrainTable.empty()) {
        fprintf(f, ",\"terrains\":[");
        for (size_t ti = 0; ti < terrainTable.size(); ++ti) {
            fprintf(f, "%s", ti ? "," : "");
            ResearchJsonString(f, terrainTable[ti]);
        }
        fprintf(f, "]");
    }
    fprintf(f, ",\"land_province_count\":%u,\"countries\":{", landCount);
    bool firstCountry = true;
    for (unsigned cid : countryIds) {
        std::string tag;
        if (!cid || !TradeTag(view.own, cid, tag)) continue;
        fprintf(f, "%s\"%u\":", firstCountry ? "" : ",", cid);
        ResearchJsonString(f, tag);
        firstCountry = false;
    }
    fprintf(f, "},\"provinces\":[");
    bool portReady = AgentVersionSupported(g_sha.c_str()) && TimeCode(A3(0xe7de70, 0xeef530));
    bool firstProv = true;
    for (unsigned id = 1; id < count; ++id) {
        const auto& row = land[id];
        if (!row.place) continue;
        uintptr_t geometry = 0, edgeItems = 0;
        unsigned edgeCount = 0;
        if (!Ptr((void*)(row.place + 0xb8), geometry) || !geometry ||
            !Read((void*)(geometry + 0x7c), &edgeCount, 4) || edgeCount > 128 ||
            !Ptr((void*)(geometry + 0x70), edgeItems)) {
            fclose(f);
            return false;
        }
        bool coastal = false;
        std::vector<std::pair<unsigned, unsigned>> landEdges;
        landEdges.reserve(edgeCount);
        for (unsigned ei = 0; ei < edgeCount; ++ei) {
            unsigned target = 0;
            unsigned char kind = 0;
            if (!Read((void*)(edgeItems + (size_t)ei * 0x30 + 8), &target, 4) ||
                !Read((void*)(edgeItems + (size_t)ei * 0x30 + 0x10), &kind, 1)) {
                fclose(f);
                return false;
            }
            if (!target || target >= count) continue;
            if (land[target].place) landEdges.emplace_back(target, (unsigned)kind);
            else coastal = true;
        }
        bool isPort = coastal && portReady && (((unsigned char (__fastcall*)(void*))(g_base + A3(0xe7de70, 0xeef530)))((void*)row.place) != 0);
        int tIdx = provTerrain[id];
        fprintf(f, "%s{\"id\":%u,\"s\":%u,\"o\":%u,\"c\":%u,\"vp\":%d,\"coast\":%s%s",
                firstProv ? "" : ",", id, row.state, row.owner, row.controller, row.vp, coastal ? "true" : "false", isPort ? ",\"port\":true" : "");
        if (tIdx >= 0) fprintf(f, ",\"t\":%d", tIdx);
        fprintf(f, ",\"e\":[");
        for (size_t ei = 0; ei < landEdges.size(); ++ei) {
            fprintf(f, "%s[%u,%u]", ei ? "," : "", landEdges[ei].first, landEdges[ei].second);
        }
        fprintf(f, "]}");
        firstProv = false;
    }
    fprintf(f, "]}");
    return fclose(f) == 0;
}

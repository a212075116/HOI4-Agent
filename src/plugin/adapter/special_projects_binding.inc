// 1.19.4.2 Special Projects (NProject::CProgram facilities & CScientist) bindings.
namespace {

#define kSpRvaProgramVt A1194(0x29ee080u)
#define kSpRvaScientistVt A1194(0x29fb128u)
#define kSpRvaCharacterVt A1194(0x29fb0d0u)
#define kSpRvaCountryMgrVt A1194(0x2a06b48u)
#define kSpRvaAttachCmdVt A1194(0x2b07c88u)
#define kSpRvaUnattachCmdVt A1194(0x2b07d48u)

#define kSpFnNew A1194(0x25a01dcu)
#define kSpFnCharSciArray A1194(0x6f32f0u)
#define kSpFnSciIsAvail A1194(0x14a8210u)
#define kSpFnTokenToStr A1194(0x253ecd0u)
#define kSpVarMaxToken A1194(0x368f574u)
#define kSpFnRefResolve A1194(0x2284870u)
#define kSpFnAttachCtor A1194(0x1f6a320u)
#define kSpFnAttachCheck A1194(0x1f6bab0u)
#define kSpFnAttachExec A1194(0x1f6b460u)
#define kSpFnUnattachCtor A1194(0x1f6aa50u)
#define kSpFnUnattachCheck A1194(0x1f6c160u)
#define kSpFnUnattachExec A1194(0x1f6b7f0u)

struct SpScientistSpec {
    std::string key;
    int level = 0;
};

struct SpScientistRow {
    unsigned id = 0;
    uintptr_t sci = 0;
    uintptr_t charPtr = 0;
    uint64_t charRef = 0;
    std::string key;
    std::string name;
    bool assigned = false;
    bool available = false;
    std::vector<SpScientistSpec> specs;
    std::vector<std::string> traits;
};

struct SpFacilityRow {
    unsigned id = 0;
    uintptr_t prog = 0;
    int stateId = 0;
    int provinceId = 0;
    int buildingId = 0;
    std::string building;
    std::vector<std::string> specializations;
    bool hasActiveProject = false;
    uintptr_t assignedChar = 0;
    unsigned assignedScientistId = 0;
    std::string assignedScientistKey;
};

struct SpView {
    unsigned country = 0;
    uintptr_t owner = 0;
    std::vector<SpFacilityRow> facilities;
    std::vector<SpScientistRow> scientists;
};

bool SpBindingsReady() {
    static int cached = -1;
    static std::string cachedSha;
    if(!AgentVersionNew(g_sha.c_str()) || !PoliticsBindings() || !ResearchBindings())return false;
    if(cachedSha != g_sha){cached = -1; cachedSha = g_sha;}
    if(cached == 0)return false;
    bool ready = LoadedTable(kSpRvaProgramVt) &&
        LoadedTable(kSpRvaScientistVt) &&
        LoadedTable(kSpRvaCharacterVt) &&
        LoadedTable(kSpRvaCountryMgrVt) &&
        LoadedTable(kSpRvaAttachCmdVt) &&
        LoadedTable(kSpRvaUnattachCmdVt) &&
        TimeCode(kSpFnNew) &&
        TimeCode(kSpFnCharSciArray, 8) &&
        TimeCode(kSpFnSciIsAvail) &&
        TimeCode(kSpFnTokenToStr) &&
        TimeCode(kSpFnRefResolve) &&
        TimeCode(kSpFnAttachCtor) &&
        TimeCode(kSpFnAttachCheck) &&
        TimeCode(kSpFnAttachExec) &&
        TimeCode(kSpFnUnattachCtor) &&
        TimeCode(kSpFnUnattachCheck) &&
        TimeCode(kSpFnUnattachExec);
    cached = ready ? 1 : 0;
    return ready;
}

bool SpTokenName(int tokenId, std::string& out) {
    out.clear();
    int32_t maxToken = 0;
    if(tokenId <= 0 || !Read(g_base + kSpVarMaxToken, &maxToken, 4) || tokenId > maxToken)return false;
    const void* strPtr = ((const void* (__fastcall*)(int))(g_base + kSpFnTokenToStr))(tokenId);
    if(!strPtr)return false;
    return OfficerReadNativeString((uintptr_t)strPtr, out);
}

uintptr_t SpResolveCharacterRef(uintptr_t refAddr) {
    uint64_t raw = 0;
    if(!Read((void*)refAddr, &raw, 8) || !raw)return 0;
    uintptr_t resolved = ((uintptr_t (__fastcall*)(uintptr_t))(g_base + kSpFnRefResolve))(refAddr);
    if(!resolved || !ResearchObject(resolved, kSpRvaCharacterVt))return 0;
    return resolved;
}

bool SpReadScientist(unsigned id, uintptr_t sci, SpScientistRow& row) {
    row = SpScientistRow();
    row.id = id;
    row.sci = sci;
    if(!ResearchObject(sci, kSpRvaScientistVt))return false;
    if(!Ptr((void*)(sci + 0x08), row.charPtr) || !ResearchObject(row.charPtr, kSpRvaCharacterVt))return false;
    if(!Read((void*)(row.charPtr + 0x08), &row.charRef, 8))return false;
    if(!OfficerReadNativeString(row.charPtr + 0x28, row.name))return false;
    if(!OfficerReadNativeString(row.charPtr + 0x48, row.key))return false;
    unsigned char assignedByte = 0;
    if(!Read((void*)(sci + 0x130), &assignedByte, 1))return false;
    row.assigned = assignedByte != 0;
    row.available = ((unsigned char (__fastcall*)(uintptr_t))(g_base + kSpFnSciIsAvail))(sci) != 0;

    uintptr_t specData = 0;
    int32_t specCount = 0;
    if(!Ptr((void*)(sci + 0x110), specData) || !Read((void*)(sci + 0x11c), &specCount, 4) || specCount < 0 || specCount > 64)return false;
    for(int32_t i = 0; i < specCount; ++i) {
        uintptr_t entry = specData + (uintptr_t)i * 0x20u;
        int32_t specToken = 0, level = 0;
        // Map entry layout: +0x00 token, +0x08 progress/level struct where level is at +0x10 (entry + 0x18).
        if(!Read((void*)entry, &specToken, 4) || !Read((void*)(entry + 0x18), &level, 4))return false;
        SpScientistSpec s;
        if(!SpTokenName(specToken, s.key) || s.key.empty())continue;
        s.level = level;
        row.specs.push_back(s);
    }

    uintptr_t traitArray = 0;
    int32_t traitCount = 0;
    if(!Ptr((void*)(sci + 0x30), traitArray) || !Read((void*)(sci + 0x3c), &traitCount, 4) || traitCount < 0 || traitCount > 64)return false;
    for(int32_t i = 0; i < traitCount; ++i) {
        uintptr_t traitPtr = 0;
        if(!Ptr((void*)(traitArray + (uintptr_t)i * 8u), traitPtr) || !traitPtr)continue;
        uintptr_t customFlag = 0;
        if(!Read((void*)(traitPtr + 0x118), &customFlag, 8))continue;
        std::string tname;
        if(customFlag) {
            OfficerReadNativeString(traitPtr + 0x108, tname);
        } else {
            int32_t tokenId = 0;
            if(Read((void*)(traitPtr + 0x08), &tokenId, 4))SpTokenName(tokenId, tname);
        }
        if(!tname.empty())row.traits.push_back(tname);
    }
    return true;
}

bool SpReadFacility(const ResearchView& own, unsigned id, uintptr_t prog, const std::vector<SpScientistRow>& scientists, SpFacilityRow& row) {
    row = SpFacilityRow();
    row.id = id;
    row.prog = prog;
    if(!ResearchObject(prog, kSpRvaProgramVt))return false;
    int32_t provinceId = 0, bldId = 0;
    uintptr_t bldPtr = 0;
    unsigned char activeProj = 0;
    if(!Read((void*)(prog + 0x1c), &provinceId, 4) ||
       !OfficerReadNativeString(prog + 0x20, row.building) ||
       !Read((void*)(prog + 0x40), &bldId, 4) ||
       !Ptr((void*)(prog + 0x48), bldPtr) || !bldPtr ||
       !Read((void*)(prog + 0x54), &activeProj, 1))return false;
    row.provinceId = provinceId;
    if(provinceId > 0 && NeighborBindings()) {
        MilitaryView mv;
        mv.own = own;
        uintptr_t provObj = 0, stateObj = 0;
        DWORD stateType = 0;
        unsigned resolvedState = 0;
        if(NeighborProvince(mv, (unsigned)provinceId, provObj) &&
           Ptr((void*)(provObj + 0xc0), stateObj) && stateObj &&
           ResearchType(stateType, ".?AVCState@@") && ResearchObject(stateObj, stateType) &&
           Read((void*)(stateObj + 0x58), &resolvedState, 4)) {
            row.stateId = (int)resolvedState;
        }
    }
    row.buildingId = bldId;
    row.hasActiveProject = activeProj != 0;

    uintptr_t specPtr = 0;
    int32_t specCount = 0;
    if(Ptr((void*)(bldPtr + 0x298), specPtr) && Read((void*)(bldPtr + 0x2a4), &specCount, 4) && specPtr && specCount > 0 && specCount <= 32) {
        for(int32_t i = 0; i < specCount; ++i) {
            int32_t tokenId = 0;
            if(!Read((void*)(specPtr + (uintptr_t)i * 4u), &tokenId, 4))return false;
            std::string specKey;
            if(SpTokenName(tokenId, specKey) && !specKey.empty())row.specializations.push_back(specKey);
        }
    }

    row.assignedChar = SpResolveCharacterRef(prog + 0x58);
    if(row.assignedChar) {
        for(const auto& s : scientists) {
            if(s.charPtr == row.assignedChar) {
                row.assignedScientistId = s.id;
                row.assignedScientistKey = s.key;
                break;
            }
        }
        if(!row.assignedScientistId) {
            OfficerReadNativeString(row.assignedChar + 0x48, row.assignedScientistKey);
        }
    }
    return true;
}

bool SpReadCurrent(SpView& view) {
    view = SpView();
    ResearchView own;
    if(!SpBindingsReady() || !ResearchCurrent(own) || !own.country || !own.owner)return false;
    view.country = own.country;
    view.owner = own.owner;

    uintptr_t charMgr = 0;
    if(!Ptr((void*)(view.owner + 0xff0), charMgr) || !ResearchObject(charMgr, kSpRvaCountryMgrVt))return false;
    uintptr_t sciArr = ((uintptr_t (__fastcall*)(uintptr_t))(g_base + kSpFnCharSciArray))(charMgr);
    uintptr_t sciData = 0;
    int32_t sciCount = 0;
    if(!sciArr || !Ptr((void*)sciArr, sciData) || !Read((void*)(sciArr + 0x0c), &sciCount, 4) || sciCount < 0 || sciCount > 256)return false;
    for(int32_t i = 0; i < sciCount; ++i) {
        uintptr_t sci = 0;
        if(!Ptr((void*)(sciData + (uintptr_t)i * 8u), sci))return false;
        SpScientistRow row;
        if(!SpReadScientist((unsigned)(i + 1), sci, row))return false;
        view.scientists.push_back(row);
    }

    uintptr_t spCountry = 0;
    if(!Ptr((void*)(view.owner + 0xfa8), spCountry) || !spCountry)return false;
    uintptr_t progData = 0;
    int32_t progCount = 0;
    if(!Ptr((void*)(spCountry + 0x20), progData) || !Read((void*)(spCountry + 0x2c), &progCount, 4) || progCount < 0 || progCount > 128)return false;
    for(int32_t i = 0; i < progCount; ++i) {
        uintptr_t prog = 0;
        if(!Ptr((void*)(progData + (uintptr_t)i * 8u), prog))return false;
        SpFacilityRow fac;
        if(!SpReadFacility(own, (unsigned)(i + 1), prog, view.scientists, fac))return false;
        view.facilities.push_back(fac);
    }
    return true;
}

bool SpSubmitUnattach(uintptr_t prog, uintptr_t charPtr) {
    if(!prog || !charPtr)return false;
    void* cmd = ((void* (__fastcall*)(size_t))(g_base + kSpFnNew))(0x38);
    if(!cmd)return false;
    ((void* (__fastcall*)(void*, uintptr_t, uintptr_t))(g_base + kSpFnUnattachCtor))(cmd, prog, charPtr);
    return OfficerCommandQueueSubmit(cmd, kSpRvaUnattachCmdVt);
}

bool SpSubmitAttach(uintptr_t prog, uintptr_t charPtr) {
    if(!prog || !charPtr)return false;
    void* cmd = ((void* (__fastcall*)(size_t))(g_base + kSpFnNew))(0x40);
    if(!cmd)return false;
    ((void* (__fastcall*)(void*, uintptr_t, uintptr_t, unsigned char))(g_base + kSpFnAttachCtor))(cmd, prog, charPtr, 1);
    return OfficerCommandQueueSubmit(cmd, kSpRvaAttachCmdVt);
}

}  // namespace

bool SpecialProjectsSignature(uint64_t& hash) {
    SpView view;
    if(!SpReadCurrent(view)) {
        OfficerFnvAdd(hash, 0x53500000ull);
        return true;
    }
    OfficerFnvAdd(hash, 0x53500001ull);
    OfficerFnvAdd(hash, view.facilities.size());
    for(const auto& f : view.facilities) {
        OfficerFnvAdd(hash, f.id);
        OfficerFnvAdd(hash, (uint64_t)(unsigned)f.stateId);
        OfficerFnvAdd(hash, (uint64_t)(unsigned)f.provinceId);
        OfficerFnvAdd(hash, f.hasActiveProject ? 1ull : 0ull);
        OfficerFnvAdd(hash, f.assignedScientistId);
        OfficerFnvAddStr(hash, f.building);
    }
    OfficerFnvAdd(hash, view.scientists.size());
    for(const auto& s : view.scientists) {
        OfficerFnvAdd(hash, s.id);
        OfficerFnvAdd(hash, s.assigned ? 1ull : 0ull);
        OfficerFnvAdd(hash, s.available ? 1ull : 0ull);
        OfficerFnvAddStr(hash, s.key);
        for(const auto& sp : s.specs) {
            OfficerFnvAddStr(hash, sp.key);
            OfficerFnvAdd(hash, (uint64_t)(unsigned)sp.level);
        }
    }
    return true;
}

void SpecialProjectsJson(FILE* file) {
    SpView view;
    if(!SpReadCurrent(view)) {
        fprintf(file, ",\"special_projects\":{\"available\":false}");
        return;
    }
    fprintf(file, ",\"special_projects\":{\"available\":true,\"facility_count\":%zu,\"facilities\":[", view.facilities.size());
    for(size_t i = 0; i < view.facilities.size(); ++i) {
        const auto& f = view.facilities[i];
        fprintf(file, "%s{\"id\":%u,\"building\":", i ? "," : "", f.id);
        ResearchJsonString(file, f.building);
        fprintf(file, ",\"state_id\":%d,\"province_id\":%d,\"specializations\":[", f.stateId, f.provinceId);
        for(size_t j = 0; j < f.specializations.size(); ++j) {
            if(j)fputc(',', file);
            ResearchJsonString(file, f.specializations[j]);
        }
        fprintf(file, "],\"has_active_project\":%s,\"assigned_scientist_id\":%u,\"assigned_scientist_key\":",
                f.hasActiveProject ? "true" : "false", f.assignedScientistId);
        ResearchJsonString(file, f.assignedScientistKey);
        fputc('}', file);
    }
    fprintf(file, "],\"scientist_count\":%zu,\"scientists\":[", view.scientists.size());
    for(size_t i = 0; i < view.scientists.size(); ++i) {
        const auto& s = view.scientists[i];
        fprintf(file, "%s{\"id\":%u,\"key\":", i ? "," : "", s.id);
        ResearchJsonString(file, s.key);
        fprintf(file, ",\"name\":");
        ResearchJsonString(file, s.name);
        fprintf(file, ",\"assigned\":%s,\"available\":%s,\"specializations\":[",
                s.assigned ? "true" : "false", s.available ? "true" : "false");
        for(size_t j = 0; j < s.specs.size(); ++j) {
            fprintf(file, "%s{\"key\":", j ? "," : "");
            ResearchJsonString(file, s.specs[j].key);
            fprintf(file, ",\"level\":%d}", s.specs[j].level);
        }
        fprintf(file, "],\"traits\":[");
        for(size_t j = 0; j < s.traits.size(); ++j) {
            if(j)fputc(',', file);
            ResearchJsonString(file, s.traits[j]);
        }
        fprintf(file, "]}");
    }
    fprintf(file, "]");
    SpProjectsExtrasJson(file);
    fprintf(file, "}");
}

int SpecialProjectsAssignScientist(unsigned facilityId, unsigned scientistId) {
    SpView view;
    if(!NativeAdapter_TimeCanControl() || !SpReadCurrent(view))return 0;
    const SpFacilityRow* fac = nullptr;
    for(const auto& f : view.facilities)if(f.id == facilityId){fac = &f; break;}
    if(!fac || fac->hasActiveProject)return 0;

    if(scientistId == 0) {
        if(!fac->assignedChar)return 0;
        return SpSubmitUnattach(fac->prog, fac->assignedChar) ? 1 : 0;
    }

    const SpScientistRow* target = nullptr;
    for(const auto& s : view.scientists)if(s.id == scientistId){target = &s; break;}
    if(!target || !target->available || target->assigned || !target->charPtr)return 0;

    if(fac->assignedChar) {
        if(!SpSubmitUnattach(fac->prog, fac->assignedChar))return 0;
    }
    return SpSubmitAttach(fac->prog, target->charPtr) ? 1 : 0;
}

int SpecialProjectsScientistAssigned(unsigned facilityId, unsigned scientistId) {
    SpView view;
    if(!SpReadCurrent(view))return -1;
    const SpFacilityRow* fac = nullptr;
    for(const auto& f : view.facilities)if(f.id == facilityId){fac = &f; break;}
    if(!fac)return -1;
    return fac->assignedScientistId == scientistId ? 1 : 0;
}

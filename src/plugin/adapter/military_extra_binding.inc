// Phase 3 native military commands (1.19.4 + 1.20.1.0):
// - military.unit_disband (CDeleteUnitCommand)
// - military.unit_change_template (CSetArmyTemplateCommand)
// - military.fallback_create (COrderNewFallbackCommand)
// - military.area_defense_create (CCreateAreaDefenseCommand)

#include "fallback_check_math.h"

bool MilitaryExtraBindingsReady() {
    DWORD type = 0;
    return AgentVersionNew(g_sha.c_str()) &&
        ArmyOrgBindingsReady() &&
        TrainingBindings() &&
        NeighborBindings() &&
        ResearchType(type, ".?AVCDeleteUnitCommand@@") && type == A1194(0x2a2d320) &&
        ResearchFileSlot(type, 9) == A1194(0x13ff2e0) && ResearchFileSlot(type, 10) == A1194(0x13fc010) &&
        ResearchType(type, ".?AVCSetArmyTemplateCommand@@") && type == A1194(0x2a2d7a0) &&
        ResearchFileSlot(type, 9) == A1194(0x1401070) && ResearchFileSlot(type, 10) == A1194(0x13fd5c0) &&
        ResearchType(type, ".?AVCOrderNewFallbackCommand@@") && type == A1194(0x2a85520) &&
        ResearchFileSlot(type, 9) == A1194(0x18df520) && ResearchFileSlot(type, 10) == A1194(0x18d9030) &&
        ResearchType(type, ".?AVCCreateAreaDefenseCommand@@") && type == A1194(0x2a862a0) &&
        ResearchFileSlot(type, 9) == A1194(0x18de360) && ResearchFileSlot(type, 10) == A1194(0x18d32c0) &&
        ArmyOrgCode(A1194(0x13f64a0)) && ArmyOrgCode(A1194(0x13ff2e0)) &&
        ArmyOrgCode(A1194(0x13f7840)) && ArmyOrgCode(A1194(0x1401070)) &&
        ArmyOrgCode(A1194(0x18c9630)) && TimeCode(A1194(0x18df520), 20) &&
        ArmyOrgCode(A1194(0x18c6e10)) && TimeCode(A1194(0x18de360), 9) &&
        ArmyOrgCode(A1194(0xeeed50));
}

static bool MilitaryExtraFindOwnUnit(const MilitaryView& view, uint64_t unitId, uintptr_t& unitPtr) {
    unitPtr = 0;
    uintptr_t items = 0;
    unsigned count = 0;
    if (!unitId || !Ptr((void*)(view.own.owner + 0x290), items) || !Read((void*)(view.own.owner + 0x29c), &count, 4) || count > 4096) {
        return false;
    }
    for (unsigned i = 0; i < count; ++i) {
        uintptr_t u = 0;
        uint64_t id = 0;
        unsigned owner = 0, controller = 0;
        if (!Ptr((void*)(items + i * 8), u) || !ResearchObject(u, A1194(0x29d6d98))) continue;
        if (!Read((void*)(u + 0x18), &id, 8) || id != unitId) continue;
        if (!Read((void*)(u + 0x1d8), &owner, 4) || !Read((void*)(u + 0x1e0), &controller, 4) ||
            owner != view.own.country || controller != view.own.country) {
            return false;
        }
        unitPtr = u;
        return true;
    }
    return false;
}

int UnitDisbandSubmit(uint64_t unitId) {
    MilitaryView view;
    uintptr_t unitPtr = 0;
    if (!unitId || !NativeAdapter_TimeCanControl() || !MilitaryExtraBindingsReady() ||
        !MilitaryRead(view) || !MilitaryExtraFindOwnUnit(view, unitId, unitPtr)) {
        return 0;
    }
    void* mem = ArmyOrgAlloc(0x38);
    if (!mem) return 0;
    unsigned country = view.own.country;
    ((void* (__fastcall*)(void*, const unsigned*, void*, unsigned char))(g_base + A1194(0x13f64a0)))(mem, &country, (void*)unitPtr, 1);
    uint64_t storedId = 0;
    unsigned storedCountry = 0;
    if (!ResearchObject((uintptr_t)mem, A1194(0x2a2d320)) ||
        !Read((BYTE*)mem + 0x28, &storedId, 8) || storedId != unitId ||
        !Read((BYTE*)mem + 0x34, &storedCountry, 4) || storedCountry != country) {
        ConstructionRelease(mem);
        return 0;
    }
    return ExerciseSubmit(mem, A1194(0x2a2d320), A1194(0x13ff2e0));
}

int UnitDisbandCheck(uint64_t unitId) {
    MilitaryView view;
    if (!unitId || !MilitaryRead(view)) return -1;
    for (const auto& u : view.units) {
        if (u.id == unitId) return 0;
    }
    return 1;
}

static uint64_t g_changeTemplateTargetId = 0;
int UnitChangeTemplateSubmit(uint64_t unitId, unsigned templateIndex) {
    MilitaryView view;
    uintptr_t unitPtr = 0;
    std::vector<TrainingTemplate> templates;
    if (!unitId || !NativeAdapter_TimeCanControl() || !MilitaryExtraBindingsReady() ||
        !MilitaryRead(view) || !MilitaryExtraFindOwnUnit(view, unitId, unitPtr) ||
        !TrainingTemplates(view.own, templates) || templateIndex >= templates.size()) {
        return 0;
    }
    const auto& tmpl = templates[templateIndex];
    uintptr_t curTmpl = 0;
    uint64_t curTmplId = 0;
    if (Ptr((void*)(unitPtr + 0x3b8), curTmpl) && curTmpl && Read((void*)(curTmpl + 8), &curTmplId, 8) && curTmplId == tmpl.id) {
        return 0;
    }
    ArmyOrgArray idsArr = { &unitId, 1u, 1u, 0 };
    void* mem = ArmyOrgAlloc(0x48);
    if (!mem) return 0;
    ((void* (__fastcall*)(void*, const void*, void*))(g_base + A1194(0x13f7840)))(mem, &idsArr, (void*)tmpl.object);
    uint64_t storedTmpl = 0;
    unsigned count = 0;
    if (!ResearchObject((uintptr_t)mem, A1194(0x2a2d7a0)) ||
        !Read((BYTE*)mem + 0x40, &storedTmpl, 8) || storedTmpl != tmpl.id ||
        !Read((BYTE*)mem + 0x34, &count, 4) || count != 1) {
        ConstructionRelease(mem);
        return 0;
    }
    g_changeTemplateTargetId = tmpl.id;
    return ExerciseSubmit(mem, A1194(0x2a2d7a0), A1194(0x1401070));
}

int UnitChangeTemplateCheck(uint64_t unitId, unsigned templateIndex) {
    (void)templateIndex;
    MilitaryView view;
    uintptr_t unitPtr = 0;
    if (!unitId || !g_changeTemplateTargetId || !MilitaryRead(view)) return -1;
    if (!MilitaryExtraFindOwnUnit(view, unitId, unitPtr)) return -1;
    uintptr_t curTmpl = 0;
    uint64_t curTmplId = 0;
    if (!Ptr((void*)(unitPtr + 0x3b8), curTmpl) || !curTmpl || !Read((void*)(curTmpl + 8), &curTmplId, 8)) return -1;
    return curTmplId == g_changeTemplateTargetId ? 1 : 0;
}

static bool MilitaryExtraArmyUnitPtrs(const MilitaryView& view, const ArmyTarget& target, std::vector<void*>& outPtrs) {
    outPtrs.clear();
    for (uint64_t uid : target.units) {
        uintptr_t uptr = 0;
        if (MilitaryExtraFindOwnUnit(view, uid, uptr) && uptr) {
            outPtrs.push_back((void*)uptr);
        }
    }
    return !outPtrs.empty();
}

static uint64_t g_fallbackExpectedArmy = 0;
static std::set<unsigned> g_fallbackBeforeIds;
static std::set<unsigned> g_fallbackExpectedProvinces;

int FallbackCreateSubmit(unsigned armyIndex, const unsigned* provinces, unsigned count, unsigned* ordersBefore) {
    if (ordersBefore) *ordersBefore = 0;
    if (!armyIndex || !provinces || !count || count > 256) return 0;
    MilitaryView view;
    std::vector<ArmyTarget> armies;
    if (!NativeAdapter_TimeCanControl() || !MilitaryExtraBindingsReady() ||
        !MilitaryRead(view) || !ArmyTargets(view, armies) || armyIndex > armies.size()) {
        return 0;
    }
    const auto& army = armies[armyIndex - 1];
    std::vector<OffensiveNode> before;
    if (!OffensiveRead(view, army, before)) return 0;
    uintptr_t armyTheater = 0;
    if (!Ptr((void*)(army.object + 0x40), armyTheater) || !armyTheater) return 0;
    unsigned ownCid = view.own.country;
    std::vector<unsigned> provList;
    provList.reserve(count);
    std::set<unsigned> seen;
    for (unsigned i = 0; i < count; ++i) {
        unsigned pid = provinces[i];
        uintptr_t place = 0;
        unsigned controller = 0;
        if (!pid || pid > 100000 || !seen.insert(pid).second ||
            !NeighborProvince(view, pid, place) || !Read((void*)(place + 0x188), &controller, 4) ||
            controller != ownCid) {
            return 0;
        }
        uintptr_t provTheater = (uintptr_t)((void* (__fastcall*)(void*, const unsigned*))(g_base + A1194(0xeeed50)))((void*)place, &ownCid);
        if (provTheater != armyTheater) return 0;
        if (i > 0) {
            std::vector<NeighborEdge> edges;
            if (!NeighborEdges(view, provList.back(), edges)) return 0;
            bool adj = false;
            for (const auto& e : edges) {
                if (e.target == pid) { adj = true; break; }
            }
            if (!adj) return 0;
        }
        provList.push_back(pid);
    }
    std::vector<void*> unitPtrs;
    if (!MilitaryExtraArmyUnitPtrs(view, army, unitPtrs)) return 0;
    ArmyOrgArray provArr = { provList.data(), (unsigned)provList.size(), (unsigned)provList.size(), 0 };
    ArmyOrgArray unitArr = { unitPtrs.data(), (unsigned)unitPtrs.size(), (unsigned)unitPtrs.size(), 0 };
    void* mem = ArmyOrgAlloc(0x60);
    if (!mem) return 0;
    ((void* (__fastcall*)(void*, void*, const void*, const void*))(g_base + A1194(0x18c9630)))(mem, (void*)army.object, &provArr, &unitArr);
    uint64_t storedArmy = 0;
    unsigned storedProvs = 0;
    if (!ResearchObject((uintptr_t)mem, A1194(0x2a85520)) ||
        !Read((BYTE*)mem + 0x28, &storedArmy, 8) || storedArmy != army.id ||
        !Read((BYTE*)mem + 0x54, &storedProvs, 4) || storedProvs != provList.size()) {
        ConstructionRelease(mem);
        return 0;
    }
    g_fallbackExpectedArmy = army.id;
    g_fallbackBeforeIds.clear();
    for (const auto& n : before) g_fallbackBeforeIds.insert(n.id);
    g_fallbackExpectedProvinces.clear();
    g_fallbackExpectedProvinces.insert(provList.begin(), provList.end());
    if (ordersBefore) *ordersBefore = (unsigned)before.size();
    return ExerciseSubmit(mem, A1194(0x2a85520), A1194(0x18df520));
}

int FallbackCreatedCheck(unsigned armyIndex, unsigned ordersBefore) {
    (void)armyIndex;
    (void)ordersBefore;
    MilitaryView view;
    std::vector<ArmyTarget> armies;
    if (!g_fallbackExpectedArmy || g_fallbackExpectedProvinces.empty() || !MilitaryRead(view) || !ArmyTargets(view, armies)) return -1;
    for (const auto& army : armies) {
        if (army.id != g_fallbackExpectedArmy) continue;
        std::vector<OffensiveNode> rows;
        if (!OffensiveRead(view, army, rows)) return -1;
        std::vector<std::vector<unsigned>> newFallbackOrders;
        for (const auto& row : rows) {
            if (g_fallbackBeforeIds.count(row.id)) continue;
            if (row.kind != 2 || row.fallback != 1 || row.provinces.empty()) continue;
            newFallbackOrders.push_back(row.provinces);
        }
        return FallbackOrdersMatchRequested(newFallbackOrders, g_fallbackExpectedProvinces) ? 1 : 0;
    }
    return -1;
}

static uint64_t g_areaDefenseExpectedArmy = 0;
static unsigned g_areaDefenseExpectedMask = 0;
static std::set<unsigned> g_areaDefenseBeforeIds;
static std::vector<unsigned> g_areaDefenseExpectedStates;

int AreaDefenseCreateSubmit(unsigned armyIndex, unsigned settingsMask, const unsigned* states, unsigned count, unsigned* ordersBefore) {
    if (ordersBefore) *ordersBefore = 0;
    if (!armyIndex || !states || !count || count > 256) return 0;
    MilitaryView view;
    std::vector<ArmyTarget> armies;
    if (!NativeAdapter_TimeCanControl() || !MilitaryExtraBindingsReady() ||
        !MilitaryRead(view) || !ArmyTargets(view, armies) || armyIndex > armies.size()) {
        return 0;
    }
    const auto& army = armies[armyIndex - 1];
    std::vector<OffensiveNode> before;
    if (!OffensiveRead(view, army, before)) return 0;
    uintptr_t stateItems = 0;
    int maxState = 0;
    DWORD stateType = 0;
    if (!ResearchType(stateType, ".?AVCState@@") ||
        !Ptr((void*)(view.own.state + 0x2c8), stateItems) ||
        !Read((void*)(view.own.state + 0x2d4), &maxState, 4) || maxState < 2 || maxState > 32768) {
        return 0;
    }
    std::vector<unsigned> stateList;
    stateList.reserve(count);
    std::set<unsigned> seen;
    for (unsigned i = 0; i < count; ++i) {
        unsigned sid = states[i];
        uintptr_t stObj = 0;
        if (!sid || sid >= (unsigned)maxState || !seen.insert(sid).second ||
            !Ptr((void*)(stateItems + (size_t)sid * 8), stObj) || !ResearchObject(stObj, stateType)) {
            return 0;
        }
        stateList.push_back(sid);
    }
    // Default mask 0x06 = VP (0x02) | PORTS (0x04). Bits 0x02..0x100: VP,PORTS,AIRBASES,BORDERS,FORTS,COASTLINES,RAILWAYS,FACILITIES.
    unsigned mask = (settingsMask & 0x1feu) ? (settingsMask & 0x1feu) : 0x06u;
    ArmyOrgArray stateArr = { stateList.data(), (unsigned)stateList.size(), (unsigned)stateList.size(), 0 };
    void* mem = ArmyOrgAlloc(0x50);
    if (!mem) return 0;
    ((void* (__fastcall*)(void*, void*, const void*, const unsigned*))(g_base + A1194(0x18c6e10)))(mem, (void*)army.object, &stateArr, &mask);
    uint64_t storedArmy = 0;
    unsigned storedCount = 0, storedMask = 0;
    if (!ResearchObject((uintptr_t)mem, A1194(0x2a862a0)) ||
        !Read((BYTE*)mem + 0x28, &storedArmy, 8) || storedArmy != army.id ||
        !Read((BYTE*)mem + 0x3c, &storedCount, 4) || storedCount != stateList.size() ||
        !Read((BYTE*)mem + 0x48, &storedMask, 4) || storedMask != mask) {
        ConstructionRelease(mem);
        return 0;
    }
    g_areaDefenseExpectedArmy = army.id;
    g_areaDefenseExpectedMask = mask;
    g_areaDefenseBeforeIds.clear();
    for (const auto& n : before) g_areaDefenseBeforeIds.insert(n.id);
    g_areaDefenseExpectedStates = stateList;
    std::sort(g_areaDefenseExpectedStates.begin(), g_areaDefenseExpectedStates.end());
    if (ordersBefore) *ordersBefore = (unsigned)before.size();
    return ExerciseSubmit(mem, A1194(0x2a862a0), A1194(0x18de360));
}

int AreaDefenseCreatedCheck(unsigned armyIndex, unsigned ordersBefore) {
    (void)armyIndex;
    (void)ordersBefore;
    MilitaryView view;
    std::vector<ArmyTarget> armies;
    if (!g_areaDefenseExpectedArmy || !MilitaryRead(view) || !ArmyTargets(view, armies)) return -1;
    for (const auto& army : armies) {
        if (army.id != g_areaDefenseExpectedArmy) continue;
        std::vector<OffensiveNode> rows;
        if (!OffensiveRead(view, army, rows)) return -1;
        for (const auto& row : rows) {
            if (g_areaDefenseBeforeIds.count(row.id)) continue;
            if (row.kind != 5 || row.settingsMask != g_areaDefenseExpectedMask) continue;
            std::vector<unsigned> actual = row.targetStates;
            std::sort(actual.begin(), actual.end());
            if (actual == g_areaDefenseExpectedStates) return 1;
        }
        return 0;
    }
    return -1;
}

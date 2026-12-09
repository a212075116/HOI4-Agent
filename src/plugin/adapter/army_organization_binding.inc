// 1.19.4.2 army organization bindings: bulk create, half-split, promote, army groups, FM assignment.
struct ArmyOrgArray {
    const void* data;
    unsigned capacity;
    unsigned count;
    uintptr_t allocator;
};

struct ArmyGroupRow {
    uint64_t id = 0;
    uint64_t leaderRef = 0;
    uintptr_t object = 0;
    uintptr_t theater = 0;
    std::vector<uint64_t> armies;
    std::string name;
};

bool ArmyOrgCode(DWORD fn) {
    DWORD n = NativeFunctionBytes(fn, 16384);
    return n > 0 && TimeCode(fn, n);
}

bool ArmyOrgBindingsReady() {
    DWORD type = 0;
    return AgentVersionNew(g_sha.c_str()) &&
        ArmyAssignBindings() &&
        ArmyLeaderBindings() &&
        ResearchBindings() &&
        ArmyOrgCode(A1194(0x25a01dc)) &&
        ResearchType(type, ".?AVCOrderGroupCommand@@") && type == A1194(0x2a84560) &&
        ResearchFileSlot(type, 9) == A1194(0x18df050) && ResearchFileSlot(type, 10) == A1194(0x18d6560) &&
        ResearchType(type, ".?AVCPromoteUnitLeaderCommand@@") && type == A1194(0x2a2dda0) &&
        ResearchFileSlot(type, 9) == A1194(0x1400ca0) && ResearchFileSlot(type, 10) == A1194(0x13fd0f0) &&
        ResearchType(type, ".?AVCArmyGroupCommand@@") && type == A1194(0x2a846e0) &&
        ResearchFileSlot(type, 9) == A1194(0x18ddfe0) && ResearchFileSlot(type, 10) == A1194(0x18d2640) &&
        ResearchType(type, ".?AVCAssignToArmyGroupCommand@@") && type == A1194(0x2a847a0) &&
        ResearchFileSlot(type, 9) == A1194(0x18de2c0) && ResearchFileSlot(type, 10) == A1194(0x18d2e70) &&
        ResearchType(type, ".?AVCRemoveFromArmyGroupCommand@@") && type == A1194(0x2a84860) &&
        ResearchFileSlot(type, 9) == A1194(0x18e0380) && ResearchFileSlot(type, 10) == A1194(0x18db230) &&
        ResearchType(type, ".?AVCSetArmyLeaderCommand@@") && type == A1194(0x2a85e20) &&
        ResearchFileSlot(type, 9) == A1194(0x18e0540) && ResearchFileSlot(type, 10) == A1194(0x18db330) &&
        ArmyOrgCode(A1194(0x18c9110)) && ArmyOrgCode(A1194(0x13f7360)) &&
        ArmyOrgCode(A1194(0x18c6840)) && ArmyOrgCode(A1194(0x18c6ae0)) && ArmyOrgCode(A1194(0x18cb590)) && ArmyOrgCode(A1194(0x18cb980)) &&
        LoadedTable(A1194(0x29cee58)) && LoadedTable(A1194(0x29cedc0)) && LoadedTable(A1194(0x29f22b8));
}

void* ArmyOrgAlloc(size_t bytes) {
    return ((void* (__fastcall*)(size_t))(g_base + A1194(0x25a01dc)))(bytes);
}

bool ArmyParentGroupRead(uintptr_t armyObj, uint64_t& parentId) {
    parentId = 0;
    if (!armyObj || !AgentVersionNew(g_sha.c_str()) || !LoadedTable(A1194(0x29cee58))) return true;
    uintptr_t parent = 0;
    if (!Ptr((void*)(armyObj + 0x1b8), parent) || !parent) return true;
    if (!ResearchObject(parent, A1194(0x29cee58))) return false;
    return Read((void*)(parent + 8), &parentId, 8);
}

bool ArmyGroupsRead(const MilitaryView& view, std::vector<ArmyGroupRow>& out) {
    out.clear();
    if (!AgentVersionNew(g_sha.c_str()) || !LoadedTable(A1194(0x29cee58)) || !LoadedTable(A1194(0x29cedc0)) || !LoadedTable(A1194(0x29f22b8))) {
        return false;
    }
    uintptr_t theaters = 0;
    unsigned theaterCount = 0;
    if (!Ptr((void*)(view.own.owner + 0x168), theaters) || !Read((void*)(view.own.owner + 0x174), &theaterCount, 4) || theaterCount > 256) {
        return false;
    }
    std::set<uint64_t> seen;
    for (unsigned ti = 0; ti < theaterCount; ++ti) {
        uintptr_t theater = 0;
        unsigned theaterCountry = 0;
        if (!Ptr((void*)(theaters + ti * 8), theater) || !theater) continue;
        if (!ResearchObject(theater, A1194(0x29f22b8)) || !Read((void*)(theater + 0x48), &theaterCountry, 4) || theaterCountry != view.own.country) {
            continue;
        }
        uintptr_t groups = 0;
        unsigned groupCount = 0;
        if (!Ptr((void*)(theater + 0xb0), groups) || !Read((void*)(theater + 0xbc), &groupCount, 4) || groupCount > 1024) {
            return false;
        }
        for (unsigned gi = 0; gi < groupCount; ++gi) {
            uintptr_t grp = 0;
            unsigned char propagates = 0;
            ArmyGroupRow row;
            if (!Ptr((void*)(groups + gi * 8), grp) || !grp) continue;
            if (!ResearchObject(grp, A1194(0x29cee58)) || !Read((void*)(grp + 0x39), &propagates, 1) || !propagates) continue;
            if (!Read((void*)(grp + 8), &row.id, 8) || !row.id || !seen.insert(row.id).second) continue;
            row.object = grp;
            row.theater = theater;
            uintptr_t ldr = 0;
            if (Ptr((void*)(grp + 0x88), ldr) && ldr) {
                Read((void*)(ldr + 8), &row.leaderRef, 8);
            }
            OfficerReadNativeString(grp + 0x160, row.name);
            uintptr_t children = 0;
            unsigned childCount = 0;
            if (!Ptr((void*)(grp + 0x230), children) || !Read((void*)(grp + 0x23c), &childCount, 4) || childCount > 1024) {
                return false;
            }
            for (unsigned ci = 0; ci < childCount; ++ci) {
                uintptr_t child = 0;
                uint64_t cid = 0;
                if (Ptr((void*)(children + ci * 8), child) && child && Read((void*)(child + 8), &cid, 8) && cid) {
                    row.armies.push_back(cid);
                }
            }
            out.push_back(std::move(row));
        }
    }
    std::sort(out.begin(), out.end(), [](const ArmyGroupRow& a, const ArmyGroupRow& b) { return a.id < b.id; });
    return true;
}

bool ArmyGroupIdsRead(const MilitaryView& view, std::vector<uint64_t>& ids) {
    ids.clear();
    if (!ArmyOrgBindingsReady()) return false;
    std::vector<ArmyGroupRow> groups;
    if (!ArmyGroupsRead(view, groups)) return false;
    for (const auto& g : groups) ids.push_back(g.id);
    return true;
}

unsigned ArmyUnassignedCountRead(const MilitaryView& view) {
    unsigned unassigned = 0;
    for (const auto& u : view.units) {
        uintptr_t unit = MilitaryUnitAddress(view, u.id);
        uintptr_t grp = 0;
        if (unit && Ptr((void*)(unit + 0xc0), grp) && !grp) ++unassigned;
    }
    return unassigned;
}

void ArmyParentGroupJson(FILE* file, uintptr_t armyObject, const std::vector<uint64_t>& groupIds) {
    uint64_t parentId = 0;
    ArmyParentGroupRead(armyObject, parentId);
    unsigned parentIdx = 0;
    if (parentId) {
        for (size_t i = 0; i < groupIds.size(); ++i) {
            if (groupIds[i] == parentId) { parentIdx = (unsigned)i + 1; break; }
        }
    }
    fprintf(file, ",\"parent_army_group_ref\":\"%016llx\",\"parent_army_group_index\":%u",
            (unsigned long long)parentId, parentIdx);
}

bool LeaderRecruitBindingsReady() {
    DWORD type = 0;
    return ArmyOrgBindingsReady() &&
        ResearchType(type, ".?AVCCreateUnitLeaderCommand@@") && type == A1194(0x2a12748) &&
        ResearchFileSlot(type, 9) == A1194(0x11ee9d0) && ResearchFileSlot(type, 10) == A1194(0x11e00f0) &&
        TimeCode(A1194(0x11cdf70), 48) && ArmyOrgCode(A1194(0x725220)) && ArmyOrgCode(A1194(0x739550));
}

bool LeaderRecruitCountRead(const MilitaryView& view, unsigned leaderType, unsigned& countOut) {
    countOut = 0;
    if (leaderType < 1 || leaderType > 2) return false;
    uintptr_t manager = 0, owner = 0, items = 0;
    unsigned cap = 0, count = 0;
    unsigned baseOff = (leaderType == 1) ? 0x70u : 0x88u;
    if (!Ptr((void*)(view.own.owner + 0xff0), manager) ||
        !ResearchObject(manager, A1194(0x2a06b48)) ||
        !Ptr((void*)(manager + 8), owner) || owner != view.own.owner ||
        !Ptr((void*)(manager + baseOff), items) ||
        !Read((void*)(manager + baseOff + 8), &cap, 4) ||
        !Read((void*)(manager + baseOff + 12), &count, 4) ||
        count > 4096 || cap > 4096 || count > cap || (count && !items)) {
        return false;
    }
    countOut = count;
    return true;
}

void LeaderRecruitInfoRead(const MilitaryView& view, long long cpRaw, bool& canGen, long long& genCostRaw, bool& canAdm, long long& admCostRaw) {
    canGen = false; genCostRaw = 0; canAdm = false; admCostRaw = 0;
    if (!LeaderRecruitBindingsReady()) return;
    long long tmp = 0;
    if (((long long* (__fastcall*)(void*, long long*, int))(g_base + A1194(0x739550)))((void*)view.own.owner, &tmp, 1) == &tmp && tmp >= 0 && tmp <= 1000000000ll) {
        genCostRaw = tmp;
    }
    tmp = 0;
    if (((long long* (__fastcall*)(void*, long long*, int))(g_base + A1194(0x739550)))((void*)view.own.owner, &tmp, 2) == &tmp && tmp >= 0 && tmp <= 1000000000ll) {
        admCostRaw = tmp;
    }
    canGen = ((unsigned char (__fastcall*)(void*, int))(g_base + A1194(0x725220)))((void*)view.own.owner, 1) != 0 && cpRaw >= genCostRaw;
    canAdm = ((unsigned char (__fastcall*)(void*, int))(g_base + A1194(0x725220)))((void*)view.own.owner, 2) != 0 && cpRaw >= admCostRaw;
}

void ArmyGroupsJson(FILE* file, const MilitaryView& view, const std::vector<ArmyTarget>& armies) {
    if (!AgentVersionNew(g_sha.c_str())) return;
    long long cpRaw = 0;
    Read((void*)(view.own.owner + 0x1f0), &cpRaw, 8);
    unsigned unassigned = ArmyUnassignedCountRead(view);
    std::vector<ArmyGroupRow> groups;
    bool groupsOk = ArmyOrgBindingsReady() && ArmyGroupsRead(view, groups);
    std::vector<ArmyLeaderRow> leaders;
    bool leadersOk = ArmyLeaderBindings() && ArmyLeaderRoster(view, leaders);

    fprintf(file, ",\"command_power_raw\":%lld,\"command_power\":%.2f,\"unassigned_unit_count\":%u",
            cpRaw, (double)cpRaw / 100000.0, unassigned);
    fprintf(file, ",\"army_groups\":{\"available\":%s,\"targets\":[", groupsOk ? "true" : "false");
    for (size_t i = 0; i < groups.size() && groupsOk; ++i) {
        const auto& g = groups[i];
        fprintf(file, "%s{\"index\":%u,\"id\":\"%016llx\",\"name\":", i ? "," : "", (unsigned)i + 1, (unsigned long long)g.id);
        ResearchJsonString(file, g.name);
        fprintf(file, ",\"leader_ref\":\"%016llx\",\"army_count\":%u,\"army_ids\":[",
                (unsigned long long)g.leaderRef, (unsigned)g.armies.size());
        for (size_t j = 0; j < g.armies.size(); ++j) {
            fprintf(file, "%s\"%016llx\"", j ? "," : "", (unsigned long long)g.armies[j]);
        }
        fprintf(file, "],\"army_indices\":[");
        bool firstIdx = true;
        for (uint64_t aid : g.armies) {
            for (size_t ai = 0; ai < armies.size(); ++ai) {
                if (armies[ai].id == aid) {
                    fprintf(file, "%s%u", firstIdx ? "" : ",", (unsigned)ai + 1);
                    firstIdx = false;
                    break;
                }
            }
        }
        fprintf(file, "]}");
    }
    fprintf(file, "]}");
    bool canRecruitGen = false, canRecruitAdm = false;
    long long genCostRaw = 0, admCostRaw = 0;
    LeaderRecruitInfoRead(view, cpRaw, canRecruitGen, genCostRaw, canRecruitAdm, admCostRaw);
    fprintf(file, ",\"commanders\":{\"available\":%s,\"can_recruit_general\":%s,\"recruit_general_cp_cost_raw\":%lld,\"recruit_general_cp_cost\":%.2f,\"can_recruit_admiral\":%s,\"recruit_admiral_cp_cost_raw\":%lld,\"recruit_admiral_cp_cost\":%.2f,\"targets\":[",
            leadersOk ? "true" : "false",
            canRecruitGen ? "true" : "false", genCostRaw, (double)genCostRaw / 100000.0,
            canRecruitAdm ? "true" : "false", admCostRaw, (double)admCostRaw / 100000.0);
    for (size_t i = 0; i < leaders.size() && leadersOk; ++i) {
        ArmyLeaderRow row = leaders[i];
        std::string nm;
        if (ArmyLeaderText(row.object + 0x40, nm) && !nm.empty()) row.name = nm;
        else if (ArmyLeaderText(row.object + 0x20, nm) && !nm.empty()) row.name = nm;
        fprintf(file, "%s{\"index\":%u,\"leader\":", i ? "," : "", (unsigned)i + 1);
        ArmyLeaderRowJson(file, row);
        LeaderLearnableTraitsJson(file, view, row);
        LeaderAbilitiesJson(file, view, row);
        fputc('}', file);
    }
    fprintf(file, "]}");
}

bool ArmyGroupsSignature(const MilitaryView& view, uint64_t& hash) {
    if (!AgentVersionNew(g_sha.c_str())) return true;
    long long cpRaw = 0;
    Read((void*)(view.own.owner + 0x1f0), &cpRaw, 8);
    OfficerFnvAdd(hash, (uint64_t)cpRaw);
    OfficerFnvAdd(hash, ArmyUnassignedCountRead(view));
    std::vector<ArmyTarget> armies;
    if (ArmyTargets(view, armies)) {
        for (const auto& a : armies) {
            uint64_t parentId = 0;
            ArmyParentGroupRead(a.object, parentId);
            OfficerFnvAdd(hash, parentId);
        }
    }
    std::vector<ArmyGroupRow> groups;
    if (ArmyGroupsRead(view, groups)) {
        OfficerFnvAdd(hash, groups.size());
        for (const auto& g : groups) {
            OfficerFnvAdd(hash, g.id);
            OfficerFnvAdd(hash, g.leaderRef);
            OfficerFnvAddStr(hash, g.name);
            OfficerFnvAdd(hash, g.armies.size());
            for (uint64_t aid : g.armies) OfficerFnvAdd(hash, aid);
        }
    }
    bool canRecruitGen = false, canRecruitAdm = false;
    long long genCostRaw = 0, admCostRaw = 0;
    LeaderRecruitInfoRead(view, cpRaw, canRecruitGen, genCostRaw, canRecruitAdm, admCostRaw);
    OfficerFnvAdd(hash, (canRecruitGen ? 1ull : 0ull) | (canRecruitAdm ? 2ull : 0ull));
    OfficerFnvAdd(hash, (uint64_t)genCostRaw);
    OfficerFnvAdd(hash, (uint64_t)admCostRaw);
    unsigned admCount = 0;
    if (LeaderRecruitCountRead(view, 2, admCount)) OfficerFnvAdd(hash, admCount);
    return true;
}

bool ArmyCreateNewOrderGroup(const std::vector<uint64_t>& unitTokens, uintptr_t theater) {
    if (unitTokens.empty() || !theater) return false;
    void* cmd = ArmyOrgAlloc(0x60);
    if (!cmd) return false;
    ArmyOrgArray arr = { unitTokens.data(), (unsigned)unitTokens.size(), (unsigned)unitTokens.size(), 0 };
    ((void* (__fastcall*)(void*, void*, void*, void*))(g_base + A1194(0x18c9110)))(cmd, &arr, (void*)theater, nullptr);
    return OfficerCommandQueueSubmit(cmd, A1194(0x2a84560));
}

int ArmyCreateAllSubmit(unsigned* armiesBefore) {
    MilitaryView view;
    std::vector<ArmyTarget> armies;
    if (!ArmyOrgBindingsReady() || !NativeAdapter_TimeCanControl() || !MilitaryRead(view) || !ArmyTargets(view, armies)) return 0;
    uintptr_t targetTheater = 0;
    std::vector<uint64_t> tokens;
    for (const auto& u : view.units) {
        uintptr_t unit = MilitaryUnitAddress(view, u.id);
        uintptr_t grp = 0, theater = 0;
        if (!unit || !Ptr((void*)(unit + 0xc0), grp) || grp) continue;
        if (!Ptr((void*)(unit + 0x2a0), theater) || !ResearchObject(theater, A1194(0x29f22b8))) continue;
        if (!targetTheater) targetTheater = theater;
        if (theater != targetTheater) continue;
        tokens.push_back(u.id);
    }
    if (tokens.empty()) return 0;
    if (armiesBefore) *armiesBefore = (unsigned)armies.size();
    return ArmyCreateNewOrderGroup(tokens, targetTheater) ? 1 : 0;
}

int ArmyCreatedAllCheck(unsigned armiesBefore) {
    MilitaryView view;
    std::vector<ArmyTarget> armies;
    if (!MilitaryRead(view) || !ArmyTargets(view, armies)) return -1;
    return armies.size() > armiesBefore ? 1 : 0;
}

bool ArmyTheaterRead(uintptr_t armyObj, uintptr_t& theater) {
    theater = 0;
    return armyObj && Ptr((void*)(armyObj + 0x40), theater) && ResearchObject(theater, A1194(0x29f22b8));
}

int ArmySplitHalfSubmit(unsigned armyIndex, unsigned* armiesBefore, unsigned* sizeBefore) {
    MilitaryView view;
    std::vector<ArmyTarget> armies;
    if (!ArmyOrgBindingsReady() || !NativeAdapter_TimeCanControl() || !MilitaryRead(view) || !ArmyTargets(view, armies)) return 0;
    if (!armyIndex || armyIndex > armies.size()) return 0;
    const auto& army = armies[armyIndex - 1];
    if (!army.flat || army.units.size() < 2) return 0;
    uintptr_t theater = 0;
    if (!ArmyTheaterRead(army.object, theater)) return 0;
    size_t takeCount = army.units.size() / 2;
    size_t startIdx = army.units.size() - takeCount;
    std::vector<uint64_t> tokens;
    tokens.reserve(takeCount);
    for (size_t i = startIdx; i < army.units.size(); ++i) {
        uintptr_t unit = MilitaryUnitAddress(view, army.units[i]);
        uintptr_t ut = 0;
        if (!unit || !Ptr((void*)(unit + 0x2a0), ut) || ut != theater) return 0;
        tokens.push_back(army.units[i]);
    }
    if (armiesBefore) *armiesBefore = (unsigned)armies.size();
    if (sizeBefore) *sizeBefore = (unsigned)army.units.size();
    return ArmyCreateNewOrderGroup(tokens, theater) ? 1 : 0;
}

int ArmySplitCompletedCheck(unsigned armiesBefore) {
    MilitaryView view;
    std::vector<ArmyTarget> armies;
    if (!MilitaryRead(view) || !ArmyTargets(view, armies)) return -1;
    return armies.size() > armiesBefore ? 1 : 0;
}

int LeaderPromoteSubmit(unsigned leaderIndex) {
    MilitaryView view;
    std::vector<ArmyLeaderRow> leaders;
    if (!ArmyOrgBindingsReady() || !NativeAdapter_TimeCanControl() || !MilitaryRead(view) || !ArmyLeaderRoster(view, leaders)) return 0;
    if (!leaderIndex || leaderIndex > leaders.size()) return 0;
    const auto& row = leaders[leaderIndex - 1];
    if (row.rank != 1) return 0;
    void* cmd = ArmyOrgAlloc(0x30);
    if (!cmd) return 0;
    ((void* (__fastcall*)(void*, void*))(g_base + A1194(0x13f7360)))(cmd, (void*)row.object);
    return OfficerCommandQueueSubmit(cmd, A1194(0x2a2dda0)) ? 1 : 0;
}

int LeaderPromotedCheck(unsigned leaderIndex) {
    MilitaryView view;
    std::vector<ArmyLeaderRow> leaders;
    if (!MilitaryRead(view) || !ArmyLeaderRoster(view, leaders)) return -1;
    if (!leaderIndex || leaderIndex > leaders.size()) return -1;
    return leaders[leaderIndex - 1].rank == 0 ? 1 : 0;
}

int ArmyGroupCreateSubmit(unsigned armyIndex, unsigned* groupsBefore) {
    MilitaryView view;
    std::vector<ArmyTarget> armies;
    std::vector<ArmyGroupRow> groups;
    if (!ArmyOrgBindingsReady() || !NativeAdapter_TimeCanControl() || !MilitaryRead(view) || !ArmyTargets(view, armies) || !ArmyGroupsRead(view, groups)) return 0;
    if (!armyIndex || armyIndex > armies.size()) return 0;
    const auto& army = armies[armyIndex - 1];
    uint64_t existingParent = 0;
    uintptr_t theater = 0;
    if (!army.flat || !ArmyParentGroupRead(army.object, existingParent) || existingParent) return 0;
    if (!ArmyTheaterRead(army.object, theater)) return 0;
    if (groupsBefore) *groupsBefore = (unsigned)groups.size();
    const void* armyPtr = (const void*)army.object;
    ArmyOrgArray arr = { &armyPtr, 1, 1, 0 };
    void* cmd = ArmyOrgAlloc(0x80);
    if (!cmd) return 0;
    ((void* (__fastcall*)(void*, void*, void*))(g_base + A1194(0x18c6840)))(cmd, &arr, (void*)theater);
    return OfficerCommandQueueSubmit(cmd, A1194(0x2a846e0)) ? 1 : 0;
}

int ArmyGroupCreatedCheck(unsigned groupsBefore) {
    MilitaryView view;
    std::vector<ArmyGroupRow> groups;
    if (!MilitaryRead(view) || !ArmyGroupsRead(view, groups)) return -1;
    return groups.size() > groupsBefore ? 1 : 0;
}

int ArmyGroupAssignSubmit(unsigned armyIndex, unsigned groupIndex) {
    MilitaryView view;
    std::vector<ArmyTarget> armies;
    std::vector<ArmyGroupRow> groups;
    if (!ArmyOrgBindingsReady() || !NativeAdapter_TimeCanControl() || !MilitaryRead(view) || !ArmyTargets(view, armies) || !ArmyGroupsRead(view, groups)) return 0;
    if (!armyIndex || armyIndex > armies.size() || groupIndex > groups.size()) return 0;
    const auto& army = armies[armyIndex - 1];
    uint64_t existingParent = 0;
    if (!army.flat || !ArmyParentGroupRead(army.object, existingParent)) return 0;
    const void* armyPtr = (const void*)army.object;
    ArmyOrgArray arr = { &armyPtr, 1, 1, 0 };
    if (groupIndex == 0) {
        if (!existingParent) return 0;
        void* cmd = ArmyOrgAlloc(0x40);
        if (!cmd) return 0;
        ((void* (__fastcall*)(void*, void*))(g_base + A1194(0x18cb590)))(cmd, &arr);
        return OfficerCommandQueueSubmit(cmd, A1194(0x2a84860)) ? 1 : 0;
    }
    const auto& grp = groups[groupIndex - 1];
    if (existingParent == grp.id) return 0;
    void* cmd = ArmyOrgAlloc(0x50);
    if (!cmd) return 0;
    ((void* (__fastcall*)(void*, void*, void*, int))(g_base + A1194(0x18c6ae0)))(cmd, &arr, (void*)grp.object, -1);
    return OfficerCommandQueueSubmit(cmd, A1194(0x2a847a0)) ? 1 : 0;
}

int ArmyGroupAssignedCheck(unsigned armyIndex, unsigned groupIndex) {
    MilitaryView view;
    std::vector<ArmyTarget> armies;
    std::vector<ArmyGroupRow> groups;
    if (!MilitaryRead(view) || !ArmyTargets(view, armies) || !ArmyGroupsRead(view, groups)) return -1;
    if (!armyIndex || armyIndex > armies.size() || groupIndex > groups.size()) return -1;
    uint64_t parentId = 0;
    if (!ArmyParentGroupRead(armies[armyIndex - 1].object, parentId)) return -1;
    if (groupIndex == 0) return parentId == 0 ? 1 : 0;
    return parentId == groups[groupIndex - 1].id ? 1 : 0;
}

int ArmyGroupLeaderAssignSubmit(unsigned groupIndex, unsigned leaderIndex) {
    MilitaryView view;
    std::vector<ArmyGroupRow> groups;
    std::vector<ArmyLeaderRow> leaders;
    if (!ArmyOrgBindingsReady() || !NativeAdapter_TimeCanControl() || !MilitaryRead(view) || !ArmyGroupsRead(view, groups) || !ArmyLeaderRoster(view, leaders)) return 0;
    if (!groupIndex || groupIndex > groups.size() || leaderIndex > leaders.size()) return 0;
    const auto& grp = groups[groupIndex - 1];
    void* leaderObj = nullptr;
    if (leaderIndex == 0) {
        if (!grp.leaderRef) return 0;
    } else {
        const auto& ldr = leaders[leaderIndex - 1];
        if (ldr.rank != 0 || grp.leaderRef == ldr.id) return 0;
        leaderObj = (void*)ldr.object;
    }
    void* cmd = ArmyOrgAlloc(0x40);
    if (!cmd) return 0;
    ((void* (__fastcall*)(void*, void*, void*, unsigned char))(g_base + A1194(0x18cb980)))(cmd, leaderObj, (void*)grp.object, 0);
    return OfficerCommandQueueSubmit(cmd, A1194(0x2a85e20)) ? 1 : 0;
}

int ArmyGroupLeaderAssignedCheck(unsigned groupIndex, unsigned leaderIndex) {
    MilitaryView view;
    std::vector<ArmyGroupRow> groups;
    std::vector<ArmyLeaderRow> leaders;
    if (!MilitaryRead(view) || !ArmyGroupsRead(view, groups) || !ArmyLeaderRoster(view, leaders)) return -1;
    if (!groupIndex || groupIndex > groups.size() || leaderIndex > leaders.size()) return -1;
    uint64_t expectedId = leaderIndex ? leaders[leaderIndex - 1].id : 0;
    return groups[groupIndex - 1].leaderRef == expectedId ? 1 : 0;
}

int LeaderRecruitSubmit(unsigned leaderType, unsigned* countBefore) {
    if (leaderType < 1 || leaderType > 2) return 0;
    MilitaryView view;
    unsigned before = 0;
    if (!LeaderRecruitBindingsReady() || !NativeAdapter_TimeCanControl() || !MilitaryRead(view) ||
        !LeaderRecruitCountRead(view, leaderType, before)) {
        return 0;
    }
    if (!((unsigned char (__fastcall*)(void*, int))(g_base + A1194(0x725220)))((void*)view.own.owner, (int)leaderType)) {
        return 0;
    }
    unsigned country = view.own.country;
    void* cmd = ArmyOrgAlloc(0x30);
    if (!cmd) return 0;
    ((void* (__fastcall*)(void*, const unsigned*, int))(g_base + A1194(0x11cdf70)))(cmd, &country, (int)leaderType);
    if (!OfficerCommandQueueSubmit(cmd, A1194(0x2a12748))) return 0;
    if (countBefore) *countBefore = before;
    return 1;
}

int LeaderRecruitedCheck(unsigned leaderType, unsigned countBefore) {
    if (leaderType < 1 || leaderType > 2) return -1;
    MilitaryView view;
    unsigned after = 0;
    if (!MilitaryRead(view) || !LeaderRecruitCountRead(view, leaderType, after)) return -1;
    return after > countBefore ? 1 : 0;
}

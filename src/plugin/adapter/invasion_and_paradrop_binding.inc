// HOI4 1.20.1.0 native Naval Invasion (opcode 121) & Paradrop (opcode 122) bindings,
// plus order readiness/preparation readout and country invasion capacities.
// Strictly gated on exact 1.20.1.0 build SHA256; unknown builds fail closed.

static const unsigned kAllCombatAirMissionsMask = 0x3f7ffu; // All 18 EAirMission bits except 0x800 (training)

static bool InvasionParadrop1201Ready() {
    if (!AgentVersion120x(g_sha.c_str()) || !OffensiveBindings() || !FrontlineBindings()) return false;
    DWORD vt = 0;
    if (!ResearchType(vt, ".?AVCOrderSetInvasionSourceCommand@@") || vt != A1201(0x2a8ad40u)) return false;
    if (!ResearchType(vt, ".?AVCAddNavalInvasionTargetCommand@@") || vt != A1201(0x2a8aec0u)) return false;
    if (!ResearchType(vt, ".?AVCOrderSetParadropSourceCommand@@") || vt != A1201(0x2a8b1c0u)) return false;
    if (!ResearchType(vt, ".?AVCOrderSetParadropTargetCommand@@") || vt != A1201(0x2a8b280u)) return false;
    if (!ResearchType(vt, ".?AVCOrderInstance@@") || vt != A1201(0x2a07488u)) return false;
    const DWORD funcs[] = {
        A1201(kRva1201_InvCreateSourceCmdCtor), A1201(0x18e2eb0u), A1201(0x18de020u),
        A1201(kRva1201_InvAddTargetCmdCtor), A1201(0x18e1620u), A1201(0x18d5c90u),
        A1201(kRva1201_ParaCreateSourceCmdCtor), A1201(0x18e3100u), A1201(0x18de2d0u),
        A1201(kRva1201_ParaAddTargetCmdCtor), A1201(0x18e3390u), A1201(0x18de5b0u),
        A1201(kRva1201_InvOrderRequiredHours), A1201(kRva1201_InvOrderIsReady), A1201(kRva1201_InvOrderHasHarbor),
        A1201(kRva1201_InvCountryNavalDivCap), A1201(kRva1201_InvCountryNavalPlanCap), A1201(kRva1201_InvCountryNavalTotalCap), A1201(kRva1201_InvCountryNavalCapReached),
        A1201(kRva1201_InvCountryAirPlanCap), A1201(kRva1201_InvCountryAirCapReached), A1201(kRva1201_InvProvinceHasNavalBase), A1201(kRva1201_ModifierGetFixed), A1201(kRva1201_InvStateIsImpassable), A1201(kRva1201_OperatorNew)
    };
    for (DWORD fn : funcs) {
        if (!TimeCode(fn, 12)) return false;
    }
    return true;
}

static bool InvReadCapacitiesPod(uintptr_t countryObj, int* navPlanCap, int* navDivCap, int* navTotCap, int* navReached,
                                 int* airPlanCap, int* airDivCap, int* airReached) {
    *navPlanCap = *navDivCap = *navTotCap = *navReached = 0;
    *airPlanCap = *airDivCap = *airReached = 0;
    __try {
        *navDivCap = ((int(__fastcall*)(void*))(g_base + A1201(kRva1201_InvCountryNavalDivCap)))((void*)countryObj);
        *navPlanCap = ((int(__fastcall*)(void*))(g_base + A1201(kRva1201_InvCountryNavalPlanCap)))((void*)countryObj);
        *navTotCap = ((int(__fastcall*)(void*))(g_base + A1201(kRva1201_InvCountryNavalTotalCap)))((void*)countryObj);
        *navReached = ((unsigned char(__fastcall*)(void*))(g_base + A1201(kRva1201_InvCountryNavalCapReached)))((void*)countryObj) ? 1 : 0;
        *airPlanCap = ((int(__fastcall*)(void*))(g_base + A1201(kRva1201_InvCountryAirPlanCap)))((void*)countryObj);
        *airReached = ((unsigned char(__fastcall*)(void*))(g_base + A1201(kRva1201_InvCountryAirCapReached)))((void*)countryObj) ? 1 : 0;
        int baseAirDiv = 0;
        Read(g_base + A1201(kRva1201_InvGlobalBaseAirDivCap), &baseAirDiv, 4);
        int64_t modAirDiv = 0;
        ((void*(__fastcall*)(void*, int64_t*, int))(g_base + A1201(kRva1201_ModifierGetFixed)))((void*)(countryObj + 0x5b8u), &modAirDiv, 0x186);
        *airDivCap = baseAirDiv + (int)(modAirDiv / 100000);
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

static bool InvReadOrderMetaPod(uintptr_t orderObj, int* reqHours, int* isReady, int* hasHarbor) {
    *reqHours = 0; *isReady = 0; *hasHarbor = 0;
    __try {
        *reqHours = ((int(__fastcall*)(void*))(g_base + A1201(kRva1201_InvOrderRequiredHours)))((void*)orderObj);
        *isReady = ((unsigned char(__fastcall*)(void*, void*))(g_base + A1201(kRva1201_InvOrderIsReady)))((void*)orderObj, nullptr) ? 1 : 0;
        *hasHarbor = ((unsigned char(__fastcall*)(void*))(g_base + A1201(kRva1201_InvOrderHasHarbor)))((void*)orderObj) ? 1 : 0;
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

static bool InvProvHasNavalBasePod(uintptr_t provObj) {
    if (!provObj) return false;
    __try {
        return ((unsigned char(__fastcall*)(void*))(g_base + A1201(kRva1201_InvProvinceHasNavalBase)))((void*)provObj) != 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

static bool InvStateImpassablePod(uintptr_t stateObj) {
    if (!stateObj) return true;
    __try {
        return ((unsigned char(__fastcall*)(void*))(g_base + A1201(kRva1201_InvStateIsImpassable)))((void*)stateObj) != 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return true;
    }
}

static bool InvUnitIsParatrooper(uintptr_t unitObj) {
    uintptr_t tmpl = 0;
    unsigned char flag = 0;
    if (!unitObj || !Ptr((void*)(unitObj + 0x138u), tmpl) || !tmpl) return false;
    return Read((void*)(tmpl + EQ_OFF(0x5b5u)), &flag, 1) && flag != 0;
}

static void InvasionCapacitiesJson(FILE* file, const MilitaryView& view) {
    if (!InvasionParadrop1201Ready() || !view.own.owner) return;
    int npc = 0, ndc = 0, ntc = 0, nr = 0, apc = 0, adc = 0, ar = 0;
    if (!InvReadCapacitiesPod(view.own.owner, &npc, &ndc, &ntc, &nr, &apc, &adc, &ar)) return;
    fprintf(file,
            ",\"invasion_capacities\":{\"available\":true,\"naval_plan_cap\":%d,\"naval_division_cap\":%d,"
            "\"naval_total_cap\":%d,\"naval_plan_cap_reached\":%s,\"air_plan_cap\":%d,\"air_division_cap\":%d,"
            "\"air_plan_cap_reached\":%s}",
            npc, ndc, ntc, nr ? "true" : "false", apc, adc, ar ? "true" : "false");
}

static void OrderInvasionParadropExtraJson(FILE* f, uintptr_t orderObj, unsigned kind) {
    if (!InvasionParadrop1201Ready() || !orderObj || (kind != 3 && kind != 4)) return;
    unsigned originProv = 0;
    int64_t prepRaw = 0;
    unsigned char supOk = 0;
    int32_t convoys = 0;
    Read((void*)(orderObj + 0xb8u), &originProv, 4);
    Read((void*)(orderObj + 0xd8u), &prepRaw, 8);
    Read((void*)(orderObj + 0x11au), &supOk, 1);
    Read((void*)(orderObj + 0x10u), &convoys, 4);
    int reqHours = 0, isReady = 0, hasHarbor = 0;
    InvReadOrderMetaPod(orderObj, &reqHours, &isReady, &hasHarbor);
    double prepHours = (double)prepRaw / 100000.0;
    double prepPct = reqHours > 0 ? (std::min)(100.0, (prepHours * 100.0) / (double)reqHours) : 100.0;
    fprintf(f,
            ",\"origin_province\":%u,\"prep_hours\":%.1f,\"required_prep_hours\":%d,\"prep_pct\":%.1f,"
            "\"transfer_supremacy_ok\":%s,\"ready\":%s",
            originProv, prepHours, reqHours, prepPct, supOk ? "true" : "false", isReady ? "true" : "false");
    if (kind == 3) {
        fprintf(f, ",\"allocated_convoys\":%d,\"has_floating_harbor\":%s,\"sea_zones\":[",
                convoys, hasHarbor ? "true" : "false");
        uintptr_t szData = 0; unsigned szCap = 0, szCnt = 0;
        if (Ptr((void*)(orderObj + 0xc0u), szData) && Read((void*)(orderObj + 0xc8u), &szCap, 4) &&
            Read((void*)(orderObj + 0xccu), &szCnt, 4) && szCnt <= 64 && szCap >= szCnt && (!szCnt || szData)) {
            for (unsigned i = 0; i < szCnt; ++i) {
                unsigned szId = 0;
                if (Read((void*)(szData + (size_t)i * 4), &szId, 4)) fprintf(f, "%s%u", i ? "," : "", szId);
            }
        }
        fprintf(f, "]");
    }
}

// ============================================================================
// Native Command Submitters (POD SEH-isolated)
// ============================================================================
static int InvSubmitSourceCmdPod(uintptr_t groupObj, unsigned originProv, unsigned char floatingHarbor,
                                 uintptr_t* unitPtrs, unsigned unitCount) {
    __try {
        void* mem = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x60u);
        if (!mem) return 0;
        FrontNativeArray arr = { unitPtrs, unitCount, unitCount, 0 };
        typedef void* (__fastcall* CtorFn)(void*, void*, unsigned, unsigned char, const void*, unsigned, unsigned);
        void* cmd = ((CtorFn)(g_base + A1201(kRva1201_InvCreateSourceCmdCtor)))(
            mem, (void*)groupObj, originProv, floatingHarbor, unitCount ? &arr : nullptr, 0u, 0u);
        if (!cmd || !ResearchObject((uintptr_t)cmd, A1201(0x2a8ad40u))) return 0;
        return ExerciseSubmit(cmd, A1201(0x2a8ad40u), A1201(0x18e2eb0u));
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static int InvSubmitAddTargetCmdPod(uintptr_t groupObj, unsigned orderId, unsigned targetProv) {
    __try {
        void* mem = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x38u);
        if (!mem) return 0;
        typedef void* (__fastcall* CtorFn)(void*, void*, unsigned, unsigned);
        void* cmd = ((CtorFn)(g_base + A1201(kRva1201_InvAddTargetCmdCtor)))(mem, (void*)groupObj, orderId, targetProv);
        if (!cmd || !ResearchObject((uintptr_t)cmd, A1201(0x2a8aec0u))) return 0;
        return ExerciseSubmit(cmd, A1201(0x2a8aec0u), A1201(0x18e1620u));
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static int ParaSubmitSourceCmdPod(uintptr_t groupObj, unsigned originProv, uintptr_t* unitPtrs, unsigned unitCount) {
    __try {
        void* mem = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x50u);
        if (!mem) return 0;
        FrontNativeArray arr = { unitPtrs, unitCount, unitCount, 0 };
        typedef void* (__fastcall* CtorFn)(void*, void*, unsigned, unsigned, const void*);
        void* cmd = ((CtorFn)(g_base + A1201(kRva1201_ParaCreateSourceCmdCtor)))(
            mem, (void*)groupObj, originProv, 0u, unitCount ? &arr : nullptr);
        if (!cmd || !ResearchObject((uintptr_t)cmd, A1201(0x2a8b1c0u))) return 0;
        return ExerciseSubmit(cmd, A1201(0x2a8b1c0u), A1201(0x18e3100u));
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static int ParaSubmitTargetCmdPod(uintptr_t groupObj, unsigned orderId, unsigned targetProv) {
    __try {
        void* mem = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x38u);
        if (!mem) return 0;
        typedef void* (__fastcall* CtorFn)(void*, void*, unsigned, unsigned);
        void* cmd = ((CtorFn)(g_base + A1201(kRva1201_ParaAddTargetCmdCtor)))(mem, (void*)groupObj, orderId, targetProv);
        if (!cmd || !ResearchObject((uintptr_t)cmd, A1201(0x2a8b280u))) return 0;
        return ExerciseSubmit(cmd, A1201(0x2a8b280u), A1201(0x18e3390u));
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static void InvCleanupOrphanOrder(const ArmyTarget& army, unsigned orderId) {
    if (!orderId) return;
    void* del = DeleteOrderCommand(army, orderId);
    if (del) ExerciseSubmit(del, ExerciseRva(0x2a0b138, 0x2a84c20), ExerciseRva(0x184dc90, 0x18def50));
}

// ============================================================================
// 2-Phase Naval Invasion State Machine (opcode 121)
// ============================================================================
struct PendingInvasionOp {
    int kind = 0; // 3 = naval invasion, 4 = paradrop
    int phase = 0; // 1 = waiting for new orderId, 2 = adding targets
    uint64_t armyId = 0;
    unsigned originProv = 0;
    unsigned createdOrderId = 0;
    size_t targetCursor = 0;
    std::set<unsigned> beforeIds;
    std::vector<unsigned> targets;
};
static PendingInvasionOp g_pendingInv;

static bool InvParseSpecFile(const char* specPath, std::vector<unsigned>& targetsOut,
                             std::vector<uint64_t>& unitsOut, unsigned char& floatingHarborOut) {
    targetsOut.clear(); unitsOut.clear(); floatingHarborOut = 0;
    FILE* sf = nullptr;
    if (!specPath || fopen_s(&sf, specPath, "rb") || !sf) return false;
    std::string content;
    char buf[512]; size_t nr = 0;
    while ((nr = fread(buf, 1, sizeof(buf), sf)) > 0) {
        content.append(buf, nr);
        if (content.size() > 8192) { fclose(sf); DeleteFileA(specPath); return false; }
    }
    fclose(sf);
    DeleteFileA(specPath);
    size_t pos = 0;
    while (pos < content.size()) {
        size_t eol = content.find('\n', pos);
        if (eol == std::string::npos) eol = content.size();
        std::string line = content.substr(pos, eol - pos);
        pos = eol + 1;
        while (!line.empty() && (line.back() == '\r' || line.back() == ' ' || line.back() == '\t')) line.pop_back();
        size_t eq = line.find('=');
        if (eq == std::string::npos) continue;
        std::string k = line.substr(0, eq), v = line.substr(eq + 1);
        if (k == "target" && targetsOut.size() < 16) {
            unsigned pv = (unsigned)strtoul(v.c_str(), nullptr, 10);
            if (pv > 0 && pv <= 100000 && std::find(targetsOut.begin(), targetsOut.end(), pv) == targetsOut.end()) {
                targetsOut.push_back(pv);
            }
        } else if (k == "floating_harbor") {
            floatingHarborOut = (v == "1" || v == "true") ? 1 : 0;
        } else if (k == "unit" && unitsOut.size() < 64) {
            uint64_t uid = strtoull(v.c_str(), nullptr, 16);
            if (uid && std::find(unitsOut.begin(), unitsOut.end(), uid) == unitsOut.end()) {
                unitsOut.push_back(uid);
            }
        }
    }
    return !targetsOut.empty();
}

static bool InvValidateCoastalTarget(const MilitaryView& view, unsigned originProv, unsigned targetProv) {
    if (!targetProv || targetProv == originProv) return false;
    uintptr_t provObj = 0, tmpl = 0, stObj = 0;
    unsigned char flags = 0;
    if (!NeighborProvince(view, targetProv, provObj) || !provObj) return false;
    if (!Ptr((void*)(provObj + 0xc0u), stObj) || !stObj || InvStateImpassablePod(stObj)) return false;
    if (Ptr((void*)(provObj + 0x10u), tmpl) && tmpl && Read((void*)(tmpl + 0xd2u), &flags, 1)) {
        if ((flags & 9u) != 9u) return false; // Must be land + coastal
    }
    return true;
}

static int NavalInvasionCreateStart(unsigned armyIndex, unsigned originProv, const char* specPath) {
    g_pendingInv = {};
    MilitaryView view;
    std::vector<ArmyTarget> armies;
    if (!InvasionParadrop1201Ready() || !NativeAdapter_TimeCanControl() || !MilitaryRead(view) ||
        !ArmyTargets(view, armies) || !armyIndex || armyIndex > armies.size() || !originProv) return 0;

    std::vector<unsigned> targets;
    std::vector<uint64_t> reqUnits;
    unsigned char floatingHarbor = 0;
    if (!InvParseSpecFile(specPath, targets, reqUnits, floatingHarbor)) return 0;

    // Pre-validate origin port province has a naval base & belongs to own/allied controller
    uintptr_t origProvObj = 0;
    if (!NeighborProvince(view, originProv, origProvObj) || !origProvObj || !InvProvHasNavalBasePod(origProvObj)) return 0;

    // Pre-validate naval invasion plan cap & all coastal target provinces
    int npc = 0, ndc = 0, ntc = 0, nr = 0, apc = 0, adc = 0, ar = 0;
    if (!InvReadCapacitiesPod(view.own.owner, &npc, &ndc, &ntc, &nr, &apc, &adc, &ar) || nr != 0) return 0;
    for (unsigned tp : targets) {
        if (!InvValidateCoastalTarget(view, originProv, tp)) return 0;
    }

    const ArmyTarget& army = armies[armyIndex - 1];
    if (!army.flat || army.training) return 0;

    std::vector<uintptr_t> unitPtrs;
    const std::vector<uint64_t>& srcUnits = reqUnits.empty() ? army.units : reqUnits;
    int maxDivs = ndc > 0 ? ndc : 10;
    for (uint64_t uid : srcUnits) {
        if (std::find(army.units.begin(), army.units.end(), uid) == army.units.end()) return 0;
        uintptr_t uObj = MilitaryUnitAddress(view, uid);
        if (!uObj) return 0;
        unitPtrs.push_back(uObj);
        if ((int)unitPtrs.size() >= maxDivs) break;
    }
    if (unitPtrs.empty()) return 0;

    std::vector<OffensiveNode> before;
    if (!OffensiveRead(view, army, before)) return 0;
    g_pendingInv.kind = 3;
    g_pendingInv.phase = 1;
    g_pendingInv.armyId = army.id;
    g_pendingInv.originProv = originProv;
    g_pendingInv.targets = targets;
    for (const auto& n : before) g_pendingInv.beforeIds.insert(n.id);

    if (!InvSubmitSourceCmdPod(army.object, originProv, floatingHarbor, unitPtrs.data(), (unsigned)unitPtrs.size())) {
        g_pendingInv = {};
        return 0;
    }
    return 1;
}

static int ParadropCreateStart(unsigned armyIndex, unsigned originProv, const char* specPath) {
    g_pendingInv = {};
    MilitaryView view;
    std::vector<ArmyTarget> armies;
    if (!InvasionParadrop1201Ready() || !NativeAdapter_TimeCanControl() || !MilitaryRead(view) ||
        !ArmyTargets(view, armies) || !armyIndex || armyIndex > armies.size() || !originProv) return 0;

    std::vector<unsigned> targets;
    std::vector<uint64_t> reqUnits;
    unsigned char unusedFh = 0;
    if (!InvParseSpecFile(specPath, targets, reqUnits, unusedFh) || targets.size() != 1) return 0;
    unsigned targetProv = targets[0];
    if (!targetProv || targetProv == originProv) return 0;

    uintptr_t origProvObj = 0, tgtProvObj = 0, tgtStateObj = 0;
    if (!NeighborProvince(view, originProv, origProvObj) || !origProvObj) return 0;
    if (!NeighborProvince(view, targetProv, tgtProvObj) || !tgtProvObj) return 0;
    if (!Ptr((void*)(tgtProvObj + 0xc0u), tgtStateObj) || !tgtStateObj || InvStateImpassablePod(tgtStateObj)) return 0;

    int npc = 0, ndc = 0, ntc = 0, nr = 0, apc = 0, adc = 0, ar = 0;
    if (!InvReadCapacitiesPod(view.own.owner, &npc, &ndc, &ntc, &nr, &apc, &adc, &ar) || ar != 0) return 0;

    const ArmyTarget& army = armies[armyIndex - 1];
    if (!army.flat || army.training) return 0;

    std::vector<uintptr_t> unitPtrs;
    int maxDivs = adc > 0 ? adc : 8;
    if (!reqUnits.empty()) {
        for (uint64_t uid : reqUnits) {
            if (std::find(army.units.begin(), army.units.end(), uid) == army.units.end()) return 0;
            uintptr_t uObj = MilitaryUnitAddress(view, uid);
            if (!uObj || !InvUnitIsParatrooper(uObj)) return 0;
            unitPtrs.push_back(uObj);
            if ((int)unitPtrs.size() >= maxDivs) break;
        }
    } else {
        for (uint64_t uid : army.units) {
            uintptr_t uObj = MilitaryUnitAddress(view, uid);
            if (uObj && InvUnitIsParatrooper(uObj)) {
                unitPtrs.push_back(uObj);
                if ((int)unitPtrs.size() >= maxDivs) break;
            }
        }
    }
    if (unitPtrs.empty()) return 0;

    std::vector<OffensiveNode> before;
    if (!OffensiveRead(view, army, before)) return 0;
    g_pendingInv.kind = 4;
    g_pendingInv.phase = 1;
    g_pendingInv.armyId = army.id;
    g_pendingInv.originProv = originProv;
    g_pendingInv.targets = targets;
    for (const auto& n : before) g_pendingInv.beforeIds.insert(n.id);

    if (!ParaSubmitSourceCmdPod(army.object, originProv, unitPtrs.data(), (unsigned)unitPtrs.size())) {
        g_pendingInv = {};
        return 0;
    }
    return 1;
}

static int InvasionOrParadropStep() {
    if (!g_pendingInv.phase || (g_pendingInv.kind != 3 && g_pendingInv.kind != 4)) return -1;
    MilitaryView view;
    std::vector<ArmyTarget> armies;
    if (!MilitaryRead(view) || !ArmyTargets(view, armies)) return -1;
    const ArmyTarget* army = nullptr;
    for (const auto& a : armies) {
        if (a.id == g_pendingInv.armyId) { army = &a; break; }
    }
    if (!army) return -1;

    std::vector<OffensiveNode> rows;
    if (!OffensiveRead(view, *army, rows)) return -1;

    if (g_pendingInv.phase == 1) {
        for (const auto& n : rows) {
            if (n.kind != (unsigned)g_pendingInv.kind || g_pendingInv.beforeIds.count(n.id)) continue;
            unsigned orig = 0;
            Read((void*)(n.object + 0xb8u), &orig, 4);
            if (orig != g_pendingInv.originProv) continue;
            g_pendingInv.createdOrderId = n.id;
            g_pendingInv.targetCursor = 0;
            g_pendingInv.phase = 2;
            int ok = (g_pendingInv.kind == 3)
                ? InvSubmitAddTargetCmdPod(army->object, n.id, g_pendingInv.targets[0])
                : ParaSubmitTargetCmdPod(army->object, n.id, g_pendingInv.targets[0]);
            if (!ok) {
                InvCleanupOrphanOrder(*army, n.id);
                g_pendingInv = {};
                return -1;
            }
            return 0;
        }
        return 0;
    }

    // Phase 2: verify target[targetCursor] arrived and queue next target if any
    const OffensiveNode* ord = nullptr;
    for (const auto& n : rows) {
        if (n.id == g_pendingInv.createdOrderId) { ord = &n; break; }
    }
    if (!ord) { g_pendingInv = {}; return -1; }
    unsigned expectedTgt = g_pendingInv.targets[g_pendingInv.targetCursor];
    if (std::find(ord->provinces.begin(), ord->provinces.end(), expectedTgt) == ord->provinces.end()) {
        return 0;
    }
    g_pendingInv.targetCursor++;
    if (g_pendingInv.targetCursor >= g_pendingInv.targets.size()) {
        g_pendingInv = {};
        return 1;
    }
    int ok = InvSubmitAddTargetCmdPod(army->object, ord->id, g_pendingInv.targets[g_pendingInv.targetCursor]);
    if (!ok) {
        InvCleanupOrphanOrder(*army, ord->id);
        g_pendingInv = {};
        return -1;
    }
    return 0;
}

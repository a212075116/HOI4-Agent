// HOI4 1.20.1.0 Plan 1 Navy/Air/Construction native bindings (opcodes 134..143):
// - 134: navy.set_engagement (CSetNavyEngagementCommand: 0..4 engagement risk rule)
// - 135: navy.set_repair_mode (CNavyRepairModeCommand: repair priority 0..3 + auto-split-off 0..1)
// - 136: production.create_naval (CAddProductionLineCommand for CNavalProductionLine)
// - 137: production.assign_dockyards (CAddProductionLineFactoriesCommand on CNavalProductionLine / CShipRefitProductionLine)
// - 138: navy.refit_ship (CNavyDetachShipsAndRefitCommand)
// - 139: air.deploy_wing (CDeployAirWingCommand from stockpile)
// - 140: air.rebase_wing (CStratAirTransferCommand to another airbase or reserves)
// - 141: air.disband_wing (CDeleteAirWingCommand returning aircraft to stockpile)
// - 142: construction.queue_province (CAddConstructionCommand for naval_base/bunker/coastal_bunker/supply_node)
// - 143: construction.build_railway (CBuildRailwayCommand for level 1..5 railway along province path)
// Strictly gated on exact 1.20.1.0 SHA256; unknown builds fail closed.

// ============================================================================
// 1. Navy Full Missions Helper, Engagement (134) & Repair Mode (135)
// ============================================================================
static bool NavyExt1201Ready() {
    if (!AgentVersion120x(g_sha.c_str()) || !NavyBindings()) return false;
    DWORD vt = 0;
    if (!ResearchType(vt, ".?AVCSetNavyEngagementCommand@@") || vt != A1201(0x2a32900u)) return false;
    if (!ResearchType(vt, ".?AVCNavyRepairModeCommand@@") || vt != A1201(0x2a2f128u)) return false;
    if (!ResearchType(vt, ".?AVCNavyDetachShipsAndRefitCommand@@") || vt != A1201(0x2a2f368u)) return false;
    return TimeCode(A1201(kRva1201_NavyCanSetMission), 12) && TimeCode(A1201(kRva1201_NavySetEngagementCmdCtor), 12) && TimeCode(A1201(0x11f3830u), 12) &&
           TimeCode(A1201(kRva1201_NavySetRepairModeCmdCtor), 12) && TimeCode(A1201(0x13f25c0u), 12) && TimeCode(A1201(kRva1201_NavyRefitShipCmdCtor), 12) &&
           TimeCode(A1201(0x13f2470u), 12) && TimeCode(A1201(kRva1201_NavyTaskForceIsDetached), 12) && TimeCode(A1201(kRva1201_NavyTaskForceMinEngagement), 12) && TimeCode(A1201(kRva1201_OperatorNew), 12);
}

static bool NavyCanSetMission1201Pod(uintptr_t tfObj, unsigned mission) {
    if (!tfObj || mission > 9u) return false;
    __try {
        return ((unsigned char(__fastcall*)(void*, int32_t, void*))(g_base + A1201(kRva1201_NavyCanSetMission)))(
            (void*)(tfObj + 0x360u), (int32_t)mission, nullptr) != 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

static bool NavyTfDetachedPod(uintptr_t tfObj) {
    if (!tfObj) return true;
    __try {
        return ((unsigned char(__fastcall*)(void*))(g_base + A1201(kRva1201_NavyTaskForceIsDetached)))((void*)(tfObj + 0x4b0u)) != 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return true;
    }
}

static int NavyTfMinEngagementPod(uintptr_t tfObj) {
    if (!tfObj) return 0;
    __try {
        return ((int32_t(__fastcall*)(void*))(g_base + A1201(kRva1201_NavyTaskForceMinEngagement)))((void*)(tfObj + 0x360u));
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static int NavySubmitEngagementPod(uintptr_t tfObj, int32_t rule) {
    __try {
        void* mem = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x48u);
        if (!mem) return 0;
        void* cmd = ((void*(__fastcall*)(void*, void*, int32_t))(g_base + A1201(kRva1201_NavySetEngagementCmdCtor)))(mem, (void*)tfObj, rule);
        return ExerciseSubmit(cmd, A1201(0x2a32900u), A1201(0x11f3830u));
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static int NavySubmitRepairModePod(uintptr_t tfObj, int32_t prio, unsigned char autoSplit) {
    __try {
        void* mem = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x50u);
        if (!mem) return 0;
        void* cmd = ((void*(__fastcall*)(void*, void*, int32_t, unsigned char, unsigned char))(g_base + A1201(kRva1201_NavySetRepairModeCmdCtor)))(
            mem, (void*)tfObj, prio, autoSplit, 0u);
        return ExerciseSubmit(cmd, A1201(0x2a2f128u), A1201(0x13f25c0u));
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static int NavySubmitRefitShipPod(uintptr_t shipObj, uintptr_t tfObj, uint64_t variantRefId) {
    __try {
        void* mem = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x58u);
        if (!mem) return 0;
        typedef void* (__fastcall* CtorFn)(void*, void*, void*, uint64_t, void*);
        void* cmd = ((CtorFn)(g_base + A1201(kRva1201_NavyRefitShipCmdCtor)))(mem, (void*)shipObj, (void*)tfObj, variantRefId, nullptr);
        return ExerciseSubmit(cmd, A1201(0x2a2f368u), A1201(0x13f2470u));
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static void NavyTaskExtraJson(FILE* file, const NavyTaskRow& row) {
    if (!NavyExt1201Ready() || !row.address) return;
    int32_t eng = 2, prio = 2; unsigned char split = 0;
    Read((void*)(row.address + 0x394u), &eng, 4);
    Read((void*)(row.address + 0x464u), &prio, 4);
    Read((void*)(row.address + 0x4f4u), &split, 1);
    fprintf(file, ",\"all_missions_supported\":true,\"engagement_rule\":%d,\"repair_priority\":%d,\"auto_split_off\":%s",
            eng, prio, split ? "true" : "false");
}

static uint64_t g_navyEngTfId = 0;
static int32_t g_navyEngWant = 0;
static uint64_t g_navyRepTfId = 0;
static int32_t g_navyRepWantPrio = 0;
static unsigned char g_navyRepWantSplit = 0;

static int NavySetEngagement(uint64_t tfId, unsigned rule) {
    std::vector<NavyFleetRow> fleets;
    if (!NavyExt1201Ready() || !NativeAdapter_TimeCanControl() || rule > 4u || !NavyRows(fleets)) return 0;
    for (const auto& f : fleets) {
        for (const auto& tf : f.tasks) {
            if (tf.id != tfId) continue;
            if (NavyTfDetachedPod(tf.address)) return 0;
            int minR = NavyTfMinEngagementPod(tf.address);
            int clamped = (int)rule < minR ? minR : (int)rule;
            g_navyEngTfId = tfId;
            g_navyEngWant = clamped;
            return NavySubmitEngagementPod(tf.address, clamped);
        }
    }
    return 0;
}

static int NavyEngagementSetCheck() {
    std::vector<NavyFleetRow> fleets;
    if (!NavyExt1201Ready() || !g_navyEngTfId || !NavyRows(fleets)) return -1;
    for (const auto& f : fleets) {
        for (const auto& tf : f.tasks) {
            if (tf.id != g_navyEngTfId) continue;
            int32_t cur = -1;
            if (!Read((void*)(tf.address + 0x394u), &cur, 4)) return -1;
            return cur == g_navyEngWant ? 1 : 0;
        }
    }
    return -1;
}

static int NavySetRepairMode(uint64_t tfId, unsigned packedSplitAndPrio) {
    // low byte = repair_priority (0..3), bit 8 = auto_split_off (0..1)
    unsigned prio = packedSplitAndPrio & 0xffu;
    unsigned split = (packedSplitAndPrio >> 8) & 0xffu;
    std::vector<NavyFleetRow> fleets;
    if (!NavyExt1201Ready() || !NativeAdapter_TimeCanControl() || prio > 3u || split > 1u || !NavyRows(fleets)) return 0;
    for (const auto& f : fleets) {
        for (const auto& tf : f.tasks) {
            if (tf.id != tfId) continue;
            if (NavyTfDetachedPod(tf.address)) return 0;
            g_navyRepTfId = tfId;
            g_navyRepWantPrio = (int32_t)prio;
            g_navyRepWantSplit = (unsigned char)split;
            return NavySubmitRepairModePod(tf.address, (int32_t)prio, (unsigned char)split);
        }
    }
    return 0;
}

static int NavyRepairModeSetCheck() {
    std::vector<NavyFleetRow> fleets;
    if (!NavyExt1201Ready() || !g_navyRepTfId || !NavyRows(fleets)) return -1;
    for (const auto& f : fleets) {
        for (const auto& tf : f.tasks) {
            if (tf.id != g_navyRepTfId) continue;
            int32_t curP = -1; unsigned char curS = 255;
            if (!Read((void*)(tf.address + 0x464u), &curP, 4) || !Read((void*)(tf.address + 0x4f4u), &curS, 1)) return -1;
            return (curP == g_navyRepWantPrio && (curS != 0) == (g_navyRepWantSplit != 0)) ? 1 : 0;
        }
    }
    return -1;
}

// ============================================================================
// 2. Naval Dockyard Lines (136..137) & Ship Refit (138)
// ============================================================================
static bool NavalProd1201Ready() {
    if (!AgentVersion120x(g_sha.c_str()) || !ProductionBindings() || !ProductionCreateBindings()) return false;
    DWORD vt = 0;
    if (!ResearchType(vt, ".?AVCNavalProductionLine@@") || vt != A1201(0x29fd3f0u)) return false;
    if (!ResearchType(vt, ".?AVCShipRefitProductionLine@@") || vt != A1201(0x29fd9b0u)) return false;
    return TimeCode(A1201(kRva1201_EquipTypeIsNaval), 12) && TimeCode(A1201(kRva1201_NavalVariantMaxDockyards), 12) && TimeCode(A1201(kRva1201_NavalFreeDockyards), 12) &&
           TimeCode(A1201(kRva1201_CountryGetRepairManager), 12) && TimeCode(A1201(kRva1201_ProdCreateNavalCmdCtor), 12) && TimeCode(A1201(kRva1201_ProdAssignDockyardsCmdCtor), 12) && TimeCode(A1201(kRva1201_OperatorNew), 12);
}

static bool NavalVariantIsNavalPod(uintptr_t variantObj, int* outMaxDockyards) {
    *outMaxDockyards = 5;
    if (!variantObj) return false;
    const unsigned eqShift = AgentEqStatShift(g_sha.c_str());
    __try {
        uintptr_t eqType = 0;
        if (!Ptr((void*)(variantObj + 0x3f0u + eqShift), eqType) || !eqType) return false;
        if (!((unsigned char(__fastcall*)(void*))(g_base + A1201(kRva1201_EquipTypeIsNaval)))((void*)eqType)) return false;
        *outMaxDockyards = ((int32_t(__fastcall*)(void*))(g_base + A1201(kRva1201_NavalVariantMaxDockyards)))((void*)variantObj);
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

static bool NavalDockyardStatsPod(uintptr_t prodObj, uintptr_t countryObj, int* outFree, int* outRepMax, int* outRepUsed) {
    *outFree = *outRepMax = *outRepUsed = 0;
    __try {
        *outFree = ((int32_t(__fastcall*)(void*))(g_base + A1201(kRva1201_NavalFreeDockyards)))((void*)prodObj);
        uintptr_t repMgr = (uintptr_t)((void*(__fastcall*)(void*))(g_base + A1201(kRva1201_CountryGetRepairManager)))((void*)countryObj);
        if (repMgr) {
            Read((void*)(repMgr + 0x1a0u), outRepMax, 4);
            Read((void*)(repMgr + 0x1a4u), outRepUsed, 4);
        }
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

static void ProductionNavalJson(FILE* file, const ConstructionView& view) {
    if (!NavalProd1201Ready()) return;
    int64_t totRaw = 0; int32_t freeD = 0, repMax = 0, repUsed = 0;
    Read((void*)(view.production + 0x330u), &totRaw, 8);
    NavalDockyardStatsPod(view.production, view.own.owner, &freeD, &repMax, &repUsed);
    fprintf(file,
            ",\"naval_production_supported\":true,\"dockyards_total\":%lld,\"dockyards_free\":%d,"
            "\"repair_dockyards_max\":%d,\"repair_dockyards_used\":%d,\"naval_lines\":[",
            totRaw / 100000ll, freeD, repMax, repUsed);
    uintptr_t data = 0; unsigned count = 0;
    if (Ptr((void*)(view.production + 0x58u), data) && Read((void*)(view.production + 0x64u), &count, 4) && count <= 2048) {
        bool first = true;
        for (unsigned i = 0; i < count; ++i) {
            uintptr_t line = 0, variant = 0;
            if (!Ptr((void*)(data + (size_t)i * 8), line) || !line) continue;
            bool isNaval = ResearchObject(line, A1201(0x29fd3f0u));
            bool isRefit = ResearchObject(line, A1201(0x29fd9b0u));
            if (!isNaval && !isRefit) continue;
            uint64_t lid = 0, vid = 0; unsigned desired = 0, active = 0; int32_t amt = -1, maxD = 10;
            int64_t prog = 0, speed = 0, cost = 0; std::string vname;
            Read((void*)(line + 8), &lid, 8);
            Read((void*)(line + 0xe8u), &desired, 4);
            Read((void*)(line + 0x18u), &active, 4);
            Read((void*)(line + 0x38u), &prog, 8);
            Read((void*)(line + 0x30u), &speed, 8);
            Read((void*)(line + 0x28u), &cost, 8);
            Read((void*)(line + 0x48u), &amt, 4);
            if (Ptr((void*)(line + 0x88u), variant) && variant) {
                ProductionName(variant, vname);
                Read((void*)(variant + 8), &vid, 8);
                NavalVariantIsNavalPod(variant, &maxD);
            }
            fprintf(file, "%s{\"line\":%u,\"line_id\":\"%016llx\",\"is_refit\":%s,\"equipment_id\":\"%016llx\",\"equipment\":",
                    first ? "" : ",", i, (unsigned long long)lid, isRefit ? "true" : "false", (unsigned long long)vid);
            first = false;
            ResearchJsonString(file, vname);
            fprintf(file, ",\"requested_dockyards\":%u,\"active_dockyards\":%u,\"max_dockyards\":%d,\"amount_to_produce\":%d,\"produced_raw\":%lld,\"cost_raw\":%lld}",
                    desired, active, maxD, amt, (long long)prog, (long long)cost);
        }
    }
    fprintf(file, "],\"naval_choices\":[");
    uintptr_t vData = 0; unsigned vCnt = 0;
    if (Ptr((void*)(view.production + 0xa0u), vData) && Read((void*)(view.production + 0xacu), &vCnt, 4) && vCnt <= 4096) {
        bool first = true;
        for (unsigned i = 0; i < vCnt; ++i) {
            uintptr_t var = 0; int maxD = 5; std::string vname; uint64_t vid = 0;
            if (!Ptr((void*)(vData + (size_t)i * 8), var) || !var || !NavalVariantIsNavalPod(var, &maxD)) continue;
            if (!ProductionName(var, vname) || !Read((void*)(var + 8), &vid, 8) || !vid) continue;
            fprintf(file, "%s{\"equipment\":%u,\"equipment_id\":\"%016llx\",\"max_dockyards\":%d,\"name\":",
                    first ? "" : ",", i, (unsigned long long)vid, maxD);
            first = false;
            ResearchJsonString(file, vname);
            fprintf(file, "}");
        }
    }
    fprintf(file, "]");
}

static unsigned g_navLineBeforeCnt = 0;
static unsigned g_navDockLineIdx = 0;
static unsigned g_navDockWant = 0;
static uint64_t g_navRemoveLineId = 0;

static int ProductionCreateNavalSubmitPod(uint32_t countryId, uintptr_t variantObj) {
    __try {
        void* mem = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x40u);
        if (!mem) return 0;
        uint32_t cid = countryId;
        void* cmd = ((void*(__fastcall*)(void*, const uint32_t*, void*, void*))(g_base + A1201(kRva1201_ProdCreateNavalCmdCtor)))(
            mem, &cid, (void*)variantObj, nullptr);
        return OfficerCommandQueueSubmit(cmd, A1201(0x2a14968u)) ? 1 : 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static int ProductionAssignDockyardsSubmitPod(uintptr_t lineObj, int32_t delta) {
    __try {
        void* mem = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x38u);
        if (!mem) return 0;
        void* cmd = ((void*(__fastcall*)(void*, void*, int32_t))(g_base + A1201(kRva1201_ProdAssignDockyardsCmdCtor)))(mem, (void*)lineObj, delta);
        return OfficerCommandQueueSubmit(cmd, A1201(0x2a16168u)) ? 1 : 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static unsigned NavalCountAllLines(const ConstructionView& view) {
    unsigned cnt = 0;
    Read((void*)(view.production + 0x64u), &cnt, 4);
    return cnt <= 2048 ? cnt : 0;
}

static int ProductionCreateNaval(unsigned variantChoiceIndex) {
    ConstructionView view;
    uintptr_t variant = 0; int maxD = 5;
    if (!NavalProd1201Ready() || !NativeAdapter_TimeCanControl() || !ProductionCurrent(view) ||
        !ProductionVariant(view, variantChoiceIndex, variant) || !NavalVariantIsNavalPod(variant, &maxD)) return 0;
    g_navLineBeforeCnt = NavalCountAllLines(view);
    return ProductionCreateNavalSubmitPod(view.own.country, variant);
}

static int ProductionNavalCreatedCheck() {
    ConstructionView view;
    if (!NavalProd1201Ready() || !ProductionCurrent(view)) return -1;
    return NavalCountAllLines(view) > g_navLineBeforeCnt ? 1 : 0;
}

static int ProductionAssignDockyards(unsigned lineIndex, unsigned desired) {
    ConstructionView view;
    uintptr_t data = 0, line = 0; unsigned count = 0;
    if (!NavalProd1201Ready() || !NativeAdapter_TimeCanControl() || !ProductionCurrent(view)) return 0;
    if (!Ptr((void*)(view.production + 0x58u), data) || !Read((void*)(view.production + 0x64u), &count, 4) ||
        lineIndex >= count || count > 2048 || !Ptr((void*)(data + (size_t)lineIndex * 8), line) || !line) return 0;
    bool isNaval = ResearchObject(line, A1201(0x29fd3f0u));
    bool isRefit = ResearchObject(line, A1201(0x29fd9b0u));
    if (!isNaval && !isRefit) return 0;
    int maxDock = 0;
    if (!ProductionLineMaxFactoriesPod(line, &maxDock) || maxDock <= 0 || maxDock > 100000) return 0;
    if (desired > (unsigned)maxDock) return 0;
    int32_t prev = 0;
    if (!Read((void*)(line + 0xe8u), &prev, 4) || prev < 0 || prev > 100000) return 0;
    g_navDockLineIdx = lineIndex;
    g_navDockWant = desired;
    g_navRemoveLineId = 0;
    if (desired == 0) {
        uint64_t lid = 0;
        if (!Read((void*)(line + 8), &lid, 8) || !lid) return 0;
        g_navRemoveLineId = lid;
        if (!ProductionRemoveLineSubmit1201(lid, isRefit)) { g_navRemoveLineId = 0; return 0; }
        return 1;
    }
    if (prev == (int32_t)desired) return 1;
    return ProductionAssignDockyardsSubmitPod(line, (int32_t)desired - prev);
}

static int ProductionDockyardsAssignedCheck() {
    ConstructionView view;
    uintptr_t data = 0, line = 0; unsigned count = 0, actual = 0;
    if (!NavalProd1201Ready() || !ProductionCurrent(view)) return -1;
    if (g_navDockWant == 0 && g_navRemoveLineId) {
        return ProductionLineIdPresent(view, g_navRemoveLineId) ? 0 : 1;
    }
    if (!Ptr((void*)(view.production + 0x58u), data) || !Read((void*)(view.production + 0x64u), &count, 4) ||
        g_navDockLineIdx >= count || !Ptr((void*)(data + (size_t)g_navDockLineIdx * 8), line) || !line) return -1;
    if (!Read((void*)(line + 0xe8u), &actual, 4)) return -1;
    return actual == g_navDockWant ? 1 : 0;
}

static uintptr_t NavyReadShipVariantPtr(uintptr_t shipObj) {
    uintptr_t items = 0;
    unsigned cnt = 0;
    if (!shipObj || !Ptr((void*)(shipObj + 0x60u), items) || !Read((void*)(shipObj + 0x6cu), &cnt, 4) ||
        !cnt || cnt > 64u || !items) return 0;
    uintptr_t bestVar = 0;
    int64_t bestAmt = -1;
    for (unsigned i = 0; i < cnt; ++i) {
        uintptr_t vp = 0;
        int64_t amt = 0;
        if (!Ptr((void*)(items + (size_t)i * 0x10u), vp) || !Read((void*)(items + (size_t)i * 0x10u + 8u), &amt, 8)) continue;
        if (vp && amt > bestAmt) { bestAmt = amt; bestVar = vp; }
    }
    return bestVar;
}

static uint64_t g_refitTfId = 0;
static uint64_t g_refitShipId = 0;
static uintptr_t g_refitTargetVar = 0;

static int NavyRefitShip(uint64_t tfId, unsigned packedShipAndVariant) {
    // low 16-bit = target variant choice index in production+0xa0; high 16-bit = ship index in task force
    unsigned varIdx = packedShipAndVariant & 0xffffu;
    unsigned shipIdx = (packedShipAndVariant >> 16) & 0xffffu;
    ConstructionView pview;
    std::vector<NavyFleetRow> fleets;
    uintptr_t variant = 0, tgtType = 0; int maxD = 5; uint64_t varRefId = 0;
    if (!NavyExt1201Ready() || !NavalProd1201Ready() || !NativeAdapter_TimeCanControl() ||
        !ProductionCurrent(pview) || !ProductionVariant(pview, varIdx, variant) ||
        !NavalVariantIsNavalPod(variant, &maxD) || !Read((void*)(variant + 8), &varRefId, 8) || !varRefId ||
        !Ptr((void*)(variant + EQ_OFF(0x3f0u)), tgtType) || !tgtType || !NavyRows(fleets)) return 0;
    for (const auto& f : fleets) {
        for (const auto& tf : f.tasks) {
            if (tf.id != tfId) continue;
            uintptr_t sItems = 0; unsigned sCnt = 0; uintptr_t shipObj = 0;
            if (!Ptr((void*)(tf.address + 0x348u), sItems) || !Read((void*)(tf.address + 0x354u), &sCnt, 4) ||
                shipIdx >= sCnt || !Ptr((void*)(sItems + (size_t)shipIdx * 8), shipObj) || !shipObj) return 0;
            uintptr_t shipVar = NavyReadShipVariantPtr(shipObj), shipType = 0;
            if (!shipVar || shipVar == variant || !Ptr((void*)(shipVar + EQ_OFF(0x3f0u)), shipType) || shipType != tgtType) return 0;
            uint64_t shipId = 0;
            if (!Read((void*)(shipObj + 8), &shipId, 8) || !shipId) return 0;
            g_navLineBeforeCnt = NavalCountAllLines(pview);
            g_refitTfId = tfId;
            g_refitShipId = shipId;
            g_refitTargetVar = variant;
            return NavySubmitRefitShipPod(shipObj, tf.address, varRefId);
        }
    }
    return 0;
}

static int NavyRefitShipCheck() {
    ConstructionView pview;
    std::vector<NavyFleetRow> fleets;
    if (!NavyExt1201Ready() || !NavalProd1201Ready() || !ProductionCurrent(pview) || !NavyRows(fleets)) return -1;
    if (NavalCountAllLines(pview) > g_navLineBeforeCnt) return 1;
    for (const auto& f : fleets) {
        for (const auto& tf : f.tasks) {
            if (tf.id != g_refitTfId) continue;
            int32_t orderType = 0;
            if (Read((void*)(tf.address + 0x4b8u), &orderType, 4) && orderType == 2) return 1;
            uintptr_t sItems = 0; unsigned sCnt = 0;
            if (!Ptr((void*)(tf.address + 0x348u), sItems) || !Read((void*)(tf.address + 0x354u), &sCnt, 4)) return -1;
            bool stillInTf = false;
            for (unsigned i = 0; i < sCnt && i < 8192u; ++i) {
                uintptr_t so = 0; uint64_t sid = 0;
                if (Ptr((void*)(sItems + (size_t)i * 8), so) && so && Read((void*)(so + 8), &sid, 8) && sid == g_refitShipId) {
                    stillInTf = true;
                    if (NavyReadShipVariantPtr(so) == g_refitTargetVar) return 1;
                    break;
                }
            }
            if (!stillInTf) return 1;
            return 0;
        }
    }
    return 1;
}

// ============================================================================
// 3. Air Wing Deploy (139), Rebase (140), Disband (141) & Airbases JSON
// ============================================================================
static bool AirLifecycle1201Ready() {
    if (!AgentVersion120x(g_sha.c_str()) || !AirBindings() || !ProductionBindings()) return false;
    DWORD vt = 0;
    if (!ResearchType(vt, ".?AVCDeployAirWingCommand@@") || vt != A1201(0x2a16528u)) return false;
    if (!ResearchType(vt, ".?AVCStratAirTransferCommand@@") || vt != A1201(0x2a9ba48u)) return false;
    if (!ResearchType(vt, ".?AVCDeleteAirWingCommand@@") || vt != A1201(0x2a9c288u)) return false;
    return TimeCode(A1201(kRva1201_AirDeployWingCmdCtor), 12) && TimeCode(A1201(0x11f2270u), 12) && TimeCode(A1201(kRva1201_EquipAmountListCtor), 12) &&
           TimeCode(A1201(kRva1201_AirEquipListAddVariant), 12) && TimeCode(A1201(kRva1201_AirEquipListDtor), 12) && TimeCode(A1201(kRva1201_AirBaseGetUsedCapacity), 12) &&
           TimeCode(A1201(kRva1201_AirBaseGetDefaultWingSize), 12) && TimeCode(A1201(kRva1201_AirRebaseWingCmdCtor), 12) && TimeCode(A1201(0x19d8370u), 12) &&
           TimeCode(A1201(kRva1201_AirDisbandWingCmdCtor), 12) && TimeCode(A1201(0x19d7150u), 12) && TimeCode(A1201(kRva1201_OperatorNew), 12);
}

struct AirBaseRec { uintptr_t ptr = 0; uint64_t id = 0; unsigned stateId = 0; int baseType = 0, maxCap = 0, usedCap = 0; };

static int AirBaseUsedCapPod(uintptr_t abPtr) {
    if (!abPtr) return 0;
    __try {
        return ((int32_t(__fastcall*)(void*))(g_base + A1201(kRva1201_AirBaseGetUsedCapacity)))((void*)abPtr);
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static int AirBaseDefaultSizePod(uintptr_t abPtr, uintptr_t varPtr) {
    if (!abPtr || !varPtr) return 100;
    __try {
        return ((int32_t(__fastcall*)(void*, void*))(g_base + A1201(kRva1201_AirBaseGetDefaultWingSize)))((void*)abPtr, (void*)varPtr);
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 100;
    }
}

static bool AirCollectBases(const ResearchView& own, std::vector<AirBaseRec>& out) {
    out.clear();
    uintptr_t mgr = 0, items = 0, air = 0, bases = 0; unsigned cnt = 0, bCnt = 0;
    if (!Ptr((void*)(own.state + 0x690u), mgr) || !mgr || !Ptr((void*)(mgr + 0x30u), items) ||
        !Read((void*)(mgr + 0x3cu), &cnt, 4) || cnt > 512) return false;
    TradeRef idx = TradeIndexed(own.country);
    if (idx.index >= cnt || !Ptr((void*)(items + (size_t)idx.index * 8), air) || !air) return false;
    if (!Ptr((void*)(air + 0x10u), bases) || !Read((void*)(air + 0x1cu), &bCnt, 4) || bCnt > 4096) return false;
    for (unsigned i = 0; i < bCnt; ++i) {
        uintptr_t ab = 0, stPtr = 0; uint64_t abId = 0; int32_t maxC = 0, bType = 0; unsigned sid = 0;
        if (!Ptr((void*)(bases + (size_t)i * 8), ab) || !ab || !Read((void*)(ab + 8), &abId, 8) || !abId) continue;
        Read((void*)(ab + 0x78u), &maxC, 4);
        Read((void*)(ab + 0x7cu), &bType, 4);
        if (Ptr((void*)(ab + 0x68u), stPtr) && stPtr) Read((void*)(stPtr + 0x58u), &sid, 4);
        int usedC = AirBaseUsedCapPod(ab);
        out.push_back({ ab, abId, sid, bType, maxC, usedC });
    }
    return true;
}

static void AirBasesExtraJson(FILE* file) {
    ResearchView own; std::vector<AirBaseRec> bases;
    if (!AirLifecycle1201Ready() || !ResearchCurrent(own) || !AirCollectBases(own, bases)) return;
    fprintf(file, ",\"airbases\":[");
    for (size_t i = 0; i < bases.size(); ++i) {
        const auto& b = bases[i];
        fprintf(file, "%s{\"id\":\"%016llx\",\"state_id\":%u,\"base_type\":%d,\"max_capacity\":%d,\"used_capacity\":%d,\"overcrowded\":%s}",
                i ? "," : "", (unsigned long long)b.id, b.stateId, b.baseType, b.maxCap, b.usedCap,
                (b.maxCap > 0 && b.usedCap > b.maxCap) ? "true" : "false");
    }
    fprintf(file, "]");
}

static int AirDeploySubmitPod(uint32_t countryId, uintptr_t airBaseObj, uintptr_t variantObj, int32_t count) {
    __try {
        __declspec(align(16)) unsigned char eqList[0x40] = {};
        ((void(__fastcall*)(void*))(g_base + A1201(kRva1201_EquipAmountListCtor)))(eqList);
        ((void(__fastcall*)(void*, void*, int64_t))(g_base + A1201(kRva1201_AirEquipListAddVariant)))(eqList, (void*)variantObj, (int64_t)count * 100000ll);
        void* mem = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0xa8u);
        int ok = 0;
        if (mem) {
            int32_t cid = (int32_t)countryId, zero = 0;
            typedef void* (__fastcall* CtorFn)(void*, const int32_t*, const int32_t*, void*, void*, const void*, void*, unsigned char, void*);
            void* cmd = ((CtorFn)(g_base + A1201(kRva1201_AirDeployWingCmdCtor)))(mem, &cid, &zero, (void*)airBaseObj, nullptr, eqList, nullptr, 1u, nullptr);
            ok = OfficerCommandQueueSubmit(cmd, A1201(0x2a16528u)) ? 1 : 0;
        }
        ((void(__fastcall*)(void*, unsigned))(g_base + A1201(kRva1201_AirEquipListDtor)))(eqList, 0u);
        return ok;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static int AirRebaseSubmitPod(uintptr_t wingObj, uintptr_t targetBaseObj, unsigned char toReserves) {
    __try {
        void* mem = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x48u);
        if (!mem) return 0;
        typedef void* (__fastcall* CtorFn)(void*, void*, void*, unsigned char, void*, uint32_t);
        void* cmd = ((CtorFn)(g_base + A1201(kRva1201_AirRebaseWingCmdCtor)))(mem, (void*)wingObj, (void*)targetBaseObj, toReserves, nullptr, 0u);
        return ExerciseSubmit(cmd, A1201(0x2a9ba48u), A1201(0x19d8370u));
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static int AirDisbandSubmitPod(uint32_t countryId, uintptr_t wingObj) {
    __try {
        void* mem = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x48u);
        if (!mem) return 0;
        int32_t cid = (int32_t)countryId;
        void* cmd = ((void*(__fastcall*)(void*, const int32_t*, void*))(g_base + A1201(kRva1201_AirDisbandWingCmdCtor)))(mem, &cid, (void*)wingObj);
        return ExerciseSubmit(cmd, A1201(0x2a9c288u), A1201(0x19d7150u));
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static unsigned g_airBeforeWingCnt = 0;
static uint64_t g_airRebaseWingId = 0;
static unsigned g_airRebaseTargetState = 0;
static uint64_t g_airDisbandWingId = 0;

static int AirDeployWing(unsigned stateId, unsigned packedCountAndVariant) {
    // low 16-bit = variant choice index in production+0xa0; high 16-bit = plane count (0 = default 100/10)
    unsigned varIdx = packedCountAndVariant & 0xffffu;
    int count = (int)((packedCountAndVariant >> 16) & 0xffffu);
    ConstructionView pview; std::vector<AirBaseRec> bases; std::vector<AirWingRow> wings;
    uintptr_t variant = 0;
    if (!AirLifecycle1201Ready() || !NativeAdapter_TimeCanControl() || !ProductionCurrent(pview) ||
        !ProductionVariant(pview, varIdx, variant) || !AirCollectBases(pview.own, bases) || !AirRows(wings)) return 0;
    const AirBaseRec* targetBase = nullptr;
    for (const auto& b : bases) {
        if (b.stateId == stateId && b.baseType == 0) { targetBase = &b; break; }
    }
    if (!targetBase) return 0;
    if (count <= 0) count = AirBaseDefaultSizePod(targetBase->ptr, variant);
    if (count <= 0 || count > 1000) return 0;
    g_airBeforeWingCnt = (unsigned)wings.size();
    return AirDeploySubmitPod(pview.own.country, targetBase->ptr, variant, count);
}

static int AirWingDeployedCheck() {
    std::vector<AirWingRow> wings;
    if (!AirLifecycle1201Ready() || !AirRows(wings)) return -1;
    return wings.size() > g_airBeforeWingCnt ? 1 : 0;
}

static int AirRebaseWing(uint64_t wingId, unsigned targetStateId) {
    ResearchView own; std::vector<AirWingRow> wings; std::vector<AirBaseRec> bases;
    if (!AirLifecycle1201Ready() || !NativeAdapter_TimeCanControl() || !ResearchCurrent(own) ||
        !AirRows(wings) || !AirCollectBases(own, bases)) return 0;
    auto wit = std::find_if(wings.begin(), wings.end(), [&](const AirWingRow& r) { return r.id == wingId; });
    if (wit == wings.end()) return 0;
    uintptr_t targetPtr = 0;
    unsigned char toRes = (targetStateId == 0) ? 1u : 0u;
    if (!toRes) {
        for (const auto& b : bases) {
            if (b.stateId == targetStateId && b.baseType == 0) { targetPtr = b.ptr; break; }
        }
        if (!targetPtr || targetPtr == wit->base) return 0;
    }
    g_airRebaseWingId = wingId;
    g_airRebaseTargetState = targetStateId;
    return AirRebaseSubmitPod(wit->address, targetPtr, toRes);
}

static int AirWingRebasedCheck() {
    std::vector<AirWingRow> wings;
    if (!AirLifecycle1201Ready() || !g_airRebaseWingId || !AirRows(wings)) return -1;
    auto wit = std::find_if(wings.begin(), wings.end(), [&](const AirWingRow& r) { return r.id == g_airRebaseWingId; });
    if (g_airRebaseTargetState == 0) return wit == wings.end() ? 1 : 0;
    if (wit == wings.end()) return -1;
    uint64_t tRef = 0;
    Read((void*)(wit->address + 0x48u), &tRef, 8);
    return (wit->state == g_airRebaseTargetState || tRef != 0) ? 1 : 0;
}

static int AirDisbandWing(uint64_t wingId) {
    ResearchView own; std::vector<AirWingRow> wings;
    if (!AirLifecycle1201Ready() || !NativeAdapter_TimeCanControl() || !ResearchCurrent(own) || !AirRows(wings)) return 0;
    auto wit = std::find_if(wings.begin(), wings.end(), [&](const AirWingRow& r) { return r.id == wingId; });
    if (wit == wings.end()) return 0;
    g_airDisbandWingId = wingId;
    return AirDisbandSubmitPod(own.country, wit->address);
}

static int AirWingDisbandedCheck() {
    std::vector<AirWingRow> wings;
    if (!AirLifecycle1201Ready() || !g_airDisbandWingId || !AirRows(wings)) return -1;
    return std::none_of(wings.begin(), wings.end(), [&](const AirWingRow& r) { return r.id == g_airDisbandWingId; }) ? 1 : 0;
}

// ============================================================================
// 4. Construction: Province Buildings (142) & Railways (143)
// ============================================================================
static bool ProvAndRailCon1201Ready() {
    if (!AgentVersion120x(g_sha.c_str()) || !ConstructionBindings()) return false;
    DWORD vt = 0;
    if (!ResearchType(vt, ".?AVCBuildRailwayCommand@@") || vt != A1201(0x2a18678u)) return false;
    return TimeCode(A1201(kRva1201_BuildRailwayCmdCtor), 12) && TimeCode(A1201(0x11f1b30u), 12) && TimeCode(A1201(0x11e00e0u), 12) && TimeCode(A1201(kRva1201_OperatorNew), 12);
}

static unsigned g_conQueueBeforeCnt = 0;

static unsigned ConQueueLen(const ConstructionView& view) {
    unsigned cnt = 0;
    Read((void*)(view.production + 0x7cu), &cnt, 4);
    return cnt <= 2048 ? cnt : 0;
}

static bool IsSupportedProvinceBuildingName(const std::string& name) {
    return name == "naval_base" || name == "bunker" || name == "coastal_bunker" || name == "supply_node" ||
           name == "land_facility" || name == "naval_facility" || name == "air_facility" || name == "nuclear_facility";
}

static int ConstructionQueueProvince(unsigned provinceId, unsigned buildingToken) {
    ConstructionView view;
    if (!ProvAndRailCon1201Ready() || !NativeAdapter_TimeCanControl() || !ConstructionCurrent(view) ||
        !provinceId || provinceId > 100000 || !buildingToken || buildingToken > 65535) return 0;
    std::string bname;
    if (!ConstructionName(buildingToken, bname) || !IsSupportedProvinceBuildingName(bname)) return 0;
    unsigned char* cmd = ConstructionCommand(view, provinceId, buildingToken);
    if (!cmd) return 0;
    // CRITICAL: +0x38 = provinceId, +0x40 MUST be 0 (not country target)!
    *(int32_t*)(cmd + 0x38u) = (int32_t)provinceId;
    *(uint32_t*)(cmd + 0x3cu) = buildingToken;
    *(int32_t*)(cmd + 0x40u) = 0;
    *(int32_t*)(cmd + 0x48u) = 1;
    *(unsigned char*)(cmd + 0x4cu) = 1u;
    g_conQueueBeforeCnt = ConQueueLen(view);
    return OfficerCommandQueueSubmit(cmd, A1201(0x2a15928u)) ? 1 : 0;
}

static int RailwaySubmitPod(uint32_t countryId, const int32_t* provs, unsigned count, int32_t targetLevel) {
    __try {
        void* mem = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x50u);
        if (!mem) return 0;
        int32_t cid = (int32_t)countryId;
        struct IntArr { const int32_t* data; uint32_t cap; uint32_t count; uintptr_t alloc; } arr = { provs, count, count, 0 };
        typedef void* (__fastcall* CtorFn)(void*, const int32_t*, const void*, int32_t, unsigned char);
        void* cmd = ((CtorFn)(g_base + A1201(kRva1201_BuildRailwayCmdCtor)))(mem, &cid, &arr, targetLevel, 2u);
        // Check ctor didn't zero path count on validation failure
        unsigned kept = 0;
        if (!cmd || !Read((BYTE*)cmd + 0x3cu, &kept, 4) || kept < 2u) {
            if (cmd) ((void(__fastcall*)(void*, unsigned))(*(void***)cmd)[0])(cmd, 1u);
            return 0;
        }
        return OfficerCommandQueueSubmit(cmd, A1201(0x2a18678u)) ? 1 : 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static int ConstructionBuildRailway(unsigned targetLevel, const unsigned* provinces, unsigned count) {
    ConstructionView view;
    if (!ProvAndRailCon1201Ready() || !NativeAdapter_TimeCanControl() || !ConstructionCurrent(view) ||
        targetLevel < 1u || targetLevel > 5u || !provinces || count < 2u || count > 256u) return 0;
    std::vector<int32_t> path;
    path.reserve(count);
    for (unsigned i = 0; i < count; ++i) path.push_back((int32_t)provinces[i]);
    g_conQueueBeforeCnt = ConQueueLen(view);
    return RailwaySubmitPod(view.own.country, path.data(), (unsigned)path.size(), (int32_t)targetLevel);
}

static int ConstructionProvOrRailQueuedCheck() {
    ConstructionView view;
    if (!ProvAndRailCon1201Ready() || !ConstructionCurrent(view)) return -1;
    return ConQueueLen(view) > g_conQueueBeforeCnt ? 1 : 0;
}

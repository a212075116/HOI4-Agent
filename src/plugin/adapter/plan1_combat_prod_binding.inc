// HOI4 1.20.1.0 Plan 1 native bindings (opcodes 127..133):
// - 127: military.activate_ability (CTriggerAbilityCommand: Force Attack, Last Stand, Staff Office Plan, etc.)
// - 128: military.cancel_training (CRemoveConveyorCommand / CRemoveConveyorLineCommand)
// - 129: military.template_duplicate (CCreateDivisionTemplateCommand: 0-XP clone of owned template)
// - 130: military.leader_learn_trait (CLearnTraitCommand: spend General/FM trait slot)
// - 131: production.swap_variant (CSetProductionLineCommand: efficiency-retaining in-place swap)
// - 132: production.set_conversion (CSetProductionLineConvertCommand: stockpile conversion toggle)
// - 133: mio.set_policy (CAttachPolicyToIndustrialOrgCommand: AAT MIO policy attach/detach)
// Strictly gated on exact 1.20.1.0 SHA256; unknown builds fail closed.

// ============================================================================
// 1. Command Power Combat Abilities (opcode 127)
// ============================================================================
static bool Ability1201Ready() {
    if (!AgentVersion120x(g_sha.c_str()) || !ArmyLeaderBindings() || !ResearchBindings()) return false;
    DWORD vt = 0;
    if (!ResearchType(vt, ".?AVCTriggerAbilityCommand@@") || vt != A1201(0x2a17d28u)) return false;
    if (!ResearchType(vt, ".?AVCAbilityDatabase@@") || vt != A1201(0x2860570u)) return false;
    if (!ResearchType(vt, ".?AVCAbility@@") || vt != A1201(0x2a06188u)) return false;
    const DWORD funcs[] = {
        A1201(kRva1201_AbilityActivateCmdCtor), A1201(0x11f7760u), A1201(0x11ec010u), A1201(kRva1201_AbilityIsAllowed), A1201(kRva1201_AbilityCanActivate),
        A1201(kRva1201_AbilityGetActiveState), A1201(kRva1201_AbilityGetCost), A1201(kRva1201_ScopeInit), A1201(kRva1201_ScopeDtor), A1201(kRva1201_ScopeSetCountry), A1201(kRva1201_ScopeSetLeader), A1201(kRva1201_OperatorNew)
    };
    for (DWORD fn : funcs) {
        if (!TimeCode(fn, 12)) return false;
    }
    return true;
}

static bool AbilityCheckPod(uintptr_t countryObj, uint32_t countryId, uintptr_t leaderObj, uintptr_t abilityPtr,
                            int* outAllowed, int* outCanAct, int* outActive, int* outOnCd, int* outElapsed, int64_t* outCost) {
    *outAllowed = *outCanAct = *outActive = *outOnCd = 0;
    *outElapsed = -1;
    *outCost = 0;
    if (!countryObj || !leaderObj || !abilityPtr) return false;
    __try {
        __declspec(align(16)) unsigned char scope[512] = {};
        __declspec(align(16)) unsigned char parentScope[512] = {};
        ((void(__fastcall*)(void*))(g_base + A1201(kRva1201_ScopeInit)))(scope);
        ((void(__fastcall*)(void*, void*, unsigned char))(g_base + A1201(kRva1201_ScopeSetLeader)))(scope, (void*)leaderObj, 1);
        uint32_t cid = countryId;
        ((void(__fastcall*)(void*, const uint32_t*, unsigned char))(g_base + A1201(kRva1201_ScopeSetCountry)))(scope, &cid, 0);
        ((void(__fastcall*)(void*))(g_base + A1201(kRva1201_ScopeInit)))(parentScope);
        ((void(__fastcall*)(void*, const uint32_t*, unsigned char))(g_base + A1201(kRva1201_ScopeSetCountry)))(parentScope, &cid, 1);
        *(void**)(scope + 0x20u) = parentScope;
        *(void**)(scope + 0x18u) = scope;
        *outAllowed = ((unsigned char(__fastcall*)(void*, void*))(g_base + A1201(kRva1201_AbilityIsAllowed)))((void*)abilityPtr, scope) ? 1 : 0;
        if (*outAllowed) {
            *outCanAct = ((unsigned char(__fastcall*)(void*, void*, void*, void*))(g_base + A1201(kRva1201_AbilityCanActivate)))(
                (void*)countryObj, (void*)abilityPtr, scope, nullptr) ? 1 : 0;
            ((int64_t*(__fastcall*)(void*, int64_t*, void*))(g_base + A1201(kRva1201_AbilityGetCost)))((void*)abilityPtr, outCost, scope);
        }
        unsigned char cd = 0;
        int32_t el = -1;
        *outActive = ((unsigned char(__fastcall*)(void*, void*, void*, unsigned char*, int32_t*))(g_base + A1201(kRva1201_AbilityGetActiveState)))(
            (void*)countryObj, (void*)abilityPtr, scope, &cd, &el) ? 1 : 0;
        *outOnCd = cd ? 1 : 0;
        *outElapsed = el;
        ((void(__fastcall*)(void*))(g_base + A1201(kRva1201_ScopeDtor)))(parentScope);
        ((void(__fastcall*)(void*))(g_base + A1201(kRva1201_ScopeDtor)))(scope);
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

static int AbilitySubmitCmdPod(uintptr_t abilityPtr, uint32_t countryId, uint64_t leaderRef, unsigned char bCancel) {
    __try {
        void* mem = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x78u);
        if (!mem) return 0;
        uint32_t cid = countryId;
        uint64_t ref = leaderRef;
        struct RefArr { uint64_t* data; uint32_t cap; uint32_t count; uintptr_t alloc; } arr = { &ref, 1, 1, 0 };
        typedef void* (__fastcall* CtorFn)(void*, const void*, const uint32_t*, const void*, unsigned char);
        void* cmd = ((CtorFn)(g_base + A1201(kRva1201_AbilityActivateCmdCtor)))(mem, (const void*)abilityPtr, &cid, &arr, bCancel);
        return OfficerCommandQueueSubmit(cmd, A1201(0x2a17d28u)) ? 1 : 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static bool AbilityReadArmyAbilities(std::vector<std::pair<unsigned, uintptr_t>>& out) {
    out.clear();
    uintptr_t db = 0, data = 0; unsigned cap = 0, cnt = 0;
    if (!Ptr(g_base + A1201(kRva1201_GlobalAbilityDb), db) || !db || !ResearchObject(db, A1201(0x2860570u))) return false;
    // m_ByType[0] (army_leader abilities) at db + 0x40
    if (!Ptr((void*)(db + 0x40u), data) || !Read((void*)(db + 0x48u), &cap, 4) ||
        !Read((void*)(db + 0x4cu), &cnt, 4) || cnt > 128 || cap < cnt || (cnt && !data)) return false;
    for (unsigned i = 0; i < cnt; ++i) {
        uintptr_t ab = 0; unsigned char valid = 0;
        if (!Ptr((void*)(data + (size_t)i * 8), ab) || !ab || !ResearchObject(ab, A1201(0x2a06188u))) continue;
        if (!Read((void*)(ab + 0x10u), &valid, 1) || !valid) continue;
        out.push_back({ i, ab });
    }
    return true;
}

static uint64_t g_abLeaderRef = 0;
static uintptr_t g_abPtr = 0;
static unsigned g_abWantCancel = 0;

static int MilitaryActivateAbility(unsigned leaderIdx, unsigned abilityPacked) {
    // leaderIdx: 1-based index into ArmyLeaderRoster; abilityPacked: low 16-bit = ability index in m_ByType[0], bit 16 = cancel flag
    MilitaryView view;
    std::vector<ArmyLeaderRow> leaders;
    std::vector<std::pair<unsigned, uintptr_t>> abs;
    if (!Ability1201Ready() || !NativeAdapter_TimeCanControl() || !MilitaryRead(view) ||
        !ArmyLeaderRoster(view, leaders) || !AbilityReadArmyAbilities(abs) ||
        !leaderIdx || leaderIdx > leaders.size()) return 0;

    unsigned abIdx = abilityPacked & 0xffffu;
    unsigned char bCancel = (abilityPacked & 0x10000u) ? 1u : 0u;
    uintptr_t abPtr = 0;
    for (const auto& p : abs) {
        if (p.first == abIdx) { abPtr = p.second; break; }
    }
    if (!abPtr) return 0;

    const ArmyLeaderRow& lr = leaders[leaderIdx - 1];
    if (!lr.army) return 0; // Must command an army or army group

    int allowed = 0, canAct = 0, active = 0, onCd = 0, elapsed = -1;
    int64_t costRaw = 0;
    if (!AbilityCheckPod(view.own.owner, view.own.country, lr.object, abPtr, &allowed, &canAct, &active, &onCd, &elapsed, &costRaw)) return 0;
    if (!bCancel) {
        if (!allowed || !canAct || active) return 0;
    } else {
        unsigned char cancelable = 0;
        if (!active || !Read((void*)(abPtr + 0x2e8u), &cancelable, 1) || !cancelable) return 0;
    }

    g_abLeaderRef = lr.id;
    g_abPtr = abPtr;
    g_abWantCancel = bCancel;
    return AbilitySubmitCmdPod(abPtr, view.own.country, lr.id, bCancel);
}

static int MilitaryAbilityActivatedCheck() {
    MilitaryView view;
    std::vector<ArmyLeaderRow> leaders;
    if (!Ability1201Ready() || !g_abLeaderRef || !g_abPtr || !MilitaryRead(view) || !ArmyLeaderRoster(view, leaders)) return -1;
    for (const auto& lr : leaders) {
        if (lr.id != g_abLeaderRef) continue;
        int allowed = 0, canAct = 0, active = 0, onCd = 0, elapsed = -1;
        int64_t costRaw = 0;
        if (!AbilityCheckPod(view.own.owner, view.own.country, lr.object, g_abPtr, &allowed, &canAct, &active, &onCd, &elapsed, &costRaw)) return -1;
        if (g_abWantCancel) return active ? 0 : 1;
        return active ? 1 : 0;
    }
    return -1;
}

static void LeaderAbilitiesJson(FILE* f, const MilitaryView& view, const ArmyLeaderRow& lr) {
    if (!Ability1201Ready() || !lr.army) return;
    std::vector<std::pair<unsigned, uintptr_t>> abs;
    if (!AbilityReadArmyAbilities(abs)) return;
    fprintf(f, ",\"abilities\":[");
    bool first = true;
    for (const auto& p : abs) {
        int allowed = 0, canAct = 0, active = 0, onCd = 0, elapsed = -1;
        int64_t costRaw = 0;
        if (!AbilityCheckPod(view.own.owner, view.own.country, lr.object, p.second, &allowed, &canAct, &active, &onCd, &elapsed, &costRaw)) continue;
        if (!allowed && !active && !onCd) continue;
        std::string akey;
        if (!DesignerReadCString(p.second + 0x70u, akey) || akey.empty()) continue;
        int32_t durH = 0, cdH = 0;
        Read((void*)(p.second + 0xa8u), &durH, 4);
        Read((void*)(p.second + 0xacu), &cdH, 4);
        fprintf(f, "%s{\"index\":%u,\"key\":", first ? "" : ",", p.first);
        first = false;
        ResearchJsonString(f, akey);
        fprintf(f, ",\"cp_cost\":%.2f,\"can_activate\":%s,\"active\":%s,\"on_cooldown\":%s,\"duration_hours\":%d,\"cooldown_hours\":%d}",
                (double)costRaw / 100000.0, canAct ? "true" : "false", active ? "true" : "false", onCd ? "true" : "false", durH, cdH);
    }
    fprintf(f, "]");
}

// ============================================================================
// 2. Cancel Queued Division Training Lines (opcode 128)
// ============================================================================
static bool CancelTraining1201Ready() {
    if (!AgentVersion120x(g_sha.c_str()) || !TrainingBindings()) return false;
    DWORD vt = 0;
    if (!ResearchType(vt, ".?AVCRemoveConveyorCommand@@") || vt != A1201(0x2ac53a0u)) return false;
    if (!ResearchType(vt, ".?AVCRemoveConveyorLineCommand@@") || vt != A1201(0x2ac55e0u)) return false;
    return TimeCode(A1201(kRva1201_CancelTrainGroupCmdCtor), 12) && TimeCode(A1201(0x1c34e40u), 12) &&
           TimeCode(A1201(kRva1201_CancelTrainItemCmdCtor), 12) && TimeCode(A1201(0x1c350a0u), 12) && TimeCode(A1201(kRva1201_OperatorNew), 12);
}

static int CancelTrainingSubmitPod(uintptr_t targetObj, bool isLine) {
    __try {
        void* mem = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x30u);
        if (!mem) return 0;
        void* cmd = isLine
            ? ((void*(__fastcall*)(void*, void*))(g_base + A1201(kRva1201_CancelTrainItemCmdCtor)))(mem, (void*)targetObj)
            : ((void*(__fastcall*)(void*, void*))(g_base + A1201(kRva1201_CancelTrainGroupCmdCtor)))(mem, (void*)targetObj);
        return OfficerCommandQueueSubmit(cmd, isLine ? A1201(0x2ac55e0u) : A1201(0x2ac53a0u)) ? 1 : 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static uint64_t g_cancelTrainTargetId = 0;
static bool g_cancelTrainIsLine = false;

static int MilitaryCancelTraining(unsigned conveyorIndex, unsigned lineIndexPlusOne) {
    // conveyorIndex: 0-based index in deployment conveyors; lineIndexPlusOne: 0 = remove entire conveyor, >=1 = remove line (lineIndexPlusOne - 1)
    ResearchView own;
    uintptr_t depStatus = 0, cData = 0; unsigned cCnt = 0;
    if (!CancelTraining1201Ready() || !NativeAdapter_TimeCanControl() || !TrainingCurrent(own, depStatus) ||
        !TrainingCount(depStatus, cCnt) || conveyorIndex >= cCnt || !Ptr((void*)(depStatus + 0x48u), cData) || !cData) return 0;
    uintptr_t convObj = 0;
    if (!Ptr((void*)(cData + (size_t)conveyorIndex * 8), convObj) || !convObj || !ResearchObject(convObj, A1201(0x29df758u))) return 0;

    // Verify conveyor belongs to own.country via template (convObj+0x20) -> country (+0x1ec)
    uintptr_t tmplPtr = 0; unsigned tmplCountry = 0;
    if (!Ptr((void*)(convObj + 0x20u), tmplPtr) || !tmplPtr || !Read((void*)(tmplPtr + 0x1ecu), &tmplCountry, 4) || tmplCountry != own.country) {
        return 0;
    }

    if (lineIndexPlusOne == 0) {
        uint64_t cid = 0;
        if (!Read((void*)(convObj + 8), &cid, 8) || !cid) return 0;
        g_cancelTrainTargetId = cid;
        g_cancelTrainIsLine = false;
        return CancelTrainingSubmitPod(convObj, false);
    }
    uintptr_t lData = 0; unsigned lCap = 0, lCnt = 0;
    unsigned li = lineIndexPlusOne - 1u;
    if (!Ptr((void*)(convObj + 0x78u), lData) || !Read((void*)(convObj + 0x80u), &lCap, 4) ||
        !Read((void*)(convObj + 0x84u), &lCnt, 4) || li >= lCnt || lCnt > 1024 || lCap < lCnt) return 0;
    uintptr_t lineObj = 0; uint64_t lid = 0;
    if (!Ptr((void*)(lData + (size_t)li * 8), lineObj) || !lineObj || !ResearchObject(lineObj, A1201(0x29df700u)) ||
        !Read((void*)(lineObj + 8), &lid, 8) || !lid) return 0;
    g_cancelTrainTargetId = lid;
    g_cancelTrainIsLine = true;
    return CancelTrainingSubmitPod(lineObj, true);
}

static int MilitaryTrainingCancelledCheck() {
    ResearchView own;
    uintptr_t depStatus = 0, cData = 0; unsigned cCnt = 0;
    if (!CancelTraining1201Ready() || !g_cancelTrainTargetId || !TrainingCurrent(own, depStatus) || !TrainingCount(depStatus, cCnt)) return -1;
    if (cCnt && !Ptr((void*)(depStatus + 0x48u), cData)) return -1;
    for (unsigned i = 0; i < cCnt; ++i) {
        uintptr_t conv = 0; uint64_t cid = 0;
        if (!Ptr((void*)(cData + (size_t)i * 8), conv) || !conv) continue;
        if (!g_cancelTrainIsLine) {
            if (Read((void*)(conv + 8), &cid, 8) && cid == g_cancelTrainTargetId) return 0;
        } else {
            uintptr_t lData = 0; unsigned lCnt = 0;
            if (!Ptr((void*)(conv + 0x78u), lData) || !Read((void*)(conv + 0x84u), &lCnt, 4) || lCnt > 1024) continue;
            for (unsigned j = 0; j < lCnt; ++j) {
                uintptr_t ln = 0; uint64_t lid = 0;
                if (Ptr((void*)(lData + (size_t)j * 8), ln) && ln && Read((void*)(ln + 8), &lid, 8) && lid == g_cancelTrainTargetId) return 0;
            }
        }
    }
    return 1;
}

// ============================================================================
// 3. Duplicate Division Template (opcode 129, 0 Army XP clone)
// ============================================================================
static bool TemplateDuplicate1201Ready() {
    if (!AgentVersion120x(g_sha.c_str()) || !TrainingBindings()) return false;
    DWORD vt = 0;
    if (!ResearchType(vt, ".?AVCCreateDivisionTemplateCommand@@") || vt != A1201(0x2a2bc98u)) return false;
    return TimeCode(A1201(kRva1201_TemplateDuplicateCmdCtor), 12) && TimeCode(A1201(0x1c31350u), 12) &&
           TimeCode(A1201(kRva1201_TemplateDataCopyCtor), 12) && TimeCode(A1201(kRva1201_TemplateDataDtor), 12) &&
           TimeCode(A1201(kRva1201_StringAssign), 12) && TimeCode(A1201(kRva1201_OperatorNew), 12) && TimeCode(A1201(kRva1201_OperatorDelete), 12);
}

static int TemplateDuplicateSubmitPod(uintptr_t srcRefTemplate, uint32_t countryId, const char* newName, size_t newNameLen) {
    __try {
        void* dataBuf = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x248u);
        if (!dataBuf) return 0;
        ((void*(__fastcall*)(void*, const void*))(g_base + A1201(kRva1201_TemplateDataCopyCtor)))(dataBuf, (const void*)(srcRefTemplate + 0x18u));
        // Set new unique ASCII name on CDivisionTemplateData::m_Name (dataBuf + 0x08)
        ((void*(__fastcall*)(void*, const char*, size_t))(g_base + A1201(kRva1201_StringAssign)))((BYTE*)dataBuf + 8, newName, newNameLen);
        void* cmdMem = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x290u);
        if (!cmdMem) {
            ((void(__fastcall*)(void*))(g_base + A1201(kRva1201_TemplateDataDtor)))(dataBuf);
            ((void(__fastcall*)(void*, size_t))(g_base + A1201(kRva1201_OperatorDelete)))(dataBuf, 0x248u);
            return 0;
        }
        uint32_t cid = countryId;
        typedef void* (__fastcall* CtorFn)(void*, const void*, int64_t, const uint32_t*, const void*);
        void* cmd = ((CtorFn)(g_base + A1201(kRva1201_TemplateDuplicateCmdCtor)))(cmdMem, dataBuf, 0ll, &cid, (const void*)srcRefTemplate);
        ((void(__fastcall*)(void*))(g_base + A1201(kRva1201_TemplateDataDtor)))(dataBuf);
        ((void(__fastcall*)(void*, size_t))(g_base + A1201(kRva1201_OperatorDelete)))(dataBuf, 0x248u);
        return OfficerCommandQueueSubmit(cmd, A1201(0x2a2bc98u)) ? 1 : 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static unsigned g_dupTmplBeforeCnt = 0;

static int MilitaryTemplateDuplicate(unsigned srcTemplateIndex) {
    ResearchView own;
    std::vector<TrainingTemplate> tmpls;
    if (!TemplateDuplicate1201Ready() || !NativeAdapter_TimeCanControl() || !ResearchCurrent(own) ||
        !TrainingTemplates(own, tmpls) || srcTemplateIndex >= tmpls.size()) return 0;
    uintptr_t srcObj = tmpls[srcTemplateIndex].object;
    if (!srcObj || !ResearchObject(srcObj, A1201(0x29d0f80u))) return 0;
    // Reject locked templates (data+0x1e0 -> srcObj+0x1f8 == 3)
    int32_t lockSt = 0;
    if (Read((void*)(srcObj + 0x1f8u), &lockSt, 4) && lockSt == 3) return 0;
    std::string baseName = tmpls[srcTemplateIndex].name;
    if (baseName.empty()) baseName = "Template";
    std::string newName = baseName.substr(0, 42) + " Copy " + std::to_string(tmpls.size());
    g_dupTmplBeforeCnt = (unsigned)tmpls.size();
    return TemplateDuplicateSubmitPod(srcObj, own.country, newName.c_str(), newName.size());
}

static int MilitaryTemplateDuplicatedCheck() {
    ResearchView own;
    std::vector<TrainingTemplate> tmpls;
    if (!TemplateDuplicate1201Ready() || !ResearchCurrent(own) || !TrainingTemplates(own, tmpls)) return -1;
    return tmpls.size() > g_dupTmplBeforeCnt ? 1 : 0;
}

// ============================================================================
// 4. General & Field Marshal Trait Assignment (opcode 130)
// ============================================================================
static bool LeaderTrait1201Ready() {
    if (!AgentVersion120x(g_sha.c_str()) || !ArmyLeaderBindings()) return false;
    DWORD vt = 0;
    if (!ResearchType(vt, ".?AVCLearnTraitCommand@@") || vt != A1201(0x2a8b4c0u)) return false;
    if (!ResearchType(vt, ".?AVCUnitLeaderDatabase@@") || vt != A1201(0x29c75c0u)) return false;
    return TimeCode(A1201(kRva1201_LeaderLearnTraitCmdCtor), 12) && TimeCode(A1201(0x18e1b00u), 12) &&
           TimeCode(A1201(kRva1201_LeaderGetTraitSlots), 12) && TimeCode(A1201(kRva1201_LeaderCanLearnTrait), 12) && TimeCode(A1201(kRva1201_OperatorNew), 12);
}

static int LeaderTraitSlotsPod(uintptr_t leaderObj) {
    if (!leaderObj) return 0;
    __try {
        return ((int32_t(__fastcall*)(void*))(g_base + A1201(kRva1201_LeaderGetTraitSlots)))((void*)leaderObj);
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static bool LeaderTraitCanLearnPod(uintptr_t traitPtr, uintptr_t leaderObj) {
    if (!traitPtr || !leaderObj) return false;
    __try {
        return ((unsigned char(__fastcall*)(const void*, void*, void*))(g_base + A1201(kRva1201_LeaderCanLearnTrait)))(
            (const void*)traitPtr, (void*)leaderObj, nullptr) != 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

static int LeaderTraitSubmitPod(uintptr_t leaderObj, uintptr_t traitPtr) {
    __try {
        void* mem = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x38u);
        if (!mem) return 0;
        void* cmd = ((void*(__fastcall*)(void*, void*, const void*))(g_base + A1201(kRva1201_LeaderLearnTraitCmdCtor)))(
            mem, (void*)leaderObj, (const void*)traitPtr);
        return OfficerCommandQueueSubmit(cmd, A1201(0x2a8b4c0u)) ? 1 : 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static void LeaderLearnableTraitsJson(FILE* f, const MilitaryView& view, const ArmyLeaderRow& lr) {
    if (!LeaderTrait1201Ready()) return;
    int slots = LeaderTraitSlotsPod(lr.object);
    int64_t cpRaw = 0, costRaw = 1500000;
    Read((void*)(view.own.owner + 0x1f0u), &cpRaw, 8);
    Read(g_base + A1201(kRva1201_GlobalLeaderTraitCost), &costRaw, 8);
    fprintf(f, ",\"available_trait_slots\":%d,\"trait_cp_cost\":%.1f,\"learnable_traits\":[", slots, (double)costRaw / 100000.0);
    uintptr_t db = 0, tData = 0; unsigned tCap = 0, tCnt = 0;
    if (slots > 0 && Ptr(g_base + A1201(kRva1201_GlobalLeaderTraitDb), db) && db && ResearchObject(db, A1201(0x29c75c0u))) {
        size_t arrOff = 0x70u + (size_t)lr.rank * 0x18u;
        if (Ptr((void*)(db + arrOff), tData) && Read((void*)(db + arrOff + 8), &tCap, 4) &&
            Read((void*)(db + arrOff + 12), &tCnt, 4) && tCnt <= 256 && tCap >= tCnt && (!tCnt || tData)) {
            bool first = true;
            for (unsigned i = 0; i < tCnt; ++i) {
                uintptr_t tp = 0; int32_t ttype = 0;
                if (!Ptr((void*)(tData + (size_t)i * 8), tp) || !tp || !Read((void*)(tp + 0x920u), &ttype, 4)) continue;
                if (ttype != 4 && ttype != 5) continue;
                if (!LeaderTraitCanLearnPod(tp, lr.object)) continue;
                std::string tkey;
                if (!ArmyLeaderText(tp + 0x10u, tkey) || tkey.empty()) continue;
                fprintf(f, "%s{\"index\":%u,\"key\":", first ? "" : ",", i);
                first = false;
                ResearchJsonString(f, tkey);
                fprintf(f, ",\"affordable\":%s}", cpRaw >= costRaw ? "true" : "false");
            }
        }
    }
    fprintf(f, "]");
}

static uint64_t g_learnTraitLeaderId = 0;
static std::string g_learnTraitKey;

static int MilitaryLeaderLearnTrait(unsigned leaderIdx, unsigned traitPoolIndex) {
    MilitaryView view;
    std::vector<ArmyLeaderRow> leaders;
    if (!LeaderTrait1201Ready() || !NativeAdapter_TimeCanControl() || !MilitaryRead(view) ||
        !ArmyLeaderRoster(view, leaders) || !leaderIdx || leaderIdx > leaders.size()) return 0;
    const ArmyLeaderRow& lr = leaders[leaderIdx - 1];
    if (LeaderTraitSlotsPod(lr.object) <= 0) return 0;
    int64_t cpRaw = 0, costRaw = 1500000;
    Read((void*)(view.own.owner + 0x1f0u), &cpRaw, 8);
    Read(g_base + A1201(kRva1201_GlobalLeaderTraitCost), &costRaw, 8);
    if (cpRaw < costRaw) return 0;

    uintptr_t db = 0, tData = 0; unsigned tCnt = 0;
    size_t arrOff = 0x70u + (size_t)lr.rank * 0x18u;
    if (!Ptr(g_base + A1201(kRva1201_GlobalLeaderTraitDb), db) || !db || !Ptr((void*)(db + arrOff), tData) ||
        !Read((void*)(db + arrOff + 12), &tCnt, 4) || traitPoolIndex >= tCnt) return 0;
    uintptr_t tp = 0; int32_t ttype = 0; std::string tkey;
    if (!Ptr((void*)(tData + (size_t)traitPoolIndex * 8), tp) || !tp ||
        !Read((void*)(tp + 0x920u), &ttype, 4) || (ttype != 4 && ttype != 5)) return 0;
    if (!LeaderTraitCanLearnPod(tp, lr.object) || !ArmyLeaderText(tp + 0x10u, tkey) || tkey.empty()) return 0;
    g_learnTraitLeaderId = lr.id;
    g_learnTraitKey = tkey;
    return LeaderTraitSubmitPod(lr.object, tp);
}

static int MilitaryLeaderTraitLearnedCheck() {
    MilitaryView view;
    std::vector<ArmyLeaderRow> leaders;
    if (!LeaderTrait1201Ready() || !g_learnTraitLeaderId || g_learnTraitKey.empty() ||
        !MilitaryRead(view) || !ArmyLeaderRoster(view, leaders)) return -1;
    for (const auto& lr : leaders) {
        if (lr.id == g_learnTraitLeaderId) {
            return (std::find(lr.traits.begin(), lr.traits.end(), g_learnTraitKey) != lr.traits.end()) ? 1 : 0;
        }
    }
    return -1;
}

// ============================================================================
// 5. Production In-Place Variant Swap (opcode 131) & Conversion Toggle (opcode 132)
// ============================================================================
static bool ProdSwapConvert1201Ready() {
    if (!AgentVersion120x(g_sha.c_str()) || !ProductionBindings()) return false;
    DWORD vt = 0;
    if (!ResearchType(vt, ".?AVCSetProductionLineCommand@@") || vt != A1201(0x2a14d28u)) return false;
    if (!ResearchType(vt, ".?AVCSetProductionLineConvertCommand@@") || vt != A1201(0x2a15028u)) return false;
    return TimeCode(A1201(kRva1201_ProdSwapVariantCmdCtor), 12) && TimeCode(A1201(0x11f6480u), 12) &&
           TimeCode(A1201(kRva1201_ProdSetConversionCmdCtor), 12) && TimeCode(A1201(0x11f6520u), 12) &&
           TimeCode(A1201(kRva1201_ProdLineCanConvert), 12) && TimeCode(A1201(kRva1201_OperatorNew), 12);
}

static bool ProdLineCanConvertPod(uintptr_t lineObj) {
    if (!lineObj) return false;
    __try {
        return ((unsigned char(__fastcall*)(void*))(g_base + A1201(kRva1201_ProdLineCanConvert)))((void*)lineObj) != 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

static int ProdSwapSubmitPod(uintptr_t lineObj, uintptr_t newVariantObj) {
    __try {
        void* mem = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x38u);
        if (!mem) return 0;
        void* cmd = ((void*(__fastcall*)(void*, void*, void*))(g_base + A1201(kRva1201_ProdSwapVariantCmdCtor)))(mem, (void*)lineObj, (void*)newVariantObj);
        return OfficerCommandQueueSubmit(cmd, A1201(0x2a14d28u)) ? 1 : 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static int ProdConvertSubmitPod(uintptr_t lineObj, unsigned char enable) {
    __try {
        void* mem = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x38u);
        if (!mem) return 0;
        void* cmd = ((void*(__fastcall*)(void*, void*, unsigned char))(g_base + A1201(kRva1201_ProdSetConversionCmdCtor)))(mem, (void*)lineObj, enable);
        return OfficerCommandQueueSubmit(cmd, A1201(0x2a15028u)) ? 1 : 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static void ProductionLineConvertJson(FILE* f, uintptr_t lineObj) {
    if (!ProdSwapConvert1201Ready() || !lineObj) return;
    unsigned char conv = 0; int32_t srcCnt = 0;
    Read((void*)(lineObj + 0xecu), &conv, 1);
    Read((void*)(lineObj + 0x7cu), &srcCnt, 4);
    bool canConv = ProdLineCanConvertPod(lineObj);
    fprintf(f, ",\"converting\":%s,\"can_convert\":%s,\"has_convertible_stockpile\":%s",
            conv ? "true" : "false", canConv ? "true" : "false", srcCnt > 0 ? "true" : "false");
}

static unsigned g_swapLineIdx = 0;
static uintptr_t g_swapTargetVar = 0;
static unsigned g_convLineIdx = 0;
static unsigned char g_convWant = 0;

static int ProductionSwapVariant(unsigned lineIndex, unsigned variantChoiceIndex) {
    ConstructionView view;
    uintptr_t lineObj = 0, curVar = 0, newVar = 0, vData = 0;
    unsigned vCnt = 0;
    if (!ProdSwapConvert1201Ready() || !NativeAdapter_TimeCanControl() || !ProductionCurrent(view) ||
        !ProductionLine(view, lineIndex, lineObj)) return 0;
    if (!Ptr((void*)(view.production + 0xa0u), vData) || !Read((void*)(view.production + 0xacu), &vCnt, 4) ||
        variantChoiceIndex >= vCnt || vCnt > 4096) return 0;
    if (!Ptr((void*)(vData + (size_t)variantChoiceIndex * 8), newVar) || !newVar) return 0;
    bool sup = false;
    if (!ProductionNewVariantSupported(newVar, sup) || !sup) return 0;
    Ptr((void*)(lineObj + 0x88u), curVar);
    if (curVar == newVar) return 0;
    g_swapLineIdx = lineIndex;
    g_swapTargetVar = newVar;
    return ProdSwapSubmitPod(lineObj, newVar);
}

static int ProductionVariantSwappedCheck() {
    ConstructionView view;
    uintptr_t lineObj = 0, curVar = 0;
    if (!ProdSwapConvert1201Ready() || !ProductionCurrent(view) || !ProductionLine(view, g_swapLineIdx, lineObj)) return -1;
    Ptr((void*)(lineObj + 0x88u), curVar);
    return (curVar == g_swapTargetVar) ? 1 : 0;
}

static int ProductionSetConversion(unsigned lineIndex, unsigned enable) {
    ConstructionView view;
    uintptr_t lineObj = 0;
    if (!ProdSwapConvert1201Ready() || !NativeAdapter_TimeCanControl() || !ProductionCurrent(view) ||
        enable > 1 || !ProductionLine(view, lineIndex, lineObj)) return 0;
    if (!ProdLineCanConvertPod(lineObj)) return 0;
    unsigned char cur = 0; int32_t srcCnt = 0;
    Read((void*)(lineObj + 0xecu), &cur, 1);
    Read((void*)(lineObj + 0x7cu), &srcCnt, 4);
    if ((cur != 0) == (enable != 0)) return 0;
    if (enable && srcCnt <= 0) return 0;
    g_convLineIdx = lineIndex;
    g_convWant = (unsigned char)enable;
    return ProdConvertSubmitPod(lineObj, (unsigned char)enable);
}

static int ProductionConversionSetCheck() {
    ConstructionView view;
    uintptr_t lineObj = 0; unsigned char cur = 0;
    if (!ProdSwapConvert1201Ready() || !ProductionCurrent(view) || !ProductionLine(view, g_convLineIdx, lineObj)) return -1;
    Read((void*)(lineObj + 0xecu), &cur, 1);
    return ((cur != 0) == (g_convWant != 0)) ? 1 : 0;
}

// ============================================================================
// 6. AAT MIO Policy Assignment (opcode 133)
// ============================================================================
static bool MioPolicy1201Ready() {
    if (!MioTraits1201Ready()) return false;
    DWORD vt = 0;
    if (!ResearchType(vt, ".?AVCAttachPolicyToIndustrialOrgCommand@@") || vt != A1201(0x29e9490u)) return false;
    return TimeCode(A1201(kRva1201_MioSetPolicyCmdCreate), 12) && TimeCode(A1201(0x1a35dd0u), 12) && TimeCode(A1201(kRva1201_MioPolicyLookup), 12) &&
           TimeCode(A1201(kRva1201_MioPolicyGetCooldownDays), 12) && TimeCode(A1201(kRva1201_MioPolicyGetPpCost), 12) && TimeCode(A1201(kRva1201_MioPolicyIsVisible), 12) && TimeCode(A1201(kRva1201_MioPolicyCanAttach), 12);
}

static bool MioPolicyMetaPod(uintptr_t org, uint32_t polTok, int* outVis, int* outCanAttach, int* outPpCost, int* outCdDays) {
    *outVis = *outCanAttach = 0; *outPpCost = 0; *outCdDays = 0;
    if (!org) return false;
    __try {
        *outCdDays = ((int32_t(__fastcall*)(void*))(g_base + A1201(kRva1201_MioPolicyGetCooldownDays)))((void*)org);
        if (polTok == 0x4c17u) return true;
        void* pPol = ((void*(__fastcall*)(void*, uint32_t))(g_base + A1201(kRva1201_MioPolicyLookup)))((void*)org, polTok);
        if (!pPol) return false;
        *outVis = ((unsigned char(__fastcall*)(void*, void*))(g_base + A1201(kRva1201_MioPolicyIsVisible)))(pPol, (void*)org) ? 1 : 0;
        if (*outVis) {
            *outPpCost = ((int32_t(__fastcall*)(void*, void*))(g_base + A1201(kRva1201_MioPolicyGetPpCost)))((void*)org, pPol);
            *outCanAttach = ((unsigned char(__fastcall*)(void*, void*, void*))(g_base + A1201(kRva1201_MioPolicyCanAttach)))((void*)org, pPol, nullptr) ? 1 : 0;
        }
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

static int MioPolicySubmitPod(uint32_t countryId, uint32_t polTok, uint64_t mioRef) {
    __try {
        void* cmd = ((void*(__fastcall*)())(g_base + A1201(kRva1201_MioSetPolicyCmdCreate)))();
        if (!cmd || !ResearchObject((uintptr_t)cmd, A1201(0x29e9490u))) return 0;
        *(uint32_t*)((BYTE*)cmd + 0x28u) = countryId;
        *(uint32_t*)((BYTE*)cmd + 0x2cu) = polTok;
        *(uint64_t*)((BYTE*)cmd + 0x30u) = mioRef;
        return OfficerCommandQueueSubmit(cmd, A1201(0x29e9490u)) ? 1 : 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static void MioPoliciesJson(FILE* f, uintptr_t org) {
    if (!MioPolicy1201Ready() || !org) return;
    uint32_t actTok = 0x4c17u;
    Read((void*)(org + 0x188u), &actTok, 4);
    std::string actKey;
    if (actTok != 0x4c17u) DesignerTokenToStr(actTok, actKey);
    int dummyVis = 0, dummyCan = 0, dummyCost = 0, cdDays = 0;
    MioPolicyMetaPod(org, 0x4c17u, &dummyVis, &dummyCan, &dummyCost, &cdDays);
    fprintf(f, ",\"active_policy\":");
    if (!actKey.empty()) ResearchJsonString(f, actKey); else fprintf(f, "null");
    fprintf(f, ",\"policy_cooldown_days\":%d,\"policies\":[", cdDays > 0 ? cdDays : 0);
    uintptr_t pData = 0; unsigned pCap = 0, pCnt = 0;
    if (Ptr((void*)(org + 0x170u), pData) && Read((void*)(org + 0x178u), &pCap, 4) &&
        Read((void*)(org + 0x17cu), &pCnt, 4) && pCnt <= 64 && pCap >= pCnt && (!pCnt || pData)) {
        bool fp = true;
        for (unsigned i = 0; i < pCnt; ++i) {
            uint32_t tok = 0; std::string pkey;
            if (!Read((void*)(pData + (size_t)i * 4), &tok, 4) || !tok || tok == 0x4c17u) continue;
            if (!DesignerTokenToStr(tok, pkey) || pkey.empty()) continue;
            int vis = 0, canAtt = 0, ppCost = 0, cd = 0;
            if (!MioPolicyMetaPod(org, tok, &vis, &canAtt, &ppCost, &cd) || !vis) continue;
            fprintf(f, "%s{\"index\":%u,\"key\":", fp ? "" : ",", i);
            fp = false;
            ResearchJsonString(f, pkey);
            fprintf(f, ",\"pp_cost\":%d,\"active\":%s,\"can_attach\":%s}",
                    ppCost, (tok == actTok) ? "true" : "false", canAtt ? "true" : "false");
        }
    }
    fprintf(f, "]");
}

static unsigned g_mioPolIdx = 0;
static uint32_t g_mioPolWantTok = 0x4c17u;

static int MioSetPolicy(unsigned mioIndex, unsigned policyIndexOrReset) {
    ConstructionView view;
    std::vector<uintptr_t> mios;
    if (!MioPolicy1201Ready() || !NativeAdapter_TimeCanControl() || !ProductionCurrent(view) ||
        !OfficerReadMioList(view.own.owner, mios) || mioIndex >= mios.size()) return 0;
    uintptr_t org = mios[mioIndex];
    if (!org || !ResearchObject(org, A1201(0x29e92b8u))) return 0;
    int av = 0, visM = 0, cap = 0; int32_t nextF = 0;
    if (!MioCallMetaPod(org, &av, &visM, &cap, &nextF) || !av || !visM) return 0;

    uint64_t mioRef = 0; uint32_t curTok = 0x4c17u, wantTok = 0x4c17u;
    Read((void*)(org + 8), &mioRef, 8);
    Read((void*)(org + 0x188u), &curTok, 4);
    if (!mioRef) return 0;

    if (policyIndexOrReset == 0xffffu) {
        int dv = 0, dc = 0, dcost = 0, cd = 0;
        if (curTok == 0x4c17u || !MioPolicyMetaPod(org, 0x4c17u, &dv, &dc, &dcost, &cd) || cd > 0) return 0;
        wantTok = 0x4c17u;
    } else {
        uintptr_t pData = 0; unsigned pCnt = 0;
        if (!Ptr((void*)(org + 0x170u), pData) || !Read((void*)(org + 0x17cu), &pCnt, 4) || policyIndexOrReset >= pCnt) return 0;
        if (!Read((void*)(pData + (size_t)policyIndexOrReset * 4), &wantTok, 4) || !wantTok || wantTok == curTok) return 0;
        int visP = 0, canAtt = 0, ppCost = 0, cd = 0;
        if (!MioPolicyMetaPod(org, wantTok, &visP, &canAtt, &ppCost, &cd) || !visP || !canAtt) return 0;
    }
    g_mioPolIdx = mioIndex;
    g_mioPolWantTok = wantTok;
    return MioPolicySubmitPod(view.own.country, wantTok, mioRef);
}

static int MioPolicySetCheck() {
    ConstructionView view;
    std::vector<uintptr_t> mios;
    if (!MioPolicy1201Ready() || !ProductionCurrent(view) || !OfficerReadMioList(view.own.owner, mios) || g_mioPolIdx >= mios.size()) return -1;
    uintptr_t org = mios[g_mioPolIdx];
    uint32_t curTok = 0x4c17u;
    if (!org || !Read((void*)(org + 0x188u), &curTok, 4)) return -1;
    return (curTok == g_mioPolWantTok) ? 1 : 0;
}

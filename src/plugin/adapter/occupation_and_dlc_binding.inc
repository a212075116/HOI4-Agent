// HOI4 1.20.1.0 native full-DLC bindings:
// 1. La Resistance Occupation Governance:
//    - occupation.observe (opcode 108): resistance/compliance/garrison/laws/templates per country & state
//    - occupation.set_law (opcode 109): CSetDefaultCountryOccupationPolicyCommand / CSetOccupationPolicyCommand
//    - occupation.set_garrison_template (opcode 110): CSetMainGarrisonTemplateCommand / CSetCountryGarrisonTemplateCommand
// 2. Arms Against Tyranny MIO Trait Unlocking:
//    - mio.observe (opcode 111): funds, level, unspent trait points, full trait tree + equipment bonuses
//    - mio.unlock_trait (opcode 112): CUnlockIndustrialOrganisationTrait
// 3. Gotterdammerung Special Projects Start & Pool/Breakthroughs:
//    - research.start_special_project (opcode 113): CStartProjectCommand + SpProjectsExtrasJson
// 4. By Blood Alone Balance of Power Readout:
//    - BalanceOfPowerJson (emitted inside politics.observe)
// Strictly gated on exact 1.20.1.0 build SHA256; unknown builds fail closed.

bool Occupation1201Ready() {
    if (!AgentVersion120x(g_sha.c_str()) || !ResearchBindings() || !TrainingBindings()) return false;
    DWORD vt = 0;
    if (!ResearchType(vt, ".?AVCResistance@@") || vt != A1201(0x29ff770u)) return false;
    if (!ResearchType(vt, ".?AVCCountryOccupationStatus@@") || vt != A1201(0x2a05bb8u)) return false;
    if (!ResearchType(vt, ".?AVCCountryOccupationData@@") || vt != A1201(0x2a05b68u)) return false;
    if (!ResearchType(vt, ".?AVCOccupationLawDatabase@@") || vt != A1201(0x279cc48u)) return false;
    if (!ResearchType(vt, ".?AVCOccupationLaw@@") || vt != A1201(0x29c0ec0u)) return false;
    if (!ResearchType(vt, ".?AVCSetDefaultCountryOccupationPolicyCommand@@") || vt != A1201(0x2a16ca8u)) return false;
    if (!ResearchType(vt, ".?AVCSetOccupationPolicyCommand@@") || vt != A1201(0x2a16d68u)) return false;
    if (!ResearchType(vt, ".?AVCSetMainGarrisonTemplateCommand@@") || vt != A1201(0x2a16ee8u)) return false;
    if (!ResearchType(vt, ".?AVCSetCountryGarrisonTemplateCommand@@") || vt != A1201(0x2a16fa8u)) return false;
    const DWORD funcs[] = {
        A1201(kRva1201_OccStateHasResistance), A1201(kRva1201_OccStatusTotalManpowerNeed), A1201(kRva1201_OccGarrisonManpowerFulfilled), A1201(kRva1201_OccCanSetLaw), A1201(0x107d410u),
        A1201(kRva1201_OccSetDefaultLawCmdCtor), A1201(kRva1201_OccSetDefaultLawCmdCheck), A1201(kRva1201_OccSetTargetLawCmdCtor), A1201(kRva1201_OccSetTargetLawCmdCheck),
        A1201(kRva1201_OccSetDefaultTmplCmdCtor), A1201(kRva1201_OccSetDefaultTmplCmdCheck), A1201(kRva1201_OccSetTargetTmplCmdCtor), A1201(kRva1201_OccSetTargetTmplCmdCheck),
        A1201(kRva1201_OperatorNew), A1201(kRva1201_OperatorDelete)
    };
    for (DWORD fn : funcs) {
        if (!TimeCode(fn, 12)) return false;
    }
    return true;
}

bool MioTraits1201Ready() {
    if (!AgentVersion120x(g_sha.c_str()) || !ProductionBindings()) return false;
    unsigned dlcBits = 0;
    if (!Read(g_base + A1201(kRva1201_GlobalDlcBitmask), &dlcBits, 4) || ((dlcBits & 0x400u) == 0)) return false;
    DWORD vt = 0;
    if (!ResearchType(vt, ".?AVCOrganisation@NIndustrialOrganisation@@") || vt != A1201(0x29e92b8u)) return false;
    if (!ResearchType(vt, ".?AVCUnlockIndustrialOrganisationTrait@@") || vt != A1201(0x29e93d0u)) return false;
    const DWORD funcs[] = {
        A1201(kRva1201_MioIsAvailable), A1201(kRva1201_MioIsVisible), A1201(kRva1201_MioHasCapacity), A1201(kRva1201_MioGetNextFunds), A1201(kRva1201_MioCanUnlockTrait),
        A1201(kRva1201_MioUnlockTraitCmdCreate), A1201(kRva1201_MioUnlockTraitCmdCheck), A1201(kRva1201_OperatorNew), A1201(kRva1201_OperatorDelete)
    };
    for (DWORD fn : funcs) {
        if (!TimeCode(fn, 12)) return false;
    }
    return true;
}

bool SpecialProjectStart1201Ready() {
    if (!AgentVersion120x(g_sha.c_str()) || !ResearchBindings()) return false;
    DWORD vt = 0;
    if (!ResearchType(vt, ".?AVCProgram@NProject@@") || vt != A1201(0x29f2dd0u)) return false;
    if (!ResearchType(vt, ".?AVCProgramStatus@NProject@@") || vt != A1201(0x29f2e28u)) return false;
    if (!ResearchType(vt, ".?AVCProject@NProject@@") || vt != A1201(0x2a041a0u)) return false;
    if (!ResearchType(vt, ".?AVCStartProjectCommand@@") || vt != A1201(0x2b0cb98u)) return false;
    const DWORD funcs[] = { A1201(kRva1201_SpProjectIsCompleted), A1201(kRva1201_SpProjectCanStart), A1201(kRva1201_SpStartProjectCmdCtor), A1201(kRva1201_SpStartProjectCmdCheck), A1201(kRva1201_OperatorNew), A1201(kRva1201_OperatorDelete) };
    for (DWORD fn : funcs) {
        if (!TimeCode(fn, 12)) return false;
    }
    return true;
}

// ============================================================================
// 1. La Resistance Occupation Governance (opcodes 108..110)
// ============================================================================
static bool OccReadMapPtrByU32(uintptr_t mapAddr, uint32_t targetKey, uintptr_t* outVal) {
    if (!outVal) return false;
    *outVal = 0;
    uintptr_t buckets = 0;
    unsigned count = 0, mask = 0;
    if (!Ptr((void*)(mapAddr + 8), buckets) || !buckets ||
        !Read((void*)(mapAddr + 0x10u), &count, 4) || !Read((void*)(mapAddr + 0x14u), &mask, 4) ||
        !count || mask > 65535u) return false;
    unsigned cap = mask + 1u;
    for (unsigned i = 0; i < cap; ++i) {
        unsigned char dist = 0;
        uint32_t k = 0;
        uintptr_t v = 0;
        if (!Read((void*)(buckets + (size_t)i * 0x18u + 4), &dist, 1)) break;
        if (dist == 0 || dist == 0xff) continue;
        if (Read((void*)(buckets + (size_t)i * 0x18u + 8), &k, 4) && k == targetKey &&
            Ptr((void*)(buckets + (size_t)i * 0x18u + 0x10u), v)) {
            *outVal = v;
            return true;
        }
    }
    return false;
}

static bool OccCallStateHelpersPod(uintptr_t statusPtr, uintptr_t resPtr, uintptr_t garPtr, int32_t* outTotalMpNeed, int* outHasRes, int32_t* outMpFulfilled) {
    __try {
        if (outTotalMpNeed && statusPtr) {
            *outTotalMpNeed = ((int32_t(__fastcall*)(void*))(g_base + A1201(kRva1201_OccStatusTotalManpowerNeed)))((void*)statusPtr);
        }
        if (outHasRes && resPtr) {
            *outHasRes = ((unsigned char(__fastcall*)(void*, unsigned char))(g_base + A1201(kRva1201_OccStateHasResistance)))((void*)resPtr, 1) ? 1 : 0;
        }
        if (outMpFulfilled && garPtr) {
            *outMpFulfilled = ((int32_t(__fastcall*)(void*))(g_base + A1201(kRva1201_OccGarrisonManpowerFulfilled)))((void*)(garPtr + 0x68u));
        }
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

static bool OccCallCanSetLawPod(uintptr_t occDataPtr, uintptr_t lawPtr) {
    if (!occDataPtr || !lawPtr) return false;
    __try {
        return ((unsigned char(__fastcall*)(void*, void*))(g_base + A1201(kRva1201_OccCanSetLaw)))((void*)occDataPtr, (void*)lawPtr) != 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

static bool OccReadLawKey(uintptr_t lawPtr, std::string& out) {
    out.clear();
    if (!lawPtr || !ResearchObject(lawPtr, A1201(0x29c0ec0u))) return false;
    return DesignerReadCString(lawPtr + 0x10u, out) && !out.empty();
}

static bool OccReadTemplateName(uintptr_t tmplPtr, std::string& out, uint64_t* outId) {
    out.clear();
    if (outId) *outId = 0;
    if (!tmplPtr || !ResearchObject(tmplPtr, TrainingRva(0x294f5b0, 0x29cc350))) return false;
    if (outId) Read((void*)(tmplPtr + 8), outId, 8);
    return DesignerReadCString(tmplPtr + 0x20u, out);
}

static bool OccupationJson(const char* path, uint64_t world, uint64_t revision) {
    ResearchView own;
    if (!path || !Occupation1201Ready() || !ResearchCurrent(own)) return false;
    uintptr_t statusPtr = 0;
    if (!Ptr((void*)(own.owner + 0xfd0u), statusPtr) || !statusPtr || !ResearchObject(statusPtr, A1201(0x2a05bb8u))) return false;

    uintptr_t defLawPtr = 0, mainTmplPtr = 0;
    Ptr((void*)(statusPtr + 0x118u), defLawPtr);
    Ptr((void*)(statusPtr + 0x78u), mainTmplPtr);
    if (!mainTmplPtr) Ptr((void*)(statusPtr + 0x80u), mainTmplPtr);
    std::string defLawKey, mainTmplName;
    uint64_t mainTmplId = 0;
    OccReadLawKey(defLawPtr, defLawKey);
    OccReadTemplateName(mainTmplPtr, mainTmplName, &mainTmplId);

    int32_t totalMpNeed = 0;
    OccCallStateHelpersPod(statusPtr, 0, 0, &totalMpNeed, nullptr, nullptr);

    // Read laws catalog from COccupationLawDatabase + 0x60
    struct OccLawRec { unsigned index = 0; uintptr_t ptr = 0; uint32_t id = 0; std::string key; bool isDef = false, isStart = false; };
    std::vector<OccLawRec> laws;
    uintptr_t lawDb = 0;
    if (Ptr(g_base + A1201(kRva1201_OccGlobalLawDb), lawDb) && lawDb && ResearchObject(lawDb, A1201(0x279cc48u))) {
        uintptr_t lData = 0; unsigned lCap = 0, lCnt = 0;
        if (Ptr((void*)(lawDb + 0x60u), lData) && Read((void*)(lawDb + 0x68u), &lCap, 4) &&
            Read((void*)(lawDb + 0x6cu), &lCnt, 4) && lCnt <= 64 && lCap >= lCnt && (!lCnt || lData)) {
            for (unsigned i = 0; i < lCnt; ++i) {
                uintptr_t lp = 0; std::string lk; uint32_t lid = 0;
                unsigned char bDef = 0, bStart = 0;
                if (!Ptr((void*)(lData + (size_t)i * 8), lp) || !OccReadLawKey(lp, lk)) continue;
                Read((void*)(lp + 8), &lid, 4);
                Read((void*)(lp + 0x2bcu), &bDef, 1);
                Read((void*)(lp + 0x2bdu), &bStart, 1);
                laws.push_back({ i, lp, lid, lk, bDef != 0, bStart != 0 });
            }
        }
    }

    // Owned division templates
    std::vector<TrainingTemplate> templates;
    TrainingTemplates(own, templates);

    FILE* f = nullptr;
    if (fopen_s(&f, path, "wb") || !f) return false;
    fprintf(f, "{\"available\":true,\"scope\":\"live_1201_occupation_governance\",\"country_id\":%u,\"world\":%llu,\"action_revision\":%llu",
            own.country, (unsigned long long)world, (unsigned long long)revision);
    fprintf(f, ",\"default_law\":");
    ResearchJsonString(f, defLawKey);
    fprintf(f, ",\"default_garrison_template\":{\"id\":\"%016llx\",\"name\":", (unsigned long long)mainTmplId);
    ResearchJsonString(f, mainTmplName);
    fprintf(f, "},\"total_garrison_manpower_need\":%d", totalMpNeed);

    // Emit laws catalog
    fprintf(f, ",\"laws\":[");
    for (size_t i = 0; i < laws.size(); ++i) {
        fprintf(f, "%s{\"index\":%u,\"id\":%u,\"key\":", i ? "," : "", laws[i].index, laws[i].id);
        ResearchJsonString(f, laws[i].key);
        fprintf(f, ",\"is_default\":%s,\"is_starting\":%s}", laws[i].isDef ? "true" : "false", laws[i].isStart ? "true" : "false");
    }
    fprintf(f, "],\"garrison_templates\":[");
    for (size_t i = 0; i < templates.size(); ++i) {
        fprintf(f, "%s{\"index\":%u,\"id\":\"%016llx\",\"name\":", i ? "," : "", (unsigned)i, (unsigned long long)templates[i].id);
        ResearchJsonString(f, templates[i].name);
        fprintf(f, ",\"manpower\":%d}", templates[i].manpower);
    }
    fprintf(f, "]");

    // Emit occupied_countries from CCountryOccupationStatus + 0x60
    fprintf(f, ",\"occupied_countries\":[");
    uintptr_t oData = 0; unsigned oCap = 0, oCnt = 0;
    if (Ptr((void*)(statusPtr + 0x60u), oData) && Read((void*)(statusPtr + 0x68u), &oCap, 4) &&
        Read((void*)(statusPtr + 0x6cu), &oCnt, 4) && oCnt <= 256 && oCap >= oCnt && (!oCnt || oData)) {
        bool fo = true;
        for (unsigned i = 0; i < oCnt; ++i) {
            uintptr_t od = 0, ocPtr = 0;
            if (!Ptr((void*)(oData + (size_t)i * 8), od) || !od || !ResearchObject(od, A1201(0x2a05b68u))) continue;
            if (!Ptr((void*)(od + 0x18u), ocPtr) || !ocPtr) continue;
            uint32_t occCid = 0;
            if (!Read((void*)(ocPtr + 8), &occCid, 4) || !occCid) continue;
            std::string occTag;
            TradeTag(own, occCid, occTag);

            int64_t avgRes = 0, avgComp = 0;
            Read((void*)(od + 0x38u), &avgRes, 8);
            Read((void*)(od + 0x40u), &avgComp, 8);
            uintptr_t ovLawPtr = 0, ovTmplPtr = 0;
            Ptr((void*)(od + 0xa0u), ovLawPtr);
            Ptr((void*)(od + 0xc8u), ovTmplPtr);
            std::string ovLawKey, effLawKey, ovTmplName, effTmplName;
            uint64_t ovTmplId = 0, effTmplId = 0;
            OccReadLawKey(ovLawPtr, ovLawKey);
            effLawKey = ovLawKey.empty() ? defLawKey : ovLawKey;
            if (OccReadTemplateName(ovTmplPtr, ovTmplName, &ovTmplId)) {
                effTmplName = ovTmplName; effTmplId = ovTmplId;
            } else {
                effTmplName = mainTmplName; effTmplId = mainTmplId;
            }

            fprintf(f, "%s{\"country_id\":%u,\"tag\":", fo ? "" : ",", occCid);
            fo = false;
            ResearchJsonString(f, occTag);
            fprintf(f, ",\"avg_resistance\":%.2f,\"avg_compliance\":%.2f,\"override_law\":",
                    (double)avgRes / 100000.0, (double)avgComp / 100000.0);
            if (!ovLawKey.empty()) ResearchJsonString(f, ovLawKey); else fprintf(f, "null");
            fprintf(f, ",\"effective_law\":");
            ResearchJsonString(f, effLawKey);
            fprintf(f, ",\"effective_template_id\":\"%016llx\",\"effective_template_name\":", (unsigned long long)effTmplId);
            ResearchJsonString(f, effTmplName);

            // Legal laws for this occupied country
            fprintf(f, ",\"available_law_indices\":[");
            bool fl = true;
            for (const auto& lr : laws) {
                if (OccCallCanSetLawPod(od, lr.ptr)) {
                    fprintf(f, "%s%u", fl ? "" : ",", lr.index);
                    fl = false;
                }
            }
            fprintf(f, "],\"states\":[");

            // Per-state resistance, compliance & garrison fulfillment
            uintptr_t sData = 0; unsigned sCap = 0, sCnt = 0;
            if (Ptr((void*)(od + 0x20u), sData) && Read((void*)(od + 0x28u), &sCap, 4) &&
                Read((void*)(od + 0x2cu), &sCnt, 4) && sCnt <= 512 && sCap >= sCnt && (!sCnt || sData)) {
                bool fs = true;
                for (unsigned j = 0; j < sCnt; ++j) {
                    uintptr_t stPtr = 0;
                    int32_t sid = 0;
                    if (!Ptr((void*)(sData + (size_t)j * 8), stPtr) || !stPtr || !Read((void*)(stPtr + 0x58u), &sid, 4) || sid <= 0) continue;
                    uintptr_t resPtr = stPtr + 0x268u;
                    int64_t rCur = 0, rTgt = 0, cCur = 0;
                    Read((void*)(resPtr + 0x10u), &rCur, 8);
                    Read((void*)(resPtr + 0x28u), &rTgt, 8);
                    Read((void*)(resPtr + 0x40u), &cCur, 8);
                    int hasRes = 0;
                    uintptr_t garPtr = 0;
                    OccReadMapPtrByU32(od + 0xd0u, (uint32_t)sid, &garPtr);
                    int32_t mpFul = 0, mpNeed = 0;
                    int64_t fulRatio = 100000, garNeed = 0;
                    OccCallStateHelpersPod(0, resPtr, garPtr, nullptr, &hasRes, &mpFul);
                    if (garPtr && ResearchObject(garPtr, A1201(0x2a05b18u))) {
                        Read((void*)(garPtr + 0x88u), &mpNeed, 4);
                        Read((void*)(garPtr + 0xf0u), &fulRatio, 8);
                        Read((void*)(garPtr + 0xf8u), &garNeed, 8);
                    }
                    uintptr_t stOvLaw = 0;
                    std::string stLawKey = effLawKey;
                    if (OccReadMapPtrByU32(od + 0xa8u, (uint32_t)sid, &stOvLaw) && stOvLaw) {
                        std::string tmpk;
                        if (OccReadLawKey(stOvLaw, tmpk)) stLawKey = tmpk;
                    }
                    fprintf(f, "%s{\"state_id\":%d,\"has_resistance\":%s,\"resistance\":%.2f,\"resistance_target\":%.2f,\"compliance\":%.2f,\"manpower_needed\":%d,\"manpower_fulfilled\":%d,\"fulfillment_pct\":%.1f,\"garrison_needed\":%.2f,\"effective_law\":",
                            fs ? "" : ",", sid, hasRes ? "true" : "false",
                            (double)rCur / 100000.0, (double)rTgt / 100000.0, (double)cCur / 100000.0,
                            mpNeed, mpFul, (double)fulRatio / 1000.0, (double)garNeed / 100000.0);
                    fs = false;
                    ResearchJsonString(f, stLawKey);
                    fprintf(f, "}");
                }
            }
            fprintf(f, "]}");
        }
    }
    fprintf(f, "]}");
    return fclose(f) == 0;
}

static int OccSubmitLawCmdPod(uint32_t occupierId, uint32_t occupiedId, uintptr_t lawPtrOrNull) {
    void* cmd = nullptr;
    __try {
        cmd = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x50u);
        if (!cmd) return 0;
        uint32_t occ = occupierId, tgt = occupiedId;
        unsigned char ok = 0;
        if (tgt == 0) {
            if (!lawPtrOrNull) { ((void(__fastcall*)(void*, size_t))(g_base + A1201(kRva1201_OperatorDelete)))(cmd, 0x50u); return 0; }
            ((void*(__fastcall*)(void*, const uint32_t*, void*))(g_base + A1201(kRva1201_OccSetDefaultLawCmdCtor)))(cmd, &occ, (void*)lawPtrOrNull);
            ok = ((unsigned char(__fastcall*)(void*, void*))(g_base + A1201(kRva1201_OccSetDefaultLawCmdCheck)))(cmd, nullptr);
        } else {
            // Reversed parameter order verified in disassembly: (mem, &occupiedId, &occupierId, lawPtrOrNull)!
            ((void*(__fastcall*)(void*, const uint32_t*, const uint32_t*, void*))(g_base + A1201(kRva1201_OccSetTargetLawCmdCtor)))(cmd, &tgt, &occ, (void*)lawPtrOrNull);
            ok = ((unsigned char(__fastcall*)(void*, void*))(g_base + A1201(kRva1201_OccSetTargetLawCmdCheck)))(cmd, nullptr);
        }
        if (!ok) {
            ((void(__fastcall*)(void*, uint32_t))(*(void***)cmd)[0])(cmd, 1);
            return 0;
        }
        uintptr_t app = 0;
        if (!Ptr(g_base + NativeAdapter_Symbol(NSY_APP), app) || !app) {
            ((void(__fastcall*)(void*, uint32_t))(*(void***)cmd)[0])(cmd, 1);
            return 0;
        }
        void* client = ((void*(__fastcall*)(void*))(*(void***)app)[17])((void*)app);
        if (!client) {
            ((void(__fastcall*)(void*, uint32_t))(*(void***)cmd)[0])(cmd, 1);
            return 0;
        }
        return ((unsigned char(__fastcall*)(void*, void*, unsigned char))(g_base + g_research.queue))(client, cmd, 0) ? 1 : 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static uintptr_t g_occExpectedLawPtr = 0;
static uint32_t g_occExpectedLawTarget = 0;

static int OccupationSetLaw(unsigned targetCountryId, unsigned lawIndex) {
    ResearchView own;
    if (!Occupation1201Ready() || !NativeAdapter_TimeCanControl() || !ResearchCurrent(own)) return 0;
    uintptr_t lawPtr = 0;
    if (lawIndex != 0xffffu) {
        uintptr_t lawDb = 0, lData = 0; unsigned lCnt = 0;
        if (!Ptr(g_base + A1201(kRva1201_OccGlobalLawDb), lawDb) || !lawDb || !ResearchObject(lawDb, A1201(0x279cc48u))) return 0;
        if (!Ptr((void*)(lawDb + 0x60u), lData) || !Read((void*)(lawDb + 0x6cu), &lCnt, 4) || lawIndex >= lCnt) return 0;
        if (!Ptr((void*)(lData + (size_t)lawIndex * 8), lawPtr) || !lawPtr || !ResearchObject(lawPtr, A1201(0x29c0ec0u))) return 0;
    } else if (targetCountryId == 0) {
        return 0;
    }
    g_occExpectedLawPtr = lawPtr;
    g_occExpectedLawTarget = targetCountryId;
    return OccSubmitLawCmdPod(own.country, targetCountryId, lawPtr);
}

static int OccupationLawSetCheck() {
    ResearchView own;
    if (!Occupation1201Ready() || !ResearchCurrent(own)) return -1;
    uintptr_t statusPtr = 0;
    if (!Ptr((void*)(own.owner + 0xfd0u), statusPtr) || !statusPtr) return -1;
    if (g_occExpectedLawTarget == 0) {
        uintptr_t cur = 0;
        Ptr((void*)(statusPtr + 0x118u), cur);
        return cur == g_occExpectedLawPtr ? 1 : 0;
    }
    uintptr_t od = 0, cur = 0;
    if (!OccReadMapPtrByU32(statusPtr + 0x40u, g_occExpectedLawTarget, &od) || !od) return -1;
    Ptr((void*)(od + 0xa0u), cur);
    return cur == g_occExpectedLawPtr ? 1 : 0;
}

static int OccSubmitTmplCmdPod(uint32_t occupierId, uint32_t occupiedId, uintptr_t tmplPtrOrNull) {
    void* cmd = nullptr;
    __try {
        cmd = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x38u);
        if (!cmd) return 0;
        uint32_t occ = occupierId, tgt = occupiedId;
        unsigned char ok = 0;
        if (tgt == 0) {
            if (!tmplPtrOrNull) { ((void(__fastcall*)(void*, size_t))(g_base + A1201(kRva1201_OperatorDelete)))(cmd, 0x38u); return 0; }
            ((void*(__fastcall*)(void*, const uint32_t*, void*))(g_base + A1201(kRva1201_OccSetDefaultTmplCmdCtor)))(cmd, &occ, (void*)tmplPtrOrNull);
            ok = ((unsigned char(__fastcall*)(void*, void*))(g_base + A1201(kRva1201_OccSetDefaultTmplCmdCheck)))(cmd, nullptr);
        } else {
            ((void*(__fastcall*)(void*, const uint32_t*, const uint32_t*, void*))(g_base + A1201(kRva1201_OccSetTargetTmplCmdCtor)))(cmd, &occ, &tgt, (void*)tmplPtrOrNull);
            ok = ((unsigned char(__fastcall*)(void*, void*))(g_base + A1201(kRva1201_OccSetTargetTmplCmdCheck)))(cmd, nullptr);
        }
        if (!ok) {
            ((void(__fastcall*)(void*, uint32_t))(*(void***)cmd)[0])(cmd, 1);
            return 0;
        }
        uintptr_t app = 0;
        if (!Ptr(g_base + NativeAdapter_Symbol(NSY_APP), app) || !app) {
            ((void(__fastcall*)(void*, uint32_t))(*(void***)cmd)[0])(cmd, 1);
            return 0;
        }
        void* client = ((void*(__fastcall*)(void*))(*(void***)app)[17])((void*)app);
        if (!client) {
            ((void(__fastcall*)(void*, uint32_t))(*(void***)cmd)[0])(cmd, 1);
            return 0;
        }
        return ((unsigned char(__fastcall*)(void*, void*, unsigned char))(g_base + g_research.queue))(client, cmd, 0) ? 1 : 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static uintptr_t g_occExpectedTmplPtr = 0;
static uint32_t g_occExpectedTmplTarget = 0;

static int OccupationSetGarrisonTemplate(unsigned targetCountryId, unsigned templateIndex) {
    ResearchView own;
    if (!Occupation1201Ready() || !NativeAdapter_TimeCanControl() || !ResearchCurrent(own)) return 0;
    uintptr_t tmplPtr = 0;
    if (templateIndex != 0xffffu) {
        std::vector<TrainingTemplate> templates;
        if (!TrainingTemplates(own, templates) || templateIndex >= templates.size()) return 0;
        tmplPtr = templates[templateIndex].object;
    } else if (targetCountryId == 0) {
        return 0;
    }
    g_occExpectedTmplPtr = tmplPtr;
    g_occExpectedTmplTarget = targetCountryId;
    return OccSubmitTmplCmdPod(own.country, targetCountryId, tmplPtr);
}

static int OccupationGarrisonTemplateSetCheck() {
    ResearchView own;
    if (!Occupation1201Ready() || !ResearchCurrent(own)) return -1;
    uintptr_t statusPtr = 0;
    if (!Ptr((void*)(own.owner + 0xfd0u), statusPtr) || !statusPtr) return -1;
    if (g_occExpectedTmplTarget == 0) {
        uintptr_t cur = 0;
        Ptr((void*)(statusPtr + 0x78u), cur);
        return cur == g_occExpectedTmplPtr ? 1 : 0;
    }
    uintptr_t od = 0, cur = 0;
    if (!OccReadMapPtrByU32(statusPtr + 0x40u, g_occExpectedTmplTarget, &od) || !od) return -1;
    Ptr((void*)(od + 0xc8u), cur);
    return cur == g_occExpectedTmplPtr ? 1 : 0;
}

// ============================================================================
// 2. Arms Against Tyranny MIO Trait Tree & Unlock (opcodes 111..112)
// ============================================================================
static void MioWalkUnlockedTraitsSet(uintptr_t headNode, std::set<uint32_t>& outTokens) {
    outTokens.clear();
    uintptr_t root = 0;
    if (!headNode || !Ptr((void*)(headNode + 8), root) || !root) return;
    std::vector<uintptr_t> stack;
    std::set<uintptr_t> visited;
    stack.push_back(root);
    while (!stack.empty() && visited.size() < 256) {
        uintptr_t node = stack.back();
        stack.pop_back();
        if (!node || !visited.insert(node).second) continue;
        unsigned char isNil = 1;
        if (!Read((void*)(node + 0x19u), &isNil, 1) || isNil) continue;
        uint32_t tok = 0;
        if (Read((void*)(node + 0x28u), &tok, 4) && tok) outTokens.insert(tok);
        uintptr_t left = 0, right = 0;
        if (Ptr((void*)node, left) && left) stack.push_back(left);
        if (Ptr((void*)(node + 0x10u), right) && right) stack.push_back(right);
    }
}

static bool MioCallMetaPod(uintptr_t mioPtr, int* outAvail, int* outVis, int* outHasCap, int32_t* outNextFunds) {
    *outAvail = *outVis = *outHasCap = 0; *outNextFunds = 0;
    __try {
        *outAvail = ((unsigned char(__fastcall*)(void*, void*))(g_base + A1201(kRva1201_MioIsAvailable)))((void*)mioPtr, nullptr) ? 1 : 0;
        *outVis = ((unsigned char(__fastcall*)(void*))(g_base + A1201(kRva1201_MioIsVisible)))((void*)mioPtr) ? 1 : 0;
        *outHasCap = ((unsigned char(__fastcall*)(void*))(g_base + A1201(kRva1201_MioHasCapacity)))((void*)mioPtr) ? 1 : 0;
        *outNextFunds = ((int32_t(__fastcall*)(void*, int))(g_base + A1201(kRva1201_MioGetNextFunds)))((void*)mioPtr, 1);
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

static bool MioCallCanUnlockTraitPod(uintptr_t mioPtr, uintptr_t traitPtr) {
    if (!mioPtr || !traitPtr) return false;
    __try {
        return ((unsigned char(__fastcall*)(void*, void*, void*, unsigned char, void*))(g_base + A1201(kRva1201_MioCanUnlockTrait)))(
            (void*)mioPtr, (void*)traitPtr, (void*)(mioPtr + 0x140u), 1, nullptr) != 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

static bool MioObserveJson(const char* path, uint64_t world, uint64_t revision) {
    ConstructionView view;
    if (!path || !MioTraits1201Ready() || !ProductionCurrent(view)) return false;
    std::vector<uintptr_t> mios;
    if (!OfficerReadMioList(view.own.owner, mios)) return false;

    FILE* f = nullptr;
    if (fopen_s(&f, path, "wb") || !f) return false;
    fprintf(f, "{\"available\":true,\"scope\":\"live_1201_mio_traits\",\"country_id\":%u,\"world\":%llu,\"action_revision\":%llu,\"mios\":[",
            view.own.country, (unsigned long long)world, (unsigned long long)revision);

    bool fm = true;
    for (unsigned idx = 0; idx < (unsigned)mios.size(); ++idx) {
        uintptr_t org = mios[idx];
        if (!org || !ResearchObject(org, A1201(0x29e92b8u))) continue;
        uint64_t mioId = 0;
        int64_t fundsRaw = 0;
        int32_t sizeLv = 0, availPts = 0, assignedTasks = 0;
        uint64_t unlockedCnt = 0;
        Read((void*)(org + 8), &mioId, 8);
        Read((void*)(org + 0xe4u), &assignedTasks, 4);
        Read((void*)(org + 0x128u), &fundsRaw, 8);
        Read((void*)(org + 0x130u), &sizeLv, 4);
        Read((void*)(org + 0x134u), &availPts, 4);
        Read((void*)(org + 0x148u), &unlockedCnt, 8);

        std::string key, name;
        OfficerReadMioNames(org, key, name);
        int av = 0, vis = 0, cap = 0; int32_t nextFunds = 0;
        MioCallMetaPod(org, &av, &vis, &cap, &nextFunds);
        if (!vis) continue;

        uintptr_t setHead = 0;
        std::set<uint32_t> unlockedToks;
        if (Ptr((void*)(org + 0x140u), setHead) && setHead) MioWalkUnlockedTraitsSet(setHead, unlockedToks);

        fprintf(f, "%s{\"index\":%u,\"mio_id\":\"%016llx\",\"key\":", fm ? "" : ",", idx, (unsigned long long)mioId);
        fm = false;
        ResearchJsonString(f, key);
        fprintf(f, ",\"name\":");
        ResearchJsonString(f, name);
        fprintf(f, ",\"unlocked\":%s,\"has_capacity\":%s,\"size\":%d,\"assigned_tasks\":%d,\"funds\":%.1f,\"funds_to_next_size\":%d,\"available_trait_points\":%d,\"unlocked_trait_count\":%llu,\"traits\":[",
                (av && vis) ? "true" : "false", cap ? "true" : "false",
                sizeLv, assignedTasks, (double)fundsRaw / 100000.0, nextFunds, availPts, (unsigned long long)unlockedCnt);

        uintptr_t pData = 0;
        if (Ptr((void*)(org + 0x110u), pData) && pData) {
            uintptr_t tData = 0; unsigned tCap = 0, tCnt = 0;
            if (Ptr((void*)(pData + 0x30u), tData) && Read((void*)(pData + 0x38u), &tCap, 4) &&
                Read((void*)(pData + 0x3cu), &tCnt, 4) && tCnt <= 64 && tCap >= tCnt && (!tCnt || tData)) {
                bool ft = true;
                for (unsigned ti = 0; ti < tCnt; ++ti) {
                    uintptr_t tp = tData + (size_t)ti * 0x3d8u;
                    uint32_t tok = 0;
                    std::string tKey;
                    if (!Read((void*)(tp + 8), &tok, 4) || !DesignerTokenToStr(tok, tKey) || tKey.empty()) continue;
                    bool isUnl = unlockedToks.count(tok) != 0;
                    bool canUnl = !isUnl && availPts > 0 && MioCallCanUnlockTraitPod(org, tp);

                    // Equipment bonuses at tp + 0x138 (stride 0x10: u32 statToken, i64 fixed100k)
                    std::vector<std::pair<std::string, int64_t>> bonuses;
                    uintptr_t bData = 0; unsigned bCap = 0, bCnt = 0;
                    if (Ptr((void*)(tp + 0x138u), bData) && Read((void*)(tp + 0x140u), &bCap, 4) &&
                        Read((void*)(tp + 0x144u), &bCnt, 4) && bCnt <= 32 && bCap >= bCnt && (!bCnt || bData)) {
                        for (unsigned bi = 0; bi < bCnt; ++bi) {
                            uint32_t bTok = 0; int64_t bVal = 0; std::string bName;
                            if (Read((void*)(bData + (size_t)bi * 16), &bTok, 4) &&
                                Read((void*)(bData + (size_t)bi * 16 + 8), &bVal, 8) &&
                                bVal != 0 && DesignerTokenToStr(bTok, bName) && !bName.empty()) {
                                bonuses.push_back({ bName, bVal });
                            }
                        }
                    }

                    // Mutually exclusive tokens at tp + 0x388
                    std::vector<std::string> excl;
                    uintptr_t eData = 0; unsigned eCap = 0, eCnt = 0;
                    if (Ptr((void*)(tp + 0x388u), eData) && Read((void*)(tp + 0x390u), &eCap, 4) &&
                        Read((void*)(tp + 0x394u), &eCnt, 4) && eCnt <= 16 && eCap >= eCnt && (!eCnt || eData)) {
                        for (unsigned ei = 0; ei < eCnt; ++ei) {
                            uint32_t eTok = 0; std::string eName;
                            if (Read((void*)(eData + (size_t)ei * 4), &eTok, 4) && DesignerTokenToStr(eTok, eName) && !eName.empty()) {
                                excl.push_back(eName);
                            }
                        }
                    }

                    fprintf(f, "%s{\"index\":%u,\"token\":%u,\"key\":", ft ? "" : ",", ti, tok);
                    ft = false;
                    ResearchJsonString(f, tKey);
                    fprintf(f, ",\"unlocked\":%s,\"can_unlock\":%s,\"equipment_bonuses\":{",
                            isUnl ? "true" : "false", canUnl ? "true" : "false");
                    for (size_t bi = 0; bi < bonuses.size(); ++bi) {
                        if (bi) fprintf(f, ",");
                        ResearchJsonString(f, bonuses[bi].first);
                        fprintf(f, ":%.4f", (double)bonuses[bi].second / 100000.0);
                    }
                    fprintf(f, "}");
                    if (!excl.empty()) {
                        fprintf(f, ",\"mutually_exclusive\":[");
                        for (size_t ei = 0; ei < excl.size(); ++ei) {
                            if (ei) fprintf(f, ",");
                            ResearchJsonString(f, excl[ei]);
                        }
                        fprintf(f, "]");
                    }
                    fprintf(f, "}");
                }
            }
        }
        fprintf(f, "]");
        MioPoliciesJson(f, org);
        fprintf(f, "}");
    }
    fprintf(f, "]}");
    return fclose(f) == 0;
}

static int MioSubmitUnlockTraitPod(uint32_t countryId, uint32_t traitToken, uint64_t mioRef) {
    void* cmd = nullptr;
    __try {
        cmd = ((void*(__fastcall*)())(g_base + A1201(kRva1201_MioUnlockTraitCmdCreate)))();
        if (!cmd) return 0;
        *(uint32_t*)((char*)cmd + 0x28u) = countryId;
        *(uint32_t*)((char*)cmd + 0x38u) = traitToken;
        *(uint64_t*)((char*)cmd + 0x40u) = mioRef;
        if (!((unsigned char(__fastcall*)(void*, void*))(g_base + A1201(kRva1201_MioUnlockTraitCmdCheck)))(cmd, nullptr)) {
            ((void(__fastcall*)(void*, uint32_t))(*(void***)cmd)[0])(cmd, 1);
            return 0;
        }
        uintptr_t app = 0;
        if (!Ptr(g_base + NativeAdapter_Symbol(NSY_APP), app) || !app) {
            ((void(__fastcall*)(void*, uint32_t))(*(void***)cmd)[0])(cmd, 1);
            return 0;
        }
        void* client = ((void*(__fastcall*)(void*))(*(void***)app)[17])((void*)app);
        if (!client) {
            ((void(__fastcall*)(void*, uint32_t))(*(void***)cmd)[0])(cmd, 1);
            return 0;
        }
        return ((unsigned char(__fastcall*)(void*, void*, unsigned char))(g_base + g_research.queue))(client, cmd, 0) ? 1 : 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static unsigned g_mioUnlockIndex = 0;
static uint64_t g_mioUnlockBeforeCnt = 0;

static int MioUnlockTrait(unsigned mioIndex, unsigned traitIndex) {
    ConstructionView view;
    if (!MioTraits1201Ready() || !NativeAdapter_TimeCanControl() || !ProductionCurrent(view)) return 0;
    std::vector<uintptr_t> mios;
    if (!OfficerReadMioList(view.own.owner, mios) || mioIndex >= mios.size()) return 0;
    uintptr_t org = mios[mioIndex];
    if (!org || !ResearchObject(org, A1201(0x29e92b8u))) return 0;
    uintptr_t pData = 0, tData = 0;
    unsigned tCnt = 0;
    if (!Ptr((void*)(org + 0x110u), pData) || !pData) return 0;
    if (!Ptr((void*)(pData + 0x30u), tData) || !Read((void*)(pData + 0x3cu), &tCnt, 4) || traitIndex >= tCnt) return 0;
    uintptr_t tp = tData + (size_t)traitIndex * 0x3d8u;
    uint32_t tok = 0;
    uint64_t mioRef = 0, beforeCnt = 0;
    if (!Read((void*)(tp + 8), &tok, 4) || !tok || !Read((void*)(org + 8), &mioRef, 8) || !mioRef) return 0;
    if (!MioCallCanUnlockTraitPod(org, tp)) return 0;
    Read((void*)(org + 0x148u), &beforeCnt, 8);
    g_mioUnlockIndex = mioIndex;
    g_mioUnlockBeforeCnt = beforeCnt;
    return MioSubmitUnlockTraitPod(view.own.country, tok, mioRef);
}

static int MioTraitUnlockedCheck() {
    ConstructionView view;
    if (!MioTraits1201Ready() || !ProductionCurrent(view)) return -1;
    std::vector<uintptr_t> mios;
    if (!OfficerReadMioList(view.own.owner, mios) || g_mioUnlockIndex >= mios.size()) return -1;
    uintptr_t org = mios[g_mioUnlockIndex];
    uint64_t curCnt = 0;
    if (!org || !Read((void*)(org + 0x148u), &curCnt, 8)) return -1;
    return curCnt > g_mioUnlockBeforeCnt ? 1 : 0;
}

// ============================================================================
// 3. Gotterdammerung Special Projects Pool, Breakthroughs & Start (opcode 113)
// ============================================================================
static bool SpCallProjectChecksPod(uintptr_t projPtr, uintptr_t facPtr, int* outCompleted, int* outCanStart) {
    __try {
        if (outCompleted && projPtr) {
            *outCompleted = ((unsigned char(__fastcall*)(void*))(g_base + A1201(kRva1201_SpProjectIsCompleted)))((void*)projPtr) ? 1 : 0;
        }
        if (outCanStart && projPtr && facPtr) {
            *outCanStart = ((unsigned char(__fastcall*)(void*, void*, void*))(g_base + A1201(kRva1201_SpProjectCanStart)))(
                (void*)facPtr, (void*)projPtr, nullptr) ? 1 : 0;
        }
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

static void SpProjectsExtrasJson(FILE* file) {
    if (!SpecialProjectStart1201Ready()) return;
    ResearchView own;
    if (!ResearchCurrent(own)) return;
    uintptr_t status = 0;
    if (!Ptr((void*)(own.owner + 0xfa8u), status) || !status || !ResearchObject(status, A1201(0x29f2e28u))) return;

    // 1. Breakthroughs RB-tree at status + 0x58 (node: +0x1c specToken, +0x20 int32 raw / 10000.0)
    fprintf(file, ",\"breakthroughs\":{");
    uintptr_t bpHead = 0, bpRoot = 0;
    if (Ptr((void*)(status + 0x58u), bpHead) && bpHead && Ptr((void*)(bpHead + 8), bpRoot) && bpRoot) {
        std::vector<uintptr_t> st;
        std::set<uintptr_t> vis;
        st.push_back(bpRoot);
        bool fb = true;
        while (!st.empty() && vis.size() < 64) {
            uintptr_t nd = st.back(); st.pop_back();
            if (!nd || !vis.insert(nd).second) continue;
            unsigned char isNil = 1;
            if (!Read((void*)(nd + 0x19u), &isNil, 1) || isNil) continue;
            uint32_t specTok = 0; int32_t rawVal = 0; std::string sk;
            if (Read((void*)(nd + 0x1cu), &specTok, 4) && Read((void*)(nd + 0x20u), &rawVal, 4) &&
                DesignerTokenToStr(specTok, sk) && !sk.empty()) {
                if (!fb) fprintf(file, ",");
                fb = false;
                ResearchJsonString(file, sk);
                fprintf(file, ":%.2f", (double)rawVal / 10000.0);
            }
            uintptr_t l = 0, r = 0;
            if (Ptr((void*)nd, l) && l) st.push_back(l);
            if (Ptr((void*)(nd + 0x10u), r) && r) st.push_back(r);
        }
    }
    fprintf(file, "}");

    // Collect idle facilities (1-based IDs matching SpecialProjectsJson)
    std::vector<std::pair<unsigned, uintptr_t>> facilities;
    uintptr_t fData = 0; unsigned fCap = 0, fCnt = 0;
    if (Ptr((void*)(status + 0x20u), fData) && Read((void*)(status + 0x28u), &fCap, 4) &&
        Read((void*)(status + 0x2cu), &fCnt, 4) && fCnt <= 64 && fCap >= fCnt && (!fCnt || fData)) {
        for (unsigned i = 0; i < fCnt; ++i) {
            uintptr_t fp = 0;
            if (Ptr((void*)(fData + (size_t)i * 8), fp) && fp && ResearchObject(fp, A1201(0x29f2dd0u))) {
                facilities.push_back({ i + 1u, fp });
            }
        }
    }

    // 2. Projects pool at status + 0x18 -> +0x10 inline array (stride 0x1c0)
    fprintf(file, ",\"start_project_supported\":true,\"projects\":[");
    uintptr_t pool = 0;
    if (Ptr((void*)(status + 0x18u), pool) && pool) {
        uintptr_t pData = 0; unsigned pCap = 0, pCnt = 0;
        if (Ptr((void*)(pool + 0x10u), pData) && Read((void*)(pool + 0x18u), &pCap, 4) &&
            Read((void*)(pool + 0x1cu), &pCnt, 4) && pCnt <= 256 && pCap >= pCnt && (!pCnt || pData)) {
            uint64_t nullRef = 0;
            Read(g_base + A1201(kRva1201_GlobalNullRef), &nullRef, 8);
            bool fp = true;
            for (unsigned i = 0; i < pCnt; ++i) {
                uintptr_t pp = pData + (size_t)i * 0x1c0u;
                if (!ResearchObject(pp, A1201(0x2a041a0u))) continue;
                uint64_t pid = 0, activeFacRef = 0;
                uint32_t pTok = 0;
                uintptr_t tmpl = 0, sm = 0;
                unsigned char paid = 0;
                Read((void*)(pp + 8), &pid, 8);
                Read((void*)(pp + 0x18u), &pTok, 4);
                Ptr((void*)(pp + 0x20u), tmpl);
                Ptr((void*)(pp + 0x28u), sm);
                Read((void*)(pp + 0x60u), &activeFacRef, 8);
                Read((void*)(pp + 0x1bcu), &paid, 1);
                std::string pKey, specKey;
                if (!DesignerTokenToStr(pTok, pKey) || pKey.empty()) continue;
                if (tmpl) {
                    uint32_t sTok = 0;
                    if (Read((void*)(tmpl + 0x18u), &sTok, 4)) DesignerTokenToStr(sTok, specKey);
                }
                int completed = 0;
                SpCallProjectChecksPod(pp, 0, &completed, nullptr);
                bool active = (activeFacRef != 0 && activeFacRef != nullRef && !completed);
                double progress = 0.0;
                if (sm) {
                    uintptr_t curSt = 0; int64_t progRaw = 0;
                    if (Ptr((void*)(sm + 8), curSt) && curSt && Read((void*)(curSt + 0x48u), &progRaw, 8)) {
                        progress = (double)progRaw / 100000.0;
                    }
                }
                std::vector<unsigned> startableFacs;
                if (!completed && !active) {
                    for (const auto& fac : facilities) {
                        unsigned char hasAct = 0; uint32_t actTok = 0;
                        Read((void*)(fac.second + 0x54u), &hasAct, 1);
                        Read((void*)(fac.second + 0x50u), &actTok, 4);
                        if (hasAct && actTok != pTok) continue;
                        int canS = 0;
                        if (SpCallProjectChecksPod(pp, fac.second, nullptr, &canS) && canS) {
                            startableFacs.push_back(fac.first);
                        }
                    }
                }
                fprintf(file, "%s{\"index\":%u,\"id\":\"%016llx\",\"key\":", fp ? "" : ",", i, (unsigned long long)pid);
                fp = false;
                ResearchJsonString(file, pKey);
                fprintf(file, ",\"specialization\":");
                ResearchJsonString(file, specKey);
                fprintf(file, ",\"completed\":%s,\"active\":%s,\"breakthrough_paid\":%s,\"progress\":%.2f,\"startable_facility_ids\":[",
                        completed ? "true" : "false", active ? "true" : "false", paid ? "true" : "false", progress);
                for (size_t k = 0; k < startableFacs.size(); ++k) {
                    fprintf(file, "%s%u", k ? "," : "", startableFacs[k]);
                }
                fprintf(file, "]}");
            }
        }
    }
    fprintf(file, "]");
}

static int SpSubmitStartProjectPod(uintptr_t facPtr, uintptr_t projPtr) {
    void* cmd = nullptr;
    __try {
        cmd = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x38u);
        if (!cmd) return 0;
        ((void*(__fastcall*)(void*, void*, void*))(g_base + A1201(kRva1201_SpStartProjectCmdCtor)))(cmd, (void*)facPtr, (void*)projPtr);
        if (!((unsigned char(__fastcall*)(void*, void*))(g_base + A1201(kRva1201_SpStartProjectCmdCheck)))(cmd, nullptr)) {
            ((void(__fastcall*)(void*, uint32_t))(*(void***)cmd)[0])(cmd, 1);
            return 0;
        }
        uintptr_t app = 0;
        if (!Ptr(g_base + NativeAdapter_Symbol(NSY_APP), app) || !app) {
            ((void(__fastcall*)(void*, uint32_t))(*(void***)cmd)[0])(cmd, 1);
            return 0;
        }
        void* client = ((void*(__fastcall*)(void*))(*(void***)app)[17])((void*)app);
        if (!client) {
            ((void(__fastcall*)(void*, uint32_t))(*(void***)cmd)[0])(cmd, 1);
            return 0;
        }
        return ((unsigned char(__fastcall*)(void*, void*, unsigned char))(g_base + g_research.queue))(client, cmd, 0) ? 1 : 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static unsigned g_spStartFacId = 0;
static uint32_t g_spStartProjTok = 0;

static int ResearchStartSpecialProject(unsigned facilityId, unsigned projectIndex) {
    ResearchView own;
    if (!facilityId || !SpecialProjectStart1201Ready() || !NativeAdapter_TimeCanControl() || !ResearchCurrent(own)) return 0;
    uintptr_t status = 0, pool = 0, fData = 0, pData = 0, facPtr = 0;
    unsigned fCnt = 0, pCnt = 0;
    if (!Ptr((void*)(own.owner + 0xfa8u), status) || !status || !ResearchObject(status, A1201(0x29f2e28u))) return 0;
    if (!Ptr((void*)(status + 0x20u), fData) || !Read((void*)(status + 0x2cu), &fCnt, 4) || facilityId > fCnt) return 0;
    if (!Ptr((void*)(fData + (size_t)(facilityId - 1u) * 8), facPtr) || !facPtr || !ResearchObject(facPtr, A1201(0x29f2dd0u))) return 0;
    if (!Ptr((void*)(status + 0x18u), pool) || !pool) return 0;
    if (!Ptr((void*)(pool + 0x10u), pData) || !Read((void*)(pool + 0x1cu), &pCnt, 4) || projectIndex >= pCnt) return 0;
    uintptr_t projPtr = pData + (size_t)projectIndex * 0x1c0u;
    if (!ResearchObject(projPtr, A1201(0x2a041a0u))) return 0;
    int canS = 0;
    if (!SpCallProjectChecksPod(projPtr, facPtr, nullptr, &canS) || !canS) return 0;
    uint32_t pTok = 0;
    if (!Read((void*)(projPtr + 0x18u), &pTok, 4) || !pTok) return 0;
    g_spStartFacId = facilityId;
    g_spStartProjTok = pTok;
    return SpSubmitStartProjectPod(facPtr, projPtr);
}

static int ResearchSpecialProjectStartedCheck() {
    ResearchView own;
    if (!g_spStartFacId || !SpecialProjectStart1201Ready() || !ResearchCurrent(own)) return -1;
    uintptr_t status = 0, fData = 0, facPtr = 0;
    unsigned fCnt = 0;
    if (!Ptr((void*)(own.owner + 0xfa8u), status) || !status) return -1;
    if (!Ptr((void*)(status + 0x20u), fData) || !Read((void*)(status + 0x2cu), &fCnt, 4) || g_spStartFacId > fCnt) return -1;
    if (!Ptr((void*)(fData + (size_t)(g_spStartFacId - 1u) * 8), facPtr) || !facPtr) return -1;
    unsigned char hasAct = 0; uint32_t actTok = 0;
    Read((void*)(facPtr + 0x54u), &hasAct, 1);
    Read((void*)(facPtr + 0x50u), &actTok, 4);
    return (hasAct && actTok == g_spStartProjTok) ? 1 : 0;
}

// ============================================================================
// 4. By Blood Alone Balance of Power Readout (emitted inside politics.observe)
// ============================================================================
static void BalanceOfPowerJson(FILE* f) {
    if (!AgentVersion120x(g_sha.c_str()) || !ResearchBindings()) return;
    ResearchView own;
    if (!ResearchCurrent(own)) return;
    uintptr_t sys = 0;
    if (!Ptr((void*)(own.state + 0x450u), sys) || !sys || !ResearchObject(sys, A1201(0x29f13d8u))) {
        fprintf(f, ",\"balance_of_power\":{\"active\":false}");
        return;
    }
    uintptr_t bData = 0; unsigned bCap = 0, bCnt = 0;
    if (!Ptr((void*)(sys + 8), bData) || !Read((void*)(sys + 0x10u), &bCap, 4) ||
        !Read((void*)(sys + 0x14u), &bCnt, 4) || bCnt > 128 || bCap < bCnt || (bCnt && !bData)) {
        fprintf(f, ",\"balance_of_power\":{\"active\":false}");
        return;
    }
    for (unsigned i = 0; i < bCnt; ++i) {
        uintptr_t bal = bData + (size_t)i * 0x190u;
        unsigned char valid = 0;
        if (!ResearchObject(bal, A1201(0x29f1388u)) || !Read((void*)(bal + 8), &valid, 1) || !valid) continue;
        uintptr_t cData = 0; unsigned cCap = 0, cCnt = 0;
        if (!Ptr((void*)(bal + 0x38u), cData) || !Read((void*)(bal + 0x40u), &cCap, 4) ||
            !Read((void*)(bal + 0x44u), &cCnt, 4) || cCnt > 128 || cCap < cCnt) continue;
        bool matches = false;
        for (unsigned j = 0; j < cCnt; ++j) {
            uint32_t cid = 0;
            if (Read((void*)(cData + (size_t)j * 4), &cid, 4) && cid == own.country) {
                matches = true; break;
            }
        }
        if (!matches) continue;
        uintptr_t tmpl = 0, leftS = 0, rightS = 0, actS = 0, curRng = 0;
        int64_t valRaw = 0;
        Ptr((void*)(bal + 0x10u), tmpl);
        Ptr((void*)(bal + 0x18u), leftS);
        Ptr((void*)(bal + 0x20u), rightS);
        Ptr((void*)(bal + 0x28u), actS);
        Read((void*)(bal + 0x30u), &valRaw, 8);
        Ptr((void*)(bal + 0xb0u), curRng);
        std::string idKey, leftKey, rightKey, actKey, rngKey;
        if (tmpl) DesignerReadCString(tmpl + 0x10u, idKey);
        if (leftS) DesignerReadCString(leftS + 0x10u, leftKey);
        if (rightS) DesignerReadCString(rightS + 0x10u, rightKey);
        if (actS) DesignerReadCString(actS + 0x10u, actKey);
        if (curRng) DesignerReadCString(curRng + 0x718u, rngKey);
        fprintf(f, ",\"balance_of_power\":{\"active\":true,\"id\":");
        ResearchJsonString(f, idKey);
        fprintf(f, ",\"value\":%.4f,\"left_side\":", (double)valRaw / 100000.0);
        ResearchJsonString(f, leftKey);
        fprintf(f, ",\"right_side\":");
        ResearchJsonString(f, rightKey);
        fprintf(f, ",\"active_side\":");
        ResearchJsonString(f, actKey);
        fprintf(f, ",\"current_range\":");
        ResearchJsonString(f, rngKey);
        fprintf(f, "}");
        return;
    }
    fprintf(f, ",\"balance_of_power\":{\"active\":false}");
}

// ============================================================================
// 5. Together for Victory Subject Autonomy & Annexation (opcode 124)
// ============================================================================
bool Autonomy1201Ready() {
    if (!AgentVersion120x(g_sha.c_str()) || !ResearchBindings()) return false;
    unsigned dlcBits = 0;
    if (!Read(g_base + A1201(kRva1201_GlobalDlcBitmask), &dlcBits, 4) || ((dlcBits & 0x0eu) == 0)) return false;
    DWORD vt = 0;
    if (!ResearchType(vt, ".?AVCCurrentAutonomyStatus@@") || vt != A1201(0x2865ae0u)) return false;
    if (!ResearchType(vt, ".?AVCAutonomousState@@") || vt != A1201(0x28659e0u)) return false;
    if (!ResearchType(vt, ".?AVCRemoveAutonomyCommand@@") || vt != A1201(0x2a2b4f8u)) return false;
    if (!ResearchType(vt, ".?AVCPromoteAutonomyCommand@@") || vt != A1201(0x2a2b438u)) return false;
    const DWORD funcs[] = {
        A1201(kRva1201_AutonomyCanLower), A1201(kRva1201_AutonomyCanRaise), A1201(kRva1201_AutonomyGetLowerPpCost), A1201(kRva1201_AutonomyGetProgress),
        A1201(kRva1201_AutonomyLowerCmdCtor), A1201(kRva1201_AutonomyRaiseCmdCtor), A1201(0x1c1f270u), A1201(0x1c1f230u), A1201(kRva1201_OperatorNew)
    };
    for (DWORD fn : funcs) {
        if (!TimeCode(fn, 12)) return false;
    }
    return true;
}

static bool AutReadStatusHelpersPod(uintptr_t autSt, int* outCanLower, int* outCanRaise, int64_t* outLowerPp, int64_t* outProgRaw) {
    *outCanLower = *outCanRaise = 0; *outLowerPp = 0; *outProgRaw = 0;
    if (!autSt) return false;
    __try {
        *outCanLower = ((unsigned char(__fastcall*)(void*, void*, unsigned char))(g_base + A1201(kRva1201_AutonomyCanLower)))((void*)autSt, nullptr, 0) ? 1 : 0;
        *outCanRaise = ((unsigned char(__fastcall*)(void*, void*, unsigned char))(g_base + A1201(kRva1201_AutonomyCanRaise)))((void*)autSt, nullptr, 0) ? 1 : 0;
        ((int64_t*(__fastcall*)(void*, int64_t*))(g_base + A1201(kRva1201_AutonomyGetLowerPpCost)))((void*)autSt, outLowerPp);
        ((int64_t*(__fastcall*)(void*, int64_t*))(g_base + A1201(kRva1201_AutonomyGetProgress)))((void*)autSt, outProgRaw);
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

static int AutSubmitCmdPod(unsigned subjectCid, unsigned actionKind) {
    __try {
        void* mem = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x30u);
        if (!mem) return 0;
        uint32_t sid = subjectCid;
        void* cmd = nullptr;
        DWORD expectedVt = 0;
        if (actionKind == 0) {
            cmd = ((void*(__fastcall*)(void*, const uint32_t*))(g_base + A1201(kRva1201_AutonomyLowerCmdCtor)))(mem, &sid);
            expectedVt = A1201(0x2a2b4f8u);
        } else {
            cmd = ((void*(__fastcall*)(void*, const uint32_t*))(g_base + A1201(kRva1201_AutonomyRaiseCmdCtor)))(mem, &sid);
            expectedVt = A1201(0x2a2b438u);
        }
        return OfficerCommandQueueSubmit(cmd, expectedVt) ? 1 : 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static uintptr_t AutLookupCountryPtr(unsigned cid) {
    if (!cid || cid > 32767 || !g_research.country) return 0;
    unsigned id = cid;
    return (uintptr_t)((void*(__fastcall*)(unsigned*))(g_base + g_research.country))(&id);
}

static void AutEmitAutonomyStateKey(FILE* f, uintptr_t statePtr, const char* nullLabel) {
    std::string k;
    if (statePtr && ResearchObject(statePtr, A1201(0x28659e0u)) && DesignerReadCString(statePtr + 8, k) && !k.empty()) {
        ResearchJsonString(f, k);
    } else if (nullLabel) {
        ResearchJsonString(f, nullLabel);
    } else {
        fprintf(f, "null");
    }
}

static void SubjectsAutonomyJson(FILE* f) {
    if (!Autonomy1201Ready()) return;
    ResearchView own;
    if (!ResearchCurrent(own)) return;
    uintptr_t dip = 0;
    if (!Ptr((void*)(own.owner + 0xf88u), dip) || !dip) return;

    uint32_t overlordId = 0;
    Read((void*)(dip + 0x188u), &overlordId, 4);
    fprintf(f, ",\"autonomy_supported\":true,\"subjects_autonomy\":{\"available\":true,\"is_subject\":%s,\"overlord_country_id\":%u",
            overlordId ? "true" : "false", overlordId);

    if (overlordId) {
        std::string ovTag;
        TradeTag(own, overlordId, ovTag);
        fprintf(f, ",\"overlord_tag\":");
        ResearchJsonString(f, ovTag);
        uintptr_t ownAut = 0;
        if (Ptr((void*)(dip + 0x3b8u), ownAut) && ownAut && ResearchObject(ownAut, A1201(0x2865ae0u))) {
            int64_t pts = 0, minP = 0, maxP = 0, lowPp = 0, progRaw = 0, raisePp = 0;
            uintptr_t curS = 0, nextLo = 0, nextHi = 0;
            int canLo = 0, canHi = 0;
            Read((void*)(ownAut + 8), &pts, 8);
            Ptr((void*)(ownAut + 0x28u), curS);
            Ptr((void*)(ownAut + 0x30u), nextLo);
            Read((void*)(ownAut + 0x38u), &minP, 8);
            Ptr((void*)(ownAut + 0x40u), nextHi);
            Read((void*)(ownAut + 0x48u), &maxP, 8);
            AutReadStatusHelpersPod(ownAut, &canLo, &canHi, &lowPp, &progRaw);
            if (nextHi && ResearchObject(nextHi, A1201(0x28659e0u))) Read((void*)(nextHi + 0x618u), &raisePp, 8);
            else Read(g_base + A1201(kRva1201_AutonomyGlobalRaisePpCost), &raisePp, 8);
            fprintf(f, ",\"own_autonomy\":{\"state\":");
            AutEmitAutonomyStateKey(f, curS, nullptr);
            fprintf(f, ",\"next_higher_state\":");
            AutEmitAutonomyStateKey(f, nextHi, "FREE");
            fprintf(f, ",\"points\":%.1f,\"min_points\":%.1f,\"max_points\":%.1f,\"progress_pct\":%.1f,"
                       "\"can_raise_autonomy\":%s,\"can_become_free\":%s,\"raise_pp_cost\":%.1f}",
                    (double)pts / 100000.0, (double)minP / 100000.0, (double)maxP / 100000.0,
                    (double)progRaw / 1000.0, canHi ? "true" : "false",
                    (canHi && !nextHi) ? "true" : "false", (double)raisePp / 100000.0);
        }
    }

    fprintf(f, ",\"subjects\":[");
    uintptr_t sData = 0; unsigned sCap = 0, sCnt = 0;
    if (Ptr((void*)(dip + 0x170u), sData) && Read((void*)(dip + 0x178u), &sCap, 4) &&
        Read((void*)(dip + 0x17cu), &sCnt, 4) && sCnt <= 256 && sCap >= sCnt && (!sCnt || sData)) {
        bool fs = true;
        for (unsigned i = 0; i < sCnt; ++i) {
            uint32_t scid = 0;
            if (!Read((void*)(sData + (size_t)i * 4), &scid, 4) || !scid) continue;
            uintptr_t scPtr = AutLookupCountryPtr(scid);
            uintptr_t sDip = 0, sAut = 0;
            if (!scPtr || !Ptr((void*)(scPtr + 0xf88u), sDip) || !sDip) continue;
            Ptr((void*)(sDip + 0x3b8u), sAut);
            std::string stag;
            TradeTag(own, scid, stag);
            fprintf(f, "%s{\"country_id\":%u,\"tag\":", fs ? "" : ",", scid);
            fs = false;
            ResearchJsonString(f, stag);
            if (sAut && ResearchObject(sAut, A1201(0x2865ae0u))) {
                int64_t pts = 0, minP = 0, maxP = 0, lowPp = 0, progRaw = 0;
                uintptr_t curS = 0, nextLo = 0, nextHi = 0;
                int canLo = 0, canHi = 0;
                Read((void*)(sAut + 8), &pts, 8);
                Ptr((void*)(sAut + 0x28u), curS);
                Ptr((void*)(sAut + 0x30u), nextLo);
                Read((void*)(sAut + 0x38u), &minP, 8);
                Ptr((void*)(sAut + 0x40u), nextHi);
                Read((void*)(sAut + 0x48u), &maxP, 8);
                AutReadStatusHelpersPod(sAut, &canLo, &canHi, &lowPp, &progRaw);
                fprintf(f, ",\"autonomy_state\":");
                AutEmitAutonomyStateKey(f, curS, nullptr);
                fprintf(f, ",\"next_lower_state\":");
                AutEmitAutonomyStateKey(f, nextLo, "ANNEX");
                fprintf(f, ",\"points\":%.1f,\"min_points\":%.1f,\"max_points\":%.1f,\"progress_pct\":%.1f,"
                           "\"can_lower_autonomy\":%s,\"can_annex\":%s,\"lower_pp_cost\":%.1f",
                        (double)pts / 100000.0, (double)minP / 100000.0, (double)maxP / 100000.0,
                        (double)progRaw / 1000.0, canLo ? "true" : "false",
                        (canLo && !nextLo) ? "true" : "false", (double)lowPp / 100000.0);
            }
            fprintf(f, "}");
        }
    }
    fprintf(f, "]}");
}

static unsigned g_autTargetCid = 0;
static unsigned g_autActionKind = 0;
static uintptr_t g_autBeforeState = 0;

static int PoliticsChangeSubjectAutonomy(unsigned subjectCid, unsigned actionKind) {
    ResearchView own;
    if (!Autonomy1201Ready() || !NativeAdapter_TimeCanControl() || !ResearchCurrent(own) ||
        !subjectCid || subjectCid > 32767 || actionKind > 1) return 0;

    uintptr_t targetPtr = AutLookupCountryPtr(subjectCid);
    uintptr_t tDip = 0, tAut = 0;
    uint32_t tOverlord = 0;
    if (!targetPtr || !Ptr((void*)(targetPtr + 0xf88u), tDip) || !tDip) return 0;
    Read((void*)(tDip + 0x188u), &tOverlord, 4);
    if (!Ptr((void*)(tDip + 0x3b8u), tAut) || !tAut || !ResearchObject(tAut, A1201(0x2865ae0u))) return 0;

    // Enforce strict player ownership security (Check() in native HOI4 does NOT check player identity!)
    if (actionKind == 0) {
        if (tOverlord != own.country) return 0;
    } else {
        if (subjectCid != own.country || !tOverlord) return 0;
    }

    int canLo = 0, canHi = 0; int64_t lowPp = 0, prog = 0;
    if (!AutReadStatusHelpersPod(tAut, &canLo, &canHi, &lowPp, &prog)) return 0;
    if ((actionKind == 0 && !canLo) || (actionKind == 1 && !canHi)) return 0;

    uintptr_t curS = 0;
    Ptr((void*)(tAut + 0x28u), curS);
    g_autTargetCid = subjectCid;
    g_autActionKind = actionKind;
    g_autBeforeState = curS;
    return AutSubmitCmdPod(subjectCid, actionKind);
}

static int PoliticsSubjectAutonomyChangedCheck() {
    ResearchView own;
    if (!Autonomy1201Ready() || !ResearchCurrent(own) || !g_autTargetCid) return -1;
    uintptr_t targetPtr = AutLookupCountryPtr(g_autTargetCid);
    if (!targetPtr) return 1;
    uintptr_t tDip = 0, tAut = 0; uint32_t tOverlord = 0;
    if (!Ptr((void*)(targetPtr + 0xf88u), tDip) || !tDip) return 1;
    Read((void*)(tDip + 0x188u), &tOverlord, 4);
    if (g_autActionKind == 0 && tOverlord != own.country) return 1; // Annexed!
    if (g_autActionKind == 1 && tOverlord == 0) return 1; // Became free!
    if (!Ptr((void*)(tDip + 0x3b8u), tAut) || !tAut) return 1;
    uintptr_t curS = 0;
    Ptr((void*)(tAut + 0x28u), curS);
    return (curS != g_autBeforeState) ? 1 : 0;
}

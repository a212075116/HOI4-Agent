// HOI4 1.20.1.0 native La Resistance Intelligence Agency, Operatives & Operations bindings:
// - intelligence.observe (opcode 115): live agency state, upgrades, operatives, recruitment pool,
//   intel networks, collaboration %, active/available operations (including collaboration government).
// - intelligence.create_agency (opcode 116): CIntelligenceAgencyCreationCommand
// - intelligence.upgrade_agency (opcode 117): CIntelligenceAgencyUpgradeCommand
// - intelligence.recruit_operative (opcode 118): CRecruitOperativeCommand
// - intelligence.assign_operative_mission (opcode 119): CSetOperativeMissionCommand
// - intelligence.start_operation (opcode 120): CCreateOperationCommand (with bAutoCommence)
// Strictly gated on exact 1.20.1.0 build SHA256 + La Resistance DLC bit (0x20); unknown builds fail closed.

static const char* const kIntelOpStateNames[6] = {
    "on_capture", "on_cooldown", "on_disband", "on_mission", "on_operation", "killed"
};
static const char* const kIntelCooldownNames[6] = {
    "none", "reassigned", "harmed", "forced_into_hiding", "deployed", "withdrawing"
};
static const char* const kIntelMissionNames[9] = {
    "no_mission", "build_intel_network", "quiet_network", "counter_intelligence",
    "root_out_resistance", "boost_ideology", "control_trade", "diplomatic_pressure", "propaganda"
};

bool Intelligence1201Ready() {
    if (!AgentVersion120x(g_sha.c_str()) || !ResearchBindings() || !WorldDiplomacyBindings()) return false;
    unsigned dlcBits = 0;
    if (!Read(g_base + A1201(kRva1201_GlobalDlcBitmask), &dlcBits, 4) || ((dlcBits & 0x20u) == 0)) return false;
    DWORD vt = 0;
    if (!ResearchType(vt, ".?AVCIntelligenceAgency@@") || vt != A1201(0x2a031a0u)) return false;
    if (!ResearchType(vt, ".?AVCAgencyUpgradeDatabase@@") || vt != A1201(0x2861760u)) return false;
    if (!ResearchType(vt, ".?AVCAgencyUpgrade@@") || vt != A1201(0x2861690u)) return false;
    if (!ResearchType(vt, ".?AVCOperativeLeader@@") || vt != A1201(0x29d74d0u)) return false;
    if (!ResearchType(vt, ".?AVCOperationsDatabase@@") || vt != A1201(0x279cdf0u)) return false;
    if (!ResearchType(vt, ".?AVCOperation@@") || vt != A1201(0x29c1878u)) return false;
    if (!ResearchType(vt, ".?AVCIntelligenceAgencyCreationCommand@@") || vt != A1201(0x2aabb40u)) return false;
    if (!ResearchType(vt, ".?AVCIntelligenceAgencyUpgradeCommand@@") || vt != A1201(0x2aabcc0u)) return false;
    if (!ResearchType(vt, ".?AVCRecruitOperativeCommand@@") || vt != A1201(0x2aac500u)) return false;
    if (!ResearchType(vt, ".?AVCSetOperativeMissionCommand@@") || vt != A1201(0x2aac200u)) return false;
    if (!ResearchType(vt, ".?AVCCreateOperationCommand@@") || vt != A1201(0x29f9a50u)) return false;
    if (!ResearchType(vt, ".?AVCCryptology@@") || vt != A1201(0x2a3cc90u)) return false;
    if (!ResearchType(vt, ".?AVCStartStopDecryptionCommand@@") || vt != A1201(0x2aac2c0u)) return false;
    if (!ResearchType(vt, ".?AVCActivateActiveDecryptionBonuses@@") || vt != A1201(0x2aac380u)) return false;
    const DWORD funcs[] = {
        A1201(kRva1201_IntelGetUpgradeLevel), A1201(kRva1201_IntelGetUpgradeDays), A1201(kRva1201_IntelGetOperativeSlotDays), A1201(kRva1201_IntelUpgradeIsAvailable), A1201(kRva1201_IntelUpgradeIsVisible), A1201(kRva1201_ModifierGetFixed), A1201(kRva1201_IntelGetFreeCivFactories),
        A1201(kRva1201_IntelGetSpyNetwork), A1201(kRva1201_IntelSpyNetworkStrength), A1201(kRva1201_IntelGetCollaboration), A1201(kRva1201_IntelCryptoIsActive), A1201(kRva1201_IntelOpDefIsAvailable), A1201(kRva1201_IntelOpDefCanPrepare), A1201(kRva1201_IntelOpInstHasResources), A1201(kRva1201_IntelOpInstCanLaunch),
        A1201(kRva1201_IntelCreateAgencyCmdCtor), A1201(kRva1201_IntelCreateAgencyCmdCheck), A1201(kRva1201_IntelUpgradeAgencyCmdCtor), A1201(kRva1201_IntelUpgradeAgencyCmdCheck), A1201(kRva1201_IntelRecruitOpCmdCtor), A1201(kRva1201_IntelRecruitOpCmdCheck),
        A1201(kRva1201_IntelAssignMissionCmdCtor), A1201(kRva1201_IntelAssignMissionCmdCheck), A1201(kRva1201_IntelCmdScalarDtor), A1201(kRva1201_IntelStartOpCmdCtor), A1201(kRva1201_IntelStartOpCmdCheck), A1201(kRva1201_IntelStartOpCmdDtor),
        A1201(kRva1201_IntelCryptoEncryptionLevel), A1201(kRva1201_IntelCryptoEntryRequired), A1201(kRva1201_IntelCryptoDecryptionPower), A1201(kRva1201_IntelCryptoActiveCount), A1201(0x1496f60u), A1201(0x1497a10u), A1201(kRva1201_IntelCryptoEntryIsFull), A1201(kRva1201_IntelCryptoIsDecrypted), A1201(kRva1201_IntelCryptoIsDecrypting),
        A1201(kRva1201_IntelCryptoSetTargetCmdCtor), A1201(0x1ac2190u), A1201(kRva1201_IntelCryptoActivateCmdCtor), A1201(0x1abf090u),
        A1201(kRva1201_OperatorNew), A1201(kRva1201_OperatorDelete), A1201(kRva1201_StringArrayDtor), A1201(kRva1201_IntelGetStrategicOpMgr), A1201(0xc0a4e0u)
    };
    for (DWORD fn : funcs) {
        if (!TimeCode(fn, 12)) return false;
    }
    return true;
}

// POD SEH helpers (strictly zero C++ objects with destructors inside __try).
static bool IntelCallUpgradeInfoPod(uintptr_t agency, uintptr_t upg, uint32_t ownerTag, int32_t* outLevel, int32_t* outCivCost, int* outVisible, int* outAvail, int32_t* outDays) {
    if (!agency || !upg) return false;
    *outLevel = 0; *outCivCost = 0; *outVisible = 0; *outAvail = 0; *outDays = 30;
    __try {
        int32_t tag = (int32_t)ownerTag;
        *outLevel = ((int32_t(__fastcall*)(void*, void*))(g_base + A1201(kRva1201_IntelGetUpgradeLevel)))((void*)agency, (void*)upg);
        *outVisible = ((unsigned char(__fastcall*)(void*, const int32_t*))(g_base + A1201(kRva1201_IntelUpgradeIsVisible)))((void*)upg, &tag) ? 1 : 0;
        *outAvail = ((unsigned char(__fastcall*)(void*, const int32_t*))(g_base + A1201(kRva1201_IntelUpgradeIsAvailable)))((void*)upg, &tag) ? 1 : 0;
        int64_t civRaw = 0;
        ((void(__fastcall*)(void*, int64_t*, int32_t))(g_base + A1201(kRva1201_ModifierGetFixed)))((void*)(upg + 0x160u), &civRaw, 0x68);
        *outCivCost = (int32_t)(civRaw / 100000ll);
        *outDays = ((int32_t(__fastcall*)(void*, void*))(g_base + A1201(kRva1201_IntelGetUpgradeDays)))((void*)agency, nullptr);
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

static bool IntelCallAgencyMetaPod(uintptr_t agency, uintptr_t countryPtr, int32_t* outUpgradeDays, int32_t* outSlotDays, int32_t* outFreeCivs, int* outCryptoActive) {
    *outUpgradeDays = 30; *outSlotDays = 30; *outFreeCivs = 0; *outCryptoActive = 0;
    __try {
        *outUpgradeDays = ((int32_t(__fastcall*)(void*, void*))(g_base + A1201(kRva1201_IntelGetUpgradeDays)))((void*)agency, nullptr);
        *outSlotDays = ((int32_t(__fastcall*)(void*))(g_base + A1201(kRva1201_IntelGetOperativeSlotDays)))((void*)agency);
        uintptr_t prod = 0;
        if (Ptr((void*)(countryPtr + 0xf68u), prod) && prod) {
            *outFreeCivs = ((int32_t(__fastcall*)(void*))(g_base + A1201(kRva1201_IntelGetFreeCivFactories)))((void*)prod);
        }
        uintptr_t crypto = 0;
        if (Ptr((void*)(agency + 0x138u), crypto) && crypto) {
            *outCryptoActive = ((unsigned char(__fastcall*)(void*))(g_base + A1201(kRva1201_IntelCryptoIsActive)))((void*)crypto) ? 1 : 0;
        }
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

static bool IntelCallNetAndCollabPod(uintptr_t countryPtr, uint32_t targetTag, double* outNetPct, double* outCollabPct) {
    *outNetPct = 0.0; *outCollabPct = 0.0;
    __try {
        int32_t t = (int32_t)targetTag;
        uintptr_t stratOp = (uintptr_t)((void*(__fastcall*)(void*))(g_base + A1201(kRva1201_IntelGetStrategicOpMgr)))((void*)countryPtr);
        if (stratOp) {
            uintptr_t net = (uintptr_t)((void*(__fastcall*)(void*, const int32_t*))(g_base + A1201(kRva1201_IntelGetSpyNetwork)))((void*)stratOp, &t);
            if (net) {
                int64_t rawNet = 0;
                ((int64_t*(__fastcall*)(void*, int64_t*))(g_base + A1201(kRva1201_IntelSpyNetworkStrength)))((void*)net, &rawNet);
                *outNetPct = (double)rawNet / 100000.0;
            }
        }
        uintptr_t collab = 0;
        if (Ptr((void*)(countryPtr + 0xfd8u), collab) && collab) {
            int64_t rawCol = 0;
            ((int64_t*(__fastcall*)(void*, int64_t*, const int32_t*))(g_base + A1201(kRva1201_IntelGetCollaboration)))((void*)collab, &rawCol, &t);
            *outCollabPct = (double)rawCol / 1000.0;
        }
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

static bool CryptoReadHeaderPod(uintptr_t cryptoPtr, int* outAct, int* outEncLv, int64_t* outPowRaw, int* outActCnt) {
    *outAct = 0; *outEncLv = 0; *outPowRaw = 0; *outActCnt = 0;
    if (!cryptoPtr) return false;
    __try {
        *outAct = ((unsigned char(__fastcall*)(void*))(g_base + A1201(kRva1201_IntelCryptoIsActive)))((void*)cryptoPtr) ? 1 : 0;
        *outEncLv = ((int32_t(__fastcall*)(void*))(g_base + A1201(kRva1201_IntelCryptoEncryptionLevel)))((void*)cryptoPtr);
        ((int64_t*(__fastcall*)(void*, int64_t*, void*))(g_base + A1201(kRva1201_IntelCryptoDecryptionPower)))((void*)cryptoPtr, outPowRaw, nullptr);
        *outActCnt = ((int32_t(__fastcall*)(void*))(g_base + A1201(kRva1201_IntelCryptoActiveCount)))((void*)cryptoPtr);
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

static bool CryptoReadEntryPod(uintptr_t dsPtr, int64_t* outReqRaw, int* outIsFull) {
    *outReqRaw = 0; *outIsFull = 0;
    if (!dsPtr) return false;
    __try {
        ((int64_t*(__fastcall*)(void*, int64_t*))(g_base + A1201(kRva1201_IntelCryptoEntryRequired)))((void*)dsPtr, outReqRaw);
        *outIsFull = ((unsigned char(__fastcall*)(void*))(g_base + A1201(kRva1201_IntelCryptoEntryIsFull)))((void*)dsPtr) ? 1 : 0;
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

static bool IntelCallOpInstanceChecksPod(uintptr_t inst, uint32_t ownerTag, int* outHasRes, int* outCanLaunch) {
    *outHasRes = 0; *outCanLaunch = 0;
    __try {
        int32_t tag = (int32_t)ownerTag;
        *outHasRes = ((unsigned char(__fastcall*)(void*))(g_base + A1201(kRva1201_IntelOpInstHasResources)))((void*)inst) ? 1 : 0;
        *outCanLaunch = ((unsigned char(__fastcall*)(void*, const int32_t*, void*, unsigned char))(g_base + A1201(kRva1201_IntelOpInstCanLaunch)))(
            (void*)inst, &tag, nullptr, 0) ? 1 : 0;
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

static bool IntelCallOpDefChecksPod(uintptr_t opDef, uint32_t ownerTag, uint32_t targetTag, int* outAvail, int* outCanPrep) {
    *outAvail = 0; *outCanPrep = 0;
    __try {
        int32_t o = (int32_t)ownerTag, t = (int32_t)targetTag;
        *outAvail = ((unsigned char(__fastcall*)(void*, const int32_t*, const int32_t*, void*))(g_base + A1201(kRva1201_IntelOpDefIsAvailable)))(
            (void*)opDef, &o, &t, nullptr) ? 1 : 0;
        if (*outAvail) {
            *outCanPrep = ((unsigned char(__fastcall*)(void*, const int32_t*, const int32_t*, unsigned char, void*))(g_base + A1201(kRva1201_IntelOpDefCanPrepare)))(
                (void*)opDef, &o, &t, 0, nullptr) ? 1 : 0;
        }
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

static void IntelCollectRecruitable(uintptr_t agency, std::vector<uintptr_t>& out) {
    out.clear();
    std::set<uintptr_t> seen;
    const uintptr_t offsets[3] = { 0x18u, 0x30u, 0x48u }; // agency+0x08 (COperativeRecruitment) + {0x10, 0x28, 0x40}
    for (uintptr_t off : offsets) {
        uintptr_t data = 0; unsigned cap = 0, cnt = 0;
        if (!Ptr((void*)(agency + off), data) || !Read((void*)(agency + off + 8), &cap, 4) ||
            !Read((void*)(agency + off + 12), &cnt, 4) || cnt > 128 || cap < cnt || (cnt && !data)) continue;
        for (unsigned i = 0; i < cnt; ++i) {
            uintptr_t op = 0;
            if (!Ptr((void*)(data + (size_t)i * 8), op) || !op) continue;
            if (!ResearchObject(op, A1201(0x29d74d0u))) continue;
            if (seen.insert(op).second) out.push_back(op);
        }
    }
}

static void IntelEmitOperativeJson(FILE* f, uintptr_t op, const ResearchView& own, bool includeMission) {
    uint64_t refVal = 0;
    Read((void*)(op + 8), &refVal, 8);
    std::string name, dispName, codename;
    DesignerReadCString(op + 0x20u, name);
    DesignerReadCString(op + 0x40u, dispName);
    DesignerReadCString(op + 0x1030u, codename);
    if (!dispName.empty()) name = dispName;
    int32_t skill = 1, stateEnum = 3, cdReason = 0, capturedBy = 0;
    uintptr_t skillPtr = 0;
    if (Ptr((void*)(op + 0xe60u), skillPtr) && skillPtr) Read((void*)(skillPtr + 0x1b8u), &skill, 4);
    Read((void*)(op + 0x1080u), &stateEnum, 4);
    Read((void*)(op + 0xe84u), &cdReason, 4);
    Read((void*)(op + 0xfb0u), &capturedBy, 4);
    uint64_t opInstRef = 0;
    Read((void*)(op + 0xf80u), &opInstRef, 8);
    uint64_t nullRef = 0;
    Read(g_base + A1201(kRva1201_GlobalNullRef), &nullRef, 8);
    bool busyOnOp = (opInstRef != 0 && opInstRef != nullRef);

    fprintf(f, "{\"id\":\"%016llx\",\"name\":", (unsigned long long)refVal);
    ResearchJsonString(f, name);
    fprintf(f, ",\"codename\":");
    ResearchJsonString(f, codename);
    fprintf(f, ",\"skill\":%d", skill);
    if (includeMission) {
        const char* stStr = (stateEnum >= 0 && stateEnum < 6) ? kIntelOpStateNames[stateEnum] : "unknown";
        const char* cdStr = (cdReason >= 0 && cdReason < 6) ? kIntelCooldownNames[cdReason] : "none";
        int32_t mEnum = 0, tCid = 0, tSid = 0;
        Read((void*)(op + 0x10a0u), &mEnum, 4);
        uintptr_t mImpl = 0;
        if (Ptr((void*)(op + 0x1098u), mImpl) && mImpl && mEnum > 0 && mEnum < 9) {
            Read((void*)(mImpl + 0x10u), &tCid, 4);
            if (mEnum == 1 || mEnum == 2 || mEnum == 4 || mEnum == 5 || mEnum == 8) {
                uintptr_t stPtr = 0;
                if (Ptr((void*)(mImpl + 0x18u), stPtr) && stPtr) Read((void*)(stPtr + 0x58u), &tSid, 4);
            }
        }
        const char* mStr = (mEnum >= 0 && mEnum < 9) ? kIntelMissionNames[mEnum] : "no_mission";
        fprintf(f, ",\"state\":\"%s\",\"cooldown\":\"%s\",\"captured_by\":%d,\"busy_on_operation\":%s,\"mission\":\"%s\",\"mission_enum\":%d,\"target_country_id\":%d,\"target_state_id\":%d",
                stStr, cdStr, capturedBy, busyOnOp ? "true" : "false", mStr, mEnum, tCid, tSid);
    }

    // Nationalities (+0xf68)
    fprintf(f, ",\"nationalities\":[");
    uintptr_t nData = 0; unsigned nCap = 0, nCnt = 0;
    if (Ptr((void*)(op + 0xf68u), nData) && Read((void*)(op + 0xf70u), &nCap, 4) &&
        Read((void*)(op + 0xf74u), &nCnt, 4) && nCnt <= 16 && nCap >= nCnt && (!nCnt || nData)) {
        bool fn = true;
        for (unsigned j = 0; j < nCnt; ++j) {
            int32_t nTag = 0; std::string tStr;
            if (!Read((void*)(nData + (size_t)j * 4), &nTag, 4) || nTag <= 0) continue;
            if (!TradeTag(own, (unsigned)nTag, tStr)) continue;
            if (!fn) fprintf(f, ",");
            fn = false;
            ResearchJsonString(f, tStr);
        }
    }
    // Traits (+0xdc8)
    fprintf(f, "],\"traits\":[");
    uintptr_t tData = 0; unsigned tCap = 0, tCnt = 0;
    if (Ptr((void*)(op + 0xdc8u), tData) && Read((void*)(op + 0xdd0u), &tCap, 4) &&
        Read((void*)(op + 0xdd4u), &tCnt, 4) && tCnt <= 32 && tCap >= tCnt && (!tCnt || tData)) {
        bool ft = true;
        for (unsigned j = 0; j < tCnt; ++j) {
            uintptr_t tp = 0; uint32_t tok = 0; std::string tk;
            if (!Ptr((void*)(tData + (size_t)j * 8), tp) || !tp) continue;
            if (!Read((void*)(tp + 8), &tok, 4) || !DesignerTokenToStr(tok, tk) || tk.empty()) continue;
            if (!ft) fprintf(f, ",");
            ft = false;
            ResearchJsonString(f, tk);
        }
    }
    fprintf(f, "]}");
}

static bool IntelligenceJson(const char* path, uint64_t world, uint64_t revision) {
    ResearchView own;
    if (!path || !Intelligence1201Ready() || !ResearchCurrent(own)) return false;
    uintptr_t agency = 0;
    if (!Ptr((void*)(own.owner + 0xfc0u), agency) || !agency || !ResearchObject(agency, A1201(0x2a031a0u))) return false;

    unsigned char isCreated = 0, inCreation = 0;
    Read((void*)(agency + 0xc0u), &isCreated, 1);
    Read((void*)(agency + 0xc1u), &inCreation, 1);
    std::string agName;
    DesignerReadCString(agency + 0x80u, agName);
    int64_t progRaw = 0;
    Read((void*)(agency + 0xc8u), &progRaw, 8);
    uintptr_t curUpg = 0;
    Ptr((void*)(agency + 0xd0u), curUpg);
    std::string curUpgKey;
    if (curUpg && ResearchObject(curUpg, A1201(0x2861690u))) DesignerReadCString(curUpg + 0x18u, curUpgKey);

    int32_t maxSlots = 0, usableSlots = 0, elapsedSlotDays = 0;
    Read((void*)(agency + 0x108u), &maxSlots, 4);
    Read((void*)(agency + 0x10cu), &usableSlots, 4);
    Read((void*)(agency + 0x110u), &elapsedSlotDays, 4);
    int32_t creationDays = 30, creationCivs = 5;
    Read(g_base + A1201(kRva1201_IntelGlobalCreationDays), &creationDays, 4);
    Read(g_base + A1201(kRva1201_IntelGlobalCreationCivs), &creationCivs, 4);
    int32_t upgDays = 30, slotDays = 30, freeCivs = 0, cryptoActive = 0;
    IntelCallAgencyMetaPod(agency, own.owner, &upgDays, &slotDays, &freeCivs, &cryptoActive);

    // Active operatives
    std::vector<uintptr_t> activeOps;
    {
        uintptr_t opData = 0; unsigned opCap = 0, opCnt = 0;
        if (Ptr((void*)(agency + 0xf0u), opData) && Read((void*)(agency + 0xf8u), &opCap, 4) &&
            Read((void*)(agency + 0xfcu), &opCnt, 4) && opCnt <= 64 && opCap >= opCnt && (!opCnt || opData)) {
            for (unsigned i = 0; i < opCnt; ++i) {
                uintptr_t op = 0;
                if (Ptr((void*)(opData + (size_t)i * 8), op) && op && ResearchObject(op, A1201(0x29d74d0u))) {
                    activeOps.push_back(op);
                }
            }
        }
    }
    int freeSlots = usableSlots > (int)activeOps.size() ? (usableSlots - (int)activeOps.size()) : 0;

    // Completed upgrades
    std::vector<std::pair<std::string, int32_t>> completedUpgs;
    int totalUpgLevels = 0;
    {
        uintptr_t cuData = 0; unsigned cuCap = 0, cuCnt = 0;
        if (Ptr((void*)(agency + 0x60u), cuData) && Read((void*)(agency + 0x68u), &cuCap, 4) &&
            Read((void*)(agency + 0x6cu), &cuCnt, 4) && cuCnt <= 256 && cuCap >= cuCnt && (!cuCnt || cuData)) {
            for (unsigned i = 0; i < cuCnt; ++i) {
                uintptr_t up = 0; int32_t lv = 0; std::string uk;
                if (!Ptr((void*)(cuData + (size_t)i * 16), up) || !up || !Read((void*)(cuData + (size_t)i * 16 + 8), &lv, 4)) continue;
                if (lv > 0 && ResearchObject(up, A1201(0x2861690u)) && DesignerReadCString(up + 0x18u, uk) && !uk.empty()) {
                    completedUpgs.push_back({ uk, lv });
                    totalUpgLevels += lv;
                }
            }
        }
    }

    // Collect living other countries for intel networks & collaborations
    struct ICountry { unsigned id; std::string tag; double netPct; double collabPct; };
    std::vector<ICountry> countries;
    {
        uintptr_t cData = 0; unsigned cCnt = 0; DWORD cVt = 0;
        if (ResearchType(cVt, ".?AVCCountry@@") &&
            Ptr((void*)(own.state + 0x310u), cData) && Read((void*)(own.state + 0x31cu), &cCnt, 4) && cCnt <= 512) {
            for (unsigned i = 0; i < cCnt; ++i) {
                uintptr_t c = 0; unsigned cid = 0; int exists = 0; std::string tag;
                if (!Ptr((void*)(cData + (size_t)i * 8), c) || !c || !ResearchObject(c, cVt)) continue;
                if (!Read((void*)(c + 8), &cid, 4) || !cid || cid == own.country || cid > 32767) continue;
                if (!Read((void*)(c + 0x484u), &exists, 4) || exists <= 0 || !TradeTag(own, cid, tag)) continue;
                double np = 0.0, cp = 0.0;
                IntelCallNetAndCollabPod(own.owner, cid, &np, &cp);
                if (np > 0.01 || cp > 0.01) countries.push_back({ cid, tag, np, cp });
            }
        }
    }

    FILE* f = nullptr;
    if (fopen_s(&f, path, "wb") || !f) return false;
    fprintf(f, "{\"available\":true,\"scope\":\"live_1201_intelligence_agency\",\"lar_dlc_active\":true,\"country_id\":%u,\"world\":%llu,\"action_revision\":%llu",
            own.country, (unsigned long long)world, (unsigned long long)revision);
    fprintf(f, ",\"agency\":{\"created\":%s,\"in_creation\":%s,\"can_create\":%s,\"creation_civ_cost\":%d,\"creation_days\":%d,\"free_civ_factories\":%d,\"name\":",
            isCreated ? "true" : "false",
            inCreation ? "true" : "false",
            (!isCreated && !inCreation && freeCivs >= creationCivs) ? "true" : "false",
            creationCivs, creationDays, freeCivs);
    ResearchJsonString(f, agName);
    fprintf(f, ",\"progress_days\":%.2f,\"upgrade_days\":%d,\"current_upgrade\":",
            (double)progRaw / 100000.0, upgDays);
    if (!curUpgKey.empty()) ResearchJsonString(f, curUpgKey);
    else fprintf(f, "null");
    fprintf(f, ",\"total_upgrade_levels\":%d,\"max_operative_slots\":%d,\"usable_operative_slots\":%d,\"active_operative_count\":%u,\"free_operative_slots\":%d,\"days_to_next_slot\":%d,\"slot_recruit_days\":%d,\"cryptology_active\":%s,\"completed_upgrades\":{",
            totalUpgLevels, maxSlots, usableSlots, (unsigned)activeOps.size(), freeSlots,
            (maxSlots > usableSlots && slotDays > elapsedSlotDays) ? (slotDays - elapsedSlotDays) : 0,
            slotDays, cryptoActive ? "true" : "false");
    for (size_t i = 0; i < completedUpgs.size(); ++i) {
        if (i) fprintf(f, ",");
        ResearchJsonString(f, completedUpgs[i].first);
        fprintf(f, ":%d", completedUpgs[i].second);
    }
    fprintf(f, "}");
    {
        uint32_t smId = IntelReadFactionSpyMaster(own.owner);
        bool canSm = (smId == 0u && IntelCanBecomeSpyMasterPod(agency));
        fprintf(f, ",\"faction_spymaster_id\":%u,\"is_spymaster\":%s,\"can_become_spymaster\":%s",
                smId, (smId && smId == own.country) ? "true" : "false", canSm ? "true" : "false");
    }
    fprintf(f, "}");

    // Upgrades catalog from CAgencyUpgradeDatabase + 0x40 (1..count-1)
    fprintf(f, ",\"upgrades\":[");
    uintptr_t uDb = 0;
    if (Ptr(g_base + A1201(kRva1201_IntelGlobalUpgradeDb), uDb) && uDb && ResearchObject(uDb, A1201(0x2861760u))) {
        uintptr_t uData = 0; unsigned uCap = 0, uCnt = 0;
        if (Ptr((void*)(uDb + 0x40u), uData) && Read((void*)(uDb + 0x48u), &uCap, 4) &&
            Read((void*)(uDb + 0x4cu), &uCnt, 4) && uCnt <= 256 && uCap >= uCnt && (!uCnt || uData)) {
            bool fu = true;
            for (unsigned i = 1; i < uCnt; ++i) {
                uintptr_t upg = 0; unsigned char valid = 0;
                if (!Ptr((void*)(uData + (size_t)i * 8), upg) || !upg || !ResearchObject(upg, A1201(0x2861690u))) continue;
                if (!Read((void*)(upg + 0x10u), &valid, 1) || !valid) continue;
                std::string ukey, bkey;
                if (!DesignerReadCString(upg + 0x18u, ukey) || ukey.empty()) continue;
                uintptr_t brPtr = 0;
                if (Ptr((void*)(upg + 0x260u), brPtr) && brPtr) DesignerReadCString(brPtr + 0x18u, bkey);
                int32_t maxLv = 0;
                Read((void*)(upg + 0x21cu), &maxLv, 4);
                int32_t curLv = 0, civCost = 0, days = 30;
                int vis = 0, avail = 0;
                if (!IntelCallUpgradeInfoPod(agency, upg, own.country, &curLv, &civCost, &vis, &avail, &days)) continue;
                if (!vis) continue;
                bool canStart = (isCreated != 0 && !curUpg && avail != 0 && curLv < maxLv && freeCivs >= civCost);
                fprintf(f, "%s{\"index\":%u,\"key\":", fu ? "" : ",", i);
                fu = false;
                ResearchJsonString(f, ukey);
                fprintf(f, ",\"branch\":");
                ResearchJsonString(f, bkey);
                fprintf(f, ",\"level\":%d,\"max_level\":%d,\"civ_cost\":%d,\"days\":%d,\"can_start\":%s}",
                        curLv, maxLv, civCost, days, canStart ? "true" : "false");
            }
        }
    }
    fprintf(f, "]");

    // Active operatives
    fprintf(f, ",\"operatives\":[");
    for (size_t i = 0; i < activeOps.size(); ++i) {
        if (i) fprintf(f, ",");
        IntelEmitOperativeJson(f, activeOps[i], own, true);
    }
    fprintf(f, "]");

    // Recruitable operatives
    std::vector<uintptr_t> recOps;
    IntelCollectRecruitable(agency, recOps);
    fprintf(f, ",\"recruitable_operatives\":[");
    for (size_t i = 0; i < recOps.size(); ++i) {
        if (i) fprintf(f, ",");
        fprintf(f, "{\"index\":%u,\"candidate\":", (unsigned)i);
        IntelEmitOperativeJson(f, recOps[i], own, false);
        fprintf(f, "}");
    }
    fprintf(f, "]");

    // Intel networks & collaborations
    fprintf(f, ",\"intel_networks\":[");
    bool fn = true;
    for (const auto& c : countries) {
        if (c.netPct <= 0.01) continue;
        fprintf(f, "%s{\"country_id\":%u,\"tag\":", fn ? "" : ",", c.id);
        fn = false;
        ResearchJsonString(f, c.tag);
        fprintf(f, ",\"strength_pct\":%.2f,\"collab_pct\":%.2f}", c.netPct, c.collabPct);
    }
    fprintf(f, "],\"collaborations\":[");
    bool fc = true;
    for (const auto& c : countries) {
        if (c.collabPct <= 0.01) continue;
        fprintf(f, "%s{\"country_id\":%u,\"tag\":", fc ? "" : ",", c.id);
        fc = false;
        ResearchJsonString(f, c.tag);
        fprintf(f, ",\"collab_pct\":%.2f}", c.collabPct);
    }
    fprintf(f, "]");

    // Active/preparing operations from CCountry + 0x15a8 -> +0x10
    // First emit full Cryptology block from agency + 0x138 (CCryptology*)
    fprintf(f, ",\"cryptology\":{");
    uintptr_t cryptoPtr = 0;
    if (Ptr((void*)(agency + 0x138u), cryptoPtr) && cryptoPtr && ResearchObject(cryptoPtr, A1201(0x2a3cc90u))) {
        int cAct = 0, encLv = 0, actCnt = 0;
        int64_t decPowRaw = 0;
        CryptoReadHeaderPod(cryptoPtr, &cAct, &encLv, &decPowRaw, &actCnt);
        fprintf(f, "\"available\":true,\"active\":%s,\"own_encryption_level\":%d,\"decryption_power\":%.2f,\"active_decrypting_count\":%d,\"targets\":[",
                cAct ? "true" : "false", encLv, (double)decPowRaw / 100000.0, actCnt);
        uintptr_t dData = 0; unsigned dCap = 0, dCnt = 0;
        if (Ptr((void*)(cryptoPtr + 0x28u), dData) && Read((void*)(cryptoPtr + 0x30u), &dCap, 4) &&
            Read((void*)(cryptoPtr + 0x34u), &dCnt, 4) && dCnt <= 256 && dCap >= dCnt && (!dCnt || dData)) {
            bool fdt = true;
            for (unsigned i = 0; i < dCnt; ++i) {
                uintptr_t ds = dData + (size_t)i * 0x38u;
                uint32_t tcid = 0; int32_t remDays = -1;
                unsigned char bBon = 0, bHid = 0, bDec = 0;
                int64_t progRaw = 0, reqRaw = 0;
                int isFull = 0;
                if (!Read((void*)(ds + 8), &tcid, 4) || !tcid) continue;
                Read((void*)(ds + 0x0cu), &remDays, 4);
                Read((void*)(ds + 0x10u), &bBon, 1);
                Read((void*)(ds + 0x11u), &bHid, 1);
                Read((void*)(ds + 0x12u), &bDec, 1);
                Read((void*)(ds + 0x18u), &progRaw, 8);
                if (bHid && !bDec && !bBon && progRaw <= 0) continue;
                CryptoReadEntryPod(ds, &reqRaw, &isFull);
                std::string ttag;
                TradeTag(own, tcid, ttag);
                double progVal = (double)progRaw / 100000.0;
                double reqVal = (double)reqRaw / 100000.0;
                double pct = (reqVal > 0.001) ? (std::min)(100.0, (progVal * 100.0) / reqVal) : (isFull ? 100.0 : 0.0);
                fprintf(f, "%s{\"country_id\":%u,\"tag\":", fdt ? "" : ",", tcid);
                fdt = false;
                ResearchJsonString(f, ttag);
                fprintf(f, ",\"is_decrypting\":%s,\"progress\":%.2f,\"required\":%.2f,\"progress_pct\":%.1f,"
                           "\"fully_decrypted\":%s,\"bonus_active\":%s,\"remaining_bonus_days\":%d,\"can_activate_bonus\":%s}",
                        bDec ? "true" : "false", progVal, reqVal, pct,
                        isFull ? "true" : "false", bBon ? "true" : "false", remDays,
                        (isFull && !bBon) ? "true" : "false");
            }
        }
        fprintf(f, "]}");
    } else {
        fprintf(f, "\"available\":false}");
    }

    fprintf(f, ",\"active_operations\":[");
    uintptr_t opMgr = 0;
    if (Ptr((void*)(own.owner + 0x15a8u), opMgr) && opMgr && ResearchObject(opMgr, A1201(0x28693e8u))) {
        uintptr_t rData = 0; unsigned rCap = 0, rCnt = 0;
        if (Ptr((void*)(opMgr + 0x10u), rData) && Read((void*)(opMgr + 0x18u), &rCap, 4) &&
            Read((void*)(opMgr + 0x1cu), &rCnt, 4) && rCnt <= 64 && rCap >= rCnt && (!rCnt || rData)) {
            bool fa = true;
            for (unsigned i = 0; i < rCnt; ++i) {
                uintptr_t inst = 0;
                if (!Ptr((void*)(rData + (size_t)i * 8), inst) || !inst || !ResearchObject(inst, A1201(0x2a3dd60u))) continue;
                uint64_t instRef = 0;
                uintptr_t opDef = 0;
                int32_t tCid = 0, dur = 0;
                int64_t civDone = 0, civTot = 0;
                unsigned char autoCom = 0, autoRep = 0, comp = 0;
                Read((void*)(inst + 8), &instRef, 8);
                Ptr((void*)(inst + 0x48u), opDef);
                Read((void*)(inst + 0x58u), &tCid, 4);
                Read((void*)(inst + 0x80u), &dur, 4);
                Read((void*)(inst + 0x30u), &civDone, 8);
                Read((void*)(inst + 0x38u), &civTot, 8);
                Read((void*)(inst + 0x40u), &autoCom, 1);
                Read((void*)(inst + 0x41u), &autoRep, 1);
                Read((void*)(inst + 0x42u), &comp, 1);
                std::string opKey, tTag;
                if (opDef) {
                    uint32_t tok = 0;
                    if (Read((void*)(opDef + 8), &tok, 4)) DesignerTokenToStr(tok, opKey);
                }
                if (tCid > 0) TradeTag(own, (unsigned)tCid, tTag);
                int hasRes = 0, canLaunch = 0;
                IntelCallOpInstanceChecksPod(inst, own.country, &hasRes, &canLaunch);

                fprintf(f, "%s{\"id\":\"%016llx\",\"key\":", fa ? "" : ",", (unsigned long long)instRef);
                fa = false;
                ResearchJsonString(f, opKey);
                fprintf(f, ",\"target_country_id\":%d,\"target_tag\":", tCid);
                ResearchJsonString(f, tTag);
                fprintf(f, ",\"phase\":\"%s\",\"duration_days\":%d,\"auto_commence\":%s,\"auto_repeat\":%s,\"civ_progress\":%.2f,\"civ_total\":%.2f,\"has_resources\":%s,\"can_launch\":%s}",
                        dur > 0 ? "running" : "preparing", dur,
                        autoCom ? "true" : "false", autoRep ? "true" : "false",
                        (double)civDone / 100000.0, (double)civTot / 100000.0,
                        hasRes ? "true" : "false", canLaunch ? "true" : "false");
            }
        }
    }
    fprintf(f, "]");

    // Operations catalog from COperationsDatabase + 0x60
    fprintf(f, ",\"operations_catalog\":[");
    uintptr_t opDb = 0;
    if (Ptr(g_base + A1201(kRva1201_IntelGlobalOperationDb), opDb) && opDb && ResearchObject(opDb, A1201(0x279cdf0u))) {
        uintptr_t oData = 0; unsigned oCap = 0, oCnt = 0;
        if (Ptr((void*)(opDb + 0x60u), oData) && Read((void*)(opDb + 0x68u), &oCap, 4) &&
            Read((void*)(opDb + 0x6cu), &oCnt, 4) && oCnt <= 256 && oCap >= oCnt && (!oCnt || oData)) {
            bool fo = true;
            for (unsigned i = 0; i < oCnt; ++i) {
                uintptr_t opDef = 0;
                if (!Ptr((void*)(oData + (size_t)i * 8), opDef) || !opDef || !ResearchObject(opDef, A1201(0x29c1878u))) continue;
                uint32_t tok = 0;
                std::string oKey;
                if (!Read((void*)(opDef + 8), &tok, 4) || !DesignerTokenToStr(tok, oKey) || oKey.empty()) continue;
                int32_t days = 0, reqNet = 0, reqOps = 0;
                unsigned char reqProv = 0;
                Read((void*)(opDef + 0x148u), &days, 4);
                Read((void*)(opDef + 0x178u), &reqNet, 4);
                Read((void*)(opDef + 0x1d8u), &reqOps, 4);
                Read((void*)(opDef + 0x698u), &reqProv, 1);

                // Check readiness against countries where we have an active intel network
                std::vector<std::string> readyTargets;
                for (const auto& c : countries) {
                    if (c.netPct + 0.01 < (double)reqNet) continue;
                    int av = 0, cp = 0;
                    if (IntelCallOpDefChecksPod(opDef, own.country, c.id, &av, &cp) && cp) {
                        readyTargets.push_back(c.tag);
                    }
                }
                fprintf(f, "%s{\"key\":", fo ? "" : ",");
                fo = false;
                ResearchJsonString(f, oKey);
                fprintf(f, ",\"days\":%d,\"required_network_strength\":%d,\"required_operatives\":%d,\"requires_target_province\":%s,\"ready_targets\":[",
                        days, reqNet, reqOps, reqProv ? "true" : "false");
                for (size_t j = 0; j < readyTargets.size(); ++j) {
                    if (j) fprintf(f, ",");
                    ResearchJsonString(f, readyTargets[j]);
                }
                fprintf(f, "]}");
            }
        }
    }
    fprintf(f, "]}");
    return fclose(f) == 0;
}

// ============================================================================
// Native LaR Intelligence Commands (opcodes 116..120)
// ============================================================================
static int IntelSubmitCreateAgencyPod(uint32_t ownerTag) {
    void* cmd = nullptr;
    __try {
        int32_t tag = (int32_t)ownerTag;
        cmd = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x30u);
        if (!cmd) return 0;
        ((void*(__fastcall*)(void*, const int32_t*))(g_base + A1201(kRva1201_IntelCreateAgencyCmdCtor)))(cmd, &tag);
        if (!((unsigned char(__fastcall*)(void*, void*))(g_base + A1201(kRva1201_IntelCreateAgencyCmdCheck)))(cmd, nullptr)) {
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

static int IntelligenceCreateAgency() {
    ResearchView own;
    if (!Intelligence1201Ready() || !NativeAdapter_TimeCanControl() || !ResearchCurrent(own)) return 0;
    return IntelSubmitCreateAgencyPod(own.country);
}

static int IntelligenceAgencyCreatedCheck() {
    ResearchView own;
    if (!Intelligence1201Ready() || !ResearchCurrent(own)) return -1;
    uintptr_t agency = 0;
    unsigned char isCr = 0, inCr = 0;
    if (!Ptr((void*)(own.owner + 0xfc0u), agency) || !agency) return -1;
    Read((void*)(agency + 0xc0u), &isCr, 1);
    Read((void*)(agency + 0xc1u), &inCr, 1);
    return (isCr || inCr) ? 1 : 0;
}

static int IntelSubmitUpgradeAgencyPod(uint32_t ownerTag, uintptr_t upgPtr) {
    void* cmd = nullptr;
    __try {
        int32_t tag = (int32_t)ownerTag;
        cmd = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x38u);
        if (!cmd) return 0;
        ((void*(__fastcall*)(void*, const int32_t*, void*))(g_base + A1201(kRva1201_IntelUpgradeAgencyCmdCtor)))(cmd, &tag, (void*)upgPtr);
        if (!((unsigned char(__fastcall*)(void*, void*))(g_base + A1201(kRva1201_IntelUpgradeAgencyCmdCheck)))(cmd, nullptr)) {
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

static uintptr_t g_intelExpectedUpgPtr = 0;

static int IntelligenceUpgradeAgency(unsigned upgradeIndex) {
    ResearchView own;
    if (!upgradeIndex || !Intelligence1201Ready() || !NativeAdapter_TimeCanControl() || !ResearchCurrent(own)) return 0;
    uintptr_t uDb = 0, uData = 0, upg = 0;
    unsigned uCnt = 0;
    if (!Ptr(g_base + A1201(kRva1201_IntelGlobalUpgradeDb), uDb) || !uDb || !ResearchObject(uDb, A1201(0x2861760u))) return 0;
    if (!Ptr((void*)(uDb + 0x40u), uData) || !Read((void*)(uDb + 0x4cu), &uCnt, 4) || upgradeIndex >= uCnt) return 0;
    if (!Ptr((void*)(uData + (size_t)upgradeIndex * 8), upg) || !upg || !ResearchObject(upg, A1201(0x2861690u))) return 0;
    g_intelExpectedUpgPtr = upg;
    return IntelSubmitUpgradeAgencyPod(own.country, upg);
}

static int IntelligenceAgencyUpgradedCheck() {
    ResearchView own;
    if (!Intelligence1201Ready() || !ResearchCurrent(own)) return -1;
    uintptr_t agency = 0, cur = 0;
    if (!Ptr((void*)(own.owner + 0xfc0u), agency) || !agency) return -1;
    Ptr((void*)(agency + 0xd0u), cur);
    return (cur && cur == g_intelExpectedUpgPtr) ? 1 : 0;
}

static int IntelSubmitRecruitOperativePod(uint32_t ownerTag, uintptr_t candPtr) {
    void* cmd = nullptr;
    __try {
        int32_t tag = (int32_t)ownerTag;
        cmd = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x38u);
        if (!cmd) return 0;
        ((void*(__fastcall*)(void*, const int32_t*, void*))(g_base + A1201(kRva1201_IntelRecruitOpCmdCtor)))(cmd, &tag, (void*)candPtr);
        if (!((unsigned char(__fastcall*)(void*, void*))(g_base + A1201(kRva1201_IntelRecruitOpCmdCheck)))(cmd, nullptr)) {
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

static int IntelligenceRecruitOperative(unsigned candIndex, unsigned* opsBefore) {
    ResearchView own;
    if (!Intelligence1201Ready() || !NativeAdapter_TimeCanControl() || !ResearchCurrent(own)) return 0;
    uintptr_t agency = 0;
    if (!Ptr((void*)(own.owner + 0xfc0u), agency) || !agency || !ResearchObject(agency, A1201(0x2a031a0u))) return 0;
    unsigned curCnt = 0;
    Read((void*)(agency + 0xfcu), &curCnt, 4);
    if (opsBefore) *opsBefore = curCnt;
    std::vector<uintptr_t> cands;
    IntelCollectRecruitable(agency, cands);
    if (candIndex >= cands.size()) return 0;
    return IntelSubmitRecruitOperativePod(own.country, cands[candIndex]);
}

static int IntelligenceOperativeRecruitedCheck(unsigned opsBefore) {
    ResearchView own;
    if (!Intelligence1201Ready() || !ResearchCurrent(own)) return -1;
    uintptr_t agency = 0;
    unsigned curCnt = 0;
    if (!Ptr((void*)(own.owner + 0xfc0u), agency) || !agency) return -1;
    if (!Read((void*)(agency + 0xfcu), &curCnt, 4) || curCnt > 128) return -1;
    return curCnt > opsBefore ? 1 : 0;
}

static int IntelSubmitAssignMissionPod(uint32_t ownerTag, uint64_t opRef, int32_t missionEnum, int32_t targetCountry, uintptr_t targetStatePtr) {
    void* cmd = nullptr;
    __try {
        cmd = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x68u);
        if (!cmd) return 0;
        ((void*(__fastcall*)(void*))(g_base + A1201(kRva1201_IntelAssignMissionCmdCtor)))(cmd);
        *(int32_t*)((char*)cmd + 0x28u) = (int32_t)ownerTag;
        // Allocate 1x 8-byte CRef<COperativeLeader> via HOI4 default CPdxArray allocator at +0x40
        void* alloc = *(void**)((char*)cmd + 0x40u);
        if (!alloc) {
            ((void(__fastcall*)(void*, uint32_t))(g_base + A1201(kRva1201_IntelCmdScalarDtor)))(cmd, 1);
            return 0;
        }
        void* buf = ((void*(__fastcall*)(void*, size_t, size_t))(*(void***)alloc)[1])(alloc, 8u, 8u);
        if (!buf) {
            ((void(__fastcall*)(void*, uint32_t))(g_base + A1201(kRva1201_IntelCmdScalarDtor)))(cmd, 1);
            return 0;
        }
        *(uint64_t*)buf = opRef;
        *(void**)((char*)cmd + 0x30u) = buf;
        *(int32_t*)((char*)cmd + 0x38u) = 1;
        *(int32_t*)((char*)cmd + 0x3cu) = 1;
        // Populate embedded COperativeMissionData at +0x48
        *(int32_t*)((char*)cmd + 0x50u) = missionEnum;
        *(int32_t*)((char*)cmd + 0x54u) = targetCountry;
        *(uintptr_t*)((char*)cmd + 0x58u) = targetStatePtr;
        *(uintptr_t*)((char*)cmd + 0x60u) = 0;

        if (!((unsigned char(__fastcall*)(void*, void*))(g_base + A1201(kRva1201_IntelAssignMissionCmdCheck)))(cmd, nullptr)) {
            ((void(__fastcall*)(void*, uint32_t))(g_base + A1201(kRva1201_IntelCmdScalarDtor)))(cmd, 1);
            return 0;
        }
        uintptr_t app = 0;
        if (!Ptr(g_base + NativeAdapter_Symbol(NSY_APP), app) || !app) {
            ((void(__fastcall*)(void*, uint32_t))(g_base + A1201(kRva1201_IntelCmdScalarDtor)))(cmd, 1);
            return 0;
        }
        void* client = ((void*(__fastcall*)(void*))(*(void***)app)[17])((void*)app);
        if (!client) {
            ((void(__fastcall*)(void*, uint32_t))(g_base + A1201(kRva1201_IntelCmdScalarDtor)))(cmd, 1);
            return 0;
        }
        return ((unsigned char(__fastcall*)(void*, void*, unsigned char))(g_base + g_research.queue))(client, cmd, 0) ? 1 : 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static uint64_t g_intelMissionOpRef = 0;
static int32_t g_intelMissionExpected = -1;

static int IntelligenceAssignOperativeMission(uint64_t opRef, unsigned packedMissionAndTarget) {
    ResearchView own;
    if (!opRef || !Intelligence1201Ready() || !NativeAdapter_TimeCanControl() || !ResearchCurrent(own)) return 0;
    int32_t missionEnum = (int32_t)((packedMissionAndTarget >> 24) & 0x0fu);
    int32_t targetId = (int32_t)(packedMissionAndTarget & 0x00ffffffu);
    if (missionEnum < 0 || missionEnum > 8 || missionEnum == 5) return 0; // 5=boost_ideology requires ideology ptr

    // Verify operative belongs to player agency
    uintptr_t agency = 0;
    if (!Ptr((void*)(own.owner + 0xfc0u), agency) || !agency) return 0;
    uintptr_t opData = 0; unsigned opCnt = 0;
    bool foundOp = false;
    if (Ptr((void*)(agency + 0xf0u), opData) && Read((void*)(agency + 0xfcu), &opCnt, 4) && opCnt <= 64) {
        for (unsigned i = 0; i < opCnt; ++i) {
            uintptr_t op = 0; uint64_t rv = 0;
            if (Ptr((void*)(opData + (size_t)i * 8), op) && op && Read((void*)(op + 8), &rv, 8) && rv == opRef) {
                foundOp = true;
                break;
            }
        }
    }
    if (!foundOp) return 0;

    int32_t targetCountry = 0;
    uintptr_t targetStatePtr = 0;
    if (missionEnum == 0) {
        targetCountry = 0;
        targetStatePtr = 0;
    } else if (missionEnum == 3 || missionEnum == 6 || missionEnum == 7) {
        if (targetId <= 0 || targetId > 32767) return 0;
        targetCountry = targetId;
        targetStatePtr = 0;
    } else {
        // State-based mission (1, 2, 4, 8): resolve CState* from gameState + 0x2c8 + stateId * 8
        if (targetId <= 0 || targetId > 65535) return 0;
        uintptr_t stArr = 0;
        if (!Ptr((void*)(own.state + 0x2c8u), stArr) || !stArr) return 0;
        if (!Ptr((void*)(stArr + (size_t)targetId * 8), targetStatePtr) || !targetStatePtr) return 0;
        int32_t stCtrl = 0;
        if (!Read((void*)(targetStatePtr + 0xccu), &stCtrl, 4) || stCtrl <= 0) return 0;
        targetCountry = stCtrl;
    }

    g_intelMissionOpRef = opRef;
    g_intelMissionExpected = missionEnum;
    return IntelSubmitAssignMissionPod(own.country, opRef, missionEnum, targetCountry, targetStatePtr);
}

static int IntelligenceOperativeMissionAssignedCheck() {
    ResearchView own;
    if (!g_intelMissionOpRef || !Intelligence1201Ready() || !ResearchCurrent(own)) return -1;
    uintptr_t agency = 0, opData = 0; unsigned opCnt = 0;
    if (!Ptr((void*)(own.owner + 0xfc0u), agency) || !agency) return -1;
    if (!Ptr((void*)(agency + 0xf0u), opData) || !Read((void*)(agency + 0xfcu), &opCnt, 4) || opCnt > 64) return -1;
    for (unsigned i = 0; i < opCnt; ++i) {
        uintptr_t op = 0; uint64_t rv = 0; int32_t mEnum = -1;
        if (Ptr((void*)(opData + (size_t)i * 8), op) && op && Read((void*)(op + 8), &rv, 8) && rv == g_intelMissionOpRef) {
            if (Read((void*)(op + 0x10a0u), &mEnum, 4)) return mEnum == g_intelMissionExpected ? 1 : 0;
            return -1;
        }
    }
    return -1;
}

#pragma pack(push, 4)
struct IntelAssignOp12 {
    uint64_t opRef;
    int32_t resumeMission;
};
#pragma pack(pop)
struct IntelPdxArrayHdr {
    void* data;
    int32_t cap;
    int32_t count;
    void* alloc;
};

static int IntelSubmitCreateOperationPod(
    uint32_t opToken,
    uint32_t ownerTag,
    uint32_t targetTag,
    uintptr_t targetProvOrNull,
    int autoCommence,
    int autoRepeat,
    const IntelAssignOp12* assignOps,
    unsigned assignCount) {
    void* cmd = nullptr;
    __try {
        IntelPdxArrayHdr arr = {};
        ((void(__fastcall*)(void*))(g_base + A1201(kRva1201_StringArrayDtor)))(&arr);
        if (assignCount > 0 && assignOps && arr.alloc) {
            void* buf = ((void*(__fastcall*)(void*, size_t, size_t))(*(void***)arr.alloc)[1])(
                arr.alloc, (size_t)assignCount * sizeof(IntelAssignOp12), 8u);
            if (!buf) return 0;
            memcpy(buf, assignOps, (size_t)assignCount * sizeof(IntelAssignOp12));
            arr.data = buf;
            arr.cap = (int32_t)assignCount;
            arr.count = (int32_t)assignCount;
        }
        cmd = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x58u);
        if (!cmd) {
            if (arr.data && arr.alloc) ((void(__fastcall*)(void*, void*))(*(void***)arr.alloc)[2])(arr.alloc, arr.data);
            return 0;
        }
        int32_t oTag = (int32_t)ownerTag, tTag = (int32_t)targetTag;
        ((void*(__fastcall*)(void*, uint32_t, const int32_t*, const int32_t*, void*, unsigned char, unsigned char, const void*))(g_base + A1201(kRva1201_IntelStartOpCmdCtor)))(
            cmd, opToken, &oTag, &tTag, (void*)targetProvOrNull, autoCommence ? 1 : 0, autoRepeat ? 1 : 0, &arr);
        if (arr.data && arr.alloc) {
            ((void(__fastcall*)(void*, void*))(*(void***)arr.alloc)[2])(arr.alloc, arr.data);
        }
        if (!((unsigned char(__fastcall*)(void*, void*))(g_base + A1201(kRva1201_IntelStartOpCmdCheck)))(cmd, nullptr)) {
            ((void(__fastcall*)(void*, uint32_t))(g_base + A1201(kRva1201_IntelStartOpCmdDtor)))(cmd, 1);
            return 0;
        }
        uintptr_t app = 0;
        if (!Ptr(g_base + NativeAdapter_Symbol(NSY_APP), app) || !app) {
            ((void(__fastcall*)(void*, uint32_t))(g_base + A1201(kRva1201_IntelStartOpCmdDtor)))(cmd, 1);
            return 0;
        }
        void* client = ((void*(__fastcall*)(void*))(*(void***)app)[17])((void*)app);
        if (!client) {
            ((void(__fastcall*)(void*, uint32_t))(g_base + A1201(kRva1201_IntelStartOpCmdDtor)))(cmd, 1);
            return 0;
        }
        return ((unsigned char(__fastcall*)(void*, void*, unsigned char))(g_base + g_research.queue))(client, cmd, 0) ? 1 : 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static int IntelligenceStartOperation(const char* specPath, unsigned* opsBefore) {
    ResearchView own;
    if (!specPath || !Intelligence1201Ready() || !NativeAdapter_TimeCanControl() || !ResearchCurrent(own)) return 0;

    FILE* sf = nullptr;
    if (fopen_s(&sf, specPath, "rb") || !sf) return 0;
    std::string content;
    char buf[512];
    size_t nr = 0;
    while ((nr = fread(buf, 1, sizeof(buf), sf)) > 0) {
        content.append(buf, nr);
        if (content.size() > 8192) { fclose(sf); DeleteFileA(specPath); return 0; }
    }
    fclose(sf);
    DeleteFileA(specPath);

    std::string opKey;
    uint32_t targetCid = 0;
    unsigned targetProvId = 0;
    int autoCommence = 1, autoRepeat = 0;
    std::vector<uint64_t> opRefs;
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
        if (k == "op") opKey = v;
        else if (k == "target") targetCid = (uint32_t)strtoul(v.c_str(), nullptr, 10);
        else if (k == "province") targetProvId = (unsigned)strtoul(v.c_str(), nullptr, 10);
        else if (k == "auto_commence") autoCommence = (v != "0") ? 1 : 0;
        else if (k == "auto_repeat") autoRepeat = (v == "1") ? 1 : 0;
        else if (k == "operative" && opRefs.size() < 8) {
            uint64_t rv = strtoull(v.c_str(), nullptr, 16);
            if (rv) opRefs.push_back(rv);
        }
    }
    if (opKey.empty() || !targetCid || targetCid > 32767) return 0;
    uintptr_t targetProvPtr = 0;
    if (targetProvId > 0) {
        uintptr_t pItems = 0; unsigned pCnt = 0;
        if (Ptr((void*)(own.state + 0x2b0u), pItems) && Read((void*)(own.state + 0x2bcu), &pCnt, 4) && targetProvId < pCnt) {
            Ptr((void*)(pItems + (size_t)targetProvId * 8), targetProvPtr);
        }
    }

    // Resolve COperation* token from COperationsDatabase + 0x60
    uintptr_t opDb = 0, oData = 0; unsigned oCnt = 0;
    uint32_t opToken = 0; int32_t reqOps = 0;
    if (!Ptr(g_base + A1201(kRva1201_IntelGlobalOperationDb), opDb) || !opDb || !ResearchObject(opDb, A1201(0x279cdf0u))) return 0;
    if (!Ptr((void*)(opDb + 0x60u), oData) || !Read((void*)(opDb + 0x6cu), &oCnt, 4) || oCnt > 256) return 0;
    for (unsigned i = 0; i < oCnt; ++i) {
        uintptr_t opDef = 0; uint32_t tok = 0; std::string ok;
        if (!Ptr((void*)(oData + (size_t)i * 8), opDef) || !opDef || !ResearchObject(opDef, A1201(0x29c1878u))) continue;
        if (Read((void*)(opDef + 8), &tok, 4) && DesignerTokenToStr(tok, ok) && ok == opKey) {
            opToken = tok;
            Read((void*)(opDef + 0x1d8u), &reqOps, 4);
            break;
        }
    }
    if (!opToken) return 0;

    // Auto-select available operatives if caller didn't specify explicit operative IDs
    uintptr_t agency = 0;
    if (opRefs.empty() && reqOps > 0 && Ptr((void*)(own.owner + 0xfc0u), agency) && agency) {
        uintptr_t opData = 0; unsigned opCnt = 0;
        uint64_t nullRef = 0; Read(g_base + A1201(kRva1201_GlobalNullRef), &nullRef, 8);
        if (Ptr((void*)(agency + 0xf0u), opData) && Read((void*)(agency + 0xfcu), &opCnt, 4) && opCnt <= 64) {
            for (unsigned i = 0; i < opCnt && (int)opRefs.size() < reqOps; ++i) {
                uintptr_t op = 0; uint64_t rv = 0, instRef = 0; int32_t stEnum = 0;
                if (!Ptr((void*)(opData + (size_t)i * 8), op) || !op) continue;
                Read((void*)(op + 8), &rv, 8);
                Read((void*)(op + 0xf80u), &instRef, 8);
                Read((void*)(op + 0x1080u), &stEnum, 4);
                if (rv && stEnum == 3 && (instRef == 0 || instRef == nullRef)) opRefs.push_back(rv);
            }
        }
    }

    uintptr_t opMgr = 0; unsigned beforeCnt = 0;
    if (!Ptr((void*)(own.owner + 0x15a8u), opMgr) || !opMgr || !Read((void*)(opMgr + 0x1cu), &beforeCnt, 4)) return 0;
    if (opsBefore) *opsBefore = beforeCnt;

    std::vector<IntelAssignOp12> assigns;
    for (uint64_t rv : opRefs) assigns.push_back({ rv, 1 });
    return IntelSubmitCreateOperationPod(
        opToken, own.country, targetCid, targetProvPtr, autoCommence, autoRepeat,
        assigns.empty() ? nullptr : assigns.data(), (unsigned)assigns.size());
}

static int IntelligenceOperationStartedCheck(unsigned opsBefore) {
    ResearchView own;
    if (!Intelligence1201Ready() || !ResearchCurrent(own)) return -1;
    uintptr_t opMgr = 0; unsigned curCnt = 0;
    if (!Ptr((void*)(own.owner + 0x15a8u), opMgr) || !opMgr || !Read((void*)(opMgr + 0x1cu), &curCnt, 4) || curCnt > 128) return -1;
    return curCnt > opsBefore ? 1 : 0;
}

// ============================================================================
// Cryptology Commands (opcodes 125..126)
// ============================================================================
static unsigned g_cryptoTargetCid = 0;
static unsigned g_cryptoWantDecrypt = 0;

static int CryptoCheckActiveAndSubmitPod(uintptr_t cryptoPtr, uint32_t ownerCid, uint32_t targetCid, unsigned enable) {
    __try {
        if (enable) {
            if (!((unsigned char(__fastcall*)(void*))(g_base + A1201(kRva1201_IntelCryptoIsActive)))((void*)cryptoPtr)) return 0;
        }
        void* mem = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x38u);
        if (!mem) return 0;
        uint32_t oc = ownerCid, tc = targetCid;
        void* cmd = ((void*(__fastcall*)(void*, const uint32_t*, const uint32_t*, unsigned char))(g_base + A1201(kRva1201_IntelCryptoSetTargetCmdCtor)))(
            mem, &oc, &tc, enable ? 1u : 0u);
        return OfficerCommandQueueSubmit(cmd, A1201(0x2aac2c0u)) ? 1 : 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static int CryptoCheckStatePod(uintptr_t cryptoPtr, uint32_t targetCid, int wantBonus) {
    __try {
        uint32_t tc = targetCid;
        if (wantBonus) {
            return ((unsigned char(__fastcall*)(void*, const uint32_t*))(g_base + A1201(kRva1201_IntelCryptoIsDecrypting)))((void*)cryptoPtr, &tc) ? 1 : 0;
        }
        return ((unsigned char(__fastcall*)(void*, const uint32_t*))(g_base + A1201(kRva1201_IntelCryptoIsDecrypted)))((void*)cryptoPtr, &tc) ? 1 : 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return -1;
    }
}

static int CryptoSubmitActivatePod(uint32_t ownerCid, uint32_t targetCid) {
    __try {
        void* mem = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x30u);
        if (!mem) return 0;
        uint32_t oc = ownerCid, tc = targetCid;
        void* cmd = ((void*(__fastcall*)(void*, const uint32_t*, const uint32_t*))(g_base + A1201(kRva1201_IntelCryptoActivateCmdCtor)))(mem, &oc, &tc);
        return OfficerCommandQueueSubmit(cmd, A1201(0x2aac380u)) ? 1 : 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static int IntelligenceSetDecryption(unsigned targetCid, unsigned enable) {
    ResearchView own;
    if (!Intelligence1201Ready() || !NativeAdapter_TimeCanControl() || !ResearchCurrent(own) ||
        !targetCid || targetCid > 32767 || targetCid == own.country || enable > 1) return 0;
    uintptr_t agency = 0, cryptoPtr = 0;
    if (!Ptr((void*)(own.owner + 0xfc0u), agency) || !agency || !ResearchObject(agency, A1201(0x2a031a0u))) return 0;
    if (!Ptr((void*)(agency + 0x138u), cryptoPtr) || !cryptoPtr || !ResearchObject(cryptoPtr, A1201(0x2a3cc90u))) return 0;
    g_cryptoTargetCid = targetCid;
    g_cryptoWantDecrypt = enable;
    return CryptoCheckActiveAndSubmitPod(cryptoPtr, own.country, targetCid, enable);
}

static int IntelligenceDecryptionSetCheck() {
    ResearchView own;
    if (!Intelligence1201Ready() || !ResearchCurrent(own) || !g_cryptoTargetCid) return -1;
    uintptr_t agency = 0, cryptoPtr = 0;
    if (!Ptr((void*)(own.owner + 0xfc0u), agency) || !agency || !Ptr((void*)(agency + 0x138u), cryptoPtr) || !cryptoPtr) return -1;
    int cur = CryptoCheckStatePod(cryptoPtr, g_cryptoTargetCid, 0);
    if (cur < 0) return -1;
    return (cur == (int)g_cryptoWantDecrypt) ? 1 : 0;
}

static int IntelligenceActivateDecryption(unsigned targetCid) {
    ResearchView own;
    if (!Intelligence1201Ready() || !NativeAdapter_TimeCanControl() || !ResearchCurrent(own) ||
        !targetCid || targetCid > 32767 || targetCid == own.country) return 0;
    uintptr_t agency = 0, cryptoPtr = 0;
    if (!Ptr((void*)(own.owner + 0xfc0u), agency) || !agency || !ResearchObject(agency, A1201(0x2a031a0u))) return 0;
    if (!Ptr((void*)(agency + 0x138u), cryptoPtr) || !cryptoPtr || !ResearchObject(cryptoPtr, A1201(0x2a3cc90u))) return 0;
    g_cryptoTargetCid = targetCid;
    return CryptoSubmitActivatePod(own.country, targetCid);
}

static int IntelligenceDecryptionActivatedCheck() {
    ResearchView own;
    if (!Intelligence1201Ready() || !ResearchCurrent(own) || !g_cryptoTargetCid) return -1;
    uintptr_t agency = 0, cryptoPtr = 0;
    if (!Ptr((void*)(own.owner + 0xfc0u), agency) || !agency || !Ptr((void*)(agency + 0x138u), cryptoPtr) || !cryptoPtr) return -1;
    return CryptoCheckStatePod(cryptoPtr, g_cryptoTargetCid, 1);
}

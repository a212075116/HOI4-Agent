// HOI4 1.20.1.0 Plan 1 Diplomacy, Volunteers, Outbound Lend-Lease, Market Sell,
// Release Nation, and Spy Master native bindings (opcodes 144..150).
// Strictly gated on exact 1.20.1.0 SHA256; unknown builds fail closed.

static bool Plan1Diplo1201Ready() {
    if (!AgentVersion120x(g_sha.c_str()) || !MarketAid1201Ready()) return false;
    DWORD vt = 0;
    if (!ResearchType(vt, ".?AVCDiplomaticActionCommand@@") || vt != A1201(0x2a0c168u)) return false;
    if (!ResearchType(vt, ".?AVCSendVolunteerAction@@") || vt != A1201(0x2a0e050u)) return false;
    if (!ResearchType(vt, ".?AVCRecallVolunteerAction@@") || vt != A1201(0x2a0ddd0u)) return false;
    if (!ResearchType(vt, ".?AVCLendLeaseAction@@") || vt != A1201(0x2a2b5b8u)) return false;
    if (!ResearchType(vt, ".?AVCReleaseCountryCommand@@") || vt != A1201(0x2a17428u)) return false;
    if (!ResearchType(vt, ".?AVCBecomeSpyMasterCommand@@") || vt != A1201(0x2aac140u)) return false;
    const DWORD funcs[] = {
        A1201(kRva1201_DiploWrapActionToCmd), A1201(kRva1201_DiploActionIsAvailable), A1201(0x11c5c70u), A1201(kRva1201_OperatorNew), A1201(0x22c79f0u), A1201(0xc09940u),
        A1201(kRva1201_FactionCreateActionCtor), A1201(kRva1201_FactionOfferJoinActionCtor), A1201(kRva1201_FactionJoinActionCtor), A1201(kRva1201_FactionLeaveActionCtor), A1201(kRva1201_FactionKickActionCtor), A1201(kRva1201_FactionDismantleActionCtor), A1201(kRva1201_FactionAssumeLeadActionCtor),
        A1201(kRva1201_DiploGuaranteeActionCtor), A1201(kRva1201_DiploNonAggressionActionCtor), A1201(kRva1201_DiploRequestDockingActionCtor), A1201(kRva1201_DiploOfferDockingActionCtor), A1201(kRva1201_StringAssign),
        A1201(kRva1201_VolSendActionCtor), A1201(kRva1201_VolSendActionSetUnits), A1201(kRva1201_VolGetMaxDivisions), A1201(kRva1201_VolGetSentCount), A1201(kRva1201_VolUnitIsEligible),
        A1201(kRva1201_VolRecallActionCtor), A1201(kRva1201_VolRecallActionSetUnits), A1201(kRva1201_PdxRefResolve),
        A1201(kRva1201_SendLendLeaseActionCtor), A1201(kRva1201_EquipAmountListAdd), A1201(kRva1201_EquipAmountListCtor),
        A1201(kRva1201_ReleaseCountryCmdCtor), A1201(0x11f4c10u), A1201(kRva1201_CountryCanRelease),
        A1201(kRva1201_IntelBecomeSpyMasterCmdCtor), A1201(0x1abf280u), A1201(kRva1201_IntelCanBecomeSpyMaster), A1201(kRva1201_IntelBecomeSpyMasterActionCtor)
    };
    for (DWORD fn : funcs) {
        if (!TimeCode(fn, 12)) return false;
    }
    return true;
}

static bool MarketSell1201Ready() {
    if (!Plan1Diplo1201Ready()) return false;
    unsigned dlcBits = 0;
    if (!Read(g_base + A1201(kRva1201_GlobalDlcBitmask), &dlcBits, 4) || ((dlcBits & 0x400u) == 0)) return false;
    DWORD vt = 0;
    if (!ResearchType(vt, ".?AVCMarketStockpileEquipmentTransferCommand@NInternationalMarket@@") || vt != A1201(0x2abc650u)) return false;
    if (!ResearchType(vt, ".?AVCOverrideMarketEquipmentPriceLevelsCommand@NInternationalMarket@@") || vt != A1201(0x2abc4c0u)) return false;
    if (!ResearchType(vt, ".?AVCMarketStockpileClearCommand@NInternationalMarket@@") || vt != A1201(0x2b32458u)) return false;
    return TimeCode(A1201(kRva1201_MarketSellTransferCmdCtor), 12) && TimeCode(A1201(0x1bb1e90u), 12) && TimeCode(A1201(kRva1201_MarketOverridePriceCmdCtor), 12) &&
           TimeCode(A1201(kRva1201_MarketClearStockpileCmdCtor), 12) && TimeCode(A1201(kRva1201_EquipAmountListCtor), 12) && TimeCode(A1201(kRva1201_EquipAmountListAdd), 12);
}

// Helper: wrap a newly allocated CDiplomaticAction* via 0x118c9f0 and enqueue via 0x22c79f0.
// NOTE: 0x118c9f0 takes ownership of actionPtr and deletes it even on failure.
static int Plan1WrapAndSubmitDiploActionPod(void* actionPtr) {
    if (!actionPtr) return 0;
    __try {
        if (!((unsigned char(__fastcall*)(void*))(g_base + A1201(kRva1201_DiploActionIsAvailable)))(actionPtr)) {
            ((void(__fastcall*)(void*, unsigned))(*(void***)actionPtr)[0])(actionPtr, 1u);
            return 0;
        }
        void** vt = *(void***)actionPtr;
        if (!((unsigned char(__fastcall*)(void*, void*, int))vt[39])(actionPtr, nullptr, 0)) {
            ((void(__fastcall*)(void*, unsigned))vt[0])(actionPtr, 1u);
            return 0;
        }
        void* outCmd = nullptr;
        void* inOutAct = actionPtr;
        ((void**(__fastcall*)(void**, void**))(g_base + A1201(kRva1201_DiploWrapActionToCmd)))(&outCmd, &inOutAct);
        if (!outCmd) return 0;
        return OfficerCommandQueueSubmit(outCmd, A1201(0x2a0c168u)) ? 1 : 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

// ============================================================================
// 1. Universal Faction & Bilateral Diplomacy Actions (opcode 144)
// ============================================================================
// secondary action codes:
//   0 = invite_to_faction      (COfferJoinFactionAction)
//   1 = ask_to_join_faction    (CJoinFactionAction)
//   2 = leave_faction          (CLeaveFactionAction; auto-resolves faction leader toId!)
//   3 = kick_from_faction      (CKickFromFactionAction)
//   4 = create_faction         (CCreateFactionAction bilateral with target)
//   5 = dismantle_faction      (CDismantleFactionAction)
//   6 = assume_leadership      (CAssumeFactionLeadershipAction)
//   7 = guarantee              (CGuaranteeAction send=1)
//   8 = revoke_guarantee       (CGuaranteeAction send=0)
//   9 = non_aggression_pact    (CNonAggressionPactAction send=1)
//  10 = cancel_nap             (CNonAggressionPactAction send=0)
//  11 = request_docking_rights (CDockingRightsAction send=1)
//  12 = revoke_docking_rights  (CDockingRightsAction send=0)
//  13 = offer_docking_rights   (COfferDockingRightsAction send=1)
//  14 = revoke_offered_docking (COfferDockingRightsAction send=0)

static uintptr_t Plan1GetFactionLeaderId(uintptr_t countryObj, uint32_t* outLeaderId) {
    *outLeaderId = 0;
    uintptr_t dip = 0, fac = 0;
    if (!countryObj || !Ptr((void*)(countryObj + 0xf88u), dip) || !dip) return 0;
    if (!Ptr((void*)(dip + 0x2d8u), fac) || !fac) return 0;
    // Try faction members array at fac+0x10 or fac+0x28 / leader getter: read members via world_diplomacy or direct
    // In 1.20.1.0, CFaction has leader at +0x80 (or member[0] via WorldDiplomacy); check both safely
    uintptr_t mData = 0; unsigned mCnt = 0;
    if (Ptr((void*)(fac + 0x20u), mData) && Read((void*)(fac + 0x2cu), &mCnt, 4) && mCnt > 0 && mCnt <= 256) {
        uint32_t lid = 0;
        if (Read((void*)mData, &lid, 4) && lid > 0 && lid <= 32767) { *outLeaderId = lid; return fac; }
    }
    return fac;
}

static int Plan1SubmitSimpleDiploPod(unsigned actionCode, uint32_t fromId, uint32_t toId) {
    struct ActionSpec { DWORD ctor; size_t sz; unsigned char sendFlag; bool setFacName; };
    const ActionSpec kSpecs[15] = {
        { A1201(kRva1201_FactionOfferJoinActionCtor), 0x88u, 1u, false }, // 0: invite_to_faction
        { A1201(kRva1201_FactionJoinActionCtor), 0x80u, 1u, false }, // 1: ask_to_join_faction
        { A1201(kRva1201_FactionLeaveActionCtor), 0x78u, 1u, false }, // 2: leave_faction
        { A1201(kRva1201_FactionKickActionCtor), 0x78u, 1u, false }, // 3: kick_from_faction
        { A1201(kRva1201_FactionCreateActionCtor), 0x98u, 1u, true  }, // 4: create_faction
        { A1201(kRva1201_FactionDismantleActionCtor), 0x78u, 1u, false }, // 5: dismantle_faction
        { A1201(kRva1201_FactionAssumeLeadActionCtor), 0x78u, 1u, false }, // 6: assume_leadership
        { A1201(kRva1201_DiploGuaranteeActionCtor), 0x78u, 1u, false }, // 7: guarantee
        { A1201(kRva1201_DiploGuaranteeActionCtor), 0x78u, 0u, false }, // 8: revoke_guarantee
        { A1201(kRva1201_DiploNonAggressionActionCtor), 0x78u, 1u, false }, // 9: non_aggression_pact
        { A1201(kRva1201_DiploNonAggressionActionCtor), 0x78u, 0u, false }, // 10: cancel_nap
        { A1201(kRva1201_DiploRequestDockingActionCtor), 0x78u, 1u, false }, // 11: request_docking_rights
        { A1201(kRva1201_DiploRequestDockingActionCtor), 0x78u, 0u, false }, // 12: revoke_docking_rights
        { A1201(kRva1201_DiploOfferDockingActionCtor), 0x78u, 1u, false }, // 13: offer_docking_rights
        { A1201(kRva1201_DiploOfferDockingActionCtor), 0x78u, 0u, false }, // 14: revoke_offered_docking
    };
    if (actionCode >= 15u) return 0;
    const ActionSpec& sp = kSpecs[actionCode];
    __try {
        void* mem = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(sp.sz);
        if (!mem) return 0;
        void* act = ((void*(__fastcall*)(void*))(g_base + sp.ctor))(mem);
        if (!act) return 0;
        *(uint32_t*)((BYTE*)act + 0x14u) = fromId;
        *(uint32_t*)((BYTE*)act + 0x18u) = fromId;
        *(uint32_t*)((BYTE*)act + 0x1cu) = toId;
        *(uint32_t*)((BYTE*)act + 0x20u) = toId;
        *(unsigned char*)((BYTE*)act + 0x72u) = sp.sendFlag;
        if (sp.setFacName) {
            static const char kDefName[] = "Coalition";
            ((void*(__fastcall*)(void*, const char*, size_t))(g_base + A1201(kRva1201_StringAssign)))((BYTE*)act + 0x78u, kDefName, sizeof(kDefName) - 1);
        }
        return Plan1WrapAndSubmitDiploActionPod(act);
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static int DiplomacyFactionAction(unsigned targetCid, unsigned actionCode) {
    ResearchView own;
    if (!Plan1Diplo1201Ready() || !NativeAdapter_TimeCanControl() || !ResearchCurrent(own) || actionCode >= 15u) return 0;
    uint32_t toId = targetCid;
    if (actionCode == 5u && toId == 0) toId = own.country;
    if ((actionCode == 2u || actionCode == 6u) && toId == 0) {
        uint32_t lid = 0;
        Plan1GetFactionLeaderId(own.owner, &lid);
        toId = lid;
    }
    if (!toId || toId > 32767u) return 0;
    return Plan1SubmitSimpleDiploPod(actionCode, own.country, toId);
}

// ============================================================================
// 2. Send Volunteers (145) & Recall Volunteers (146)
// ============================================================================
static int VolReadCapsPod(uintptr_t senderObj, uintptr_t targetObj, uint32_t targetId, int* outMax, int* outSent) {
    *outMax = 0; *outSent = 0;
    if (!senderObj || !targetObj) return 0;
    __try {
        *outMax = ((int32_t(__fastcall*)(const void*, const void*, int32_t*, int32_t*))(g_base + A1201(kRva1201_VolGetMaxDivisions)))(
            (const void*)senderObj, (const void*)targetObj, nullptr, nullptr);
        uint32_t tid = targetId;
        *outSent = ((int32_t(__fastcall*)(const void*, const uint32_t*))(g_base + A1201(kRva1201_VolGetSentCount)))(
            (const void*)senderObj, &tid);
        return 1;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static bool VolUnitEligiblePod(uintptr_t unitObj) {
    if (!unitObj) return false;
    __try {
        return ((unsigned char(__fastcall*)(const void*))(g_base + A1201(kRva1201_VolUnitIsEligible)))((const void*)unitObj) != 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

static int VolSubmitSendPod(uint32_t fromId, uint32_t toId, uintptr_t* unitPtrs, unsigned unitCount, unsigned char airVol) {
    __try {
        void* mem = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0xb8u);
        if (!mem) return 0;
        void* act = ((void*(__fastcall*)(void*))(g_base + A1201(kRva1201_VolSendActionCtor)))(mem);
        if (!act) return 0;
        *(uint32_t*)((BYTE*)act + 0x14u) = fromId;
        *(uint32_t*)((BYTE*)act + 0x18u) = fromId;
        *(uint32_t*)((BYTE*)act + 0x1cu) = toId;
        *(uint32_t*)((BYTE*)act + 0x20u) = toId;
        *(unsigned char*)((BYTE*)act + 0x72u) = 1u;
        *(unsigned char*)((BYTE*)act + 0xb0u) = airVol ? 1u : 0u;
        if (unitCount > 0 && unitPtrs) {
            FrontNativeArray arr = { unitPtrs, unitCount, unitCount, 0 };
            ((void(__fastcall*)(void*, const void*))(g_base + A1201(kRva1201_VolSendActionSetUnits)))(act, &arr);
        }
        return Plan1WrapAndSubmitDiploActionPod(act);
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static int VolSubmitRecallPod(uint32_t fromId, uint32_t toId, const uint64_t* armyRefs, unsigned count) {
    __try {
        void* mem = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0xc0u);
        if (!mem) return 0;
        void* act = ((void*(__fastcall*)(void*))(g_base + A1201(kRva1201_VolRecallActionCtor)))(mem);
        if (!act) return 0;
        *(uint32_t*)((BYTE*)act + 0x14u) = fromId;
        *(uint32_t*)((BYTE*)act + 0x18u) = fromId;
        *(uint32_t*)((BYTE*)act + 0x1cu) = toId;
        *(uint32_t*)((BYTE*)act + 0x20u) = toId;
        *(unsigned char*)((BYTE*)act + 0x72u) = 1u;
        ((void(__fastcall*)(void*, int, const uint64_t*, unsigned))(g_base + A1201(kRva1201_VolRecallActionSetUnits)))((BYTE*)act + 0x78u, 0, armyRefs, count);
        return Plan1WrapAndSubmitDiploActionPod(act);
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static int DiplomacySendVolunteers(unsigned targetCid, unsigned airFlag, const char* optSpecPath) {
    MilitaryView view;
    if (!Plan1Diplo1201Ready() || !NativeAdapter_TimeCanControl() || !MilitaryRead(view) ||
        !targetCid || targetCid > 32767u || targetCid == view.own.country || airFlag > 1u) return 0;
    uintptr_t targetObj = AutLookupCountryPtr(targetCid);
    if (!targetObj) return 0;
    int maxVol = 0, sentVol = 0;
    if (!VolReadCapsPod(view.own.owner, targetObj, targetCid, &maxVol, &sentVol)) return 0;
    int rem = maxVol - sentVol;
    if (rem <= 0 && !airFlag) return 0;

    std::vector<uint64_t> wantedIds;
    if (optSpecPath) {
        FILE* sf = nullptr;
        if (!fopen_s(&sf, optSpecPath, "rb") && sf) {
            std::string content; char buf[512]; size_t nr = 0;
            while ((nr = fread(buf, 1, sizeof(buf), sf)) > 0) { content.append(buf, nr); if (content.size() > 8192) break; }
            fclose(sf); DeleteFileA(optSpecPath);
            size_t pos = 0;
            while (pos < content.size()) {
                size_t eol = content.find('\n', pos);
                if (eol == std::string::npos) eol = content.size();
                std::string line = content.substr(pos, eol - pos); pos = eol + 1;
                while (!line.empty() && (line.back() == '\r' || line.back() == ' ')) line.pop_back();
                if (line.rfind("unit=", 0) == 0) {
                    uint64_t uid = strtoull(line.c_str() + 5, nullptr, 16);
                    if (uid) wantedIds.push_back(uid);
                }
            }
        }
    }

    std::vector<uintptr_t> unitPtrs;
    if (!wantedIds.empty()) {
        for (uint64_t uid : wantedIds) {
            uintptr_t uObj = MilitaryUnitAddress(view, uid);
            if (!uObj || !VolUnitEligiblePod(uObj)) return 0;
            unitPtrs.push_back(uObj);
            if ((int)unitPtrs.size() >= rem) break;
        }
    } else if (rem > 0) {
        for (const auto& u : view.units) {
            if (u.destination || u.combats) continue;
            uintptr_t uObj = MilitaryUnitAddress(view, u.id);
            if (uObj && VolUnitEligiblePod(uObj)) {
                unitPtrs.push_back(uObj);
                if ((int)unitPtrs.size() >= rem) break;
            }
        }
    }
    if (unitPtrs.empty() && !airFlag) return 0;
    return VolSubmitSendPod(view.own.country, targetCid, unitPtrs.data(), (unsigned)unitPtrs.size(), (unsigned char)airFlag);
}

static uintptr_t VolResolveArmyPod(uint64_t ref) {
    __try {
        uint64_t r = ref;
        uintptr_t p = (uintptr_t)((void*(__fastcall*)(const uint64_t*))(g_base + A1201(kRva1201_PdxRefResolve)))(&r);
        return p ? (p - 0x10u) : 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static int DiplomacyRecallVolunteers(unsigned targetCid) {
    ResearchView own;
    if (!Plan1Diplo1201Ready() || !NativeAdapter_TimeCanControl() || !ResearchCurrent(own) ||
        !targetCid || targetCid > 32767u) return 0;
    uintptr_t data = 0; unsigned cap = 0, cnt = 0;
    if (!Ptr((void*)(own.owner + 0x310u), data) || !Read((void*)(own.owner + 0x318u), &cap, 4) ||
        !Read((void*)(own.owner + 0x31cu), &cnt, 4) || cnt == 0 || cnt > 256 || !data) return 0;
    std::vector<uint64_t> refs;
    for (unsigned i = 0; i < cnt; ++i) {
        uint64_t ref = 0;
        if (!Read((void*)(data + (size_t)i * 8), &ref, 8) || !ref) continue;
        uintptr_t army = VolResolveArmyPod(ref);
        uint32_t ctrl = 0;
        if (army && Read((void*)(army + 0x1e0u), &ctrl, 4) && ctrl == targetCid) refs.push_back(ref);
    }
    if (refs.empty()) return 0;
    return VolSubmitRecallPod(own.country, targetCid, refs.data(), (unsigned)refs.size());
}

// ============================================================================
// 3. Outbound Lend-Lease: Send Convoys/Equipment or Cancel (opcode 147)
// ============================================================================
static int SendLendLeaseSubmitPod(uint32_t fromId, uint32_t toId, int mode, uintptr_t equipPtr, int64_t amountRaw) {
    // mode: 0=once (+0x108), 1=monthly_fixed (+0x88), 2=monthly_pct (+0xc8), 3=cancel (empty + bSend=0)
    __try {
        void* mem = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x148u);
        if (!mem) return 0;
        void* act = ((void*(__fastcall*)(void*))(g_base + A1201(kRva1201_SendLendLeaseActionCtor)))(mem);
        if (!act) return 0;
        *(uint32_t*)((BYTE*)act + 0x14u) = fromId;
        *(uint32_t*)((BYTE*)act + 0x18u) = fromId;
        *(uint32_t*)((BYTE*)act + 0x1cu) = toId;
        *(uint32_t*)((BYTE*)act + 0x20u) = toId;
        *(unsigned char*)((BYTE*)act + 0x72u) = (mode == 3) ? 0u : 1u;
        if (mode != 3 && equipPtr && amountRaw > 0) {
            size_t off = (mode == 0) ? 0x108u : (mode == 1 ? 0x88u : 0xc8u);
            ((void(__fastcall*)(void*, const void*, int64_t))(g_base + A1201(kRva1201_EquipAmountListAdd)))((BYTE*)act + off, (const void*)equipPtr, amountRaw);
        }
        return Plan1WrapAndSubmitDiploActionPod(act);
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static int DiplomacySendLendLease(unsigned targetCid, const char* specPath) {
    ConstructionView view;
    if (!Plan1Diplo1201Ready() || !ProductionCurrent(view) || !NativeAdapter_TimeCanControl() ||
        !targetCid || targetCid > 32767u || targetCid == view.own.country || !specPath) return 0;
    FILE* sf = nullptr;
    if (fopen_s(&sf, specPath, "rb") || !sf) return 0;
    std::string content; char buf[512]; size_t nr = 0;
    while ((nr = fread(buf, 1, sizeof(buf), sf)) > 0) { content.append(buf, nr); if (content.size() > 4096) break; }
    fclose(sf); DeleteFileA(specPath);

    std::string modeStr = "once", eqFilter;
    int varIdx = -1; int64_t amount = 0;
    size_t pos = 0;
    while (pos < content.size()) {
        size_t eol = content.find('\n', pos);
        if (eol == std::string::npos) eol = content.size();
        std::string line = content.substr(pos, eol - pos); pos = eol + 1;
        while (!line.empty() && (line.back() == '\r' || line.back() == ' ')) line.pop_back();
        size_t eq = line.find('='); if (eq == std::string::npos) continue;
        std::string k = line.substr(0, eq), v = line.substr(eq + 1);
        if (k == "mode") modeStr = v;
        else if (k == "variant_index") varIdx = atoi(v.c_str());
        else if (k == "equipment") eqFilter = v;
        else if (k == "amount") amount = _strtoi64(v.c_str(), nullptr, 10);
    }
    int mode = (modeStr == "cancel") ? 3 : (modeStr == "monthly_pct" ? 2 : (modeStr == "monthly" ? 1 : 0));
    if (mode == 3) return SendLendLeaseSubmitPod(view.own.country, targetCid, 3, 0, 0);
    if (amount <= 0 || amount > 10000000) return 0;

    uintptr_t equipPtr = 0;
    if (varIdx >= 0) {
        ProductionVariant(view, (unsigned)varIdx, equipPtr);
    } else if (!eqFilter.empty()) {
        uintptr_t vData = 0; unsigned vCnt = 0;
        if (Ptr((void*)(view.production + 0xa0u), vData) && Read((void*)(view.production + 0xacu), &vCnt, 4) && vCnt <= 4096) {
            for (unsigned i = 0; i < vCnt; ++i) {
                uintptr_t item = 0; std::string nm;
                if (Ptr((void*)(vData + (size_t)i * 8), item) && item && ProductionName(item, nm)) {
                    if (nm == eqFilter || nm.find(eqFilter) != std::string::npos) { equipPtr = item; break; }
                }
            }
        }
    }
    if (!equipPtr) return 0;
    return SendLendLeaseSubmitPod(view.own.country, targetCid, mode, equipPtr, amount * 100000ll);
}

// ============================================================================
// 4. AAT International Market Selling (opcode 148)
// ============================================================================
static int MarketSellSubmitPod(uint32_t ownerTag, uintptr_t equipPtr, int64_t qtyRaw, bool isRelease, int32_t priceLevel) {
    __try {
        __declspec(align(16)) unsigned char stkRes[0x40] = {};
        __declspec(align(16)) unsigned char stkRel[0x40] = {};
        ((void(__fastcall*)(void*))(g_base + A1201(kRva1201_EquipAmountListCtor)))(stkRes);
        ((void(__fastcall*)(void*))(g_base + A1201(kRva1201_EquipAmountListCtor)))(stkRel);
        ((void(__fastcall*)(void*, const void*, int64_t))(g_base + A1201(kRva1201_EquipAmountListAdd)))(
            isRelease ? stkRel : stkRes, (const void*)equipPtr, qtyRaw);
        void* mem = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0xb0u);
        if (!mem) return 0;
        // NOTE: 0x1bb19f0 takes ownerTag BY VALUE and frees/zeroes stkRes & stkRel buffers!
        void* cmd = ((void*(__fastcall*)(void*, uint32_t, void*, void*))(g_base + A1201(kRva1201_MarketSellTransferCmdCtor)))(mem, ownerTag, stkRes, stkRel);
        if (!OfficerCommandQueueSubmit(cmd, A1201(0x2abc650u))) return 0;
        if (!isRelease && priceLevel >= 0 && priceLevel <= 2) {
            void* pmem = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x40u);
            if (pmem) {
                void* pcmd = ((void*(__fastcall*)(void*, uint32_t, const void*, int32_t))(g_base + A1201(kRva1201_MarketOverridePriceCmdCtor)))(
                    pmem, ownerTag, (const void*)equipPtr, priceLevel);
                OfficerCommandQueueSubmit(pcmd, A1201(0x2abc4c0u));
            }
        }
        return 1;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static int MarketClearAllPod(uint32_t ownerTag) {
    __try {
        void* mem = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x30u);
        if (!mem) return 0;
        void* cmd = ((void*(__fastcall*)(void*, uint32_t))(g_base + A1201(kRva1201_MarketClearStockpileCmdCtor)))(mem, ownerTag);
        return OfficerCommandQueueSubmit(cmd, A1201(0x2b32458u)) ? 1 : 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static int MarketSellEquipment(unsigned variantChoiceIndex, unsigned packedPriceAndQty) {
    // high byte = price_level (0=low, 1=normal, 2=high, 0xfe=cancel/release qty, 0xff=clear all listings)
    // low 24 bits = quantity
    ConstructionView view;
    if (!MarketSell1201Ready() || !NativeAdapter_TimeCanControl() || !ProductionCurrent(view)) return 0;
    unsigned mode = (packedPriceAndQty >> 24) & 0xffu;
    unsigned qty = packedPriceAndQty & 0xffffffu;
    if (mode == 0xffu) return MarketClearAllPod(view.own.country);
    if (qty == 0u || (mode > 2u && mode != 0xfeu)) return 0;
    uintptr_t equipPtr = 0;
    if (!ProductionVariant(view, variantChoiceIndex, equipPtr) || !equipPtr) return 0;
    return MarketSellSubmitPod(view.own.country, equipPtr, (int64_t)qty * 100000ll, mode == 0xfeu, (mode <= 2u) ? (int32_t)mode : -1);
}

// ============================================================================
// 5. Release Nation as Puppet / Free (opcode 149) + Releasable Tags Readout
// ============================================================================
static bool ReleaseCanReleasePod(uintptr_t ownerObj, uint32_t subjTag, unsigned char bReturn) {
    if (!ownerObj || !subjTag) return false;
    __try {
        uint32_t t = subjTag;
        return ((unsigned char(__fastcall*)(const void*, const uint32_t*, void*, unsigned char))(g_base + A1201(kRva1201_CountryCanRelease)))(
            (const void*)ownerObj, &t, nullptr, bReturn) != 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

static int ReleaseSubmitPod(uint32_t ownerId, uint32_t subjId, unsigned char bReturn, unsigned char bAsPuppet, unsigned char bRetainCores) {
    __try {
        void* mem = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x38u);
        if (!mem) return 0;
        uint32_t oc = ownerId, sc = subjId;
        void* cmd = ((void*(__fastcall*)(void*, const uint32_t*, const uint32_t*))(g_base + A1201(kRva1201_ReleaseCountryCmdCtor)))(mem, &oc, &sc);
        if (!cmd || !ResearchObject((uintptr_t)cmd, A1201(0x2a17428u))) return 0;
        *(unsigned char*)((BYTE*)cmd + 0x30u) = bReturn;
        *(unsigned char*)((BYTE*)cmd + 0x31u) = bAsPuppet;
        *(unsigned char*)((BYTE*)cmd + 0x32u) = bRetainCores;
        *(uint32_t*)((BYTE*)cmd + 0x34u) = 0u; // NEVER play_as!
        return OfficerCommandQueueSubmit(cmd, A1201(0x2a17428u)) ? 1 : 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static void ReleasableCountriesJson(FILE* f) {
    if (!Plan1Diplo1201Ready()) return;
    ResearchView own;
    if (!ResearchCurrent(own)) return;
    std::set<uint32_t> candTags;
    uintptr_t sData = 0; unsigned sCnt = 0;
    if (Ptr((void*)(own.owner + 0x460u), sData) && Read((void*)(own.owner + 0x46cu), &sCnt, 4) && sCnt <= 2048 && sData) {
        for (unsigned i = 0; i < sCnt; ++i) {
            uintptr_t st = 0; uint32_t cOwn = 0, cCtrl = 0;
            if (!Ptr((void*)(sData + (size_t)i * 8), st) || !st) continue;
            if (!Read((void*)(st + 0xc8u), &cOwn, 4) || !Read((void*)(st + 0xccu), &cCtrl, 4) || cOwn != cCtrl) continue;
            uintptr_t kData = 0; unsigned kCnt = 0;
            if (Ptr((void*)(st + 0xb0u), kData) && Read((void*)(st + 0xbcu), &kCnt, 4) && kCnt <= 32 && kData) {
                for (unsigned j = 0; j < kCnt; ++j) {
                    uint32_t tid = 0;
                    if (Read((void*)(kData + (size_t)j * 4), &tid, 4) && tid && tid != own.country) candTags.insert(tid);
                }
            }
        }
    }
    fprintf(f, ",\"release_nation_supported\":true,\"releasable_countries\":[");
    bool first = true;
    for (uint32_t tid : candTags) {
        uintptr_t tPtr = AutLookupCountryPtr(tid);
        int32_t exists = 0;
        if (tPtr) Read((void*)(tPtr + 0x484u), &exists, 4);
        bool canRel = (exists == 0) && ReleaseCanReleasePod(own.owner, tid, 0u);
        bool canRet = (exists > 0) && ReleaseCanReleasePod(own.owner, tid, 1u);
        if (!canRel && !canRet) continue;
        std::string ttag;
        TradeTag(own, tid, ttag);
        fprintf(f, "%s{\"country_id\":%u,\"tag\":", first ? "" : ",", tid);
        first = false;
        ResearchJsonString(f, ttag);
        fprintf(f, ",\"can_release\":%s,\"can_return_territory\":%s}", canRel ? "true" : "false", canRet ? "true" : "false");
    }
    fprintf(f, "]");
}

static unsigned g_relSubjectCid = 0;
static unsigned char g_relWasReturn = 0;

static int PoliticsReleaseNation(unsigned subjectCid, unsigned flags) {
    // flags: bit 0 = as_puppet (1), bit 1 = retain_cores (2), bit 2 = return_territory (4)
    ResearchView own;
    if (!Plan1Diplo1201Ready() || !NativeAdapter_TimeCanControl() || !ResearchCurrent(own) ||
        !subjectCid || subjectCid > 32767u || subjectCid == own.country || flags > 7u) return 0;
    unsigned char bPuppet = (flags & 1u) ? 1u : 0u;
    unsigned char bRetain = (flags & 2u) ? 1u : 0u;
    unsigned char bReturn = (flags & 4u) ? 1u : 0u;
    if (bReturn) bPuppet = 0u;
    if (!ReleaseCanReleasePod(own.owner, subjectCid, bReturn)) return 0;
    g_relSubjectCid = subjectCid;
    g_relWasReturn = bReturn;
    return ReleaseSubmitPod(own.country, subjectCid, bReturn, bPuppet, bRetain);
}

static int PoliticsNationReleasedCheck() {
    ResearchView own;
    if (!Plan1Diplo1201Ready() || !ResearchCurrent(own) || !g_relSubjectCid) return -1;
    if (g_relWasReturn) return !ReleaseCanReleasePod(own.owner, g_relSubjectCid, 1u) ? 1 : 0;
    uintptr_t tPtr = AutLookupCountryPtr(g_relSubjectCid);
    int32_t exists = 0;
    if (!tPtr || !Read((void*)(tPtr + 0x484u), &exists, 4)) return -1;
    return exists > 0 ? 1 : 0;
}

// ============================================================================
// 6. Become Spy Master (opcode 150) + SpyMaster Readout Helper
// ============================================================================
static uint32_t IntelReadFactionSpyMaster(uintptr_t countryObj) {
    uintptr_t dip = 0, fac = 0, headArr = 0;
    if (!countryObj || !Ptr((void*)(countryObj + 0xf88u), dip) || !dip) return 0;
    if (!Ptr((void*)(dip + 0x2d8u), fac) || !fac) return 0;
    if (!Ptr((void*)(fac + 0x8d0u), headArr) || !headArr) return 0;
    uint32_t sm = 0;
    Read((void*)(headArr + 8), &sm, 4);
    return sm;
}

static bool IntelCanBecomeSpyMasterPod(uintptr_t agencyPtr) {
    if (!agencyPtr) return false;
    __try {
        return ((unsigned char(__fastcall*)(void*, unsigned char, void*, int32_t))(g_base + A1201(kRva1201_IntelCanBecomeSpyMaster)))(
            (void*)agencyPtr, 0u, nullptr, 0) != 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

static int IntelSubmitBecomeSpyMasterPod(uint32_t ownerId, uint32_t existingSmId) {
    __try {
        if (existingSmId == 0u) {
            void* mem = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x30u);
            if (!mem) return 0;
            uint32_t oc = ownerId;
            void* cmd = ((void*(__fastcall*)(void*, const uint32_t*))(g_base + A1201(kRva1201_IntelBecomeSpyMasterCmdCtor)))(mem, &oc);
            return OfficerCommandQueueSubmit(cmd, A1201(0x2aac140u)) ? 1 : 0;
        }
        // Existing faction Spy Master: submit CTransferSpyMasterAction (VT 0x2a103d0, ctor 0x1186a50)
        void* mem = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x78u);
        if (!mem) return 0;
        void* act = ((void*(__fastcall*)(void*))(g_base + A1201(kRva1201_IntelBecomeSpyMasterActionCtor)))(mem);
        if (!act) return 0;
        *(uint32_t*)((BYTE*)act + 0x14u) = ownerId;
        *(uint32_t*)((BYTE*)act + 0x18u) = ownerId;
        *(uint32_t*)((BYTE*)act + 0x1cu) = existingSmId;
        *(uint32_t*)((BYTE*)act + 0x20u) = existingSmId;
        *(unsigned char*)((BYTE*)act + 0x72u) = 1u;
        return Plan1WrapAndSubmitDiploActionPod(act);
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

static int IntelligenceBecomeSpyMaster() {
    ResearchView own;
    if (!Intelligence1201Ready() || !Plan1Diplo1201Ready() || !NativeAdapter_TimeCanControl() || !ResearchCurrent(own)) return 0;
    uintptr_t agency = 0;
    if (!Ptr((void*)(own.owner + 0xfc0u), agency) || !agency || !ResearchObject(agency, A1201(0x2a031a0u))) return 0;
    uint32_t curSm = IntelReadFactionSpyMaster(own.owner);
    if (curSm == own.country) return 0;
    if (curSm == 0u && !IntelCanBecomeSpyMasterPod(agency)) return 0;
    return IntelSubmitBecomeSpyMasterPod(own.country, curSm);
}

static int IntelligenceSpyMasterConfirmedCheck() {
    ResearchView own;
    if (!Intelligence1201Ready() || !ResearchCurrent(own)) return -1;
    return IntelReadFactionSpyMaster(own.owner) == own.country ? 1 : 0;
}

// HOI4 1.20.1.0 native diplomatic & international market bindings:
// - diplomacy.improve_relations / diplomacy.stop_improving (CImproveRelationAction)
// - diplomacy.request_military_access (CMilitaryAccessAction)
// - diplomacy.send_attache (CSendAttacheAction)
// - diplomacy.request_market_access (NInternationalMarket::CRequestMarketAccessRightsAction)
// - diplomacy.request_lend_lease (CIncomingLendLeaseAction)
// - market.observe / market.purchase (NInternationalMarket::CRequestEquipmentPurchaseAction)
// Strictly gated on exact 1.20.1.0 build SHA256; unknown builds fail closed.

static unsigned g_maImproveTarget = 0;
static bool g_maImproveStart = true;
static unsigned g_maAccessTarget = 0, g_maAccessCountry = 0;
static bool g_maAccessSent = false;
static unsigned g_maAttacheTarget = 0, g_maAttacheCountry = 0;
static bool g_maAttacheSend = true, g_maAttacheSent = false;
static unsigned g_maMarketAccessTarget = 0, g_maMarketAccessCountry = 0;
static bool g_maMarketAccessReq = true, g_maMarketAccessSent = false;
static unsigned g_maLendLeaseTarget = 0, g_maLendLeaseCountry = 0;
static bool g_maLendLeaseSent = false;

struct MarketOfferQuote {
    unsigned sellerId = 0;
    uintptr_t equipPtr = 0;
    unsigned maxAmount = 0;
    int priceLevel = 1;
    std::string equipKey;
};
static uint64_t g_marketQuoteWorld = 0, g_marketQuoteRev = 0;
static unsigned g_marketQuoteCountry = 0;
static std::vector<MarketOfferQuote> g_marketQuotes;
static unsigned g_maPurchaseSeller = 0, g_maPurchaseCountry = 0;
static unsigned g_maPurchaseBeforeReqs = 0, g_maPurchaseBeforeContracts = 0;
static bool g_maPurchaseSent = false;

bool MarketAid1201Ready() {
    if (!AgentVersion120x(g_sha.c_str()) || !WorldDiplomacyBindings() || !InventoryBindings()) return false;
    DWORD vt = 0;
    if (!ResearchType(vt, ".?AVCImproveRelationAction@@") || vt != A1201(0x2a0d6e0u)) return false;
    if (!ResearchType(vt, ".?AVCImproveRelationsRelation@@") || vt != A1201(0x29e1c58u)) return false;
    if (!ResearchType(vt, ".?AVCMilitaryAccessAction@@") || vt != A1201(0x2a0ce00u)) return false;
    if (!ResearchType(vt, ".?AVCMilitaryAccessRelation@@") || vt != A1201(kRva1201_MilAccessRelationVtblA)) return false;
    if (!ResearchType(vt, ".?AVCSendAttacheAction@@") || vt != A1201(0x2a0d918u)) return false;
    if (!ResearchType(vt, ".?AVCAttacheRelation@@") || vt != A1201(0x29e1d18u)) return false;
    if (!ResearchType(vt, ".?AVCRequestMarketAccessRightsAction@NInternationalMarket@@") || vt != A1201(0x2a395e8u)) return false;
    if (!ResearchType(vt, ".?AVCMarketAccessRightsRelation@NInternationalMarket@@") || vt != A1201(0x2a9fbb8u)) return false;
    if (!ResearchType(vt, ".?AVCIncomingLendLeaseAction@@") || vt != A1201(0x2a4fb10u)) return false;
    const DWORD funcs[] = {
        A1201(kRva1201_DiploImproveRelationsActionCtor), A1201(kRva1201_DiploMilitaryAccessActionCtor), A1201(kRva1201_DiploSendAttacheActionCtor), A1201(kRva1201_MarketAccessActionCtor), A1201(kRva1201_LendLeaseTempCtor), A1201(kRva1201_LendLeaseTempClone), A1201(kRva1201_LendLeaseTempSetFlag),
        A1201(kRva1201_DiploActionIsAvailable), A1201(kRva1201_DiploActionEvalScore), A1201(kRva1201_DiploActionWillAccept), A1201(kRva1201_DiploWrapActionToCmd), A1201(0x11c5c70u), A1201(kRva1201_CountryGetOpinion), A1201(kRva1201_OperatorNew),
        A1201(kRva1201_StringArrayDtor), A1201(kRva1201_OperatorDelete)
    };
    for (DWORD fn : funcs) {
        if (!TimeCode(fn, 16)) return false;
    }
    return true;
}

bool MarketPurchase1201Ready() {
    if (!MarketAid1201Ready()) return false;
    DWORD vt = 0;
    if (!ResearchType(vt, ".?AVCRequestEquipmentPurchaseAction@NInternationalMarket@@") || vt != A1201(0x2ab4270u)) return false;
    if (!ResearchType(vt, ".?AVCPurchaseContract@NInternationalMarket@@") || vt != A1201(0x29ed120u)) return false;
    if (!ResearchType(vt, ".?AVCPurchaseRequest@NInternationalMarket@@") || vt != A1201(0x2aa6a28u)) return false;
    const DWORD funcs[] = { A1201(kRva1201_EquipAmountListCtor), A1201(kRva1201_EquipAmountListAdd), A1201(kRva1201_MarketFilterDraft), A1201(kRva1201_MarketBuildContractData), A1201(kRva1201_MarketPurchaseActionCtor), A1201(kRva1201_MarketLookupPriceLevel) };
    for (DWORD fn : funcs) {
        if (!TimeCode(fn, 16)) return false;
    }
    return true;
}

static void Dip1201DestroyAction(void* action) {
    if (!action) return;
    __try {
        ((void (__fastcall*)(void*, unsigned))(*(void***)action)[0])(action, 1);
    } __except (EXCEPTION_EXECUTE_HANDLER) {}
}

static bool Dip1201EvalAction(void* action, bool& canPerform, bool& willAccept, int& score, bool evalAccept = true) {
    canPerform = false;
    willAccept = false;
    score = 0;
    if (!action) return false;
    __try {
        bool avail = ((unsigned char (__fastcall*)(void*))(g_base + A1201(kRva1201_DiploActionIsAvailable)))(action) != 0;
        if (!avail) return true;
        canPerform = ((unsigned char (__fastcall*)(void*, void*, int))(*(void***)action)[39])(action, nullptr, 0) != 0;
        if (!canPerform) return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        canPerform = false;
        return false;
    }
    if (!evalAccept) {
        willAccept = true;
        return true;
    }
    __try {
        struct NativePdxArray { void* data; int cap; int count; void* alloc; };
        NativePdxArray reasons = {};
        ((void* (__fastcall*)(void*))(g_base + A1201(kRva1201_StringArrayDtor)))(&reasons);
        score = ((int (__fastcall*)(void*, void*, unsigned char, unsigned char))(g_base + A1201(kRva1201_DiploActionEvalScore)))(action, &reasons, 0, 1);
        willAccept = ((unsigned char (__fastcall*)(void*, int))(g_base + A1201(kRva1201_DiploActionWillAccept)))(action, score) != 0;
        if (reasons.data) {
            BYTE* elem = (BYTE*)reasons.data;
            for (int i = 0; i < reasons.count; ++i, elem += 0x28) {
                uint64_t cap = *(uint64_t*)(elem + 0x18);
                if (cap > 0xf) {
                    void* p = *(void**)elem;
                    size_t bytes = (size_t)cap + 1;
                    if (bytes >= 0x1000) {
                        p = ((void**)p)[-1];
                        bytes += 0x27;
                    }
                    ((void (__fastcall*)(void*, size_t))(g_base + A1201(kRva1201_OperatorDelete)))(p, bytes);
                }
            }
            if (reasons.alloc) {
                ((void (__fastcall*)(void*, void*))(*(void***)reasons.alloc)[2])(reasons.alloc, reasons.data);
            }
        }
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        willAccept = false;
        score = 0;
        return true;
    }
}

static bool Dip1201QueuedOnTarget(uintptr_t targetObj, DWORD expectedVt, unsigned expectedKey, unsigned senderId, unsigned targetId) {
    uintptr_t ai = 0, items = 0;
    unsigned count = 0;
    if (!targetObj || !Ptr((void*)(targetObj + 0xff8), ai) || !ai) return false;
    if (!Ptr((void*)(ai + 8), items) || !Read((void*)(ai + 0x14), &count, 4) || count > 1024 || (count && !items)) return false;
    for (unsigned i = 0; i < count; ++i) {
        uintptr_t wrap = 0, act = 0;
        unsigned kind = 0, fromId = 0, toId = 0;
        if (!Ptr((void*)(items + (size_t)i * 8), wrap) || !wrap) continue;
        if (!Ptr((void*)(wrap + 0x18), act) || !act || !ResearchObject(act, expectedVt)) continue;
        if (!Read((void*)(act + 8), &kind, 4) || kind != expectedKey) continue;
        if (!Read((void*)(act + 0x14), &fromId, 4) || !Read((void*)(act + 0x1c), &toId, 4)) continue;
        if (fromId == senderId && toId == targetId) return true;
    }
    return false;
}

static int Dip1201WrapAndSubmit(void* action) {
    if (!action) return 0;
    void* cmd = WarWrap(action);
    if (!cmd) return 0;
    return ExerciseSubmit(cmd, A1201(0x2a0c168u), A1201(0x11c5c70u));
}

static bool Dip1201RelationPtr(const ResearchView& own, unsigned targetId, unsigned relOffset, uintptr_t& relOut) {
    relOut = 0;
    uintptr_t entry = 0;
    if (!DiplomacyRelationEntry(own, own.owner, targetId, entry)) return false;
    return Ptr((void*)(entry + relOffset), relOut);
}

static bool Dip1201HasImprove(const ResearchView& own, unsigned targetId, bool& active) {
    active = false;
    uintptr_t rel = 0;
    if (!Dip1201RelationPtr(own, targetId, 0x1f8u, rel)) return false;
    if (!rel) return true;
    unsigned from = 0, to = 0;
    if (!ResearchObject(rel, A1201(0x29e1c58u)) || !Read((void*)(rel + 0x10), &from, 4) || !Read((void*)(rel + 0x14), &to, 4)) return false;
    active = (from == own.country && to == targetId);
    return true;
}

static bool Dip1201HasMilAccess(const ResearchView& own, unsigned targetId, bool& active) {
    active = false;
    uintptr_t rel = 0, tbl = 0;
    if (!Dip1201RelationPtr(own, targetId, 0x2a0u, rel)) return false;
    if (!rel) return true;
    if (!Ptr((void*)rel, tbl)) return false;
    if (tbl != (uintptr_t)(g_base + A1201(kRva1201_MilAccessRelationVtblA)) && tbl != (uintptr_t)(g_base + A1201(kRva1201_MilAccessRelationVtblB))) return false;
    active = true;
    return true;
}

static bool Dip1201HasAttache(const ResearchView& own, unsigned targetId, bool& active) {
    active = false;
    uintptr_t rel = 0;
    if (!Dip1201RelationPtr(own, targetId, 0x208u, rel)) return false;
    if (!rel) return true;
    active = ResearchObject(rel, A1201(0x29e1d18u));
    return true;
}

static bool Dip1201HasMarketAccess(const ResearchView& own, unsigned targetId, bool& active) {
    active = false;
    uintptr_t rel = 0;
    if (!Dip1201RelationPtr(own, targetId, 0x280u, rel)) return false;
    if (!rel) return true;
    active = ResearchObject(rel, A1201(0x2a9fbb8u));
    return true;
}

static void* Dip1201BuildSimpleAction(const ResearchView& own, unsigned targetId, DWORD ctorRva, DWORD vtRva, unsigned expectedKey, unsigned char expectedUnilateral, bool sendMode) {
    if (!own.country || !targetId || targetId == own.country) return nullptr;
    void* action = ((void* (__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x78);
    if (!action) return nullptr;
    __try {
        ((void* (__fastcall*)(void*))(g_base + ctorRva))(action);
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return nullptr;
    }
    if (!ResearchObject((uintptr_t)action, vtRva)) {
        Dip1201DestroyAction(action);
        return nullptr;
    }
    BYTE* b = (BYTE*)action;
    unsigned key = 0, resMode = 99;
    unsigned char uni = 99, mode = 99;
    if (!Read(b + 8, &key, 4) || key != expectedKey ||
        !Read(b + 0x10, &uni, 1) || uni != expectedUnilateral ||
        !Read(b + 0x68, &resMode, 4) || resMode != 0 ||
        !Read(b + 0x72, &mode, 1) || mode != 1) {
        Dip1201DestroyAction(action);
        return nullptr;
    }
    *(unsigned*)(b + 0x14) = own.country;
    *(unsigned*)(b + 0x18) = own.country;
    *(unsigned*)(b + 0x1c) = targetId;
    *(unsigned*)(b + 0x20) = targetId;
    b[0x72] = sendMode ? 1 : 0;
    return action;
}

static void* Dip1201BuildMarketAccessAction(const ResearchView& own, unsigned targetId, bool requestMode) {
    if (!own.country || !targetId || targetId == own.country) return nullptr;
    int raw = 0;
    if (!Read((void*)(own.state + NativeAdapter_Field(NFL_GD_RAW)), &raw, 4) || raw <= 0) return nullptr;
    struct MaDateBox { void* vt1; int raw; int pad; void* vt2; };
    MaDateBox dateBox = { (void*)(g_base + A1201(kRva1201_MarketDateBoxVtblA)), raw, 0, (void*)(g_base + A1201(kRva1201_MarketDateBoxVtblB)) };
    void* action = ((void* (__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x80);
    if (!action) return nullptr;
    __try {
        ((void* (__fastcall*)(void*, const unsigned*, const unsigned*, void*))(g_base + A1201(kRva1201_MarketAccessActionCtor)))(action, &own.country, &targetId, &dateBox);
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return nullptr;
    }
    if (!ResearchObject((uintptr_t)action, A1201(0x2a395e8u))) {
        Dip1201DestroyAction(action);
        return nullptr;
    }
    BYTE* b = (BYTE*)action;
    unsigned key = 0;
    if (!Read(b + 8, &key, 4) || key != 0x3580u) {
        Dip1201DestroyAction(action);
        return nullptr;
    }
    b[0x72] = requestMode ? 1 : 0;
    return action;
}

struct LendLeaseArchetypeRow {
    unsigned index = 0;
    uintptr_t ptr = 0;
    std::string key;
};

static bool LendLeaseArchetypesRead(std::vector<LendLeaseArchetypeRow>& out) {
    out.clear();
    if (!InventoryShortagesBindings()) return false;
    uintptr_t eqDb = 0, items = 0;
    unsigned count = 0;
    if (!Ptr(g_base + A1194(0x33dd300), eqDb) || !ResearchObject(eqDb, A1194(0x29b5f40)) ||
        !Ptr((void*)(eqDb + 0x80), items) || !Read((void*)(eqDb + 0x8c), &count, 4) || count > 1024 || (count && !items)) {
        return false;
    }
    std::set<std::string> seen;
    unsigned idx = 0;
    for (unsigned i = 0; i < count; ++i) {
        uintptr_t arch = 0;
        unsigned char isArch = 0;
        NativeString text = {};
        if (!Ptr((void*)(items + (size_t)i * 8), arch) || !arch || !ResearchObject(arch, A1194(0x29b5e20))) continue;
        if (!Read((void*)(arch + EQ_OFF(0x5b5)), &isArch, 1) || !isArch) continue;
        if (!Read((void*)(arch + 0x18), &text, sizeof(text)) || !text.size || text.size > 240 || text.cap < text.size) continue;
        std::string key(text.size, '\0');
        if (!Read(NativeString_Data(&text), key.data(), text.size) || !seen.insert(key).second) continue;
        out.push_back({ ++idx, arch, std::move(key) });
    }
    return !out.empty();
}

static void* Dip1201BuildLendLeaseAction(const ResearchView& own, unsigned donorId, uintptr_t archPtr, bool requestFuel) {
    if (!own.country || !donorId || donorId == own.country || (!archPtr && !requestFuel)) return nullptr;
    void* temp = ((void* (__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x168);
    if (!temp) return nullptr;
    __try {
        ((void* (__fastcall*)(void*))(g_base + A1201(kRva1201_LendLeaseTempCtor)))(temp);
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return nullptr;
    }
    if (!ResearchObject((uintptr_t)temp, A1201(0x2a4fb10u))) {
        Dip1201DestroyAction(temp);
        return nullptr;
    }
    BYTE* b = (BYTE*)temp;
    *(unsigned*)(b + 0x14) = own.country;
    *(unsigned*)(b + 0x18) = own.country;
    *(unsigned*)(b + 0x1c) = donorId;
    *(unsigned*)(b + 0x20) = donorId;
    b[0x72] = 1;
    if (requestFuel) {
        __try {
            ((void (__fastcall*)(void*, unsigned char))(g_base + A1201(kRva1201_LendLeaseTempSetFlag)))(temp, 1);
        } __except (EXCEPTION_EXECUTE_HANDLER) {
            Dip1201DestroyAction(temp);
            return nullptr;
        }
        return temp;
    }
    // Populate CPdxArray<CEquipmentArchetype*> on temp, then Clone via HOI4 native allocator!
    uintptr_t localArch = archPtr;
    *(uintptr_t*)(b + 0x148) = (uintptr_t)&localArch;
    *(unsigned*)(b + 0x150) = 1;
    *(unsigned*)(b + 0x154) = 1;
    void* cloned = nullptr;
    __try {
        cloned = ((void* (__fastcall*)(void*))(g_base + A1201(kRva1201_LendLeaseTempClone)))(temp);
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        cloned = nullptr;
    }
    // Zero out stack pointer before destroying temp so dtor never frees stack memory.
    *(uintptr_t*)(b + 0x148) = 0;
    *(unsigned*)(b + 0x150) = 0;
    *(unsigned*)(b + 0x154) = 0;
    Dip1201DestroyAction(temp);
    if (!cloned || !ResearchObject((uintptr_t)cloned, A1201(0x2a4fb10u))) {
        Dip1201DestroyAction(cloned);
        return nullptr;
    }
    return cloned;
}

// --- 1. Improve / Stop Improving Relations (1.20.1.0) ---
int DiplomacyChange1201(unsigned targetId, bool start) {
    ResearchView own;
    if (!targetId || !NativeAdapter_TimeCanControl() || !MarketAid1201Ready() || !ResearchCurrent(own)) return 0;
    bool active = false;
    if (!Dip1201HasImprove(own, targetId, active) || active == start) return 0;
    void* act = Dip1201BuildSimpleAction(own, targetId, A1201(kRva1201_DiploImproveRelationsActionCtor), A1201(0x2a0d6e0u), 0x2cd7u, 1, start);
    if (!act) return 0;
    bool canPerform = false, willAcc = false;
    int sc = 0;
    if (!Dip1201EvalAction(act, canPerform, willAcc, sc, false) || !canPerform) {
        Dip1201DestroyAction(act);
        return 0;
    }
    g_maImproveTarget = targetId;
    g_maImproveStart = start;
    return Dip1201WrapAndSubmit(act);
}

int DiplomacyChanged1201(unsigned targetId, bool start) {
    ResearchView own;
    bool active = false;
    if (targetId != g_maImproveTarget || start != g_maImproveStart || !MarketAid1201Ready() || !ResearchCurrent(own)) return -1;
    if (!Dip1201HasImprove(own, targetId, active)) return -1;
    return (active == start) ? 1 : 0;
}

// --- 2. Request Military Access (1.20.1.0) ---
int MilitaryAccessRequest1201(unsigned targetId) {
    ResearchView own;
    if (!targetId || !NativeAdapter_TimeCanControl() || !MarketAid1201Ready() || !ResearchCurrent(own)) return 0;
    bool hasAcc = false;
    if (!Dip1201HasMilAccess(own, targetId, hasAcc) || hasAcc) return 0;
    void* act = Dip1201BuildSimpleAction(own, targetId, A1201(kRva1201_DiploMilitaryAccessActionCtor), A1201(0x2a0ce00u), 0x2934u, 0, true);
    if (!act) return 0;
    bool canPerform = false, willAcc = false;
    int sc = 0;
    if (!Dip1201EvalAction(act, canPerform, willAcc, sc, false) || !canPerform) {
        Dip1201DestroyAction(act);
        return 0;
    }
    g_maAccessCountry = own.country;
    g_maAccessTarget = targetId;
    g_maAccessSent = true;
    return Dip1201WrapAndSubmit(act);
}

int MilitaryAccessConfirmed1201(unsigned targetId) {
    ResearchView own;
    uintptr_t tgtObj = 0;
    if (!g_maAccessSent || targetId != g_maAccessTarget || !MarketAid1201Ready() || !ResearchCurrent(own) || own.country != g_maAccessCountry) return -1;
    bool hasAcc = false;
    if (Dip1201HasMilAccess(own, targetId, hasAcc) && hasAcc) return 1;
    if (WarCountry(own, targetId, tgtObj) && Dip1201QueuedOnTarget(tgtObj, A1201(0x2a0ce00u), 0x2934u, own.country, targetId)) return 1;
    void* act = Dip1201BuildSimpleAction(own, targetId, A1201(kRva1201_DiploMilitaryAccessActionCtor), A1201(0x2a0ce00u), 0x2934u, 0, true);
    if (act) {
        bool canP = false, willA = false;
        int sc = 0;
        bool ok = Dip1201EvalAction(act, canP, willA, sc);
        Dip1201DestroyAction(act);
        if (ok && !canP) return 1;
    }
    return 0;
}

// --- 3. Send / Recall Military Attache (1.20.1.0) ---
static int DiplomacySendAttache(unsigned targetId, unsigned modeFlag) {
    ResearchView own;
    if (!targetId || modeFlag > 1 || !NativeAdapter_TimeCanControl() || !MarketAid1201Ready() || !ResearchCurrent(own)) return 0;
    bool send = (modeFlag == 0);
    bool hasAtt = false;
    if (!Dip1201HasAttache(own, targetId, hasAtt) || hasAtt == send) return 0;
    void* act = Dip1201BuildSimpleAction(own, targetId, A1201(kRva1201_DiploSendAttacheActionCtor), A1201(0x2a0d918u), 0x38d9u, 1, send);
    if (!act) return 0;
    bool canPerform = false, willAcc = false;
    int sc = 0;
    if (!Dip1201EvalAction(act, canPerform, willAcc, sc, false) || !canPerform) {
        Dip1201DestroyAction(act);
        return 0;
    }
    g_maAttacheCountry = own.country;
    g_maAttacheTarget = targetId;
    g_maAttacheSend = send;
    g_maAttacheSent = true;
    return Dip1201WrapAndSubmit(act);
}

static int DiplomacySendAttacheConfirmed(unsigned targetId, unsigned modeFlag) {
    ResearchView own;
    uintptr_t tgtObj = 0;
    bool send = (modeFlag == 0);
    if (!g_maAttacheSent || targetId != g_maAttacheTarget || send != g_maAttacheSend || !MarketAid1201Ready() || !ResearchCurrent(own) || own.country != g_maAttacheCountry) return -1;
    bool hasAtt = false;
    if (Dip1201HasAttache(own, targetId, hasAtt) && hasAtt == send) return 1;
    if (send && WarCountry(own, targetId, tgtObj) && Dip1201QueuedOnTarget(tgtObj, A1201(0x2a0d918u), 0x38d9u, own.country, targetId)) return 1;
    void* act = Dip1201BuildSimpleAction(own, targetId, A1201(kRva1201_DiploSendAttacheActionCtor), A1201(0x2a0d918u), 0x38d9u, 1, send);
    if (act) {
        bool canP = false, willA = false;
        int sc = 0;
        bool ok = Dip1201EvalAction(act, canP, willA, sc);
        Dip1201DestroyAction(act);
        if (ok && !canP) return 1;
    }
    return 0;
}

// --- 4. Request / Revoke Market Access Rights (1.20.1.0) ---
static int MarketRequestAccess(unsigned targetId, unsigned modeFlag) {
    ResearchView own;
    if (!targetId || modeFlag > 1 || !NativeAdapter_TimeCanControl() || !MarketAid1201Ready() || !ResearchCurrent(own)) return 0;
    bool req = (modeFlag == 0);
    void* act = Dip1201BuildMarketAccessAction(own, targetId, req);
    if (!act) return 0;
    bool canPerform = false, willAcc = false;
    int sc = 0;
    if (!Dip1201EvalAction(act, canPerform, willAcc, sc, false) || !canPerform) {
        Dip1201DestroyAction(act);
        return 0;
    }
    g_maMarketAccessCountry = own.country;
    g_maMarketAccessTarget = targetId;
    g_maMarketAccessReq = req;
    g_maMarketAccessSent = true;
    return Dip1201WrapAndSubmit(act);
}

static int MarketRequestAccessConfirmed(unsigned targetId, unsigned modeFlag) {
    ResearchView own;
    uintptr_t tgtObj = 0;
    bool req = (modeFlag == 0);
    if (!g_maMarketAccessSent || targetId != g_maMarketAccessTarget || req != g_maMarketAccessReq || !MarketAid1201Ready() || !ResearchCurrent(own) || own.country != g_maMarketAccessCountry) return -1;
    bool hasMA = false;
    if (Dip1201HasMarketAccess(own, targetId, hasMA) && hasMA == req) return 1;
    if (req && WarCountry(own, targetId, tgtObj) && Dip1201QueuedOnTarget(tgtObj, A1201(0x2a395e8u), 0x3580u, own.country, targetId)) return 1;
    void* act = Dip1201BuildMarketAccessAction(own, targetId, req);
    if (act) {
        bool canP = false, willA = false;
        int sc = 0;
        bool ok = Dip1201EvalAction(act, canP, willA, sc);
        Dip1201DestroyAction(act);
        if (ok && !canP) return 1;
    }
    return 0;
}

// --- 5. Request Incoming Lend-Lease (1.20.1.0) ---
static int DiplomacyRequestLendLease(unsigned donorId, unsigned archIndex) {
    ResearchView own;
    if (!donorId || !NativeAdapter_TimeCanControl() || !MarketAid1201Ready() || !ResearchCurrent(own)) return 0;
    uintptr_t archPtr = 0;
    bool reqFuel = (archIndex == 0);
    if (!reqFuel) {
        std::vector<LendLeaseArchetypeRow> archs;
        if (!LendLeaseArchetypesRead(archs) || archIndex > archs.size()) return 0;
        archPtr = archs[archIndex - 1].ptr;
    }
    void* act = Dip1201BuildLendLeaseAction(own, donorId, archPtr, reqFuel);
    if (!act) return 0;
    bool canPerform = false, willAcc = false;
    int sc = 0;
    if (!Dip1201EvalAction(act, canPerform, willAcc, sc, false) || !canPerform) {
        Dip1201DestroyAction(act);
        return 0;
    }
    g_maLendLeaseCountry = own.country;
    g_maLendLeaseTarget = donorId;
    g_maLendLeaseSent = true;
    return Dip1201WrapAndSubmit(act);
}

static int DiplomacyRequestLendLeaseConfirmed(unsigned donorId, unsigned archIndex) {
    (void)archIndex;
    ResearchView own;
    uintptr_t tgtObj = 0;
    if (!g_maLendLeaseSent || donorId != g_maLendLeaseTarget || !MarketAid1201Ready() || !ResearchCurrent(own) || own.country != g_maLendLeaseCountry) return -1;
    if (WarCountry(own, donorId, tgtObj) && Dip1201QueuedOnTarget(tgtObj, A1201(0x2a4fb10u), 0x36cbu, own.country, donorId)) return 1;
    // Also confirm if immediate accept/state change completed (e.g. instant response or no longer eligible).
    void* probe = Dip1201BuildLendLeaseAction(own, donorId, 0, true);
    if (probe) {
        bool canP = false, willA = false;
        int sc = 0;
        bool ok = Dip1201EvalAction(probe, canP, willA, sc);
        Dip1201DestroyAction(probe);
        if (ok && !canP) return 1;
    }
    return 0;
}

// --- 6. International Market Observe & Purchase (1.20.1.0) ---
static bool MarketReadBuyerCounts(const ResearchView& own, unsigned& outContracts, unsigned& outRequests) {
    outContracts = 0;
    outRequests = 0;
    int ownIdx = -1;
    if (!DiplomacyCountryIndex(own, own.country, ownIdx) || ownIdx < 0) return false;
    uintptr_t msys = 0;
    if (!Ptr((void*)(own.state + 0x3e8), msys) || !msys) return false;
    uintptr_t buyArr = 0, reqArr = 0;
    if (Ptr((void*)(msys + 0x48), buyArr) && buyArr) {
        unsigned cnt = 0;
        if (Read((void*)(buyArr + (size_t)ownIdx * 0x18 + 0x0c), &cnt, 4) && cnt <= 2048) outContracts = cnt;
    }
    if (Ptr((void*)(msys + 0x60), reqArr) && reqArr) {
        unsigned cnt = 0;
        if (Read((void*)(reqArr + (size_t)ownIdx * 0x18 + 0x0c), &cnt, 4) && cnt <= 2048) outRequests = cnt;
    }
    return true;
}

static bool MarketReadEquipInfo(uintptr_t equipPtr, std::string& keyOut, std::string& nameOut, double& baseIcOut) {
    keyOut.clear();
    nameOut.clear();
    baseIcOut = 0.0;
    if (!equipPtr) return false;
    if (ProductionName(equipPtr, nameOut)) {
        uintptr_t eqType = 0;
        if (Ptr((void*)(equipPtr + EQ_OFF(0x3f0)), eqType) && eqType) {
            PoliticsText(eqType + 0x18, keyOut);
        }
        if (keyOut.empty()) keyOut = nameOut;
    } else if (PoliticsText(equipPtr + 0x18, keyOut)) {
        nameOut = keyOut;
    } else {
        return false;
    }
    long long rawIc = 0;
    if (Read((void*)(equipPtr + EQ_OFF(0x3d0)), &rawIc, 8) && rawIc >= 0 && rawIc < 10000000000ll) {
        baseIcOut = (double)rawIc / 100000.0;
    }
    return !keyOut.empty();
}

static int MarketLookupPriceLevel(uintptr_t equipPtr, uintptr_t priceMapAddr) {
    int level = 1;
    if (!equipPtr || !priceMapAddr) return 1;
    __try {
        level = ((int (__fastcall*)(void*, void*))(g_base + A1201(kRva1201_MarketLookupPriceLevel)))((void*)equipPtr, (void*)priceMapAddr);
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        level = 1;
    }
    return (level >= 0 && level <= 2) ? level : 1;
}

static void MarketReadAttacheCosts(void* act, long long& ppCost, long long& cpCost) {
    ppCost = 0;
    cpCost = 0;
    if (!act) return;
    __try {
        ((void* (__fastcall*)(void*, long long*, void*))(g_base + A1201(kRva1201_DiploActionGetPpCost)))(act, &ppCost, nullptr);
        ((void* (__fastcall*)(void*, long long*, void*))(g_base + A1201(kRva1201_DiploActionGetCpCost)))(act, &cpCost, nullptr);
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        ppCost = 0;
        cpCost = 0;
    }
}

static bool MarketAatDlcActive() {
    unsigned dlcBits = 0;
    return Read(g_base + A1201(kRva1201_GlobalDlcBitmask), &dlcBits, 4) && (((dlcBits >> 10) & 1u) != 0);
}

static bool MarketJson(const char* path, uint64_t world, uint64_t revision) {
    g_marketQuoteWorld = 0;
    g_marketQuoteRev = 0;
    g_marketQuoteCountry = 0;
    g_marketQuotes.clear();
    ResearchView own;
    if (!path || !MarketAid1201Ready() || !ResearchCurrent(own)) return false;
    uintptr_t items = 0;
    unsigned count = 0;
    DWORD cType = 0;
    if (!ResearchType(cType, ".?AVCCountry@@") || cType != A1194(0x2864730) ||
        !Ptr((void*)(own.state + 0x310), items) || !Read((void*)(own.state + 0x31c), &count, 4) || count > 512) {
        return false;
    }
    struct MCountry { unsigned id; uintptr_t obj; std::string tag; bool atWar; };
    std::vector<MCountry> others;
    for (unsigned i = 0; i < count; ++i) {
        uintptr_t c = 0;
        unsigned cid = 0;
        int exists = 0;
        std::string tag;
        if (!Ptr((void*)(items + (size_t)i * 8), c) || !c) continue;
        if (!ResearchObject(c, cType) || !Read((void*)(c + 8), &cid, 4) || !cid || cid == own.country || cid > 32767) continue;
        if (!Read((void*)(c + 0x484), &exists, 4) || exists <= 0 || !TradeTag(own, cid, tag)) continue;
        bool war = false;
        DiplomacyCountriesAtWar(own, own.owner, cid, war);
        others.push_back({ cid, c, tag, war });
    }
    std::set<unsigned> facMembers;
    DiplomacyFactionMemberIds(own, facMembers);
    std::vector<LendLeaseArchetypeRow> archs;
    LendLeaseArchetypesRead(archs);
    uintptr_t infArchPtr = 0;
    for (const auto& a : archs) {
        if (a.key == "infantry_equipment") { infArchPtr = a.ptr; break; }
    }
    if (!infArchPtr && !archs.empty()) infArchPtr = archs[0].ptr;

    FILE* f = nullptr;
    if (fopen_s(&f, path, "wb") || !f) return false;
    const bool purchaseReady = MarketPurchase1201Ready();
    fprintf(f, "{\"available\":true,\"scope\":\"live_1201_international_market_and_aid\",\"purchase_supported\":%s,\"country_id\":%u,\"world\":%llu,\"action_revision\":%llu",
            purchaseReady ? "true" : "false", own.country, (unsigned long long)world, (unsigned long long)revision);

    // 1. Market access & offers
    fprintf(f, ",\"market_access_targets\":[");
    bool firstMa = true;
    std::vector<std::string> offerJson;
    for (const auto& oc : others) {
        if (oc.atWar) continue;
        bool hasRel = false;
        Dip1201HasMarketAccess(own, oc.id, hasRel);
        bool sameFac = facMembers.count(oc.id) > 0;
        bool hasAccess = hasRel || sameFac;
        bool canReq = false, willAcc = false;
        int sc = 0;
        if (!hasAccess) {
            void* act = Dip1201BuildMarketAccessAction(own, oc.id, true);
            if (act) {
                Dip1201EvalAction(act, canReq, willAcc, sc);
                Dip1201DestroyAction(act);
            }
        }
        if (hasAccess || canReq) {
            fprintf(f, "%s{\"country_id\":%u,\"tag\":", firstMa ? "" : ",", oc.id);
            ResearchJsonString(f, oc.tag);
            fprintf(f, ",\"has_access\":%s,\"can_request\":%s,\"will_accept\":%s,\"accept_score\":%d}",
                    hasAccess ? "true" : "false", canReq ? "true" : "false", willAcc ? "true" : "false", sc);
            firstMa = false;
        }
        // Read seller's live CCountryEquipmentMarket stockpile (+0xfb8 -> +0x00 -> +0x38 -> +0x58)
        uintptr_t mkt = 0, stkWrap = 0, eqItems = 0;
        unsigned eqCount = 0;
        if (!Ptr((void*)(oc.obj + 0xfb8), mkt) || !mkt || !Ptr((void*)mkt, stkWrap) || !stkWrap) continue;
        if (!Ptr((void*)(stkWrap + 0x58), eqItems) || !Read((void*)(stkWrap + 0x64), &eqCount, 4) || !eqCount || eqCount > 512 || !eqItems) continue;
        for (unsigned ei = 0; ei < eqCount && g_marketQuotes.size() < 256; ++ei) {
            uintptr_t eqPtr = 0;
            long long amtFixed = 0;
            if (!Ptr((void*)(eqItems + (size_t)ei * 16), eqPtr) || !eqPtr) continue;
            if (!Read((void*)(eqItems + (size_t)ei * 16 + 8), &amtFixed, 8) || amtFixed < 100000ll) continue;
            unsigned units = (unsigned)(amtFixed / 100000ll);
            if (!units) continue;
            std::string eKey, eName;
            double baseIc = 0.0;
            if (!MarketReadEquipInfo(eqPtr, eKey, eName, baseIc)) continue;
            int pl = purchaseReady ? MarketLookupPriceLevel(eqPtr, mkt + 0x10) : 1;
            unsigned offerIdx = (unsigned)g_marketQuotes.size() + 1;
            g_marketQuotes.push_back({ oc.id, eqPtr, units, pl, eKey });
            char buf[512];
            _snprintf_s(buf, sizeof(buf), _TRUNCATE,
                "{\"index\":%u,\"seller_country_id\":%u,\"has_access\":%s,\"amount\":%u,\"unit_ic\":%.2f,\"price_level\":%d",
                offerIdx, oc.id, hasAccess ? "true" : "false", units, baseIc, pl);
            std::string entry = buf;
            entry += ",\"seller_tag\":\"";
            entry += oc.tag;
            entry += "\",\"equipment_key\":\"";
            for (char ch : eKey) { if (ch != '"' && ch != '\\' && (unsigned char)ch >= 32) entry.push_back(ch); }
            entry += "\",\"equipment_name\":\"";
            for (char ch : eName) { if (ch != '"' && ch != '\\' && (unsigned char)ch >= 32) entry.push_back(ch); }
            entry += "\"}";
            offerJson.push_back(std::move(entry));
        }
    }
    fprintf(f, "],\"offers\":[");
    for (size_t oi = 0; oi < offerJson.size(); ++oi) {
        fprintf(f, "%s%s", oi ? "," : "", offerJson[oi].c_str());
    }

    // 2. Active buyer contracts & pending requests count
    unsigned buyContracts = 0, buyRequests = 0;
    MarketReadBuyerCounts(own, buyContracts, buyRequests);
    fprintf(f, "],\"active_buyer_contracts\":%u,\"pending_buyer_requests\":%u", buyContracts, buyRequests);

    // 3. Lend-lease archetypes & eligible donors
    fprintf(f, ",\"lend_lease_archetypes\":[");
    for (size_t ai = 0; ai < archs.size(); ++ai) {
        fprintf(f, "%s{\"index\":%u,\"key\":", ai ? "," : "", archs[ai].index);
        ResearchJsonString(f, archs[ai].key);
        fprintf(f, "}");
    }
    fprintf(f, "],\"lend_lease_targets\":[");
    bool firstLL = true;
    for (const auto& oc : others) {
        if (oc.atWar) continue;
        void* act = Dip1201BuildLendLeaseAction(own, oc.id, infArchPtr, infArchPtr == 0);
        if (!act) continue;
        bool canP = false, willA = false;
        int sc = 0;
        Dip1201EvalAction(act, canP, willA, sc);
        Dip1201DestroyAction(act);
        if (canP) {
            fprintf(f, "%s{\"country_id\":%u,\"tag\":", firstLL ? "" : ",", oc.id);
            ResearchJsonString(f, oc.tag);
            fprintf(f, ",\"can_request\":true,\"will_accept\":%s,\"accept_score\":%d}", willA ? "true" : "false", sc);
            firstLL = false;
        }
    }

    // 4. Attache targets
    fprintf(f, "],\"attache_targets\":[");
    bool firstAtt = true;
    for (const auto& oc : others) {
        if (oc.atWar) continue;
        bool hasAtt = false;
        Dip1201HasAttache(own, oc.id, hasAtt);
        bool canSend = false, willAcc = false;
        int sc = 0;
        long long ppCost = 0, cpCost = 0;
        if (!hasAtt) {
            void* act = Dip1201BuildSimpleAction(own, oc.id, A1201(kRva1201_DiploSendAttacheActionCtor), A1201(0x2a0d918u), 0x38d9u, 1, true);
            if (act) {
                Dip1201EvalAction(act, canSend, willAcc, sc);
                if (canSend) {
                    MarketReadAttacheCosts(act, ppCost, cpCost);
                }
                Dip1201DestroyAction(act);
            }
        }
        if (hasAtt || canSend) {
            fprintf(f, "%s{\"country_id\":%u,\"tag\":", firstAtt ? "" : ",", oc.id);
            ResearchJsonString(f, oc.tag);
            fprintf(f, ",\"has_attache\":%s,\"can_send\":%s,\"will_accept\":%s,\"accept_score\":%d,\"pp_cost_raw\":\"%lld\",\"cp_cost_raw\":\"%lld\"}",
                    hasAtt ? "true" : "false", canSend ? "true" : "false", willAcc ? "true" : "false", sc, ppCost, cpCost);
            firstAtt = false;
        }
    }
    fprintf(f, "],\"aat_dlc_active\":%s}", MarketAatDlcActive() ? "true" : "false");
    if (fclose(f) != 0) return false;
    g_marketQuoteWorld = world;
    g_marketQuoteRev = revision;
    g_marketQuoteCountry = own.country;
    return true;
}

static int MarketPurchase(unsigned offerIndex, unsigned packedCivAndAmount, uint64_t world, uint64_t revision) {
    ResearchView own;
    if (!offerIndex || !NativeAdapter_TimeCanControl() || !MarketPurchase1201Ready() || !ResearchCurrent(own)) return 0;
    if (!world || world != g_marketQuoteWorld || revision != g_marketQuoteRev || own.country != g_marketQuoteCountry) return 0;
    if (offerIndex > g_marketQuotes.size()) return 0;
    const auto& q = g_marketQuotes[offerIndex - 1];
    unsigned civs = (packedCivAndAmount >> 24) & 0xffu;
    unsigned amount = packedCivAndAmount & 0xffffffu;
    if (!amount) amount = q.maxAmount < 100u ? q.maxAmount : 100u;
    if (amount > q.maxAmount) amount = q.maxAmount;
    if (!civs) civs = 3u;
    if (civs > 15u) civs = 15u;
    int raw = 0;
    if (!Read((void*)(own.state + NativeAdapter_Field(NFL_GD_RAW)), &raw, 4) || raw <= 0) return 0;

    unsigned beforeContracts = 0, beforeReqs = 0;
    MarketReadBuyerCounts(own, beforeContracts, beforeReqs);

    void* action = nullptr;
    __try {
        // 0x70-byte SRequestDraft: sellerTag(+0), buyerTag(+4), CEquipmentStockpile(+8), subsidyArr(+0x48), civCount(+0x68)
        alignas(16) unsigned char rawDraft[0x80] = {};
        alignas(16) unsigned char filtDraft[0x80] = {};
        alignas(16) unsigned char contractData[0xe8] = {};
        *(unsigned*)(rawDraft + 0x00) = q.sellerId;
        *(unsigned*)(rawDraft + 0x04) = own.country;
        ((void* (__fastcall*)(void*))(g_base + A1201(kRva1201_EquipAmountListCtor)))(rawDraft + 0x08);
        ((void (__fastcall*)(void*, void*, long long))(g_base + A1201(kRva1201_EquipAmountListAdd)))(rawDraft + 0x08, (void*)q.equipPtr, (long long)amount * 100000ll);
        ((void* (__fastcall*)(void*))(g_base + A1201(kRva1201_StringArrayDtor)))(rawDraft + 0x48);
        *(int*)(rawDraft + 0x68) = (int)civs;

        ((void* (__fastcall*)(void*, const void*))(g_base + A1201(kRva1201_MarketFilterDraft)))(filtDraft, rawDraft);
        ((void* (__fastcall*)(void*, const void*))(g_base + A1201(kRva1201_MarketBuildContractData)))(contractData, filtDraft);

        struct MpDateBox { void* vt1; int raw; int pad; void* vt2; };
        MpDateBox dateBox = { (void*)(g_base + A1201(kRva1201_MarketDateBoxVtblA)), raw, 0, (void*)(g_base + A1201(kRva1201_MarketDateBoxVtblB)) };
        action = ((void* (__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x158);
        if (action) {
            ((void* (__fastcall*)(void*, void*, void*))(g_base + A1201(kRva1201_MarketPurchaseActionCtor)))(action, contractData, &dateBox);
        }
        // Destroy temporary stockpiles inside rawDraft & filtDraft (non-deleting dtor flag 0)
        ((void (__fastcall*)(void*, unsigned))(*(void***)(filtDraft + 0x08))[0])(filtDraft + 0x08, 0);
        ((void (__fastcall*)(void*, unsigned))(*(void***)(rawDraft + 0x08))[0])(rawDraft + 0x08, 0);
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        action = nullptr;
    }
    if (!action || !ResearchObject((uintptr_t)action, A1201(0x2ab4270u))) {
        Dip1201DestroyAction(action);
        return 0;
    }
    bool canPerform = false, willAcc = false;
    int sc = 0;
    if (!Dip1201EvalAction(action, canPerform, willAcc, sc) || !canPerform) {
        Dip1201DestroyAction(action);
        return 0;
    }
    g_maPurchaseCountry = own.country;
    g_maPurchaseSeller = q.sellerId;
    g_maPurchaseBeforeContracts = beforeContracts;
    g_maPurchaseBeforeReqs = beforeReqs;
    g_maPurchaseSent = true;
    return Dip1201WrapAndSubmit(action);
}

static int MarketPurchaseConfirmed() {
    ResearchView own;
    uintptr_t sellerObj = 0;
    if (!g_maPurchaseSent || !MarketPurchase1201Ready() || !ResearchCurrent(own) || own.country != g_maPurchaseCountry) return -1;
    unsigned curContracts = 0, curReqs = 0;
    if (MarketReadBuyerCounts(own, curContracts, curReqs)) {
        if (curReqs > g_maPurchaseBeforeReqs || curContracts > g_maPurchaseBeforeContracts) return 1;
    }
    if (WarCountry(own, g_maPurchaseSeller, sellerObj) &&
        Dip1201QueuedOnTarget(sellerObj, A1201(0x2ab4270u), 0x33e9u, own.country, g_maPurchaseSeller)) {
        return 1;
    }
    return 0;
}

void Diplomacy1201ExtraTargetJson(FILE* file, const ResearchView& own, unsigned targetId) {
    if (!MarketAid1201Ready()) return;
    uintptr_t otherObj = 0;
    if (!WarCountry(own, targetId, otherObj)) return;
    int ourOp = 0, theirOp = 0;
    __try {
        ourOp = ((int (__fastcall*)(void*, const unsigned*))(g_base + A1201(kRva1201_CountryGetOpinion)))((void*)own.owner, &targetId);
        theirOp = ((int (__fastcall*)(void*, const unsigned*))(g_base + A1201(kRva1201_CountryGetOpinion)))((void*)otherObj, &own.country);
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        ourOp = 0;
        theirOp = 0;
    }
    if (ourOp >= -10000 && ourOp <= 10000) fprintf(file, ",\"our_opinion_of_target\":%d", ourOp);
    if (theirOp >= -10000 && theirOp <= 10000) fprintf(file, ",\"target_opinion_of_us\":%d", theirOp);
    bool imp = false, milAcc = false, att = false, mktAcc = false;
    if (Dip1201HasImprove(own, targetId, imp)) fprintf(file, ",\"outgoing_improve_active\":%s", imp ? "true" : "false");
    if (Dip1201HasMilAccess(own, targetId, milAcc) && milAcc) fprintf(file, ",\"has_military_access\":true");
    if (Dip1201HasAttache(own, targetId, att) && att) fprintf(file, ",\"has_attache\":true");
    if (Dip1201HasMarketAccess(own, targetId, mktAcc) && mktAcc) fprintf(file, ",\"has_market_access\":true");
}

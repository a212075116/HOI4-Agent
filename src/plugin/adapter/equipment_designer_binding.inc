// HOI4 1.20.1.0 native Equipment Designer bindings (NSB Tank / BBA Air / MTG Ship):
// - equipment.designer_observe (opcode 106): live RAM DLC flags, country XP, unlocked
//   modules, designable types with native slot legality & upgrade caps, existing variants
//   with exact 78-stat arrays, and compatible MIOs.
// - equipment.create_variant (opcode 107): native draft validation (ValidateModules,
//   CheckAirThrustWeight), exact CalculateDesignCostXp, optional preview_only mode, and
//   legitimate CCreateEquipmentVariantCommand submission via CClient::QueueCommand.
// Strictly gated on exact 1.20.1.0 build SHA256; unknown builds fail closed.

static const char* const kEqDesignerStatNames[78] = {
    "default_morale", "defense", "breakthrough", "hardness", "soft_attack", "hard_attack",
    "recon", "entrenchment", "initiative", "casualty_trickleback", "supply_consumption_factor",
    "supply_consumption", "suppression", "suppression_factor", "experience_loss_factor",
    "equipment_capture_factor", "fuel_capacity", "recovery", "additional_collateral_damage",
    "surface_detection", "sub_detection", "surface_visibility", "sub_visibility",
    "carrier_sub_detection", "carrier_surface_detection", "lg_attack", "lg_armor_piercing",
    "hg_attack", "hg_armor_piercing", "torpedo_attack", "sub_attack", "anti_air_attack",
    "amphibious_defense", "naval_speed", "naval_range", "mines_planting", "mines_sweeping",
    "naval_light_gun_hit_chance_factor", "naval_heavy_gun_hit_chance_factor",
    "naval_torpedo_hit_chance_factor", "naval_torpedo_damage_reduction_factor",
    "naval_torpedo_enemy_critical_chance_factor", "num_convoys_in_regions",
    "convoy_raiding_coordination", "patrol_coordination", "search_and_destroy_coordination",
    "air_range", "air_defence", "air_attack", "air_agility", "air_bombing", "air_superiority",
    "naval_strike_attack", "naval_strike_targetting", "air_ground_attack", "air_visibility_factor",
    "railway_gun_attack", "railway_gun_attack_range_index_in_define", "railway_gun_annex_ratio",
    "railway_gun_hours_between_redistribution", "max_organisation", "max_strength",
    "maximum_speed", "armor_value", "ap_attack", "reliability", "reliability_factor",
    "weight", "thrust", "fuel_consumption", "fuel_consumption_factor", "strategic_attack",
    "carrier_size", "submarine_carrier_size", "acclimatization_hot_climate_gain_factor",
    "acclimatization_cold_climate_gain_factor", "night_penalty", "build_cost_ic"
};

static const char* const kEqDesignerStatNames1202[79] = {
    "default_morale", "defense", "breakthrough", "hardness", "soft_attack", "hard_attack",
    "recon", "entrenchment", "initiative", "casualty_trickleback", "supply_consumption_factor",
    "supply_consumption", "suppression", "suppression_factor", "experience_loss_factor",
    "equipment_capture_factor", "fuel_capacity", "recovery", "additional_collateral_damage",
    "surface_detection", "sub_detection", "surface_visibility", "sub_visibility",
    "carrier_sub_detection", "carrier_surface_detection", "lg_attack", "lg_armor_piercing",
    "hg_attack", "hg_armor_piercing", "torpedo_attack", "sub_attack", "anti_air_attack",
    "amphibious_defense", "naval_speed", "naval_range", "mines_planting", "mines_sweeping",
    "naval_light_gun_hit_chance_factor", "naval_heavy_gun_hit_chance_factor",
    "naval_torpedo_hit_chance_factor", "naval_torpedo_damage_reduction_factor",
    "naval_torpedo_enemy_critical_chance_factor", "num_convoys_in_regions",
    "convoy_raiding_coordination", "patrol_coordination", "search_and_destroy_coordination",
    "air_range", "air_defence", "air_attack", "air_agility", "air_bombing", "air_superiority",
    "naval_strike_attack", "naval_strike_targetting", "air_ground_attack", "air_visibility_factor",
    "railway_gun_attack", "railway_gun_attack_range_index_in_define", "railway_gun_annex_ratio",
    "railway_gun_hours_between_redistribution", "max_organisation", "max_strength",
    "max_strength_factor", "maximum_speed", "armor_value", "ap_attack", "reliability",
    "reliability_factor", "weight", "thrust", "fuel_consumption", "fuel_consumption_factor",
    "strategic_attack", "carrier_size", "submarine_carrier_size",
    "acclimatization_hot_climate_gain_factor", "acclimatization_cold_climate_gain_factor",
    "night_penalty", "build_cost_ic"
};

static int DesignerStatCount() {
    return (int)AgentEqStatCount(g_sha.c_str());
}

static const char* DesignerStatName(int sid) {
    if (ProfileActiveFor(g_sha.c_str())) {
        auto it = g_profile.extraStatNames.find(sid);
        if (it != g_profile.extraStatNames.end()) return it->second.c_str();
    }
    if (AgentEqStatCount(g_sha.c_str()) >= 79u) {
        return (sid >= 0 && sid < 79) ? kEqDesignerStatNames1202[sid] : nullptr;
    }
    return (sid >= 0 && sid < 78) ? kEqDesignerStatNames[sid] : nullptr;
}

bool EquipmentDesigner1201Ready() {
    if (!AgentVersion120x(g_sha.c_str()) || !ProductionBindings() || !InventoryBindings()) return false;
    DWORD vt = 0;
    if (!ResearchType(vt, ".?AVCEquipmentDatabase@@") || vt != A1201(0x29bab70u)) return false;
    if (!ResearchType(vt, ".?AVCEquipmentType@@") || vt != A1201(0x29baa50u)) return false;
    if (!ResearchType(vt, ".?AVCEquipmentModule@@") || vt != A1201(0x29baa00u)) return false;
    if (!ResearchType(vt, ".?AVCEquipmentUpgrade@@") || vt != A1201(0x2a53338u)) return false;
    if (!ResearchType(vt, ".?AVCEquipmentVariant@@") || vt != A1201(0x29d2e80u)) return false;
    if (!ResearchType(vt, ".?AVCCreateEquipmentVariantCommand@@") || vt != A1201(0x2aa1f90u)) return false;
    const DWORD funcs[] = {
        A1201(kRva1201_DesignerGetDlcMask), A1201(kRva1201_DesignerEquipTypeIsAir), A1201(kRva1201_DesignerEquipTypeIsLand), A1201(kRva1201_EquipTypeIsNaval), A1201(kRva1201_DesignerEquipTypeIsRailway), A1201(kRva1201_DesignerEquipTypeIsDesignable),
        A1201(kRva1201_DesignerGetDefaultModule), A1201(kRva1201_DesignerIsModuleAllowed), A1201(kRva1201_DesignerGetInstallXpCost), A1201(kRva1201_DesignerGetUpgradeMaxLevel),
        A1201(kRva1201_DesignerDraftInitFromType), A1201(kRva1201_DesignerDraftCopyFromParent), A1201(kRva1201_DesignerDraftDtor), A1201(kRva1201_DesignerDraftSetSlotModule), A1201(kRva1201_DesignerDraftSetUpgradeLevel), A1201(kRva1201_DesignerDraftSetMio),
        A1201(kRva1201_DesignerDraftRecalculate), A1201(kRva1201_DesignerDraftValidate), A1201(kRva1201_DesignerDraftValidateAir), A1201(kRva1201_DesignerDraftCalcXpCost),
        A1201(kRva1201_DesignerCreateVariantCmdCtor), A1201(kRva1201_DesignerCreateVariantCmdCheck), A1201(kRva1201_DesignerCreateVariantCmdDtor), A1201(kRva1201_StringAssign),
        A1201(kRva1201_DesignerDraftCalcMioCost), A1201(kRva1201_DesignerMioRefValid), A1201(kRva1201_PdxRefResolve), A1201(kRva1201_DesignerMioSupportsType), A1201(kRva1201_OperatorNew), A1201(kRva1201_OperatorDelete)
    };
    for (DWORD fn : funcs) {
        if (!TimeCode(fn, 16)) return false;
    }
    return true;
}

static bool DesignerReadCString(uintptr_t addr, std::string& out) {
    out.clear();
    NativeString ns = {};
    if (!addr || !Read((void*)addr, &ns, sizeof(ns)) || ns.size > 240 || ns.cap < ns.size) return false;
    if (!ns.size) return true;
    out.resize(ns.size);
    return Read(NativeString_Data(&ns), out.data(), ns.size);
}

static bool DesignerTokenToStr(uint32_t tok, std::string& out) {
    out.clear();
    int32_t maxTok = 0;
    uintptr_t arr = 0;
    if (!Read(g_base + A1201(kRva1201_GlobalTokenTableMax), &maxTok, 4) || !Ptr(g_base + A1201(kRva1201_GlobalTokenTablePtr), arr) || !arr) return false;
    int32_t signedTok = (int32_t)tok;
    if (signedTok < 0 || signedTok > maxTok) return false;
    return DesignerReadCString(arr + (size_t)signedTok * 0x20u, out);
}

static bool DesignerReadStatsArray(uintptr_t arrayHeaderAddr, std::vector<std::pair<int, int64_t>>& out) {
    out.clear();
    uintptr_t data = 0;
    unsigned cap = 0, count = 0;
    if (!Read((void*)arrayHeaderAddr, &data, 8) ||
        !Read((void*)(arrayHeaderAddr + 8), &cap, 4) ||
        !Read((void*)(arrayHeaderAddr + 12), &count, 4)) return false;
    if (count > 256 || cap < count || (count && !data)) return false;
    for (unsigned i = 0; i < count; ++i) {
        int32_t sid = -1;
        int64_t val = 0;
        if (!Read((void*)(data + (size_t)i * 16), &sid, 4) ||
            !Read((void*)(data + (size_t)i * 16 + 8), &val, 8)) continue;
        if (sid >= 0 && sid < DesignerStatCount() && val != 0) out.push_back({ sid, val });
    }
    return true;
}

static bool DesignerReadResourcesArray(uintptr_t arrayHeaderAddr, std::vector<std::pair<std::string, int64_t>>& out) {
    out.clear();
    uintptr_t data = 0;
    unsigned cap = 0, count = 0;
    if (!Read((void*)arrayHeaderAddr, &data, 8) ||
        !Read((void*)(arrayHeaderAddr + 8), &cap, 4) ||
        !Read((void*)(arrayHeaderAddr + 12), &count, 4)) return false;
    if (count > 64 || cap < count || (count && !data)) return false;
    for (unsigned i = 0; i < count; ++i) {
        int64_t amount = 0;
        uint32_t tok = 0;
        if (!Read((void*)(data + (size_t)i * 16), &amount, 8) ||
            !Read((void*)(data + (size_t)i * 16 + 8), &tok, 4)) continue;
        if (amount == 0) continue;
        std::string rname;
        if (!DesignerTokenToStr(tok, rname) || rname.empty()) continue;
        out.push_back({ std::move(rname), amount });
    }
    return true;
}

static void DesignerEmitFixed(FILE* f, int64_t raw100k) {
    double v = (double)raw100k / 100000.0;
    fprintf(f, "%.4f", v);
}

static void DesignerEmitStatsMap(FILE* f, const std::vector<std::pair<int, int64_t>>& stats) {
    fprintf(f, "{");
    bool first = true;
    for (size_t i = 0; i < stats.size(); ++i) {
        int sid = stats[i].first;
        const char* sname = DesignerStatName(sid);
        if (!sname) continue;
        fprintf(f, "%s\"%s\":", first ? "" : ",", sname);
        first = false;
        DesignerEmitFixed(f, stats[i].second);
    }
    fprintf(f, "}");
}

static void DesignerEmitResMap(FILE* f, const std::vector<std::pair<std::string, int64_t>>& res) {
    fprintf(f, "{");
    for (size_t i = 0; i < res.size(); ++i) {
        if (i) fprintf(f, ",");
        ResearchJsonString(f, res[i].first);
        fprintf(f, ":");
        DesignerEmitFixed(f, res[i].second);
    }
    fprintf(f, "}");
}

// POD SEH wrappers (strictly no C++ objects with destructors inside __try).
static bool DesignerCallDlcMask(uint64_t* outMask) {
    if (!outMask) return false;
    *outMask = 0;
    __try {
        *outMask = ((uint64_t(__fastcall*)(void))(g_base + A1201(kRva1201_DesignerGetDlcMask)))();
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        *outMask = 0;
        return false;
    }
}

static bool DesignerCallTypeFlags(uintptr_t typePtr, int* isLand, int* isAir, int* isNaval, int* isDesignable, int* isRail) {
    if (!typePtr || !isLand || !isAir || !isNaval || !isDesignable || !isRail) return false;
    *isLand = *isAir = *isNaval = *isDesignable = *isRail = 0;
    __try {
        *isLand = ((unsigned char(__fastcall*)(void*))(g_base + A1201(kRva1201_DesignerEquipTypeIsLand)))((void*)typePtr) ? 1 : 0;
        *isAir = ((unsigned char(__fastcall*)(void*))(g_base + A1201(kRva1201_DesignerEquipTypeIsAir)))((void*)typePtr) ? 1 : 0;
        *isNaval = ((unsigned char(__fastcall*)(void*))(g_base + A1201(kRva1201_EquipTypeIsNaval)))((void*)typePtr) ? 1 : 0;
        *isDesignable = ((unsigned char(__fastcall*)(void*))(g_base + A1201(kRva1201_DesignerEquipTypeIsDesignable)))((void*)typePtr) ? 1 : 0;
        *isRail = ((unsigned char(__fastcall*)(void*))(g_base + A1201(kRva1201_DesignerEquipTypeIsRailway)))((void*)typePtr) ? 1 : 0;
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

static bool DesignerCallGetDefaultMod(uintptr_t typePtr, uintptr_t slotPtr, uintptr_t* outMod) {
    if (!typePtr || !slotPtr || !outMod) return false;
    *outMod = 0;
    __try {
        *outMod = (uintptr_t)((void*(__fastcall*)(void*, void*))(g_base + A1201(kRva1201_DesignerGetDefaultModule)))((void*)typePtr, (void*)slotPtr);
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        *outMod = 0;
        return false;
    }
}

static bool DesignerCallIsModAllowed(uintptr_t typePtr, uintptr_t slotPtr, uintptr_t modPtr) {
    if (!typePtr || !slotPtr || !modPtr) return false;
    __try {
        return ((unsigned char(__fastcall*)(void*, void*, void*))(g_base + A1201(kRva1201_DesignerIsModuleAllowed)))((void*)typePtr, (void*)slotPtr, (void*)modPtr) != 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

static bool DesignerCallGetInstallXp(uintptr_t modPtr, uintptr_t oldModOrNull, uint32_t countryId, int64_t* outXp) {
    if (!modPtr || !outXp) return false;
    *outXp = 0;
    __try {
        uint32_t cid = countryId;
        ((int64_t*(__fastcall*)(void*, int64_t*, void*, const uint32_t*))(g_base + A1201(kRva1201_DesignerGetInstallXpCost)))(
            (void*)modPtr, outXp, (void*)oldModOrNull, &cid);
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        *outXp = 0;
        return false;
    }
}

static bool DesignerCallUpgradeMaxLevel(uintptr_t upgPtr, uint32_t countryId, uint8_t* outMax) {
    if (!upgPtr || !outMax) return false;
    *outMax = 0;
    __try {
        uint32_t cid = countryId;
        *outMax = ((uint8_t(__fastcall*)(void*, const uint32_t*, void*))(g_base + A1201(kRva1201_DesignerGetUpgradeMaxLevel)))(
            (void*)upgPtr, &cid, nullptr);
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        *outMax = 0;
        return false;
    }
}

static bool DesignerCallMioSupportsType(uintptr_t mioPtr, uintptr_t typePtr) {
    if (!mioPtr || !typePtr) return false;
    __try {
        return ((unsigned char(__fastcall*)(void*, void*))(g_base + A1201(kRva1201_DesignerMioSupportsType)))((void*)mioPtr, (void*)typePtr) != 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

static bool DesignerCallMioResolve(uint64_t mioRef, uintptr_t* outPtr) {
    if (!outPtr) return false;
    *outPtr = 0;
    __try {
        uint64_t r = mioRef;
        if (!((unsigned char(__fastcall*)(const uint64_t*))(g_base + A1201(kRva1201_DesignerMioRefValid)))(&r)) return false;
        *outPtr = (uintptr_t)((void*(__fastcall*)(const uint64_t*))(g_base + A1201(kRva1201_PdxRefResolve)))(&r);
        return *outPtr != 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        *outPtr = 0;
        return false;
    }
}

static bool DesignerReadCountryXp(uintptr_t countryPtr, double* armyXp, double* navyXp, double* airXp) {
    if (!countryPtr || !armyXp || !navyXp || !airXp) return false;
    *armyXp = *navyXp = *airXp = 0.0;
    uintptr_t xpPtr = 0;
    if (!Ptr((void*)(countryPtr + 0x1588u), xpPtr) || !xpPtr) return false;
    int64_t aRaw = 0, nRaw = 0, airRaw = 0;
    if (!Read((void*)(xpPtr + 0x10u), &aRaw, 8) ||
        !Read((void*)(xpPtr + 0x28u), &nRaw, 8) ||
        !Read((void*)(xpPtr + 0x40u), &airRaw, 8)) return false;
    *armyXp = (double)aRaw / 32768.0;
    *navyXp = (double)nRaw / 32768.0;
    *airXp = (double)airRaw / 32768.0;
    return true;
}

static const char* DesignerClassifyDomain(uintptr_t typePtr, const std::string& typeKey, int isLand, int isAir, int isNaval) {
    if (isAir) return "air";
    if (isNaval) return "navy";
    uint64_t tmask = 0;
    Read((void*)(typePtr + EQ_OFF(0x5a0u)), &tmask, 8);
    if ((tmask & 0x4ull) != 0) return "tank";
    if (typeKey.find("tank") != std::string::npos ||
        typeKey.find("armor") != std::string::npos ||
        typeKey.find("amphibious") != std::string::npos) {
        return "tank";
    }
    return isLand ? "land_other" : "other";
}

static bool EquipmentDesignerJson(const char* path, uint64_t world, uint64_t revision) {
    ConstructionView view;
    if (!path || !EquipmentDesigner1201Ready() || !ProductionCurrent(view)) return false;

    unsigned dlcBits = 0;
    Read(g_base + A1201(kRva1201_GlobalDlcBitmask), &dlcBits, 4);
    uint64_t designerMask = 0;
    DesignerCallDlcMask(&designerMask);

    double armyXp = 0.0, navyXp = 0.0, airXp = 0.0;
    DesignerReadCountryXp(view.own.owner, &armyXp, &navyXp, &airXp);

    // 1. Read unlocked modules from CProductionStatus + 0x100
    std::vector<uintptr_t> unlockedMods;
    std::set<uintptr_t> unlockedModSet;
    {
        uintptr_t mData = 0;
        unsigned mCap = 0, mCount = 0;
        if (Ptr((void*)(view.production + 0x100u), mData) &&
            Read((void*)(view.production + 0x108u), &mCap, 4) &&
            Read((void*)(view.production + 0x10cu), &mCount, 4) &&
            mCount <= 4096 && mCap >= mCount && (!mCount || mData)) {
            for (unsigned i = 0; i < mCount; ++i) {
                uintptr_t mp = 0;
                unsigned char valid = 0;
                if (!Ptr((void*)(mData + (size_t)i * 8), mp) || !mp) continue;
                if (!ResearchObject(mp, A1201(0x29baa00u)) || !Read((void*)(mp + 0x10u), &valid, 1) || !valid) continue;
                if (unlockedModSet.insert(mp).second) unlockedMods.push_back(mp);
            }
        }
    }

    // 2. Read owned variants from CProductionStatus + 0xa0
    struct OwnedVarRec {
        unsigned index = 0;
        uintptr_t ptr = 0;
        uint64_t id = 0;
        uintptr_t typePtr = 0;
        std::string name;
        std::string typeKey;
        std::string domain;
        int isDesignable = 0;
        uint8_t version = 0;
        unsigned char isFrame = 0;
        unsigned char isObsolete = 0;
    };
    std::vector<OwnedVarRec> relevantVars;
    std::vector<uintptr_t> typeOrder;
    std::map<uintptr_t, OwnedVarRec> baseVarByType;
    {
        uintptr_t vData = 0;
        unsigned vCap = 0, vCount = 0;
        if (!Ptr((void*)(view.production + 0xa0u), vData) ||
            !Read((void*)(view.production + 0xa8u), &vCap, 4) ||
            !Read((void*)(view.production + 0xacu), &vCount, 4) ||
            vCount > 4096 || vCap < vCount || (vCount && !vData)) {
            return false;
        }
        for (unsigned i = 0; i < vCount; ++i) {
            uintptr_t vp = 0, tp = 0;
            uint64_t vid = 0;
            if (!Ptr((void*)(vData + (size_t)i * 8), vp) || !vp || !ResearchObject(vp, A1201(0x29d2e80u))) continue;
            if (!Read((void*)(vp + 8), &vid, 8) || !vid) continue;
            if (!Ptr((void*)(vp + EQ_OFF(0x3f0u)), tp) || !tp || !ResearchObject(tp, A1201(0x29baa50u))) continue;
            int isLand = 0, isAir = 0, isNaval = 0, isDes = 0, isRail = 0;
            if (!DesignerCallTypeFlags(tp, &isLand, &isAir, &isNaval, &isDes, &isRail)) continue;
            std::string tKey, vName;
            if (!DesignerReadCString(tp + 0x18u, tKey) || tKey.empty()) continue;
            ProductionName(vp, vName);
            const char* dom = DesignerClassifyDomain(tp, tKey, isLand, isAir, isNaval);
            unsigned upgCnt = 0;
            Read((void*)(tp + 0x64u), &upgCnt, 4);
            bool include = (isDes != 0) || strcmp(dom, "tank") == 0 || strcmp(dom, "air") == 0 ||
                           strcmp(dom, "navy") == 0 || upgCnt > 0;
            if (!include) continue;
            OwnedVarRec rec;
            rec.index = i;
            rec.ptr = vp;
            rec.id = vid;
            rec.typePtr = tp;
            rec.name = vName;
            rec.typeKey = tKey;
            rec.domain = dom;
            rec.isDesignable = isDes;
            Read((void*)(vp + EQ_OFF(0x41cu)), &rec.version, 1);
            Read((void*)(vp + EQ_OFF(0x41eu)), &rec.isFrame, 1);
            Read((void*)(vp + EQ_OFF(0x424u)), &rec.isObsolete, 1);
            relevantVars.push_back(rec);
            auto it = baseVarByType.find(tp);
            if (it == baseVarByType.end()) {
                typeOrder.push_back(tp);
                baseVarByType[tp] = rec;
            } else {
                // Prefer non-obsolete latest variant, or base frame if no custom variant
                bool curBetter = (!rec.isObsolete && it->second.isObsolete) ||
                                 (rec.isObsolete == it->second.isObsolete && rec.version > it->second.version);
                if (curBetter) it->second = rec;
            }
        }
    }

    // 3. Read live unlocked country MIOs (if AAT MIO bindings ready)
    struct MioRec { uintptr_t ptr = 0; uint64_t id = 0; std::string key, name; bool unlocked = false; };
    std::vector<MioRec> mios;
    if (OfficerMioBindingsReady()) {
        std::vector<uintptr_t> rawMios;
        if (OfficerReadMioList(view.own.owner, rawMios)) {
            for (uintptr_t org : rawMios) {
                if (!org) continue;
                uint64_t mid = 0;
                if (!Read((void*)(org + 8), &mid, 8) || !mid) continue;
                std::string mk, mn;
                OfficerReadMioNames(org, mk, mn);
                bool unl = ((unsigned char(__fastcall*)(void*, void*))(g_base + A1201(kRva1201_MioIsAvailable)))((void*)org, nullptr) != 0 &&
                           ((unsigned char(__fastcall*)(void*))(g_base + A1201(kRva1201_MioIsVisible)))((void*)org) != 0;
                mios.push_back({ org, mid, mk, mn, unl });
            }
        }
    }

    uint64_t nullRef = 0;
    Read(g_base + A1201(kRva1201_GlobalNullRef), &nullRef, 8);

    FILE* f = nullptr;
    if (fopen_s(&f, path, "wb") || !f) return false;
    fprintf(f, "{\"available\":true,\"scope\":\"live_1201_equipment_designer\",\"country_id\":%u,\"world\":%llu,\"action_revision\":%llu",
            view.own.country, (unsigned long long)world, (unsigned long long)revision);
    fprintf(f, ",\"dlc\":{\"dlc_bits\":%u,\"mtg_ship_designer\":%s,\"nsb_tank_designer\":%s,\"bba_air_designer\":%s,\"aat_mio_market\":%s,\"module_designer_type_mask\":\"0x%llx\"}",
            dlcBits,
            ((dlcBits >> 4) & 1u) ? "true" : "false",
            ((dlcBits >> 7) & 1u) ? "true" : "false",
            ((dlcBits >> 8) & 1u) ? "true" : "false",
            ((dlcBits >> 10) & 1u) ? "true" : "false",
            (unsigned long long)designerMask);
    fprintf(f, ",\"xp\":{\"army\":%.2f,\"navy\":%.2f,\"air\":%.2f}", armyXp, navyXp, airXp);

    // Emit unlocked_modules
    std::map<uintptr_t, std::string> modKeyByPtr;
    fprintf(f, ",\"unlocked_modules\":[");
    bool firstMod = true;
    for (uintptr_t mp : unlockedMods) {
        std::string mkey;
        if (!DesignerReadCString(mp + 0x18u, mkey) || mkey.empty()) continue;
        modKeyByPtr[mp] = mkey;
        int32_t catTok = -1;
        Read((void*)(mp + 0x40u), &catTok, 4);
        std::string catStr;
        if (catTok >= 0) DesignerTokenToStr((uint32_t)catTok, catStr);
        uintptr_t parMod = 0;
        std::string parKey;
        if (Ptr((void*)(mp + 0x68u), parMod) && parMod && ResearchObject(parMod, A1201(0x29baa00u))) {
            unsigned char pv = 0;
            if (Read((void*)(parMod + 0x10u), &pv, 1) && pv) DesignerReadCString(parMod + 0x18u, parKey);
        }
        int64_t xpCost = 0;
        DesignerCallGetInstallXp(mp, 0, view.own.country, &xpCost);
        int32_t manpower = 0;
        Read((void*)(mp + 0x2c0u), &manpower, 4);
        uint32_t allowMissions = 0;
        Read((void*)(mp + 0x74u), &allowMissions, 4);
        uint64_t addTypeMask = 0, allowTypeMask = 0, forbidTypeMask = 0;
        Read((void*)(mp + 0x78u), &addTypeMask, 8);
        Read((void*)(mp + 0x80u), &allowTypeMask, 8);
        Read((void*)(mp + 0x88u), &forbidTypeMask, 8);

        std::vector<std::pair<int, int64_t>> addSt, avgSt, mulSt;
        DesignerReadStatsArray(mp + 0x138u, addSt);
        DesignerReadStatsArray(mp + 0x158u, avgSt);
        DesignerReadStatsArray(mp + 0x178u, mulSt);
        std::vector<std::pair<uint32_t, std::vector<std::pair<int, int64_t>>>> missSt;
        {
            uintptr_t msData = 0; unsigned msCap = 0, msCnt = 0;
            if (Ptr((void*)(mp + 0x190u), msData) && Read((void*)(mp + 0x198u), &msCap, 4) &&
                Read((void*)(mp + 0x19cu), &msCnt, 4) && msCnt <= 32 && msCap >= msCnt && (!msCnt || msData)) {
                for (unsigned j = 0; j < msCnt; ++j) {
                    uintptr_t ent = msData + (size_t)j * 0x70u;
                    uint32_t mMask = 0;
                    if (!Read((void*)ent, &mMask, 4)) continue;
                    std::vector<std::pair<int, int64_t>> mAdd;
                    DesignerReadStatsArray(ent + 0x18u, mAdd);
                    if (!mAdd.empty()) missSt.push_back({ mMask, std::move(mAdd) });
                }
            }
        }
        std::vector<std::pair<std::string, int64_t>> resCost;
        DesignerReadResourcesArray(mp + 0x1b0u, resCost);

        // forbid_module_categories at +0xb0
        std::vector<std::string> forbidCats;
        {
            uintptr_t fcData = 0; unsigned fcCap = 0, fcCnt = 0;
            if (Ptr((void*)(mp + 0xb0u), fcData) && Read((void*)(mp + 0xb8u), &fcCap, 4) &&
                Read((void*)(mp + 0xbcu), &fcCnt, 4) && fcCnt <= 32 && fcCap >= fcCnt && (!fcCnt || fcData)) {
                for (unsigned j = 0; j < fcCnt; ++j) {
                    uint32_t ft = 0;
                    std::string fs;
                    if (Read((void*)(fcData + (size_t)j * 4), &ft, 4) && DesignerTokenToStr(ft, fs) && !fs.empty()) {
                        forbidCats.push_back(fs);
                    }
                }
            }
        }

        fprintf(f, "%s{\"key\":", firstMod ? "" : ",");
        firstMod = false;
        ResearchJsonString(f, mkey);
        fprintf(f, ",\"category\":");
        ResearchJsonString(f, catStr);
        if (!parKey.empty()) {
            fprintf(f, ",\"parent\":");
            ResearchJsonString(f, parKey);
        }
        fprintf(f, ",\"xp_cost\":");
        DesignerEmitFixed(f, xpCost);
        fprintf(f, ",\"manpower\":%d,\"allow_mission_types\":%u", manpower, allowMissions);
        if (addTypeMask) fprintf(f, ",\"add_equipment_type_mask\":\"0x%llx\"", (unsigned long long)addTypeMask);
        fprintf(f, ",\"add_stats\":");
        DesignerEmitStatsMap(f, addSt);
        if (!avgSt.empty()) {
            fprintf(f, ",\"add_average_stats\":");
            DesignerEmitStatsMap(f, avgSt);
        }
        if (!mulSt.empty()) {
            fprintf(f, ",\"multiply_stats\":");
            DesignerEmitStatsMap(f, mulSt);
        }
        if (!missSt.empty()) {
            fprintf(f, ",\"mission_stats\":[");
            for (size_t j = 0; j < missSt.size(); ++j) {
                fprintf(f, "%s{\"missions\":%u,\"add_stats\":", j ? "," : "", missSt[j].first);
                DesignerEmitStatsMap(f, missSt[j].second);
                fprintf(f, "}");
            }
            fprintf(f, "]");
        }
        if (!resCost.empty()) {
            fprintf(f, ",\"resources\":");
            DesignerEmitResMap(f, resCost);
        }
        if (!forbidCats.empty()) {
            fprintf(f, ",\"forbid_module_categories\":[");
            for (size_t j = 0; j < forbidCats.size(); ++j) {
                if (j) fprintf(f, ",");
                ResearchJsonString(f, forbidCats[j]);
            }
            fprintf(f, "]");
        }
        fprintf(f, "}");
    }
    fprintf(f, "]");

    // Emit designable_types
    fprintf(f, ",\"designable_types\":[");
    bool firstType = true;
    for (uintptr_t tp : typeOrder) {
        const auto& baseRec = baseVarByType[tp];
        int32_t year = 0, manpower = 0;
        unsigned char isFrame = 0;
        Read((void*)(tp + EQ_OFF(0x438u)), &year, 4);
        Read((void*)(tp + EQ_OFF(0x44cu)), &manpower, 4);
        Read((void*)(tp + EQ_OFF(0x5b7u)), &isFrame, 1);

        std::vector<std::pair<int, int64_t>> baseStats;
        const int statCount = DesignerStatCount();
        for (int sid = 0; sid < statCount; ++sid) {
            int64_t sv = 0;
            if (Read((void*)(tp + 0x148u + (size_t)sid * 8), &sv, 8) && sv != 0) {
                baseStats.push_back({ sid, sv });
            }
        }
        std::vector<std::pair<std::string, int64_t>> baseRes;
        DesignerReadResourcesArray(tp + 0x40u, baseRes);
        std::vector<std::pair<int, int64_t>> modAddMult, modMulMult;
        DesignerReadStatsArray(tp + EQ_OFF(0x3c0u), modAddMult);
        DesignerReadStatsArray(tp + EQ_OFF(0x3e0u), modMulMult);

        fprintf(f, "%s{\"type_key\":", firstType ? "" : ",");
        firstType = false;
        ResearchJsonString(f, baseRec.typeKey);
        fprintf(f, ",\"domain\":");
        ResearchJsonString(f, baseRec.domain);
        fprintf(f, ",\"is_designable\":%s,\"is_frame\":%s,\"year\":%d,\"manpower\":%d,\"base_variant_id\":\"%016llx\",\"base_variant_name\":",
                baseRec.isDesignable ? "true" : "false", isFrame ? "true" : "false",
                year, manpower, (unsigned long long)baseRec.id);
        ResearchJsonString(f, baseRec.name);
        fprintf(f, ",\"base_stats\":");
        DesignerEmitStatsMap(f, baseStats);
        fprintf(f, ",\"base_resources\":");
        DesignerEmitResMap(f, baseRes);
        if (!modAddMult.empty()) {
            fprintf(f, ",\"module_add_mult\":");
            DesignerEmitStatsMap(f, modAddMult);
        }
        if (!modMulMult.empty()) {
            fprintf(f, ",\"module_mul_mult\":");
            DesignerEmitStatsMap(f, modMulMult);
        }

        // Slots at tp + 0x70 (stride 0x50)
        fprintf(f, ",\"slots\":[");
        uintptr_t sData = 0;
        unsigned sCap = 0, sCnt = 0;
        if (Ptr((void*)(tp + 0x70u), sData) && Read((void*)(tp + 0x78u), &sCap, 4) &&
            Read((void*)(tp + 0x7cu), &sCnt, 4) && sCnt <= 64 && sCap >= sCnt && (!sCnt || sData)) {
            bool firstSlot = true;
            for (unsigned j = 0; j < sCnt; ++j) {
                uintptr_t sp = sData + (size_t)j * 0x50u;
                uint32_t sTok = 0;
                unsigned char req = 0;
                if (!Read((void*)(sp + 0x08u), &sTok, 4)) continue;
                Read((void*)(sp + 0x10u), &req, 1);
                std::string sKey;
                if (!DesignerTokenToStr(sTok, sKey) || sKey.empty()) continue;

                // Allowed categories
                std::vector<std::string> cats;
                uintptr_t acData = 0; unsigned acCap = 0, acCnt = 0;
                if (Ptr((void*)(sp + 0x18u), acData) && Read((void*)(sp + 0x20u), &acCap, 4) &&
                    Read((void*)(sp + 0x24u), &acCnt, 4) && acCnt <= 32 && acCap >= acCnt && (!acCnt || acData)) {
                    for (unsigned k = 0; k < acCnt; ++k) {
                        uint32_t ct = 0; std::string cs;
                        if (Read((void*)(acData + (size_t)k * 4), &ct, 4) && DesignerTokenToStr(ct, cs) && !cs.empty()) {
                            cats.push_back(cs);
                        }
                    }
                }
                // Inherited default module
                uintptr_t defMod = 0;
                std::string defKey;
                if (DesignerCallGetDefaultMod(tp, sp, &defMod) && defMod && ResearchObject(defMod, A1201(0x29baa00u))) {
                    unsigned char dv = 0;
                    if (Read((void*)(defMod + 0x10u), &dv, 1) && dv) DesignerReadCString(defMod + 0x18u, defKey);
                }
                // Exact native allowed unlocked modules for this slot
                std::vector<std::string> legalMods;
                for (uintptr_t mp : unlockedMods) {
                    if (DesignerCallIsModAllowed(tp, sp, mp)) {
                        auto mkIt = modKeyByPtr.find(mp);
                        if (mkIt != modKeyByPtr.end()) legalMods.push_back(mkIt->second);
                    }
                }
                fprintf(f, "%s{\"slot\":", firstSlot ? "" : ",");
                firstSlot = false;
                ResearchJsonString(f, sKey);
                fprintf(f, ",\"required\":%s", req ? "true" : "false");
                if (!defKey.empty()) {
                    fprintf(f, ",\"default_module\":");
                    ResearchJsonString(f, defKey);
                }
                fprintf(f, ",\"allowed_categories\":[");
                for (size_t k = 0; k < cats.size(); ++k) {
                    if (k) fprintf(f, ",");
                    ResearchJsonString(f, cats[k]);
                }
                fprintf(f, "],\"allowed_unlocked_modules\":[");
                for (size_t k = 0; k < legalMods.size(); ++k) {
                    if (k) fprintf(f, ",");
                    ResearchJsonString(f, legalMods[k]);
                }
                fprintf(f, "]}");
            }
        }
        fprintf(f, "]");

        // Upgrades at tp + 0x58
        fprintf(f, ",\"upgrades\":[");
        uintptr_t uData = 0;
        unsigned uCap = 0, uCnt = 0;
        if (Ptr((void*)(tp + 0x58u), uData) && Read((void*)(tp + 0x60u), &uCap, 4) &&
            Read((void*)(tp + 0x64u), &uCnt, 4) && uCnt <= 32 && uCap >= uCnt && (!uCnt || uData)) {
            bool firstU = true;
            for (unsigned j = 0; j < uCnt; ++j) {
                uintptr_t up = 0;
                if (!Ptr((void*)(uData + (size_t)j * 8), up) || !up || !ResearchObject(up, A1201(0x2a53338u))) continue;
                std::string uKey;
                if (!DesignerReadCString(up + 0x18u, uKey) || uKey.empty()) continue;
                uint8_t maxLv = 0;
                DesignerCallUpgradeMaxLevel(up, view.own.country, &maxLv);
                int32_t curr = 0;
                Read((void*)(up + 0xe0u), &curr, 4);
                const char* currName = curr == 1 ? "navy" : (curr == 2 ? "air" : "army");
                std::vector<std::pair<int, int64_t>> uAdd, uMul;
                DesignerReadStatsArray(up + 0x50u, uAdd);
                DesignerReadStatsArray(up + 0x90u, uMul);
                fprintf(f, "%s{\"key\":", firstU ? "" : ",");
                firstU = false;
                ResearchJsonString(f, uKey);
                fprintf(f, ",\"max_level\":%u,\"currency\":\"%s\",\"add_stats\":", (unsigned)maxLv, currName);
                DesignerEmitStatsMap(f, uAdd);
                if (!uMul.empty()) {
                    fprintf(f, ",\"multiply_stats\":");
                    DesignerEmitStatsMap(f, uMul);
                }
                fprintf(f, "}");
            }
        }
        fprintf(f, "]");

        // Compatible unlocked MIOs
        fprintf(f, ",\"compatible_mios\":[");
        bool firstMio = true;
        for (const auto& m : mios) {
            if (!m.unlocked) continue;
            if (DesignerCallMioSupportsType(m.ptr, tp)) {
                fprintf(f, "%s{\"mio_id\":\"%016llx\",\"key\":", firstMio ? "" : ",", (unsigned long long)m.id);
                firstMio = false;
                ResearchJsonString(f, m.key);
                fprintf(f, "}");
            }
        }
        fprintf(f, "]}");
    }
    fprintf(f, "]");

    // Emit existing_variants
    fprintf(f, ",\"existing_variants\":[");
    bool firstVar = true;
    for (const auto& v : relevantVars) {
        int64_t icRaw = 0;
        int32_t mp = 0;
        uint64_t mioRef = nullRef;
        Read((void*)(v.ptr + EQ_OFF(0x3d0u)), &icRaw, 8);
        Read((void*)(v.ptr + EQ_OFF(0x420u)), &mp, 4);
        Read((void*)(v.ptr + EQ_OFF(0x488u)), &mioRef, 8);

        std::vector<std::pair<int, int64_t>> vStats;
        const int vStatCount = DesignerStatCount();
        for (int sid = 0; sid < vStatCount; ++sid) {
            int64_t sv = 0;
            if (Read((void*)(v.ptr + 0x100u + (size_t)sid * 8), &sv, 8) && sv != 0) {
                vStats.push_back({ sid, sv });
            }
        }
        std::vector<std::pair<std::string, int64_t>> vRes;
        DesignerReadResourcesArray(v.ptr + EQ_OFF(0x3d8u), vRes);

        fprintf(f, "%s{\"id\":\"%016llx\",\"equipment_index\":%u,\"name\":", firstVar ? "" : ",", (unsigned long long)v.id, v.index);
        firstVar = false;
        ResearchJsonString(f, v.name);
        fprintf(f, ",\"type_key\":");
        ResearchJsonString(f, v.typeKey);
        fprintf(f, ",\"domain\":");
        ResearchJsonString(f, v.domain);
        fprintf(f, ",\"version\":%u,\"is_frame\":%s,\"is_obsolete\":%s,\"build_cost_ic\":",
                (unsigned)v.version, v.isFrame ? "true" : "false", v.isObsolete ? "true" : "false");
        DesignerEmitFixed(f, icRaw);
        fprintf(f, ",\"manpower\":%d", mp);
        if (mioRef != 0 && mioRef != nullRef) {
            fprintf(f, ",\"mio_id\":\"%016llx\"", (unsigned long long)mioRef);
        }

        // Equipped modules at v.ptr + 0xb8
        fprintf(f, ",\"modules\":{");
        uintptr_t vmData = 0; unsigned vmCap = 0, vmCnt = 0;
        if (Ptr((void*)(v.ptr + 0xb8u), vmData) && Read((void*)(v.ptr + 0xc0u), &vmCap, 4) &&
            Read((void*)(v.ptr + 0xc4u), &vmCnt, 4) && vmCnt <= 64 && vmCap >= vmCnt && (!vmCnt || vmData)) {
            bool fm = true;
            for (unsigned j = 0; j < vmCnt; ++j) {
                uint32_t st = 0; uintptr_t mptr = 0;
                if (!Read((void*)(vmData + (size_t)j * 16), &st, 4) ||
                    !Ptr((void*)(vmData + (size_t)j * 16 + 8), mptr) || !mptr) continue;
                unsigned char mv = 0;
                if (!ResearchObject(mptr, A1201(0x29baa00u)) || !Read((void*)(mptr + 0x10u), &mv, 1) || !mv) continue;
                std::string sk, mk;
                if (!DesignerTokenToStr(st, sk) || sk.empty() || !DesignerReadCString(mptr + 0x18u, mk) || mk.empty()) continue;
                if (!fm) fprintf(f, ",");
                fm = false;
                ResearchJsonString(f, sk);
                fprintf(f, ":");
                ResearchJsonString(f, mk);
            }
        }
        fprintf(f, "}");

        // Upgrades at v.ptr + 0x70
        fprintf(f, ",\"upgrades\":{");
        uintptr_t vuData = 0; unsigned vuCap = 0, vuCnt = 0;
        if (Ptr((void*)(v.ptr + 0x70u), vuData) && Read((void*)(v.ptr + 0x78u), &vuCap, 4) &&
            Read((void*)(v.ptr + 0x7cu), &vuCnt, 4) && vuCnt <= 32 && vuCap >= vuCnt && (!vuCnt || vuData)) {
            bool fu = true;
            for (unsigned j = 0; j < vuCnt; ++j) {
                uintptr_t uptr = 0; uint8_t lv = 0;
                if (!Ptr((void*)(vuData + (size_t)j * 16), uptr) || !uptr ||
                    !Read((void*)(vuData + (size_t)j * 16 + 8), &lv, 1) || lv == 0) continue;
                std::string uk;
                if (!ResearchObject(uptr, A1201(0x2a53338u)) || !DesignerReadCString(uptr + 0x18u, uk) || uk.empty()) continue;
                if (!fu) fprintf(f, ",");
                fu = false;
                ResearchJsonString(f, uk);
                fprintf(f, ":%u", (unsigned)lv);
            }
        }
        fprintf(f, "},\"stats\":");
        DesignerEmitStatsMap(f, vStats);
        fprintf(f, ",\"resources\":");
        DesignerEmitResMap(f, vRes);
        fprintf(f, "}");
    }
    fprintf(f, "]}");
    return fclose(f) == 0;
}

// ============================================================================
// equipment.create_variant (opcode 107) - native draft validation & submission
// ============================================================================
struct DesignerModOp {
    uint32_t slotToken = 0;
    uintptr_t modPtr = 0; // nullptr clears slot
};
struct DesignerUpgOp {
    uintptr_t upgPtr = 0;
    uint8_t level = 0;
};
struct DesignerExecResult {
    int ok = 0;
    int queued = 0;
    char reason[64]{};
    int64_t xpCostRaw = 0;
    int64_t availXpRaw = 0;
    int64_t buildCostIcRaw = 0;
    int32_t manpower = 0;
    int64_t stats[79]{};
};

static void DesignerSetReason(DesignerExecResult* out, const char* msg) {
    if (!out || !msg) return;
    strncpy_s(out->reason, sizeof(out->reason), msg, _TRUNCATE);
}

// Pure-POD SEH worker: zero C++ objects with destructors in this function!
static int DesignerBuildDraftAndSubmitPod(
    uintptr_t countryPtr,
    uint32_t countryId,
    uintptr_t typePtr,
    uintptr_t parentVariantOrNull,
    const DesignerModOp* modOps,
    unsigned modCount,
    const DesignerUpgOp* upgOps,
    unsigned upgCount,
    uintptr_t mioPtrOrNull,
    int setMio,
    const char* nameStr,
    size_t nameLen,
    int markObsolete,
    int replaceLines,
    int previewOnly,
    DesignerExecResult* out) {
    if (!countryPtr || !typePtr || !out) return 0;
    memset(out, 0, sizeof(*out));
    DesignerSetReason(out, "SEH_EXCEPTION");

    alignas(16) unsigned char draftBuf[0x500];
    const unsigned eqShift = AgentEqStatShift(g_sha.c_str());
    const size_t statBytes = (size_t)DesignerStatCount() * sizeof(int64_t);
    int draftConstructed = 0;
    void* cmd = nullptr;

    __try {
        // 1. Construct draft via deep-copy Clone (if parent) or fresh Ctor (if type-only)
        if (parentVariantOrNull) {
            ((void*(__fastcall*)(void*, void*))(g_base + A1201(kRva1201_DesignerDraftCopyFromParent)))((void*)parentVariantOrNull, draftBuf);
        } else {
            uint32_t cid = countryId;
            ((void*(__fastcall*)(void*, void*, const uint32_t*))(g_base + A1201(kRva1201_DesignerDraftInitFromType)))(draftBuf, (void*)typePtr, &cid);
        }
        draftConstructed = 1;

        // 2. Apply requested module slot edits
        for (unsigned i = 0; i < modCount; ++i) {
            ((unsigned char(__fastcall*)(void*, uint32_t, void*))(g_base + A1201(kRva1201_DesignerDraftSetSlotModule)))(
                draftBuf, modOps[i].slotToken, (void*)modOps[i].modPtr);
        }

        // 3. Apply requested upgrade levels
        uint32_t cid = countryId;
        for (unsigned i = 0; i < upgCount; ++i) {
            if (!((unsigned char(__fastcall*)(void*, const uint32_t*, void*, uint8_t))(g_base + A1201(kRva1201_DesignerDraftSetUpgradeLevel)))(
                    draftBuf + 0x68u, &cid, (void*)upgOps[i].upgPtr, upgOps[i].level)) {
                DesignerSetReason(out, "UPGRADE_NOT_ON_TYPE");
                ((void(__fastcall*)(void*))(g_base + A1201(kRva1201_DesignerDraftDtor)))(draftBuf);
                return 0;
            }
        }

        // 4. Optional MIO assignment
        if (setMio) {
            ((void(__fastcall*)(void*, void*))(g_base + A1201(kRva1201_DesignerDraftSetMio)))(draftBuf, (void*)mioPtrOrNull);
        }

        // 5. Native full recalculation (stats, IC, resources, MIO bonus)
        ((void(__fastcall*)(void*))(g_base + A1201(kRva1201_DesignerDraftRecalculate)))(draftBuf);

        // Snapshot exact native stats & IC
        memcpy(out->stats, draftBuf + 0x100u, statBytes);
        memcpy(&out->buildCostIcRaw, draftBuf + 0x3d0u + eqShift, sizeof(int64_t));
        memcpy(&out->manpower, draftBuf + 0x420u + eqShift, sizeof(int32_t));

        // 6. Native validation: required slots, slot compatibility, module_count_limit
        if (!((unsigned char(__fastcall*)(void*, void*))(g_base + A1201(kRva1201_DesignerDraftValidate)))(draftBuf, nullptr)) {
            DesignerSetReason(out, "INVALID_MODULES_OR_MISSING_REQUIRED_SLOT");
            ((void(__fastcall*)(void*))(g_base + A1201(kRva1201_DesignerDraftDtor)))(draftBuf);
            return 0;
        }

        // 7. Native airframe thrust >= weight validation
        int isAir = ((unsigned char(__fastcall*)(void*))(g_base + A1201(kRva1201_DesignerEquipTypeIsAir)))((void*)typePtr) ? 1 : 0;
        if (isAir && !((unsigned char(__fastcall*)(void*, void*))(g_base + A1201(kRva1201_DesignerDraftValidateAir)))(draftBuf, nullptr)) {
            DesignerSetReason(out, "INSUFFICIENT_THRUST_FOR_WEIGHT");
            ((void(__fastcall*)(void*))(g_base + A1201(kRva1201_DesignerDraftDtor)))(draftBuf);
            return 0;
        }

        // 8. Exact native XP cost & availability check
        int64_t xpCost = 0;
        ((int64_t*(__fastcall*)(void*, int64_t*, void*, void*, void*))(g_base + A1201(kRva1201_DesignerDraftCalcXpCost)))(
            draftBuf, &xpCost, (void*)parentVariantOrNull, draftBuf, nullptr);
        if (xpCost < 0) xpCost = 0;
        out->xpCostRaw = xpCost;

        uintptr_t xpObj = 0, famType = 0;
        int64_t availXp = 0;
        if (Ptr((void*)(countryPtr + 0x1588u), xpObj) && xpObj &&
            Ptr((void*)(typePtr + 0x548u + eqShift), famType) && famType) {
            ((int64_t*(__fastcall*)(void*, int64_t*, void*))(g_base + A1201(kRva1201_DesignerDraftCalcMioCost)))(
                (void*)xpObj, &availXp, (void*)famType);
        }
        out->availXpRaw = availXp;

        if (availXp < xpCost) {
            DesignerSetReason(out, "INSUFFICIENT_XP");
            ((void(__fastcall*)(void*))(g_base + A1201(kRva1201_DesignerDraftDtor)))(draftBuf);
            return 0;
        }

        // 9. Build CCreateEquipmentVariantCommand & verify Check()
        cmd = ((void*(__fastcall*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(0x190u);
        if (!cmd) {
            DesignerSetReason(out, "CMD_ALLOC_FAILED");
            ((void(__fastcall*)(void*))(g_base + A1201(kRva1201_DesignerDraftDtor)))(draftBuf);
            return 0;
        }
        NativeString emptySso = {};
        emptySso.size = 0;
        emptySso.cap = 15;
        ((void*(__fastcall*)(void*, void*, void*, int64_t, void*, unsigned char, unsigned char))(g_base + A1201(kRva1201_DesignerCreateVariantCmdCtor)))(
            cmd, draftBuf, (void*)parentVariantOrNull, xpCost, &emptySso, 1, replaceLines ? 1 : 0);

        if (nameStr && nameLen > 0) {
            ((void*(__fastcall*)(void*, const char*, size_t))(g_base + A1201(kRva1201_StringAssign)))(
                (char*)cmd + 0x40u, nameStr, nameLen);
        }
        *((unsigned char*)cmd + 0x159u) = markObsolete ? 1 : 0;
        *((unsigned char*)cmd + 0x15au) = 1; // m_bOverrideCreator = 1

        // Destroy temporary draft now that command owns copies
        ((void(__fastcall*)(void*))(g_base + A1201(kRva1201_DesignerDraftDtor)))(draftBuf);
        draftConstructed = 0;

        unsigned char checkOk = ((unsigned char(__fastcall*)(void*, void*))(g_base + A1201(kRva1201_DesignerCreateVariantCmdCheck)))(cmd, nullptr);
        if (!checkOk) {
            ((void(__fastcall*)(void*, uint32_t))(g_base + A1201(kRva1201_DesignerCreateVariantCmdDtor)))(cmd, 1);
            cmd = nullptr;
            DesignerSetReason(out, "NATIVE_CHECK_FAILED");
            return 0;
        }

        if (previewOnly) {
            ((void(__fastcall*)(void*, uint32_t))(g_base + A1201(kRva1201_DesignerCreateVariantCmdDtor)))(cmd, 1);
            cmd = nullptr;
            out->ok = 1;
            out->queued = 0;
            DesignerSetReason(out, "PREVIEW_OK");
            return 1;
        }

        uintptr_t app = 0;
        if (!Ptr(g_base + NativeAdapter_Symbol(NSY_APP), app) || !app) {
            ((void(__fastcall*)(void*, uint32_t))(g_base + A1201(kRva1201_DesignerCreateVariantCmdDtor)))(cmd, 1);
            cmd = nullptr;
            DesignerSetReason(out, "APP_UNAVAILABLE");
            return 0;
        }
        void* client = ((void*(__fastcall*)(void*))(*(void***)app)[17])((void*)app);
        if (!client) {
            ((void(__fastcall*)(void*, uint32_t))(g_base + A1201(kRva1201_DesignerCreateVariantCmdDtor)))(cmd, 1);
            cmd = nullptr;
            DesignerSetReason(out, "CLIENT_UNAVAILABLE");
            return 0;
        }
        unsigned char qOk = ((unsigned char(__fastcall*)(void*, void*, unsigned char))(g_base + g_research.queue))(client, cmd, 0);
        if (!qOk) {
            DesignerSetReason(out, "QUEUE_COMMAND_FAILED");
            return 0;
        }
        out->ok = 1;
        out->queued = 1;
        DesignerSetReason(out, "QUEUED");
        return 1;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        if (draftConstructed) {
            __try { ((void(__fastcall*)(void*))(g_base + A1201(kRva1201_DesignerDraftDtor)))(draftBuf); } __except (EXCEPTION_EXECUTE_HANDLER) {}
        }
        if (cmd) {
            __try { ((void(__fastcall*)(void*, uint32_t))(g_base + A1201(kRva1201_DesignerCreateVariantCmdDtor)))(cmd, 1); } __except (EXCEPTION_EXECUTE_HANDLER) {}
        }
        out->ok = 0;
        out->queued = 0;
        return 0;
    }
}

static bool DesignerWriteResultJson(const char* outPath, const DesignerExecResult& r, const std::string& typeKey, const std::string& name, int previewOnly) {
    if (!outPath || !outPath[0]) return true;
    FILE* f = nullptr;
    if (fopen_s(&f, outPath, "wb") || !f) return false;
    fprintf(f, "{\"ok\":%s,\"preview_only\":%s,\"reason\":", r.ok ? "true" : "false", previewOnly ? "true" : "false");
    ResearchJsonString(f, std::string(r.reason));
    fprintf(f, ",\"type_key\":");
    ResearchJsonString(f, typeKey);
    fprintf(f, ",\"name\":");
    ResearchJsonString(f, name);
    fprintf(f, ",\"xp_cost\":");
    DesignerEmitFixed(f, r.xpCostRaw);
    fprintf(f, ",\"available_xp\":");
    DesignerEmitFixed(f, r.availXpRaw);
    fprintf(f, ",\"build_cost_ic\":");
    DesignerEmitFixed(f, r.buildCostIcRaw);
    fprintf(f, ",\"manpower\":%d,\"stats\":{", r.manpower);
    bool fs = true;
    const int statCount = DesignerStatCount();
    for (int sid = 0; sid < statCount; ++sid) {
        if (r.stats[sid] == 0) continue;
        const char* sname = DesignerStatName(sid);
        if (!sname) continue;
        fprintf(f, "%s\"%s\":", fs ? "" : ",", sname);
        fs = false;
        DesignerEmitFixed(f, r.stats[sid]);
    }
    fprintf(f, "}}");
    return fclose(f) == 0;
}

static int EquipmentCreateVariantSubmit(const char* specPath, const char* resultPath, int previewOnly, unsigned* variantsBefore) {
    ConstructionView view;
    if (!specPath || !EquipmentDesigner1201Ready() || !NativeAdapter_TimeCanControl() || !ProductionCurrent(view)) return 0;

    // Read spec file (delete immediately after reading)
    FILE* sf = nullptr;
    if (fopen_s(&sf, specPath, "rb") || !sf) return 0;
    std::string content;
    char buf[1024];
    size_t nread = 0;
    while ((nread = fread(buf, 1, sizeof(buf), sf)) > 0) {
        content.append(buf, nread);
        if (content.size() > 16384) { fclose(sf); DeleteFileA(specPath); return 0; }
    }
    fclose(sf);
    DeleteFileA(specPath);

    uint64_t baseVariantId = 0;
    std::string typeKeyReq, nameReq = "Bridge Design";
    uint64_t mioIdReq = 0;
    int setMio = 0, markObsolete = 1, replaceLines = 0;
    std::vector<std::pair<std::string, std::string>> modReqList;
    std::vector<std::pair<std::string, int>> upgReqList;

    size_t pos = 0;
    while (pos < content.size()) {
        size_t eol = content.find('\n', pos);
        if (eol == std::string::npos) eol = content.size();
        std::string line = content.substr(pos, eol - pos);
        pos = eol + 1;
        while (!line.empty() && (line.back() == '\r' || line.back() == ' ' || line.back() == '\t')) line.pop_back();
        if (line.empty()) continue;
        size_t eq = line.find('=');
        if (eq == std::string::npos) continue;
        std::string k = line.substr(0, eq);
        std::string v = line.substr(eq + 1);
        if (k == "base_variant") {
            baseVariantId = strtoull(v.c_str(), nullptr, 16);
        } else if (k == "type") {
            typeKeyReq = v;
        } else if (k == "name") {
            if (!v.empty()) nameReq = v.substr(0, 63);
        } else if (k == "mio") {
            setMio = 1;
            mioIdReq = strtoull(v.c_str(), nullptr, 16);
        } else if (k == "mark_obsolete") {
            markObsolete = (v != "0") ? 1 : 0;
        } else if (k == "replace_lines") {
            replaceLines = (v == "1") ? 1 : 0;
        } else if (k == "module") {
            size_t col = v.find(':');
            if (col != std::string::npos && modReqList.size() < 32) {
                modReqList.push_back({ v.substr(0, col), v.substr(col + 1) });
            }
        } else if (k == "upgrade") {
            size_t col = v.find(':');
            if (col != std::string::npos && upgReqList.size() < 16) {
                int lv = atoi(v.substr(col + 1).c_str());
                upgReqList.push_back({ v.substr(0, col), lv });
            }
        }
    }

    DesignerExecResult res;
    // Locate owned variants count + resolve parent variant / typePtr
    uintptr_t vData = 0;
    unsigned vCap = 0, vCount = 0;
    if (!Ptr((void*)(view.production + 0xa0u), vData) ||
        !Read((void*)(view.production + 0xa8u), &vCap, 4) ||
        !Read((void*)(view.production + 0xacu), &vCount, 4) ||
        vCount > 4096 || vCap < vCount || (vCount && !vData)) {
        DesignerSetReason(&res, "VARIANTS_UNAVAILABLE");
        DesignerWriteResultJson(resultPath, res, typeKeyReq, nameReq, previewOnly);
        return 0;
    }
    if (variantsBefore) *variantsBefore = vCount;

    uintptr_t parentPtr = 0, typePtr = 0;
    std::string resolvedTypeKey;
    for (unsigned i = 0; i < vCount; ++i) {
        uintptr_t vp = 0, tp = 0;
        uint64_t vid = 0;
        if (!Ptr((void*)(vData + (size_t)i * 8), vp) || !vp || !ResearchObject(vp, A1201(0x29d2e80u))) continue;
        if (!Read((void*)(vp + 8), &vid, 8) || !vid) continue;
        if (!Ptr((void*)(vp + EQ_OFF(0x3f0u)), tp) || !tp || !ResearchObject(tp, A1201(0x29baa50u))) continue;
        std::string tk;
        if (!DesignerReadCString(tp + 0x18u, tk)) continue;
        if (baseVariantId && vid == baseVariantId) {
            parentPtr = vp;
            typePtr = tp;
            resolvedTypeKey = tk;
            break;
        }
        if (!baseVariantId && !typeKeyReq.empty() && tk == typeKeyReq) {
            if (!parentPtr) {
                parentPtr = vp;
                typePtr = tp;
                resolvedTypeKey = tk;
            } else {
                unsigned char obsOld = 0, obsNew = 0;
                uint8_t verOld = 0, verNew = 0;
                Read((void*)(parentPtr + EQ_OFF(0x424u)), &obsOld, 1);
                Read((void*)(vp + EQ_OFF(0x424u)), &obsNew, 1);
                Read((void*)(parentPtr + EQ_OFF(0x41cu)), &verOld, 1);
                Read((void*)(vp + EQ_OFF(0x41cu)), &verNew, 1);
                if ((!obsNew && obsOld) || (obsNew == obsOld && verNew > verOld)) {
                    parentPtr = vp;
                }
            }
        }
    }

    if (!typePtr || !parentPtr) {
        DesignerSetReason(&res, "BASE_VARIANT_OR_TYPE_NOT_UNLOCKED");
        DesignerWriteResultJson(resultPath, res, typeKeyReq, nameReq, previewOnly);
        return 0;
    }
    if (!typeKeyReq.empty() && typeKeyReq != resolvedTypeKey) {
        DesignerSetReason(&res, "BASE_VARIANT_TYPE_MISMATCH");
        DesignerWriteResultJson(resultPath, res, resolvedTypeKey, nameReq, previewOnly);
        return 0;
    }

    // Build unlocked module lookup map from CProductionStatus + 0x100
    std::map<std::string, uintptr_t> unlockedByKey;
    {
        uintptr_t mData = 0; unsigned mCap = 0, mCount = 0;
        if (Ptr((void*)(view.production + 0x100u), mData) &&
            Read((void*)(view.production + 0x108u), &mCap, 4) &&
            Read((void*)(view.production + 0x10cu), &mCount, 4) &&
            mCount <= 4096 && mCap >= mCount && (!mCount || mData)) {
            for (unsigned i = 0; i < mCount; ++i) {
                uintptr_t mp = 0; unsigned char valid = 0; std::string mk;
                if (!Ptr((void*)(mData + (size_t)i * 8), mp) || !mp) continue;
                if (!ResearchObject(mp, A1201(0x29baa00u)) || !Read((void*)(mp + 0x10u), &valid, 1) || !valid) continue;
                if (DesignerReadCString(mp + 0x18u, mk) && !mk.empty()) unlockedByKey[mk] = mp;
            }
        }
    }

    // Build slot map for typePtr
    std::map<std::string, std::pair<uint32_t, uintptr_t>> slotByKey;
    {
        uintptr_t sData = 0; unsigned sCap = 0, sCnt = 0;
        if (Ptr((void*)(typePtr + 0x70u), sData) && Read((void*)(typePtr + 0x78u), &sCap, 4) &&
            Read((void*)(typePtr + 0x7cu), &sCnt, 4) && sCnt <= 64 && sCap >= sCnt && (!sCnt || sData)) {
            for (unsigned j = 0; j < sCnt; ++j) {
                uintptr_t sp = sData + (size_t)j * 0x50u;
                uint32_t st = 0; std::string sk;
                if (Read((void*)(sp + 0x08u), &st, 4) && DesignerTokenToStr(st, sk) && !sk.empty()) {
                    slotByKey[sk] = { st, sp };
                }
            }
        }
    }

    // Validate & resolve requested modules
    std::vector<DesignerModOp> modOps;
    for (const auto& pair : modReqList) {
        auto sIt = slotByKey.find(pair.first);
        if (sIt == slotByKey.end()) {
            DesignerSetReason(&res, "UNKNOWN_SLOT_ON_TYPE");
            DesignerWriteResultJson(resultPath, res, resolvedTypeKey, nameReq, previewOnly);
            return 0;
        }
        if (pair.second.empty() || pair.second == "empty" || pair.second == "none") {
            modOps.push_back({ sIt->second.first, 0 });
            continue;
        }
        auto mIt = unlockedByKey.find(pair.second);
        if (mIt == unlockedByKey.end()) {
            DesignerSetReason(&res, "MODULE_NOT_UNLOCKED");
            DesignerWriteResultJson(resultPath, res, resolvedTypeKey, nameReq, previewOnly);
            return 0;
        }
        if (!DesignerCallIsModAllowed(typePtr, sIt->second.second, mIt->second)) {
            DesignerSetReason(&res, "MODULE_NOT_ALLOWED_IN_SLOT");
            DesignerWriteResultJson(resultPath, res, resolvedTypeKey, nameReq, previewOnly);
            return 0;
        }
        modOps.push_back({ sIt->second.first, mIt->second });
    }

    // Build upgrade lookup map for typePtr & validate caps
    std::map<std::string, std::pair<uintptr_t, uint8_t>> upgByKey;
    {
        uintptr_t uData = 0; unsigned uCap = 0, uCnt = 0;
        if (Ptr((void*)(typePtr + 0x58u), uData) && Read((void*)(typePtr + 0x60u), &uCap, 4) &&
            Read((void*)(typePtr + 0x64u), &uCnt, 4) && uCnt <= 32 && uCap >= uCnt && (!uCnt || uData)) {
            for (unsigned j = 0; j < uCnt; ++j) {
                uintptr_t up = 0; std::string uk;
                if (!Ptr((void*)(uData + (size_t)j * 8), up) || !up || !ResearchObject(up, A1201(0x2a53338u))) continue;
                if (!DesignerReadCString(up + 0x18u, uk) || uk.empty()) continue;
                uint8_t maxLv = 0;
                DesignerCallUpgradeMaxLevel(up, view.own.country, &maxLv);
                upgByKey[uk] = { up, maxLv };
            }
        }
    }
    std::vector<DesignerUpgOp> upgOps;
    for (const auto& pair : upgReqList) {
        auto uIt = upgByKey.find(pair.first);
        if (uIt == upgByKey.end()) {
            DesignerSetReason(&res, "UPGRADE_NOT_ON_TYPE");
            DesignerWriteResultJson(resultPath, res, resolvedTypeKey, nameReq, previewOnly);
            return 0;
        }
        if (pair.second < 0 || pair.second > (int)uIt->second.second) {
            DesignerSetReason(&res, "UPGRADE_LEVEL_EXCEEDS_MAX");
            DesignerWriteResultJson(resultPath, res, resolvedTypeKey, nameReq, previewOnly);
            return 0;
        }
        upgOps.push_back({ uIt->second.first, (uint8_t)pair.second });
    }

    // Validate optional MIO (must belong to player & support typePtr)
    uintptr_t mioPtr = 0;
    if (setMio && mioIdReq != 0) {
        bool ownedMio = false;
        if (OfficerMioBindingsReady()) {
            std::vector<uintptr_t> rawMios;
            if (OfficerReadMioList(view.own.owner, rawMios)) {
                for (uintptr_t org : rawMios) {
                    uint64_t mid = 0;
                    if (org && Read((void*)(org + 8), &mid, 8) && mid == mioIdReq) {
                        mioPtr = org;
                        ownedMio = true;
                        break;
                    }
                }
            }
        }
        if (!ownedMio && !DesignerCallMioResolve(mioIdReq, &mioPtr)) {
            DesignerSetReason(&res, "MIO_NOT_FOUND");
            DesignerWriteResultJson(resultPath, res, resolvedTypeKey, nameReq, previewOnly);
            return 0;
        }
        if (!DesignerCallMioSupportsType(mioPtr, typePtr)) {
            DesignerSetReason(&res, "MIO_DOES_NOT_SUPPORT_TYPE");
            DesignerWriteResultJson(resultPath, res, resolvedTypeKey, nameReq, previewOnly);
            return 0;
        }
    }

    int ok = DesignerBuildDraftAndSubmitPod(
        view.own.owner,
        view.own.country,
        typePtr,
        parentPtr,
        modOps.empty() ? nullptr : modOps.data(),
        (unsigned)modOps.size(),
        upgOps.empty() ? nullptr : upgOps.data(),
        (unsigned)upgOps.size(),
        mioPtr,
        setMio,
        nameReq.c_str(),
        nameReq.size(),
        markObsolete,
        replaceLines,
        previewOnly,
        &res);

    DesignerWriteResultJson(resultPath, res, resolvedTypeKey, nameReq, previewOnly);
    return ok ? 1 : 0;
}

static int EquipmentVariantCreatedCheck(unsigned variantsBefore) {
    ConstructionView view;
    if (!EquipmentDesigner1201Ready() || !ProductionCurrent(view)) return -1;
    unsigned vCount = 0;
    if (!Read((void*)(view.production + 0xacu), &vCount, 4) || vCount > 4096) return -1;
    return vCount > variantsBefore ? 1 : 0;
}

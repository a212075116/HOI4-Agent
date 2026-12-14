/* Validated native division template evolution for 1.19.4.2. ASCII only. */
struct TemplateSubUnitItem {
    uintptr_t object = 0;
    unsigned id = 0;
    int manpower = 0, trainingTime = 0, category = 0;
    bool isSupport = false, canDesign = false, canTrainNormal = false, canTrainSpecial = false, unlocked = false;
    std::string key;
};

static uint64_t g_templateEditTmplId = 0;
static unsigned g_templateEditGrid = 0, g_templateEditX = 0, g_templateEditY = 0, g_templateEditDefId = 0;
static long long g_templateEditXp = 0, g_templateEditCost = 0;

bool TemplateEditBindings() {
    static bool checked = false, ready = false;
    if (checked) return ready;
    if (!TrainingBindings()) return false;
    checked = true;
    if (!AgentVersionNew(g_sha.c_str())) return false;
    DWORD cmdType = 0, subType = 0, xpType = 0, dataType = 0, refType = 0;
    ready = ResearchType(cmdType, ".?AVCUpdateDivisionTemplateCommand@@") && cmdType == A1194(0x2a26e38) &&
        ResearchType(subType, ".?AVCSubUnitDefinition@@") && subType == A1194(0x2807710) &&
        ResearchType(xpType, ".?AVCCountryExperienceStatus@@") && xpType == A1194(0x2a234f0) &&
        ResearchType(dataType, ".?AVCDivisionTemplateData@@") && dataType == A1194(0x29cc300) &&
        ResearchType(refType, ".?AVCReferencedDivisionTemplate@@") && refType == A1194(0x29cc350) &&
        ResearchFileSlot(cmdType, 9) == A1194(0x1c2dd90) &&
        ResearchFileSlot(cmdType, 10) == A1194(0x1c2d040) &&
        TimeCode(A1194(0x25a01dc)) && TimeCode(A1194(0x138b2b0)) && TimeCode(A1194(0x0b16da0)) &&
        TimeCode(A1194(0x1044430)) && TimeCode(A1194(0x0bf8590)) && TimeCode(A1194(0x0bf8790)) &&
        TimeCode(A1194(0x0bf7580)) && TimeCode(A1194(0x0bf5340)) && TimeCode(A1194(0x0bf4d50)) &&
        TimeCode(A1194(0x0bf4b60)) && TimeCode(A1194(0x10a28c0)) && TimeCode(A1194(0x172cb90)) &&
        TimeCode(A1194(0x1c2bc60)) && TimeCode(A1194(0x1c2dd90)) && TimeCode(A1194(0x2572db0));
    return ready;
}

bool TemplateEmptySubUnit(uintptr_t& out) {
    out = 0;
    if (!Ptr(g_base + A1194(0x33e7be0), out) || !out) {
        out = ((uintptr_t (__fastcall*)())(g_base + A1194(0x0b16da0)))();
    }
    return out && ResearchObject(out, A1194(0x29c1178));
}

bool TemplateReadExperience(const ResearchView& own, long long& xp100k) {
    uintptr_t xp = 0;
    if (!Ptr((void*)(own.owner + 0x1588), xp) || !ResearchObject(xp, A1194(0x2a234f0))) return false;
    xp100k = -1;
    void* ret = ((void* (__fastcall*)(long long*, void*))(g_base + A1194(0x2572db0)))(&xp100k, (void*)(xp + 0x10));
    return ret == &xp100k && xp100k >= 0 && xp100k <= 1000000000ll;
}

bool TemplateReadSubUnitCatalog(const ResearchView& own, uintptr_t status, std::vector<TemplateSubUnitItem>& out) {
    out.clear();
    uintptr_t items = 0;
    unsigned cap = 0, count = 0;
    if (!Ptr((void*)(status + 0x20), items) ||
        !Read((void*)(status + 0x28), &cap, 4) ||
        !Read((void*)(status + 0x2c), &count, 4) ||
        !TrainingArrayValid(count, cap, 4096) || (count && !items)) {
        return false;
    }
    unsigned country = own.country;
    for (unsigned i = 0; i < count; ++i) {
        uintptr_t item = 0;
        unsigned char active = 0;
        if (!Ptr((void*)(items + (size_t)i * 8), item) || !item || !Read((void*)(item + 0x10), &active, 1) || active > 1) {
            return false;
        }
        if (!active) continue;
        if (!ResearchObject(item, A1194(0x2807710))) return false;
        TemplateSubUnitItem row;
        row.object = item;
        NativeString name = {};
        if (!Read((void*)(item + 8), &row.id, 4) || !row.id ||
            !Read((void*)(item + 0x18), &name, sizeof(name)) || !name.size || name.size > 240 || name.cap < name.size) {
            return false;
        }
        row.key.resize(name.size);
        if (!Read(NativeString_Data(&name), row.key.data(), name.size)) return false;
        bool asciiOk = true;
        for (unsigned char c : row.key) {
            if (c < 0x20 || c > 0x7e) { asciiOk = false; break; }
        }
        if (!asciiOk) continue;
        unsigned flags = 0;
        unsigned char canDesignByte = 0, canTrainSpecialByte = 0, canTrainNormalByte = 0;
        if (!Read((void*)(item + EQ_OFF(0x590)), &row.manpower, 4) ||
            !Read((void*)(item + EQ_OFF(0x5a0)), &row.trainingTime, 4) ||
            !Read((void*)(item + EQ_OFF(0x5a4)), &row.category, 4) ||
            !Read((void*)(item + EQ_OFF(0x5a8)), &flags, 4) ||
            !Read((void*)(item + EQ_OFF(0x5bf)), &canDesignByte, 1) ||
            !Read((void*)(item + EQ_OFF(0x5c3)), &canTrainSpecialByte, 1) ||
            !Read((void*)(item + EQ_OFF(0x5c4)), &canTrainNormalByte, 1)) {
            return false;
        }
        row.isSupport = ((flags >> 24) & 1u) != 0;
        row.canDesign = canDesignByte != 0;
        row.canTrainSpecial = canTrainSpecialByte != 0;
        row.canTrainNormal = canTrainNormalByte != 0;
        row.unlocked = ((unsigned char (__fastcall*)(void*, void*))(g_base + A1194(0x10a28c0)))((void*)item, (void*)&country) != 0;
        out.push_back(row);
    }
    return true;
}

bool TemplateEditSignature(const ResearchView& own, uintptr_t status, uint64_t& hash) {
    if (!TemplateEditBindings()) return true;
    long long xp = 0;
    std::vector<TemplateSubUnitItem> catalog;
    if (!TemplateReadExperience(own, xp) || !TemplateReadSubUnitCatalog(own, status, catalog)) return false;
    hash = (hash ^ (uint64_t)xp ^ (uint64_t)catalog.size()) * 1099511628211ull;
    for (const auto& s : catalog) {
        uint64_t bits = (s.isSupport ? 1ull : 0ull) | (s.canDesign ? 2ull : 0ull) |
                        (s.canTrainNormal ? 4ull : 0ull) | (s.unlocked ? 8ull : 0ull);
        hash = (hash ^ (uint64_t)s.id ^ (bits << 32)) * 1099511628211ull;
    }
    return true;
}

bool TemplateDesignerBindings() {
    return TemplateEditBindings() &&
        TimeCode(A1194(0x172ac10)) && TimeCode(A1194(0x172ae00)) &&
        TimeCode(A1194(0x1730320)) && TimeCode(A1194(0x25a0218), 5);
}

struct DivisionDesignerScope {
    void* model = nullptr;
    size_t modelSize = 0x908u;
    explicit DivisionDesignerScope(unsigned country) {
        if (!TemplateDesignerBindings()) return;
        modelSize = 0x908u + AgentEqStatShift(g_sha.c_str());
        void* raw = ((void* (__fastcall*)(size_t))(g_base + A1194(0x25a01dc)))(modelSize);
        if (!raw) return;
        model = ((void* (__fastcall*)(void*, const unsigned*, unsigned char))(g_base + A1194(0x172ac10)))(raw, &country, 0);
        if (!model) {
            ((void (__fastcall*)(void*, size_t))(g_base + A1194(0x25a0218)))(raw, modelSize);
        }
    }
    ~DivisionDesignerScope() {
        if (model) {
            ((void (__fastcall*)(void*))(g_base + A1194(0x172ae00)))(model);
            ((void (__fastcall*)(void*, size_t))(g_base + A1194(0x25a0218)))(model, modelSize);
            model = nullptr;
        }
    }
    DivisionDesignerScope(const DivisionDesignerScope&) = delete;
    DivisionDesignerScope& operator=(const DivisionDesignerScope&) = delete;
};

struct DesignerStats {
    int manpower = 0, trainingTime = 0, subUnitCount = 0;
    long long combatWidth = 0;
    long long defaultMorale = 0, defense = 0, breakthrough = 0, hardness = 0;
    long long softAttack = 0, hardAttack = 0, recon = 0, entrenchment = 0;
    long long initiative = 0, casualtyTrickleback = 0, supplyConsumption = 0, suppression = 0;
    long long fuelCapacity = 0, airAttack = 0, maxOrg = 0, maxStrength = 0;
    long long maximumSpeed = 0, armor = 0, piercing = 0, reliability = 0;
    long long weight = 0, fuelConsumption = 0, buildCostIc = 0;
};

bool DesignerEvaluateStats(DivisionDesignerScope& designer, void* dataPtr, void* refPtr, DesignerStats& out) {
    if (!designer.model || !dataPtr) return false;
    ((void (__fastcall*)(void*, void*, void*))(g_base + A1194(0x1730320)))(designer.model, dataPtr, refPtr);
    uintptr_t dataOut = 0;
    uintptr_t statsPtr = 0;
    if (!Ptr((void*)((uintptr_t)designer.model + 0x08), dataOut) || !dataOut ||
        !Ptr((void*)((uintptr_t)designer.model + EQ_OFF(0x8e8)), statsPtr) || !ResearchObject(statsPtr, A1194(0x2807710))) {
        return false;
    }
    if (!Read((void*)(dataOut + 0x178), &out.manpower, 4) ||
        !Read((void*)(statsPtr + 0x58), &out.combatWidth, 8) ||
        !Read((void*)(dataOut + 0x188), &out.trainingTime, 4) ||
        !Read((void*)(dataOut + 0x1b0), &out.subUnitCount, 4)) {
        return false;
    }
    uintptr_t sb = statsPtr + 0xa0;
    auto rd = [&](unsigned off, long long& v) -> bool {
        if (!Read((void*)(sb + off), &v, 8)) return false;
        if (v < -1000000000000000ll || v > 1000000000000000ll) v = 0;
        return true;
    };
    return rd(0x000, out.defaultMorale) && rd(0x008, out.defense) &&
        rd(0x010, out.breakthrough) && rd(0x018, out.hardness) &&
        rd(0x020, out.softAttack) && rd(0x028, out.hardAttack) &&
        rd(0x030, out.recon) && rd(0x038, out.entrenchment) &&
        rd(0x040, out.initiative) && rd(0x048, out.casualtyTrickleback) &&
        rd(0x058, out.supplyConsumption) && rd(0x060, out.suppression) &&
        rd(0x080, out.fuelCapacity) && rd(0x180, out.airAttack) &&
        rd(0x1e0, out.maxOrg) && rd(0x1e8, out.maxStrength) &&
        rd(EQ_OFF(0x1f0), out.maximumSpeed) && rd(EQ_OFF(0x1f8), out.armor) &&
        rd(EQ_OFF(0x200), out.piercing) && rd(EQ_OFF(0x208), out.reliability) &&
        rd(EQ_OFF(0x218), out.weight) && rd(EQ_OFF(0x228), out.fuelConsumption) &&
        rd(EQ_OFF(0x268), out.buildCostIc);
}

void DesignerStatsWriteJson(FILE* file, const DesignerStats& st) {
    fprintf(file, "{\"scale\":100000,\"combat_width\":%.2f,\"combat_width_raw\":%lld,\"manpower\":%d,\"training_time_days\":%d,\"sub_unit_count\":%d,"
            "\"max_org\":%.2f,\"max_strength\":%.2f,\"default_morale\":%.3f,\"soft_attack\":%.2f,\"hard_attack\":%.2f,\"air_attack\":%.2f,"
            "\"defense\":%.2f,\"breakthrough\":%.2f,\"armor\":%.2f,\"piercing\":%.2f,\"hardness\":%.4f,\"maximum_speed\":%.2f,"
            "\"entrenchment\":%.2f,\"recon\":%.2f,\"initiative\":%.3f,\"suppression\":%.2f,\"supply_consumption\":%.3f,"
            "\"fuel_consumption\":%.3f,\"fuel_capacity\":%.2f,\"reliability\":%.4f,\"casualty_trickleback\":%.4f,\"weight\":%.2f,\"build_cost_ic\":%.2f}",
            (double)st.combatWidth / 100000.0, st.combatWidth, st.manpower, st.trainingTime, st.subUnitCount,
            (double)st.maxOrg / 100000.0, (double)st.maxStrength / 100000.0, (double)st.defaultMorale / 100000.0,
            (double)st.softAttack / 100000.0, (double)st.hardAttack / 100000.0, (double)st.airAttack / 100000.0,
            (double)st.defense / 100000.0, (double)st.breakthrough / 100000.0, (double)st.armor / 100000.0,
            (double)st.piercing / 100000.0, (double)st.hardness / 100000.0, (double)st.maximumSpeed / 100000.0,
            (double)st.entrenchment / 100000.0, (double)st.recon / 100000.0, (double)st.initiative / 100000.0,
            (double)st.suppression / 100000.0, (double)st.supplyConsumption / 100000.0,
            (double)st.fuelConsumption / 100000.0, (double)st.fuelCapacity / 100000.0,
            (double)st.reliability / 100000.0, (double)st.casualtyTrickleback / 100000.0,
            (double)st.weight / 100000.0, (double)st.buildCostIc / 100000.0);
}

void TemplateCombatStatsJson(FILE* file, const TrainingTemplate& row, DivisionDesignerScope& designer) {
    DesignerStats st;
    if (!designer.model || !DesignerEvaluateStats(designer, (void*)(row.object + 0x18), (void*)row.object, st)) {
        fprintf(file, ",\"combat_stats\":null");
        return;
    }
    fprintf(file, ",\"combat_stats\":");
    DesignerStatsWriteJson(file, st);
}

void TemplateEditJson(FILE* file, const ResearchView& own, uintptr_t status, const std::vector<TrainingTemplate>* templates = nullptr, DivisionDesignerScope* sharedDesigner = nullptr) {
    long long xp = 0;
    std::vector<TemplateSubUnitItem> catalog;
    if (!TemplateEditBindings() || !TemplateReadExperience(own, xp) || !TemplateReadSubUnitCatalog(own, status, catalog)) {
        fprintf(file, ",\"template_edit_available\":false");
        return;
    }
    uintptr_t production = 0;
    bool hasProd = Ptr((void*)(own.owner + 0xf68), production) != 0;
    void* scratch = nullptr;
    uintptr_t emptySub = 0;
    const TemplateSubUnitItem* baseReg = nullptr;
    DesignerStats baseStats;
    bool hasBaseStats = false;
    if (sharedDesigner && sharedDesigner->model && templates && !templates->empty() && TemplateEmptySubUnit(emptySub)) {
        TemplateComposition comp;
        uintptr_t srcData = (*templates)[0].object + 0x18;
        if (TemplateCompositionRead((*templates)[0].object, comp)) {
            void* rawScratch = ((void* (__fastcall*)(size_t))(g_base + A1194(0x25a01dc)))(0x248);
            if (rawScratch) {
                scratch = ((void* (__fastcall*)(void*, void*))(g_base + A1194(0x138b2b0)))(rawScratch, (void*)srcData);
                if (!ResearchObject((uintptr_t)scratch, A1194(0x29cc300))) {
                    ConstructionRelease(scratch);
                    scratch = nullptr;
                }
            }
            if (scratch) {
                for (const auto& cell : comp.regiments.cells) {
                    unsigned xy = (cell.x & 0xffffu) | ((cell.y & 0xffffu) << 16);
                    ((void (__fastcall*)(void*, void*, unsigned, unsigned char))(g_base + A1194(0x0bf8590)))(scratch, (void*)emptySub, xy, 1);
                }
                for (const auto& cell : comp.support.cells) {
                    unsigned xy = (cell.x & 0xffffu) | ((cell.y & 0xffffu) << 16);
                    ((void (__fastcall*)(void*, void*, unsigned, unsigned char))(g_base + A1194(0x0bf8790)))(scratch, (void*)emptySub, xy, 1);
                }
                for (const auto& item : catalog) {
                    if (!item.isSupport && item.unlocked && item.canDesign && item.canTrainNormal) {
                        if (!baseReg || item.key == "infantry") baseReg = &item;
                        if (item.key == "infantry") break;
                    }
                }
                if (baseReg) {
                    ((void (__fastcall*)(void*, void*, unsigned, unsigned char))(g_base + A1194(0x0bf8590)))(scratch, (void*)baseReg->object, 0u, 1);
                    hasBaseStats = DesignerEvaluateStats(*sharedDesigner, scratch, nullptr, baseStats);
                }
            }
        }
    }
    fprintf(file, ",\"template_edit_available\":true,\"army_xp_scale\":100000,\"army_xp_raw\":\"%lld\",\"sub_unit_catalog\":[", xp);
    for (size_t i = 0; i < catalog.size(); ++i) {
        const auto& s = catalog[i];
        std::string eq;
        bool hasEq = hasProd && TrainingEquipmentJson(nullptr, s.object + EQ_OFF(0x310), true, production + 0x200, &eq);
        fprintf(file, "%s{\"id\":%u,\"key\":", i ? "," : "", s.id);
        ResearchJsonString(file, s.key);
        fprintf(file, ",\"is_support\":%s,\"category\":%d,\"manpower\":%d,\"training_time\":%d,\"can_design\":%s,\"can_train\":%s,\"unlocked\":%s,\"equipment\":%s,\"runtime_stats\":",
                s.isSupport ? "true" : "false", s.category, s.manpower, s.trainingTime,
                s.canDesign ? "true" : "false", s.canTrainNormal ? "true" : "false",
                s.unlocked ? "true" : "false", hasEq ? eq.c_str() : "null");
        bool wroteStats = false;
        if (scratch && sharedDesigner && sharedDesigner->model && s.unlocked && s.canDesign) {
            if (!s.isSupport) {
                ((void (__fastcall*)(void*, void*, unsigned, unsigned char))(g_base + A1194(0x0bf8590)))(scratch, (void*)s.object, 0u, 1);
                DesignerStats cur;
                if (DesignerEvaluateStats(*sharedDesigner, scratch, nullptr, cur)) {
                    DesignerStatsWriteJson(file, cur);
                    wroteStats = true;
                }
            } else if (hasBaseStats && baseReg) {
                ((void (__fastcall*)(void*, void*, unsigned, unsigned char))(g_base + A1194(0x0bf8590)))(scratch, (void*)baseReg->object, 0u, 1);
                ((void (__fastcall*)(void*, void*, unsigned, unsigned char))(g_base + A1194(0x0bf8790)))(scratch, (void*)s.object, 0u, 1);
                DesignerStats withSup;
                bool evalOk = DesignerEvaluateStats(*sharedDesigner, scratch, nullptr, withSup);
                ((void (__fastcall*)(void*, void*, unsigned, unsigned char))(g_base + A1194(0x0bf8790)))(scratch, (void*)emptySub, 0u, 1);
                if (evalOk) {
                    DesignerStats d;
                    d.manpower = withSup.manpower - baseStats.manpower;
                    d.trainingTime = s.trainingTime;
                    d.subUnitCount = 1;
                    d.combatWidth = withSup.combatWidth - baseStats.combatWidth;
                    d.defaultMorale = 2 * withSup.defaultMorale - baseStats.defaultMorale;
                    d.defense = withSup.defense - baseStats.defense;
                    d.breakthrough = withSup.breakthrough - baseStats.breakthrough;
                    d.hardness = 0;
                    d.softAttack = withSup.softAttack - baseStats.softAttack;
                    d.hardAttack = withSup.hardAttack - baseStats.hardAttack;
                    d.recon = withSup.recon - baseStats.recon;
                    d.entrenchment = withSup.entrenchment - baseStats.entrenchment;
                    d.initiative = withSup.initiative - baseStats.initiative;
                    d.casualtyTrickleback = withSup.casualtyTrickleback - baseStats.casualtyTrickleback;
                    d.supplyConsumption = withSup.supplyConsumption - baseStats.supplyConsumption;
                    d.suppression = withSup.suppression - baseStats.suppression;
                    d.fuelCapacity = withSup.fuelCapacity - baseStats.fuelCapacity;
                    d.airAttack = withSup.airAttack - baseStats.airAttack;
                    d.maxOrg = 2 * withSup.maxOrg - baseStats.maxOrg;
                    d.maxStrength = withSup.maxStrength - baseStats.maxStrength;
                    d.maximumSpeed = 0;
                    if (baseStats.armor == 0 && withSup.armor > 0) d.armor = (withSup.armor * 10 + 3) / 7;
                    else d.armor = withSup.armor - baseStats.armor;
                    if (withSup.piercing >= baseStats.piercing) d.piercing = (withSup.piercing * 10 - baseStats.piercing * 3 + 3) / 7;
                    else d.piercing = (withSup.piercing * 10 - baseStats.piercing * 7) / 3;
                    if (d.piercing < 0) d.piercing = 0;
                    d.reliability = withSup.reliability - baseStats.reliability;
                    d.weight = withSup.weight - baseStats.weight;
                    d.fuelConsumption = withSup.fuelConsumption - baseStats.fuelConsumption;
                    d.buildCostIc = withSup.buildCostIc - baseStats.buildCostIc;
                    DesignerStatsWriteJson(file, d);
                    wroteStats = true;
                }
            }
        }
        if (!wroteStats) fprintf(file, "null");
        fputc('}', file);
    }
    if (scratch) ConstructionRelease(scratch);
    fputc(']', file);
}

static bool TemplateUnpackCell(unsigned packed, unsigned& tmplIdx, unsigned& gridKind, unsigned& x, unsigned& y) {
    if ((packed & 0xff000f00u) != 0) return false;
    tmplIdx = (packed >> 16) & 0xffu;
    gridKind = (packed >> 12) & 0xfu;
    x = (packed >> 4) & 0xfu;
    y = packed & 0xfu;
    if (gridKind > 1 || y >= 5) return false;
    if (gridKind == 0 && x >= 5) return false;
    if (gridKind == 1 && x >= 1) return false;
    return true;
}

int TemplateUpdate(unsigned packed, unsigned definitionId) {
    unsigned tmplIdx = 0, gridKind = 0, x = 0, y = 0;
    if (!TemplateUnpackCell(packed, tmplIdx, gridKind, x, y) || definitionId > 0x7fffffffu) return 0;
    ResearchView own;
    uintptr_t status = 0, emptySub = 0;
    std::vector<TrainingTemplate> templates;
    std::vector<TemplateSubUnitItem> catalog;
    long long xp100k = 0;
    if (!TemplateEditBindings() || !NativeAdapter_TimeCanControl() || !TrainingCurrent(own, status) ||
        !TrainingTemplates(own, templates) || tmplIdx >= templates.size() ||
        !TemplateReadExperience(own, xp100k) || !TemplateReadSubUnitCatalog(own, status, catalog) ||
        !TemplateEmptySubUnit(emptySub)) {
        return 0;
    }
    const auto& row = templates[tmplIdx];
    TemplateComposition before;
    if (!TemplateCompositionRead(row.object, before)) return 0;
    const TemplateGrid& targetGrid = (gridKind == 0) ? before.regiments : before.support;
    if (x >= targetGrid.width || y >= targetGrid.height) return 0;

    unsigned existingId = 0;
    for (const auto& cell : targetGrid.cells) {
        if (cell.x == x && cell.y == y) { existingId = cell.id; break; }
    }
    if (existingId == definitionId) return 0;
    if (definitionId == 0 && !existingId) return 0;
    if (definitionId == 0 && gridKind == 0 && before.regiments.cells.size() <= 1) return 0;

    uintptr_t data = row.object + 0x18;
    unsigned char tmplMode = 0;
    if (!Read((void*)(data + 0x1b4), &tmplMode, 1)) return 0;

    uintptr_t targetSubPtr = emptySub;
    if (definitionId != 0) {
        const TemplateSubUnitItem* found = nullptr;
        for (const auto& item : catalog) {
            if (item.id == definitionId) { found = &item; break; }
        }
        if (!found || !found->canDesign || !found->unlocked || found->isSupport != (gridKind == 1)) return 0;
        if (tmplMode ? !found->canTrainSpecial : !found->canTrainNormal) return 0;
        if (gridKind == 0) {
            for (const auto& cell : before.regiments.cells) {
                if (cell.x == x && cell.y != y) {
                    int colCat = 0;
                    bool catFound = false;
                    for (const auto& item : catalog) {
                        if (item.id == cell.id) { colCat = item.category; catFound = true; break; }
                    }
                    if (catFound && colCat != found->category) return 0;
                }
            }
        }
        targetSubPtr = found->object;
    }

    uintptr_t gridAddr = data + (gridKind == 0 ? 0x48 : 0x68);
    uintptr_t currentSlotSub = ((uintptr_t (__fastcall*)(void*, unsigned short, unsigned short))(g_base + A1194(0x1043dd0)))(
        (void*)gridAddr, (unsigned short)x, (unsigned short)y);
    if (!currentSlotSub) currentSlotSub = emptySub;

    void* scratch = ((void* (__fastcall*)(size_t))(g_base + A1194(0x25a01dc)))(0x248);
    if (!scratch) return 0;
    scratch = ((void* (__fastcall*)(void*, void*))(g_base + A1194(0x138b2b0)))(scratch, (void*)data);
    if (!ResearchObject((uintptr_t)scratch, A1194(0x29cc300))) {
        ConstructionRelease(scratch);
        return 0;
    }

    unsigned country = own.country;
    unsigned xy = (x & 0xffffu) | ((y & 0xffffu) << 16);
    if (definitionId != 0 && gridKind == 1) {
        unsigned char canAdd = ((unsigned char (__fastcall*)(void*, void*, unsigned*, unsigned, void*, void*))(g_base + A1194(0x0bf5340)))(
            scratch, (void*)targetSubPtr, &country, 1, &xy, (void*)currentSlotSub);
        if (!canAdd) {
            ConstructionRelease(scratch);
            return 0;
        }
    }

    DWORD setterRva = (gridKind == 0) ? A1194(0x0bf8590) : A1194(0x0bf8790);
    ((void (__fastcall*)(void*, void*, unsigned, unsigned char))(g_base + setterRva))(scratch, (void*)targetSubPtr, xy, 1);

    long long cost = -1;
    ((void* (__fastcall*)(long long*, void*, void*, unsigned*))(g_base + A1194(0x172cb90)))(&cost, (void*)data, scratch, &country);
    if (cost < 0 || cost > 1000000000ll || xp100k < cost) {
        ConstructionRelease(scratch);
        return 0;
    }

    void* command = ((void* (__fastcall*)(size_t))(g_base + A1194(0x25a01dc)))(0x288);
    if (!command) {
        ConstructionRelease(scratch);
        return 0;
    }
    command = ((void* (__fastcall*)(void*, void*, long long, unsigned*, void*))(g_base + A1194(0x1c2bc60)))(
        command, scratch, cost, &country, (void*)row.object);
    ConstructionRelease(scratch);
    scratch = nullptr;

    if (!command || !ResearchObject((uintptr_t)command, A1194(0x2a26e38))) {
        if (command) ConstructionRelease(command);
        return 0;
    }
    if (!((unsigned char (__fastcall*)(void*, void*))(g_base + A1194(0x1c2dd90)))(command, nullptr)) {
        ConstructionRelease(command);
        return 0;
    }

    uintptr_t app = 0;
    if (!Ptr(g_base + NativeAdapter_Symbol(NSY_APP), app)) {
        ConstructionRelease(command);
        return 0;
    }
    void* client = ((void* (__fastcall*)(void*))(*(void***)app)[17])((void*)app);
    if (!client) {
        ConstructionRelease(command);
        return 0;
    }

    g_templateEditTmplId = row.id;
    g_templateEditGrid = gridKind;
    g_templateEditX = x;
    g_templateEditY = y;
    g_templateEditDefId = definitionId;
    g_templateEditXp = xp100k;
    g_templateEditCost = cost;
    return ((unsigned char (__fastcall*)(void*, void*, unsigned char))(g_base + g_research.queue))(client, command, 0) ? 1 : 0;
}

int TemplateUpdated(unsigned packed, unsigned definitionId) {
    unsigned tmplIdx = 0, gridKind = 0, x = 0, y = 0;
    if (!TemplateUnpackCell(packed, tmplIdx, gridKind, x, y) || !g_templateEditTmplId ||
        gridKind != g_templateEditGrid || x != g_templateEditX || y != g_templateEditY || definitionId != g_templateEditDefId) {
        return -1;
    }
    ResearchView own;
    uintptr_t status = 0;
    std::vector<TrainingTemplate> templates;
    if (!TrainingCurrent(own, status) || !TrainingTemplates(own, templates)) return -1;
    const TrainingTemplate* found = nullptr;
    for (const auto& t : templates) {
        if (t.id == g_templateEditTmplId) { found = &t; break; }
    }
    if (!found) return -1;
    TemplateComposition after;
    if (!TemplateCompositionRead(found->object, after)) return -1;
    const TemplateGrid& grid = (gridKind == 0) ? after.regiments : after.support;
    unsigned curId = 0;
    for (const auto& cell : grid.cells) {
        if (cell.x == x && cell.y == y) { curId = cell.id; break; }
    }
    return (curId == definitionId) ? 1 : 0;
}

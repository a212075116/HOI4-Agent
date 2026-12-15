// Full native CEvent / CEffect tree inspection for HOI4 1.20.x.
// Reveals CHiddenEffect blocks, immediate/after effects, and recursively expands
// triggered follow-up country_event / news_event / state_event / leader events
// directly from live engine memory (zero disk scan, full MOD & localization support).

struct EventEffectTreePlan {
    bool checked = false;
    bool ready = false;
    DWORD vtHidden = 0;
    DWORD vtIf = 0;
    DWORD vtRandList = 0;
    DWORD vtCountryEv = 0;
    DWORD vtNewsEv = 0;
    DWORD vtStateEv = 0;
    DWORD vtLeaderEv = 0;
    DWORD vtOpLeaderEv = 0;
    DWORD vtFireEv = 0;
};
static EventEffectTreePlan g_evTree;

static bool EventEffectTreeReady() {
    if (!AgentVersion120x(g_sha.c_str()) || !EventsNewBindings()) return false;
    if (!g_evTree.checked) {
        g_evTree.checked = true;
        bool ok =
            ResearchType(g_evTree.vtHidden, ".?AVCHiddenEffect@@") && g_evTree.vtHidden == A1201(kRva1201_EffectHiddenVt) &&
            ResearchType(g_evTree.vtIf, ".?AVCIfEffect@@") && g_evTree.vtIf == A1201(kRva1201_EffectIfVt) &&
            ResearchType(g_evTree.vtRandList, ".?AVCRandomListEffect@@") && g_evTree.vtRandList == A1201(kRva1201_EffectRandomListVt) &&
            ResearchType(g_evTree.vtCountryEv, ".?AVCCountryEventEffect@@") && g_evTree.vtCountryEv == A1201(kRva1201_EffectCountryEventVt) &&
            ResearchType(g_evTree.vtNewsEv, ".?AVCNewsEventEffect@@") && g_evTree.vtNewsEv == A1201(kRva1201_EffectNewsEventVt) &&
            ResearchType(g_evTree.vtStateEv, ".?AVCStateEventEffect@@") && g_evTree.vtStateEv == A1201(kRva1201_EffectStateEventVt) &&
            ResearchType(g_evTree.vtLeaderEv, ".?AVCUnitLeaderEventEffect@@") && g_evTree.vtLeaderEv == A1201(kRva1201_EffectUnitLeaderEventVt) &&
            ResearchType(g_evTree.vtOpLeaderEv, ".?AVCOperativeLeaderEventEffect@@") && g_evTree.vtOpLeaderEv == A1201(kRva1201_EffectOperativeEventVt) &&
            ResearchType(g_evTree.vtFireEv, ".?AVCFireEventEffect@@") && g_evTree.vtFireEv == A1201(kRva1201_EffectFireEventVt) &&
            TimeCode(A1201(kRva1201_EffectGetTooltip), 16) &&
            TimeCode(A1201(kRva1201_EffectEvalFixedPoint), 16) &&
            TimeCode(A1201(kRva1201_EventResolveIdByName), 12) &&
            TimeCode(A1201(kRva1201_PdxRefResolve), 16);
        g_evTree.ready = ok;
    }
    return g_evTree.ready;
}

static bool EventReadKeyString(uintptr_t eventPtr, std::string& out) {
    out.clear();
    NativeString ns = {};
    if (!eventPtr || !Read((void*)(eventPtr + 0x40u), &ns, sizeof(ns)) || ns.size > 240 || ns.cap < ns.size || ns.cap > 4096) {
        return false;
    }
    if (!ns.size) return true;
    out.resize(ns.size);
    return Read(NativeString_Data(&ns), out.data(), ns.size);
}

static bool EventReadFlagByte(uintptr_t eventPtr, unsigned offset) {
    unsigned char b = 0;
    return eventPtr && Read((void*)(eventPtr + offset), &b, 1) && b == 1;
}

static bool EventEffectGetVtableRva(uintptr_t eff, DWORD& vtRva) {
    vtRva = 0;
    uintptr_t vt = 0;
    if (!eff || !Ptr((void*)eff, vt) || vt < (uintptr_t)g_base) return false;
    uintptr_t rel = vt - (uintptr_t)g_base;
    if (rel >= (uintptr_t)g_imageSize) return false;
    vtRva = (DWORD)rel;
    return true;
}

static bool EventIsFireEventVt(DWORD vtRva) {
    return vtRva == g_evTree.vtCountryEv || vtRva == g_evTree.vtNewsEv ||
           vtRva == g_evTree.vtStateEv || vtRva == g_evTree.vtLeaderEv ||
           vtRva == g_evTree.vtOpLeaderEv || vtRva == g_evTree.vtFireEv;
}

static const char* EventFireKindName(DWORD vtRva) {
    if (vtRva == g_evTree.vtNewsEv) return "news_event";
    if (vtRva == g_evTree.vtCountryEv) return "country_event";
    if (vtRva == g_evTree.vtStateEv) return "state_event";
    if (vtRva == g_evTree.vtLeaderEv) return "unit_leader_event";
    if (vtRva == g_evTree.vtOpLeaderEv) return "operative_leader_event";
    return "fire_event";
}

static bool EventTextSafePod(DWORD getter, uintptr_t item, uintptr_t scope, NativeString* outNs) {
    memset(outNs, 0, sizeof(*outNs));
    outNs->cap = 15;
    if (!getter || !item || !scope || !TimeCode(getter, 8)) return false;
    __try {
        ((void* (__fastcall*)(void*, NativeString*, void*))(g_base + getter))((void*)item, outNs, (void*)scope);
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        memset(outNs, 0, sizeof(*outNs));
        outNs->cap = 15;
        return false;
    }
}

static bool EventTextSafe(DWORD getter, uintptr_t item, uintptr_t scope, std::string& out) {
    out.clear();
    NativeString ns = {};
    if (!EventTextSafePod(getter, item, scope, &ns)) return false;
    return NativeTextConsume(ns, out);
}

static bool EventEffectCallVtTooltipPod(uintptr_t eff, uintptr_t scope, int indent, NativeString* outNs) {
    memset(outNs, 0, sizeof(*outNs));
    outNs->cap = 15;
    uintptr_t vt = 0, fn = 0;
    if (!eff || !scope || !Ptr((void*)eff, vt) || !Ptr((void*)(vt + 0x40u), fn) || fn < (uintptr_t)g_base) return false;
    uintptr_t rva = fn - (uintptr_t)g_base;
    if (rva >= (uintptr_t)g_imageSize || !Execute((DWORD)rva)) return false;
    __try {
        ((void* (__fastcall*)(void*, NativeString*, void*, int))fn)((void*)eff, outNs, (void*)scope, indent);
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        memset(outNs, 0, sizeof(*outNs));
        outNs->cap = 15;
        return false;
    }
}

static bool EventEffectCallOwnTooltipPod(uintptr_t eff, uintptr_t scope, NativeString* outNs) {
    memset(outNs, 0, sizeof(*outNs));
    outNs->cap = 15;
    uintptr_t vt = 0, fn = 0;
    if (!eff || !scope || !Ptr((void*)eff, vt) || !Ptr((void*)(vt + 0x38u), fn) || fn < (uintptr_t)g_base) return false;
    uintptr_t rva = fn - (uintptr_t)g_base;
    if (rva >= (uintptr_t)g_imageSize || !Execute((DWORD)rva)) return false;
    __try {
        ((void* (__fastcall*)(void*, NativeString*, void*))fn)((void*)eff, outNs, (void*)scope);
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        memset(outNs, 0, sizeof(*outNs));
        outNs->cap = 15;
        return false;
    }
}

static bool EventEffectCallBaseTooltipPod(uintptr_t eff, uintptr_t scope, int indent, NativeString* outNs) {
    memset(outNs, 0, sizeof(*outNs));
    outNs->cap = 15;
    if (!eff || !scope) return false;
    __try {
        ((void* (__fastcall*)(void*, NativeString*, void*, int))(g_base + A1201(kRva1201_EffectGetTooltip)))(
            (void*)eff, outNs, (void*)scope, indent);
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        memset(outNs, 0, sizeof(*outNs));
        outNs->cap = 15;
        return false;
    }
}

static bool EventResolveTargetPod(uintptr_t eff, uintptr_t scope, uintptr_t* outEventPtr, int* outDelayHours) {
    *outEventPtr = 0;
    *outDelayHours = 0;
    if (!eff || !scope) return false;
    __try {
        uint32_t evIdx = *(const uint32_t*)(eff + 0x4c8u);
        if (!evIdx) {
            evIdx = ((uint32_t(__fastcall*)(void*, int))(g_base + A1201(kRva1201_EventResolveIdByName)))((void*)(eff + 0x78u), 0);
        }
        if (!evIdx) return false;
        uint32_t handle[2] = { 0x32u, evIdx };
        uintptr_t evObj = (uintptr_t)((void* (__fastcall*)(void*))(g_base + A1201(kRva1201_PdxRefResolve)))(handle);
        if (!evObj) return false;
        int64_t hRaw = 0, dRaw = 0, mRaw = 0;
        typedef void* (__fastcall* EvalFn)(void*, int64_t*, void*, void*, unsigned char);
        EvalFn evalFn = (EvalFn)(g_base + A1201(kRva1201_EffectEvalFixedPoint));
        evalFn((void*)(eff + 0x4d0u), &hRaw, (void*)scope, nullptr, 0);
        evalFn((void*)(eff + 0x5a0u), &dRaw, (void*)scope, nullptr, 0);
        evalFn((void*)(eff + 0x670u), &mRaw, (void*)scope, nullptr, 0);
        int64_t totRaw = hRaw + dRaw * 24ll + mRaw * 720ll;
        int totHours = (int)((totRaw + (totRaw >= 0 ? 50000ll : -50000ll)) / 100000ll);
        if (totHours < 0) totHours = 0;
        *outEventPtr = evObj;
        *outDelayHours = totHours;
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        *outEventPtr = 0;
        *outDelayHours = 0;
        return false;
    }
}

static std::string EventTrimStr(const std::string& s) {
    size_t a = 0, b = s.size();
    while (a < b && (s[a] == ' ' || s[a] == '\t' || s[a] == '\r' || s[a] == '\n')) ++a;
    while (b > a && (s[b - 1] == ' ' || s[b - 1] == '\t' || s[b - 1] == '\r' || s[b - 1] == '\n')) --b;
    return s.substr(a, b - a);
}

static void EventAppendLine(std::string& dst, const std::string& piece) {
    std::string t = EventTrimStr(piece);
    if (t.empty()) return;
    if (!dst.empty()) dst += "\n";
    dst += t;
}

static bool EventSubtreeHasHidden(uintptr_t eff, int depth) {
    if (!eff || depth > 14) return false;
    DWORD vtRva = 0;
    if (!EventEffectGetVtableRva(eff, vtRva)) return false;
    if (vtRva == g_evTree.vtHidden) return true;
    uintptr_t data = 0;
    int32_t count = 0;
    uint32_t cap = 0;
    if (Ptr((void*)(eff + 0x8u), data) && Read((void*)(eff + 0x10u), &cap, 4) &&
        Read((void*)(eff + 0x14u), &count, 4) && count > 0 && count <= 512 && cap >= (uint32_t)count && data) {
        for (int32_t i = 0; i < count; ++i) {
            uintptr_t child = 0;
            if (Ptr((void*)(data + (size_t)i * 8u), child) && EventSubtreeHasHidden(child, depth + 1)) return true;
        }
    }
    if (vtRva == g_evTree.vtIf) {
        uintptr_t elseEff = 0;
        if (Ptr((void*)(eff + 0xb0u), elseEff) && elseEff && EventSubtreeHasHidden(elseEff, depth + 1)) return true;
    }
    if (vtRva == g_evTree.vtRandList) {
        uintptr_t rData = 0;
        int32_t rCnt = 0;
        uint32_t rCap = 0;
        if (Ptr((void*)(eff + 0x58u), rData) && Read((void*)(eff + 0x60u), &rCap, 4) &&
            Read((void*)(eff + 0x64u), &rCnt, 4) && rCnt > 0 && rCnt <= 128 && rCap >= (uint32_t)rCnt && rData) {
            for (int32_t i = 0; i < rCnt; ++i) {
                uintptr_t entry = 0;
                if (Ptr((void*)(rData + (size_t)i * 8u), entry) && entry && EventSubtreeHasHidden(entry + 0xf0u, depth + 1)) return true;
            }
        }
    }
    return false;
}

static void EventRenderForceVisible(uintptr_t eff, uintptr_t scope, std::string& out, int depth) {
    if (!eff || !scope || depth > 14 || out.size() > 16384u) return;
    DWORD vtRva = 0;
    if (!EventEffectGetVtableRva(eff, vtRva)) return;

    if (vtRva != g_evTree.vtHidden && !EventSubtreeHasHidden(eff, 0)) {
        NativeString ns = {};
        std::string txt;
        if (EventEffectCallVtTooltipPod(eff, scope, 0, &ns) && NativeTextConsume(ns, txt)) {
            EventAppendLine(out, txt);
        }
        return;
    }

    if (vtRva != g_evTree.vtHidden) {
        NativeString ns = {};
        std::string ownTxt;
        if (EventEffectCallOwnTooltipPod(eff, scope, &ns) && NativeTextConsume(ns, ownTxt)) {
            EventAppendLine(out, ownTxt);
        }
    }

    uintptr_t data = 0;
    int32_t count = 0;
    uint32_t cap = 0;
    if (Ptr((void*)(eff + 0x8u), data) && Read((void*)(eff + 0x10u), &cap, 4) &&
        Read((void*)(eff + 0x14u), &count, 4) && count > 0 && count <= 512 && cap >= (uint32_t)count && data) {
        for (int32_t i = 0; i < count; ++i) {
            uintptr_t child = 0;
            if (Ptr((void*)(data + (size_t)i * 8u), child) && child) {
                EventRenderForceVisible(child, scope, out, depth + 1);
            }
        }
    }
    if (vtRva == g_evTree.vtIf) {
        uintptr_t elseEff = 0;
        if (Ptr((void*)(eff + 0xb0u), elseEff) && elseEff) {
            EventRenderForceVisible(elseEff, scope, out, depth + 1);
        }
    }
    if (vtRva == g_evTree.vtRandList) {
        uintptr_t rData = 0;
        int32_t rCnt = 0;
        uint32_t rCap = 0;
        if (Ptr((void*)(eff + 0x58u), rData) && Read((void*)(eff + 0x60u), &rCap, 4) &&
            Read((void*)(eff + 0x64u), &rCnt, 4) && rCnt > 0 && rCnt <= 128 && rCap >= (uint32_t)rCnt && rData) {
            for (int32_t i = 0; i < rCnt; ++i) {
                uintptr_t entry = 0;
                if (Ptr((void*)(rData + (size_t)i * 8u), entry) && entry) {
                    EventRenderForceVisible(entry + 0xf0u, scope, out, depth + 1);
                }
            }
        }
    }
}

struct TriggeredEventRef {
    uintptr_t eventPtr = 0;
    std::string triggerKind;
    std::string scopeHint;
    int delayHours = 0;
    bool fromHidden = false;
};

struct EffectInspection {
    std::string visibleText;
    std::string hiddenText;
    std::vector<TriggeredEventRef> triggered;
};

static void EventWalkEffects(
    uintptr_t eff,
    uintptr_t scope,
    bool inHidden,
    const std::string& scopeHint,
    EffectInspection& out,
    int depth
) {
    if (!eff || !scope || depth > 14) return;
    DWORD vtRva = 0;
    if (!EventEffectGetVtableRva(eff, vtRva)) return;

    if (vtRva == g_evTree.vtHidden) {
        if (!inHidden) {
            std::string block;
            EventRenderForceVisible(eff, scope, block, 0);
            block = EventTrimStr(block);
            if (!block.empty()) {
                if (!scopeHint.empty()) {
                    EventAppendLine(out.hiddenText, "[" + scopeHint + "] " + block);
                } else {
                    EventAppendLine(out.hiddenText, block);
                }
            }
        }
        inHidden = true;
    }

    if (EventIsFireEventVt(vtRva) && out.triggered.size() < 12u) {
        uintptr_t evObj = 0;
        int delayH = 0;
        if (EventResolveTargetPod(eff, scope, &evObj, &delayH) && ResearchObject(evObj, g_events.event)) {
            bool dup = false;
            for (const auto& existing : out.triggered) {
                if (existing.eventPtr == evObj && existing.fromHidden == inHidden && existing.delayHours == delayH) {
                    dup = true;
                    break;
                }
            }
            if (!dup) {
                TriggeredEventRef ref;
                ref.eventPtr = evObj;
                ref.triggerKind = EventFireKindName(vtRva);
                ref.scopeHint = scopeHint;
                ref.delayHours = delayH;
                ref.fromHidden = inHidden;
                out.triggered.push_back(std::move(ref));
            }
        }
    }

    std::string childScopeHint = scopeHint;
    uintptr_t data = 0;
    int32_t count = 0;
    uint32_t cap = 0;
    bool hasChildren =
        Ptr((void*)(eff + 0x8u), data) && Read((void*)(eff + 0x10u), &cap, 4) &&
        Read((void*)(eff + 0x14u), &count, 4) && count > 0 && count <= 512 && cap >= (uint32_t)count && data;
    if (hasChildren && vtRva != g_evTree.vtHidden && vtRva != g_evTree.vtIf && vtRva != g_evTree.vtRandList) {
        NativeString ns = {};
        std::string hdr;
        if (EventEffectCallOwnTooltipPod(eff, scope, &ns) && NativeTextConsume(ns, hdr)) {
            hdr = EventTrimStr(hdr);
            if (!hdr.empty() && hdr.size() <= 160u) {
                size_t nl = hdr.find('\n');
                if (nl != std::string::npos) hdr.resize(nl);
                hdr = EventTrimStr(hdr);
                if (!hdr.empty()) childScopeHint = hdr;
            }
        }
    }

    if (hasChildren) {
        for (int32_t i = 0; i < count; ++i) {
            uintptr_t child = 0;
            if (Ptr((void*)(data + (size_t)i * 8u), child) && child) {
                EventWalkEffects(child, scope, inHidden, childScopeHint, out, depth + 1);
            }
        }
    }
    if (vtRva == g_evTree.vtIf) {
        uintptr_t elseEff = 0;
        if (Ptr((void*)(eff + 0xb0u), elseEff) && elseEff) {
            EventWalkEffects(elseEff, scope, inHidden, scopeHint, out, depth + 1);
        }
    }
    if (vtRva == g_evTree.vtRandList) {
        uintptr_t rData = 0;
        int32_t rCnt = 0;
        uint32_t rCap = 0;
        if (Ptr((void*)(eff + 0x58u), rData) && Read((void*)(eff + 0x60u), &rCap, 4) &&
            Read((void*)(eff + 0x64u), &rCnt, 4) && rCnt > 0 && rCnt <= 128 && rCap >= (uint32_t)rCnt && rData) {
            for (int32_t i = 0; i < rCnt; ++i) {
                uintptr_t entry = 0;
                if (Ptr((void*)(rData + (size_t)i * 8u), entry) && entry) {
                    EventWalkEffects(entry + 0xf0u, scope, inHidden, scopeHint, out, depth + 1);
                }
            }
        }
    }
}

static EffectInspection EventInspectEffectRoot(uintptr_t effRoot, uintptr_t scope, bool captureVisible) {
    EffectInspection info;
    if (!effRoot || !scope || !EventEffectTreeReady()) return info;
    if (captureVisible) {
        NativeString ns = {};
        std::string vis;
        if (EventEffectCallBaseTooltipPod(effRoot, scope, 0, &ns) && NativeTextConsume(ns, vis)) {
            info.visibleText = EventTrimStr(vis);
        }
    }
    EventWalkEffects(effRoot, scope, false, "", info, 0);
    return info;
}

static void EventEmitTriggeredListJson(
    FILE* file,
    const std::vector<TriggeredEventRef>& refs,
    uintptr_t scope,
    std::set<uintptr_t>& visitedEvents,
    int eventDepth
);

static void EventEmitTriggeredNodeJson(
    FILE* file,
    const TriggeredEventRef& ref,
    uintptr_t scope,
    std::set<uintptr_t>& visitedEvents,
    int eventDepth
) {
    std::string key, title, desc;
    EventReadKeyString(ref.eventPtr, key);
    bool isNews = EventReadFlagByte(ref.eventPtr, 0x424u);
    bool isHiddenEv = EventReadFlagByte(ref.eventPtr, 0x423u);
    EventTextSafe(A1194(0x120cce0), ref.eventPtr, scope, title);
    EventTextSafe(A1194(0x120ca00), ref.eventPtr, scope, desc);

    fprintf(file, "{\"event_key\":");
    ResearchJsonString(file, key);
    fprintf(file, ",\"trigger_kind\":");
    ResearchJsonString(file, ref.triggerKind);
    fprintf(file, ",\"is_news\":%s,\"is_hidden_event\":%s,\"from_hidden_effect\":%s,\"delay_hours\":%d",
            isNews ? "true" : "false", isHiddenEv ? "true" : "false", ref.fromHidden ? "true" : "false", ref.delayHours);
    if (!ref.scopeHint.empty()) {
        fprintf(file, ",\"scope_hint\":");
        ResearchJsonString(file, ref.scopeHint);
    }
    fprintf(file, ",\"title\":");
    ResearchJsonString(file, title);
    fprintf(file, ",\"description\":");
    ResearchJsonString(file, desc);

    if (eventDepth >= 3 || visitedEvents.count(ref.eventPtr)) {
        fprintf(file, ",\"truncated_recursion\":true}");
        return;
    }
    visitedEvents.insert(ref.eventPtr);

    EffectInspection imm = EventInspectEffectRoot(ref.eventPtr + 0x238u, scope, true);
    if (!imm.visibleText.empty()) {
        fprintf(file, ",\"immediate_effects_text\":");
        ResearchJsonString(file, imm.visibleText);
    }
    if (!imm.hiddenText.empty()) {
        fprintf(file, ",\"immediate_hidden_effects_text\":");
        ResearchJsonString(file, imm.hiddenText);
    }
    if (!imm.triggered.empty()) {
        fprintf(file, ",\"immediate_triggered_events\":");
        EventEmitTriggeredListJson(file, imm.triggered, scope, visitedEvents, eventDepth + 1);
    }

    EffectInspection aft = EventInspectEffectRoot(ref.eventPtr + 0x310u, scope, true);
    if (!aft.visibleText.empty()) {
        fprintf(file, ",\"after_effects_text\":");
        ResearchJsonString(file, aft.visibleText);
    }
    if (!aft.hiddenText.empty()) {
        fprintf(file, ",\"after_hidden_effects_text\":");
        ResearchJsonString(file, aft.hiddenText);
    }
    if (!aft.triggered.empty()) {
        fprintf(file, ",\"after_triggered_events\":");
        EventEmitTriggeredListJson(file, aft.triggered, scope, visitedEvents, eventDepth + 1);
    }

    uintptr_t optsPtr = 0;
    unsigned optsCnt = 0;
    if (Ptr((void*)(ref.eventPtr + 0x368u), optsPtr) && Read((void*)(ref.eventPtr + 0x374u), &optsCnt, 4) &&
        optsCnt > 0 && optsCnt <= 32u && optsPtr) {
        fprintf(file, ",\"options\":[");
        unsigned emitted = 0;
        for (unsigned i = 0; i < optsCnt; ++i) {
            uintptr_t opt = 0;
            if (!Ptr((void*)(optsPtr + (size_t)i * 8u), opt) || !ResearchObject(opt, g_events.option)) continue;
            std::string oText, oEff;
            EventTextSafe(A1194(0x15d4ef0), opt, scope, oText);
            EventTextSafe(A1194(0x15d4e70), opt, scope, oEff);
            EffectInspection oTree = EventInspectEffectRoot(opt + 0x120u, scope, false);
            fprintf(file, "%s{\"index\":%u,\"text\":", emitted ? "," : "", i);
            ++emitted;
            ResearchJsonString(file, oText);
            fprintf(file, ",\"effects_text\":");
            ResearchJsonString(file, oEff);
            if (!oTree.hiddenText.empty()) {
                fprintf(file, ",\"hidden_effects_text\":");
                ResearchJsonString(file, oTree.hiddenText);
            }
            if (!oTree.triggered.empty()) {
                fprintf(file, ",\"triggered_events\":");
                EventEmitTriggeredListJson(file, oTree.triggered, scope, visitedEvents, eventDepth + 1);
            }
            fprintf(file, "}");
        }
        fprintf(file, "]");
    }

    visitedEvents.erase(ref.eventPtr);
    fprintf(file, "}");
}

static void EventEmitTriggeredListJson(
    FILE* file,
    const std::vector<TriggeredEventRef>& refs,
    uintptr_t scope,
    std::set<uintptr_t>& visitedEvents,
    int eventDepth
) {
    fprintf(file, "[");
    for (size_t i = 0; i < refs.size(); ++i) {
        if (i) fputc(',', file);
        EventEmitTriggeredNodeJson(file, refs[i], scope, visitedEvents, eventDepth);
    }
    fprintf(file, "]");
}

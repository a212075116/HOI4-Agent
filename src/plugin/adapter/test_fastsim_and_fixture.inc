// Isolated test-only pure-logic fast-sim tick pump and console fixture runner.
// Strictly gated to HOI4 1.20.1.0 private isolated hosts under \test\reports\
// with explicit opt-in environment variables; NEVER active in normal gameplay
// or real user HOI4 installations.

extern "C" int GameDate_GetRaw(void);

static int g_testIsolatedHostCached = 0; // 0=uninit, 1=isolated, -1=not isolated
static int g_testFastSimCached = 0;      // 0=uninit, 1=enabled, -1=disabled
static int g_testNoRenderCached = 0;     // 0=uninit, 1=enabled, -1=disabled
static int g_testFixtureConsoleCached = 0; // 0=uninit, 1=enabled, -1=disabled
static bool g_testNoRenderApplied = false;

static bool TestIsIsolatedHostExe() {
    if (g_testIsolatedHostCached != 0) return g_testIsolatedHostCached == 1;
    if (!AgentVersion120x(g_sha.c_str())) {
        g_testIsolatedHostCached = -1;
        return false;
    }
    char exe[4096] = {};
    DWORD len = GetModuleFileNameA(NULL, exe, (DWORD)sizeof(exe));
    if (!len || len >= sizeof(exe)) {
        g_testIsolatedHostCached = -1;
        return false;
    }
    for (DWORD i = 0; i < len; ++i) {
        if (exe[i] == '/') exe[i] = '\\';
        else if (exe[i] >= 'A' && exe[i] <= 'Z') exe[i] = (char)(exe[i] - 'A' + 'a');
    }
    bool isolated = (strstr(exe, "\\test\\reports\\") != nullptr);
    g_testIsolatedHostCached = isolated ? 1 : -1;
    return isolated;
}

static bool TestEnvFlagEnabled(const char* name) {
    char buf[8] = {};
    DWORD n = GetEnvironmentVariableA(name, buf, (DWORD)sizeof(buf));
    return n == 1 && buf[0] == '1';
}

static bool TestFastSimEnabled() {
    if (g_testFastSimCached == 0) {
        g_testFastSimCached = (TestIsIsolatedHostExe() && TestEnvFlagEnabled("HOI4_AGENT_TEST_FASTSIM")) ? 1 : -1;
    }
    return g_testFastSimCached == 1;
}

static bool TestNoRenderEnabled() {
    if (g_testNoRenderCached == 0) {
        bool on = TestIsIsolatedHostExe() &&
            (TestEnvFlagEnabled("HOI4_AGENT_TEST_NORENDER") || TestEnvFlagEnabled("HOI4_AGENT_TEST_FASTSIM"));
        g_testNoRenderCached = on ? 1 : -1;
    }
    return g_testNoRenderCached == 1;
}

static bool TestFixtureConsoleEnabled() {
    if (g_testFixtureConsoleCached == 0) {
        g_testFixtureConsoleCached = (TestIsIsolatedHostExe() && TestEnvFlagEnabled("HOI4_AGENT_TEST_FIXTURE_CONSOLE")) ? 1 : -1;
    }
    return g_testFixtureConsoleCached == 1;
}

static void TestApplyNoRenderFlags() {
    if (g_testNoRenderApplied || !TestNoRenderEnabled()) return;
    if (Writable(A1201(kRva1201_GlobalNoRender)) && Writable(A1201(kRva1201_GlobalNoGui)) && Writable(A1201(kRva1201_GlobalDebugSmooth))) {
        *(unsigned char*)(g_base + A1201(kRva1201_GlobalNoRender)) = 1;
        *(unsigned char*)(g_base + A1201(kRva1201_GlobalNoGui)) = 1;
        *(unsigned char*)(g_base + A1201(kRva1201_GlobalDebugSmooth)) = 0;
        g_testNoRenderApplied = true;
    }
}

static int TestEventsPendingFast(uintptr_t state, unsigned countryId) {
    uintptr_t data = 0;
    unsigned cap = 0, count = 0;
    if (!Ptr((void*)(state + 0x560), data) || !Read((void*)(state + 0x568), &cap, 4) ||
        !Read((void*)(state + 0x56c), &count, 4) || count > 1024 || cap < count || (count && !data)) {
        return -1;
    }
    if (!count) return 0;
    for (unsigned i = 0; i < count; ++i) {
        uintptr_t at = data + (size_t)i * 0x38;
        uintptr_t scope = 0;
        unsigned evCountry = 0;
        if (Ptr((void*)(at + 0x10), scope) && scope && Read((void*)(scope + 8), &evCountry, 4) && evCountry == countryId) {
            return 1;
        }
    }
    return 0;
}

static int TestPeacePendingFast(uintptr_t state) {
    unsigned pCount = 0;
    if (!Read((void*)(state + 0x4f4), &pCount, 4)) return -1;
    if (!pCount) return 0;
    return PeacePending();
}

static int TestFastSimBurst(
    unsigned maxHours,
    unsigned waitFlags,
    const NativeWaitWatch* watches,
    unsigned watchCount,
    unsigned maxBurstMs,
    unsigned* advancedOut,
    unsigned* stopReasonOut,
    unsigned long long* stopUnitOut,
    unsigned* lostProvOut,
    int* stopKindOut
) {
    if (advancedOut) *advancedOut = 0;
    if (stopReasonOut) *stopReasonOut = 0;
    if (stopUnitOut) *stopUnitOut = 0;
    if (lostProvOut) *lostProvOut = 0;
    if (stopKindOut) *stopKindOut = -1;
    if (!TestFastSimEnabled() || !maxHours || !Execute(A1201(kRva1201_FastSimQueueTick)) || !Execute(A1201(kRva1201_FastSimProcessCommands))) {
        return 0;
    }
    TestApplyNoRenderFlags();

    ResearchView own;
    FocusView fv;
    if (!ResearchCurrent(own)) return 0;
    bool hasFocus = FocusCurrent(fv);
    uintptr_t app = 0, appVtbl = 0, getSessionFn = 0;
    if (!Ptr(g_base + NativeAdapter_Symbol(NSY_APP), app) || !app ||
        !Ptr((void*)app, appVtbl) || !appVtbl ||
        !Ptr((void*)(appVtbl + 0x88), getSessionFn) || !getSessionFn) {
        return 0;
    }
    void* session = ((void* (__fastcall*)(void*))getSessionFn)((void*)app);
    if (!session) return 0;

    typedef void (__fastcall *QueueTickFn)(void*);
    typedef void (__fastcall *ProcessCmdsFn)(void*);
    QueueTickFn queueTick = (QueueTickFn)(g_base + A1201(kRva1201_FastSimQueueTick));
    ProcessCmdsFn processCmds = (ProcessCmdsFn)(g_base + A1201(kRva1201_FastSimProcessCommands));

    ULONGLONG t0 = GetTickCount64();
    unsigned advanced = 0;
    int stopKind = 0;
    unsigned stopReason = 0;
    unsigned long long stopUnit = 0;
    unsigned lostProv = 0;
    bool checkHeavyWatch = (watchCount > 0) || ((waitFlags & 8u) != 0);

    while (advanced < maxHours) {
        int rawBefore = GameDate_GetRaw();
        if (rawBefore < 0) { stopKind = -1; break; }
        queueTick((void*)own.state);
        processCmds(session);
        int rawAfter = GameDate_GetRaw();
        if (rawAfter != rawBefore + 1) {
            stopKind = -1;
            break;
        }
        ++advanced;

        int evPend = TestEventsPendingFast(own.state, own.country);
        if (evPend < 0) { stopKind = -1; break; }
        if (evPend > 0) { stopKind = 3; break; }

        int peacePend = TestPeacePendingFast(own.state);
        if (peacePend < 0) { stopKind = -1; break; }
        if (peacePend > 0) { stopKind = 4; break; }

        unsigned mask = 0;
        if (waitFlags & 1u) {
            unsigned slotCount = 0;
            uintptr_t slotsPtr = 0;
            if (Read((void*)(own.status + 0xac), &slotCount, 4) && slotCount <= 16 &&
                Ptr((void*)(own.status + 0xa0), slotsPtr) && slotsPtr) {
                for (unsigned si = 0; si < slotCount; ++si) {
                    uintptr_t slotObj = 0, activeTech = 0;
                    if (Ptr((void*)(slotsPtr + si * 8), slotObj) && slotObj &&
                        Ptr((void*)(slotObj + 0x18), activeTech) && !activeTech) {
                        mask |= 1u;
                        break;
                    }
                }
            }
        }
        if ((waitFlags & 2u) && hasFocus && fv.progress) {
            uintptr_t curFocus = 0;
            if (Ptr((void*)(fv.progress + 0x10), curFocus) && !curFocus) {
                mask |= 2u;
            }
        }
        if ((waitFlags & 4u) && (rawAfter % 24 == 0 || advanced >= maxHours)) {
            int popPend = PopupsPending();
            if (popPend < 0) { stopKind = -1; break; }
            if (popPend > 0) { stopKind = 3; break; }
        }
        if (checkHeavyWatch) {
            unsigned long long u = 0;
            int wRes = WaitCheck(waitFlags & 8u, watches, watchCount, &u);
            if (wRes < 0) { stopKind = -1; break; }
            if (wRes > 0) {
                mask |= (unsigned)wRes;
                stopUnit = u;
                if (wRes & 8) lostProv = WaitLostProvince();
            }
        }
        if (mask) {
            stopReason = mask;
            stopKind = 2;
            break;
        }
        if (advanced >= maxHours) {
            stopKind = 1;
            break;
        }
        if (maxBurstMs && (GetTickCount64() - t0) >= maxBurstMs) {
            stopKind = 0;
            break;
        }
    }

    if (advancedOut) *advancedOut = advanced;
    if (stopReasonOut) *stopReasonOut = stopReason;
    if (stopUnitOut) *stopUnitOut = stopUnit;
    if (lostProvOut) *lostProvOut = lostProv;
    if (stopKindOut) *stopKindOut = stopKind;
    return 1;
}

static void TestFreeCmdString(CmdString* s) {
    if (!s) return;
    if (s->cap > CMD_SSO_MAX && s->u.ptr) {
        ((void (__cdecl*)(void*))(g_base + A1201(kRva1201_OperatorDelete)))(s->u.ptr);
    }
    memset(s, 0, sizeof(*s));
    s->cap = CMD_SSO_MAX;
}

static bool TestInitCmdString(CmdString* dst, const char* text) {
    if (!dst || !text) return false;
    memset(dst, 0, sizeof(*dst));
    size_t len = strlen(text);
    if (len <= CMD_SSO_MAX) {
        memcpy(dst->u.buf, text, len);
        dst->u.buf[len] = 0;
        dst->size = len;
        dst->cap = CMD_SSO_MAX;
        return true;
    }
    size_t allocSz = len + 1;
    char* heap = (char*)((void* (__cdecl*)(size_t))(g_base + A1201(kRva1201_OperatorNew)))(allocSz);
    if (!heap) return false;
    memcpy(heap, text, len);
    heap[len] = 0;
    dst->u.ptr = heap;
    dst->size = len;
    dst->cap = len;
    return true;
}

static bool TestFixtureRunConsole(
    const char* cmdName,
    const char* const* argv,
    int argc,
    int* okOut,
    char* msgOut,
    size_t msgCap
) {
    if (okOut) *okOut = 0;
    if (msgOut && msgCap) msgOut[0] = 0;
    if (!TestFixtureConsoleEnabled() || !cmdName || !cmdName[0] || argc < 0 || argc > CMD_MAX_ARGS) {
        return false;
    }
    if (!NativeAdapter_GroupReady(NG_CONSOLE)) return false;
    uintptr_t manager = 0;
    CmdTable table = {};
    if (!Ptr(g_base + NativeAdapter_Symbol(NSY_CMD_MANAGER), manager) || !manager ||
        !Read((void*)manager, &table, sizeof(table)) || table.count < 1 || table.count > 10000 || table.capacity < table.count || !table.data) {
        return false;
    }
    void* handler = nullptr;
    size_t wantLen = strlen(cmdName);
    for (int i = 0; i < table.count; ++i) {
        CmdEntry entry = {};
        if (!Read(table.data + i, &entry, sizeof(entry))) continue;
        if (entry.name.size != wantLen || entry.name.cap < entry.name.size || entry.name.size > 128) continue;
        char nameBuf[132] = {};
        const void* namePtr = entry.name.cap <= CMD_SSO_MAX ? (const void*)entry.name.u.buf : (const void*)entry.name.u.ptr;
        if (!namePtr || !Read(namePtr, nameBuf, entry.name.size)) continue;
        nameBuf[entry.name.size] = 0;
        if (_stricmp(nameBuf, cmdName) == 0 && entry.handler) {
            handler = entry.handler;
            break;
        }
    }
    if (!handler) {
        if (msgOut && msgCap) _snprintf_s(msgOut, msgCap, _TRUNCATE, "COMMAND_NOT_FOUND:%s", cmdName);
        return false;
    }

    CmdString argBuf[CMD_MAX_ARGS] = {};
    for (int i = 0; i < argc; ++i) {
        if (!TestInitCmdString(&argBuf[i], argv[i] ? argv[i] : "")) {
            for (int j = 0; j < i; ++j) TestFreeCmdString(&argBuf[j]);
            return false;
        }
    }
    CmdArgs args = {};
    args.data = argc > 0 ? argBuf : nullptr;
    args.capacity = argc;
    args.count = argc;

    CmdResult res = {};
    res.message.cap = CMD_SSO_MAX;
    bool invoked = false;
    __try {
        ((CmdHandlerFn)handler)(&res, &args);
        invoked = true;
    } __except(EXCEPTION_EXECUTE_HANDLER) {
        invoked = false;
    }

    if (invoked) {
        if (okOut) *okOut = res.ok ? 1 : 0;
        if (msgOut && msgCap && res.message.size > 0 && res.message.size <= 4096 && res.message.cap >= res.message.size) {
            const void* mp = res.message.cap <= CMD_SSO_MAX ? (const void*)res.message.u.buf : (const void*)res.message.u.ptr;
            size_t copyLen = res.message.size < (msgCap - 1) ? res.message.size : (msgCap - 1);
            if (mp && Read(mp, msgOut, copyLen)) msgOut[copyLen] = 0;
        }
        TestFreeCmdString(&res.message);
    }
    for (int i = 0; i < argc; ++i) TestFreeCmdString(&argBuf[i]);
    return invoked;
}

// 1.20.2.0 only. Use the same custom-name command as the division name edit box.
// The byte limit belongs to the bridge protocol, not to the game.
static constexpr size_t kDivisionNameLimit = 96;
static constexpr DWORD kDivisionNameCommand = 0x2a3a428;
static constexpr DWORD kDivisionNameCtor = 0x14001d0;
static constexpr DWORD kDivisionNameCheck = 0x140a190;
static constexpr DWORD kDivisionNameExecute = 0x14061c0;
static constexpr DWORD kDivisionNameGetter = 0xce3260;
static uint64_t g_renameDivisionId = 0;
static std::string g_renameDivisionExpected;

bool DivisionNameValid(const std::string& name) {
    if (name.empty() || name.size() > kDivisionNameLimit) return false;
    wchar_t chars[kDivisionNameLimit];
    int count = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, name.data(),
                                    (int)name.size(), chars, (int)kDivisionNameLimit);
    if (!count) return false;
    for (int i = 0; i < count; ++i) {
        const unsigned c = chars[i];
        if (c < 0x20 || (c >= 0x7f && c <= 0x9f) || c == 0xa7 ||
            c == 0x2028 || c == 0x2029) return false;
        if ((i == 0 || i == count - 1) &&
            (c == 0x20 || c == 0xa0 || c == 0x1680 || (c >= 0x2000 && c <= 0x200a) ||
             c == 0x202f || c == 0x205f || c == 0x3000)) return false;
    }
    return true;
}

static bool DivisionNameSlot(DWORD table, unsigned slot, DWORD fn) {
    uintptr_t loaded = 0;
    return ResearchFileSlot(table, slot) == fn &&
           Ptr(g_base + table + slot * 8, loaded) && loaded == (uintptr_t)(g_base + fn);
}

static bool DivisionNameReadReady() {
    DWORD army = 0;
    return AgentVersion1202(g_sha.c_str()) && ResearchType(army, ".?AVCArmy@@") &&
           army == 0x29e33c8 && army == A1194(0x29d6d98) &&
           DivisionNameSlot(army, 13, kDivisionNameGetter) && TimeCode(kDivisionNameGetter, 12);
}

bool DivisionRenameReady() {
    DWORD table = 0;
    return DivisionNameReadReady() && ResearchBindings() &&
           ResearchType(table, ".?AVCSetDivisionNameCommand@@") && table == kDivisionNameCommand &&
           DivisionNameSlot(table, 0, 0x1400de0) && ArmyOrgCode(0x1400de0) &&
           DivisionNameSlot(table, 9, kDivisionNameCheck) && ArmyOrgCode(kDivisionNameCheck) &&
           DivisionNameSlot(table, 10, kDivisionNameExecute) && ArmyOrgCode(kDivisionNameExecute) &&
           A1194(0x25a01dc) == 0x25aa5ec && ArmyOrgCode(A1194(0x25a01dc)) &&
           ResearchCall(0x17560b0, 0x46) == A1194(0x25a01dc) &&
           ResearchCall(0x17560b0, 0x5e) == kDivisionNameCtor &&
           ResearchCall(0x17560b0, 0x6f) == g_research.queue &&
           ArmyOrgCode(kDivisionNameCtor) &&
           ResearchCall(kDivisionNameCtor, 0x45) == 0x712820 && ArmyOrgCode(0x712820) &&
           ResearchCall(kDivisionNameCtor, 0x51) == 0x11f9c0 && ArmyOrgCode(0x11f9c0) &&
           ResearchCall(kDivisionNameExecute, 0x3e) == 0xcefb30 && ArmyOrgCode(0xcefb30) &&
           ArmyOrgCode(0xa16ba0) && ArmyOrgCode(0xa0faa0);
}

// Slot 13 returns a borrowed reference to the rendered division name. Read its
// backing field through the guarded reader, including the trailing terminator.
bool DivisionNameFromView(const MilitaryView& view, uint64_t id, std::string& name) {
    name.clear();
    if (!id || !view.own.country || !DivisionNameReadReady()) return false;
    const uintptr_t unit = MilitaryUnitAddress(view, id);
    uintptr_t names = 0;
    unsigned owner = 0, controller = 0;
    NativeString s = {};
    if (!ResearchObject(unit, A1194(0x29d6d98)) ||
        !Read((void*)(unit + 0x1d8), &owner, 4) || owner != view.own.country ||
        !Read((void*)(unit + 0x1e0), &controller, 4) || controller != view.own.country ||
        !Ptr((void*)(unit + 0x340), names) || !names || names > UINTPTR_MAX - 0x80 ||
        !Read((void*)(names + 0x60), &s, sizeof(s)) || !s.size || s.size > 4096 ||
        s.cap < s.size || s.cap > 1048576) return false;
    std::string text(s.size + 1, '\0');
    if (!Read(NativeString_Data(&s), text.data(), text.size()) ||
        text.find('\0') != s.size || !MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS,
                                                         text.data(), (int)s.size, nullptr, 0)) return false;
    text.resize(s.size);
    name.swap(text);
    return true;
}

bool DivisionCurrentName(uint64_t id, std::string& name) {
    name.clear();
    MilitaryView view;
    return id && AgentVersion1202(g_sha.c_str()) && MilitaryRead(view) &&
           DivisionNameFromView(view, id, name);
}

int DivisionRenameSubmit(uint64_t id, const std::string& name) {
    g_renameDivisionId = 0;
    MilitaryView view;
    uintptr_t unit = 0;
    std::string old;
    if (!id || !DivisionNameValid(name) || !DivisionRenameReady() ||
        !NativeAdapter_TimeCanControl() || !MilitaryRead(view) ||
        !MilitaryExtraFindOwnUnit(view, id, unit) ||
        !DivisionNameFromView(view, id, old) || old == name) return 0;

    // The original constructor copies this borrowed input into game-owned
    // storage. The request never hands a plugin allocation to the game to free.
    NativeString input = {};
    input.size = name.size();
    if (input.size <= NATIVE_STRING_SSO_MAX) {
        input.cap = NATIVE_STRING_SSO_MAX;
        memcpy(input.u.buf, name.c_str(), input.size + 1);
    } else {
        input.cap = input.size;
        input.u.ptr = const_cast<char*>(name.c_str());
    }
    g_renameDivisionExpected = name;
    void* mem = ArmyOrgAlloc(0x58);
    if (!mem) return 0;
    using Ctor = void* (__fastcall*)(void*, void*, const NativeString*);
    void* command = ((Ctor)(g_base + kDivisionNameCtor))(mem, (void*)unit, &input);
    if (command != mem || !ResearchObject((uintptr_t)command, kDivisionNameCommand)) return 0;
    uint64_t stored = 0;
    unsigned index = 0;
    unsigned short flags = 0;
    NativeString copied = {};
    char bytes[kDivisionNameLimit + 1] = {};
    if (!Read((BYTE*)command + 0x28, &stored, 8) || stored != id ||
        !Read((BYTE*)command + 0x50, &index, 4) || index != 0xffffffffu ||
        !Read((BYTE*)command + 0x54, &flags, 2) || flags != 1 ||
        !Read((BYTE*)command + 0x30, &copied, sizeof(copied)) ||
        copied.size != name.size() || copied.cap < copied.size ||
        !Read(NativeString_Data(&copied), bytes, copied.size + 1) ||
        memcmp(bytes, name.c_str(), copied.size + 1) != 0) {
        ConstructionRelease(command);
        return 0;
    }
    if (!ExerciseSubmit(command, kDivisionNameCommand, kDivisionNameCheck)) return 0;
    g_renameDivisionId = id;
    return 1;
}

int DivisionRenameCheck(uint64_t id) {
    std::string actual;
    if (!id || id != g_renameDivisionId || !DivisionCurrentName(id, actual)) return -1;
    return actual == g_renameDivisionExpected ? 1 : 0;
}

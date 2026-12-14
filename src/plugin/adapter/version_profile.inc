// Runtime data-driven version profile loader (bindings/<sha256>.vprofile).
// Enables zero-recompile adaptation for minor HOI4 1.20.x patches while
// remaining strictly SHA-256 locked and byte-witness fail-closed.

#define AGENT_VERSION_PROFILE_ENABLED 1

struct DynamicRvaEntry {
    unsigned r1201;
    unsigned target;
};

struct DynamicWitness {
    unsigned rva;
    unsigned char len;
    unsigned char bytes[32];
};

struct DynamicVersionProfile {
    bool active = false;
    std::string sha;
    std::string versionLabel;
    std::string family;
    std::string reason = "PROFILE_OPTIONAL_ABSENT";
    unsigned pauseSlot = 0;
    unsigned toggleSlot = 0;
    unsigned hourTick = 0;
    unsigned hourGate = 0;
    unsigned hourAlarm = 0;
    unsigned loadTarget = 0;
    unsigned eqStatShift = 0;
    unsigned eqStatCount = 78;
    unsigned combatCtxCall1 = 0xbd1u;
    unsigned combatCtxCall2 = 0xbeau;
    std::vector<DynamicRvaEntry> rvaMap;
    std::vector<DynamicWitness> eventWitnesses;
    std::vector<DynamicWitness> uiWitnesses;
    std::map<int, std::string> extraStatNames;
};

static DynamicVersionProfile g_profile;

static bool ProfileActiveFor(const char* sha) {
    return g_profile.active && sha && g_profile.sha == sha;
}

static unsigned ProfileLookupRva1201(unsigned r1201) {
    size_t lo = 0, hi = g_profile.rvaMap.size();
    while (lo < hi) {
        size_t mid = lo + (hi - lo) / 2u;
        unsigned k = g_profile.rvaMap[mid].r1201;
        if (k < r1201) lo = mid + 1u;
        else if (k > r1201) hi = mid;
        else return g_profile.rvaMap[mid].target;
    }
    return 0u;
}

static bool ProfileParseU32(const std::string& text, unsigned limit, unsigned& out) {
    if (text.empty() || text[0] == '-' || text[0] == '+') return false;
    char* end = nullptr;
    errno = 0;
    unsigned long val = strtoul(text.c_str(), &end, 0);
    if (errno || !end || *end || val > limit) return false;
    out = (unsigned)val;
    return true;
}

static int ProfileHexNibble(char c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return 10 + (c - 'a');
    if (c >= 'A' && c <= 'F') return 10 + (c - 'A');
    return -1;
}

static bool ProfileParseWitness(const std::string& text, bool mustExec, unsigned exactLen, DynamicWitness& out) {
    memset(&out, 0, sizeof(out));
    size_t colon = text.find(':');
    if (colon == std::string::npos || colon == 0) return false;
    unsigned rva = 0;
    if (!ProfileParseU32(text.substr(0, colon), g_imageSize, rva) || !rva) return false;
    std::string hex = text.substr(colon + 1);
    if (hex.empty() || (hex.size() & 1u) != 0) return false;
    size_t n = hex.size() / 2u;
    if (n > sizeof(out.bytes) || (exactLen && n != exactLen)) return false;
    for (size_t i = 0; i < n; ++i) {
        int hi = ProfileHexNibble(hex[i * 2u]);
        int lo = ProfileHexNibble(hex[i * 2u + 1u]);
        if (hi < 0 || lo < 0) return false;
        out.bytes[i] = (unsigned char)((hi << 4) | lo);
    }
    if (mustExec && !Execute(rva)) return false;
    const BYTE* disk = FileAt(rva, n);
    if (!disk || memcmp(disk, out.bytes, n) != 0) return false;
    out.rva = rva;
    out.len = (unsigned char)n;
    return true;
}

static void InitializeVersionProfile() {
    g_profile = DynamicVersionProfile{};
    std::vector<BYTE> bytes;
    std::wstring shaW(g_sha.begin(), g_sha.end());
    std::wstring path = g_root + L"\\hoi4mcpagent\\bindings\\" + shaW + L".vprofile";
    if (!ReadFileBytes(path, bytes, 262144u)) {
        g_profile.reason = "PROFILE_OPTIONAL_ABSENT";
        return;
    }
    if (bytes.empty() || std::any_of(bytes.begin(), bytes.end(), [](BYTE c) { return c == 0 || c > 127; })) {
        g_profile.reason = "PROFILE_ENCODING_INVALID";
        return;
    }
    std::map<std::string, std::string> fields;
    size_t start = 0;
    while (start < bytes.size()) {
        size_t end = start;
        while (end < bytes.size() && bytes[end] != '\n') ++end;
        std::string line = Trim(std::string((const char*)bytes.data() + start, end - start));
        start = end + 1;
        if (line.empty() || line[0] == '#') continue;
        size_t eq = line.find('=');
        if (eq == std::string::npos) {
            g_profile.reason = "PROFILE_SYNTAX_ERROR";
            return;
        }
        std::string k = Trim(line.substr(0, eq));
        std::string v = Trim(line.substr(eq + 1));
        if (k.empty() || !fields.emplace(k, v).second) {
            g_profile.reason = "PROFILE_DUPLICATE_KEY";
            return;
        }
    }
    if (fields["schema"] != "1" || fields["contract"] != "version_profile_v1" ||
        fields["image_sha256"] != g_sha || fields["family"] != "120x" ||
        fields["version_label"].empty() || fields["version_label"].size() > 32) {
        g_profile.reason = "PROFILE_IDENTITY_OR_SCHEMA";
        return;
    }
    DynamicVersionProfile p;
    p.sha = g_sha;
    p.versionLabel = fields["version_label"];
    p.family = fields["family"];
    if (!ProfileParseU32(fields["pause_slot"], 256u, p.pauseSlot) || !p.pauseSlot ||
        !ProfileParseU32(fields["toggle_slot"], 256u, p.toggleSlot) || !p.toggleSlot ||
        !ProfileParseU32(fields["hour_tick"], g_imageSize, p.hourTick) || !Execute(p.hourTick) ||
        !ProfileParseU32(fields["hour_gate"], g_imageSize, p.hourGate) || !Execute(p.hourGate) ||
        !ProfileParseU32(fields["hour_alarm"], g_imageSize, p.hourAlarm) || !Execute(p.hourAlarm) ||
        !ProfileParseU32(fields["load_target"], g_imageSize, p.loadTarget) || !Execute(p.loadTarget) ||
        !ProfileParseU32(fields["eq_stat_shift"], 64u, p.eqStatShift) || (p.eqStatShift & 7u) != 0 ||
        !ProfileParseU32(fields["eq_stat_count"], 96u, p.eqStatCount) || p.eqStatCount < 78u ||
        !ProfileParseU32(fields["combat_ctx_call1"], 0x4000u, p.combatCtxCall1) || !p.combatCtxCall1 ||
        !ProfileParseU32(fields["combat_ctx_call2"], 0x4000u, p.combatCtxCall2) || !p.combatCtxCall2) {
        g_profile.reason = "PROFILE_SCALAR_INVALID";
        return;
    }
    std::map<unsigned, unsigned> rvaParsed;
    std::map<unsigned, DynamicWitness> evParsed;
    std::map<unsigned, DynamicWitness> uiParsed;
    for (const auto& kv : fields) {
        const std::string& k = kv.first;
        const std::string& v = kv.second;
        if (k.compare(0, 4, "rva.") == 0) {
            unsigned src = 0, dst = 0;
            if (!ProfileParseU32(k.substr(4), 0x3fffffffu, src) || !src ||
                !ProfileParseU32(v, g_imageSize, dst) || !dst ||
                !rvaParsed.emplace(src, dst).second) {
                g_profile.reason = "PROFILE_RVA_INVALID";
                return;
            }
        } else if (k.compare(0, 14, "event_witness.") == 0) {
            unsigned idx = 0;
            DynamicWitness w{};
            if (!ProfileParseU32(k.substr(14), 63u, idx) ||
                !ProfileParseWitness(v, false, 32u, w) ||
                !evParsed.emplace(idx, w).second) {
                g_profile.reason = "PROFILE_EVENT_WITNESS_MISMATCH";
                return;
            }
        } else if (k.compare(0, 11, "ui_witness.") == 0) {
            unsigned idx = 0;
            DynamicWitness w{};
            if (!ProfileParseU32(k.substr(11), 63u, idx) ||
                !ProfileParseWitness(v, true, 0u, w) ||
                !uiParsed.emplace(idx, w).second) {
                g_profile.reason = "PROFILE_UI_WITNESS_MISMATCH";
                return;
            }
        } else if (k.compare(0, 13, "eq_stat_name.") == 0) {
            unsigned idx = 0;
            if (!ProfileParseU32(k.substr(13), 127u, idx) || v.empty() || v.size() > 64) {
                g_profile.reason = "PROFILE_STAT_NAME_INVALID";
                return;
            }
            p.extraStatNames[(int)idx] = v;
        }
    }
    if (rvaParsed.size() < 1000u || evParsed.size() != 7u || uiParsed.size() != 20u) {
        g_profile.reason = "PROFILE_INCOMPLETE_TABLES";
        return;
    }
    p.rvaMap.reserve(rvaParsed.size());
    for (const auto& kv : rvaParsed) p.rvaMap.push_back({ kv.first, kv.second });
    for (unsigned i = 0; i < 7u; ++i) {
        auto it = evParsed.find(i);
        if (it == evParsed.end()) { g_profile.reason = "PROFILE_EVENT_WITNESS_INDEX"; return; }
        p.eventWitnesses.push_back(it->second);
    }
    for (unsigned i = 0; i < 20u; ++i) {
        auto it = uiParsed.find(i);
        if (it == uiParsed.end()) { g_profile.reason = "PROFILE_UI_WITNESS_INDEX"; return; }
        p.uiWitnesses.push_back(it->second);
    }
    p.active = true;
    p.reason = "READY_DATA_DRIVEN_PROFILE:" + p.versionLabel;
    g_profile = std::move(p);
}

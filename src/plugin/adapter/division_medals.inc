// Experimental 1.20.2.0 land division commendations. Included only in the
// development build. All addresses below are tied to the exact approved image.
// Never modify history, politics or medals directly. Only the original
// CGiveMedalCommand may change game state, via the normal client queue.
namespace DivisionMedals {
constexpr DWORD Command = 0x2a20ab0, Ctor = 0x11d50d0, Check = 0x11f7410, ExecuteCommand = 0x11e6e60;
constexpr DWORD History = 0x2a48e08, HistoryEntry = 0x2a49128, Store = 0x2a48db8;
constexpr DWORD Medal = 0x2a48d68, Database = 0x29ced90, Available = 0x14ef3a0;
constexpr DWORD UnitCost = 0x14eb6b0, Modifier = 0x5a68b0;
constexpr DWORD DatabasePointer = 0x33ede90, AdditionalCost = 0x33f2c00;
constexpr long long Scale = 100000;
constexpr unsigned Limit = 4096;

bool Slot(unsigned index, DWORD expected) {
    uintptr_t live = 0;
    return ResearchFileSlot(Command, index) == expected && Ptr(g_base + Command + index * 8, live) &&
           live == (uintptr_t)(g_base + expected);
}
bool Ready() {
    if (!AgentVersion1202(g_sha.c_str()) || !ResearchBindings() || !PoliticsBindings()) return false;
    DWORD vt = 0;
    if (!ResearchType(vt, ".?AVCGiveMedalCommand@@") || vt != Command ||
        !ResearchType(vt, ".?AVCUnitHistory@@") || vt != History ||
        !ResearchType(vt, ".?AVCUnitHistoryEntry@@") || vt != HistoryEntry ||
        !ResearchType(vt, ".?AVCUnitMedalStore@@") || vt != Store ||
        !ResearchType(vt, ".?AVCUnitMedalDatabase@@") || vt != Database ||
        !ResearchType(vt, ".?AVCUnitMedal@@") || vt != Medal ||
        !Slot(0, 0xe27520) || !Slot(9, Check) || !Slot(10, ExecuteCommand) ||
        A1194(0x25a01dc) != 0x25aa5ec || A1201(kRva1201_ScopeInit) != 0x57d580 ||
        A1201(kRva1201_ScopeSetCountry) != 0x583010 || A1201(kRva1201_ScopeDtor) != 0x57dc90 ||
        A1201(kRva1201_ModifierGetFixed) != Modifier || !TimeCode(0x57d580, 0xc4) ||
        !TimeCode(0x14eab10, 12) || g_research.queue != 0x22ce150) return false;
    const DWORD code[] = {Ctor, Check, ExecuteCommand, Available, UnitCost, Modifier, 0x14eb790,
        0x712820, 0xe27520, 0x25aa5ec, 0x583010, 0x57dc90, 0x14eada0, 0x14eb0f0,
        0x14ef050, 0x337d30, 0xbfe4c0};
    for (DWORD fn : code) if (!ArmyOrgCode(fn)) return false;
    // Two independent originals: the UI selection and the command itself.
    return ResearchCall(0x1b66330, 0xd1) == Ctor && ResearchCall(0x1b66330, 0x1e8) == g_research.queue &&
           ResearchCall(0x1b6af20, 0x184) == Available && ResearchCall(Check, 0x258) == UnitCost &&
           ResearchCall(ExecuteCommand, 0xa2) == 0x14eada0 && ResearchCall(0x14eada0, 0x41) == 0x14eb0f0 &&
           ResearchCall(0x14eb0f0, 0x92) == 0x14ef050 && ResearchCall(0x14ef050, 0x22a) == 0x337d30 &&
           ResearchCall(0x14eb0f0, 0x149) == Modifier && ResearchCall(0x14eb0f0, 0x1b4) == 0xbfe4c0;
}

struct Rows {uintptr_t data=0; unsigned size=0;};
bool Items(uintptr_t address, Rows& rows) {
    unsigned capacity = 0;
    return Ptr((void*)address, rows.data) && Read((void*)(address+8), &capacity, 4) &&
           Read((void*)(address+12), &rows.size, 4) && rows.size <= capacity && rows.size <= Limit &&
           (!rows.size || (rows.data && rows.data <= UINTPTR_MAX - 8u * rows.size));
}
bool Item(const Rows& list, unsigned index, DWORD type, uintptr_t& ptr) {
    return index < list.size && Ptr((void*)(list.data + index * 8u), ptr) &&
           ptr && ptr <= UINTPTR_MAX - 0x1000 && ResearchObject(ptr, type);
}
struct Context {
    uint64_t unitId=0;
    uintptr_t unit=0, history=0, store=0, owner=0, world=0;
    unsigned country=0;
    long long pp=0;
    Rows entries, active, medals;
};
bool ReadContext(uint64_t id, Context& c) {
    MilitaryView v;
    PoliticsView politics;
    uintptr_t army=0, ship=0, db=0;
    unsigned kind=~0u, paused=0;
    if (!id || !Ready() || !NativeAdapter_TimeCanControl() ||
        !NativeAdapter_TimeRead(&paused) || !paused || !MilitaryRead(v) ||
        !MilitaryExtraFindOwnUnit(v, id, c.unit) || c.unit > UINTPTR_MAX - 0x1000 ||
        !PoliticsCurrent(politics) || politics.own.country != v.own.country ||
        politics.own.state != v.own.state || politics.own.owner != v.own.owner) return false;
    c.unitId = id;
    c.world = v.own.state;
    c.country = v.own.country;
    c.owner = v.own.owner;
    c.pp = politics.pp;
    c.history = c.unit + 0x638;
    return ResearchObject(c.history, History) &&
           Ptr((void*)(c.history+8),army) && army == c.unit && Ptr((void*)(c.history+16),ship) && !ship &&
           Read((void*)(c.history+0x18), &kind, 4) && kind == 0 &&
           Ptr((void*)(c.history+0x20), c.store) && c.store && c.store <= UINTPTR_MAX - 0x1000 &&
           ResearchObject(c.store, Store) && Items(c.history+0x28, c.entries) && Items(c.store+8,c.active) &&
           Ptr(g_base + DatabasePointer, db) && db && db <= UINTPTR_MAX - 0x1000 &&
           ResearchObject(db,Database) && Items(db+0x40,c.medals) && c.medals.size;
}

// Read game-owned definition/localization keys, never a free-form script.
bool Key(uintptr_t address, std::string& key) {
    if (!PoliticsText(address, key) || key.empty()) return false;
    for (unsigned char x : key) {
        if (!(x >= 'a' && x <= 'z') && !(x >= 'A' && x <= 'Z') && !(x >= '0' && x <= '9') &&
            x != '_' && x != '-' && x != '.') return false;
    }
    return true;
}
struct Entry {
    unsigned index=0;
    uintptr_t object=0;
    std::string key;
};
bool EntryAt(const Context& c, unsigned index, Entry& row, bool& eligible, uintptr_t& assigned) {
    unsigned char flag=0;
    row.index = index+1;
    if (!Item(c.entries,index,HistoryEntry,row.object) ||
        !Read((void*)(row.object+0x70), &flag, 1) || flag > 1 ||
        !Ptr((void*)(row.object+0x68), assigned)) return false;
    eligible = flag!=0 && !assigned;
    if (!Key(row.object+8, row.key)) row.key.clear();
    return true;
}

// Build the same owner-country scope as the land commendation list. Scope
// lifetime is confined to this call, even if a native eligibility probe fails.
bool Selectable(uintptr_t medal, unsigned country, bool& allowed) {
    __declspec(align(16)) unsigned char scope[512] = {};
    using ScopeFn = void (__fastcall*)(void*);
    using SetCountry = void (__fastcall*)(void*, const unsigned*, unsigned char);
    using Predicate = unsigned char (__fastcall*)(void*, void*, unsigned);
    __try {
        ((ScopeFn)(g_base + A1201(kRva1201_ScopeInit)))(scope);
        __try {
            ((SetCountry)(g_base + A1201(kRva1201_ScopeSetCountry)))(scope, &country, 1);
            allowed = ((Predicate)(g_base + Available))((void*)medal, scope, 0)!=0;
        } __finally {
            ((ScopeFn)(g_base + A1201(kRva1201_ScopeDtor)))(scope);
        }
        return true;
    } __except(EXCEPTION_EXECUTE_HANDLER) {return false;}
}

// The command's Check uses the current active count. Its payment path calls
// the store append helper before reading that count again. Reproduce integer
// truncation for both counts, validate the first against the game's UI getter,
// and require headroom for the second. Reject unbounded or scripted prices.
bool PriceAt(long long base, long long per, unsigned count, long long modifier, long long& result) {
    if (base <= 0 || base > 100000000 || per < 0 || per > 100000 ||
        modifier < -Scale || modifier > 1000000 || count > Limit) return false;
    const long long factor = Scale + per * count;
    if (factor > INT64_MAX / Scale || factor > INT64_MAX / base) return false;
    const long long adjusted = (base * factor) / Scale;
    if (adjusted && Scale + modifier > INT64_MAX / adjusted) return false;
    result = (adjusted * (Scale + modifier)) / Scale;
    return result >= 0 && result <= 1000000000000ll;
}
struct Choice {
    unsigned index=0;
    uintptr_t object=0;
    std::string key;
    long long ui=0, cost=0;
    bool affordable=false;
};
bool Price(const Context& c, Choice& m) {
    long long base=0,per=0,mod=0,nominal=0;
    using CostFn = long long* (__fastcall*)(void*, long long*, void*, void*);
    using ModifierFn = long long* (__fastcall*)(void*, long long*, unsigned);
    if (!Read((void*)(m.object+0x2f8),&base,8) || !Read(g_base+AdditionalCost,&per,8) ||
        c.active.size >= Limit) return false;
    __try {
        if (((ModifierFn)(g_base+Modifier))((void*)(c.owner+0x5b8),&mod,0x25d) != &mod ||
            !PriceAt(base,per,c.active.size,mod,nominal) ||
            !PriceAt(base,per,c.active.size+1,mod,m.cost) ||
            ((CostFn)(g_base+UnitCost))((void*)c.history,&m.ui,(void*)m.object,nullptr) != &m.ui ||
            m.ui != nominal || m.cost < m.ui) return false;
    } __except(EXCEPTION_EXECUTE_HANDLER) {return false;}
    m.affordable = c.pp >= m.cost;
    return true;
}
bool ChoiceAt(const Context& c, unsigned index, Choice& m, bool& eligible) {
    unsigned char valid=0;
    unsigned effects=0;
    eligible = false;
    m.index = index+1;
    if (!Item(c.medals,index,Medal,m.object) ||
        !Read((void*)(m.object+0x10),&valid,1) || valid>1) return false;
    if (!valid) return true;
    if (!Selectable(m.object,c.country,eligible)) return false;
    if (!eligible) return true;
    if (!Read((void*)(m.object+0x314),&effects,4)) return false;
    if (effects) {eligible=false; return true;}
    return Key(m.object+0x18,m.key) && Price(c,m);
}

// The constructor, unit reference, unused naval reference, country, medal and
// zero-based history slot must all agree before Check may access the slot.
void* Make(const Context& c, const Entry& e, const Choice& m) {
    using Constructor = void* (__fastcall*)(void*,void*,void*,unsigned,unsigned);
    if (!e.index || e.index > c.entries.size || !m.index || m.index > c.medals.size) return nullptr;
    void* mem = ArmyOrgAlloc(0x48);
    if (!mem) return nullptr;
    void* cmd = ((Constructor)(g_base+Ctor))(mem,(void*)c.unit,(void*)m.object,e.index-1,c.country);
    if (cmd!=mem || !ResearchObject((uintptr_t)cmd,Command)) return nullptr;
    uint64_t id=0,ship=0;
    uintptr_t medal=0;
    unsigned country=0,slot=0;
    if (!Read((BYTE*)cmd+0x28,&id,8) || id!=c.unitId ||
        !Read((BYTE*)cmd+0x30,&ship,8) || ship ||
        !Ptr((BYTE*)cmd+0x38,medal) || medal!=m.object ||
        !Read((BYTE*)cmd+0x40,&country,4) || country!=c.country ||
        !Read((BYTE*)cmd+0x44,&slot,4) || slot!=e.index-1) {
        ConstructionRelease(cmd);
        return nullptr;
    }
    return cmd;
}
bool Probe(const Context& c, const Entry& e, const Choice& m) {
    void* cmd = Make(c,e,m);
    if (!cmd) return false;
    bool accepted=false;
    __try {
        accepted=((unsigned char (__fastcall*)(void*,void*))(g_base+Check))(cmd,nullptr)!=0;
    } __except(EXCEPTION_EXECUTE_HANDLER) {accepted=false;}
    ConstructionRelease(cmd);
    return accepted;
}

// Cached addresses are opaque identity witnesses only. No subsequent call
// dereferences them. Every object is resolved again via the current world.
struct Witness {
    uint64_t id=0;
    uintptr_t world=0,unit=0,store=0;
    unsigned country=0,active=0;
    long long pp=0;
    bool SameOwner(const Context& c) const {
        return id && id==c.unitId && world==c.world && unit==c.unit && store==c.store && country==c.country;
    }
};
struct Quote {
    Witness witness;
    std::map<unsigned,Entry> entries;
    std::map<unsigned,Choice> medals;
};
struct Pending {
    Witness witness;
    Entry entry;
    Choice medal;
};
static Quote last;
static Pending pending;

bool Options(FILE* f,uint64_t id) {
    last = {};
    Context c;
    if (!f || !ReadContext(id,c)) return false;
    Quote q;
    q.witness = {id,c.world,c.unit,c.store,c.country,c.active.size,c.pp};
    for (unsigned i=0; i<c.entries.size; ++i) {
        Entry e;
        bool valid=false;
        uintptr_t assigned=0;
        if (!EntryAt(c,i,e,valid,assigned)) return false;
        if (valid) q.entries.emplace(e.index,e);
    }
    std::set<std::string> keys;
    if (!q.entries.empty()) for (unsigned i=0; i<c.medals.size; ++i) {
        Choice m;
        bool valid=false;
        if (!ChoiceAt(c,i,m,valid)) return false;
        if (!valid) continue;
        // The native Check reads the same flag for every history record. A
        // second Check on the exact selected combination is mandatory in Submit.
        if (m.affordable && !Probe(c,q.entries.begin()->second,m)) return false;
        if (!keys.insert(m.key).second) return false;
        q.medals.emplace(m.index,m);
    }
    fprintf(f,"{\"available\":true,\"unit\":\"%016llx\",\"political_power_raw\":%lld,"
              "\"scale\":%lld,\"entries\":[",(unsigned long long)id,c.pp,Scale);
    bool comma=false;
    for (const auto& pair : q.entries) {
        const auto& e=pair.second;
        fprintf(f,"%s{\"entry\":%u,\"history_key\":",comma?",":"",e.index);
        ResearchJsonString(f,e.key);
        fputc('}',f);
        comma=true;
    }
    fputs("],\"medals\":[",f);
    comma=false;
    for (const auto& pair : q.medals) {
        const auto& m=pair.second;
        fprintf(f,"%s{\"medal\":%u,\"key\":",comma?",":"",m.index);
        ResearchJsonString(f,m.key);
        fprintf(f,",\"cost_raw\":%lld,\"ui_cost_raw\":%lld,\"affordable\":%s}",
                m.cost,m.ui,m.affordable?"true":"false");
        comma=true;
    }
    fputs("]}",f);
    if (ferror(f) || fflush(f)!=0) return false;
    last=std::move(q);
    return true;
}
int Submit(uint64_t id,unsigned entry,unsigned medal,long long maxCostRaw) {
    Quote q=std::move(last);
    last={};
    pending={};
    if (!id || id!=q.witness.id || !entry || entry>Limit || !medal || medal>Limit ||
        maxCostRaw<0 || maxCostRaw>1000000000000ll) return 0;
    const auto e0=q.entries.find(entry);
    const auto m0=q.medals.find(medal);
    if (e0==q.entries.end() || m0==q.medals.end() ||
        !m0->second.affordable || m0->second.cost>maxCostRaw) return 0;
    Context c;
    Entry e;
    Choice m;
    bool valid=false;
    uintptr_t assigned=0;
    if (!ReadContext(id,c) || !q.witness.SameOwner(c) || q.witness.active!=c.active.size || q.witness.pp!=c.pp ||
        !EntryAt(c,entry-1,e,valid,assigned) || !valid || e.object!=e0->second.object || e.key!=e0->second.key ||
        !ChoiceAt(c,medal-1,m,valid) || !valid || !m.affordable || m.cost>maxCostRaw ||
        m.object!=m0->second.object || m.key!=m0->second.key || m.cost!=m0->second.cost || m.ui!=m0->second.ui)
        return 0;
    // Prepare the completion witness before queue ownership transfers.
    Pending candidate{q.witness,e,m};
    void* cmd=Make(c,e,m);
    if (!cmd || !ExerciseSubmit(cmd,Command,Check)) return 0;
    pending=std::move(candidate);
    return 1;
}
int Confirm(uint64_t id) {
    Context c;
    const auto& w=pending.witness;
    if (!id || id!=w.id || !ReadContext(id,c) || !w.SameOwner(c)) return -1;
    const auto& expected=pending.medal;
    uintptr_t definition=0,assigned=0;
    Entry e;
    bool eligible=false;
    std::string key;
    if (!Item(c.medals,expected.index-1,Medal,definition) || definition!=expected.object ||
        !Key(definition+0x18,key) || key!=expected.key ||
        !EntryAt(c,pending.entry.index-1,e,eligible,assigned) ||
        e.object!=pending.entry.object || e.key!=pending.entry.key) return -1;
    if (eligible && !assigned && c.active.size==w.active && c.pp==w.pp) return 0;
    uintptr_t added=0,award=0;
    unsigned char flag=1;
    if (eligible || assigned!=definition || !Read((void*)(e.object+0x70),&flag,1) || flag ||
        c.active.size!=w.active+1 || !Item(c.active,w.active,HistoryEntry,added) ||
        !Ptr((void*)(added+0x68),award) || award!=definition || w.pp-c.pp!=expected.cost) return -1;
    pending={};
    return 1;
}
} // namespace DivisionMedals

bool DivisionMedalReady() {return DivisionMedals::Ready();}
bool DivisionMedalOptionsJson(FILE* f,uint64_t id) {return DivisionMedals::Options(f,id);}
int DivisionMedalSubmit(uint64_t id,unsigned entry,unsigned medal,long long maxCostRaw) {
    return DivisionMedals::Submit(id,entry,medal,maxCostRaw);
}
int DivisionMedalCheck(uint64_t id) {return DivisionMedals::Confirm(id);}

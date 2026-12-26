#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <bcrypt.h>
#include <shellapi.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
#include <math.h>
#include <algorithm>
#include <map>
#include <set>
#include <string>
#include <unordered_map>
#include <vector>
#define NATIVE_ADAPTER_IMPLEMENTATION
#include "native_adapter.h"

namespace {
struct Section { DWORD rva, bytes, mapped, flags, raw; };
struct Binding { DWORD ingame=0, frontend=0; };
struct Status { int available; std::string reason; };
struct ReadRegion { uintptr_t base, end; bool readable; };
struct ReadScopeCache {
    unsigned depth=0, next=0, count=0, tableNext=0, tableCount=0;
    uint64_t epoch=1;
    ReadRegion regions[32]{};
    DWORD tables[64]{};
};
thread_local ReadScopeCache t_readCache;
struct NativeReadScope {
    NativeReadScope() {++t_readCache.depth;}
    ~NativeReadScope() {
        if (--t_readCache.depth==0) {
            t_readCache.count=0;t_readCache.next=0;
            t_readCache.tableCount=0;t_readCache.tableNext=0;
            if (++t_readCache.epoch==0) t_readCache.epoch=1;
        }
    }
};
BYTE* g_base;
DWORD g_imageSize;
ULONGLONG g_preferred;
std::vector<BYTE> g_file;
uint64_t g_fileEpoch=0;
std::vector<Section> g_sections;
std::wstring g_root, g_log;
std::string g_sha, g_reason="NOT_INITIALIZED";
Binding g_binding;
SRWLOCK g_logLock=SRWLOCK_INIT;
std::map<std::string,Status> g_status;
volatile LONG g_prepared=0;
struct PublishInitialization { ~PublishInitialization() {InterlockedExchange(&g_prepared,1);} };

bool Read(const void* p, void* out, size_t bytes) {
    uintptr_t address=(uintptr_t)p, end=address+bytes;
    if (!p || !bytes || end<address) return false;
    for (uintptr_t at=address;at<end;) {
        if (t_readCache.depth>0) {
            bool hit=false, readable=false; uintptr_t next=0;
            for (unsigned i=0;i<t_readCache.count;++i) {
                const auto& r=t_readCache.regions[i];
                if (at>=r.base && at<r.end) {hit=true;readable=r.readable;next=r.end;break;}
            }
            if (hit) {
                if (!readable || next<=at) return false;
                at=next;
                continue;
            }
        }
        MEMORY_BASIC_INFORMATION m;
        if (!VirtualQuery((void*)at,&m,sizeof(m))) return false;
        uintptr_t base=(uintptr_t)m.BaseAddress, next=base+m.RegionSize;
        bool ok=m.State==MEM_COMMIT && !(m.Protect&(PAGE_NOACCESS|PAGE_GUARD)) &&
            (m.Protect&(PAGE_READONLY|PAGE_READWRITE|PAGE_WRITECOPY|PAGE_EXECUTE_READ|PAGE_EXECUTE_READWRITE|PAGE_EXECUTE_WRITECOPY))!=0;
        if (t_readCache.depth>0 && next>base) {
            unsigned slot;
            if (t_readCache.count<32) slot=t_readCache.count++;
            else {slot=t_readCache.next;t_readCache.next=(t_readCache.next+1)&31;}
            t_readCache.regions[slot]={base,next,ok};
        }
        if (!ok || next<=at) return false;
        at=next;
    }
    __try { memcpy(out,p,bytes); return true; }
    __except(EXCEPTION_EXECUTE_HANDLER) { return false; }
}
bool Ptr(const void* p, uintptr_t& value) { return Read(p,&value,sizeof(value)); }
bool Range(size_t offset,size_t bytes) { return offset<=g_file.size() && bytes<=g_file.size()-offset; }
const BYTE* FileAt(DWORD rva,size_t bytes) {
    for (const auto& s:g_sections) if (rva>=s.rva && rva-s.rva<=s.bytes && bytes<=s.bytes-(rva-s.rva) && Range((size_t)s.raw+rva-s.rva,bytes)) return g_file.data()+s.raw+rva-s.rva;
    return nullptr;
}
bool Execute(DWORD rva) {
    for (const auto& s:g_sections) if (rva>=s.rva && rva-s.rva<s.mapped) return (s.flags&IMAGE_SCN_MEM_EXECUTE)!=0;
    return false;
}
bool Writable(DWORD rva) {
    for (const auto& s:g_sections) if (rva>=s.rva && rva-s.rva<s.mapped) return (s.flags&IMAGE_SCN_MEM_WRITE)!=0;
    return false;
}
bool ReadFileBytes(const std::wstring& path,std::vector<BYTE>& out,size_t limit) {
    HANDLE h=CreateFileW(path.c_str(),GENERIC_READ,FILE_SHARE_READ|FILE_SHARE_DELETE,nullptr,OPEN_EXISTING,FILE_ATTRIBUTE_NORMAL,nullptr);
    if (h==INVALID_HANDLE_VALUE) return false;
    LARGE_INTEGER size; bool ok=GetFileSizeEx(h,&size)!=0 && size.QuadPart>0 && (unsigned long long)size.QuadPart<=limit;
    if (ok) {
        out.resize((size_t)size.QuadPart); size_t at=0;
        while (at<out.size()) {
            DWORD got=0, part=(DWORD)(std::min)(out.size()-at,(size_t)0x1000000);
            if (!ReadFile(h,out.data()+at,part,&got,nullptr)||got!=part) {ok=false;break;}
            at+=got;
        }
    }
    CloseHandle(h); return ok;
}
bool Hash(const std::vector<BYTE>& data,std::string& result) {
    BCRYPT_ALG_HANDLE alg=nullptr; BCRYPT_HASH_HANDLE hash=nullptr; BYTE digest[32];
    bool ok=BCryptOpenAlgorithmProvider(&alg,BCRYPT_SHA256_ALGORITHM,nullptr,0)>=0;
    if (ok) ok=BCryptCreateHash(alg,&hash,nullptr,0,nullptr,0,0)>=0;
    if (ok) ok=BCryptHashData(hash,(PUCHAR)data.data(),(ULONG)data.size(),0)>=0;
    if (ok) ok=BCryptFinishHash(hash,digest,sizeof(digest),0)>=0;
    if (hash) BCryptDestroyHash(hash);
    if (alg) BCryptCloseAlgorithmProvider(alg,0);
    if (ok) {char hex[65]; for (int i=0;i<32;++i) sprintf_s(hex+i*2,3,"%02x",digest[i]);result=hex;}
    return ok;
}
bool LoadImage(const std::wstring& path,bool verifyLoaded=true) {
    ++g_fileEpoch;
    if (!ReadFileBytes(path,g_file,512u*1024u*1024u) || !Hash(g_file,g_sha)) {g_reason="IMAGE_READ_OR_HASH_FAILED";return false;}
    if (!Range(0,sizeof(IMAGE_DOS_HEADER))) return false;
    const auto* dos=(const IMAGE_DOS_HEADER*)g_file.data();
    if (dos->e_magic!=IMAGE_DOS_SIGNATURE || dos->e_lfanew<0 || !Range(dos->e_lfanew,sizeof(IMAGE_NT_HEADERS64))) return false;
    const auto* nt=(const IMAGE_NT_HEADERS64*)(g_file.data()+dos->e_lfanew);
    if (nt->Signature!=IMAGE_NT_SIGNATURE || nt->FileHeader.Machine!=IMAGE_FILE_MACHINE_AMD64 || nt->OptionalHeader.Magic!=IMAGE_NT_OPTIONAL_HDR64_MAGIC ||
        nt->FileHeader.NumberOfSections>96 || nt->FileHeader.SizeOfOptionalHeader<sizeof(IMAGE_OPTIONAL_HEADER64) || nt->OptionalHeader.SizeOfImage>1024u*1024u*1024u) return false;
    size_t first=(size_t)dos->e_lfanew+offsetof(IMAGE_NT_HEADERS64,OptionalHeader)+nt->FileHeader.SizeOfOptionalHeader;
    if (!Range(first,(size_t)nt->FileHeader.NumberOfSections*sizeof(IMAGE_SECTION_HEADER))) return false;
    g_imageSize=nt->OptionalHeader.SizeOfImage;
    g_preferred=nt->OptionalHeader.ImageBase;
    for (unsigned i=0;i<nt->FileHeader.NumberOfSections;++i) {
        const auto* s=(const IMAGE_SECTION_HEADER*)(g_file.data()+first+i*sizeof(IMAGE_SECTION_HEADER));
        DWORD mapped=(std::max)(s->Misc.VirtualSize,s->SizeOfRawData);
        if (s->VirtualAddress>g_imageSize || mapped>g_imageSize-s->VirtualAddress || !Range(s->PointerToRawData,s->SizeOfRawData)) return false;
        g_sections.push_back({s->VirtualAddress,s->SizeOfRawData,mapped,s->Characteristics,s->PointerToRawData});
    }
    if (!verifyLoaded) return true;
    DWORD headerBytes=nt->OptionalHeader.SizeOfHeaders;
    if (!headerBytes || headerBytes>1024*1024 || !Range(0,headerBytes)) return false;
    std::vector<BYTE> loaded(headerBytes),expected(g_file.begin(),g_file.begin()+headerBytes);
    if (!Read(g_base,loaded.data(),loaded.size())) return false;
    size_t baseField=(size_t)dos->e_lfanew+offsetof(IMAGE_NT_HEADERS64,OptionalHeader)+offsetof(IMAGE_OPTIONAL_HEADER64,ImageBase);
    if (baseField+8>expected.size()) return false;
    ULONGLONG actual=0;memcpy(&actual,loaded.data()+baseField,8);
    if (actual==(ULONGLONG)g_base) memcpy(expected.data()+baseField,&actual,8);
    if (loaded!=expected) {g_reason="LOADED_IMAGE_MISMATCH";return false;}
    return true;
}
std::string Trim(std::string s) {
    size_t first=s.find_first_not_of(" \t\r"),last=s.find_last_not_of(" \t\r");
    return first==std::string::npos?"":s.substr(first,last-first+1);
}
bool Number(const std::string& text,unsigned& n) {
    if (text.empty() || text[0]=='-' || text[0]=='+') return false;
    char* end=nullptr;errno=0;unsigned long value=strtoul(text.c_str(),&end,0);
    if (errno || !end || *end || value>0x10000) return false;
    n=(unsigned)value;return true;
}
bool FindTable(const char* name,ULONGLONG preferred,DWORD& table,unsigned minimumSlots=4) {
    std::string decorated=std::string(".?AV")+name+"@@";decorated.push_back(0);
    std::set<DWORD> descriptors,locators,tables;
    for (const auto& s:g_sections) for(size_t i=16;i+decorated.size()<=s.bytes;++i)
        if (!memcmp(g_file.data()+s.raw+i,decorated.data(),decorated.size())) descriptors.insert(s.rva+(DWORD)i-16);
    for (const auto& s:g_sections) {
        if (s.flags&(IMAGE_SCN_MEM_WRITE|IMAGE_SCN_MEM_EXECUTE)) continue;
        for(size_t i=0;i+24<=s.bytes;i+=4) {
            DWORD col[6];memcpy(col,g_file.data()+s.raw+i,24);
            if(col[0]==1 && !col[1] && !col[2] && descriptors.count(col[3]) && FileAt(col[4],16) && col[5]==s.rva+i) locators.insert(col[5]);
        }
    }
    for (const auto& s:g_sections) {
        if (s.flags&(IMAGE_SCN_MEM_WRITE|IMAGE_SCN_MEM_EXECUTE)) continue;
        for(size_t i=0;i+8+minimumSlots*8<=s.bytes;i+=8) {
            ULONGLONG col=0;memcpy(&col,g_file.data()+s.raw+i,8);
            if (col<preferred || col-preferred>MAXDWORD || !locators.count((DWORD)(col-preferred))) continue;
            bool ok=true;
            for(unsigned j=0;j<minimumSlots;++j) {ULONGLONG fn;memcpy(&fn,g_file.data()+s.raw+i+8+j*8,8);if(fn<preferred || fn-preferred>MAXDWORD || !Execute((DWORD)(fn-preferred)))ok=false;}
            if(ok) tables.insert(s.rva+(DWORD)i+8);
        }
    }
    if(tables.size()!=1) {g_reason=tables.empty()?"TABLE_MISSING":"TABLE_AMBIGUOUS";return false;}
    table=*tables.begin();return true;
}
bool Bind(ULONGLONG preferred) {
    return FindTable("CInGameIdler",preferred,g_binding.ingame) && FindTable("CFrontEndIdler",preferred,g_binding.frontend);
}
bool LoadedTable(DWORD table) {
    if(t_readCache.depth>0) {
        for(unsigned i=0;i<t_readCache.tableCount;++i) if(t_readCache.tables[i]==table) return true;
    }
    const BYTE* expected=table>=8?FileAt(table-8,8):nullptr;
    if(!expected)return false;
    ULONGLONG disk;memcpy(&disk,expected,8);uintptr_t loaded=0;
    if(disk<g_preferred || disk-g_preferred>MAXDWORD || !Ptr(g_base+table-8,loaded) || loaded!=(uintptr_t)(g_base+(DWORD)(disk-g_preferred)))return false;
    const BYTE* col=FileAt((DWORD)(disk-g_preferred),24);BYTE actual[24];
    if(!(col && Read((void*)loaded,actual,24) && !memcmp(col,actual,24))) return false;
    if(t_readCache.depth>0) {
        unsigned slot;
        if(t_readCache.tableCount<64) slot=t_readCache.tableCount++;
        else {slot=t_readCache.tableNext;t_readCache.tableNext=(t_readCache.tableNext+1)&63;}
        t_readCache.tables[slot]=table;
    }
    return true;
}
#include "script_bindings.inc"
#include "version_profile.inc"
#include "native_symbols.inc"
#include "offsets_1201.h"
#include "player_country.inc"
#include "time_binding.inc"
void WaitCatalogJson(FILE*);
#include "ui_popup_witness.h"
bool SpecialProjectsSignature(uint64_t&);
void SpecialProjectsJson(FILE*);
#include "research_binding.inc"
#include "construction_binding.inc"
#include "trade_binding.inc"
#include "fuel_binding.inc"
struct ConstructionView;
void ProductionMioLineJson(FILE*,uintptr_t);
void ProductionMioJson(FILE*,const ConstructionView&);
bool ProductionMioSignature(const ConstructionView&,uint64_t&);
bool EquipmentDesigner1201Ready();
static bool ProdSwapConvert1201Ready();
static void ProductionLineConvertJson(FILE*,uintptr_t);
static void ProductionNavalJson(FILE*,const ConstructionView&);
#include "production_binding.inc"
#include "inventory_binding.inc"
#include "focus_binding.inc"
#include "readiness_binding.inc"
#include "tactical_binding.inc"
#include "training_binding.inc"
bool NavySignature(uint64_t&);
void NavyJson(FILE*);
bool AirSignature(uint64_t&);
void AirJson(FILE*);
#include "military_binding.inc"
#include "deployment_binding.inc"
#include "movement_binding.inc"
#include "neighbor_binding.inc"
#include "ordinary_move_binding.inc"
#include "supply_nodes.inc"
#include "cancel_binding.inc"
#include "exercise_binding.inc"
#include "supply_motorization.inc"
#include "army_assignment_binding.inc"
#include "army_leader_binding.inc"
#include "frontline_binding.inc"
#include "offensive_binding.inc"
#include "combat_context.inc"
#include "unit_logistics_binding.inc"
#include "air_binding.inc"
#include "navy_binding.inc"
#include "campaign_binding.inc"
#include "owned_text.inc"
#include "decision_binding.inc"
#include "peace_binding.inc"
void PoliticsExtrasJson(FILE*);
bool OfficerExtrasSignature(uint64_t&);
bool Occupation1201Ready();
bool Intelligence1201Ready();
bool MioTraits1201Ready();
void BalanceOfPowerJson(FILE*);
static void SubjectsAutonomyJson(FILE*);
static void ReleasableCountriesJson(FILE*);
static bool Plan1Diplo1201Ready();
static bool MarketSell1201Ready();
static uint32_t IntelReadFactionSpyMaster(uintptr_t);
static bool IntelCanBecomeSpyMasterPod(uintptr_t);
static void MioPoliciesJson(FILE*,uintptr_t);
static void LeaderLearnableTraitsJson(FILE*,const MilitaryView&,const ArmyLeaderRow&);
static void LeaderAbilitiesJson(FILE*,const MilitaryView&,const ArmyLeaderRow&);
void SpProjectsExtrasJson(FILE*);
#include "politics_binding.inc"
#include "officer_and_mio_binding.inc"
#include "special_projects_binding.inc"
#include "army_organization_binding.inc"
#include "military_extra_binding.inc"
#include "localization_binding.inc"
#include "focus_describe_binding.inc"
#include "world_diplomacy_binding.inc"
#include "market_and_aid_binding.inc"
#include "equipment_designer_binding.inc"
#include "occupation_and_dlc_binding.inc"
#include "intelligence_agency_binding.inc"
#include "invasion_and_paradrop_binding.inc"
#include "plan1_combat_prod_binding.inc"
#include "plan1_navy_air_con_binding.inc"
#include "plan1_diplo_market_binding.inc"
#include "event_binding.inc"
#include "division_commands.inc"
bool EventsSignature(uint64_t& hash) {
    if(!EventsOnlySignature(hash))return false;
    bool popupsAvail=false;std::vector<PopupItem> popups;
    if(PopupsRead(popupsAvail,popups)) {
        hash^=popupsAvail?1ull:0ull;hash*=1099511628211ull;
        hash^=(uint64_t)popups.size();hash*=1099511628211ull;
        for(const auto& p:popups) {
            hash^=(uint64_t)p.id;hash*=1099511628211ull;
            hash^=(uint64_t)p.sourceType;hash*=1099511628211ull;
            for(unsigned char c:p.kind){hash^=c;hash*=1099511628211ull;}
            for(unsigned char c:p.title){hash^=c;hash*=1099511628211ull;}
        }
    }
    return true;
}
#include "wait_binding.inc"
#include "test_fastsim_and_fixture.inc"
void Append(const std::string& line) {
    HANDLE file=CreateFileW(g_log.c_str(),FILE_APPEND_DATA,FILE_SHARE_READ|FILE_SHARE_WRITE|FILE_SHARE_DELETE,nullptr,OPEN_ALWAYS,FILE_ATTRIBUTE_NORMAL,nullptr);
    if(file==INVALID_HANDLE_VALUE) {OutputDebugStringA("[hoi4mcpagent] function log write failed\n");return;}
    SYSTEMTIME time;GetLocalTime(&time);char prefix[64];sprintf_s(prefix,"[%02u:%02u:%02u.%03u] ",time.wHour,time.wMinute,time.wSecond,time.wMilliseconds);
    std::string text=prefix+line+"\r\n";DWORD used=0;WriteFile(file,text.data(),(DWORD)text.size(),&used,nullptr);CloseHandle(file);
}
}

int NativeAdapter_Initialize(void) {
    PublishInitialization publication;
    wchar_t path[32768];DWORD length=GetModuleFileNameW(nullptr,path,_countof(path));
    if(!length || length>=_countof(path)) {g_reason="IMAGE_PATH_FAILED";return 0;}
    std::wstring image=path;size_t slash=image.find_last_of(L"\\/");
    if(slash==std::wstring::npos)return 0;
    g_root=image.substr(0,slash);g_log=g_root+L"\\hoi4mcpagent_function_log.log";
    HANDLE log=CreateFileW(g_log.c_str(),GENERIC_WRITE,FILE_SHARE_READ|FILE_SHARE_WRITE|FILE_SHARE_DELETE,nullptr,CREATE_ALWAYS,FILE_ATTRIBUTE_NORMAL,nullptr);
    if(log==INVALID_HANDLE_VALUE) {g_reason="FUNCTION_LOG_CREATE_FAILED";return 0;}CloseHandle(log);
    g_base=(BYTE*)GetModuleHandleW(nullptr);
    try {
        g_reason="INVALID_IMAGE";
        if(!LoadImage(image)) {NativeAdapter_Report("adapter.identity",0,g_reason.c_str());return 0;}
        NativeAdapter_Report("adapter.identity",1,g_sha.c_str());
        const auto* dos=(const IMAGE_DOS_HEADER*)g_file.data();
        const auto* nt=(const IMAGE_NT_HEADERS64*)(g_file.data()+dos->e_lfanew);
        if(Bind(nt->OptionalHeader.ImageBase))g_reason="BINDING_READY";
        std::string bindReason=g_reason;
        InitializeScriptBindings();
        g_reason=bindReason;
        NativeAdapter_Report("script.bindings",g_scriptReady,g_scriptReason.c_str());
        InitializeVersionProfile();
        NativeAdapter_Report("adapter.version_profile",g_profile.active,g_profile.reason.c_str());
        InitializeNativeSymbols();
    } catch(...) {
        g_binding={};g_scriptReady=false;g_profile=DynamicVersionProfile{};memset(g_symbolValues,0,sizeof(g_symbolValues));memset(g_fieldValues,0,sizeof(g_fieldValues));
        for(int i=0;i<NG_COUNT;++i) {g_groupReady[i]=false;g_groupReason[i]="ADAPTER_INITIALIZATION_EXCEPTION";}
        g_reason="ADAPTER_INITIALIZATION_EXCEPTION";
    }
    for(const auto& g:kGroupSpecs)NativeAdapter_Report((std::string("symbols.")+g.name).c_str(),g_groupReady[g.id],g_groupReason[g.id].c_str());
    return g_groupReady[NG_CORE]?1:0;
}
int NativeAdapter_WaitPrepare(unsigned flags){NativeReadScope rs;try{return WaitPrepare(flags)?1:0;}catch(...){return 0;}}
int NativeAdapter_WaitPrepareFiltered(unsigned flags,const unsigned* states,unsigned stateCount,int filterActive){NativeReadScope rs;try{return WaitPrepareFiltered(flags,states,stateCount,filterActive)?1:0;}catch(...){return 0;}}
unsigned NativeAdapter_WaitLostProvince(void){NativeReadScope rs;try{return WaitLostProvince();}catch(...){return 0;}}
int NativeAdapter_WaitCheck(unsigned flags,const NativeWaitWatch* watches,unsigned count,unsigned long long* unit){NativeReadScope rs;try{return WaitCheck(flags,watches,count,unit);}catch(...){return -1;}}
void* NativeAdapter_HourObserverTarget(void){NativeReadScope rs;try{return HourObserverTarget();}catch(...){return nullptr;}}
int NativeAdapter_HourObserverReady(void* detour){NativeReadScope rs;try{return HourObserverReady(detour)?1:0;}catch(...){return 0;}}
int NativeAdapter_FrontlineOptions(const char* path,unsigned army,unsigned long long world,unsigned long long revision){NativeReadScope rs;try{return FrontlineOptions(path,army,world,revision);}catch(...){return 0;}}
int NativeAdapter_FrontlineCreate(unsigned army,unsigned choice,unsigned long long world,unsigned long long revision){NativeReadScope rs;try{return FrontlineCreate(army,choice,world,revision);}catch(...){return 0;}}
int NativeAdapter_FrontlineCreated(void){NativeReadScope rs;try{return FrontlineCreated();}catch(...){return -1;}}
int NativeAdapter_FrontlineDelete(unsigned army,unsigned id){NativeReadScope rs;try{return FrontlineDelete(army,id);}catch(...){return 0;}}
int NativeAdapter_FrontlineDeleted(void){NativeReadScope rs;try{return FrontlineDeleted();}catch(...){return -1;}}
int NativeAdapter_PlanSet(unsigned army,unsigned id,unsigned enabled){NativeReadScope rs;try{return PlanSet(army,id,enabled);}catch(...){return 0;}}
int NativeAdapter_PlanSelected(void){NativeReadScope rs;try{return PlanSelected();}catch(...){return -1;}}
int NativeAdapter_SupplyMotorSet(unsigned p,unsigned l){NativeReadScope rs;try{return SupplyMotorSet(p,l);}catch(...){return 0;}}
int NativeAdapter_SupplyMotorSelected(unsigned p,unsigned l){NativeReadScope rs;try{return SupplyMotorSelected(p,l);}catch(...){return -1;}}
int NativeAdapter_OrdinaryOrderOptions(const char* p,unsigned long long id){NativeReadScope rs;try{return OrdinaryOrderOptions(p,id)?1:0;}catch(...){return 0;}}
int NativeAdapter_OffensiveOptions(const char* p,unsigned a,unsigned long long w,unsigned long long r){NativeReadScope rs;try{return OffensiveOptions(p,a,w,r);}catch(...){return 0;}}
int NativeAdapter_OffensiveCreate(unsigned a,unsigned c,unsigned long long w,unsigned long long r){NativeReadScope rs;try{return OffensiveCreate(a,c,w,r);}catch(...){return 0;}}
int NativeAdapter_OffensiveCreated(void){NativeReadScope rs;try{return OffensiveCreated();}catch(...){return -1;}}
int NativeAdapter_OffensiveDelete(unsigned a,unsigned id){NativeReadScope rs;try{return OffensiveDelete(a,id);}catch(...){return 0;}}
int NativeAdapter_OffensiveDeleted(void){NativeReadScope rs;try{return OffensiveDeleted();}catch(...){return -1;}}
int NativeAdapter_ArmyLeaderOptions(const char* path,unsigned index,unsigned long long world,unsigned long long revision){NativeReadScope rs;try{return ArmyLeaderOptions(path,index,world,revision);}catch(...){return 0;}}
int NativeAdapter_ArmyLeaderAssign(unsigned index,unsigned leader,unsigned long long world,unsigned long long revision){NativeReadScope rs;try{return ArmyLeaderAssign(index,leader,world,revision);}catch(...){return 0;}}
int NativeAdapter_ArmyLeaderAssigned(void){NativeReadScope rs;try{return ArmyLeaderAssigned();}catch(...){return -1;}}
int NativeAdapter_ArmyTraining(unsigned index,unsigned enabled){NativeReadScope rs;try{return ArmyTraining(index,enabled);}catch(...){return 0;}}
int NativeAdapter_ArmyTrainingSelected(unsigned enabled){NativeReadScope rs;try{return ArmyTrainingSelected(enabled);}catch(...){return -1;}}
int NativeAdapter_ArmyAssign(unsigned long long unit,unsigned target){NativeReadScope rs;try{return ArmyAssign(unit,target);}catch(...){return 0;}}
int NativeAdapter_ArmyAssigned(unsigned long long unit){NativeReadScope rs;try{return ArmyAssigned(unit);}catch(...){return -1;}}
int NativeAdapter_InventorySignature(unsigned long long* out){if(!out)return 0;NativeReadScope rs;try{uint64_t value=0;if(!InventorySignature(value))return 0;*out=value;return 1;}catch(...){return 0;}}
int NativeAdapter_InventoryJson(const char* path){if(!path)return 0;NativeReadScope rs;try{return InventoryJson(path)?1:0;}catch(...){return 0;}}
int NativeAdapter_MovementReady(){NativeReadScope rs;try{return MovementBindings()?1:0;}catch(...){return 0;}}
int NativeAdapter_TemplateSupportDiagnosticAdd(unsigned index,unsigned id){NativeReadScope rs;try{return TemplateSupportDiagnosticAdd(index,id);}catch(...){return 0;}}
int NativeAdapter_TemplateSupportDiagnosticAdded(unsigned index,unsigned id){NativeReadScope rs;try{return TemplateSupportDiagnosticAdded(index,id);}catch(...){return -1;}}
int NativeAdapter_TemplateUpdate(unsigned packed,unsigned id){NativeReadScope rs;try{return TemplateUpdate(packed,id);}catch(...){return 0;}}
int NativeAdapter_TemplateUpdated(unsigned packed,unsigned id){NativeReadScope rs;try{return TemplateUpdated(packed,id);}catch(...){return -1;}}
int NativeAdapter_ArmyCreateAll(unsigned* unassignedBefore){NativeReadScope rs;try{return ArmyCreateAllSubmit(unassignedBefore);}catch(...){return 0;}}
int NativeAdapter_ArmyCreatedAll(unsigned unassignedBefore){NativeReadScope rs;try{return ArmyCreatedAllCheck(unassignedBefore);}catch(...){return -1;}}
int NativeAdapter_ArmySplitHalf(unsigned army,unsigned* armiesBefore,unsigned* sizeBefore){NativeReadScope rs;try{return ArmySplitHalfSubmit(army,armiesBefore,sizeBefore);}catch(...){return 0;}}
int NativeAdapter_ArmySplitCompleted(unsigned armiesBefore){NativeReadScope rs;try{return ArmySplitCompletedCheck(armiesBefore);}catch(...){return -1;}}
int NativeAdapter_LeaderPromote(unsigned leader){NativeReadScope rs;try{return LeaderPromoteSubmit(leader);}catch(...){return 0;}}
int NativeAdapter_LeaderPromoted(unsigned leader){NativeReadScope rs;try{return LeaderPromotedCheck(leader);}catch(...){return -1;}}
int NativeAdapter_ArmyGroupCreate(unsigned army,unsigned* groupsBefore){NativeReadScope rs;try{return ArmyGroupCreateSubmit(army,groupsBefore);}catch(...){return 0;}}
int NativeAdapter_ArmyGroupCreated(unsigned groupsBefore){NativeReadScope rs;try{return ArmyGroupCreatedCheck(groupsBefore);}catch(...){return -1;}}
int NativeAdapter_ArmyGroupAssign(unsigned army,unsigned group){NativeReadScope rs;try{return ArmyGroupAssignSubmit(army,group);}catch(...){return 0;}}
int NativeAdapter_ArmyGroupAssigned(unsigned army,unsigned group){NativeReadScope rs;try{return ArmyGroupAssignedCheck(army,group);}catch(...){return -1;}}
int NativeAdapter_ArmyGroupLeaderAssign(unsigned group,unsigned leader){NativeReadScope rs;try{return ArmyGroupLeaderAssignSubmit(group,leader);}catch(...){return 0;}}
int NativeAdapter_ArmyGroupLeaderAssigned(unsigned group,unsigned leader){NativeReadScope rs;try{return ArmyGroupLeaderAssignedCheck(group,leader);}catch(...){return -1;}}
int NativeAdapter_UnitLogisticsReady(void){NativeReadScope rs;try{return UnitLogisticsBindings()?1:0;}catch(...){return 0;}}
int NativeAdapter_ExerciseReady(void){NativeReadScope rs;try{return ExerciseBindings()?1:0;}catch(...){return 0;}}
int NativeAdapter_ArmyCreate(unsigned long long id){NativeReadScope rs;try{return ArmyCreate(id);}catch(...){return 0;}}
int NativeAdapter_ArmyCreated(unsigned long long id){NativeReadScope rs;try{return ArmyCreated(id);}catch(...){return -1;}}
int NativeAdapter_ExerciseStart(unsigned long long id,unsigned enabled){NativeReadScope rs;try{return ExerciseStart(id,enabled);}catch(...){return 0;}}
int NativeAdapter_Exercised(unsigned long long id,unsigned enabled){NativeReadScope rs;try{return Exercised(id,enabled);}catch(...){return -1;}}
int NativeAdapter_MilitaryCancelReady(void) {NativeReadScope rs;try {return CancelBindings()?1:0;}catch(...) {return 0;}}
int NativeAdapter_MilitaryCancel(unsigned long long id) {NativeReadScope rs;try {return MilitaryCancel(id);}catch(...) {return 0;}}
int NativeAdapter_MilitaryCancelled(unsigned long long id) {NativeReadScope rs;try {return MilitaryCancelled(id);}catch(...) {return -1;}}
int NativeAdapter_MilitaryOrdinaryReady(void) {NativeReadScope rs;try {return OrdinaryBindings()?1:0;}catch(...) {return 0;}}
int NativeAdapter_MilitaryOrdinary(unsigned long long id,unsigned target,unsigned attack) {NativeReadScope rs;try {return MilitaryOrdinary(id,target,attack);}catch(...) {return 0;}}
int NativeAdapter_MilitaryRedeploy(unsigned long long id,unsigned target,unsigned long long world,unsigned long long revision){NativeReadScope rs;try{return MilitaryRedeploy(id,target,world,revision);}catch(...){return 0;}}
int NativeAdapter_MilitaryRedeployed(unsigned long long id,unsigned target){NativeReadScope rs;try{return MilitaryRedeployed(id,target);}catch(...){return -1;}}
int NativeAdapter_MilitarySignature(unsigned long long* out){if(!out)return 0;NativeReadScope rs;try{uint64_t value=0;if(!MilitarySignature(value))return 0;*out=value;return 1;}catch(...){return 0;}}
int NativeAdapter_MilitaryJson(const char* path){if(!path)return 0;NativeReadScope rs;try{return MilitaryJson(path)?1:0;}catch(...){return 0;}}
int NativeAdapter_AdvisorsSignature(unsigned long long* out){if(!out)return 0;NativeReadScope rs;try{uint64_t value=0;if(!AdvisorsSignature(value))return 0;*out=value;return 1;}catch(...){return 0;}}
int NativeAdapter_AdvisorsAppoint(unsigned id){NativeReadScope rs;try{return AdvisorsAppoint(id);}catch(...){return 0;}}
int NativeAdapter_AdvisorsAppointed(unsigned id){NativeReadScope rs;try{return AdvisorsAppointed(id);}catch(...){return -1;}}
int NativeAdapter_EventsSignature(unsigned long long* out){if(!out)return 0;NativeReadScope rs;try{uint64_t value=0;if(!EventsSignature(value))return 0;*out=value;return 1;}catch(...){return 0;}}
int NativeAdapter_EventsJson(const char* path){if(!path)return 0;NativeReadScope rs;try{return EventsJson(path)?1:0;}catch(...){return 0;}}
int NativeAdapter_EventsPending(void){NativeReadScope rs;try{return EventsPending();}catch(...){return -2;}}
int NativeAdapter_PopupsPending(void){NativeReadScope rs;try{return PopupsPending();}catch(...){return -1;}}
int NativeAdapter_EventsChoose(unsigned id,unsigned index){NativeReadScope rs;try{return EventsChoose(id,index);}catch(...){return 0;}}
int NativeAdapter_EventsChosen(unsigned id){NativeReadScope rs;try{return EventsChosen(id);}catch(...){return -1;}}
int NativeAdapter_FocusSignature(unsigned long long* out){if(!out)return 0;NativeReadScope rs;try{uint64_t value=0;if(!FocusSignature(value))return 0;*out=value;return 1;}catch(...){return 0;}}
int NativeAdapter_FocusJson(const char* path){if(!path)return 0;NativeReadScope rs;try{return FocusJson(path)?1:0;}catch(...){return 0;}}
int NativeAdapter_FocusSelect(unsigned index){NativeReadScope rs;try{return FocusSelect(index);}catch(...){return 0;}}
int NativeAdapter_FocusSelected(unsigned index){NativeReadScope rs;try{return FocusSelected(index);}catch(...){return -1;}}
int NativeAdapter_RestrictedProductionCreateReady(void){NativeReadScope rs;try{return AgentVersionNew(g_sha.c_str())&&ProductionCreateBindings()?1:0;}catch(...){return 0;}}
int NativeAdapter_ProductionCreate(unsigned equipment){NativeReadScope rs;try{return ProductionCreate(equipment);}catch(...){return 0;}}
int NativeAdapter_ProductionCreated(unsigned equipment){NativeReadScope rs;try{return ProductionCreated(equipment);}catch(...){return -1;}}
int NativeAdapter_ProductionSignature(unsigned long long* out){if(!out)return 0;NativeReadScope rs;try {uint64_t value=0;if(!ProductionSignature(value))return 0;*out=value;return 1;}catch(...){return 0;}}
int NativeAdapter_DeploymentReady(void){NativeReadScope rs;try{return DeploymentBindings()?1:0;}catch(...){return 0;}}
int NativeAdapter_DeploymentStart(unsigned group,unsigned line){NativeReadScope rs;try{return DeploymentStart(group,line);}catch(...){return 0;}}
int NativeAdapter_DeploymentStarted(unsigned group,unsigned line){NativeReadScope rs;try{return DeploymentStarted(group,line);}catch(...){return -1;}}
int NativeAdapter_TrainingReady(void){NativeReadScope rs;try{return TrainingBindings()?1:0;}catch(...){return 0;}}
int NativeAdapter_TrainingStart(unsigned item,unsigned province){NativeReadScope rs;try{return TrainingStart(item,province);}catch(...){return 0;}}
int NativeAdapter_TrainingStarted(unsigned item,unsigned province){NativeReadScope rs;try{return TrainingStarted(item,province);}catch(...){return -1;}}
int NativeAdapter_TradeManageReady(void){NativeReadScope rs;try{return TradeManageBindings()?1:0;}catch(...){return 0;}}
int NativeAdapter_TradeAdjust(unsigned id,unsigned units){NativeReadScope rs;try{return TradeAdjust(id,units);}catch(...){return 0;}}
int NativeAdapter_TradeReady(void){NativeReadScope rs;try{return TradeBindings()?1:0;}catch(...){return 0;}}
int NativeAdapter_TradeImport(unsigned id,unsigned units){NativeReadScope rs;try{return TradeImport(id,units);}catch(...){return 0;}}
int NativeAdapter_TradeImported(unsigned id,unsigned units){NativeReadScope rs;try{return TradeImported(id,units);}catch(...){return -1;}}
int NativeAdapter_ProductionJson(const char* path){if(!path)return 0;NativeReadScope rs;try{return ProductionJson(path)?1:0;}catch(...){return 0;}}
int NativeAdapter_ProductionAssign(unsigned line,unsigned factories){NativeReadScope rs;try{return ProductionAssign(line,factories);}catch(...){return 0;}}
int NativeAdapter_ProductionAssigned(unsigned line,unsigned factories){NativeReadScope rs;try{return ProductionAssigned(line,factories);}catch(...){return -1;}}
int NativeAdapter_ConstructionSignature(unsigned long long* out) {if(!out)return 0;NativeReadScope rs;try {uint64_t value=0;if(!ConstructionSignature(value))return 0;*out=value;return 1;}catch(...) {return 0;}}
int NativeAdapter_ConstructionQueue(unsigned location,unsigned type) {NativeReadScope rs;try {return ConstructionQueue(location,type);}catch(...) {return 0;}}
int NativeAdapter_ConstructionQueued(unsigned location,unsigned type) {NativeReadScope rs;try {return ConstructionQueued(location,type);}catch(...) {return -1;}}
int NativeAdapter_ConstructionJson(const char* path) {
    if(!path)return 0;NativeReadScope rs;try {int result=ConstructionJson(path)?1:0;if(!result)NativeAdapter_Report("agent.construction",0,g_constructionReason);return result;}catch(...) {return 0;}
}
int NativeAdapter_ResearchSignature(unsigned long long* signature) {
    if(!signature)return 0;NativeReadScope rs;try {uint64_t value=0;if(!ResearchSignature(value))return 0;*signature=value;return 1;}catch(...) {return 0;}
}
int NativeAdapter_ResearchJson(const char* path) {
    if(!path)return 0;NativeReadScope rs;try {return ResearchWriteJson(path)?1:0;}catch(...) {return 0;}
}
int NativeAdapter_ResearchStart(unsigned slot,unsigned technology) {
    NativeReadScope rs;try {return ResearchStart(slot,technology);}catch(...) {return 0;}
}
int NativeAdapter_ResearchReplace(unsigned slot,unsigned technology) {
    NativeReadScope rs;try {return ResearchReplace(slot,technology);}catch(...) {return 0;}
}
int NativeAdapter_ResearchSelected(unsigned slot,unsigned technology) {
    NativeReadScope rs;try {return ResearchSelected(slot,technology);}catch(...) {return -1;}}
int NativeAdapter_PoliticsSignature(unsigned long long* out) {NativeReadScope rs;try {return out && PoliticsSignature(*out);}catch(...) {return 0;}}
int NativeAdapter_PoliticsJson(const char* path,unsigned long long world,unsigned long long revision) {NativeReadScope rs;try {return PoliticsJson(path,world,revision);}catch(...) {return 0;}}
int NativeAdapter_PeacePending(void) {NativeReadScope rs;try {return PeacePending();}catch(...) {return -1;}}
int NativeAdapter_PeaceSelect(unsigned target,unsigned state,unsigned long long world,unsigned long long revision) {NativeReadScope rs;try {return PeaceSelect(target,state,world,revision);}catch(...) {return -1;}}
int NativeAdapter_PeaceSubmit(unsigned long long world,unsigned long long revision) {NativeReadScope rs;try {return PeaceEnqueue(false,world,revision);}catch(...) {return 0;}}
int NativeAdapter_PeaceDone(unsigned long long world,unsigned long long revision) {NativeReadScope rs;try {return PeaceEnqueue(true,world,revision);}catch(...) {return 0;}}
int NativeAdapter_PeaceSubmitted(void) {NativeReadScope rs;try {return PeaceCompleted(false);}catch(...) {return -1;}}
int NativeAdapter_PeaceFinished(void) {NativeReadScope rs;try {return PeaceCompleted(true);}catch(...) {return -1;}}
int NativeAdapter_PoliticsSelect(unsigned index) {NativeReadScope rs;try {return PoliticsSelect(index);}catch(...) {return 0;}}
int NativeAdapter_PoliticsSelected(unsigned index) {NativeReadScope rs;try {return PoliticsSelected(index);}catch(...) {return -1;}}
int NativeAdapter_TimeRead(unsigned int* paused) {
    if(!paused)return 0;*paused=0;
    NativeReadScope rs;try {void* object=nullptr;if(!TimeObject(object))return 0;*paused=((unsigned char (__fastcall*)(void*))(g_base+g_time.paused))(object)?1u:0u;return 1;}catch(...) {return 0;}
}
int NativeAdapter_TimeCanControl(void) {
    NativeReadScope rs;try {void* object=nullptr;return TimeObject(object) && TimeReady(object) && TimeAlarmBindings();}catch(...) {return 0;}
}
int NativeAdapter_TimePause(unsigned int desired) {
    if(desired>1)return 0;
    NativeReadScope rs;try {void* object=nullptr;if(!TimeObject(object) || !TimeReady(object))return 0;
        auto read=(unsigned char (__fastcall*)(void*))(g_base+g_time.paused);
        if((read(object)?1u:0u)!=desired)((void (__fastcall*)(void*,int))(g_base+g_time.toggle))(object,1);
        return (read(object)?1u:0u)==desired;
    }catch(...) {return 0;}
}
int NativeAdapter_TimeArmHours(unsigned hours) {
    NativeReadScope rs;try {return TimeArmHours(hours)?1:0;}catch(...) {return 0;}
}
int NativeAdapter_TimeSpeedFive(void) {
    NativeReadScope rs;try {void* object=nullptr;if(!TimeObject(object) || !TimeReady(object))return 0;((void (__fastcall*)(void*,int,int))(g_base+g_time.speed))(object,4,1);return 1;}catch(...) {return 0;}
}
int NativeAdapter_IsCurrentApp(void* object) {
    NativeReadScope rs;uintptr_t current=0;
    return object && NativeAdapter_GroupReady(NG_CORE) && Ptr(g_base+NativeAdapter_Symbol(NSY_APP),current) && current==(uintptr_t)object;
}
int NativeAdapter_ObserverRestricted(void) {return AgentVersionNew(g_sha.c_str())?1:0;}
int NativeAdapter_LimitedPlayerReady(void) {
    NativeReadScope rs;try {uint64_t research=0,focus=0;
        return !AgentVersionNew(g_sha.c_str()) || (g_hourObserverReady && ResearchSignature(research) &&
            FocusSignature(focus) && EventsPending()==0);
    } catch(...) {return 0;}
}
void* NativeAdapter_ObservationFrameTarget(void) {
    try {
    if(NativeAdapter_GroupReady(NG_BRIDGE)) {DWORD rva=NativeAdapter_Symbol(NSY_BRIDGE_FRAME);return rva?g_base+rva:nullptr;}
    if(!AgentVersionNew(g_sha.c_str()) || !NativeAdapter_GroupReady(NG_CORE) ||
       !NativeAdapter_GroupReady(NG_DIAG) || !NativeAdapter_GroupReady(NG_GAMEDATE))return nullptr;
    auto it=g_rtti.find(std::make_pair(std::string(".?AVCInGameIdler@@"),DWORD(0)));
    if(it==g_rtti.end() || it->second.size()!=1 || !LoadedTable(it->second[0]))return nullptr;
    DWORD table=it->second[0];const BYTE* raw=FileAt(table+4*8,8);ULONGLONG disk=0;uintptr_t loaded=0;
    if(!raw || !Ptr(g_base+table+4*8,loaded))return nullptr;memcpy(&disk,raw,8);
    if(disk<g_preferred || disk-g_preferred>MAXDWORD)return nullptr;
    DWORD rva=(DWORD)(disk-g_preferred);
    if(loaded!=(uintptr_t)(g_base+rva) || !ScriptLoadedCode(rva,16,true))return nullptr;
    return g_base+rva;
    } catch(...) {return nullptr;}
}
void* NativeAdapter_ObservationDestroyTarget(void) {
    try {
    if(!NativeAdapter_GroupReady(NG_DIAG))return nullptr;
    DWORD wrapper=NativeAdapter_Symbol(NSY_OBS_DESTROY);const BYTE* disk=FileAt(wrapper,52);BYTE actual[52];int delta=0;
    if(!disk || disk[15]!=0xe8 || disk[51]!=0xc3 || !Read(g_base+wrapper,actual,sizeof(actual)) || memcmp(actual,disk,sizeof(actual)))return nullptr;
    memcpy(&delta,disk+16,4);DWORD function=wrapper+20+delta;
    DWORD bytes=NativeFunctionBytes(function,4096);const BYTE* inner=bytes?FileAt(function,bytes):nullptr;
    std::vector<BYTE> loaded(bytes);
    if(!bytes || !Execute(function) || !inner || !Read(g_base+function,loaded.data(),bytes) || memcmp(loaded.data(),inner,bytes))return nullptr;
    return g_base+function;
    } catch(...) {return nullptr;}
}
int NativeAdapter_CampaignLoadReady(void) {try {return CampaignLoadBindings()?1:0;}catch(...) {return 0;}}
int NativeAdapter_CampaignLoad(unsigned slot) {try {return CampaignLoad(slot);}catch(...) {return 0;}}
int NativeAdapter_CampaignSaveReady(void) {try {return CampaignSaveBindings()?1:0;}catch(...) {return 0;}}
int NativeAdapter_CampaignSave(unsigned slot) {try {return CampaignSave(slot);}catch(...) {return 0;}}
int NativeAdapter_CampaignResume(void) {
    try {
    if(AgentVersionNew(g_sha.c_str())) {
        DWORD commandTable=0,ingame=0;uintptr_t app=0,state=0,table=0;unsigned char running=1;
        if(!CampaignResumeBindings() || !ResearchType(commandTable,".?AVCStartGameCommand@@") || commandTable!=A1194(0x2a5fba8) ||
           !ResearchType(ingame,".?AVCInGameIdler@@") || !Ptr(g_base+NativeAdapter_Symbol(NSY_APP),app) ||
           !Ptr(g_base+NativeAdapter_Symbol(NSY_GAMESTATE),state) || !Read((void*)(state+0xa39),&running,1) || running ||
           !Ptr((void*)app,table) || table!=(uintptr_t)(g_base+ingame))return 0;
        uintptr_t getter=0,complete=0;
        if(!Ptr((void*)(table+17*8),getter) || !Ptr((void*)(table+81*8),complete) ||
           getter!=(uintptr_t)(g_base+ResearchFileSlot(ingame,17)) || complete!=(uintptr_t)(g_base+A1194(0xe48e30)) ||
           !TimeCode(ResearchFileSlot(ingame,17),17))return 0;
        void* client=((void* (__fastcall*)(void*))getter)((void*)app);if(!client)return 0;
        void* command=((void* (__fastcall*)(size_t))(g_base+A1194(0x25a01dc)))(0x28);if(!command)return 0;
        ((void* (__fastcall*)(void*))(g_base+A1194(0x16dc9e0)))(command);
        void** vt=*(void***)command;
        if(vt!=(void**)(g_base+commandTable) || !((unsigned char (__fastcall*)(void*))vt[9])(command)) {
            ((void* (__fastcall*)(void*,unsigned))vt[0])(command,1);return 0;
        }
        return ((unsigned char (__fastcall*)(void*,void*,unsigned char))(g_base+A1194(0x22c4250)))(client,command,0)?1:0;
    }
    // Reproduce the original load UI's owned StartGame command.
    // The queue owns the command after dispatch, including rejection cleanup.
    DWORD commandTable=0;uintptr_t app=0,state=0,table=0;unsigned char running=1;
    if(!CampaignResumeBindings() || !ResearchType(commandTable,".?AVCStartGameCommand@@") || commandTable!=0x29e6008 ||
       !Ptr(g_base+NativeAdapter_Symbol(NSY_APP),app) || !Ptr(g_base+NativeAdapter_Symbol(NSY_GAMESTATE),state) ||
       !Read((void*)(state+0xa39),&running,1) || running || !Ptr((void*)app,table) || table!=(uintptr_t)(g_base+g_binding.ingame))return 0;
    uintptr_t getter=0,complete=0;
    if(!Ptr((void*)(table+17*8),getter) || !Ptr((void*)(table+80*8),complete) ||
       getter!=(uintptr_t)(g_base+ResearchFileSlot(g_binding.ingame,17)) || complete!=(uintptr_t)(g_base+0xddc350) ||
       !TimeCode(ResearchFileSlot(g_binding.ingame,17),17))return 0;
    void* client=((void* (__fastcall*)(void*))getter)((void*)app);if(!client)return 0;
    void* command=((void* (__fastcall*)(unsigned))(g_base+0x21c9af0))(0x28);if(!command)return 0;
    ((void* (__fastcall*)(void*))(g_base+0x163c190))(command);
    void** vt=*(void***)command;
    if(vt!=(void**)(g_base+commandTable) || !((unsigned char (__fastcall*)(void*))vt[9])(command)) {
        ((void* (__fastcall*)(void*,unsigned))vt[0])(command,1);return 0;
    }
    return ((unsigned char (__fastcall*)(void*,void*,unsigned char))(g_base+0x2250b00))(client,command,0)?1:0;
    } catch(...) {return 0;}
}
int NativeAdapter_LifecycleDiagnosticStart(void) {return NativeAdapter_CampaignResume();}
int NativeAdapter_LifecycleDiagnosticResign(void* handler) {
    try {
    if(!NativeAdapter_GroupReady(NG_CONSOLE) || g_sha!="7dc947be34970da1e1c787bcddbe7f62b610ff258aebf8f06aa8b348f3a031d5" || handler!=g_base+0x27dc10)return 0;
    DWORD bytes=NativeFunctionBytes(0x27dc10,4096);const BYTE* disk=bytes?FileAt(0x27dc10,bytes):nullptr;std::vector<BYTE> actual(bytes);
    return disk && Read(handler,actual.data(),bytes) && !memcmp(actual.data(),disk,bytes);
    } catch(...) {return 0;}
}
int NativeAdapter_LifecycleDiagnosticBinding(void* handler,void** destructor) {
    if(!destructor)return 0;*destructor=nullptr;
    if(!NativeAdapter_GroupReady(NG_VAR64) || !NativeAdapter_GroupReady(NG_CONSOLE) ||
       g_sha!="7dc947be34970da1e1c787bcddbe7f62b610ff258aebf8f06aa8b348f3a031d5")return 0;
    uintptr_t value=(uintptr_t)handler-(uintptr_t)g_base;if(value>MAXDWORD)return 0;
    DWORD rva=(DWORD)value;const BYTE* disk=FileAt(rva,1133);BYTE actual[1133];
    if(!disk || !Execute(rva) || !Read(handler,actual,sizeof(actual)) || memcmp(actual,disk,sizeof(actual)))return 0;
    auto call=[&](DWORD at)->DWORD {int delta=0;if(at>1128 || disk[at]!=0xe8)return 0;memcpy(&delta,disk+at+1,4);return rva+at+5+delta;};
    DWORD dtor=call(0x425);BYTE cleanup[221];const BYTE* cleanupDisk=FileAt(dtor,sizeof(cleanup));
    if(call(0x19f)!=NativeAdapter_Symbol(NSY_SAVEINFO_INIT) || call(0x318)!=NativeAdapter_Symbol(NSY_LOAD_SAVEFILE) ||
       !dtor || dtor!=call(0x42f) || dtor!=call(0x43c) || !Execute(dtor) || !cleanupDisk ||
       !Read(g_base+dtor,cleanup,sizeof(cleanup)) || memcmp(cleanup,cleanupDisk,sizeof(cleanup)))return 0;
    BYTE ctor[210];const BYTE* ctorDisk=FileAt(NativeAdapter_Symbol(NSY_SAVEINFO_INIT),sizeof(ctor));
    if(!ctorDisk || !Read(g_base+NativeAdapter_Symbol(NSY_SAVEINFO_INIT),ctor,sizeof(ctor)) || memcmp(ctor,ctorDisk,sizeof(ctor)))return 0;
    *destructor=g_base+dtor;return 1;
}
void* NativeAdapter_ObservationLoadTarget(void) {
    DWORD rva=0;
    if(NativeAdapter_GroupReady(NG_VAR64))rva=NativeAdapter_Symbol(NSY_LOAD_SAVEFILE);
    else if(AgentVersionNew(g_sha.c_str()) && NativeAdapter_GroupReady(NG_DIAG))rva=AgentLoadTarget(g_sha.c_str());
    if(!rva)return nullptr;
    const BYTE* disk=rva?FileAt(rva,1147):nullptr;
    BYTE actual[1147];
    const BYTE head[]={0x48,0x89,0x5c,0x24,0x10,0x48,0x89,0x74,0x24,0x18};
    const BYTE result[]={0x41,0x0f,0xb6,0xc4};
    if(!disk || !Execute(rva) || memcmp(disk,head,sizeof(head)) ||
       memcmp(disk+1115,result,sizeof(result)) || disk[1146]!=0xc3 ||
       !Read(g_base+rva,actual,sizeof(actual)) || memcmp(actual,disk,sizeof(actual)))return nullptr;
    return g_base+rva;
}
int NativeAdapter_ReadPlayerCountry(unsigned int* country) {
    if(!country)return APC_UNREADABLE;*country=0;
    if(!InterlockedCompareExchange(&g_prepared,0,0))return APC_BINDING_UNAVAILABLE;
    NativeReadScope rs;try {return ReadPlayerCountry(*country);}catch(...) {return APC_UNREADABLE;}
}
int NativeAdapter_GroupReady(int group) {return InterlockedCompareExchange(&g_prepared,0,0) && group>=0 && group<NG_COUNT && g_groupReady[group]?1:0;}
unsigned int NativeAdapter_Symbol(int symbol) {return symbol>=0 && symbol<NSY_COUNT && NativeAdapter_GroupReady(kSymbolSpecs[symbol].group)?g_symbolValues[symbol]:0;}
unsigned int NativeAdapter_Field(int field) {return field>=0 && field<NFL_COUNT && NativeAdapter_GroupReady(kFieldSpecs[field].group)?g_fieldValues[field]:0;}
const char* NativeAdapter_GroupDiagnostic(int group) {return group>=0 && group<NG_COUNT?(g_groupReason[group].empty()?"SYMBOLS_NOT_INITIALIZED":g_groupReason[group].c_str()):"GROUP_UNKNOWN";}
int NativeAdapter_RegistryReady(void) {return InterlockedCompareExchange(&g_prepared,0,0) && g_scriptReady;}
unsigned int NativeAdapter_RegistryRva(unsigned int symbol) {return NativeAdapter_RegistryReady() && symbol<NS_SYMBOL_COUNT?g_scriptValues[symbol]:0;}
unsigned int NativeAdapter_StaticTokenCount(void) {return NativeAdapter_RegistryReady()?g_staticTokenCount:0;}
const char* NativeAdapter_RegistryDiagnostic(void) {return g_scriptReason.c_str();}
const char* NativeAdapter_Diagnostic(void) {return g_reason.c_str();}
void NativeAdapter_Report(const char* name,int available,const char* reason) {
    if(!name || !reason || g_log.empty())return;
    AcquireSRWLockExclusive(&g_logLock);
    auto it=g_status.find(name);
    if(it==g_status.end() || it->second.available!=!!available || it->second.reason!=reason) {
        g_status[name]={!!available,reason};
        Append(std::string(available?"[function:available] ":"[function:unavailable] ")+name+" : "+reason);
    }
    ReleaseSRWLockExclusive(&g_logLock);
}

int NativeAdapter_DiplomacyReady(void){NativeReadScope rs;try{return DiplomacyBindings()?1:0;}catch(...){return 0;}}
int NativeAdapter_DiplomacyImprove(unsigned target){NativeReadScope rs;try{PoliticsView current;if(!PoliticsCurrent(current))return 0;return DiplomacyImprove(target);}catch(...){return 0;}}
int NativeAdapter_DiplomacyImproved(unsigned target){NativeReadScope rs;try{return DiplomacyImproved(target);}catch(...){return -1;}}

int NativeAdapter_DiplomacyStopReady(void){NativeReadScope rs;try{return DiplomacyStopBindings()?1:0;}catch(...){return 0;}}
int NativeAdapter_DiplomacyStop(unsigned target){NativeReadScope rs;try{PoliticsView current;if(!PoliticsCurrent(current))return 0;return DiplomacyStop(target);}catch(...){return 0;}}
int NativeAdapter_DiplomacyStopped(unsigned target){NativeReadScope rs;try{return DiplomacyStopped(target);}catch(...){return -1;}}

void* NativeAdapter_DiplomaticObserverTarget(void){NativeReadScope rs;try{return MilitaryAccessObserverTarget();}catch(...){return nullptr;}}
void NativeAdapter_DiplomaticObserverReady(int ready){g_militaryObserverReady=ready==1;}
void NativeAdapter_DiplomacyWorld(unsigned long long world){MilitaryAccessSetWorld(world);}
int NativeAdapter_ReadDiplomaticEvent(void* action,NativeDiplomaticEvent* out){if(!out)return 0;NativeReadScope rs;try{return MilitaryAccessEventRead(action,*out)?1:0;}catch(...){return 0;}}
void NativeAdapter_RecordDiplomaticEvent(const NativeDiplomaticEvent* event,unsigned long long world,int raw){if(event)MilitaryAccessEventRecord(*event,world,raw);}
int NativeAdapter_MilitaryAccessRequest(unsigned target,unsigned long long world){NativeReadScope rs;try{PoliticsView current;if(!PoliticsCurrent(current))return 0;return MilitaryAccessRequest(target,world);}catch(...){return 0;}}
int NativeAdapter_MilitaryAccessRequested(unsigned target,unsigned long long world){NativeReadScope rs;try{return MilitaryAccessRequested(target,world);}catch(...){return -1;}}

int NativeAdapter_AirTraining(unsigned long long id,unsigned enabled){NativeReadScope rs;try{return AirTraining(id,enabled);}catch(...){return 0;}}
int NativeAdapter_AirTrained(unsigned long long id,unsigned enabled){NativeReadScope rs;try{return AirTrained(id,enabled);}catch(...){return -1;}}

int NativeAdapter_AirRegionOptions(const char* path,unsigned long long id){NativeReadScope rs;try{return AirRegionOptions(path,id)?1:0;}catch(...){return 0;}}
int NativeAdapter_AirAssignRegion(unsigned long long id,unsigned region){NativeReadScope rs;try{return AirAssignRegion(id,region);}catch(...){return 0;}}
int NativeAdapter_AirAssignedRegion(unsigned long long id,unsigned region){NativeReadScope rs;try{return AirAssignedRegion(id,region);}catch(...){return -1;}}
int NativeAdapter_AirSetMission(unsigned long long id,unsigned mission,unsigned enabled){NativeReadScope rs;try{return AirSetMission(id,mission,enabled);}catch(...){return 0;}}
int NativeAdapter_AirMissionSelected(unsigned long long id,unsigned mission,unsigned enabled){NativeReadScope rs;try{return AirMissionSelected(id,mission,enabled);}catch(...){return -1;}}

int NativeAdapter_NavyRegionOptions(const char* p,unsigned long long id){NativeReadScope rs;try{return NavyRegionOptions(p,id)?1:0;}catch(...){return 0;}}
int NativeAdapter_NavyAddRegion(unsigned long long id,unsigned target){NativeReadScope rs;try{return NavyAddRegion(id,target);}catch(...){return 0;}}
int NativeAdapter_NavyRegionAdded(unsigned long long id,unsigned target){NativeReadScope rs;try{return NavyRegionAdded(id,target);}catch(...){return -1;}}
int NativeAdapter_NavySetType(unsigned long long id,unsigned mission){NativeReadScope rs;try{return NavySetType(id,mission);}catch(...){return 0;}}
int NativeAdapter_NavyTypeSet(unsigned long long id,unsigned mission){NativeReadScope rs;try{return NavyTypeSet(id,mission);}catch(...){return -1;}}

int NativeAdapter_NavyReturnHome(unsigned long long id){NativeReadScope rs;try{return NavyReturnHome(id);}catch(...){return 0;}}
int NativeAdapter_NavyReturnIssued(unsigned long long id){NativeReadScope rs;try{return NavyReturnIssued(id);}catch(...){return -1;}}

void* NativeAdapter_DecisionObserverTarget(void){NativeReadScope rs;try{return DecisionObserverTarget();}catch(...){return nullptr;}}
void NativeAdapter_DecisionObserverReady(int ready){g_decisionObserverReady=ready==1;}
void NativeAdapter_DecisionWorld(unsigned long long world){DecisionSetWorld(world);}
int NativeAdapter_ReadDecisionEvent(void* command,unsigned* country,unsigned long long* object){uintptr_t value=0;if(!country||!object)return 0;NativeReadScope rs;bool ok=DecisionEventRead(command,*country,value);*object=value;return ok?1:0;}
void NativeAdapter_RecordDecisionEvent(unsigned country,unsigned long long object,unsigned long long world){DecisionRecord(country,(uintptr_t)object,world);}
int NativeAdapter_DecisionDescribe(const char* path,unsigned id){NativeReadScope rs;try{return DecisionDescribe(path,id)?1:0;}catch(...){return 0;}}
int NativeAdapter_DecisionSelect(unsigned id,unsigned long long world){NativeReadScope rs;try{return DecisionSelect(id,world);}catch(...){return 0;}}
int NativeAdapter_DecisionSelected(unsigned id,unsigned long long world){NativeReadScope rs;try{return DecisionSelected(id,world);}catch(...){return -1;}}

int NativeAdapter_WarJustificationOptions(const char* path,unsigned target){NativeReadScope rs;try{return WarJustificationOptions(path,target)?1:0;}catch(...){return 0;}}
int NativeAdapter_WarJustifyState(unsigned target,unsigned state){NativeReadScope rs;try{return WarJustifyState(target,state);}catch(...){return 0;}}
int NativeAdapter_WarJustificationStarted(unsigned target){NativeReadScope rs;try{return WarJustificationStarted(target);}catch(...){return -1;}}
int NativeAdapter_WarCancelJustification(unsigned target){NativeReadScope rs;try{return WarCancelJustification(target);}catch(...){return 0;}}
int NativeAdapter_WarJustificationCancelled(unsigned target){NativeReadScope rs;try{return WarJustificationCancelled(target);}catch(...){return -1;}}

int NativeAdapter_PlanAssign(unsigned long long unit,unsigned order){NativeReadScope rs;try{return PlanAssign(unit,order);}catch(...){return 0;}}
int NativeAdapter_PlanAssigned(unsigned long long unit){NativeReadScope rs;try{return PlanAssigned(unit);}catch(...){return -1;}}

int NativeAdapter_DeclarationOptions(const char* path,unsigned target,unsigned long long world,unsigned long long revision){NativeReadScope rs;try{return DeclarationOptions(path,target,world,revision);}catch(...){return 0;}}
int NativeAdapter_DeclareWar(unsigned target,unsigned index,unsigned long long world,unsigned long long revision){NativeReadScope rs;try{return DeclarationSend(target,index,world,revision);}catch(...){return 0;}}
int NativeAdapter_WarDeclared(unsigned target){NativeReadScope rs;try{return DeclarationCompleted(target);}catch(...){return -1;}}

int NativeAdapter_OffensiveCreateSelected(unsigned army,unsigned choice,unsigned long long world,unsigned long long revision,const unsigned long long* units,unsigned count){
    if(!units||!count||count>4096)return 0;NativeReadScope rs;try{std::vector<uint64_t> selected(units,units+count);return OffensiveCreate(army,choice,world,revision,&selected);}catch(...){return 0;}
}
int NativeAdapter_ResearchCloseScreen(void){NativeReadScope rs;try{return ResearchCloseScreen()?1:0;}catch(...){return 0;}}
int NativeAdapter_ResearchScreenClosed(void){NativeReadScope rs;try{return ResearchScreenClosed();}catch(...){return -1;}}
int NativeAdapter_EventsDismissPopup(unsigned id){NativeReadScope rs;try{return EventsDismissPopup(id)?1:0;}catch(...){return 0;}}
int NativeAdapter_EventsDismissedPopup(unsigned id){NativeReadScope rs;try{return EventsDismissedPopup(id);}catch(...){return -1;}}
int NativeAdapter_EventsAcceptPopup(unsigned id){NativeReadScope rs;try{return EventsAcceptPopup(id)?1:0;}catch(...){return 0;}}
int NativeAdapter_ConstructionCancel(unsigned queueIndex,unsigned count){NativeReadScope rs;try{return ConstructionCancel(queueIndex,count);}catch(...){return 0;}}
int NativeAdapter_ConstructionCancelled(unsigned queueIndex,unsigned count){NativeReadScope rs;try{return ConstructionCancelled(queueIndex,count);}catch(...){return -1;}}
int NativeAdapter_DivisionOptions(const char* path,unsigned long long unit,unsigned long long id,
                                   unsigned long long world,unsigned long long revision) {
#ifdef HOI4_EXPERIMENTAL_DIVISION_COMMANDS
    NativeReadScope rs;
    try {return DivisionOptions(path,unit,id,world,revision)?1:0;} catch (...) {return 0;}
#else
    return 0;
#endif
}
int NativeAdapter_DivisionSubmit(unsigned long long unit,unsigned long long id,unsigned long long world,
                                  unsigned long long revision,const char* name,unsigned size,
                                  unsigned entry,unsigned medal,long long limit) {
#ifdef HOI4_EXPERIMENTAL_DIVISION_COMMANDS
    NativeReadScope rs;
    try {return DivisionSubmit(unit,id,world,revision,name,size,entry,medal,limit);} catch (...) {return 0;}
#else
    return 0;
#endif
}
int NativeAdapter_DivisionConfirmed(unsigned long long unit,int rename) {
#ifdef HOI4_EXPERIMENTAL_DIVISION_COMMANDS
    NativeReadScope rs;
    try {return rename?DivisionRenameCheck(unit):DivisionMedalCheck(unit);} catch (...) {return -1;}
#else
    return -1;
#endif
}
int NativeAdapter_UnitDisband(unsigned long long unit){NativeReadScope rs;try{return UnitDisbandSubmit(unit);}catch(...){return 0;}}
int NativeAdapter_UnitDisbanded(unsigned long long unit){NativeReadScope rs;try{return UnitDisbandCheck(unit);}catch(...){return -1;}}
int NativeAdapter_UnitChangeTemplate(unsigned long long unit,unsigned templateIndex){NativeReadScope rs;try{return UnitChangeTemplateSubmit(unit,templateIndex);}catch(...){return 0;}}
int NativeAdapter_UnitTemplateChanged(unsigned long long unit,unsigned templateIndex){NativeReadScope rs;try{return UnitChangeTemplateCheck(unit,templateIndex);}catch(...){return -1;}}
int NativeAdapter_FallbackCreate(unsigned armyIndex,const unsigned* provinces,unsigned count,unsigned* ordersBefore){NativeReadScope rs;try{return FallbackCreateSubmit(armyIndex,provinces,count,ordersBefore);}catch(...){return 0;}}
int NativeAdapter_FallbackCreated(unsigned armyIndex,unsigned ordersBefore){NativeReadScope rs;try{return FallbackCreatedCheck(armyIndex,ordersBefore);}catch(...){return -1;}}
int NativeAdapter_AreaDefenseCreate(unsigned armyIndex,unsigned settingsMask,const unsigned* states,unsigned count,unsigned* ordersBefore){NativeReadScope rs;try{return AreaDefenseCreateSubmit(armyIndex,settingsMask,states,count,ordersBefore);}catch(...){return 0;}}
int NativeAdapter_AreaDefenseCreated(unsigned armyIndex,unsigned ordersBefore){NativeReadScope rs;try{return AreaDefenseCreatedCheck(armyIndex,ordersBefore);}catch(...){return -1;}}
int NativeAdapter_PoliticsSelectIdea(unsigned id){NativeReadScope rs;try{return PoliticsSelectIdea(id);}catch(...){return 0;}}
int NativeAdapter_PoliticsIdeaSelected(unsigned id){NativeReadScope rs;try{return PoliticsIdeaSelected(id);}catch(...){return -1;}}
int NativeAdapter_PoliticsReplaceIdea(unsigned packed){NativeReadScope rs;try{return PoliticsReplaceIdea(packed);}catch(...){return 0;}}
int NativeAdapter_PoliticsIdeaReplaced(unsigned packed){NativeReadScope rs;try{return PoliticsIdeaReplaced(packed);}catch(...){return -1;}}
int NativeAdapter_DoctrineUnlockGrand(unsigned grandId){NativeReadScope rs;try{return DoctrineUnlockGrand(grandId);}catch(...){return 0;}}
int NativeAdapter_DoctrineGrandUnlocked(unsigned grandId){NativeReadScope rs;try{return DoctrineGrandUnlocked(grandId);}catch(...){return -1;}}
int NativeAdapter_DoctrineUnlockSub(unsigned packed){NativeReadScope rs;try{return DoctrineUnlockSub(packed);}catch(...){return 0;}}
int NativeAdapter_DoctrineSubUnlocked(unsigned packed){NativeReadScope rs;try{return DoctrineSubUnlocked(packed);}catch(...){return -1;}}
int NativeAdapter_ProductionSetMio(unsigned packed){NativeReadScope rs;try{return ProductionSetMio(packed);}catch(...){return 0;}}
int NativeAdapter_ProductionMioApplied(unsigned packed){NativeReadScope rs;try{return ProductionMioApplied(packed);}catch(...){return -1;}}
int NativeAdapter_ResearchHasIdleSlot(void){NativeReadScope rs;try{return ResearchHasIdleSlot();}catch(...){return -1;}}
int NativeAdapter_ResearchAutoClose(int onlyWhenFull){NativeReadScope rs;try{return ResearchAutoClose(onlyWhenFull);}catch(...){return 0;}}
int NativeAdapter_ResearchAssignScientist(unsigned facility,unsigned scientist){NativeReadScope rs;try{return SpecialProjectsAssignScientist(facility,scientist);}catch(...){return 0;}}
int NativeAdapter_ResearchScientistAssigned(unsigned facility,unsigned scientist){NativeReadScope rs;try{return SpecialProjectsScientistAssigned(facility,scientist);}catch(...){return -1;}}
int NativeAdapter_LeaderRecruit(unsigned leaderType,unsigned* countBefore){NativeReadScope rs;try{return LeaderRecruitSubmit(leaderType,countBefore);}catch(...){return 0;}}
int NativeAdapter_LeaderRecruited(unsigned leaderType,unsigned countBefore){NativeReadScope rs;try{return LeaderRecruitedCheck(leaderType,countBefore);}catch(...){return -1;}}
int NativeAdapter_MapJson(const char* path){if(!path)return 0;NativeReadScope rs;try{return MapJson(path)?1:0;}catch(...){return 0;}}
int NativeAdapter_LocalizeJson(const char* requestPath,const char* outputPath){if(!requestPath||!outputPath)return 0;NativeReadScope rs;try{return LocalizeJson(requestPath,outputPath)?1:0;}catch(...){return 0;}}
int NativeAdapter_DiplomacyCallAlly(unsigned allyCountryId,unsigned enemyCountryId){NativeReadScope rs;try{return DiplomacyCallAlly(allyCountryId,enemyCountryId);}catch(...){return 0;}}
int NativeAdapter_DiplomacyCallAllyConfirmed(unsigned allyCountryId,unsigned enemyCountryId){NativeReadScope rs;try{return DiplomacyCallAllyConfirmed(allyCountryId,enemyCountryId);}catch(...){return -1;}}
int NativeAdapter_FocusDescribe(const char* path,unsigned index){if(!path)return 0;NativeReadScope rs;try{return FocusDescribeJson(path,index)?1:0;}catch(...){return 0;}}
int NativeAdapter_WorldJson(const char* path){if(!path)return 0;NativeReadScope rs;try{return WorldJson(path)?1:0;}catch(...){return 0;}}
int NativeAdapter_MarketAid1201Ready(void){NativeReadScope rs;try{return MarketAid1201Ready()?1:0;}catch(...){return 0;}}
int NativeAdapter_MarketJson(const char* path,unsigned long long world,unsigned long long revision){if(!path)return 0;NativeReadScope rs;try{return MarketJson(path,world,revision)?1:0;}catch(...){return 0;}}
int NativeAdapter_DiplomacySendAttache(unsigned targetId,unsigned modeFlag){NativeReadScope rs;try{return DiplomacySendAttache(targetId,modeFlag);}catch(...){return 0;}}
int NativeAdapter_DiplomacySendAttacheConfirmed(unsigned targetId,unsigned modeFlag){NativeReadScope rs;try{return DiplomacySendAttacheConfirmed(targetId,modeFlag);}catch(...){return -1;}}
int NativeAdapter_MarketRequestAccess(unsigned targetId,unsigned modeFlag){NativeReadScope rs;try{return MarketRequestAccess(targetId,modeFlag);}catch(...){return 0;}}
int NativeAdapter_MarketRequestAccessConfirmed(unsigned targetId,unsigned modeFlag){NativeReadScope rs;try{return MarketRequestAccessConfirmed(targetId,modeFlag);}catch(...){return -1;}}
int NativeAdapter_DiplomacyRequestLendLease(unsigned donorId,unsigned archIndex){NativeReadScope rs;try{return DiplomacyRequestLendLease(donorId,archIndex);}catch(...){return 0;}}
int NativeAdapter_DiplomacyRequestLendLeaseConfirmed(unsigned donorId,unsigned archIndex){NativeReadScope rs;try{return DiplomacyRequestLendLeaseConfirmed(donorId,archIndex);}catch(...){return -1;}}
int NativeAdapter_MarketPurchase(unsigned offerIndex,unsigned packedCivAndAmount,unsigned long long world,unsigned long long revision){NativeReadScope rs;try{return MarketPurchase(offerIndex,packedCivAndAmount,world,revision);}catch(...){return 0;}}
int NativeAdapter_MarketPurchaseConfirmed(void){NativeReadScope rs;try{return MarketPurchaseConfirmed();}catch(...){return -1;}}
int NativeAdapter_EquipmentDesigner1201Ready(void){NativeReadScope rs;try{return EquipmentDesigner1201Ready()?1:0;}catch(...){return 0;}}
int NativeAdapter_EquipmentDesignerJson(const char* path,unsigned long long world,unsigned long long revision){if(!path)return 0;NativeReadScope rs;try{return EquipmentDesignerJson(path,world,revision)?1:0;}catch(...){return 0;}}
int NativeAdapter_EquipmentCreateVariant(const char* specPath,const char* resultPath,int previewOnly,unsigned* variantsBefore){if(!specPath)return 0;NativeReadScope rs;try{return EquipmentCreateVariantSubmit(specPath,resultPath,previewOnly,variantsBefore);}catch(...){return 0;}}
int NativeAdapter_EquipmentVariantCreated(unsigned variantsBefore){NativeReadScope rs;try{return EquipmentVariantCreatedCheck(variantsBefore);}catch(...){return -1;}}
int NativeAdapter_PeaceSelectPuppet(unsigned target,unsigned state,unsigned long long world,unsigned long long revision){NativeReadScope rs;try{return PeaceSelectPuppet(target,state,world,revision);}catch(...){return 0;}}
int NativeAdapter_Occupation1201Ready(void){NativeReadScope rs;try{return Occupation1201Ready()?1:0;}catch(...){return 0;}}
int NativeAdapter_OccupationJson(const char* path,unsigned long long world,unsigned long long revision){if(!path)return 0;NativeReadScope rs;try{return OccupationJson(path,world,revision)?1:0;}catch(...){return 0;}}
int NativeAdapter_OccupationSetLaw(unsigned targetCountryId,unsigned lawIndex){NativeReadScope rs;try{return OccupationSetLaw(targetCountryId,lawIndex);}catch(...){return 0;}}
int NativeAdapter_OccupationLawSetCheck(void){NativeReadScope rs;try{return OccupationLawSetCheck();}catch(...){return -1;}}
int NativeAdapter_OccupationSetGarrisonTemplate(unsigned targetCountryId,unsigned templateIndex){NativeReadScope rs;try{return OccupationSetGarrisonTemplate(targetCountryId,templateIndex);}catch(...){return 0;}}
int NativeAdapter_OccupationGarrisonTemplateSetCheck(void){NativeReadScope rs;try{return OccupationGarrisonTemplateSetCheck();}catch(...){return -1;}}
int NativeAdapter_MioTraits1201Ready(void){NativeReadScope rs;try{return MioTraits1201Ready()?1:0;}catch(...){return 0;}}
int NativeAdapter_MioObserveJson(const char* path,unsigned long long world,unsigned long long revision){if(!path)return 0;NativeReadScope rs;try{return MioObserveJson(path,world,revision)?1:0;}catch(...){return 0;}}
int NativeAdapter_MioUnlockTrait(unsigned mioIndex,unsigned traitIndex){NativeReadScope rs;try{return MioUnlockTrait(mioIndex,traitIndex);}catch(...){return 0;}}
int NativeAdapter_MioTraitUnlockedCheck(void){NativeReadScope rs;try{return MioTraitUnlockedCheck();}catch(...){return -1;}}
int NativeAdapter_SpecialProjectStart1201Ready(void){NativeReadScope rs;try{return SpecialProjectStart1201Ready()?1:0;}catch(...){return 0;}}
int NativeAdapter_ResearchStartSpecialProject(unsigned facilityId,unsigned projectIndex){NativeReadScope rs;try{return ResearchStartSpecialProject(facilityId,projectIndex);}catch(...){return 0;}}
int NativeAdapter_ResearchSpecialProjectStartedCheck(void){NativeReadScope rs;try{return ResearchSpecialProjectStartedCheck();}catch(...){return -1;}}
int NativeAdapter_Intelligence1201Ready(void){NativeReadScope rs;try{return Intelligence1201Ready()?1:0;}catch(...){return 0;}}
int NativeAdapter_IntelligenceJson(const char* path,unsigned long long world,unsigned long long revision){if(!path)return 0;NativeReadScope rs;try{return IntelligenceJson(path,world,revision)?1:0;}catch(...){return 0;}}
int NativeAdapter_IntelligenceCreateAgency(void){NativeReadScope rs;try{return IntelligenceCreateAgency();}catch(...){return 0;}}
int NativeAdapter_IntelligenceAgencyCreatedCheck(void){NativeReadScope rs;try{return IntelligenceAgencyCreatedCheck();}catch(...){return -1;}}
int NativeAdapter_IntelligenceUpgradeAgency(unsigned upgradeIndex){NativeReadScope rs;try{return IntelligenceUpgradeAgency(upgradeIndex);}catch(...){return 0;}}
int NativeAdapter_IntelligenceAgencyUpgradedCheck(void){NativeReadScope rs;try{return IntelligenceAgencyUpgradedCheck();}catch(...){return -1;}}
int NativeAdapter_IntelligenceRecruitOperative(unsigned candIndex,unsigned* opsBefore){NativeReadScope rs;try{return IntelligenceRecruitOperative(candIndex,opsBefore);}catch(...){return 0;}}
int NativeAdapter_IntelligenceOperativeRecruitedCheck(unsigned opsBefore){NativeReadScope rs;try{return IntelligenceOperativeRecruitedCheck(opsBefore);}catch(...){return -1;}}
int NativeAdapter_IntelligenceAssignOperativeMission(unsigned long long opRef,unsigned packedMissionAndTarget){NativeReadScope rs;try{return IntelligenceAssignOperativeMission(opRef,packedMissionAndTarget);}catch(...){return 0;}}
int NativeAdapter_IntelligenceOperativeMissionAssignedCheck(void){NativeReadScope rs;try{return IntelligenceOperativeMissionAssignedCheck();}catch(...){return -1;}}
int NativeAdapter_IntelligenceStartOperation(const char* specPath,unsigned* opsBefore){if(!specPath)return 0;NativeReadScope rs;try{return IntelligenceStartOperation(specPath,opsBefore);}catch(...){return 0;}}
int NativeAdapter_IntelligenceOperationStartedCheck(unsigned opsBefore){NativeReadScope rs;try{return IntelligenceOperationStartedCheck(opsBefore);}catch(...){return -1;}}
int NativeAdapter_InvasionParadrop1201Ready(void){NativeReadScope rs;try{return InvasionParadrop1201Ready()?1:0;}catch(...){return 0;}}
int NativeAdapter_NavalInvasionCreate(unsigned armyIndex,unsigned originProv,const char* specPath){if(!specPath)return 0;NativeReadScope rs;try{return NavalInvasionCreateStart(armyIndex,originProv,specPath);}catch(...){return 0;}}
int NativeAdapter_ParadropCreate(unsigned armyIndex,unsigned originProv,const char* specPath){if(!specPath)return 0;NativeReadScope rs;try{return ParadropCreateStart(armyIndex,originProv,specPath);}catch(...){return 0;}}
int NativeAdapter_InvasionOrParadropStep(void){NativeReadScope rs;try{return InvasionOrParadropStep();}catch(...){return -1;}}
int NativeAdapter_PeaceSelectAction(unsigned param,unsigned stackableCode,unsigned long long world,unsigned long long revision){NativeReadScope rs;try{return PeaceSelectAction(param,stackableCode,world,revision);}catch(...){return 0;}}
int NativeAdapter_Autonomy1201Ready(void){NativeReadScope rs;try{return Autonomy1201Ready()?1:0;}catch(...){return 0;}}
int NativeAdapter_PoliticsChangeSubjectAutonomy(unsigned subjectCid,unsigned actionKind){NativeReadScope rs;try{return PoliticsChangeSubjectAutonomy(subjectCid,actionKind);}catch(...){return 0;}}
int NativeAdapter_PoliticsSubjectAutonomyChangedCheck(void){NativeReadScope rs;try{return PoliticsSubjectAutonomyChangedCheck();}catch(...){return -1;}}
int NativeAdapter_IntelligenceSetDecryption(unsigned targetCid,unsigned enable){NativeReadScope rs;try{return IntelligenceSetDecryption(targetCid,enable);}catch(...){return 0;}}
int NativeAdapter_IntelligenceDecryptionSetCheck(void){NativeReadScope rs;try{return IntelligenceDecryptionSetCheck();}catch(...){return -1;}}
int NativeAdapter_IntelligenceActivateDecryption(unsigned targetCid){NativeReadScope rs;try{return IntelligenceActivateDecryption(targetCid);}catch(...){return 0;}}
int NativeAdapter_IntelligenceDecryptionActivatedCheck(void){NativeReadScope rs;try{return IntelligenceDecryptionActivatedCheck();}catch(...){return -1;}}
int NativeAdapter_Plan1CombatProd1201Ready(void){NativeReadScope rs;try{return (Ability1201Ready()||CancelTraining1201Ready()||TemplateDuplicate1201Ready()||LeaderTrait1201Ready()||ProdSwapConvert1201Ready()||MioPolicy1201Ready())?1:0;}catch(...){return 0;}}
int NativeAdapter_MilitaryActivateAbility(unsigned leaderIdx,unsigned abilityPacked){NativeReadScope rs;try{return MilitaryActivateAbility(leaderIdx,abilityPacked);}catch(...){return 0;}}
int NativeAdapter_MilitaryAbilityActivatedCheck(void){NativeReadScope rs;try{return MilitaryAbilityActivatedCheck();}catch(...){return -1;}}
int NativeAdapter_MilitaryCancelTraining(unsigned conveyorIdx,unsigned lineIdxPlusOne){NativeReadScope rs;try{return MilitaryCancelTraining(conveyorIdx,lineIdxPlusOne);}catch(...){return 0;}}
int NativeAdapter_MilitaryTrainingCancelledCheck(void){NativeReadScope rs;try{return MilitaryTrainingCancelledCheck();}catch(...){return -1;}}
int NativeAdapter_MilitaryTemplateDuplicate(unsigned srcTemplateIdx){NativeReadScope rs;try{return MilitaryTemplateDuplicate(srcTemplateIdx);}catch(...){return 0;}}
int NativeAdapter_MilitaryTemplateDuplicatedCheck(void){NativeReadScope rs;try{return MilitaryTemplateDuplicatedCheck();}catch(...){return -1;}}
int NativeAdapter_MilitaryLeaderLearnTrait(unsigned leaderIdx,unsigned traitPoolIdx){NativeReadScope rs;try{return MilitaryLeaderLearnTrait(leaderIdx,traitPoolIdx);}catch(...){return 0;}}
int NativeAdapter_MilitaryLeaderTraitLearnedCheck(void){NativeReadScope rs;try{return MilitaryLeaderTraitLearnedCheck();}catch(...){return -1;}}
int NativeAdapter_ProductionSwapVariant(unsigned lineIdx,unsigned variantChoiceIdx){NativeReadScope rs;try{return ProductionSwapVariant(lineIdx,variantChoiceIdx);}catch(...){return 0;}}
int NativeAdapter_ProductionVariantSwappedCheck(void){NativeReadScope rs;try{return ProductionVariantSwappedCheck();}catch(...){return -1;}}
int NativeAdapter_ProductionSetConversion(unsigned lineIdx,unsigned enable){NativeReadScope rs;try{return ProductionSetConversion(lineIdx,enable);}catch(...){return 0;}}
int NativeAdapter_ProductionConversionSetCheck(void){NativeReadScope rs;try{return ProductionConversionSetCheck();}catch(...){return -1;}}
int NativeAdapter_MioSetPolicy(unsigned mioIdx,unsigned policyIdxOrReset){NativeReadScope rs;try{return MioSetPolicy(mioIdx,policyIdxOrReset);}catch(...){return 0;}}
int NativeAdapter_MioPolicySetCheck(void){NativeReadScope rs;try{return MioPolicySetCheck();}catch(...){return -1;}}
int NativeAdapter_Plan1NavyAirCon1201Ready(void){NativeReadScope rs;try{return (NavyExt1201Ready()||NavalProd1201Ready()||AirLifecycle1201Ready()||ProvAndRailCon1201Ready())?1:0;}catch(...){return 0;}}
int NativeAdapter_NavySetEngagement(unsigned long long tfId,unsigned rule){NativeReadScope rs;try{return NavySetEngagement(tfId,rule);}catch(...){return 0;}}
int NativeAdapter_NavyEngagementSetCheck(void){NativeReadScope rs;try{return NavyEngagementSetCheck();}catch(...){return -1;}}
int NativeAdapter_NavySetRepairMode(unsigned long long tfId,unsigned packedSplitAndPrio){NativeReadScope rs;try{return NavySetRepairMode(tfId,packedSplitAndPrio);}catch(...){return 0;}}
int NativeAdapter_NavyRepairModeSetCheck(void){NativeReadScope rs;try{return NavyRepairModeSetCheck();}catch(...){return -1;}}
int NativeAdapter_ProductionCreateNaval(unsigned variantChoiceIdx){NativeReadScope rs;try{return ProductionCreateNaval(variantChoiceIdx);}catch(...){return 0;}}
int NativeAdapter_ProductionNavalCreatedCheck(void){NativeReadScope rs;try{return ProductionNavalCreatedCheck();}catch(...){return -1;}}
int NativeAdapter_ProductionAssignDockyards(unsigned lineIdx,unsigned desired){NativeReadScope rs;try{return ProductionAssignDockyards(lineIdx,desired);}catch(...){return 0;}}
int NativeAdapter_ProductionDockyardsAssignedCheck(void){NativeReadScope rs;try{return ProductionDockyardsAssignedCheck();}catch(...){return -1;}}
int NativeAdapter_NavyRefitShip(unsigned long long tfId,unsigned packedShipAndVariant){NativeReadScope rs;try{return NavyRefitShip(tfId,packedShipAndVariant);}catch(...){return 0;}}
int NativeAdapter_NavyRefitShipCheck(void){NativeReadScope rs;try{return NavyRefitShipCheck();}catch(...){return -1;}}
int NativeAdapter_AirDeployWing(unsigned stateId,unsigned packedCountAndVariant){NativeReadScope rs;try{return AirDeployWing(stateId,packedCountAndVariant);}catch(...){return 0;}}
int NativeAdapter_AirWingDeployedCheck(void){NativeReadScope rs;try{return AirWingDeployedCheck();}catch(...){return -1;}}
int NativeAdapter_AirRebaseWing(unsigned long long wingId,unsigned targetStateId){NativeReadScope rs;try{return AirRebaseWing(wingId,targetStateId);}catch(...){return 0;}}
int NativeAdapter_AirWingRebasedCheck(void){NativeReadScope rs;try{return AirWingRebasedCheck();}catch(...){return -1;}}
int NativeAdapter_AirDisbandWing(unsigned long long wingId){NativeReadScope rs;try{return AirDisbandWing(wingId);}catch(...){return 0;}}
int NativeAdapter_AirWingDisbandedCheck(void){NativeReadScope rs;try{return AirWingDisbandedCheck();}catch(...){return -1;}}
int NativeAdapter_ConstructionQueueProvince(unsigned provinceId,unsigned buildingToken){NativeReadScope rs;try{return ConstructionQueueProvince(provinceId,buildingToken);}catch(...){return 0;}}
int NativeAdapter_ConstructionBuildRailway(unsigned targetLevel,const unsigned* provinces,unsigned count){NativeReadScope rs;try{return ConstructionBuildRailway(targetLevel,provinces,count);}catch(...){return 0;}}
int NativeAdapter_ConstructionProvOrRailQueuedCheck(void){NativeReadScope rs;try{return ConstructionProvOrRailQueuedCheck();}catch(...){return -1;}}
int NativeAdapter_Plan1Diplo1201Ready(void){NativeReadScope rs;try{return Plan1Diplo1201Ready()?1:0;}catch(...){return 0;}}
int NativeAdapter_MarketSell1201Ready(void){NativeReadScope rs;try{return MarketSell1201Ready()?1:0;}catch(...){return 0;}}
int NativeAdapter_DiplomacyFactionAction(unsigned targetCid,unsigned actionCode){NativeReadScope rs;try{return DiplomacyFactionAction(targetCid,actionCode);}catch(...){return 0;}}
int NativeAdapter_DiplomacySendVolunteers(unsigned targetCid,unsigned airFlag,const char* optSpecPath){NativeReadScope rs;try{return DiplomacySendVolunteers(targetCid,airFlag,optSpecPath);}catch(...){return 0;}}
int NativeAdapter_DiplomacyRecallVolunteers(unsigned targetCid){NativeReadScope rs;try{return DiplomacyRecallVolunteers(targetCid);}catch(...){return 0;}}
int NativeAdapter_DiplomacySendLendLease(unsigned targetCid,const char* specPath){NativeReadScope rs;try{return DiplomacySendLendLease(targetCid,specPath);}catch(...){return 0;}}
int NativeAdapter_MarketSellEquipment(unsigned variantChoiceIdx,unsigned packedPriceAndQty){NativeReadScope rs;try{return MarketSellEquipment(variantChoiceIdx,packedPriceAndQty);}catch(...){return 0;}}
int NativeAdapter_PoliticsReleaseNation(unsigned subjectCid,unsigned flags){NativeReadScope rs;try{return PoliticsReleaseNation(subjectCid,flags);}catch(...){return 0;}}
int NativeAdapter_PoliticsNationReleasedCheck(void){NativeReadScope rs;try{return PoliticsNationReleasedCheck();}catch(...){return -1;}}
int NativeAdapter_IntelligenceBecomeSpyMaster(void){NativeReadScope rs;try{return IntelligenceBecomeSpyMaster();}catch(...){return 0;}}
int NativeAdapter_IntelligenceSpyMasterConfirmedCheck(void){NativeReadScope rs;try{return IntelligenceSpyMasterConfirmedCheck();}catch(...){return -1;}}
int NativeAdapter_PeacePass(unsigned long long world,unsigned long long revision){NativeReadScope rs;try{return PeacePassEnqueue(world,revision);}catch(...){return 0;}}
int NativeAdapter_PeacePassed(void){NativeReadScope rs;try{return PeacePassCompleted();}catch(...){return -1;}}
int NativeAdapter_TestFastSimEnabled(void){NativeReadScope rs;try{return TestFastSimEnabled()?1:0;}catch(...){return 0;}}
int NativeAdapter_TestFastSimBurst(unsigned maxHours,unsigned waitFlags,const NativeWaitWatch* watches,unsigned watchCount,unsigned maxBurstMs,unsigned* advancedOut,unsigned* stopReasonOut,unsigned long long* stopUnitOut,unsigned* lostProvOut,int* stopKindOut){NativeReadScope rs;try{return TestFastSimBurst(maxHours,waitFlags,watches,watchCount,maxBurstMs,advancedOut,stopReasonOut,stopUnitOut,lostProvOut,stopKindOut);}catch(...){return 0;}}
int NativeAdapter_TestFixtureConsoleEnabled(void){NativeReadScope rs;try{return TestFixtureConsoleEnabled()?1:0;}catch(...){return 0;}}
int NativeAdapter_TestFixtureRunConsole(const char* cmdName,const char* const* argv,int argc,int* okOut,char* msgOut,unsigned msgCap){NativeReadScope rs;try{return TestFixtureRunConsole(cmdName,argv,argc,okOut,msgOut,(size_t)msgCap)?1:0;}catch(...){return 0;}}

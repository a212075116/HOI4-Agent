#include "../agent_bridge/country_binding.h"

DWORD CountryUnwindRoot(const RUNTIME_FUNCTION& entry) {
    DWORD root=entry.BeginAddress, unwind=entry.UnwindData;
    for(unsigned step=0;step<16;++step) {
        const BYTE* head=FileAt(unwind&~1u,4);if(!head)return 0;
        if(!((head[0]>>3)&UNW_FLAG_CHAININFO))return root;
        DWORD chained=(unwind&~1u)+4+((head[2]+1u)&~1u)*2;
        const BYTE* bytes=FileAt(chained,sizeof(RUNTIME_FUNCTION));if(!bytes)return 0;
        RUNTIME_FUNCTION next;memcpy(&next,bytes,sizeof(next));root=next.BeginAddress;unwind=next.UnwindData;
    }
    return 0;
}
DWORD NativeFunctionBytes(DWORD function,DWORD limit) {
    const IMAGE_DOS_HEADER* dos=(const IMAGE_DOS_HEADER*)g_file.data();
    const IMAGE_NT_HEADERS64* nt=(const IMAGE_NT_HEADERS64*)(g_file.data()+dos->e_lfanew);
    const auto& dir=nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_EXCEPTION];
    struct CacheState {
        uint64_t epoch=0;
        const BYTE* filePtr=nullptr;
        size_t fileSize=0;
        DWORD dirVa=0, dirSize=0;
        std::unordered_map<uint64_t,DWORD> map;
    };
    thread_local CacheState cache;
    if(cache.epoch!=g_fileEpoch || cache.filePtr!=g_file.data() || cache.fileSize!=g_file.size() ||
       cache.dirVa!=dir.VirtualAddress || cache.dirSize!=dir.Size) {
        cache.epoch=g_fileEpoch;cache.filePtr=g_file.data();cache.fileSize=g_file.size();
        cache.dirVa=dir.VirtualAddress;cache.dirSize=dir.Size;cache.map.clear();
    } else {
        uint64_t key=((uint64_t)function<<32)|(uint64_t)limit;
        auto it=cache.map.find(key);
        if(it!=cache.map.end())return it->second;
    }
    const BYTE* bytes=FileAt(dir.VirtualAddress,dir.Size);if(!bytes || dir.Size%sizeof(RUNTIME_FUNCTION))return 0;
    const auto* entries=(const RUNTIME_FUNCTION*)bytes;
    size_t count=dir.Size/sizeof(RUNTIME_FUNCTION);
    auto first=std::lower_bound(entries,entries+count,function,[](const RUNTIME_FUNCTION& a,DWORD b){return a.BeginAddress<b;});
    DWORD end=function;
    for(auto at=first;at!=entries+count && at->BeginAddress==end && at->EndAddress>at->BeginAddress && at->EndAddress-function<=limit;++at) {
        if(CountryUnwindRoot(*at)!=function)break;end=at->EndAddress;
    }
    DWORD result=end-function;
    if(g_fileEpoch>0)cache.map[((uint64_t)function<<32)|(uint64_t)limit]=result;
    return result;
}
DWORD CountryFunctionBytes(DWORD function) {return NativeFunctionBytes(function,512);}
int ReadPlayerCountry(unsigned int& country) {
    country=0;
    if(!NativeAdapter_GroupReady(NG_CORE) || !NativeAdapter_GroupReady(NG_DIAG) ||
       (!NativeAdapter_GroupReady(NG_VAR64) && !AgentVersionNew(g_sha.c_str())))return APC_BINDING_UNAVAILABLE;
    DWORD function=NativeAdapter_Symbol(NSY_OBS_COUNTRY), primary=NativeAdapter_Field(NFL_VAR64_GS_PRIMARY), fallback=NativeAdapter_Field(NFL_VAR64_GS_FALLBACK);
    if(AgentVersionNew(g_sha.c_str()) && !NativeAdapter_GroupReady(NG_VAR64)) {primary=0x520;fallback=0x524;}
    DWORD count=function?CountryFunctionBytes(function):0;
    const BYTE* disk=count?FileAt(function,count):nullptr;
    AgentCountryPlan plan={};BYTE actual[512];
    if(!disk || !AgentCountry_ParseGetter(disk,count,function,&plan) || plan.state!=NativeAdapter_Symbol(NSY_GAMESTATE) ||
       plan.primary!=primary || plan.fallback!=fallback || !Read(g_base+function,actual,count) || memcmp(actual,disk,count))return APC_GETTER_CHANGED;
    const auto& spec=kSymbolSpecs[NSY_OBS_COUNTRY];
    auto table=g_rtti.find(std::make_pair(std::string(spec.type),DWORD(spec.offset)));
    if(table==g_rtti.end() || table->second.size()!=1)return APC_BINDING_UNAVAILABLE;
    uintptr_t app=0,vt=0,state=0,slot=0;
    if(!LoadedTable(table->second[0]) || !Ptr(g_base+table->second[0]+spec.index*8,slot) || slot!=(uintptr_t)(g_base+function))return APC_GETTER_CHANGED;
    if(!Ptr(g_base+NativeAdapter_Symbol(NSY_APP),app) || !Ptr((void*)app,vt) || vt!=(uintptr_t)(g_base+table->second[0]))return APC_NOT_IN_GAME;
    if(!Ptr(g_base+plan.state,state) || !state)return APC_WORLD_UNAVAILABLE;
    int first=0,second=0,firstAfter=0,secondAfter=0;uintptr_t stateAfter=0,appAfter=0,vtAfter=0;
    if(!Read((void*)(state+primary),&first,4) || !Read((void*)(state+fallback),&second,4))return APC_UNREADABLE;
    int value=first>0?first:second;
    if(value<=0)return APC_NO_COUNTRY;
    if(!Ptr(g_base+plan.state,stateAfter) || !Ptr(g_base+NativeAdapter_Symbol(NSY_APP),appAfter) ||
       state!=stateAfter || app!=appAfter || !Ptr((void*)appAfter,vtAfter) || vtAfter!=vt || !Read((void*)(state+primary),&firstAfter,4) ||
       !Read((void*)(state+fallback),&secondAfter,4) || first!=firstAfter || second!=secondAfter)return APC_INCONSISTENT;
    country=(unsigned int)value;return APC_READY;
}

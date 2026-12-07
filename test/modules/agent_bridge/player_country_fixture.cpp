#include "../../../src/plugin/adapter/native_adapter.cpp"
static int checks,failed;
static void Check(const char* name,bool value){++checks;if(!value){++failed;printf("FAIL %s\n",name);}}
static void MapImage() {
    g_base=(BYTE*)VirtualAlloc(nullptr,g_imageSize,MEM_COMMIT|MEM_RESERVE,PAGE_READWRITE);
    const auto* dos=(const IMAGE_DOS_HEADER*)g_file.data();const auto* nt=(const IMAGE_NT_HEADERS64*)(g_file.data()+dos->e_lfanew);
    memcpy(g_base,g_file.data(),nt->OptionalHeader.SizeOfHeaders);
    for(const auto& s:g_sections)memcpy(g_base+s.rva,g_file.data()+s.raw,s.bytes);
    auto relocation=nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_BASERELOC];
    for(DWORD at=0;at<relocation.Size;) {
        auto* block=(IMAGE_BASE_RELOCATION*)(g_base+relocation.VirtualAddress+at);if(block->SizeOfBlock<8)break;
        WORD* items=(WORD*)(block+1);
        for(unsigned i=0;i<(block->SizeOfBlock-8)/2;++i)if(items[i]>>12==IMAGE_REL_BASED_DIR64) {
            ULONGLONG* value=(ULONGLONG*)(g_base+block->VirtualAddress+(items[i]&0xfff));*value+=(ULONGLONG)g_base-g_preferred;
        }
        at+=block->SizeOfBlock;
    }
}

int wmain(int argc,wchar_t** argv){
 if(argc!=4 || !LoadImage(argv[1],false))return 2;
 MapImage();g_root=argv[3];CreateDirectoryW((g_root+L"\\hoi4mcpagent").c_str(),nullptr);CreateDirectoryW((g_root+L"\\hoi4mcpagent\\bindings").c_str(),nullptr);
 std::vector<BYTE> profile;if(!ReadFileBytes(argv[2],profile,32768))return 3;
 std::wstring hash(g_sha.begin(),g_sha.end()),path=g_root+L"\\hoi4mcpagent\\bindings\\"+hash+L".symbols";
 HANDLE file=CreateFileW(path.c_str(),GENERIC_WRITE,0,nullptr,CREATE_ALWAYS,0,nullptr);DWORD used=0;WriteFile(file,profile.data(),(DWORD)profile.size(),&used,nullptr);CloseHandle(file);
 g_scriptReady=true;InterlockedExchange(&g_prepared,1);InitializeNativeSymbols();
 void* destructor=nullptr;void* savecheck=g_base+0x280230;
 Check("diagnostic-savecheck-binding",NativeAdapter_LifecycleDiagnosticBinding(savecheck,&destructor)&&destructor==g_base+0xbc0960);
 g_base[0x280230]^=1;Check("diagnostic-handler-tamper",!NativeAdapter_LifecycleDiagnosticBinding(savecheck,&destructor));g_base[0x280230]^=1;
 g_base[0xbc0960]^=1;Check("diagnostic-dtor-tamper",!NativeAdapter_LifecycleDiagnosticBinding(savecheck,&destructor));g_base[0xbc0960]^=1;
 Check("destroy-target",NativeAdapter_ObservationDestroyTarget()==g_base+0xdc3c00);
 g_base[0xdc5320+15]^=1;Check("destroy-wrapper-tamper",NativeAdapter_ObservationDestroyTarget()==nullptr);g_base[0xdc5320+15]^=1;
 g_base[0xdc3c00+1000]^=1;Check("destroy-inner-tamper",NativeAdapter_ObservationDestroyTarget()==nullptr);g_base[0xdc3c00+1000]^=1;
 DWORD load=NativeAdapter_Symbol(NSY_LOAD_SAVEFILE);
 Check("load-target-ready",NativeAdapter_ObservationLoadTarget()==g_base+load);
 g_base[load]^=1;Check("load-head-tamper",NativeAdapter_ObservationLoadTarget()==nullptr);g_base[load]^=1;
 g_base[load+1115]^=1;Check("load-return-tamper",NativeAdapter_ObservationLoadTarget()==nullptr);g_base[load+1115]^=1;
 g_groupReady[NG_VAR64]=false;Check("load-unknown-build-closed",NativeAdapter_ObservationLoadTarget()==nullptr);g_groupReady[NG_VAR64]=true;
 Check("binding-groups",NativeAdapter_GroupReady(NG_CORE)&&NativeAdapter_GroupReady(NG_DIAG)&&NativeAdapter_GroupReady(NG_VAR64));
 DWORD fn=NativeAdapter_Symbol(NSY_OBS_COUNTRY),count=fn?CountryFunctionBytes(fn):0;AgentCountryPlan plan={};
 Check("whole-chained-function",count==287);
 Check("actual-engine-tail",count&&AgentCountry_ParseGetter(FileAt(fn,count),count,fn,&plan)&&plan.state==NativeAdapter_Symbol(NSY_GAMESTATE)&&plan.primary==0x520&&plan.fallback==0x524);
 if(!fn||!count||!plan.primary)return 4;
 auto table=g_rtti.find(std::make_pair(std::string(".?AVCInGameIdler@@"),DWORD(0)));
 if(table==g_rtti.end()||table->second.size()!=1)return 5;
 uintptr_t vt=(uintptr_t)(g_base+table->second[0]);
 std::vector<BYTE> state(0x600);uintptr_t app=(uintptr_t)&vt;
 *(uintptr_t*)(g_base+NativeAdapter_Symbol(NSY_APP))=app;
 *(uintptr_t*)(g_base+NativeAdapter_Symbol(NSY_GAMESTATE))=(uintptr_t)state.data();
 int* first=(int*)(state.data()+plan.primary);int* fallback=(int*)(state.data()+plan.fallback);unsigned int country=999;
 *first=42;*fallback=77;Check("primary-positive",NativeAdapter_ReadPlayerCountry(&country)==APC_READY&&country==42);
 *first=0;Check("fallback-for-zero",NativeAdapter_ReadPlayerCountry(&country)==APC_READY&&country==77);
 *first=-1;Check("fallback-for-negative",NativeAdapter_ReadPlayerCountry(&country)==APC_READY&&country==77);
 *fallback=0;Check("no-country",NativeAdapter_ReadPlayerCountry(&country)==APC_NO_COUNTRY&&country==0);*first=42;
 g_groupReady[NG_VAR64]=false;Check("field-dependency-closed",NativeAdapter_ReadPlayerCountry(&country)==APC_BINDING_UNAVAILABLE&&country==0);g_groupReady[NG_VAR64]=true;
 ++g_fieldValues[NFL_VAR64_GS_PRIMARY];Check("field-witness-mismatch",NativeAdapter_ReadPlayerCountry(&country)==APC_GETTER_CHANGED&&country==0);--g_fieldValues[NFL_VAR64_GS_PRIMARY];
 g_base[fn+count-1]^=1;Check("loaded-tail-change",NativeAdapter_ReadPlayerCountry(&country)==APC_GETTER_CHANGED&&country==0);g_base[fn+count-1]^=1;
 auto slot=(uintptr_t*)(g_base+table->second[0]+20*8);uintptr_t original=*slot;*slot=original+1;Check("loaded-slot-change",NativeAdapter_ReadPlayerCountry(&country)==APC_GETTER_CHANGED&&country==0);*slot=original;
 uintptr_t oldVt=vt;vt=0;Check("not-ingame-type",NativeAdapter_ReadPlayerCountry(&country)==APC_NOT_IN_GAME&&country==0);vt=oldVt;
 auto stateSlot=(uintptr_t*)(g_base+NativeAdapter_Symbol(NSY_GAMESTATE));uintptr_t savedState=*stateSlot;*stateSlot=0;Check("no-world",NativeAdapter_ReadPlayerCountry(&country)==APC_WORLD_UNAVAILABLE&&country==0);
 *stateSlot=0x123;Check("unreadable-world",NativeAdapter_ReadPlayerCountry(&country)==APC_UNREADABLE&&country==0);*stateSlot=savedState;
 InterlockedExchange(&g_prepared,0);Check("initializing",NativeAdapter_ReadPlayerCountry(&country)==APC_BINDING_UNAVAILABLE&&country==0);InterlockedExchange(&g_prepared,1);
 CmdEntry command={};command.name.size=9;command.name.cap=15;memcpy(command.name.u.buf,"gamespeed",10);command.handler=g_base+0x25d2e0;
 CmdTable commands={&command,1,1};*(uintptr_t*)(g_base+NativeAdapter_Symbol(NSY_CMD_MANAGER))=(uintptr_t)&commands;
 Check("time-binding-derived",TimeBindings()&&g_time.speed==0xde0160);
 g_base[g_time.paused]^=1;Check("time-predicate-tamper",!TimeBindings());g_base[g_time.paused]^=1;
 g_base[g_time.speed]^=1;Check("time-speed-tamper",!TimeBindings());g_base[g_time.speed]^=1;
 g_base[g_time.guard]^=1;Check("time-native-guard-tamper",!TimeBindings());g_base[g_time.guard]^=1;
 Check("research-bindings",ResearchBindings());
 Check("research-derived-entrypoints",g_research.factory==0x11501b0&&g_research.country==0xbb48f0&&g_research.getter==0x6cfcb0&&g_research.can==0xed8f00&&g_research.queue==0x2250b00&&g_research.ownerOffset==0xf60);
 g_base[0x11501b0]^=1;Check("research-factory-tamper",!ResearchBindings());g_base[0x11501b0]^=1;
 Check("construction-bindings",ConstructionBindings());printf("construction factory=%x check=%x\n",g_construction.factory,g_construction.check);
 Check("production-bindings",ProductionBindings());printf("production factory=%x inplace=%u\n",g_production.factory,g_production.inplace);
 Check("production-create-bindings",ProductionCreateBindings());printf("production create=%x inplace=%u\n",g_productionCreate.factory,g_productionCreate.inplace);
 {MilitaryView first,second;first.own.country=38;second.own.country=38;first.units.push_back({1,9843});second.units.push_back({1,10068});Check("military-position-version",MilitaryHash(first)!=MilitaryHash(second));second.units[0].province=9843;Check("military-stable-version",MilitaryHash(first)==MilitaryHash(second));}
 Check("inventory-bindings",InventoryBindings());Check("inventory-fixed5",InventoryQuantity(1900000)=="19.00000"&&InventoryQuantity(-1)=="-0.00001");Check("inventory-int64-min",InventoryQuantity(-9223372036854775807ll-1)=="-92233720368547.75808");
 Check("neighbor-bindings",NeighborBindings());
 Check("movement-bindings",MovementBindings());Check("movement-factory",g_movement.factory==0x13655d0&&g_movement.command==0x29b2dc0&&g_movement.action==0x29a3bd8);
 Check("focus-bindings",FocusBindings());printf("focus factory=%x inplace=%u\n",g_focus.factory,g_focus.inplace);printf("focus tables=%x %x %x\n",g_focus.command,g_focus.definition,g_focus.progress);
 Check("recovery",NativeAdapter_ReadPlayerCountry(&country)==APC_READY&&country==42);
 Check("null-out-refused",NativeAdapter_ReadPlayerCountry(nullptr)==APC_UNREADABLE);
 for(DWORD at:{DWORD(0),count-1,count-12,count-16}){std::vector<BYTE> changed(FileAt(fn,count),FileAt(fn,count)+count);changed[at]^=1;AgentCountryPlan ignored={};Check("malformed-tail-refused",!AgentCountry_ParseGetter(changed.data(),changed.size(),fn,&ignored));}
 printf("player_country checks=%d failed=%d; mapped PE bytes and synthetic state, no game code executed\n",checks,failed);return failed?1:0;
}

#include "production_version.h"
struct ProductionPlan {DWORD command=0,military=0,variant=0,factory=0,allocator=0,check=0;bool inplace=false,ready=false;};
ProductionPlan g_production;
bool ProductionBindings() {
    if(!ResearchBindings())return false;
    if(!g_production.ready) {
        if(!ResearchType(g_production.command,".?AVCAddProductionLineFactoriesCommand@@")||!ResearchType(g_production.military,".?AVCMilitaryProductionLine@@")||!ResearchType(g_production.variant,".?AVCEquipmentVariant@@"))return false;
        g_production.check=ResearchFileSlot(g_production.command,9);g_production.factory=ResearchFactory(g_production.command,0x38);
        g_production.allocator=ResearchCall(ResearchFileSlot(g_production.command,13),0xe);
        if(!g_production.factory) {
            unsigned matches=0;
            for(const auto& section:g_sections)if(section.flags&IMAGE_SCN_MEM_EXECUTE) {
                const BYTE* data=g_file.data()+section.raw;
                for(DWORD i=0;i+7<=section.bytes;++i)if(data[i]==0x48&&data[i+1]==0x8d&&data[i+2]==5) {
                    int delta=0;memcpy(&delta,data+i+3,4);if(section.rva+i+7+delta!=g_production.command)continue;
                    DWORD root=ResearchFunctionRoot(section.rva+i);const BYTE* head=FileAt(root,10);
                    const BYTE prefix[]={0x48,0x89,0x5c,0x24,0x10,0x48,0x89,0x4c,0x24,8};
                    if(head&&!memcmp(head,prefix,10)){g_production.factory=root;++matches;}
                }
            }
            if(matches!=1)return false;g_production.inplace=true;
        }
        g_production.ready=true;
    }
    if(AgentVersionNew(g_sha.c_str()))return g_production.command==A1194(0x2a113c8) && g_production.military==A1194(0x29f8520) &&
        g_production.variant==A1194(0x29ce250) && g_production.check==A1194(0x11edcc0) && g_production.factory==A1194(0x11d84c0) &&
        !g_production.inplace && TimeCode(g_production.factory) && TimeCode(g_production.check) && TimeCode(A1194(0xed1f2c),64);
    return TimeCode(g_production.factory)&&TimeCode(g_production.check);
}
bool ProductionCurrent(ConstructionView& view) {
    if(!AgentVersionNew(g_sha.c_str()))return ConstructionCurrent(view);
    DWORD status=0;return ResearchCurrent(view.own) && ResearchType(status,".?AVCProductionStatus@@") &&
        status==A1194(0x29ed098) && Ptr((void*)(view.own.owner+0xf68),view.production) && ResearchObject(view.production,status);
}
bool ProductionLine(const ConstructionView& view,unsigned index,uintptr_t& line) {
    uintptr_t data=0;unsigned count=0;
    if(!Ptr((void*)(view.production+0x58),data)||!Read((void*)(view.production+0x64),&count,4)||index>=count||count>2048)return false;
    return Ptr((void*)(data+index*8),line)&&ResearchObject(line,g_production.military);
}
bool ProductionName(uintptr_t variant,std::string& name) {
    NativeString text={};if(!ResearchObject(variant,g_production.variant)||!Read((void*)(variant+0x28),&text,sizeof(text))||text.size>240||text.cap<text.size)return false;
    if(!text.size){uintptr_t type=0;if(!Ptr((void*)(variant+EQ_OFF(0x3f0)),type)||!Read((void*)(type+0x18),&text,sizeof(text))||text.size>240||text.cap<text.size)return false;}
    name.resize(text.size);return !text.size||Read(NativeString_Data(&text),name.data(),text.size);
}
bool ProductionCreateBindings();
bool ProductionTypeChainSafe(uintptr_t type) {
    DWORD table=0;if(!ResearchType(table,".?AVCEquipmentType@@") || table!=A1194(0x29b5e20))return false;
    std::set<uintptr_t> seen;
    for(unsigned depth=0;depth<64;++depth) {
        uintptr_t parent=0;uint64_t base=0,extra=0;
        if(!type || !seen.insert(type).second || !ResearchObject(type,table) || !Ptr((void*)(type+EQ_OFF(0x538)),parent) || !parent ||
           !Read((void*)(type+EQ_OFF(0x5a0)),&base,8) || !Read((void*)(type+EQ_OFF(0x5a8)),&extra,8))return false;
        if(parent==type)return true;type=parent;
    }return false;
}
bool ProductionNewVariantSupported(uintptr_t variant,bool& supported) {
    supported=false;uintptr_t type=0;unsigned char buildable=0;
    if(!ResearchObject(variant,g_production.variant) || !Ptr((void*)(variant+EQ_OFF(0x3f0)),type) || !ProductionTypeChainSafe(type) || !Read((void*)(type+EQ_OFF(0x445)),&buildable,1) || buildable>1)return false;
    unsigned char a=((unsigned char (__fastcall*)(void*))(g_base+A1194(0xcf4fe0)))((void*)type);
    unsigned char b=((unsigned char (__fastcall*)(void*))(g_base+A1194(0xcf4e10)))((void*)type);
    unsigned char blocked=((unsigned char (__fastcall*)(void*))(g_base+A1194(0xcf5620)))((void*)type);
    if(a>1 || b>1 || blocked>1)return false;supported=(a||b)&&buildable&&!blocked;return true;
}
bool ProductionMilitaryVariant(uintptr_t variant){uintptr_t type=0;if(!Ptr((void*)(variant+EQ_OFF(0x3f0)),type)||!type)return false;
    if(AgentVersionNew(g_sha.c_str())){bool supported=false;return ProductionNewVariantSupported(variant,supported)&&supported;}
    return ((unsigned char (__fastcall*)(void*))(g_base+0xc97600))((void*)type)||((unsigned char (__fastcall*)(void*))(g_base+0xc97430))((void*)type);
}
bool ProductionNewLineVariants(const ConstructionView& view,std::set<uintptr_t>& variants) {
    variants.clear();DWORD naval=0;uintptr_t data=0;unsigned count=0,capacity=0;std::set<uintptr_t> lines;
    if(!ResearchType(naval,".?AVCNavalProductionLine@@")||naval!=A1194(0x29f86a0)||
       !Ptr((void*)(view.production+0x58),data)||!Read((void*)(view.production+0x60),&capacity,4)||
       !Read((void*)(view.production+0x64),&count,4)||count>2048||capacity>65536||capacity<count||(count&&!data))return false;
    for(unsigned i=0;i<count;++i) {uintptr_t line=0,variant=0;
        if(!Ptr((void*)(data+i*8),line)||!line||!lines.insert(line).second)return false;
        if(ResearchObject(line,g_production.military)) {
            if(!Ptr((void*)(line+0x88),variant)||!ResearchObject(variant,g_production.variant))return false;
            variants.insert(variant);
        } else if(!ResearchObject(line,naval))return false;
    }return true;
}
struct ProductionChoiceRow {unsigned index=0;uint64_t id=0;std::string name;bool supported=false,already=false;};
bool ProductionNewChoicesRead(const ConstructionView& view,const std::set<uintptr_t>& lines,std::vector<ProductionChoiceRow>& rows) {
    rows.clear();if(!ProductionCreateBindings())return false;
    uintptr_t variants=0;unsigned count=0,capacity=0;
    if(!Ptr((void*)(view.production+0xa0),variants)||!Read((void*)(view.production+0xa8),&capacity,4)||
       !Read((void*)(view.production+0xac),&count,4)||count>4096||capacity>65536||capacity<count||(count&&!variants))return false;
    std::set<uint64_t> ids;std::set<uintptr_t> items;
    for(unsigned i=0;i<count;++i) {
        uintptr_t item=0;ProductionChoiceRow row;row.index=i;
        if(!Ptr((void*)(variants+i*8),item)||!items.insert(item).second||!ProductionName(item,row.name)||!Read((void*)(item+8),&row.id,8)||!row.id||
           !ids.insert(row.id).second||!ProductionNewVariantSupported(item,row.supported)){rows.clear();return false;}
        row.already=lines.count(item)!=0;rows.push_back(row);
    }return true;
}
static bool ProductionLineMaxFactoriesPod(uintptr_t line, int* outMax) {
    *outMax = 0;
    uintptr_t vt = 0, fn = 0;
    if (!line || !Ptr((void*)line, vt) || !Ptr((void*)(vt + 0x58u), fn) || fn < (uintptr_t)g_base) return false;
    uintptr_t rva = fn - (uintptr_t)g_base;
    if (rva >= (uintptr_t)g_imageSize || !Execute((DWORD)rva)) return false;
    __try {
        int32_t m = ((int32_t(__fastcall*)(void*))fn)((void*)line);
        if (m <= 0 || m > 100000) return false;
        *outMax = (int)m;
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

static int ProductionDefineMaxMilFactories() {
    // Read NProduction.MAX_MIL_FACTORIES_PER_LINE straight from CMilitaryProductionLine::vt[11]
    // (`mov eax, dword ptr [rip + disp32]; ret`) so modded defines apply even with 0 active lines.
    if (g_production.military) {
        DWORD fnRva = ResearchFileSlot(g_production.military, 11);
        const BYTE* code = fnRva ? FileAt(fnRva, 128) : nullptr;
        if (code) {
            for (unsigned i = 0; i + 7 <= 128; ++i) {
                if (code[i] == 0x8b && code[i + 1] == 0x05 && code[i + 6] == 0xc3) {
                    int32_t disp = 0;
                    memcpy(&disp, code + i + 2, 4);
                    int64_t target = (int64_t)fnRva + (int64_t)i + 6 + (int64_t)disp;
                    int32_t val = 0;
                    if (target > 0 && target + 4 <= (int64_t)g_imageSize &&
                        Read(g_base + (size_t)target, &val, 4) && val > 0 && val <= 100000) {
                        return (int)val;
                    }
                }
            }
        }
    }
    return 150;
}

#include "production_efficiency.inc"
bool ProductionJson(const char* path) {
    ConstructionView view;if(!ProductionBindings()||!ProductionCurrent(view))return false;
    uintptr_t data=0;unsigned count=0;if(!Ptr((void*)(view.production+0x58),data)||!Read((void*)(view.production+0x64),&count,4)||count>2048)return false;
    unsigned shift=0;if(!AgentProductionShift(g_sha.c_str(),&shift))return false;
    long long total=0;int a=0,b=0;if(!Read((void*)(view.production+0x2b8+shift),&total,8)||!Read((void*)(view.production+0x300+shift),&a,4)||!Read((void*)(view.production+0x2f8+shift),&b,4))return false;
    int allocated=0,other=0;if(!Read((void*)(view.production+0x2f0+shift),&allocated,4)||!Read((void*)(view.production+0x2d8+shift),&other,4))return false;
    long long effective=0,free=0;if(!AgentFactoryCounts(total,a,b,allocated,other,&effective,&free))return false;
    int defineMaxMil = ProductionDefineMaxMilFactories();
    FILE* file=nullptr;if(fopen_s(&file,path,"wb")||!file)return false;
    fprintf(file,"{\"country_id\":%u,\"military_factories\":%lld,\"available_military_factories\":%lld,\"max_mil_factories_per_line\":%d,\"lines\":[",view.own.country,effective,free,defineMaxMil);
    unsigned output=0;bool ok=true;
    for(unsigned i=0;i<count;++i) {
        uintptr_t line=0,variant=0;if(!ProductionLine(view,i,line))continue;
        unsigned desired=0,active=0;uint64_t id=0,equipment=0;long long progress=0,speed=0,cost=0;std::string name;
        if(!Ptr((void*)(line+0x88),variant)||!ProductionName(variant,name)||!Read((void*)(line+8),&id,8)||!Read((void*)(variant+8),&equipment,8)||
           !Read((void*)(line+0xe8),&desired,4)||!Read((void*)(line+0x18),&active,4)||!Read((void*)(line+0x38),&progress,8)||!Read((void*)(line+0x30),&speed,8)||!Read((void*)(line+0x28),&cost,8)){ok=false;break;}
        int lineMax = defineMaxMil;
        ProductionLineMaxFactoriesPod(line, &lineMax);
        fprintf(file,"%s{\"line\":%u,\"line_id\":\"%016llx\",\"equipment_id\":\"%016llx\",\"equipment\":",output?",":"",i,id,equipment);ResearchJsonString(file,name);
        fprintf(file,",\"requested_factories\":%u,\"active_factories\":%u,\"max_factories\":%d,\"produced_raw\":%lld,\"speed_raw\":%lld,\"cost_raw\":%lld,\"speed_semantics\":\"native_cached_work_rate_not_reload_stable\"",desired,active,lineMax,progress,speed,cost);
        ProductionEfficiencyJson(file,line,active);LineResourcesJson(file,line);ProductionMioLineJson(file,line);ProductionLineConvertJson(file,line);fprintf(file,"}");++output;
    }
    if(AgentVersionNew(g_sha.c_str())) {
        std::set<uintptr_t> checkedLines;std::vector<ProductionChoiceRow> choices;
        bool ready=ProductionNewLineVariants(view,checkedLines)&&ProductionNewChoicesRead(view,checkedLines,choices);
        fprintf(file,"],\"equipment_choices_available\":%s,\"create_capability_version\":1,\"equipment_choices\":[",ready?"true":"false");
        for(size_t i=0;ready&&i<choices.size();++i) {const auto& row=choices[i];
            fprintf(file,"%s{\"equipment\":%u,\"equipment_id\":\"%016llx\",\"name\":",i?",":"",row.index,row.id);ResearchJsonString(file,row.name);
            fprintf(file,",\"military_line_supported\":%s,\"already_producing\":%s}",row.supported?"true":"false",row.already?"true":"false");
        }
        fprintf(file,"],\"equipment_choices_scope\":\"current_country_owned_variants\"");
        if(!ready)fprintf(file,",\"equipment_choices_reason\":\"NEW_BUILD_BINDING_OR_VARIANTS_UNAVAILABLE\"");
    } else {fprintf(file,"],\"equipment_choices\":[");uintptr_t variants=0;unsigned variantCount=0;
    if(!Ptr((void*)(view.production+0xa0),variants)||!Read((void*)(view.production+0xac),&variantCount,4)||variantCount>4096)ok=false;
    for(unsigned i=0;ok&&i<variantCount;++i){uintptr_t item=0;std::string name;if(!Ptr((void*)(variants+i*8),item)||!ProductionName(item,name)){ok=false;break;}
        fprintf(file,"%s{\"equipment\":%u,\"name\":",i?",":"",i);ResearchJsonString(file,name);fprintf(file,",\"military_line_supported\":%s}",ProductionMilitaryVariant(item)?"true":"false");}
    fprintf(file,"],\"equipment_choices_scope\":\"current_country_owned_variants\"");}if(EquipmentDesigner1201Ready())fprintf(file,",\"designer_supported\":true");if(ProdSwapConvert1201Ready())fprintf(file,",\"swap_convert_supported\":true");ProductionNavalJson(file,view);ProductionMioJson(file,view);CountryResourcesJson(file,view);FuelJson(file);TradeJson(file,view);fprintf(file,"}");if(fclose(file))ok=false;return ok;
}
static uint64_t g_prodRemoveLineId = 0;

static bool ProductionRemoveBindings1201(bool isRefit) {
    if (!AgentVersion120x(g_sha.c_str())) return false;
    DWORD vt = 0;
    const char* rtti = isRefit ? ".?AVCRemoveShipRefitProductionLineCommand@@" : ".?AVCRemoveProductionLineCommand@@";
    DWORD expectedVt = isRefit ? A1201(kRva1201_RemoveShipRefitCmdVt) : A1201(kRva1201_RemoveProdLineCmdVt);
    DWORD factory = isRefit ? A1201(kRva1201_RemoveShipRefitCmdFactory) : A1201(kRva1201_RemoveProdLineCmdFactory);
    DWORD checkFn = isRefit ? A1201(kRva1201_RemoveShipRefitCmdCheck) : A1201(kRva1201_RemoveProdLineCmdCheck);
    return ResearchType(vt, rtti) && vt == expectedVt && TimeCode(factory, 12) && TimeCode(checkFn, 8);
}

static int ProductionRemoveLineSubmit1201(uint64_t lineId, bool isRefit) {
    if (!lineId || !ProductionRemoveBindings1201(isRefit)) return 0;
    DWORD expectedVt = isRefit ? A1201(kRva1201_RemoveShipRefitCmdVt) : A1201(kRva1201_RemoveProdLineCmdVt);
    DWORD factory = isRefit ? A1201(kRva1201_RemoveShipRefitCmdFactory) : A1201(kRva1201_RemoveProdLineCmdFactory);
    unsigned char* command = (unsigned char*)((void* (__fastcall*)(void))(g_base + factory))();
    if (!command || !ResearchObject((uintptr_t)command, expectedVt)) return 0;
    memcpy(command + 0x28, &lineId, 8);
    void** table = *(void***)command;
    if (!((unsigned char (__fastcall*)(void*, void*))table[9])(command, nullptr)) {
        ((void* (__fastcall*)(void*, unsigned))table[0])(command, 1);
        return 0;
    }
    uintptr_t app = 0;
    if (!Ptr(g_base + NativeAdapter_Symbol(NSY_APP), app)) {
        ((void* (__fastcall*)(void*, unsigned))table[0])(command, 1);
        return 0;
    }
    void* client = ((void* (__fastcall*)(void*))(*(void***)app)[17])((void*)app);
    if (!client) {
        ((void* (__fastcall*)(void*, unsigned))table[0])(command, 1);
        return 0;
    }
    return ((unsigned char (__fastcall*)(void*, void*, unsigned char))(g_base + g_research.queue))(client, command, 0) ? 1 : 0;
}

static bool ProductionLineIdPresent(const ConstructionView& view, uint64_t targetId) {
    uintptr_t data = 0;
    unsigned count = 0;
    if (!Ptr((void*)(view.production + 0x58), data) || !Read((void*)(view.production + 0x64), &count, 4) || count > 2048) return true;
    for (unsigned i = 0; i < count; ++i) {
        uintptr_t ln = 0;
        uint64_t lid = 0;
        if (Ptr((void*)(data + (size_t)i * 8), ln) && ln && Read((void*)(ln + 8), &lid, 8) && lid == targetId) return true;
    }
    return false;
}

int ProductionAssign(unsigned index,unsigned desired) {
    ConstructionView view;uintptr_t line=0;if(!ProductionBindings()||!ProductionCurrent(view)||!NativeAdapter_TimeCanControl()||!ProductionLine(view,index,line))return 0;
    int maxFac=0;if(!ProductionLineMaxFactoriesPod(line,&maxFac)||maxFac<=0||maxFac>100000)return 0;
    if(desired>(unsigned)maxFac)return 0;
    int previous=0;if(!Read((void*)(line+0xe8),&previous,4)||previous<0||previous>100000)return 0;
    uint64_t id=0;if(!Read((void*)(line+8),&id,8)||!id)return 0;
    g_prodRemoveLineId = 0;
    // Vanilla HOI4 never allows 0-factory production lines: setting factories to 0 deletes the line natively.
    if (desired == 0) {
        if (!AgentVersion120x(g_sha.c_str())) return 0;
        g_prodRemoveLineId = id;
        if (!ProductionRemoveLineSubmit1201(id, false)) { g_prodRemoveLineId = 0; return 0; }
        return 1;
    }
    if(previous==(int)desired)return 1;
    long long total=0;int allocated=0,other=0;
    unsigned shift=0;if(!AgentProductionShift(g_sha.c_str(),&shift))return 0;
    if(!Read((void*)(view.production+0x2b8+shift),&total,8)||!Read((void*)(view.production+0x2f0+shift),&allocated,4)||!Read((void*)(view.production+0x2d8+shift),&other,4))return 0;
    long long effective=0,free=0;if(!AgentFactoryCounts(total,0,0,allocated,other,&effective,&free))return 0;
    if((int)desired>previous && (int)desired-previous>free)return 0;
    unsigned char* command=nullptr;
    if(g_production.inplace){command=(unsigned char*)((void* (__fastcall*)(size_t))(g_base+g_production.allocator))(0x38);if(command)((void* (__fastcall*)(void*))(g_base+g_production.factory))(command);}
    else command=(unsigned char*)((void* (__fastcall*)(void))(g_base+g_production.factory))();
    if(!command||!ResearchObject((uintptr_t)command,g_production.command))return 0;
    memcpy(command+0x28,&id,8);*(int*)(command+0x30)=(int)desired-previous;
    void** table=*(void***)command;
    if(!((unsigned char (__fastcall*)(void*,void*))table[9])(command,nullptr)){((void* (__fastcall*)(void*,unsigned))table[0])(command,1);return 0;}
    uintptr_t app=0;if(!Ptr(g_base+NativeAdapter_Symbol(NSY_APP),app)){((void* (__fastcall*)(void*,unsigned))table[0])(command,1);return 0;}
    void* client=((void* (__fastcall*)(void*))(*(void***)app)[17])((void*)app);
    if(!client){((void* (__fastcall*)(void*,unsigned))table[0])(command,1);return 0;}
    return ((unsigned char (__fastcall*)(void*,void*,unsigned char))(g_base+g_research.queue))(client,command,0)?1:0;
}
int ProductionAssigned(unsigned index,unsigned desired) {
    ConstructionView view;uintptr_t line=0;unsigned actual=0;
    if(!ProductionBindings()||!ProductionCurrent(view))return -1;
    if(desired==0 && g_prodRemoveLineId) {
        return ProductionLineIdPresent(view, g_prodRemoveLineId) ? 0 : 1;
    }
    if(!ProductionLine(view,index,line)||!Read((void*)(line+0xe8),&actual,4))return -1;
    return actual==desired?1:0;
}
bool ProductionNewChoicesSignature(const ConstructionView& view,uint64_t& hash) {
    if(!ProductionCreateBindings())return false;
    uintptr_t data=0;unsigned count=0,capacity=0;
    if(!Ptr((void*)(view.production+0xa0),data)||!Read((void*)(view.production+0xa8),&capacity,4)||
       !Read((void*)(view.production+0xac),&count,4)||count>4096||capacity>65536||capacity<count||(count&&!data))return false;
    hash=1469598103934665603ull;hash=(hash^count)*1099511628211ull;std::set<uint64_t> ids;std::set<uintptr_t> items;
    for(unsigned i=0;i<count;++i) {uintptr_t item=0,type=0;uint64_t id=0;
        if(!Ptr((void*)(data+i*8),item)||!items.insert(item).second||!ResearchObject(item,g_production.variant)||!Read((void*)(item+8),&id,8)||!id||
           !ids.insert(id).second||!Ptr((void*)(item+EQ_OFF(0x3f0)),type)||!type)return false;
        hash=(hash^id^(uint64_t)i^(uint64_t)type)*1099511628211ull;
    }return true;
}
bool ProductionSignature(uint64_t& hash) {
    ConstructionView view;if(!ProductionBindings()||!ProductionCurrent(view))return false;
    uintptr_t data=0;unsigned count=0;if(!Ptr((void*)(view.production+0x58),data)||!Read((void*)(view.production+0x64),&count,4)||count>2048)return false;
    hash=1469598103934665603ull;
    if(AgentVersionNew(g_sha.c_str())) {long long total=0;int allocated=0,other=0;
        if(!Read((void*)(view.production+0x2d0),&total,8) || !Read((void*)(view.production+0x308),&allocated,4) ||
           !Read((void*)(view.production+0x2f0),&other,4) || total<0 || allocated<0 || other<0 || allocated+other>total/100000)return false;
        hash=(hash^(uint64_t)total^(unsigned)allocated^((uint64_t)(unsigned)other<<32))*1099511628211ull;}
    for(unsigned i=0;i<count;++i) {uintptr_t line=0;unsigned factories=0;uint64_t progress=0,id=0;if(!ProductionLine(view,i,line))continue;
        if(!Read((void*)(line+0xe8),&factories,4)||!Read((void*)(line+0x38),&progress,8)||!Read((void*)(line+8),&id,8))return false;
        unsigned active=0;uint64_t speed=0;if(!Read((void*)(line+0x18),&active,4)||!Read((void*)(line+0x30),&speed,8))return false;
        ProductionEfficiency efficiency;bool available=ProductionEfficiencyRead(line,active,efficiency);
        hash=(hash^active^speed^((uint64_t)available<<32))*1099511628211ull;
        if(available)hash=(hash^(uint64_t)efficiency.mean)*1099511628211ull;
        std::vector<LineResource> resources;long long penalty=0;bool known=LineResourcesRead(line,resources,penalty);
        hash=(hash^(uint64_t)known)*1099511628211ull;
        if(known){hash=(hash^(uint64_t)penalty)*1099511628211ull;for(const auto& row:resources){hash=(hash^row.token^(uint64_t)row.supplied)*1099511628211ull;hash=(hash^(uint64_t)row.missing)*1099511628211ull;}}
        hash=(hash^factories^progress^id)*1099511628211ull;
    }
    if(AgentVersionNew(g_sha.c_str())) {uint64_t choices=0;bool available=ProductionNewChoicesSignature(view,choices);
        hash=(hash^(uint64_t)available)*1099511628211ull;if(available)hash=(hash^choices)*1099511628211ull;}
    std::vector<ResourceRow> national;bool known=CountryResourcesRead(view,national);hash=(hash^(uint64_t)known)*1099511628211ull;
    if(known)for(const auto& row:national){hash=(hash^row.token)*1099511628211ull;for(long long amount:row.values)hash=(hash^(uint64_t)amount)*1099511628211ull;}
    return FuelSignature(hash) && ProductionMioSignature(view,hash) && (AgentVersionNew(g_sha.c_str())?true:TradeSignature(view,hash));
}

struct ProductionCreatePlan {DWORD command=0,factory=0,allocator=0,check=0;bool inplace=false,ready=false;};
ProductionCreatePlan g_productionCreate;
bool ProductionCreateBindings(){
    if(!ProductionBindings())return false;if(!g_productionCreate.ready){
        if(!ResearchType(g_productionCreate.command,".?AVCAddProductionLineCommand@@"))return false;
        g_productionCreate.factory=ResearchFactory(g_productionCreate.command,0x40);g_productionCreate.check=ResearchFileSlot(g_productionCreate.command,9);
        g_productionCreate.allocator=ResearchCall(ResearchFileSlot(g_productionCreate.command,13),0xe);
        if(!g_productionCreate.factory){unsigned matches=0;
            for(const auto& section:g_sections)if(section.flags&IMAGE_SCN_MEM_EXECUTE){const BYTE* data=g_file.data()+section.raw;
                for(DWORD i=0;i+7<=section.bytes;++i)if(data[i]==0x48&&data[i+1]==0x8d&&data[i+2]==5){int delta=0;memcpy(&delta,data+i+3,4);if(section.rva+i+7+delta!=g_productionCreate.command)continue;
                    DWORD root=ResearchFunctionRoot(section.rva+i);const BYTE* head=FileAt(root,10);const BYTE prefix[]={0x48,0x89,0x5c,0x24,0x10,0x48,0x89,0x4c,0x24,8};
                    if(head&&!memcmp(head,prefix,10)){g_productionCreate.factory=root;++matches;}}
            }if(matches!=1)return false;g_productionCreate.inplace=true;}
        g_productionCreate.ready=true;
    }
    if(AgentVersionNew(g_sha.c_str()))return g_productionCreate.command==A1194(0x2a0fbc8) && g_productionCreate.factory==A1194(0x11d8440) &&
        g_productionCreate.check==A1194(0x11edb10) && !g_productionCreate.inplace && ResearchFileSlot(g_productionCreate.command,10)==A1194(0x11dc130) &&
        TimeCode(g_productionCreate.factory)&&TimeCode(g_productionCreate.check)&&TimeCode(A1194(0x11dc130))&&
        TimeCode(A1194(0xcf4fe0))&&TimeCode(A1194(0xcf4e10))&&TimeCode(A1194(0xcf5620),0x3b)&&TimeCode(A1194(0xed1052),7)&&TimeCode(A1194(0x100f620),0x49);
    return TimeCode(g_productionCreate.factory)&&TimeCode(g_productionCreate.check);
}
bool ProductionVariant(const ConstructionView& view,unsigned index,uintptr_t& variant){uintptr_t data=0;unsigned count=0,capacity=0;
    if(!Ptr((void*)(view.production+0xa0),data)||!Read((void*)(view.production+0xac),&count,4)||count>4096||index>=count||!data)return false;
    if(AgentVersionNew(g_sha.c_str()) && (!Read((void*)(view.production+0xa8),&capacity,4)||capacity>65536||capacity<count))return false;
    return Ptr((void*)(data+index*8),variant)&&ResearchObject(variant,g_production.variant);
}
int ProductionCreated(unsigned index){ConstructionView view;uintptr_t variant=0,data=0;unsigned count=0;
    if(!ProductionCreateBindings()||!ProductionCurrent(view)||!ProductionVariant(view,index,variant))return -1;
    if(!Ptr((void*)(view.production+0x58),data)||!Read((void*)(view.production+0x64),&count,4)||count>2048)return -1;
    for(unsigned i=0;i<count;++i){uintptr_t line=0,equipment=0;if(!ProductionLine(view,i,line))continue;if(!Ptr((void*)(line+0x88),equipment))return -1;if(equipment==variant)return 1;}return 0;
}
bool ProductionNewCreateAllowed(const ConstructionView& view,unsigned index) {
    std::set<uintptr_t> lines;std::vector<ProductionChoiceRow> choices;
    return ProductionNewLineVariants(view,lines)&&ProductionNewChoicesRead(view,lines,choices)&&index<choices.size()&&
        choices[index].index==index&&choices[index].supported&&!choices[index].already;
}
int ProductionCreate(unsigned index){ConstructionView view;uintptr_t variant=0;if(!ProductionCreateBindings()||!ProductionCurrent(view)||!NativeAdapter_TimeCanControl()||!ProductionVariant(view,index,variant)||!ProductionMilitaryVariant(variant)||ProductionCreated(index)!=0)return 0;
    if(AgentVersionNew(g_sha.c_str()) && !ProductionNewCreateAllowed(view,index))return 0;
    unsigned char* command=nullptr;
    if(g_productionCreate.inplace){command=(unsigned char*)((void* (__fastcall*)(size_t))(g_base+g_productionCreate.allocator))(0x40);if(command)((void* (__fastcall*)(void*))(g_base+g_productionCreate.factory))(command);}
    else command=(unsigned char*)((void* (__fastcall*)(void))(g_base+g_productionCreate.factory))();
    if(!command||!ResearchObject((uintptr_t)command,g_productionCreate.command))return 0;
    *(unsigned*)(command+0x28)=view.own.country;uint64_t id=0;if(!Read((void*)(variant+8),&id,8)){ConstructionRelease(command);return 0;}memcpy(command+0x2c,&id,8);memset(command+0x34,0,8);command[0x3c]=0;
    if(!((unsigned char (__fastcall*)(void*,void*))(g_base+g_productionCreate.check))(command,nullptr)){ConstructionRelease(command);return 0;}
    uintptr_t app=0;if(!Ptr(g_base+NativeAdapter_Symbol(NSY_APP),app)){ConstructionRelease(command);return 0;}void* client=((void* (__fastcall*)(void*))(*(void***)app)[17])((void*)app);
    if(!client){ConstructionRelease(command);return 0;}return ((unsigned char (__fastcall*)(void*,void*,unsigned char))(g_base+g_research.queue))(client,command,0)?1:0;
}

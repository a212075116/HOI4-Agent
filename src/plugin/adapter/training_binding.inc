bool DeploymentBindings();
bool DeploymentLineAllowed(uintptr_t line);
#include "training_math.h"
struct TrainingTemplate {uintptr_t object=0;uint64_t id=0;int manpower=0;std::string name;};
#include "template_grid_binding.inc"
static unsigned g_trainingBeforeCount=0,g_trainingSentTemplate=0,g_trainingSentProvince=0,g_trainingSentParallel=1,g_trainingSentSeries=1;
static uint64_t g_trainingMergedConveyorId=0;
static unsigned g_trainingMergedBeforeLines=0;
static bool g_trainingFactoryVerified=false;
bool TrainingUnpackParam(unsigned packed,unsigned& indexOut,unsigned& parallelOut,unsigned& seriesOut) {
    if(packed>>24)return false;
    indexOut=packed&0xffu;
    unsigned rawPar=(packed>>8)&0xffu;
    unsigned rawSer=(packed>>16)&0xffu;
    if(rawPar>64u)return false;
    if(rawSer>99u && rawSer!=255u)return false;
    parallelOut=rawPar?rawPar:1u;
    seriesOut=(rawSer==255u)?0u:(rawSer?rawSer:1u);
    return true;
}
DWORD TrainingRva(DWORD legacy,DWORD updated){return AgentVersionNew(g_sha.c_str())?A1194(updated):legacy;}
bool TrainingArrayValid(unsigned count,unsigned capacity,unsigned limit){return count<=limit&&capacity<=4096&&count<=capacity;}
bool UnitLogisticsNewAggregate(uintptr_t,uintptr_t,DWORD,long long&);
bool TrainingBindings() {
    DWORD type=0;
    if(AgentVersionNew(g_sha.c_str())){
        DWORD status=0,group=0,line=0,deployment=0,definition=0;
        if(!ResearchBindings()||!InventoryBindings()||!ConstructionBindings()||!ProductionBindings()||
           !ResearchType(type,".?AVCCreateConveyorExtendedCommand@@")||type!=A1194(0x2abfdd0)||ResearchFileSlot(type,9)!=A1194(0x1c31720)||ResearchFileSlot(type,10)!=A1194(0x1c30a90)||
           !ResearchType(status,".?AVCDeploymentStatus@@")||status!=A1194(0x29dc598)||ResearchFileSlot(status,2)!=A1194(0xd75f30)||
           !ResearchType(group,".?AVCMilitaryDeploymentConveyor@@")||group!=A1194(0x29daa08)||ResearchFileSlot(group,2)!=A1194(0xd4bb40)||
           !ResearchType(line,".?AVCMilitaryDeploymentLine@@")||line!=A1194(0x29da9b0)||ResearchFileSlot(line,2)!=A1194(0xd4bc90)||
           !ResearchType(deployment,".?AVCMilitaryDeployment@@")||deployment!=A1194(0x29da928)||
           !ResearchType(definition,".?AVCReferencedDivisionTemplate@@")||definition!=A1194(0x29cc350))return false;
        if(!g_trainingFactoryVerified){if(ResearchFactory(type,0x40)!=A1194(0x1c30250))return false;g_trainingFactoryVerified=true;}
        return TimeCode(A1194(0x1c30250))&&TimeCode(A1194(0x1c2ecb0))&&TimeCode(A1194(0x1c31720),0x220)&&TimeCode(A1194(0x1c30a90))&&TimeCode(A1194(0x74ae20))&&
            TimeCode(A1194(0xd70c90))&&TimeCode(A1194(0xd6ff00))&&TimeCode(A1194(0xd75f30))&&TimeCode(A1194(0xd4bb40))&&TimeCode(A1194(0xd4bc90))&&TimeCode(A1194(0xd4ba60))&&TimeCode(A1194(0xd5dae0))&&
            TimeCode(A1194(0x139629a),0x2a)&&ResearchCall(A1194(0x1396130),0x18f)==A1194(0x1c2ecb0)&&ResearchCall(A1194(0x1c31720),0x93)==A1194(0xd6ff00);
    }
    return ResourceBuild()&&InventoryBindings()&&ConstructionBindings()&&ResearchType(type,".?AVCCreateConveyorExtendedCommand@@")&&type==0x2a48488&&
        TimeCode(0x1ba28c0)&&TimeCode(0x1ba1290)&&TimeCode(0x1ba39f0)&&TimeCode(0x1ba3100)&&TimeCode(0xd0f4f0)&&
        TimeCode(0xd0e740)&&TimeCode(0xd14650)&&TimeCode(0xcebc10)&&TimeCode(0xcebd60)&&TimeCode(0xcebb30)&&TimeCode(0xcfc300);
}
bool TrainingCurrent(ResearchView& own,uintptr_t& status) {
    return TrainingBindings()&&ResearchCurrent(own)&&Ptr((void*)(own.owner+0xf70),status)&&ResearchObject(status,TrainingRva(0x295fc38,0x29dc598));
}
bool TrainingTemplates(const ResearchView& own,std::vector<TrainingTemplate>& templates) {
    uintptr_t data=0;unsigned count=0,capacity=0;std::set<uint64_t> ids;
    if(!Ptr((void*)(own.owner+0x1b8),data)||!Read((void*)(own.owner+0x1c4),&count,4)||count>256)return false;
    if(AgentVersionNew(g_sha.c_str())&&(!Read((void*)(own.owner+0x1c0),&capacity,4)||!TrainingArrayValid(count,capacity,256)||(count&&!data)))return false;
    for(unsigned i=0;i<count;++i){TrainingTemplate row;unsigned country=0;NativeString text={};
        if(!Ptr((void*)(data+i*8),row.object)||!ResearchObject(row.object,TrainingRva(0x294f5b0,0x29cc350))||!Read((void*)(row.object+8),&row.id,8)||
           !Read((void*)(row.object+0x1ec),&country,4)||country!=own.country||!Read((void*)(row.object+0x190),&row.manpower,4)||row.manpower<0||row.manpower>10000000||!Read((void*)(row.object+0x20),&text,sizeof(text))||text.size>240||text.cap<text.size)return false;
        if(AgentVersionNew(g_sha.c_str())&&(!row.id||!ids.insert(row.id).second))return false;
        row.name.resize(text.size);if(text.size&&!Read(NativeString_Data(&text),row.name.data(),text.size))return false;templates.push_back(row);
    }
    return true;
}
void* TrainingCommand(const TrainingTemplate& item,unsigned province,unsigned parallelCount=1,unsigned seriesCount=1) {
    void* command=((void* (__fastcall*)())(g_base+TrainingRva(0x1ba28c0,0x1c30250)))();if(!command)return nullptr;
    void* initialized=((void* (__fastcall*)(void*,void*,unsigned,unsigned,unsigned,unsigned))(g_base+TrainingRva(0x1ba1290,0x1c2ecb0)))(command,(void*)item.object,province,0,parallelCount,seriesCount);
    if((AgentVersionNew(g_sha.c_str())&&initialized!=command)||!ResearchObject((uintptr_t)command,TrainingRva(0x2a48488,0x2abfdd0))){ConstructionRelease(command);return nullptr;}return command;
}
bool TrainingCount(uintptr_t status,unsigned& count) {
    unsigned capacity=0;if(!Read((void*)(status+0x54),&count,4)||count>1024)return false;
    return !AgentVersionNew(g_sha.c_str())||(Read((void*)(status+0x50),&capacity,4)&&TrainingArrayValid(count,capacity,1024));
}
bool TrainingManpower(uintptr_t value,long long& total) {
    uintptr_t data=0;unsigned count=0,capacity=0;total=0;
    if(!Ptr((void*)(value+8),data)||!Read((void*)(value+0x14),&count,4)||count>4096)return false;
    if(AgentVersionNew(g_sha.c_str())&&(!Read((void*)(value+0x10),&capacity,4)||!TrainingArrayValid(count,capacity,4096)||(count&&!data)))return false;
    for(unsigned i=0;i<count;++i){int amount=0;if(!Read((void*)(data+i*8+4),&amount,4)||amount<0)return false;total+=amount;}
    return true;
}
bool TrainingEquipmentJson(FILE*,uintptr_t,bool,uintptr_t,std::string*);
bool TrainingQueueJson(FILE* file,const ResearchView& own,uintptr_t status) {
    uintptr_t data=0;unsigned count=0;if(!TrainingCount(status,count)||!Ptr((void*)(status+0x48),data))return false;
    std::string json;char buffer[2048];auto emit=[&](const char* format,auto... values){_snprintf_s(buffer,sizeof(buffer),_TRUNCATE,format,values...);json+=buffer;};
    emit("[ ");
    for(unsigned i=0;i<count;++i){uintptr_t group=0,item=0,lines=0;unsigned number=0,province=0,series=0;uint64_t id=0,templateId=0;
        if(!Ptr((void*)(data+i*8),group)||!ResearchObject(group,TrainingRva(0x295e100,0x29daa08))||!Read((void*)(group+8),&id,8)||!Ptr((void*)(group+0x20),item)||
           !Read((void*)(item+8),&templateId,8)||!Read((void*)(group+0x4c),&province,4)||!Read((void*)(group+0x48),&series,4)||
           !Ptr((void*)(group+0x78),lines)||!Read((void*)(group+0x84),&number,4)||number>1024)return false;
        if(AgentVersionNew(g_sha.c_str())){unsigned cap=0,country=0;if(!id||!templateId||!ResearchObject(item,A1194(0x29cc350))||!Read((void*)(item+0x1ec),&country,4)||country!=own.country||!Read((void*)(group+0x80),&cap,4)||!TrainingArrayValid(number,cap,1024)||(number&&!lines))return false;}
        emit("%s{\"index\":%u,\"id\":\"%016llx\",\"template_id\":\"%016llx\",\"province\":%u,\"series\":%u,\"lines\":[",i?",":"",i,id,templateId,province,series);
        for(unsigned j=0;j<number;++j){uintptr_t line=0,deployment=0;long long progress=0,maximum=0,current=0,needed=0;
            if(!Ptr((void*)(lines+j*8),line)||!ResearchObject(line,TrainingRva(0x295e0a8,0x29da9b0))||!Ptr((void*)(line+0x30),deployment)||!ResearchObject(deployment,TrainingRva(0x295e020,0x29da928))||
               !Read((void*)(deployment+0x60),&progress,8)||!Read((void*)(deployment+0x68),&maximum,8)||progress<0||maximum<0||
               !TrainingManpower(deployment+0x70,current)||!TrainingManpower(deployment+0x90,needed))return false;
            uint64_t lineId=0;if(!Read((void*)(line+8),&lineId,8))return false;
            std::string equipment;bool known=TrainingEquipmentJson(nullptr,deployment+0x20,false,0,&equipment);
            emit("%s{\"index\":%u,\"training_raw\":\"%lld\",\"max_training_raw\":\"%lld\",\"manpower_allocated\":%lld,\"manpower_need\":%lld,\"equipment_breakdown_available\":%s,\"equipment_allocated\":",j?",":"",j,progress,maximum,current,needed,known?"true":"false");json+=known?equipment:"null";emit(",\"id\":\"%016llx\",\"deploy_check_available\":%s,\"native_deploy_allowed\":%s}",lineId,DeploymentBindings()?"true":"false",DeploymentLineAllowed(line)?"true":"false");
        }
        emit("]}");
    }
    emit("]");fprintf(file,"%s",json.c_str());return true;
}
bool TrainingEquipmentJson(FILE* file,uintptr_t pool,bool archetype,uintptr_t stock=0,std::string* captured=nullptr) {
    DWORD type=0;uintptr_t data=0;unsigned count=0,capacity=0;bool updated=AgentVersionNew(g_sha.c_str());
    if(!ResearchType(type,archetype?".?AVCEquipmentArcheTypePool@@":".?AVCEquipmentVariantPool@@")||!ResearchObject(pool,type)||
       !Ptr((void*)(pool+(archetype?8:0x20)),data)||!Read((void*)(pool+(archetype?0x14:0x2c)),&count,4)||count>256)return false;
    if(updated&&(!Read((void*)(pool+(archetype?0x10:0x28)),&capacity,4)||!TrainingArrayValid(count,capacity,256)||(count&&!data)))return false;
    std::string json;char buffer[1024];auto emit=[&](const char* format,auto... values){_snprintf_s(buffer,sizeof(buffer),_TRUNCATE,format,values...);json+=buffer;};
    emit("[");for(unsigned i=0;i<count;++i){uintptr_t item=0;long long amount=0,available=0;std::string name;
        if(!Ptr((void*)(data+i*16),item)||!Read((void*)(data+i*16+8),&amount,8)||amount<0||amount>1000000000000ll)return false;
        if(archetype){NativeString text={};DWORD itemType=0;if(!ResearchType(itemType,".?AVCEquipmentType@@")||!ResearchObject(item,itemType)||!Read((void*)(item+0x18),&text,sizeof(text))||text.size>240||text.cap<text.size)return false;name.resize(text.size);if(text.size&&!Read(NativeString_Data(&text),name.data(),text.size))return false;
            DWORD getter=TrainingRva(0x100ea70,0x1094900);long long reference=0;
            if(!TimeCode(getter))return false;
            if(updated){DWORD stockType=0;if(!ResearchType(stockType,".?AVCEquipmentVariantPool@@")||stockType!=A1194(0x27c6ec8)||!ResearchObject(stock,stockType)||!UnitLogisticsNewAggregate(stock,item,itemType,reference))return false;}
            void* returned=((void* (__fastcall*)(void*,long long*,void*))(g_base+getter))((void*)stock,&available,(void*)item);
            if(updated&&(returned!=&available||available!=reference))return false;
        }else if(!ProductionName(item,name))return false;
        emit("%s{\"equipment\":\"",i?",":"");
        for(unsigned char c:name){if(c=='"'||c=='\\'){json+='\\';json+=(char)c;}else if(c<32){char escaped[7];_snprintf_s(escaped,sizeof(escaped),_TRUNCATE,"\\u%04x",(unsigned)c);json+=escaped;}else json+=(char)c;}
        emit("\",\"amount_raw\":\"%lld\"",amount);
        if(archetype)emit(",\"available_stock_raw\":\"%lld\"",available);emit("}");}
    emit("]");if(captured)*captured=json;else fprintf(file,"%s",json.c_str());return true;
}
#include "template_probe_binding.inc"
#include "template_edit_binding.inc"
void TrainingJson(FILE* file) {
    ResearchView own;uintptr_t status=0;std::vector<TrainingTemplate> templates;
    if(!TrainingCurrent(own,status)||!TrainingTemplates(own,templates)){fprintf(file,",\"training\":{\"available\":false,\"reason\":\"TRAINING_BINDINGS_OR_OWN_TEMPLATES_UNAVAILABLE\"}");return;}
    int manpower=((int (__fastcall*)(void*))(g_base+TrainingRva(0xcfc300,0xd5dae0)))((void*)(own.owner+0x328));
    unsigned queuedManpower=0,limitManpower=0;Read((void*)(status+0xb8),&queuedManpower,4);Read((void*)(status+0xbc),&limitManpower,4);
    DivisionDesignerScope designer(own.country);
    fprintf(file,",\"training\":{\"queued_manpower\":%u,\"queue_manpower_limit\":%u,\"available\":true,\"scope\":\"own_normal_training_parallel_series_auto_merge\",\"parallel_series_supported\":true,\"max_parallel_lines\":64,\"max_series\":99,\"free_manpower\":%d,\"template_equipment_requirements_supported\":true,\"equipment_raw_per_unit\":100000,\"calendar_eta_available\":false,\"templates\":[",queuedManpower,limitManpower,manpower);
    for(unsigned i=0;i<templates.size();++i){const auto& row=templates[i];bool allowed=((unsigned char (__fastcall*)(void*,void*,unsigned,void*))(g_base+TrainingRva(0xd0e740,0xd6ff00)))((void*)status,(void*)(row.object+0x18),1,nullptr)!=0;
        fprintf(file,"%s{\"index\":%u,\"id\":\"%016llx\",\"name\":",i?",":"",i,row.id);ResearchJsonString(file,row.name);fprintf(file,",\"required_manpower\":%d,\"native_queue_condition\":%s,\"equipment_requirements\":",row.manpower,allowed?"true":"false");
        uintptr_t production=0;bool equipmentAvailable=Ptr((void*)(own.owner+0xf68),production)&&TrainingEquipmentJson(file,row.object+0x120,true,production+0x200);
        if(!equipmentAvailable)fprintf(file,"null");fprintf(file,",\"equipment_requirements_available\":%s",equipmentAvailable?"true":"false");TemplateCompositionJson(file,row.object);TemplateCombatStatsJson(file,row,designer);TemplateProbeJson(file,own,status,row);fputc('}',file);}
    fprintf(file,"],\"queue\":");if(!TrainingQueueJson(file,own,status))fprintf(file,"null");TemplateEditJson(file,own,status,&templates,&designer);fprintf(file,"}");
}
static bool TrainingAddLineBindings1201() {
    if (!AgentVersion120x(g_sha.c_str())) return false;
    DWORD vt = 0;
    return ResearchType(vt, ".?AVCAddConveyorLineCommand@@") && vt == A1201(kRva1201_AddConveyorLineCmdVt) &&
           TimeCode(A1201(kRva1201_AddConveyorLineCmdFactory), 12) &&
           TimeCode(A1201(kRva1201_AddConveyorLineCmdCheck), 8);
}

static bool TrainingFindMergeTarget(
    uintptr_t status, uint64_t templateId, unsigned province, unsigned seriesCount, bool explicitSeries,
    unsigned addParallel, uint64_t& outConveyorId, unsigned& outCurrentLines
) {
    outConveyorId = 0;
    outCurrentLines = 0;
    uintptr_t data = 0;
    unsigned count = 0;
    if (!TrainingCount(status, count) || !count || !Ptr((void*)(status + 0x48), data) || !data) return false;
    for (unsigned i = 0; i < count; ++i) {
        uintptr_t group = 0, item = 0;
        uint64_t gid = 0, tid = 0;
        unsigned gProv = 0, gSeries = 0, gLines = 0;
        if (!Ptr((void*)(data + (size_t)i * 8), group) || !ResearchObject(group, TrainingRva(0x295e100, 0x29daa08)) ||
            !Read((void*)(group + 8), &gid, 8) || !gid || !Ptr((void*)(group + 0x20), item) ||
            !Read((void*)(item + 8), &tid, 8) || tid != templateId ||
            !Read((void*)(group + 0x4c), &gProv, 4) || gProv != province ||
            !Read((void*)(group + 0x48), &gSeries, 4) || !Read((void*)(group + 0x84), &gLines, 4)) continue;
        bool seriesMatch = (gSeries == seriesCount) || (!explicitSeries && gSeries == 0);
        if (seriesMatch && gLines + addParallel <= 64u) {
            outConveyorId = gid;
            outCurrentLines = gLines;
            return true;
        }
    }
    return false;
}

int TrainingStart(unsigned packed,unsigned province) {
    ResearchView own;uintptr_t status=0;std::vector<TrainingTemplate> templates;
    unsigned index=0,parallelCount=1,seriesCount=1;
    if(!province||province>100000||!TrainingUnpackParam(packed,index,parallelCount,seriesCount)||!TrainingCurrent(own,status)||!NativeAdapter_TimeCanControl()||!TrainingTemplates(own,templates)||!TrainingInputValid(index,(unsigned)templates.size(),province)||
       !TrainingCount(status,g_trainingBeforeCount))return 0;
    g_trainingMergedConveyorId = 0;
    g_trainingMergedBeforeLines = 0;
    // Prevent stacking duplicate 1/1 rows: if a matching conveyor for (template, province, series) exists,
    // append parallelCount lines directly into that existing conveyor via CAddConveyorLineCommand.
    uint64_t mergeId = 0;
    unsigned beforeLines = 0;
    bool explicitSeries = ((packed >> 16) & 0xffu) != 0;
    if (TrainingAddLineBindings1201() &&
        TrainingFindMergeTarget(status, templates[index].id, province, seriesCount, explicitSeries, parallelCount, mergeId, beforeLines)) {
        unsigned char* cmd = (unsigned char*)((void* (__fastcall*)(void))(g_base + A1201(kRva1201_AddConveyorLineCmdFactory)))();
        if (cmd && ResearchObject((uintptr_t)cmd, A1201(kRva1201_AddConveyorLineCmdVt))) {
            memcpy(cmd + 0x28, &mergeId, 8);
            *(int32_t*)(cmd + 0x30) = (int32_t)parallelCount;
            void** tbl = *(void***)cmd;
            if (((unsigned char (__fastcall*)(void*, void*))tbl[9])(cmd, nullptr)) {
                uintptr_t app = 0;
                void* client = Ptr(g_base + NativeAdapter_Symbol(NSY_APP), app)
                    ? ((void* (__fastcall*)(void*))(*(void***)app)[17])((void*)app) : nullptr;
                if (client && ((unsigned char (__fastcall*)(void*, void*, unsigned char))(g_base + g_research.queue))(client, cmd, 0)) {
                    g_trainingSentTemplate = packed;
                    g_trainingSentProvince = province;
                    g_trainingSentParallel = parallelCount;
                    g_trainingSentSeries = seriesCount;
                    g_trainingMergedConveyorId = mergeId;
                    g_trainingMergedBeforeLines = beforeLines;
                    return 1;
                }
            }
            ((void* (__fastcall*)(void*, unsigned))tbl[0])(cmd, 1);
            return 0;
        }
    }
    void* command=TrainingCommand(templates[index],province,parallelCount,seriesCount);if(!command)return 0;
    if(!((unsigned char (__fastcall*)(void*,void*))(g_base+TrainingRva(0x1ba39f0,0x1c31720)))(command,nullptr)){ConstructionRelease(command);return 0;}
    uintptr_t app=0;if(!Ptr(g_base+NativeAdapter_Symbol(NSY_APP),app)){ConstructionRelease(command);return 0;}
    void* client=((void* (__fastcall*)(void*))(*(void***)app)[17])((void*)app);if(!client){ConstructionRelease(command);return 0;}
    g_trainingSentTemplate=packed;g_trainingSentProvince=province;g_trainingSentParallel=parallelCount;g_trainingSentSeries=seriesCount;
    return ((unsigned char (__fastcall*)(void*,void*,unsigned char))(g_base+g_research.queue))(client,command,0)?1:0;
}
int TrainingStarted(unsigned packed,unsigned province) {
    ResearchView own;uintptr_t status=0,data=0,group=0,item=0;std::vector<TrainingTemplate> templates;unsigned count=0,where=0,lines=0,series=0,index=0,parallelCount=1,seriesCount=1;uint64_t id=0;
    if(packed!=g_trainingSentTemplate||province!=g_trainingSentProvince||!TrainingUnpackParam(packed,index,parallelCount,seriesCount)||!TrainingCurrent(own,status)||!TrainingTemplates(own,templates)||index>=templates.size()||!TrainingCount(status,count))return -1;
    if(g_trainingMergedConveyorId) {
        if(!Ptr((void*)(status+0x48),data)||!data)return -1;
        for(unsigned i=0;i<count;++i){
            uintptr_t g=0;uint64_t gid=0;unsigned ln=0;
            if(Ptr((void*)(data+(size_t)i*8),g)&&g&&Read((void*)(g+8),&gid,8)&&gid==g_trainingMergedConveyorId){
                if(!Read((void*)(g+0x84),&ln,4))return -1;
                return ln==g_trainingMergedBeforeLines+g_trainingSentParallel?1:0;
            }
        }
        return -1;
    }
    if(count!=g_trainingBeforeCount+1)return 0;
    if(!Ptr((void*)(status+0x48),data)||!Ptr((void*)(data+(count-1)*8),group)||!ResearchObject(group,TrainingRva(0x295e100,0x29daa08))||!Ptr((void*)(group+0x20),item)||
       !Read((void*)(item+8),&id,8)||!Read((void*)(group+0x48),&series,4)||!Read((void*)(group+0x4c),&where,4)||!Read((void*)(group+0x84),&lines,4))return -1;
    if(AgentVersionNew(g_sha.c_str())){unsigned country=0,capacity=0;
        if(!ResearchObject(item,A1194(0x29cc350))||!Read((void*)(item+0x1ec),&country,4)||country!=own.country||!Read((void*)(group+0x80),&capacity,4)||!TrainingArrayValid(lines,capacity,1024))return -1;}
    return id==templates[index].id&&where==province&&lines==g_trainingSentParallel&&series==g_trainingSentSeries?1:0;
}
bool TrainingSignature(uint64_t& hash) {
    ResearchView own;uintptr_t status=0,data=0;unsigned count=0;std::vector<TrainingTemplate> templates;
    if(!TrainingCurrent(own,status)||!TrainingTemplates(own,templates)||!TrainingCount(status,count)||!Ptr((void*)(status+0x48),data))return false;
    hash=(hash^count)*1099511628211ull;for(const auto& item:templates){hash=(hash^item.id^(unsigned)item.manpower)*1099511628211ull;uint64_t grid=hash;if(TemplateCompositionSignature(item.object,grid))hash=grid;else hash=(hash^0x5447524944554eull)*1099511628211ull;}
    int manpower=((int (__fastcall*)(void*))(g_base+TrainingRva(0xcfc300,0xd5dae0)))((void*)(own.owner+0x328));hash=(hash^(unsigned)manpower)*1099511628211ull;
    for(unsigned i=0;i<count;++i){uintptr_t group=0,lines=0;unsigned n=0;if(!Ptr((void*)(data+i*8),group)||!Ptr((void*)(group+0x78),lines)||!Read((void*)(group+0x84),&n,4)||n>1024)return false;
        if(AgentVersionNew(g_sha.c_str())){unsigned capacity=0;if(!ResearchObject(group,A1194(0x29daa08))||!Read((void*)(group+0x80),&capacity,4)||!TrainingArrayValid(n,capacity,1024)||(n&&!lines))return false;}
        uint64_t groupId=0;unsigned province=0;if(!Read((void*)(group+8),&groupId,8)||!Read((void*)(group+0x4c),&province,4))return false;hash=(hash^groupId^province)*1099511628211ull;
        for(unsigned j=0;j<n;++j){uintptr_t line=0,deployment=0;uint64_t progress=0;if(!Ptr((void*)(lines+j*8),line)||!Ptr((void*)(line+0x30),deployment)||!Read((void*)(deployment+0x60),&progress,8))return false;
            if(AgentVersionNew(g_sha.c_str())&&(!ResearchObject(line,A1194(0x29da9b0))||!ResearchObject(deployment,A1194(0x29da928))))return false;uint64_t lineId=0;if(!Read((void*)(line+8),&lineId,8))return false;hash=(hash^progress^lineId^(DeploymentLineAllowed(line)?1ull:0ull))*1099511628211ull;
            long long current=0,needed=0;if(!TrainingManpower(deployment+0x70,current)||!TrainingManpower(deployment+0x90,needed))return false;
            hash=(hash^(uint64_t)current^(uint64_t)needed)*1099511628211ull;
            uintptr_t equipment=0;unsigned number=0;if(!Ptr((void*)(deployment+0x40),equipment)||!Read((void*)(deployment+0x4c),&number,4)||number>256)return false;
            if(AgentVersionNew(g_sha.c_str())){unsigned capacity=0;if(!Read((void*)(deployment+0x48),&capacity,4)||!TrainingArrayValid(number,capacity,256)||(number&&!equipment))return false;}
            for(unsigned e=0;e<number;++e){uintptr_t variant=0;uint64_t id=0,amount=0;if(!Ptr((void*)(equipment+e*16),variant)||!Read((void*)(variant+8),&id,8)||!Read((void*)(equipment+e*16+8),&amount,8))return false;hash=(hash^id^amount)*1099511628211ull;}
}}
    if(!TemplateEditSignature(own,status,hash))return false;
    return true;
}

/* Isolated, opt-in developer probe. Never dispatches the native command. */
struct TemplateProbeResult {int failLine=0,gridWidth=0,gridHeight=0,gridCapacity=0,gridCount=0,gridPresent=0;bool available=false,eligible=false,commandAccepted=false;long long cost=0,xp=0;int beforeManpower=0,afterManpower=0;std::string beforeEquipment,afterEquipment;};
bool TemplateProbeRead(const ResearchView& own,uintptr_t status,const TrainingTemplate& row,TemplateProbeResult& out,void** retained=nullptr) {
    DWORD cmdType=0,subType=0,xpType=0;
    if(row.id!=0x0000000100000034ull || !NativeAdapter_TimeCanControl() ||
       !ResearchType(cmdType,".?AVCUpdateDivisionTemplateCommand@@")||cmdType!=0x29abc38||
       !ResearchType(subType,".?AVCSubUnitDefinition@@")||subType!=0x2789e08||
       !ResearchType(xpType,".?AVCCountryExperienceStatus@@")||xpType!=0x29a80c0||
       ResearchFileSlot(cmdType,9)!=0x1ba03f0||ResearchFileSlot(cmdType,10)!=0x1b9fae0||
       !TimeCode(0xba1fd0,0x3c3)||!TimeCode(0x101ca10,32)||!TimeCode(0xba24d0,32)||
       !TimeCode(0x12fb340,0x41c)||!TimeCode(0xba5400,0x38)||!TimeCode(0xba41f0,0x5ba)||
       !TimeCode(0x1689dc0,0x16e)||!TimeCode(0x1b9e7f0,0x104)||!TimeCode(0x1ba03f0,0x140)||
       !TimeCode(0x24ed580,32)||!TimeCode(0x21c9af0,16)||!TimeCode(0x21c9b00,16)){out.failLine=__LINE__;return false;}
    uintptr_t items=0,empty=0,xp=0,production=0;unsigned n=0,cap=0,found=0;uintptr_t candidate=0;
    if(!Ptr((void*)(status+0x20),items)||!Read((void*)(status+0x28),&cap,4)||!Read((void*)(status+0x2c),&n,4)||
       n>cap||cap>4096||(n&&!items)||!Ptr(g_base+0x333a210,empty)||!ResearchObject(empty,0x2943ec0)||
       !Ptr((void*)(own.owner+0x1588),xp)||!ResearchObject(xp,xpType)||!Ptr((void*)(own.owner+0xf68),production)){out.failLine=__LINE__;return false;}
    for(unsigned i=0;i<n;++i){uintptr_t item=0;NativeString name={};unsigned char active=0;
        if(!Ptr((void*)(items+i*8),item)||!item||!Read((void*)(item+0x10),&active,1)){out.failLine=__LINE__;return false;}
        if(!active)continue;if(!ResearchObject(item,subType)||!Read((void*)(item+0x18),&name,sizeof(name))||name.size>240||name.cap<name.size){out.failLine=__LINE__;return false;}
        if(name.size==17){char key[17];if(!Read(NativeString_Data(&name),key,17)){out.failLine=__LINE__;return false;}
            if(!memcmp(key,"logistics_company",17)){candidate=item;++found;}}
    }
    if(found!=1||!candidate){out.failLine=__LINE__;return false;}
    uintptr_t data=row.object+0x18;TemplateComposition before;if(!TemplateCompositionRead(row.object,before)||before.support.width!=1||before.support.height!=5){out.failLine=__LINE__;return false;}
    for(const auto& cell:before.support.cells)if(cell.x==0&&cell.y==2){out.failLine=__LINE__;return false;}
    unsigned country=own.country,xy=2u<<16;unsigned char mode=0,canTrain=0;
    if(!Read((void*)(data+0x1b4),&mode,1)||!Read((void*)(candidate+(mode?0x5c3:0x5c4)),&canTrain,1)){out.failLine=__LINE__;return false;}
    out.eligible=canTrain&&((unsigned char (__fastcall*)(void*,void*,unsigned*,unsigned,void*,void*))(g_base+0xba1fd0))((void*)data,(void*)candidate,&country,1,&xy,(void*)empty)!=0;
    ((void* (__fastcall*)(long long*,void*))(g_base+0x24ed580))(&out.xp,(void*)(xp+0x10));
    if(out.xp<0||out.xp>1000000000ll){out.failLine=__LINE__;return false;}
    out.available=true;if(!out.eligible)return true;
    if(!Read((void*)(data+0x178),&out.beforeManpower,4)||!TrainingEquipmentJson(nullptr,data+0x108,true,production+0x200,&out.beforeEquipment)){out.failLine=__LINE__;return false;}
    void* scratch=((void* (__fastcall*)(size_t))(g_base+0x21c9af0))(0x248);if(!scratch){out.failLine=__LINE__;return false;}
    scratch=((void* (__fastcall*)(void*,void*))(g_base+0x12fb340))(scratch,(void*)data);
    if(!ResearchObject((uintptr_t)scratch,0x294f560)){out.failLine=__LINE__;return false;}
    ((void (__fastcall*)(void*,void*,unsigned,unsigned char))(g_base+0xba5400))(scratch,(void*)candidate,xy,1);
    short gw=0,gh=0;Read((void*)((uintptr_t)scratch+0x68),&gw,2);Read((void*)((uintptr_t)scratch+0x6a),&gh,2);out.gridWidth=gw;out.gridHeight=gh;
    Read((void*)((uintptr_t)scratch+0x78),&out.gridCapacity,4);Read((void*)((uintptr_t)scratch+0x7c),&out.gridCount,4);
    TemplateGrid newSupport;bool valid=TemplateGridRead((uintptr_t)scratch,0x68,newSupport);unsigned present=0;
    if(!valid)out.failLine=901;
    if(valid)for(const auto& cell:newSupport.cells)if(cell.x==0&&cell.y==2&&cell.key=="logistics_company")++present;
    out.gridPresent=(int)present;if(valid&&(present!=1||newSupport.cells.size()!=before.support.cells.size()+1)){out.failLine=902;valid=false;}
    if(valid){((void* (__fastcall*)(long long*,void*,void*,unsigned*))(g_base+0x1689dc0))(&out.cost,(void*)(data+0x68),(void*)((uintptr_t)scratch+0x68),&country);
        if(out.cost<0||out.cost>1000000000ll){out.failLine=903;valid=false;}
        else if(!Read((void*)((uintptr_t)scratch+0x178),&out.afterManpower,4)){out.failLine=904;valid=false;}
        else if(!TrainingEquipmentJson(nullptr,(uintptr_t)scratch+0x108,true,production+0x200,&out.afterEquipment)){out.failLine=905;valid=false;}}
    if(valid){void* command=((void* (__fastcall*)(size_t))(g_base+0x21c9af0))(0x288);if(!command){out.failLine=906;valid=false;}else{
        command=((void* (__fastcall*)(void*,void*,long long,unsigned*,void*))(g_base+0x1b9e7f0))(command,scratch,out.cost,&country,(void*)row.object);
        uint64_t id=0;unsigned owner=0;long long cost=0;
        if(!ResearchObject((uintptr_t)command,cmdType)){out.failLine=907;valid=false;}
        else if(!Read((void*)((uintptr_t)command+0x270),&id,8)||id!=row.id){out.failLine=908;valid=false;}
        else if(!Read((void*)((uintptr_t)command+0x278),&owner,4)||owner!=country){out.failLine=909;valid=false;}
        else if(!Read((void*)((uintptr_t)command+0x280),&cost,8)||cost!=out.cost){out.failLine=910;valid=false;}
        if(valid)out.commandAccepted=((unsigned char (__fastcall*)(void*,void*))(g_base+0x1ba03f0))(command,nullptr)!=0;
        if(valid&&out.commandAccepted&&retained){*retained=command;command=nullptr;}
        if(command&&ResearchObject((uintptr_t)command,cmdType))ConstructionRelease(command);
    }}
    ConstructionRelease(scratch);return valid;
}

/* One isolated feasibility action: exact observed own infantry/logistics case. */
static uint64_t g_templateSentId=0;
static long long g_templateSentXp=0,g_templateSentCost=0;
static TemplateComposition g_templateBefore;
int TemplateSupportDiagnosticAdd(unsigned index,unsigned definitionId) {
    ResearchView own;uintptr_t status=0;std::vector<TrainingTemplate> templates;char enabled[4]={};
    if(GetEnvironmentVariableA("HOI4_AGENT_TEMPLATE_DIAG",enabled,sizeof(enabled))!=1||enabled[0]!='1')return 0;
    if(index!=0||definitionId!=29485||!TrainingCurrent(own,status)||!TrainingTemplates(own,templates)||index>=templates.size()||
       templates[index].id!=0x0000000100000034ull||!TemplateCompositionRead(templates[index].object,g_templateBefore))return 0;
    TemplateProbeResult quote;void* command=nullptr;
    if(!TemplateProbeRead(own,status,templates[index],quote,&command)||!quote.available||!quote.eligible||!quote.commandAccepted||!command)return 0;
    uintptr_t app=0;if(!Ptr(g_base+NativeAdapter_Symbol(NSY_APP),app)){ConstructionRelease(command);return 0;}
    void* client=((void* (__fastcall*)(void*))(*(void***)app)[17])((void*)app);
    if(!client){ConstructionRelease(command);return 0;}
    g_templateSentId=templates[index].id;g_templateSentXp=quote.xp;g_templateSentCost=quote.cost;
    return ((unsigned char (__fastcall*)(void*,void*,unsigned char))(g_base+g_research.queue))(client,command,0)?1:0;
}
int TemplateSupportDiagnosticAdded(unsigned index,unsigned definitionId) {
    ResearchView own;uintptr_t status=0,xp=0;std::vector<TrainingTemplate> templates;DWORD xpType=0;
    if(index!=0||definitionId!=29485||!g_templateSentId||!TrainingCurrent(own,status)||!TrainingTemplates(own,templates)||index>=templates.size()||
       templates[index].id!=g_templateSentId||!ResearchType(xpType,".?AVCCountryExperienceStatus@@")||!Ptr((void*)(own.owner+0x1588),xp)||!ResearchObject(xp,xpType))return -1;
    TemplateComposition after;if(!TemplateCompositionRead(templates[index].object,after))return -1;
    if(after.regiments.cells.size()!=g_templateBefore.regiments.cells.size()||after.support.cells.size()!=g_templateBefore.support.cells.size()+1)return 0;
    auto same=[](const TemplateGridCell& a,const TemplateGridCell& b){return a.x==b.x&&a.y==b.y&&a.id==b.id&&a.key==b.key;};
    for(size_t i=0;i<g_templateBefore.regiments.cells.size();++i)if(!same(after.regiments.cells[i],g_templateBefore.regiments.cells[i]))return -1;
    for(const auto& cell:g_templateBefore.support.cells){bool found=false;for(const auto& next:after.support.cells)if(same(cell,next)){found=true;break;}if(!found)return -1;}
    unsigned found=0;for(const auto& cell:after.support.cells)if(cell.x==0&&cell.y==2&&cell.id==definitionId&&cell.key=="logistics_company")++found;
    if(found!=1)return 0;long long now=0;((void* (__fastcall*)(long long*,void*))(g_base+0x24ed580))(&now,(void*)(xp+0x10));
    long long delta=g_templateSentXp-now;if(delta<g_templateSentCost-2||delta>g_templateSentCost+2)return 0;
    return 1;
}

void TemplateProbeJson(FILE* file,const ResearchView& own,uintptr_t status,const TrainingTemplate& row) {
    char enabled[4]={};if(row.id!=0x0000000100000034ull||GetEnvironmentVariableA("HOI4_AGENT_TEMPLATE_DIAG",enabled,sizeof(enabled))!=1||enabled[0]!='1')return;
    TemplateProbeResult view;if(!TemplateProbeRead(own,status,row,view)){fprintf(file,",\"diagnostic_template_probe\":{\"available\":false,\"failed_line\":%d,\"grid_width\":%d,\"grid_height\":%d,\"grid_capacity\":%d,\"grid_count\":%d,\"grid_present\":%d,\"cost_raw\":\"%lld\",\"army_xp_raw\":\"%lld\"}",view.failLine,view.gridWidth,view.gridHeight,view.gridCapacity,view.gridCount,view.gridPresent,view.cost,view.xp);return;}
    fprintf(file,",\"diagnostic_template_probe\":{\"available\":true,\"scope\":\"experimental_no_dispatch\",\"eligible\":%s,\"original_command_check\":%s,\"xp_scale\":100000,\"army_xp_raw\":\"%lld\",\"cost_raw\":\"%lld\",\"before_manpower\":%d,\"after_manpower\":%d,\"before_equipment\":",view.eligible?"true":"false",view.commandAccepted?"true":"false",view.xp,view.cost,view.beforeManpower,view.afterManpower);
    fprintf(file,"%s,\"after_equipment\":%s}",view.beforeEquipment.empty()?"null":view.beforeEquipment.c_str(),view.afterEquipment.empty()?"null":view.afterEquipment.c_str());
}

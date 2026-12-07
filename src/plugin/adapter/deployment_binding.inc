#include "deployment_math.h"
static std::vector<uint64_t> g_deployBefore;
static uint64_t g_deployLine=0,g_deployGroup=0;
static unsigned g_deployProvince=0,g_deploySentGroup=0,g_deploySentLine=0;
static bool g_deployFactoryVerified=false;
bool DeploymentBindings() {
    DWORD type=0;
    if(AgentVersionNew(g_sha.c_str())){
        DWORD line=0;if(!TrainingBindings()||!ResearchType(type,".?AVCDeployConveyorLineCommand@@")||type!=A1194(0x2ac06d0)||
           ResearchFileSlot(type,9)!=A1194(0x1c31940)||ResearchFileSlot(type,10)!=A1194(0x1c30c00)||
           !ResearchType(line,".?AVCMilitaryDeploymentLine@@")||line!=A1194(0x29da9b0)||ResearchFileSlot(line,2)!=A1194(0xd4bc90))return false;
        if(!g_deployFactoryVerified){if(ResearchFactory(type,0x30)!=A1194(0x1c30320))return false;g_deployFactoryVerified=true;}
        return TimeCode(A1194(0x1c30320))&&TimeCode(A1194(0x1c2ee80))&&TimeCode(A1194(0x1c31940),9)&&TimeCode(A1194(0x1c31590))&&TimeCode(A1194(0x1c30c00))&&
            TimeCode(A1194(0xd47cb0))&&TimeCode(A1194(0xd477b0))&&TimeCode(A1194(0xd4a190))&&TimeCode(A1194(0x1396fce),5)&&TimeCode(A1194(0x1397037),5)&&
            ResearchCall(A1194(0x1396970),0x65e)==A1194(0x1c2ee80)&&ResearchCall(A1194(0x1396970),0x6c7)==A1194(0x1c2ee80)&&
            ResearchCall(A1194(0xd47cb0),0x1d)==A1194(0xd477b0)&&ResearchCall(A1194(0xd47cb0),0x2e)==A1194(0xd4a190);
    }
    return TrainingBindings()&&ResearchType(type,".?AVCDeployConveyorLineCommand@@")&&type==0x2a48de8&&
        TimeCode(0x1ba2990)&&TimeCode(0x1ba1460)&&TimeCode(0x1ba3270)&&TimeCode(0xce7d50)&&TimeCode(0xce7850)&&TimeCode(0xcea260);
}
bool DeploymentLineAllowed(uintptr_t line) {
    return DeploymentBindings()&&ResearchObject(line,TrainingRva(0x295e0a8,0x29da9b0))&&
        ((unsigned char (__fastcall*)(void*,void*))(g_base+TrainingRva(0xce7d50,0xd47cb0)))((void*)line,nullptr)!=0;
}
bool DeploymentResolve(unsigned groupIndex,unsigned lineIndex,uintptr_t& group,uintptr_t& line) {
    ResearchView own;uintptr_t status=0,data=0,lines=0;unsigned groups=0,count=0;
    if(!TrainingCurrent(own,status)||!TrainingCount(status,groups)||groupIndex>=groups||
       !Ptr((void*)(status+0x48),data)||!Ptr((void*)(data+groupIndex*8),group)||!ResearchObject(group,TrainingRva(0x295e100,0x29daa08))||
       !Ptr((void*)(group+0x78),lines)||!Read((void*)(group+0x84),&count,4)||!DeploymentInputValid(groupIndex,lineIndex,groups,count)||
       !Ptr((void*)(lines+lineIndex*8),line)||!ResearchObject(line,TrainingRva(0x295e0a8,0x29da9b0)))return false;
    if(AgentVersionNew(g_sha.c_str())){unsigned capacity=0;if(!Read((void*)(group+0x80),&capacity,4)||!TrainingArrayValid(count,capacity,1024)||(count&&!lines))return false;}
    uintptr_t item=0;unsigned country=0;
    return Ptr((void*)(group+0x20),item)&&ResearchObject(item,TrainingRva(0x294f5b0,0x29cc350))&&Read((void*)(item+0x1ec),&country,4)&&country==own.country;
}
int DeploymentStart(unsigned groupIndex,unsigned lineIndex) {
    uintptr_t group=0,line=0,app=0;MilitaryView own;
    if(!DeploymentBindings()||!NativeAdapter_TimeCanControl()||!DeploymentResolve(groupIndex,lineIndex,group,line)||
       !DeploymentLineAllowed(line)||!MilitaryRead(own))return 0;
    g_deployBefore.clear();for(const auto& u:own.units)g_deployBefore.push_back(u.id);
    if(!Read((void*)(group+8),&g_deployGroup,8)||!Read((void*)(line+8),&g_deployLine,8)||!Read((void*)(group+0x4c),&g_deployProvince,4)||!g_deployGroup||!g_deployLine||!g_deployProvince)return 0;
    void* command=((void* (__fastcall*)())(g_base+TrainingRva(0x1ba2990,0x1c30320)))();if(!command)return 0;
    void* initialized=((void* (__fastcall*)(void*,void*))(g_base+TrainingRva(0x1ba1460,0x1c2ee80)))(command,(void*)line);
    if((AgentVersionNew(g_sha.c_str())&&initialized!=command)||!ResearchObject((uintptr_t)command,TrainingRva(0x2a48de8,0x2ac06d0))||!((unsigned char (__fastcall*)(void*,void*))(g_base+TrainingRva(0x1162ce0,0x1c31940)))(command,nullptr)||!Ptr(g_base+NativeAdapter_Symbol(NSY_APP),app)){ConstructionRelease(command);return 0;}
    void* client=((void* (__fastcall*)(void*))(*(void***)app)[17])((void*)app);if(!client){ConstructionRelease(command);return 0;}
    g_deploySentGroup=groupIndex;g_deploySentLine=lineIndex;
    return ((unsigned char (__fastcall*)(void*,void*,unsigned char))(g_base+g_research.queue))(client,command,0)?1:0;
}
int DeploymentStarted(unsigned groupIndex,unsigned lineIndex) {
    MilitaryView view;if(groupIndex!=g_deploySentGroup||lineIndex!=g_deploySentLine||!MilitaryRead(view))return -1;
    unsigned added=0;for(const auto& u:view.units){bool found=false;for(uint64_t old:g_deployBefore)if(old==u.id)found=true;if(!found){if(u.province!=g_deployProvince)return -1;++added;}}
    if(added!=1||view.units.size()!=g_deployBefore.size()+1)return 0;
    ResearchView own;uintptr_t status=0,data=0;unsigned groups=0;
    if(!TrainingCurrent(own,status)||!TrainingCount(status,groups)||!Ptr((void*)(status+0x48),data))return -1;
    for(unsigned i=0;i<groups;++i){uintptr_t group=0,lines=0;uint64_t id=0;unsigned count=0;
        if(!Ptr((void*)(data+i*8),group)||!Read((void*)(group+8),&id,8))return -1;
        if(AgentVersionNew(g_sha.c_str())&&!ResearchObject(group,A1194(0x29daa08)))return -1;
        if(id!=g_deployGroup)continue;
        if(!Ptr((void*)(group+0x78),lines)||!Read((void*)(group+0x84),&count,4)||count>1024)return -1;
        if(AgentVersionNew(g_sha.c_str())){unsigned capacity=0;if(!Read((void*)(group+0x80),&capacity,4)||!TrainingArrayValid(count,capacity,1024)||(count&&!lines))return -1;}
        for(unsigned j=0;j<count;++j){uintptr_t line=0;uint64_t lineId=0;if(!Ptr((void*)(lines+j*8),line)||!Read((void*)(line+8),&lineId,8))return -1;
            if(AgentVersionNew(g_sha.c_str())&&!ResearchObject(line,A1194(0x29da9b0)))return -1;if(lineId==g_deployLine)return 0;}
    }
    return 1;
}

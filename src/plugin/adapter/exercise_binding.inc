#include "exercise_math.h"
struct ExerciseView {uintptr_t group=0;uint64_t groupId=0;unsigned members=0;bool single=false,enabled=false,until=false;long long manpower=0,pool=0;int level=0;};
DWORD ExerciseRva(DWORD legacy,DWORD updated){return AgentVersionNew(g_sha.c_str())?A1194(updated):legacy;}
bool ExerciseBindings() {
    DWORD type=0;
    if(AgentVersionNew(g_sha.c_str())) {
        return ResearchBindings()&&ResearchType(type,".?AVCOrderGroupCommand@@")&&type==A1194(0x2a84560)&&
            ResearchFileSlot(type,9)==A1194(0x18df050)&&ResearchFileSlot(type,10)==A1194(0x18d6560)&&
            ResearchType(type,".?AVCOrderSetTrainingCommand@@")&&type==A1194(0x2a865a0)&&
            ResearchFileSlot(type,9)==A1194(0x18dfff0)&&ResearchFileSlot(type,10)==A1194(0x18dafc0)&&
            TimeCode(A1194(0x18d0140))&&TimeCode(A1194(0x18c9110))&&TimeCode(A1194(0x18df050))&&TimeCode(A1194(0x18d6560))&&
            TimeCode(A1194(0xf702d0))&&TimeCode(A1194(0xc417a0))&&TimeCode(A1194(0xc41620))&&TimeCode(A1194(0xc403a0))&&
            TimeCode(A1194(0x18d09c0))&&TimeCode(A1194(0x18caf50))&&TimeCode(A1194(0x18dfff0))&&TimeCode(A1194(0x18dafc0))&&
            TimeCode(A1194(0xc4bd10))&&TimeCode(A1194(0xcdb5a0))&&TimeCode(A1194(0xcc6570))&&TimeCode(A1194(0xc4f610),49)&&TimeCode(A1194(0xc4f0e0),8);
    }
    return ResourceBuild()&&ResearchBindings()&&ResearchType(type,".?AVCOrderGroupCommand@@")&&type==0x2a0aaf8&&ResearchType(type,".?AVCOrderSetTrainingCommand@@")&&type==0x2a0cbc8&&
        TimeCode(0x1840420)&&TimeCode(0x18391a0)&&TimeCode(0x184dd60)&&TimeCode(0x1846510)&&TimeCode(0x184f1a0)&&
        TimeCode(0x1840cd0)&&TimeCode(0x183b160)&&TimeCode(0x184ec00)&&TimeCode(0x184af70)&&TimeCode(0xbf62d0)&&TimeCode(0xc7e890)&&TimeCode(0xbf9b90,49)&&TimeCode(0xbf9660,8);
}
// Callers validate ExerciseBindings once per signature batch or action.
bool ExerciseRead(const MilitaryView& own,uintptr_t unit,ExerciseView& out) {
    if(!Ptr((void*)(unit+0xc0),out.group)||!TrainingManpower(unit+0x3d8,out.manpower)||out.manpower<0||out.manpower>10000000||
       !Read((void*)(unit+0x430),&out.pool,8)||out.pool<0||out.pool>9000000000000ll)return false;
    out.level=((int (__fastcall*)(void*))(g_base+ExerciseRva(0xc7e890,0xcdb5a0)))((void*)unit);if(out.level<0||out.level>32)return false;
    if(!out.group)return true;
    unsigned country=0;unsigned char enabled=0,until=0;uintptr_t members=0,member=0;
    if(!ResearchObject(out.group,ExerciseRva(0x29522b0,0x29cedc0))||!Read((void*)(out.group+8),&out.groupId,8)||!out.groupId||
       !Read((void*)(out.group+0x3c),&country,4)||country!=own.own.country||!Read((void*)(out.group+0x5c),&out.members,4)||out.members>4096||
       !Read((void*)(out.group+0x19d),&enabled,1)||enabled>1||!Read((void*)(out.group+0x1a0),&until,1)||until>1||(!enabled&&until))return false;
    out.enabled=enabled!=0;out.until=until!=0;
    if(out.members==1){if(!Ptr((void*)(out.group+0x50),members)||!Ptr((void*)members,member))return false;out.single=member==unit+0xb8;}
    return true;
}
void ExerciseUnitJson(FILE* file,const MilitaryView& own,const MilitaryUnit& row,bool bindingsReady) {
    ExerciseView x;uintptr_t unit=MilitaryUnitAddress(own,row.id);
    if(!bindingsReady||!unit||!ExerciseRead(own,unit,x)){fprintf(file,",\"exercise\":{\"available\":false,\"reason\":\"EXERCISE_OR_EXPERIENCE_UNAVAILABLE\"}");return;}
    fprintf(file,",\"exercise\":{\"available\":true,\"scope\":\"single_unit_army_only\",\"can_create_army\":%s,\"can_request_start\":%s,\"can_request_stop\":%s,\"experience\":{\"scale\":100000,\"pool_raw\":\"%lld\",\"manpower\":%lld,\"level_index\":%d,\"per_manpower_raw\":",!x.group?"true":"false",x.single&&!x.enabled&&!row.destination&&!row.combats?"true":"false",x.single&&x.enabled?"true":"false",x.pool,x.manpower,x.level);
    if(x.manpower)fprintf(file,"\"%lld\"",x.pool/x.manpower);else fprintf(file,"null");fprintf(file,"},\"army\":");
    if(x.group)fprintf(file,"{\"id\":\"%016llx\",\"member_count\":%u,\"single_unit\":%s,\"enabled\":%s,\"until_trained\":%s}",x.groupId,x.members,x.single?"true":"false",x.enabled?"true":"false",x.until?"true":"false");else fprintf(file,"null");fprintf(file,"}");
}
bool ExerciseSignature(const MilitaryView& own,uint64_t& hash) {
    if(!ExerciseBindings())return false;
    for(const auto& u:own.units){ExerciseView x;uintptr_t unit=MilitaryUnitAddress(own,u.id);if(!unit||!ExerciseRead(own,unit,x))return false;
        hash=(hash^x.groupId^x.members^(uint64_t)x.pool^(uint64_t)x.manpower^(unsigned)x.level^(x.enabled?1ull:0ull)^(x.until?2ull:0ull))*1099511628211ull;}
    return true;
}
bool ExerciseFind(uint64_t id,MilitaryView& view,uintptr_t& unit,ExerciseView& status) {
    if(!id||!ExerciseBindings()||!MilitaryRead(view)||!NativeAdapter_TimeCanControl())return false;
    bool controlled=false;for(const auto& row:view.units)if(row.id==id)controlled=true;
    unit=controlled?MilitaryUnitAddress(view,id):0;return unit&&ExerciseRead(view,unit,status);
}
int ExerciseSubmit(void* command,DWORD type,DWORD check) {
    uintptr_t app=0;if(!command)return 0;
    if(!ResearchObject((uintptr_t)command,type)||!((unsigned char (__fastcall*)(void*,void*))(g_base+check))(command,nullptr)||!Ptr(g_base+NativeAdapter_Symbol(NSY_APP),app)){ConstructionRelease(command);return 0;}
    void* client=((void* (__fastcall*)(void*))(*(void***)app)[17])((void*)app);if(!client){ConstructionRelease(command);return 0;}
    return ((unsigned char (__fastcall*)(void*,void*,unsigned char))(g_base+g_research.queue))(client,command,0)?1:0;
}
int ArmyCreate(uint64_t id) {
    MilitaryView view;uintptr_t unit=0,theater=0;ExerciseView x;
    if(!ExerciseFind(id,view,unit,x)||x.group||!Ptr((void*)(unit+0x2a0),theater)||!ResearchObject(theater,ExerciseRva(0x2975a48,0x29f22b8)))return 0;
    unsigned country=0;if(!Read((void*)(theater+0x48),&country,4)||country!=view.own.country)return 0;
    struct NativeArray {uint64_t* data;unsigned capacity,count;uintptr_t allocator;};
    uint64_t first=AgentVersionNew(g_sha.c_str())?id:(uint64_t)unit;
    NativeArray units={&first,1,1,0};
    void* command=((void* (__fastcall*)())(g_base+ExerciseRva(0x1840420,0x18d0140)))();if(!command)return 0;
    ((void* (__fastcall*)(void*,void*,void*,void*))(g_base+ExerciseRva(0x18391a0,0x18c9110)))(command,&units,(void*)theater,nullptr);
    uintptr_t refs=0;unsigned count=0;uint64_t found=0;
    if(!Ptr((BYTE*)command+0x30,refs)||!Read((BYTE*)command+0x3c,&count,4)||count!=1||!Read((void*)refs,&found,8)||found!=id){ConstructionRelease(command);return 0;}
    return ExerciseSubmit(command,ExerciseRva(0x2a0aaf8,0x2a84560),ExerciseRva(0x184dd60,0x18df050));
}
int ArmyCreated(uint64_t id) {MilitaryView view;uintptr_t unit=0;ExerciseView x;if(!ExerciseFind(id,view,unit,x))return -1;return x.group&&x.single?1:0;}
int ExerciseStart(uint64_t id,unsigned enabled) {
    MilitaryView view;uintptr_t unit=0;ExerciseView x;if(!ExerciseFind(id,view,unit,x)||!x.group||!x.single)return 0;
    for(const auto& u:view.units)if(u.id==id&&!ExerciseRequestValid(enabled,x.members,u.destination!=0,u.combats))return 0;
    void* command=((void* (__fastcall*)())(g_base+ExerciseRva(0x1840cd0,0x18d09c0)))();if(!command)return 0;
    ((void* (__fastcall*)(void*,void*,unsigned char,unsigned char))(g_base+ExerciseRva(0x183b160,0x18caf50)))(command,(void*)x.group,(unsigned char)enabled,0);
    return ExerciseSubmit(command,ExerciseRva(0x2a0cbc8,0x2a865a0),ExerciseRva(0x184ec00,0x18dfff0));
}
int Exercised(uint64_t id,unsigned enabled) {MilitaryView view;uintptr_t unit=0;ExerciseView x;if(!ExerciseFind(id,view,unit,x))return -1;return x.single&&x.enabled==(enabled!=0)&&!x.until?1:0;}

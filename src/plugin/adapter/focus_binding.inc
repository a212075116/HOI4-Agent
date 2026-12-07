struct FocusPlan {DWORD command=0,definition=0,progress=0,factory=0,allocator=0,check=0;bool inplace=false,ready=false;};
FocusPlan g_focus;
bool FocusBindings(){
    if(!ResearchBindings())return false;
    if(!g_focus.ready){
        if(!ResearchType(g_focus.command,".?AVCSetNationalFocusCommand@@")||!ResearchType(g_focus.definition,".?AVCNationalFocus@@")||!ResearchType(g_focus.progress,".?AVCNationalFocusProgress@@"))return false;
        g_focus.check=ResearchFileSlot(g_focus.command,9);g_focus.factory=ResearchFactory(g_focus.command,0x38);g_focus.allocator=ResearchCall(ResearchFileSlot(g_focus.command,13),0xe);
        if(!g_focus.factory){unsigned matches=0;
            for(const auto& section:g_sections)if(section.flags&IMAGE_SCN_MEM_EXECUTE){const BYTE* data=g_file.data()+section.raw;
                for(DWORD i=0;i+7<=section.bytes;++i)if(data[i]==0x48&&data[i+1]==0x8d&&data[i+2]==5){int delta=0;memcpy(&delta,data+i+3,4);if(section.rva+i+7+delta!=g_focus.command)continue;
                    DWORD root=ResearchFunctionRoot(section.rva+i);const BYTE* head=FileAt(root,10);const BYTE prefix[]={0x48,0x89,0x5c,0x24,0x10,0x48,0x89,0x4c,0x24,8};
                    if(head&&!memcmp(head,prefix,10)){g_focus.factory=root;++matches;}}
            }if(matches!=1)return false;g_focus.inplace=true;
        }g_focus.ready=true;
    }return TimeCode(g_focus.factory)&&TimeCode(g_focus.check);
}
struct FocusView {ResearchView own;uintptr_t tree=0,progress=0,current=0,items=0;unsigned count=0;};
bool FocusCurrent(FocusView& view){
    if(!FocusBindings()||!ResearchCurrent(view.own)||!Ptr((void*)(view.own.owner+0x1370),view.tree)||!view.tree||!Ptr((void*)(view.own.owner+0x1380),view.progress)||!ResearchObject(view.progress,g_focus.progress)||!Ptr((void*)(view.progress+0x10),view.current))return false;
    DWORD dbRva=AgentVersionNew(g_sha.c_str())?A1194(0x33dd3b8):0x332ef70;
    uintptr_t db=0;if(!Ptr(g_base+dbRva,db)||!db||!Ptr((void*)(db+0x58),view.items)||!Read((void*)(db+0x64),&view.count,4)||view.count>32768)return false;return true;
}
bool FocusItem(const FocusView& view,unsigned index,uintptr_t& item,std::string& name){
    uintptr_t tree=0;NativeString text={};
    if(index>=view.count||!Ptr((void*)(view.items+index*8),item)||!ResearchObject(item,g_focus.definition)||!Ptr((void*)(item+0x160),tree)||tree!=view.tree||!Read((void*)(item+0x18),&text,sizeof(text))||!text.size||text.size>240||text.cap<text.size)return false;
    name.resize(text.size);return Read(NativeString_Data(&text),name.data(),text.size);
}
unsigned char* FocusCommand(const FocusView& view,uintptr_t item){unsigned char* command=nullptr;
    if(g_focus.inplace){command=(unsigned char*)((void* (__fastcall*)(size_t))(g_base+g_focus.allocator))(0x38);if(command)((void* (__fastcall*)(void*))(g_base+g_focus.factory))(command);}
    else command=(unsigned char*)((void* (__fastcall*)(void))(g_base+g_focus.factory))();
    if(!command||!ResearchObject((uintptr_t)command,g_focus.command))return nullptr;
    *(unsigned*)(command+0x28)=view.own.country;*(uintptr_t*)(command+0x30)=item;return command;
}
#include "focus_cost_binding.inc"
bool FocusCompletedRead(const FocusView& view,std::vector<std::string>& out){
    out.clear();
    if(!AgentVersionSupported(g_sha.c_str())||!TimeCode(A3(0x2d6ba0,0x2ef560)))return false;
    uintptr_t items=0;unsigned count=0;
    if(!Ptr((void*)(view.progress+0x40),items)||!Read((void*)(view.progress+0x4c),&count,4)||count>4096||(count&&!items))return false;
    out.reserve(count);
    for(unsigned i=0;i<count;++i){uintptr_t item=0;NativeString text={};
        if(!Ptr((void*)(items+i*8),item)||!ResearchObject(item,g_focus.definition)||!Read((void*)(item+0x18),&text,sizeof(text))||!text.size||text.size>240||text.cap<text.size)return false;
        std::string name;name.resize(text.size);
        if(!Read(NativeString_Data(&text),name.data(),text.size))return false;
        out.push_back(std::move(name));
    }
    return true;
}
bool FocusSignature(uint64_t& hash){FocusView view;if(!FocusCurrent(view))return false;uint64_t progress=0;if(!Read((void*)(view.progress+0x38),&progress,8))return false;
    hash=1469598103934665603ull^(uint64_t)view.current^progress;FocusCostView cost;
    if(FocusCosts(view,cost)) {const long long fields[]={cost.limit,cost.daily,cost.rate};for(long long n:fields)hash=(hash^(uint64_t)n)*1099511628211ull;}
    else hash^=0xffffffffffffffffull;
    unsigned completedCount=0;if(Read((void*)(view.progress+0x4c),&completedCount,4)&&completedCount<=4096)hash=(hash^completedCount)*1099511628211ull;
    return true;
}
bool FocusJson(const char* path){FocusView view;if(!FocusCurrent(view))return false;FILE* file=nullptr;if(fopen_s(&file,path,"wb")||!file)return false;
    long long progress=0;Read((void*)(view.progress+0x38),&progress,8);
    FocusCostView cost;bool costs=FocusCosts(view,cost);
    fprintf(file,"{\"country_id\":%u,\"current\":",view.own.country);bool found=false;
    for(unsigned i=0;i<view.count;++i){uintptr_t item=0;std::string name;if(!FocusItem(view,i,item,name)||item!=view.current)continue;
        fprintf(file,"{\"focus\":%u,\"name\":",i);ResearchJsonString(file,name);long long duration=0;
        if(costs&&FocusDuration(view,item,duration))fprintf(file,",\"required_progress_days_raw\":\"%lld\"",duration);
        fprintf(file,"}");found=true;break;}
    if(!found)fprintf(file,"null");fprintf(file,",\"progress_raw\":%lld",progress);
    if(costs)FocusCostJson(file,cost);else fprintf(file,",\"cost_observation\":{\"available\":false,\"reason\":\"FOCUS_COST_BINDING_OR_CONTEXT_UNAVAILABLE\"}");
    std::vector<std::string> completed;bool completedOk=FocusCompletedRead(view,completed);
    fprintf(file,",\"completed_focuses_available\":%s,\"completed_focuses\":[",completedOk?"true":"false");
    for(size_t i=0;completedOk&&i<completed.size();++i){if(i)fputc(',',file);ResearchJsonString(file,completed[i]);}
    fprintf(file,"],\"candidates\":[");unsigned emitted=0;bool ok=true;
    for(unsigned i=0;i<view.count&&emitted<128;++i){uintptr_t item=0;std::string name;if(!FocusItem(view,i,item,name))continue;
        unsigned char* command=FocusCommand(view,item);if(!command){ok=false;break;}
        bool allowed=((unsigned char (__fastcall*)(void*,void*))(g_base+g_focus.check))(command,nullptr)!=0;ConstructionRelease(command);if(!allowed)continue;
        fprintf(file,"%s{\"focus\":%u,\"name\":",emitted?",":"",i);ResearchJsonString(file,name);long long duration=0;
        fprintf(file,",\"selectable_now\":%s",view.current?"false":"true");
        if(costs&&FocusDuration(view,item,duration))fprintf(file,",\"required_progress_days_raw\":\"%lld\"",duration);
        fprintf(file,"}");++emitted;}
    fprintf(file,"],\"candidate_limit\":128}");if(fclose(file))ok=false;return ok;
}
int FocusSelect(unsigned index){FocusView view;uintptr_t item=0;std::string name;if(!FocusCurrent(view)||view.current||!NativeAdapter_TimeCanControl()||!FocusItem(view,index,item,name))return 0;
    unsigned char* command=FocusCommand(view,item);if(!command)return 0;
    if(!((unsigned char (__fastcall*)(void*,void*))(g_base+g_focus.check))(command,nullptr)){ConstructionRelease(command);return 0;}
    uintptr_t app=0;if(!Ptr(g_base+NativeAdapter_Symbol(NSY_APP),app)){ConstructionRelease(command);return 0;}void* client=((void* (__fastcall*)(void*))(*(void***)app)[17])((void*)app);
    if(!client){ConstructionRelease(command);return 0;}return ((unsigned char (__fastcall*)(void*,void*,unsigned char))(g_base+g_research.queue))(client,command,0)?1:0;
}
int FocusSelected(unsigned index){FocusView view;uintptr_t item=0;std::string name;if(!FocusCurrent(view)||!FocusItem(view,index,item,name))return -1;return view.current==item?1:0;}

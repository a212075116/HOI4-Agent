bool WarCancelBindings(){return (AgentVersionNew(g_sha.c_str())?WarJustifyBindings():WargoalObservationBindings())&&ResearchFileSlot(A3(0x298bc60,0x2a079b8),56)==A3(0x1106980,0x11b7bb0)&&FrontlineCode(A3(0x1106980,0x11b7bb0))&&FrontlineCode(A3(0xbae550,0xc018f0));}
const WargoalActivityRow* WarCancelActivity(const WargoalOwnView& view,unsigned target) {
    const WargoalActivityRow* chosen=nullptr;
    if(!target||target>32767||target==view.own.country)return nullptr;
    for(const auto& x:view.active)if(x.target==target){if(chosen||x.type!="take_state"||x.states.size()!=1||x.progress>=100000)return nullptr;chosen=&x;}
    return chosen;
}
uint64_t WarFinishedFingerprint(const WargoalOwnView& view) {
    uint64_t hash=(1469598103934665603ull^view.finished.size())*1099511628211ull;
    for(const auto& x:view.finished){hash=(hash^x.object^x.source^x.target^x.typeId)*1099511628211ull;for(unsigned state:x.states)hash=(hash^state)*1099511628211ull;}return hash;
}
static unsigned g_cancelWarTarget=0;static uint64_t g_cancelWarFinished=0;
int WarCancelJustification(unsigned target) {
    WargoalOwnView view;uintptr_t type=0;unsigned char bypass=1;bool active=false;
    if(!NativeAdapter_TimeCanControl()||!WarCancelBindings()||!WargoalOwnRead(view)||!Read(g_base+A3(0x332f617,0x33dda87),&bypass,1)||bypass||!WarTakeStateType(type)||!WarIsJustifying(view.own,target,active)||!active)return 0;
    auto row=WarCancelActivity(view,target);unsigned key=0;if(!row||!Read((void*)(row->object+8),&key,4)||key!=0x3407)return 0;void* action=WarAction(view.own,target,row->states[0],type,0);if(!action)return 0;
    unsigned char force=1,send=1;if(!Read((BYTE*)action+0x70,&force,1)||force||!Read((BYTE*)action+0x71,&send,1)||send){ConstructionRelease(action);return 0;}
    void* command=WarWrap(action);if(!command)return 0;g_cancelWarTarget=target;g_cancelWarFinished=WarFinishedFingerprint(view);return ExerciseSubmit(command,A3(0x298b708,0x2a073c8),A3(0x1138e10,0x11c2420));
}
int WarJustificationCancelled(unsigned target) {
    WargoalOwnView view;bool active=false;if(target!=g_cancelWarTarget||!WarCancelBindings()||!WargoalOwnRead(view)||!WarIsJustifying(view.own,target,active))return -1;
    if(WarFinishedFingerprint(view)!=g_cancelWarFinished)return -1;
    if(active||std::any_of(view.active.begin(),view.active.end(),[&](const WargoalActivityRow& x){return x.target==target;}))return 0;return 1;
}

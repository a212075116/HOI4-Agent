#include "../../../src/plugin/adapter/native_adapter.cpp"
int main(){
#ifdef TACTICAL_SOURCE_AVAILABLE
 const char* names[]={"standing","defending","support","move","attack","strategic","naval_transfer","invasion","naval_transfer_intercepted","retreat","strategic_disabled","support_bombardment"};
 for(unsigned i=0;i<12;++i)if(strcmp(TacticalActionLabel(i+1),names[i]))return 2;
 if(strcmp(TacticalActionLabel(13),"unknown")||TacticalBindings())return 2;
 TacticalMovement m;m.available=true;m.progress=390000;m.required=770000;m.rate=15000;m.next=13253;TacticalMovementJson(stdout,m);puts("");m.rate=0;TacticalMovementJson(stdout,m);puts("");m.available=false;TacticalMovementJson(stdout,m);puts("");puts("tactical-values checks=14 failed=0 synthetic_only=1");return 0;
#else
 puts("tactical-values available=0 TACTICAL_SOURCE_MISSING synthetic_only=1");return 1;
#endif
}

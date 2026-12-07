#include "../../../src/plugin/adapter/native_adapter.cpp"
int main(){
#ifdef MANUAL_PROFILE_AVAILABLE
 unsigned checks=0;
 for(unsigned special=0;special<2;++special)for(unsigned enemy=0;enemy<2;++enemy){auto p=OrdinaryManualParameters(special!=0,enemy!=0);if(p.replace!=1||p.setGoal!=1||p.mode!=2||p.special!=special||p.friendly!=(enemy?0:1))return 2;++checks;}
 puts("manual-ui-profile checks=4 failed=0 synthetic_parameters_only=1");return 0;
#else
 puts("manual-ui-profile available=0 UI_PROFILE_MISSING synthetic_only=1");return 1;
#endif
}

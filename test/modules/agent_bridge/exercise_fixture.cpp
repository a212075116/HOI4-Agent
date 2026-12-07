#include <stdio.h>
#ifdef EXERCISE_SOURCE_AVAILABLE
#include "../../../src/plugin/adapter/exercise_math.h"
int main(){unsigned cases=0;for(unsigned state=0;state<3;++state)for(unsigned members=0;members<3;++members)for(unsigned moving=0;moving<2;++moving)for(unsigned combat=0;combat<2;++combat){bool expected=state<=1&&members==1&&(!state||(!moving&&!combat));if(ExerciseRequestValid(state,members,moving!=0,combat)!=expected)return 2;++cases;}printf("SINGLE_UNIT_ARMY_EXERCISE_BOUNDARY_OK cases=%u\n",cases);return 0;}
#else
int main(){puts("SINGLE_UNIT_ARMY_EXERCISE_UNAVAILABLE");return 1;}
#endif

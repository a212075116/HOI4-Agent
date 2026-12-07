#include <assert.h>
#include <stdio.h>
#ifndef TRAINING_SOURCE_AVAILABLE
int main(){puts("NORMAL_DIVISION_TRAINING_UNAVAILABLE");return 1;}
#else
#include "../../../src/plugin/adapter/training_math.h"
int main(){
    assert(TrainingInputValid(0,5,6521));assert(TrainingInputValid(4,5,6521));
    assert(!TrainingInputValid(5,5,6521));assert(!TrainingInputValid(0,0,6521));
    assert(!TrainingInputValid(0,257,6521));assert(!TrainingInputValid(0,5,0));
    assert(!TrainingInputValid(0,5,100001));assert(TrainingInputValid(0,256,100000));
    assert(TrainingInputValid(255,256,100000));assert(!TrainingInputValid(256,256,100000));
    assert(TrainingInputValid(0,1,1));assert(!TrainingInputValid(1,1,1));
    puts("NORMAL_TRAINING_BOUNDARY_OK cases=12");return 0;
}
#endif

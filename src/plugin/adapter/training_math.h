#ifndef HOI4_AGENT_TRAINING_MATH_H
#define HOI4_AGENT_TRAINING_MATH_H
static bool TrainingInputValid(unsigned index,unsigned count,unsigned province) {
    return count>0&&count<=256&&index<count&&province>0&&province<=100000;
}
#endif

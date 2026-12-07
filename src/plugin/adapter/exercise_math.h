#pragma once
inline bool ExerciseRequestValid(unsigned state,unsigned members,bool moving,unsigned combats) {
    return state<=1 && members==1 && (state==0 || (!moving && combats==0));
}

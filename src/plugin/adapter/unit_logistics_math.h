#pragma once
inline long long UnitEquipmentShortfall(long long need,long long have){return need>have?need-have:0;}
inline long long UnitEquipmentFill(long long need,long long have){return need>0?(have>=need?100000:have*100000/need):100000;}
inline long long UnitSupplyStatus(long long maximum,long long current,long long accumulator,int divisor){
    if(maximum<=0||divisor<=0)return 0;long long mean=accumulator/divisor;long long result=current>mean?current:mean;return result<0?0:result>100000?100000:result;
}

#include <assert.h>
#include <stdio.h>
#ifndef TRADE_CONTRACT_SOURCE_AVAILABLE
int main(){puts("TRADE_CONTRACT_MANAGEMENT_UNAVAILABLE");return 1;}
#else
#include "../../../src/plugin/adapter/trade_contract_math.h"
int main(){
    assert(TradeContractRequestValid(true,true,0));
    assert(!TradeContractRequestValid(true,true,8));
    assert(!TradeContractRequestValid(false,true,0));
    assert(!TradeContractRequestValid(false,false,8));
    assert(!TradeContractRequestValid(true,false,0));
    assert(TradeContractRequestValid(true,false,8));
    assert(TradeContractRequestValid(true,false,1000000));
    assert(!TradeContractRequestValid(true,false,1000001));
    puts("OWNED_TRADE_CONTRACT_BOUNDARY_OK cases=8");return 0;
}
#endif

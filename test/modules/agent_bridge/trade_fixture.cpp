#include <assert.h>
#include <stdio.h>
#ifndef TRADE_SOURCE_AVAILABLE
int main(){puts("TRADE_IMPORT_UNAVAILABLE");return 1;}
#else
#include "../../../src/plugin/adapter/trade_math.h"
int main(){
    assert(TradeQuoteIdentity(2,15877)==146949);
    assert(TradeQuoteIdentity(32767,65535)==2147483647u);
    assert(!TradeQuoteIdentity(0,1));assert(!TradeQuoteIdentity(1,0));
    assert(!TradeQuoteIdentity(32768,1));assert(!TradeQuoteIdentity(1,65536));
    assert(TradeRequestValid(8,8,1600000,1,2));
    assert(TradeRequestValid(16,8,1600000,2,2));
    assert(TradeRequestValid(5,8,500000,1,2));
    assert(TradeRequestValid(8,8,800000,0,0));
    assert(!TradeRequestValid(7,8,1600000,1,2));
    assert(!TradeRequestValid(24,8,1600000,3,3));
    assert(!TradeRequestValid(0,8,1600000,0,2));
    assert(!TradeRequestValid(8,0,1600000,1,2));
    assert(!TradeRequestValid(8,8,1600000,2,1));
    assert(!TradeRequestValid(8,8,1600000,-1,2));
    assert(!TradeRequestValid(8,8,1600000,1,-1));
    assert(!TradeRequestValid(1000001,8,100000000000ll,1,2));
    assert(!TradeRequestValid(8,8,-1,1,2));
    assert(!TradeRequestValid(8,1000001,1600000,1,2));
    puts("TRADE_QUOTE_AND_IMPORT_BOUNDS_OK cases=20");return 0;
}
#endif

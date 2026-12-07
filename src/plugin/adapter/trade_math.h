#ifndef HOI4_AGENT_TRADE_MATH_H
#define HOI4_AGENT_TRADE_MATH_H
static unsigned TradeQuoteIdentity(unsigned seller,unsigned resource) {
    return seller&&seller<=32767&&resource&&resource<=65535?(seller<<16)|resource:0;
}
static bool TradeRequestValid(unsigned units,unsigned step,long long maximum,int cost,int budget) {
    return units&&units<=1000000&&step&&step<=1000000&&maximum>=100000&&maximum<=100000000000ll&&
        units<=(unsigned)(maximum/100000)&&(!(units%step)||units==(unsigned)(maximum/100000))&&cost>=0&&budget>=0&&cost<=budget;
}
#endif

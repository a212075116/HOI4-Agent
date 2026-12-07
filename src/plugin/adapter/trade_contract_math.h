#ifndef HOI4_AGENT_TRADE_CONTRACT_MATH_H
#define HOI4_AGENT_TRADE_CONTRACT_MATH_H
static bool TradeContractRequestValid(bool owned,bool cancel,unsigned units) {
    return owned && (cancel ? units==0 : units>0&&units<=1000000);
}
#endif

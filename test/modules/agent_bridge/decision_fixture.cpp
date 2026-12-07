
#define CHECK(x) do{++cases;if(!(x)){printf("DECISION_FAIL case=%u\n",cases);return 2;}}while(0)
int main(){unsigned cases=0;CHECK(DecisionNormal("ordinary_decision",0,0));CHECK(!DecisionNormal("DEBUG_test",0,0));CHECK(!DecisionNormal("cheat_add_resources",0,0));CHECK(!DecisionNormal("debug_decisions",0,0));CHECK(!DecisionNormal("ordinary",1,0));CHECK(!DecisionNormal("ordinary",0,1));
DecisionSetWorld(7);g_decisionIntentWorld=7;g_decisionCountry=1;g_decisionObject=1234;g_decisionId=8;
CHECK(DecisionSelected(8,7)==0);DecisionRecord(1,1234,8);CHECK(DecisionSelected(8,7)==0);DecisionRecord(2,1234,7);CHECK(DecisionSelected(8,7)==0);DecisionRecord(1,999,7);CHECK(DecisionSelected(8,7)==0);DecisionRecord(1,1234,7);CHECK(DecisionSelected(8,7)==1);CHECK(DecisionSelected(9,7)==-1);DecisionSetWorld(8);CHECK(DecisionSelected(8,7)==-1);CHECK(DecisionSelected(8,8)==-1);
printf("DECISION_ACTUAL_NORMAL_FILTER_AND_EXECUTION_LEDGER_OK cases=%u fixture_only=1\n",cases);return 0;}

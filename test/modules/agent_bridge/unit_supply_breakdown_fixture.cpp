#include "../../../src/plugin/adapter/native_adapter.cpp"
int main(){
#ifdef UNIT_SUPPLY_BREAKDOWN_AVAILABLE
 unsigned cases=0;
 for(long long n: {0ll,1ll,100000ll,1000000000000ll}){if(!UnitSupplyAmountValid(n))return 2;++cases;}
 for(long long n: {-1ll,1000000000001ll}){if(UnitSupplyAmountValid(n))return 3;++cases;}
 struct A{int n,c;bool ok;};A a[]={{0,0,true},{2,8,true},{256,4096,true},{-1,8,false},{257,4096,false},{2,1,false},{1,4097,false}};
 for(auto x:a){if(UnitSupplyArrayValid(x.n,x.c)!=x.ok)return 4;++cases;}
 long long sum=0;if(!UnitSupplyAdd(sum,11600)||!UnitSupplyAdd(sum,52680)||sum!=64280)return 5;++cases;
 sum=1000000000000ll;if(UnitSupplyAdd(sum,1)||sum!=1000000000000ll)return 6;++cases;
 sum=0;if(UnitSupplyAdd(sum,-1)||sum)return 7;++cases;
 printf("OWN_SUPPLY_CONSUMER_INPUT_BOUNDS_OK cases=%u fixture_only=1\n",cases);return 0;
#else
 puts("OWN_SUPPLY_CONSUMER_INPUTS_UNAVAILABLE fixture_only=1");return 1;
#endif
}

#include "../../../src/plugin/adapter/native_adapter.cpp"
int main(){
#ifdef SUPPLY_NODES_AVAILABLE
 unsigned cases=0;
 struct H{int n,c,k,kc;bool ok;};H h[]={{0,0,0,0,true},{85,100,59,64,true},{8192,8192,8192,8192,true},{-1,0,0,0,false},{8193,9000,1,1,false},{4,3,1,1,false},{1,16385,0,0,false},{2,2,-1,0,false},{2,2,3,2,false}};
 for(auto x:h){if(SupplyNodeHeaderValid(x.n,x.c,x.k,x.kc)!=x.ok)return 2;++cases;}
 struct K{unsigned p;int i,n;unsigned prev;bool ok;};K k[]={{6521,45,85,6488,true},{1,0,1,0,true},{100000,8191,8192,99999,true},{0,0,1,0,false},{100001,0,1,0,false},{6521,85,85,0,false},{6521,-1,85,0,false},{6521,45,85,6521,false},{6521,45,85,7000,false}};
 for(auto x:k){if(SupplyNodeKeyValid(x.p,x.i,x.n,x.prev)!=x.ok)return 3;++cases;}
 printf("SUPPLY_INDEXED_NODE_BOUNDS_OK cases=%u fixture_only=1\n",cases);return 0;
#else
 puts("SUPPLY_INDEXED_NODES_UNAVAILABLE fixture_only=1");return 1;
#endif
}

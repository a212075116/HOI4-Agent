#include "../../../src/plugin/adapter/native_adapter.cpp"
int main(){
#ifdef OCCUPIED_MOVE_AVAILABLE
 MilitaryView v;v.own.country=1;unsigned cases=0;
 for(unsigned kind=0;kind<6;++kind)for(unsigned owner: {0u,1u,25u})for(unsigned controller: {0u,1u,25u}){
 NeighborEdge e;e.kind=kind;e.owner=owner;e.controller=controller;
 bool expected=kind<4&&owner&&controller==1;
 if(OrdinaryFriendlyTarget(v,e)!=expected)return 2;++cases;
 }
 printf("OCCUPIED_CONTROLLED_LAND_POLICY_OK cases=%u fixture_only=1\n",cases);return 0;
#else
 puts("OCCUPIED_CONTROLLED_LAND_UNAVAILABLE fixture_only=1");return 1;
#endif
}

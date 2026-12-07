#include "../../../src/plugin/adapter/native_adapter.cpp"
int main(){
#ifdef EDGE_POLICY_AVAILABLE
 unsigned cases=0;
 for(unsigned kind=0;kind<256;++kind){NeighborEdge e;e.kind=kind;e.owner=25;e.controller=25;if(OrdinaryEdgeSupported(e)!=(kind<4))return 2;++cases;}
 for(unsigned owner=0;owner<2;++owner)for(unsigned controller=0;controller<2;++controller){NeighborEdge e;e.kind=2;e.owner=owner;e.controller=controller;if(OrdinaryEdgeSupported(e)!=(owner&&controller))return 3;++cases;}
 puts("ORDINARY_LAND_EDGE_POLICY_OK cases=260 fixture_only=1 native_path_check_not_mocked_as_live=1");return 0;
#else
 puts("ORDINARY_NONZERO_EDGE_UNAVAILABLE fixture_only=1");return 1;
#endif
}

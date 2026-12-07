#include "../../../src/plugin/adapter/native_adapter.cpp"
static int checks,failed;
static void Check(bool ok){++checks;if(!ok)++failed;}
int main(){
#ifdef READINESS_SOURCE_AVAILABLE
 MilitaryView view;view.own.country=38;MilitaryUnit unit;unit.id=0x6a400000033;unit.province=9843;view.units.push_back(unit);
 uint64_t absent=MilitaryHash(view);view.units[0].readiness=true;view.units[0].strength=100000;view.units[0].organization=100000;uint64_t full=MilitaryHash(view);Check(full!=absent);
 view.units[0].organization=50000;uint64_t loworg=MilitaryHash(view);Check(loworg!=full);
 view.units[0].strength=50000;Check(MilitaryHash(view)!=loworg);
 view.units[0].readiness=false;view.units[0].strength=123;view.units[0].organization=456;Check(MilitaryHash(view)==absent);
 view.warAvailable=true;uint64_t peace=MilitaryHash(view);Check(peace!=absent);view.atWar=1;Check(MilitaryHash(view)!=peace);
 view.capitulationAvailable=true;view.capitulated=0;uint64_t notCapitulated=MilitaryHash(view);view.capitulated=1;Check(MilitaryHash(view)!=notCapitulated);view.capitulationAvailable=false;uint64_t hidden=MilitaryHash(view);view.capitulated=0;Check(MilitaryHash(view)==hidden);
 Check(!ReadinessBindings());long long strength=-1,organization=-1;Check(!ReadinessRead(0,strength,organization)&&strength==-1&&organization==-1);
 printf("readiness-versioning checks=%d failed=%d synthetic_only=1\n",checks,failed);return failed?1:0;
#else
 puts("readiness available=0 READINESS_SOURCE_MISSING synthetic_only=1");return 1;
#endif
}

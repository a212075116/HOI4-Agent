#include "../../../src/plugin/adapter/native_adapter.cpp"
int main(){
#ifdef LAW_EFFECTS_SOURCE_AVAILABLE
 unsigned checks=0,failed=0;
 #define CHECK(x) do{++checks;if(!(x)){++failed;printf("FAIL line=%d\n",__LINE__);}}while(0)
 CHECK(LawDecimal(0)=="0.00000");CHECK(LawDecimal(1)=="0.00001");CHECK(LawDecimal(100000)=="1.00000");CHECK(LawDecimal(-5000)=="-0.05000");CHECK(LawDecimal(2000000)=="20.00000");CHECK(LawDecimal(-999999999)=="-9999.99999");
 CHECK(!strcmp(LawEffectUnit("conscription"),"fraction_of_population"));CHECK(!strcmp(LawEffectUnit("min_export"),"fraction_of_resources"));CHECK(!strcmp(LawEffectUnit("civilian_intel_to_others"),"percentage_points"));CHECK(!strcmp(LawEffectUnit("research_speed_factor"),"additive_factor"));CHECK(!strcmp(LawEffectUnit("unknown"),"native_fixed_value_semantics_unresolved"));
 CHECK(!LawEffectsBindings());std::vector<LawEffect> values;CHECK(!LawEffectsRead(0,values));
 BYTE base[128]={};g_base=base;g_lawTokenTable=32;g_lawTokenRows[12]=0;unsigned token=12;memcpy(base+32,&token,4);char name[]="research_speed_factor";uintptr_t ptr=(uintptr_t)name;memcpy(base+40,&ptr,8);unsigned n=sizeof(name);memcpy(base+48,&n,4);memcpy(base+52,&n,4);std::string key;
 CHECK(LawToken(12,key)&&key=="research_speed_factor");CHECK(!LawToken(99,key));g_lawTokenRows[13]=0;CHECK(!LawToken(13,key));
 unsigned bad=1;memcpy(base+52,&bad,4);CHECK(!LawToken(12,key));memcpy(base+52,&n,4);name[2]='\n';CHECK(!LawToken(12,key));name[2]=0;CHECK(!LawToken(12,key));
 printf("law-effects checks=%u failed=%u unresolved_not_guessed=1 exact_decimal=1 synthetic_only=1\n",checks,failed);return failed?2:0;
#else
 puts("law-effects available=0 LAW_EFFECTS_SOURCE_MISSING synthetic_only=1");return 1;
#endif
}

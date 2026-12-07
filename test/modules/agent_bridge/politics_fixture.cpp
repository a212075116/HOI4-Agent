#include "../../../src/plugin/adapter/native_adapter.cpp"
int main(){
#ifdef POLITICS_SOURCE_AVAILABLE
 unsigned checks=0,failed=0;
 #define CHECK(x) do{++checks;if(!(x)){++failed;printf("FAIL line=%d\n",__LINE__);}}while(0)
 long long required=0,charge=0;
 CHECK(PoliticsPrices(15000000,-100000,required,charge)&&required==15000000&&charge==14900000);
 CHECK(PoliticsPrices(15000000,2000000,required,charge)&&required==17000000&&charge==17000000);
 CHECK(PoliticsPrices(0,-100000,required,charge)&&required==0&&charge==0);
 CHECK(!PoliticsPrices(-1,0,required,charge));CHECK(!PoliticsPrices(1000000000001ll,0,required,charge));
 CHECK(!PoliticsPrices(1,-1000000000001ll,required,charge));CHECK(!PoliticsPrices(1000000000000ll,1,required,charge));
 CHECK(!PoliticsBindings());unsigned long long hash=123;CHECK(!NativeAdapter_PoliticsSignature(&hash));CHECK(!NativeAdapter_PoliticsSelect(0));CHECK(NativeAdapter_PoliticsSelected(0)==-1);
 BYTE base[64]={},item[0xb00]={},old[0xb00]={},group[256]={};g_base=base;g_politics.idea=16;g_politics.group=32;
 uintptr_t itemVt=(uintptr_t)(base+16),groupVt=(uintptr_t)(base+32),groupPtr=(uintptr_t)group;
 memcpy(item,&itemVt,8);memcpy(old,&itemVt,8);memcpy(group,&groupVt,8);memcpy(item+0xaa0,&groupPtr,8);memcpy(old+0xaa0,&groupPtr,8);item[0x38]=1;
 NativeString name={};strcpy_s(name.u.buf,"law_test");name.size=8;name.cap=15;memcpy(item+0x18,&name,32);
 NativeString type={};strcpy_s(type.u.buf,"trade_laws");type.size=10;type.cap=15;memcpy(group+0x38,&type,32);unsigned n=1;memcpy(group+0x5c,&n,4);
 uintptr_t items[1]={(uintptr_t)item},entry=(uintptr_t)old,slots[1]={(uintptr_t)&entry};PoliticsView v;v.items=(uintptr_t)items;v.count=1;v.slots=(uintptr_t)slots;v.slotCount=1;v.allowed.push_back((uintptr_t)item);
 uintptr_t found=0,current=0;std::string title,category;
 CHECK(PoliticsLaw(v,0,found,current,title,category)&&title=="law_test"&&category=="trade_laws"&&current==(uintptr_t)old);
 CHECK(!PoliticsLaw(v,1,found,current,title,category));v.allowed.clear();CHECK(!PoliticsLaw(v,0,found,current,title,category));v.allowed.push_back((uintptr_t)item);
 item[0x38]=0;CHECK(!PoliticsLaw(v,0,found,current,title,category));item[0x38]=1;
 type.size=7;strcpy_s(type.u.buf,"country");memcpy(group+0x38,&type,32);CHECK(!PoliticsLaw(v,0,found,current,title,category));
 type.size=10;strcpy_s(type.u.buf,"trade_laws");memcpy(group+0x38,&type,32);n=0;memcpy(group+0x5c,&n,4);CHECK(!PoliticsLaw(v,0,found,current,title,category));n=1;memcpy(group+0x5c,&n,4);
 uintptr_t wrong=0;memcpy(old+0xaa0,&wrong,8);CHECK(!PoliticsLaw(v,0,found,current,title,category));memcpy(old+0xaa0,&groupPtr,8);
 name.cap=1;memcpy(item+0x18,&name,32);CHECK(!PoliticsLaw(v,0,found,current,title,category));
 printf("politics-contract checks=%u failed=%u original_required150_charge149=1 own_catalog_guard=1 synthetic_only=1\n",checks,failed);return failed?2:0;
#else
 puts("politics-contract available=0 POLITICS_SOURCE_MISSING synthetic_only=1");return 1;
#endif
}

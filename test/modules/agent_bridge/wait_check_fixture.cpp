#include <stdint.h>
#include <stdio.h>
#include <string.h>
/* HEADERS */
typedef unsigned DWORD;
static unsigned char ownerBytes[0x400],units[2][0x500];static uintptr_t pointers[2];
static int ready=1,researchReady=1,focusReady=1,eventCount=0;static uint64_t active[2]={1,1};static unsigned focusCountry=1;static uintptr_t focusCurrent=1;static unsigned combats[2];static long long orgs[2];static unsigned armyCount=2;
static bool g_hourObserverReady=true;
struct ResearchView{unsigned country,count;uintptr_t owner;};struct FocusView{ResearchView own;uintptr_t current;};
bool TimeAlarmBindings(){return ready!=0;}bool ResearchCurrent(ResearchView& v){v={1,2,(uintptr_t)ownerBytes};return researchReady!=0;}
bool ResearchSlot(const ResearchView&,unsigned i,uintptr_t& slot,uintptr_t& a){slot=i+1;a=active[i];return true;}
bool FocusCurrent(FocusView& v){v.own.country=focusCountry;v.current=focusCurrent;return focusReady!=0;}int EventsPending(){return eventCount;}
bool ReadinessBindings(){return true;}bool CombatMembershipBindings(){return true;}bool WaitWatchSupported(bool org,bool combat,const NativeWaitWatch& w){return (!w.combat||combat)&&(w.organization==AW_NO_ORG||org);}bool ResearchType(DWORD& d,const char*){d=1;return true;}bool ResearchObject(uintptr_t,DWORD){return true;}
bool Read(const void* p,void* out,size_t n){if(!p)return false;memcpy(out,p,n);return true;}bool Ptr(const void* p,uintptr_t& v){return Read(p,&v,8);}
bool CombatMembershipRead(uintptr_t p,unsigned& c){c=combats[p==(uintptr_t)units[0]?0:1];return true;}
bool ReadinessRead(uintptr_t p,long long& strength,long long& org){strength=100000;org=orgs[p==(uintptr_t)units[0]?0:1];return true;}
/* ACTUAL_CHECK */
void setup(){memset(ownerBytes,0,sizeof(ownerBytes));memset(units,0,sizeof(units));ready=researchReady=focusReady=1;eventCount=0;active[0]=active[1]=1;focusCountry=1;focusCurrent=1;g_hourObserverReady=true;armyCount=2;memcpy(ownerBytes+0x29c,&armyCount,4);uintptr_t p=(uintptr_t)pointers;memcpy(ownerBytes+0x290,&p,8);
 for(unsigned i=0;i<2;++i){pointers[i]=(uintptr_t)units[i];uint64_t id=i+1;unsigned one=1;memcpy(units[i]+0x18,&id,8);memcpy(units[i]+0x1d8,&one,4);memcpy(units[i]+0x1e0,&one,4);combats[i]=0;orgs[i]=100000;}}
#define CHECK(x) do{if(!(x)){printf("FAIL line=%d\n",__LINE__);return 1;}++cases;}while(0)
int main(){int cases=0;unsigned long long unit=0;NativeWaitWatch w={1,30000,1};setup();CHECK(WaitCheck(7,&w,0,&unit)==0);
 active[0]=0;CHECK(WaitCheck(7,&w,0,&unit)==1);CHECK(WaitCheck(0,&w,0,&unit)==0);active[0]=1;focusCurrent=0;CHECK(WaitCheck(7,&w,0,&unit)==2);eventCount=1;CHECK(WaitCheck(7,&w,0,&unit)==6);active[0]=0;CHECK(WaitCheck(7,&w,0,&unit)==7);
 setup();eventCount=-1;CHECK(WaitCheck(7,&w,0,&unit)==-1);CHECK(WaitCheck(3,&w,0,&unit)==0);
 setup();focusCountry=2;CHECK(WaitCheck(7,&w,0,&unit)==-1);
 setup();combats[1]=1;orgs[1]=100;CHECK(WaitCheck(7,&w,1,&unit)==0);combats[0]=1;CHECK(WaitCheck(7,&w,1,&unit)==8&&unit==1);
 setup();orgs[0]=30000;CHECK(WaitCheck(7,&w,1,&unit)==0);orgs[0]=29999;CHECK(WaitCheck(7,&w,1,&unit)==16&&unit==1);combats[0]=1;CHECK(WaitCheck(7,&w,1,&unit)==24);
 setup();w.unit=3;CHECK(WaitCheck(7,&w,1,&unit)==AW_REASON_UNIT_UNAVAILABLE&&unit==3);active[0]=0;CHECK(WaitCheck(7,&w,1,&unit)==(AW_REASON_UNIT_UNAVAILABLE|1)&&unit==3);
 setup();w.unit=1;unsigned other=2;memcpy(units[0]+0x1e0,&other,4);CHECK(WaitCheck(7,&w,1,&unit)==AW_REASON_UNIT_UNAVAILABLE&&unit==1);
 setup();NativeWaitWatch two[2]={{1,AW_NO_ORG,1},{3,AW_NO_ORG,0}};combats[0]=1;CHECK(WaitCheck(7,two,2,&unit)==AW_REASON_UNIT_UNAVAILABLE&&unit==3);
 setup();pointers[1]=pointers[0];CHECK(WaitCheck(7,&w,1,&unit)==-1);
 setup();w.organization=AW_NO_ORG;w.combat=0;orgs[0]=0;combats[0]=1;CHECK(WaitCheck(7,&w,1,&unit)==0);
 setup();g_hourObserverReady=false;CHECK(WaitCheck(7,&w,0,&unit)==-1);g_hourObserverReady=true;ready=0;CHECK(WaitCheck(7,&w,0,&unit)==-1);
 setup();CHECK(WaitCheck(8,&w,0,&unit)==-1);CHECK(WaitCheck(7,&w,129,&unit)==-1);
 printf("WAIT_CHECK_ACTUAL_RESEARCH_FOCUS_EVENT_WHITELIST_OK cases=%d fixture_only=1\n",cases);return 0;}

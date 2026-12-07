#include <stdint.h>
#include <stdio.h>
#include <string.h>
/* HEADERS */
typedef unsigned DWORD;typedef long LONG;typedef unsigned long long ULONGLONG;
static AaRequest g_pendingAction;static AaWaitHeader g_waitHeader;static NativeWaitWatch g_waitWatches[128];
static unsigned g_waitReason,g_waitChecks,g_eventStop;static unsigned long long g_waitUnit;static int g_waitLastRaw,g_eventStopRaw,g_actionBefore;static ULONGLONG g_eventStableSince;static uint64_t g_worldEpoch;static int g_worldBound;
static volatile LONG g_waitHourFault;static DWORD g_hourFrameThread=9;static unsigned thread;static int raw,checkResult,context,pauseCalls,armCalls,replies;static ULONGLONG now;
LONG InterlockedExchange(volatile LONG* p,LONG v){LONG old=*p;*p=v;return old;}
unsigned GetCurrentThreadId(){return thread;}ULONGLONG GetTickCount64(){return now;}int GameDate_GetRaw(){return raw;}void* GameDate_GameState(){return (void*)0x1234;}
int ActionContext(){return context;}
int NativeAdapter_TimePause(unsigned){++pauseCalls;return 1;}int NativeAdapter_TimeArmHours(unsigned){++armCalls;return 1;}
int NativeAdapter_WaitCheck(unsigned,const NativeWaitWatch*,unsigned,unsigned long long*){return checkResult;}
void ActionReply(const AaRequest*,unsigned,unsigned,int){++replies;}
/* ACTUAL_CALLBACKS */
void setup(){memset(&g_pendingAction,0,sizeof(g_pendingAction));memset(&g_waitHeader,0,sizeof(g_waitHeader));g_pendingAction.id=1;g_pendingAction.operation=AA_ADVANCE;g_pendingAction.world=2;g_pendingAction.deadline=1000;g_waitHeader.request=1;g_waitHeader.world=2;g_waitHeader.flags=7;g_waitLastRaw=100;g_waitReason=g_waitChecks=g_eventStop=0;g_waitHourFault=0;g_worldEpoch=2;g_worldBound=context=1;thread=9;raw=101;now=10;checkResult=pauseCalls=armCalls=replies=0;}
#define CHECK(x) do{if(!(x)){printf("FAIL line=%d\n",__LINE__);return 1;}++cases;}while(0)
int main(){int cases=0;void* state=GameDate_GameState();
 setup();ActionOnHour(9,state);CHECK(g_waitChecks==1&&pauseCalls==0&&armCalls==0);
 setup();checkResult=1;ActionOnHour(9,state);CHECK(g_eventStop==3&&g_waitReason==1&&pauseCalls==1&&armCalls==1);ActionOnHour(9,state);CHECK(g_waitChecks==1);
 setup();checkResult=-1;ActionOnHour(9,state);CHECK(g_eventStop==2&&pauseCalls==1);
 setup();now=1000;ActionOnHour(9,state);CHECK(g_eventStop==2&&pauseCalls==1);
 setup();thread=8;ActionOnHour(9,state);CHECK(g_waitHourFault==1&&pauseCalls==0);
 setup();ActionOnHour(9,(void*)0x9999);CHECK(g_waitHourFault==1&&pauseCalls==0);
 setup();context=0;ActionOnHour(9,state);CHECK(g_waitHourFault==1&&pauseCalls==0);
 setup();g_pendingAction.world=3;ActionOnHour(9,state);CHECK(g_waitHourFault==1&&pauseCalls==0);
 setup();g_pendingAction.id=0;ActionOnHour(9,state);CHECK(g_waitChecks==0&&pauseCalls==0);
 setup();g_pendingAction.id=2;ActionOnHour(9,state);CHECK(g_waitChecks==0&&pauseCalls==0);
 setup();raw=102;ActionOnHour(9,state);CHECK(g_eventStop==2&&pauseCalls==1);
 setup();ActionInvalidate();CHECK(g_pendingAction.id==0&&armCalls==1&&replies==1);ActionOnHour(9,state);CHECK(g_waitChecks==0);
 AaWaitHeader h={AW_MAGIC,1,0,7,1,2};NativeWaitWatch w[128]={};CHECK(AwValid(&h,w,32,1,2));
 h.count=1;w[0]={0x100000033ull,30000,1};CHECK(AwValid(&h,w,48,1,2));CHECK(!AwValid(&h,w,47,1,2));CHECK(!AwValid(&h,w,49,1,2));CHECK(!AwValid(&h,w,48,3,2));CHECK(!AwValid(&h,w,48,1,3));
 h.count=129;CHECK(!AwValid(&h,w,2096,1,2));h.count=1;w[0].organization=100001;CHECK(!AwValid(&h,w,48,1,2));w[0].organization=AW_NO_ORG;CHECK(AwValid(&h,w,48,1,2));w[0].combat=2;CHECK(!AwValid(&h,w,48,1,2));w[0].combat=0;w[0].unit=0;CHECK(!AwValid(&h,w,48,1,2));w[0].unit=1;w[1]=w[0];h.count=2;CHECK(!AwValid(&h,w,64,1,2));h.count=0;h.flags=8;CHECK(!AwValid(&h,w,32,1,2));h.flags=0;h.version=2;CHECK(!AwValid(&h,w,32,1,2));
 printf("GUARDED_WAIT_ACTUAL_CALLBACK_PROTOCOL_OK cases=%d fixture_only=1\n",cases);return 0;}

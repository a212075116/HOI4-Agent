#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <vector>
typedef unsigned char BYTE;typedef unsigned DWORD;
static BYTE memory[0x1d1000],disk[64];static BYTE* g_base=memory;static BYTE g_hourObserverJump[5];static bool g_hourObserverReady;static DWORD nbytes=64;
DWORD NativeFunctionBytes(DWORD,unsigned){return nbytes;}
const BYTE* FileAt(DWORD fn,DWORD count){return fn==0x1cf000 && count<=64?disk:nullptr;}
bool Execute(DWORD fn){return fn==0x1cf000;}
bool Read(const void* at,void* out,size_t n){uintptr_t p=(uintptr_t)at,b=(uintptr_t)memory;if(p<b || p+n>b+sizeof(memory))return false;memcpy(out,at,n);return true;}
/* ACTUAL_CODE */
void setup(){memset(memory,0,sizeof(memory));for(unsigned i=0;i<64;++i)disk[i]=(BYTE)(i+1);memcpy(memory+0x1cf000,disk,64);g_hourObserverReady=false;nbytes=64;}
void patch(){BYTE* p=memory+0x1cf000;p[0]=0xe9;int delta=0x800-5;memcpy(p+1,&delta,4);BYTE* relay=p+0x800;const BYTE head[]={0xff,0x25,0,0,0,0};memcpy(relay,head,6);uintptr_t target=0x12345678;memcpy(relay+6,&target,8);}
#define CHECK(x) do{if(!(x)){printf("FAIL line=%d\n",__LINE__);return 1;}++cases;}while(0)
int main(){int cases=0;void* detour=(void*)0x12345678;
 setup();CHECK(TimeCode(0x1cf000));CHECK(!HourObserverReady(detour));
 setup();patch();CHECK(!TimeCode(0x1cf000));CHECK(HourObserverReady(detour));CHECK(TimeCode(0x1cf000));
 memory[0x1cf001]^=1;CHECK(!TimeCode(0x1cf000));
 setup();patch();memory[0x1cf005]^=1;CHECK(!HourObserverReady(detour));
 setup();patch();CHECK(!HourObserverReady((void*)0x9988));
 setup();patch();memory[0x1cf800]=0x90;CHECK(!HourObserverReady(detour));
 setup();patch();CHECK(!HourObserverReady(nullptr));
 setup();patch();nbytes=4;CHECK(!HourObserverReady(detour));
 setup();patch();CHECK(HourObserverReady(detour));memory[0x1cf03f]^=1;CHECK(!TimeCode(0x1cf000));
 printf("HOUR_OBSERVER_ACTUAL_ATTESTATION_OK cases=%d fixture_only=1\n",cases);return 0;}

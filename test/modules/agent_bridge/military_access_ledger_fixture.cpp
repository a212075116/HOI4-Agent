#include <windows.h>
#include <stdint.h>
#include <stdio.h>
struct NativeDiplomaticEvent {unsigned kind,from,to,result,send;};
/* ACTUAL_LEDGER */
int main(){
 MilitaryAccessSetWorld(7);g_militaryRequest.world=7;g_militaryRequest.country=1;g_militaryRequest.target=4;g_militaryRequest.stage=1;
 NativeDiplomaticEvent e={0x2934,1,4,0,1};MilitaryAccessEventRecord(e,7,100);if(MilitaryRequestSnapshot().stage!=2)return 1;
 e.result=2;MilitaryAccessEventRecord(e,8,101);if(MilitaryRequestSnapshot().stage!=2)return 2;
 e.to=5;MilitaryAccessEventRecord(e,7,101);if(MilitaryRequestSnapshot().events!=1)return 3;
 e.to=4;e.result=1;MilitaryAccessEventRecord(e,7,102);if(MilitaryRequestSnapshot().stage!=3)return 4;
 e.result=0;MilitaryAccessEventRecord(e,7,103);if(MilitaryRequestSnapshot().stage!=3)return 5;
 e.result=2;MilitaryAccessEventRecord(e,7,104);if(MilitaryRequestSnapshot().stage!=5)return 6;
 MilitaryAccessSetWorld(8);if(MilitaryRequestSnapshot().target||MilitaryWorld()!=8)return 7;
 g_militaryRequest.world=8;g_militaryRequest.country=1;g_militaryRequest.target=4;g_militaryRequest.stage=1;
 MilitaryAccessEventRecord(e,8,105);if(MilitaryRequestSnapshot().stage!=4)return 8;
 e.result=0;MilitaryAccessEventRecord(e,8,106);if(MilitaryRequestSnapshot().stage!=4)return 9;
 puts("MILITARY_ACCESS_ACTUAL_LEDGER_OK cases=9 fixture_only=1");return 0;
}

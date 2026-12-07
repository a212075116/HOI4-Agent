#define WIN32_LEAN_AND_MEAN
#define _WIN32_WINNT 0x0a00
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifdef STORAGE_SOURCE_AVAILABLE
#include "../../../src/plugin/agent_bridge/action_protocol.h"
static char g_actionUser[4096];static unsigned calls,mode;
static int Fresh(const char* path,const char* text){DWORD used=0;HANDLE f=CreateFileA(path,GENERIC_WRITE,FILE_SHARE_READ,NULL,CREATE_NEW,FILE_ATTRIBUTE_NORMAL,NULL);int ok;if(f==INVALID_HANDLE_VALUE)return 0;ok=WriteFile(f,text,(DWORD)strlen(text),&used,NULL)&&used==strlen(text);CloseHandle(f);return ok;}
static int Equals(const char* path,const char* text){char bytes[128];DWORD used=0;HANDLE f=CreateFileA(path,GENERIC_READ,FILE_SHARE_READ,NULL,OPEN_EXISTING,FILE_ATTRIBUTE_NORMAL,NULL);int ok;if(f==INVALID_HANDLE_VALUE)return 0;ok=ReadFile(f,bytes,sizeof(bytes),&used,NULL)&&used==strlen(text)&&!memcmp(bytes,text,used);CloseHandle(f);return ok;}
static int NativeAdapter_CampaignSave(unsigned slot){char name[16],path[4352];++calls;if(mode==3)RaiseException(0xe000002a,0,0,NULL);AaCampaignName(slot,1,name,sizeof(name));sprintf_s(path,sizeof(path),"%s\\save games\\%s",g_actionUser,name);if(!Fresh(path,mode==1?"partial-native-save":"native-save-fixture"))return 0;if(mode==1)return 0;if(mode==2){AaCampaignName(slot,0,name,sizeof(name));sprintf_s(path,sizeof(path),"%s\\save games\\%s",g_actionUser,name);if(!Fresh(path,"racing-final-pristine"))return 0;}return 1;}
static int fakeMany;static unsigned fakeScanned;
static HANDLE FixtureFindFirst(const char* path,WIN32_FIND_DATAA* data){if(!fakeMany)return FindFirstFileA(path,data);memset(data,0,sizeof(*data));strcpy_s(data->cFileName,sizeof(data->cFileName),"not_a_bridge_slot");fakeScanned=1;return (HANDLE)(uintptr_t)1;}
static BOOL FixtureFindNext(HANDLE h,WIN32_FIND_DATAA* data){if(!fakeMany)return FindNextFileA(h,data);++fakeScanned;return TRUE;}
static BOOL FixtureFindClose(HANDLE h){return fakeMany?TRUE:FindClose(h);}
#define FindFirstFileA FixtureFindFirst
#define FindNextFileA FixtureFindNext
#define FindClose FixtureFindClose
#include "../../../src/plugin/agent_bridge/campaign_storage.inc"
#endif
int main(void){
#ifdef STORAGE_SOURCE_AVAILABLE
 char base[4096],user[4096],path[4352],name[16],other[4352];unsigned checks=0,failed=0,kind=0,i,seen=0;DWORD handles=0,after=0;int reparse=0;
 #define CHECK(x) do{++checks;if(!(x)){++failed;printf("FAIL line=%d\n",__LINE__);}}while(0)
 CHECK(AaCampaignName(1,0,name,sizeof(name))&&!strcmp(name,"Bridge_1.hoi4"));CHECK(AaCampaignName(8,0,name,sizeof(name))&&!strcmp(name,"Bridge_8.hoi4"));CHECK(AaCampaignName(9,0,name,sizeof(name))&&!strcmp(name,"AB00000009.hoi4"));CHECK(AaCampaignName(AA_CAMPAIGN_MAX_SLOT,0,name,sizeof(name))&&strlen(name)==15);CHECK(!AaCampaignName(0,0,name,sizeof(name)));CHECK(!AaCampaignName(AA_CAMPAIGN_MAX_SLOT+1,0,name,sizeof(name)));CHECK(!AaCampaignName(9,0,name,15));CHECK(!AaCampaignName(9,3,name,sizeof(name)));
 CHECK(AaCampaignParse("AB99999999.hoi4",&kind)==AA_CAMPAIGN_MAX_SLOT&&kind==0);CHECK(AaCampaignParse("AT00000009.hoi4",&kind)==9&&kind==1);CHECK(AaCampaignParse("AL00000009.lock",&kind)==9&&kind==2);CHECK(!AaCampaignParse("AB00000001.hoi4",&kind));CHECK(!AaCampaignParse("../AB00000009.hoi4",&kind));CHECK(!AaCampaignParse("AB0000000x.hoi4",&kind));CHECK(!AaCampaignParse("AB00000000.hoi4",&kind));
 GetCurrentDirectoryA(sizeof(base),base);sprintf_s(user,sizeof(user),"%s\\user_%lu",base,GetCurrentProcessId());CHECK(CreateDirectoryA(user,NULL));strcpy_s(g_actionUser,sizeof(g_actionUser),user);CHECK(CampaignCatalog("catalog-empty.json"));sprintf_s(path,sizeof(path),"%s\\save games",user);CHECK(GetFileAttributesA(path)==INVALID_FILE_ATTRIBUTES);
 CHECK(CampaignSaveFile(9)==AA_OK&&calls==1);CampaignPath(9,0,path,sizeof(path));CHECK(Equals(path,"native-save-fixture"));CampaignPath(9,1,path,sizeof(path));CHECK(GetFileAttributesA(path)==INVALID_FILE_ATTRIBUTES);CampaignPath(9,2,path,sizeof(path));CHECK(GetFileAttributesA(path)==INVALID_FILE_ATTRIBUTES);
 for(i=1;i<=8;++i){CampaignPath(i,0,path,sizeof(path));CHECK(Fresh(path,"legacy-pristine"));}
 CHECK(CampaignCatalog("catalog-nine.json"));CHECK(CampaignSaveFile(9)==AA_EXISTS&&calls==1);
 CampaignPath(10,1,path,sizeof(path));CHECK(Fresh(path,"orphan-pristine"));CHECK(CampaignSaveFile(10)==AA_EXISTS&&calls==1);CHECK(Equals(path,"orphan-pristine"));
 CampaignPath(11,2,path,sizeof(path));CHECK(Fresh(path,"reservation-pristine"));CHECK(CampaignSaveFile(11)!=AA_OK&&calls==1);CHECK(Equals(path,"reservation-pristine"));
 CampaignPath(12,0,path,sizeof(path));CHECK(CreateDirectoryA(path,NULL));CHECK(CampaignSaveFile(12)==AA_EXISTS&&calls==1);
 mode=1;CHECK(CampaignSaveFile(13)==AA_NATIVE&&calls==2);CampaignPath(13,0,path,sizeof(path));CHECK(GetFileAttributesA(path)==INVALID_FILE_ATTRIBUTES);CampaignPath(13,1,path,sizeof(path));CHECK(Equals(path,"partial-native-save"));
 mode=2;CHECK(CampaignSaveFile(14)==AA_EXISTS&&calls==3);CampaignPath(14,0,path,sizeof(path));CHECK(Equals(path,"racing-final-pristine"));CampaignPath(14,1,path,sizeof(path));CHECK(Equals(path,"native-save-fixture"));CampaignPath(14,2,path,sizeof(path));CHECK(GetFileAttributesA(path)==INVALID_FILE_ATTRIBUTES);
 mode=3;GetProcessHandleCount(GetCurrentProcess(),&handles);__try {CampaignSaveFile(15);}__except(EXCEPTION_EXECUTE_HANDLER){seen=1;}GetProcessHandleCount(GetCurrentProcess(),&after);CHECK(seen&&after==handles);CampaignPath(15,2,path,sizeof(path));CHECK(GetFileAttributesA(path)==INVALID_FILE_ATTRIBUTES);
 mode=0;CHECK(CampaignSaveFile(AA_CAMPAIGN_MAX_SLOT)==AA_OK);CampaignPath(AA_CAMPAIGN_MAX_SLOT,0,path,sizeof(path));CHECK(Equals(path,"native-save-fixture"));
 for(i=100;i<400;++i){CampaignPath(i,0,path,sizeof(path));if(!Fresh(path,"preview-fixture")){failed++;break;}}
 CHECK(CampaignCatalog("catalog-preview.json"));fakeMany=1;GetProcessHandleCount(GetCurrentProcess(),&handles);CHECK(!CampaignCatalog("catalog-overflow.json")&&fakeScanned==65537);GetProcessHandleCount(GetCurrentProcess(),&after);CHECK(handles==after);CHECK(GetFileAttributesA("catalog-overflow.json")==INVALID_FILE_ATTRIBUTES);fakeMany=0;for(i=1;i<=8;++i){CampaignPath(i,0,path,sizeof(path));CHECK(Equals(path,"legacy-pristine"));}
 sprintf_s(other,sizeof(other),"%s\\sentinel_%lu",base,GetCurrentProcessId());CHECK(CreateDirectoryA(other,NULL));sprintf_s(path,sizeof(path),"%s\\marker.txt",other);CHECK(Fresh(path,"sentinel-pristine"));sprintf_s(g_actionUser,sizeof(g_actionUser),"%s\\linked_%lu",base,GetCurrentProcessId());CHECK(CreateDirectoryA(g_actionUser,NULL));sprintf_s(name,sizeof(name),"%s","unused");sprintf_s(path,sizeof(path),"%s\\save games",g_actionUser);
 if(CreateSymbolicLinkA(path,other,SYMBOLIC_LINK_FLAG_DIRECTORY|2)){unsigned before=calls;reparse=1;CHECK(CampaignSaveFile(9)==AA_CONTEXT&&calls==before);}else printf("reparse_case_skipped error=%lu\n",GetLastError());sprintf_s(path,sizeof(path),"%s\\marker.txt",other);CHECK(Equals(path,"sentinel-pristine"));
 printf("campaign-storage checks=%u failed=%u atomic_race_preserved=1 partial_not_published=1 exception_handles_closed=1 reparse_checked=%d synthetic_game_save_only=1\n",checks,failed,reparse);return failed?2:0;
#else
 puts("campaign-storage available=0 STORAGE_SOURCE_MISSING synthetic_only=1");return 1;
#endif
}

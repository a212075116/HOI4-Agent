"""Actual public-map read/projection and bounds with mocked original getters; not live ABI."""
import argparse,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
p=argparse.ArgumentParser();p.add_argument('--source-root',type=Path,default=ROOT);p.add_argument('--output',type=Path,required=True);a=p.parse_args();out=a.output.resolve();out.mkdir(parents=True,exist_ok=False)
file=a.source_root/'src/plugin/adapter/public_province.inc';s=file.read_text(encoding='ascii')if file.exists()else ''
def body(name):
 start=s.index(name);opening=s.index('{',start);depth=1;end=opening+1
 while depth:depth+=(s[end]=='{')-(s[end]=='}');end+=1
 return s[start:end]
if 'bool PublicProvinceRead('not in s:text='#include <stdio.h>\nint main(){puts("PUBLIC_PROVINCE_UNAVAILABLE fixture_only=1");return 1;}\n'
else:
 begin=s[:s.index('bool PublicProvinceFactsBindings()')];actual='\n'.join(body(n)for n in ['bool PublicProvinceValuesValid(','bool PublicProvinceRaw(','bool PublicProvinceRead(','void PublicProvinceJson(','void PublicProvinceSignature('])
 actual=actual.replace('g_base+stateNameRva','(BYTE*)&StateName').replace('g_base+provinceNameRva','(BYTE*)&ProvinceName')
 text=r"""#include <cstdio>
#include <cstring>
#include <string>
#include <cstdint>
#include <cstdlib>
#define __fastcall
using BYTE=unsigned char;using DWORD=unsigned;static std::string g_sha="old";static bool AgentVersionNew(const char* s){return !std::strcmp(s,"new");}
struct NativeString{char data[16];uint64_t size=0,cap=15;};struct MilitaryView{};static BYTE* g_base;
static BYTE province[0x200],state[0x200];static NativeString stateName;static bool bound=true,readable=true,typed=true,consume=true;static unsigned flag=1,calls=0,consumed=0;
void Set(NativeString& s,const char* text){s={};s.size=strlen(text);s.cap=15;memcpy(s.data,text,s.size);}
bool Read(const void* p,void* b,size_t n){if(!readable)return false;memcpy(b,p,n);return true;}
bool Ptr(const void* p,uintptr_t& out){return Read(p,&out,8);}void* NativeString_Data(NativeString* s){return s->data;}
bool ResearchType(unsigned& t,const char*){t=1;return true;}bool ResearchObject(uintptr_t p,unsigned){return typed&&p==(uintptr_t)state;}
bool NeighborProvince(const MilitaryView&,unsigned id,uintptr_t& out){out=(uintptr_t)province;return id==332;}
bool PublicProvinceFactsBindings(){return bound;}
void* StateName(void*){return &stateName;}
void* ProvinceName(void*,NativeString* s,unsigned char* localized){++calls;Set(*s,flag?"Ribe":"Jutland");*localized=(unsigned char)flag;return s;}
bool NativeTextConsume(NativeString& s,std::string& out){++consumed;if(!consume)return false;out.assign(s.data,(size_t)s.size);return true;}
void ResearchJsonString(FILE* f,const std::string& s){fprintf(f,"\"%s\"",s.c_str());}
/* ACTUAL */
#define CHECK(x) do{if(!(x)){printf("FAIL line=%d\n",__LINE__);return 1;}++cases;}while(0)
static void Reset(){memset(province,0,sizeof(province));memset(state,0,sizeof(state));*(uintptr_t*)(province+0xc0)=(uintptr_t)state;*(unsigned*)(state+0x58)=99;*(unsigned*)(state+0xc8)=25;*(unsigned*)(province+0x188)=25;*(int*)(province+0x38)=3;Set(stateName,"Jutland");bound=readable=typed=consume=true;flag=1;calls=consumed=0;}
int main(){int cases=0;for(int version=0;version<2;++version){g_sha=version?"new":"old";MilitaryView view;PublicProvinceFacts v;Reset();CHECK(PublicProvinceRead(view,332,v));CHECK(v.state==99&&v.owner==25&&v.controller==25&&v.victoryPoints==3&&v.name=="Ribe"&&v.stateName=="Jutland"&&v.nameSource==2);CHECK(calls==1&&consumed==1);
 Reset();flag=0;CHECK(PublicProvinceRead(view,332,v)&&v.nameSource==3);Reset();*(uint64_t*)(province+0x50)=4;CHECK(PublicProvinceRead(view,332,v)&&v.nameSource==1);
 for(int mode=0;mode<11;++mode){Reset();if(mode==0)bound=false;if(mode==1)readable=false;if(mode==2)typed=false;if(mode==3)*(uintptr_t*)(province+0xc0)=0;if(mode==4)*(int*)(province+0x38)=-1;if(mode==5)*(int*)(province+0x38)=1000001;if(mode==6)*(unsigned*)(state+0xc8)=0;if(mode==7)*(unsigned*)(province+0x188)=0;if(mode==8)stateName.size=0;if(mode==9)stateName.cap=0;if(mode==10)*(uint64_t*)(province+0x50)=65537;CHECK(!PublicProvinceRead(view,332,v));CHECK(calls==0&&consumed==0);}
 Reset();consume=false;CHECK(!PublicProvinceRead(view,332,v)&&calls==1&&consumed==1);Reset();flag=2;CHECK(!PublicProvinceRead(view,332,v)&&consumed==1);Reset();CHECK(!PublicProvinceRead(view,333,v));
 CHECK(!PublicProvinceValuesValid(0,25,25,3));CHECK(!PublicProvinceValuesValid(99,32768,25,3));CHECK(!PublicProvinceValuesValid(99,25,32768,3));
 Reset();uint64_t h=1;PublicProvinceSignature(view,332,h);uint64_t old=h;*(int*)(province+0x38)=4;h=1;PublicProvinceSignature(view,332,h);CHECK(old!=h);
 Reset();FILE* f=tmpfile();CHECK(f);PublicProvinceJson(f,view,332);rewind(f);char buffer[2048]={};fread(buffer,1,sizeof(buffer)-1,f);fclose(f);CHECK(strstr(buffer,"\"victory_points\":3")&&strstr(buffer,"\"enemy_units_read\":false")&&strstr(buffer,"\"province_name\":\"Ribe\""));
 }printf("PUBLIC_PROVINCE_ACTUAL_READ_JSON_BOUNDS_OK cases=%d fixture_only=1\n",cases);return 0;}
""".replace('/* ACTUAL */',begin+actual)
(out/'fixture.cpp').write_text(text,encoding='ascii')
def run(cmd):
 v=subprocess.run(cmd,cwd=out,capture_output=True,timeout=180);return dict(command=cmd,exit=v.returncode,stdout=v.stdout.decode('utf-8','replace'),stderr=v.stderr.decode('utf-8','replace'))
vc='C:/Program Files/Microsoft Visual Studio/2022/Community/VC/Auxiliary/Build/vcvars64.bat';b=run('cmd /d /s /c "'+f'"{vc}" >nul && cl /nologo /EHsc /std:c++17 /W4 fixture.cpp /Fe:fixture.exe /Fo:fixture.obj'+'"');v=run([str(out/'fixture.exe')])if b['exit']==0 else b
(out/'result.json').write_text(json.dumps(dict(build=b,result=v),indent=2));print(v['stdout'],end='');print(v['stderr'],end='');raise SystemExit(v['exit'])

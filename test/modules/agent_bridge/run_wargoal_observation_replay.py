"""Replay actual own-activity reader, input guards and JSON with synthetic native getters."""
import argparse,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];p=argparse.ArgumentParser();p.add_argument('--source-root',type=Path,default=ROOT);p.add_argument('--output',type=Path,required=True);a=p.parse_args();a.output.mkdir(parents=True,exist_ok=False);file=a.source_root/'src/plugin/adapter/wargoal_observation_binding.inc';s=file.read_text(encoding='ascii')if file.exists()else ''
def fn(name):
 start=s.index(name+'(');start=s.rfind('\n',0,start)+1;opening=s.index('{',start);end=opening+1;depth=1
 while depth:depth+=(s[end]=='{')-(s[end]=='}');end+=1
 return s[start:end]
if 'bool WargoalOwnRead(' not in s:text='#include <stdio.h>\nint main(){puts("WARGOAL_OBSERVATION_UNAVAILABLE fixture_only=1");return 1;}\n'
else:
 structs=s.split('bool WargoalObservationBindings()',1)[0];actual='\n'.join(fn(n)for n in ['WargoalWorkValid','WargoalInputsValid','WargoalOwnRead','WargoalObservationJson','WargoalObservationSignature']);actual=actual.replace('(g_base+0xad9ed0)','(uintptr_t)&MockProgress').replace('(g_base+0xad80c0)','(uintptr_t)&MockRemaining')
 text=r'''#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>
#include <vector>
#include <set>
#include <array>
#include <climits>
#include <cstdlib>
using BYTE=unsigned char;using DWORD=unsigned;static BYTE* g_base=(BYTE*)0x140000000ull;struct ResearchView{uintptr_t owner=0;unsigned country=1;};
static std::array<BYTE,4096> owner;static std::array<BYTE,512> politics,diplomacy;static std::array<BYTE,144> activity,goal;static std::array<BYTE,96> type;static std::array<BYTE,256> state;
static uintptr_t activities[2],goals[1],states[1];static unsigned stateIds[2],targets[1],calls=0;static int invalid=919791264,remainingOverride=-1;static bool bindings=true;
struct Span{uintptr_t begin;size_t size;};static std::vector<Span> spans;
template<class T>static void Put(BYTE* p,size_t off,T value){memcpy(p+off,&value,sizeof(value));}
template<class T>static T Get(const BYTE* p,size_t off){T v;memcpy(&v,p+off,sizeof(v));return v;}
static bool Read(const void* p,void* out,size_t n){if((uintptr_t)p==(uintptr_t)g_base+0x3086b08&&n==4){memcpy(out,&invalid,4);return true;}for(auto x:spans)if((uintptr_t)p>=x.begin&&(uintptr_t)p-x.begin<=x.size&&n<=x.size-((uintptr_t)p-x.begin)){memcpy(out,p,n);return true;}return false;}
static bool Ptr(const void* p,uintptr_t& out){return Read(p,&out,8);}static bool ResearchObject(uintptr_t p,unsigned t){uintptr_t v=0;return Ptr((void*)p,v)&&v==(uintptr_t)g_base+t;}
static bool ResearchCurrent(ResearchView& v){v.owner=(uintptr_t)owner.data();v.country=1;return true;}
static bool WarCountry(const ResearchView&,unsigned target,uintptr_t& out){out=1;return target==25;}
static bool WargoalObservationBindings(){return bindings;}static bool WargoalTypeName(uintptr_t p,std::string& name){name="take_state";return ResearchObject(p,0x293bea0);}
static void ResearchJsonString(FILE* f,const std::string& s){fprintf(f,"\"%s\"",s.c_str());}
static void* MockProgress(void* p,long long* out){++calls;auto b=(BYTE*)p;*out=Get<long long>(b,0x28)*100000/Get<long long>(b,0x18);return out;}
static int MockRemaining(void* p){++calls;if(remainingOverride>=0)return remainingOverride;auto b=(BYTE*)p;auto work=Get<long long>(b,0x18)-Get<long long>(b,0x28),rate=Get<long long>(b,0x20);return rate>0?(int)((work+rate-1)/rate):INT_MAX;}
/* ACTUAL */
static void Check(bool x){if(!x)abort();}
static void Reset(){owner.fill(0);politics.fill(0);diplomacy.fill(0);activity.fill(0);goal.fill(0);type.fill(0);state.fill(0);calls=0;bindings=true;remainingOverride=-1;
 spans={{(uintptr_t)owner.data(),owner.size()},{(uintptr_t)politics.data(),politics.size()},{(uintptr_t)diplomacy.data(),diplomacy.size()},{(uintptr_t)activity.data(),activity.size()},{(uintptr_t)goal.data(),goal.size()},{(uintptr_t)type.data(),type.size()},{(uintptr_t)state.data(),state.size()},{(uintptr_t)activities,sizeof(activities)},{(uintptr_t)goals,sizeof(goals)},{(uintptr_t)states,sizeof(states)},{(uintptr_t)stateIds,sizeof(stateIds)},{(uintptr_t)targets,sizeof(targets)}};
 Put(owner.data(),0xf90,(uintptr_t)politics.data());Put(owner.data(),0xf88,(uintptr_t)diplomacy.data());Put(politics.data(),0,(uintptr_t)g_base+0x294fda8);Put(diplomacy.data(),0,(uintptr_t)g_base+0x2961ce8);
 activities[0]=(uintptr_t)activity.data();Put(politics.data(),8,(uintptr_t)activities);Put(politics.data(),0x14,1u);Put(politics.data(),0x10,1u);Put(activity.data(),0,(uintptr_t)g_base+0x2944ab0);Put(activity.data(),0x10,1u);Put(activity.data(),0x14,25u);Put(activity.data(),0x18,24000000ll);Put(activity.data(),0x20,100000ll);Put(activity.data(),0x28,0ll);Put(activity.data(),0x38,invalid);Put(activity.data(),0x50,invalid);
 Put(type.data(),0,(uintptr_t)g_base+0x293bea0);Put(type.data(),8,1u);Put(activity.data(),0x80,(uintptr_t)type.data());stateIds[0]=912;stateIds[1]=912;Put(activity.data(),0x68,(uintptr_t)stateIds);Put(activity.data(),0x74,1u);Put(activity.data(),0x70,1u);targets[0]=25;Put(diplomacy.data(),0xe0,(uintptr_t)targets);Put(diplomacy.data(),0xec,1u);Put(diplomacy.data(),0xe8,1u);}
static bool ReadNow(){WargoalOwnView v;return WargoalOwnRead(v);}
int main(int argc,char** argv){Reset();if(argc>1){if(!strcmp(argv[1],"--ready"))Put(activity.data(),0x28,24000000ll);if(!strcmp(argv[1],"--unavailable"))bindings=false;fputs("{\"fixture\":true",stdout);WargoalObservationJson(stdout);fputs("}",stdout);return 0;}WargoalOwnView v;Check(WargoalOwnRead(v)&&v.active.size()==1&&v.active[0].remaining==240&&v.active[0].progress==0&&v.finished.empty()&&calls==2);
 uint64_t before=123,after=123;Check(WargoalObservationSignature(before));Put(activity.data(),0x28,100000ll);Check(WargoalObservationSignature(after)&&before!=after);
 for(unsigned mode=0;mode<9;++mode){Reset();if(mode==0)Put(activity.data(),0x10,2u);if(mode==1)Put(activity.data(),0x14,0u);if(mode==2)Put(activity.data(),0x18,0ll);if(mode==3)Put(activity.data(),0x18,LLONG_MAX);if(mode==4)Put(activity.data(),0x20,-1ll);if(mode==5)Put(activity.data(),0x28,-1ll);if(mode==6)Put(activity.data(),0x20,0ll);if(mode==7){Put(activity.data(),0x38,100);Put(activity.data(),0x50,101);}if(mode==8)Put(activity.data(),0x80,(uintptr_t)0);Check(!ReadNow()&&!calls);}
 Reset();targets[0]=26;Check(!ReadNow());Reset();Put(activity.data(),0x74,2u);Check(!ReadNow());Reset();remainingOverride=INT_MAX;Check(ReadNow());
 Reset();goals[0]=(uintptr_t)goal.data();Put(diplomacy.data(),0x68,(uintptr_t)goals);Put(diplomacy.data(),0x74,1u);Put(diplomacy.data(),0x70,1u);Put(goal.data(),0,(uintptr_t)g_base+0x29e0058);Put(goal.data(),0x38,1u);Put(goal.data(),0x3c,25u);Put(goal.data(),0x30,1u);Put(goal.data(),0x40,(uintptr_t)type.data());states[0]=(uintptr_t)state.data();Put(goal.data(),0x48,(uintptr_t)states);Put(goal.data(),0x54,1u);Put(goal.data(),0x50,1u);Put(state.data(),0,(uintptr_t)g_base+0x2936cc0);Put(state.data(),0x58,912u);WargoalOwnView done;Check(WargoalOwnRead(done)&&done.finished.size()==1&&done.finished[0].states[0]==912);Put(goal.data(),0x38,2u);Check(!ReadNow());
 puts("WARGOAL_ACTUAL_READER_PRECALL_BOUNDS_OWNER_AND_CATALOG_OK cases=16 fixture_only=1");return 0;}
'''.replace('/* ACTUAL */',structs+'\n'+actual)
(a.output/'fixture.cpp').write_text(text,encoding='ascii');vc='C:/Program Files/Microsoft Visual Studio/2022/Community/VC/Auxiliary/Build/vcvars64.bat'
def run(cmd):
 v=subprocess.run(cmd,cwd=a.output,capture_output=True);return dict(command=cmd,exit=v.returncode,stdout=v.stdout.decode('utf-8','replace'),stderr=v.stderr.decode('utf-8','replace'))
build=run('cmd /d /s /c "'+f'"{vc}" >nul && cl /nologo /EHsc /std:c++17 /W4 fixture.cpp /Fe:fixture.exe /Fo:fixture.obj'+'"');result=run([str((a.output/'fixture.exe').resolve())])if build['exit']==0 else build;record={'build':build,'result':result}
if result['exit']==0 and 'WargoalOwnRead' in s:
 j=run([str((a.output/'fixture.exe').resolve()),'--json']);payload=json.loads(j['stdout']);assert payload['progress_observation']['active'][0]['native_remaining_days']==240 and payload['progress_observation']['declaration_eligibility_available']is False;record['json']=j
 for mode in ['--ready','--unavailable']:
  extra=run([str((a.output/'fixture.exe').resolve()),mode]);data=json.loads(extra['stdout'])['progress_observation'];assert data['declaration_eligibility_available']is False
  if mode=='--ready':assert data['active'][0]['completion_threshold_reached']is True and data['finished_instances']==[]
  else:assert data['available']is False
  record[mode]=extra
(a.output/'result.json').write_text(json.dumps(record,indent=2));print(result['stdout'],end='');print(result['stderr'],end='');raise SystemExit(result['exit'])

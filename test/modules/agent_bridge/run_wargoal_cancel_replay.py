"""Actual shared start/cancel builder, cancel selection and completion replay; no game."""
import argparse,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];p=argparse.ArgumentParser();p.add_argument('--source-root',type=Path,default=ROOT);p.add_argument('--output',type=Path,required=True);a=p.parse_args();a.output.mkdir(parents=True,exist_ok=False);war=a.source_root/'src/plugin/adapter/war_justification_binding.inc';cancel=a.source_root/'src/plugin/adapter/wargoal_cancel_binding.inc'
if not cancel.exists():text='#include <stdio.h>\nint main(){puts("WAR_CANCEL_UNAVAILABLE fixture_only=1");return 1;}\n'
else:
 s=war.read_text(encoding='ascii');c=cancel.read_text(encoding='ascii');builders='bool WarStateInput('+s.split('bool WarStateInput(',1)[1].split('bool WarProbe(',1)[0]
 def fn(name):
  start=c.index(name+'(');start=c.rfind('\n',0,start)+1;op=c.index('{',start);depth=1;end=op+1
  while depth:depth+=(c[end]=='{')-(c[end]=='}');end+=1
  return c[start:end]
 pure='\n'.join(fn(n)for n in ['WarCancelActivity','WarFinishedFingerprint','WarJustificationCancelled'])
 text=(ROOT/'test/modules/agent_bridge/war_justification_fixture.cpp').read_text(encoding='ascii');text=text.replace('#include <map>','#include <map>\n#include <vector>\n#include <string>\n#include <algorithm>')
 prefix='''struct WargoalActivityRow{uintptr_t object=0;unsigned target=10;std::string type="take_state";std::vector<unsigned> states={85};long long progress=416;};
struct WargoalFinishedRow{uintptr_t object=1;unsigned source=1,target=10,typeId=1;std::vector<unsigned> states={85};};
struct WargoalOwnView{ResearchView own;std::vector<WargoalActivityRow> active;std::vector<WargoalFinishedRow> finished;};
static unsigned g_cancelWarTarget=10;static uint64_t g_cancelWarFinished=0;static WargoalOwnView input;static bool readable=true,cancelReady=true,activeFlag=false;
static bool WarCancelBindings(){return cancelReady;}
static bool WargoalOwnRead(WargoalOwnView& out){out=input;return readable;}
static bool WarIsJustifying(const ResearchView&,unsigned,bool& out){out=activeFlag;return true;}
'''
 text=text.replace('/* ACTUAL_WAR_BUILDERS */',builders+'\n'+prefix+pure)
 marker='printf("WAR_JUSTIFICATION_ACTUAL_INPUT_QUOTE_OWNERSHIP_OK';at=text.index(marker)
 extra=r'''
Reset();a=WarAction(own,10,85,303,0);CHECK(a&&*((BYTE*)a+0x70)==0&&*((BYTE*)a+0x71)==0);cmd=WarWrap(a);CHECK(cmd&&shape&&freedAction==1);ConstructionRelease(cmd);CHECK(alive.empty()&&!doubleFree);
Reset();CHECK(!WarAction(own,10,85,303,2)&&alive.empty()&&!freedAction);
Reset();badForce=true;CHECK(!WarAction(own,10,85,303,0)&&alive.empty()&&freedAction==1);
Reset();badSend=true;CHECK(!WarAction(own,10,85,303,0)&&alive.empty()&&freedAction==1);
WargoalOwnView view;view.active.push_back(WargoalActivityRow{});CHECK(WarCancelActivity(view,10)!=nullptr);CHECK(!WarCancelActivity(view,0));CHECK(!WarCancelActivity(view,1));CHECK(!WarCancelActivity(view,32768));
auto changed=view;changed.active[0].type="puppet";CHECK(!WarCancelActivity(changed,10));changed=view;changed.active[0].states.push_back(86);CHECK(!WarCancelActivity(changed,10));changed=view;changed.active[0].progress=100000;CHECK(!WarCancelActivity(changed,10));changed=view;changed.active.push_back(changed.active[0]);CHECK(!WarCancelActivity(changed,10));
input=WargoalOwnView{};g_cancelWarFinished=WarFinishedFingerprint(input);CHECK(WarJustificationCancelled(10)==1);CHECK(WarJustificationCancelled(11)==-1);activeFlag=true;CHECK(WarJustificationCancelled(10)==0);activeFlag=false;input.active.push_back(WargoalActivityRow{});CHECK(WarJustificationCancelled(10)==0);input.active.clear();input.finished.push_back(WargoalFinishedRow{});CHECK(WarJustificationCancelled(10)==-1);input.finished.clear();readable=false;CHECK(WarJustificationCancelled(10)==-1);readable=true;cancelReady=false;CHECK(WarJustificationCancelled(10)==-1);
printf("WAR_CANCEL_ACTUAL_MODE_SCOPE_COMPLETION_OK cases=%u fixture_only=1\n",cases);VirtualFree(g_base,0,MEM_RELEASE);return 0;}
'''
 text=text[:at]+extra
(a.output/'fixture.cpp').write_text(text,encoding='ascii');vc='C:/Program Files/Microsoft Visual Studio/2022/Community/VC/Auxiliary/Build/vcvars64.bat'
def run(cmd):
 v=subprocess.run(cmd,cwd=a.output,capture_output=True);return dict(command=cmd,exit=v.returncode,stdout=v.stdout.decode('utf-8','replace'),stderr=v.stderr.decode('utf-8','replace'))
build=run('cmd /d /s /c "'+f'"{vc}" >nul && cl /nologo /EHsc /std:c++17 /W4 fixture.cpp /Fe:fixture.exe /Fo:fixture.obj'+'"');result=run([str((a.output/'fixture.exe').resolve())])if build['exit']==0 else build;(a.output/'result.json').write_text(json.dumps({'build':build,'result':result},indent=2));print(result['stdout'],end='');print(result['stderr'],end='');raise SystemExit(result['exit'])

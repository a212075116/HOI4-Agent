"""Compile actual plan selection predicates, shared command builder and packet contract."""
import argparse,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
p=argparse.ArgumentParser();p.add_argument('--source-root',type=Path,default=ROOT);p.add_argument('--output',type=Path,required=True);a=p.parse_args();out=a.output.resolve();out.mkdir(parents=True,exist_ok=False)
file=a.source_root/'src/plugin/adapter/offensive_binding.inc';s=file.read_text(encoding='ascii')if file.exists()else ''
def body(text,name):
 start=text.index(name);opening=text.index('{',start);depth=1;end=opening+1
 while depth:depth+=(text[end]=='{')-(text[end]=='}');end+=1
 return text[start:end]
if 'bool PlanAssignInput('not in s:text='#include <stdio.h>\nint main(){puts("PLAN_ASSIGN_UNAVAILABLE fixture_only=1");return 1;}\n'
else:
 src=(a.source_root/'src/plugin/adapter/army_assignment_binding.inc').read_text(encoding='ascii');fn=src[src.index('bool ArmyAssignInput('):src.index('static uint64_t g_assignUnit')];fn=fn.replace('g_base+0x1840040','(BYTE*)Factory').replace('g_base+0x1837a50','(BYTE*)Ctor')
 template=(ROOT/'test/modules/agent_bridge/army_assignment_fixture.cpp').read_text(encoding='ascii');fn+="\nstruct OffensiveNode{std::vector<uint64_t> assigned;};\n"+body(s,'bool PlanHasUnit(')+"\n"+body(s,'bool PlanAssignInput(')
 text=template.replace('/* ACTUAL_BUILDERS */',fn).replace('/* PROTOCOL */','#include <vector>\n#include <algorithm>\n#include "'+str(a.source_root/'src/plugin/agent_bridge/action_protocol.h').replace('\\','/')+'"\n')
 extra=r'''for(int stationary=0;stationary<2;++stationary)for(int own=0;own<2;++own)for(int ready=0;ready<2;++ready)for(unsigned kind=0;kind<=16;++kind)for(int aux=0;aux<2;++aux)for(int assigned=0;assigned<2;++assigned)CHECK(PlanAssignInput(stationary,own,ready,kind,aux,assigned)==(stationary&&own&&ready&&kind==2&&!aux&&!assigned));
 OffensiveNode node;node.assigned={0x40c200001269ull};CHECK(PlanHasUnit(node,0x40c200001269ull));CHECK(!PlanHasUnit(node,0x40c300001269ull));CHECK(!PlanHasUnit(node,0x1269));
 mode=0;void* selected=ArmyAssignCommand(0x40c200001269ull,t,1);CHECK(selected);CHECK(*(int*)((BYTE*)selected+0x48)==1);ConstructionRelease(selected);CHECK(!ArmyAssignCommand(1,t,0));CHECK(!ArmyAssignCommand(1,t,-2));CHECK(allocations==releases);
 q={};q.version=2;q.bytes=72;q.operation=AA_PLAN_ASSIGN;q.unit=0x40c200001269ull;q.reserved=1;CHECK(AaRequestShapeValid(&q,72));q.version=1;q.bytes=64;q.unit=0;CHECK(!AaRequestShapeValid(&q,64));q.version=2;q.bytes=72;q.unit=1;q.hours=1;CHECK(!AaRequestShapeValid(&q,72));q.hours=0;q.unit=0;CHECK(!AaRequestShapeValid(&q,72));
 '''
 text=text.replace(' printf("ARMY_ASSIGN',extra+' printf("PLAN_ASSIGN').replace('ACTUAL_BUILDERS_OWNERSHIP_PROTOCOL_OK','ACTUAL_SELECTION_BUILDER_AND_PROTOCOL_OK')
(out/'fixture.cpp').write_text(text,encoding='ascii')
def run(cmd):
 v=subprocess.run(cmd,cwd=out,capture_output=True,timeout=180);return dict(command=cmd,exit=v.returncode,stdout=v.stdout.decode('utf-8','replace'),stderr=v.stderr.decode('utf-8','replace'))
vc='C:/Program Files/Microsoft Visual Studio/2022/Community/VC/Auxiliary/Build/vcvars64.bat';b=run('cmd /d /s /c "'+f'"{vc}" >nul && cl /nologo /EHsc /std:c++17 /W4 fixture.cpp /Fe:fixture.exe /Fo:fixture.obj'+'"');v=run([str(out/'fixture.exe')])if b['exit']==0 else b
(out/'result.json').write_text(json.dumps(dict(build=b,result=v),indent=2));print(v['stdout'],end='');print(v['stderr'],end='');raise SystemExit(v['exit'])

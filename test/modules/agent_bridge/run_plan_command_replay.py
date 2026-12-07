"""Actual native plan-command builder replay; mocks allocation/constructor, not gameplay."""
import argparse,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];p=argparse.ArgumentParser();p.add_argument('--source-root',type=Path,default=ROOT);p.add_argument('--output',type=Path,required=True);a=p.parse_args();a.output.mkdir(parents=True,exist_ok=False);src=a.source_root/'src/plugin/adapter/frontline_binding.inc';s=src.read_text(encoding='ascii')if src.exists()else ''
if 'void* PlanCommand(' not in s:text='#include <stdio.h>\nint main(){puts("PLAN_COMMAND_UNAVAILABLE fixture_only=1");return 1;}\n'
else:
 body='void* PlanCommand('+s.split('void* PlanCommand(',1)[1].split('static uint64_t g_planArmy',1)[0];body=body.replace('(g_base+0x18403b0)','(uintptr_t)&Factory').replace('(g_base+0x1838e80)','(uintptr_t)&Ctor')
 text=r'''#include <cstdint>
#include <cstdio>
#include <cstring>
#include <array>
#include <cstdlib>
using BYTE=unsigned char;struct ArmyTarget{uint64_t id;uintptr_t object;};
static std::array<BYTE,0x38> buffer;static unsigned calls=0,releases=0,fault=0;static ArmyTarget want;
static void* Factory(){++calls;buffer.fill(0);return fault==1?nullptr:buffer.data();}
static void* Ctor(void* p,void* army,unsigned id,unsigned char enabled,unsigned char subordinate){if((uintptr_t)army!=want.object||subordinate)abort();uint64_t owner=want.id;memcpy((BYTE*)p+0x28,&owner,8);memcpy((BYTE*)p+0x30,&id,4);((BYTE*)p)[0x34]=enabled;((BYTE*)p)[0x35]=subordinate;if(fault>=3&&fault<=6)((BYTE*)p)[fault==3?0x28:fault==4?0x30:fault==5?0x34:0x35]^=1;return p;}
static bool ResearchObject(uintptr_t p,unsigned t){return p==(uintptr_t)buffer.data()&&t==0x2a0c330&&fault!=2;}
static bool Read(const void* p,void* out,size_t n){if(fault==7)return false;memcpy(out,p,n);return true;}
static void ConstructionRelease(void*){++releases;}
/* ACTUAL */
static void Check(bool x){if(!x)abort();}
int main(){want={0xabc0024500000035ull,0x12345678};for(unsigned enabled=0;enabled<2;++enabled){fault=calls=releases=0;Check(PlanCommand(want,99,enabled)==buffer.data()&&calls==1&&!releases);}
 fault=calls=releases=0;Check(!PlanCommand(want,0,1)&&!calls&&!releases);Check(!PlanCommand(want,1,2)&&!calls&&!releases);
 for(fault=1;fault<=7;++fault){calls=releases=0;Check(!PlanCommand(want,99,1)&&calls==1&&releases==(fault==1?0:1));}
 puts("PLAN_ACTUAL_BUILDER_OWNER_ID_FLAGS_OK cases=11 fixture_only=1");return 0;}
'''.replace('/* ACTUAL */',body)
(a.output/'fixture.cpp').write_text(text,encoding='ascii');vc='C:/Program Files/Microsoft Visual Studio/2022/Community/VC/Auxiliary/Build/vcvars64.bat'
def run(cmd):
 v=subprocess.run(cmd,cwd=a.output,capture_output=True);return dict(command=cmd,exit=v.returncode,stdout=v.stdout.decode('utf-8','replace'),stderr=v.stderr.decode('utf-8','replace'))
build=run('cmd /d /s /c "'+f'"{vc}" >nul && cl /nologo /EHsc /std:c++17 /W4 fixture.cpp /Fe:fixture.exe /Fo:fixture.obj'+'"');result=run([str((a.output/'fixture.exe').resolve())])if build['exit']==0 else build;(a.output/'result.json').write_text(json.dumps({'build':build,'result':result},indent=2));print(result['stdout'],end='');print(result['stderr'],end='');raise SystemExit(result['exit'])

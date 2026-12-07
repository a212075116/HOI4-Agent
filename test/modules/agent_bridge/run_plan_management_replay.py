"""Actual shared delete builder and deletion-scope policy; no game execution."""
import argparse,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];p=argparse.ArgumentParser();p.add_argument('--source-root',type=Path,default=ROOT);p.add_argument('--output',type=Path,required=True);a=p.parse_args();a.output.mkdir(parents=True,exist_ok=False);f=a.source_root/'src/plugin/adapter/frontline_binding.inc';o=a.source_root/'src/plugin/adapter/offensive_binding.inc';s=f.read_text(encoding='ascii')if f.exists()else '';other=o.read_text(encoding='ascii')if o.exists()else ''
if 'void* DeleteOrderCommand(' not in s or 'bool OffensiveDeleteScope(' not in other:text='#include <stdio.h>\nint main(){puts("PLAN_MANAGEMENT_UNAVAILABLE fixture_only=1");return 1;}\n'
else:
 body='void* DeleteOrderCommand('+s.split('void* DeleteOrderCommand(',1)[1].split('int FrontlineDelete(',1)[0];body=body.replace('(g_base+0x18402e0)','(uintptr_t)&Factory').replace('(g_base+0x1838c10)','(uintptr_t)&Ctor')
 policy='bool OffensiveDeleteScope('+other.split('bool OffensiveDeleteScope(',1)[1].split('int OffensiveDelete(',1)[0]
 text=r'''#include <cstdint>
#include <cstdio>
#include <cstring>
#include <array>
#include <vector>
#include <set>
#include <algorithm>
#include <cstdlib>
using BYTE=unsigned char;struct ArmyTarget{uint64_t id;uintptr_t object;};struct FrontRoot{unsigned id;unsigned char enabled;};
struct OffensiveNode{unsigned id,kind;unsigned char auxiliary,enabled;std::vector<unsigned> provinces,children;};
static std::array<BYTE,0x38> buffer;static unsigned calls=0,releases=0,fault=0;static ArmyTarget want;
static void* Factory(){++calls;buffer.fill(0);return fault==1?nullptr:buffer.data();}
static void* Ctor(void* p,void* army,unsigned id){if((uintptr_t)army!=want.object)abort();uint64_t owner=want.id;memcpy((BYTE*)p+0x28,&owner,8);memcpy((BYTE*)p+0x30,&id,4);if(fault==3)((BYTE*)p)[0x28]^=1;if(fault==4)((BYTE*)p)[0x30]^=1;return p;}
static bool ResearchObject(uintptr_t p,unsigned t){return p==(uintptr_t)buffer.data()&&t==0x2a0b138&&fault!=2;}
static bool Read(const void* p,void* out,size_t n){if(fault==5)return false;memcpy(out,p,n);return true;}static void ConstructionRelease(void*){++releases;}
/* ACTUAL */
static void Check(bool x){if(!x)abort();}
int main(){want={0xabc0024500000035ull,0x12345678};fault=calls=releases=0;Check(DeleteOrderCommand(want,2)==buffer.data()&&calls==1&&!releases);calls=0;Check(!DeleteOrderCommand(want,0)&&!calls);
 for(fault=1;fault<=5;++fault){calls=releases=0;Check(!DeleteOrderCommand(want,2)&&calls==1&&releases==(fault==1?0:1));}
 std::vector<FrontRoot> roots={{1,0}};std::vector<OffensiveNode> rows={{1,2,0,0,{11366,317},{4}},{2,2,1,0,{332},{}},{3,2,0,0,{332},{}},{4,1,0,0,{11366,332},{3}}};
 Check(OffensiveDeleteScope(roots,rows,2));Check(!OffensiveDeleteScope(roots,rows,1));Check(!OffensiveDeleteScope(roots,rows,3));Check(!OffensiveDeleteScope(roots,rows,99));
 auto changed=rows;changed[2].enabled=1;Check(!OffensiveDeleteScope(roots,changed,2));changed=rows;changed[1].auxiliary=0;Check(!OffensiveDeleteScope(roots,changed,2));changed=rows;changed.push_back({5,2,0,0,{555},{}});Check(!OffensiveDeleteScope(roots,changed,2));changed=rows;changed[1].provinces.push_back(555);Check(!OffensiveDeleteScope(roots,changed,2));changed=rows;changed.erase(changed.begin()+2);Check(!OffensiveDeleteScope(roots,changed,2));roots[0].enabled=1;Check(!OffensiveDeleteScope(roots,rows,2));
 puts("PLAN_DELETE_ACTUAL_BUILDER_AND_SCOPE_OK builder_cases=7 scope_cases=10 fixture_only=1");return 0;}
'''.replace('/* ACTUAL */',body+'\n'+policy)
(a.output/'fixture.cpp').write_text(text,encoding='ascii');vc='C:/Program Files/Microsoft Visual Studio/2022/Community/VC/Auxiliary/Build/vcvars64.bat'
def run(cmd):
 v=subprocess.run(cmd,cwd=a.output,capture_output=True);return dict(command=cmd,exit=v.returncode,stdout=v.stdout.decode('utf-8','replace'),stderr=v.stderr.decode('utf-8','replace'))
build=run('cmd /d /s /c "'+f'"{vc}" >nul && cl /nologo /EHsc /std:c++17 /W4 fixture.cpp /Fe:fixture.exe /Fo:fixture.obj'+'"');result=run([str((a.output/'fixture.exe').resolve())])if build['exit']==0 else build;(a.output/'result.json').write_text(json.dumps({'build':build,'result':result},indent=2));print(result['stdout'],end='');print(result['stderr'],end='');raise SystemExit(result['exit'])

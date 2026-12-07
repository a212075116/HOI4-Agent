"""Compare validation placement on mapped approved PE + synthetic map; never runs game code.
The repeated-check source is a reconstructed mechanism, not a historical binary.
"""
import argparse,hashlib,json,re,subprocess,sys,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
p=argparse.ArgumentParser();p.add_argument("--image",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args();out=a.output.resolve();image=a.image.resolve()
if out.exists():raise SystemExit("FRESH_REPORT_REQUIRED")
if hashlib.sha256(image.read_bytes()).hexdigest()!="7dc947be34970da1e1c787bcddbe7f62b610ff258aebf8f06aa8b348f3a031d5":raise SystemExit("UNSUPPORTED_FIXTURE_IMAGE")
out.mkdir(parents=True);rows=[]
def run(command,cwd):
 v=subprocess.run(command if isinstance(command,str) else [str(x) for x in command],cwd=cwd,capture_output=True,timeout=180);row=dict(command=command if isinstance(command,str) else [str(x) for x in command],cwd=str(cwd),exit=v.returncode,stdout=v.stdout.decode("utf-8","replace"),stderr=v.stderr.decode("utf-8","replace"));rows.append(row);(out/"commands.json").write_text(json.dumps(rows,indent=2),encoding="utf-8");return row
archive=out/"committed-source.zip";assert run(["git","archive","--format=zip","--output="+str(archive),"HEAD"],ROOT)["exit"]==0
old=out/"RECONSTRUCTED_REPEATED_CHECKS"
with zipfile.ZipFile(archive) as z:z.extractall(old)
file=old/"src/plugin/adapter/neighbor_binding.inc";source=file.read_text(encoding="ascii");assert "if(!Ptr((void*)(view.own.state+8)" in source
source=source.replace("if(!Ptr((void*)(view.own.state+8)","if(!NeighborBindings()||!Ptr((void*)(view.own.state+8)",1).replace("NeighborSignature(const MilitaryView& view,uint64_t& hash){if(!NeighborBindings())return false;","NeighborSignature(const MilitaryView& view,uint64_t& hash){")
file.write_text(source,encoding="ascii")
fixture=(ROOT/"test/modules/agent_bridge/player_country_fixture.cpp").read_text(encoding="ascii")
wrapper="""#include <windows.h>
static unsigned long long countedQueries;
static SIZE_T WINAPI CountedVirtualQuery(LPCVOID address,PMEMORY_BASIC_INFORMATION info,SIZE_T size){++countedQueries;return VirtualQuery(address,info,size);}
#define VirtualQuery CountedVirtualQuery
"""
block=r"""
 {const unsigned nodes=20,degree=6;std::vector<BYTE> state(0x300),local(0x200);std::vector<std::vector<BYTE>> places(nodes+1,std::vector<BYTE>(0x200)),geometry(nodes+1,std::vector<BYTE>(0x100)),edges(nodes+1,std::vector<BYTE>(degree*0x30));std::vector<uintptr_t> index(nodes+1);
  *(uintptr_t*)(local.data())=(uintptr_t)(g_base+0x2936cc0);*(unsigned*)(local.data()+0xc8)=38;
  *(uintptr_t*)(state.data()+8)=(uintptr_t)(g_base+0x27211b0);*(unsigned*)(state.data()+0x2bc)=nodes+1;
  for(unsigned i=1;i<=nodes;++i){index[i]=(uintptr_t)places[i].data();*(uintptr_t*)places[i].data()=(uintptr_t)(g_base+0x2971b18);*(unsigned*)(places[i].data()+0xa4)=i;*(uintptr_t*)(places[i].data()+0xb8)=(uintptr_t)geometry[i].data();*(uintptr_t*)(places[i].data()+0xc0)=(uintptr_t)local.data();*(unsigned*)(places[i].data()+0x188)=38;*(uintptr_t*)(geometry[i].data()+0x70)=(uintptr_t)edges[i].data();*(unsigned*)(geometry[i].data()+0x7c)=degree;
   for(unsigned j=0;j<degree;++j)*(unsigned*)(edges[i].data()+j*0x30+8)=(i+j)%nodes+1;}
  *(uintptr_t*)(state.data()+0x2b0)=(uintptr_t)index.data();MilitaryView view;view.own.country=38;view.own.state=(uintptr_t)state.data();for(unsigned i=1;i<=nodes;++i)view.units.push_back({((uint64_t)i<<32)|0x33,i,0});
  LARGE_INTEGER hz,before,after;QueryPerformanceFrequency(&hz);countedQueries=0;QueryPerformanceCounter(&before);uint64_t hash=0;bool ok=NeighborSignature(view,hash);QueryPerformanceCounter(&after);auto queries=countedQueries;Check("neighbor-benchmark-hash-valid",ok);printf("NEIGHBOR_BENCHMARK hash=%016llx virtual_queries=%llu elapsed_us=%.0f nodes=20 degree=6 fixture_only=1\n",(unsigned long long)hash,queries,(after.QuadPart-before.QuadPart)*1000000.0/hz.QuadPart);
 }
"""
anchor=' printf("player_country checks='
assert anchor in fixture;fixture=fixture.replace(anchor,block+anchor)
measurements={}
for label,source_root in [("RECONSTRUCTED_REPEATED",old),("CURRENT_OPERATION_BOUNDARY",ROOT)]:
 folder=out/label;folder.mkdir();text=fixture.replace('"../../../src/', '"'+(source_root/"src").as_posix()+'/');text=wrapper+text.replace('static int checks,failed;','#undef VirtualQuery\nstatic int checks,failed;',1);(folder/"fixture.cpp").write_text(text,encoding="ascii")
 vc="C:/Program Files/Microsoft Visual Studio/2022/Community/VC/Auxiliary/Build/vcvars64.bat";cmd='"'+vc+'" >nul && cl /nologo /EHsc /std:c++17 /O2 fixture.cpp /Fe:fixture.exe /Fo:fixture.obj /link bcrypt.lib shell32.lib'
 result=run('cmd /d /s /c "'+cmd+'"',folder)
 if result["exit"]:raise RuntimeError(json.dumps(result))
 result=run([folder/"fixture.exe",image,ROOT/"bindings"/(hashlib.sha256(image.read_bytes()).hexdigest()+".symbols"),folder],folder)
 if result["exit"]:raise RuntimeError(json.dumps(result))
 match=re.search(r"NEIGHBOR_BENCHMARK hash=(\w+) virtual_queries=(\d+) elapsed_us=(\d+)",result["stdout"]);assert match,result
 measurements[label]=dict(hash=match[1],virtual_queries=int(match[2]),elapsed_us=int(match[3]));print(label,measurements[label],flush=True)
left,right=measurements.values();accepted=left["hash"]==right["hash"] and right["virtual_queries"]<left["virtual_queries"]
ledger=dict(accepted=accepted,measurements=measurements,commands=rows,scope="Mapped approved PE and synthetic20-node6-edge map; actual adapter source. Reconstructed old validation placement, not byte-identical historical binary. No native game code or gameplay executed; does NOT prove actual game latency or shutdown recovery.")
(out/"result.json").write_text(json.dumps(ledger,indent=2),encoding="utf-8");print("BENCHMARK_ACCEPTED",accepted);raise SystemExit(0 if accepted else 1)

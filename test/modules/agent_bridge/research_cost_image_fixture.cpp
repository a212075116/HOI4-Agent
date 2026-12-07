// Static fixture: exercise the actual resolver against a supplied PE image, never a running process.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <fstream>
#include <iterator>
#include <string>
#include <vector>

struct Section {DWORD rva,bytes,mapped,flags,raw;};
struct ResearchPlan {DWORD definition=0,can=0;};
static std::vector<BYTE> g_file;
static std::vector<Section> g_sections;
static std::string g_sha;
static ResearchPlan g_research;
static ULONGLONG g_preferred=0;
static DWORD g_exceptionRva=0,g_exceptionSize=0;
static bool Range(size_t o,size_t n){return o<=g_file.size()&&n<=g_file.size()-o;}
static const BYTE* FileAt(DWORD rva,size_t bytes){for(const auto& s:g_sections)if(rva>=s.rva&&rva-s.rva<=s.bytes&&bytes<=s.bytes-(rva-s.rva)&&Range((size_t)s.raw+rva-s.rva,bytes))return g_file.data()+s.raw+rva-s.rva;return nullptr;}
static bool Writable(DWORD rva){for(const auto& s:g_sections)if(rva>=s.rva&&rva-s.rva<s.mapped)return (s.flags&IMAGE_SCN_MEM_WRITE)!=0;return false;}
static bool Executable(DWORD rva){for(const auto& s:g_sections)if(rva>=s.rva&&rva-s.rva<s.mapped)return (s.flags&IMAGE_SCN_MEM_EXECUTE)!=0;return false;}
static DWORD ResearchFunctionRoot(DWORD at){const auto* rows=(const RUNTIME_FUNCTION*)FileAt(g_exceptionRva,g_exceptionSize);if(!rows)return 0;for(DWORD i=0;i<g_exceptionSize/sizeof(RUNTIME_FUNCTION);++i)if(rows[i].BeginAddress<=at&&at<rows[i].EndAddress)return rows[i].BeginAddress;return 0;}
static DWORD NativeFunctionBytes(DWORD at,DWORD maximum=4096){const auto* rows=(const RUNTIME_FUNCTION*)FileAt(g_exceptionRva,g_exceptionSize);if(!rows)return 0;for(DWORD i=0;i<g_exceptionSize/sizeof(RUNTIME_FUNCTION);++i)if(rows[i].BeginAddress==at){DWORD n=rows[i].EndAddress-at;return n<=maximum?n:0;}return 0;}
static bool TimeCode(DWORD at,DWORD count=0){if(!count)count=NativeFunctionBytes(at);return count&&Executable(at)&&FileAt(at,count);}
static bool AgentVersionNew(const char* s){return s&&!strcmp(s,"bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037");}
static bool ResearchBindings(){return true;}
static DWORD ResearchFileSlot(DWORD table,unsigned index){const BYTE* p=FileAt(table+index*8,8);ULONGLONG value=0;if(!p)return 0;memcpy(&value,p,8);return value>=g_preferred&&value-g_preferred<=MAXDWORD?(DWORD)(value-g_preferred):0;}

#ifdef RESEARCH_COST_IMAGE_AVAILABLE
#include "../../../src/plugin/adapter/research_cost_1194.inc"
#endif

int main(int argc,char** argv){
#ifndef RESEARCH_COST_IMAGE_AVAILABLE
    (void)argc;(void)argv;puts("RESEARCH_1194_IMAGE_UNAVAILABLE fixture_only=1");return 1;
#else
    if(argc!=2)return 2;std::ifstream f(argv[1],std::ios::binary);if(!f)return 3;
    g_file=std::vector<BYTE>(std::istreambuf_iterator<char>(f),{});
    if(!Range(0,sizeof(IMAGE_DOS_HEADER)))return 4;
    const auto* dos=(const IMAGE_DOS_HEADER*)g_file.data();if(dos->e_magic!=IMAGE_DOS_SIGNATURE||dos->e_lfanew<0||!Range(dos->e_lfanew,sizeof(IMAGE_NT_HEADERS64)))return 5;
    const auto* nt=(const IMAGE_NT_HEADERS64*)(g_file.data()+dos->e_lfanew);if(nt->Signature!=IMAGE_NT_SIGNATURE||nt->OptionalHeader.Magic!=IMAGE_NT_OPTIONAL_HDR64_MAGIC)return 6;
    g_preferred=nt->OptionalHeader.ImageBase;g_exceptionRva=nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_EXCEPTION].VirtualAddress;g_exceptionSize=nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_EXCEPTION].Size;
    const auto* sections=IMAGE_FIRST_SECTION(nt);for(unsigned i=0;i<nt->FileHeader.NumberOfSections;++i)g_sections.push_back({sections[i].VirtualAddress,sections[i].SizeOfRawData,sections[i].Misc.VirtualSize,sections[i].Characteristics,sections[i].PointerToRawData});
    g_sha="bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037";g_research.definition=0x29b9f10;
    DWORD check=ResearchFileSlot(0x2a11548,9);const BYTE* call=FileAt(check+0x4d,5);int delta=0;if(!call||call[0]!=0xe8)return 7;memcpy(&delta,call+1,4);g_research.can=check+0x52+delta;
    ResearchCostNewPlan plan;if(!ResearchCostBuildNewPlan(plan))return 8;
    if(plan.parser!=0xb25c90||plan.can!=0xf55920||plan.ahead!=0xb20700||plan.completion!=0xf567d3||plan.factor!=0x33e41e0||plan.instant!=0x33ddad1)return 9;
    if(!ResearchCostNewReady(plan))return 10;
    g_sha="ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff";ResearchCostNewPlan unknown;if(ResearchCostBuildNewPlan(unknown))return 11;g_sha="bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037";
    DWORD original=g_research.can;g_research.can=plan.parser;ResearchCostNewPlan wrong;if(ResearchCostBuildNewPlan(wrong))return 12;g_research.can=original;
    printf("RESEARCH_1194_IMAGE_OK parser=%x can=%x ahead=%x factor=%x instant=%x negative=2 fixture_only=1\n",plan.parser,plan.can,plan.ahead,plan.factor,plan.instant);return 0;
#endif
}

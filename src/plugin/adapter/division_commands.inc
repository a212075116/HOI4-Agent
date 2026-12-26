// Queries do not change the ordinary military observation contract on older
// plugins. Only a verified, explicitly enabled build advertises new actions.
#ifdef HOI4_EXPERIMENTAL_DIVISION_COMMANDS
#include "division_rename.inc"
#include "division_medals.inc"

struct DivisionQuote {
    uint64_t unit=0, id=0, world=0, revision=0;
    std::string name;
    bool hasMedals=false;
};
static DivisionQuote g_divisionQuote;

void DivisionCatalog(FILE* f) {
    if (!AgentVersion1202(g_sha.c_str())) return;
    const bool rename=DivisionRenameReady(), medal=DivisionMedalReady();
    if (!rename && !medal) return;
    fprintf(f,",\"division_commands\":{\"available\":true,\"capability_catalog_version\":1,"
              "\"supported_actions\":[\"military.division_options\"%s%s]}",
            rename?",\"military.unit_rename\"":"",medal?",\"military.award_medal\"":"");
}

bool DivisionOptions(const char* path,uint64_t unit,uint64_t id,uint64_t world,uint64_t revision) {
    g_divisionQuote={};
    MilitaryView view;
    uintptr_t own=0;
    if (!AgentVersion1202(g_sha.c_str()) || !NativeAdapter_TimeCanControl() ||
        !MilitaryRead(view) || !MilitaryExtraFindOwnUnit(view,unit,own)) return false;
    DivisionQuote q{unit,id,world,revision};
    const bool named=DivisionRenameReady() && DivisionNameFromView(view,unit,q.name);
    FILE* f=nullptr;
    if (fopen_s(&f,path,"wb") || !f) return false;
    try {
        fprintf(f,"{\"available\":true,\"unit\":\"%016llx\",\"quote_id\":\"%llu\",\"name\":",unit,id);
        if (named) ResearchJsonString(f,q.name); else fputs("null",f);
        fputs(",\"medal_options\":",f);
        const long start=ftell(f);
        q.hasMedals=DivisionMedalReady() && DivisionMedalOptionsJson(f,unit);
        if (!q.hasMedals) {
            if (start<0 || ftell(f)!=start) {fclose(f);return false;}
            fputs("null",f);
        }
        fputc('}',f);
    } catch (...) {fclose(f);throw;}
    const bool ok=ferror(f)==0;
    if (fclose(f)!=0 || !ok || (!named && !q.hasMedals)) return false;
    g_divisionQuote=std::move(q);
    return true;
}

int DivisionSubmit(uint64_t unit,uint64_t id,uint64_t world,uint64_t revision,
                   const char* name,unsigned size,unsigned entry,unsigned medal,long long limit) {
    // Consume once, including on rejection. Reread the displayed name or the
    // selected history slot and cost as these can change without advancing time.
    DivisionQuote q=std::move(g_divisionQuote);
    g_divisionQuote={};
    if (!id || !unit || !AgentVersion1202(g_sha.c_str()) || !NativeAdapter_TimeCanControl() ||
        unit!=q.unit || id!=q.id || world!=q.world || revision!=q.revision) return 0;
    if (size) {
        std::string current;
        if (!name || size>96 || entry || medal || limit || q.name.empty() ||
            !DivisionCurrentName(unit,current) || current!=q.name) return 0;
        return DivisionRenameSubmit(unit,std::string(name,size));
    }
    return q.hasMedals ? DivisionMedalSubmit(unit,entry,medal,limit) : 0;
}
#else
void DivisionCatalog(FILE*) {}
#endif

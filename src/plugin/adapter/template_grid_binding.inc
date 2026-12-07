#include "template_grid_math.h"
struct TemplateGridCell {unsigned x=0,y=0,id=0;std::string key;};
struct TemplateGrid {unsigned width=0,height=0;std::vector<TemplateGridCell> cells;};
struct TemplateComposition {TemplateGrid regiments,support;};

bool TemplateGridRead(uintptr_t data,unsigned offset,TemplateGrid& out) {
    DWORD definition=0;short width=0,height=0;int capacity=0,count=0;uintptr_t entries=0;
    const DWORD expectDef=AgentVersionNew(g_sha.c_str())?A1194(0x2807710):0x2789e08;
    if(!ResearchType(definition,".?AVCSubUnitDefinition@@")||definition!=expectDef||
       !Read((void*)(data+offset),&width,2)||!Read((void*)(data+offset+2),&height,2)||
       !Ptr((void*)(data+offset+8),entries)||!Read((void*)(data+offset+0x10),&capacity,4)||
       !Read((void*)(data+offset+0x14),&count,4)||!TemplateGridHeaderValid(width,height,capacity,count)||
       (count&&!entries))return false;
    out.width=(unsigned)width;out.height=(unsigned)height;
    for(int i=0;i<count;++i){uintptr_t item=0;unsigned char active=0;
        if(!Ptr((void*)(entries+(size_t)i*8),item))return false;
        if(!item)continue;
        if(!Read((void*)(item+0x10),&active,1)||active>1)return false;
        if(!active){if(!ResearchObject(item,AgentVersionNew(g_sha.c_str())?A1194(0x29c1178):0x2943ec0))return false;continue;}
        if(!ResearchObject(item,definition))return false;
        NativeString name={};TemplateGridCell row;
        if(!Read((void*)(item+8),&row.id,4)||!row.id||!Read((void*)(item+0x18),&name,sizeof(name))||
           !name.size||name.size>240||name.cap<name.size)return false;
        row.key.resize(name.size);if(!Read(NativeString_Data(&name),row.key.data(),name.size))return false;
        for(unsigned char c:row.key)if(c<0x20||c>0x7e)return false;
        row.x=(unsigned)i/out.height;row.y=(unsigned)i%out.height;out.cells.push_back(row);
    }
    return true;
}
bool TemplateCompositionRead(uintptr_t referenced,TemplateComposition& out) {
    const DWORD expectData=AgentVersionNew(g_sha.c_str())?A1194(0x29cc300):0x294f560;
    DWORD dataType=0;if(!ResearchType(dataType,".?AVCDivisionTemplateData@@")||dataType!=expectData||
       !ResearchObject(referenced+0x18,dataType))return false;
    return TemplateGridRead(referenced+0x18,0x48,out.regiments)&&TemplateGridRead(referenced+0x18,0x68,out.support);
}
void TemplateGridWrite(FILE* file,const TemplateGrid& grid) {
    fprintf(file,"{\"width\":%u,\"height\":%u,\"cells\":[",grid.width,grid.height);
    for(size_t i=0;i<grid.cells.size();++i){const auto& cell=grid.cells[i];
        fprintf(file,"%s{\"x\":%u,\"y\":%u,\"definition_id\":%u,\"key\":",i?",":"",cell.x,cell.y,cell.id);
        ResearchJsonString(file,cell.key);fputc('}',file);}
    fprintf(file,"]}");
}
void TemplateCompositionJson(FILE* file,uintptr_t referenced) {
    TemplateComposition view;if(!TemplateCompositionRead(referenced,view)){
        fprintf(file,",\"composition\":{\"available\":false,\"reason\":\"OWN_TEMPLATE_GRID_UNAVAILABLE\"}");return;}
    fprintf(file,",\"composition\":{\"available\":true,\"scope\":\"current_own_template_regiment_support_grids\",\"legality_or_cost_available\":false,\"regiments\":");
    TemplateGridWrite(file,view.regiments);fprintf(file,",\"support\":");TemplateGridWrite(file,view.support);fputc('}',file);
}
bool TemplateCompositionSignature(uintptr_t referenced,uint64_t& hash) {
    TemplateComposition view;if(!TemplateCompositionRead(referenced,view))return false;
    for(const TemplateGrid* grid:{&view.regiments,&view.support}){
        hash=(hash^grid->width^(grid->height<<8)^grid->cells.size())*1099511628211ull;
        for(const auto& cell:grid->cells){hash=(hash^cell.x^(cell.y<<8)^cell.id)*1099511628211ull;
            for(unsigned char c:cell.key)hash=(hash^c)*1099511628211ull;}}
    return true;
}

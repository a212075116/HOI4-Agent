#include "division_spec.h"

static int ReadDivisionSpec(const AaRequest* request, DivisionSpec* spec, char* name, unsigned* bytes) {
    char path[4352];
    FILE* input=NULL;
    size_t header, length;
    int ok;
    _snprintf_s(path,sizeof(path),_TRUNCATE,"%s\\division-%lu-%016llx.spec",
                g_actionRoot,GetCurrentProcessId(),request->id);
    if (fopen_s(&input,path,"rb") || !input) return 0;
    header=fread(spec,1,sizeof(*spec),input);
    length=fread(name,1,97,input);
    ok=header==sizeof(*spec) && length<=96 && !ferror(input) && feof(input);
    if (fclose(input)!=0) ok=0;
    DeleteFileA(path);
    *bytes=(unsigned)length;
    return ok && DivisionSpecValid(request,spec,*bytes);
}

static void DivisionRequest(const AaRequest* request,unsigned paused,int before) {
    if (!paused) {ActionReply(request,AA_REJECTED,AA_CONTEXT,before);return;}
    if (request->operation==AA_DIVISION_OPTIONS) {
        char output[4352],temp[4352];
        int ok;
        _snprintf_s(output,sizeof(output),_TRUNCATE,"%s\\military-%lu-%016llx.json",
                    g_actionRoot,GetCurrentProcessId(),request->id);
        _snprintf_s(temp,sizeof(temp),_TRUNCATE,"%s.tmp",output);
        ok=NativeAdapter_DivisionOptions(temp,request->unit,request->id,request->world,request->revision)
            && MoveFileExA(temp,output,MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH);
        if (!ok) DeleteFileA(temp);
        ActionReply(request,AA_DONE,ok?AA_OK:AA_CONTEXT,before);
    } else {
        DivisionSpec spec;
        char name[97];
        unsigned bytes=0;
        if (!ReadDivisionSpec(request,&spec,name,&bytes)) {
            ActionReply(request,AA_REJECTED,AA_BAD_REQUEST,before);
        } else if (!NativeAdapter_DivisionSubmit(spec.unit,spec.quote,spec.world,spec.revision,
                    name,bytes,spec.entry,spec.medal,spec.maxCostRaw)) {
            ActionReply(request,AA_REJECTED,AA_CONTEXT,before);
        } else {
            g_pendingAction=*request;
            g_actionBefore=before;
        }
    }
}

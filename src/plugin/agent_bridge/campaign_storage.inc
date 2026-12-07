typedef struct {HANDLE user,saves;} CampaignDirectory;
static CampaignDirectory g_campaignDirectory={INVALID_HANDLE_VALUE,INVALID_HANDLE_VALUE};
static void CampaignDirectoryClose(CampaignDirectory* d) {
    if(d->saves!=INVALID_HANDLE_VALUE)CloseHandle(d->saves);if(d->user!=INVALID_HANDLE_VALUE)CloseHandle(d->user);
    d->user=d->saves=INVALID_HANDLE_VALUE;
}
static HANDLE CampaignDirectoryHandle(const char* path) {
    BY_HANDLE_FILE_INFORMATION info;HANDLE h=CreateFileA(path,FILE_READ_ATTRIBUTES,FILE_SHARE_READ|FILE_SHARE_WRITE,NULL,OPEN_EXISTING,FILE_FLAG_BACKUP_SEMANTICS|FILE_FLAG_OPEN_REPARSE_POINT,NULL);
    if(h==INVALID_HANDLE_VALUE)return h;
    if(!GetFileInformationByHandle(h,&info) || !(info.dwFileAttributes&FILE_ATTRIBUTE_DIRECTORY) || (info.dwFileAttributes&FILE_ATTRIBUTE_REPARSE_POINT)) {CloseHandle(h);SetLastError(ERROR_ACCESS_DENIED);return INVALID_HANDLE_VALUE;}return h;
}
static int CampaignDirectoryOpen(CampaignDirectory* d,int create) {
    char path[4352];DWORD error;d->user=d->saves=INVALID_HANDLE_VALUE;
    if(!g_actionUser[0] || _snprintf_s(path,sizeof(path),_TRUNCATE,"%s\\save games",g_actionUser)<0)return 0;
    d->user=CampaignDirectoryHandle(g_actionUser);if(d->user==INVALID_HANDLE_VALUE)return 0;
    if(create && !CreateDirectoryA(path,NULL) && GetLastError()!=ERROR_ALREADY_EXISTS){CampaignDirectoryClose(d);return 0;}
    d->saves=CampaignDirectoryHandle(path);if(d->saves!=INVALID_HANDLE_VALUE)return 1;
    error=GetLastError();CampaignDirectoryClose(d);return !create && (error==ERROR_FILE_NOT_FOUND || error==ERROR_PATH_NOT_FOUND)?2:0;
}
static int CampaignPath(unsigned slot,unsigned kind,char* path,size_t bytes) {
    char name[16];return AaCampaignName(slot,kind,name,sizeof(name)) && _snprintf_s(path,bytes,_TRUNCATE,"%s\\save games\\%s",g_actionUser,name)>=0;
}
static unsigned CampaignPublish(const char* stage,const char* final) {
    if(MoveFileExA(stage,final,MOVEFILE_WRITE_THROUGH))return AA_OK;
    return GetFileAttributesA(final)!=INVALID_FILE_ATTRIBUTES?AA_EXISTS:AA_NATIVE;
}
static unsigned CampaignSaveFile(unsigned slot) {
    char final[4352],stage[4352],lock[4352];CampaignDirectory d;BY_HANDLE_FILE_INFORMATION info;
    HANDLE reservation=INVALID_HANDLE_VALUE,pin=INVALID_HANDLE_VALUE;unsigned code=AA_CONTEXT;
    if(!CampaignPath(slot,0,final,sizeof(final)) || !CampaignPath(slot,1,stage,sizeof(stage)) || !CampaignPath(slot,2,lock,sizeof(lock)) || CampaignDirectoryOpen(&d,1)!=1)return code;
    __try {
    if(GetFileAttributesA(final)!=INVALID_FILE_ATTRIBUTES || GetFileAttributesA(stage)!=INVALID_FILE_ATTRIBUTES)code=AA_EXISTS;
    else {
        reservation=CreateFileA(lock,GENERIC_WRITE|DELETE,0,NULL,CREATE_NEW,FILE_ATTRIBUTE_TEMPORARY|FILE_FLAG_DELETE_ON_CLOSE,NULL);
        if(reservation==INVALID_HANDLE_VALUE)code=GetLastError()==ERROR_FILE_EXISTS || GetLastError()==ERROR_ALREADY_EXISTS?AA_EXISTS:AA_CONTEXT;
        else if(GetFileAttributesA(final)!=INVALID_FILE_ATTRIBUTES || GetFileAttributesA(stage)!=INVALID_FILE_ATTRIBUTES)code=AA_EXISTS;
        else if(!NativeAdapter_CampaignSave(slot))code=AA_NATIVE;
        else {
            pin=CreateFileA(stage,GENERIC_READ,FILE_SHARE_READ|FILE_SHARE_DELETE,NULL,OPEN_EXISTING,FILE_FLAG_OPEN_REPARSE_POINT,NULL);
            if(pin==INVALID_HANDLE_VALUE || !GetFileInformationByHandle(pin,&info) || (info.dwFileAttributes&(FILE_ATTRIBUTE_DIRECTORY|FILE_ATTRIBUTE_REPARSE_POINT)) || (!info.nFileSizeHigh&&!info.nFileSizeLow))code=AA_NATIVE;
            else code=CampaignPublish(stage,final);
        }
    }
    } __finally {if(pin!=INVALID_HANDLE_VALUE)CloseHandle(pin);if(reservation!=INVALID_HANDLE_VALUE)CloseHandle(reservation);CampaignDirectoryClose(&d);}
    return code;
}
typedef struct {unsigned slot,kind,attributes;ULONGLONG bytes;} CampaignEntry;
static int CampaignEntryCompare(const void* left,const void* right) {
    const CampaignEntry* a=(const CampaignEntry*)left;const CampaignEntry* b=(const CampaignEntry*)right;
    return a->slot!=b->slot?(a->slot<b->slot?-1:1):a->kind!=b->kind?(a->kind<b->kind?-1:1):0;
}
static int CampaignCatalog(const char* output) {
    CampaignDirectory d;char pattern[4352];WIN32_FIND_DATAA found;HANDLE search=INVALID_HANDLE_VALUE;FILE* f=NULL;
    CampaignEntry* entries=NULL;unsigned count=0,capacity=0,next=1,scanned=0,unique=0,last=0,i;int directory,ok=1;
    directory=CampaignDirectoryOpen(&d,0);if(!directory)return 0;
    if(directory==1) {
        if(_snprintf_s(pattern,sizeof(pattern),_TRUNCATE,"%s\\save games\\*",g_actionUser)<0)ok=0;
        else search=FindFirstFileA(pattern,&found);
        if(search==INVALID_HANDLE_VALUE && GetLastError()!=ERROR_FILE_NOT_FOUND)ok=0;
        if(search!=INVALID_HANDLE_VALUE)do {
            CampaignEntry entry;unsigned kind=0,slot=AaCampaignParse(found.cFileName,&kind);
            if(++scanned>65536){ok=0;break;}if(!slot)continue;
            if(count==capacity) {unsigned size=capacity?capacity*2:32;CampaignEntry* grown=(CampaignEntry*)realloc(entries,(size_t)size*sizeof(*entries));if(!grown){ok=0;break;}entries=grown;capacity=size;}
            entry.slot=slot;entry.kind=kind;entry.attributes=found.dwFileAttributes;entry.bytes=((ULONGLONG)found.nFileSizeHigh<<32)|found.nFileSizeLow;entries[count++]=entry;
        }while(FindNextFileA(search,&found));
        if(search!=INVALID_HANDLE_VALUE && ok && GetLastError()!=ERROR_NO_MORE_FILES)ok=0;
    }
    if(search!=INVALID_HANDLE_VALUE)FindClose(search);
    if(ok && count)qsort(entries,count,sizeof(*entries),CampaignEntryCompare);
    for(i=0;ok&&i<count;++i){if(entries[i].slot!=last){++unique;last=entries[i].slot;}if(entries[i].slot==next)++next;}
    if(ok && (fopen_s(&f,output,"wb") || !f))ok=0;
    if(ok) {
        fprintf(f,"{\"format\":\"private_bridge_ab8_v1\",\"slot_range\":{\"min\":1,\"max\":%u},\"overwrite\":false,\"atomic_publication\":true,\"listing_scope\":\"advisory_filesystem_rechecked_at_execution\",\"content_validated\":false,\"occupied_count\":%u,\"file_entry_count\":%u,\"entries_truncated\":%s,\"next_free_slot\":",AA_CAMPAIGN_MAX_SLOT,unique,count,count>256?"true":"false");
        if(next<=AA_CAMPAIGN_MAX_SLOT)fprintf(f,"%u",next);else fprintf(f,"null");fprintf(f,",\"entries\":[");
        for(i=0;i<count&&i<256;++i) {
            char name[16];const CampaignEntry* e=entries+i;AaCampaignName(e->slot,e->kind,name,sizeof(name));
            fprintf(f,"%s{\"slot\":%u,\"name\":\"%s\",\"kind\":\"%s\",\"regular_nonempty_file\":%s,\"bytes\":\"%llu\"}",i?",":"",e->slot,name,e->kind==0?"save_file":e->kind==1?"staging_file":"reservation",!(e->attributes&(FILE_ATTRIBUTE_DIRECTORY|FILE_ATTRIBUTE_REPARSE_POINT))&&e->bytes?"true":"false",e->bytes);
        }fprintf(f,"]}");if(fclose(f))ok=0;
    }
    free(entries);CampaignDirectoryClose(&d);return ok;
}

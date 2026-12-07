#pragma once
#include <stdio.h>
#include <string.h>
#define AA_CAMPAIGN_MAX_SLOT 99999999u
#define AA_CAMPAIGN_STORAGE_V1 1
static int AaCampaignName(unsigned slot,unsigned kind,char* out,size_t size) {
    int count;if(out && size)out[0]=0;
    if(!out || size<16 || slot<1 || slot>AA_CAMPAIGN_MAX_SLOT || kind>2)return 0;
    count=kind==0 && slot<=8?_snprintf_s(out,size,_TRUNCATE,"Bridge_%u.hoi4",slot):
        _snprintf_s(out,size,_TRUNCATE,kind==0?"AB%08u.hoi4":kind==1?"AT%08u.hoi4":"AL%08u.lock",slot);
    return count>0 && count<=15;
}
static unsigned AaCampaignParse(const char* name,unsigned* kind) {
    unsigned slot=0,k=0;size_t i,n;if(!name || !kind)return 0;n=strlen(name);
    if(n==13 && !_strnicmp(name,"Bridge_",7) && name[7]>='1' && name[7]<='8' && !_stricmp(name+8,".hoi4")) {*kind=0;return (unsigned)(name[7]-'0');}
    if(n!=15 || (name[0]!='A' && name[0]!='a'))return 0;
    if(name[1]=='B'||name[1]=='b')k=0;else if(name[1]=='T'||name[1]=='t')k=1;else if(name[1]=='L'||name[1]=='l')k=2;else return 0;
    if(_stricmp(name+10,k==2?".lock":".hoi4"))return 0;
    for(i=2;i<10;++i){if(name[i]<'0'||name[i]>'9')return 0;slot=slot*10+(unsigned)(name[i]-'0');}
    if(!slot || slot>AA_CAMPAIGN_MAX_SLOT || (!k && slot<=8))return 0;*kind=k;return slot;
}

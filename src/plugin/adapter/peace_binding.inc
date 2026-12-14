uint64_t MilitaryWorld();
// Normal local peace conference state and full 1.20.1.0 multi-round demands
// (take_state, puppet, liberate, force_government, take_navy, plus stackables:
// demilitarized_zone, war_reparation, resource_rights, dismantle_military_industry).
// Version-locked; no control of foreign units, date writes or forced outcomes.
enum PeaceKindTag { PK_TAKE_STATE = 0, PK_PUPPET = 1, PK_LIBERATE = 2, PK_FORCE_GOV = 3, PK_TAKE_NAVY = 4 };
static const char* const kPeaceKindNames[5] = { "take_state", "puppet", "liberate", "force_government", "take_navy" };
static const uint32_t kPeaceStackableTokens[5] = { 0x4c17u, 0x30f3u, 0x30f4u, 0x30f5u, 0x30f6u };
static const char* const kPeaceStackableNames[4] = {
    "demilitarized_zone", "war_reparation", "resource_rights", "dismantle_military_industry"
};
struct PeaceOption {
    unsigned target=0,state=0,subject=0,kindTag=0,validStackMask=0;
    uintptr_t action=0;int price=0;double navySharePct=0.0;std::string shipName;
    bool puppet=false,canStack=false,selectable=false,selected=false,other=false;
};
struct PeaceStagedRow {
    unsigned index=0,kindTag=0,target=0,state=0,subject=0;
    int price=0;unsigned char stackFlags[4]={0,0,0,0};bool canStack=false;
};
struct PeaceView {
    unsigned country=0,round=0,staged=0;uintptr_t state=0,conf=0;uint64_t id=0;
    std::vector<unsigned> winners,losers;std::vector<PeaceOption> options;
    std::vector<PeaceStagedRow> stagedRows;
    int score=0;bool pending=false,active=false,supported=false;
};
static bool PeaceCheckCanPerformPod(uintptr_t action,uintptr_t conf,const unsigned* pBidder) {
    if(!action||!conf||!pBidder)return false;
    __try {
        void** vt=*(void***)action;
        return ((unsigned char(__fastcall*)(void*,void*,const unsigned*))vt[19])((void*)action,(void*)conf,pBidder)!=0;
    } __except(EXCEPTION_EXECUTE_HANDLER) { return false; }
}
static bool PeaceActionCanStackPod(uintptr_t action) {
    if(!action)return false;
    __try {
        void** vt=*(void***)action;
        return ((unsigned char(__fastcall*)(void*))vt[15])((void*)action)!=0;
    } __except(EXCEPTION_EXECUTE_HANDLER) { return false; }
}
static bool PeaceStackableValidForActionPod(uintptr_t conf,uintptr_t action,const unsigned* pBidder,uint32_t stackTok) {
    if(!conf||!action||!pBidder||!TimeCode(A1201(kRva1201_PeaceStackableValid),12))return false;
    __try {
        uint32_t savedStack=0x4c17u;
        Read((void*)(conf+0x210u),&savedStack,4);
        *(uint32_t*)(conf+0x210u)=stackTok;
        unsigned char ok=((unsigned char(__fastcall*)(void*,void*,const unsigned*))(g_base+A1201(kRva1201_PeaceStackableValid)))((void*)conf,(void*)action,pBidder);
        *(uint32_t*)(conf+0x210u)=savedStack;
        return ok!=0;
    } __except(EXCEPTION_EXECUTE_HANDLER) { return false; }
}
static int PeaceGetPrice1201Pod(uintptr_t conf,int clickType,uintptr_t action,unsigned beneficiary,uint32_t stackTok) {
    if(!conf||!action)return -1;
    __try {
        uint32_t savedBen=0,savedStack=0x4c17u;
        Read((void*)(conf+0x208u),&savedBen,4);
        Read((void*)(conf+0x210u),&savedStack,4);
        *(uint32_t*)(conf+0x208u)=beneficiary;
        *(uint32_t*)(conf+0x210u)=stackTok;
        int p=((int(__fastcall*)(void*,int,void*))(g_base+A1201(kRva1201_PeaceGetActionPrice)))((void*)conf,clickType,(void*)action);
        *(uint32_t*)(conf+0x208u)=savedBen;
        *(uint32_t*)(conf+0x210u)=savedStack;
        return p;
    } __except(EXCEPTION_EXECUTE_HANDLER) { return -1; }
}
static bool PeaceClickAction1201Pod(uintptr_t conf,uintptr_t action,const unsigned* pBidder,int clickType,uint32_t stackTok) {
    if(!conf||!action||!pBidder)return false;
    __try {
        uint32_t savedBen=0,savedStack=0x4c17u;
        Read((void*)(conf+0x208u),&savedBen,4);
        Read((void*)(conf+0x210u),&savedStack,4);
        *(uint32_t*)(conf+0x208u)=*pBidder;
        *(uint32_t*)(conf+0x210u)=stackTok;
        ((void(__fastcall*)(void*,void*,const unsigned*,int))(g_base+A1201(kRva1201_PeaceClickAction)))((void*)conf,(void*)action,pBidder,clickType);
        *(uint32_t*)(conf+0x208u)=savedBen;
        *(uint32_t*)(conf+0x210u)=savedStack;
        return true;
    } __except(EXCEPTION_EXECUTE_HANDLER) { return false; }
}
static void PeaceReadShipNamePod(uintptr_t shipPtr,std::string& outName) {
    outName.clear();
    if(!shipPtr||!TimeCode(A1201(kRva1201_PeaceGetShipName),12))return;
    const char* s=nullptr;
    __try {
        const void* ns=((const void*(__fastcall*)(void*))(g_base+A1201(kRva1201_PeaceGetShipName)))((void*)shipPtr);
        if(ns) {
            NativeString tmp={};
            if(Read((void*)ns,&tmp,sizeof(tmp))&&tmp.size>0&&tmp.size<=120&&tmp.cap>=tmp.size&&tmp.cap<=65536) {
                s=(const char*)NativeString_Data(&tmp);
            }
        }
    } __except(EXCEPTION_EXECUTE_HANDLER) { s=nullptr; }
    if(s) {
        for(size_t i=0;i<120;++i){char c=0;if(!Read((void*)(s+i),&c,1)||!c)break;if(c>=32&&c<=126)outName.push_back(c);}
    }
}
static unsigned PeaceKindFromVtable(uintptr_t obj) {
    if(ResearchObject(obj,A1201(0x2a51790u)))return PK_PUPPET;
    if(ResearchObject(obj,A1201(0x2a51670u)))return PK_LIBERATE;
    if(ResearchObject(obj,A1201(0x2a518b0u)))return PK_FORCE_GOV;
    if(ResearchObject(obj,A1201(0x2a519d0u)))return PK_TAKE_NAVY;
    return PK_TAKE_STATE;
}
struct PeaceQuote {uint64_t world=0,revision=0,id=0;int raw=0;unsigned round=0,staged=0;bool valid=false;};
PeaceQuote g_peaceQuote;uint64_t g_peaceActionId=0;unsigned g_peaceActionRound=0;int g_peaceActionKind=0;

bool PeaceIds(uintptr_t object,unsigned offset,std::vector<unsigned>& out,unsigned maximum) {
    uintptr_t data=0;unsigned cap=0,count=0;
    if(!Ptr((void*)(object+offset),data)||!Read((void*)(object+offset+8),&cap,4)||!Read((void*)(object+offset+12),&count,4)||count>maximum||cap<count||(count&&!data))return false;
    out.resize(count);return !count||Read((void*)data,out.data(),count*sizeof(unsigned));
}
bool PeacePtrs(uintptr_t object,unsigned offset,std::vector<uintptr_t>& out,unsigned maximum) {
    uintptr_t data=0;unsigned cap=0,count=0;
    if(!Ptr((void*)(object+offset),data)||!Read((void*)(object+offset+8),&cap,4)||!Read((void*)(object+offset+12),&count,4)||count>maximum||cap<count||(count&&!data))return false;
    out.resize(count);return !count||Read((void*)data,out.data(),count*sizeof(uintptr_t));
}
bool PeaceFind(PeaceView& v) {
    unsigned country=0;uintptr_t state=0;std::vector<uintptr_t> list;
    if(!AgentVersionNew(g_sha.c_str())||ReadPlayerCountry(country)!=APC_READY||!Ptr(g_base+NativeAdapter_Symbol(NSY_GAMESTATE),state)||!ResearchObject(state,A1194(0x279f168))||!PeacePtrs(state,0x4e8,list,64))return false;
    v.country=country;v.state=state;
    for(uintptr_t conf:list) {
        unsigned char finished=0;std::vector<unsigned> winners,losers;
        if(!ResearchObject(conf,A1194(0x29cda28))||!Read((void*)(conf+0xdd),&finished,1)||finished>1||!PeaceIds(conf,0x60,winners,256)||!PeaceIds(conf,0x78,losers,256))return false;
        if(finished)continue;
        bool winner=std::find(winners.begin(),winners.end(),country)!=winners.end();
        bool loser=std::find(losers.begin(),losers.end(),country)!=losers.end();
        if(!winner&&!loser)continue;if(v.conf||winner&&loser)return false;
        v.conf=conf;v.winners=winners;v.losers=losers;v.pending=true;
    }
    if(!v.conf)return true;
    unsigned cap=0;uintptr_t selected=0;
    return Read((void*)(v.conf+8),&v.id,8)&&v.id&&Read((void*)(v.conf+0xd8),&v.round,4)&&
        Ptr((void*)(v.conf+0x1a0),selected)&&Read((void*)(v.conf+0x1a8),&cap,4)&&
        Read((void*)(v.conf+0x1ac),&v.staged,4)&&v.staged<=128&&cap>=v.staged&&(!v.staged||selected);
}
int PeacePending() {
    if(!AgentVersionNew(g_sha.c_str()))return 0;
    PeaceView v;if(!PeaceFind(v))return -1;return v.pending?1:0;
}
bool PeaceBindings() {
    if(!AgentVersionNew(g_sha.c_str())||!ResearchBindings())return false;
    DWORD conf=0,loser=0,take=0,end=0,done=0;
    if(!ResearchType(conf,".?AVCPeaceConference@@")||conf!=A1194(0x29cda28)||!ResearchType(loser,".?AVCConferenceLoserParticipant@@")||loser!=A1194(0x2a3c8b0)||
       !ResearchType(take,".?AVCTakeStateAction@@")||take!=A1194(0x2a4c7b0)||!ResearchType(end,".?AVCEndTurnPeaceConferenceCommand@@")||end!=A1194(0x2afc8c0)||
       !ResearchType(done,".?AVCDonePeaceConferenceCommand@@")||done!=A1194(0x2afc800)||ResearchFileSlot(take,18)!=A1194(0x15b6c60)||ResearchFileSlot(take,33)!=A1194(0x15bb0f0)||
       ResearchFileSlot(end,9)!=A1194(0x1ed2590)||ResearchFileSlot(end,10)!=A1194(0x1ed2300)||ResearchFileSlot(done,9)!=A1194(0x1ed23a0)||ResearchFileSlot(done,10)!=A1194(0x1ed22e0))return false;
    const DWORD functions[]={A1194(0x1a794e0),A1194(0xeace10),A1194(0xeb6490),A1194(0xeb66b0),A1194(0xeb0400),A1194(0x18f08c0),A1194(0x1ed1da0),A1194(0x1ed2590),A1194(0x22c4250),A1194(0x25a01dc),A1194(0x1ed1d70),A1194(0x1ed23a0)};
    for(DWORD fn:functions)if(!TimeCode(fn,32))return false;return g_research.queue==A1194(0x22c4250);
}
bool PeaceCollect(PeaceView& v) {
    if(!PeaceFind(v))return false;if(!v.pending)return true;
    v.supported=std::find(v.winners.begin(),v.winners.end(),v.country)!=v.winners.end();
    if(!v.supported)return true;if(!PeaceBindings())return false;
    v.active=((unsigned char (__fastcall*)(void*,const unsigned*))(g_base+A1194(0x18f08c0)))((void*)v.conf,&v.country)!=0;
    if(v.active) {v.score=((int (__fastcall*)(void*))(g_base+A1194(0xeace10)))((void*)v.conf);if(v.score<0||v.score>100000000)return false;}
    std::vector<uintptr_t> losers;if(!PeacePtrs(v.conf,0x110,losers,256))return false;
    for(uintptr_t loser:losers) {
        unsigned target=0;uintptr_t parent=0;std::vector<uintptr_t> actions;
        if(!ResearchObject(loser,A1194(0x2a3c8b0))||!Ptr((void*)(loser+8),parent)||parent!=v.conf||!Read((void*)(loser+0x10),&target,4)||
           std::find(v.losers.begin(),v.losers.end(),target)==v.losers.end()||!PeacePtrs(loser,0x38,actions,4096))return false;
        for(uintptr_t action:actions) {
            PeaceOption x;unsigned actual=0,kind=0;
            if(v.options.size()>=4096||!ResearchObject(action,A1194(0x2a4c7b0))||!Read((void*)(action+0x34),&actual,4)||actual!=target||
               !Read((void*)(action+0x48),&x.state,4)||!x.state||!Read((void*)(action+0x3c),&kind,4))return false;
            x.target=target;x.action=action;
            if(v.active) {
                uintptr_t existing=(uintptr_t)((void* (__fastcall*)(void*,void*))(g_base+A1194(0xeb6490)))((void*)v.conf,(void*)action);
                uintptr_t other=(uintptr_t)((void* (__fastcall*)(void*,const unsigned*,void*))(g_base+A1194(0xeb66b0)))((void*)v.conf,&v.country,(void*)action);
                x.selected=existing!=0;x.other=other!=0;
                if(!x.selected&&kind==0) {
                    x.price=((int (__fastcall*)(void*,int,void*))(g_base+A1194(0x1a794e0)))((void*)v.conf,0,(void*)action);
                    x.selectable=!x.other&&x.price>=0&&x.price<=v.score;
                }
            }
            v.options.push_back(x);
        }
        if(AgentVersion120x(g_sha.c_str())) {
            struct ExtraSpec { unsigned off; DWORD vt; unsigned kindTag; bool isNavy; };
            const ExtraSpec kExtras[4] = {
                {0x68u, A1201(0x2a51790u), PK_PUPPET, false},
                {0x50u, A1201(0x2a51670u), PK_LIBERATE, false},
                {0x80u, A1201(0x2a518b0u), PK_FORCE_GOV, false},
                {0x98u, A1201(0x2a519d0u), PK_TAKE_NAVY, true},
            };
            for(const auto& es : kExtras) {
                std::vector<uintptr_t> extActions;
                if(!PeacePtrs(loser,es.off,extActions,4096))continue;
                for(uintptr_t action:extActions) {
                    if(v.options.size()>=4096||!ResearchObject(action,es.vt))continue;
                    PeaceOption x;unsigned actual=0,kind=0;
                    if(!Read((void*)(action+0x34),&actual,4)||actual!=target||!Read((void*)(action+0x3c),&kind,4))continue;
                    x.target=target;x.action=action;x.kindTag=es.kindTag;x.puppet=(es.kindTag==PK_PUPPET);
                    if(es.isNavy) {
                        uintptr_t shipPtr=0;int64_t shareRaw=0;
                        Ptr((void*)(action+0x48u),shipPtr);
                        Read((void*)(action+0x50u),&shareRaw,8);
                        x.navySharePct=(double)shareRaw/1000.0;
                        if(shipPtr) {
                            Read((void*)(shipPtr+8),&x.state,4); // ship CId low 32-bit as identifier
                            PeaceReadShipNamePod(shipPtr,x.shipName);
                        }
                    } else {
                        unsigned subj=0;
                        if(!Read((void*)(action+0x48u),&x.state,4)||!x.state)continue;
                        Read((void*)(action+0x50u),&subj,4);
                        x.subject=subj;
                        // Keep legacy puppet filter backward-compatible while still exposing other liberated/subject tags
                        if(es.kindTag==PK_PUPPET&&subj!=target)continue;
                    }
                    x.canStack=PeaceActionCanStackPod(action);
                    if(v.active) {
                        uintptr_t existing=(uintptr_t)((void* (__fastcall*)(void*,void*))(g_base+A1201(kRva1201_PeaceFindExistingBid)))((void*)v.conf,(void*)action);
                        uintptr_t other=(uintptr_t)((void* (__fastcall*)(void*,const unsigned*,void*))(g_base+A1201(kRva1201_PeaceFindOtherBid)))((void*)v.conf,&v.country,(void*)action);
                        x.selected=existing!=0;x.other=other!=0;
                        if(!x.selected&&kind==0&&PeaceCheckCanPerformPod(action,v.conf,&v.country)) {
                            x.price=PeaceGetPrice1201Pod(v.conf,0,action,v.country,0x4c17u);
                            x.selectable=!x.other&&x.price>=0&&x.price<=v.score;
                            if(x.canStack&&x.selectable) {
                                for(unsigned si=0;si<4;++si) {
                                    if(PeaceStackableValidForActionPod(v.conf,action,&v.country,kPeaceStackableTokens[si+1])) {
                                        x.validStackMask|=(1u<<si);
                                    }
                                }
                            }
                        }
                    }
                    v.options.push_back(std::move(x));
                }
            }
        }
    }
    if(AgentVersion120x(g_sha.c_str())&&v.staged>0) {
        std::vector<uintptr_t> stg;
        if(PeacePtrs(v.conf,0x1a0u,stg,128)) {
            for(size_t i=0;i<stg.size();++i) {
                uintptr_t a=stg[i];
                if(!a)continue;
                PeaceStagedRow sr;sr.index=(unsigned)i+1;sr.kindTag=PeaceKindFromVtable(a);
                Read((void*)(a+0x34u),&sr.target,4);
                Read((void*)(a+0x40u),&sr.price,4);
                sr.canStack=PeaceActionCanStackPod(a);
                if(sr.kindTag!=PK_TAKE_NAVY) {
                    Read((void*)(a+0x48u),&sr.state,4);
                    Read((void*)(a+0x4cu),sr.stackFlags,4);
                    if(sr.kindTag!=PK_TAKE_STATE)Read((void*)(a+0x50u),&sr.subject,4);
                }
                v.stagedRows.push_back(sr);
            }
        }
    }
    return true;
}
void PeaceWrite(FILE* f,const PeaceView& v,bool available) {
    if(!available){fprintf(f,"{\"available\":false,\"pending\":false,\"reason\":\"PEACE_CONTEXT_OR_BUILD_UNAVAILABLE\"}");return;}
    bool extSup=AgentVersion120x(g_sha.c_str());
    fprintf(f,"{\"available\":true,\"pending\":%s,\"complete\":%s,\"capability_catalog_version\":1,\"scope\":\"%s\",\"supported_actions\":[\"peace.select_take_state\",%s\"peace.submit\",\"peace.done\"]",
            v.pending?"true":"false",v.supported?"true":"false",
            extSup?"winner_full_bba_multi_round":"winner_take_state_multi_round",
            extSup?"\"peace.select_puppet\",\"peace.select_action\",\"peace.pass\",":"");
    if(v.pending){fprintf(f,",\"conference_id\":\"%016llx\",\"country_id\":%u,\"can_act\":%s,\"round\":%u,\"score_available\":%d,\"selected_count\":%u,\"can_submit\":%s,\"can_done\":%s,\"winners\":[",(unsigned long long)v.id,v.country,v.active?"true":"false",v.round,v.score,v.staged,v.supported&&v.active&&v.staged?"true":"false",v.supported&&v.active&&!v.staged?"true":"false");
      for(size_t i=0;i<v.winners.size();++i)fprintf(f,"%s%u",i?",":"",v.winners[i]);fprintf(f,"],\"losers\":[");
      for(size_t i=0;i<v.losers.size();++i)fprintf(f,"%s%u",i?",":"",v.losers[i]);fprintf(f,"],\"options\":[");
      for(size_t i=0;i<v.options.size();++i){
        const auto& x=v.options[i];
        const char* kName=(x.kindTag<5)?kPeaceKindNames[x.kindTag]:"take_state";
        fprintf(f,"%s{\"option_index\":%u,\"type\":\"%s\",\"target_country\":%u,\"state_id\":%u,\"price\":%d,\"selectable\":%s,\"already_selected\":%s,\"conflict_or_other\":%s",
                i?",":"",(unsigned)i+1,kName,x.target,x.state,x.price,x.selectable?"true":"false",x.selected?"true":"false",x.other?"true":"false");
        if(x.subject)fprintf(f,",\"subject_country\":%u",x.subject);
        if(x.kindTag==PK_TAKE_NAVY){fprintf(f,",\"navy_share_pct\":%.2f,\"ship_name\":",x.navySharePct);ResearchJsonString(f,x.shipName);}
        if(x.canStack){
            fprintf(f,",\"can_stackables\":true,\"valid_stackables\":[");
            bool fs=true;
            for(unsigned si=0;si<4;++si){if(x.validStackMask&(1u<<si)){fprintf(f,"%s\"%s\"",fs?"":",",kPeaceStackableNames[si]);fs=false;}}
            fprintf(f,"]");
        }
        fprintf(f,"}");
      }
      fprintf(f,"]");
      if(extSup){
          fprintf(f,",\"staged_actions\":[");
          for(size_t i=0;i<v.stagedRows.size();++i){
              const auto& sr=v.stagedRows[i];
              fprintf(f,"%s{\"staged_index\":%u,\"type\":\"%s\",\"target_country\":%u,\"state_id\":%u,\"price\":%d,\"can_stackables\":%s,\"stackables\":[",
                      i?",":"",sr.index,(sr.kindTag<5)?kPeaceKindNames[sr.kindTag]:"take_state",sr.target,sr.state,sr.price,sr.canStack?"true":"false");
              bool fs=true;
              for(unsigned si=0;si<4;++si){if(sr.stackFlags[si]){fprintf(f,"%s\"%s\"",fs?"":",",kPeaceStackableNames[si]);fs=false;}}
              fprintf(f,"]}");
          }
          fprintf(f,"]");
      }
    }
    fprintf(f,"}");
}
void PeaceBind(const PeaceView& v,uint64_t world,uint64_t revision) {
    int raw=0;g_peaceQuote.valid=false;if(!v.pending||!v.supported||!Read((void*)(v.state+NativeAdapter_Field(NFL_GD_RAW)),&raw,4))return;
    g_peaceQuote={world,revision,v.id,raw,v.round,v.staged,true};
}
bool PeaceQuoted(PeaceView& v,uint64_t world,uint64_t revision) {
    int raw=0;return g_peaceQuote.valid&&PeaceCollect(v)&&v.pending&&v.supported&&v.active&&v.id==g_peaceQuote.id&&
      world==g_peaceQuote.world&&world==MilitaryWorld()&&revision==g_peaceQuote.revision&&v.round==g_peaceQuote.round&&v.staged==g_peaceQuote.staged&&
      Read((void*)(v.state+NativeAdapter_Field(NFL_GD_RAW)),&raw,4)&&raw==g_peaceQuote.raw;
}
bool PeaceSignature(uint64_t& hash) {
    if(!AgentVersionNew(g_sha.c_str()))return true;PeaceView v;if(!PeaceFind(v))return false;
    const uint64_t values[]={v.pending?1ull:0ull,v.id,v.round,v.staged,(uint64_t)v.winners.size(),(uint64_t)v.losers.size()};
    for(uint64_t n:values){hash^=n;hash*=1099511628211ull;}return true;
}
int PeaceSelect(unsigned target,unsigned state,uint64_t world,uint64_t revision) {
    PeaceView v;if(!target||!state||!PeaceQuoted(v,world,revision))return 0;const PeaceOption* chosen=nullptr;
    for(const auto& x:v.options)if(x.kindTag==PK_TAKE_STATE&&x.target==target&&x.state==state&&x.selectable){if(chosen)return 0;chosen=&x;}
    if(!chosen)return 0;unsigned before=v.staged;
    if(AgentVersion120x(g_sha.c_str())) {
        if(!PeaceClickAction1201Pod(v.conf,chosen->action,&v.country,0,0x4c17u))return 0;
    } else {
        ((void (__fastcall*)(void*,void*,const unsigned*,int))(g_base+A1194(0xeb0400)))((void*)v.conf,(void*)chosen->action,&v.country,0);
    }
    g_peaceQuote.valid=false;
    uintptr_t data=0,item=0;unsigned after=0,owner=0,loser=0,id=0;
    if(!Read((void*)(v.conf+0x1ac),&after,4)||after!=before+1||!Ptr((void*)(v.conf+0x1a0),data)||!Ptr((void*)(data+before*8),item)||
       !ResearchObject(item,A1194(0x2a4c7b0))||!Read((void*)(item+0x30),&owner,4)||owner!=v.country||!Read((void*)(item+0x34),&loser,4)||loser!=target||!Read((void*)(item+0x48),&id,4)||id!=state)return -1;
    return 1;
}
int PeaceSelectPuppet(unsigned target,unsigned state,uint64_t world,uint64_t revision) {
    if(!AgentVersion120x(g_sha.c_str()))return 0;
    PeaceView v;if(!target||!state||!PeaceQuoted(v,world,revision))return 0;const PeaceOption* chosen=nullptr;
    for(const auto& x:v.options)if(x.kindTag==PK_PUPPET&&x.target==target&&x.state==state&&x.selectable){if(chosen)return 0;chosen=&x;}
    if(!chosen)return 0;unsigned before=v.staged;
    if(!PeaceClickAction1201Pod(v.conf,chosen->action,&v.country,0,0x4c17u))return 0;
    g_peaceQuote.valid=false;
    uintptr_t data=0,item=0;unsigned after=0,owner=0,loser=0,id=0,subj=0;
    if(!Read((void*)(v.conf+0x1ac),&after,4)||after!=before+1||!Ptr((void*)(v.conf+0x1a0),data)||!Ptr((void*)(data+before*8),item)||
       !ResearchObject(item,A1201(0x2a51790u))||!Read((void*)(item+0x30),&owner,4)||owner!=v.country||!Read((void*)(item+0x34),&loser,4)||loser!=target||!Read((void*)(item+0x48),&id,4)||id!=state||!Read((void*)(item+0x50),&subj,4)||subj!=target)return -1;
    return 1;
}
// Universal 1.20.1.0 peace demand & stackable selector (opcode 123):
// - param in 1..options.size(): select options[param-1] with optional stackable (0=none, 1=dmz, 2=war_rep, 3=res_rights, 4=dismantle)
// - param = (0x10000 | staged_index): apply stackable (0..4) onto already-staged Puppet/ForceGov action in conf+0x1a0
int PeaceSelectAction(unsigned param,unsigned stackableCode,uint64_t world,uint64_t revision) {
    if(!AgentVersion120x(g_sha.c_str())||stackableCode>4u)return 0;
    PeaceView v;if(!param||!PeaceQuoted(v,world,revision))return 0;
    uint32_t stackTok=kPeaceStackableTokens[stackableCode];
    if(param&0x10000u) {
        unsigned stIdx=(param&0xffffu);
        std::vector<uintptr_t> stg;
        if(!stIdx||!PeacePtrs(v.conf,0x1a0u,stg,128)||stIdx>stg.size())return 0;
        uintptr_t item=stg[stIdx-1];
        if(!item||!PeaceActionCanStackPod(item))return 0;
        if(stackableCode>0) {
            if(!PeaceStackableValidForActionPod(v.conf,item,&v.country,stackTok))return 0;
            int delta=PeaceGetPrice1201Pod(v.conf,2,item,v.country,stackTok);
            if(delta<0||delta>v.score)return 0;
        }
        if(!PeaceClickAction1201Pod(v.conf,item,&v.country,2,stackTok))return 0;
        g_peaceQuote.valid=false;
        if(stackableCode>0) {
            unsigned char flag=0;
            if(!Read((void*)(item+0x4cu+(stackableCode-1u)),&flag,1)||!flag)return -1;
        }
        return 1;
    }
    if(param>v.options.size())return 0;
    const PeaceOption& opt=v.options[param-1];
    if(!opt.selectable)return 0;
    if(stackableCode>0) {
        if(!opt.canStack||(opt.validStackMask&(1u<<(stackableCode-1u)))==0)return 0;
        int fullPrice=PeaceGetPrice1201Pod(v.conf,0,opt.action,v.country,stackTok);
        if(fullPrice<0||fullPrice>v.score)return 0;
    }
    unsigned before=v.staged;
    if(!PeaceClickAction1201Pod(v.conf,opt.action,&v.country,0,stackTok))return 0;
    g_peaceQuote.valid=false;
    unsigned after=0;
    if(!Read((void*)(v.conf+0x1acu),&after,4)||after!=before+1)return -1;
    return 1;
}
void* PeaceCommand(const PeaceView& v,bool done) {
    void* memory=((void* (__fastcall*)(size_t))(g_base+A1194(0x25a01dc)))(done?0x30:0x38);if(!memory)return nullptr;
    void* command=done?((void* (__fastcall*)(void*,const unsigned*))(g_base+A1194(0x1ed1d70)))(memory,&v.country):
      ((void* (__fastcall*)(void*,const unsigned*,void*,void*))(g_base+A1194(0x1ed1da0)))(memory,&v.country,(void*)(v.conf+0x1a0),(void*)(v.conf+0x1b8));
    unsigned owner=0;DWORD table=done?A1194(0x2afc800):A1194(0x2afc8c0);
    if(command!=memory||!ResearchObject((uintptr_t)command,table)||!Read((BYTE*)command+0x28,&owner,4)||owner!=v.country){if(command==memory)ConstructionRelease(command);return nullptr;}return command;
}
int PeaceEnqueue(bool done,uint64_t world,uint64_t revision) {
    PeaceView v;if(!PeaceQuoted(v,world,revision)||(done?v.staged!=0:v.staged==0))return 0;
    void* command=PeaceCommand(v,done);if(!command)return 0;
    g_peaceActionId=v.id;g_peaceActionRound=v.round;g_peaceActionKind=done?2:1;g_peaceQuote.valid=false;
    return ExerciseSubmit(command,done?A1194(0x2afc800):A1194(0x2afc8c0),done?A1194(0x1ed23a0):A1194(0x1ed2590));
}
int PeaceCompleted(bool done) {
    if(g_peaceActionKind!=(done?2:1)||!g_peaceActionId)return -1;PeaceView v;if(!PeaceFind(v))return -1;
    if(done)return !v.pending||v.id!=g_peaceActionId?1:0;
    if(!v.pending||v.id!=g_peaceActionId)return 1;return v.staged==0&&v.round>g_peaceActionRound?1:0;
}
int PeacePassEnqueue(uint64_t world,uint64_t revision) {
    if(!AgentVersion120x(g_sha.c_str())||!TimeCode(A1201(kRva1201_PeacePassCmdCtor),12)||!TimeCode(A1201(0x1ed6160u),12))return 0;
    PeaceView v;if(!PeaceQuoted(v,world,revision)||v.staged!=0)return 0;
    void* mem=((void* (__fastcall*)(size_t))(g_base+A1201(kRva1201_OperatorNew)))(0x30u);if(!mem)return 0;
    void* cmd=((void* (__fastcall*)(void*,const unsigned*))(g_base+A1201(kRva1201_PeacePassCmdCtor)))(mem,&v.country);
    unsigned owner=0;
    if(cmd!=mem||!ResearchObject((uintptr_t)cmd,A1201(0x2b014d0u))||!Read((BYTE*)cmd+0x28u,&owner,4)||owner!=v.country){ConstructionRelease(cmd);return 0;}
    g_peaceActionId=v.id;g_peaceActionRound=v.round;g_peaceActionKind=3;g_peaceQuote.valid=false;
    return ExerciseSubmit(cmd,A1201(0x2b014d0u),A1201(0x1ed6160u));
}
int PeacePassCompleted() {
    if(g_peaceActionKind!=3||!g_peaceActionId)return -1;PeaceView v;if(!PeaceFind(v))return -1;
    if(!v.pending||v.id!=g_peaceActionId)return 1;
    return v.round>g_peaceActionRound?1:0;
}

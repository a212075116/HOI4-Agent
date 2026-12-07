#include "trade_contract_math.h"
#include "trade_math.h"
struct TradeOffer {unsigned id=0,seller=0,token=0,units=0,step=0,cost=0;long long maximum=0,perFactory=0;uintptr_t resource=0;std::string tag,name;};
static std::map<unsigned,TradeOffer> g_tradeOffers,g_tradeContracts;
static uintptr_t g_tradeBuyer=0;
static int g_tradeDate=0;
static unsigned g_tradePartners=0,g_tradePositiveMax=0;
static unsigned g_tradeSentId=0,g_tradeSentUnits=0,g_tradeSentCost=0;
bool TradeBindings() {
    DWORD command=0,resource=0;
    return AgentVersionSupported(g_sha.c_str())&&ConstructionBindings()&&ResearchType(command,".?AVCCreateTradeCommand@@")&&command==A3(0x2a49150,0x2a5f388)&&
        ResearchType(resource,".?AVCStrategicResource@@")&&resource==A3(0x2951508,0x29ce150)&&
        (AgentVersionNew(g_sha.c_str())?TimeCode(A1194(0x16da0d0)):TimeCode(0x1ba52e0,70))&&TimeCode(A3(0x1ba53d0,0x16da5a0))&&TimeCode(A3(0x1ba56d0,0x16dabf0))&&TimeCode(A3(0x1ba54b0,0x16da8a0))&&
        TimeCode(A3(0xcad5a0,0xd0c900))&&TimeCode(A3(0xca8160,0xd07480))&&TimeCode(A3(0xca7cd0,0xd06ff0))&&TimeCode(A3(0xe68350,0xed9640))&&
        TimeCode(A3(0x700120,0x747fb0),36)&&TimeCode(A3(0x700570,0x748400))&&TimeCode(A3(0xd258d0,0xd87200),12)&&TimeCode(A3(0x6ec770,0x734340))&&TimeCode(A3(0xbb5490,0xc08790))&&TimeCode(A3(0xcb0e30,0xd10330))&&TimeCode(A3(0xca81f0,0xd07510))&&TimeCode(A3(0xac1f80,0xb13f70),9);
}
bool TradeManageBindings(){return TradeBindings()&&TimeCode(A3(0xcb5d60,0xd15640))&&TimeCode(A3(0xcbba40,0xd1b3c0));}
uintptr_t TradeResource(unsigned token) {
    uintptr_t db=0;DWORD type=0;if(!Ptr(g_base+A3(0x332f088,0x33dd4d0),db)||!ResearchType(type,".?AVCStrategicResourceDatabase@@"))return 0;
    if(!ResearchObject(db,type)&&!ResearchObject(db,A3(0x2943ae8,0x29c0e38)))return 0;
    uintptr_t resource=(uintptr_t)((void* (__fastcall*)(void*,unsigned))(g_base+A3(0xac1f80,0xb13f70)))((void*)db,token);
    return ResearchObject(resource,A3(0x2951508,0x29ce150))?resource:0;
}
uintptr_t TradeCountry(unsigned id) {return (uintptr_t)((void* (__fastcall*)(unsigned*))(g_base+g_research.country))(&id);}
bool TradeTag(const ResearchView& view,unsigned id,std::string& tag) {
    uintptr_t names=0;NativeString text={};
    if(!Ptr((void*)(view.state+0x358),names)||!Read((void*)(names+id*32),&text,sizeof(text))||text.size!=3||text.cap<3)return false;
    tag.resize(3);return Read(NativeString_Data(&text),tag.data(),3);
}
uintptr_t TradeExisting(const ConstructionView& view,uintptr_t seller,uintptr_t resource) {
    if(!seller||!resource)return 0;
    uintptr_t resources=0;if(!Ptr((void*)(view.own.owner+0x11f8),resources))return 0;
    return (uintptr_t)((void* (__fastcall*)(void*,void*,void*))(g_base+A3(0xcb0e30,0xd10330)))((void*)resources,(void*)(seller+8),(void*)resource);
}
struct TradeRef {unsigned id,index;};
TradeRef TradeIndexed(unsigned id){TradeRef value={id,0};value.index=((unsigned (__fastcall*)(void*))(g_base+(AgentVersionNew(g_sha.c_str())?A1194(0xc08790):A3(0xbb5490,0xc08790))))(&value.id);return value;}
bool TradePartner(const ConstructionView& view,uintptr_t seller) {
    TradeRef buyer=TradeIndexed(view.own.country);if(buyer.index>4095)return false;
    if(!seller||seller==view.own.owner||!((unsigned char (__fastcall*)(void*))(g_base+A3(0x700120,0x747fb0)))((void*)seller))return false;
    if(((unsigned char (__fastcall*)(void*,void*))(g_base+A3(0x700570,0x748400)))((void*)seller,&buyer))return false;
    uintptr_t relations=0,data=0,relation=0;unsigned index=((unsigned (__fastcall*)(void*))(g_base+A3(0xbb5490,0xc08790)))((void*)(seller+8));
    if(index>4095||!Ptr((void*)(view.own.owner+0xf88),relations)||!Ptr((void*)(relations+8),data)||!Ptr((void*)(data+index*8),relation))return false;
    if(relation){uintptr_t block=0;if(((unsigned char (__fastcall*)(void*))(g_base+A3(0xd258d0,0xd87200)))((void*)relation)||!Ptr((void*)(relation+0x268),block)||block)return false;}
    long long influence=0;((void* (__fastcall*)(void*,long long*,void*))(g_base+A3(0x6ec770,0x734340)))((void*)seller,&influence,&buyer);
    return influence>0;
}
int TradeCost(const ConstructionView& view,uintptr_t seller,uintptr_t resource,unsigned units) {
    TradeRef buyer=TradeIndexed(view.own.country),partner=TradeIndexed(*(unsigned*)(seller+8));if(buyer.index>4095||partner.index>4095)return -1;
    long long cost=0;((void* (__fastcall*)(long long*,void*,void*,void*,long long))(g_base+A3(0xca8160,0xd07480)))(&cost,(void*)resource,&buyer,&partner,(long long)units*100000);
    return cost<0||cost>100000000000ll?-1:(int)((cost+99999)/100000);
}
bool TradeQuote(const ConstructionView& view,unsigned sellerId,uintptr_t resource,unsigned token,TradeOffer& q,bool update=false) {
    uintptr_t seller=TradeCountry(sellerId),resources=0;unsigned actual=0;
    if(!seller||!Read((void*)(seller+8),&actual,4)||actual!=sellerId||!TradePartner(view,seller)||(!update&&TradeExisting(view,seller,resource))||!Ptr((void*)(seller+0x11f8),resources))return false;
    TradeRef buyer=TradeIndexed(view.own.country),partner=TradeIndexed(sellerId);if(buyer.index>4095||partner.index>4095)return false;
    long long maximum=0,existing=0,perFactory=0;
    ((void (__fastcall*)(void*,void*,void*,long long*,long long*,void*))(g_base+A3(0xcad5a0,0xd0c900)))((void*)resources,&buyer,(void*)resource,&maximum,&existing,nullptr);
    ((void* (__fastcall*)(long long*,void*,void*,void*,unsigned))(g_base+A3(0xca7cd0,0xd06ff0)))(&perFactory,(void*)resource,&buyer,&partner,1);
    if(maximum>0)++g_tradePositiveMax;
    if(maximum<100000||maximum>100000000000ll||(!update&&existing)||perFactory<=0||perFactory>100000000000ll||!sellerId||sellerId>32767||!token||token>65535)return false;
    q.id=TradeQuoteIdentity(sellerId,token);q.seller=sellerId;q.token=token;q.resource=resource;q.maximum=maximum;q.perFactory=perFactory;
    q.step=(unsigned)(std::max)(1ll,perFactory/100000);q.units=(unsigned)(std::min)(maximum/100000,(long long)q.step);
    int cost=TradeCost(view,seller,resource,q.units);int budget=((int (__fastcall*)(void*))(g_base+A3(0xe68350,0xed9640)))((void*)view.production);
    if(update){uintptr_t previous=TradeExisting(view,seller,resource);unsigned previousCost=0;if(!previous||!Read((void*)(previous+0xe0),&previousCost,4)||previousCost>1000000)return false;budget+=(int)previousCost;}
    if(cost<0||cost>budget||!TradeTag(view.own,sellerId,q.tag)||!ConstructionName(token,q.name))return false;q.cost=(unsigned)cost;return true;
}
bool TradeCatalog(const ConstructionView& view,std::vector<TradeOffer>& offers,bool& complete) {
    complete=true;uintptr_t countries=0;unsigned count=0;
    if(!TradeBindings()||!Ptr((void*)(view.own.state+0x310),countries)||!Read((void*)(view.own.state+0x31c),&count,4)||count>4096)return false;
    // Resolve resource definitions through the same native resource-token lookup as production.
    std::vector<ResourceRow> rows;if(!CountryResourcesRead(view,rows))return false;
    g_tradePartners=0;g_tradePositiveMax=0;g_tradeOffers.clear();g_tradeBuyer=view.own.owner;Read((void*)(view.own.state+0x468),&g_tradeDate,4);
    std::vector<std::pair<unsigned,uintptr_t>> definitions;for(const auto& row:rows){if(row.token>65535){complete=false;continue;}uintptr_t resource=TradeResource(row.token);if(!resource)return false;definitions.push_back({row.token,resource});}
    for(unsigned i=0;i<count;++i){uintptr_t seller=0;unsigned id=0;if(!Ptr((void*)(countries+i*8),seller))return false;if(!seller||!Read((void*)(seller+8),&id,4)||id==view.own.country)continue;if(id>32767){complete=false;continue;}
        if(!TradePartner(view,seller))continue;++g_tradePartners;
        for(const auto& row:definitions){uintptr_t resource=row.second;TradeOffer offer;
            if(!resource||!TradeQuote(view,id,resource,row.first,offer))continue;
            if(offers.size()>=512){complete=false;return true;}offers.push_back(offer);g_tradeOffers.emplace(offer.id,offer);}
    }
    return true;
}
void TradeJson(FILE* f,const ConstructionView& view) {
    g_tradeContracts.clear();
    std::vector<TradeOffer> offers;bool complete=false;
    if(!TradeCatalog(view,offers,complete)){fprintf(f,",\"trade\":{\"available\":false,\"reason\":\"TRADE_BINDING_OR_CATALOG_UNAVAILABLE\"}");return;}
    fprintf(f,",\"trade\":{\"eligible_partner_count\":%u,\"positive_maximum_count\":%u,\"available\":true,\"scope\":\"create_modify_cancel_import_contracts\",\"catalog_complete\":%s,\"catalog_limit\":512,\"offers\":[",g_tradePartners,g_tradePositiveMax,complete?"true":"false");
    bool first=true;for(const auto& q:offers){fprintf(f,"%s{\"id\":%u,\"seller_id\":%u,\"seller_tag\":",first?"":",",q.id,q.seller);ResearchJsonString(f,q.tag);fprintf(f,",\"resource_type\":%u,\"resource\":",q.token);ResearchJsonString(f,q.name);
        fprintf(f,",\"suggested_units\":%u,\"unit_step\":%u,\"maximum_units\":%lld,\"factory_cost_for_suggestion\":%u,\"per_factory_raw\":\"%lld\",\"quote_scale\":100000}",q.units,q.step,q.maximum/100000,q.cost,q.perFactory);first=false;}
    fprintf(f,"],\"contracts\":[");
    uintptr_t countryResources=0,data=0;unsigned count=0;bool valid=Ptr((void*)(view.own.owner+0x11f8),countryResources)&&Ptr((void*)(countryResources+0x740),data)&&Read((void*)(countryResources+0x74c),&count,4)&&count<=512;
    bool firstContract=true;
    for(unsigned i=0;valid&&i<count;++i){uintptr_t contract=0,origin=0,resource=0;unsigned seller=0,buyer=0,token=0,requested=0,allocated=0;long long desired=0;std::string tag,name;
        if(!Ptr((void*)(data+i*8),contract)||!ResearchObject(contract,A3(0x295c410,0x29d8e60))||!Ptr((void*)(contract+0x80),origin)||!Read((void*)(origin+0x20),&seller,4)||
           !Read((void*)(contract+0x88),&buyer,4)||buyer!=view.own.country||!Ptr((void*)(contract+0x90),resource)||!ResearchObject(resource,A3(0x2951508,0x29ce150))||
           !Read((void*)(resource+8),&token,4)||!Read((void*)(contract+0xe0),&requested,4)||!Read((void*)(contract+0xe4),&allocated,4)||
           !TradeTag(view.own,seller,tag)||!ConstructionName(token,name)){valid=false;break;}
        ((void* (__fastcall*)(void*,long long*))(g_base+A3(0xca81f0,0xd07510)))((void*)contract,&desired);
        unsigned id=TradeQuoteIdentity(seller,token);TradeOffer stored;stored.id=id;stored.seller=seller;stored.token=token;stored.resource=resource;
        TradeOffer modification;bool canModify=TradeQuote(view,seller,resource,token,modification,true);
        if(canModify)stored=modification;if(id)g_tradeContracts[id]=stored;
        fprintf(f,"%s{\"id\":%u,\"seller_id\":%u,\"seller_tag\":",firstContract?"":",",id,seller);ResearchJsonString(f,tag);fprintf(f,",\"resource_type\":%u,\"resource\":",token);ResearchJsonString(f,name);
        fprintf(f,",\"requested_factories\":%u,\"allocated_factories\":%u,\"desired_resource_raw\":\"%lld\",\"cancel_available\":%s,\"modify_available\":%s,\"unit_step\":%u,\"maximum_units\":%lld,\"delivery_per_contract_available\":false}",requested,allocated,desired,id?"true":"false",canModify?"true":"false",canModify?modification.step:0,canModify?modification.maximum/100000:0);firstContract=false;
    }
    fprintf(f,"],\"contracts_complete\":%s}",valid?"true":"false");
}
int TradeSubmit(const ConstructionView& view,unsigned id,unsigned units,uintptr_t resource,uintptr_t seller,unsigned cost) {
    void* command=((void* (__fastcall*)())(g_base+A3(0x1ba53d0,0x16da5a0)))();if(!command)return 0;
    if(!ResearchObject((uintptr_t)command,A3(0x2a49150,0x2a5f388))){ConstructionRelease(command);return 0;}
    if(AgentVersionNew(g_sha.c_str())) {BYTE* cb=(BYTE*)command;*(unsigned*)(cb+0x28)=view.own.country;*(unsigned*)(cb+0x2c)=*(unsigned*)(seller+8);*(uintptr_t*)(cb+0x30)=resource;*(unsigned*)(cb+0x38)=units;}
    else ((void* (__fastcall*)(void*,void*,void*,void*,unsigned))(g_base+0x1ba52e0))(command,(void*)(view.own.owner+8),(void*)(seller+8),(void*)resource,units);
    if(!((unsigned char (__fastcall*)(void*,void*))(g_base+A3(0x1ba56d0,0x16dabf0)))(command,nullptr)){ConstructionRelease(command);return 0;}
    uintptr_t app=0;if(!Ptr(g_base+NativeAdapter_Symbol(NSY_APP),app)){ConstructionRelease(command);return 0;}
    void* client=((void* (__fastcall*)(void*))(*(void***)app)[17])((void*)app);if(!client){ConstructionRelease(command);return 0;}
    g_tradeSentId=id;g_tradeSentUnits=units;g_tradeSentCost=(unsigned)cost;
    return ((unsigned char (__fastcall*)(void*,void*,unsigned char))(g_base+g_research.queue))(client,command,0)?1:0;
}
int TradeImport(unsigned id,unsigned units) {
    ConstructionView view;int raw=0;auto old=g_tradeOffers.find(id);
    if(!units||units>1000000||old==g_tradeOffers.end()||!ConstructionCurrent(view)||!NativeAdapter_TimeCanControl()||!TradeBindings()||
       view.own.owner!=g_tradeBuyer||!Read((void*)(view.own.state+0x468),&raw,4)||raw!=g_tradeDate)return 0;
    TradeOffer current;if(!TradeQuote(view,old->second.seller,old->second.resource,old->second.token,current)||current.perFactory!=old->second.perFactory||
       units>(unsigned)(current.maximum/100000)||(units%current.step && units!=(unsigned)(current.maximum/100000)))return 0;
    uintptr_t seller=TradeCountry(current.seller);int cost=TradeCost(view,seller,current.resource,units),budget=((int (__fastcall*)(void*))(g_base+A3(0xe68350,0xed9640)))((void*)view.production);
    if(!TradeRequestValid(units,current.step,current.maximum,cost,budget))return 0;
    return TradeSubmit(view,id,units,current.resource,seller,(unsigned)cost);
}
int TradeAdjust(unsigned id,unsigned units) {
    ConstructionView view;int raw=0;auto cached=g_tradeContracts.find(id);
    if(!TradeContractRequestValid(cached!=g_tradeContracts.end(),units==0,units)||!ConstructionCurrent(view)||!NativeAdapter_TimeCanControl()||!TradeManageBindings()||
       g_tradeBuyer!=view.own.owner||!Read((void*)(view.own.state+0x468),&raw,4)||raw!=g_tradeDate)return 0;
    uintptr_t seller=TradeCountry(cached->second.seller),resource=TradeResource(cached->second.token);
    uintptr_t contract=TradeExisting(view,seller,resource);if(!contract)return 0;
    if(!units)return TradeSubmit(view,id,0,resource,seller,0);
    TradeOffer quote;if(!cached->second.perFactory||!TradeQuote(view,cached->second.seller,resource,cached->second.token,quote,true)||quote.perFactory!=cached->second.perFactory)return 0;
    unsigned oldCost=0;if(!Read((void*)(contract+0xe0),&oldCost,4)||oldCost>1000000)return 0;
    int cost=TradeCost(view,seller,resource,units),budget=((int (__fastcall*)(void*))(g_base+A3(0xe68350,0xed9640)))((void*)view.production)+(int)oldCost;
    if(!TradeRequestValid(units,quote.step,quote.maximum,cost,budget))return 0;
    return TradeSubmit(view,id,units,resource,seller,(unsigned)cost);
}
int TradeImported(unsigned id,unsigned units) {
    ConstructionView view;if(id!=g_tradeSentId||units!=g_tradeSentUnits||!ConstructionCurrent(view))return -1;
    uintptr_t seller=TradeCountry(id>>16),resource=TradeResource(id&65535);
    uintptr_t contract=TradeExisting(view,seller,resource);unsigned cost=0;long long desired=0;
    if(!units)return contract?0:1;
    if(!contract)return 0;DWORD type=0;if(!ResearchType(type,".?AVCResourceExchange@@")||!ResearchObject(contract,type)||!Read((void*)(contract+0xe0),&cost,4))return -1;
    ((void* (__fastcall*)(void*,long long*))(g_base+A3(0xca81f0,0xd07510)))((void*)contract,&desired);
    return cost==g_tradeSentCost&&desired>=(long long)units*100000?1:0;
}

bool TradeSignature(const ConstructionView& view,uint64_t& hash) {
    uintptr_t resources=0,data=0;unsigned count=0;
    if(!AgentVersionSupported(g_sha.c_str())||!Ptr((void*)(view.own.owner+0x11f8),resources)||!ResearchObject(resources,A3(0x295c4b0,0x29d8f00))||
       !Ptr((void*)(resources+0x740),data)||!Read((void*)(resources+0x74c),&count,4)||count>512)return false;
    hash=(hash^count)*1099511628211ull;
    for(unsigned i=0;i<count;++i){uintptr_t contract=0,origin=0,resource=0;unsigned seller=0,token=0,requested=0,allocated=0;
        if(!Ptr((void*)(data+i*8),contract)||!ResearchObject(contract,A3(0x295c410,0x29d8e60))||!Ptr((void*)(contract+0x80),origin)||
           !Read((void*)(origin+0x20),&seller,4)||!Ptr((void*)(contract+0x90),resource)||!Read((void*)(resource+8),&token,4)||
           !Read((void*)(contract+0xe0),&requested,4)||!Read((void*)(contract+0xe4),&allocated,4))return false;
        hash=(hash^seller^((uint64_t)token<<32))*1099511628211ull;hash=(hash^requested^((uint64_t)allocated<<32))*1099511628211ull;
    }
    return true;
}
